#!/usr/bin/env python3
"""session-title-check.py — IN-SESSION <title> persistence probe (CDP, one page context).

Drives ONE headless Chrome page target over the DevTools Protocol. After the FIRST goto,
every subsequent hop is performed by CLICKING a real in-page anchor (or by History
back/forward) — never by issuing a new goto. That is the only way to observe a client-side
router failing to update document.title, a defect a BFS crawler cannot see by construction.

Per hop it records: URL before, how it navigated, URL after, document.title read EARLY
(right after the click settles) and LATE (after an extra settle delay), og:title, first H1.
EARLY vs LATE distinguishes "never updates" from "updates late".

Usage: $PY session-title-check.py <plan.json> <out.json>     (PY = the kit's .venv python)
Chrome: CHROME_BIN, else the kit's recorded or local Chrome, else one on PATH (kit_env.py).
The throwaway Chrome profile lives under $KIT_WORK (default <kit>/work) and is removed at the end.
plan.json = {"start": "<url>", "hops": [ {...}, ... ], "label": "..."}
READ-ONLY: GET/HEAD only. It clicks ANCHORS (<a href>) and uses history back/forward; a "click"
selector that is not an <a href> (a button, a submit, a form control) is refused, so no form is
submitted and nothing is POSTed. It never types into a field or logs in.
What the page itself sends is put to browser_guard.py for the page's own session only: there is no second pause for
the whole browser, and frames of other sites are not watched, so a beacon or a form such a frame sends goes out.
Chrome is ended by killing it (a Chrome asked to close sends what it was holding), then its temp folder is removed;
the same when the tool is told to stop (SIGTERM, SIGHUP, Ctrl-C). Its profile under $KIT_WORK stays after SIGTERM
and SIGHUP; after Ctrl-C it is removed, as at an ordinary end, once the tool has reached the page (before that it
stays). If the tool is killed outright, Linux kills its Chrome a moment later; on another system, and on Linux when
Chrome is started through a set-user-ID launcher (a snap-packaged Chromium, for example: Linux drops the
parent-death signal there), that Chrome stays up with no guard until someone ends it.
Polite (crawl_transport.py): the browser sends the kit's user agent; the start page and every link's address are
checked against robots.txt first (a forbidden link is not clicked, its hop says refused) and wait their turn.
hop kinds: {"click": "<css selector of an <a href>>"} | {"click_text": "<substring of link text>"}
           | {"click_href": "<substring of an href>"} | {"back": true} | {"forward": true}
"""
import json, os, re, subprocess, sys, time, socket, shutil, tempfile
import websocket  # websocket-client
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit_env
import crawl_transport as _tx   # polite layer: bot user agent, pacing, robots.txt
import browser_guard            # what a page may open and send in the browser

KIT_WORK = str(kit_env.KIT_WORK)
CHROME = kit_env.chrome_bin()
UA = _tx.UA
# Chrome's own debugging address on this machine: no proxy, no pacing, no robots.txt
_LOCAL = urllib.request.OpenerDirector()
for _h in (urllib.request.HTTPHandler(), urllib.request.HTTPErrorProcessor(), urllib.request.HTTPDefaultErrorHandler()):
    _LOCAL.add_handler(_h)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=45, max_size=100 * 1024 * 1024)
        self.i = 0
        self.guard = None              # browser_guard.Guard of the session (robots.txt, read-only)
        self.main = None               # the page's own frame
        self.refused = []              # addresses robots.txt forbids that a redirect or a script led to: never opened

    def watch(self, url):
        self.guard = browser_guard.Guard(url)
        self.main = self.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
        for method, params in browser_guard.WATCH[:-1]:     # without the last: frames in other processes are left alone
            self.send(method, params)

    def decide(self, p):
        q = p.get("request") or {}
        no = self.guard.decide(q.get("url") or "", q.get("method"), p.get("resourceType"), p.get("frameId") == self.main)
        if no == "robots" and self.guard.refused:
            self.refused.append(self.guard.refused)
        self.guard.refused = None
        self.i += 1
        self.ws.send(json.dumps({"id": self.i, "method": "Fetch.failRequest" if no else "Fetch.continueRequest",
                                 "params": {"requestId": p.get("requestId"), **({"errorReason": "Aborted"} if no else {})}}))

    def send(self, method, params=None, timeout=45):
        self.i += 1
        mid = self.i
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.ws.settimeout(max(1, deadline - time.time()))
            try:
                msg = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if msg.get("method") == "Fetch.requestPaused":
                self.decide(msg.get("params") or {})
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
        raise TimeoutError(method)

    def ev(self, expr, timeout=45):
        r = self.send("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True, "awaitPromise": True},
                      timeout=timeout)
        if r.get("exceptionDetails"):
            return {"__error__": str(r["exceptionDetails"].get("text"))}
        return r.get("result", {}).get("value")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


