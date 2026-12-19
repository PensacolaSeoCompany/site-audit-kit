#!/usr/bin/env python3
"""How a crawl is kept on disk (full-extract.py writes, crawl_io.py reads). Run: python3 -I tests/test_disk_streaming.py

  * rows are streamed to <slug>/<oid>.pages.jsonl.gz and linked in <slug>/crawls.jsonl; the same crawl is written as
    one compact <slug>-full.json;
  * every reader goes through crawl_io, which reads the linked rows, the plain file or <slug>-full.json.gz;
  * a half-written crawl is never linked; a crawl stopped by its time limit is kept, marked partial;
  * a re-run reuses the rows of pages that did not change.

A local http.server only. Outputs go to tests/_out/disk/ (fixed paths, overwritten each run; nothing is deleted)."""
import gzip, http.server, json, os, shutil, signal, subprocess, sys, threading, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
OUT = os.path.join(HERE, '_out', 'disk')
VPY = os.path.join(ROOT, '.venv', 'bin', 'python')
PY = VPY if os.path.exists(VPY) else sys.executable
sys.path.insert(0, ROOT)
import crawl_io  # noqa: E402

STATE = {'b': 'Words.', 'slow_head': 0.0}
HITS = []


def page(title, body):
    return f'<!doctype html><html><head><title>{title}</title></head><body><h1>{title}</h1>{body}</body></html>'


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_HEAD(self):
        time.sleep(STATE['slow_head'])
        self.do_GET()

    def do_GET(self):
        HITS.append((self.command, self.path, self.headers.get('If-None-Match')))
        etag = None
        if self.path == '/':
            b = page('Home', '<p>Some words here for the crawl.</p><a href="/b">b</a><a href="/c">c</a><img src="/i.png" alt="">')
            etag = '"home-1"'
        elif self.path == '/b':
            b = page('B', f'<p>{STATE["b"]}</p>')
        elif self.path == '/c':
            b = page('C', '<p>Same every time.</p>')
        else:
            b = None
        if etag and self.headers.get('If-None-Match') == etag:
            self.send_response(304)
            self.end_headers()
            return
        self.send_response(200 if b else 404)
        self.send_header('Content-Type', 'text/html')
        if etag:
            self.send_header('ETag', etag)
        data = (b or 'no').encode()
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)


ENV = {k: v for k, v in os.environ.items() if not k.startswith(('CRAWL_', 'CHECK_'))
       and k.lower() not in ('http_proxy', 'https_proxy')}
