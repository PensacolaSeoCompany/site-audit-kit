#!/usr/bin/env python3
"""Run the rule catalog over one crawl.

  python3 -I rules/run.py <slug>-full.json --out <case>/rules.json
          [--robots FILE [--robots-status N]] [--sitemap FILE ...] [--only ID,ID]
          [--lighthouse FILE ...] [--no-lighthouse] [--render FILE | --no-render]

Input: the crawl record (crawl_io.load_crawl: plain, .gz or the linked pages.jsonl.gz) full-extract.py wrote. Its
extract_schema says which fields it holds (2: robots.txt and every sitemap file read; 3 to 9 add page fields, link and
image check records, TLS handshakes ...); a rule whose field is missing is not measured. --robots / --sitemap supply
those files for an older crawl or a test (a file overrides what the crawl recorded).
Output: rules.json {schema, run_status, why, site, counts, rules: [per rule: catalog fields + status
pass|warn|fail|not_measured, checked, affected, share, severity, examples (max 20), affected_urls, why_not_measured]}.
Lighthouse (Performance rules): the summaries perf-audit.sh saved for this run, <slug>-<tier>.json beside the crawl
(lh-summary.py; mobile-4g, desktop and mobile-3g), are read when they exist; --lighthouse FILE names them instead (the
tier comes from the file name), --no-lighthouse reads none. Nothing runs Lighthouse here. The mobile-4g summary also
holds that run's accessibility audits (a11y_audits; rules/a11y.py).
Browser render (JavaScript Rendering and Mobile rules, and the three file-redirect rules): render-check.py's record of
this run, <case>/render.json (schema render.v1), read from --render FILE, else render.json beside --out when it exists;
--no-render reads none. rules/renderdata.py decides whether it is this site's and fresh. Nothing starts a browser here.
The phone-width renders of that record carry axe-core's result (page.phone.axe).
A crawl with no page whose robots.txt was recorded (it kept failing, or forbids the home page to this audit) keeps
run_status "ok": the rules that read robots.txt alone are judged, the rest are not measured, and "why" says so.
A crawl that cannot be read still writes rules.json, with run_status "not_measured" and every rule not
measured, and exits 0: the audit goes on (run-full-audit.sh), and the sidecar declares it.
Exit 2 = usage error only.
"""
import argparse, json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)                      # -I drops the script folder from sys.path


def _xml_error(text):
    import xml.etree.ElementTree as ET
    try:
        ET.fromstring((text or "").lstrip("\ufeff \t\r\n").encode("utf-8"))
        return None
    except Exception as e:
        return f"{type(e).__name__}: {e}"[:200]


def _site_files(crawl, a):
    import sitemap_reader as smr
    seed = (crawl.get("seed") or "").rstrip("/")
    if a.robots:
        txt = open(a.robots, "rb").read()
        crawl["robots_txt"] = {"url": seed + "/robots.txt", "status": a.robots_status,
                               "text": smr.to_text(txt) if a.robots_status == 200 else "", "truncated": False,
                               "bytes": len(txt), "source": os.path.abspath(a.robots)}
    if a.sitemap:
        files, entries = [], {}
        for path in a.sitemap:
            raw = open(path, "rb").read()
            label = seed + "/" + os.path.basename(path)
            kind, ents = smr.entries(raw)
            files.append({"url": label, "status": 200, "kind": kind, "n_entries": len(ents),
                          "bytes": len(smr.to_text(raw).encode("utf-8")), "source": os.path.abspath(path),
                          "xml_error": _xml_error(smr.to_text(raw))})       # same test as full-extract.py
            if kind in ("urlset", "rss", "atom"):
                entries[label] = [[x, y] for x, y in ents]
        crawl["sitemaps"] = {"files": files, "entries": entries, "entries_truncated": False, "errors": [],
                             "walk": {"roots": [f["url"] for f in files], "truncated": False, "any_ok": bool(files),
                                      "n_urls": sum(len(v) for v in entries.values()), "transient": {},
                                      "robots_status": None}}
    return crawl


LH_TIERS = ("mobile-4g", "desktop", "mobile-3g")


def _lighthouse(crawl, a):
    """The saved Lighthouse summaries of this run -> crawl["_lighthouse"] = {tier: summary + _file}.
    Only read here; rules/performance.py decides which run is fresh and on this site."""
    if a.no_lighthouse:
        return crawl
    files = {}
    if a.lighthouse:
        for f in a.lighthouse:
            t = next((x for x in LH_TIERS if os.path.basename(f).endswith(f"-{x}.json")), os.path.basename(f))
            files[t] = f
    else:
        import re
        slug = re.sub(r"-full\.json(\.gz)?$", "", os.path.basename(a.crawl))
        for t in LH_TIERS:
            f = os.path.join(os.path.dirname(os.path.abspath(a.crawl)), f"{slug}-{t}.json")
            if slug and os.path.exists(f):
                files[t] = f
    got = {}
    for t, f in files.items():
        try:
            with open(f) as fh:
                d = json.load(fh)
            if isinstance(d, dict):
                d["_file"] = os.path.abspath(f)
                got[t] = d
        except Exception as e:
            got[t] = {"_file": os.path.abspath(f), "_error": f"{type(e).__name__}: {e}"[:200]}
    crawl["_lighthouse"] = got
    return crawl


