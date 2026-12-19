"""Internationalization rules: language codes and hreflang annotations. Ids: in-*.

Measured elsewhere (no second rule):
  * the <html lang> attribute missing, empty or malformed: ax-page-language (POINTERS). This module adds only what goes
    beyond it: a well-formed code that names no language or no country (in-lang-unknown-code).
  * rules/crawl.py judges hreflang across pages: targets that are noindexed (cr-hreflang-target-noindex) or blocked by
    robots.txt (cr-hreflang-target-robots-blocked, and its mirror), pages that disagree about a page's language
    (cr-hreflang-incoming-codes-disagree), one-way pairs (cr-hreflang-no-return-link). This module adds the rest:
    codes, relative, broken and redirecting targets, conflicts on one page, the page's own entry, x-default, hreflang on
    a noindexed page, targets that are not canonical, the Link-header method.
Hreflang codes are judged as Google documents them: an ISO 639-1 language, optionally an ISO 15924 script, optionally
an ISO 3166-1 alpha-2 region, in any case, or x-default. Hreflang in the XML sitemap is not read by these rules.
"""
import re
from collections import defaultdict
from urllib.parse import urljoin, urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import strip_slash_key
from rules.core_rules import html_
from rules.crawl import need_fields
from rules.a11y import _LANG as AX_LANG_FORM
from rules.links import UNKNOWN_ST, links_of, on_site
from rules.sitepages import need8, pages, indexed

CAT = "Internationalization"

POINTERS = [
    {"category": CAT, "subject": "Pages without a valid <html lang>", "points_at": "ax-page-language",
     "why": "It judges the <html lang> of every crawled page (missing, empty or not a language code); a well-formed "
            "code that names no language or no country is in-lang-unknown-code."},
]

# ISO 639-1 (two-letter languages), with the deprecated codes browsers still accept (in, iw, ji, jw, mo, sh).
ISO639_1 = set((
    "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en "
    "eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv "
    "ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne "
    "ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st "
    "su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu "
    "in iw ji jw mo sh").split())
# ISO 3166-1 alpha-2 (the 249 assigned codes) and XK (Kosovo, in common use).
ISO3166 = set((
    "ad ae af ag ai al am ao aq ar as at au aw ax az ba bb bd be bf bg bh bi bj bl bm bn bo bq br bs bt bv bw by bz ca "
    "cc cd cf cg ch ci ck cl cm cn co cr cu cv cw cx cy cz de dj dk dm do dz ec ee eg eh er es et fi fj fk fm fo fr ga "
    "gb gd ge gf gg gh gi gl gm gn gp gq gr gs gt gu gw gy hk hm hn hr ht hu id ie il im in io iq ir is it je jm jo jp "
    "ke kg kh ki km kn kp kr kw ky kz la lb lc li lk lr ls lt lu lv ly ma mc md me mf mg mh mk ml mm mn mo mp mq mr ms "
    "mt mu mv mw mx my mz na nc ne nf ng ni nl no np nr nu nz om pa pe pf pg ph pk pl pm pn pr ps pt pw py qa re ro rs "
    "ru rw sa sb sc sd se sg sh si sj sk sl sm sn so sr ss st sv sx sy sz tc td tf tg th tj tk tl tm tn to tr tt tv tw "
    "tz ua ug um us uy uz va vc ve vg vi vn vu wf ws ye yt za zm zw xk").split())
# BCP 47 region subtags that are not countries but are registered (European Union, United Nations): fine in <html lang>,
# not a country code for hreflang.
BCP47_GROUPS = {"eu", "un", "ez"}
_ALPHA = re.compile(r"^[a-z]+$")


