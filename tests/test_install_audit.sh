#!/usr/bin/env bash
# Smoke test for the one-command layer: ./install.sh twice (fresh, then a fast no-op re-run), ./doctor.sh, then ./audit.sh on a local synthetic site
# (tests/fixtures/smoke-site, served by tests/fixtures/smoke_server.py on loopback addresses).
#   A  127.0.0.1  plain site. About links to /history-missing.html, which does not exist (the planted 404).
#   B  127.0.0.2  robots.txt disallows /members.html: it must be listed as not checked, never as broken.
#   C  127.0.0.3  /staff.html answers 403: the report must say PARTIAL and list it as not checked.
#   D  127.0.0.4  nothing listens: exit 4, and report.md still says PARTIAL on its first line.
#   E  127.0.0.5  robots.txt answers 503 on every try: exit 4, "not audited", no finding.
#   G  127.0.0.7  every address answers 403, with --csr: exit 4, "not audited", no finding and no pass.
#   F  127.0.0.6  robots.txt forbids everything: exit 4, "not audited", and the block on Google is a critical finding.
#
#   bash tests/test_install_audit.sh            (inside the test container, or after ./install.sh)
#   SKIP_INSTALL=1 bash tests/test_install_audit.sh          (already installed: doctor + cases only)
#   SKIP_INSTALL_CHECK=1 bash tests/test_install_audit.sh
#   CASES="A C" bash tests/test_install_audit.sh            (only these cases; default "A B C D E F G args")
# Env: AUDIT_TIMEOUT (default 1500 here). Exit 0 = every assertion passed.
set -u
KIT_HOME="${KIT_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
export KIT_HOME
FIX="$KIT_HOME/tests/fixtures/smoke-site"
TOUT="$KIT_HOME/tests/_out/install-audit"; mkdir -p "$TOUT"
export AUDIT_TIMEOUT="${AUDIT_TIMEOUT:-1500}"
CASES="${CASES:-A B C D E F G args}"
want(){ [[ " $CASES " == *" $1 "* ]]; }
RDIR="${REPORTS_DIR:-$KIT_HOME/reports}"
PY="${PY:-python3}"
FAILS=0; SRV=""
check(){ if eval "$2"; then echo "  PASS  $1"; else echo "  FAIL  $1"; FAILS=$((FAILS+1)); fi; }
stop_server(){ [ -n "$SRV" ] && { kill "$SRV" 2>"$TOUT/kill.err"; wait "$SRV" 2>"$TOUT/kill.err"; }; SRV=""; }
trap stop_server EXIT
free_port(){ "$PY" -c 'import socket,sys; s=socket.socket(); s.bind((sys.argv[1], 0)); print(s.getsockname()[1]); s.close()' "$1"; }
start_server(){ # start_server <host> <port> [server args]
  local h="$1" p="$2"; shift 2
  "$PY" "$KIT_HOME/tests/fixtures/smoke_server.py" "$FIX" "$h" "$p" "$@" > "$TOUT/server-$h.log" 2>&1 &
  SRV=$!
  for _ in $(seq 1 50); do
    "$PY" -c "import urllib.request,sys; 
try: urllib.request.urlopen(sys.argv[1], timeout=1)
except urllib.error.HTTPError: pass" "http://$h:$p/" 2>"$TOUT/probe.err" && return 0
    sleep 0.2
  done
  echo "FAIL: test server on $h:$p did not start"; return 1
}
run_audit(){ # run_audit <case> <url> [audit.sh option] -> sets RC, OUTF
  OUTF="$TOUT/audit-$1.out"
  bash "$KIT_HOME/audit.sh" "$2" --name "Smoke Test Site" ${3:+"$3"} > "$OUTF" 2>&1; RC=$?
  echo "  ($1: audit.sh exit $RC; output in $OUTF)"
}
# md_section <md> <path>: prints where <path> is listed: "notchecked", "broken" or nothing
md_where='
import re, sys
md = open(sys.argv[1], encoding="utf-8").read(); path = sys.argv[2]; where = set(); sec = ""
for line in md.splitlines():
    if line.startswith("#"): sec = line.lower()
    if path not in line: continue
    low = line.lower()
    if "could not check" in sec or "not measured" in low or "refused" in low or "robots" in low: where.add("notchecked")
    if re.search(r"\b404\b|broken|not there", low + " " + sec): where.add("broken")
