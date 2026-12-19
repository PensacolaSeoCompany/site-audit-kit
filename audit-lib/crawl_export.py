"""audit-lib/crawl_export.py: the "Download the full crawl data" file of a big report.

  python crawl_export.py <page.html> <crawl-dir>/<slug>-full.json <slug> <dest-dir>

On a big crawl build-crawl-report.js does not put the raw data in the page: it links
<slug>-site-audit-raw.json.gz and stamps which crawl file it read (name + sha256). This writes that file
into <dest-dir> from exactly that crawl, so the link is never dead and the data always matches the page.
Used by publish-run.sh and audit.sh. Makes no network requests.
Exit 0: written, or the page links no data file. Exit 3: refused (the reason is printed), nothing written.
"""
import gzip, hashlib, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crawl_io


VERSION_HEADERS = {"server", "x-powered-by", "x-generator", "x-aspnet-version", "x-aspnetmvc-version"}


def no_version(v):
    """The header's value without version numbers (build-crawl-report.js noVersion): a client file never names them."""
    if isinstance(v, list):
        return [no_version(x) for x in v]
    v = re.sub(r"(^|[/\s;,(-])v?\d[\w.+~-]*", r"\1", str(v))
    return re.sub(r"\s+", " ", re.sub(r"/(?=\s|$|[;,)])", "", v)).strip() or "present"


def hide_versions(crawl):
    for p in crawl.get("pages") or []:
        h = p.get("resp_headers") if isinstance(p, dict) else None
        if isinstance(h, dict):
            p["resp_headers"] = {k: no_version(v) if k.lower() in VERSION_HEADERS and v is not None else v for k, v in h.items()}
    return crawl


def refuse(why):
    print(f"REFUSED: {why}")
    sys.exit(3)


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    page, crawl, slug, dest = sys.argv[1:5]
    html = open(page, encoding="utf-8", errors="replace").read()
    name = f"{slug}-site-audit-raw.json.gz"
    m = re.search(r'href="([^"]*-site-audit-raw\.json(?:\.gz)?)"', html)
    if not m:
        return
    if m.group(1) != name:
        refuse(f"the page links crawl data '{m.group(1)}' but this slug publishes '{name}': rebuild the page")
    path, want = crawl_io.resolve(crawl), None
    stamp = re.search(r"crawl-data-source: ([A-Za-z0-9._-]+) sha256=([0-9a-f]{64})", html)
    if stamp:
        want, folder = stamp.group(2), os.path.dirname(crawl)
        linked = os.path.join(folder, slug, stamp.group(1))
        # the builder drops ".gz" from a plain crawl's name; linked page rows keep their full name
        path = linked if os.path.exists(linked) else crawl_io.resolve(os.path.join(folder, stamp.group(1)))
        if not os.path.exists(path) and os.path.exists(linked + ".gz"):
            path = linked + ".gz"
    if not os.path.exists(path):
        refuse(f"the page links {name} but {path} is missing: it would ship a dead download link")
    raw = open(path, "rb").read()
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    if want and hashlib.sha256(raw).hexdigest() != want:
        refuse(f"{path} changed after the page was built (sha256 differs): rebuild the page")
    try:
        data = json.dumps(hide_versions(crawl_io.load_crawl(path)), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except Exception as e:
        refuse(f"{path} does not read back ({type(e).__name__}: {e})")
    out = os.path.join(dest, name)
    with open(out + ".part", "wb") as f:
        f.write(gzip.compress(data))
    os.chmod(out + ".part", 0o644)
    os.replace(out + ".part", out)
    print(f"crawl data -> {out} ({os.path.getsize(out)} bytes)")


if __name__ == "__main__":
    main()
