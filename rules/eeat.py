"""E-E-A-T rules: pages a business site is expected to have, and the authorship, date, citation and disclosure signals
of its content. Ids: ee-*.

Rules that judge content quality, authorship or "trust signals" are advice and OPERATOR ONLY, unless a page is
objectively missing on a business site (no contact page, no privacy page, no about page): those three are client rules
(ee-contact-page, ee-privacy-page, ee-about-page), judged on the whole crawl, never on a capped crawl that found nothing
(a capped crawl is not proof of absence). ee-nap-consistency overlaps check 9 (phone numbers) and check 16 (the home page
schema's phone and address) and adds no finding. No rule here reads aggregateRating or a site's own star rating, and none
reads og:type.
"""
import re
from collections import defaultdict
from urllib.parse import urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import bare_host
from rules.core_rules import html_, title_of
from rules.links import on_site
from rules.schema import types_of, first
from rules.sitepages import (need8, pages, indexed, site_links, find_page, need_home, english_home, need_business,
                             articles, need_jsonld, jsonld_nodes)

CAT = "E-E-A-T"


def _absent(ctx, kind, label):
    """Shared body of the 'page of this kind' rules: found -> pass; not found -> fail, unless the crawl was capped or
    the site is not in English (the words are matched in English), which leave it not measured."""
    rows = pages(ctx)
    need_home(ctx)
    hit = find_page(ctx, kind)
    if hit:
        return Outcome(len(rows), [], note=f"{label}: {hit[0][:100]} ({hit[1]})")
    if ctx.capped:
        raise NotMeasured(ctx.capped_why + f", and no {label} was linked from the pages it read (not proof that "
                                           "there is none)")
    if not english_home(ctx):
        raise NotMeasured(f"no {label} found, but the site is not in English and the page names are matched in "
                          "English")
    return None


# ========================================================================================================= client
@rule(id="ee-about-page", category=CAT,
      name="No About page",
      checks="Site level, business sites only: no crawled address and no link on a crawled page (address or link text) "
             "names an About page (about, about us, who we are, our story, our team).",
      why="Visitors and Google look for who stands behind a business; an About page is where they find it.",
      fix="Add an About page (who you are, how long you have done this, where you work) and link it in the menu or "
          "footer.",
      needs="crawl", audience="client", max_severity="low", scope="site",
      false_positives="Not measured when the crawl stopped at its page limit, when the site is not in English, or "
                      "when the crawl shows no business (no local evidence and no Organization markup with its own "
                      "address or phone: blogs, news sites and directories are not judged). An About section on the "
                      "home page with no page or link of its own is listed.")
def r_about(ctx):
    basis = need_business(ctx)
    out = _absent(ctx, "about", "About page")
    if out:
        return out
    return Outcome(len(pages(ctx)), [Item(ctx.seed, f"no About page or link found on {len(pages(ctx))} page(s) "
                                                    f"(business: {basis})")])


@rule(id="ee-contact-page", category=CAT,
      name="No way to contact the business",
      checks="Site level, business sites only: no Contact page (address or link text: contact, contact us, get in "
             "touch), no click-to-call or email link and no form with text fields on any crawled page.",
      why="A visitor who wants to hire you has no way to reach you, and Google's quality raters look for contact "
          "details first.",
      fix="Add a Contact page with the phone number, an email address or a form, and link it in the menu.",
      needs="crawl", audience="client", max_severity="medium", scope="site",
      false_positives="A phone number written as plain text (no tel: link) is not seen here; check 9 reads the phone "
                      "numbers. Not measured on a capped crawl that found nothing, on a non-English site, or when the "
                      "crawl shows no business. Search forms do not count as contact forms.")
def r_contact(ctx):
    basis = need_business(ctx)
    rows = pages(ctx)
    need_home(ctx)
    hit = find_page(ctx, "contact")
    if hit:
        return Outcome(len(rows), [], note=f"Contact page: {hit[0][:100]} ({hit[1]})")
    for p in rows:
        if p.get("contact_links"):
            c = p["contact_links"][0]
            return Outcome(len(rows), [], note=f"contact link {str(c.get('href'))[:60]} on {p['url']}")
        for f in p.get("forms") or []:
            names = [str(n).lower() for n in (f.get("text_inputs") or [])]
            act = str(f.get("action") or "").lower()
            if names and not (set(names) <= {"s", "q", "search", "query", "keyword", "keywords"} or "search" in act):
                return Outcome(len(rows), [], note=f"a form on {p['url']}")
    if not any("contact_links" in p for p in rows):
        raise NotMeasured("no Contact page found, and this crawl did not record tel: and mailto: links (made before "
                          "extract schema 5)")
    if ctx.capped:
        raise NotMeasured(ctx.capped_why + ", and no Contact page, contact link or form was on the pages it read")
    if not english_home(ctx):
        raise NotMeasured("no contact link or form found, and the site is not in English (page names are matched in "
                          "English)")
    return Outcome(len(rows), [Item(ctx.seed, f"no Contact page, contact link or form on {len(rows)} page(s) "
                                              f"(business: {basis})")])