print(" ".join(sorted(where)))'

# op_leak <rules.json> <file>...: fails when the name of an operator-only rule that found something is in a client file
op_leak='
import json, sys, html
ops = [r["name"] for r in json.load(open(sys.argv[1]))["rules"] if r["audience"] == "operator" and r["status"] in ("fail", "warn")]
text = "\n".join(html.unescape(open(f, encoding="utf-8").read()) for f in sys.argv[2:])
bad = [n for n in ops if n in text]
print("operator rules that found something:", len(ops), "leaked:", bad)
sys.exit(1 if bad or not ops else 0)'

# Install steps. SKIP_INSTALL=1 skips steps 1-2 (an already installed kit); SKIP_INSTALL_CHECK=1 skips all three.
# Chrome must come from $KIT_HOME/.chrome when no Chrome is on PATH (the test container) or KIT_LOCAL_CHROME=1.
if [ "${SKIP_INSTALL_CHECK:-0}" != 1 ]; then
  WANT_LOCAL=0
  if [ "${KIT_LOCAL_CHROME:-0}" = 1 ] || { [ -z "${CHROME_BIN:-}" ] && ! command -v google-chrome google-chrome-stable chromium chromium-browser >"$TOUT/which.out" 2>&1; }; then WANT_LOCAL=1; fi
  if [ "${SKIP_INSTALL:-0}" != 1 ]; then
    echo "== step 1: ./install.sh (fresh)"
    bash "$KIT_HOME/install.sh" > "$TOUT/install-1.out" 2>&1; RC=$?
    tail -25 "$TOUT/install-1.out"
    check "install 1: exit 0 (got $RC)"            '[ "$RC" -eq 0 ]'
    check "install 1: SELF-CHECK OK"               'grep -q "^SELF-CHECK OK" "$TOUT/install-1.out"'
    check "install 1: never calls sudo or apt"     '! grep -qE "^(Reading package lists|NOTICE: --system)" "$TOUT/install-1.out"'
    if [ "$WANT_LOCAL" = 1 ]; then
      check "install 1: Chrome from \$KIT_HOME/.chrome" 'case "$(head -1 "${KIT_WORK:-$KIT_HOME/work}/chrome-bin")" in "$KIT_HOME"/.chrome/*) true ;; *) false ;; esac'
    fi
    echo "== step 2: ./install.sh again (must skip downloads, < 30 s)"
    T0=$(date +%s)
    bash "$KIT_HOME/install.sh" > "$TOUT/install-2.out" 2>&1; RC=$?
    DT=$(( $(date +%s) - T0 ))
    grep -E "skip|using system" "$TOUT/install-2.out"
    echo "  (second run took ${DT} s)"
    check "install 2: exit 0 (got $RC)"            '[ "$RC" -eq 0 ]'
    check "install 2: already-present skips"       'grep -q "already present" "$TOUT/install-2.out" && ! grep -qE "^downloading|^added [0-9]+ package|^no Chrome on PATH" "$TOUT/install-2.out"'
    check "install 2: took < 30 s (${DT} s)"       '[ "$DT" -lt 30 ]'
  fi
  echo "== step 3: ./doctor.sh"
  bash "$KIT_HOME/doctor.sh" > "$TOUT/doctor.out" 2>&1; RC=$?
  cat "$TOUT/doctor.out"
  check "doctor: exit 0 (got $RC)"                 '[ "$RC" -eq 0 ]'
  [ "$RC" -eq 0 ] || { echo "FAIL: doctor self-check; not running the audit cases"; exit 1; }
fi

