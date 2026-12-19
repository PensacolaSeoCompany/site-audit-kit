#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records) next to this file:
  good-crawl.json   linksgood.example: every Links / Images / URL Structure rule passes
  bad-crawl.json    linksbad.example: every one fails or warns, one page per case (the page path names the case)
Run: python3 -I tests/fixtures/rules/links/make-fixtures.py   (tests/test_rules_links.py reads the JSON files only)
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))


def L(host, path, anchor, rel="", pos="body", **kw):
    return dict({"href": f"https://{host}{path}" if path.startswith("/") else path, "anchor": anchor, "rel": rel,
                 "pos": pos}, **kw)


def img(host, name, alt, i=0, **kw):
    return dict({"src": f"https://{host}/img/{name}", "alt": alt, "w": "800", "h": "600", "loading": "",
                 "lazy": i >= 3, "srcset": True, "pic": False}, **kw)


def page(host, path, links=(), **kw):
    u = f"https://{host}{path}"
    imgs = [img(host, f"{path.strip('/').replace('/', '-') or 'home'}-front-door.webp",
                f"Front door of the {path.strip('/') or 'home'} project")]
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "canonical": u, "title": f"Page {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 500,
         "internal_links": list(links), "external_links": [],
         "images_total": len(imgs), "images_missing_alt": 0, "images_lazy": 0,
         "resources": {"css": [], "js": [], "img": [x["src"] for x in imgs]},
         # (extract schema 5)
         "href_odd": [], "href_odd_n": {}, "contact_links": [], "contact_links_n": 0,
         "fragment_links": {"n": 0, "missing": []}, "onclick_nav": [], "local_file_refs": [],
         "img_tags": imgs, "picture_no_img": 0, "figures": {"n": 1, "no_caption": 0},
         "inline_svg": {"n": 1, "bytes": [600]}, "bg_images": {"n": 0, "samples": []},
         # addresses held for a script (data-href, data-url, data-link, button value)
         "click_attr_urls": [], "click_attr_urls_n": 0, "click_attr_other": [], "click_attr_other_n": 0}
    p.update(kw)
    p.setdefault("onclick_nav_n", len(p["onclick_nav"]))
    return p


def crawl(host, pages, doc, **kw):
    d = {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 5,
         "extract_oids": ["20261206T120000Z-b3fixture"], "max_pages": 1000,
         "stage_counters": {"stage4.rows": len(pages)},
         "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6},
         "external_checked": True, "external_links": [], "image_checks": None, "_doc": doc, "pages": pages}
    d.update(kw)
    return d


def image_checks(pages, override=None):
    srcs = sorted({t["src"] for p in pages for t in p.get("img_tags") or []})
    rows = [{"url": s, "status": 200, "content_type": "image/webp", "bytes": 40000, "final": s} for s in srcs]
    for r in rows:
        r.update((override or {}).get(r["url"], {}))
    return {"cap": 200, "candidates": len(srcs), "checked": rows, "stopped": None}


def inventory(pages, status):
    inv = {}
    for p in pages:
        for l in p["external_links"]:
            inv.setdefault(l["href"], []).append(p["url"])
    return [{"url": u, "status": status.get(u, 200), "linked_from": s, "count": len(s)} for u, s in inv.items()]


# ------------------------------------------------------------------------------------------- good
G = "linksgood.example"
NAMES = {"/": "Home", "/roofs/": "Metal roofs", "/gutters/": "Gutter repair", "/siding/": "Vinyl siding",
         "/about/": "About our crew", "/contact/": "Contact us"}


def nav(host, me, names):
    return [L(host, p, a, pos="header") for p, a in names.items() if p != me] + \
           [L(host, p, f"See our {a.lower()} work") for p, a in names.items() if p not in (me, "/")]


good = []
for path in NAMES:
    good.append(page(G, path, nav(G, path, NAMES)))
home = good[0]
home["img_tags"] = [img(G, f"roof-{i}.webp", f"Finished roof number {i}", i) for i in range(5)]
home["images_total"] = 5
home["resources"]["img"] = [x["src"] for x in home["img_tags"]]
home["external_links"] = [L("x", "https://other.example/roof-guide", "Roof care guide")]
home["contact_links"] = [{"href": "tel:+15125550100", "text": "Call"}, {"href": "mailto:info@linksgood.example?subject=Hi",
                                                                      "text": "Email"},
                         {"href": "mailto:?subject=Look&body=x", "text": "Share"}]
home["contact_links_n"] = 3
home["href_odd"] = [{"kind": "scheme", "href": "sms:+15125550100", "text": "Text us"},
                    {"kind": "scheme", "href": "whatsapp://send?phone=1", "text": "WhatsApp"}]