def _render(crawl, a):
    """render-check.py's record of this run -> crawl["_render"] (+ _file). Only read here."""
    if a.no_render:
        return crawl
    f = a.render or os.path.join(os.path.dirname(os.path.abspath(a.out)), "render.json")
    if not a.render and not os.path.exists(f):
        return crawl
    try:
        with open(f) as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            raise ValueError("not an object")
        d["_file"] = os.path.abspath(f)
    except Exception as e:
        d = {"_file": os.path.abspath(f), "_error": f"{type(e).__name__}: {e}"[:200]}
    crawl["_render"] = d
    return crawl


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("crawl")
    ap.add_argument("--out", required=True)
    ap.add_argument("--robots")
    ap.add_argument("--robots-status", type=int, default=200)
    ap.add_argument("--sitemap", action="append")
    ap.add_argument("--only", default="")
    ap.add_argument("--lighthouse", action="append")
    ap.add_argument("--no-lighthouse", action="store_true")
    ap.add_argument("--render")
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args(argv)
    from rules.catalog import CATALOG, evaluate, title
    from rules.context import Ctx
    from rules.core import ROBOTS_ALONE
    out = {"schema": "rules.v1", "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "crawl": a.crawl, "run_status": "ok", "why": None, "site": None, "seed": None,
           "extract_schema": None, "inputs": {}, "counts": {}, "rules": []}
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    rules = [r for r in CATALOG if not only or r.id in only]
    ctx, no_pages = None, ""
    try:
        import crawl_io
        crawl = crawl_io.load_crawl(a.crawl)
        out["crawl"] = crawl_io.resolve(a.crawl)
        crawl = _site_files(crawl, a)
        crawl = _lighthouse(crawl, a)
        crawl = _render(crawl, a)
        ctx = Ctx(crawl)
        if not ctx.pages:
            # The audit obeys robots.txt: a file that keeps failing, or that forbids the home page, leaves no page.
            # The rules that read robots.txt alone still say so (core.ROBOTS_ALONE); the rest is not measured.
            if crawl.get("robots_attempts") is None and not isinstance(crawl.get("robots_txt"), dict):
                raise ValueError("the crawl has no pages")
            tried = [str(x.get("status") or "no answer") for x in crawl.get("robots_attempts") or [] if isinstance(x, dict)]
            no_pages = "the crawl read no page" + (
                ": " + ctx.robots_why + (f"; robots.txt answered {', '.join(tried)}" if tried else "") if ctx.robots is None and ctx.robots_why else
                ": robots.txt forbids the home page to this audit" if ctx.seed in ctx.kept_out else "")
            out["why"] = no_pages
    except Exception as e:
        out["run_status"], out["why"] = "not_measured", f"crawl not readable: {type(e).__name__}: {e}"[:400]
    if ctx is not None and out["run_status"] == "ok":
        out.update(site=ctx.site, seed=ctx.seed, extract_schema=ctx.schema)
        out["inputs"] = {"pages": len(ctx.pages), "html_pages": len(ctx.html), "capped_crawl": ctx.capped,
                         "robots": "read" if ctx.robots else ctx.robots_why,
                         "lighthouse": {t: os.path.basename(v.get("_file") or "") for t, v in
                                        (ctx.crawl.get("_lighthouse") or {}).items()},
                         "render": (os.path.basename((ctx.crawl.get("_render") or {}).get("_file") or "")
                                    + (" (unreadable)" if (ctx.crawl.get("_render") or {}).get("_error") else ""))
                                   if ctx.crawl.get("_render") else None,
                         "sitemap": (f"{len(ctx.sitemap.urls)} URLs from {len(ctx.sitemap.files)} file(s)"
                                     if ctx.sitemap and ctx.sitemap.found else ctx.sitemap_why)}
    for r in rules:
        if ctx is None or out["run_status"] != "ok" or (no_pages and r.id not in ROBOTS_ALONE):
            row = {"id": r.id, "status": "not_measured", "why_not_measured": out["why"], "checked": 0,
                   "affected": 0, "share": None, "severity": None, "examples": [], "affected_urls": []}
        else:
            row = evaluate(r, ctx)
        e = r.entry()
        e["client_title"] = title(r, row.get("affected") or 0, row.get("population")) if row.get("affected") else None
        out["rules"].append(dict(e, **row))
    for s in ("pass", "warn", "fail", "not_measured"):
        out["counts"][s] = sum(1 for x in out["rules"] if x["status"] == s)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(out, f, indent=1)
    os.replace(tmp, a.out)
    c = out["counts"]
    print(f"RULES: {out['run_status']} {len(out['rules'])} rules: {c.get('pass', 0)} pass, {c.get('warn', 0)} warn, "
          f"{c.get('fail', 0)} fail, {c.get('not_measured', 0)} not measured -> {a.out}"
          + (f" ({out['why']})" if out["why"] else ""))
    for x in out["rules"]:
        if x["status"] in ("fail", "warn"):
            print(f"   [{x['status']:4}] {x['id']}: {x['affected']} ({x['share']:.1%}) severity {x['severity']}"
                  f" {x['audience']}" + (f" (overlaps: {x['overlaps']})" if x.get("overlaps") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