@rule(id="ee-privacy-page", category=CAT,
      name="No privacy policy",
      checks="Site level, business sites only: no crawled address and no link on a crawled page names a privacy "
             "policy (the word privacy in the address or the link text; a policy hosted by a policy service counts).",
      why="A site that takes names, emails or phone numbers through a form is expected, and in many places required, "
          "to say what it does with them.",
      fix="Publish a privacy policy page and link it in the footer of every page.",
      needs="crawl", audience="client", max_severity="low", scope="site",
      false_positives="Not measured on a capped crawl that found nothing, on a non-English site (datenschutz, "
                      "privacidad addresses are still found), or when the crawl shows no business.")
def r_privacy(ctx):
    basis = need_business(ctx)
    out = _absent(ctx, "privacy", "privacy policy")
    if out:
        return out
    return Outcome(len(pages(ctx)), [Item(ctx.seed, f"no privacy policy page or link found on {len(pages(ctx))} "
                                                    f"page(s) (business: {basis})")])


def _phones(n):
    v = n.get("telephone")
    out = set()
    for x in (v if isinstance(v, list) else [v]):
        if isinstance(x, str):
            d = re.sub(r"\D", "", x)
            if len(d) >= 7:
                out.add(d[-10:])
    return out


def _streets(n):
    out = set()
    a = n.get("address")
    for x in (a if isinstance(a, list) else [a]):
        if isinstance(x, dict):
            s = x.get("streetAddress")
            if isinstance(s, str) and s.strip():
                out.add(re.sub(r"[^a-z0-9]", "", s.lower()))
    return out


@rule(id="ee-nap-consistency", category=CAT,
      name="One business name with several phone numbers or street addresses in the structured data",
      checks="Across the crawl's JSON-LD: an object with a name that is given more than one phone number or street "
             "address on different pages (or in one page). Warnings.",
      why="Google cross-checks the name, address and phone on the site with the business profile; two of them make "
          "it unsure which is right.",
      fix="Use one phone number and one address per location name in the markup, the ones on the business profile.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 9 (the phone numbers shown across the site) and check 16 (the home page schema's phone and address)",
      false_positives="Different names are different places (branches named by city pass). A business with branches "
                      "under one name is listed: confirm before calling it a fault. Phone numbers compare by their "
                      "last 10 digits.")
def r_nap(ctx):
    need_jsonld(ctx)
    rows = [p for p in indexed(ctx) if p.get("jsonld_data")]
    if len(pages(ctx)) < 2 or not rows:
        raise NotMeasured("needs a crawl of two pages or more with JSON-LD")
    tel, st, where = defaultdict(set), defaultdict(set), {}
    for p in rows:
        for n in jsonld_nodes(p):
            nm = n.get("name")
            if not isinstance(nm, str) or not nm.strip() or not (n.get("telephone") or n.get("address")):
                continue
            k = re.sub(r"\s+", " ", nm.strip().lower())
            where.setdefault(k, p["url"])
            tel[k] |= _phones(n)
            st[k] |= _streets(n)
    items = []
    for k in where:
        why = []
        if len(tel[k]) > 1:
            why.append(f"{len(tel[k])} phone numbers")
        if len(st[k]) > 1:
            why.append(f"{len(st[k])} street addresses")
        if why:
            items.append(Item(where[k], f"'{k[:50]}' has " + " and ".join(why), "warn"))
    return Outcome(len(where), items, population=max(1, len(where)))


# ======================================================================================================= operator
_AFF_HOST = re.compile(r"(^|\.)(amzn\.to|amzn\.com|shareasale\.com|awin1\.com|anrdoezrs\.net|jdoqocy\.com|tkqlhce\.com|"
                       r"dpbolvw\.net|kqzyfj\.com|go2cloud\.org|sjv\.io|pxf\.io|hop\.clickbank\.net|linksynergy\.com|"
                       r"prf\.hn|avantlink\.com|impact\.com|partnerstack\.com|refersion\.com|skimresources\.com|"
                       r"go\.skimresources\.com|rstyle\.me|shopstyle\.it|howl\.me|geni\.us|bit\.ly/aff)$", re.I)
