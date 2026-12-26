#!/usr/bin/env python3
"""browser_guard.py: what a page may do in the kit's browser. ONE policy for every stage that opens a page in Chrome.
READ-ONLY: this module opens nothing itself; it answers "may this request go out?".

robots.txt
  - The page itself: every navigation (the first load, a redirect, a script, a meta refresh) is checked; an address
    robots.txt forbids is cancelled, kept in Guard.refused, and the caller must not use the page (not measured).
    Each navigation after the first also waits its turn (crawl_transport's pacer).
  - Frames on the page's own host are checked the same way; a forbidden one stays empty and the page is still judged.
    Frames of other sites, and the files a page loads (scripts, styles, images, data), are part of the page.
Writing
  - Always cancelled, to every host: beacons (navigator.sendBeacon, <a ping>, policy reports), forms that send
    themselves (a page or frame request that is not GET or HEAD), and PUT, PATCH, DELETE.
  - A POST made by the page's own script with fetch or XMLHttpRequest while it LOADS goes out: many sites read their
    content that way (GraphQL, WordPress admin-ajax.php), and a render without it would show a broken page and give
    false findings. No kit stage makes such a request itself.
  - After a stage has CLICKED something (Guard.clicked), every request that is not GET, HEAD or OPTIONS is cancelled.
Cancelled requests fail with net::ERR_ABORTED, which no check counts as a fault of the page.
Closing
  - Chrome lets go of a request it holds for the guard when the page's session ends (a tab that is closed, a frame
    that is removed, Browser.close), and a beacon or a keepalive request outlives its page. So the same requests are
    paused a second time for the whole browser (ROOT_WATCH, a session that stays until Chrome is gone), and Chrome is
    ended by killing its process (end_chrome), never by asking it to close: a held request dies with it.

How it is applied: Chrome is set up with WATCH, pauses the requests of PATTERNS, and the stage asks decide(). render-check.py
and session-title-check.py call it directly; the Node stages use browser-guard.js, which asks over a pipe (run_node,
or `browser_guard.py serve <url>` when the Node tool was started by hand).
"""
import json
import os
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crawl_transport as _tx  # noqa: E402

# The only request types that can open a page or send something; pictures, styles, scripts and fonts are always GET.
PATTERNS = [{"urlPattern": "*", "resourceType": t, "requestStage": "Request"}
            for t in ("Document", "XHR", "Fetch", "Ping", "CSPViolationReport")]
READS = ("GET", "HEAD", "OPTIONS")
# A page may also send while it is being closed, when Chrome no longer asks: this runs before the page's own code and
# empties its three ways of sending at that moment (a page that is leaving shows nothing any more).
LEAVING_JS = """addEventListener('pagehide', () => {
  Navigator.prototype.sendBeacon = () => true;
  window.fetch = () => new Promise(() => {});
  XMLHttpRequest.prototype.send = () => {};
}, {capture: true});"""
# what every page session is set to, frames of other sites included
WATCH = (("Page.enable", {}), ("Page.addScriptToEvaluateOnNewDocument", {"source": LEAVING_JS}),
         ("Fetch.enable", {"patterns": PATTERNS}),
         ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True,
                                   "filter": [{"type": "iframe"}]}))


# what the browser's own session is set to, before the first page loads: it sees the requests of every tab, frame and
# worker, and it still holds them when a page's session is gone
ROOT_WATCH = (("Fetch.enable", {"patterns": PATTERNS}),)


def end_chrome(proc, wait=15):
    """End a Chrome this process started (a subprocess.Popen): SIGKILL, not Browser.close. Its own processes end with it."""
    if proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        pass


