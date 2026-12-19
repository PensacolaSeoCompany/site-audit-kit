"""AI/GEO readiness rules: AI crawlers in robots.txt, AI-related robots.txt lines and meta directives, and how
readable the page code is for answer engines. Ids: ai-*.

Inputs: the robots.txt the crawl recorded (never fetched again here) and the crawl's own rows. No new request is made:
AGENTS.md, .well-known agent files, Markdown versions and robots.txt License targets are judged only when the crawl
happened to fetch them (a link or the sitemap led it there), otherwise not measured.
llms.txt is never a finding: ai-llms-txt is OPERATOR ONLY. Only ai-search-bots-blocked is a client rule; the rest are
advice with no Google effect (operator only).
"""
import re
from urllib.parse import urlsplit

from rules.core import rule, Item, Outcome, NotMeasured
from rules.core_rules import title_of
from rules.crawl import need_robots
from rules.schema import types_of, first, ARTICLE
from rules.links import links_of
from rules.sitepages import pages, indexed, need_home, need_jsonld, jsonld_nodes

CAT = "AI/GEO Readiness"

# Crawlers that fetch pages to ANSWER a user (AI search, an assistant opening a link): blocking them keeps the site out
# of those answers. Crawlers that collect TRAINING data: blocking them is a policy choice, listed in the note only.
# Google-Extended controls Gemini's use of the site, not Google Search or AI Overviews (Googlebot does those).
ANSWER = ("OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Perplexity-User", "Claude-SearchBot", "Claude-User",
          "DuckAssistBot", "MistralAI-User", "YouBot", "Applebot")
TRAINING = ("GPTBot", "ClaudeBot", "anthropic-ai", "CCBot", "Google-Extended", "Applebot-Extended", "Bytespider",
            "meta-externalagent", "cohere-ai", "Amazonbot", "Diffbot", "AI2Bot", "Timpibot", "omgili")


def _home_url(ctx):
    if not ctx.pages and ctx.seed:               # robots.txt kept the audit out of the home page: the file says enough
        return ctx.seed
    h = need_home(ctx)
    return h.get("final_url") or h["url"]


def _blocked(ctx, url, agents):
    return [a for a in agents if not ctx.robots.verdict(url, a.lower())[0]]


# ========================================================================================================= client
@rule(id="ai-search-bots-blocked", category=CAT,
      name="robots.txt blocks AI search crawlers from the home page",
      checks="Site level: robots.txt rules that stop the crawlers AI answer engines use to read a page for a user "
             "(OAI-SearchBot and ChatGPT-User, PerplexityBot, Claude-SearchBot, DuckAssistBot, Applebot ...) from "
             "fetching the home page, by name or through User-agent: *. All of them blocked is a problem; some is a "
             "warning. Training crawlers (GPTBot, CCBot, ClaudeBot, Google-Extended ...) blocked are listed in the "
             "note and never counted.",
      why="A page those crawlers may not read cannot be quoted or linked in ChatGPT search, Perplexity, Claude or Siri "
          "answers.",
      fix="Remove the Disallow lines for the AI search crawlers you want to be found by (training crawlers can stay "
          "blocked).",
      needs="crawl", audience="client", max_severity="medium", scope="site",
      false_positives="Blocking can be a deliberate choice (some hosts add these lines by default: confirm with the "
                      "owner). robots.txt that blocks every crawler, Google included, is cr-robots-blocked-page "
                      "(always serious), not repeated here. robots.txt answering 401/403/429/5xx is unknown.")
def r_ai_bots(ctx):
    need_robots(ctx)
    home = _home_url(ctx)
    if not ctx.robots.present:
        return Outcome(len(ANSWER), [], note="no robots.txt: every crawler may read the site")
    blocked = _blocked(ctx, home, ANSWER)
    trained = _blocked(ctx, home, TRAINING)
    note = (f"AI search crawlers blocked: {', '.join(blocked) or 'none'}; training crawlers blocked: "
            f"{', '.join(trained) or 'none'}")
    if not ctx.robots.verdict(home, "googlebot")[0]:
        return Outcome(len(ANSWER), [Item(home, "robots.txt blocks every crawler from the home page, Google included "
                                                "(cr-robots-blocked-page)", "warn")], note=note)
    if not blocked:
        return Outcome(len(ANSWER), [], note=note)
    lvl = "fail" if len(blocked) == len(ANSWER) else "warn"
    return Outcome(len(ANSWER), [Item(home, f"blocked: {', '.join(blocked)}", lvl)], note=note)


# ======================================================================================================= operator
_CS_KEYS = {"search", "ai-input", "ai-train"}