def lang_subtags(v):
    """-> (problems, warnings) for a well-formed <html lang> code: the language and region subtags must exist.
    Three-letter languages (ISO 639-2/3: fil, haw, yue) are not judged; private-use and grandfathered tags neither."""
    parts = (v or "").strip().lower().split("-")
    lang = parts[0]
    if lang in ("x", "i") or len(lang) not in (2, 3) or not _ALPHA.match(lang):
        return [], []
    bad, warn = [], []
    if len(lang) == 2 and lang not in ISO639_1:
        bad.append(f"'{lang}' is not a language code")
    for s in parts[1:]:
        if s in ("x",):
            break                                  # private use follows
        if len(s) == 2 and _ALPHA.match(s) and s not in ISO3166 and s not in BCP47_GROUPS:
            warn.append(f"'{s.upper()}' is not a country code" + (" (the United Kingdom is GB)" if s == "uk" else ""))
    return bad, warn


def hreflang_code(v):
    """-> (level, why) for one hreflang value: (None, '') when Google can use it; 'fail' when it cannot; 'warn' for a
    three-letter language or a group region (EU, UN), which Google does not document."""
    raw = (v or "").strip()
    c = raw.lower()
    if not c:
        return "fail", "empty hreflang value"
    if c == "x-default":
        return None, ""
    if "_" in c:
        return "fail", f"'{raw}' uses an underscore (write {raw.replace('_', '-')})"
    parts = c.split("-")
    lang, rest = parts[0], parts[1:]
    if not _ALPHA.match(lang) or len(lang) not in (2, 3):
        return "fail", f"'{raw}' does not start with a language code"
    if len(lang) == 2 and lang not in ISO639_1:
        return "fail", f"'{raw}': '{lang}' is not a language code"
    level, why = None, ""
    if len(lang) == 3:
        level, why = "warn", f"'{raw}': a three-letter language code (Google documents ISO 639-1 two-letter codes)"
    if rest and len(rest[0]) == 4 and _ALPHA.match(rest[0]):
        rest = rest[1:]                            # script (Hans, Hant, Latn ...)
    if len(rest) > 1:
        return "fail", f"'{raw}' has more parts than language, script and region"
    if rest:
        r = rest[0]
        if r.isdigit():
            return "fail", f"'{raw}': a numeric region ({r}) is not an hreflang region (use a country code)"
        if not (len(r) == 2 and _ALPHA.match(r)):
            return "fail", f"'{raw}': '{r}' is not a country code"
        if r in BCP47_GROUPS:
            return "warn", f"'{raw}': {r.upper()} is a group of countries, not a country code"
        if r not in ISO3166:
            return "fail", f"'{raw}': '{r.upper()}' is not a country code" + (" (the United Kingdom is GB)" if r == "uk" else "")
    return level, why


def _abs(base, href):
    try:
        u = urljoin(base, (href or "").strip()).split("#")[0]
    except ValueError:
        return None
    return u if u.startswith(("http://", "https://")) and urlsplit(u).hostname else None


def entries(p):
    """The page's hreflang links as written: [(lang as written, href as written, resolved absolute url or None)]."""
    base = p.get("final_url") or p["url"]
    return [((h.get("lang") or ""), (h.get("href") or ""), _abs(base, h.get("href")))
            for h in p.get("hreflang") or [] if isinstance(h, dict)]


def self_keys(p):
    return {strip_slash_key(p["url"]), strip_slash_key(p.get("final_url") or p["url"])}


def hl_pages(ctx, noindexed=False):
    """Judged pages that declare hreflang links (indexable ones unless noindexed=True)."""
    need_fields(ctx, "hreflang")
    rows = pages(ctx) if noindexed else indexed(ctx)
    return [p for p in rows if p.get("hreflang")]


def primary(code):
    return (code or "").strip().lower().replace("_", "-").split("-")[0]