if want A; then
echo "== case A: plain site (planted 404)"
P=$(free_port 127.0.0.1); start_server 127.0.0.1 "$P" || exit 1
run_audit A "http://127.0.0.1:$P/"; stop_server
R="$RDIR/127.0.0.1"
cat "$OUTF" | sed -n '/AUDIT SUMMARY/,$p'
check "A: exit 0 or 6 (got $RC)"                 '[ "$RC" -eq 0 ] || [ "$RC" -eq 6 ]'
check "A: site-audit.html exists"                '[ -s "$R/site-audit.html" ]'
check "A: report.md exists"                      '[ -s "$R/report.md" ]'
check "A: report.pdf exists and is a PDF"        '[ -s "$R/report.pdf" ] && head -c 5 "$R/report.pdf" | grep -q "%PDF-"'
check "A: findings.json is valid JSON"           '"$PY" -c "import json,sys; json.load(open(sys.argv[1]))" "$R/findings.json"'
check "A: run.log exists"                        '[ -s "$R/run.log" ]'
check "A: report.md names the planted 404"       'grep -q "history-missing" "$R/report.md"'
check "A: PARTIAL first line iff exit 6"         'if [ "$RC" -eq 6 ]; then head -1 "$R/report.md" | grep -q "^# PARTIAL REPORT: "; else ! grep -q "PARTIAL" "$R/report.md"; fi'
check "A: polite crawl settings line printed"    'grep -q "^Crawling up to 500 pages, 2 at a time, 1 s apart, obeying robots.txt, user agent GrokBot-SiteAudit (+https://github.com/PensacolaSeoCompany/site-audit-kit)$" "$OUTF"'
check "A: summary with pages and NOT MEASURED"   'grep -qE "pages: +[1-9][0-9]* crawled" "$OUTF" && grep -q "NOT MEASURED" "$OUTF"'
check "A: disclaimer printed"                    'grep -q "^I didn.t change anything on your site.$" "$OUTF" && grep -q "^It doesn.t guarantee rankings or traffic.$" "$OUTF"'
check "A: the Technical checklist is in both reports" 'grep -q "Technical checklist" "$R/site-audit.html" && grep -q "^## Technical checklist" "$R/report.md"'
check "A: the rule catalog ran on the render and Lighthouse" '[ "$("$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); i=d.get(\"inputs\") or {}; print(d.get(\"run_status\"), bool(i.get(\"render\")), bool(i.get(\"lighthouse\")))" "${CASES_DIR:-${KIT_WORK:-$KIT_HOME/work}/cases}/127-0-0-1/rules.json")" = "ok True True" ]'
check "A: no operator rule in findings.json or the reports" '"$PY" -c "$op_leak" "${CASES_DIR:-${KIT_WORK:-$KIT_HOME/work}/cases}/127-0-0-1/rules.json" "$R/findings.json" "$R/report.md" "$R/site-audit.html"'
check "A: disclaimer in report.md"               'grep -q "I didn.t change anything on your site." "$R/report.md"'
fi

if want B; then
echo "== case B: robots.txt disallows /members.html"
P=$(free_port 127.0.0.2); start_server 127.0.0.2 "$P" --disallow /members.html || exit 1
SKIP_PERF=1 run_audit B "http://127.0.0.2:$P/"; stop_server
R="$RDIR/127.0.0.2"; W=$("$PY" -c "$md_where" "$R/report.md" members.html 2>"$TOUT/where.err")
echo "  (members.html listed as: ${W:-not listed})"
check "B: report.md written (exit $RC)"          '[ -s "$R/report.md" ]'
check "B: members.html listed as not checked"    '[[ " $W " == *" notchecked "* ]]'
check "B: members.html not listed as broken"     '[[ " $W " != *" broken "* ]]'
fi

if want C; then
echo "== case C: /staff.html answers 403"
P=$(free_port 127.0.0.3); start_server 127.0.0.3 "$P" --forbid /staff.html || exit 1
SKIP_PERF=1 run_audit C "http://127.0.0.3:$P/"; stop_server
R="$RDIR/127.0.0.3"; W=$("$PY" -c "$md_where" "$R/report.md" staff.html 2>"$TOUT/where.err")
echo "  (staff.html listed as: ${W:-not listed}; first line: $(head -1 "$R/report.md"))"
check "C: exit 6 (partial) (got $RC)"            '[ "$RC" -eq 6 ]'
check "C: report.md first line is PARTIAL"       'head -1 "$R/report.md" | grep -q "^# PARTIAL REPORT: "'
check "C: summary block says PARTIAL"            'grep -q "Audit summary: PARTIAL" "$R/report.md"'
check "C: staff.html listed as not checked"      '[[ " $W " == *" notchecked "* ]]'
check "C: staff.html not listed as broken"       '[[ " $W " != *" broken "* ]]'
check "C: stdout says PARTIAL"                   'grep -q "^RESULT: *PARTIAL" "$OUTF"'
fi

