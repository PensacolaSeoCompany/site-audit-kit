#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records, render-check.py render records with axe-core results, and
Lighthouse phone-test summaries) next to this file:
  good-crawl.json + good-render.json   a11ygood.example: every Accessibility rule passes (legitimate variants inside)
  bad-crawl.json  + bad-render.json    a11ybad.example: every Accessibility rule fails or warns; the page path names
                                       the case (/v-<rule> = an axe violation, /d-<case> = a DOM fact, /c-<case> = crawl)
  bad-lh-mobile-4g.json                the Lighthouse phone test of a11ybad.example's home page with its accessibility
                                       audits (lh-summary.py a11y_audits); the home page's browser render has no axe
                                       result, so this stands in for it
Run: python3 -I tests/fixtures/rules/a11y/make-fixtures.py   (tests/test_rules_accessibility.py reads the JSON files only)
axe-meta.json: axe-core's own rule metadata (impact, WCAG level tags, best practice, experimental), written once by
node from the server's axe-core copy, so a fixture violation carries what the real axe reports for that rule.
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WHEN = "2026-12-06T12:00:00Z"
VP = "width=device-width, initial-scale=1"
with open(os.path.join(HERE, "axe-meta.json")) as f:
    META = json.load(f)["rules"]

sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "..")))
from rules.a11y import MAP, LEFT_OUT          # noqa: E402  (the axe ids each rule reads)

ALL_IDS = sorted(set(META) - {"frame-tested"})


def page(host, path, **kw):
    u = f"https://{host}{path}"
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "meta_robots_tag": "", "robots_meta_raw": [], "canonical": u, "title": f"Page {path}",
         "meta_description": f"About {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 500,
         "internal_links": [{"href": f"https://{host}/", "anchor": "Home", "rel": "", "pos": "header"}],
         "external_links": [], "viewport": VP, "viewport_tags": [VP], "lang": "en", "jsonld_types": [],
         "image_maps": {"n": 0, "usemap": 0}, "hashbang": {"n": 0, "samples": []}, "meta_fragment": False,
         "document_write": 0, "media_alternates": []}
    p.update(kw)
    return p


