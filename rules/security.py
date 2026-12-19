"""Security rules: https, the security headers, forms and passwords on insecure connections, credentials left in page
code, cookies, the TLS certificate and protocol. Ids: sc-*.
Overlaps (no second finding): check 26 (the five security headers of the home page: HSTS, CSP, X-Frame-Options,
X-Content-Type-Options, Referrer-Policy), check 12 (http:// answering without a redirect; a broken certificate on a host
variant), check 27 (end-of-life server software).
OPERATOR ONLY: hardening advice that is no fault on its own (Permissions-Policy, COOP, CSP strength, Trusted Types,
Subresource Integrity, protocol-relative addresses, target=_blank without noopener (browsers add it since 2021), paste
blocking, cookie flags and lifetimes, software versions in headers: never in a client document, http-forensics.sh),
and two leads that need a person (obfuscated inline scripts, brand sign-in links to a third host).
Passive only: every rule reads what the crawl already fetched; leaked credentials are masked by full-extract.py before
they reach the crawl record and are never tried. The TLS rules read the one handshake per host full-extract.py made.
"""
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host
from rules.core_rules import html_
from rules.links import on_site, sources
import crawl_transport as _tx

CAT = "Security"

POINTERS = [
    {"category": CAT, "subject": "Mixed content (http:// files on https:// pages)", "points_at": "rd-http-resource-on-https",
     "why": "It lists https pages that load stylesheets or scripts (a problem) or images (a warning) from http:// "
            "addresses."},
]


# ---- shared --------------------------------------------------------------------------------------------------
def need6(ctx, *names):
    """Fields added by extract schema 6. A crawl without them leaves the rule not measured."""
    rows = html_(ctx) or ctx.pages
    if not rows or not all(any(n in p for p in rows) for n in names):
        raise NotMeasured("this crawl did not record " + ", ".join(names) + " (made before extract schema 6)")


def real(ctx):
    """The pages a rule judges: HTML pages that answered 200, real pages (sources: each address once, ?utm copies
    left out), bot-check pages left out (their headers are the firewall's, not the site's)."""
    if not hasattr(ctx, "_memo_real"):
        ctx._memo_real = [p for p in sources(ctx) if not _tx.CHALLENGE_RE.search(p.get("title") or "")]
    return ctx._memo_real


def hdr_pages(ctx):
    need6(ctx, "resp_headers")
    ps = [p for p in real(ctx) if isinstance(p.get("resp_headers"), dict)]
    if not ps:
        raise NotMeasured("no page's answer headers were recorded on this crawl")
    return ps


def is_https(p):
    return urlsplit(p.get("final_url") or p["url"]).scheme == "https"


def H(p, name):
    return (p.get("resp_headers") or {}).get(name)


def https_pages(ctx):
    ps = [p for p in hdr_pages(ctx) if is_https(p)]
    if not ps:
        raise NotMeasured("no page was served over https (see sc-http-pages)")
    return ps


def meta_csp(p):
    return ", ".join(x.get("content") or "" for x in p.get("http_equiv") or []
                     if (x.get("name") or "") == "content-security-policy")


def csp_dirs(v):
    """'default-src a b; script-src c' -> {'default-src': ['a', 'b'], 'script-src': ['c']} (first one of a name wins;
    several policies joined by ',' are each enforced: the directives of all of them are merged here)."""
    out = {}
    for pol in (v or "").split(","):
        for d in pol.split(";"):
            t = d.strip().split()
            if t:
                out.setdefault(t[0].lower(), [x.lower() for x in t[1:]])
    return out


def hsts_max_age(v):
    m = re.search(r"max-age\s*=\s*\"?(\d+)", v or "", re.I)
    return int(m.group(1)) if m else None


def site_sends_hsts(ctx):
    for p in real(ctx):
        v = H(p, "strict-transport-security")
        if v and is_https(p) and (hsts_max_age(v) or 0) > 0:
            return True
    return False


def tls_hosts(ctx):
    t = ctx.crawl.get("tls")
    if t is None:
        raise NotMeasured("the TLS check did not run (made before extract schema 6, or turned off with CHECK_TLS=0)")
    hs = [h for h in t.get("hosts") or [] if isinstance(h, dict)]
    if not hs:
        raise NotMeasured("no TLS handshake was made: " + (t.get("stopped") or "no https host"))
    return hs


def _hurl(h):
    return f"https://{h['host']}" + (f":{h['port']}" if h.get("port") not in (None, 443) else "") + "/"


# =================================================================================================== client
@rule(id="sc-http-pages", category=CAT,
      name="Pages served over an insecure http:// connection",
      checks="This site's HTML pages that answered 200 at an http:// address (after any redirect), each address once.",
      why="Browsers mark http:// pages 'Not secure', anything typed on them travels unencrypted, and Google prefers "
          "the https version of a page.",
      fix="Install a certificate (free from most hosts) and redirect every http:// address to its https:// version.",
      needs="crawl", audience="client", max_severity="high",
      false_positives="A page reached only through an old http:// link that the server does not redirect is listed "
                      "here too (and by check 12 for the home page).")