_AFF_Q = re.compile(r"[?&](tag=[\w-]+-2\d|aff(_?id)?=|affiliate(_?id)?=|ref_id=|irclickid=|clickref=)", re.I)


def affiliate_links(p):
    out = []
    for l in p.get("external_links") or []:
        if not isinstance(l, dict):
            continue
        h = str(l.get("href") or "")
        rel = str(l.get("rel") or "").lower().split()
        host = bare_host(h)
        if "sponsored" in rel or _AFF_HOST.search(host) or _AFF_Q.search(h) or (
                re.search(r"(^|\.)amazon\.[a-z.]+$", host) and re.search(r"[?&]tag=", h)):
            out.append(h)
    return out


@rule(id="ee-affiliate-disclosure", category=CAT,
      name="Pages with affiliate links and no disclosure",
      checks="Pages with affiliate links (rel=sponsored, an Amazon tag=, a known affiliate network's address) whose "
             "visible text carries no disclosure (affiliate link, we earn a commission, as an Amazon Associate, "
             "sponsored).",
      why="The FTC and most networks require a clear disclosure near affiliate links; Google's raters look for it.",
      fix="Add a short disclosure near the top of the page: 'This post contains affiliate links; we may earn a "
          "commission.'",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice). A disclosure on a separate page or in an image is not seen; English "
                      "words only.")
def r_affiliate(ctx):
    need8(ctx, "text_flags")
    rows = [p for p in pages(ctx) if isinstance(p.get("text_flags"), dict)]
    items, judged = [], 0
    for p in rows:
        aff = affiliate_links(p)
        if not aff:
            continue
        judged += 1
        if not p["text_flags"].get("affiliate_disclosure"):
            items.append(Item(p["url"], f"{len(aff)} affiliate link(s), e.g. {aff[0][:70]}; no disclosure text", "warn"))
    return Outcome(judged, items, population=len(rows) or 1)


def _author_of(n):
    a = first(n.get("author"))
    if isinstance(a, dict):
        return a
    if isinstance(a, str) and a.strip():
        return a.strip()
    return None


@rule(id="ee-author-byline", category=CAT,
      name="Articles without an author",
      checks="Indexable pages marked as articles (Article, BlogPosting, NewsArticle JSON-LD) with no author in the "
             "markup, no <meta name=author>, no rel=author link and no element named author or byline.",
      why="Readers and Google's raters want to know who wrote a piece.",
      fix="Show the writer's name on each article, linked to an author page, and add it to the Article markup.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (authorship is advice). sd-article warns on a missing author "
                      "in the markup alone.")
def r_byline(ctx):
    need_jsonld(ctx)
    need8(ctx, "author_signals")
    arts = [(p, n) for p, n in articles(ctx) if isinstance(p.get("author_signals"), dict)]
    items = []
    for p, n in arts:
        s = p["author_signals"]
        if not _author_of(n) and not s.get("meta") and not s.get("rel_author") and not s.get("byline"):
            items.append(Item(p["url"], "no author anywhere on the article", "warn"))
    return Outcome(len(arts), items, population=max(1, len(arts)))


@rule(id="ee-author-expertise", category=CAT,
      name="Article authors given by name only",
      checks="Articles whose markup names an author as plain text, or as a Person with none of url, sameAs, jobTitle, "
             "description, knowsAbout, alumniOf or hasCredential.",
      why="A name alone does not show who the writer is or why they know the subject.",
      fix="Give the author an author page (url) and their profiles (sameAs) in the Article markup.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice). Articles with no author in the markup are not judged (none = not "
                      "measured); a bio shown on the page but not in the markup is not seen.")
def r_expertise(ctx):
    need_jsonld(ctx)
    hits = [(p, _author_of(n)) for p, n in articles(ctx) if _author_of(n) is not None]
    if not hits:
        raise NotMeasured("no article names an author in its markup")
    keys = ("url", "sameAs", "jobTitle", "description", "knowsAbout", "alumniOf", "hasCredential")
    items = []
    for p, a in hits:
        if isinstance(a, str):
            items.append(Item(p["url"], f"author is plain text: {a[:40]}", "warn"))
        elif "person" in types_of(a) and not any(a.get(k) for k in keys):
            items.append(Item(p["url"], f"author {str(a.get('name') or '?')[:40]} has a name only", "warn"))
    return Outcome(len(hits), items, population=len(hits))


