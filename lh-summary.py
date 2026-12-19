#!/usr/bin/env python3
"""lh-summary.py: stream filter for Lighthouse JSON. Keeps only what the report uses.
READ-ONLY and offline: it reads stdin and writes one file; it makes no request.

    lighthouse <url> --output=json --output-path=stdout ... | python3 lh-summary.py <out.json> [--detail <tier>]
    python3 lh-summary.py <out.json> --not-measured <CODE> <message>       # Lighthouse was not run: say why

Why: a Lighthouse JSON is 0.6-2.9 MB
(fullPageScreenshot, screenshot-thumbnails, network-requests ...). build-crawl-report.js reads only
the performance score, four displayValues (LCP, FCP, TBT, CLS) and runtimeError.code. The full JSON
lives only in this process's memory; <out.json> gets a ~2 KB summary with the same key paths:

    {"summary_of": "lighthouse", "lighthouseVersion", "requestedUrl", "fetchTime",
     "categories": {"performance": {"score": <0..1 | null>}},
     "audits": {<4 metrics>: {"displayValue", "numericValue", "score"}},
     "runtimeError": {"code", "message"},            # only when Lighthouse reported one
     "finalDisplayedUrl", "benchmarkIndex",          # the page measured; this machine's CPU benchmark
     "rule_audits": {...},                           # read by rules/performance.py, see RULE_AUDITS
     "a11y_audits": {...}}                           # read by rules/a11y.py, see a11y_audits()

A failed test keeps score null, so the builder prints "Not measured (<code>)", never 0. When
Lighthouse printed nothing (crash, timeout kill), the summary says so with code LIGHTHOUSE_NO_OUTPUT
and the exit code is 1.

--detail <tier> also prints the single-tier text report (score, metrics, LCP element, lazy-loaded
LCP, levers, opportunities) from the full JSON in memory."""
import json, sys

METRICS = ('first-contentful-paint', 'largest-contentful-paint', 'total-blocking-time', 'cumulative-layout-shift')
# The audits the Performance rules read (rules/performance.py), from the SAME run; no second Lighthouse.
# Kept under the new key "rule_audits" (the 4 metrics above keep their place and meaning): per audit
# {score, mode (scoreDisplayMode), num (numericValue), disp (displayValue), n (rows in details.items), top: the 3
# largest rows [{url, wasted_bytes, wasted_ms, total_bytes}]}. lcp-lazy-loaded and prioritize-lcp-image say whether
# the LCP image was lazy-loaded or could be preloaded; server-response-time is the TTFB rule's input.
RULE_AUDITS = ('server-response-time', 'interaction-to-next-paint', 'dom-size', 'render-blocking-resources',
               'unused-javascript', 'unused-css-rules', 'uses-long-cache-ttl', 'uses-text-compression',
               'unminified-css', 'unminified-javascript', 'legacy-javascript', 'duplicated-javascript',
               'efficient-animated-content', 'uses-rel-preconnect', 'font-display', 'lcp-lazy-loaded',
               'prioritize-lcp-image', 'uses-optimized-images', 'modern-image-formats')


def _rule_audit(a):
    items = ((a.get('details') or {}).get('items') or [])
    rows = []
    for it in items:
        if not isinstance(it, dict):
            continue
        u = it.get('url') or ((it.get('node') or {}).get('snippet') if isinstance(it.get('node'), dict) else None)
        rows.append({'url': str(u or '')[:150], 'wasted_bytes': it.get('wastedBytes'), 'wasted_ms': it.get('wastedMs'),
                     'total_bytes': it.get('totalBytes')})
    rows.sort(key=lambda r: -(r['wasted_bytes'] or r['wasted_ms'] or r['total_bytes'] or 0))
    return {'score': a.get('score'), 'mode': a.get('scoreDisplayMode'), 'num': a.get('numericValue'),
            'disp': (a.get('displayValue') or '')[:80], 'n': len(items), 'top': rows[:3]}


def a11y_audits(d):
    """The accessibility category's automated audits of the SAME run (perf-audit.sh asks for the category in
    the mobile-4g tier only; no second Lighthouse). Lighthouse's accessibility audits are axe-core rules named by their
    axe id. Per audit {score, mode (scoreDisplayMode), impact, wcag (level tags), bp (best-practice), n (elements),
    sel: up to 5 element selectors}; manual audits (nothing measured) are left out. Every stored string is masked with
    full-extract.py's _b4_scrub (b4_scrub.py); when the mask cannot run, nothing is kept (a11y_error says why).
    -> (audits, error)."""
    import re
    cat = (d.get('categories') or {}).get('accessibility')
    if not isinstance(cat, dict):
        return None, None
    a = d.get('audits') or {}
    out = {}
    for ref in cat.get('auditRefs') or []:
        k = ref.get('id') if isinstance(ref, dict) else None
        x = a.get(k) if k else None
        if not isinstance(x, dict) or x.get('scoreDisplayMode') == 'manual':
            continue
        det = x.get('details') or {}
        dbg = det.get('debugData') or {}
        tags = [t for t in (dbg.get('tags') or []) if isinstance(t, str)]
        items = [i for i in (det.get('items') or []) if isinstance(i, dict)]
        out[k] = {'score': x.get('score'), 'mode': x.get('scoreDisplayMode'), 'impact': dbg.get('impact'),
                  'wcag': [t for t in tags if re.fullmatch(r'wcag\d*a{1,3}', t)],
                  'bp': 'best-practice' in tags, 'n': len(items),
                  'sel': [str((i.get('node') or {}).get('selector') or '')[:160] for i in items[:5]]}
    try:
        from b4_scrub import scrub
        return scrub(out), None
    except Exception as e:
        return None, f'masking failed ({type(e).__name__}); no accessibility result kept'