# ========================================================================================================= client
@rule(id="in-lang-unknown-code", category=CAT,
      name="Page language codes that name no language or no country",
      checks="The <html lang> of every crawled page that is written as a language code (ax-page-language judges a "
             "missing or malformed one): a two-letter language that does not exist (lang=\"gb\", \"jp\") is a problem; "
             "a region that is not a country code (en-UK: the United Kingdom is GB) is a warning.",
      why="Screen readers and browser translation read the language from this code; a code that names no language is "
          "the same as none.",
      fix="Use the language's two-letter code, and a country code after it only when it matters: en, en-GB, ja, pt-BR.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Three-letter languages (fil, haw, yue), private-use and old registered tags are not judged; "
                      "registered groups (EU, UN) and three-digit regions (es-419) are valid in a page language. "
                      "Deprecated codes browsers still accept (in, iw, ji) pass.")
def r_lang_code(ctx):
    rows = [p for p in pages(ctx) if "lang" in p]
    if not rows:
        raise NotMeasured("this crawl did not record the page language")
    checked, items = 0, []
    for p in rows:
        v = (p.get("lang") or "").strip()
        if not v or not AX_LANG_FORM.match(v):
            continue                                  # missing or malformed: ax-page-language
        checked += 1
        bad, warn = lang_subtags(v)
        if bad:
            items.append(Item(p["url"], f"lang=\"{v[:30]}\": " + "; ".join(bad + warn)))
        elif warn:
            items.append(Item(p["url"], f"lang=\"{v[:30]}\": " + "; ".join(warn), "warn"))
    return Outcome(checked, items, population=len(rows))


@rule(id="in-hreflang-bad-code", category=CAT,
      name="Language links with a code Google cannot read",
      checks="Every <link rel=alternate hreflang> of indexable pages: an empty value, an underscore (en_US), a "
             "language that is not a two-letter ISO 639-1 code, a region that is not a country code (en-UK, es-419) "
             "or extra parts are problems; a three-letter language or a group region (EU) is a warning.",
      why="Google ignores an hreflang line whose code it cannot read, so that language version drops out of the set.",
      fix="Write each code as language or language-COUNTRY: en, en-GB, es-MX, zh-Hant, x-default.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Codes compare in any case (en-gb = en-GB). 'uk' alone is Ukrainian, a valid code. Pages that "
                      "carry noindex are left out (their annotations are moot).")
def r_hl_code(ctx):
    rows = hl_pages(ctx)
    items = []
    n = 0
    for p in rows:
        probs, warns = [], []
        for lang, href, _ in entries(p):
            n += 1
            lvl, why = hreflang_code(lang)
            if lvl == "fail" and why not in probs:
                probs.append(why)
            elif lvl == "warn" and why not in warns:
                warns.append(why)
        if probs:
            items.append(Item(p["url"], "; ".join((probs + warns)[:4])))
        elif warns:
            items.append(Item(p["url"], "; ".join(warns[:4]), "warn"))
    return Outcome(len(rows), items, population=len(html_(ctx)), note=f"{n} hreflang line(s) on {len(rows)} page(s)")


@rule(id="in-hreflang-relative-url", category=CAT,
      name="Language links written as relative addresses",
      checks="hreflang links whose href is not a full address with http:// or https:// (/fr/, fr/page, "
             "//example.com/fr/).",
      why="Google requires fully written addresses in hreflang; a relative one can make it drop the annotation.",
      fix="Write every hreflang href in full: https://example.com/fr/.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="An empty or javascript: href is the broken-target rule's. Pages that carry noindex are left "
                      "out.")
def r_hl_relative(ctx):
    rows = hl_pages(ctx)
    items = []
    for p in rows:
        rel = [href for _, href, _ in entries(p) if href.strip() and not href.strip().lower().startswith(("http://", "https://"))
               and not href.strip().lower().startswith(("javascript:", "#", "mailto:", "data:"))]
        if rel:
            items.append(Item(p["url"], f"{len(rel)} relative href(s), e.g. {rel[0][:80]}"))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-target-broken", category=CAT,
      name="Language links that point at a broken address",
      checks="hreflang hrefs that are empty, only a #fragment, javascript:, another protocol or not an address, and "
             "targets the crawl fetched that answered 404, 410 or a server error (5xx); a target that gave no answer "
             "is a warning.",
      why="A language version that does not load cannot be shown to anyone, and Google drops the pair.",
      fix="Point each hreflang link at the live address of that language version, or remove it.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Targets the crawl did not fetch are not judged (none fetched and no bad href = not measured). "
                      "Answers 401, 403, 429 and other refusals of our crawler are unknown, never broken.")