def bare_host(u):
    """The host of an address, www. dropped."""
    from urllib.parse import urlparse
    try:
        h = (urlparse(u or "").hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def robots_why(url):
    if _tx.robots(url).state == "unreachable":
        return f"the robots.txt of {bare_host(url)} could not be read, so {url} is not opened"
    return f"robots.txt disallows {url}"


class Guard:
    """The state of one open page. paced=True: the caller has already waited for the first load's turn.
    pace=False: later navigations do not wait (Lighthouse times the page's redirects)."""

    def __init__(self, url, paced=True, pace=True):
        self.url, self.first, self.pace = url, paced, pace
        self.refused = None      # the address the page itself led to that robots.txt forbids
        self.clicked = False
        self.writes = 0          # requests cancelled because they send something

    def decide(self, url, method="GET", kind="Document", main=False):
        """-> '' (let it go) or why it is cancelled: 'robots' or 'write'."""
        method = (method or "GET").upper()
        if method not in READS and (self.clicked or method != "POST" or kind not in ("XHR", "Fetch")):
            self.writes += 1
            return "write"
        if kind != "Document" or not url.lower().startswith(("http://", "https://")):
            return ""
        if main:
            first, self.first = self.first, False
            if not _tx.allowed(url):
                self.refused = url
                return "robots"
            if self.pace and not first:
                _tx.pacer(url).wait()
            return ""
        return "robots" if bare_host(url) == bare_host(self.url) and not _tx.allowed(url) else ""

    def why(self):
        return robots_why(self.refused) if self.refused else ""


def serve(url, rd, wr):
    """Answer browser-guard.js: one JSON object a line in, one out, until the pipe closes. Fails closed: the Node side
    cancels what it gets no answer for."""
    g = Guard(url)

    def say(d):
        wr.write((json.dumps(d) + "\n").encode())
        wr.flush()
    say({"watch": WATCH, "root": ROOT_WATCH})
    try:
        for line in iter(rd.readline, b""):
            q = json.loads(line)
            op, a = q.get("op"), {"id": q.get("id")}
            try:
                if op == "decide":
                    g.clicked = bool(q.get("clicked"))
                    a["no"] = g.decide(q.get("url") or "", q.get("method"), q.get("kind"), bool(q.get("main")))
                elif op == "turn":          # before a load: robots.txt, then the page's turn
                    g.first, g.pace, g.refused = True, q.get("pace", True), None
                    if _tx.allowed(url):
                        _tx.pacer(url).wait()
                    else:
                        g.refused = url
                elif op == "mark":
                    _tx.mark(url)
            except Exception as e:
                a.update(no="error", error=f"{type(e).__name__}: {str(e)[:160]}")
            say(dict(a, refused=g.refused, why=g.why()))
    except (BrokenPipeError, ValueError):
        pass
    _tx.mark(url)
    return g


def run_node(argv, url, timeout, env=None):
    """Run a Node stage that uses browser-guard.js and answer its questions from this process (one robots.txt read for
    both). -> (CompletedProcess, Guard). Raises subprocess.TimeoutExpired like subprocess.run."""
    q_r, q_w = os.pipe()          # node asks -> we read
    a_r, a_w = os.pipe()          # we answer -> node reads
    got = {}
    with os.fdopen(q_r, "rb") as rd, os.fdopen(a_w, "wb") as wr:
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 pass_fds=(q_w, a_r), env=dict(os.environ if env is None else env, GUARD_FDS=f"{a_r},{q_w}"))
        finally:
            os.close(q_w)
            os.close(a_r)

        def answer():
            try:
                got["g"] = serve(url, rd, wr)
            except OSError:
                pass
        t = threading.Thread(target=answer, daemon=True)
        t.start()
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.terminate()             # puppeteer closes its Chrome on SIGTERM
            try:
                p.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                p.kill()
                p.communicate()
            t.join(5)
            raise
        t.join(30)
    return subprocess.CompletedProcess(argv, p.returncode, out, err), got.get("g") or Guard(url)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        serve(sys.argv[2], sys.stdin.buffer, sys.stdout.buffer)
    else:
        sys.exit("usage: browser_guard.py serve <url>   (started by browser-guard.js)")