_AUTH_TLD = re.compile(r"\.(gov|mil|edu|int)(\.[a-z]{2})?$|\.(ac|gov|edu|govt|nhs)\.[a-z]{2}$|(^|\.)(gov|gc)\.ca$", re.I)
_AUTH_HOST = re.compile(r"(^|\.)(wikipedia\.org|who\.int|nih\.gov|ncbi\.nlm\.nih\.gov|pubmed\.ncbi\.nlm\.nih\.gov|"
                        r"doi\.org|arxiv\.org|nature\.com|sciencedirect\.com|springer\.com|thelancet\.com|nejm\.org|"
                        r"bmj\.com|jamanetwork\.com|mayoclinic\.org|clevelandclinic\.org|reuters\.com|apnews\.com|"
                        r"bbc\.co\.uk|nytimes\.com|wsj\.com|ft\.com|economist\.com|census\.gov|bls\.gov|"
                        r"europa\.eu|oecd\.org|worldbank\.org|imf\.org)$", re.I)


@rule(id="ee-citations", category=CAT,
      name="Articles that link out but never to a recognised source",
      checks="Articles whose own text (not the header, footer, menu or sidebar) links to other sites, none of them a "
             "government, university or research address or a major reference or news site. Articles with no "
             "outbound link pass.",
      why="Citing primary sources is one of the things Google's raters look for on informational pages.",
      fix="Link the claims to their sources: the study, the agency page, the standard.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice; the source list is a guess at 'authoritative'). Links to social "
                      "platforms and the site's own other domains count as outbound.")
def r_citations(ctx):
    need_jsonld(ctx)
    arts = articles(ctx)
    items = []
    for p, _ in arts:
        out = [str(l.get("href") or "") for l in p.get("external_links") or [] if isinstance(l, dict)
               and l.get("pos", "body") == "body" and not on_site(ctx, str(l.get("href") or ""))]
        if out and not any(_AUTH_TLD.search(bare_host(h)) or _AUTH_HOST.search(bare_host(h)) for h in out):
            items.append(Item(p["url"], f"{len(out)} outbound link(s) in the text, none to a recognised source", "warn"))
    return Outcome(len(arts), items, population=max(1, len(arts)))


@rule(id="ee-content-dates", category=CAT,
      name="Articles without a published or updated date",
      checks="Articles with no datePublished or dateModified in their markup, no article:published_time or "
             "article:modified_time tag and no <time datetime> in the article.",
      why="Readers and Google use the date to judge whether the piece is current.",
      fix="Show the date on the page and add datePublished and dateModified to the Article markup.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice). sd-article warns on a missing datePublished in the markup alone. "
                      "The article: tags need extract schema 8 (before it, only the markup and <time> are read).")
def r_dates(ctx):
    need_jsonld(ctx)
    arts = articles(ctx)
    items = []
    for p, n in arts:
        meta = any(str(t.get("key") or "") in ("article:published_time", "article:modified_time")
                   and (t.get("content") or "").strip() for t in (p.get("social_meta") or []) if isinstance(t, dict))
        if not (n.get("datePublished") or n.get("dateModified") or p.get("time_first") or meta):
            items.append(Item(p["url"], "no date in the markup, the meta tags or a <time> element", "warn"))
    return Outcome(len(arts), items, population=max(1, len(arts)))


YMYL = {
    "health": re.compile(r"\b(symptoms?|treatments?|diagnos\w*|diseases?|medications?|dosage|therapy|cancer|diabetes|"
                         r"pregnan\w*|surgery|mental health|depression|anxiety|vaccin\w*|nutrition|supplements?|"
                         r"dentist\w*|dental|physician|clinic|chiropract\w*)\b", re.I),
    "money": re.compile(r"\b(loans?|mortgages?|invest\w*|retirement|401k|ira|taxes|tax return|credit cards?|"
                        r"credit score|insurance|bankruptcy|crypto\w*|bitcoin|stocks?|trading|debt|refinanc\w*|"
                        r"financial advi\w*)\b", re.I),
    "legal": re.compile(r"\b(lawyers?|attorneys?|lawsuits?|divorce|custody|immigration|visas?|dui|dwi|wills? and "
                        r"trusts?|estate planning|personal injury|criminal defen[cs]e|legal advice)\b", re.I),
    "safety": re.compile(r"\b(poison\w*|overdose|suicide|self[- ]harm|firearms?|gun safety|carbon monoxide)\b", re.I),
}


