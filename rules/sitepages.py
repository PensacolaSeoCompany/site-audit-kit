"""Shared helpers of the site-page rules (Internationalization, Social, E-E-A-T, AI/GEO readiness).

need8(ctx, *fields)   the rule needs a field of extract schema 8 ; older crawl = not measured
pages(ctx)            the pages these rules judge: security.real (HTML 200, each address once, ?utm copies and
                      bot-check pages left out), pages hidden on purpose (login, cart, search) left out
indexed(ctx)          pages() that do not carry noindex
site_links(ctx)       every <a href> of the judged pages, internal and external: [(page, link dict)]
find_page(ctx, kind)  -> (address, how) of a page of one kind (about, contact, privacy, terms, editorial) found in the
                      crawl's addresses or in the links of its pages, else None
business_site(ctx)    -> (True | None, basis): the crawl shows a business behind the site (local evidence, or an
                      Organization node with its own address or phone), or unknown
articles(ctx)         [(page, Article-type JSON-LD node)] of the judged pages
"""
import re
from urllib.parse import urlsplit, unquote

from rules.core import NotMeasured
from rules.core_rules import html_
from rules.security import real
from rules.links import links_of
from rules.schema import all_nodes, top_nodes, types_of, ARTICLE


def need8(ctx, *names):
    """Fields added by extract schema 8. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 8)")


def pages(ctx):
    if not hasattr(ctx, "_memo_site_pages"):
        ctx._memo_site_pages = [p for p in real(ctx) if not ctx.hidden_on_purpose(p["url"])]
    return ctx._memo_site_pages


def indexed(ctx):
    return [p for p in pages(ctx) if not ctx.noindex(p)]


def site_links(ctx):
    if not hasattr(ctx, "_memo_site_links"):
        ctx._memo_site_links = [(p, l) for p in pages(ctx) for kind in ("internal_links", "external_links")
                         for l in links_of(p, kind)]
    return ctx._memo_site_links


def path_segments(u):
    try:
        return [unquote(s).lower() for s in (urlsplit(u).path or "").split("/") if s]
    except ValueError:
        return []


# Page kinds a business site normally has. Path: a whole path segment (with or without .html/.php); anchor: the whole
# link text. English words only: on a site whose home page is in another language, a page not found is not measured.
_EXT = r"(?:\.(?:html?|php|aspx?))?"
KINDS = {
    "about": (re.compile(r"^(about|about[-_]us|aboutus|about[-_][a-z0-9-]+|who[-_]we[-_]are|our[-_]story|our[-_]team|"
                         r"meet[-_]the[-_]team|our[-_]company|company)" + _EXT + "$"),
              re.compile(r"^\s*(about|about us|about me|who we are|our story|our team|meet the team|our company)\s*$", re.I)),
    "contact": (re.compile(r"^(contact|contact[-_]us|contactus|contact[-_][a-z0-9-]+|get[-_]in[-_]touch|reach[-_]us)"
                           + _EXT + "$"),
                re.compile(r"^\s*(contact|contact us|contact me|get in touch|reach us)\s*$", re.I)),
    "privacy": (re.compile(r"(privacy|datenschutz|privacidad|confidentialite|privacybeleid)"),
                re.compile(r"\bprivacy\b", re.I)),
    "terms": (re.compile(r"^(terms|tos|terms[-_].*|.*[-_]terms|conditions|.*terms[-_]of[-_](service|use).*|"
                         r"terms[-_]and[-_]conditions|legal)" + _EXT + "$"),
              re.compile(r"\b(terms( of (service|use))?|terms (and|&) conditions|conditions of use)\b", re.I)),
    "editorial": (re.compile(r"(editorial|fact[-_]check|corrections[-_]policy|ethics[-_]policy|our[-_]standards|"
                             r"review[-_]process|how[-_]we[-_]review)"),
                  re.compile(r"\b(editorial (policy|guidelines|standards|process)|fact[- ]check(ing)? (policy|process)|"
                             r"corrections policy|how we (review|test))\b", re.I)),
}


def find_page(ctx, kind):
    """-> (address, how) for the first crawled address or link (internal or external: a privacy policy hosted by a
    policy service counts) of this kind, else None."""
    path_rx, text_rx = KINDS[kind]
    for p in ctx.pages:
        if p.get("status") == 200 and any(path_rx.search(s) for s in path_segments(p["url"])[-1:]):
            return p["url"], "crawled address"
    for p, l in site_links(ctx):
        h = l.get("href") or ""
        segs = path_segments(h)
        if (segs and path_rx.search(segs[-1])) or text_rx.search(l.get("anchor") or ""):
            return h, f"linked from {p['url']}"
    return None


def home(ctx):
    """The home page row that answered 200 (a redirected seed: its 200 destination), or None."""
    h = ctx.home
    if h and h.get("status") != 200 and h.get("final_url"):
        h = ctx.page(h["final_url"]) or h
    return h if h and h.get("status") == 200 else None


def english_home(ctx):
    """True when the home page says it is English, or says nothing and its title is plain ASCII."""
    h = home(ctx) or {}
    lang = (h.get("lang") or "").strip().lower()
    if lang:
        return lang.split("-")[0].split("_")[0] == "en"
    return (h.get("title") or "").isascii()


def need_home(ctx):
    h = home(ctx)
    if not h:
        raise NotMeasured("the home page was not read on this crawl")
    return h


_ORG_TYPES = {"organization", "corporation", "ngo", "educationalorganization", "onlinebusiness", "onlinestore",
              "medicalorganization", "sportsorganization", "performinggroup"}


def _own_contact(n):
    """The node carries its OWN address or telephone (a non-empty value on the node itself)."""
    a, t = n.get("address"), n.get("telephone")
    has_a = (isinstance(a, str) and a.strip()) or (isinstance(a, dict) and any(
        isinstance(v, str) and v.strip() for k, v in a.items() if not k.startswith("@"))) or (
        isinstance(a, list) and any(isinstance(x, (dict, str)) and x for x in a))
    has_t = (isinstance(t, str) and t.strip()) or (isinstance(t, list) and any(isinstance(x, str) and x.strip() for x in t))
    return bool(has_a or has_t)


def business_site(ctx):
    """True only with evidence of a business behind THIS site (a Yoast or Rank Math Organization node on a
    blog, a news site's publisher and the listed businesses' tel: links of a directory are not that evidence):
      * site_identity calls the site local (a LocalBusiness type in the markup, or a 'City, ST'
        locality in the home title or description), or
      * a graph-level Organization-type node (not a nested publisher or author) that carries its own address or
        telephone.
    None = unknown (a blog, a news site, a directory, a hobby site: no about, contact or privacy duty is judged)."""
    import site_identity as si
    kind, basis = si.site_type(ctx.crawl)
    if kind == "local":
        return True, basis
    for p in pages(ctx):
        for n in top_nodes(p.get("jsonld_data") or []):
            t = types_of(n)
            if (t & _ORG_TYPES or any(x.endswith("organization") for x in t) or t & si.LOCAL_SUBTYPES) \
                    and _own_contact(n):
                return True, f"schema type {sorted(t)[0]} with its own address or phone on {p['url']}"
    return None, basis


def need_business(ctx):
    ok, basis = business_site(ctx)
    if not ok:
        raise NotMeasured(f"the crawl does not show a business behind this site ({basis}); these pages are a "
                          "business site's duty")
    return basis


def jsonld_nodes(p):
    return all_nodes(p.get("jsonld_data") or [])


def articles(ctx):
    """[(page, first Article / BlogPosting / NewsArticle node)] of the indexable judged pages."""
    if not hasattr(ctx, "_memo_articles"):
        out = []
        for p in indexed(ctx):
            n = next((n for n in jsonld_nodes(p) if types_of(n) & ARTICLE), None)
            if n is not None:
                out.append((p, n))
        ctx._memo_articles = out
    return ctx._memo_articles


def need_jsonld(ctx):
    rows = html_(ctx) or ctx.pages
    if not rows or not any("jsonld_data" in p for p in rows):
        raise NotMeasured("this crawl did not record jsonld_data (made before extract schema 4)")
