#!/usr/bin/env python3
"""site_identity.py — what kind of site this is, and which address is its main one.

ONE definition, read by every stage that judges a site. Pure functions over the crawl: READ-ONLY, no
network. Each answer carries its basis, so a report can say why.

Rule 1, SITE TYPE (site_type). Phone / NAP / "no LocalBusiness schema" / "schema has no phone or
  address" / "contact only by calling" findings are for local businesses only: in one review they were
  96 of 336 dropped findings, firing on software and online businesses. Decided once per run:
    local      a LocalBusiness subtype in the schema (and no software/app type beside it), or no
               business schema at all but the home title/description names a "City, ST" locality
               ("pest control services in Phoenix, AZ")
    not_local  only positive evidence: a software/app/online-store type and no LocalBusiness subtype
               (Organization / WebSite / Product with no street address stays unknown)
    unknown    anything else (mixed signals, no schema and no locality, address not recorded)
  Only "local" may emit a local-only finding. Unknown is not local.

Rule 2, MAIN ADDRESS (canonical_host). The host the home page redirects to (final URL of the seed
  fetch), confirmed by the home canonical tag. The input host is NOT the main address: six sites that
  301/308 the bare host to www got false "sitemap has pages that should not be there" and "N links use
  the www. version" findings.

Rule 3, HIDDEN ON PURPOSE (is_hidden_on_purpose, hidden_subdomains). Login, sign-up, register,
  account, cart, checkout, auth, onboarding and app-shell pages, and subdomains that answer with a
  login page (or are noindexed as a whole), are not "pages asking Google not to show them", not
  "login pages indexable" and not "extra live websites". A noindex on a real content page (a shop's
  /store/) is still a finding.

Rule 4, FICTION NUMBERS (is_fiction_phone). The line numbers 0100 to 0199 of the 555 exchange are
  reserved for fiction (NANPA); software sites show them in product demos.
"""
import re
from urllib.parse import urlparse

# ── schema.org LocalBusiness subtypes: ONE list; audit-checks, checks-to-findings and the rules read it ──
LOCAL_SUBTYPES = {
    'localbusiness',
    # professional / trades
    'professionalservice','homeandconstructionbusiness','generalcontractor','plumber','electrician',
    'roofingcontractor','hvacbusiness','locksmith','movingcompany','housepainter','cleaningservice',
    'pestcontrolservice','landscapingbusiness','securityservice','selfstorage','employmentagency',
    # legal / financial / medical
    'attorney','legalservice','notary','accountingservice','financialservice','insuranceagency',
    'realestateagent','travelagency','medicalorganization','medicalclinic','medicalbusiness',
    'dentist','physician','hospital','pharmacy','optician','veterinarycare','healthandbeautybusiness',
    # automotive
    'automotivebusiness','autorepair','autobodyshop','autodealer','autowash','autopartsstore',
    'autorental','gasstation','motorcyclerepair','motorcycledealer','towingservice','taxiservice',
    # food / hospitality / retail
    'foodestablishment','restaurant','cafeorcoffeeshop','bakery','barorpub','brewery','winery',
    'icecreamshop','fastfoodrestaurant','distillery','store','shoppingcenter','departmentstore',
    'grocerystore','hardwarestore','furniturestore','clothingstore','florist','petstore',
    'lodgingbusiness','hotel','motel','bedandbreakfast','resort','campground',
    # personal care / fitness / leisure
    'dayspa','beautysalon','hairsalon','nailsalon','tattooparlor','healthclub','sportsactivitylocation',
    'golfcourse','gym','entertainmentbusiness','childcare','daycare','drycleaningorlaundry',
    'emergencyservice','governmentoffice','library','recyclingcenter','internetcafe',
    'radiostation','televisionstation','touristinformationcenter',
}
# A product that is software or sold only online. Beside a LocalBusiness subtype it makes the type
# "unknown" (ProfessionalService + SoftwareApplication: an online directory).
APP_TYPES = {'softwareapplication', 'webapplication', 'mobileapplication', 'videogame',
             'onlinestore', 'onlinebusiness'}
# Business-entity types that say nothing about a street location by themselves.
ENTITY_TYPES = {'organization', 'corporation', 'website', 'product', 'ngo', 'educationalorganization'}
# US states + DC + Canadian provinces: "City, ST" in a home title/description is a locality.
# (A bare [A-Z]{2} also matched "Launch, AI" and "SMEs, UK".)
_ST = ('AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|'
       'NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC|AB|BC|MB|NB|NL|NS|NT|NU|ON|PE|QC|SK|YT')