def r_http_pages(ctx):
    seen, items = {}, []
    for p in ctx.pages:
        if p.get("status") != 200 or p.get("non_html") or "html" not in str(p.get("content_type") or "html").lower():
            continue
        f = p.get("final_url") or p["url"]
        if not on_site(ctx, f) or _tx.CHALLENGE_RE.search(p.get("title") or ""):
            continue
        seen.setdefault(url_key(f), f)
    for k, f in seen.items():
        if urlsplit(f).scheme == "http":
            items.append(Item(f, "served over http://"))
    return Outcome(len(seen), items, population=max(1, len(seen)))


@rule(id="sc-http-no-redirect", category=CAT,
      name="http:// addresses that do not move visitors to https://",
      checks="Addresses of this site the crawl requested with http:// (old links, the sitemap): a redirect to https:// "
             "passes; a page served on http:// is a problem, or a warning when the site sends HSTS (browsers then "
             "switch to https:// themselves after the first visit).",
      why="Without the redirect the insecure copy of the page stays reachable and Google sees two addresses.",
      fix="Redirect (301) every http:// address to the same https:// address.",
      needs="crawl", audience="client", max_severity="medium",
      overlaps="check 12 (tests the home page's http:// address live on both hosts, HSTS-aware)",
      false_positives="Not measured when the crawl requested no http:// address; check 12 tests the home page.")
def r_http_no_redirect(ctx):
    rows = {}
    for p in ctx.pages:
        if urlsplit(p["url"]).scheme == "http" and on_site(ctx, p["url"]) and isinstance(p.get("status"), int):
            rows.setdefault(url_key(p["url"]), p)
    if not rows:
        raise NotMeasured("the crawl requested no http:// address of this site; check 12 tests the home page's "
                          "http:// address live")
    hsts = site_sends_hsts(ctx) if any("resp_headers" in p for p in ctx.html) else False
    items, judged = [], 0
    for p in rows.values():
        if p["status"] in _tx.UNKNOWN_STATUSES:
            continue
        judged += 1
        f = p.get("final_url") or p["url"]
        if p["status"] == 200 and urlsplit(f).scheme == "http":
            items.append(Item(p["url"], "served on http://" + (" (the site sends HSTS: browsers upgrade after a first "
                                                                "visit)" if hsts else ""), "warn" if hsts else "fail"))
    if not judged:
        raise NotMeasured("every http:// address the crawl requested was refused (401/403/429)")
    return Outcome(judged, items, population=judged)


@rule(id="sc-hsts-missing", category=CAT,
      name="https pages without Strict-Transport-Security (HSTS)",
      checks="https pages whose answer has no Strict-Transport-Security header, or one with max-age=0 (which switches "
             "it off).",
      why="HSTS tells browsers to use https:// for the site every time, even when someone types http://.",
      fix="Send Strict-Transport-Security: max-age=31536000 (one year) from the server or CDN.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 26 (security headers of the home page)",
      false_positives="Only the final answer's headers are read. includeSubDomains and preload are choices, not "
                      "judged. A header added by JavaScript does not exist for browsers either.")
def r_hsts(ctx):
    ps = https_pages(ctx)
    items = []
    for p in ps:
        v = H(p, "strict-transport-security")
        if not v:
            items.append(Item(p["url"], "no Strict-Transport-Security header"))
        elif hsts_max_age(v) == 0:
            items.append(Item(p["url"], "max-age=0 (HSTS switched off)"))
        elif hsts_max_age(v) is None:
            items.append(Item(p["url"], f"no readable max-age in '{v[:60]}'", "warn"))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-csp-missing", category=CAT,
      name="Pages without a Content-Security-Policy",
      checks="Pages with no Content-Security-Policy header and no <meta http-equiv=Content-Security-Policy>; a policy "
             "sent only as Content-Security-Policy-Report-Only (it reports, it does not protect) is a warning.",
      why="A policy limits where scripts may come from, so injected code has a harder time running. An enforced "
          "policy also stops the site's own inline scripts and click handlers (onclick ...) unless they are allowed, "
          "and browsers and search engines then never run them.",
      fix="First move inline scripts and on* handlers (onclick ...) into script files; inline script blocks may "
          "instead get a nonce or hash. Then add a Content-Security-Policy, starting in report-only "
          "mode to see what it would block, and enforce it only when the site's own code is no longer reported.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 26 (security headers of the home page)",
      false_positives="Only the final answer's headers are read; most small-business sites have no policy.")
