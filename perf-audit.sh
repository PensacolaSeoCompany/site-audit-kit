#!/usr/bin/env bash
# perf-audit.sh <url> [profile] [out-dir] [slug] — Lighthouse perf + media/lazy audit across device/connection tiers.
#   profile: mobile-4g (default) | mobile-3g | desktop | all
#     mobile-4g = Moto G phone, Slow 4G (Lighthouse default mobile)
#     mobile-3g = phone, Slow 3G (rtt 400ms / 400kbps / 4x CPU)
#     desktop   = desktop UA + WiFi/cable (no throttle)
#     all       = run all three + print a comparison table
#   out-dir: where the summaries are written (default $CRAWL_DIR)
#   slug:    file name key -> <out-dir>/<slug>-<tier>.json (default: the URL's host). run-full-audit.sh passes the RUN
#            slug, so two audits of one host never share or clobber a file.
# Local headless Chrome (CHROME_BIN) + the kit's own Lighthouse ($KIT_HOME/node_modules/.bin/lighthouse,
# installed by `npm install` in the kit). Reports Core Web Vitals, LCP element, LCP-lazy-loaded,
# opportunities, and a direct <video>/lazy-image check. Exit 3 when no Chrome or no Lighthouse, or when robots.txt
# forbids the page (the summaries then say ROBOTS_DISALLOWED: not measured, never a score of 0).
# STREAMED: Lighthouse writes its JSON to stdout and lh-summary.py keeps only what the report and the rules read,
# instead of 0.6-2.9 MB per tier. The full JSON never touches the disk. Screenshot/treemap audits are skipped (they do
# not feed the performance score).
# Each tier runs under a 5-minute timeout (PERF_TIER_TIMEOUT). READ-ONLY: GET/HEAD only (Lighthouse
# loads the page as a visitor would; nothing is submitted). Every request carries the kit's user agent (CRAWL_UA) after
# a browser's tokens, so a site that picks phone or desktop HTML by user agent serves the page the tier is about.
set -u
URL="${1:?usage: perf-audit.sh <url> [mobile-4g|mobile-3g|desktop|all] [out-dir] [slug]}"
PROFILE="${2:-mobile-4g}"
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/kit-paths.sh"
OUTDIR="${3:-$CRAWL_DIR}"
mkdir -p "$OUTDIR"
SLUG="${4:-$(echo "$URL" | sed -E 's#https?://##; s#/.*##')}"
[ -n "$CHROME_BIN" ] && [ -x "$CHROME_BIN" ] || { echo "FATAL: no Chrome (set CHROME_BIN)"; exit 3; }
export CHROME_PATH="$CHROME_BIN"
# Lighthouse: the kit's pinned copy first; a global one only as a fallback (its version may differ).
if [ -x "$KIT_HOME/node_modules/.bin/lighthouse" ]; then LH=("$KIT_HOME/node_modules/.bin/lighthouse")
elif _lh="$(command -v lighthouse 2>&1)" && [ -n "$_lh" ]; then
  LH=("$_lh"); echo "WARN: $KIT_HOME/node_modules/.bin/lighthouse missing (run npm install in the kit); using $_lh" >&2
else echo "FATAL: Lighthouse not installed. Run: cd $KIT_HOME && npm install"; exit 3; fi
SKIP="full-page-screenshot,screenshot-thumbnails,final-screenshot,script-treemap-data"
T_TIER="${PERF_TIER_TIMEOUT:-300}"               # 5 min per Lighthouse tier
UA_PHONE="Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36 (compatible; $CRAWL_UA)"
UA_DESK="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 (compatible; $CRAWL_UA)"

# One polite fetch of the static HTML first (crawl_transport.py: user agent, pacing, robots.txt on every redirect). It
# decides whether Lighthouse may open the page at all, and gives the media counts printed at the end.
MEDIA=$("$PY" - "$KIT_HOME" "$URL" <<'PY'
import re, sys
import urllib.request
sys.path.insert(0, sys.argv[1])
import crawl_transport as tx
try:
    r = tx.opener().open(urllib.request.Request(sys.argv[2], headers=dict(tx.HDRS)), timeout=20)
    h = tx.decompress(r.read(4_000_000), r.headers).decode("utf-8", "replace")
except tx.RobotsDisallowed as e:
    print(e.reason); sys.exit(3)
except Exception as e:
    print(f"  static HTML not read ({type(e).__name__}): media not counted"); sys.exit(0)
n = lambda p: len(re.findall(p, h, re.I))
print(f"  <video> tags: {n('<video')}   autoplay refs: {n('autoplay')}")
print(f"  <img> total:  {n('<img')}   loading=lazy: {n('loading=.?lazy')}")
PY
)
_rc=$?
forbidden() {  # $1=why -> every tier asked for says ROBOTS_DISALLOWED, never a score; ends the script
  local tiers="$PROFILE"; [ "$PROFILE" = all ] && tiers="mobile-3g mobile-4g desktop"
  for p in $tiers; do "$PY" "$KIT_HOME/lh-summary.py" "$OUTDIR/$SLUG-$p.json" --not-measured ROBOTS_DISALLOWED "$1"; done
  echo "NOT MEASURED: $1 (no Lighthouse result is kept; this is not a score of 0)"
  exit 3
}
[ "$_rc" = 3 ] && forbidden "$MEDIA"

