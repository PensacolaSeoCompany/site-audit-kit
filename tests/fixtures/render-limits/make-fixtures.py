#!/usr/bin/env python3
"""Writes the render-limits rule fixtures next to this file (hand-made, tiny, invented site):
  crawl.json        limits.example: seven pages, the crawl's raw HTML of each
  render.json       the render record as render-check.py writes it (desktop.clock, phone.clock,
                    requests.blocked, console.policy); one page per case, the path names the case
  render-old.json   the same record without the timed-read fields (a render made before the 5-second read)
Run: python3 -I tests/fixtures/render-limits/make-fixtures.py   (tests/test_render_limits.py reads the JSON files only)
The HTML pages beside this file (timed, tall, csp, redir, limited) are served by the test's local server for the
render-check.py capture tests.
"""
import copy, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = "limits.example"
WHEN = "2026-12-17T12:00:00Z"
VP = "width=device-width, initial-scale=1"
CLOCK = {"verdict_ms": 5000, "load_ms": 250, "read_ms": 5001, "budget_spent": True}
WINDOW = {"width": 1300, "height": 4200, "scroll_height": 4200, "capped": False, "cap": 30000, "scroll_y": 0,
          "inner_height": 4200, "scroll_height_at_read": 4200}


def page(path, **kw):
    u = f"https://{HOST}{path}"
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "meta_robots_tag": "", "robots_meta_raw": [], "canonical": u, "title": f"Page {path}",
         "meta_description": f"About {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 500,
         "internal_links": [{"href": f"https://{HOST}/", "anchor": "Home", "rel": "", "pos": "header"},
                            {"href": f"https://{HOST}/about", "anchor": "About", "rel": "", "pos": "header"}],
         "external_links": [], "viewport": VP, "jsonld_types": ["Organization"],
         "viewport_tags": [VP], "image_maps": {"n": 0, "usemap": 0}, "hashbang": {"n": 0, "samples": []},
         "meta_fragment": False, "document_write": 0, "media_alternates": []}
    p.update(kw)
    return p


def facts_of(p):
    return {"title": p["title"], "description": p["meta_description"], "has_description": True,
            "h1": list(p["headings"]["h1"]), "h1_n": 1, "canonical": p["canonical"], "has_canonical": True,
            "robots": [], "viewport": [VP], "links": len(p["internal_links"]) + len(p["external_links"]),
            "links_internal": len(p["internal_links"]), "words": p["word_count"], "text_len": p["word_count"] * 6,
            "jsonld_blocks": 1, "jsonld_types": list(p["jsonld_types"])}


def rendered(p, **kw):
    d = dict(facts_of(p), final_url=p["url"], doc_status=200, doc_error=None, doc_hops=0,
             requests={"n": 12, "blocked_n": 0, "blocked": [], "failed_n": 0, "failed": [], "redirected_n": 0,
                       "redirected": []},
             console={"exceptions": 0, "errors": 0, "samples": [], "policy_n": 0, "policy": []},
             clock=dict(CLOCK), window=dict(WINDOW),
             late={"at_ms": 15000, "budget_spent": True, "words": p["word_count"], "text_len": p["word_count"] * 6,
                   "links": 2, "links_internal": 2, "jsonld_blocks": 1, "jsonld_types": ["Organization"],
                   "added": {"words": 0, "text_len": 0, "links": 0, "links_internal": 0, "jsonld_blocks": 0,
                             "jsonld_types": []}})
    d.update(kw)
    return d


def phone(p, desktop, **kw):
    d = {k: copy.deepcopy(v) for k, v in desktop.items() if k not in ("requests", "late")}
    d.update(viewport_width=412, scroll_width=412, inner_width=412, scroll_x=0, wide=[], text_chars=3000,
             small_chars=100, overlays=[], requests={"n": 10, "blocked_n": 0, "failed_n": 0, "redirected_n": 0},
             window=dict(WINDOW, width=412))
    d.update(kw)
    return d


def rec(p, desktop=None, ph=None, **kw):
    desktop = desktop if desktop is not None else rendered(p)
    r = {"url": p["url"], "status": "ok", "why": None, "challenge": False, "content": "SSR", "words_ratio": 1.0,
         "links_ratio": 1.0, "vocab": 1.0, "visual": "OK", "paint_coverage": 0.99, "words_raw": p["word_count"],
         "words_rendered": p["word_count"], "content_read": "page time 5000 ms, window stretched to the page height",
         "phone_status": "rendered", "phone_s": 3.0, "raw": facts_of(p), "desktop": desktop,
         "phone": ph if ph is not None else phone(p, desktop)}
    r.update(kw)
    return r