def summarize(d):
    a = d.get('audits') or {}
    s = {'summary_of': 'lighthouse',
         'lighthouseVersion': d.get('lighthouseVersion'),
         'requestedUrl': d.get('requestedUrl'),
         'fetchTime': d.get('fetchTime'),
         'categories': {'performance': {'score': ((d.get('categories') or {}).get('performance') or {}).get('score')}},
         'audits': {k: {f: a[k].get(f) for f in ('displayValue', 'numericValue', 'score') if f in a[k]}
                    for k in METRICS if k in a}}
    s['finalDisplayedUrl'] = d.get('finalDisplayedUrl') or d.get('finalUrl')        # the page measured
    s['benchmarkIndex'] = (d.get('environment') or {}).get('benchmarkIndex')          # this machine's speed
    s['rule_audits'] = {k: _rule_audit(a[k]) for k in RULE_AUDITS if isinstance(a.get(k), dict)}
    try:                                                                               # odd accessibility data
        _a11y, _a11y_err = a11y_audits(d)                                              # must never cost the Performance summary
    except Exception as e:
        _a11y, _a11y_err = None, f'accessibility audits could not be read ({type(e).__name__})'
    if _a11y is not None:
        s['a11y_audits'] = _a11y
    if _a11y_err:
        s['a11y_error'] = _a11y_err
    if d.get('runtimeError'):
        s['runtimeError'] = {'code': d['runtimeError'].get('code'), 'message': d['runtimeError'].get('message')}
    return s


def detail(d, prof):
    a = d.get('audits') or {}
    c = d.get('configSettings') or {}
    print(f"=== {prof}  (formFactor={c.get('formFactor')}, rtt={(c.get('throttling') or {}).get('rttMs')}ms, "
          f"down={(c.get('throttling') or {}).get('throughputKbps')}kbps) ===")
    sc = ((d.get('categories') or {}).get('performance') or {}).get('score')
    if sc is None:
        code = (d.get('runtimeError') or {}).get('code') or 'no score'
        print(f"Performance: NOT MEASURED ({code}) — Lighthouse could not load the page; this is not a score of 0.")
        return
    print("Performance score:", round(sc * 100), "/100")
    for k, lbl in [('first-contentful-paint', 'FCP'), ('largest-contentful-paint', 'LCP'), ('total-blocking-time', 'TBT'),
                   ('cumulative-layout-shift', 'CLS'), ('speed-index', 'Speed Index'), ('interactive', 'TTI')]:
        if k in a:
            print(f"  {lbl:13} {a[k].get('displayValue', '-')}")
    lcp = ((a.get('largest-contentful-paint-element') or {}).get('details') or {}).get('items', [])
    if lcp:
        n = lcp[0].get('items', [{}])
        node = (n[0].get('node', {}) if n else {})
        print("  LCP element :", (node.get('snippet') or node.get('selector') or '')[:110])
    lazy = (a.get('lcp-lazy-loaded') or {}).get('score') == 0
    print("  LCP lazy-loaded?", "YES (BAD — never lazy-load the LCP)" if lazy else "no")
    if lazy:
        print("  -> #1 FIX: make the LCP image eager + fetchpriority=high (never loading=lazy).")
    else:
        lev = []
        for k, lbl in [('render-blocking-resources', 'render-blocking resources'), ('unused-javascript', 'unused JavaScript'),
                       ('unminified-javascript', 'unminified JS'), ('font-display', 'web fonts blocking text'),
                       ('server-response-time', 'slow server response')]:
            o = a.get(k) or {}
            ms = o.get('numericValue') or 0
            if o.get('score') is not None and o.get('score') < 0.9 and ms > 100:
                lev.append(f"{lbl} (~{int(ms)}ms)")
        print("  -> LCP is not a lazy image. Real levers:", "; ".join(lev) if lev else "see opportunities below")
    print("  Opportunities:")
    for k, v in a.items():
        if ((v or {}).get('details') or {}).get('type') == 'opportunity' and (v.get('numericValue') or 0) > 100:
            print(f"    {k}: ~{int(v['numericValue'])}ms / {v.get('displayValue', '')}")


def main(argv):
    if not argv or argv[0].startswith('-'):
        sys.exit(__doc__)
    out = argv[0]
    prof = argv[argv.index('--detail') + 1] if '--detail' in argv else None
    if '--not-measured' in argv:
        i = argv.index('--not-measured')
        code, msg = (argv[i + 1:i + 3] + ['NOT_MEASURED', ''])[:2]
        with open(out, 'w') as f:
            json.dump({'summary_of': 'lighthouse', 'categories': {'performance': {'score': None}}, 'audits': {},
                       'runtimeError': {'code': code, 'message': msg}}, f, separators=(',', ':'))
        return 0
    raw = sys.stdin.buffer.read()
    try:
        d = json.loads(raw) if raw.strip() else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        s = {'summary_of': 'lighthouse', 'categories': {'performance': {'score': None}}, 'audits': {},
             'runtimeError': {'code': 'LIGHTHOUSE_NO_OUTPUT',
                              'message': f'Lighthouse printed {len(raw)} bytes that are not a JSON report (crash, kill or timeout).'}}
        rc = 1
    else:
        s = summarize(d)
        rc = 0
    del raw
    with open(out, 'w') as f:
        json.dump(s, f, separators=(',', ':'))
    if prof:
        if d is None:
            print(f"=== {prof} ===\nPerformance: NOT MEASURED (LIGHTHOUSE_NO_OUTPUT)")
        else:
            detail(d, prof)
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