def r_csp(ctx):
    ps = hdr_pages(ctx)
    items = []
    for p in ps:
        if H(p, "content-security-policy") or meta_csp(p):
            continue
        if H(p, "content-security-policy-report-only"):
            items.append(Item(p["url"], "report-only policy (not enforced)", "warn"))
        else:
            items.append(Item(p["url"], "no Content-Security-Policy"))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-frame-protection-missing", category=CAT,
      name="Pages other sites can show inside a frame",
      checks="Pages with neither X-Frame-Options (DENY or SAMEORIGIN) nor a Content-Security-Policy header with "
             "frame-ancestors. X-Frame-Options: ALLOW-FROM (ignored by today's browsers) is a warning.",
      why="Another site can load the page in an invisible frame and trick visitors into clicking (clickjacking).",
      fix="Send X-Frame-Options: SAMEORIGIN, or frame-ancestors 'self' in the Content-Security-Policy.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 26 (security headers of the home page)",
      false_positives="A page meant to be embedded elsewhere (a booking widget) is listed but correct. frame-ancestors "
                      "in a <meta> policy is ignored by browsers, so it does not count.")
def r_frame(ctx):
    ps = hdr_pages(ctx)
    items = []
    for p in ps:
        xfo = (H(p, "x-frame-options") or "").strip().lower()
        if "frame-ancestors" in csp_dirs(H(p, "content-security-policy")) or xfo.startswith(("deny", "sameorigin")):
            continue
        if xfo.startswith("allow-from"):
            items.append(Item(p["url"], "X-Frame-Options: ALLOW-FROM (ignored by browsers)", "warn"))
        else:
            items.append(Item(p["url"], "no X-Frame-Options and no frame-ancestors"
                              + (f" (X-Frame-Options: {xfo[:30]})" if xfo else "")))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-nosniff-missing", category=CAT,
      name="Pages without X-Content-Type-Options: nosniff",
      checks="Pages whose answer has no X-Content-Type-Options: nosniff.",
      why="Without it a browser may guess a file's type and run an upload as a script.",
      fix="Send X-Content-Type-Options: nosniff with every answer.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 26 (security headers of the home page)",
      false_positives="Only the HTML pages' headers are read; the setting matters most on files and uploads.")
def r_nosniff(ctx):
    ps = hdr_pages(ctx)
    items = [Item(p["url"], f"X-Content-Type-Options: {H(p, 'x-content-type-options')[:30]}"
                  if H(p, "x-content-type-options") else "no X-Content-Type-Options")
             for p in ps if (H(p, "x-content-type-options") or "").strip().lower() != "nosniff"]
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-referrer-policy-missing", category=CAT,
      name="Pages without a Referrer-Policy",
      checks="Pages with no Referrer-Policy header and no <meta name=referrer> (a warning: browsers then use "
             "strict-origin-when-cross-origin, a safe default); a policy of unsafe-url (sends every full address to "
             "other sites) is a problem.",
      why="The policy decides how much of a page's address other sites see when a visitor follows a link.",
      fix="Send Referrer-Policy: strict-origin-when-cross-origin.",
      needs="crawl", audience="client", max_severity="low",
      overlaps="check 26 (security headers of the home page)",
      false_positives="A missing policy is only a warning: today's browsers apply a safe default.")
def r_referrer(ctx):
    ps = hdr_pages(ctx)
    items = []
    for p in ps:
        v = (H(p, "referrer-policy") or p.get("meta_referrer") or "").strip().lower()
        if not v:
            items.append(Item(p["url"], "no Referrer-Policy (browser default applies)", "warn"))
        elif "unsafe-url" in v.split(",")[-1]:
            items.append(Item(p["url"], "Referrer-Policy: unsafe-url"))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-form-insecure-action", category=CAT,
      name="Forms that send what visitors type to an http:// address",
      checks="Forms whose action is an http:// address: a problem when the form posts or holds a password field, a "
             "warning for a GET form (a search box).",
      why="What the visitor types (name, phone, message, password) travels unencrypted, and browsers warn before "
          "sending it.",
      fix="Change the form's action to the https:// address (or to a path starting with /).",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Forms written by JavaScript after the page loads are not seen. A form on a page that is itself "
                      "on http:// is sc-http-pages' and sc-password-on-http's.")