def ymyl(p):
    text = " ".join([title_of(p) or "", " ".join((p.get("headings") or {}).get("h1") or []),
                     urlsplit(p["url"]).path.replace("-", " ").replace("/", " ")])
    return sorted(k for k, rx in YMYL.items() if rx.search(text))


@rule(id="ee-ymyl-topics", category=CAT,
      name="Pages on money, health, legal or safety topics (for the operator)",
      checks="Indexable pages whose title, H1 or address names a 'your money or your life' topic (health, money, "
             "legal, safety). Listed, not judged.",
      why="Google's raters hold these topics to a higher standard (authorship, sources, disclaimers).",
      fix="Nothing by itself; check the author, sources and disclaimer of these pages.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a note, never a fault. Word lists in English; a pest control page about "
                      "'treatments' is listed under health.")
def r_ymyl(ctx):
    rows = indexed(ctx)
    items = [Item(p["url"], "topics: " + ", ".join(ymyl(p)), "warn") for p in rows if ymyl(p)]
    return Outcome(len(rows), items, population=len(rows) or 1)


@rule(id="ee-disclaimers", category=CAT,
      name="Money, health or legal pages without a disclaimer",
      checks="Indexable pages ee-ymyl-topics lists under health, money or legal whose visible text carries no "
             "disclaimer (disclaimer, not medical/legal/financial advice, for informational purposes only, consult a "
             "doctor/attorney).",
      why="Readers should know the page is not personal advice; Google's raters look for it on these topics.",
      fix="Add a short disclaimer to these pages (or to their template).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice): a business's own service page (a law firm's 'divorce lawyer' page) "
                      "needs no disclaimer. English words only.")
def r_disclaimers(ctx):
    need8(ctx, "text_flags")
    rows = [p for p in indexed(ctx) if isinstance(p.get("text_flags"), dict)
            and set(ymyl(p)) & {"health", "money", "legal"}]
    items = [Item(p["url"], "topics: " + ", ".join(ymyl(p)) + "; no disclaimer text", "warn") for p in rows
             if not p["text_flags"].get("disclaimer")]
    return Outcome(len(rows), items, population=max(1, len(rows)))


@rule(id="ee-editorial-policy", category=CAT,
      name="Sites with articles and no editorial policy",
      checks="Site level: the crawl has article pages (Article, BlogPosting, NewsArticle JSON-LD) and no crawled "
             "address or link names an editorial policy, fact-checking or corrections page.",
      why="Publishers explain how they write and correct their pieces; Google's raters look for it on news and advice "
          "sites.",
      fix="Publish a short editorial policy page and link it in the footer.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only (advice): a business blog needs no editorial policy.")
def r_editorial(ctx):
    need_jsonld(ctx)
    arts = articles(ctx)
    if not arts:
        return Outcome(0, [], note="no article pages")
    hit = find_page(ctx, "editorial")
    if hit:
        return Outcome(len(arts), [], note=f"editorial page: {hit[0][:100]} ({hit[1]})")
    if ctx.capped:
        raise NotMeasured(ctx.capped_why + ", and no editorial policy was linked from the pages it read")
    return Outcome(len(arts), [Item(ctx.seed, f"{len(arts)} article page(s), no editorial policy page or link", "warn")])


