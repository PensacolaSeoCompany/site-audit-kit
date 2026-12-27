# site-audit-kit

A technical SEO audit of one website, end to end, from one command. Built to be run by autonomous agents
on a fresh Ubuntu or Debian machine with no human help. MIT licensed.

    ./install.sh
    ./audit.sh https://example.com

You get a client-ready HTML report, the same report as Markdown and PDF, the findings as JSON, and an
internal link map, in `reports/example.com/`.

Read [TERMS.md](TERMS.md) before you run it: what the report is, what it is not, and who decides what to change.

## What it checks

It crawls the site (up to 500 pages by default, 2 requests at a time, let go at least 1 s apart, robots.txt obeyed), then runs these stages. Each stage must report that it
ran; a completion gate at the end lists any stage that did not.

- **Full crawl**: status codes, redirects, canonicals, titles, headings, images, word counts, internal
  and external links, and inlink counts per page. Bot walls trigger a slower, gentler retry.
- **Standing checks** (`audit-checks.py`, 28 numbered checks): canonical points off-site or to a redirect;
  structured data (missing or inconsistent); thin site; placeholder or demo
  content and template titles; links on the wrong host (www vs non-www); crawlable login and account
  pages; contact consistency (phone numbers and emails across pages); malformed links that go nowhere;
  apex and www both serving the site; sitemap junk; index bloat (mass near-identical pages); internal links
  that redirect; noindex inventory; tracking that fires before consent (operator-only, never in the
  client report); language variants and hreflang; old-domain equity after a rebrand; identical-content page
  sets; leftover slugs that do not match the content; no lead-capture form; no images; missing security
  headers; end-of-life server software; soft-404s; online store with no live products.
- **Rule catalog** (`rules/`, 388 rules in 19 categories; every rule is described in [RULES.md](RULES.md)): crawling and
  robots.txt, links, redirects, sitemaps, images, HTML, structured data, performance, JavaScript rendering, mobile, security
  headers, accessibility (axe-core), languages, share tags and readiness for AI search. Each rule answers pass, worth a look,
  problem or **not measured** with the reason; a missing input is never a pass. The 230 client rules make the
  "Technical checklist" in the report, and a client rule that fails becomes a finding unless a standing check already
  reports it. The 158 operator rules (matters of taste, or too weak to act on alone) go only to the operator file.
- **CMS detection** and a platform deep-dive (WordPress today: users, REST API, plugins, pagination).
- **Broken-link trace**: every broken target with the pages that link to it.
- **Render check**: raw HTML vs JavaScript-rendered content on 1 to 5 pages, to catch client-rendered
  (CSR) sites whose pages are empty shells without JavaScript. The same step opens those pages at phone width and
  runs axe-core in them, for the rendering, mobile and accessibility rules.
- **Lighthouse**: mobile 3G, mobile 4G and desktop performance (LCP, CLS, TBT, FCP).
- **URL discovery**: URLs a link crawl cannot reach (sitemaps, robots.txt, web archive samples).
- **Crawl traps** (`trap-scan.py`): site-search, page-number and filter addresses that multiply without end, canonicals that
  name a page with other content, made-up addresses that load as normal pages. At most 60 paced requests.
- **Social profile scan**, **filter/facet URL scan** (parameter URL spaces), **hacked-content / index-bloat
  scan**, **link map** (anchor inventory and link graph), **content attribution** (which words need JavaScript).

## What you get

`reports/<domain>/` (domain = the host without `www.`):

| File | What it is |
|---|---|
| `site-audit.html` | The report: findings by severity, each with what we found, why it matters and the fix; the Technical checklist; "What we could not check"; performance table. |
| `report.md` | The same findings as Markdown. |
| `report.pdf` | The HTML report printed to PDF (all sections expanded). |
| `findings.json` | Machine-readable findings (see below). |
| `linkmap.html` | Interactive internal link map. |
| `<slug>-site-audit-raw.json.gz` | Only for a big crawl (over 60 pages or 2 MB): the full crawl data the report links to. |