run_profile() {  # $1=profile [$2=--detail] -> writes the summary $OUTDIR/$SLUG-$1.json
  local prof="$1"
  local json="$OUTDIR/${SLUG}-${prof}.json"
  local args=() ua="$UA_PHONE"
  case "$prof" in
    desktop)   args=(--preset=desktop); ua="$UA_DESK" ;;
    mobile-3g) args=(--throttling-method=simulate --throttling.rttMs=400 --throttling.throughputKbps=400
                     --throttling.cpuSlowdownMultiplier=4 --throttling.requestLatencyMs=1600
                     --throttling.downloadThroughputKbps=400 --throttling.uploadThroughputKbps=400) ;;
    mobile-4g) args=() ;;   # Lighthouse default = mobile + Slow 4G
  esac
  local det=(); [ "${2:-}" = "--detail" ] && det=(--detail "$prof")
  # The phone tier also reports Lighthouse's accessibility audits (axe-core, gathered after the trace of the page load,
  # so the performance numbers are untouched) in the SAME run; lh-summary.py keeps them as a11y_audits. LH_A11Y=0 turns
  # it off.
  local cats=performance; [ "$prof" = mobile-4g ] && [ "${LH_A11Y:-1}" != 0 ] && cats=performance,accessibility
  # browser-guard.js starts Chrome and runs Lighthouse in it: no navigation to a page robots.txt forbids (a script or
  # meta redirect too), no beacons, no form sends. When the page leads to a forbidden address there is no report (exit 4).
  timeout --kill-after=20 "$T_TIER" "$NODE" "$KIT_HOME/browser-guard.js" lighthouse "$URL" "${LH[@]}" \
    --only-categories="$cats" --output=json --output-path=stdout --quiet --skip-audits="$SKIP" --emulatedUserAgent="$ua" \
    "${args[@]}" 2>> "$OUTDIR/.lighthouse-stderr.log" | "$PY" "$KIT_HOME/lh-summary.py" "$json" "${det[@]}"
  [ "${PIPESTATUS[0]}" = 4 ] && forbidden "$(tail -n 1 "$OUTDIR/.lighthouse-stderr.log"), where this page leads"
  return 0
}

if [ "$PROFILE" = all ]; then
  for p in mobile-3g mobile-4g desktop; do echo "[$p] running..." >&2; run_profile "$p"; done
  echo "=== COMPARISON — $URL ==="
  "$PY" - "$OUTDIR" "$SLUG" <<'PY'
import json,sys
outdir,slug=sys.argv[1],sys.argv[2]
rows=[('Mobile Slow-3G','mobile-3g'),('Mobile Slow-4G','mobile-4g'),('Desktop / WiFi','desktop')]
_max_tbt=0
for lbl,p in rows:
    try:
        d=json.load(open(f"{outdir}/{slug}-{p}.json"));a=d['audits']
        _cls=a.get('cumulative-layout-shift',{}).get('displayValue','?')
        _flag=' <-- CLS FAILS (>0.1)' if (a.get('cumulative-layout-shift',{}).get('numericValue') or 0)>0.1 else ''
        _sc=(d.get('categories',{}).get('performance',{}) or {}).get('score')
        if _sc is None:
            _code=(d.get('runtimeError') or {}).get('code') or 'no score'
            print(f"{lbl:20} BLOCKED ({_code}) — Lighthouse could not load the page (WAF/bot protection, crash). "
                  f"NOT a score of 0; this tier is UNMEASURED."); continue
        print(f"{lbl:20} score={round(d['categories']['performance']['score']*100):>3}  LCP={a['largest-contentful-paint']['displayValue']:>8}  FCP={a['first-contentful-paint']['displayValue']:>7}  TBT={a['total-blocking-time']['displayValue']:>9}  CLS={_cls:>6}{_flag}")
        _max_tbt=max(_max_tbt, a.get('total-blocking-time',{}).get('numericValue') or 0)
    except Exception as e: print(lbl,'ERR',e)
print("\nTargets: LCP<2.5s  FCP<1.8s  TBT<200ms  CLS<0.1")
# TBT ATTRIBUTION (a client site, 2026-08-01): TBT 1,210ms shipped next to "2 lazy images" — the cause
# of high TBT is JAVASCRIPT EXECUTION (framework hydration, unused bundles), never images. Say so
# whenever TBT blows the target so the media summary cannot misattribute it.
try:
    _tbt_ms = _max_tbt
    if _tbt_ms > 600:
        print(f"NOTE: TBT {_tbt_ms:.0f}ms is the dominant mobile defect — caused by JavaScript")
        print("      execution (hydration / unused bundles: run 'perf-audit.sh <url> mobile-4g' for the")
        print("      single-tier levers and opportunities), NOT by images or lazy-loading.")
except Exception:
    pass
PY
else
  run_profile "$PROFILE" --detail
fi

echo; echo "=== Media / lazy-load (static HTML) ==="
echo "$MEDIA"
echo "  (LCP guidance comes from the audit data of a single-tier run: see 'LCP lazy-loaded?' there.)"