PROBE = """(() => {
  const og = document.querySelector('meta[property="og:title"]');
  const h1 = document.querySelector('h1');
  return {
    url: location.href,
    title: document.title,
    title_tag: (document.querySelector('title') ? document.querySelector('title').textContent : null),
    og_title: og ? og.getAttribute('content') : null,
    h1: h1 ? h1.textContent.trim().slice(0,160) : null,
    ready: document.readyState,
    history_len: history.length
  };
})()"""


def probe(c):
    return c.ev(PROBE)


def settle(c, extra=0.0):
    """Wait for readyState complete + a quiet period of no new fetch/XHR."""
    t0 = time.time()
    while time.time() - t0 < 20:
        try:
            if c.ev("document.readyState") == "complete":
                break
        except Exception:
            pass
        time.sleep(0.25)
    time.sleep(1.2)  # baseline settle
    if extra:
        time.sleep(extra)


# how each click hop finds its link: a JavaScript expression -> the <a href> element, or null / undefined
FIND = {
    "click": "document.querySelector(%s)",
    "click_text": "[...document.querySelectorAll('a[href]')].find(a => "
                  "(a.textContent || '').trim().toLowerCase().includes(%s.toLowerCase()))",
    "click_href": "[...document.querySelectorAll('a[href]')].find(a => (a.getAttribute('href') || '').includes(%s))",
}


def click(c, kind, value):
    """Click the link a hop names -> {found, href} (or refused with the reason). Two steps: read the link's address,
    ask robots.txt, then click (browser_guard makes the page load wait its turn)."""
    find = FIND[kind] % json.dumps(value)
    got = c.ev("(()=>{const e=" + find + ";"
               "if(!e)return {found:false,sample:[...document.querySelectorAll('a[href]')].slice(0,40)"
               ".map(a=>(a.textContent||'').trim().slice(0,40)+' -> '+a.getAttribute('href'))};"
               "if(e.tagName!=='A'||!e.hasAttribute('href'))return {found:false,refused:'not an <a href> (read-only: links only)'};"
               "return {found:true,href:e.getAttribute('href'),to:e.href};})()")
    if not isinstance(got, dict) or not got.get("found"):
        return got
    to = got.pop("to", "") or ""
    if to.startswith(("http://", "https://")):
        if not _tx.allowed(to):
            return {"found": True, "href": got["href"], "refused": "robots.txt disallows this address; not clicked"}
    c.ev("(()=>{const e=" + find + ";if(e){e.scrollIntoView();e.click();}})()")
    return got