home["href_odd_n"] = {"scheme": 2}
home["fragment_links"] = {"n": 2, "missing": []}
home["onclick_nav"] = [{"tag": "button", "href": None, "target": "/roofs/", "text": "Roofs"}]   # also linked normally
home["onclick_nav_n"] = 1
contact = good[-1]
contact["internal_links"] = contact["internal_links"] + [L(G, "/login/", "Log in", rel="nofollow", pos="header")]
good.append(page(G, "/login/", nav(G, "/login/", NAMES), noindex=True, indexable=False))
# legitimate variants: a page whose canonical names the clean page links nowhere special; a noindexed search page
good.append(page(G, "/search/?s=metal", nav(G, "/search/", NAMES), noindex=True, indexable=False, canonical=""))
gd = crawl(G, good, "Fixture: every Links / Images / URL Structure rule passes (tests/test_rules_links.py; "
                    "written by make-fixtures.py).")
gd["external_links"] = inventory(good, {})
gd["image_checks"] = image_checks(good)
with open(os.path.join(HERE, "good-crawl.json"), "w") as f:
    json.dump(gd, f, indent=1)

# -------------------------------------------------------------------------------------------- bad
B = "linksbad.example"
BN = {"/": "Home", "/a/": "Metal roofs", "/b/": "Gutter repair"}
bad = []


def add(path, extra_links=(), **kw):
    p = page(B, path, nav(B, path, BN) + list(extra_links), **kw)
    bad.append(p)
    return p


home = add("/", [L(B, "/d1/", "Depth one guide"), L(B, "/to-chain/", "Old offers")])
a = add("/a/", [L(B, "/nf-only/", "Hidden offer", rel="nofollow"), L(B, "/login/", "Log in", rel="nofollow"),
                L(B, "/generic-target/", "click here"), L(B, "/mixed/", "Mixed page"),
                L(B, "/copy-src/", "Copy source page"), L(B, "/nav-only/", "Nav only page", pos="header")])
add("/b/", [L(B, "/mixed/", "Mixed page", rel="nofollow")])
# --- Links
add("/links-broken/", [L(B, "/gone/", "Old page"), L(B, "/refused/", "Members"),
                       L(B, "/cdn-cgi/l/email-protection#abc", "Email")])
bad.append({"url": f"https://{B}/gone/", "final_url": f"https://{B}/gone/", "status": 404, "redirected": False,
            "content_type": "text/html", "internal_links": [], "external_links": []})
bad.append({"url": f"https://{B}/refused/", "final_url": f"https://{B}/refused/", "status": 403, "redirected": False,
            "content_type": "text/html", "internal_links": [], "external_links": []})
bad.append({"url": f"https://{B}/cdn-cgi/l/email-protection", "final_url": f"https://{B}/cdn-cgi/l/email-protection",
            "status": 404, "redirected": False, "content_type": "text/html", "internal_links": [], "external_links": []})
add("/ext-dead/", external_links=[L("x", "https://other.example/dead", "A dead guide"),
                                  L("x", "https://other.example/refused", "Refused guide")])
add("/ext-5xx/", external_links=[L("x", "https://other.example/down", "A broken site")])
bad.append(page(B, "/no-links/", [L(B, "/no-links/", "Myself")]))
add("/http-link/", [dict(L(B, "/a/", "Roofs"), href=f"http://{B}/a/")])
add("/invalid/", href_odd=[{"kind": "malformed", "href": "http//linksbad.example/x", "text": "x"}],
    href_odd_n={"malformed": 1})
add("/js-link/", href_odd=[{"kind": "javascript", "href": "javascript:void(0)", "text": "Menu"}],
    href_odd_n={"javascript": 1})
add("/contact-bad/", contact_links=[{"href": "mailto:info@", "text": "Email"}], contact_links_n=1)
add("/tel-bad/", contact_links=[{"href": "tel:CALL-NOW", "text": "Call"}], contact_links_n=1)
add("/to-redirect/", [L(B, "/old/", "Old")])
bad.append({"url": f"https://{B}/old/", "final_url": f"https://{B}/a/", "status": 200, "redirected": True,
            "redirect_hops": [{"url": f"https://{B}/old/", "status": 301}], "content_type": "text/html",
            "internal_links": [], "external_links": []})
bad.append(page(B, "/to-chain/", nav(B, "/to-chain/", BN) + [L(B, "/old-chain/", "Older")]))
bad.append({"url": f"https://{B}/old-chain/", "final_url": f"https://{B}/b/", "status": 200, "redirected": True,
            "redirect_hops": [{"url": f"https://{B}/old-chain/", "status": 301},
                              {"url": f"https://{B}/old-chain-2/", "status": 301}],
            "content_type": "text/html", "internal_links": [], "external_links": []})
# a link to an address the server redirects only to add the trailing slash (a real 301)
add("/to-slash-redirect/", [L(B, "/b", "Gutters")])
bad.append({"url": f"https://{B}/b", "final_url": f"https://{B}/b/", "status": 200, "redirected": True,
            "redirect_hops": [{"url": f"https://{B}/b", "status": 301}], "content_type": "text/html",
            "internal_links": [], "external_links": []})