def _robots_lines(ctx, name):
    out = []
    for n, raw in enumerate((ctx.robots.text or "").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if ":" in line and line.split(":", 1)[0].strip().lower() == name:
            out.append((n, line.split(":", 1)[1].strip()))
    return out


@rule(id="ai-content-signal", category=CAT,
      name="robots.txt Content-Signal lines that are malformed or contradict the Disallow rules",
      checks="Site level: Content-Signal lines whose keys are not search, ai-input or ai-train or whose values are not "
             "yes or no, and ai-train=yes while a training crawler (GPTBot, CCBot, Google-Extended, ClaudeBot, "
             "Bytespider) is blocked from the home page.",
      why="The line is meant to state the site's AI policy; a malformed or contradicting one states nothing.",
      fix="Write Content-Signal: search=yes, ai-input=yes, ai-train=no (yes or no each) and keep it in step with the "
          "Disallow lines.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only: Google ignores the line. No Content-Signal line passes.")
def r_content_signal(ctx):
    need_robots(ctx)
    lines = _robots_lines(ctx, "content-signal") if ctx.robots.present else []
    probs = []
    train_yes = False
    for n, v in lines:
        for part in [x.strip() for x in v.split(",") if x.strip()]:
            k, _, val = part.partition("=")
            k, val = k.strip().lower(), val.strip().lower()
            if k not in _CS_KEYS or val not in ("yes", "no"):
                probs.append(f"line {n}: '{part[:40]}'")
            elif k == "ai-train" and val == "yes":
                train_yes = True
    if train_yes and lines:
        home = _home_url(ctx)
        blk = _blocked(ctx, home, ("GPTBot", "CCBot", "Google-Extended", "ClaudeBot", "Bytespider"))
        if blk:
            probs.append(f"ai-train=yes but {', '.join(blk)} blocked")
    items = [Item(ctx.seed, "; ".join(probs[:4]), "warn")] if probs else []
    return Outcome(len(lines), items, note=f"{len(lines)} Content-Signal line(s)")


def _llms(h):
    return bool(re.search(r"/(\.well-known/)?llms(-full)?\.txt$", (urlsplit(h or "").path or ""), re.I))


@rule(id="ai-llms-txt", category=CAT,
      name="No llms.txt referenced or fetched (for the operator)",
      checks="Site level: no crawled page links to an llms.txt file (<a>, <link rel=llms>, <meta name=llms>) and the "
             "crawl did not fetch one. An entry in the sitemap files counts as a reference.",
      why="Some AI tools read /llms.txt as a summary of the site.",
      fix="Optional: publish /llms.txt.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only (llms.txt is never a finding, and listing it in the sitemap is fine). The file "
                      "itself is not requested. <link rel=llms> and <meta name=llms> need extract schema 8.")
def r_llms(ctx):
    rows = pages(ctx)
    if not rows:
        raise NotMeasured("no page was read")
    for p in ctx.pages:
        if _llms(p["url"]) and p.get("status") == 200:
            return Outcome(len(rows), [], note=f"fetched: {p['url']}")
    for p in rows:
        for l in links_of(p):
            if _llms(l.get("href")):
                return Outcome(len(rows), [], note=f"linked from {p['url']}")
        if p.get("llms_refs"):
            return Outcome(len(rows), [], note=f"referenced on {p['url']}")
    if ctx.sitemap:
        for f, ents in ctx.sitemap.entries.items():
            if any(_llms(loc) for loc, _ in ents):
                return Outcome(len(rows), [], note=f"listed in {f}")
    return Outcome(len(rows), [Item(ctx.seed, "no llms.txt linked, listed or fetched", "warn")])


@rule(id="ai-noai-directives", category=CAT,
      name="Pages that carry noai or noimageai (for the operator)",
      checks="Pages whose robots meta tags or X-Robots-Tag headers say noai or noimageai. Listed, not judged.",
      why="They ask AI tools not to use the page or its images; worth knowing when the owner wants AI visibility.",
      fix="Nothing, when it is meant.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a note. Google and most AI crawlers do not read these words.")
def r_noai(ctx):
    rows = pages(ctx)
    items = []
    for p in rows:
        v = " ".join([str(p.get("meta_robots") or "")] + [str(x) for x in (p.get("xrobots_headers") or [])]).lower()
        hits = sorted(set(re.findall(r"(?<![\w-])(noai|noimageai)(?![\w-])", v)))
        if hits:
            items.append(Item(p["url"], ", ".join(hits), "warn"))
    return Outcome(len(rows), items, population=len(rows) or 1)


_SEMANTIC = ("main", "article", "section", "nav", "header", "footer", "aside")


@rule(id="ai-semantic-html", category=CAT,
      name="Pages with no <main> or <article> element",
      checks="Indexable pages whose code has neither a <main> nor an <article> element (the note lists the other "
             "HTML5 section elements found).",
      why="Answer engines and screen readers find the page's own content faster when it sits in <main> or <article>.",
      fix="Wrap the page's own content in <main> (and each post in <article>) in the template.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: Google reads pages without these elements. The accessibility side is "
                      "ax-main-landmark (on the rendered sample).")
def r_semantic(ctx):
    rows = [p for p in indexed(ctx) if isinstance(p.get("html_tag_inventory"), dict)]
    if not rows:
        raise NotMeasured("this crawl did not record the element counts")
    items = []
    for p in rows:
        inv = p["html_tag_inventory"]
        if not inv.get("main") and not inv.get("article"):
            other = [t for t in _SEMANTIC if inv.get(t)]
            items.append(Item(p["url"], "no <main> or <article>" + (f"; has {', '.join(other)}" if other else
                                                                    "; no HTML5 section element at all"), "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="ai-content-structure", category=CAT,
      name="Long pages with no subheadings",
      checks="Indexable pages of 300 visible words or more with no H2 to H6.",
      why="Answer engines quote passages; subheadings mark where a passage starts and what it answers.",
      fix="Break the text into sections with H2 subheadings that say what each section answers.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: 300 words is a convention, not a limit.")
def r_structure(ctx):
    rows = [p for p in indexed(ctx) if isinstance(p.get("heading_counts"), dict)]
    if not rows:
        raise NotMeasured("this crawl did not record the headings")
    items = []
    for p in rows:
        w = p.get("visible_words") if isinstance(p.get("visible_words"), int) else int(p.get("word_count") or 0)
        if w >= 300 and not any(p["heading_counts"].get(h) for h in ("h2", "h3", "h4", "h5", "h6")):
            items.append(Item(p["url"], f"{w} words, no subheading", "warn"))
    return Outcome(len(rows), items, population=len(rows))


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]{4,}", (t or "").lower())}


@rule(id="ai-schema-drift", category=CAT,
      name="Markup headlines that share no word with the page's title or H1",
      checks="Indexable pages whose Article headline or Product name in the JSON-LD shares no word of four letters or "
             "more with the page's title and H1.",
      why="Markup that describes another page (a template copied across pages) misleads the tools that read it.",
      fix="Fill the markup's headline and name from the page's own title.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only: a word test, not a meaning test (a translated title or an abbreviation is "
                      "listed). Other markup properties are not compared with the visible text (the crawl keeps no "
                      "page text).")
def r_drift(ctx):
    need_jsonld(ctx)
    items, judged = [], 0
    for p in indexed(ctx):
        page = _words(title_of(p) + " " + " ".join((p.get("headings") or {}).get("h1") or []))
        if not page:
            continue
        for n in jsonld_nodes(p):
            t = types_of(n)
            v = first(n.get("headline")) if t & ARTICLE else first(n.get("name")) if "product" in t else None
            if not isinstance(v, str) or not _words(v):
                continue
            judged += 1
            if not (_words(v) & page):
                items.append(Item(p["url"], f"markup says '{v[:60]}', page title '{title_of(p)[:60]}'", "warn"))
            break
    return Outcome(judged, items, population=max(1, judged))


def _crawled(ctx, rx):
    return [p for p in ctx.pages if rx.search(urlsplit(p["url"]).path or "")]


def _is_html(p):
    return "html" in str(p.get("content_type") or "").lower() or bool(p.get("title"))


def _fetched_file_rule(ctx, rx, what):
    rows = _crawled(ctx, rx)
    if not rows:
        raise NotMeasured(f"the crawl did not fetch {what} (no link or sitemap entry led to it), and no extra request "
                          "is made")
    items = []
    for p in rows:
        st = p.get("status")
        if st == 200 and _is_html(p):
            items.append(Item(p["url"], "answers with an HTML page (the site's fallback), not the file", "warn"))
        elif st in (404, 410):
            items.append(Item(p["url"], f"answers {st}", "warn"))
    return Outcome(len(rows), items, population=len(rows))


@rule(id="ai-agents-md", category=CAT,
      name="AGENTS.md that is a page, not the file",
      checks="An /AGENTS.md address the crawl fetched that answers with an HTML page or 404.",
      why="Coding agents read AGENTS.md as instructions; an HTML fallback gives them a web page instead.",
      fix="Optional: publish AGENTS.md as plain text, or leave it out.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only (advice for software sites). Not measured unless the crawl fetched it.")
def r_agents(ctx):
    return _fetched_file_rule(ctx, re.compile(r"/agents\.md$", re.I), "AGENTS.md")


@rule(id="ai-well-known-agent", category=CAT,
      name="Agent manifests under .well-known that are a page, not the file",
      checks="/.well-known/ agent or MCP manifests (agent.json, agent-card.json, mcp.json, mcp) the crawl fetched that "
             "answer with an HTML page or 404.",
      why="Agents read these files to learn what a site offers them.",
      fix="Optional: serve the manifest as JSON, or leave it out.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. Not measured unless the crawl fetched one.")
def r_well_known(ctx):
    return _fetched_file_rule(ctx, re.compile(r"/\.well-known/(agent(-card)?\.json|mcp(\.json)?|ai-plugin\.json)$", re.I),
                              "a .well-known agent manifest")


@rule(id="ai-robots-license", category=CAT,
      name="robots.txt License addresses that do not lead to a licence",
      checks="Site level: License: lines in robots.txt whose address the crawl fetched and that answered 404/410 or "
             "with an HTML page.",
      why="The line points AI crawlers at the site's licence terms (RSL); a dead address states nothing.",
      fix="Point the License line at the licence document, or remove it.",
      needs="crawl", audience="operator", max_severity="low", scope="site",
      false_positives="Operator only. No License line passes; a License address the crawl did not fetch is not "
                      "measured (no extra request).")
def r_license(ctx):
    need_robots(ctx)
    lines = _robots_lines(ctx, "license") if ctx.robots.present else []
    if not lines:
        return Outcome(0, [], note="no License line")
    items, judged = [], 0
    for n, v in lines:
        r = ctx.row(v)
        if not r:
            continue
        judged += 1
        if r.get("status") in (404, 410) or (r.get("status") == 200 and _is_html(r) and not v.lower().endswith((".html", ".htm"))):
            items.append(Item(ctx.seed, f"line {n}: {v[:80]} answers {r.get('status')}", "warn"))
    if not judged:
        raise NotMeasured(f"{len(lines)} License line(s); the crawl did not fetch the address(es)")
    return Outcome(judged, items)


@rule(id="ai-markdown-home", category=CAT,
      name="Markdown version of the home page that is a page, not Markdown",
      checks="/index.md (the Markdown version of the home page) when the crawl fetched it: an HTML page or 404.",
      why="Some AI tools ask for a Markdown version of a page; an HTML fallback gives them the full page code.",
      fix="Optional: serve /index.md as text/markdown, or leave it out.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. The crawl never asks for Markdown (Accept: text/markdown): not measured unless "
                      "it fetched /index.md.")
def r_md_home(ctx):
    return _fetched_file_rule(ctx, re.compile(r"^/index\.md$", re.I), "/index.md")


@rule(id="ai-markdown-pages", category=CAT,
      name="Markdown versions of pages that are a page, not Markdown",
      checks=".md addresses other than /index.md, /AGENTS.md and README.md that the crawl fetched: an HTML page or "
             "404.",
      why="Same as the home page's Markdown version.",
      fix="Optional: serve each .md version as text/markdown, or remove the links to it.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. Not measured unless the crawl fetched a .md address.")
def r_md_pages(ctx):
    return _fetched_file_rule(ctx, re.compile(r"^(?!/index\.md$)(?!.*/agents\.md$)(?!.*/readme\.md$).*\.md$", re.I),
                              "a .md address")


@rule(id="ai-pay-per-crawl", category=CAT,
      name="Pages that answered 402 Payment Required",
      checks="Crawled addresses that answered 402 (a pay-per-crawl gate asking crawlers to pay).",
      why="Crawlers that do not pay never read these pages; the owner should know the gate is on.",
      fix="Confirm the pay-per-crawl setting with the host (Cloudflare) if search crawlers should read the pages.",
      needs="crawl", audience="operator", max_severity="low",
      false_positives="Operator only. Whether the answer carried payment terms is not recorded (the crawl keeps a "
                      "fixed set of headers).")
def r_402(ctx):
    rows = ctx.pages
    items = [Item(p["url"], "answered 402", "warn") for p in rows if p.get("status") == 402]
    return Outcome(len(rows), items, population=len(rows) or 1)


CLIENT_TITLES = {
    "ai-search-bots-blocked": ("robots.txt blocks AI search crawlers from your home page",
                               "robots.txt blocks AI search crawlers from your home page"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
