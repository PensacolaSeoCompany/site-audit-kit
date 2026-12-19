#!/usr/bin/env python3
"""Writes the fixtures (hand-made crawl records and Lighthouse summaries) next to this file:
  good-crawl.json        securitygood.example: every Security / Performance rule passes
  bad-crawl.json         securitybad.example: every one fails or warns, one page per case (the page path names the case)
  good-mobile-4g.json    lh-summary.py-shaped Lighthouse summaries for the two sites (phone tier)
  bad-mobile-4g.json
  bad-desktop.json       a desktop tier the rules must not prefer over the phone tier
Run: python3 -I tests/fixtures/rules/security/make-fixtures.py   (tests/test_rules_security_performance.py reads the JSON files only)
The masked secret values are written as full-extract.py stores them: never a whole key.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
WHEN = "2026-12-06T12:00:00Z"

CSP = ("default-src 'self'; script-src 'self' 'nonce-r4nd0m'; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'self'; require-trusted-types-for 'script'")
GOOD_HDR = {"strict-transport-security": "max-age=31536000; includeSubDomains", "content-security-policy": CSP,
            "x-frame-options": "SAMEORIGIN", "x-content-type-options": "nosniff",
            "referrer-policy": "strict-origin-when-cross-origin", "permissions-policy": "camera=(), microphone=()",
            "cross-origin-opener-policy": "same-origin", "server": "nginx", "content-encoding": "br",
            "cache-control": "max-age=600", "vary": "Accept-Encoding"}


def page(host, path, hdr=None, **kw):
    u = f"https://{host}{path}"
    p = {"url": u, "final_url": u, "status": 200, "redirected": False, "redirect_hops": [],
         "content_type": "text/html; charset=utf-8", "noindex": False, "indexable": True, "meta_robots": "",
         "canonical": u, "title": f"Page {path}", "headings": {"h1": [f"Heading {path}"]}, "word_count": 500,
         "internal_links": [{"href": f"https://{host}/", "anchor": "Home", "rel": "", "pos": "header"}],
         "external_links": [], "images_total": 1, "images_missing_alt": 0, "images_lazy": 0,
         "html_tag_inventory": {"html": 1, "head": 1, "body": 1, "div": 40, "p": 20, "a": 10},
         "http_equiv": [], "body_bytes": 24000, "etag": '"abc"', "last_modified": None,
         # (extract schema 5)
         "img_tags": [{"src": f"https://{host}/img/front.webp", "alt": "Front door", "w": "800", "h": "600",
                       "loading": "", "lazy": False, "srcset": True, "pic": False}],
         "bg_images": {"n": 0, "samples": []},
         # (extract schema 6)
         "resp_headers": dict(GOOD_HDR if hdr is None else hdr), "set_cookies": [], "set_cookies_n": 0,
         "http_version": None,
         "scripts_ext": [{"src": f"https://{host}/js/app.min.js", "head": False, "async": False, "defer": True,
                          "module": False, "nomodule": False, "integrity": False}], "scripts_ext_n": 1,
         "inline_js": {"n": 1, "bytes": 800, "ws_share": 0.02, "block_comments": 0, "sourcemap": 0, "obfuscated": []},
         "stylesheets": [{"href": f"https://{host}/css/site.min.css", "head": True, "integrity": False, "media": ""}],
         "stylesheets_n": 1,
         "inline_css": {"n": 1, "bytes": 900, "ws_share": 0.03, "sourcemap": 0, "font_face": 1, "font_display": 1},
         "hints": {"preconnect": [], "dns_prefetch": [], "preload": []},
         "blank_links": {"n": 1, "unsafe": 0, "samples": []},
         "forms_sec": [{"action": f"https://{host}/contact/send", "method": "post", "password": False}],
         "password_inputs": 0, "paste_blocked": {"n": 0, "samples": []}, "protocol_relative": {"n": 0, "samples": []},
         "secrets": [], "secrets_n": 0, "signin_links": [],
         "dom": {"nodes": 300, "depth": 14, "max_children": 12}, "meta_referrer": None}
    p.update(kw)
    return p


def crawl(host, pages, doc, tls, **kw):
    d = {"site": host, "seed": f"https://{host}/", "pages_crawled": len(pages), "extract_schema": 6,
         "extract_oids": ["20261206T120000Z-b4fixture"], "max_pages": 1000, "crawled_at": WHEN,
         "stage_counters": {"stage4.rows": len(pages)}, "accept_encoding": "gzip, deflate, br",
         "transport": {"curl": False, "proxy": False, "ssh": False, "delay": 0, "concurrency": 6},
         "external_checked": False, "external_links": [], "image_checks": None,
         "tls": {"hosts": tls, "candidates": len(tls), "budget_s": 20, "stopped": None}, "_doc": doc, "pages": pages}
    d.update(kw)
    return d


def tls(host, **kw):
    return dict({"host": host, "port": 443, "ok": True, "error": None, "version": "TLSv1.3", "alpn": "h2",
                 "not_after": "2027-03-01", "not_before": "2026-12-01", "issuer": "Let's Encrypt", "days_left": 85}, **kw)


def lh(host, lcp, cls, fcp, ttfb, bad_opps=False, when="2026-12-06T12:40:00.000Z", score=0.9):
    def ra(score_, n=0, num=0, disp="", top=()):
        return {"score": score_, "mode": "metricSavings", "num": num, "disp": disp, "n": n,
                "top": [{"url": u, "wasted_bytes": 40000, "wasted_ms": None, "total_bytes": 90000} for u in top]}
    ok = ra(1)
    opp = ra(0, 2, 300, "Est savings of 120 KiB", [f"https://{host}/js/big.js"]) if bad_opps else ok
    return {"summary_of": "lighthouse", "lighthouseVersion": "12.8.2", "requestedUrl": f"https://{host}/",
            "finalDisplayedUrl": f"https://{host}/", "fetchTime": when,
            "categories": {"performance": {"score": score}},
            "audits": {"largest-contentful-paint": {"numericValue": lcp, "displayValue": f"{lcp / 1000:.1f} s"},
                       "first-contentful-paint": {"numericValue": fcp, "displayValue": f"{fcp / 1000:.1f} s"},
                       "cumulative-layout-shift": {"numericValue": cls, "displayValue": f"{cls}"},
                       "total-blocking-time": {"numericValue": 100, "displayValue": "100 ms"}},
            "rule_audits": {"server-response-time": dict(ra(1 if ttfb < 600 else 0, 1, ttfb, f"Root document took {ttfb} ms")),
                            "lcp-lazy-loaded": ra(0 if bad_opps else None, 1 if bad_opps else 0) | (
                                {} if bad_opps else {"mode": "notApplicable"}),
                            "prioritize-lcp-image": ra(0.5, 1, 300, "Est savings of 300 ms", [f"https://{host}/img/hero.jpg"])
                            if bad_opps else ok,
                            "font-display": ok, "render-blocking-resources": ok, "unused-javascript": opp,
                            "unused-css-rules": opp, "uses-long-cache-ttl": opp, "uses-text-compression": opp,
                            "unminified-css": ok, "unminified-javascript": ok, "legacy-javascript": ok,
                            "duplicated-javascript": ok, "efficient-animated-content": ok,
                            "uses-optimized-images": ok, "modern-image-formats": ok, "uses-rel-preconnect": ok}}


def dump(d, name):
    with open(os.path.join(HERE, name), "w") as f:
        json.dump(d, f, indent=1)


# ------------------------------------------------------------------------------------------- good
G = "securitygood.example"
good = [page(G, p) for p in ("/", "/roofs/", "/gutters/", "/contact/", "/about/")]
good[3].update(set_cookies=[{"name": "session", "secure": True, "httponly": True, "samesite": "lax", "max_age": 86400,
                             "expires": None, "domain": "", "path": "/"},
                            {"name": "__Host-csrf", "secure": True, "httponly": True, "samesite": "strict",
                             "max_age": None, "expires": None, "domain": "", "path": "/"}], set_cookies_n=2,
               password_inputs=1,
               forms_sec=[{"action": f"https://{G}/login", "method": "post", "password": True}])
# legitimate variants: a GET search form on the same site; Google Maps browser keys are not listed by full-extract
good[1].update(forms_sec=[{"action": "", "method": "get", "password": False}],
               signin_links=[{"brand": "google", "text": "Sign in with Google", "href": "https://accounts.google.com/o/oauth2"}],
               scripts_ext=[{"src": "https://cdn.example/jquery-3.7.1.min.js", "head": False, "async": False,
                             "defer": True, "module": False, "nomodule": False, "integrity": True},
                            {"src": f"https://{G}/js/app.min.js", "head": True, "async": True, "defer": False,
                             "module": False, "nomodule": False, "integrity": False}], scripts_ext_n=2,
               hints={"preconnect": ["https://fonts.googleapis.com", "https://fonts.gstatic.com"], "dns_prefetch": [],
                      "preload": []},
               stylesheets=[{"href": f"https://{G}/css/site.min.css", "head": True, "integrity": False, "media": ""},
                            {"href": "https://fonts.googleapis.com/css2?family=Inter&display=swap", "head": True,
                             "integrity": True, "media": ""}], stylesheets_n=2)
good[2].update(resp_headers=dict(GOOD_HDR, **{"content-encoding": "br"}), meta_referrer=None)
# an old http:// address that redirects to https (sc-http-no-redirect passes)
good.append({"url": f"http://{G}/old-roofs/", "final_url": f"https://{G}/roofs/", "status": 200, "redirected": True,
             "redirect_hops": [{"url": f"http://{G}/old-roofs/", "status": 301}], "content_type": "text/html",
             "internal_links": [], "external_links": []})
# a small answer that needs no compression
good.append(page(G, "/ping/", hdr=dict(GOOD_HDR, **{"content-encoding": ""}), body_bytes=600))
# an ETag alone is a warning (Google revalidates with If-Modified-Since); the good site sends both
for p in good:
    if p.get("etag"):
        p["last_modified"] = "Sat, 05 Dec 2026 12:00:00 GMT"
gd = crawl(G, good, "Fixture: every Security / Performance rule passes (tests/test_rules_security_performance.py; written by "
                    "make-fixtures.py).", [tls(G), tls("www." + G)])
dump(gd, "good-crawl.json")
dump(lh(G, 1900, 0.02, 1100, 300), "good-mobile-4g.json")

# -------------------------------------------------------------------------------------------- bad
B = "securitybad.example"
BAD_HDR = {k: v for k, v in GOOD_HDR.items() if k != "strict-transport-security"}
bad = []


def add(path, hdr=None, **kw):
    p = page(B, path, hdr=dict(BAD_HDR) if hdr is None else hdr, **kw)
    bad.append(p)
    return p


def without(*names, **extra):
    return dict({k: v for k, v in BAD_HDR.items() if k not in names}, **extra)


add("/")
# --- Security
http = add("/http-page/", password_inputs=1,
           forms_sec=[{"action": "", "method": "post", "password": True}])
http.update(url=f"http://{B}/http-page/", final_url=f"http://{B}/http-page/", canonical=f"http://{B}/http-page/")
add("/no-csp/", hdr=without("content-security-policy"))
add("/csp-report-only/", hdr=without("content-security-policy", **{"content-security-policy-report-only": CSP}))
add("/no-frame/", hdr=without("x-frame-options", **{"content-security-policy": CSP.replace("frame-ancestors 'self'; ", "")}))
add("/allow-from/", hdr=without("x-frame-options", **{"x-frame-options": "ALLOW-FROM https://other.example/",
                                                      "content-security-policy": CSP.replace("frame-ancestors 'self'; ", "")}))
add("/no-nosniff/", hdr=without("x-content-type-options"))
add("/no-referrer/", hdr=without("referrer-policy"))
add("/unsafe-url/", hdr=without(**{"referrer-policy": "unsafe-url"}))
add("/form-http/", forms_sec=[{"action": f"http://{B}/send", "method": "post", "password": False}])
add("/search-http/", forms_sec=[{"action": "http://search.other.example/", "method": "get", "password": False}])
add("/secret/", secrets=[{"kind": "Stripe secret key", "masked": "sk_live_… (length 32)", "where": "script",
                          "level": "fail"}], secrets_n=1)
add("/aws-id/", secrets=[{"kind": "AWS access key ID", "masked": "AKIAI… (length 20)", "where": "html",
                          "level": "warn"}], secrets_n=1)
add("/version/", hdr=without(**{"server": "Apache/2.4.41 (Ubuntu)", "x-powered-by": "PHP/8.1.2"}))
add("/no-permissions/", hdr=without("permissions-policy"))
add("/no-coop/", hdr=without("cross-origin-opener-policy"))
add("/csp-weak/", hdr=without(**{"content-security-policy": "default-src 'self'; script-src 'self' 'unsafe-inline'"}))
add("/blank/", blank_links={"n": 2, "unsafe": 1, "samples": ["https://other.example/"]})
add("/paste/", paste_blocked={"n": 1, "samples": ["input password"]})
add("/protocol-relative/", protocol_relative={"n": 1, "samples": ["script src=//cdn.other.example/x.js"]})
add("/cookies/", set_cookies=[{"name": "track", "secure": False, "httponly": False, "samesite": "none",
                               "max_age": 500 * 86400, "expires": None, "domain": "", "path": "/"}], set_cookies_n=1)
add("/cdn-script/", scripts_ext=[{"src": "https://cdn.other.example/lib.js", "head": False, "async": False,
                                  "defer": True, "module": False, "nomodule": False, "integrity": False}])
add("/obfuscated/", inline_js={"n": 1, "bytes": 9000, "ws_share": 0.0, "block_comments": 0, "sourcemap": 0,
                               "obfuscated": [{"bytes": 9000, "entropy": 5.6, "calls": ["eval", "atob"]}]})
add("/signin/", signin_links=[{"brand": "microsoft", "text": "Sign in with Microsoft",
                               "href": "https://login-microsoft.other.example/auth"}])
# --- Performance
add("/uncompressed/", hdr=without("content-encoding"), body_bytes=52000)
add("/dom-big/", dom={"nodes": 2100, "depth": 52, "max_children": 70})
add("/css-many/", stylesheets_n=7, stylesheets=[{"href": f"https://{B}/css/{i}.css", "head": True, "integrity": False,
                                                 "media": ""} for i in range(7)])
add("/js-big/", inline_js={"n": 3, "bytes": 61000, "ws_share": 0.02, "block_comments": 0, "sourcemap": 0, "obfuscated": []})
add("/fonts/", inline_css={"n": 1, "bytes": 900, "ws_share": 0.03, "sourcemap": 0, "font_face": 2, "font_display": 0})
add("/preconnect/", stylesheets=[{"href": "https://fonts.googleapis.com/css2?family=Inter&display=swap", "head": True,
                                  "integrity": False, "media": ""}])
add("/blocking/", scripts_ext=[{"src": f"https://{B}/js/jquery.js", "head": True, "async": False, "defer": False,
                                "module": False, "nomodule": False, "integrity": False}])
add("/gzip/", hdr=without(**{"content-encoding": "gzip"}))
add("/no-cache/", hdr=without("cache-control"), etag=None, last_modified=None)
add("/unminified/", inline_js={"n": 1, "bytes": 4000, "ws_share": 0.22, "block_comments": 3, "sourcemap": 0,
                               "obfuscated": []},
    inline_css={"n": 1, "bytes": 3000, "ws_share": 0.25, "sourcemap": 0, "font_face": 0, "font_display": 0})
add("/tiff/", img_tags=[{"src": f"https://{B}/img/scan.tiff", "alt": "Scan", "w": "800", "h": "600", "loading": "",
                         "lazy": False, "srcset": False, "pic": False}])
add("/gif/", img_tags=[{"src": f"https://{B}/img/spinner.gif", "alt": "Loading", "w": "80", "h": "80", "loading": "",
                        "lazy": False, "srcset": False, "pic": False}])
add("/lazy-first/", img_tags=[{"src": f"https://{B}/img/hero.webp", "alt": "Hero", "w": "800", "h": "600",
                               "loading": "lazy", "lazy": True, "srcset": True, "pic": False}])
add("/polyfill-io/", scripts_ext=[{"src": "https://cdn.polyfill.io/v3/polyfill.min.js", "head": False, "async": False,
                                   "defer": True, "module": False, "nomodule": False, "integrity": False}])
add("/dup-jquery/", scripts_ext=[{"src": f"https://{B}/js/jquery-3.7.1.min.js", "head": False, "async": False,
                                  "defer": True, "module": False, "nomodule": False, "integrity": False},
                                 {"src": f"https://{B}/wp-content/plugins/x/jquery.min.js", "head": False,
                                  "async": False, "defer": True, "module": False, "nomodule": False,
                                  "integrity": False}])
add("/sourcemap/", inline_js={"n": 1, "bytes": 800, "ws_share": 0.02, "block_comments": 0, "sourcemap": 1, "obfuscated": []})
# legitimate variants that must not be listed: a bot-check page (its headers are the firewall's)
add("/challenge/", hdr={}, title="Just a moment...")
bd = crawl(B, bad, "Fixture: every Security / Performance rule fails or warns, one page per case "
                   "(tests/test_rules_security_performance.py; written by make-fixtures.py).",
           [tls(B, ok=False, error="certificate: certificate has expired", version=None, alpn=None, not_after=None,
                issuer=None, days_left=None),
            tls("www." + B, ok=False, error="certificate: unable to get local issuer certificate", version=None,
                alpn=None, not_after=None, issuer=None, days_left=None),
            tls("old." + B, version="TLSv1", alpn="http/1.1"),
            tls("shop." + B, ok=None, error="connect: TimeoutError: timed out", version=None, alpn=None)])
dump(bd, "bad-crawl.json")
dump(lh(B, 5200, 0.31, 2500, 1000, bad_opps=True, score=0.4), "bad-mobile-4g.json")
dump(lh(B, 1200, 0.01, 800, 200, score=0.99), "bad-desktop.json")
print("wrote good-crawl.json, bad-crawl.json and the Lighthouse summaries")