def build():
    ps = {x: page(x) for x in ("/", "/csr", "/rate-own", "/rate-other", "/csp-own", "/csp-report-only", "/phone-less",
                               "/late-read")}
    recs = [rec(ps["/"])]
    # client-rendered at 5 s: the raw HTML holds 20% of the words, and the browser shows 30 links (2 raw)
    p = ps["/csr"]
    d = rendered(p, words=2500, links=30, links_internal=30)
    recs.append(rec(p, desktop=d, content="CSR", words_ratio=0.2, words_rendered=2500))
    # a 429 on the site's own script (a warning) and on another site's script (unknown, as before)
    p = ps["/rate-own"]
    d = rendered(p)
    d["requests"].update(failed_n=1, failed=[{"url": f"https://{HOST}/js/app.js", "type": "Script", "status": 429,
                                              "error": None}])
    recs.append(rec(p, desktop=d))
    p = ps["/rate-other"]
    d = rendered(p)
    d["requests"].update(failed_n=1, failed=[{"url": "https://cdn.other.example/widget.js", "type": "Script",
                                              "status": 429, "error": None}])
    recs.append(rec(p, desktop=d))
    # the page's own policy refuses its own script file and its own inline script
    p = ps["/csp-own"]
    d = rendered(p)
    d["requests"].update(blocked_n=1, blocked=[{"url": f"https://{HOST}/js/menu.js", "type": "Script", "status": None,
                                                "error": "failed", "reason": "csp"}])
    d["console"].update(policy_n=2, policy=[
        {"source": "security", "csp": True, "report_only": False, "directive": "script-src https://cdn.allowed.example",
         "page": p["url"], "text": "Executing inline script violates the following Content Security Policy directive",
         "kind": "script", "blocked": "inline"},
        {"source": "security", "csp": True, "report_only": False, "directive": "script-src https://cdn.allowed.example",
         "page": p["url"], "text": "Loading the script violates the following Content Security Policy directive",
         "kind": "script", "blocked": f"https://{HOST}/js/menu.js"}])
    recs.append(rec(p, desktop=d))
    # a report-only policy (refuses nothing) and a refused third-party script: no item
    p = ps["/csp-report-only"]
    d = rendered(p)
    d["requests"].update(blocked_n=1, blocked=[{"url": "https://tracker.other.example/b.js", "type": "Script",
                                                "status": None, "error": "failed", "reason": "csp"}])
    d["console"].update(policy_n=1, policy=[
        {"source": "security", "csp": True, "report_only": True, "directive": "script-src 'self'", "page": p["url"],
         "text": "[Report Only] Executing inline script violates the following Content Security Policy directive",
         "kind": "script", "blocked": "inline"}])
    recs.append(rec(p, desktop=d))
    # far fewer links on phones (operator-only parity line)
    p = ps["/phone-less"]
    d = rendered(p, links=12, links_internal=12)
    recs.append(rec(p, desktop=d, ph=phone(p, d, links=2, links_internal=2)))
    # read past 5,300 ms of page time (a page still loading): left out of the 5-second rules, with the reason; it is
    # client-rendered and loses links on phones, so a judged read would fail and warn
    p = ps["/late-read"]
    d = rendered(p, words=2500, links=30, links_internal=30,
                 clock=dict(CLOCK, read_ms=7065, late_read=True))
    recs.append(rec(p, desktop=d, content="CSR", words_ratio=0.2, words_rendered=2500,
                    ph=phone(p, d, links=2, links_internal=2)))
    cr = {"site": HOST, "seed": f"https://{HOST}/", "pages_crawled": len(ps), "extract_schema": 8,
          "extract_oids": ["20261217T120000Z-limits"], "max_pages": 1000, "crawled_at": WHEN,
          "stage_counters": {"stage4.rows": len(ps)},
          "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6},
          "pages": list(ps.values())}
    rd = {"schema": "render.v1", "tool": "render-check.py", "seed": f"https://{HOST}/", "generated": "2026-12-17T12:20:00Z",
          "complete": True, "transport": {"crawl_proxy": False, "chrome_direct": False},
          "verdict": {"page_time_ms": 5000, "late_page_time_ms": 15000,
                      "window": "stretched to the page height (at most 30000 px), never scrolled",
                      "screenshot": "at 4700 ms of page time in the 1300x3000 window, before the stretch", "phone_screen_facts_ms": 8000},
          "phone": {"max": 10, "budget_s": 240.0, "used_s": 21.0, "done": len(recs), "stopped": None}, "pages": recs}
    old = copy.deepcopy(rd)
    old.pop("verdict")
    for r in old["pages"]:
        r.pop("content_read", None)
        for side in ("desktop", "phone"):
            for k in ("clock", "window", "late"):
                r[side].pop(k, None)
            r[side].get("requests", {}).pop("blocked", None)
            for k in ("policy", "policy_n"):
                r[side].get("console", {}).pop(k, None)
    return cr, rd, old


if __name__ == "__main__":
    cr, rd, old = build()
    for name, d in (("crawl.json", cr), ("render.json", rd), ("render-old.json", old)):
        with open(os.path.join(HERE, name), "w") as f:
            json.dump(d, f, indent=1)
    print("wrote crawl.json, render.json, render-old.json")