add("/localhost/", external_links=[L("x", "http://localhost:3000/preview", "Preview")])
add("/local-file/", local_file_refs=[{"attr": "src", "value": "file:///C:/Users/bob/Desktop/logo.png"}])
add("/fragment/", fragment_links={"n": 2, "missing": ["pricing"]})
add("/onclick/", onclick_nav=[{"tag": "div", "href": None, "target": "/hidden-target/", "text": "Our prices"}])
add("/hidden-target/")
add("/ftp/", href_odd=[{"kind": "scheme", "href": "ftp://files.linksbad.example/x.zip", "text": "Download"},
                       {"kind": "scheme", "href": "sms:+15125550100", "text": "Text"}], href_odd_n={"scheme": 2})
add("/nf-only/")
add("/copy-src/", [L(B, "/copy-linked/", "Copy linked page")], canonical=f"https://{B}/a/")
add("/copy-linked/")
add("/generic-target/")
add("/mixed/")
add("/nav-only/")
add("/paid/", external_links=[L("x", "https://brand.example/", "Sponsored: Acme tools")])
add("/d1/", [L(B, "/d2/", "Depth two guide")])
add("/d2/", [L(B, "/d3/", "Depth three guide")])
add("/d3/", [L(B, "/d4/", "Depth four guide")])
add("/d4/")
add("/many-ext/", external_links=[L("x", f"https://site{i}.example/", f"Site number {i}") for i in range(101)])
add("/ws/", href_odd=[{"kind": "whitespace", "href": " /a/ ", "text": "Roofs"}], href_odd_n={"whitespace": 1})
# --- Images
add("/img-noalt/", images_missing_alt=1, img_tags=[img(B, "porch-photo.webp", None)])
add("/img-generic-alt/", img_tags=[img(B, "porch-photo.webp", "image"), img(B, "deck-photo.webp", "IMG_1234.jpg")])
add("/img-broken/", img_tags=[img(B, "missing-photo.webp", "A missing photo")])
# the site's own image refused (403) to the image check, which sends no Referer
add("/img-refused/", img_tags=[img(B, "hotlinked-roof.webp", "A roof behind hotlink protection")])
add("/picture/", picture_no_img=1)
add("/img-nodim/", img_tags=[img(B, "nodim-photo.webp", "A deck", w=None, h=None)])
add("/img-many/", img_tags=[img(B, f"many-{i}.webp", f"Photo of deck {i}", lazy=False) for i in range(5)])
add("/img-jpg/", img_tags=[img(B, "old-format-roof.jpg", "A roof in an old format")])
add("/img-big/", img_tags=[img(B, "big-roof.webp", "A big roof")])
add("/img-nosrcset/", img_tags=[img(B, "wide-roof.webp", "A wide roof", srcset=False)])
add("/figure/", figures={"n": 2, "no_caption": 1})
add("/img-camera/", img_tags=[img(B, "IMG_1234.webp", "A porch")])
add("/svg/", inline_svg={"n": 1, "bytes": [8000]})
add("/img-long-alt/", img_tags=[img(B, "long-alt-roof.webp", "A " + "very " * 30 + "long alt")])
add("/bg/", bg_images={"n": 3, "samples": ["/img/hero.jpg"]})
# --- URL structure
add("/dbl//slash/")
add("/blog/blog/post/")
add("/a/?PHPSESSID=0123456789abcdef0123")
add("/track-src/", [L(B, "/b/?utm_source=menu", "Gutters")])
add("/b/?utm_source=menu", canonical="")
add("/?s=pipes", canonical="")
add("/12345/")
add("/the-art-of-the-deal/")
add("/About-Us/")
add("/my_page/")
add("/my%20page/")
add("/caf%C3%A9/")
add("/" + "long-address-" * 6 + "end/")
add("/list/?a=1&a=2")
add("/login/", noindex=True, indexable=False)
bd = crawl(B, bad, "Fixture: every Links / Images / URL Structure rule fails or warns, one page per case "
                   "(tests/test_rules_links.py; written by make-fixtures.py).")
bd["external_links"] = inventory(bad, {"https://other.example/dead": 404, "https://other.example/refused": 403,
                                       "https://other.example/down": 503})
bd["image_checks"] = image_checks(bad, {f"https://{B}/img/missing-photo.webp": {"status": 404, "bytes": None},
                                        f"https://{B}/img/hotlinked-roof.webp": {"status": 403, "bytes": None},
                                        f"https://{B}/img/big-roof.webp": {"bytes": 300 * 1024}})
with open(os.path.join(HERE, "bad-crawl.json"), "w") as f:
    json.dump(bd, f, indent=1)
print("wrote good-crawl.json and bad-crawl.json")
