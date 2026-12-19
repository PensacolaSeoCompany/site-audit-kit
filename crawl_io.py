"""crawl_io.py: one way to read a crawl, whichever of its three shapes is on disk. READ-ONLY, no network.

full-extract.py --out <dir>/<slug>-full.json writes:
  <dir>/<slug>/<oid>.pages.jsonl.gz   the crawl: one row per page as it finishes, then one crawl_meta row
  <dir>/<slug>/crawls.jsonl           one line per finished crawl; the LAST line names the current one
  <dir>/<slug>-full.json              the same crawl as one plain JSON file, for tools that read it directly
A closed case may keep only <slug>-full.json.gz. Every stage reads all of them through this module:

    load_crawl(path)   path may be <x>.json or <x>.json.gz. The crawl the last crawls.jsonl line names
                       wins; else the plain file; else <x>.json.gz.
    resolve(path)      the file load_crawl would read (or the given path when nothing exists).
    exists(path)       True when load_crawl(path) can find a file.
    slug_of(path)      'acme' for acme-full.json and acme-full.json.gz.

The crawls.jsonl line decides, never a file time: a crawl that stopped half-written is never linked, so a reader
cannot take it for a finished one.

Standard library only."""
import gzip, json, os, re


ROWS = '.pages.jsonl.gz'
crawl_dir = lambda path: re.sub(r'(-full)?\.json(\.gz)?$', '', str(path))  # <dir>/<slug>-full.json -> <dir>/<slug>


def linked(path):  # the oid file the slug's last crawls.jsonl row names, or None
    try:
        with open(os.path.join(crawl_dir(path), 'crawls.jsonl'), encoding='utf-8') as f:
            oid = json.loads(f.read().splitlines()[-1])['crawl_oid']
    except (OSError, IndexError, ValueError, KeyError):
        return None
    f = os.path.join(crawl_dir(path), oid + ROWS)
    return f if os.path.exists(f) else None  # a removed crawl file: the plain JSON beside it still answers


def rows(path):  # one dict per row, streamed
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        for line in f:
            yield json.loads(line)


def resolve(path):
    p = str(path)
    if p.endswith(ROWS):
        return p
    if l := linked(p):
        return l  # the link row decides, even with a plain file beside it
    if os.path.exists(p):
        return p
    if not p.endswith('.gz') and os.path.exists(p + '.gz'):
        return p + '.gz'
    return p


def exists(path):
    return os.path.exists(resolve(path))


def load_crawl(path):
    p = resolve(path)
    if p.endswith(ROWS):  # page rows, then ONE meta row; a count mismatch is refused
        pages = list(rows(p))
        meta = pages.pop() if pages and 'crawl_meta' in pages[-1] else {'crawl_meta': {'pages_crawled': None}}
        if meta['crawl_meta']['pages_crawled'] != len(pages):
            raise ValueError(f"{p}: {len(pages)} page rows, meta says {meta['crawl_meta']['pages_crawled']}")
        for pg, n in zip(pages, meta.get('inlinks') or []):
            pg['inlinks'] = n
        return dict(meta['crawl_meta'], pages=pages)
    if p.endswith('.gz'):
        with gzip.open(p, 'rt', encoding='utf-8') as f:
            return json.load(f)
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def slug_of(path):
    return re.sub(r'-full\.json(\.gz)?$', '', os.path.basename(str(path)))