def r_hl_broken(ctx):
    rows = hl_pages(ctx)
    items, judged_targets, bad_forms = [], 0, 0
    for p in rows:
        bad, warn = [], []
        for lang, href, u in entries(p):
            h = href.strip()
            if not h or h.startswith("#") or h.lower().startswith(("javascript:", "mailto:", "data:", "tel:")) or u is None:
                bad.append(f"{lang or '?'} -> {h[:60] or '(empty)'}")
                bad_forms += 1
                continue
            if strip_slash_key(u) in self_keys(p):
                continue
            r = ctx.row(u)
            if not r:
                continue
            st = r.get("status")
            if st is not None and st in UNKNOWN_ST:
                continue
            judged_targets += 1
            if st is None:
                warn.append(f"{lang} -> {u[:80]} (no answer)")
            elif st in (404, 410) or st >= 500:
                bad.append(f"{lang} -> {u[:80]} ({st})")
        if bad:
            items.append(Item(p["url"], "; ".join(bad[:3])))
        elif warn:
            items.append(Item(p["url"], "; ".join(warn[:3]), "warn"))
    if rows and not judged_targets and not bad_forms:
        raise NotMeasured("no hreflang target was fetched by the crawl, and every href is a usable address")
    return Outcome(len(rows), items, population=len(html_(ctx)),
                   note=f"{judged_targets} fetched target(s) judged" if rows else "")


@rule(id="in-hreflang-target-redirects", category=CAT,
      name="Language links that point at an address that redirects",
      checks="hreflang targets the crawl fetched that answered with a redirect, and http:// targets on an https page "
             "(they redirect on almost every site).",
      why="Google wants hreflang to name the final address; a redirect makes it guess which page the pair means.",
      fix="Write the final address (the one the redirect lands on) in each hreflang link.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A warning only: Google usually follows one redirect. Targets the crawl did not fetch are judged "
                      "only by their http:// form.")
def r_hl_redirect(ctx):
    rows = hl_pages(ctx)
    items = []
    for p in rows:
        hits = []
        https = (p.get("final_url") or p["url"]).startswith("https://")
        for lang, href, u in entries(p):
            if not u:
                continue
            r = ctx.row(u)
            if r and r.get("redirected") and strip_slash_key(u) not in self_keys(p):
                hits.append(f"{lang} -> {u[:80]} redirects to {(r.get('final_url') or '?')[:80]}")
            elif https and u.startswith("http://"):
                hits.append(f"{lang} -> {u[:80]} (http on an https page)")
        if hits:
            items.append(Item(p["url"], "; ".join(hits[:3]), "warn"))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-conflict", category=CAT,
      name="Language links on one page that contradict each other",
      checks="On one page: one hreflang code that names two different addresses, or one address named with codes of "
             "two different languages (the page itself included).",
      why="Google cannot tell which page is for which searchers, and may ignore the whole set.",
      fix="Give every language-country code one address, and every address one language.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Not a conflict (Google allows them): x-default naming the same address as a language code; one "
                      "address named for several countries of one language (en-GB and en-IE); the same line written "
                      "twice. Addresses compare without www., scheme and trailing slash; codes in any case.")