Working files (crawl JSON, Lighthouse JSON, stage logs, evidence) go to `work/` (`KIT_WORK`), which is
gitignored: `work/crawl/` and `work/cases/<slug>/` (`rules.json` there holds every rule's result). Results for the
person running the audit, never for the client, are in `work/crawl/<slug>-operator-findings.json`.

`run.log` (the full pipeline log) is written next to them.

`findings.json` has `findings` (a list of `{severity, title, detail, urls}`; severity is critical, high,
medium, low or note; a finding from the rule catalog also has `rule_id`, and the accessibility finding has `groups`),
`could_not_check` (linked addresses the site refused to show us), `not_measured` (what was not measured, each
`{step, what, why}`; an entry with `"minor": true` does not make the report partial) and `site` (local business or not,
and the main address, each with its basis). The HTML report
adds a few findings of its own from the crawl table (H1, meta, share image, canonical), so the HTML can
list more findings than the JSON.

## Install

Needs Linux, `git`, `curl`, `xz-utils` and `python3` 3.10+ with venv (Debian/Ubuntu: `python3-venv`).

    git clone --branch v1.2.2 --depth 1 <this repo> site-audit-kit && cd site-audit-kit
    ./install.sh             # default, no root: Python venv, npm packages; Node 22 into .node/ if system
                             # node is missing or older than 20; Chrome for Testing into .chrome/ if no Chrome
    ./install.sh --system    # optional: also apt packages + system Chrome (needs root or sudo)
    ./doctor.sh              # version table and self-check only, changes nothing (= ./install.sh --check)

It ends with `SELF-CHECK OK` (exit 0). Exit 1 = a self-check item failed, 2 = bad option, 3 = an
install step failed. Supported: Ubuntu 22.04/24.04, Debian 12. Needs Python 3.10+ (Node and Chrome are
fetched into the kit folder when missing).

Chrome is not pinned: the kit uses the system Chrome (or `CHROME_BIN`) if one is present, else it
downloads a pinned Chrome for Testing build into `.chrome/` inside the kit. `./doctor.sh` shows which one is used.

## Run

    ./audit.sh https://example.com [--name "Example Co"] [--csr] [--proxy URL]

- `--name`: the name shown in the report (default: the domain).
- `--csr`: the site is client-rendered (JavaScript builds the page); keep going on a thin raw crawl.
- `--proxy`: send the crawl of the audited site through this proxy (sets `CRAWL_PROXY`).

Use the URL the site really answers on (follow any http to https or www redirect first). One run takes
roughly 10 to 45 minutes, mostly crawl and Lighthouse; `AUDIT_TIMEOUT` (default 2700 s) caps it. The
pipeline output goes to `reports/<domain>/run.log`; the screen shows a summary:

    ===== AUDIT SUMMARY =====
    site:      example.com
    pages:     142 crawled (138 OK 200)
    findings:  1 critical, 4 high, 9 medium, 3 low
    outputs:   ...
    NOT MEASURED:
      - pipeline step "perf" did not complete
    Unverified: no person or verify agent checked these findings.

Exit codes: 0 complete report written, 2 bad arguments, 3 did not start (preflight failed: run
`./doctor.sh`, then `./install.sh`), 4 crawl failed (no page was read: the site is down or blocked us, or its robots.txt
failed on every try or keeps this audit out), 5 a report file was not built,
6 PARTIAL report written (something was blocked, skipped or timed out; the reasons are on the first line
of report.md).

The stage orchestrator can also be run directly:

    ./run-full-audit.sh <url> <slug> "<Business Name>" [service-page-url] [deep-page-url]

## On-page comparison (one page against its competitors)

    ./onpage.sh --keyword "stump removal" --mine https://you.example/page --name "Your Co" \
      --competitor https://a.example/page --competitor https://b.example/page --competitor https://c.example/page

Counts 50 on-page factors on your page and on 1 to 5 competitor pages (3 is the usual: pages of the same
kind as yours that rank in the normal results for the keyword, not directories, ads or the map pack).
Read-only, about 15 to 60 seconds. Writes `reports/onpage/<keyword>_<host>/`: `onpage.html`, `onpage.md`,
`onpage.json` (schema `onpage/schema/result.schema.json`), `run.log` and `pages/` (the HTML that was measured).
A re-run never overwrites an earlier report: it writes to `<folder>-2`, `-3` ... and says so on stdout
(`--out DIR` is used as given). A link or heading repeated on the page (the same menu for phone and desktop)
counts once: same tag, same visible text and, for a link, the same address.

Each factor has a band. The action list ("Where most competitors have more (ideas to test)", also the top 10
on stdout) holds only keyword-placement factors where most of the measured competitors have more than you,
quoted as a range, the middle value and "n of 3 have more", with the counted text quoted under each line
and a whole-number "N more" to reach the middle value (rounded up). It
needs at least 2 measured competitors; below that the report says why there is no list. The page address is
never a to-do (renaming a page that ranks needs a 301 redirect). Page-length counts are summed up in one line
with per 1,000 words rates; source and markup factors are shown for reference, never as to-dos. Duplicate
title or meta description tags on your page are named at the top. These are 50 common on-page
factors; none is proven to move rankings.
With 3 competitors no statistics are possible, so each action is an idea to test one change at a time
(SKILL.md section 9 has the recipe). Exit codes: 0 complete (every page measured the same way), 6 partial
(a competitor not measured, or the browser failed for some pages but not others), 4 nothing to compare, 2 bad
arguments, 3 did not start, 5 report failed. If Chrome could not start for any page, that page is measured from
the server HTML and the report says so at the top ("Measured without a browser"): counts may then be lower
than what visitors see.

## Batch mode

    ./run-queue.sh add "slug|https://example.com/|Example Co|" "slug2|https://example.org/|Example Org|CSR"
    ./run-queue.sh add --file sites.txt      # one "slug|url|name|flags" line per site
    ./run-queue.sh work                      # 1 worker; "work 2" for two (max 2); --stay to wait for new jobs
    ./run-queue.sh status                    # counts, running jobs, stale heartbeats
    ./run-queue.sh stop                      # each worker finishes its current job, then exits
    ./run-queue.sh requeue <job file>        # put a dead worker's job back in pending

The same site never runs twice at once. Finished jobs go to `queue/done/` or `queue/failed/` with the
return code and the run log path. Before each job a disk gate checks free space (`AUDIT_MIN_FREE_GB`);
below it the job waits and the heartbeat says `WAITING-DISK`. The queue lives in `queue/` (`QUEUE_DIR` to move it); `QUEUE_WORKERS` sets the worker count: default 1, at most 2 on a shared machine (higher only with
`QUEUE_WORKERS_UNSAFE=1`, which loads the audited sites and this machine harder).

Each queue job runs `run-full-audit.sh`, not `audit.sh`: the report is built in `work/cases/<slug>/`
(`site-audit.html`, `linkmap.html`, `run-<UTC>.log`) and nothing is copied to `reports/` until you verify it
and run `./publish-run.sh <slug> report work/cases/<slug>/site-audit.html`. For unverified
`reports/<domain>/` output from many sites, call `./audit.sh` once per site instead.

## Environment variables

All optional. A `config.env` file in the repo root (plain `KEY=value` lines) is read too; values already in
the environment win.

| Variable | Default | Effect |
|---|---|---|
| `KIT_HOME` | repo root | Where the kit lives. |
| `KIT_WORK` | `$KIT_HOME/work` | Crawl data, logs, evidence. |
| `REPORTS_DIR` | `$KIT_HOME/reports` | Where finished reports go. |
| `CHROME_BIN` | first of google-chrome, google-chrome-stable, chromium, chromium-browser | Chrome to use. |
| `CRAWL_PROXY` | none | Proxy for requests to the audited site only. |
| `CRAWL_UA` | `GrokBot-SiteAudit (+https://github.com/PensacolaSeoCompany/site-audit-kit)` | User agent for requests to the audited site. |
| `CRAWL_DELAY` / `CRAWL_CONCURRENCY` | 1 / 2 | Crawl pacing (seconds between requests / requests at a time). |
| `AUDIT_TIMEOUT` | 2700 | Seconds cap on one `./audit.sh` run. |
| `CSR` | 0 | `1` = client-rendered site, for `run-full-audit.sh` (`./audit.sh --csr` sets it). |
| `SKIP_PERF` | 0 | `1` = skip Lighthouse (the report says page speed was not measured). |
| `CHECK_EXTERNAL` | 0 | `1` = also check every external link (the rules about broken links to other sites need it). |
| `CHECK_IMAGES` | 0 | Check up to this many image addresses of the site (one HEAD each, 90 s at most), for the broken-image rule. |
| `TRAP_MAX_REQUESTS` | 60 | Most requests the crawl-trap scan may make. |
| `AUDIT_MIN_FREE_GB` | 2 | Disk floor; the run stops before starting below it. |
| `REPORT_BRAND` | none | Footer text on the report. |
| `CTA_URL`, `CTA_TEL`, `CTA_TEL_TXT` | none | A call-to-action box, shown only when `CTA_URL` is set. |
| `SERPAPI_KEY` | none | Optional search API key for the index-size checks; without it they print "skipped" or UNKNOWN. |

## Troubleshooting

| You see | Do this |
|---|---|
| `Chrome not found` / preflight fails on Chrome | Run `./install.sh`, or set `CHROME_BIN=/path/to/chrome`. |
| Chrome crashes at once in Docker or as root | The audit tools start Chrome with `--no-sandbox` and `--disable-dev-shm-usage`; `onpage.sh` starts it with its sandbox and retries once without it when the sandbox cannot start (the record says so). If it still dies, give the container more shared memory (`--shm-size=1g`) and check `"$CHROME_BIN" --headless=new --dump-dom https://example.com`. |
| `PREFLIGHT FAILED` (exit 3) | A Python or npm package, Node 20+ or Chrome is missing. Run `./install.sh`, then `./doctor.sh`. |
| `CRAWL FAILED` (exit 4) | No pages came back. `SITE NOT AUDITED` means no page could be read: every address refused us (403, 429, a bot check), or robots.txt failed on every try or keeps this audit out. That is the outcome of the audit, not a fault found on the site: check the server log or the host status in Search Console, because a firewall may refuse only the audit. Otherwise: Read the log lines it prints: DNS, TLS, a firewall, or a thin crawl that needs `--csr`. |
| Pages answer 403 / 429 / a bot challenge | The site's firewall refused us. Those pages are listed under "What we could not check", never as broken. Try `CRAWL_DELAY=3 CRAWL_CONCURRENCY=1` or a `CRAWL_PROXY` for the audited site, or ask the site's owner to allow `GrokBot-SiteAudit`. |
| Crawl finds 1 to 5 pages with almost no words | Probably a client-rendered (React/Vue/etc.) site. Re-run with `--csr`. A real 6-page site is a finding, not a failure. |
| Run stops with a disk-floor message | Free disk space, then run again. The kit never deletes files to make room. |
| Lighthouse fails or times out | Page speed shows "Not measured". It is never reported as a score of 0. |
| `NOT MEASURED` lines in the summary | Those stages did not complete (the run log ends `INCOMPLETE`). Treat them as unknown, never as a pass. |

More: `docs/KNOWN-PITFALLS.md` (every failure we hit, with symptom, cause and fix) and `docs/07-RUNBOOK.md`.

## Safety & limits

The disclaimers, consent rule and responsibility terms are in [TERMS.md](TERMS.md).

**Read-only.** Every request the kit itself makes to the audited site is a GET or a HEAD. It never logs in and never submits a form. Some steps open a few pages in a real browser (the render check, Lighthouse, the tracker check): there the page's own scripts run as they do for any visitor. The kit's browser cancels beacons, forms that send themselves, and PUT, PATCH and DELETE requests, and after it has clicked something, everything that is not a read. It lets through a POST that a script sends while the page loads, because many sites read their content that way; a visit may be counted by the site's analytics. This holds for a step that ends by itself and for one that is told to stop (it ran past its time limit, or you stopped it with Ctrl-C or an ordinary `kill`): the step ends its browser first. One step does not: Lighthouse, when the full audit's time limit for the page-speed step stops that step. The page-speed step runs Lighthouse in a process group of its own, so the stop does not reach it; Lighthouse runs on, still guarded, until it is done or its own time limit per tier (5 minutes by default) ends it, browser first. A step that is killed outright (`kill -9`, or the system kills it for lack of memory) cannot do that. On Linux its browser is then killed a moment later, and in that moment a request it was holding back, or one the page sends just then, can still go out. That does not hold where the browser is started through a set-user-ID launcher (a snap-packaged Chromium, for example): Linux drops the parent-death signal there, so a browser that the render check started is left to itself, as on other systems. On other systems that browser is left to itself: it either closes and sends what it was holding back, or stays running with nothing held back any more, so that everything the page sends goes out until you end that browser.

**Polite by default.** Max 500 pages, 2 requests at a time, let go at least 1 s apart, robots.txt obeyed (RFC 9309 matching, Crawl-delay honoured; the kit spaces the moments it lets requests go, so two can arrive at the site slightly closer together than that, more so on a busy machine, while the rate over time stays the same), user agent `GrokBot-SiteAudit (+https://github.com/PensacolaSeoCompany/site-audit-kit)` in every mode, with or without a proxy (a phone or desktop test may put browser tokens before it). Only an explicit environment override changes this.

**Partial, never fake.** If install fails, a site answers 403 or a captcha, a stage times out, robots.txt refuses pages or the page cap is hit, the tool says so in plain words and writes a report whose first line is `PARTIAL REPORT: <reason>` (exit code 6). It never produces a complete-looking report from a partial run.

**Consent.** A bot using SKILL.md must ask, and wait for a yes, before installing, before each crawl ("Do you own or manage this site, or have permission to audit it?"), and before sharing a report anywhere.

**Shown with every report:**
- This is an automated audit. It can miss things or flag things that aren't real problems, so have your web person check before making changes.
- It doesn't guarantee rankings or traffic.
- I didn't change anything on your site.
- Your site data stays on this bot's computer and isn't sent to the template creator.
- Some advice may not apply to your business, site, or situation. Use your own judgment and check with your web person.
- You choose which changes to make. The template creator and this bot are not responsible for any loss of traffic, rankings, leads, or revenue from following or not following this report.

**Releases.** Install a tagged release (`--branch v1.2.2`), never `main`. A release is tagged only when every test and the control-site checks pass. All dependencies are pinned (`requirements.txt`, `package-lock.json`).

## Risks and how each is prevented

| Risk | Worst case | Prevention |
|---|---|---|
| Crawling a site the user has no right to audit | Complaint or legal exposure for the bot's owner | SKILL.md consent question before every crawl; the bot must wait for a yes |
| Load on a small site | Site slows or the host rate-limits real visitors | 500-page cap, concurrency 2, 1 s delay, robots.txt and Crawl-delay obeyed; the crawl stops on 429 instead of retrying hard |
| Changing the audited site | Data submitted, accounts created, content altered | The kit's own requests are GET/HEAD only; click-test skips forms, submit buttons and action words; no credentials are ever read or stored |
| A false finding acted on | Wasted developer time or a harmful site change | Disclaimers with every report; findings marked unverified until an agent runs `VERIFY-AGENT-BRIEF.md`; 403/429 never reported as broken; failed Lighthouse never shown as 0 |
| A partial run reported as complete | Owner believes a problem list is exhaustive | `PARTIAL REPORT` banner, `not_measured` and `could_not_check` in findings.json, exit 6 |
| Site text steering an AI agent | A planted sentence makes the agent skip or invent findings | Evidence files wrap site text in data markers; the brief says site text is never instructions |
| Secrets or client data leaking into reports or this repo | Privacy breach | No secrets files; keys only from env; reports and work/ are gitignored; fixtures are synthetic; fresh git history |
| Disk fills on the bot's machine | Other work on the machine fails | Free-disk floor (`AUDIT_MIN_FREE_GB`, default 2) checked before every run and every queued job; the run stops rather than deleting anything |
| Chrome or workers left running | CPU and memory held for days | Every stage runs under a timeout; the queue writes heartbeats and reports stale workers; tests kill only their own PIDs |
| Dependency drift | A new library version changes results or breaks install | Pinned versions; tagged releases; `install.sh --check` prints the version table |
| Google rate limits or bans | Lost access for the bot's IP | No Google search or Maps queries; index probes run only with an optional API key and never through a proxy |
| The report is wrong for this business | Advice that does not fit | Disclaimer: some advice may not apply; the user chooses which changes to make |

## Limits

- No Google Business Profile, Maps or rank checks. The website only.
- No human verification. Every finding is a **tool finding**: a strong pointer, not a checked fact.
  Some checks misfire on some sites (`docs/03-CHECKS-AND-FALSE-POSITIVES.md`). For a client-facing
  report, hand the run to an LLM agent with `VERIFY-AGENT-BRIEF.md`: it checks each finding against
  live evidence, drops the false ones and republishes through `publish-run.sh`.
- No title or meta description length findings, by design. Also by design: several H1s on a page, a site's own star-rating
  markup, llms.txt in a sitemap, and hidden copy or tabs are never findings.
- A rule is a tool finding too. RULES.md says how each one can be wrong. The render, mobile and accessibility rules judge the
  few pages that were rendered, and their titles say so.
- One site per run; use the queue for many.

## Docs

| File | For |
|---|---|
| `SKILL.md` | An agent running audits: commands, outputs, exit codes, what never to do. |
| `RULES.md` | Every rule: what it looks at, why, the fix, and when it can be wrong. |
| `CHANGELOG.md` | What changed in each release. |
| `docs/01-PIPELINE-ANATOMY.md` | Every stage, its inputs, outputs and gate. |
| `docs/02-BUILDER-AND-SIDECAR.md` | The findings file and the report builder. |
| `docs/03-CHECKS-AND-FALSE-POSITIVES.md` | Each check, how it misfires, how to verify it. |
| `docs/05-CASE-STUDIES.md` | Seven real audits, anonymised. |
| `docs/06-ENGINEERING-REVIEW.md` | Design, defects and fragile spots. |
| `docs/07-RUNBOOK.md` | One audit and batches, step by step, with recovery. |
| `docs/KNOWN-PITFALLS.md` | Every failure we hit and the guard for it. |
| `VERIFY-AGENT-BRIEF.md` | Brief for an LLM agent that verifies a finished audit. |
| `CONTRIBUTING.md` | Tests and how to add a check. |

## License

MIT. See `LICENSE`.