def r_form_action(ctx):
    need6(ctx, "forms_sec")
    ps = [p for p in real(ctx) if isinstance(p.get("forms_sec"), list)]
    items = []
    for p in ps:
        bad = [f for f in p["forms_sec"] if str(f.get("action") or "").lower().startswith("http://")]
        if not bad:
            continue
        hard = [f for f in bad if f.get("method") == "post" or f.get("password")]
        f = (hard or bad)[0]
        items.append(Item(p["url"], f"{len(bad)} form(s) send to http://, e.g. {f['action'][:80]} ({f.get('method') or 'get'}"
                          + (", password" if f.get("password") else "") + ")", "fail" if hard else "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="sc-password-on-http", category=CAT,
      name="Password fields on pages served over http://",
      checks="Pages served on an http:// address that hold an <input type=password>.",
      why="The password travels unencrypted, and browsers show a 'Not secure' warning on the field itself.",
      fix="Serve the page over https:// (and redirect the http:// address).",
      needs="crawl", audience="client", max_severity="high",
      false_positives="Password fields added by JavaScript are not seen.")
def r_password_http(ctx):
    need6(ctx, "password_inputs")
    ps = [p for p in real(ctx) if isinstance(p.get("password_inputs"), int)]
    items = [Item(p["url"], f"{p['password_inputs']} password field(s) on http://") for p in ps
             if not is_https(p) and p["password_inputs"] > 0]
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="sc-leaked-secret", category=CAT,
      name="Access keys or passwords written in the page's code",
      checks="The HTML the crawl fetched (inline scripts and comments included) searched for credentials with a known "
             "shape: private keys, cloud and payment secret keys (AWS, Stripe sk_live, GitHub, Slack, OpenAI, "
             "SendGrid, Mailgun, Shopify ...), database addresses with a password, and passwords in configuration "
             "(password: \"...\" in scripts or JSON, DB_PASSWORD=... lines, wp-config.php define('DB_PASSWORD', ...)). "
             "A problem; an AWS key ID alone, a Stripe test key or a database address on localhost is a warning. Keys "
             "that are public by design (Google Maps and Firebase browser keys, Stripe pk_live, reCAPTCHA and "
             "Turnstile site keys, Sentry DSNs, Algolia search keys) are not listed.",
      why="Anyone who views the page source can use a secret key: send email as the business, charge cards, read the "
          "database.",
      fix="Remove the key from the page today, then create a new one in that service and delete the old one (assume "
          "it was copied).",
      needs="crawl", audience="client", max_severity="high", scope="site",
      false_positives="Passive only: the HTML the crawl already read (external .js files are not fetched). A value "
                      "shaped like a key in a tutorial is listed too; open the page and look. Placeholders (changeme, "
                      "********, {{...}}, your_key ...) and one-word labels (password: \"Passwort\") are left out, so "
                      "a real password that is one plain word is missed. full-extract.py masks every value it finds "
                      "in EVERY stored field (links, scripts, redirects, text) before the row is written, so no "
                      "output holds it whole; an address holding one is never requested.")
def r_secrets(ctx):
    need6(ctx, "secrets")
    ps = [p for p in real(ctx) if isinstance(p.get("secrets"), list)]
    items = []
    for p in ps:
        s = p["secrets"]
        if not s:
            continue
        hard = [x for x in s if x.get("level") == "fail"]
        x = (hard or s)[0]
        more = (p.get("secrets_n") or len(s)) - 1
        items.append(Item(p["url"], f"{x['kind']}: {x['masked']} in {x.get('where') or 'the page'}"
                          + (f" (+{more} more)" if more > 0 else ""), "fail" if hard else "warn"))
    return Outcome(len(ps), items, population=max(1, len(ps)))


def _cert_problem(err):
    e = (err or "").lower()
    if "unable to get local issuer" in e:
        return "warn", "the server does not send the full certificate chain (Chrome repairs it; other browsers and apps may refuse)"
    if "expired" in e:
        return "fail", "the certificate has expired"
    if "not yet valid" in e:
        return "fail", "the certificate is not valid yet"
    if "hostname mismatch" in e or "doesn't match" in e or "ip address mismatch" in e:
        return "fail", "the certificate is for a different name"
    if "self-signed" in e or "self signed" in e:
        return "fail", "the certificate is self-signed (no browser trusts it)"
    return "fail", f"browsers reject the certificate ({err[13:110] if err.lower().startswith('certificate: ') else err[:100]})"


@rule(id="sc-tls-certificate", category=CAT,
      name="Hosts whose security certificate browsers do not accept",
      checks="One TLS handshake per https host of the crawl (4 at most), verified as a browser does: an expired, "
             "not-yet-valid, self-signed or wrong-name certificate is a problem; a server that does not send its full "
             "chain is a warning. Passing hosts show the expiry date.",
      why="Visitors get a full-page 'Your connection is not private' warning, and most leave.",
      fix="Renew the certificate (or turn on the host's automatic renewal) and send the full chain.",
      needs="crawl", audience="client", max_severity="high", scope="site",
      false_positives="Hosts that did not answer the handshake are not judged. Our list of trusted authorities is the "
                      "audit machine's, close to but not exactly a browser's. The expiry date is shown, never judged: "
                      "no 'expires soon' limit.")
def r_tls_cert(ctx):
    hs = tls_hosts(ctx)
    items, judged, notes = [], 0, []
    for h in hs:
        if h.get("ok") is True:
            judged += 1
            notes.append(f"{h['host']}: valid until {h.get('not_after') or '?'}"
                         + (f" ({h['days_left']} days left)" if isinstance(h.get("days_left"), int) else "")
                         + (f", issuer {h['issuer']}" if h.get("issuer") else ""))
        elif h.get("ok") is False and str(h.get("error") or "").startswith("certificate"):
            judged += 1
            lvl, why = _cert_problem(h["error"])
            items.append(Item(_hurl(h), why, lvl, covered_by=f"12:tls:{h['host']}"))
    if not judged:
        raise NotMeasured("no host's certificate could be read: " + "; ".join(
            f"{h['host']} {h.get('error') or 'no answer'}"[:120] for h in hs))
    return Outcome(judged, items, population=judged, note="; ".join(notes)[:400])


