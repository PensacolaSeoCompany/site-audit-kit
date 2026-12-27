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
  - A stage that is stopped from outside never reaches the end of its own code. Case by case:
      told to stop (SIGTERM, SIGHUP, Ctrl-C; the time limit of run-full-audit.sh sends SIGTERM to the stage's process
        group): the stage kills its Chrome first (own_chrome, own_node; in a Node tool puppeteer does). Nothing gets
        out. A program that sets its own handler for one of these signals has to end its Chrome itself.
      Lighthouse at the time limit of run-full-audit.sh: not stopped. perf-audit.sh runs each tier under a `timeout`
        of its own, a process group of its own, so the SIGTERM to the stage's group does not reach it. It runs on,
        still guarded, until it is done or its own limit per tier ends it (told to stop, as above).
      killed outright (SIGKILL), Linux: nothing in the stage can act. The system kills a Chrome that a Python stage
        started (die_with_parent); a watcher process kills the Chrome of a Node tool (watch). Chrome learns that its
        stage is gone a moment before it is killed, so what it was holding, and what the page sends in that moment,
        can get out. Its temp folder and profile stay. A Node stage that a Python stage runs is told to stop when
        that Python stage is gone, and kills its Chrome with the guard still on.
        Not when a Python stage starts Chrome through a set-user-ID launcher (a snap-packaged Chromium, for
        example): the system drops the parent-death signal when such a program is executed, and that Chrome is
        left as in the next case.
      killed outright, not Linux: Chrome is left to itself. One that render-check.py started closes by itself and
        sends what it was holding. One that session-title-check.py or a Node tool started stays up with no guard,
        and everything its page sends from then on goes out, until someone ends it.

How it is applied: Chrome is set up with WATCH, pauses the requests of PATTERNS, and the stage asks decide(). render-check.py
and session-title-check.py call it directly; the Node stages use browser-guard.js, which asks over a pipe (run_node,
or `browser_guard.py serve <url>` when the Node tool was started by hand).
"""
import json
import os
import shutil
import signal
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


try:                                    # Linux: prctl(PR_SET_PDEATHSIG); found here, before any child is started
    import ctypes
    _PRCTL = ctypes.CDLL(None).prctl if sys.platform.startswith("linux") else None
except (ImportError, OSError, AttributeError):
    _PRCTL = None


def die_with_parent(sig=signal.SIGKILL):
    """For Popen(preexec_fn=...), in the new process before Chrome is loaded into it: the system sends this process
    sig (SIGKILL when none is named) when the one that started it is gone, however that one ended. Linux only;
    elsewhere this does nothing. The system ties it to the THREAD that starts the child: start Chrome from a thread
    that lives as long as Chrome is needed (the kit's stages start it from the main thread). The system drops the
    setting when the new process executes a set-user-ID or set-group-ID program or one with file capabilities
    (prctl(2)): a Chrome started through such a launcher (a snap-packaged Chromium, for example) is not killed."""
    if _PRCTL:
        try:
            _PRCTL(1, ctypes.c_ulong(sig), ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0))
        except Exception:               # never a reason not to start Chrome
            pass


_OWN = {}           # process id -> (Popen, temp folder, is it a Node stage): started here and not ended yet
_OLD = {}           # signal -> the handler that was set before _stopped
_STOPPING = []      # not empty while _stopped runs


def _stopped(sig, frame):
    """This process was told to stop. Everything in _OWN is ended first: a Chrome that sees its stage vanish closes by
    itself (or stays up) and sends what it was holding for the guard. Then the signal does what it did before."""
    if _STOPPING:                       # told a second time while the first is being handled (`timeout` sends two)
        return
    _STOPPING.append(sig)
    try:
        for proc, tmp, node in list(_OWN.values()):
            if node:
                _end_node(proc, tmp)
            else:
                end_chrome(proc, 5, tmp)
    finally:
        del _STOPPING[:]
    old = _OLD.get(sig)
    if callable(old):                   # Ctrl-C: Python's own handler raises KeyboardInterrupt, as before
        return old(sig, frame)
    signal.signal(sig, signal.SIG_DFL)
    os.kill(os.getpid(), sig)


def _own(proc, tmp, node):
    if threading.current_thread() is threading.main_thread():      # only the main thread may set a handler
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            now = signal.getsignal(sig)
            if now is signal.SIG_DFL or now is signal.default_int_handler:
                _OLD[sig] = now
                signal.signal(sig, _stopped)
    _OWN[proc.pid] = (proc, tmp, node)


def own_chrome(proc, tmp=None):
    """Remember a Chrome this process started (a subprocess.Popen; tmp as for end_chrome) until end_chrome has ended
    it. If the process is told to stop meanwhile (SIGTERM, SIGHUP, Ctrl-C) it kills that Chrome first and removes its
    temp folder. Only signals the program left as they were are handled; one it handles or ignores is left alone."""
    _own(proc, tmp, False)


def own_node(proc, tmp=None):
    """The same for a Node stage run_node started: told to stop, this process first tells the Node stage to stop
    (puppeteer then kills its Chrome), and removes the stage's temp folder once it is gone."""
    _own(proc, tmp, True)


def _end_node(proc, tmp):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()                 # its Chrome is dead by now; if not, the watcher ends it (watch)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                return
    _OWN.pop(proc.pid, None)
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)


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
    _OWN.pop(proc.pid, None)
    end = time.time() + 5              # the group's other processes are killed too; they are gone a moment later
    while group and not _group_gone(group) and time.time() < end:
        time.sleep(0.02)
    for _ in range(20):
        if not tmp or not os.path.isdir(tmp):
            break
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.isdir(tmp):
            time.sleep(0.1)