if want D; then
echo "== case D: nothing listens (crawl fails)"
P=$(free_port 127.0.0.4)
AUDIT_TIMEOUT=300 run_audit D "http://127.0.0.4:$P/"
R="$RDIR/127.0.0.4"
check "D: exit 4 (got $RC)"                      '[ "$RC" -eq 4 ]'
check "D: report.md first line is PARTIAL"       'head -1 "$R/report.md" | grep -q "^# PARTIAL REPORT: "'
check "D: stdout says CRAWL FAILED and PARTIAL"  'grep -q "CRAWL FAILED" "$OUTF" && grep -q "^RESULT: PARTIAL" "$OUTF"'
check "D: disclaimer printed on failure"         'grep -q "^I didn.t change anything on your site.$" "$OUTF"'
fi

if want E; then
echo "== case E: robots.txt answers 503 on every try: not audited, and not a finding (about 1 minute)"
P=$(free_port 127.0.0.5); start_server 127.0.0.5 "$P" --robots-status 503 || exit 1
run_audit E "http://127.0.0.5:$P/"; stop_server
R="$RDIR/127.0.0.5"
check "E: exit 4 (got $RC)"                      '[ "$RC" -eq 4 ]'
check "E: stdout says the site was not audited"  'grep -q "SITE NOT AUDITED: .*robots.txt answered 503, 503, 503 on every try" "$OUTF"'
check "E: stdout and report print the rules why" 'grep -q "rule catalog: the crawl read no page" "$OUTF" && grep -q "Rule catalog: the crawl read no page" "$R/report.md"'
check "E: report.md says it and what to check"   'head -1 "$R/report.md" | grep -q "^# PARTIAL REPORT: the site was not audited" && grep -q "Search Console" "$R/report.md"'
check "E: no finding about the site"             '"$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); print(d[\"findings\"]); sys.exit(1 if d[\"findings\"] else 0)" "$R/findings.json"'
fi

if want F; then
echo "== case F: robots.txt forbids the whole site to everyone: not audited, and Google being kept out is critical"
P=$(free_port 127.0.0.6); start_server 127.0.0.6 "$P" --disallow / || exit 1
run_audit F "http://127.0.0.6:$P/"; stop_server
R="$RDIR/127.0.0.6"
check "F: exit 4 (got $RC)"                      '[ "$RC" -eq 4 ]'
check "F: says the site was not audited"         'grep -q "SITE NOT AUDITED: .*asks this audit to stay out" "$OUTF" && head -1 "$R/report.md" | grep -q "asks this audit to stay out"'
check "F: the block on Google is critical"       '"$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if [(f.get(\"rule_id\"), f[\"severity\"]) for f in d[\"findings\"]] == [(\"cr-robots-blocked-page\", \"critical\")] else 1)" "$R/findings.json" && grep -q "^### \[CRITICAL\]" "$R/report.md"'
fi

if want G; then
echo "== case G: every address answers 403, and --csr is given: nothing was read, so nothing is found and nothing passes"
P=$(free_port 127.0.0.7); start_server 127.0.0.7 "$P" --forbid-all || exit 1
run_audit G "http://127.0.0.7:$P/" --csr; stop_server
R="$RDIR/127.0.0.7"
check "G: exit 4 (got $RC)"                      '[ "$RC" -eq 4 ]'
check "G: says the site was not audited"         'grep -q "SITE NOT AUDITED: .*no page could be read.*403" "$OUTF" && head -1 "$R/report.md" | grep -q "was not audited"'
check "G: no finding in findings.json"           '"$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); print(d[\"findings\"]); sys.exit(1 if d[\"findings\"] else 0)" "$R/findings.json"'
check "G: no check ran and no report page"       '! grep -q "\[2\] Standing checks" "$R/run.log" && [ ! -e "$R/site-audit.html" ]'
fi

if want args; then
echo "== bad arguments"
bash "$KIT_HOME/audit.sh" not-a-url > "$TOUT/audit-badargs.out" 2>&1; RC=$?
check "bad args exit 2 (got $RC)"                '[ "$RC" -eq 2 ]'
fi

echo
if [ "$FAILS" -eq 0 ]; then echo "SMOKE TEST OK"; exit 0; fi
echo "SMOKE TEST FAILED: $FAILS assertion(s)"; exit 1