_OLD_TLS = re.compile(r"PROTOCOL_VERSION|UNSUPPORTED_PROTOCOL|NO_PROTOCOLS_AVAILABLE|unsupported protocol|"
                      r"protocol version", re.I)


@rule(id="sc-tls-protocol", category=CAT,
      name="Hosts that speak only outdated TLS versions",
      checks="The TLS version each https host agreed in our handshake (our client offers TLS 1.2 and 1.3): TLS 1.0 "
             "or 1.1, or a server that offers nothing newer, is a problem.",
      why="Browsers refused TLS 1.0 and 1.1 in 2020: those visitors get an error page instead of the site.",
      fix="Ask the host to turn on TLS 1.2 and 1.3 (any current server or CDN has them).",
      needs="crawl", audience="client", max_severity="high", scope="site",
      false_positives="One handshake per host shows the newest version the server speaks; whether it ALSO still "
                      "accepts TLS 1.0 is not tested (that needs more handshakes than we make). HSTS options "
                      "(includeSubDomains, preload) are choices and not judged.")
def r_tls_protocol(ctx):
    hs = tls_hosts(ctx)
    items, judged, notes = [], 0, []
    for h in hs:
        if h.get("ok") is True and h.get("version"):
            judged += 1
            notes.append(f"{h['host']}: {h['version']}")
            if h["version"] in ("SSLv2", "SSLv3", "TLSv1", "TLSv1.1"):
                items.append(Item(_hurl(h), f"agreed {h['version']}"))
        elif h.get("ok") is False and _OLD_TLS.search(str(h.get("error") or "")):
            judged += 1
            items.append(Item(_hurl(h), "offers no TLS version a current browser accepts "
                                        f"({str(h['error'])[:80]})"))
    if not judged:
        raise NotMeasured("no handshake finished: " + "; ".join(f"{h['host']} {h.get('error') or '?'}"[:120] for h in hs))
    return Outcome(judged, items, population=judged, note="; ".join(notes)[:300])


# ================================================================================================= operator
@rule(id="sc-version-disclosure", category=CAT,
      name="Headers that name the server software's version",
      checks="Server, X-Powered-By and X-Generator headers with a version number, and X-AspNet-Version / "
             "X-AspNetMvc-Version. A bare name (Server: nginx) passes.",
      why="A version number hands attackers a shortlist of known holes to try.",
      fix="Have the host hide the version (server_tokens off, expose_php = Off, remove X-Powered-By).",
      needs="crawl", audience="operator", max_severity="low",
      overlaps="check 27 (end-of-life PHP and other software named in the home page's headers)",
      false_positives="Operator only: an exact version never goes in a client document (http-forensics.sh); check 27 "
                      "ships the out-of-support case. Proxies can send misleading Server headers.")
def r_version(ctx):
    ps = hdr_pages(ctx)
    items = []
    for p in ps:
        hits = [f"{n}: {H(p, n)[:50]}" for n in ("server", "x-powered-by", "x-generator")
                if H(p, n) and re.search(r"\d+\.\d+", H(p, n))]
        hits += [f"{n}: {H(p, n)[:20]}" for n in ("x-aspnet-version", "x-aspnetmvc-version") if H(p, n)]
        if hits:
            items.append(Item(p["url"], "; ".join(hits), "warn"))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-permissions-policy-missing", category=CAT,
      name="Pages without a Permissions-Policy",
      checks="Pages whose answer has no Permissions-Policy (or older Feature-Policy) header.",
      why="The header switches off browser features (camera, microphone, location) the site does not use.",
      fix="Send Permissions-Policy: camera=(), microphone=(), geolocation=() (keep what the site needs).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: hardening advice, no fault on its own; most sites send none.")
def r_permissions(ctx):
    ps = hdr_pages(ctx)
    items = [Item(p["url"], "no Permissions-Policy", "warn") for p in ps
             if not H(p, "permissions-policy") and not H(p, "feature-policy")]
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-coop-missing", category=CAT,
      name="Pages without Cross-Origin-Opener-Policy",
      checks="Pages whose answer has no Cross-Origin-Opener-Policy header.",
      why="The header cuts the link between the page and a window that opened it from another site.",
      fix="Send Cross-Origin-Opener-Policy: same-origin (same-origin-allow-popups when the site opens payment or "
          "sign-in popups).",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: hardening advice, no fault on its own; it can break sign-in popups.")