ENV.update(NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost', CRAWL_DELAY='0')


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.makedirs(OUT, exist_ok=True)
        cls.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        cls.base = f'http://127.0.0.1:{cls.srv.server_address[1]}'
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def cmd(self, out, *flags):
        return [PY, os.path.join(ROOT, 'full-extract.py'), self.base + '/', '--out', out, *flags]

    def crawl(self, out, *flags):
        HITS.clear()
        r = subprocess.run(self.cmd(out, *flags), capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return crawl_io.load_crawl(out)

    def test_rows_and_plain_file_hold_the_same_crawl(self):
        out = os.path.join(OUT, 'acme-full.json')
        d = self.crawl(out, '--no-reuse')
        with open(out, encoding='utf-8') as f:
            txt = f.read()
        self.assertEqual(json.loads(txt), d)
        self.assertNotIn('\n', txt.strip(), 'crawl JSON is indented')
        self.assertNotIn('": ', txt[:2000])
        self.assertEqual(len(d['pages']), 3)
        self.assertEqual({p['inlinks'] for p in d['pages'] if p['url'].endswith(('/b', '/c'))}, {1})
        rows = crawl_io.linked(out)
        self.assertEqual(crawl_io.resolve(out), rows)
        self.assertEqual(sum(1 for _ in crawl_io.rows(rows)), 4)                # 3 pages + the meta row

    def test_readers_accept_each_shape(self):
        src = os.path.join(OUT, 'shapes-full.json')
        d = self.crawl(src, '--no-reuse')
        gz = os.path.join(OUT, 'closed-full.json.gz')                          # a closed case: only the .gz is left
        with open(src, 'rb') as a, gzip.open(gz, 'wb') as b:
            shutil.copyfileobj(a, b)
        plain = os.path.join(OUT, 'closed-full.json')
        self.assertFalse(os.path.exists(plain))
        self.assertTrue(crawl_io.exists(plain))
        self.assertEqual(crawl_io.load_crawl(plain), d)
        self.assertEqual(crawl_io.load_crawl(gz), d)
        self.assertEqual((crawl_io.slug_of('x/acme-full.json.gz'), crawl_io.slug_of('x/acme-full.json')), ('acme', 'acme'))
        only = os.path.join(OUT, 'moved-full.json')                            # the linked rows were moved away
        shutil.copyfile(src, only)
        os.makedirs(os.path.join(OUT, 'moved'), exist_ok=True)
        with open(os.path.join(OUT, 'moved', 'crawls.jsonl'), 'w') as f:
            f.write(json.dumps({'crawl_oid': 'gone'}) + '\n')
        self.assertEqual(crawl_io.load_crawl(only), d)

    def test_a_short_rows_file_is_refused(self):
        p = os.path.join(OUT, 'short' + crawl_io.ROWS)
        with gzip.open(p, 'wt') as f:
            f.write(json.dumps({'url': 'x'}) + '\n' + json.dumps({'crawl_meta': {'pages_crawled': 2}}) + '\n')
        with self.assertRaises(ValueError):
            crawl_io.load_crawl(p)

    def test_a_rerun_reuses_unchanged_pages(self):
        out = os.path.join(OUT, 'again-full.json')
        STATE['b'] = 'Words.'
        first = self.crawl(out, '--no-reuse')
        STATE['b'] = 'Other words.'
        second = self.crawl(out)
        self.assertIn(('GET', '/', '"home-1"'), HITS)
        self.assertEqual(second['stage_counters'].get('reuse.304'), 1)          # the home page
        self.assertEqual(second['stage_counters'].get('reuse.hash'), 1)         # /c
        self.assertEqual([u.rsplit('/', 1)[1] for u in second['diff']['parsed']], ['b'])
        self.assertEqual(second['prev_oid'], first['extract_oids'][0])
        self.assertEqual(len(second['pages']), 3)

    def test_time_limit_keeps_the_pages_read_so_far(self):
        out = os.path.join(OUT, 'partial-full.json')
        HITS.clear()
        pr = subprocess.Popen(self.cmd(out, '--no-reuse', '--delay', '3', '--concurrency', '1'), env=ENV,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        end = time.time() + 60
        while time.time() < end and not any(h[1] == '/b' for h in HITS):
            time.sleep(0.1)
        time.sleep(0.5)
        pr.send_signal(signal.SIGTERM)
        err = pr.communicate(timeout=30)[1]
        self.assertEqual(pr.returncode, 124, err[-1500:])
        d = crawl_io.load_crawl(out)
        self.assertIs(d['partial'], True)
        self.assertGreaterEqual(len(d['pages']), 1)
        self.assertEqual(d['robots_attempts'][0]['status'], 404)
        with open(out, encoding='utf-8') as f:
            self.assertEqual(json.load(f), d)

    def test_time_limit_during_the_image_check_keeps_the_whole_crawl(self):
        out = os.path.join(OUT, 'images-full.json')
        STATE['slow_head'] = 8
        try:
            HITS.clear()
            pr = subprocess.Popen(self.cmd(out, '--no-reuse', '--check-images', '3'), env=ENV, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            end = time.time() + 60
            while time.time() < end:
                if crawl_io.linked(out) and (time.time() - os.path.getmtime(crawl_io.linked(out))) < 5:
                    break
                time.sleep(0.1)
            time.sleep(1.5)
            pr.send_signal(signal.SIGTERM)
            err = pr.communicate(timeout=30)[1]
        finally:
            STATE['slow_head'] = 0.0
        self.assertEqual(pr.returncode, 0, err[-1500:])
        d = crawl_io.load_crawl(out)
        self.assertNotIn('partial', d)
        self.assertEqual(len(d['pages']), 3)
        self.assertIn('SIGTERM', d['image_checks']['stopped'])
        with open(out, encoding='utf-8') as f:
            self.assertEqual(json.load(f), d)


if __name__ == '__main__':
    unittest.main(verbosity=2)
