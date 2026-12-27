#!/usr/bin/env node
/* browser-guard.js: puts browser_guard.py's policy on a Chrome page driven from Node. READ-ONLY: it only lets requests
 * go out or cancels them. The policy (robots.txt, what may be sent) is in browser_guard.py and nowhere else: here every
 * paused request is put to it, and a request that gets no answer is cancelled.
 *
 *   const { guardPage } = require('./browser-guard.js');
 *   const g = await guardPage(page, url);          // before the first load
 *   await g.load(() => page.goto(url, {...}));     // waits its turn; throws when robots.txt forbids where it leads
 *   g.refused                                       // the forbidden address the page itself led to, or null
 *   g.clicked = true;                               // from the first click on: nothing but GET and HEAD goes out
 *   g.freeze = true;                                // the page may not go anywhere else (g.tried counts attempts)
 *   await g.done();                                 // after the browser is closed
 * guardPage also guards the whole browser (a request Chrome lets go when a tab or a frame is closed is held again), and
 * makes browser.close() kill Chrome: a Chrome that is asked to close sends the writes it was holding. A killed Chrome
 * removes nothing; close() removes the folder of its lock socket, and the profile puppeteer made for it, once it is gone.
 * A stage that is stopped from outside never reaches close():
 *   told to stop (SIGTERM, SIGHUP, Ctrl-C): puppeteer kills the Chrome it started. Nothing gets out.
 *   Lighthouse at the time limit of run-full-audit.sh: not stopped. perf-audit.sh runs it under a `timeout` of its
 *     own, a process group of its own, so that stop does not reach this process. It runs on, still guarded, until
 *     it is done or its own limit per tier tells it to stop.
 *   killed outright (SIGKILL), Linux: a watcher process (browser_guard.py watch, started by guardPage) kills that
 *     Chrome once this process is gone. Chrome learns a moment earlier that its guard is gone, so what it was
 *     holding, and what the page sends in that moment, can get out. Its profile and lock folder stay.
 *   killed outright, not Linux: no watcher. Chrome stays up with no guard and everything the page sends from then on
 *     goes out, until someone ends that Chrome.
 *
 * As a program it runs Lighthouse in a guarded Chrome (perf-audit.sh):
 *   node browser-guard.js lighthouse <url> <lighthouse> [lighthouse options]
 * Lighthouse's report goes to stdout. Exit 4, with no report, when the page leads to an address robots.txt forbids;
 * 5 when the guard did not see the page load (the result cannot be trusted); else Lighthouse's own exit code.
 */
'use strict';
const fs = require('fs');
const net = require('net');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const KIT_HOME = path.resolve(__dirname);

function python() {
  const vpy = path.join(KIT_HOME, '.venv', 'bin', 'python');
  return process.env.PY || (fs.existsSync(vpy) ? vpy : 'python3');
}

/** The line to browser_guard.py: the Python stage that started us (GUARD_FDS), else a process of our own. */
function connect(url) {
  let input, send, child = null;
  if (process.env.GUARD_FDS) {
    const [r, w] = process.env.GUARD_FDS.split(',').map(Number);
    input = new net.Socket({ fd: r, readable: true, writable: false });   // not a file stream: its blocked read would keep Node alive
    send = (s) => { fs.writeSync(w, s); };
  } else {
    child = spawn(python(), [path.join(KIT_HOME, 'browser_guard.py'), 'serve', url], { stdio: ['pipe', 'pipe', 'inherit'] });
    child.stdin.on('error', () => {});
    input = child.stdout;
    send = (s) => { child.stdin.write(s); };
  }
  const waiting = new Map();
  let n = 0, buf = '', ready, dead = null;
  const hello = new Promise((r) => { ready = r; });
  const fail = (e) => {
    dead = dead || String(e && e.message || e || 'browser_guard.py ended');
    ready({ error: dead });
    for (const r of waiting.values()) r({ no: 'error', error: dead });
    waiting.clear();
  };
  input.setEncoding('utf8');
  input.on('data', (s) => {
    buf += s;
    for (let i; (i = buf.indexOf('\n')) >= 0; buf = buf.slice(i + 1)) {
      const a = JSON.parse(buf.slice(0, i));
      if (a.watch) { ready(a); continue; }
      const r = waiting.get(a.id);
      waiting.delete(a.id);
      if (r) r(a);
    }
  });
  input.on('error', fail); input.on('end', () => fail('')); if (child) child.on('error', fail);
  return {
    hello,
    ask(q) {
      if (dead) return Promise.resolve({ no: 'error', error: dead });
      return new Promise((r) => {
        const id = ++n;
        waiting.set(id, r);
        try { send(JSON.stringify({ id, ...q }) + '\n'); } catch (e) { fail(e); }
      });
    },
    // nothing is asked after this: an answer would have no reader
    end() { dead = dead || 'the guard is done'; if (child) child.stdin.end(); else input.destroy(); },
  };
}

class Guard {
  constructor(url, line, watch, root) {
    Object.assign(this, { url, line, watch, root: root || [], refused: null, why: '', error: null, clicked: false, freeze: false, loads: 0, tried: 0,
      went: [], writes: 0, pending: 0, onRefused: null, over: false });
  }