def r_coop(ctx):
    ps = hdr_pages(ctx)
    items = [Item(p["url"], "no Cross-Origin-Opener-Policy", "warn") for p in ps if not H(p, "cross-origin-opener-policy")]
    return Outcome(len(ps), items, population=len(ps))


def _csp_pages(ctx):
    ps = [p for p in hdr_pages(ctx) if H(p, "content-security-policy")]
    if not ps:
        raise NotMeasured("no page sends an enforced Content-Security-Policy header (sc-csp-missing lists them)")
    return ps


@rule(id="sc-csp-weak", category=CAT,
      name="Content-Security-Policies that still let injected scripts run",
      checks="Enforced policies whose script-src (or default-src) allows 'unsafe-inline' without a nonce, a hash or "
             "'strict-dynamic', allows 'unsafe-eval', or that leave object-src or base-uri open.",
      why="Such a policy exists on paper but does not stop most script injection.",
      fix="Before tightening script-src, move inline scripts and on* handlers (onclick ...) into script files; "
          "inline script blocks may instead get a nonce or hash. Only then remove 'unsafe-inline'. Never remove "
          "'unsafe-inline' on its own: the page's own inline code would stop running for visitors and search "
          "engines. Drop 'unsafe-eval' once no script needs it; add object-src 'none' and base-uri 'none'.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a grading of a policy the site already chose; many platforms need "
                      "'unsafe-inline' until their inline code is moved or given nonces. No crawler runs inline "
                      "script that the page's policy blocks. Not measured when no page sends a policy.")
def r_csp_weak(ctx):
    ps = _csp_pages(ctx)
    items = []
    for p in ps:
        d = csp_dirs(H(p, "content-security-policy"))
        sc = d.get("script-src", d.get("default-src"))
        why = []
        if sc is None:
            why.append("no script-src or default-src")
        else:
            if "'unsafe-inline'" in sc and not any(x.startswith(("'nonce-", "'sha256-", "'sha384-", "'sha512-"))
                                                   or x == "'strict-dynamic'" for x in sc):
                why.append("'unsafe-inline' scripts")
            if "'unsafe-eval'" in sc:
                why.append("'unsafe-eval'")
        if "object-src" not in d and d.get("default-src") != ["'none'"]:
            why.append("no object-src")
        if "base-uri" not in d:
            why.append("no base-uri")
        if why:
            items.append(Item(p["url"], ", ".join(why), "warn"))
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-trusted-types-missing", category=CAT,
      name="Policies without Trusted Types",
      checks="Pages that send a Content-Security-Policy without require-trusted-types-for 'script'.",
      why="Trusted Types stop scripts from writing raw HTML into the page, the usual route of DOM injection.",
      fix="Add require-trusted-types-for 'script' to the policy once the site's scripts support it.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: advanced hardening few sites can turn on without code changes. Only graded on "
                      "pages that already send a policy.")
def r_trusted_types(ctx):
    ps = _csp_pages(ctx)
    items = [Item(p["url"], "no require-trusted-types-for", "warn") for p in ps
             if "require-trusted-types-for" not in csp_dirs(H(p, "content-security-policy"))]
    return Outcome(len(ps), items, population=len(ps))


@rule(id="sc-blank-target-opener", category=CAT,
      name="Links to other sites that open a new tab without rel=noopener",
      checks="Links to other sites with target=_blank and neither noopener nor noreferrer in rel.",
      why="In old browsers the opened site could redirect the original tab (tab-nabbing).",
      fix="Add rel=\"noopener\" to links that open a new tab.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: every current browser treats target=_blank as noopener since 2021, so this is "
                      "no fault for today's visitors.")
def r_blank(ctx):
    need6(ctx, "blank_links")
    ps = [p for p in real(ctx) if isinstance(p.get("blank_links"), dict)]
    items = [Item(p["url"], f"{p['blank_links']['unsafe']} link(s), e.g. {(p['blank_links'].get('samples') or ['?'])[0][:80]}",
                  "warn") for p in ps if p["blank_links"].get("unsafe")]
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="sc-paste-blocked", category=CAT,
      name="Fields that block pasting",
      checks="Inputs whose onpaste attribute returns false or calls preventDefault.",
      why="Blocking paste stops password managers and makes people pick weaker passwords.",
      fix="Remove the onpaste handler.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a usability and security advice, not a search problem. Handlers added from a "
                      "script file are not seen.")
def r_paste(ctx):
    need6(ctx, "paste_blocked")
    ps = [p for p in real(ctx) if isinstance(p.get("paste_blocked"), dict)]
    items = [Item(p["url"], f"{p['paste_blocked']['n']} field(s), e.g. {(p['paste_blocked'].get('samples') or ['?'])[0]}")
             for p in ps if p["paste_blocked"].get("n")]
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="sc-protocol-relative", category=CAT,
      name="Addresses written without a protocol (//host/file)",
      checks="src and href values that start with // instead of https://.",
      why="On an http:// page such a file loads unencrypted; on https:// it works but depends on the page's protocol.",
      fix="Write the full https:// address.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: on https pages it is harmless; the http case is sc-http-pages'.")
