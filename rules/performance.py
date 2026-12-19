"""Performance rules: the Core Web Vitals from the audit's own Lighthouse run, compression, and speed hygiene. Ids: pf-*.
LIGHTHOUSE: never run here. rules/run.py hands over the summaries perf-audit.sh saved for this run (<slug>-<tier>.json
beside the crawl, lh-summary.py; step 5). The judged run is the mobile-4g tier (Lighthouse's default phone test, the one
PageSpeed Insights uses), else desktop; mobile-3g (a slower setting) is never judged. A run from another day than the
crawl, on another site, or without a score is not used (not measured, with the reason).
CLIENT: the Lighthouse vitals with Google's published good / poor lines (LCP 2.5 / 4 s, CLS 0.1 / 0.25, FCP 1.8 / 3 s, TTFB
0.8 / 1.8 s) and uncompressed pages. Interaction to Next Paint has no rule: a lab test has no visitor input, and the kit
does not read field data. The vitals overlap the report's Performance section (the same Lighthouse numbers, reference
only), so they add no finding.
OPERATOR ONLY (no search engine publishes these limits): every other size, count or timing line (DOM size, CSS and
inline-script sizes, minification shares, Lighthouse's own opportunity scores) and the advice that is no fault on its
own (Brotli over gzip, preconnect, font-display, render-blocking scripts, cache headers, HTTP/2, GIFs, polyfills,
duplicate libraries, source maps).
"""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, parse_qs

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host
from rules.core_rules import html_
from rules.links import on_site, need5
from rules.security import need6, real, hdr_pages, H, tls_hosts, is_https

CAT = "Performance"

POINTERS = [
    {"category": CAT, "subject": "Response time of every page", "points_at": "tc-slow-response",
     "why": "It times every page the crawler fetched (operator only: it times our own crawl); the audit's Lighthouse "
            "run gives the real server time to pf-ttfb."},
    {"category": CAT, "subject": "Page weight (HTML)", "points_at": "hv-html-size",
     "why": "It judges the HTML of every page against the 2,000,000 bytes Google reads."},
]

TIER_NAME = {"mobile-4g": "phone test (Lighthouse, Slow 4G)", "desktop": "desktop test (Lighthouse)"}
FRESH_DAYS = 3          # a Lighthouse run more than 3 days from the crawl is another visit, not this audit's


