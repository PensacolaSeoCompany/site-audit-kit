#!/usr/bin/env python3
"""browser_guard.py: what a page may do in the kit's browser. ONE policy; every stage that opens a page in Chrome asks it.
READ-ONLY: this module opens nothing itself; it answers "may this request go out?".

robots.txt
  - The page itself: every navigation (the first load, a redirect, a script, a meta refresh) is checked; an address
    robots.txt forbids is cancelled, kept in Guard.refused, and the caller must not use the page (not measured).
    Each navigation after the first also waits its turn (crawl_transport's pacer).
  - Frames on the page's own host are checked the same way; a forbidden one stays empty and the page is still judged.
    Frames of other sites, and the files a page loads (scripts, styles, images, data), are part of the page.
Writing
  - Cancelled when the guard is asked about them, whatever the host: beacons (navigator.sendBeacon, <a ping>, policy
    reports), forms that send themselves (a page or frame request that is not GET or HEAD), and PUT, PATCH, DELETE.
  - A POST made by the page's own script with fetch or XMLHttpRequest while it LOADS goes out: many sites read their
    content that way (GraphQL, WordPress admin-ajax.php), and a render without it would show a broken page and give
    false findings. No kit stage makes such a request itself.
  - After a stage has CLICKED something (Guard.clicked), every request that is not GET, HEAD or OPTIONS is cancelled.
Cancelled requests fail with net::ERR_ABORTED, which no check counts as a fault of the page.
Closing
  - Chrome lets go of a request it holds for the guard when the page's session ends (a tab that is closed, a frame
    that is removed, Browser.close), and a beacon or a keepalive request outlives its page. So render-check.py and the
    Node stages pause the same requests a second time for the whole browser (ROOT_WATCH, a session that stays until
    Chrome is gone), and a stage that ends by itself ends its Chrome by killing the process (end_chrome, or
    browser.close() on a browser that browser-guard.js guards), not by asking it to close: a held request dies with it.
What is not covered
  - session-title-check.py watches the one page it drives and nothing else: no pause for the whole browser, and
    frames of other sites are not watched, so what such a frame sends goes out.
  - A stage that is stopped from outside (a signal, the time limit of run-full-audit.sh) does not get to end its
    Chrome this way. A Chrome that is left to shut down by itself, or left running, can send what it was holding.

How it is applied: Chrome is set up with WATCH, pauses the requests of PATTERNS, and the stage asks decide(). render-check.py
and session-title-check.py call it directly; the Node stages use browser-guard.js, which asks over a pipe (run_node,
or `browser_guard.py serve <url>` when the Node tool was started by hand).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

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
# what a page session is set to; the last entry makes Chrome hand over the frames of other sites, for a caller that
# then sets them to the same (render-check.py and browser-guard.js do, session-title-check.py does not)
WATCH = (("Page.enable", {}), ("Page.addScriptToEvaluateOnNewDocument", {"source": LEAVING_JS}),
         ("Fetch.enable", {"patterns": PATTERNS}),
         ("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True,
                                   "filter": [{"type": "iframe"}]}))


# what the browser's own session is set to, before the first page loads: it sees the requests of every tab, frame and
# worker, and it still holds them when a page's session is gone
ROOT_WATCH = (("Fetch.enable", {"patterns": PATTERNS}),)


def chrome_tmp():
    """A new, empty temp folder for ONE Chrome, and the environment that makes Chrome use it (TMPDIR). A Chrome that is
    killed removes nothing it made there (the profile it picks when it is given none, the folder of its lock socket),
    so end_chrome removes the folder. Start that Chrome with start_new_session=True: end_chrome can then end all of its
    processes at once, and none of them is left to write into the folder again. -> (path, env)"""
    d = tempfile.mkdtemp(prefix="kit-chrome-")
    return d, dict(os.environ, TMPDIR=d)


def _group_gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        pass
    return False


def end_chrome(proc, wait=15, tmp=None):
    """End a Chrome this process started (a subprocess.Popen): SIGKILL, not Browser.close. When Chrome leads a process
    group of its own (start_new_session=True) the whole group is killed; else its other processes end soon after it.
    tmp: the folder chrome_tmp() made for this Chrome; removed once Chrome is gone (kept when it could not be ended)."""
    group = None
    if proc.poll() is None:
        try:
            if os.getpgid(proc.pid) == proc.pid:
                group = proc.pid
                os.killpg(group, 9)
        except OSError:
            pass
        proc.kill()
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        return
    end = time.time() + 5              # the group's other processes are killed too; they are gone a moment later
    while group and not _group_gone(group) and time.time() < end:
        time.sleep(0.02)
    for _ in range(20):
        if not tmp or not os.path.isdir(tmp):
            break
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.isdir(tmp):
            time.sleep(0.1)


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
    cancels what it gets no answer for.
    The Node side stops listening after its last question (Guard.done), and questions about requests of a Chrome that
    is already gone can still be on their way then. Such an answer has no reader: it is dropped, nothing of it is kept
    for later (answers are written straight to the pipe), and the questions are still read to the end, so the Node side
    never waits on a full pipe."""
    g = Guard(url)
    fd, heard = wr.fileno(), True

    def say(d):
        b = (json.dumps(d) + "\n").encode()
        while b:
            b = b[os.write(fd, b):]
    say({"watch": WATCH, "root": ROOT_WATCH})
    try:
        for line in iter(rd.readline, b""):
            if not heard:
                continue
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
            try:
                say(dict(a, refused=g.refused, why=g.why()))
            except BrokenPipeError:
                heard = False          # the Node side has closed its end; see above
    except ValueError:
        pass
    _tx.mark(url)
    return g


def run_node(argv, url, timeout, env=None):
    """Run a Node stage that uses browser-guard.js and answer its questions from this process (one robots.txt read for
    both). -> (CompletedProcess, Guard). Raises subprocess.TimeoutExpired like subprocess.run.
    The stage and its Chrome get a temp folder of their own (TMPDIR), removed when the stage has ended: a Chrome that
    is killed removes nothing it made there."""
    q_r, q_w = os.pipe()          # node asks -> we read
    a_r, a_w = os.pipe()          # we answer -> node reads
    got = {}
    env = dict(os.environ if env is None else env)
    inside = env.get("TMPDIR")
    tmp = env["TMPDIR"] = tempfile.mkdtemp(prefix="kit-node-", dir=inside if inside and os.path.isdir(inside) else None)
    try:
        return _run_node(argv, url, timeout, env, q_r, q_w, a_r, a_w, got)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_node(argv, url, timeout, env, q_r, q_w, a_r, a_w, got):
    with os.fdopen(q_r, "rb") as rd, os.fdopen(a_w, "wb", buffering=0) as wr:
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 pass_fds=(q_w, a_r), env=dict(env, GUARD_FDS=f"{a_r},{q_w}"))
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
