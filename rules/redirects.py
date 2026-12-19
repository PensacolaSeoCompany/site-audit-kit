"""Redirect rules: meta refresh, script and header redirects, loops, temporary hops, redirects that end in an error,
http:// files on https:// pages, letter-case variants, and the three resource-redirect rules, which read the file
requests of the audit's browser render (render-check.py -> <case>/render.json, rules/renderdata.py). Ids: rd-*.
"""
import re
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host
from rules.core_rules import need3, html_, pages_

CAT = "Redirects"
UNKNOWN_ST = (401, 403, 406, 429)      # a refusal of OUR checker, not a page error


def _on_site(ctx, u):
    h = bare_host(u)
    return h == ctx.site or h.endswith("." + ctx.site)


def _redirect_rows(ctx):
    """Rows the crawl requested that redirected, on this site, not hidden on purpose."""
    return [p for p in pages_(ctx) if (p.get("redirect_hops") or p.get("redirected"))
            and _on_site(ctx, p["url"]) and not ctx.hidden_on_purpose(p["url"])]


def _refresh_target(content):
    """'0; url=/new' -> (delay or None, url or ''). A refresh with no url only reloads the page."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)?\s*[;,]?\s*(?:url\s*=\s*)?['\"]?([^'\"]*)['\"]?\s*$", content or "", re.I)
    if not m:
        return None, ""
    d = m.group(1)
    rest = (m.group(2) or "").strip()
    if rest and not re.search(r"url\s*=", content or "", re.I) and not re.match(r"^[\w/.:?#-]", rest):
        rest = ""
    return (float(d) if d else None), rest


# =================================================================================================
@rule(id="rd-meta-refresh", category=CAT,
      name="Pages that redirect with a meta refresh tag",
      checks="HTML pages that answered 200 with <meta http-equiv=refresh>: one that sends the visitor to "
             "another address is a problem; one that only reloads the page is a warning.",
      why="A meta refresh is a redirect done by the page instead of the server. Google may follow it late, or "
          "treat a delayed one as temporary and keep the old address in search.",
      fix="Replace the tag with a server redirect (301) from the old address to the new one.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A refresh whose address is the page itself counts as a reload. Security check pages "
                      "(sg-captcha) answer 202, not 200, and are not judged.")
def r_meta_refresh(ctx):
    need3(ctx, "http_equiv")
    items = []
    for p in html_(ctx):
        for m in p.get("http_equiv") or []:
            if m.get("name") != "refresh":
                continue
            d, target = _refresh_target(m.get("content"))
            base = p.get("final_url") or p["url"]
            if target and url_key(urljoin(base, target).split("#")[0]) != url_key(base):
                items.append(Item(p["url"], f"refresh after {d if d is not None else '?'} s to {target[:80]}"))
            else:
                items.append(Item(p["url"], f"reloads every {d if d is not None else '?'} s", "warn"))
            break
    return Outcome(len(html_(ctx)), items, population=len(html_(ctx)))


@rule(id="rd-js-redirect", category=CAT,
      name="Pages with a script that sends the browser to another address",
      checks="Inline scripts that set window.location (or call location.replace / location.assign) to a "
             "written address. A warning: the raw page cannot tell whether the script runs on every visit.",
      why="A redirect done by a script only works after the script runs; Google sees it late, and other "
          "crawlers may never see it.",
      fix="If the page always moves, redirect on the server (301). If the script runs only on a click or a "
          "condition, nothing to do.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Most matches sit inside a click handler or a condition (language, login) and are fine; "
                      "that is why it stays a warning. The browser render can confirm a real redirect.")
def r_js_redirect(ctx):
    need3(ctx, "js_redirects")
    items = [Item(p["url"], (p.get("js_redirects") or [""])[0][:120], "warn") for p in html_(ctx) if p.get("js_redirects")]
    return Outcome(len(html_(ctx)), items, population=len(html_(ctx)))


@rule(id="rd-refresh-header", category=CAT,
      name="Pages that redirect with a Refresh server header",
      checks="Addresses whose server answer carries a Refresh header.",
      why="The Refresh header is a non-standard redirect; search engines may not follow it as a move.",
      fix="Replace it with a real server redirect (301 or 308).",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Only the final answer's headers are read.")
def r_refresh_header(ctx):
    rows = [p for p in pages_(ctx) if "refresh_header" in p and p.get("status") is not None]
    if not rows:
        raise NotMeasured("this crawl did not record the Refresh header (made before extract schema 3)")
    items = [Item(p["url"], f"Refresh: {str(p['refresh_header'])[:80]}") for p in rows if p.get("refresh_header")]
    return Outcome(len(rows), items, population=len(rows))


@rule(id="rd-redirect-loop", category=CAT,
      name="Addresses caught in a redirect loop or an endless redirect chain",
      checks="Addresses whose redirects come back to an address already passed (a loop), and addresses whose chain "
             "never ends: a chain still redirecting where the crawl stops following (24 redirects; 25 on the curl "
             "transport) without repeating an address is listed as too long, not as a loop. A last answer that is "
             "still a redirect with no Location to follow is listed too. The note gives the number of redirects.",
      why="A loop serves no page at all. A chain that long is never followed to its end: Google follows 20 "
          "redirects, several AI crawlers 10 or 5, so the page at the end is not reached through this address.",
      fix="Follow the redirect rules for these addresses on the server: break the circle, or point the first "
          "address straight at the final page.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="The crawl sends no cookies, like search crawlers: a site that sets a cookie and redirects "
                      "back loops for crawlers, but not for a returning visitor. Login, cart and account addresses "
                      "are skipped. On crawls made before extract schema 9 (they gave up after 10 redirects) a "
                      "loop is still reported, but an address that stopped at that limit without repeating is not "
                      "judged (not measured when nothing else is listed).")
def r_redirect_loop(ctx):
    rows = [p for p in pages_(ctx) if _on_site(ctx, p["url"]) and not ctx.hidden_on_purpose(p["url"])]
    if any(p.get("status") is None for p in rows) and not any("fetch_error" in p for p in pages_(ctx)):
        n = sum(1 for p in rows if p.get("status") is None)
        raise NotMeasured(f"{n} address(es) did not load and this crawl did not record why "
                          "(made before extract schema 3)")
    new = any("redirect_hops_n" in p for p in pages_(ctx))
    items, unjudged = [], 0
    for p in rows:
        hops = [h.get("url") for h in (p.get("redirect_hops") or p.get("loop_hops") or []) if isinstance(h, dict)]
        keys = [url_key(u) for u in hops + ([p.get("final_url")] if p.get("status") is not None and p.get("final_url") else [])]
        st, err = p.get("status"), str(p.get("fetch_error") or "")
        n = p.get("redirect_hops_n") if isinstance(p.get("redirect_hops_n"), int) else len(hops)
        if len(keys) != len(set(keys)):
            items.append(Item(p["url"], f"loop after {len(hops)} hop(s)"))
        elif re.search(r"redirect", err, re.I):
            if not new:
                # a crawl before extract schema 9 gave up after 10 redirects: a long chain cannot be told from a loop
                unjudged += 1
                continue
            # aiohttp gives up when the last allowed 3xx ARRIVES: that one is answered, not followed
            items.append(Item(p["url"], f"chain too long: still redirecting after {max(0, n - 1)} redirect(s) "
                                        "followed, without repeating an address (where the crawl stops following)"))
        elif isinstance(st, int) and 300 <= st < 400 and (p.get("redirected") or hops):
            mx = (ctx.crawl.get("transport") or {}).get("max_redirects")
            if new and isinstance(mx, int) and n >= mx:
                # curl follows its whole --max-redirs, then answers with the next 3xx
                items.append(Item(p["url"], f"chain too long: still {st} after {n} redirect(s) followed, without "
                                            "repeating an address (where the crawl stops following)"))
            else:
                items.append(Item(p["url"], f"still {st} after {len(hops)} hop(s)"))
    if unjudged and not items:
        raise NotMeasured(f"{unjudged} address(es) stopped at the 10-redirect limit of a crawl made before extract "
                          "schema 9 (redirect_hops_n not recorded): a long chain cannot be told from a loop")
    return Outcome(len(rows) - unjudged, items, population=len(rows),
                   note=(f"{unjudged} address(es) not judged: stopped at the 10-redirect limit of a crawl made before "
                         "extract schema 9" if unjudged else ""))


@rule(id="rd-temporary-redirect", category=CAT,
      name="Redirects marked temporary (302, 303, 307)",
      checks="Addresses the crawl reached (links and sitemap) whose redirect chain has a temporary hop.",
      why="A temporary redirect tells Google the old address will come back, so it may keep the old address in "
          "search longer.",
      fix="Use 301 (or 308) for moves that are permanent.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="Some temporary redirects are right: a language or location choice, a sale page, a "
                      "logged-in area. Login, cart and account addresses are skipped. A warning.")
def r_temporary(ctx):
    rows = _redirect_rows(ctx)
    items = []
    for p in rows:
        tmp = [h for h in (p.get("redirect_hops") or []) if isinstance(h, dict) and h.get("status") in (302, 303, 307)]
        if tmp:
            items.append(Item(p["url"], f"{tmp[0]['status']} at {str(tmp[0].get('url'))[:80]}", "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="rd-redirect-to-error", category=CAT,
      name="Redirects that end on an error page",
      checks="Addresses that redirect and end on an answer of 400 or more. 401, 403, 406 and 429 are refusals "
             "of our checker and are not counted.",
      why="Visitors and Google follow the redirect and land on an error.",
      fix="Point the redirect at a page that loads, or remove it and fix the links to it.",
      needs="crawl", audience="client", max_severity="high",
      overlaps="build-crawl-report.js broken internal links (every non-200 target, re-checked live) and "
               "checks-to-findings.py broken-link finding",
      false_positives="A target that failed once may load on a second try; the broken-link findings re-check live.")
def r_redirect_to_error(ctx):
    rows = _redirect_rows(ctx)
    items, unknown = [], 0
    for p in rows:
        st = p.get("status")
        if isinstance(st, int) and st >= 400:
            if st in UNKNOWN_ST:
                unknown += 1
                continue
            items.append(Item(p["url"], f"redirects to {str(p.get('final_url'))[:80]} ({st})"))
    return Outcome(len(rows), items, population=len(rows),
                   note=f"{unknown} redirect(s) ended on a refusal of our checker (not counted)" if unknown else "")


@rule(id="rd-http-resource-on-https", category=CAT,
      name="Secure pages that load files from http:// addresses",
      checks="https:// pages whose stylesheets or scripts (a problem) or images (a warning) are written with "
             "http://.",
      why="Browsers block http:// stylesheets and scripts on a secure page, so the page can break; images are "
          "upgraded or shown with a 'not secure' warning. Each also costs a redirect.",
      fix="Change these file addresses to https:// (or to a path starting with /).",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Pages served on http:// are not judged. A file host with no https at all needs another "
                      "source, not just the s.")
def r_http_resources(ctx):
    need3(ctx, "http_resources")
    pages = [p for p in html_(ctx) if urlsplit(p.get("final_url") or p["url"]).scheme == "https"]
    items = []
    for p in pages:
        r = p.get("http_resources") or {}
        act = (r.get("css") or []) + (r.get("js") or [])
        if act:
            items.append(Item(p["url"], f"{len(act)} stylesheet/script on http://, e.g. {act[0][:80]}"))
        elif r.get("img"):
            items.append(Item(p["url"], f"{len(r['img'])} image(s) on http://, e.g. {r['img'][0][:80]}", "warn"))
    return Outcome(len(pages), items, population=len(html_(ctx)))


@rule(id="rd-case-variant-served", category=CAT,
      name="Page served at an address that differs from its canonical only in letter case",
      checks="Pages whose final address and canonical differ only in upper or lower case letters.",
      why="/About and /about are two addresses to Google. Serving both splits links and lets copies into search.",
      fix="Redirect (301) every other spelling to the canonical one.",
      needs="crawl", audience="client", max_severity="low",
      false_positives="A request in another case that redirects to the canonical spelling is correct and passes. "
                      "A warning.")
def r_case_variant(ctx):
    checked, items = 0, []
    for p in html_(ctx):
        c = ctx.canonical_of(p)
        if not c:
            continue
        checked += 1
        a, b = url_key(p.get("final_url") or p["url"]), url_key(c)
        if a != b and a.lower() == b.lower():
            items.append(Item(p["url"], f"served at {a[:70]}, canonical {b[:70]}", "warn"))
    return Outcome(checked, items, population=len(html_(ctx)))


# ---- the file requests of the browser render (render-check.py -> <case>/render.json, rules/renderdata.py)
_FILE_TYPES = ("Script", "Stylesheet", "Image", "Font", "Media")
_CDN_PATH = re.compile(r"/cdn-cgi/", re.I)          # the CDN's own files (Cloudflare challenge scripts), not the site's
_RES_FP = ("A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to "
           "two pages the crawl read with no words), one browser load each, not the whole site. Pages the browser "
           "could not load, bot-check pages and answers 401, 403 or 429 are left out (unknown). The CDN's own files "
           "(/cdn-cgi/) are not judged.")


def _redirected_files(ctx):
    """-> (pages judged, [(page, request row)]) for scripts, stylesheets, images, fonts and media that redirected."""
    from rules import renderdata as R
    pages = R.sample(ctx)
    out = []
    for p in pages:
        for r in (p.desktop.get("requests") or {}).get("redirected") or []:
            if r.get("type") in _FILE_TYPES and not _CDN_PATH.search(r.get("url") or "") and not any(
                    _CDN_PATH.search(h.get("url") or "") for h in r.get("hops") or []):
                out.append((p, r))
    return pages, out


def _res_note(ctx, pages):
    from rules import renderdata as R
    return R.sample_note(ctx, len(pages))


@rule(id="rd-resource-redirect-broken", category=CAT,
      name="Page files that redirect to an error",
      checks="Scripts, stylesheets, images and fonts the browser requested while rendering the page whose request "
             "redirects and ends on 4xx or 5xx (or does not load): this site's files are a problem, other sites' files "
             "a warning.",
      why="The page loads without that file: missing styling, a broken feature or a missing image.",
      fix="Point the page at the file's working address.",
      needs="render", audience="client", max_severity="medium",
      false_positives=_RES_FP + " A final answer of 401, 403, 406 or 429 is unknown, not an error.")
def r_resource_broken(ctx):
    pages, rows = _redirected_files(ctx)
    items = []
    for p, r in rows:
        st, err = r.get("status"), r.get("error")
        if r.get("loop") or st in UNKNOWN_ST:
            continue
        if (isinstance(st, int) and st >= 400) or (err and "ERR_ABORTED" not in err):
            first = (r.get("hops") or [{}])[0].get("url") or r.get("url")
            items.append(Item(p.url, f"{r.get('type')} {first[:90]} redirects to {st or err}",
                              "fail" if _on_site(ctx, first) else "warn"))
    return Outcome(len(pages), items, population=len(pages), note=_res_note(ctx, pages))


@rule(id="rd-resource-redirect-loop", category=CAT,
      name="Page files caught in a redirect loop",
      checks="Scripts, stylesheets, images and fonts the browser requested while rendering the page whose request "
             "redirects back to an address it already passed (or that the browser gave up on: too many redirects).",
      why="The browser gives up and the page loads without the file.",
      fix="Fix the redirect for that file so it ends on the file itself.",
      needs="render", audience="client", max_severity="medium",
      false_positives=_RES_FP)
def r_resource_loop(ctx):
    pages, rows = _redirected_files(ctx)
    items = [Item(p.url, f"{r.get('type')} {((r.get('hops') or [{}])[0].get('url') or r.get('url'))[:90]} loops "
                         f"({len(r.get('hops') or [])} redirects)") for p, r in rows if r.get("loop")]
    return Outcome(len(pages), items, population=len(pages), note=_res_note(ctx, pages))


@rule(id="rd-resource-redirect-chain", category=CAT,
      name="Page files reached through two or more redirects",
      checks="This site's scripts, stylesheets, images and fonts the browser requested while rendering the page whose "
             "request passes two or more redirects (one hop passes).",
      why="Each hop adds a round trip before the file loads.",
      fix="Write the file's final address in the page.",
      needs="render", audience="client", max_severity="low",
      false_positives=_RES_FP + " Other sites' files are not judged (advertising and tracking pixels hop through "
                      "several addresses by design).")
def r_resource_chain(ctx):
    pages, rows = _redirected_files(ctx)
    items = []
    for p, r in rows:
        first = (r.get("hops") or [{}])[0].get("url") or r.get("url") or ""
        if len(r.get("hops") or []) >= 2 and not r.get("loop") and _on_site(ctx, first):
            items.append(Item(p.url, f"{r.get('type')} {first[:90]}: {len(r['hops'])} redirects"))
    return Outcome(len(pages), items, population=len(pages), note=_res_note(ctx, pages))


CLIENT_TITLES = {
    "rd-meta-refresh": ("1 page uses a refresh tag in its code instead of a server redirect",
                        "{n} pages use a refresh tag in their code instead of a server redirect"),
    "rd-refresh-header": ("1 address redirects with a header search engines may not follow",
                          "{n} addresses redirect with a header search engines may not follow"),
    "rd-redirect-loop": ("1 address is caught in a redirect loop or a chain too long to follow",
                         "{n} addresses are caught in a redirect loop or a chain too long to follow"),
    "rd-http-resource-on-https": ("1 secure page loads files from unencrypted addresses",
                                  "{n} secure pages load files from unencrypted addresses"),
    "rd-resource-redirect-broken": ("1 page loads a file that redirects to an error",
                                    "{n} pages load files that redirect to an error"),
    "rd-resource-redirect-chain": ("1 page loads a file through two or more redirects",
                                   "{n} pages load files through two or more redirects"),
    "rd-resource-redirect-loop": ("1 page loads a file caught in a redirect loop",
                                  "{n} pages load files caught in a redirect loop"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