  async paused(session, ev, isMain) {
    if (this.over) return;      // Chrome was killed: the request died with it, and what is still read here needs no answer
    const main = isMain(ev), u = ev.request.url, web = /^https?:/i.test(u);
    let no = '';
    if (main && web) { this.tried++; this.went.push(u); }
    if (main && web && this.freeze) no = 'frozen';
    else {
      this.pending++;
      const a = await this.line.ask({ op: 'decide', url: u, method: ev.request.method, kind: ev.resourceType, main, clicked: this.clicked });
      this.pending--;
      no = a.no;
      if (no === 'error') this.error = a.error;
      if (no === 'write') this.writes++;
      if (main && web && !no) this.loads++;
      if (main && no === 'robots' && !this.refused) { this.refused = a.refused; this.why = a.why; if (this.onRefused) this.onRefused(); }
    }
    const { requestId } = ev;
    await session.send(no ? 'Fetch.failRequest' : 'Fetch.continueRequest', no ? { requestId, errorReason: 'Aborted' } : { requestId })
      .catch(() => { /* the page is closing */ });
  }

  /** Guard one CDP session, and the frames Chrome runs in processes of their own (other sites' frames). */
  async attach(session, isMain) {
    session.on('Fetch.requestPaused', (ev) => { this.paused(session, ev, isMain); });
    session.on('sessionattached', (s) => {
      this.attach(s, () => false).catch(() => {}).then(() => s.send('Runtime.runIfWaitingForDebugger')).catch(() => {});
    });
    for (const [method, params] of this.watch) await session.send(method, params);
  }

  /** Guard the browser's own session: it sees every tab, frame and worker and stays until Chrome is gone, so a request
   * Chrome lets go when a page's session ends is held here again. */
  async attachBrowser(session) {
    session.on('Fetch.requestPaused', (ev) => { this.paused(session, ev, () => false); });
    for (const [method, params] of this.root) await session.send(method, params);
  }

  /** One load of the page: robots.txt and its turn first, then fn() (page.goto). Throws when the page leads to a
   * forbidden address. */
  async load(fn) {
    const a = await this.line.ask({ op: 'turn' });
    if (a.no) throw new Error(`browser guard: ${a.error}`);
    this.refused = a.refused || null; this.why = a.why || '';
    this.check();
    const frozen = this.freeze;
    this.freeze = false;
    try { return await fn(); } finally { this.freeze = frozen; this.check(); }
  }

  check() { if (this.refused) throw new Error(`ROBOTS ${this.why}`); }

  /** After the browser is closed: the next stage's first request waits a full interval from here. */
  async done() { await this.line.ask({ op: 'mark' }); this.line.end(); }
}

async function makeGuard(url) {
  const line = connect(url);
  const hello = await line.hello;
  if (!hello.watch) throw new Error(`browser guard: ${hello.error}`);
  return new Guard(url, line, hello.watch, hello.root);
}

/** What a Chrome that is killed leaves in the temp folder, read while it runs: the folder of its lock socket (the
 * link in its own profile names it; Chrome removes it only when it closes by itself) and, when puppeteer made the
 * profile, that profile (puppeteer removes it, but not always while Chrome's other processes still write there).
 * Only folders this Chrome made, by their exact paths; a profile the stage chose itself is the stage's. */
function leftovers(browser) {
  const out = [], tmp = [path.resolve(os.tmpdir())];
  try { tmp.push(fs.realpathSync(os.tmpdir())); } catch (e) { /* as given */ }
  const mine = (d, re) => tmp.includes(path.dirname(d)) && re.test(path.basename(d));
  try {
    const arg = (browser.process().spawnargs || []).find((a) => a.startsWith('--user-data-dir='));
    const profile = path.resolve(arg.slice('--user-data-dir='.length));
    if (mine(profile, /^puppeteer_dev_chrome_profile-/)) out.push(profile);
    const sock = path.dirname(fs.readlinkSync(path.join(profile, 'SingletonSocket')));
    if (mine(sock, /\.chrom[\w.]*\.[A-Za-z0-9]{6}$/i)) out.push(sock);
  } catch (e) { /* cannot be told for sure: nothing is removed */ }
  return out;
}

/** End a Chrome puppeteer started by killing it, with its other processes (puppeteer starts it as a group of its
 * own). Asked to close, Chrome first sends the writes it was holding.
 * guards: the guards of its pages; they stop asking, the requests they were asked about died with Chrome. */
async function killBrowser(browser, guards) {
  const proc = browser.process();
  if (!proc) throw new Error('browser guard: this Chrome was not started here, so it cannot be ended safely');
  const left = browser.guardLeft || leftovers(browser);
  if (proc.exitCode === null && proc.signalCode === null) {
    const gone = new Promise((r) => proc.once('exit', r));
    try { process.kill(-proc.pid, 'SIGKILL'); } catch (e) { proc.kill('SIGKILL'); }
    for (const g of guards || []) g.over = true;
    await gone;
  }
  for (const g of guards || []) g.over = true;
  if (browser.guardWatch) { try { browser.guardWatch.stdin.end(); } catch (e) { /* it ends with this process */ } }   // nothing left to watch
  for (let i = 0; i < 20 && left.some((d) => fs.existsSync(d)); i++) {
    if (i) await new Promise((r) => setTimeout(r, 100));
    for (const d of left) { try { fs.rmSync(d, { recursive: true, force: true }); } catch (e) { /* once more */ } }
  }
}