def r_protocol_relative(ctx):
    need6(ctx, "protocol_relative")
    ps = [p for p in real(ctx) if isinstance(p.get("protocol_relative"), dict)]
    items = [Item(p["url"], f"{p['protocol_relative']['n']} address(es), e.g. "
                  f"{(p['protocol_relative'].get('samples') or ['?'])[0][:80]}", "warn")
             for p in ps if p["protocol_relative"].get("n")]
    return Outcome(len(ps), items, population=len(html_(ctx)))


def _cookie_pages(ctx):
    need6(ctx, "set_cookies")
    ps = [p for p in real(ctx) if p.get("set_cookies")]
    return ps


@rule(id="sc-cookie-flags", category=CAT,
      name="Cookies without Secure, HttpOnly or a valid SameSite",
      checks="Cookies the crawl received (Set-Cookie on the HTML pages): SameSite=None without Secure is a problem "
             "(browsers drop that cookie); on https pages a cookie without Secure, or without HttpOnly, is a warning.",
      why="A cookie without Secure can travel over http://; one without HttpOnly can be read by any script on the "
          "page.",
      fix="Set Secure and HttpOnly on session cookies, and SameSite=Lax unless a cookie must cross sites.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: we visit as a stranger (no login), so session cookies of signed-in users are "
                      "not seen, and some cookies must be readable by scripts. Cookies set by JavaScript are not seen. "
                      "Names starting __Secure- or __Host- are always Secure.")
def r_cookie_flags(ctx):
    ps = _cookie_pages(ctx)
    items = []
    for p in ps:
        hard, soft = [], []
        for c in p["set_cookies"]:
            sec = c.get("secure") or str(c.get("name") or "").startswith(("__Secure-", "__Host-"))
            if c.get("samesite") == "none" and not sec:
                hard.append(f"{c['name']} (SameSite=None without Secure)")
            elif is_https(p) and not sec:
                soft.append(f"{c['name']} (no Secure)")
            elif not c.get("httponly"):
                soft.append(f"{c['name']} (no HttpOnly)")
        if hard or soft:
            items.append(Item(p["url"], "; ".join((hard + soft)[:4]), "fail" if hard else "warn"))
    return Outcome(len(ps), items, population=max(1, len(ps)),
                   note="" if ps else "no page set a cookie on our visit")


def _lifetime_days(c, now):
    if isinstance(c.get("max_age"), int):
        return c["max_age"] / 86400
    if c.get("expires"):
        try:
            return (parsedate_to_datetime(c["expires"]) - now).total_seconds() / 86400
        except Exception:
            return None
    return None


@rule(id="sc-cookie-lifetime", category=CAT,
      name="Cookies set to last longer than browsers keep them",
      checks="Cookies the crawl received whose Max-Age or Expires lies more than 400 days ahead.",
      why="Browsers cut every cookie to 400 days, so the longer date is not honoured.",
      fix="Set the lifetime to 400 days or less.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: no harm to visitors; the browser simply shortens the cookie. Cookies set by "
                      "JavaScript are not seen.")
def r_cookie_life(ctx):
    ps = _cookie_pages(ctx)
    now = datetime.now(timezone.utc)
    items = []
    for p in ps:
        long_ = [c["name"] for c in p["set_cookies"] if (_lifetime_days(c, now) or 0) > 400]
        if long_:
            items.append(Item(p["url"], f"{len(long_)} cookie(s), e.g. {long_[0][:40]}", "warn"))
    return Outcome(len(ps), items, population=max(1, len(ps)))


# Hosts whose files change on purpose (per browser, per account or per release): a hash cannot be pinned on them.
_SRI_DYNAMIC = {"fonts.googleapis.com", "www.googletagmanager.com", "googletagmanager.com", "www.google-analytics.com",
                "maps.googleapis.com", "www.google.com", "www.gstatic.com", "www.recaptcha.net", "js.stripe.com",
                "connect.facebook.net", "static.cloudflareinsights.com", "challenges.cloudflare.com",
                "widget.intercom.io", "js.hs-scripts.com", "embed.tawk.to", "static.hotjar.com", "cdn.shopify.com",
                "assets.calendly.com", "www.youtube.com", "player.vimeo.com", "pagead2.googlesyndication.com"}


@rule(id="sc-sri-missing", category=CAT,
      name="Scripts and stylesheets from other sites without an integrity hash",
      checks="<script src> and stylesheets on another host (not this site or its subdomains) without an integrity "
             "attribute.",
      why="If that host is hacked, the changed file runs on this site; an integrity hash makes the browser refuse it.",
      fix="Add integrity and crossorigin attributes to fixed library files from CDNs.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: files that change on purpose cannot carry a hash; the best-known such hosts "
                      "(Google Fonts CSS, tag managers, Stripe.js, reCAPTCHA, chat and video widgets) are left out, "
                      "others still show.")