def main():
    plan = json.load(open(sys.argv[1]))
    outpath = sys.argv[2]
    try:
        _tx.before_request(plan["start"])
    except _tx.RobotsDisallowed:
        json.dump({"meta": {"label": plan.get("label"), "start": plan["start"], "status": "not_measured",
                            "why": "robots.txt disallows the start page; not opened"}, "rows": []},
                  open(outpath, "w"), indent=2)
        sys.exit(f"NOT MEASURED: robots.txt disallows {plan['start']}")
    port = free_port()
    if not CHROME:
        sys.exit("FATAL: no Chrome found. Install google-chrome or chromium, or set CHROME_BIN.")
    os.makedirs(KIT_WORK, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="cdp-title-", dir=KIT_WORK)
    chrome_tmp, chrome_env = browser_guard.chrome_tmp()
    proc = subprocess.Popen(
        [CHROME, "--headless=new", f"--remote-debugging-port={port}",
         f"--user-data-dir={profile}", "--no-sandbox", "--disable-gpu",
         "--disable-dev-shm-usage", "--window-size=1400,2000", "--remote-allow-origins=*",
         f"--user-agent={UA}", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=chrome_env, start_new_session=True,
        preexec_fn=browser_guard.die_with_parent)          # Linux: killed with this tool, however the tool ends
    # in a session of its own, a signal to this tool's process group does not reach Chrome: told to stop, the tool
    # kills its Chrome itself, before it goes
    browser_guard.own_chrome(proc, chrome_tmp)

    ws_url = None
    for _ in range(80):
        try:
            j = json.load(_LOCAL.open(f"http://127.0.0.1:{port}/json/list", timeout=2))
            pages = [t for t in j if t["type"] == "page"]
            if pages:
                ws_url = pages[0]["webSocketDebuggerUrl"]
                break
        except Exception:
            pass
        time.sleep(0.25)
    if not ws_url:
        print("FATAL: chrome did not expose a page target", file=sys.stderr)
        browser_guard.end_chrome(proc, 10, tmp=chrome_tmp)
        shutil.rmtree(profile, ignore_errors=True)
        sys.exit(9)

    c = CDP(ws_url)
    rows = []
    meta = {"label": plan.get("label"), "start": plan["start"], "chrome": CHROME,
            "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        c.send("Page.enable"); c.send("Runtime.enable"); c.send("Network.enable")
        c.watch(plan["start"])
        # HOP 0 — the only goto in the whole session.
        c.send("Page.navigate", {"url": plan["start"]}, timeout=60)
        settle(c)
        p_early = probe(c)
        time.sleep(3.0)
        p_late = probe(c)
        rows.append({"hop": 0, "how": "goto (session start)", "target": plan["start"],
                     "url_before": None, "early": p_early, "late": p_late})

        for n, hop in enumerate(plan["hops"], start=1):
            before = probe(c)
            how = None
            ok = None
            kind = next((k for k in FIND if k in hop), None)
            if kind:
                how = f"{kind}: {hop[kind]}"
                ok = click(c, kind, hop[kind])
            elif hop.get("back"):
                how = "history.back()"
                c.ev("history.back()")
                ok = {"found": True}
            elif hop.get("forward"):
                how = "history.forward()"
                c.ev("history.forward()")
                ok = {"found": True}
            else:
                how = "UNKNOWN"; ok = {"found": False}

            settle(c)
            p_early = probe(c)
            time.sleep(3.0)
            p_late = probe(c)
            rows.append({"hop": n, "how": how, "click_result": ok,
                         "url_before": before.get("url") if isinstance(before, dict) else None,
                         "title_before": before.get("title") if isinstance(before, dict) else None,
                         "early": p_early, "late": p_late})
            print(f"hop {n}: {how} -> {p_late.get('url') if isinstance(p_late,dict) else p_late} "
                  f"| title={p_late.get('title') if isinstance(p_late,dict) else '?'}", flush=True)
    finally:
        # killed first: a closing Chrome sends the writes it was holding for the guard; then the temp folder it used
        browser_guard.end_chrome(proc, 10, tmp=chrome_tmp)
        c.close()
        shutil.rmtree(profile, ignore_errors=True)
        _tx.mark(plan["start"])

    if c.refused:
        meta["robots_refused"] = sorted(set(c.refused))
    json.dump({"meta": meta, "rows": rows}, open(outpath, "w"), indent=2)
    print(f"WROTE {outpath} ({len(rows)} hops)")


if __name__ == "__main__":
    main()