def _proc_start(pid):
    """Linux: (parent's process id, start time) of a running process, read from /proc; None when it cannot be told
    (no such process, a process that has ended, no /proc). The start time tells a process from a later one that was
    given the same id."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            rest = f.read().rsplit(")", 1)[1].split()
        return None if rest[0] in ("Z", "X") else (int(rest[1]), rest[19])
    except (OSError, ValueError, IndexError):
        return None


def watch(pid, rd):
    """`browser_guard.py watch <pid>`, started by browser-guard.js with a pipe as stdin, for the Chrome it guards. A
    Node tool that is killed outright cannot end its Chrome, which would stay up with no guard. This process only
    waits for the pipe to close, which it does when the Node tool is gone, however it ended. If that Chrome is still
    running then, it is killed, with its group when it leads one.
    Only a process that was a child of the Node tool when the watch began is ever killed, and only while it is still
    that same process (same start time). Where that cannot be told (no /proc: not Linux) nothing is done."""
    was = _proc_start(pid)
    if not was or was[0] != os.getppid():
        return
    try:
        while rd.read(4096):
            pass
    except OSError:
        pass
    now = _proc_start(pid)
    if not now or now[1] != was[1]:
        return
    try:
        if os.getpgid(pid) == pid:
            os.killpg(pid, 9)
        os.kill(pid, 9)
    except OSError:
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
    is killed removes nothing it made there. If this process is told to stop meanwhile, it stops the Node stage
    first (own_node); if it is killed outright, Linux tells the Node stage to stop (die_with_parent)."""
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


def _node_child():
    die_with_parent(signal.SIGTERM)    # Linux: told to stop when this process is gone; puppeteer then kills its Chrome


def _run_node(argv, url, timeout, env, q_r, q_w, a_r, a_w, got):
    with os.fdopen(q_r, "rb") as rd, os.fdopen(a_w, "wb", buffering=0) as wr:
        try:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                 pass_fds=(q_w, a_r), env=dict(env, GUARD_FDS=f"{a_r},{q_w}"), preexec_fn=_node_child)
        finally:
            os.close(q_w)
            os.close(a_r)
        own_node(p, env.get("TMPDIR"))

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
        finally:
            _OWN.pop(p.pid, None)
        t.join(30)
    return subprocess.CompletedProcess(argv, p.returncode, out, err), got.get("g") or Guard(url)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        serve(sys.argv[2], sys.stdin.buffer, sys.stdout.buffer)
    elif len(sys.argv) == 3 and sys.argv[1] == "watch" and sys.argv[2].isdigit():
        os.closerange(3, 256)          # nothing of the Node tool is kept open here
        watch(int(sys.argv[2]), sys.stdin.buffer.raw)
    else:
        sys.exit("usage: browser_guard.py serve <url> | watch <pid>   (started by browser-guard.js)")