# ---- Lighthouse ------------------------------------------------------------------------------------------------
def _iso(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def crawl_time(ctx):
    t = _iso(ctx.crawl.get("crawled_at"))
    if t:
        return t
    oids = sorted(str(o) for o in ctx.crawl.get("extract_oids") or [] if re.match(r"\d{8}T\d{6}Z", str(o)))
    if oids:
        return datetime.strptime(oids[-1][:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    return None


def lh_pick(ctx):
    """-> (tier, summary) of the judged Lighthouse run, or NotMeasured with the reason per tier."""
    if hasattr(ctx, "_memo_lh"):
        if isinstance(ctx._memo_lh, NotMeasured):
            raise ctx._memo_lh
        return ctx._memo_lh
    lh = ctx.crawl.get("_lighthouse")
    why = []
    res = None
    if lh is None:
        res = NotMeasured("rules/run.py was not given this run's Lighthouse results")
    elif not lh:
        res = NotMeasured("no Lighthouse result was saved for this run (perf-audit.sh, step 5, writes "
                          "reports/<slug>-<tier>.json)")
    else:
        ct = crawl_time(ctx)
        for t in ("mobile-4g", "desktop"):
            d = lh.get(t)
            if not d:
                why.append(f"{t}: no result")
                continue
            if d.get("_error"):
                why.append(f"{t}: file not readable")
                continue
            if ((d.get("categories") or {}).get("performance") or {}).get("score") is None:
                why.append(f"{t}: Lighthouse could not load the page ({(d.get('runtimeError') or {}).get('code') or 'no score'})")
                continue
            u = d.get("finalDisplayedUrl") or d.get("requestedUrl") or ""
            if not on_site(ctx, u):
                why.append(f"{t}: the test measured {bare_host(u) or 'an unknown address'}, not {ctx.site}")
                continue
            ft = _iso(d.get("fetchTime"))
            if ct and ft and abs((ft - ct).total_seconds()) > FRESH_DAYS * 86400:
                why.append(f"{t}: the test is from {ft:%Y-%m-%d}, the crawl from {ct:%Y-%m-%d}")
                continue
            res = (t, d)
            break
        if res is None:
            res = NotMeasured("no usable Lighthouse result for this run: " + "; ".join(why))
    ctx._memo_lh = res
    if isinstance(res, NotMeasured):
        raise res
    return res


def _lh_url(ctx, d):
    return d.get("finalDisplayedUrl") or d.get("requestedUrl") or ctx.seed


def _fmt_s(ms):
    return f"{ms / 1000:.1f} s"


def _fmt_ms(ms):
    return f"{ms:,.0f} ms"


def _fmt_cls(v):
    return f"{v:.2f}"


def _vital(ctx, key, good, poor, fmt, where="audits", label=""):
    t, d = lh_pick(ctx)
    a = (d.get(where) or {}).get(key)
    v = None
    if isinstance(a, dict):
        v = a.get("numericValue") if where == "audits" else a.get("num")
    if not isinstance(v, (int, float)):
        raise NotMeasured(f"the {TIER_NAME[t]} did not report {label or key}"
                          + (" (its summary was saved by an older version)" if where == "rule_audits" and
                             "rule_audits" not in d else ""))
    lvl = None if v <= good else ("warn" if v <= poor else "fail")
    note = (f"{fmt(v)} on the {TIER_NAME[t]}, {str(d.get('fetchTime') or '')[:10]} "
            f"(Google: good up to {fmt(good)}, poor over {fmt(poor)})"
            + (f"; our machine's benchmark {d['benchmarkIndex']:,.0f}" if isinstance(d.get("benchmarkIndex"), (int, float)) else ""))
    return Outcome(1, [Item(_lh_url(ctx, d), note, lvl)] if lvl else [], population=1, note=note)


_VITAL_FP = ("One lab run on the home page from our server, not field data from real visitors (Google's own "
             "assessment uses 28 days of Chrome users); the phone test's slow-network and slow-CPU setting often "
             "reads worse than real visits, as PageSpeed Insights' lab section does with the same lines. A busy "
             "machine reads slower too: the note shows its CPU benchmark (http-forensics.sh: far below ~400 is not "
             "trustworthy). Not measured when Lighthouse could not load the page, measured another site, or ran on "
             "another day than the crawl. A bot-check page measured instead of the site gives false numbers: compare "
             "with the Performance section.")
_VITAL_OV = ("perf-audit.sh (the Lighthouse run of step 5): the report's Performance section shows the same numbers as "
             "reference; no second finding")


# =================================================================================================== client
@rule(id="pf-lcp", category=CAT,
      name="Largest Contentful Paint (LCP) of the home page",
      checks="Lighthouse's LCP on the home page: up to 2.5 s passes, over 2.5 s is a warning, over 4 s a problem "
             "(Google's lines).",
      why="LCP is when the main picture or headline appears; it is one of Google's Core Web Vitals.",
      fix="Make the main image small and eager (never lazy-loaded), preload it, and speed up the server.",
      needs="render", audience="client", max_severity="medium", scope="site", overlaps=_VITAL_OV,
      false_positives=_VITAL_FP)
def r_lcp(ctx):
    return _vital(ctx, "largest-contentful-paint", 2500, 4000, _fmt_s, label="LCP")


@rule(id="pf-cls", category=CAT,
      name="Cumulative Layout Shift (CLS) of the home page",
      checks="Lighthouse's CLS on the home page: up to 0.1 passes, over 0.1 is a warning, over 0.25 a problem "
             "(Google's lines).",
      why="CLS measures how much the page jumps while loading; it is one of Google's Core Web Vitals.",
      fix="Give images and embeds a fixed size and do not insert banners above content that is already shown.",
      needs="render", audience="client", max_severity="medium", scope="site", overlaps=_VITAL_OV,
      false_positives=_VITAL_FP + " Lab CLS counts only shifts during loading, not while scrolling.")
def r_cls(ctx):
    return _vital(ctx, "cumulative-layout-shift", 0.1, 0.25, _fmt_cls, label="CLS")


@rule(id="pf-ttfb", category=CAT,
      name="Time to First Byte (TTFB) of the home page",
      checks="Lighthouse's server response time for the home page: up to 0.8 s passes, over 0.8 s is a warning, over "
             "1.8 s a problem (Google's lines).",
      why="Nothing can show before the first byte arrives; a slow server delays every other step.",
      fix="Turn on page caching (or a CDN) and ask the host about server speed.",
      needs="render", audience="client", max_severity="medium", scope="site", overlaps=_VITAL_OV,
      false_positives=_VITAL_FP + " Lighthouse times the request for the page itself; Google's TTFB also counts "
                      "redirects and the connection.")
def r_ttfb(ctx):
    return _vital(ctx, "server-response-time", 800, 1800, _fmt_ms, where="rule_audits", label="the server response time")


@rule(id="pf-fcp", category=CAT,
      name="First Contentful Paint (FCP) of the home page",
      checks="Lighthouse's FCP on the home page: up to 1.8 s passes, over 1.8 s is a warning, over 3 s a problem "
             "(Google's lines).",
      why="FCP is when anything first appears; a late one makes visitors think the site is down.",
      fix="Load fewer render-blocking files in <head> and speed up the server.",
      needs="render", audience="client", max_severity="medium", scope="site", overlaps=_VITAL_OV,
      false_positives=_VITAL_FP)
def r_fcp(ctx):
    return _vital(ctx, "first-contentful-paint", 1800, 3000, _fmt_s, label="FCP")


@rule(id="pf-text-compression", category=CAT,
      name="Pages sent without compression",
      checks="HTML pages of 1,400 bytes or more whose answer had no Content-Encoding (gzip, br, deflate or zstd) "
             "although our request offered compression.",
      why="An uncompressed page is several times larger to download, on every visit and for Google.",
      fix="Turn on gzip or Brotli compression on the server or CDN (usually one switch).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Not measured when our crawl offered no compression (CRAWL_NO_AE=1). Answers under 1,400 bytes "
                      "are not judged: compressing them saves almost nothing (Lighthouse's own floor). A proxy between "
                      "us and the site could change the encoding.")
def r_compression(ctx):
    ps = hdr_pages(ctx)
    ae = ctx.crawl.get("accept_encoding")
    if ae == "":
        raise NotMeasured("our crawl offered no compression (CRAWL_NO_AE=1), so the answers say nothing")
    judged = [p for p in ps if isinstance(p.get("body_bytes"), int) and p["body_bytes"] >= 1400]
    items = []
    for p in judged:
        enc = (H(p, "content-encoding") or "").strip().lower()
        if not enc or enc == "identity":
            items.append(Item(p["url"], f"{p['body_bytes'] / 1024:,.0f} KB sent uncompressed"))
    return Outcome(len(judged), items, population=max(1, len(judged)),
                   note=f"our requests offered: {ae or 'gzip (curl build unknown)'}")


# ================================================================================================= operator
def _lh_audit(ctx, key):
    t, d = lh_pick(ctx)
    ra = d.get("rule_audits")
    if not isinstance(ra, dict):
        raise NotMeasured(f"the {TIER_NAME[t]} summary was saved by an older version (it keeps only the four metrics)")
    a = ra.get(key)
    if not isinstance(a, dict):
        raise NotMeasured(f"the {TIER_NAME[t]} did not report '{key}'")
    return t, d, a


def _lh_flag(ctx, key, what):
    """Lighthouse's own opportunity on the home page: a warning when Lighthouse scores it under 0.9 with rows."""
    t, d, a = _lh_audit(ctx, key)
    if a.get("mode") == "notApplicable":
        return [], f"Lighthouse: not applicable on the {TIER_NAME[t]}"
    if isinstance(a.get("score"), (int, float)) and a["score"] < 0.9 and (a.get("n") or 0) > 0:
        top = "; ".join(x["url"][:80] for x in a.get("top") or [] if x.get("url"))
        return [Item(_lh_url(ctx, d), f"{what}: {a.get('disp') or a.get('n')} on the {TIER_NAME[t]}"
                     + (f" ({top})" if top else ""), "warn")], ""
    return [], f"Lighthouse {key}: ok on the {TIER_NAME[t]}"


def _lh_only(ctx, key, what):
    items, note = _lh_flag(ctx, key, what)
    return Outcome(1, items, population=1, note=note)


def _lh_try(ctx, key, what):
    """Lighthouse rows when available, else ([], reason) without raising (crawl-based rules add them)."""
    try:
        return _lh_flag(ctx, key, what)
    except NotMeasured as e:
        return [], f"Lighthouse part not measured: {e}"


@rule(id="pf-dom-size", category=CAT,
      name="Pages with a very large or deep HTML structure",
      checks="Elements per page (over 800 a warning, over 1,500 a problem in the operator file), nesting depth (over "
             "32 / over 48) and the most children of one element (over 60, a warning).",
      why="A big DOM costs memory and makes every style change and script slower.",
      fix="Remove hidden copies of menus and unused wrappers; paginate very long lists.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 800 / 1,500 / 32 / 48 / 60 lines are conventions, not limits. Counted in "
                      "the HTML as sent, before scripts add or remove elements. On crawls before extract schema 6 "
                      "only the element count is known.")
def r_dom(ctx):
    ps = real(ctx)
    items, checked = [], 0
    for p in ps:
        dm = p.get("dom") if isinstance(p.get("dom"), dict) else None
        n = dm["nodes"] if dm else (sum(p["html_tag_inventory"].values()) if isinstance(p.get("html_tag_inventory"), dict) else None)
        if n is None:
            continue
        checked += 1
        hard, soft = [], []
        (hard if n > 1500 else soft if n > 800 else []).append(f"{n:,} elements")
        if dm:
            (hard if dm["depth"] > 48 else soft if dm["depth"] > 32 else []).append(f"depth {dm['depth']}")
            if dm["max_children"] > 60:
                soft.append(f"{dm['max_children']} children in one element")
        if hard or soft:
            items.append(Item(p["url"], ", ".join(hard + soft), "fail" if hard else "warn"))
    if not checked:
        raise NotMeasured("this crawl did not count the page elements")
    return Outcome(checked, items, population=len(html_(ctx)))


@rule(id="pf-css-size", category=CAT,
      name="Pages with many stylesheets or a lot of inline CSS",
      checks="Stylesheet files per page (more than 3 a warning, more than 6 a problem in the operator file) and CSS "
             "written into the page (over 50 KB / over 100 KB).",
      why="Each stylesheet blocks the first paint; inline CSS is downloaded again with every page.",
      fix="Combine stylesheets and move large inline CSS into a cached file.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 3 / 6 files and 50 / 100 KB lines are conventions, not limits; HTTP/2 makes "
                      "several files cheap.")
def r_css_size(ctx):
    need6(ctx, "stylesheets_n", "inline_css")
    ps = [p for p in real(ctx) if isinstance(p.get("inline_css"), dict)]
    items = []
    for p in ps:
        n, b = p.get("stylesheets_n") or 0, p["inline_css"].get("bytes") or 0
        hard = n > 6 or b > 100 * 1024
        if hard or n > 3 or b > 50 * 1024:
            items.append(Item(p["url"], f"{n} stylesheet file(s), {b / 1024:,.0f} KB inline CSS", "fail" if hard else "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="pf-inline-js-size", category=CAT,
      name="Pages with a lot of JavaScript written into the HTML",
      checks="Inline scripts (no src) per page: over 50 KB a warning, over 150 KB a problem in the operator file.",
      why="Inline script is downloaded and parsed again with every page instead of once from the cache.",
      fix="Move large inline scripts and data into cached .js files.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 50 / 150 KB lines are conventions, not limits; page builders inline their "
                      "data on purpose. Script files are not weighed.")
def r_inline_js(ctx):
    need6(ctx, "inline_js")
    ps = [p for p in real(ctx) if isinstance(p.get("inline_js"), dict)]
    items = []
    for p in ps:
        b = p["inline_js"].get("bytes") or 0
        if b > 50 * 1024:
            items.append(Item(p["url"], f"{b / 1024:,.0f} KB in {p['inline_js'].get('n')} inline script(s)",
                              "fail" if b > 150 * 1024 else "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="pf-font-display", category=CAT,
      name="Web fonts that hide text while they load",
      checks="@font-face rules written into the page without font-display, and Google Fonts stylesheet links without "
             "display=; the home page's Lighthouse font-display result when it was saved.",
      why="Without font-display: swap the text stays invisible until the font file arrives.",
      fix="Add font-display: swap to each @font-face, or &display=swap to the Google Fonts link.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; @font-face rules in stylesheet files are not read (Lighthouse sees "
                      "them on the home page).")
def r_font(ctx):
    need6(ctx, "inline_css", "stylesheets")
    ps = [p for p in real(ctx) if isinstance(p.get("inline_css"), dict)]
    items, checked = [], 0
    for p in ps:
        ff = p["inline_css"].get("font_face") or 0
        gf = [s["href"] for s in p.get("stylesheets") or [] if "fonts.googleapis.com/css" in (s.get("href") or "")]
        if not ff and not gf:
            continue
        checked += 1
        bad = []
        if ff > (p["inline_css"].get("font_display") or 0):
            bad.append(f"{ff - (p['inline_css'].get('font_display') or 0)} @font-face without font-display")
        bad += [f"Google Fonts link without display=" for h in gf if "display" not in parse_qs(urlsplit(h).query)][:1]
        if bad:
            items.append(Item(p["url"], "; ".join(bad), "warn"))
    lh, note = _lh_try(ctx, "font-display", "Lighthouse font-display")
    return Outcome(checked + bool(lh), items + lh, population=len(html_(ctx)), note=note)


@rule(id="pf-preconnect", category=CAT,
      name="Render-blocking files from other sites without a preconnect hint",
      checks="Pages whose <head> loads blocking scripts or stylesheets (or Google Fonts) from another host with no "
             "<link rel=preconnect> (or dns-prefetch) to that host.",
      why="The browser cannot start the connection early, so the first paint waits for it.",
      fix="Add <link rel=preconnect href=\"https://that-host\" crossorigin> for the one or two most important hosts.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; too many preconnects also slow a page, and Lighthouse's own check needs "
                      "the rendered page.")
def r_preconnect(ctx):
    need6(ctx, "hints", "scripts_ext", "stylesheets")
    ps = [p for p in real(ctx) if isinstance(p.get("hints"), dict)]
    items = []
    for p in ps:
        hinted = {bare_host(o) for o in (p["hints"].get("preconnect") or []) + (p["hints"].get("dns_prefetch") or [])}
        need = []
        for s in p.get("scripts_ext") or []:
            if s.get("head") and not (s.get("async") or s.get("defer") or s.get("module")) and s.get("src", "").startswith("http"):
                need.append(s["src"])
        for s in p.get("stylesheets") or []:
            if s.get("head") and s.get("href", "").startswith("http") and (s.get("media") or "all") in ("", "all", "screen"):
                need.append(s["href"])
                if "fonts.googleapis.com" in s["href"]:
                    need.append("https://fonts.gstatic.com/")
        miss = sorted({bare_host(u) for u in need if not on_site(ctx, u)} - hinted - {""})
        if miss:
            items.append(Item(p["url"], f"{len(miss)} host(s) without preconnect, e.g. {miss[0]}", "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="pf-render-blocking", category=CAT,
      name="Scripts in <head> that block the first paint",
      checks="<script src> in <head> without async, defer or type=module; the home page's Lighthouse "
             "render-blocking result when it was saved.",
      why="The browser stops building the page until each such script is downloaded and run.",
      fix="Add defer (or async for independent scripts) to scripts that do not need to run first.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; some scripts (consent tools, A/B tests) must run first, and the real "
                      "cost is Lighthouse's measurement, not the count.")
def r_render_blocking(ctx):
    need6(ctx, "scripts_ext")
    ps = [p for p in real(ctx) if isinstance(p.get("scripts_ext"), list)]
    items = []
    for p in ps:
        b = [s["src"] for s in p["scripts_ext"] if s.get("head") and not (s.get("async") or s.get("defer") or s.get("module"))]
        if b:
            items.append(Item(p["url"], f"{len(b)} blocking script(s), e.g. {b[0][:80]}", "warn"))
    lh, note = _lh_try(ctx, "render-blocking-resources", "Lighthouse render-blocking files")
    return Outcome(len(ps), items + lh, population=len(html_(ctx)), note=note)


@rule(id="pf-lcp-lazy", category=CAT,
      name="The main image loads lazily",
      checks="Lighthouse's lcp-lazy-loaded on the home page (the largest image is loading=lazy: a problem), and on "
             "every page a first content image with loading=lazy (a warning: a guess that it is the main image).",
      why="A lazy main image starts downloading only after layout, which delays LCP.",
      fix="Remove loading=lazy from the first, main image and add fetchpriority=\"high\".",
      needs="crawl", audience="operator", max_severity="low",
      overlaps="perf-audit.sh (prints 'LCP lazy-loaded?' in single-tier runs)",
      false_positives="Operator only: 'the first image is the main one' is a guess for pages other than the home page; "
                      "a first image in a closed menu or footer is not the main image.")
def r_lcp_lazy(ctx):
    items, note, checked = [], "", 0
    try:
        t, d, a = _lh_audit(ctx, "lcp-lazy-loaded")
        checked += 1
        if a.get("mode") != "notApplicable" and a.get("score") == 0:
            items.append(Item(_lh_url(ctx, d), f"the LCP image is lazy-loaded ({TIER_NAME[t]})"))
    except NotMeasured as e:
        note = f"Lighthouse part not measured: {e}"
    try:
        need5(ctx, "img_tags")
        for p in real(ctx):
            tg = [x for x in p.get("img_tags") or [] if isinstance(x, dict)]
            if tg:
                checked += 1
                if tg[0].get("lazy"):
                    items.append(Item(p["url"], f"first image lazy: {str(tg[0].get('src'))[-60:]}", "warn"))
    except NotMeasured as e:
        if not checked:
            raise NotMeasured(f"{note}; {e}")
    if not checked:                                        # nothing judged is unknown, never a pass
        raise NotMeasured((note + "; " if note else "") + "no page has a content image")
    return Outcome(checked, items, population=len(html_(ctx)), note=note)


@rule(id="pf-lcp-hints", category=CAT,
      name="Main image not preloaded or prioritised",
      checks="Lighthouse's prioritize-lcp-image on the home page (the LCP image could be preloaded).",
      why="Preloading the main image (or fetchpriority=high) starts its download earlier.",
      fix="Add <link rel=preload as=image> or fetchpriority=\"high\" to the main image.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's estimate, home page only; not measured without the saved run.")
def r_lcp_hints(ctx):
    return _lh_only(ctx, "prioritize-lcp-image", "LCP image could be preloaded")


@rule(id="pf-brotli", category=CAT,
      name="Pages compressed with gzip although Brotli was offered",
      checks="Pages answered with gzip or deflate when our request offered br.",
      why="Brotli files are usually 15-20% smaller than gzip.",
      fix="Turn on Brotli on the server or CDN.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: gzip is fine; Brotli is a small extra. Not measured when our request did not "
                      "offer br.")
def r_brotli(ctx):
    ps = hdr_pages(ctx)
    ae = ctx.crawl.get("accept_encoding")
    if not ae or "br" not in [x.strip() for x in ae.split(",")]:
        raise NotMeasured("our crawl did not offer Brotli (br)" if ae is not None else
                          "what our crawl offered is unknown (curl on an ssh exit)")
    items = [Item(p["url"], f"Content-Encoding: {H(p, 'content-encoding')}", "warn") for p in ps
             if (H(p, "content-encoding") or "").strip().lower() in ("gzip", "deflate", "x-gzip")]
    return Outcome(len(ps), items, population=len(ps))


@rule(id="pf-html-cache-headers", category=CAT,
      name="Pages with no caching or revalidation headers",
      checks="Pages whose answer has none of Cache-Control (with max-age, s-maxage, no-cache or no-store), Expires, "
             "ETag or Last-Modified; and pages that send an ETag but no Last-Modified (an ETag alone is not counted "
             "as a validator for crawlers). Both are warnings.",
      why="Without a validator browsers and Google download the whole page again on every visit. Google's crawler "
          "revalidates with If-Modified-Since and almost never sends an ETag back (If-None-Match), so a page with "
          "only an ETag is downloaded in full by Google every time.",
      fix="Send Last-Modified (most servers do by default for files), and answer 304 when the page has not changed "
          "since the date the crawler sends; an ETag can stay for browsers. Add a Cache-Control for the HTML.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; HTML is often uncached on purpose. A CDN may strip validators on HTML "
                      "only (http-forensics.sh). Pages that change on every request have no useful Last-Modified.")
def r_cache(ctx):
    ps = hdr_pages(ctx)
    items = []
    for p in ps:
        cc = (H(p, "cache-control") or "").lower()
        lm = p.get("last_modified") or H(p, "last-modified")
        et = p.get("etag") or H(p, "etag")
        if et and not lm:
            items.append(Item(p["url"], "ETag without Last-Modified: send Last-Modified; Google's crawler almost never "
                                        "sends If-None-Match, so an ETag alone rarely helps", "warn"))
            continue
        if re.search(r"max-age|s-maxage|no-cache|no-store", cc) or H(p, "expires") or et or lm:
            continue
        items.append(Item(p["url"], "no Cache-Control age, Expires, ETag or Last-Modified" + (f" (Cache-Control: {cc[:30]})" if cc else ""), "warn"))
    return Outcome(len(ps), items, population=len(ps))


def _minify(ctx, key, what, lh_key):
    need6(ctx, key)
    ps = [p for p in real(ctx) if isinstance(p.get(key), dict)]
    items = []
    for p in ps:
        x = p[key]
        why = []
        if isinstance(x.get("ws_share"), (int, float)) and x["ws_share"] > 0.15:
            why.append(f"{x['ws_share']:.0%} whitespace in {x.get('bytes', 0) / 1024:,.1f} KB")
        if key == "inline_js" and x.get("block_comments") and (x.get("bytes") or 0) >= 500:
            why.append(f"{x['block_comments']} block comment(s)")
        if why:
            items.append(Item(p["url"], f"inline {what}: " + ", ".join(why), "warn"))
    lh, note = _lh_try(ctx, lh_key, f"Lighthouse unminified {what}")
    return Outcome(len(ps), items + lh, population=len(html_(ctx)), note=note)


@rule(id="pf-minify-css", category=CAT,
      name="Inline CSS that is not minified",
      checks="CSS written into the page (500 bytes or more) that is over 15% whitespace; the home page's Lighthouse "
             "unminified-css result when it was saved.",
      why="Whitespace and comments are bytes every visitor downloads.",
      fix="Let the theme or a cache plugin minify CSS.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 15% line is a convention; compression removes most of the cost anyway.")
def r_minify_css(ctx):
    return _minify(ctx, "inline_css", "CSS", "unminified-css")


@rule(id="pf-minify-js", category=CAT,
      name="Inline JavaScript that is not minified",
      checks="Inline scripts (500 bytes or more) that are over 15% whitespace or carry /* */ comments; the home "
             "page's Lighthouse unminified-javascript result when it was saved.",
      why="Whitespace and comments are bytes every visitor downloads.",
      fix="Let the theme or a cache plugin minify JavaScript.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the 15% line is a convention; compression removes most of the cost anyway. "
                      "Script files are judged only by Lighthouse, on the home page.")
def r_minify_js(ctx):
    return _minify(ctx, "inline_js", "JavaScript", "unminified-javascript")


@rule(id="pf-unused-js", category=CAT,
      name="JavaScript the home page downloads but does not use",
      checks="Lighthouse's unused-javascript on the home page.",
      why="Unused script still costs download and parse time.",
      fix="Remove plugins and tags nobody uses; load the rest only on the pages that need it.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's estimate on one load of the home page; code for clicks and other "
                      "pages counts as unused.")
def r_unused_js(ctx):
    return _lh_only(ctx, "unused-javascript", "unused JavaScript")


@rule(id="pf-unused-css", category=CAT,
      name="CSS the home page downloads but does not use",
      checks="Lighthouse's unused-css-rules on the home page.",
      why="Unused CSS still blocks the first paint while it downloads.",
      fix="Remove unused styles or split CSS per page type.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's estimate; styles for other pages and states count as unused.")
def r_unused_css(ctx):
    return _lh_only(ctx, "unused-css-rules", "unused CSS")


@rule(id="pf-asset-cache", category=CAT,
      name="Files the home page loads with a short cache time",
      checks="Lighthouse's uses-long-cache-ttl on the home page (scripts, styles, images and fonts with no or a short "
             "cache lifetime).",
      why="Returning visitors download those files again. Cache headers are for visitors only: search engines' "
          "renderers keep their own copies of scripts for days or weeks whatever the Cache-Control says, no-store "
          "included.",
      fix="For visitors, serve static files with a long Cache-Control max-age. For crawlers, cache headers are not "
          "the fix: give each script and stylesheet a version or content hash in its address (main.3f9a1c2b.js or "
          "?v=<version>) and change it whenever the file changes, so a renderer never pairs a new page with an "
          "old script.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's judgement; third-party files (analytics, widgets) cannot be changed "
                      "by the site. A short cache time is no crawler problem: what matters to crawlers is whether a "
                      "changed script keeps the same address.")
def r_asset_cache(ctx):
    return _lh_only(ctx, "uses-long-cache-ttl", "files with a short cache time")


@rule(id="pf-asset-compression", category=CAT,
      name="Text files the home page loads without compression",
      checks="Lighthouse's uses-text-compression on the home page (scripts, styles, JSON, SVG).",
      why="Uncompressed text files are several times larger.",
      fix="Turn on gzip or Brotli for every text file type on the server or CDN.",
      needs="render", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's estimate; the HTML pages themselves are pf-text-compression's.")
def r_asset_compression(ctx):
    return _lh_only(ctx, "uses-text-compression", "uncompressed text files")


@rule(id="pf-image-encoding", category=CAT,
      name="Images that could be much smaller",
      checks="Lighthouse's uses-optimized-images and modern-image-formats on the home page, and on every page "
             "content images in BMP or TIFF (a problem: most browsers do not show TIFF at all).",
      why="Image bytes are usually most of a page's weight.",
      fix="Compress images and serve WebP or AVIF; convert BMP and TIFF.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Lighthouse's savings are estimates. JPEG, PNG and GIF are im-legacy-format's.")
def r_image_encoding(ctx):
    items, notes, checked = [], [], 0
    for k, w in (("uses-optimized-images", "images could be compressed"), ("modern-image-formats", "images could be WebP/AVIF")):
        lh, n = _lh_try(ctx, k, w)
        items += lh
        if n:
            notes.append(n)
        if not n.startswith("Lighthouse part not measured"):
            checked = 1
    try:
        need5(ctx, "img_tags")
        for p in real(ctx):
            tg = [x for x in p.get("img_tags") or [] if isinstance(x, dict)]
            if not tg:
                continue
            checked += 1
            old = [x["src"] for x in tg if re.search(r"\.(bmp|tiff?)$", urlsplit(x.get("src") or "").path, re.I)]
            if old:
                items.append(Item(p["url"], f"{len(old)} BMP/TIFF image(s), e.g. {old[0][-60:]}"))
    except NotMeasured as e:
        if not checked:
            raise NotMeasured("; ".join(notes + [str(e)]))
    if not checked:                                        # nothing judged is unknown, never a pass
        raise NotMeasured("; ".join(notes + ["no page has a content image"]))
    return Outcome(checked, items, population=max(1, len(html_(ctx))), note="; ".join(dict.fromkeys(notes)))


@rule(id="pf-http2", category=CAT,
      name="Hosts that do not offer HTTP/2",
      checks="The protocol each https host chose in our TLS handshake (ALPN; we offered h2 and http/1.1): http/1.1 or "
             "none is a warning.",
      why="HTTP/2 loads many files over one connection; HTTP/1.1 queues them.",
      fix="Turn on HTTP/2 (and HTTP/3) at the host or CDN; it is free on current servers.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice, no fault on its own; the handshake is one per host, so a host that "
                      "serves only some paths over HTTP/2 is not seen.")
def r_http2(ctx):
    hs = [h for h in tls_hosts(ctx) if h.get("ok") is True]
    if not hs:
        raise NotMeasured("no TLS handshake finished, so the protocol choice is unknown")
    items = [Item(f"https://{h['host']}/", f"ALPN chose {h.get('alpn') or 'nothing'}", "warn") for h in hs
             if h.get("alpn") != "h2"]
    return Outcome(len(hs), items, population=len(hs),
                   note="; ".join(f"{h['host']}: {h.get('alpn') or 'no ALPN'}" for h in hs))


@rule(id="pf-gif-animation", category=CAT,
      name="GIF images (possibly animations)",
      checks="Content images and inline background images in .gif; the home page's Lighthouse "
             "efficient-animated-content result when it was saved (that one knows the GIF is animated).",
      why="An animated GIF is often ten times the size of the same clip as a video.",
      fix="Convert animated GIFs to <video autoplay muted loop playsinline> (MP4/WebM).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: from the address alone we cannot tell an animation from a still GIF.")
def r_gif(ctx):
    need5(ctx, "img_tags")
    ps = real(ctx)
    items = []
    for p in ps:
        g = [x.get("src") for x in p.get("img_tags") or [] if isinstance(x, dict)
             and urlsplit(x.get("src") or "").path.lower().endswith(".gif")]
        g += [s for s in (p.get("bg_images") or {}).get("samples") or [] if urlsplit(s).path.lower().endswith(".gif")]
        if g:
            items.append(Item(p["url"], f"{len(g)} GIF(s), e.g. {str(g[0])[-60:]}", "warn"))
    lh, note = _lh_try(ctx, "efficient-animated-content", "Lighthouse animated GIF")
    return Outcome(len(ps), items + lh, population=len(html_(ctx)), note=note)


_POLY = re.compile(r"polyfill|babel-polyfill|core-js|es5-shim|es6-shim|regenerator-runtime|html5shiv|respond(\.min)?\.js",
                   re.I)


@rule(id="pf-legacy-js", category=CAT,
      name="Polyfills and old-browser code",
      checks="Script files whose address names a polyfill library (polyfill, core-js, babel-polyfill, es5-shim, "
             "html5shiv, respond.js ...), and the home page's Lighthouse legacy-javascript result when it was saved. "
             "A script from polyfill.io is a problem: that domain was taken over in 2024 and served malware.",
      why="Today's browsers do not need this code, but every visitor downloads it.",
      fix="Remove the polyfill script or build for current browsers; replace polyfill.io at once.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; a polyfill bundled inside another file is seen only by Lighthouse.")
def r_legacy_js(ctx):
    need6(ctx, "scripts_ext")
    ps = [p for p in real(ctx) if isinstance(p.get("scripts_ext"), list)]
    items = []
    for p in ps:
        srcs = [s["src"] for s in p["scripts_ext"] if s.get("src")]
        bad = [u for u in srcs if re.search(r"(^|\.)polyfill\.io$", bare_host(u))]
        poly = [u for u in srcs if _POLY.search(urlsplit(u).path or "") or _POLY.search(bare_host(u))]
        if bad:
            items.append(Item(p["url"], f"script from polyfill.io: {bad[0][:80]}"))
        elif poly:
            items.append(Item(p["url"], f"{len(poly)} polyfill script(s), e.g. {poly[0][-70:]}", "warn"))
    lh, note = _lh_try(ctx, "legacy-javascript", "Lighthouse legacy JavaScript")
    return Outcome(len(ps), items + lh, population=len(html_(ctx)), note=note)


_LIB = re.compile(r"^(jquery|bootstrap|lodash|underscore|moment|react|react-dom|vue|angular|gsap|swiper|slick|"
                  r"owl\.carousel|popper|alpine|axios|d3|chart)(?:[.-]v?\d[\w.]*)?(?:[.-](?:slim|bundle|min|umd|"
                  r"production|development|esm))*\.js$", re.I)


@rule(id="pf-duplicate-js", category=CAT,
      name="The same JavaScript library loaded twice",
      checks="Pages that load one known library (jQuery, Bootstrap, Lodash, React, Vue, Swiper, GSAP ...) from two "
             "different script addresses; the home page's Lighthouse duplicated-javascript result when it was saved.",
      why="Two copies double the download and can break each other.",
      fix="Keep one copy (usually the theme's) and remove the plugin's.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advice; recognised by file name only (jquery-migrate is its own library and not "
                      "counted).")
def r_duplicate_js(ctx):
    need6(ctx, "scripts_ext")
    ps = [p for p in real(ctx) if isinstance(p.get("scripts_ext"), list)]
    items = []
    for p in ps:
        libs = {}
        for s in p["scripts_ext"]:
            m = _LIB.match(urlsplit(s.get("src") or "").path.rsplit("/", 1)[-1])
            if m:
                libs.setdefault(m.group(1).lower(), set()).add(url_key(s["src"].split("?")[0]))
        dup = sorted(k for k, v in libs.items() if len(v) > 1)
        if dup:
            items.append(Item(p["url"], f"{', '.join(dup)} loaded {len(libs[dup[0]])} times", "warn"))
    lh, note = _lh_try(ctx, "duplicated-javascript", "Lighthouse duplicated JavaScript")
    return Outcome(len(ps), items + lh, population=len(html_(ctx)), note=note)


@rule(id="pf-source-maps", category=CAT,
      name="Source maps published with the page",
      checks="Inline scripts or styles that name a sourceMappingURL, and SourceMap / X-SourceMap answer headers.",
      why="A source map lets anyone read the original, unminified code (and its comments).",
      fix="Stop publishing source maps on the live site (a build setting).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: no speed or search cost; some teams publish maps on purpose. Maps named inside "
                      "script files are not seen.")
def r_source_maps(ctx):
    need6(ctx, "inline_js", "inline_css")
    ps = [p for p in real(ctx) if isinstance(p.get("inline_js"), dict)]
    items = []
    for p in ps:
        n = (p["inline_js"].get("sourcemap") or 0) + ((p.get("inline_css") or {}).get("sourcemap") or 0)
        hd = H(p, "sourcemap") or H(p, "x-sourcemap")
        if n or hd:
            items.append(Item(p["url"], (f"{n} inline sourceMappingURL" if n else "") + (f"{'; ' if n else ''}header {hd[:60]}"
                                                                                       if hd else ""), "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "pf-text-compression": ("1 page is sent without compression", "{n} pages are sent without compression"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