@rule(id="ee-physical-address", category=CAT,
      name="Local business sites with no street address in the markup",
      checks="Site level, sites site_identity calls local: no JSON-LD object on any crawled page carries a "
             "streetAddress.",
      why="The address ties the site to the business profile and to the area it serves.",
      fix="Add the street address (PostalAddress) to the LocalBusiness markup, the one on the business profile.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      overlaps="check 16 (the home page schema's phone and address) and sd-local-business",
      false_positives="Operator only: service-area businesses hide their address on purpose (Google allows it). An "
                      "address shown only as text is not seen here.")
def r_address(ctx):
    import site_identity as si
    kind, basis = si.site_type(ctx.crawl)
    if kind != "local":
        raise NotMeasured(f"not a local business site ({basis})")
    rows = [p for p in pages(ctx) if "jsonld_street_address" in p]
    if not rows:
        raise NotMeasured("this crawl did not record whether the markup holds a street address")
    if any(p.get("jsonld_street_address") for p in rows):
        return Outcome(len(rows), [])
    return Outcome(len(rows), [Item(ctx.seed, f"no streetAddress in the markup of {len(rows)} page(s)", "warn")])


@rule(id="ee-terms-page", category=CAT,
      name="No terms of service page",
      checks="Site level: no crawled address and no link names terms of service, terms of use or terms and "
             "conditions.",
      why="Sites that sell or take bookings online usually state their terms.",
      fix="Publish the terms and link them in the footer.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only (advice): a local service business needs no terms page. A capped crawl that "
                      "found none is not measured.")
def r_terms(ctx):
    rows = pages(ctx)
    need_home(ctx)
    hit = find_page(ctx, "terms")
    if hit:
        return Outcome(len(rows), [], note=f"terms page: {hit[0][:100]} ({hit[1]})")
    if ctx.capped:
        raise NotMeasured(ctx.capped_why + ", and no terms page was linked from the pages it read")
    return Outcome(len(rows), [Item(ctx.seed, "no terms page or link found", "warn")])


_TRUST = {
    "review platform": re.compile(r"(^|\.)(trustpilot\.com|yelp\.com|bbb\.org|angi\.com|homeadvisor\.com|houzz\.com|"
                                  r"g2\.com|capterra\.com|google\.com/maps|g\.page|reviews\.io|thumbtack\.com)", re.I),
    "badge or certification": re.compile(r"\b(certified|accredited|licensed|insured|bonded|award\w*|badge|bbb|"
                                         r"member of|iso ?9001|nari|nahb)\b", re.I),
    "security": re.compile(r"\b(ssl secure|secure checkout|norton|mcafee secure|verified by visa)\b", re.I),
}


@rule(id="ee-trust-signals", category=CAT,
      name="Trust marks found on the site (for the operator)",
      checks="Site level: links to review platforms, and image alt text or link text naming certifications, licences, "
             "awards or security seals. The kinds found are listed in the note; none of them found is a warning.",
      why="Visitors look for proof that others trust the business.",
      fix="Show the real reviews, licences and memberships, and link to the review profiles.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only (trust signals are advice). Marks drawn by a script or shown as an "
                      "image without alt text are not seen; star ratings are not read.")
def r_trust(ctx):
    rows = pages(ctx)
    if not rows:
        raise NotMeasured("no page was read")
    found = defaultdict(int)
    for p, l in site_links(ctx):
        txt = f"{l.get('href') or ''} {l.get('anchor') or ''} {l.get('img_alt') or ''}"
        for k, rx in _TRUST.items():
            if rx.search(txt):
                found[k] += 1
    for p in rows:
        for t in p.get("img_tags") or []:
            if isinstance(t, dict) and isinstance(t.get("alt"), str):
                for k, rx in _TRUST.items():
                    if k != "review platform" and rx.search(t["alt"]):
                        found[k] += 1
    note = ", ".join(f"{k}: {n}" for k, n in sorted(found.items())) or "none found"
    items = [] if found else [Item(ctx.seed, "no review platform link, badge, licence or seal found", "warn")]
    return Outcome(len(rows), items, note=note)


@rule(id="ee-geo-meta", category=CAT,
      name="Local business pages without geo meta tags",
      checks="Pages whose JSON-LD names a LocalBusiness type and that carry no geo.position, geo.placename, "
             "geo.region or ICBM meta tag.",
      why="Some directories and older tools read these tags.",
      fix="Optional: add <meta name=geo.position content=\"lat;long\"> and geo.region.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google does not read geo meta tags; the coordinates belong in the LocalBusiness "
                      "markup (geo).")
def r_geo_meta(ctx):
    import site_identity as si
    need8(ctx, "geo_meta")
    rows = []
    for p in indexed(ctx):
        ts = {t.strip().lower() for x in (p.get("jsonld_types") or []) for t in str(x).split(",")}
        if ts & si.LOCAL_SUBTYPES and isinstance(p.get("geo_meta"), dict):
            rows.append(p)
    items = [Item(p["url"], "LocalBusiness markup, no geo meta tag", "warn") for p in rows if not p["geo_meta"]]
    return Outcome(len(rows), items, population=max(1, len(rows)))


CLIENT_TITLES = {
    "ee-about-page": ("Your site has no About page", "Your site has no About page"),
    "ee-contact-page": ("Your site gives visitors no way to contact you", "Your site gives visitors no way to contact "
                                                                          "you"),
    "ee-privacy-page": ("Your site has no privacy policy", "Your site has no privacy policy"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
