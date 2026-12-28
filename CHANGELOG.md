# Changelog

Versions are git tags. Install a tag, never `main`.

## 1.2.2 (2026-12-28)

**Fixed**
- Versions 1.2.0 and 1.2.1 are affected by the browser guard fault below (the guard is not in 1.1.1 or earlier);
  update from them.
- The browser guard could let a write reach a site when a tab or Chrome was closed. Chrome lets go of a request it is
  holding for the guard when the page's session ends (a closed tab, a removed frame, an ordinary browser close), and a
  beacon or a keepalive request outlives its page, so one sent just before the close went out. It was seen as a test
  that failed some of the time (a beacon from a frame of another site in `render-check.py`), and the same could happen
  in every browser stage. Now `render-check.py` and the Node stages (Lighthouse, the tracker check, the content,
  filter and click checks, the on-page render) also pause the requests the guard watches for the whole browser, by a
  session that stays until Chrome is gone, and a stage that ends by itself ends its Chrome by killing the process, not
  by asking it to close. `browser.close()` on a browser that `guardPage` guards does the same. New tests end a tab and
  a browser while a page and its frame send without a pause; they failed on the old code every time.
  - A killed Chrome removes nothing it made in the temp folder, so the stage does. Each Chrome that `render-check.py`
    or `session-title-check.py` starts gets a temp folder of its own, removed once that Chrome and its other
    processes are gone. A Node stage that a Python stage runs (the tracker, content and filter checks) gets one for
    itself and its Chrome. `browser.close()` on a guarded browser removes the folder of that Chrome's lock socket and
    the profile puppeteer made for it.
  - A Node stage no longer asks the guard about requests of a Chrome it has killed, and an answer that has no reader
    any more is dropped. Before, such a late question could end the stage with `BrokenPipeError` on a busy machine.
  - A stage that is stopped from outside never reaches the end of its own code, so it now ends its Chrome when it
    is told to stop: on SIGTERM, SIGHUP and Ctrl-C, and so at the time limit of `run-full-audit.sh`, which sends
    SIGTERM to the stage's process group. `render-check.py`, `session-title-check.py` and the Python stages that run
    a Node stage kill their Chrome first, remove its temp folder, and then stop as the signal asks; in a Node tool
    puppeteer already killed its Chrome on these signals. Nothing gets out. Before this release the Chrome of
    `render-check.py` closed by itself when its stage got such a signal alone, and sent what it was holding.
    One case where the stop does not end Chrome first: Lighthouse at the time limit of `run-full-audit.sh` for the
    page-speed stage. `perf-audit.sh` runs each Lighthouse tier under a `timeout` of its own, which is a process
    group of its own, so the SIGTERM to the stage's group does not reach it. Lighthouse runs on, still guarded,
    until it is done or its own limit per tier (`PERF_TIER_TIMEOUT`, 300 s by default) ends it, Chrome first.
  - A stage that is killed outright (SIGKILL) cannot do anything. On Linux its Chrome is now killed a moment later:
    by the system when a Python stage started it, and by a small watcher process (`browser_guard.py watch`) when a
    Node tool guards it; a Node stage that a Python stage runs is told to stop when that Python stage is gone, and
    kills its Chrome with the guard still on. Before this release the Chrome of a Node tool that was killed
    outright stayed up with no guard. Still open in this case: Chrome learns that its stage is gone a moment before
    it is killed, so a request it was holding, or one the page sends in that moment, can get out (not seen
    when tested, not ruled out), and the temp folder and profile of that Chrome stay. A limit on Linux: the system
    drops the parent-death signal when a set-user-ID program is executed, so a Chrome that a Python stage starts
    through a set-user-ID launcher (a snap-packaged Chromium, for example) is not killed with its stage and is
    left as on a system that is not Linux (not tested: no such launcher here). On a system that is not Linux
    nothing kills that Chrome: one that `render-check.py` started closes by itself and sends what it was holding;
    one that `session-title-check.py` or a Node tool started stays up with no guard, and everything its page sends
    from then on goes out, until someone ends it.
  - New tests stop a stage as the time limit does (a signal to its process group), by a signal to the stage alone,
    and kill a Node tool outright, each while the page sends. The tests of the spacing between stages timed the
    arrival of requests and failed now and then on a busy machine. They now check what the pacer decides: the slot
    each request got, and that none is let go before its slot. A limit that is not new and not changed: the pacer
    spaces the moments it lets requests go, not their arrival. Requests are let go at least the interval apart;
    at the site two can arrive slightly closer together than the interval (the first page of a stage after that
    stage's robots.txt, for one, on a machine that is not busy too), more so on a busy machine. The rate over
    time stays the same. README and TERMS now say "let go at least 1 s apart".
  - Not covered: a program of your own that uses `browser_guard.py` and sets its own handler for these signals has
    to end its Chrome itself. `session-title-check.py` (run by hand, not part of the full audit) does not pause
    requests for the whole browser and does not watch frames of other sites, so what such a frame sends goes out.

**Changed**
- Rule and finding text no longer says that AI crawlers do not run scripts. When measured, some AI crawlers ran no scripts
  or almost none (ClaudeBot, GPTBot), others did run them (OAI-SearchBot, Meta-ExternalAgent), and none is sure to. The
  text also says whose crawlers they are: GPTBot gathers OpenAI's training data, ChatGPT search reads through
  OAI-SearchBot. Reworded: `js-content-rendered`, `js-server-rendering`, `js-schema-only-rendered`,
  `js-script-only-links`, `js-title-changed`, `js-h1-changed`, `js-links-rendered`, `lk-onclick-navigation`, and the two
  report findings about pages that are empty until JavaScript runs and content that only scripts reveal. Wording only: no
  rule's id, severity or trigger changed.
- A test refuses a blanket claim about AI crawlers and scripts, in either direction, in any rule's text, in `RULES.md` and
  in the report's finding text.

## 1.2.1 (2026-12-23)

**Fewer false findings**
- A site's own review markup (Review nodes in its own structured data) is no longer a finding. Check 16 does not flag it,
  a `checks.log` from an older version builds no finding from it, and `report-rules.json` refuses the wording
  (`self-review-schema`). Two business nodes that contradict each other are still flagged.
- Two `<title>` elements or two meta descriptions on a page are allowed. The rules `hv-title-several` and
  `hv-description-several` are now operator notes, and `report-rules.json` refuses the wording (`two-titles`). A page with
  no title or no description is still a finding. The catalog has 230 client rules and 158 operator rules.

**Changed**
- The tracking check (check 18) no longer makes a run critical: it prints a warning, not a flag, and does not change the
  exit code. Its findings are medium and stay in the operator file, as before.
- The tracking check makes no legal claim, in its output or in its findings.
- A code comment repeated a wrong claim about a site's own star-rating markup. It is gone.

## 1.2.0

**New**
- A catalog of 388 rules in 19 categories (`rules/`, described one by one in `RULES.md`), beside the 28 existing checks. The
  report has a new "Technical checklist" with every client rule: pass, problem, worth a look, or not measured with the
  reason. Client rules that fail become findings. Operator rules go to the operator file only.
- Accessibility: axe-core runs in the phone-width render of the sampled pages. Problems ship as one grouped finding.
- Crawl-trap scan (`trap-scan.py`): site search, page numbers and filters that make addresses without end.
- The crawl records more: every robots.txt answer and sitemap file, response headers, every redirect hop, structured data
  that does not parse, link and image details.
- `findings.json` has `site` (local business or not, and the main address, each with its basis) and `rule_id` on findings
  from the catalog.

- When no page can be read (every address refuses us, with `--csr` too), or robots.txt fails on every try (asked three times,
  30 seconds apart) or keeps this audit out, the output says "the site
  was not audited" and why, with exit 4 as before. It is not a finding. If the file also blocks Google from the home page,
  that ships as a critical finding.

**Fewer false findings**
- Phone, address and local-business findings ship only for local businesses.
- The main address is the one the home page redirects to, not the one that was typed. "Wrong host" findings follow it.
- Login, sign-up, cart and account pages that are noindexed on purpose are not findings, and login subdomains are not "extra
  websites".
- Demo phone numbers (555-0100 to 555-0199) and Cloudflare's email-protection link are never findings.
- A server that fails (5xx) is reported as the site's problem, not as a block. A crawl that stopped at its page limit no
  longer reports orphan pages.
- Severity follows the share of pages affected, for the rules and for the sitemap check.
- Broken links are re-checked with the crawler's own request and judged by the first answer, so a missing page that
  redirects to the home page stays a broken link.

**Changed**
- `AUDIT_TIMEOUT` is 2700 seconds by default (was 1800), because there is more to measure. Exit codes and file names in
  `reports/<domain>/` are the same.
- The download of the full crawl data on a big report was a dead link. It is now `<slug>-site-audit-raw.json.gz` beside the
  report.
- Lighthouse results are saved per audit (`<slug>-<tier>.json`) and hold only the numbers the report and the rules read.
- `report-rules.json` also refuses findings about several H1s and about llms.txt in a sitemap.
- The kit says who it is in every mode. The queue's `PROXY` flag sent a Safari user agent, four helper scripts sent a Chrome
  one, and `http-forensics.sh` also asked as Googlebot. All now send the kit's own; `CRAWL_UA` stays your explicit override.
  The Googlebot comparison is gone: use URL Inspection in Search Console.
- Certificates are verified for every host except the audited site itself, whose broken certificate is reported by a rule.
- A link into more than 5 redirects is a finding, even when it is the only one.
- A site on a non-standard port no longer gets a false "pages point at another website" finding.
- The report and its data download never name the exact version of the server's software.
- The WordPress user-list check says "not measured" when the site refused our request. It used to say "ok".
- The link map shows every link except the site-wide header menu and footer, and says what it leaves out.
- `./doctor.sh` also checks axe-core.
- The optional search lookup (`SERPAPI_KEY`) in the hack scan no longer goes through `CRAWL_PROXY`.

## 1.1.1

`onpage.sh`: compare one page with its top competitors on 50 on-page factors.

## 1.0.1

Removed a finding about a site's own star-rating markup. The claim was wrong.

## 1.0.0

First public release.