def r_hl_conflict(ctx):
    rows = hl_pages(ctx)
    items = []
    for p in rows:
        by_code, by_url = defaultdict(set), defaultdict(set)
        names = {}
        for lang, _, u in entries(p):
            c = lang.strip().lower()
            if not u or not c:
                continue
            k = strip_slash_key(u)
            names.setdefault(k, u)
            by_code[c].add(k)
            if c != "x-default":
                by_url[k].add(c)
        why = [f"{c} names {len(v)} addresses" for c, v in by_code.items() if len(v) > 1]
        for k, cs in by_url.items():
            if len({primary(c) for c in cs}) > 1:
                who = "this page" if k in self_keys(p) else names[k][:70]
                why.append(f"{who} is named as {', '.join(sorted(cs))}")
        if why:
            items.append(Item(p["url"], "; ".join(why[:3])))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-no-self-reference", category=CAT,
      name="Language link sets that leave out the page itself",
      checks="Indexable pages with hreflang links where no link names the page itself.",
      why="Google asks each language version to list every version, itself included; without its own line the page "
          "may not be counted in the set.",
      fix="Add an hreflang line for the page's own language that points at its own address.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A warning only. Addresses compare without www., scheme and trailing slash, so a self line that "
                      "differs only in those passes (the redirect rule notes an http one). That the other versions "
                      "link back is cr-hreflang-no-return-link.")
def r_hl_self(ctx):
    rows = hl_pages(ctx)
    items = []
    for p in rows:
        if not any(u and strip_slash_key(u) in self_keys(p) for _, _, u in entries(p)):
            items.append(Item(p["url"], f"{len(entries(p))} hreflang line(s), none for this page", "warn"))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-on-noindex-page", category=CAT,
      name="Language versions that tell Google not to index them",
      checks="Pages that carry hreflang links and also noindex (robots or googlebot meta tag, or X-Robots-Tag).",
      why="A language version marked noindex never shows in search, so the searchers it was made for are sent "
          "elsewhere, and its language links are ignored.",
      fix="Remove the noindex from the language versions that should be found, or remove their hreflang links.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Login, cart and search pages (noindex on purpose) are left out. A page that another crawled "
                      "page names in its hreflang is a warning here: cr-hreflang-target-noindex already lists that "
                      "pair by the naming page.")
def r_hl_noindex(ctx):
    rows = hl_pages(ctx, noindexed=True)
    named = set()
    for q in indexed(ctx):
        for _, _, u in entries(q):
            if u and strip_slash_key(u) not in self_keys(q):
                named.add(strip_slash_key(u))
    items = []
    for p in rows:
        if not ctx.noindex(p):
            continue
        if self_keys(p) & named:
            items.append(Item(p["url"], "noindex; named by another page's hreflang (cr-hreflang-target-noindex)", "warn"))
        else:
            items.append(Item(p["url"], f"noindex with {len(entries(p))} hreflang line(s)"))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-target-not-canonical", category=CAT,
      name="Language links that point at a page whose canonical names another address",
      checks="hreflang targets the crawl fetched (the page's own line included) that answered 200 and whose canonical "
             "tag names a different address.",
      why="Google uses hreflang only between canonical pages; a link to a copy is ignored.",
      fix="Point each hreflang link at the address the target names as canonical.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Addresses compare without www., scheme and trailing slash (the query string counts: a ?utm "
                      "copy is a copy). Targets that are noindexed are cr-hreflang-target-noindex's; redirecting ones "
                      "the redirect rule's.")
def r_hl_noncanonical(ctx):
    rows = hl_pages(ctx)
    items, judged = [], 0
    for p in rows:
        hits = []
        for lang, _, u in entries(p):
            if not u:
                continue
            r = ctx.row(u)
            if not r or r.get("status") != 200 or r.get("redirected") or "html" not in str(r.get("content_type") or "html"):
                continue
            if ctx.noindex(r):
                continue
            judged += 1
            c = ctx.canonical_of(r)
            if c and strip_slash_key(c) != strip_slash_key(u) and strip_slash_key(c) not in self_keys(r):
                hits.append(f"{lang} -> {u[:70]} names {c[:70]} as canonical")
        if hits:
            items.append(Item(p["url"], "; ".join(hits[:3])))
    if rows and not judged:
        raise NotMeasured("no hreflang target was fetched by the crawl")
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-lang-mismatch", category=CAT,
      name="Pages whose language tag and own hreflang code disagree",
      checks="Indexable pages whose <html lang> names one language and whose own hreflang line (the line that names "
             "the page itself) names another; only the language part is compared (en-US = en).",
      why="It usually means a template sends the wrong language on one version, and the searchers of that language "
          "are shown the wrong page.",
      fix="Make the page's <html lang> and its own hreflang code name the same language.",
      needs="crawl", audience="client", max_severity="medium",
      false_positives="A warning only: Google reads the language from the text, not from lang. Pages without lang or "
                      "without a line for themselves are not judged; x-default is not a language.")