/** Linux: start the watcher for a Chrome puppeteer started here (browser_guard.py watch). It holds one end of a pipe
 * that closes when this process is gone, however it ended, and then kills that Chrome if it is still running: a
 * process that is killed outright cannot do it. It is a session of its own, so a signal to this process's group does
 * not stop it, and it keeps this process neither alive nor waiting. Elsewhere, or when it cannot start: nothing. */
function watchChrome(browser) {
  try {
    const proc = browser.process();
    if (process.platform !== 'linux' || !proc || !proc.pid || browser.guardWatch) return;
    const w = spawn(python(), [path.join(KIT_HOME, 'browser_guard.py'), 'watch', String(proc.pid)],
      { stdio: ['pipe', 'ignore', 'ignore'], detached: true });
    w.on('error', () => {});
    w.stdin.on('error', () => {});
    w.unref();
    if (w.stdin.unref) w.stdin.unref();
    browser.guardWatch = w;
  } catch (e) { /* no watcher: as on a system that has none */ }
}

async function guardPage(page, url) {
  const g = await makeGuard(url);
  const browser = page.browser();
  if (!browser.guards) {
    browser.guards = [];
    browser.guardLeft = leftovers(browser);
    watchChrome(browser);
    await g.attachBrowser(await browser.target().createCDPSession());
    browser.close = () => killBrowser(browser, browser.guards);
  }
  browser.guards.push(g);
  const cdp = await page.createCDPSession();
  const main = (await cdp.send('Page.getFrameTree')).frameTree.frame.id;
  await g.attach(cdp, (ev) => ev.resourceType === 'Document' && ev.frameId === main);
  return g;
}

async function lighthouse(url, bin, args) {
  const req = (n) => { try { return require(path.join(KIT_HOME, 'node_modules', n)); } catch (e) { return require(n); } };
  const g = await makeGuard(url);
  const browser = await req('puppeteer-core').launch({ executablePath: process.env.CHROME_BIN, headless: true,
    args: ['--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage'] });
  watchChrome(browser);
  let child = null, code = null;
  const stop = () => { if (child && child.exitCode === null) child.kill('SIGTERM'); };
  const closeAll = async () => { stop(); await killBrowser(browser, [g]).catch(() => {}); await g.done(); };
  for (const sig of ['SIGTERM', 'SIGINT']) process.on(sig, async () => { await closeAll(); process.exit(1); });
  try {
    // every tab Lighthouse opens waits until it is guarded
    const cdp = await browser.target().createCDPSession();
    cdp.on('sessionattached', (s) => {
      const id = s.id();
      tabs.then((m) => g.attach(s, (ev) => ev.resourceType === 'Document' && ev.frameId === m.get(id))).catch((e) => { g.error = String(e); })
        .then(() => s.send('Runtime.runIfWaitingForDebugger')).catch(() => {});
    });
    const ids = new Map(), tabs = Promise.resolve(ids);
    cdp.on('Target.attachedToTarget', (ev) => { ids.set(ev.sessionId, ev.targetInfo.targetId); });
    await g.attachBrowser(cdp);
    await cdp.send('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true, filter: [{ type: 'page' }] });
    g.onRefused = stop;
    const turn = await g.line.ask({ op: 'turn', pace: false });      // a wait inside the page's redirects would be timed as the site's
    if (turn.refused) { g.refused = turn.refused; g.why = turn.why; } else {
      const out = [];
      child = spawn(bin, [url, ...args, `--port=${new URL(browser.wsEndpoint()).port}`], { stdio: ['ignore', 'pipe', 'inherit'] });
      child.stdout.on('data', (b) => out.push(b));
      code = await new Promise((r) => { child.on('error', () => r(1)); child.on('close', (c) => r(c === null ? 1 : c)); });
      if (!g.refused && !g.error && g.loads) await new Promise((r) => process.stdout.write(Buffer.concat(out), r));
    }
  } finally { await closeAll(); }
  if (g.refused) { console.error(g.why); return 4; }
  if (g.error || !g.loads) { console.error(`browser guard: ${g.error || 'the page load was not seen'}; result thrown away`); return 5; }
  return code;
}

module.exports = { guardPage };
if (require.main === module) {
  const [mode, url, bin, ...args] = process.argv.slice(2);
  if (mode !== 'lighthouse' || !bin) { console.error('usage: browser-guard.js lighthouse <url> <lighthouse> [options]'); process.exit(2); }
  lighthouse(url, bin, args).then((c) => process.exit(c), (e) => { console.error(String(e && e.stack || e)); process.exit(5); });
}