CITY_ST_RE = re.compile(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?,\s*(?:' + _ST + r')\b')


def _host(u):
    """Host as written in the URL, port kept (a fixture or a site on :8080 is a different origin)."""
    try:
        p = urlparse(u if '://' in (u or '') else 'http://' + (u or ''))
        h = (p.hostname or '').lower()
        return f"{h}:{p.port}" if (h and p.port) else h
    except Exception:
        return ''


def bare(h):
    h = (h or '').lower()
    return h[4:] if h.startswith('www.') else h


def same_site_variant(a, b):
    """True when two hosts are the same site up to a leading www. (apex vs www)."""
    return bool(a) and bool(b) and bare(a) == bare(b)


def schema_types(pages):
    out = set()
    for p in pages or []:
        for t in (p.get('jsonld_types') or []):
            for x in str(t).split(','):
                if x.strip():
                    out.add(x.strip().lower())
    return out


def _seed_row(crawl):
    pages = [p for p in (crawl.get('pages') or []) if isinstance(p, dict)]
    seed = (crawl.get('seed') or '').rstrip('/')
    for p in pages:
        if seed and (p.get('url') or '').rstrip('/') == seed:
            return p
    return pages[0] if pages else None


def home_row(crawl):
    """The crawled home page: the seed row (its title/meta describe the final page it reached)."""
    return _seed_row(crawl)


# A software type that names the BUSINESS as a product. WebApplication is NOT here when a LocalBusiness
# subtype sits beside it: on a contractor's site (HomeAndConstructionBusiness) it marks one free calculator
# page, a tool on a local site, not what the business is. Alone it still counts (software sites mark their
# whole product with it).
SOFTWARE_BUSINESS_TYPES = APP_TYPES - {'webapplication'}


def site_type(crawl):
    """-> (kind, basis). kind is 'local' | 'not_local' | 'unknown'. Rule 1 above:
      1. a LocalBusiness subtype = local, unless a software-business type sits beside it (mixed = unknown)
      2. not_local ONLY from positive evidence: an app/software/online-store type with no LocalBusiness
         subtype. Organization / WebSite / Product without a street address stays unknown.
      3. no decisive schema, home title/description names a "City, ST" = local
      4. else unknown. Unknown is not local."""
    pages = [p for p in (crawl.get('pages') or []) if isinstance(p, dict)]
    types = schema_types(pages)
    lb = sorted(types & LOCAL_SUBTYPES)
    app = sorted(types & APP_TYPES)
    soft = sorted(types & SOFTWARE_BUSINESS_TYPES)
    if lb and not soft:
        return 'local', f"schema type {', '.join(lb[:3])}" + (
            f" (beside a {', '.join(app)} tool page)" if app else '')
    if lb and soft:
        return 'unknown', f"mixed schema: local {', '.join(lb[:2])} beside {', '.join(soft[:2])}"
    if app:
        return 'not_local', f"schema type {', '.join(app[:2])} and no LocalBusiness type"
    home = home_row(crawl) or {}
    blob = f"{home.get('title') or ''} {home.get('meta_description') or ''}"
    m = CITY_ST_RE.search(blob)
    if m:
        return 'local', f"home page names a locality ({m.group(0)})"
    ent = sorted(types & ENTITY_TYPES)
    if ent:
        recorded = [p for p in pages if 'jsonld_street_address' in p]
        if recorded and not any(p.get('jsonld_street_address') for p in recorded):
            return 'unknown', f"schema type {', '.join(ent[:2])} with no street address (not proof of not local)"
        if recorded:
            return 'unknown', f"schema type {', '.join(ent[:2])} with a street address, no local type"
        return 'unknown', f"schema type {', '.join(ent[:2])}; street address not recorded by this crawl"
    return 'unknown', 'no business schema and no locality on the home page'


def is_local(crawl):
    return site_type(crawl)[0] == 'local'


def canonical_host(crawl):
    """-> (host, basis). Rule 2 above. host keeps its www. when that is the main address."""
    row = _seed_row(crawl) or {}
    seed_h = _host(crawl.get('seed') or row.get('url') or '') or (crawl.get('site') or '').lower()
    final_h = _host(row.get('final_url') or '') if row.get('status') == 200 else ''
    canon_h = _host(row.get('canonical') or '') if row.get('status') == 200 else ''
    if canon_h and not same_site_variant(canon_h, seed_h):
        canon_h = ''                     # a canonical to another site is not a www/apex vote
    if final_h and same_site_variant(final_h, seed_h):
        if final_h != seed_h:
            basis = 'seed redirect'
            basis += ', home canonical agrees' if canon_h == final_h else (
                f', home canonical says {canon_h}' if canon_h else '')
            return final_h, basis
        # the home did not redirect: the canonical tag is the only other vote
        if canon_h and canon_h != final_h:
            return canon_h, 'home canonical tag (home answered without a redirect)'
        return final_h, 'seed answered without a redirect' + (', home canonical agrees' if canon_h else '')
    return seed_h, 'input host (the seed fetch did not reach a page of this site)'


# ── Rule 3: hidden on purpose ───────────────────────────────────────────────────────────────────
# Path segments of pages a site keeps out of Google on purpose. Matched as a whole path segment.
HIDDEN_PATH_RE = re.compile(
    r"/(wp-admin|wp-login\.php|login|log-in|logout|log-out|signin|sign-in|signout|sign-out|signup|"
    r"sign-up|register|registration|registrations|join|auth|oauth|sso|session|sessions|account|"
    r"accounts|my-account|myaccount|password|forgot-password|reset-password|lostpassword|"
    r"forgot|reset|verify-email|cart|basket|checkout|onboard|onboarding|dashboard|app|admin|"
    r"search|feed|preview|thank-you|thanks)(?=/|\?|$|\.|#)", re.I)
HIDDEN_QUERY_RE = re.compile(r"[?&](s|q|replytocom|add-to-cart|preview)=", re.I)
# Routes that are a LOGIN (private): check 7 "login pages can be indexed" keeps these only. A public
# sign-up / register / cart page being indexable is the site's choice (three such findings were
# dropped as false).
LOGIN_ROUTE_RE = re.compile(
    r"/(log-?in|sign-?in|user-account|my-account|account|reset-password|update-password|"
    r"forgot-password|lostpassword|access-denied|logout|wp-login)(/|$|\?|\.)", re.I)
LOGIN_TITLE_RE = re.compile(r"\b(sign ?in|log ?in|login|sign ?up|register|create (an )?account|"
                            r"forgot password|reset password)\b", re.I)
# cPanel service hosts answer with a login page by definition.
LOGIN_SUBDOMAIN_LABELS = {'cpanel', 'webmail', 'whm', 'webdisk', 'cpcalendars', 'cpcontacts'}


def is_hidden_on_purpose(url):
    """True for login / sign-up / account / cart / checkout / auth / onboarding / app-shell /
    search / feed / thank-you addresses. Such a page carrying noindex is correct, not a finding."""
    u = (url or '').split('#')[0]
    path = urlparse(u).path or '/'
    q = ('?' + urlparse(u).query) if urlparse(u).query else ''
    return bool(HIDDEN_PATH_RE.search(path) or HIDDEN_QUERY_RE.search(q))


def is_login_route(url):
    return bool(LOGIN_ROUTE_RE.search((url or '').split('#')[0]))


def _row_is_hidden(p):
    if p.get('noindex') is True:
        return True
    for u in (p.get('url'), p.get('final_url')):
        if u and is_hidden_on_purpose(u):
            return True
    return bool(LOGIN_TITLE_RE.search(p.get('title') or ''))


def hidden_subdomains(crawl, main_host=None):
    """-> {host: reason} for subdomains of the audited site that are hidden on purpose: every crawled
    row on the host is noindexed, an auth/app route, or a login page (by URL, final URL or title).
    A subdomain with any indexable real page is not hidden (a careers site stays)."""
    main = bare(main_host or canonical_host(crawl)[0])
    rows = {}
    for p in crawl.get('pages') or []:
        if not isinstance(p, dict):
            continue
        h = _host(p.get('url') or '')
        if not h or bare(h) == main or not h.endswith('.' + main):
            continue
        rows.setdefault(bare(h), []).append(p)
    out = {}
    for h, ps in rows.items():
        live = [p for p in ps if p.get('status') == 200]
        if live and all(_row_is_hidden(p) for p in live):
            out[h] = 'every crawled page is a login/app page or noindexed'
    return out


def subdomain_is_login_service(host):
    return (host or '').lower().split('.')[0] in LOGIN_SUBDOMAIN_LABELS


# ── Rule 4: fiction phone numbers ───────────────────────────────────────────────────────────────
def is_fiction_phone(number):
    """Exchange 555, lines 0100 to 0199 (any area code), are reserved for fiction: demo data, never a line."""
    d = re.sub(r'\D', '', number or '')
    if len(d) == 11 and d.startswith('1'):
        d = d[1:]
    if len(d) == 10:
        d = d[3:]
    return len(d) == 7 and d[:3] == '555' and 100 <= int(d[3:]) <= 199


def summary(crawl):
    """One dict for the sidecar / logs."""
    kind, kb = site_type(crawl)
    ch, cb = canonical_host(crawl)
    return {"site_type": kind, "site_type_basis": kb, "canonical_host": ch, "canonical_basis": cb}


if __name__ == '__main__':
    import json, sys, os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from crawl_io import load_crawl
    print(json.dumps(summary(load_crawl(sys.argv[1])), indent=1))