def r_sri(ctx):
    need6(ctx, "scripts_ext", "stylesheets")
    ps = [p for p in real(ctx) if isinstance(p.get("scripts_ext"), list)]
    items = []

    def fixed(u):
        return (u.startswith(("http://", "https://")) and not on_site(ctx, u)
                and (urlsplit(u).hostname or "").lower() not in _SRI_DYNAMIC)
    for p in ps:
        ext = [x["src"] for x in p.get("scripts_ext") or [] if fixed(x.get("src") or "") and not x.get("integrity")]
        ext += [x["href"] for x in p.get("stylesheets") or [] if fixed(x.get("href") or "") and not x.get("integrity")]
        if ext:
            items.append(Item(p["url"], f"{len(ext)} file(s), e.g. {ext[0][:80]}", "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


@rule(id="sc-obfuscated-script", category=CAT,
      name="Inline scripts that look obfuscated",
      checks="Inline scripts of 1 KB or more with a 200-character run of high-entropy text (4.5 bits per character or "
             "more) that call eval, Function, atob, fromCharCode or unescape, or that use a packer "
             "(eval(function(p,a,c,k,e,...).",
      why="Injected malware usually hides this way; it is a lead for the hacked-content review.",
      fix="Find which plugin or snippet wrote the script; remove it if nobody can explain it.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: the size and entropy lines are our own, and anti-spam and some "
                      "licensed plugins obfuscate on purpose. Script files are not read. hack-scan.py looks at "
                      "addresses (sitemap, Google's index), not at scripts, so this is the only script check.")
def r_obfuscated(ctx):
    need6(ctx, "inline_js")
    ps = [p for p in real(ctx) if isinstance(p.get("inline_js"), dict)]
    items = []
    for p in ps:
        ob = p["inline_js"].get("obfuscated") or []
        if ob:
            items.append(Item(p["url"], f"{len(ob)} script(s), e.g. {ob[0]['bytes']:,} bytes, entropy {ob[0]['entropy']}, "
                              f"calls {', '.join(ob[0]['calls'])}", "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


_BRAND_HOSTS = {"google": ("google.com", "googleapis.com", "google.co"), "microsoft": ("microsoft.com",
                "microsoftonline.com", "live.com", "office.com"), "apple": ("apple.com",),
                "facebook": ("facebook.com", "fb.com", "meta.com"), "paypal": ("paypal.com",),
                "amazon": ("amazon.com", "amazon.co"), "github": ("github.com",), "linkedin": ("linkedin.com",),
                "twitter": ("twitter.com", "x.com"), "x": ("twitter.com", "x.com")}


@rule(id="sc-brand-signin-offsite", category=CAT,
      name="'Sign in with <brand>' links that go to a third site",
      checks="Links whose text says 'sign in / log in / continue with Google, Microsoft, Apple, Facebook, PayPal, "
             "Amazon, GitHub, LinkedIn or X' and whose address is neither that brand's site nor this site.",
      why="A brand sign-in that leads somewhere else is how phishing pages collect passwords.",
      fix="Check where the button goes; remove it if nobody on the team placed it.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: sign-in services (Auth0, Clerk, Okta, Firebase) legitimately sit between the "
                      "site and the brand. Buttons wired by JavaScript are not seen.")
def r_brand_signin(ctx):
    need6(ctx, "signin_links")
    ps = [p for p in real(ctx) if isinstance(p.get("signin_links"), list)]
    items = []
    for p in ps:
        bad = []
        for s in p["signin_links"]:
            h = bare_host(s.get("href") or "")
            if not h or on_site(ctx, s["href"]):
                continue
            if any(h == b or h.endswith("." + b) or h.startswith(b + ".") or (b.endswith(".co") and h.startswith(b))
                   for b in _BRAND_HOSTS.get(s.get("brand"), ())):
                continue
            bad.append(s)
        if bad:
            items.append(Item(p["url"], f"'{bad[0]['text'][:40]}' goes to {bare_host(bad[0]['href'])}", "warn"))
    return Outcome(len(ps), items, population=len(html_(ctx)))


CLIENT_TITLES = {
    "sc-http-pages": ("1 page loads over an insecure connection", "{n} pages load over an insecure connection"),
    "sc-form-insecure-action": ("1 page has a form that sends what visitors type without encryption",
                                "{n} pages have forms that send what visitors type without encryption"),
    "sc-password-on-http": ("1 page asks for a password over an insecure connection",
                            "{n} pages ask for a password over an insecure connection"),
    "sc-leaked-secret": ("1 page shows an access key or password in its code",
                         "{n} pages show access keys or passwords in their code"),
    "sc-tls-certificate": ("1 web address has a security certificate problem",
                           "{n} web addresses have security certificate problems"),
    "sc-tls-protocol": ("1 web address uses an encryption version browsers refuse",
                        "{n} web addresses use an encryption version browsers refuse"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
