"""robots.txt for the rule catalog: parse once, answer "may <agent> fetch <url>?".

RFC 9309 matching, the way Google documents it:
  * groups: consecutive User-agent lines share the rules that follow; several groups naming the same
    agent are merged; the agent picks the group with the most specific product token that matches
    (googlebot-image > googlebot > *). Product tokens compare case-insensitively.
  * a rule matches when its path pattern matches the start of the URL path (+ query); "*" matches any
    run of characters, a trailing "$" anchors the end. The longest matching pattern wins; on a tie,
    Allow wins. An empty Disallow is no rule. /robots.txt itself is always allowed.
  * percent-escapes are compared in one normal form (hex upper case, unreserved characters decoded) on
    both sides, so /caf%c3%a9 and /caf%C3%A9 match the same rule.
Also read: Sitemap lines (any place in the file), Crawl-delay per group.

Standard library only.
"""
import re
from urllib.parse import urlsplit

_UNRESERVED = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _norm(s):
    def fix(m):
        ch = chr(int(m.group(1), 16))
        return ch if ch in _UNRESERVED else "%" + m.group(1).upper()
    return re.sub(r"%([0-9A-Fa-f]{2})", fix, s or "")


def _compile(pattern):
    p = _norm(pattern)
    anchored = p.endswith("$")
    if anchored:
        p = p[:-1]
    rx = "".join(".*" if c == "*" else re.escape(c) for c in p)
    return re.compile("^" + rx + ("$" if anchored else ""), re.S)


class Group:
    def __init__(self, agents):
        self.agents = agents          # lower-case product tokens
        self.rules = []               # (allow: bool, pattern str, compiled, length)
        self.crawl_delay = None       # float seconds or None


class Robots:
    """Parsed robots.txt. status: the HTTP status the crawl recorded (None = not fetched)."""

    def __init__(self, text, status=200, url=""):
        self.text = (text or "").lstrip("\ufeff")       # a UTF-8 BOM before "User-agent"
        self.status = status
        self.url = url
        self.groups = []
        self.sitemaps = []
        self.bad_lines = []
        self._parse()

    # 404/410 and other 4xx = no robots.txt: everything allowed (RFC 9309 §2.3.1.3). 401/403 (a WAF or a login in
    # front of the file, as check 13 treats it), 429, 5xx, no answer = UNKNOWN: the robots rules are not measured.
    UNKNOWN = (401, 403, 408, 425, 429)

    @property
    def known(self):
        return isinstance(self.status, int) and (self.status == 200 or (400 <= self.status < 500
                                                                        and self.status not in self.UNKNOWN))

    @property
    def present(self):
        return self.status == 200

    def _parse(self):
        cur, in_agents = None, False
        for n, raw in enumerate(self.text.splitlines(), 1):
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if ":" not in line:
                self.bad_lines.append(n)
                continue
            k, v = line.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k in ("user-agent", "useragent", "user agent"):
                if not in_agents or cur is None:
                    cur = Group([])
                    self.groups.append(cur)
                cur.agents.append(v.lower())
                in_agents = True
            elif k == "sitemap":
                if v:
                    self.sitemaps.append(v)
            elif k in ("allow", "disallow"):
                in_agents = False
                if cur is None:          # rule before any user-agent line: ignored (RFC 9309)
                    continue
                if not v:                # empty Disallow / Allow = no rule
                    continue
                cur.rules.append((k == "allow", v, _compile(v), len(_norm(v))))
            elif k == "crawl-delay":
                in_agents = False
                if cur is not None:
                    try:
                        cur.crawl_delay = float(v)
                    except ValueError:
                        self.bad_lines.append(n)
            else:                        # any other directive ends a run of User-agent lines
                in_agents = False

    def groups_for(self, agent):
        """The groups an agent obeys: the most specific matching product token; '*' as the fallback.
        googlebot-image falls back to googlebot, then to '*' (Google's documented order)."""
        agent = agent.lower()
        chain = [agent]
        if "-" in agent:
            chain.append(agent.split("-", 1)[0])
        for tok in chain:
            gs = [g for g in self.groups if tok in g.agents]
            if gs:
                return gs, tok
        gs = [g for g in self.groups if "*" in g.agents]
        return gs, "*" if gs else None

    def crawl_delay(self, agent):
        gs, tok = self.groups_for(agent)
        vals = [g.crawl_delay for g in gs if g.crawl_delay is not None]
        return (max(vals) if vals else None), tok

    def verdict(self, url, agent="googlebot"):
        """-> (allowed: bool, matched pattern or None). An unknown robots.txt raises ValueError."""
        if not self.known:
            raise ValueError("robots.txt not known")
        if not self.present:
            return True, None
        p = urlsplit(url)
        target = _norm((p.path or "/") + ("?" + p.query if p.query else ""))
        if target == "/robots.txt":
            return True, None
        gs, _ = self.groups_for(agent)
        best = None
        for g in gs:
            for allow, pat, rx, ln in g.rules:
                if rx.match(target):
                    if best is None or ln > best[2] or (ln == best[2] and allow and not best[0]):
                        best = (allow, pat, ln)
        if best is None:
            return True, None
        return best[0], best[1]

    def allowed(self, url, agent="googlebot"):
        return self.verdict(url, agent)[0]