def r_hl_lang(ctx):
    rows = hl_pages(ctx)
    items, judged = [], 0
    for p in rows:
        lang = primary(p.get("lang"))
        own = {primary(c) for c, _, u in entries(p) if u and strip_slash_key(u) in self_keys(p)
               and c.strip().lower() != "x-default" and c.strip()}
        if not lang or not own:
            continue
        judged += 1
        if lang not in own:
            items.append(Item(p["url"], f"lang=\"{p.get('lang')}\" but its own hreflang says {', '.join(sorted(own))}", "warn"))
    return Outcome(judged, items, population=len(html_(ctx)))


@rule(id="in-hreflang-incoming-bad-code", category=CAT,
      name="Addresses other pages name with an unreadable language code",
      checks="The mirror view of in-hreflang-bad-code: addresses on this site that other crawled pages name in an "
             "hreflang line whose code Google cannot read.",
      why="The address loses its place in the language set those pages meant to declare.",
      fix="Fix the codes on the pages listed in the note.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="in-hreflang-bad-code ships the same fact listed by the page that writes the code",
      false_positives="Same as in-hreflang-bad-code. Only addresses on this site are listed.")
def r_hl_incoming(ctx):
    rows = hl_pages(ctx)
    tgt = defaultdict(list)
    seen = {}
    for p in rows:
        for lang, _, u in entries(p):
            if not u or not on_site(ctx, u) or strip_slash_key(u) in self_keys(p):
                continue
            k = strip_slash_key(u)
            seen.setdefault(k, u)
            if hreflang_code(lang)[0] == "fail":
                tgt[k].append(f"'{lang}' on {p['url']}")
    items = [Item(seen[k], f"named with {len(v)} unreadable code(s), e.g. {v[0][:100]}") for k, v in tgt.items()]
    return Outcome(len(seen), items, population=max(1, len(seen)))


# ======================================================================================================= operator
@rule(id="in-hreflang-no-x-default", category=CAT,
      name="Language link sets without x-default",
      checks="Indexable pages with two or more hreflang lines and none of them x-default.",
      why="x-default names the page for searchers whose language is not in the set; without it Google picks one.",
      fix="Add <link rel=alternate hreflang=x-default href=...> naming the language chooser or the main version.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: x-default is optional (Google recommends it, nothing breaks without it).")
def r_hl_xdefault_missing(ctx):
    rows = [p for p in hl_pages(ctx) if len(entries(p)) >= 2]
    items = [Item(p["url"], f"{len(entries(p))} hreflang lines, no x-default", "warn") for p in rows
             if not any(c.strip().lower() == "x-default" for c, _, _ in entries(p))]
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-x-default-shared", category=CAT,
      name="x-default naming the same page as a language code (to confirm)",
      checks="Indexable pages whose x-default line names the same address as one of their language lines.",
      why="Allowed and common (the English page is also the fallback); listed so the operator can confirm it is meant.",
      fix="Nothing, when it is meant.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Not a fault: a note for the operator.")
def r_hl_xdefault_shared(ctx):
    rows = hl_pages(ctx)
    items = []
    for p in rows:
        es = entries(p)
        xd = {strip_slash_key(u) for c, _, u in es if u and c.strip().lower() == "x-default"}
        same = sorted({c for c, _, u in es if u and c.strip().lower() != "x-default" and strip_slash_key(u) in xd})
        if same:
            items.append(Item(p["url"], f"x-default and {', '.join(same[:3])} name the same address", "warn"))
    return Outcome(len(rows), items, population=len(html_(ctx)))