def crawl(host, pages):
    return {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 7,
            "extract_oids": ["20261206T120000Z-b6fixture"], "max_pages": 1000, "crawled_at": WHEN,
            "stage_counters": {"stage4.rows": len(pages)},
            "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6}, "pages": pages}


def violation(i, n=2, sel=None, impact=None):
    m = META[i]
    return {"id": i, "impact": impact or m["impact"], "wcag": list(m["wcag"]), "bp": m["bp"], "exp": m["exp"], "n": n,
            "sel": sel or [f"div.{i}-a", f"div.{i}-b"][:n]}


def axe(violations=(), incomplete=(), inapplicable=()):
    """An axe result as render-check.py stores it: every other rule passed."""
    v = list(violations)
    inc = [{"id": i, "impact": META[i]["impact"], "sel": [f"x.{i}"]} for i in incomplete]
    na = list(inapplicable)
    seen = {x["id"] for x in v} | set(incomplete) | set(na)
    return {"engine": "axe-core 4.12.1", "s": 0.4, "violations": v, "incomplete": inc,
            "passed": [i for i in ALL_IDS if i not in seen], "inapplicable": na}


def dom(**kw):
    d = {"landmarks": {"main": 1, "banner": 1, "nav": 1, "nav_unlabelled": 0, "contentinfo": 1},
         "skip": {"found": True, "href": "#main", "first": ["#main", "/", "/about"]},
         "focus": {"sheets": 2, "unreadable": 0, "removed": 0, "replaced": 0, "sel": []},
         "autocomplete": {"n": 0, "missing": 0, "sel": []}}
    for k, v in kw.items():
        d[k] = dict(d[k], **v) if isinstance(v, dict) else v
    return d


def facts(p):
    return {"title": p["title"], "description": p["meta_description"], "has_description": True,
            "h1": list(p["headings"]["h1"]), "h1_n": 1, "canonical": p["canonical"], "has_canonical": True,
            "robots": [], "viewport": list(p["viewport_tags"]), "links": 1, "links_internal": 1,
            "words": p["word_count"], "jsonld_blocks": 0, "jsonld_types": []}


def rec(p, ax=None, d=None, doc_status=200, **kw):
    desk = dict(facts(p), final_url=p["url"], doc_status=doc_status, doc_error=None, doc_hops=0,
                requests={"n": 5, "blocked_n": 0, "failed_n": 0, "failed": [], "redirected_n": 0, "redirected": []},
                console={"exceptions": 0, "errors": 0, "samples": []})
    ph = dict(desk, viewport_width=412, scroll_width=412, inner_width=412, scroll_x=0, wide=[], text_chars=2000,
              small_chars=0, overlays=[], requests={"n": 5, "blocked_n": 0, "failed_n": 0, "redirected_n": 0})
    if ax is not None:
        ph["axe"] = ax
    if d is not None:
        ph["a11y"] = d
    r = {"url": p["url"], "status": "ok", "why": None, "challenge": False, "content": "SSR", "words_ratio": 1.0,
         "links_ratio": 1.0, "vocab": 1.0, "visual": "OK", "paint_coverage": 0.99, "words_raw": p["word_count"],
         "words_rendered": p["word_count"], "phone_status": "rendered", "phone_s": 2.0, "raw": facts(p),
         "desktop": desk, "phone": ph}
    r.update(kw)
    return r


def render(host, recs):
    return {"schema": "render.v1", "tool": "render-check.py", "seed": f"https://{host}/",
            "generated": "2026-12-06T12:20:00Z", "complete": True,
            "transport": {"crawl_proxy": False, "chrome_direct": False},
            "phone": {"max": 10, "budget_s": 240.0, "used_s": 12.0, "done": len(recs), "stopped": None}, "pages": recs}


def lh(host, path, audits, fetch="2026-12-06T12:40:00.000Z"):
    return {"summary_of": "lighthouse", "lighthouseVersion": "12.8.2", "requestedUrl": f"https://{host}{path}",
            "finalDisplayedUrl": f"https://{host}{path}", "fetchTime": fetch,
            "categories": {"performance": {"score": 0.9}}, "audits": {}, "rule_audits": {}, "a11y_audits": audits}


def lh_audits(fail=()):
    out = {}
    for i in ("button-name", "link-name", "label", "color-contrast", "list", "listitem", "target-size",
              "landmark-one-main", "image-alt", "document-title", "video-caption", "frame-title"):
        m = META[i]
        if i in fail:
            out[i] = {"score": 0, "mode": "binary", "impact": m["impact"], "wcag": m["wcag"], "bp": m["bp"], "n": 1,
                      "sel": [f"body > .{i}"]}
        elif i in ("video-caption", "frame-title"):
            out[i] = {"score": None, "mode": "notApplicable", "impact": None, "wcag": m["wcag"], "bp": m["bp"],
                      "n": 0, "sel": []}
        else:
            out[i] = {"score": 1, "mode": "binary", "impact": None, "wcag": m["wcag"], "bp": m["bp"], "n": 0, "sel": []}
    return out


def good():
    h = "a11ygood.example"
    ps = [page(h, "/"), page(h, "/about", lang="en-US"), page(h, "/services", lang="pt-BR"),
          page(h, "/contact", lang="zh-Hans-CN", viewport_tags=["width=device-width, initial-scale=1, maximum-scale=5"],
               viewport="width=device-width, initial-scale=1, maximum-scale=5"),
          page(h, "/zoom-yes", viewport_tags=["width=device-width, user-scalable=yes, maximum-scale=2"],
               viewport="width=device-width, user-scalable=yes, maximum-scale=2"),
          # a tracking copy whose canonical names the page: not a page of its own
          page(h, "/?utm_source=news", canonical=f"https://{h}/", lang="")]
    # legitimate variants that must not fail: rules another check covers (image alt text, page title, heading order,
    # the H1, meta refresh, zoom and language are read elsewhere), "needs review" results, moderate/minor and
    # best-practice findings inside client rules (warnings, never problems), a removed outline that :focus-visible
    # replaces, cross-site stylesheets that cannot be read, phone fields that set their token
    recs = [rec(ps[0], axe([violation("image-alt"), violation("document-title"), violation("heading-order"),
                            violation("page-has-heading-one"), violation("meta-viewport"), violation("html-has-lang")],
                           incomplete=["color-contrast"]), dom()),
            rec(ps[1], axe(inapplicable=["table-fake-caption", "th-has-data-cells", "td-headers-attr", "td-has-header"]),
                dom(focus={"removed": 2, "replaced": 1, "sel": ["a:focus"]})),
            rec(ps[2], axe(), dom(focus={"sheets": 3, "unreadable": 2}, autocomplete={"n": 2, "missing": 0})),
            rec(ps[3], axe(), dom(landmarks={"nav": 2, "nav_unlabelled": 0}, focus={"sheets": 2, "unreadable": 2}))]
    return crawl(h, ps), render(h, recs)


# client rules whose violations fail (critical/serious under WCAG A/AA in axe's own metadata)
def bad():
    h = "a11ybad.example"
    ps = [page(h, "/")]
    recs = [rec(ps[0], None, dom())]            # the home page's render has no axe result: Lighthouse stands in
    for rid, ids in sorted(MAP.items()):
        if rid == "ax-skip-link":
            continue
        p = page(h, f"/v-{rid}")
        ps.append(p)
        if rid == "ax-video-captions":
            recs.append(rec(p, axe([violation("video-caption", 1)]), dom()))
            p2 = page(h, "/v-ax-video-captions-review")
            ps.append(p2)
            recs.append(rec(p2, axe(incomplete=["video-caption"]), dom()))
        elif rid == "ax-identical-links":
            recs.append(rec(p, axe(incomplete=["identical-links-same-purpose"]), dom()))
        elif rid == "ax-main-landmark":
            recs.append(rec(p, axe([violation("landmark-one-main", 1)]), dom()))
            p2 = page(h, "/v-ax-main-landmark-two")
            ps.append(p2)
            recs.append(rec(p2, axe([violation("landmark-no-duplicate-main", 1)]), dom()))
        elif rid == "ax-autocomplete":
            recs.append(rec(p, axe([violation("autocomplete-valid", 1)]), dom()))
        elif rid == "ax-media-motion":                # marquee fails; sound playing on its own is a warning
            recs.append(rec(p, axe([violation("marquee", 1)]), dom()))
            p2 = page(h, "/v-ax-media-motion-audio")
            ps.append(p2)
            recs.append(rec(p2, axe([violation("no-autoplay-audio", 1)]), dom()))
        else:
            recs.append(rec(p, axe([violation(ids[0])]), dom()))
    # ax-axe-other: a rule no other entry reads (fail) and a best-practice one (warning)
    p = page(h, "/v-ax-axe-other")
    ps.append(p)
    recs.append(rec(p, axe([violation("link-in-text-block", 1), violation("label-title-only", 1)]), dom()))
    p = page(h, "/v-ax-axe-other-bp")                  # best practice only: a warning
    ps.append(p)
    recs.append(rec(p, axe([violation("label-title-only", 1)]), dom()))
    # rendered DOM cases
    for path, d in (("/d-focus", dom(focus={"removed": 3, "replaced": 0, "sel": ["a:focus", "button:focus"]})),
                    ("/d-landmarks", dom(landmarks={"banner": 0, "contentinfo": 0, "nav": 3, "nav_unlabelled": 2})),
                    ("/d-skip", dom(skip={"found": False, "href": None, "first": ["/", "/about", "/contact"]})),
                    ("/d-autocomplete", dom(autocomplete={"n": 2, "missing": 1, "sel": ["input#phone"]}))):
        p = page(h, path)
        ps.append(p)
        recs.append(rec(p, axe(), d))
    p = page(h, "/d-skip-target")
    ps.append(p)
    recs.append(rec(p, axe([violation("skip-link", 1)]), dom()))
    # crawl cases (every crawled page)
    ps += [page(h, "/c-zoom-no", viewport="width=device-width, user-scalable=no",
                viewport_tags=["width=device-width, user-scalable=no"]),
           page(h, "/c-zoom-max", viewport="width=device-width, initial-scale=1, maximum-scale=1",
                viewport_tags=["width=device-width, initial-scale=1, maximum-scale=1"]),
           page(h, "/c-lang-none", lang=""),
           page(h, "/c-lang-underscore", lang="en_US"),
           page(h, "/c-lang-template", lang="{lang}")]
    return crawl(h, ps), render(h, recs), lh(h, "/", lh_audits(fail=("button-name", "landmark-one-main")))


def main():
    gc, gr = good()
    bc, br, bl = bad()
    for name, d in (("good-crawl", gc), ("good-render", gr), ("bad-crawl", bc), ("bad-render", br),
                    ("bad-lh-mobile-4g", bl)):
        with open(os.path.join(HERE, f"{name}.json"), "w") as f:
            json.dump(d, f, indent=1)
    print("wrote", ", ".join(n + ".json" for n in ("good-crawl", "good-render", "bad-crawl", "bad-render",
                                                   "bad-lh-mobile-4g")))


if __name__ == "__main__":
    main()