@rule(id="in-hreflang-two-methods", category=CAT,
      name="hreflang declared both in the page and in the HTTP Link header",
      checks="Pages whose answer carries hreflang in a Link header and whose HTML also has hreflang links.",
      why="Two places to keep in step; when they drift apart Google sees contradicting sets.",
      fix="Keep hreflang in one place: the HTML links, the Link header or the sitemap.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google accepts all methods together; it is a maintenance risk, not a fault.")
def r_hl_two_methods(ctx):
    need8(ctx, "link_header_hreflang")
    rows = [p for p in pages(ctx) if p.get("link_header_hreflang") is not None]
    if not rows:
        raise NotMeasured("no page's Link headers were recorded on this crawl")
    items = [Item(p["url"], f"{len(p['link_header_hreflang'])} in the Link header, {len(p.get('hreflang') or [])} in "
                            "the HTML", "warn") for p in rows if p.get("link_header_hreflang") and p.get("hreflang")]
    return Outcome(len(rows), items, population=len(rows))


_LOCALE_SEG = re.compile(r"^[a-z]{2}(?:[-_][a-z]{2})?$", re.I)


@rule(id="in-hreflang-missing-locale-twin", category=CAT,
      name="Pages under a language folder that link to their twin in another language without hreflang",
      checks="Indexable pages with no hreflang lines whose first path folder is their own language (/en/ on an "
             "lang=en page) and that link to the same path under another language folder (/en/docs/x to /fr/docs/x).",
      why="The site is translated but Google is not told which version is for whom.",
      fix="Add hreflang lines for every language version of the page (on each version).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a guess from the address shape. A language switcher that links to the other "
                      "language's home page only is not counted. hreflang in the sitemap or the Link header is not "
                      "read.")
def r_hl_twin(ctx):
    need_fields(ctx, "hreflang")
    rows = [p for p in indexed(ctx) if not p.get("hreflang")]
    items, judged = [], 0
    for p in rows:
        segs = [s for s in (urlsplit(p["url"]).path or "").split("/") if s]
        lang = primary(p.get("lang"))
        if len(segs) < 2 or not _LOCALE_SEG.match(segs[0]) or primary(segs[0]) != lang:
            continue
        judged += 1
        rest = "/".join(segs[1:]).rstrip("/")
        for l in links_of(p):
            ls = [s for s in (urlsplit(l["href"]).path or "").split("/") if s]
            if len(ls) >= 2 and _LOCALE_SEG.match(ls[0]) and primary(ls[0]) != lang and "/".join(ls[1:]).rstrip("/") == rest:
                items.append(Item(p["url"], f"links to {l['href'][:90]} and has no hreflang", "warn"))
                break
    return Outcome(judged, items, population=len(html_(ctx)))


# ---- client finding titles: (one, many); {n} = the number of listed items -----------------------------------------
CLIENT_TITLES = {
    "in-lang-unknown-code": ("1 page has a language code that names no real language or country",
                             "{n} pages have a language code that names no real language or country"),
    "in-hreflang-bad-code": ("1 page has language links with codes outside Google's format",
                             "{n} pages have language links with codes outside Google's format"),
    "in-hreflang-relative-url": ("1 page writes its language links as relative addresses",
                                 "{n} pages write their language links as relative addresses"),
    "in-hreflang-target-broken": ("1 page has language links to an address that does not load",
                                  "{n} pages have language links to an address that does not load"),
    "in-hreflang-conflict": ("1 page has language links that contradict each other",
                             "{n} pages have language links that contradict each other"),
    "in-hreflang-on-noindex-page": ("1 language version tells Google not to index it",
                                    "{n} language versions tell Google not to index them"),
    "in-hreflang-target-not-canonical": ("1 page has language links to a page that names another address as canonical",
                                         "{n} pages have language links to pages that name another address as "
                                         "canonical"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
