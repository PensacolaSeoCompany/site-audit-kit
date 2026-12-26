# RULES.md: the rule catalog

Generated from `rules/` by `python3 -I rules/doc.py RULES.md`. Do not edit by hand: change the catalog entry (the
`@rule(...)` above each function) and regenerate.

388 rules in 19 categories: 230 can reach a report's reader (audience `client`), 158 are notes for the person
or bot that runs the audit (audience `operator`). They run beside the numbered checks of `audit-checks.py`. Each entry says
what the rule looks at, why it matters, how to fix it, and when it can be wrong. Read that last line before you repeat a
result to anyone.

## What a rule reads

No rule makes a request. `rules/run.py` reads what the audit already saved:

- the crawl record (`full-extract.py`), with the robots.txt and the sitemap files it read: step 2a;
- the browser render of up to ten pages (`render-check.py`, `render.json`) for the JavaScript Rendering, Mobile and
  Accessibility rules and the three file-redirect rules;
- the Lighthouse summaries (`perf-audit.sh`) for the Performance rules, and for Accessibility on the home page when the
  render has no axe-core result. Step 5c runs the rules again once both exist.

    python3 -I rules/run.py <crawl>-full.json --out <case>/rules.json

The audit obeys the site's robots.txt. An address it forbids is never fetched, so no rule judges its content: it is listed
by `cr-robots-blocked-page` when Googlebot is kept out too. When robots.txt keeps this audit out of pages that Google may
read, the rules that need the whole link picture are not measured. When robots.txt fails on every try, or forbids the home
page, nothing is crawled and only the rules that read robots.txt alone are judged. A failing robots.txt is then a warning,
not a finding: with no page read, the audit cannot tell a site problem from a firewall that refuses only the audit.

## What the status means

- **pass**, **warn**, **fail**, or **not measured** with the reason. A rule whose input is missing is not measured, never a
  pass: a crawl made by an older version that did not record the field, no render, no Lighthouse result, a robots.txt
  that answered 401, 403, 429 or 5xx, or a crawl that stopped at its page limit (for the rules about links). Answers such
  as 401, 403 and 429 mean the site refused the audit; they are unknown, not broken.
- A pass with `checked: 0` means there was nothing of that kind to check.
- Rules on the render judge a sample. Their share is of the rendered pages and their titles say so ("on N of M sampled
  pages").

## Severity

Severity follows the share of pages (or files, or addresses) affected, capped by the rule's max severity: 50% or more is
high, 10% or more medium, less is low. A warning is one step lower. These conditions are critical whatever the share:

- the home page, or 90% or more of the site's HTML pages, carry noindex;
- pages name a page on another website as their canonical;
- robots.txt blocks Google from the home page;
- injected or hacked content (hack-scan.py);
- robots.txt answered 5xx or 429 on every try, so Google stops crawling the whole site.

## How a rule becomes a finding

- `checks-to-findings.py` adds one grouped finding per client rule that **fails**. Warnings stay in the checklist.
- A rule that names an existing check under *Overlaps* adds no finding: that check already ships the fact.
- Operator rules go to the operator file only, never to the report, `report.md` or `findings.json`.
- The Accessibility rules that fail ship as one finding with a group per rule.
- The report's "Technical checklist" shows every client rule with its status.

Verify a finding before you pass it on: open two of the listed addresses and confirm the fact. The note after each address
says what the rule saw (the Disallow line, the canonical, the noindex). An Accessibility note names the axe rule id and up
to two element selectors: open the page at phone width and find the element with the browser's developer tools.

## What the catalog never reports

The length of a title or a meta description; several H1 elements on one page; a site's own star rating; llms.txt in a
sitemap; og:type. Hidden text, tabs, social profile links, authorship and "trust signal" advice are operator notes only.

## Crawlability (39 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `cr-schema-on-noindex-page` | Rich-result markup on a page hidden from Google | client | low | yes |
| `cr-paged-canonical-elsewhere` | Page 2, 3 ... of a list names another page as its main version | client | medium | yes |
| `cr-sitemap-offsite-urls` | Sitemap lists addresses on another website | client | medium | no |
| `cr-noindex-in-sitemap` | Sitemap lists pages that tell Google not to index them | client | high | yes |
| `cr-robots-blocked-page` | Pages blocked from Google by robots.txt | client | high | no |
| `cr-canonical-target-redirects` | Canonical tag points at an address that redirects or fails | client | high | no |
| `cr-sitemap-file-too-many-urls` | A sitemap file is near or over the 50,000-address limit | client | medium | no |
| `cr-sitemap-file-too-big` | A sitemap file is near or over the 50 MB limit | client | medium | no |
| `cr-sitemap-duplicate-entries` | Sitemap lists the same address more than once | operator | low | no |
| `cr-sitemap-only-pages` | Pages reachable only through the sitemap | client | medium | yes |
| `cr-indexable-page-missing-from-sitemap` | Indexable pages missing from the sitemap | client | low | no |
| `cr-robots-blocks-css-js` | robots.txt blocks the site's own style or script files | client | high | no |
| `cr-robots-blocks-images` | robots.txt blocks the site's images | client | medium | no |
| `cr-robots-crawl-delay-high` | robots.txt asks crawlers to wait more than 10 seconds between requests | client | low | no |
| `cr-robots-no-sitemap-line` | robots.txt does not name the sitemap | client | low | no |
| `cr-sitemap-lastmod-quality` | Sitemap dates are missing or not believable | client | low | no |
| `cr-rel-next-prev-unparseable` | rel=next / rel=prev tag holds an address that cannot be read | operator | low | no |
| `cr-rel-next-prev-self` | rel=next / rel=prev points at the page itself | operator | low | no |
| `cr-rel-next-equals-prev` | rel=next and rel=prev point at the same page | operator | low | no |
| `cr-paged-page-noindex` | Page 2, 3 ... of a list is hidden from Google | client | low | yes |
| `cr-paged-url-no-rel-tags` | Numbered list page without rel=next / rel=prev tags | operator | low | no |
| `cr-paged-url-no-anchor-links` | Numbered list page that no link points to | client | medium | yes |
| `cr-sitemap-url-not-200` | Sitemap lists addresses that redirect or fail | client | high | yes |
| `cr-sitemap-url-canonicalised-away` | Sitemap lists pages that name a different page as the main version | client | high | no |
| `cr-sitemap-url-robots-blocked` | Sitemap lists pages that robots.txt blocks | client | high | no |
| `cr-url-in-several-sitemaps` | Address listed in more than one sitemap file | operator | low | no |
| `cr-canonical-target-noindex` | Canonical tag points at a page that is hidden from Google | client | high | no |
| `cr-canonical-target-robots-blocked` | Canonical tag points at a page robots.txt blocks | client | high | no |
| `cr-canonical-chain` | Canonical points at a page that names yet another page | client | medium | no |
| `cr-canonical-loop` | Canonical tags that point in a circle | client | high | no |
| `cr-hreflang-target-noindex` | Language links point at pages hidden from Google | client | high | no |
| `cr-hreflang-target-robots-blocked` | Language links point at pages robots.txt blocks | client | high | no |
| `cr-robots-blocked-page-has-hreflang-in` | A page robots.txt blocks is named by other pages' language links | client | high | yes |
| `cr-hreflang-incoming-codes-disagree` | Pages disagree about which language a page is | client | medium | no |
| `cr-hreflang-no-return-link` | Language links that are not returned | client | medium | no |
| `cr-reachable-only-through-noindex` | Pages linked only from pages hidden from Google | client | medium | no |
| `cr-canonical-form-mixed` | Canonical tags disagree on the address form | client | medium | no |
| `cr-sitemap-lastmod-vs-schema-date` | Sitemap date and the page's own modified date disagree | operator | low | no |
| `cr-linked-pdf-over-10mb` | Linked PDF files over 10 MB | client | low | no |

### cr-schema-on-noindex-page: Rich-result markup on a page hidden from Google

- **Checks:** Pages that carry noindex but also carry structured data of a kind Google shows as a rich result (product, event, FAQ, article, job, review, video ...).
- **Why it matters:** A hidden page can never show its stars, prices or event dates in search. Usually one of the two is a mistake: either the page should be visible, or the markup is wasted.
- **Fix:** Decide per page: remove the noindex if the page should be found, or leave it hidden and ignore the markup.
- **Can be wrong when:** Pages hidden on purpose (logins, carts, search) are skipped. Organization, LocalBusiness and BreadcrumbList are not counted, because templates put them on every page.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 17 (noindex inventory) already lists every noindexed page as a finding. This rule adds no finding of its own.

### cr-paged-canonical-elsewhere: Page 2, 3 ... of a list names another page as its main version

- **Checks:** Numbered list pages (/page/2/, ?page=3) whose canonical tag points at a different address, usually page 1.
- **Why it matters:** Google is told pages 2 and beyond are copies of page 1, so it may drop them and stop following the posts or products listed on them.
- **Fix:** Make every numbered page name itself as its canonical.
- **Can be wrong when:** A 'view all' page that really holds every item is a fair canonical target; the rule cannot see that. Form-only differences (slash, www) are ignored here.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** trap-scan.py C3 (canonical content match) ships list pages whose canonical names a page with different posts. This rule adds no finding of its own.

### cr-sitemap-offsite-urls: Sitemap lists addresses on another website

- **Checks:** Page addresses in your sitemap (read through any sitemap index) whose domain is not this site. www and non-www count as the same site. Any such address fails; severity follows the share.
- **Why it matters:** Google ignores sitemap entries for another domain, so those pages are not submitted at all, and it often means the sitemap was copied from an old or staging site.
- **Fix:** Regenerate the sitemap from this site so every address is on this domain.
- **Can be wrong when:** A subdomain (blog.example.com) counts as another host here, as it does for Google unless both are verified in Search Console. www-vs-bare is check 13's job. Partial overlap: when check 13 flags that the sitemap lists another host, the items are left to it (covered_by 13:host); a sitemap that MIXES this site with another domain is not flagged by check 13, so this rule ships it, severity by share.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** medium
- **Finding title:** "Your sitemap lists {n} addresses on another website"

### cr-noindex-in-sitemap: Sitemap lists pages that tell Google not to index them

- **Checks:** Sitemap addresses we crawled that answer with noindex (robots meta tag or X-Robots-Tag header).
- **Why it matters:** The sitemap asks Google to index the page and the page refuses. Google trusts the noindex, wastes crawl time on it and reports the conflict in Search Console.
- **Fix:** Remove these pages from the sitemap, or remove the noindex if they should be found.
- **Can be wrong when:** Only sitemap addresses the crawl fetched are judged; a page that serves noindex only to some visitors is judged as our crawler saw it. A sitewide noindex is always serious (critical).
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** high
- **Overlaps:** check 17 (noindex inventory) ships the same noindexed pages. This rule adds no finding of its own.
- **Finding title:** "Your sitemap lists {n} pages that tell Google not to index them"

### cr-robots-blocked-page: Pages blocked from Google by robots.txt

- **Checks:** Pages of this site that Googlebot's group in robots.txt disallows (the * group when none names Googlebot): crawled pages, and addresses the crawl found but did not fetch because robots.txt forbids them to this audit too. The home page blocked is always serious.
- **Why it matters:** Google cannot read a blocked page, so it cannot see its content or a noindex on it. A blocked page that other pages link to can still be listed in Google as a bare address with no description.
- **Fix:** To keep a page out of Google, let Google fetch it and serve noindex. To have it found, remove the Disallow line that covers it.
- **Can be wrong when:** Login, cart, checkout and search pages are skipped (blocking them is normal). An address the audit did not fetch may no longer exist (the note says 'not fetched'). robots.txt is applied to the seed's host and its www twin only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "robots.txt blocks Google from {n} of your pages, the home page included"

### cr-canonical-target-redirects: Canonical tag points at an address that redirects or fails

- **Checks:** Pages whose canonical names another address on this site that the crawl found redirecting (1-2 hops warn, 3 or more fail) or answering 4xx/5xx.
- **Why it matters:** The canonical should be the final, working address. Google files these as 'Page with redirect' or ignores the hint.
- **Fix:** Point each canonical straight at the final address that loads with a 200.
- **Can be wrong when:** Targets the crawl never fetched are skipped, not passed. Partial overlap: a canonical that REDIRECTS is check 2b's (covered_by 2b; it ships when 2b measured live); a canonical that answers 4xx/5xx is only this rule's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high

### cr-sitemap-file-too-many-urls: A sitemap file is near or over the 50,000-address limit

- **Checks:** Each sitemap file on its own (files behind an index, not the index): over 40,000 entries warns, over 50,000 fails.
- **Why it matters:** Google reads at most 50,000 addresses per sitemap file; the rest are not submitted.
- **Fix:** Split the file into several sitemaps listed in one sitemap index.
- **Can be wrong when:** Counts entries as listed, duplicates included.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "{n} sitemap files list more addresses than Google reads"

### cr-sitemap-file-too-big: A sitemap file is near or over the 50 MB limit

- **Checks:** Each sitemap file's size uncompressed: over 40 MB warns, over 50 MB fails.
- **Why it matters:** Google stops reading a sitemap file at 50 MB uncompressed; what follows is not submitted.
- **Fix:** Split the file into several sitemaps listed in one sitemap index.
- **Can be wrong when:** The crawl reads at most 60 MB of a file, so a larger file shows as 60 MB.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "{n} sitemap files are bigger than Google reads"

### cr-sitemap-duplicate-entries: Sitemap lists the same address more than once

- **Checks:** Page addresses that appear more than once across all sitemap files read.
- **Why it matters:** Harmless to Google (it de-duplicates) but a sign the sitemap generator is misconfigured.
- **Fix:** List each address once.
- **Can be wrong when:** Addresses that differ only in a trailing slash are different entries and are not counted as duplicates.
- **Needs:** crawl · **audience:** operator · **scope:** sitemap · **max severity:** low

### cr-sitemap-only-pages: Pages reachable only through the sitemap

- **Checks:** Sitemap addresses that answered 200 but no crawled page links to.
- **Why it matters:** Pages nothing links to get little weight and are often dropped from Google over time.
- **Fix:** Link to each page from a related page, or remove it from the sitemap if it is not wanted.
- **Can be wrong when:** Not measured on a capped crawl: an unvisited page's links are unknown.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** medium
- **Overlaps:** hack-scan.py orphan list ships 'pages only reachable through the sitemap' with a live sample. This rule adds no finding of its own.

### cr-indexable-page-missing-from-sitemap: Indexable pages missing from the sitemap

- **Checks:** Pages that answer 200, are indexable and name themselves as canonical, but are not in the sitemap. Numbered list pages and addresses with a query string are skipped.
- **Why it matters:** The sitemap is how you tell Google which pages matter; a page left out is found later or not at all.
- **Fix:** Make the sitemap generator include every page you want in Google.
- **Can be wrong when:** Advisory (a warning, never a finding). Not measured when the sitemap was read only in part. Tag and author archives left out on purpose show here.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### cr-robots-blocks-css-js: robots.txt blocks the site's own style or script files

- **Checks:** Stylesheets and scripts on this site's host that the pages load and Googlebot's robots.txt group disallows.
- **Why it matters:** Google renders pages like a browser. Without the CSS and JavaScript it may see a broken or empty page and judge it on that.
- **Fix:** Remove the Disallow lines that cover style and script files (often /wp-includes/, /assets/ or /js/).
- **Can be wrong when:** Files on other hosts (CDNs) are not judged: their own robots.txt applies and was not read.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "robots.txt blocks {n} style or script files Google needs to see your pages"

### cr-robots-blocks-images: robots.txt blocks the site's images

- **Checks:** Images on this site's host that the pages show and Google's image crawler may not fetch (Googlebot-Image group, then Googlebot, then *).
- **Why it matters:** A blocked image never appears in Google Images and cannot be the picture in a search result.
- **Fix:** Remove the Disallow lines that cover the image folders, or move the images to an allowed path.
- **Can be wrong when:** Images on CDNs are not judged. Lazy-loaded images are read from data-src when src is a placeholder.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "robots.txt keeps {n} of your images out of Google"

### cr-robots-crawl-delay-high: robots.txt asks crawlers to wait more than 10 seconds between requests

- **Checks:** Crawl-delay above 10 seconds in the group for *, Googlebot or Bingbot.
- **Why it matters:** Google ignores Crawl-delay, but Bing (which also feeds ChatGPT and Copilot search) obeys it: at 10+ seconds per page a large site takes days to be re-read.
- **Fix:** Remove the Crawl-delay line or set it to a few seconds at most.
- **Can be wrong when:** A delay set on purpose for a weak server is a trade-off, not an error.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### cr-robots-no-sitemap-line: robots.txt does not name the sitemap

- **Checks:** robots.txt has no 'Sitemap:' line.
- **Why it matters:** Every crawler reads robots.txt first; a Sitemap line is how crawlers other than Google (Bing, AI search) find your page list without being told in a webmaster tool.
- **Fix:** Add one line to robots.txt: Sitemap: followed by the full sitemap address.
- **Can be wrong when:** When robots.txt is missing altogether, check 13 reports that instead.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### cr-sitemap-lastmod-quality: Sitemap dates are missing or not believable

- **Checks:** Sitemap lastmod values: none at all, not a valid date, in the future, or 90% or more on the same day (a generator stamping 'today' on everything).
- **Why it matters:** Google uses lastmod only when it proves accurate; once it does not, the dates are ignored and changed pages are re-read later.
- **Fix:** Have the sitemap give each page the date its content last really changed.
- **Can be wrong when:** A site whose pages were all rebuilt on one day really has one date; the 90% test needs at least 20 dated entries.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** low

### cr-rel-next-prev-unparseable: rel=next / rel=prev tag holds an address that cannot be read

- **Checks:** <link rel=next> or <link rel=prev> whose href does not resolve to a web address.
- **Why it matters:** Google has not used these tags since 2019; Bing and some other crawlers still read them.
- **Fix:** Fix the template that prints the tag, or remove the tag.
- **Can be wrong when:** Operator only: no ranking effect on Google.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### cr-rel-next-prev-self: rel=next / rel=prev points at the page itself

- **Checks:** A page whose rel=next or rel=prev names its own address.
- **Why it matters:** A series that loops on itself tells crawlers there is no next page.
- **Fix:** Print the real next and previous page numbers in the template.
- **Can be wrong when:** Operator only: Google ignores these tags.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### cr-rel-next-equals-prev: rel=next and rel=prev point at the same page

- **Checks:** A page whose rel=next and rel=prev name the same address.
- **Why it matters:** The series has no order a crawler can follow.
- **Fix:** Print the real next and previous page numbers in the template.
- **Can be wrong when:** Operator only: Google ignores these tags.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### cr-paged-page-noindex: Page 2, 3 ... of a list is hidden from Google

- **Checks:** Numbered list pages (by address shape or a rel=prev tag) that carry noindex.
- **Why it matters:** Google eventually stops following links on noindexed pages, so posts or products reachable only from page 2 onwards can drop out of Google.
- **Fix:** Let numbered list pages be indexed (each naming itself as canonical).
- **Can be wrong when:** Some sites noindex page 2+ on purpose and link every item elsewhere; a warning only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 17 (noindex inventory) lists these pages among the noindexed ones. This rule adds no finding of its own.

### cr-paged-url-no-rel-tags: Numbered list page without rel=next / rel=prev tags

- **Checks:** Addresses shaped like page 2+ of a list (?page=N, /page/N ...) with neither tag.
- **Why it matters:** Only Bing and a few crawlers use the tags; Google does not. Informational.
- **Fix:** Optional: add <link rel=prev> and <link rel=next> to list pages.
- **Can be wrong when:** Operator only. ?start= and ?p= also match non-list parameters on some sites.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### cr-paged-url-no-anchor-links: Numbered list page that no link points to

- **Checks:** Page 2+ of a list that no ordinary <a href> link on the crawled pages points to (found through the sitemap or a tag only).
- **Why it matters:** A crawler that lands on page 1 cannot reach page 2 without a real link; everything listed from page 2 onwards is cut off. Often the page buttons are JavaScript, not links.
- **Fix:** Make each page number an ordinary link (<a href>).
- **Can be wrong when:** Not measured on a capped crawl.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** hack-scan.py orphan list (and its JavaScript-pagination cause) ships pages no link points to. This rule adds no finding of its own.

### cr-sitemap-url-not-200: Sitemap lists addresses that redirect or fail

- **Checks:** Sitemap addresses the crawl fetched: 4xx/5xx fail; a redirect or no answer warns. 401, 403 and 429 are skipped (a block, not the page).
- **Why it matters:** Google is asked to index addresses that do not load as pages.
- **Fix:** List only final addresses that load with a 200.
- **Can be wrong when:** Sitemap addresses the crawl never reached carry no reading.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** high
- **Overlaps:** check 13 (sitemap integrity) ships redirecting and dead sitemap addresses. This rule adds no finding of its own.

### cr-sitemap-url-canonicalised-away: Sitemap lists pages that name a different page as the main version

- **Checks:** Sitemap addresses we crawled whose canonical tag names another address (differences only in www or a trailing slash are reported separately).
- **Why it matters:** The sitemap says 'index this', the page says 'index that instead'. Google follows the canonical, so the sitemap entry is wasted and the signals conflict.
- **Fix:** List only the canonical address of each page in the sitemap.
- **Can be wrong when:** Only crawled sitemap addresses are judged.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** high
- **Finding title:** "Your sitemap lists {n} pages that name a different page as the main version"

### cr-sitemap-url-robots-blocked: Sitemap lists pages that robots.txt blocks

- **Checks:** Sitemap addresses on this host that Googlebot's robots.txt group disallows.
- **Why it matters:** The sitemap invites Google in and robots.txt shuts the door. Google may list the address with no description, or not at all.
- **Fix:** Remove these addresses from the sitemap, or remove the Disallow line if they should be found.
- **Can be wrong when:** robots.txt is applied to the seed's host and its www twin only.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** high
- **Finding title:** "Your sitemap lists {n} pages that robots.txt blocks"

### cr-url-in-several-sitemaps: Address listed in more than one sitemap file

- **Checks:** Page addresses declared by two or more sitemap files.
- **Why it matters:** Crawlers de-duplicate; it only shows unclear sitemap ownership (two plugins, two generators).
- **Fix:** Let one generator own each address.
- **Can be wrong when:** Operator only.
- **Needs:** crawl · **audience:** operator · **scope:** sitemap · **max severity:** low

### cr-canonical-target-noindex: Canonical tag points at a page that is hidden from Google

- **Checks:** Pages whose canonical names another crawled page on this site that carries noindex.
- **Why it matters:** The page hands its place in Google to a page that refuses to be indexed, so neither may show.
- **Fix:** Point the canonical at an indexable page, or remove the noindex from the target.
- **Can be wrong when:** Targets the crawl did not fetch are skipped; none fetched = not measured.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages name a main version that is hidden from Google"

### cr-canonical-target-robots-blocked: Canonical tag points at a page robots.txt blocks

- **Checks:** Pages whose canonical names an address on this host that Googlebot's robots.txt group disallows.
- **Why it matters:** Google cannot fetch the page it is told is the main version, so the hint cannot be confirmed.
- **Fix:** Point the canonical at a page Google may fetch, or remove the Disallow line.
- **Can be wrong when:** robots.txt is applied to the seed's host and its www twin only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages name a main version that robots.txt blocks"

### cr-canonical-chain: Canonical points at a page that names yet another page

- **Checks:** Page A names B as canonical, and B names C (A -> B -> C).
- **Why it matters:** Each hop weakens the hint and the final page may not be the one intended.
- **Fix:** Point every canonical straight at the final page.
- **Can be wrong when:** Loops are reported by the canonical loop rule instead. Uncrawled targets are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### cr-canonical-loop: Canonical tags that point in a circle

- **Checks:** Following canonical tags from a page leads back to a page already visited (A -> B -> A).
- **Why it matters:** Google is given no final page to index, so it picks one itself or drops them.
- **Fix:** Make every page in the circle name one and the same final page.
- **Can be wrong when:** Followed at most 10 hops, through crawled pages only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have canonical tags that point in a circle"

### cr-hreflang-target-noindex: Language links point at pages hidden from Google

- **Checks:** hreflang links whose target page (crawled) carries noindex.
- **Why it matters:** Google is told to show the other-language page to those searchers, but the page refuses to be indexed, so the language set can break down.
- **Fix:** Remove the noindex from the language versions, or drop the hreflang links to them.
- **Can be wrong when:** Targets the crawl did not fetch are skipped; none fetched = not measured.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages link to language versions that are hidden from Google"

### cr-hreflang-target-robots-blocked: Language links point at pages robots.txt blocks

- **Checks:** hreflang links whose target address on this host is disallowed for Googlebot.
- **Why it matters:** Google cannot fetch the other-language page, so it cannot confirm the pair.
- **Fix:** Remove the Disallow line for the language versions, or drop the hreflang links to them.
- **Can be wrong when:** robots.txt is applied to the seed's host and its www twin only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages link to language versions that robots.txt blocks"

### cr-robots-blocked-page-has-hreflang-in: A page robots.txt blocks is named by other pages' language links

- **Checks:** The mirror view of the rule above: blocked addresses that crawled pages point hreflang at.
- **Why it matters:** The blocked page's return links can never be read, so the language pair is never confirmed.
- **Fix:** Remove the Disallow line for this address, or remove the hreflang links that point at it.
- **Can be wrong when:** Same as the rule above.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** cr-hreflang-target-robots-blocked ships the same fact listed by source page. This rule adds no finding of its own.

### cr-hreflang-incoming-codes-disagree: Pages disagree about which language a page is

- **Checks:** An address that other crawled pages annotate with different hreflang codes (x-default is a fallback and never conflicts).
- **Why it matters:** Google cannot tell which searchers the page is for, and may ignore the whole set.
- **Fix:** Make every page in the set name each address with one and the same language code.
- **Can be wrong when:** Only different LANGUAGES conflict: one page named for several regions of one language (en-gb and en-ie) is allowed by Google. Codes compare case-insensitively.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Your pages disagree about the language of {n} pages"

### cr-hreflang-no-return-link: Language links that are not returned

- **Checks:** Page A names B as its other-language version, B was crawled, and B does not name A back.
- **Why it matters:** Google only uses hreflang pairs that confirm each other; a one-way link is ignored.
- **Fix:** Add the return hreflang links on each language version (every version lists every version).
- **Can be wrong when:** Usually one template gap. Targets the crawl did not fetch are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### cr-reachable-only-through-noindex: Pages linked only from pages hidden from Google

- **Checks:** Pages whose every incoming link comes from a noindexed page, or from pages that are themselves in this list (one pass). Pages with no incoming link at all are the sitemap-only list's job.
- **Why it matters:** Google drops noindexed pages and in time stops following their links, so these pages lose their only path in.
- **Fix:** Link to these pages from ordinary, indexable pages (a menu, a hub page, related posts).
- **Can be wrong when:** Not measured on a capped crawl. The home page always passes. Pages whose canonical names another address are not judged.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are linked only from pages hidden from Google"

### cr-canonical-form-mixed: Canonical tags disagree on the address form

- **Checks:** Across all canonical tags: http vs https, www vs no www, and a trailing slash vs none. The minority form is listed.
- **Why it matters:** Mixed forms mean some pages name an address that redirects, and Google sees two spellings of the site.
- **Fix:** Print canonicals from one setting so every page uses the site's one address form.
- **Can be wrong when:** Addresses ending in a file name (.html, .php) are left out of the slash test. Needs two canonicals or more.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### cr-sitemap-lastmod-vs-schema-date: Sitemap date and the page's own modified date disagree

- **Checks:** Sitemap lastmod against the page's structured-data dateModified, for pages that have both: more than one day apart warns.
- **Why it matters:** Two dates for one change make both less trusted.
- **Fix:** Feed the sitemap and the page markup from the same last-changed date.
- **Can be wrong when:** Operator only. Time zones can move a date by one day; one day is allowed.
- **Needs:** crawl · **audience:** operator · **scope:** sitemap · **max severity:** low

### cr-linked-pdf-over-10mb: Linked PDF files over 10 MB

- **Checks:** PDF files on this site that the crawl reached through links or the sitemap, by their Content-Length header. A missing length is skipped.
- **Why it matters:** Large PDFs load slowly on phones and Google may read only part of a very large file.
- **Fix:** Compress the PDF (reduce image resolution) or split it.
- **Can be wrong when:** PDFs on other hosts are not fetched. A server that sends no Content-Length is skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

## Core (24 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `co-title-missing` | Pages without a title | client | medium | yes |
| `co-meta-description-missing` | Pages without a meta description | client | medium | yes |
| `co-canonical-missing` | Pages without a canonical tag | client | medium | yes |
| `co-canonical-not-absolute` | Canonical tag that is empty or not a web address | client | medium | no |
| `co-viewport-missing` | Pages without a mobile viewport tag | client | medium | no |
| `co-favicon-missing` | No site icon (favicon) declared on the home page | client | low | no |
| `co-h1-missing` | Pages without a main headline (H1) | client | medium | yes |
| `co-h1-count` | H1 elements per page (operator note) | operator | low | no |
| `co-canonical-link-header` | Canonical given twice, in the page and in the server header | client | low | no |
| `co-nosnippet` | Pages that forbid Google to show a text snippet | client | medium | no |
| `co-robots-nofollow` | Indexable pages that tell Google not to follow their links | client | high | no |
| `co-title-duplicate` | Pages that share a title | client | medium | yes |
| `co-canonical-header-conflict` | Page and server header name different canonicals | client | high | no |
| `co-canonical-to-home` | Inner pages that name the home page as their main version | client | high | yes |
| `co-canonical-scheme-mismatch` | Canonical on http:// for a page served on https:// (or the reverse) | client | high | yes |
| `co-noindex-with-canonical-elsewhere` | Noindexed pages that also name another page as the main version | client | low | no |
| `co-canonical-in-body` | Canonical tag placed in the page body | client | high | no |
| `co-canonical-extra-attributes` | Canonical tag with attributes that change its meaning | client | low | no |
| `co-canonical-several` | Pages with more than one canonical tag | client | high | no |
| `co-robots-meta-header-disagree` | Robots meta tag and X-Robots-Tag header disagree | client | medium | no |
| `co-canonical-other-site` | Pages that name a page on another website as their main version | client | high | yes |
| `co-unavailable-after` | Pages set to drop out of Google on a date | client | high | no |
| `co-robots-obsolete-words` | Robots tags with words no search engine reads (noodp, noydir) | operator | low | no |
| `co-canonical-has-fragment` | Canonical address with a # part | client | low | no |

Canonical tags that point in a circle: see `cr-canonical-loop`. It follows real loops through the crawl (A names B, B names A). A canonical that names another address is ordinary and no fault by itself.

### co-title-missing: Pages without a title

- **Checks:** Indexable HTML pages with no <title> or an empty one. A <title> inside an inline SVG icon does not count as the page's title.
- **Why it matters:** The title is the blue headline Google shows. Without one Google writes its own from the page text.
- **Fix:** Give each page a short title that says what the page is about.
- **Can be wrong when:** A site that writes its titles with JavaScript shows none to our raw crawl; the existing finding handles that case (the client-rendered exception). Noindexed pages are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** checks-to-findings.py missing-title finding (pages meant to be indexed, client-rendered sites excepted). This rule adds no finding of its own.

### co-meta-description-missing: Pages without a meta description

- **Checks:** Indexable pages that name themselves as the main version and have no meta description. Category, tag, author and numbered list pages are left out.
- **Why it matters:** Without a description Google picks a sentence from the page for the grey text under the headline.
- **Fix:** Write a one or two sentence description for each page.
- **Can be wrong when:** A page whose canonical names another page is a copy whose description belongs to the other page: skipped. List pages are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** build-crawl-report.js finding for pages missing a meta description (same page set). This rule adds no finding of its own.

### co-canonical-missing: Pages without a canonical tag

- **Checks:** Indexable pages with no <link rel=canonical>. A warning on its own; a problem when the crawl also reached the same page under an address with a query string.
- **Why it matters:** The canonical tells Google which address to keep when one page answers at several addresses (tracking codes, sort options). Without it Google guesses.
- **Fix:** Add a canonical tag to every page that names the page's own clean address.
- **Can be wrong when:** A canonical is optional when a page has one address only, so the plain case is a warning. Login and account addresses are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** build-crawl-report.js finding 'reachable at more than one address' (query copies with no canonical). This rule adds no finding of its own.

### co-canonical-not-absolute: Canonical tag that is empty or not a web address

- **Checks:** The first canonical tag of each page: an empty href, or a value that is not an http(s) address (javascript:, mailto:, ...), is a problem; a relative address (/page) is a warning.
- **Why it matters:** Google cannot use an empty or non-web canonical, so the page's main-version hint is lost. A relative address works but breaks easily when the page is copied or served on another host.
- **Fix:** Write the full address, starting with https://, in every canonical tag.
- **Can be wrong when:** Values with spaces, doubled slashes or HTML entities are build-crawl-report.js's 'broken official-version address' finding and are not listed here. Crawls before extract schema 2 cannot tell an empty href from no canonical, so only written values are judged.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have a canonical tag that is not a full web address"

### co-viewport-missing: Pages without a mobile viewport tag

- **Checks:** HTML pages with no <meta name=viewport> tag.
- **Why it matters:** Without it phones show the desktop layout shrunk down. Google indexes the mobile version of a site, so a page that is hard to use on a phone is judged that way.
- **Fix:** Add <meta name="viewport" content="width=device-width, initial-scale=1"> to the page head.
- **Can be wrong when:** A viewport tag added later by JavaScript is not seen by the raw crawl (the browser render can confirm).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are not set up for phone screens"

### co-favicon-missing: No site icon (favicon) declared on the home page

- **Checks:** The home page's <link rel=icon> (or 'shortcut icon') tags: none, or only empty ones, is a problem. When /favicon.ico answers but no tag names it, a warning.
- **Why it matters:** Google shows the site icon beside your result in search. It reads the icon the home page declares.
- **Fix:** Add <link rel="icon" href="/favicon.ico"> (or a .png or .svg icon) to the head of every page.
- **Can be wrong when:** Any icon link type Google reads counts as declared. An icon added by JavaScript is not seen.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low
- **Finding title:** "Your home page does not declare a site icon for Google to show"

### co-h1-missing: Pages without a main headline (H1)

- **Checks:** Indexable pages with no H1 element. Category, tag, author and numbered list pages are left out.
- **Why it matters:** The H1 is the page's visible headline; it tells visitors and Google what the page is about.
- **Fix:** Give each page one clear headline in an H1 element.
- **Can be wrong when:** Some page builders write the headline in markup the raw crawl does not read as an H1; the builder's finding asks for a live check when most pages show none.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** build-crawl-report.js finding for pages missing a main headline (H1), with its page-builder guard. This rule adds no finding of its own.

### co-h1-count: H1 elements per page (operator note)

- **Checks:** Pages whose code holds 2 or more H1 elements, listed for the operator.
- **Why it matters:** Some guides ask for a single H1. Google has no such rule, so this is never a finding.
- **Fix:** Nothing for the client. Look only when the H1 elements on a page say different things.
- **Can be wrong when:** Operator only: several H1s are never a finding. Hidden H1s in mobile and desktop menus are common and harmless.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### co-canonical-link-header: Canonical given twice, in the page and in the server header

- **Checks:** HTML pages whose server answer also carries a canonical in its Link header, and both name the same address. When they disagree, the next rule (page and server header name different canonicals) reports it.
- **Why it matters:** Two places to keep in step: a later change to one of them leaves the page with two different answers.
- **Fix:** Keep the canonical in the page; use the Link header only for files such as PDFs.
- **Can be wrong when:** Harmless while both agree, so a warning only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### co-nosnippet: Pages that forbid Google to show a text snippet

- **Checks:** Indexable pages whose robots meta tag or X-Robots-Tag header (for all robots or for Googlebot) says nosnippet or max-snippet:0.
- **Why it matters:** Google then shows the page with no description text under the headline, which gets fewer clicks.
- **Fix:** Remove nosnippet and max-snippet:0 unless the page's text must not appear in search.
- **Can be wrong when:** data-nosnippet on a part of the page is fine and not looked at. Login, cart and search pages are skipped; noindexed pages are skipped (no result to show).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages tell Google not to show any text under their headlines"

### co-robots-nofollow: Indexable pages that tell Google not to follow their links

- **Checks:** Pages without noindex whose robots meta tag or X-Robots-Tag header says nofollow (a problem) or noimageindex (a warning). noindex and none are listed in the noindex inventory instead.
- **Why it matters:** nofollow on the whole page stops Google from following any link on it, so the pages it links to lose that path. noimageindex keeps the page's images out of image search.
- **Fix:** Remove nofollow from the robots tag; mark single links rel=nofollow instead where needed.
- **Can be wrong when:** Login, cart and search pages are skipped. noarchive is not judged (Google no longer keeps a cache). A rule for another search engine only (bingbot: nofollow) is skipped from extract schema 2 on.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages tell Google not to follow their links or not to show their images"

### co-title-duplicate: Pages that share a title

- **Checks:** Indexable pages that name themselves as the main version and carry the same title as another such page (case and extra spaces ignored), per language. The first page of each group is not listed.
- **Why it matters:** Google may treat pages with one title as copies and show the wrong one, or rewrite the titles.
- **Fix:** Give each page its own title.
- **Can be wrong when:** Numbered list pages (page 2, 3 ...) are skipped; pages in different languages are compared within their own language only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 8 (placeholder and mass-duplicate titles), with its pagination and language exceptions. This rule adds no finding of its own.

### co-canonical-header-conflict: Page and server header name different canonicals

- **Checks:** Pages whose canonical tag and the canonical in the server's Link header name different addresses (a trailing slash alone is not a difference).
- **Why it matters:** Given two different answers, Google may ignore both and pick the main version itself.
- **Fix:** Name the same address in both places, or remove the Link header canonical from HTML pages.
- **Can be wrong when:** Only the final answer's headers are read (not those of a redirect on the way).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages name two different main versions, one in the page and one in a hidden server header"

### co-canonical-to-home: Inner pages that name the home page as their main version

- **Checks:** Pages other than the home page whose canonical names the home page.
- **Why it matters:** Google is told these pages are copies of the home page and may drop them from search.
- **Fix:** Make each page's canonical name the page itself.
- **Can be wrong when:** Addresses with a query string and WordPress attachment pages are skipped: pointing those at a parent page is correct.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** checks-to-findings.py finding 'inner pages tell Google they are copies of your homepage' (2 or more). This rule adds no finding of its own.

### co-canonical-scheme-mismatch: Canonical on http:// for a page served on https:// (or the reverse)

- **Checks:** Indexable pages whose canonical names an address on this site with the other scheme (http vs https).
- **Why it matters:** Google is pointed at the unencrypted copy, which usually redirects: the main-version hint goes through a redirect or is ignored.
- **Fix:** Write every canonical with https:// (the scheme the site is served on).
- **Can be wrong when:** A site that is served on http:// on purpose and names http:// canonicals passes.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** check 2 (self-canonical mismatch keeps the scheme) and check 2b (canonical that redirects). This rule adds no finding of its own.

### co-noindex-with-canonical-elsewhere: Noindexed pages that also name another page as the main version

- **Checks:** Pages that carry noindex and whose canonical names a different address.
- **Why it matters:** The two tags say different things: 'drop this page' and 'count this page as a copy of that one'. Google may carry the noindex over to the main page.
- **Fix:** Keep one signal: the canonical (remove noindex) if the page is a copy, or the noindex (canonical to itself) if it should stay out of search.
- **Can be wrong when:** Login, cart and search pages are skipped. A warning: it is often harmless.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### co-canonical-in-body: Canonical tag placed in the page body

- **Checks:** Canonical tags found outside the <head>. When the page has none in the head, a problem; when the head holds one too, a warning.
- **Why it matters:** Google reads canonical tags only in the head, so a canonical in the body is ignored.
- **Fix:** Move the canonical tag into the <head>. Check that nothing (an <img>, a <div>, a tracking snippet) sits in the head before it: that ends the head early.
- **Can be wrong when:** We parse with lxml, not a browser's HTML5 parser: a head that a browser closes early (an <img> or <div> inside it) may still read as head here, so we can miss cases, but a canonical we place in the body is in the body.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages put their canonical tag where Google ignores it"

### co-canonical-extra-attributes: Canonical tag with attributes that change its meaning

- **Checks:** Canonical tags that also carry hreflang, lang, media or type.
- **Why it matters:** These attributes make the tag read as an alternate version (a language, a screen size) rather than the main version, and search engines may ignore it.
- **Fix:** Keep only rel and href on the canonical tag; use separate alternate tags for languages.
- **Can be wrong when:** Other extra attributes (class, id, data-*) are harmless (SEO plugins add them) and are not looked at. A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### co-canonical-several: Pages with more than one canonical tag

- **Checks:** Pages with two or more canonical tags: different addresses are a problem, the same address repeated is a warning.
- **Why it matters:** With different canonicals on one page Google ignores all of them and picks the main version itself.
- **Fix:** Leave one canonical tag per page. Two usually come from a theme and an SEO plugin both adding one.
- **Can be wrong when:** A trailing slash alone is not a different address. Crawls before extract schema 2 record only the first canonical and are not measured.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have more than one canonical tag"

### co-robots-meta-header-disagree: Robots meta tag and X-Robots-Tag header disagree

- **Checks:** Pages whose robots meta tag says index or follow while the X-Robots-Tag header says noindex or nofollow, or the reverse (a problem); the same restriction written in both places is a warning.
- **Why it matters:** Google obeys the stricter one, so a page can be hidden while its own code says 'index'. Whoever edits the page cannot see the header.
- **Fix:** Set robots rules in one place, and make sure the server header does not override the page.
- **Can be wrong when:** Pages whose header was not recorded are skipped. A noindex conflict is also listed by check 17 (noindex inventory) and is left to it when check 17 measured.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have robots rules in a hidden server header that contradict the page's own code"

### co-canonical-other-site: Pages that name a page on another website as their main version

- **Checks:** Indexable pages whose canonical names an address on another domain (subdomains of this site count as this site).
- **Why it matters:** Google is told to index the other site's page instead, and may drop these pages.
- **Fix:** Make each page's canonical name its own address, unless the page really is a copy of the other site's.
- **Can be wrong when:** Syndicated copies and sister sites may point elsewhere on purpose; the existing finding asks the owner to confirm. Always serious when it fails (ALWAYS_SERIOUS canonical-other-site).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** check 1 (canonical target domain) and build-crawl-report.js 'the real page lives on another website' finding (critical). This rule adds no finding of its own.

### co-unavailable-after: Pages set to drop out of Google on a date

- **Checks:** robots meta tags and X-Robots-Tag headers (for all robots or Googlebot) with unavailable_after: a date already passed is a problem; a date within 30 days, or one we cannot read, is a warning.
- **Why it matters:** After that date Google stops showing the page, the same as noindex.
- **Fix:** Remove unavailable_after, or move its date, on pages that should stay in search.
- **Can be wrong when:** 'Passed' is measured against the crawl date. Event and offer pages may expire on purpose. Noindexed pages are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages are set to drop out of Google on a set date"

### co-robots-obsolete-words: Robots tags with words no search engine reads (noodp, noydir)

- **Checks:** robots meta tags and X-Robots-Tag headers that say noodp or noydir.
- **Why it matters:** They kept old web-directory descriptions out of results; those directories closed years ago.
- **Fix:** Remove them when the template is next edited.
- **Can be wrong when:** Harmless: operator only, a warning.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### co-canonical-has-fragment: Canonical address with a # part

- **Checks:** Canonical tags (and Link header canonicals) whose address contains #.
- **Why it matters:** Search engines drop everything after #, so /page#part and /#!/page both point at the address without it, often the home page.
- **Fix:** Name an address without # as the canonical.
- **Can be wrong when:** A warning: a # on a page's own address is harmless; a #! (old hash-bang app) address points the canonical at the bare address.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

## Redirects (11 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `rd-meta-refresh` | Pages that redirect with a meta refresh tag | client | medium | no |
| `rd-js-redirect` | Pages with a script that sends the browser to another address | client | low | no |
| `rd-refresh-header` | Pages that redirect with a Refresh server header | client | medium | no |
| `rd-redirect-loop` | Addresses caught in a redirect loop or an endless redirect chain | client | high | no |
| `rd-temporary-redirect` | Redirects marked temporary (302, 303, 307) | client | low | no |
| `rd-redirect-to-error` | Redirects that end on an error page | client | high | yes |
| `rd-http-resource-on-https` | Secure pages that load files from http:// addresses | client | high | no |
| `rd-case-variant-served` | Page served at an address that differs from its canonical only in letter case | client | low | no |
| `rd-resource-redirect-broken` | Page files that redirect to an error | client | medium | no |
| `rd-resource-redirect-loop` | Page files caught in a redirect loop | client | medium | no |
| `rd-resource-redirect-chain` | Page files reached through two or more redirects | client | low | no |

### rd-meta-refresh: Pages that redirect with a meta refresh tag

- **Checks:** HTML pages that answered 200 with <meta http-equiv=refresh>: one that sends the visitor to another address is a problem; one that only reloads the page is a warning.
- **Why it matters:** A meta refresh is a redirect done by the page instead of the server. Google may follow it late, or treat a delayed one as temporary and keep the old address in search.
- **Fix:** Replace the tag with a server redirect (301) from the old address to the new one.
- **Can be wrong when:** A refresh whose address is the page itself counts as a reload. Security check pages (sg-captcha) answer 202, not 200, and are not judged.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages use a refresh tag in their code instead of a server redirect"

### rd-js-redirect: Pages with a script that sends the browser to another address

- **Checks:** Inline scripts that set window.location (or call location.replace / location.assign) to a written address. A warning: the raw page cannot tell whether the script runs on every visit.
- **Why it matters:** A redirect done by a script only works after the script runs; Google sees it late, and other crawlers may never see it.
- **Fix:** If the page always moves, redirect on the server (301). If the script runs only on a click or a condition, nothing to do.
- **Can be wrong when:** Most matches sit inside a click handler or a condition (language, login) and are fine; that is why it stays a warning. The browser render can confirm a real redirect.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### rd-refresh-header: Pages that redirect with a Refresh server header

- **Checks:** Addresses whose server answer carries a Refresh header.
- **Why it matters:** The Refresh header is a non-standard redirect; search engines may not follow it as a move.
- **Fix:** Replace it with a real server redirect (301 or 308).
- **Can be wrong when:** Only the final answer's headers are read.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} addresses redirect with a header search engines may not follow"

### rd-redirect-loop: Addresses caught in a redirect loop or an endless redirect chain

- **Checks:** Addresses whose redirects come back to an address already passed (a loop), and addresses whose chain never ends: a chain still redirecting where the crawl stops following (24 redirects; 25 on the curl transport) without repeating an address is listed as too long, not as a loop. A last answer that is still a redirect with no Location to follow is listed too. The note gives the number of redirects.
- **Why it matters:** A loop serves no page at all. A chain that long is never followed to its end: Google follows 20 redirects, several AI crawlers 10 or 5, so the page at the end is not reached through this address.
- **Fix:** Follow the redirect rules for these addresses on the server: break the circle, or point the first address straight at the final page.
- **Can be wrong when:** The crawl sends no cookies, like search crawlers: a site that sets a cookie and redirects back loops for crawlers, but not for a returning visitor. Login, cart and account addresses are skipped. On crawls made before extract schema 9 (they gave up after 10 redirects) a loop is still reported, but an address that stopped at that limit without repeating is not judged (not measured when nothing else is listed).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} addresses are caught in a redirect loop or a chain too long to follow"

### rd-temporary-redirect: Redirects marked temporary (302, 303, 307)

- **Checks:** Addresses the crawl reached (links and sitemap) whose redirect chain has a temporary hop.
- **Why it matters:** A temporary redirect tells Google the old address will come back, so it may keep the old address in search longer.
- **Fix:** Use 301 (or 308) for moves that are permanent.
- **Can be wrong when:** Some temporary redirects are right: a language or location choice, a sale page, a logged-in area. Login, cart and account addresses are skipped. A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### rd-redirect-to-error: Redirects that end on an error page

- **Checks:** Addresses that redirect and end on an answer of 400 or more. 401, 403, 406 and 429 are refusals of our checker and are not counted.
- **Why it matters:** Visitors and Google follow the redirect and land on an error.
- **Fix:** Point the redirect at a page that loads, or remove it and fix the links to it.
- **Can be wrong when:** A target that failed once may load on a second try; the broken-link findings re-check live.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** build-crawl-report.js broken internal links (every non-200 target, re-checked live) and checks-to-findings.py broken-link finding. This rule adds no finding of its own.

### rd-http-resource-on-https: Secure pages that load files from http:// addresses

- **Checks:** https:// pages whose stylesheets or scripts (a problem) or images (a warning) are written with http://.
- **Why it matters:** Browsers block http:// stylesheets and scripts on a secure page, so the page can break; images are upgraded or shown with a 'not secure' warning. Each also costs a redirect.
- **Fix:** Change these file addresses to https:// (or to a path starting with /).
- **Can be wrong when:** Pages served on http:// are not judged. A file host with no https at all needs another source, not just the s.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} secure pages load files from unencrypted addresses"

### rd-case-variant-served: Page served at an address that differs from its canonical only in letter case

- **Checks:** Pages whose final address and canonical differ only in upper or lower case letters.
- **Why it matters:** /About and /about are two addresses to Google. Serving both splits links and lets copies into search.
- **Fix:** Redirect (301) every other spelling to the canonical one.
- **Can be wrong when:** A request in another case that redirects to the canonical spelling is correct and passes. A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### rd-resource-redirect-broken: Page files that redirect to an error

- **Checks:** Scripts, stylesheets, images and fonts the browser requested while rendering the page whose request redirects and ends on 4xx or 5xx (or does not load): this site's files are a problem, other sites' files a warning.
- **Why it matters:** The page loads without that file: missing styling, a broken feature or a missing image.
- **Fix:** Point the page at the file's working address.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), one browser load each, not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out (unknown). The CDN's own files (/cdn-cgi/) are not judged. A final answer of 401, 403, 406 or 429 is unknown, not an error.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages load files that redirect to an error"

### rd-resource-redirect-loop: Page files caught in a redirect loop

- **Checks:** Scripts, stylesheets, images and fonts the browser requested while rendering the page whose request redirects back to an address it already passed (or that the browser gave up on: too many redirects).
- **Why it matters:** The browser gives up and the page loads without the file.
- **Fix:** Fix the redirect for that file so it ends on the file itself.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), one browser load each, not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out (unknown). The CDN's own files (/cdn-cgi/) are not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages load files caught in a redirect loop"

### rd-resource-redirect-chain: Page files reached through two or more redirects

- **Checks:** This site's scripts, stylesheets, images and fonts the browser requested while rendering the page whose request passes two or more redirects (one hop passes).
- **Why it matters:** Each hop adds a round trip before the file loads.
- **Fix:** Write the file's final address in the page.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), one browser load each, not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out (unknown). The CDN's own files (/cdn-cgi/) are not judged. Other sites' files are not judged (advertising and tracking pixels hop through several addresses by design).
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages load files through two or more redirects"

## Technical SEO (18 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `tc-robots-txt-missing` | No robots.txt file | client | low | yes |
| `tc-robots-txt-error-answer` | robots.txt answers a server error or 'too many requests' | client | high | no |
| `tc-robots-txt-syntax` | robots.txt lines that crawlers misread or ignore | client | medium | no |
| `tc-sitemap-missing` | No XML sitemap | client | low | yes |
| `tc-sitemap-format` | Sitemap files that are broken or list addresses wrongly | client | medium | no |
| `tc-url-format` | Page addresses with capitals, underscores or spaces | operator | low | no |
| `tc-slash-mixed-links` | Same page linked with and without a trailing slash | client | low | no |
| `tc-host-twin-live` | Site answers on both www and non-www | client | high | yes |
| `tc-404-page-bare` | Bare 'not found' page | client | low | no |
| `tc-amp-pairing` | AMP versions that fail or do not point back | client | medium | no |
| `tc-soft-404-title` | Error pages that answer 200 (soft 404) | client | high | no |
| `tc-server-error` | Addresses that answered with a server error (5xx) | client | high | yes |
| `tc-4xx-other` | Addresses that answered 4xx other than 404 | client | medium | yes |
| `tc-refused-requests` | Addresses the server refused (403 or 429) | operator | high | no |
| `tc-slow-response` | Pages that take long to answer | operator | medium | no |
| `tc-content-type` | Pages sent with a wrong or missing Content-Type | client | medium | no |
| `tc-empty-200` | Pages that answer 200 with nothing in them | client | high | no |
| `tc-get-form-results-indexable` | Search and filter forms whose result addresses Google can index | client | medium | yes |

### tc-robots-txt-missing: No robots.txt file

- **Checks:** Whether /robots.txt answers 200. A 404 or other 4xx is 'no file'; 401, 403, 429, 5xx or no answer is unknown here (not measured). A 5xx or 429 answer is tc-robots-txt-error-answer's.
- **Why it matters:** Without the file every crawler may fetch everything, and there is no place to point them at the sitemap.
- **Fix:** Publish a robots.txt with a User-agent line, any Disallow lines you need and a Sitemap line.
- **Can be wrong when:** A WAF that refuses our checker is unknown, never 'no file'.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low
- **Overlaps:** checks-to-findings.py 'Your site has no robots.txt file' (check 13). This rule adds no finding of its own.

### tc-robots-txt-error-answer: robots.txt answers a server error or 'too many requests'

- **Checks:** Every answer /robots.txt gave during the crawl (asked up to three times, at least 30 seconds apart, when the first answer is a server error). A server error (500 and above) or 429 on two or more tries is a problem; on one try only, or followed by a normal answer, a warning. A server error or 429 on every try is always serious (critical) when the audit read the site's pages normally; when it read no page, or its page requests were refused too, it is a warning. A 404 means 'no file' to crawlers (they crawl everything) and is tc-robots-txt-missing's.
- **Why it matters:** Search engines read robots.txt before crawling anything else. When it answers with a server error or 'too many requests', Google stops crawling your whole site until it can read the file. Crawling comes back slowly after the fix, and some AI crawlers stay away for much longer.
- **Fix:** Make /robots.txt a plain file that always answers 200: exclude it from maintenance mode, rate limits and bot-protection rules at the host and CDN. If you have no rules, a 404 is safer than an error.
- **Can be wrong when:** Google may resume crawling slowly when a server error lasts for days. A firewall that refuses the audit's address can answer 429 or 5xx to it while real crawlers get 200; the server log or Search Console's host status settles it. When every try fails the audit obeys and reads no page: that is only a warning, because nothing shows how the site answers others. A short outage during the audit is the reason for the spaced tries; one failing try is only a warning. When the home page or half the pages were refused too, the audit itself was refused: a warning for the operator to check, never a problem. Not measured on a crawl that did not record every robots.txt answer (an older crawl).
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** high
- **Finding title:** "Your robots.txt file answers with an error"

### tc-robots-txt-syntax: robots.txt lines that crawlers misread or ignore

- **Checks:** Each line of robots.txt: a web page served as robots.txt, Allow/Disallow before any User-agent, a misspelt directive Google does not accept, and noindex lines (Google ignores them) are problems; lines with no colon, unknown directives, spellings only Google accepts and a Sitemap line that is not a full address are warnings.
- **Why it matters:** A line a crawler cannot read is skipped: pages you meant to block are crawled, or the sitemap is never found.
- **Fix:** Correct the listed lines; to keep a page out of Google use a noindex tag on the page, not robots.txt.
- **Can be wrong when:** Directives other search engines use (Crawl-delay, Host, Clean-param) are accepted. Only the first 512 KB is read.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "Your robots.txt has {n} lines crawlers misread or skip"

### tc-sitemap-missing: No XML sitemap

- **Checks:** Whether any sitemap answered 200: robots.txt Sitemap lines, /sitemap.xml, /sitemap_index.xml. A sitemap that could not be fetched is unknown (not measured).
- **Why it matters:** The sitemap is the list of pages you ask Google to index; without one Google finds pages only through links.
- **Fix:** Publish an XML sitemap of the pages you want in Google and name it in robots.txt.
- **Can be wrong when:** A sitemap at an unusual address that robots.txt does not name is not found by anyone; an empty or broken sitemap is tc-sitemap-format's. A sitemap address answering 401, 403, 429, 5xx or nothing is unknown (not measured), never 'no sitemap'.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low
- **Overlaps:** checks-to-findings.py 'Your site has no sitemap at all' (check 13). This rule adds no finding of its own.

### tc-sitemap-format: Sitemap files that are broken or list addresses wrongly

- **Checks:** Every sitemap file that answered 200: a file that is not a sitemap at all, a file that is not well-formed XML, and entries whose address is not a full http(s) address.
- **Why it matters:** Google stops reading a sitemap it cannot parse and skips entries that are not full addresses, so those pages are not submitted.
- **Fix:** Regenerate the sitemap with your SEO plugin or platform, and check it loads as XML in a browser.
- **Can be wrong when:** A guessed address (/sitemap.xml when robots.txt names none) that answers with a web page is not a sitemap and is skipped. Our reader is lenient: a file listed here may still give some addresses. Leading blank lines before the XML are allowed. Date formats are cr-sitemap-lastmod-quality's.
- **Needs:** crawl · **audience:** client · **scope:** sitemap · **max severity:** medium
- **Finding title:** "{n} sitemap files are broken or list addresses wrongly"

### tc-url-format: Page addresses with capitals, underscores or spaces

- **Checks:** Indexable pages that name themselves as the main version, whose path holds capital letters, underscores or spaces (%20). File addresses (images, PDFs) are skipped.
- **Why it matters:** Addresses are case-sensitive, so capitals invite copies (/About and /about); underscores join words for Google; spaces turn into %20 in shared links.
- **Fix:** For new pages use lower case words joined by hyphens. Change existing addresses only with a 301 redirect from the old one.
- **Can be wrong when:** Operator only: the fix means renaming live addresses, and every page listed here answered 200, so no part of this rule is a fault on its own. The real faults have client rules of their own: a page answering in two letter cases is rd-case-variant-served, a link with a space (or any other spelling) that does not load is a broken link (lk-broken-internal and the broken-link findings). A platform that always writes capitals (some .aspx sites) fires on most pages.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### tc-slash-mixed-links: Same page linked with and without a trailing slash

- **Checks:** Internal links across the site: paths linked both as /page and /page/. The home page, file addresses and links with a query string are skipped.
- **Why it matters:** Each form is a separate address; one of them redirects or serves a copy, and links are split.
- **Fix:** Link each page in the form the server answers, and redirect the other form to it.
- **Can be wrong when:** A warning: check 15 (links to redirects) leaves slash-only redirects out on purpose; a link to a form the server really redirects (a recorded 301 or 308 that only adds or removes the slash) is lk-link-to-slash-or-host-redirect's, also when only one form is linked. Only links on pages the crawl reached are counted.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### tc-host-twin-live: Site answers on both www and non-www

- **Checks:** Addresses the crawl reached on the other host form (www. vs bare domain) that answered 200 instead of redirecting to the main one.
- **Why it matters:** The whole site can be indexed twice, splitting links between two copies.
- **Fix:** Redirect (301) every address on the other host form to the same address on the main one.
- **Can be wrong when:** Not measured when the crawl never requested the other form (check 12 tests it live).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** check 12 (host duplication: tests both forms live, with an inner-page sample). This rule adds no finding of its own.

### tc-404-page-bare: Bare 'not found' page

- **Checks:** Missing-page answers (404, 410) the crawl met: one with no link and under 30 words is a bare server error page (a warning).
- **Why it matters:** A visitor who lands on a missing page has no way back into the site and leaves.
- **Fix:** Make a 404 page with the site's menu, a search box or links to the main sections (it must still answer 404).
- **Can be wrong when:** Not measured when the crawl met no missing page; check 28 tests made-up addresses for their status code. A 404 page built by JavaScript reads as bare to the raw crawl.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### tc-amp-pairing: AMP versions that fail or do not point back

- **Checks:** Pages naming an AMP version (<link rel=amphtml>) that the crawl fetched: an AMP page that does not load, or whose canonical does not name the original page, is a problem.
- **Why it matters:** Google pairs the two through those tags; a broken pair shows the wrong page or none.
- **Fix:** Make the AMP page load and name the original page as its canonical, or remove the amphtml link.
- **Can be wrong when:** The crawler follows ordinary links, not amphtml tags: an AMP page it never fetched is skipped (not measured when none was fetched).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have an AMP version that fails or does not point back"

### tc-soft-404-title: Error pages that answer 200 (soft 404)

- **Checks:** Pages that answered 200 but whose title or main headline reads as an error ('Page not found', '404', 'This page does not exist') and that hold under 500 words.
- **Why it matters:** Google treats them as missing pages ('soft 404') but keeps crawling them, and the links to them are dead ends for visitors.
- **Fix:** Make missing addresses answer 404 (or 410), and fix or remove the links to them.
- **Can be wrong when:** Search result pages ('Nothing found') are skipped. A real article about 404 errors has more words and passes. Check 28 tests made-up addresses; this rule judges addresses the site itself links to or lists.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages show a 'not found' message but tell Google they are normal pages"

### tc-server-error: Addresses that answered with a server error (5xx)

- **Checks:** Addresses on this site the crawl requested that answered 500 or above.
- **Why it matters:** Visitors and Google get an error instead of the page; repeated errors slow Google's crawling.
- **Fix:** Ask the host to check the server error logs for these addresses.
- **Can be wrong when:** A 5xx caused by our own crawl speed passes on the live re-check and is dropped there.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** checks-to-findings.py server-error finding and the broken-link findings (each 5xx re-checked live). This rule adds no finding of its own.

### tc-4xx-other: Addresses that answered 4xx other than 404

- **Checks:** Addresses on this site that answered 400-499 other than 404: 410 (gone) is a warning; 401, 403, 406 and 429 are refusals and are not counted here: a refusal does not show that a page is missing.
- **Why it matters:** A link to an address that refuses or fails is a dead end for visitors and Google.
- **Fix:** Fix or remove links to these addresses; give gone pages a redirect to their nearest replacement.
- **Can be wrong when:** A WAF or rate limit can answer 403/429 to the audit while visitors see the page: those are not a client finding here. They are not dropped either: when they persist tc-refused-requests lists them for the operator, because a host that refuses the audit often refuses search crawlers too.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** build-crawl-report.js broken internal links (non-200 targets, re-checked live; refusals go to 'What we could not check'). This rule adds no finding of its own.

### tc-refused-requests: Addresses the server refused (403 or 429)

- **Checks:** Addresses on this site that answered 403 (forbidden) or 429 (too many requests) to the crawl, listed when the refusal hit the home page or two or more addresses. One refused address other than the home page is a note only.
- **Why it matters:** A host, CDN or firewall that refuses the audit's requests often refuses search crawlers too: every crawler of one search engine comes from a few addresses, so a rate limit or bot rule meets all of them at once, and refused pages are not refreshed and can drop out of the index.
- **Fix:** Check the server log for the same answers to verified search crawlers, and Search Console's crawl stats for host errors; if crawlers are refused, ask the host to lift the rate limit or bot rule for them.
- **Can be wrong when:** Operator only: a client finding needs the server log, used only when the client gives access to it, or a slow re-check from a second network, which the crawl does not make. Bot protection often refuses a datacenter address, or the audit's own speed, while verified crawlers get the page. Every item is a warning. A 503 answer is tc-server-error's and robots.txt is tc-robots-txt-error-answer's.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** high

### tc-slow-response: Pages that take long to answer

- **Checks:** Time our crawler waited for each HTML page (request to last byte read): 3 seconds or more is a warning, over 10 seconds a problem.
- **Why it matters:** Slow answers make visitors leave and make Google crawl fewer pages per visit.
- **Fix:** Ask the host about server response time; turn on page caching.
- **Can be wrong when:** Operator only: it times our own crawl, several requests at once, so a fail is a lead for the Lighthouse step, never a client finding. The time is our crawler's: it includes our network, several requests at once and, on an ssh exit, the ssh step. Through a proxy it is not measured. One slow moment of the host can mark a page; Lighthouse in the perf step measures speed properly.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** medium

### tc-content-type: Pages sent with a wrong or missing Content-Type

- **Checks:** Pages that are HTML but whose Content-Type header does not say text/html (or is missing) are a problem; text/html with no character set anywhere (header or meta tag) is a warning.
- **Why it matters:** Browsers and crawlers decide how to read the page from this header; a wrong one can show the code as text or garble letters.
- **Fix:** Have the server send Content-Type: text/html; charset=utf-8 for web pages.
- **Can be wrong when:** application/xhtml+xml counts as HTML. The character-set warning needs extract schema 3 (http-equiv meta tags).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are sent with a wrong or missing type label"

### tc-empty-200: Pages that answer 200 with nothing in them

- **Checks:** Addresses that answered 200 with an empty body, or with a document that holds no text, no title and nothing but head tags.
- **Why it matters:** Visitors see a blank page and Google has nothing to index.
- **Fix:** Find out why the server sends an empty answer (a crashed template, a plugin error), restore the page, or answer 404 if it should not exist.
- **Can be wrong when:** Pages built only by JavaScript (a <script> and an empty container) are left to the 'empty shells until JavaScript runs' finding.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} addresses answer with an empty page"

### tc-get-form-results-indexable: Search and filter forms whose result addresses Google can index

- **Checks:** Forms on this site that send typed text in the address (method GET), and result addresses of those forms that the crawl itself reached and that answered 200 with no noindex.
- **Why it matters:** Every search typed into such a form makes a new address Google can crawl and index: thin, endless copies of your pages.
- **Fix:** Add noindex to the result pages, or block the form's result address in robots.txt.
- **Can be wrong when:** A GET search form is normal; it is listed only when the crawl reached an indexable result address. Result pages blocked by robots.txt are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** trap-scan.py (search, filter and pager traps, tested live) ships the measured problem. This rule adds no finding of its own.

## Structured Data (17 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `sd-structured-data-missing` | Pages without any structured data | client | medium | yes |
| `sd-jsonld-broken` | Structured data (JSON-LD) that cannot be read | client | high | no |
| `sd-type-missing` | Structured data objects that do not say what they are | client | low | no |
| `sd-required-fields` | Rich-result markup missing a property Google requires | client | medium | no |
| `sd-article` | Article markup that Google cannot fully read | client | low | no |
| `sd-breadcrumb` | Breadcrumb markup that is broken | client | low | no |
| `sd-faq` | FAQ markup with missing questions or answers | client | low | no |
| `sd-local-business` | Local business markup without its name or address | client | medium | yes |
| `sd-organization` | Organization markup without a name, logo or address of the site | client | low | no |
| `sd-product` | Product markup without a name or a complete price | client | medium | no |
| `sd-video` | Video markup missing a property Google requires | client | low | no |
| `sd-search-box-action` | WebSite search action written wrongly (operator note) | operator | low | no |
| `sd-entity-id` | Business, site and person objects without a full @id (operator note) | operator | low | no |
| `sd-entity-conflict` | One business identity with two different phone numbers or logos | client | medium | no |
| `sd-entity-dangling` | References to an @id that no page declares (operator note) | operator | low | no |
| `sd-entity-type-drift` | One @id given different types on different pages (operator note) | operator | low | no |
| `sd-entity-split` | One organization or person name under two @ids (operator note) | operator | low | no |

### sd-structured-data-missing: Pages without any structured data

- **Checks:** Indexable pages that carry no JSON-LD block, no microdata (itemtype) and no RDFa (typeof). Pages whose JSON-LD is only broken are not listed here: the broken-markup rule lists them. A warning per page; a problem when no indexable page of the site has any.
- **Why it matters:** Structured data tells Google in a fixed format what a page is (a business, a product, an article). A page without it is still indexed; Google just has less to show and to understand.
- **Fix:** Add JSON-LD for what each page is, starting with the site's own business or organization.
- **Can be wrong when:** Contact, legal and thank-you pages often need none. Microdata and RDFa count as structured data. Open Graph tags do not.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 3 (structured data presence and coverage across the site). This rule adds no finding of its own.

### sd-jsonld-broken: Structured data (JSON-LD) that cannot be read

- **Checks:** Every <script type="application/ld+json"> block of every indexable page, read as JSON. A block that does not parse is a problem; an empty block is a warning. A block wrapped in an HTML comment or CDATA, or with line breaks inside a text value, is read the lenient way search engines read it.
- **Why it matters:** Google drops a block it cannot read, with everything in it: the business details, the product, the breadcrumbs. The page then has that markup in its code but none of it counts.
- **Fix:** Fix the syntax error named for each page (often a trailing comma, a missing comma, or an unescaped quote in a text value), then check the page in Google's Rich Results Test.
- **Can be wrong when:** The parse error is Python's JSON reader's; Google's reader is about as strict. A block added by JavaScript after load is not seen by the raw crawl.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have structured data Google cannot read"

### sd-type-missing: Structured data objects that do not say what they are

- **Checks:** Top-level JSON-LD objects (and @graph members) that carry properties but no @type. A problem when no object on the page names a type, a warning when some do.
- **Why it matters:** Without @type Google cannot tell whether the object is a business, a product or an article, and ignores it.
- **Fix:** Give every JSON-LD object an @type from schema.org (LocalBusiness, Product, Article ...).
- **Can be wrong when:** An object that holds only an @id is a reference to another object and needs no @type: skipped. Nested values (an address, an offer) are not judged here.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have structured data that does not say what it describes"

### sd-required-fields: Rich-result markup missing a property Google requires

- **Checks:** Event (name, startDate, location), JobPosting (title, description, datePosted, hiringOrganization), Recipe (name, image), Course (name, description) and Dataset (name, description) objects at any depth of the JSON-LD: a required property that is missing or empty is a problem. Product, video, article, FAQ and breadcrumb markup have rules of their own.
- **Why it matters:** Google shows these rich results (event dates, job listings, recipe cards) only when the required properties are there; without them the markup does nothing.
- **Fix:** Fill in the missing properties named for each page, in the plugin or template that writes the markup.
- **Can be wrong when:** The required lists are Google's search-gallery documentation as of 2026; Google changes them now and then. A value given only through an @id reference to another object is counted as present.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have rich-result markup missing a property Google requires"

### sd-article: Article markup that Google cannot fully read

- **Checks:** Article, NewsArticle and BlogPosting objects: a datePublished or dateModified that is not an ISO 8601 date is a problem; a missing headline, author, datePublished or image, or an author written as plain text instead of a Person or Organization, is a warning.
- **Why it matters:** Google uses these properties for the article's date, byline and image in search. A date it cannot read is dropped.
- **Fix:** Write dates as 2026-03-01 or 2026-03-01T09:30:00+00:00; give the author as an object with a name.
- **Can be wrong when:** Google lists no strictly required Article property, so missing ones are warnings only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} article pages write their date in a form Google cannot read"

### sd-breadcrumb: Breadcrumb markup that is broken

- **Checks:** BreadcrumbList markup (JSON-LD, microdata or RDFa): no list items, or a JSON-LD list item without a position or a name, or without its address when it is not the last item, is a problem; a list with one item is a warning. Inner pages with no breadcrumb markup at all are counted in the note, not judged.
- **Why it matters:** Google shows the breadcrumb trail in place of the address in search results only when the list is complete.
- **Fix:** Give every item a position (1, 2, 3 ...), a name and the address of that level; the last item may leave out the address.
- **Can be wrong when:** A site without breadcrumbs is not wrong: no breadcrumb markup is never a problem here.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have broken breadcrumb markup"

### sd-faq: FAQ markup with missing questions or answers

- **Checks:** FAQPage objects: no mainEntity, or a Question without its text (name) or without an acceptedAnswer that has text.
- **Why it matters:** Google reads the questions and answers only when each pair is complete. (Since 2023 Google shows the FAQ result itself mainly for government and health sites; complete markup still describes the page.)
- **Fix:** Give each Question a name and an acceptedAnswer with text, or remove the FAQPage markup.
- **Can be wrong when:** An answer given only as an @id reference counts as present.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have FAQ markup with missing questions or answers"

### sd-local-business: Local business markup without its name or address

- **Checks:** LocalBusiness objects (and every subtype: Plumber, Dentist, Restaurant ...) on any page: no name, or no address given as a PostalAddress object, is a problem; no telephone or no geo coordinates is a warning. Each business object is judged once, on the first page that carries it.
- **Why it matters:** The name and address are what Google matches to the business in Maps and local results.
- **Fix:** Fill in name, address (street, city, region, postal code, country), telephone and geo in the plugin or template that writes the markup.
- **Can be wrong when:** A service-area business may leave the street out on purpose; Google still wants the address object with the city and region.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Overlaps:** check 3 (a local business without a LocalBusiness node) and check 16 (the home page's business node: missing phone or address, conflicting copies). This rule adds no finding of its own.

### sd-organization: Organization markup without a name, logo or address of the site

- **Checks:** Organization objects at the top of the JSON-LD (not nested authors or publishers), each judged once: no name, no logo, no url or no sameAs (links to the organization's other profiles) is a warning.
- **Why it matters:** Google can use the name and logo for the site's knowledge panel and its logo in results.
- **Fix:** Add name, logo (an image address), url and sameAs to the Organization markup.
- **Can be wrong when:** Google lists no required Organization property, so this rule only warns.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### sd-product: Product markup without a name or a complete price

- **Checks:** Product and ProductGroup objects at any depth: no name, or an offer without a price or without a currency, is a problem; an offer without availability, or a product with no offer at all, is a warning.
- **Why it matters:** Google shows the price and stock in search results and in Shopping only from a complete offer.
- **Fix:** Give each product a name and an offer with price, priceCurrency (USD ...) and availability.
- **Can be wrong when:** A price inside priceSpecification, and lowPrice on an AggregateOffer, count as a price. Products shown without a price on purpose (quote-only) get only the warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have product markup without a complete price"

### sd-video: Video markup missing a property Google requires

- **Checks:** VideoObject objects at any depth: no name, thumbnailUrl or uploadDate is a problem; a duration that is not written the ISO 8601 way (PT1M30S) is a warning.
- **Why it matters:** Google shows a video in search (thumbnail, length, date) only when these properties are there.
- **Fix:** Add name, thumbnailUrl and uploadDate (2026-03-01) to each video's markup; write duration as PT#M#S.
- **Can be wrong when:** A VideoObject that is only an @id reference is skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have video markup missing a property Google requires"

### sd-search-box-action: WebSite search action written wrongly (operator note)

- **Checks:** WebSite objects with a SearchAction: a target without {search_term_string}, or no query-input, is listed. A site without a SearchAction is not judged.
- **Why it matters:** Google stopped showing the sitelinks search box in November 2024, so this has no effect in Google search; other tools may still read it.
- **Fix:** Nothing for the client. Fix the target when the template is next edited, or drop the SearchAction.
- **Can be wrong when:** Operator only: the result it fed is gone from Google.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### sd-entity-id: Business, site and person objects without a full @id (operator note)

- **Checks:** Organization, LocalBusiness, WebSite and Person objects at the top of the JSON-LD whose @id is missing or not a full address (https://.../#organization), each object once.
- **Why it matters:** A full @id lets other pages and other objects point at the same entity. Google reads each page on its own, so this is housekeeping, not a search problem.
- **Fix:** Nothing for the client. When the markup is next edited, give each entity a full @id.
- **Can be wrong when:** Operator only. SEO plugins that write a full @id pass.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### sd-entity-conflict: One business identity with two different phone numbers or logos

- **Checks:** Objects that share one full @id across the crawl: two different phone numbers (digits compared, formatting ignored) is a problem; two different logo addresses is a warning.
- **Why it matters:** The @id says these are one and the same business, yet the details differ, so Google has to pick one of them.
- **Fix:** Use one phone number and one logo for the entity everywhere; give branches their own @id.
- **Can be wrong when:** Pages the crawl did not reach can hold more values. The same logo at two sizes counts as two logos, so logos are only a warning.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "Your business markup gives {n} businesses two different phone numbers"

### sd-entity-dangling: References to an @id that no page declares (operator note)

- **Checks:** Properties such as publisher, author, isPartOf, about and brand that point at a full @id on this site that no object in the crawl declares.
- **Why it matters:** The reference leads nowhere, so whatever reads the markup across pages loses that link. Google reads each page on its own, so this is not a search problem.
- **Fix:** Nothing for the client. Declare the entity once (usually on the home page) or remove the reference.
- **Can be wrong when:** Not measured on a capped crawl (the declaring page may be one we did not reach), nor when a page's JSON-LD was over the crawl's 20 KB cap. @ids on other websites are not judged.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### sd-entity-type-drift: One @id given different types on different pages (operator note)

- **Checks:** Full @ids that are declared with one @type on one page and another @type on another page.
- **Why it matters:** Readers that join pages by @id get two different things under one name. Google reads each page on its own, so this is housekeeping.
- **Fix:** Nothing for the client. Use one @type per @id across the site.
- **Can be wrong when:** Operator only. Objects with no @type (references) are not compared.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### sd-entity-split: One organization or person name under two @ids (operator note)

- **Checks:** Organization, LocalBusiness and Person objects with the same name (case and spacing ignored) but two or more different full @ids across the crawl.
- **Why it matters:** Readers that join pages by @id see two entities where there is one. Google reads each page on its own.
- **Fix:** Nothing for the client. Give the entity one @id everywhere.
- **Can be wrong when:** Two different people or branches can share a name. Relative @ids are not compared. Needs two pages or more.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

## HTML Validation (12 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `hv-doctype-missing` | Pages that do not start with <!DOCTYPE html> | operator | low | no |
| `hv-charset-late` | Character set named too late or named twice differently | client | low | no |
| `hv-head-invalid-element` | An element in the head that ends it early | client | high | no |
| `hv-noscript-in-head` | <noscript> in the head holding more than link, style or meta (operator note) | operator | low | no |
| `hv-head-several` | Pages with more than one <head> | client | medium | no |
| `hv-html-size` | Pages larger than the 2,000,000 bytes Google reads | client | high | no |
| `hv-lorem-ipsum` | Placeholder 'lorem ipsum' text on live pages | client | medium | yes |
| `hv-title-several` | <title> elements per page (operator note) | operator | medium | no |
| `hv-description-several` | Meta description tags per page (operator note) | operator | medium | no |
| `hv-title-outside-head` | Page title placed outside the head | client | medium | no |
| `hv-base-href` | A <base> tag that sends relative links to the wrong place | client | high | no |
| `hv-document-structure` | Page content written before the <head> | client | high | no |

### hv-doctype-missing: Pages that do not start with <!DOCTYPE html>

- **Checks:** Whether the page's code starts with a DOCTYPE declaration (a byte-order mark, an XML declaration or comments before it are allowed; any DOCTYPE counts).
- **Why it matters:** Without it browsers draw the page in their old 'quirks' mode, so the layout can differ from what the designer saw, on phones too.
- **Fix:** Nothing for the client by itself. Make <!DOCTYPE html> the first line of the templates when next edited.
- **Can be wrong when:** Operator only: quirks mode changes the layout, not how Google indexes the page. Something printed before the DOCTYPE (a PHP warning, a blank line from a plugin) also counts as missing, which it is for the browser.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### hv-charset-late: Character set named too late or named twice differently

- **Checks:** Pages whose server header names no character set: a <meta charset> that starts after the first 1,024 bytes (the limit in the HTML standard) is a warning. Any page whose header and meta tag, or two meta tags, name different character sets is a warning. A page that names none anywhere is listed by the wrong-or-missing Content-Type rule instead.
- **Why it matters:** Browsers look for the character set in the first 1,024 bytes; found later, they have already guessed and may redraw the page, and with two different answers letters such as é or ’ can come out garbled.
- **Fix:** Put <meta charset="utf-8"> as the first tag in the head, and send the same charset in the server's Content-Type header.
- **Can be wrong when:** Offsets are counted on the page as our crawler decoded it (UTF-8), so a page in another encoding can be off by a few bytes. windows-1252 and iso-8859-1 count as one (browsers treat them so).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### hv-head-invalid-element: An element in the head that ends it early

- **Checks:** Elements that do not belong in the <head> (an <img>, <div>, <p>, <a>, <iframe>, stray text ...) written between <head> and </head>. A problem when the title, robots, description, viewport or language tags come after it; a warning when nothing important follows, or only the canonical (the canonical-in-body rule lists that one).
- **Why it matters:** Browsers and Google stop reading the head at the first element that does not belong there: every tag after it is treated as part of the page body, where Google ignores it.
- **Fix:** Move the element named for each page into the body, or move the important tags above it. It is often a tracking pixel, a font or a widget pasted into the header settings.
- **Can be wrong when:** Comments and the content of script, style, template and noscript are left out. A tag added by JavaScript after load is not seen.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have an element in their head that hides the tags after it from Google"

### hv-noscript-in-head: <noscript> in the head holding more than link, style or meta (operator note)

- **Checks:** <noscript> blocks inside the head that hold other elements (usually a tracking pixel <img> or an <iframe>).
- **Why it matters:** With scripts off, such an element ends the head early. Google reads pages with scripts on, where the block is plain text, so the effect on search is uncertain.
- **Fix:** Nothing for the client by itself. Move the pixel's <noscript> to the start of the body when the template is next edited.
- **Can be wrong when:** Operator only: very common (advertising pixels) and harmless for Google's rendered read.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### hv-head-several: Pages with more than one <head>

- **Checks:** Pages whose code has two or more <head> start tags (comments and script content left out).
- **Why it matters:** Only the first head counts. Tags in the second one are read as part of the body, where Google ignores titles, canonicals and robots tags.
- **Fix:** Remove the second <head>; it usually comes from a theme and a plugin (or a pasted page) each writing one.
- **Can be wrong when:** <header> elements are not counted.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have two <head> sections"

### hv-html-size: Pages larger than the 2,000,000 bytes Google reads

- **Checks:** The size of each page's HTML as Google counts it: the body after decompression plus the response headers. A page over 2,000,000 bytes (decimal) is a problem when internal links, structured data (JSON-LD), head tags or visible text start after that point; a warning when only scripts or styles lie past it; nothing when only closing markup does. A page between 1,500,000 and 2,000,000 bytes is a warning when no page is over the limit with content past it (otherwise the note counts it). The note gives the bytes and what lies past the cut.
- **Why it matters:** Google keeps only the first 2,000,000 bytes of a page's HTML, counted after decompression and including the response headers; a small compressed transfer does not help. Links, text and structured data after that point are never read, so pages linked only from the end of the page are not found through it.
- **Fix:** Make the page smaller: move images encoded inside the page, inline data and long embedded scripts into separate files, split very long lists across pages, and keep important content and structured data near the top.
- **Can be wrong when:** The limit is per file: images, scripts and stylesheets have their own budget and never add to the HTML. Offsets are taken from the decoded text re-encoded as UTF-8; a page in another character set can shift them slightly. A CDN can add bytes to what it serves; the crawl measures what it received. When the headers were not recorded the body alone is counted (the note says so). 1,500,000 bytes is a margin, not a limit: a page between it and 2,000,000 is read whole as far as is known, so it is never listed beside pages that lose content. Not measured on crawls made before extract schema 9.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages are so large that Google stops reading them before links or content at their end"

### hv-lorem-ipsum: Placeholder 'lorem ipsum' text on live pages

- **Checks:** The text a visitor sees on each page (scripts and styles left out), searched for 'lorem ipsum'.
- **Why it matters:** Placeholder text tells visitors and Google the page is unfinished.
- **Fix:** Replace the placeholder with real text, or unpublish the page.
- **Can be wrong when:** A page that writes about lorem ipsum (a design blog) is listed too; open it to confirm.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 5 (placeholder and demo text in titles and headings) and check 11 (placeholder addresses and body text). This rule adds no finding of its own.
- **Finding title:** "{n} pages show placeholder 'lorem ipsum' text"

### hv-title-several: <title> elements per page (operator note)

- **Checks:** Counts the <title> elements on each page (titles inside inline SVG icons not counted) and lists the pages that have two or more, with their texts.
- **Why it matters:** Allowed: a page with 2 or more titles is not a problem on any site, so this is a note for the auditor and never a client finding (report-rules.json two-titles).
- **Fix:** Nothing to change. Look only if the two titles disagree by mistake, for example a theme and an SEO plugin each writing a different one.
- **Can be wrong when:** An inline SVG's own <title> (an icon label) is not counted.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** medium

### hv-description-several: Meta description tags per page (operator note)

- **Checks:** Counts the <meta name=description> tags on each page and lists the pages that have two or more, with their texts.
- **Why it matters:** Allowed: a page with 2 or more descriptions is not a problem on any site, so this is a note for the auditor and never a client finding (report-rules.json two-titles).
- **Fix:** Nothing to change. Look only if the two descriptions disagree by mistake, for example a theme and an SEO plugin each writing a different one.
- **Can be wrong when:** Empty description tags count as tags.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** medium

### hv-title-outside-head: Page title placed outside the head

- **Checks:** <title> elements written in the page body (inline SVG titles not counted). A problem when the head has no title of its own, a warning when it has one too. A title pushed out of the head by an element that ends the head early is listed by that rule instead.
- **Why it matters:** The title belongs in the head; search engines may ignore one in the body and write their own headline.
- **Fix:** Move the <title> into the <head>.
- **Can be wrong when:** We parse with lxml, close to how browsers place elements; a browser may differ on very broken pages.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have their title outside the head, where search engines may ignore it"

### hv-base-href: A <base> tag that sends relative links to the wrong place

- **Checks:** <base> elements: an empty or unreadable href, one that is not a web address (javascript:, data:), one that points at another website, or two <base> tags with different addresses, is a problem; the same <base> written twice is a warning. A <base> with only a target attribute is fine.
- **Why it matters:** The <base> address is where every relative link and image on the page is resolved; a wrong one turns them all into broken or foreign addresses for visitors and Google.
- **Fix:** Remove the <base> tag, or give it the page's own site address.
- **Can be wrong when:** Subdomains of the site count as the site.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have a <base> tag that sends their links to the wrong place"

### hv-document-structure: Page content written before the <head>

- **Checks:** The served code: visible text or a body element (a <div>, an <img>, a PHP warning) before the <head> is a problem; a second <body> tag, or a <body> before <html>, is a warning.
- **Why it matters:** Content before the head makes browsers and Google start the page body there; the head that follows, with the title, canonical and robots tags, is then read as body, where Google ignores those tags.
- **Fix:** Remove whatever is printed before the head: usually a PHP warning or notice, a plugin's output or a stray character in the theme's header file.
- **Can be wrong when:** A <meta>, <link>, <script> or <title> before <head> is harmless and not listed. Comments and whitespace are ignored.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages print content before their head, so Google reads their title and tags as body"

## Content (24 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `ct-description-duplicate` | Pages that share a meta description | client | medium | no |
| `ct-h1-duplicate` | Pages whose main headline (H1) repeats another page's | client | medium | no |
| `ct-duplicate-exact` | Pages with exactly the same text as another page | client | high | no |
| `ct-title-equals-description` | Meta description that only repeats the title | client | low | no |
| `ct-mojibake` | Garbled characters in the page text (â€™, Ã©) | client | medium | no |
| `ct-markdown-visible` | Markdown shown as text (**bold**, [link](address)) | client | low | no |
| `ct-template-code-visible` | Template code or notes shown as text ({{ }}, TODO:) | client | medium | no |
| `ct-head-tags-in-body` | Head tags written in the page body | client | medium | no |
| `ct-copyright-year-old` | Footer copyright year behind the current year | client | low | no |
| `ct-date-disagree` | Article dates that disagree | client | low | no |
| `ct-word-count` | Pages with few words (operator note) | operator | low | yes |
| `ct-reading-level` | Hard-to-read pages by the Flesch score (operator note) | operator | low | no |
| `ct-keyword-repetition` | One word used very often on a page (operator note) | operator | low | no |
| `ct-link-density` | Articles with many links for their length (operator note) | operator | low | no |
| `ct-duplicate-ids` | Pages that use one id twice (operator note) | operator | low | no |
| `ct-heading-skip` | Headings that skip a level (operator note) | operator | low | no |
| `ct-heading-short-or-long` | Very short or very long headings (operator note) | operator | low | no |
| `ct-heading-repeated` | The same heading twice on one page (operator note) | operator | low | no |
| `ct-text-html-ratio` | Little visible text for the size of the code (operator note) | operator | low | no |
| `ct-title-equals-h1` | Title and H1 with the same text (operator note) | operator | low | no |
| `ct-duplicate-near` | Pages with nearly the same text (operator note) | operator | low | no |
| `ct-hidden-text` | Text hidden with an inline style (operator note) | operator | low | no |
| `ct-thin-vs-site` | Pages far shorter than the site's other pages of their kind (operator note) | operator | low | yes |
| `ct-title-template` | Titles that leave out the site's usual ending (operator note) | operator | low | no |

Pages sent with the wrong Content-Type: see `tc-content-type`. It judges the header of every page (not text/html is a problem, no character set anywhere a warning).

### ct-description-duplicate: Pages that share a meta description

- **Checks:** Indexable pages that name themselves as the main version and carry the same meta description as another such page (case and extra spaces ignored), per language. The first page of each group is not listed. Missing descriptions are the missing-description rule's.
- **Why it matters:** With one description on many pages, Google shows the same text under different results, or writes its own for each.
- **Fix:** Write a description for each page about that page.
- **Can be wrong when:** Numbered list pages (page 2, 3 ...), category, tag and author lists (also as ?author=, ?category=, ?s= addresses), and the same page fetched twice are skipped; pages in different languages are compared within their language only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages repeat another page's meta description"

### ct-h1-duplicate: Pages whose main headline (H1) repeats another page's

- **Checks:** Indexable pages that name themselves as the main version and whose H1 text (all H1s together, case and extra spaces ignored) is the same as another such page's, per language. The first page of each group is not listed; pages with no H1 are the missing-H1 rule's.
- **Why it matters:** Two pages with one headline look like one topic to visitors and Google; one of them usually loses.
- **Fix:** Give each page a headline about that page, not the site name or a generic word such as 'Services'.
- **Can be wrong when:** Numbered list pages, category, tag and author lists (also as ?author=, ?s= addresses) and the same page fetched twice are skipped. Pages that are exact copies of each other are left to the exact-duplicate rule. A logo written as an H1 on every page only counts when it is the page's only H1.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages repeat another page's main headline"

### ct-duplicate-exact: Pages with exactly the same text as another page

- **Checks:** Indexable pages that name themselves as the main version and whose visible text is identical to another such page's (case and spacing ignored). The first page of each group is not listed.
- **Why it matters:** Google keeps one copy and drops the others, and it may not keep the one you want.
- **Fix:** Keep one page: redirect the copies to it (301), or point their canonical tag at it, or rewrite them.
- **Can be wrong when:** Numbered list pages and the same page fetched twice (x and x/, the www twin) are skipped. Pages in a set of 3 or more that check 21 (identical-content page sets) ships are left to it when it measured.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have exactly the same text as another page"

### ct-title-equals-description: Meta description that only repeats the title

- **Checks:** Indexable pages whose meta description is the same text as the title (case and spacing ignored).
- **Why it matters:** The description is the grey text under the headline in search; repeating the headline wastes it, and Google usually replaces it with text of its own choosing.
- **Fix:** Write a description that says what the visitor gets on the page, beyond the title.
- **Can be wrong when:** Pages without a description are the missing-description rule's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have a meta description that only repeats the title"

### ct-mojibake: Garbled characters in the page text (â€™, Ã©)

- **Checks:** The text a visitor sees, searched for UTF-8 letters read in the wrong character set: â€™ for ’, â€œ for “, Ã© for é and their family.
- **Why it matters:** Visitors see broken words, and Google indexes them that way.
- **Fix:** Save the text as UTF-8 and have the server send charset=utf-8; fix the database or import that stored it twice-encoded.
- **Can be wrong when:** Only sequences that never occur in real text are counted (an Ã followed by a symbol from the second half of Latin-1), so Portuguese words such as SÃO are not listed.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages show garbled characters (â€™ and the like)"

### ct-markdown-visible: Markdown shown as text (**bold**, [link](address))

- **Checks:** The text a visitor sees, outside code and pre blocks, searched for Markdown that was never turned into formatting: **words** and [label](https://...).
- **Why it matters:** Visitors see asterisks and brackets instead of bold text and links; the links do not work.
- **Fix:** Turn the field into HTML before publishing (the CMS's Markdown setting or the import script).
- **Can be wrong when:** A page that teaches Markdown outside a code block is listed too. A warning only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### ct-template-code-visible: Template code or notes shown as text ({{ }}, TODO:)

- **Checks:** The text a visitor sees, outside code and pre blocks: template code that was never filled in ({{ name }}, {% ... %}, <% ... %>, [object Object]) is a problem; a TODO: or FIXME: note is a warning.
- **Why it matters:** Visitors see the raw template instead of the content, which looks broken and tells Google the page is unfinished.
- **Fix:** Fix the template or the field that is not being filled in; remove the notes.
- **Can be wrong when:** Pages built by a JavaScript framework that fills {{ }} in the browser (Vue, Angular, Alpine attributes on the page) are not judged here: the raw crawl sees them unfilled. 'Lorem ipsum' is the placeholder-text rule's (checks 5 and 11).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages show unfilled template code to visitors"

### ct-head-tags-in-body: Head tags written in the page body

- **Checks:** <meta> tags (not microdata itemprop or RDFa property tags) and icon links placed in the body. A robots, googlebot, description, viewport, charset or http-equiv tag there is a problem; any other (Open Graph, keywords ...) a warning. Tags pushed out of the head by an element that ends it early, or by content before the head, are listed by those rules instead.
- **Why it matters:** These tags work only in the head; in the body browsers and Google may ignore them, so the page loses its robots rule, its description or its phone layout.
- **Fix:** Move the tags into the head. In the body they usually come from a page builder block or a plugin that prints its tags late.
- **Can be wrong when:** Canonical tags and titles in the body have rules of their own and are not counted here.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have head tags in their body, where they may be ignored"

### ct-copyright-year-old: Footer copyright year behind the current year

- **Checks:** Years named with ©, (c) or 'copyright' in the page footer (<footer> or role=contentinfo); for a range the end year counts. A latest year before the year of the crawl is a warning, listed once per year found. No footer copyright passes.
- **Why it matters:** An old year makes the site look unattended to visitors.
- **Fix:** Show the current year (most themes can fill it in automatically), or only the founding year without a range.
- **Can be wrong when:** Law treats the first-publication year as correct, so this is a look-and-feel warning only. Early in January sites are often a few days behind.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low

### ct-date-disagree: Article dates that disagree

- **Checks:** The year of the article markup's datePublished, of the first <time datetime> inside the article (or main) element, and of a /2024/-style year in the address: when two or more are given and they name different years, a warning. dateModified is not compared.
- **Why it matters:** Google picks one date to show; when the page gives several, it may show the wrong one.
- **Fix:** Make the published date the same in the markup, on the page and in the address.
- **Can be wrong when:** A <time> of a comment or a related post inside the article element can differ on purpose: a warning only.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### ct-word-count: Pages with few words (operator note)

- **Checks:** Indexable pages with under 300 visible words (under 100 noted apart), category, tag and list pages left out. The 100 and 300 are conventions, not limits.
- **Why it matters:** A lead for the content plan: a short page may still answer its question fully.
- **Fix:** Nothing for the client by itself. Look at whether each short page says enough for its topic.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). Crawls before extract schema 4 count words with script text included.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low
- **Overlaps:** check 4 (thin site) and check 14 (thin URL prefixes). This rule adds no finding of its own.

### ct-reading-level: Hard-to-read pages by the Flesch score (operator note)

- **Checks:** Flesch reading ease of each English page's main text (header, footer, nav and aside left out) with 100 words or more: under 60 is listed. Pages in other languages are not measured.
- **Why it matters:** A lead for the copy: long sentences and long words are harder to read.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). The formula and its syllable count are English; lists and headings without full stops read as one long sentence.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-keyword-repetition: One word used very often on a page (operator note)

- **Checks:** English pages with 200 words or more whose most used word (stop words left out) is 5% or more of the main text's words.
- **Why it matters:** A lead: heavy repetition reads badly; it is also how keyword stuffing looks.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). A brand or product name repeats naturally.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-link-density: Articles with many links for their length (operator note)

- **Checks:** Article pages (Article, NewsArticle or BlogPosting markup): links in the page body (not header, footer or menu) per 100 visible words; 10 or more is listed.
- **Why it matters:** A lead: a text that is mostly links reads like a link list.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). Roundup and resource posts link a lot on purpose.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-duplicate-ids: Pages that use one id twice (operator note)

- **Checks:** id attributes used by more than one element on a page. Other broken markup (wrong nesting, unclosed elements) is repaired by our parser and is not measured.
- **Why it matters:** A duplicate id breaks in-page links, labels and scripts that look the element up; browsers and Google repair the page and read it.
- **Fix:** Nothing for the client by itself; fix with the developer when forms or anchors misbehave.
- **Can be wrong when:** Operator only: themes often repeat ids in mobile and desktop menus with no effect on search.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-heading-skip: Headings that skip a level (operator note)

- **Checks:** Pages whose headings go down more than one level at a time (an H2 followed by an H4).
- **Why it matters:** Screen readers use heading levels to outline a page. Google has said heading order is not a ranking matter.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only: themes use H4-H6 for widget titles on most sites.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-heading-short-or-long: Very short or very long headings (operator note)

- **Checks:** H1-H6 texts under 10 or over 70 characters (our own lines, no rule of any search engine); empty headings are not counted.
- **Why it matters:** A lead for the copy only.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-heading-repeated: The same heading twice on one page (operator note)

- **Checks:** Pages where two headings (any level) carry the same text, case ignored.
- **Why it matters:** A lead: repeated headings can mean a block printed twice.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only: mobile and desktop versions of one block repeat their headings on purpose.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-text-html-ratio: Little visible text for the size of the code (operator note)

- **Checks:** Visible text characters as a share of the page's HTML size; under 10% is listed.
- **Why it matters:** A lead: heavy code around little text can mean inline scripts or builder markup worth trimming.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). Modern themes and builders sit far under 10% with no effect on search.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-title-equals-h1: Title and H1 with the same text (operator note)

- **Checks:** Pages whose title is the same text as their first H1 (case and spacing ignored).
- **Why it matters:** Google has said the title and the H1 may be the same; listed only as a copy lead.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only: not a problem in search.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-duplicate-near: Pages with nearly the same text (operator note)

- **Checks:** Indexable pages that name themselves as the main version whose main-text fingerprints (64-bit simhash of 3-word runs, header and footer left out) differ in 3 bits or fewer, exact copies left out.
- **Why it matters:** A lead: near copies (city pages with only the town name changed) compete with each other.
- **Fix:** Nothing for the client by itself; read the pairs before saying anything.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). The 3-bit similarity cut is our own. Short pages look alike easily.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-hidden-text: Text hidden with an inline style (operator note)

- **Checks:** Blocks of 80 characters or more hidden by an inline style (display:none, visibility:hidden, font-size:0, a large negative text-indent, opacity:0), not inside menus, dialogs or screen-reader text.
- **Why it matters:** Tabs and hidden copy are allowed. Listed only so the operator can tell a tab from text hidden to deceive.
- **Fix:** Nothing for the client.
- **Can be wrong when:** Operator only, never a finding. Tabs, accordions and sliders hide text on purpose. Hiding by a stylesheet class is not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ct-thin-vs-site: Pages far shorter than the site's other pages of their kind (operator note)

- **Checks:** Indexable pages with under half the median word count of the crawled pages of the same kind (article, product or other markup); a kind with fewer than 4 pages is not compared.
- **Why it matters:** A lead: a page much shorter than its siblings may be unfinished.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). Category and tag pages are left out.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low
- **Overlaps:** check 14 (thin URL prefixes). This rule adds no finding of its own.

### ct-title-template: Titles that leave out the site's usual ending (operator note)

- **Checks:** The ending after the last | - – — : separator that 60% or more of the crawled titles share (4 titles or more); titles without it are listed. A title that is only the brand passes.
- **Why it matters:** A lead: a page missing the brand ending was often written by hand or by another plugin.
- **Fix:** Nothing for the client by itself.
- **Can be wrong when:** Operator only (no search engine publishes a length, count or ratio for this). The 60% is a convention. Home pages often put the brand first.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

## Links (26 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `lk-broken-internal` | Pages that link to addresses on this site that do not exist | client | high | yes |
| `lk-external-dead` | Links to other websites' pages that are gone | client | low | no |
| `lk-no-internal-links` | Pages with no link to any other page of the site | client | medium | no |
| `lk-http-link-on-https` | Secure pages that link to http:// addresses of the same site | client | medium | no |
| `lk-invalid-href` | Links whose address cannot be followed | client | medium | no |
| `lk-contact-link-format` | Email and phone links that do not work | client | medium | no |
| `lk-link-to-redirect` | Links to addresses that redirect | client | medium | yes |
| `lk-link-to-slash-or-host-redirect` | Links, sitemap entries and canonicals that redirect only to add or remove a slash or www | client | medium | no |
| `lk-localhost` | Links to a developer's own computer | client | medium | yes |
| `lk-local-file-ref` | Links and images that point at a file on someone's computer | client | medium | no |
| `lk-broken-fragment` | Jump links to a spot on the page that does not exist | client | low | no |
| `lk-onclick-navigation` | Pages reached only through click handlers, not plain links | client | medium | no |
| `lk-non-http-link` | Links that use another protocol than the web | client | low | no |
| `lk-inbound-all-nofollow` | Pages whose every internal link carries nofollow or sponsored | client | medium | no |
| `lk-inbound-no-equity` | Pages linked only from pages that name another page as their main version | client | low | no |
| `lk-inbound-generic-anchor` | Pages every link calls 'click here' or 'read more' | client | low | no |
| `lk-nofollow-internal` | Internal links that carry nofollow or sponsored | client | low | no |
| `lk-paid-link-unmarked` | Links to other sites that look paid but are not marked | operator | low | no |
| `lk-generic-anchor` | Links with generic text ('click here', 'read more') | operator | low | no |
| `lk-click-depth` | Pages more than 3 clicks from the home page | operator | low | no |
| `lk-many-external-links` | Pages with more than 100 links to other sites | operator | low | no |
| `lk-too-many-links` | Pages with more than 100 links | operator | low | no |
| `lk-href-whitespace` | Link addresses with spaces before or after them | operator | low | no |
| `lk-inbound-mixed-follow` | Pages linked both with and without nofollow | operator | low | no |
| `lk-single-inbound` | Pages with one followed internal link | operator | low | no |
| `lk-inbound-nav-only` | Pages linked only from the menu, header or footer | operator | low | no |

Pages no crawled page links to: see `cr-sitemap-only-pages`. It lists sitemap pages no crawled page links to (hack-scan.py's live orphan list is the finding); pages with one inbound link are lk-single-inbound (operator).

### lk-broken-internal: Pages that link to addresses on this site that do not exist

- **Checks:** Every link on every crawled page to an address on this site that the crawl also fetched: an answer of 404, 410 or 500 and above is broken. 401, 403, 405, 406, 429 and no answer are refusals of our checker and are not counted; targets the crawl did not fetch are not judged.
- **Why it matters:** A visitor who clicks lands on an error page, and Google spends its visits on addresses that lead nowhere.
- **Fix:** Change each link to the page's current address, or remove it.
- **Can be wrong when:** A server that failed once under our crawl may answer on a second try; the existing finding re-checks every target live before it ships. Cloudflare's email-protection links (/cdn-cgi/l/email-protection) answer 404 to crawlers and work in browsers: skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** build-crawl-report.js broken internal links (every non-200 target, grouped by target, re-checked live) and the checks-to-findings.py broken-link finding. This rule adds no finding of its own.
- **Finding title:** "{n} pages link to addresses on your site that do not exist"

### lk-external-dead: Links to other websites' pages that are gone

- **Checks:** External links the crawl checked (one request per address, redirects followed): 404 or 410 is gone; 500 and above is a warning. 401, 403, 405, 429, 999 and no answer are refusals and are not counted.
- **Why it matters:** Visitors who follow the link land on an error, and a page full of dead links looks neglected.
- **Fix:** Point each link at the page's new address, or remove it.
- **Can be wrong when:** Not measured unless the crawl checked external links (CHECK_EXTERNAL=1). A site that answers a quick check with 404 but shows the page to a browser is possible; open the address before reporting it.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages link to pages on other websites that are gone"

### lk-no-internal-links: Pages with no link to any other page of the site

- **Checks:** Indexable HTML pages whose code holds no <a href> link to another page of this site (links to the page itself do not count). A page that is a JavaScript app shell (no <a> at all, a script, 50 words or fewer) is a warning with its own count: its links are built in the browser. The shells are listed only when no other page fails, otherwise counted in the note.
- **Why it matters:** A page with no links is a dead end: visitors have nowhere to go next, and Google finds and weighs pages through links.
- **Fix:** Add the site menu, breadcrumbs or links to related pages to these pages.
- **Can be wrong when:** Links built by JavaScript after the page loads are not in the code we read: app-shell pages are judged one by one and only warn, and so do pages the audit's browser render (render.json) shows with site links their code lacks. Login, cart and search pages are skipped, and so are ?utm copies whose canonical names the clean page.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have no link to any other page of your site"

### lk-http-link-on-https: Secure pages that link to http:// addresses of the same site

- **Checks:** Links on https:// pages written with http:// to this site (a problem: every click and every Google visit goes through a redirect, or lands on the insecure page). Links with http:// to other sites are counted apart as warnings: listed only when no page links to this site's own http:// addresses, otherwise counted in the note. Addresses with no real host (http://Retrieving%20data...) are broken addresses, the invalid-link rule's.
- **Why it matters:** Browsers mark http:// pages as not secure, and each internal http:// link costs a redirect.
- **Fix:** Write the links with https:// (or as a path starting with /).
- **Can be wrong when:** Pages served on http:// are not judged. An external site that has no https version can only be linked with http://; those are warnings and never in the finding.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} secure pages link to insecure http:// addresses of your own site"

### lk-invalid-href: Links whose address cannot be followed

- **Checks:** <a href> values a browser or Google cannot follow as written: an address that starts with http but has no site in it (http//x, http:/x, https:x) is a problem; an empty href or a javascript: href (usually a menu or pop-up button) is a warning.
- **Why it matters:** A broken address in a link goes nowhere for visitors and Google; javascript: links are skipped by Google's crawler.
- **Fix:** Write the full address (https://...) or a path starting with /; make buttons <button> elements.
- **Can be wrong when:** Check 10 (malformed hrefs on a live sample) covers '#http...' and 'www.' links without https://; this rule leaves those to it. javascript: buttons that open a menu are no fault, so they only warn.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have links whose address is broken"

### lk-contact-link-format: Email and phone links that do not work

- **Checks:** Every mailto: and tel: link: an email address that is not an address (no @, no domain, spaces) is a problem; a tel: number with no digits, letters, or fewer than 3 or more than 15 digits (the international maximum) is a warning. A mailto: with no address but a subject (a share link) is fine.
- **Why it matters:** Tapping a broken email or phone link does nothing, so a visitor who wanted to reach you gives up.
- **Fix:** Write mailto:name@example.com and tel:+15125550100 (digits, with the country code).
- **Can be wrong when:** Check 9 (contact integrity, live sample) judges phone numbers further (area codes, numbers shown but not linked); phone problems here are warnings so they do not ship twice.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have email links that do not work"

### lk-link-to-redirect: Links to addresses that redirect

- **Checks:** Links on crawled pages to addresses on this site that the crawl saw redirect: one hop is a warning, two or more hops (a chain) a problem. A redirect that only adds or removes a trailing slash or www is lk-link-to-slash-or-host-redirect's.
- **Why it matters:** Every click and every Google visit pays an extra round trip, and a chain may be cut short.
- **Fix:** Change each link to the final address.
- **Can be wrong when:** Login, account, cart and search addresses, and redirects that hand over to another site, are by design and left out. Language redirects that depend on the visitor are counted; read the target.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 15 (internal links pointing at redirects, the template-wide pattern) and check 6 (links to the other www form). This rule adds no finding of its own.
- **Finding title:** "{n} pages link into chains of redirects"

### lk-link-to-slash-or-host-redirect: Links, sitemap entries and canonicals that redirect only to add or remove a slash or www

- **Checks:** Internal links, sitemap entries and canonical tags that point at an address the server answers with a real redirect (301, 302, 307 or 308) that only adds or removes a trailing slash or www. Only redirects the crawl received count; two spellings the crawler treats as one address without any request are not counted. One item per redirecting address, with the number of pages linking to it. A problem when a sitemap entry or a canonical tag points at it, or when it is linked 10 or more times (a menu or footer link); otherwise a warning.
- **Why it matters:** These links point at a form of the address that the server redirects. Search and AI crawlers keep requesting the redirecting form, so many of their visits are spent on redirects instead of your pages.
- **Fix:** Change links, the sitemap and canonical tags to the exact address the server answers with (same trailing slash, same www form, https).
- **Can be wrong when:** A campaign or tracking address that redirects to the clean page on purpose is fine when the site's own pages do not link it. Login, cart and account addresses are left out. A host-only link item is left to check 6 (links to the other www form) when that check measured.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "{n} addresses your pages, sitemap or canonical tags point at redirect just to add or remove a slash or www"

### lk-localhost: Links to a developer's own computer

- **Checks:** Links to localhost, 127.0.0.1, 0.0.0.0, ::1, .local and .test hosts, or to this site on a development port (:3000, :8080, :5173 ...).
- **Why it matters:** These addresses only work on the developer's machine: visitors and Google get an error.
- **Fix:** Replace them with the live site's address (or a path starting with /).
- **Can be wrong when:** Staging subdomains of the site are left to check 10.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 10 (malformed hrefs: loopback, test and staging hosts, on a live sample). This rule adds no finding of its own.
- **Finding title:** "{n} pages link to a developer's own computer"

### lk-local-file-ref: Links and images that point at a file on someone's computer

- **Checks:** href, src, srcset, poster and data-src values that name a file on a computer: file:, a drive letter (C:\ or C:/), /Users/<name>/Desktop, Documents or Downloads, /home/<name>/... or a web server's folder.
- **Why it matters:** The file exists only on that computer: visitors see a broken link or a missing image.
- **Fix:** Upload the file to the site and use its web address.
- **Can be wrong when:** A site whose own pages live under /Users/<name>/Documents/ would match; such paths are rare and the note shows the value.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages point at files on someone's computer"

### lk-broken-fragment: Jump links to a spot on the page that does not exist

- **Checks:** Links to a #name on the same page where no element carries that id (or <a name>). '#', '#top', '#!...', '#/...' and fragments holding = or & are not judged.
- **Why it matters:** The click does nothing, and Google cannot use the jump link for the page's sections.
- **Fix:** Give the target element the matching id, or correct the link.
- **Can be wrong when:** Ids added by JavaScript (tabs, accordions, sliders) are not in the code we read. A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### lk-onclick-navigation: Pages reached only through click handlers, not plain links

- **Checks:** Pages of this site that no crawled page links to with a normal <a href>, reached only through a click control: an element whose onclick sends the browser to the address (location.href = ..., window.open(...)) and has no working href, or an address held for a script in data-href, data-url, data-link or a button's value. Only addresses that can be pages count (files such as images, PDFs, scripts or JSON, and CMS, API or CDN endpoints, are left out). Graded by the carrier: an onclick on a button, input, p or li, or an address only in data-href, data-url, data-link or a button value, is a problem; an onclick on a span, div, td, an a without a real href or another element is a warning. A script click to a page that is also linked normally, or to another site, is not listed.
- **Why it matters:** Search engines do not click. Google fetches an address written in an onclick on some elements (span, div, td, an a without href) but never on a button, input, p or li, and no crawler fetches an address held only in data-href, data-url or a button value. Crawlers that do not run scripts, some AI crawlers among them, fetch none of them.
- **Fix:** Make each such control an ordinary link (<a href="/page">), or add an ordinary link to the same page in the menu or the page text; keep onclick for behaviour.
- **Can be wrong when:** On a capped crawl the normal link may sit on a page the crawl did not reach: such items are warnings. A value attribute holding a site address that is not navigation (a form default) can be listed: read the element. Login, cart and account addresses are meant to stay out of search and are left out. The crawl keeps the first 10 onclick controls of a page (the note says when a page had more). The grading by element follows what Google fetches today and can change. Not measured on crawls made before extract schema 9 (they did not record data-href, data-url or button values).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages reach other pages only through click handlers, not plain links"

### lk-non-http-link: Links that use another protocol than the web

- **Checks:** <a href> values with a protocol other than http, https, tel, mailto or javascript: ftp:, data:, intent:, chrome:, about: and the like. App links that are normal on business sites (sms:, whatsapp:, skype:, geo:, maps:, webcal: ...) and file: (the local-file rule's) are not counted.
- **Why it matters:** Browsers hand these to another program or refuse them; Google cannot follow them.
- **Fix:** Link to a web address, unless the other protocol is what you want.
- **Can be wrong when:** Some are deliberate (an ftp download). A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### lk-inbound-all-nofollow: Pages whose every internal link carries nofollow or sponsored

- **Checks:** Indexable pages (not the home page, not login, cart or search) that other crawled pages link to, where every one of those links carries rel=nofollow, or rel=sponsored on a link to a page of this site (rel=sponsored on affiliate and paid links that leave the site, such as /out/ or /go/ addresses, and rel=ugc are not counted).
- **Why it matters:** Google does not follow internal links marked nofollow or sponsored, and some AI crawlers skip nofollow links, so the page gets no help from the rest of the site and may not be found at all.
- **Fix:** Remove rel=nofollow from links to pages you want found, and rel=sponsored where it sits on a plain link between your own pages. Keep rel=sponsored on affiliate and paid links: it is the right mark there.
- **Can be wrong when:** Not measured on a capped crawl: a followed link may sit on a page we did not reach. Pages no crawled page links to are the sitemap-only rule's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are linked from your site only with nofollow or sponsored links"

### lk-inbound-no-equity: Pages linked only from pages that name another page as their main version

- **Checks:** Indexable pages whose every followed internal link comes from pages whose canonical names a different address (copies). Pages whose links are all nofollow are the rule above's.
- **Why it matters:** Google keeps the main versions and visits the copies less, so these pages depend on links Google rarely reads.
- **Fix:** Link to these pages from main-version pages (menus, hub pages, related posts).
- **Can be wrong when:** Not measured on a capped crawl. A warning: Google may still follow links on copies.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### lk-inbound-generic-anchor: Pages every link calls 'click here' or 'read more'

- **Checks:** Indexable pages whose every followed internal link has generic text ('click here', 'read more', 'learn more', 'here', one character) or no text at all (an image link without alt text).
- **Why it matters:** Link text tells Google what the linked page is about; when every link says 'read more', it learns nothing.
- **Fix:** Make at least one link to each page say what the page is (for example 'roof repair prices').
- **Can be wrong when:** Not measured on a capped crawl or before extract schema 5 (image link alt text). A warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### lk-nofollow-internal: Internal links that carry nofollow or sponsored

- **Checks:** Links to pages of this site with rel=nofollow, or with rel=sponsored when the target is a page of this site (rel=sponsored on affiliate and paid links that leave the site through /out/, /go/, /recommends/, /refer/, /aff/ or /link/ addresses or a redirect to another site is the right mark and is not counted; rel=ugc is not counted). Links to login, account, cart, checkout, comment, forum, user and review addresses are left out (nofollow is normal there).
- **Why it matters:** Google does not follow your own links marked nofollow or sponsored, and some AI crawlers skip nofollow links, so pages linked only that way may never be crawled.
- **Fix:** Remove rel=nofollow from links to your own pages, and rel=sponsored where it sits on a plain link between your own pages. Keep rel=sponsored on affiliate and paid links: it is the right mark there.
- **Can be wrong when:** A warning; a whole page left without followed links is lk-inbound-all-nofollow.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### lk-paid-link-unmarked: Links to other sites that look paid but are not marked

- **Checks:** External links whose text says sponsor(ed), advertisement, paid link/post/partner or affiliate link and whose rel has neither sponsored nor nofollow. (nofollow on internal links is lk-nofollow-internal.)
- **Why it matters:** Google asks for rel=sponsored on paid links.
- **Fix:** Add rel="sponsored" to paid links.
- **Can be wrong when:** Operator only: a word in the link text does not prove the link was paid for.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-generic-anchor: Links with generic text ('click here', 'read more')

- **Checks:** Internal links whose text is a generic phrase ('click here', 'read more', 'learn more', 'here').
- **Why it matters:** Descriptive link text helps visitors and Google understand the target.
- **Fix:** Say what the linked page is in the link text.
- **Can be wrong when:** Operator only: 'Read more' under a post title is normal and fires on most blogs; the client rule is lk-inbound-generic-anchor (a page that EVERY link describes generically). Pager numbers (1, 2, 3) are not counted.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-click-depth: Pages more than 3 clicks from the home page

- **Checks:** Shortest path from the home page through <a href> links of crawled pages (redirects followed): more than 3 clicks is listed. Pages no path reaches are the sitemap-only rule's.
- **Why it matters:** Deep pages are found and revisited later.
- **Fix:** Link important pages from the menu, hub pages or the home page.
- **Can be wrong when:** Operator only: the 3-click line is a convention, not a search engine's limit. Not measured on a capped crawl.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-many-external-links: Pages with more than 100 links to other sites

- **Checks:** Pages with more than 100 external <a href> links.
- **Why it matters:** A page made mostly of outgoing links can look like a link list.
- **Fix:** Keep the links that help the visitor.
- **Can be wrong when:** Operator only: the line of 100 is a convention, not a limit; directories and resource pages are made of links on purpose.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-too-many-links: Pages with more than 100 links

- **Checks:** All <a href> links on the page (internal and external): more than 100 is a warning, more than 300 a problem in the operator file.
- **Why it matters:** Very long link lists dilute what each link passes on and are hard to use.
- **Fix:** Trim menus and footers to the links visitors use.
- **Can be wrong when:** Operator only: the lines of 100 and 300 are conventions; Google has no link limit.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-href-whitespace: Link addresses with spaces before or after them

- **Checks:** <a href> values with leading or trailing spaces.
- **Why it matters:** Untidy code; browsers and Google strip the spaces and follow the link.
- **Fix:** Trim the spaces in the template.
- **Can be wrong when:** Operator only: browsers trim the spaces, so the link works.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-inbound-mixed-follow: Pages linked both with and without nofollow

- **Checks:** Indexable pages that some crawled pages link to normally and others with rel=nofollow.
- **Why it matters:** Mixed signals usually mean a template adds nofollow by accident.
- **Fix:** Decide whether links to the page should be nofollow and apply it everywhere.
- **Can be wrong when:** Operator only: a followed link is enough for Google. Not measured on a capped crawl.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-single-inbound: Pages with one followed internal link

- **Checks:** Indexable pages (not the home page) that exactly one crawled page links to with a followed link.
- **Why it matters:** One link is a thin path in; if it goes, the page is orphaned.
- **Fix:** Link the page from a second relevant page.
- **Can be wrong when:** Operator only: 'one link' is a lead, not a limit. interlink-map.py lists weak pages (1-2 links) in linkmap.html. Not measured on a capped crawl.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### lk-inbound-nav-only: Pages linked only from the menu, header or footer

- **Checks:** Indexable pages whose every internal link sits in the site header, footer or menu (the pos the crawl recorded per link), none in page text.
- **Why it matters:** Links in page text tell Google more about a page than menu links repeated on every page.
- **Fix:** Link the page from the text of a related page.
- **Can be wrong when:** Operator only: advice, not a fault; interlink-map.py shows menu and in-text links apart. Not measured on a capped crawl or on crawls that did not record where a link sits.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## Images (15 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `im-alt-missing` | Images with no alt attribute | client | low | yes |
| `im-alt-generic` | Alt text that says nothing about the image | client | low | no |
| `im-broken` | Pages that show images that do not load | client | medium | no |
| `im-refused-without-referer` | Pages whose own images were refused (401 or 403) | operator | high | no |
| `im-picture-no-img` | <picture> elements with no <img> inside | client | medium | no |
| `im-no-dimensions` | Images without width and height attributes | operator | low | no |
| `im-lazy-below-fold` | Images after the first three that load straight away | operator | low | no |
| `im-legacy-format` | Images in older formats (JPEG, PNG, GIF) | operator | low | no |
| `im-file-size` | Image files over 200 KB | operator | low | no |
| `im-no-srcset` | Large images with one size for every screen | operator | low | no |
| `im-figure-no-caption` | <figure> elements without a caption | operator | low | no |
| `im-filename-generic` | Image files with camera or random names | operator | low | no |
| `im-inline-svg-large` | Inline SVG drawings over 5 KB | operator | low | no |
| `im-alt-long` | Alt texts over 125 characters | operator | low | no |
| `im-css-background-images` | Images set as inline CSS backgrounds | operator | low | no |

### im-alt-missing: Images with no alt attribute

- **Checks:** Content images (tracking pixels and lazy-load stubs left out) with no alt attribute at all. alt="" marks a decorative image and is correct.
- **Why it matters:** Alt text is how Google and screen readers know what an image shows; image search depends on it.
- **Fix:** Add a short alt text that says what each image shows (alt="" for decoration).
- **Can be wrong when:** Images inserted by JavaScript are not counted.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** build-crawl-report.js finding 'images missing alt text' (same count per page). This rule adds no finding of its own.
- **Finding title:** "{n} pages have images with no alt text"

### im-alt-generic: Alt text that says nothing about the image

- **Checks:** Alt texts that are only a generic word ('image', 'photo', 'untitled', 'placeholder' ...) or a file name (IMG_1234, photo.jpg).
- **Why it matters:** Such alt text tells Google and screen-reader users nothing.
- **Fix:** Describe what the image shows.
- **Can be wrong when:** A warning. Length is not judged here; empty alt marks decoration and is correct.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### im-broken: Pages that show images that do not load

- **Checks:** Images on this site's pages whose address answered 404 or 410 (a problem) or 500 and above (a warning), from image addresses the crawl fetched and from the capped image check (full-extract.py --check-images, most used images first). 401, 403, 405, 429 and no answer are not counted: they are refusals, not missing images. The share is of the pages whose images were checked.
- **Why it matters:** Visitors see a broken-image box, and Google drops the image from image search.
- **Fix:** Upload the missing image again or change the page to an image that exists.
- **Can be wrong when:** Not measured when no image address was checked (the check is off unless CHECK_IMAGES=N). Images on other hosts (a CDN) are not checked. A CDN that refuses HEAD answers 405: not counted.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages show images that do not load"

### im-refused-without-referer: Pages whose own images were refused (401 or 403)

- **Checks:** Images on this site's own host whose address answered 401 or 403 to the image check or the crawl, which send no Referer header. Each page that shows such an image is a warning.
- **Why it matters:** Hotlink protection that serves images only to requests from the site's own pages also refuses Google's image crawler, which sends no Referer, so the images cannot appear in image search.
- **Fix:** Set the hotlink protection to allow requests with no referrer (most hosts and CDNs have this option), or turn it off; then request one listed image with no Referer and confirm it answers 200.
- **Can be wrong when:** Operator only: the audit did not repeat the request with a Referer, so a firewall that refuses the audit's address for every request looks the same. Not measured when no image address was checked (the check is off unless CHECK_IMAGES=N).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** high

### im-picture-no-img: <picture> elements with no <img> inside

- **Checks:** <picture> elements that hold <source> lines but no <img>.
- **Why it matters:** Without the <img>, browsers show nothing at all and Google sees no image.
- **Fix:** Put an <img src alt> as the last element inside every <picture>.
- **Can be wrong when:** A <picture> filled in by JavaScript later is not seen by Google either.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have image blocks that show nothing"

### im-no-dimensions: Images without width and height attributes

- **Checks:** Content images missing a width or a height attribute.
- **Why it matters:** The browser cannot reserve space before the image loads, so the page may jump (layout shift).
- **Fix:** Add width and height (the image's own size) to each <img>.
- **Can be wrong when:** Operator only: CSS (aspect-ratio, fixed boxes) prevents the shift without the attributes; the measured layout shift belongs to the Performance rules.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-lazy-below-fold: Images after the first three that load straight away

- **Checks:** Content images after the first three on the page with no loading=lazy (or lazy-load library attribute).
- **Why it matters:** Loading every image at once slows the first view on phones.
- **Fix:** Add loading="lazy" to images below the first screen (never to the first, main image).
- **Can be wrong when:** Operator only: 'the first three are above the fold' is a guess.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-legacy-format: Images in older formats (JPEG, PNG, GIF)

- **Checks:** Content images whose address ends in .jpg, .jpeg, .png, .gif or .bmp and that are not inside a <picture> (which may offer a WebP or AVIF version).
- **Why it matters:** WebP and AVIF files are usually smaller for the same picture.
- **Fix:** Serve WebP or AVIF versions (most image plugins and CDNs do it automatically).
- **Can be wrong when:** Operator only: a format is no fault; many CDNs send WebP under a .jpg address. The real saving is measured by Lighthouse (perf-audit.sh).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-file-size: Image files over 200 KB

- **Checks:** Image files whose size is known (Content-Length of an image the crawl fetched or the image check read): over 200 KB is listed with the pages that show it.
- **Why it matters:** Large image files slow pages down, most of all on phones.
- **Fix:** Resize and compress the image (or serve WebP/AVIF).
- **Can be wrong when:** Operator only: 200 KB is a convention, not a limit. Not measured when no image size is known.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-no-srcset: Large images with one size for every screen

- **Checks:** Content images with no srcset, not inside a <picture>, whose width or height attribute is 300 or more (or not set).
- **Why it matters:** Phones download the full desktop image.
- **Fix:** Offer several sizes with srcset and sizes (most CMSs do it for uploaded images).
- **Can be wrong when:** Operator only: the 300-pixel line is a guess; SVG and small icons need no srcset.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-figure-no-caption: <figure> elements without a caption

- **Checks:** <figure> elements with no <figcaption>.
- **Why it matters:** A caption is text Google reads next to the image.
- **Fix:** Add a <figcaption> where a caption helps the reader.
- **Can be wrong when:** Operator only: many themes wrap every image (and quotes) in <figure>; a caption is optional.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-filename-generic: Image files with camera or random names

- **Checks:** Content image file names such as IMG_1234.jpg, DSC0001.jpg, image.png, screenshot..., a number or a hash.
- **Why it matters:** A descriptive file name is one more hint for image search.
- **Fix:** Name new image files after what they show (red-metal-roof.jpg).
- **Can be wrong when:** Operator only: the fix means renaming files that already work; CDNs and CMSs often rename files to hashes on purpose.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-inline-svg-large: Inline SVG drawings over 5 KB

- **Checks:** <svg> drawings written into the page's code that are over 5 KB of markup.
- **Why it matters:** Inline drawings are downloaded again with every page instead of once.
- **Fix:** Move large drawings into .svg files.
- **Can be wrong when:** Operator only: the 5 KB line is a convention, not a limit.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-alt-long: Alt texts over 125 characters

- **Checks:** Alt texts over 125 characters (a warning) or over 250 (a problem in the operator file).
- **Why it matters:** Screen readers read long alt text in full; a sentence is usually enough.
- **Fix:** Shorten the alt text to what the image shows.
- **Can be wrong when:** Operator only: no search engine publishes an alt-text length.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### im-css-background-images: Images set as inline CSS backgrounds

- **Checks:** Elements whose inline style sets a background image: 2 to 5 on a page is a warning, more than 5 a problem in the operator file. Backgrounds set in stylesheets are not seen.
- **Why it matters:** Google does not index CSS background images as images.
- **Fix:** Use <img> with alt text for images that carry content.
- **Can be wrong when:** Operator only: the counts are conventions; decorative backgrounds are fine as CSS.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## URL Structure (13 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `ur-double-slash` | Pages served at an address with a double slash (//) in the path | client | medium | no |
| `ur-repeated-segment` | Pages served at an address that repeats a folder (/blog/blog/) | client | medium | no |
| `ur-session-id` | Pages reached at addresses that carry a session id | client | high | no |
| `ur-tracking-params` | The site's own links carry tracking codes (utm_, gclid ...) | client | medium | no |
| `ur-internal-search-indexable` | Search-result pages of the site open to Google | client | medium | yes |
| `ur-slug-not-descriptive` | Page addresses without words (/p=123, /node/45, a number or a code) | operator | low | no |
| `ur-stop-words` | Page addresses made mostly of small words (the, of, and) | operator | low | no |
| `ur-uppercase` | Page addresses with capital letters | operator | low | no |
| `ur-underscores` | Page addresses with underscores | operator | low | no |
| `ur-spaces` | Page addresses with spaces (%20) | operator | low | no |
| `ur-non-ascii` | Page addresses with non-English letters | operator | low | no |
| `ur-long` | Page addresses over 75 characters | operator | low | no |
| `ur-many-parameters` | Addresses with many or repeated parameters | operator | low | no |

The same page on http:// and https://: see `co-canonical-scheme-mismatch`. It compares the canonical's protocol with the page's (checks 2 and 2b ship the findings).

### ur-double-slash: Pages served at an address with a double slash (//) in the path

- **Checks:** HTML pages that answered 200 at an address whose path holds '//' (not the https:// part).
- **Why it matters:** /a//b and /a/b are two addresses for one page: a copy for Google, usually made by a template that glues two slashes together.
- **Fix:** Fix the template or link that writes '//', and redirect (301) the double-slash form to the clean one.
- **Can be wrong when:** A page whose canonical names the clean address is a warning: Google is told which one to keep.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages answer at addresses with a double slash, copies of themselves"

### ur-repeated-segment: Pages served at an address that repeats a folder (/blog/blog/)

- **Checks:** HTML pages that answered 200 at an address with the same path part twice in a row (case ignored).
- **Why it matters:** A repeated folder is almost always a relative link resolved against the wrong folder; each click can add another one, an endless set of copies.
- **Fix:** Write the links from the site root (/blog/post) and redirect (301) the repeated form.
- **Can be wrong when:** A real slug that repeats its folder name (/tag/tag/) is possible: read the address. A page whose canonical names another address is a warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages answer at addresses that repeat a folder"

### ur-session-id: Pages reached at addresses that carry a session id

- **Checks:** Crawled HTML pages whose address holds a session id (PHPSESSID, jsessionid, sessionid, sid with a long random value, CFID/CFTOKEN, zenid, osCsid).
- **Why it matters:** Every visit gets a new address for the same page: endless copies for Google, and a shared link can hand over a visitor's session.
- **Fix:** Keep sessions in cookies; stop the site from writing session ids into links.
- **Can be wrong when:** A short 'sid' value (a store or section number) is not counted.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages are reachable at addresses that carry session ids"

### ur-tracking-params: The site's own links carry tracking codes (utm_, gclid ...)

- **Checks:** Links on crawled pages to this site whose address holds tracking codes (utm_source, gclid, fbclid, _hsenc ...). A problem when the tracked address does not name the clean address as its canonical (a copy Google can index); a warning when it does, or when the crawl did not fetch it.
- **Why it matters:** Each tracking code makes a new address for the same page, and clicks on your own links overwrite where the visitor really came from in your analytics.
- **Fix:** Link to the clean address; keep tracking codes for links on other sites, emails and ads.
- **Can be wrong when:** Campaign landing pages linked from the site on purpose are possible; the canonical case is only a warning.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages link to your own pages with tracking codes in the address"

### ur-internal-search-indexable: Search-result pages of the site open to Google

- **Checks:** Crawled HTML pages whose address is a site search (?s=, ?q=, ?search=, /search?...) that carry no noindex, are not blocked in robots.txt and name themselves as the main version.
- **Why it matters:** Search results are endless thin copies of other pages; Google asks sites to keep them out of its index.
- **Fix:** Add noindex to search-result pages (or block the search path in robots.txt).
- **Can be wrong when:** A page that uses q= for something else (a product filter) can match; read the address.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** trap-scan.py (search, filter and pager traps, tested live) and tc-get-form-results-indexable. This rule adds no finding of its own.
- **Finding title:** "{n} search-result pages of your site are open to Google"

### ur-slug-not-descriptive: Page addresses without words (/p=123, /node/45, a number or a code)

- **Checks:** Indexable pages whose last path part is only a number, an id (p-123, node/45), a long hex code or a default name (untitled, new-page, copy-of, sample-page), or whose address is ?p=123 / ?page_id=.
- **Why it matters:** Words in the address tell visitors and Google what the page is about.
- **Fix:** Give new pages a short address made of words; change old ones only with a 301 redirect.
- **Can be wrong when:** Operator only: the fix means renaming live addresses. Check 22 already reports slugs that describe a different page.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-stop-words: Page addresses made mostly of small words (the, of, and)

- **Checks:** Indexable pages whose path words are more than 40% stop words (a, the, of, and, to ...), with 3 words or more.
- **Why it matters:** Short addresses of the words that matter are easier to read and share.
- **Fix:** Leave the small words out of new addresses.
- **Can be wrong when:** Operator only: renaming live addresses, and 40% is a convention, not a limit.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-uppercase: Page addresses with capital letters

- **Checks:** Indexable pages whose path holds capital letters (percent codes like %2F aside).
- **Why it matters:** Addresses are case-sensitive: /About and /about can become two pages.
- **Fix:** Use lower case for new addresses; change old ones only with a 301 redirect.
- **Can be wrong when:** Operator only: renaming live addresses. The real fault, a page answering in two letter cases, is rd-case-variant-served; tc-url-format (operator only too) lists capitals, underscores and spaces together.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-underscores: Page addresses with underscores

- **Checks:** Indexable pages whose path holds an underscore.
- **Why it matters:** Google reads hyphens as word breaks; underscores join words.
- **Fix:** Use hyphens in new addresses.
- **Can be wrong when:** Operator only: renaming live addresses works against them.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-spaces: Page addresses with spaces (%20)

- **Checks:** Indexable pages whose path holds a space (written as %20).
- **Why it matters:** Spaces become %20 in shared links and break when a link is copied by hand.
- **Fix:** Use hyphens in new addresses.
- **Can be wrong when:** Operator only: renaming live addresses. A link with a raw space that fails is a broken-link finding.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-non-ascii: Page addresses with non-English letters

- **Checks:** Indexable pages whose path, decoded, holds letters outside plain ASCII (é, ü, ñ, Cyrillic ...).
- **Why it matters:** Such addresses turn into long %-codes when copied.
- **Fix:** Nothing for working pages; transliterate new addresses if you prefer plain letters.
- **Can be wrong when:** Operator only: Google reads UTF-8 addresses and sites in other languages use them on purpose.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-long: Page addresses over 75 characters

- **Checks:** Full addresses (https:// and host included): over 75 characters is a warning, over 200 a problem in the operator file.
- **Why it matters:** Long addresses are cut off in search results and hard to share.
- **Fix:** Keep new addresses short.
- **Can be wrong when:** Operator only: the lines are conventions, not limits; renaming live addresses.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ur-many-parameters: Addresses with many or repeated parameters

- **Checks:** Crawled HTML pages whose address has 3 to 5 query parameters (a warning), more than 5, the same parameter twice, or a second '?' (problems in the operator file).
- **Why it matters:** Parameter combinations multiply addresses for one page.
- **Fix:** Fix the links that build these addresses; give filtered pages a canonical.
- **Can be wrong when:** Operator only: the counts are conventions, not limits. filter-url-scan.py and trap-scan.py test the real parameter traps.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## Security (25 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `sc-http-pages` | Pages served over an insecure http:// connection | client | high | no |
| `sc-http-no-redirect` | http:// addresses that do not move visitors to https:// | client | medium | yes |
| `sc-hsts-missing` | https pages without Strict-Transport-Security (HSTS) | client | low | yes |
| `sc-csp-missing` | Pages without a Content-Security-Policy | client | low | yes |
| `sc-frame-protection-missing` | Pages other sites can show inside a frame | client | low | yes |
| `sc-nosniff-missing` | Pages without X-Content-Type-Options: nosniff | client | low | yes |
| `sc-referrer-policy-missing` | Pages without a Referrer-Policy | client | low | yes |
| `sc-form-insecure-action` | Forms that send what visitors type to an http:// address | client | high | no |
| `sc-password-on-http` | Password fields on pages served over http:// | client | high | no |
| `sc-leaked-secret` | Access keys or passwords written in the page's code | client | high | no |
| `sc-tls-certificate` | Hosts whose security certificate browsers do not accept | client | high | no |
| `sc-tls-protocol` | Hosts that speak only outdated TLS versions | client | high | no |
| `sc-version-disclosure` | Headers that name the server software's version | operator | low | yes |
| `sc-permissions-policy-missing` | Pages without a Permissions-Policy | operator | low | no |
| `sc-coop-missing` | Pages without Cross-Origin-Opener-Policy | operator | low | no |
| `sc-csp-weak` | Content-Security-Policies that still let injected scripts run | operator | low | no |
| `sc-trusted-types-missing` | Policies without Trusted Types | operator | low | no |
| `sc-blank-target-opener` | Links to other sites that open a new tab without rel=noopener | operator | low | no |
| `sc-paste-blocked` | Fields that block pasting | operator | low | no |
| `sc-protocol-relative` | Addresses written without a protocol (//host/file) | operator | low | no |
| `sc-cookie-flags` | Cookies without Secure, HttpOnly or a valid SameSite | operator | low | no |
| `sc-cookie-lifetime` | Cookies set to last longer than browsers keep them | operator | low | no |
| `sc-sri-missing` | Scripts and stylesheets from other sites without an integrity hash | operator | low | no |
| `sc-obfuscated-script` | Inline scripts that look obfuscated | operator | low | no |
| `sc-brand-signin-offsite` | 'Sign in with <brand>' links that go to a third site | operator | low | no |

Mixed content (http:// files on https:// pages): see `rd-http-resource-on-https`. It lists https pages that load stylesheets or scripts (a problem) or images (a warning) from http:// addresses.

### sc-http-pages: Pages served over an insecure http:// connection

- **Checks:** This site's HTML pages that answered 200 at an http:// address (after any redirect), each address once.
- **Why it matters:** Browsers mark http:// pages 'Not secure', anything typed on them travels unencrypted, and Google prefers the https version of a page.
- **Fix:** Install a certificate (free from most hosts) and redirect every http:// address to its https:// version.
- **Can be wrong when:** A page reached only through an old http:// link that the server does not redirect is listed here too (and by check 12 for the home page).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages load over an insecure connection"

### sc-http-no-redirect: http:// addresses that do not move visitors to https://

- **Checks:** Addresses of this site the crawl requested with http:// (old links, the sitemap): a redirect to https:// passes; a page served on http:// is a problem, or a warning when the site sends HSTS (browsers then switch to https:// themselves after the first visit).
- **Why it matters:** Without the redirect the insecure copy of the page stays reachable and Google sees two addresses.
- **Fix:** Redirect (301) every http:// address to the same https:// address.
- **Can be wrong when:** Not measured when the crawl requested no http:// address; check 12 tests the home page.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** check 12 (tests the home page's http:// address live on both hosts, HSTS-aware). This rule adds no finding of its own.

### sc-hsts-missing: https pages without Strict-Transport-Security (HSTS)

- **Checks:** https pages whose answer has no Strict-Transport-Security header, or one with max-age=0 (which switches it off).
- **Why it matters:** HSTS tells browsers to use https:// for the site every time, even when someone types http://.
- **Fix:** Send Strict-Transport-Security: max-age=31536000 (one year) from the server or CDN.
- **Can be wrong when:** Only the final answer's headers are read. includeSubDomains and preload are choices, not judged. A header added by JavaScript does not exist for browsers either.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 26 (security headers of the home page). This rule adds no finding of its own.

### sc-csp-missing: Pages without a Content-Security-Policy

- **Checks:** Pages with no Content-Security-Policy header and no <meta http-equiv=Content-Security-Policy>; a policy sent only as Content-Security-Policy-Report-Only (it reports, it does not protect) is a warning.
- **Why it matters:** A policy limits where scripts may come from, so injected code has a harder time running. An enforced policy also stops the site's own inline scripts and click handlers (onclick ...) unless they are allowed, and browsers and search engines then never run them.
- **Fix:** First move inline scripts and on* handlers (onclick ...) into script files; inline script blocks may instead get a nonce or hash. Then add a Content-Security-Policy, starting in report-only mode to see what it would block, and enforce it only when the site's own code is no longer reported.
- **Can be wrong when:** Only the final answer's headers are read; most small-business sites have no policy.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 26 (security headers of the home page). This rule adds no finding of its own.

### sc-frame-protection-missing: Pages other sites can show inside a frame

- **Checks:** Pages with neither X-Frame-Options (DENY or SAMEORIGIN) nor a Content-Security-Policy header with frame-ancestors. X-Frame-Options: ALLOW-FROM (ignored by today's browsers) is a warning.
- **Why it matters:** Another site can load the page in an invisible frame and trick visitors into clicking (clickjacking).
- **Fix:** Send X-Frame-Options: SAMEORIGIN, or frame-ancestors 'self' in the Content-Security-Policy.
- **Can be wrong when:** A page meant to be embedded elsewhere (a booking widget) is listed but correct. frame-ancestors in a <meta> policy is ignored by browsers, so it does not count.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 26 (security headers of the home page). This rule adds no finding of its own.

### sc-nosniff-missing: Pages without X-Content-Type-Options: nosniff

- **Checks:** Pages whose answer has no X-Content-Type-Options: nosniff.
- **Why it matters:** Without it a browser may guess a file's type and run an upload as a script.
- **Fix:** Send X-Content-Type-Options: nosniff with every answer.
- **Can be wrong when:** Only the HTML pages' headers are read; the setting matters most on files and uploads.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 26 (security headers of the home page). This rule adds no finding of its own.

### sc-referrer-policy-missing: Pages without a Referrer-Policy

- **Checks:** Pages with no Referrer-Policy header and no <meta name=referrer> (a warning: browsers then use strict-origin-when-cross-origin, a safe default); a policy of unsafe-url (sends every full address to other sites) is a problem.
- **Why it matters:** The policy decides how much of a page's address other sites see when a visitor follows a link.
- **Fix:** Send Referrer-Policy: strict-origin-when-cross-origin.
- **Can be wrong when:** A missing policy is only a warning: today's browsers apply a safe default.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 26 (security headers of the home page). This rule adds no finding of its own.

### sc-form-insecure-action: Forms that send what visitors type to an http:// address

- **Checks:** Forms whose action is an http:// address: a problem when the form posts or holds a password field, a warning for a GET form (a search box).
- **Why it matters:** What the visitor types (name, phone, message, password) travels unencrypted, and browsers warn before sending it.
- **Fix:** Change the form's action to the https:// address (or to a path starting with /).
- **Can be wrong when:** Forms written by JavaScript after the page loads are not seen. A form on a page that is itself on http:// is sc-http-pages' and sc-password-on-http's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have forms that send what visitors type without encryption"

### sc-password-on-http: Password fields on pages served over http://

- **Checks:** Pages served on an http:// address that hold an <input type=password>.
- **Why it matters:** The password travels unencrypted, and browsers show a 'Not secure' warning on the field itself.
- **Fix:** Serve the page over https:// (and redirect the http:// address).
- **Can be wrong when:** Password fields added by JavaScript are not seen.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages ask for a password over an insecure connection"

### sc-leaked-secret: Access keys or passwords written in the page's code

- **Checks:** The HTML the crawl fetched (inline scripts and comments included) searched for credentials with a known shape: private keys, cloud and payment secret keys (AWS, Stripe sk_live, GitHub, Slack, OpenAI, SendGrid, Mailgun, Shopify ...), database addresses with a password, and passwords in configuration (password: "..." in scripts or JSON, DB_PASSWORD=... lines, wp-config.php define('DB_PASSWORD', ...)). A problem; an AWS key ID alone, a Stripe test key or a database address on localhost is a warning. Keys that are public by design (Google Maps and Firebase browser keys, Stripe pk_live, reCAPTCHA and Turnstile site keys, Sentry DSNs, Algolia search keys) are not listed.
- **Why it matters:** Anyone who views the page source can use a secret key: send email as the business, charge cards, read the database.
- **Fix:** Remove the key from the page today, then create a new one in that service and delete the old one (assume it was copied).
- **Can be wrong when:** Passive only: the HTML the crawl already read (external .js files are not fetched). A value shaped like a key in a tutorial is listed too; open the page and look. Placeholders (changeme, ********, {{...}}, your_key ...) and one-word labels (password: "Passwort") are left out, so a real password that is one plain word is missed. full-extract.py masks every value it finds in EVERY stored field (links, scripts, redirects, text) before the row is written, so no output holds it whole; an address holding one is never requested.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** high
- **Finding title:** "{n} pages show access keys or passwords in their code"

### sc-tls-certificate: Hosts whose security certificate browsers do not accept

- **Checks:** One TLS handshake per https host of the crawl (4 at most), verified as a browser does: an expired, not-yet-valid, self-signed or wrong-name certificate is a problem; a server that does not send its full chain is a warning. Passing hosts show the expiry date.
- **Why it matters:** Visitors get a full-page 'Your connection is not private' warning, and most leave.
- **Fix:** Renew the certificate (or turn on the host's automatic renewal) and send the full chain.
- **Can be wrong when:** Hosts that did not answer the handshake are not judged. Our list of trusted authorities is the audit machine's, close to but not exactly a browser's. The expiry date is shown, never judged: no 'expires soon' limit.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** high
- **Finding title:** "{n} web addresses have security certificate problems"

### sc-tls-protocol: Hosts that speak only outdated TLS versions

- **Checks:** The TLS version each https host agreed in our handshake (our client offers TLS 1.2 and 1.3): TLS 1.0 or 1.1, or a server that offers nothing newer, is a problem.
- **Why it matters:** Browsers refused TLS 1.0 and 1.1 in 2020: those visitors get an error page instead of the site.
- **Fix:** Ask the host to turn on TLS 1.2 and 1.3 (any current server or CDN has them).
- **Can be wrong when:** One handshake per host shows the newest version the server speaks; whether it ALSO still accepts TLS 1.0 is not tested (that needs more handshakes than we make). HSTS options (includeSubDomains, preload) are choices and not judged.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** high
- **Finding title:** "{n} web addresses use an encryption version browsers refuse"

### sc-version-disclosure: Headers that name the server software's version

- **Checks:** Server, X-Powered-By and X-Generator headers with a version number, and X-AspNet-Version / X-AspNetMvc-Version. A bare name (Server: nginx) passes.
- **Why it matters:** A version number hands attackers a shortlist of known holes to try.
- **Fix:** Have the host hide the version (server_tokens off, expose_php = Off, remove X-Powered-By).
- **Can be wrong when:** Operator only: an exact version never goes in a client document (http-forensics.sh); check 27 ships the out-of-support case. Proxies can send misleading Server headers.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low
- **Overlaps:** check 27 (end-of-life PHP and other software named in the home page's headers). This rule adds no finding of its own.

### sc-permissions-policy-missing: Pages without a Permissions-Policy

- **Checks:** Pages whose answer has no Permissions-Policy (or older Feature-Policy) header.
- **Why it matters:** The header switches off browser features (camera, microphone, location) the site does not use.
- **Fix:** Send Permissions-Policy: camera=(), microphone=(), geolocation=() (keep what the site needs).
- **Can be wrong when:** Operator only: hardening advice, no fault on its own; most sites send none.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-coop-missing: Pages without Cross-Origin-Opener-Policy

- **Checks:** Pages whose answer has no Cross-Origin-Opener-Policy header.
- **Why it matters:** The header cuts the link between the page and a window that opened it from another site.
- **Fix:** Send Cross-Origin-Opener-Policy: same-origin (same-origin-allow-popups when the site opens payment or sign-in popups).
- **Can be wrong when:** Operator only: hardening advice, no fault on its own; it can break sign-in popups.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-csp-weak: Content-Security-Policies that still let injected scripts run

- **Checks:** Enforced policies whose script-src (or default-src) allows 'unsafe-inline' without a nonce, a hash or 'strict-dynamic', allows 'unsafe-eval', or that leave object-src or base-uri open.
- **Why it matters:** Such a policy exists on paper but does not stop most script injection.
- **Fix:** Before tightening script-src, move inline scripts and on* handlers (onclick ...) into script files; inline script blocks may instead get a nonce or hash. Only then remove 'unsafe-inline'. Never remove 'unsafe-inline' on its own: the page's own inline code would stop running for visitors and search engines. Drop 'unsafe-eval' once no script needs it; add object-src 'none' and base-uri 'none'.
- **Can be wrong when:** Operator only: a grading of a policy the site already chose; many platforms need 'unsafe-inline' until their inline code is moved or given nonces. No crawler runs inline script that the page's policy blocks. Not measured when no page sends a policy.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-trusted-types-missing: Policies without Trusted Types

- **Checks:** Pages that send a Content-Security-Policy without require-trusted-types-for 'script'.
- **Why it matters:** Trusted Types stop scripts from writing raw HTML into the page, the usual route of DOM injection.
- **Fix:** Add require-trusted-types-for 'script' to the policy once the site's scripts support it.
- **Can be wrong when:** Operator only: advanced hardening few sites can turn on without code changes. Only graded on pages that already send a policy.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-blank-target-opener: Links to other sites that open a new tab without rel=noopener

- **Checks:** Links to other sites with target=_blank and neither noopener nor noreferrer in rel.
- **Why it matters:** In old browsers the opened site could redirect the original tab (tab-nabbing).
- **Fix:** Add rel="noopener" to links that open a new tab.
- **Can be wrong when:** Operator only: every current browser treats target=_blank as noopener since 2021, so this is no fault for today's visitors.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-paste-blocked: Fields that block pasting

- **Checks:** Inputs whose onpaste attribute returns false or calls preventDefault.
- **Why it matters:** Blocking paste stops password managers and makes people pick weaker passwords.
- **Fix:** Remove the onpaste handler.
- **Can be wrong when:** Operator only: a usability and security advice, not a search problem. Handlers added from a script file are not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-protocol-relative: Addresses written without a protocol (//host/file)

- **Checks:** src and href values that start with // instead of https://.
- **Why it matters:** On an http:// page such a file loads unencrypted; on https:// it works but depends on the page's protocol.
- **Fix:** Write the full https:// address.
- **Can be wrong when:** Operator only: on https pages it is harmless; the http case is sc-http-pages'.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-cookie-flags: Cookies without Secure, HttpOnly or a valid SameSite

- **Checks:** Cookies the crawl received (Set-Cookie on the HTML pages): SameSite=None without Secure is a problem (browsers drop that cookie); on https pages a cookie without Secure, or without HttpOnly, is a warning.
- **Why it matters:** A cookie without Secure can travel over http://; one without HttpOnly can be read by any script on the page.
- **Fix:** Set Secure and HttpOnly on session cookies, and SameSite=Lax unless a cookie must cross sites.
- **Can be wrong when:** Operator only: we visit as a stranger (no login), so session cookies of signed-in users are not seen, and some cookies must be readable by scripts. Cookies set by JavaScript are not seen. Names starting __Secure- or __Host- are always Secure.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-cookie-lifetime: Cookies set to last longer than browsers keep them

- **Checks:** Cookies the crawl received whose Max-Age or Expires lies more than 400 days ahead.
- **Why it matters:** Browsers cut every cookie to 400 days, so the longer date is not honoured.
- **Fix:** Set the lifetime to 400 days or less.
- **Can be wrong when:** Operator only: no harm to visitors; the browser simply shortens the cookie. Cookies set by JavaScript are not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-sri-missing: Scripts and stylesheets from other sites without an integrity hash

- **Checks:** <script src> and stylesheets on another host (not this site or its subdomains) without an integrity attribute.
- **Why it matters:** If that host is hacked, the changed file runs on this site; an integrity hash makes the browser refuse it.
- **Fix:** Add integrity and crossorigin attributes to fixed library files from CDNs.
- **Can be wrong when:** Operator only: files that change on purpose cannot carry a hash; the best-known such hosts (Google Fonts CSS, tag managers, Stripe.js, reCAPTCHA, chat and video widgets) are left out, others still show.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-obfuscated-script: Inline scripts that look obfuscated

- **Checks:** Inline scripts of 1 KB or more with a 200-character run of high-entropy text (4.5 bits per character or more) that call eval, Function, atob, fromCharCode or unescape, or that use a packer (eval(function(p,a,c,k,e,...).
- **Why it matters:** Injected malware usually hides this way; it is a lead for the hacked-content review.
- **Fix:** Find which plugin or snippet wrote the script; remove it if nobody can explain it.
- **Can be wrong when:** Operator only: the size and entropy lines are our own, and anti-spam and some licensed plugins obfuscate on purpose. Script files are not read. hack-scan.py looks at addresses (sitemap, Google's index), not at scripts, so this is the only script check.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### sc-brand-signin-offsite: 'Sign in with <brand>' links that go to a third site

- **Checks:** Links whose text says 'sign in / log in / continue with Google, Microsoft, Apple, Facebook, PayPal, Amazon, GitHub, LinkedIn or X' and whose address is neither that brand's site nor this site.
- **Why it matters:** A brand sign-in that leads somewhere else is how phishing pages collect passwords.
- **Fix:** Check where the button goes; remove it if nobody on the team placed it.
- **Can be wrong when:** Operator only: sign-in services (Auth0, Clerk, Okta, Firebase) legitimately sit between the site and the brand. Buttons wired by JavaScript are not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## Performance (27 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `pf-lcp` | Largest Contentful Paint (LCP) of the home page | client | medium | yes |
| `pf-cls` | Cumulative Layout Shift (CLS) of the home page | client | medium | yes |
| `pf-ttfb` | Time to First Byte (TTFB) of the home page | client | medium | yes |
| `pf-fcp` | First Contentful Paint (FCP) of the home page | client | medium | yes |
| `pf-text-compression` | Pages sent without compression | client | medium | no |
| `pf-dom-size` | Pages with a very large or deep HTML structure | operator | low | no |
| `pf-css-size` | Pages with many stylesheets or a lot of inline CSS | operator | low | no |
| `pf-inline-js-size` | Pages with a lot of JavaScript written into the HTML | operator | low | no |
| `pf-font-display` | Web fonts that hide text while they load | operator | low | no |
| `pf-preconnect` | Render-blocking files from other sites without a preconnect hint | operator | low | no |
| `pf-render-blocking` | Scripts in <head> that block the first paint | operator | low | no |
| `pf-lcp-lazy` | The main image loads lazily | operator | low | yes |
| `pf-lcp-hints` | Main image not preloaded or prioritised | operator | low | no |
| `pf-brotli` | Pages compressed with gzip although Brotli was offered | operator | low | no |
| `pf-html-cache-headers` | Pages with no caching or revalidation headers | operator | low | no |
| `pf-minify-css` | Inline CSS that is not minified | operator | low | no |
| `pf-minify-js` | Inline JavaScript that is not minified | operator | low | no |
| `pf-unused-js` | JavaScript the home page downloads but does not use | operator | low | no |
| `pf-unused-css` | CSS the home page downloads but does not use | operator | low | no |
| `pf-asset-cache` | Files the home page loads with a short cache time | operator | low | no |
| `pf-asset-compression` | Text files the home page loads without compression | operator | low | no |
| `pf-image-encoding` | Images that could be much smaller | operator | low | no |
| `pf-http2` | Hosts that do not offer HTTP/2 | operator | low | no |
| `pf-gif-animation` | GIF images (possibly animations) | operator | low | no |
| `pf-legacy-js` | Polyfills and old-browser code | operator | low | no |
| `pf-duplicate-js` | The same JavaScript library loaded twice | operator | low | no |
| `pf-source-maps` | Source maps published with the page | operator | low | no |

Response time of every page: see `tc-slow-response`. It times every page the crawler fetched (operator only: it times our own crawl); the audit's Lighthouse run gives the real server time to pf-ttfb.

Page weight (HTML): see `hv-html-size`. It judges the HTML of every page against the 2,000,000 bytes Google reads.

### pf-lcp: Largest Contentful Paint (LCP) of the home page

- **Checks:** Lighthouse's LCP on the home page: up to 2.5 s passes, over 2.5 s is a warning, over 4 s a problem (Google's lines).
- **Why it matters:** LCP is when the main picture or headline appears; it is one of Google's Core Web Vitals.
- **Fix:** Make the main image small and eager (never lazy-loaded), preload it, and speed up the server.
- **Can be wrong when:** One lab run on the home page from our server, not field data from real visitors (Google's own assessment uses 28 days of Chrome users); the phone test's slow-network and slow-CPU setting often reads worse than real visits, as PageSpeed Insights' lab section does with the same lines. A busy machine reads slower too: the note shows its CPU benchmark (http-forensics.sh: far below ~400 is not trustworthy). Not measured when Lighthouse could not load the page, measured another site, or ran on another day than the crawl. A bot-check page measured instead of the site gives false numbers: compare with the Performance section.
- **Needs:** render · **audience:** client · **scope:** site · **max severity:** medium
- **Overlaps:** perf-audit.sh (the Lighthouse run of step 5): the report's Performance section shows the same numbers as reference; no second finding. This rule adds no finding of its own.

### pf-cls: Cumulative Layout Shift (CLS) of the home page

- **Checks:** Lighthouse's CLS on the home page: up to 0.1 passes, over 0.1 is a warning, over 0.25 a problem (Google's lines).
- **Why it matters:** CLS measures how much the page jumps while loading; it is one of Google's Core Web Vitals.
- **Fix:** Give images and embeds a fixed size and do not insert banners above content that is already shown.
- **Can be wrong when:** One lab run on the home page from our server, not field data from real visitors (Google's own assessment uses 28 days of Chrome users); the phone test's slow-network and slow-CPU setting often reads worse than real visits, as PageSpeed Insights' lab section does with the same lines. A busy machine reads slower too: the note shows its CPU benchmark (http-forensics.sh: far below ~400 is not trustworthy). Not measured when Lighthouse could not load the page, measured another site, or ran on another day than the crawl. A bot-check page measured instead of the site gives false numbers: compare with the Performance section. Lab CLS counts only shifts during loading, not while scrolling.
- **Needs:** render · **audience:** client · **scope:** site · **max severity:** medium
- **Overlaps:** perf-audit.sh (the Lighthouse run of step 5): the report's Performance section shows the same numbers as reference; no second finding. This rule adds no finding of its own.

### pf-ttfb: Time to First Byte (TTFB) of the home page

- **Checks:** Lighthouse's server response time for the home page: up to 0.8 s passes, over 0.8 s is a warning, over 1.8 s a problem (Google's lines).
- **Why it matters:** Nothing can show before the first byte arrives; a slow server delays every other step.
- **Fix:** Turn on page caching (or a CDN) and ask the host about server speed.
- **Can be wrong when:** One lab run on the home page from our server, not field data from real visitors (Google's own assessment uses 28 days of Chrome users); the phone test's slow-network and slow-CPU setting often reads worse than real visits, as PageSpeed Insights' lab section does with the same lines. A busy machine reads slower too: the note shows its CPU benchmark (http-forensics.sh: far below ~400 is not trustworthy). Not measured when Lighthouse could not load the page, measured another site, or ran on another day than the crawl. A bot-check page measured instead of the site gives false numbers: compare with the Performance section. Lighthouse times the request for the page itself; Google's TTFB also counts redirects and the connection.
- **Needs:** render · **audience:** client · **scope:** site · **max severity:** medium
- **Overlaps:** perf-audit.sh (the Lighthouse run of step 5): the report's Performance section shows the same numbers as reference; no second finding. This rule adds no finding of its own.

### pf-fcp: First Contentful Paint (FCP) of the home page

- **Checks:** Lighthouse's FCP on the home page: up to 1.8 s passes, over 1.8 s is a warning, over 3 s a problem (Google's lines).
- **Why it matters:** FCP is when anything first appears; a late one makes visitors think the site is down.
- **Fix:** Load fewer render-blocking files in <head> and speed up the server.
- **Can be wrong when:** One lab run on the home page from our server, not field data from real visitors (Google's own assessment uses 28 days of Chrome users); the phone test's slow-network and slow-CPU setting often reads worse than real visits, as PageSpeed Insights' lab section does with the same lines. A busy machine reads slower too: the note shows its CPU benchmark (http-forensics.sh: far below ~400 is not trustworthy). Not measured when Lighthouse could not load the page, measured another site, or ran on another day than the crawl. A bot-check page measured instead of the site gives false numbers: compare with the Performance section.
- **Needs:** render · **audience:** client · **scope:** site · **max severity:** medium
- **Overlaps:** perf-audit.sh (the Lighthouse run of step 5): the report's Performance section shows the same numbers as reference; no second finding. This rule adds no finding of its own.

### pf-text-compression: Pages sent without compression

- **Checks:** HTML pages of 1,400 bytes or more whose answer had no Content-Encoding (gzip, br, deflate or zstd) although our request offered compression.
- **Why it matters:** An uncompressed page is several times larger to download, on every visit and for Google.
- **Fix:** Turn on gzip or Brotli compression on the server or CDN (usually one switch).
- **Can be wrong when:** Not measured when our crawl offered no compression (CRAWL_NO_AE=1). Answers under 1,400 bytes are not judged: compressing them saves almost nothing (Lighthouse's own floor). A proxy between us and the site could change the encoding.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are sent without compression"

### pf-dom-size: Pages with a very large or deep HTML structure

- **Checks:** Elements per page (over 800 a warning, over 1,500 a problem in the operator file), nesting depth (over 32 / over 48) and the most children of one element (over 60, a warning).
- **Why it matters:** A big DOM costs memory and makes every style change and script slower.
- **Fix:** Remove hidden copies of menus and unused wrappers; paginate very long lists.
- **Can be wrong when:** Operator only: the 800 / 1,500 / 32 / 48 / 60 lines are conventions, not limits. Counted in the HTML as sent, before scripts add or remove elements. On crawls before extract schema 6 only the element count is known.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-css-size: Pages with many stylesheets or a lot of inline CSS

- **Checks:** Stylesheet files per page (more than 3 a warning, more than 6 a problem in the operator file) and CSS written into the page (over 50 KB / over 100 KB).
- **Why it matters:** Each stylesheet blocks the first paint; inline CSS is downloaded again with every page.
- **Fix:** Combine stylesheets and move large inline CSS into a cached file.
- **Can be wrong when:** Operator only: the 3 / 6 files and 50 / 100 KB lines are conventions, not limits; HTTP/2 makes several files cheap.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-inline-js-size: Pages with a lot of JavaScript written into the HTML

- **Checks:** Inline scripts (no src) per page: over 50 KB a warning, over 150 KB a problem in the operator file.
- **Why it matters:** Inline script is downloaded and parsed again with every page instead of once from the cache.
- **Fix:** Move large inline scripts and data into cached .js files.
- **Can be wrong when:** Operator only: the 50 / 150 KB lines are conventions, not limits; page builders inline their data on purpose. Script files are not weighed.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-font-display: Web fonts that hide text while they load

- **Checks:** @font-face rules written into the page without font-display, and Google Fonts stylesheet links without display=; the home page's Lighthouse font-display result when it was saved.
- **Why it matters:** Without font-display: swap the text stays invisible until the font file arrives.
- **Fix:** Add font-display: swap to each @font-face, or &display=swap to the Google Fonts link.
- **Can be wrong when:** Operator only: advice; @font-face rules in stylesheet files are not read (Lighthouse sees them on the home page).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-preconnect: Render-blocking files from other sites without a preconnect hint

- **Checks:** Pages whose <head> loads blocking scripts or stylesheets (or Google Fonts) from another host with no <link rel=preconnect> (or dns-prefetch) to that host.
- **Why it matters:** The browser cannot start the connection early, so the first paint waits for it.
- **Fix:** Add <link rel=preconnect href="https://that-host" crossorigin> for the one or two most important hosts.
- **Can be wrong when:** Operator only: advice; too many preconnects also slow a page, and Lighthouse's own check needs the rendered page.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-render-blocking: Scripts in <head> that block the first paint

- **Checks:** <script src> in <head> without async, defer or type=module; the home page's Lighthouse render-blocking result when it was saved.
- **Why it matters:** The browser stops building the page until each such script is downloaded and run.
- **Fix:** Add defer (or async for independent scripts) to scripts that do not need to run first.
- **Can be wrong when:** Operator only: advice; some scripts (consent tools, A/B tests) must run first, and the real cost is Lighthouse's measurement, not the count.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-lcp-lazy: The main image loads lazily

- **Checks:** Lighthouse's lcp-lazy-loaded on the home page (the largest image is loading=lazy: a problem), and on every page a first content image with loading=lazy (a warning: a guess that it is the main image).
- **Why it matters:** A lazy main image starts downloading only after layout, which delays LCP.
- **Fix:** Remove loading=lazy from the first, main image and add fetchpriority="high".
- **Can be wrong when:** Operator only: 'the first image is the main one' is a guess for pages other than the home page; a first image in a closed menu or footer is not the main image.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low
- **Overlaps:** perf-audit.sh (prints 'LCP lazy-loaded?' in single-tier runs). This rule adds no finding of its own.

### pf-lcp-hints: Main image not preloaded or prioritised

- **Checks:** Lighthouse's prioritize-lcp-image on the home page (the LCP image could be preloaded).
- **Why it matters:** Preloading the main image (or fetchpriority=high) starts its download earlier.
- **Fix:** Add <link rel=preload as=image> or fetchpriority="high" to the main image.
- **Can be wrong when:** Operator only: Lighthouse's estimate, home page only; not measured without the saved run.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### pf-brotli: Pages compressed with gzip although Brotli was offered

- **Checks:** Pages answered with gzip or deflate when our request offered br.
- **Why it matters:** Brotli files are usually 15-20% smaller than gzip.
- **Fix:** Turn on Brotli on the server or CDN.
- **Can be wrong when:** Operator only: gzip is fine; Brotli is a small extra. Not measured when our request did not offer br.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-html-cache-headers: Pages with no caching or revalidation headers

- **Checks:** Pages whose answer has none of Cache-Control (with max-age, s-maxage, no-cache or no-store), Expires, ETag or Last-Modified; and pages that send an ETag but no Last-Modified (an ETag alone is not counted as a validator for crawlers). Both are warnings.
- **Why it matters:** Without a validator browsers and Google download the whole page again on every visit. Google's crawler revalidates with If-Modified-Since and almost never sends an ETag back (If-None-Match), so a page with only an ETag is downloaded in full by Google every time.
- **Fix:** Send Last-Modified (most servers do by default for files), and answer 304 when the page has not changed since the date the crawler sends; an ETag can stay for browsers. Add a Cache-Control for the HTML.
- **Can be wrong when:** Operator only: advice; HTML is often uncached on purpose. A CDN may strip validators on HTML only (http-forensics.sh). Pages that change on every request have no useful Last-Modified.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-minify-css: Inline CSS that is not minified

- **Checks:** CSS written into the page (500 bytes or more) that is over 15% whitespace; the home page's Lighthouse unminified-css result when it was saved.
- **Why it matters:** Whitespace and comments are bytes every visitor downloads.
- **Fix:** Let the theme or a cache plugin minify CSS.
- **Can be wrong when:** Operator only: the 15% line is a convention; compression removes most of the cost anyway.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-minify-js: Inline JavaScript that is not minified

- **Checks:** Inline scripts (500 bytes or more) that are over 15% whitespace or carry /* */ comments; the home page's Lighthouse unminified-javascript result when it was saved.
- **Why it matters:** Whitespace and comments are bytes every visitor downloads.
- **Fix:** Let the theme or a cache plugin minify JavaScript.
- **Can be wrong when:** Operator only: the 15% line is a convention; compression removes most of the cost anyway. Script files are judged only by Lighthouse, on the home page.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-unused-js: JavaScript the home page downloads but does not use

- **Checks:** Lighthouse's unused-javascript on the home page.
- **Why it matters:** Unused script still costs download and parse time.
- **Fix:** Remove plugins and tags nobody uses; load the rest only on the pages that need it.
- **Can be wrong when:** Operator only: Lighthouse's estimate on one load of the home page; code for clicks and other pages counts as unused.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### pf-unused-css: CSS the home page downloads but does not use

- **Checks:** Lighthouse's unused-css-rules on the home page.
- **Why it matters:** Unused CSS still blocks the first paint while it downloads.
- **Fix:** Remove unused styles or split CSS per page type.
- **Can be wrong when:** Operator only: Lighthouse's estimate; styles for other pages and states count as unused.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### pf-asset-cache: Files the home page loads with a short cache time

- **Checks:** Lighthouse's uses-long-cache-ttl on the home page (scripts, styles, images and fonts with no or a short cache lifetime).
- **Why it matters:** Returning visitors download those files again. Cache headers are for visitors only: search engines' renderers keep their own copies of scripts for days or weeks whatever the Cache-Control says, no-store included.
- **Fix:** For visitors, serve static files with a long Cache-Control max-age. For crawlers, cache headers are not the fix: give each script and stylesheet a version or content hash in its address (main.3f9a1c2b.js or ?v=<version>) and change it whenever the file changes, so a renderer never pairs a new page with an old script.
- **Can be wrong when:** Operator only: Lighthouse's judgement; third-party files (analytics, widgets) cannot be changed by the site. A short cache time is no crawler problem: what matters to crawlers is whether a changed script keeps the same address.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### pf-asset-compression: Text files the home page loads without compression

- **Checks:** Lighthouse's uses-text-compression on the home page (scripts, styles, JSON, SVG).
- **Why it matters:** Uncompressed text files are several times larger.
- **Fix:** Turn on gzip or Brotli for every text file type on the server or CDN.
- **Can be wrong when:** Operator only: Lighthouse's estimate; the HTML pages themselves are pf-text-compression's.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### pf-image-encoding: Images that could be much smaller

- **Checks:** Lighthouse's uses-optimized-images and modern-image-formats on the home page, and on every page content images in BMP or TIFF (a problem: most browsers do not show TIFF at all).
- **Why it matters:** Image bytes are usually most of a page's weight.
- **Fix:** Compress images and serve WebP or AVIF; convert BMP and TIFF.
- **Can be wrong when:** Operator only: Lighthouse's savings are estimates. JPEG, PNG and GIF are im-legacy-format's.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-http2: Hosts that do not offer HTTP/2

- **Checks:** The protocol each https host chose in our TLS handshake (ALPN; we offered h2 and http/1.1): http/1.1 or none is a warning.
- **Why it matters:** HTTP/2 loads many files over one connection; HTTP/1.1 queues them.
- **Fix:** Turn on HTTP/2 (and HTTP/3) at the host or CDN; it is free on current servers.
- **Can be wrong when:** Operator only: advice, no fault on its own; the handshake is one per host, so a host that serves only some paths over HTTP/2 is not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-gif-animation: GIF images (possibly animations)

- **Checks:** Content images and inline background images in .gif; the home page's Lighthouse efficient-animated-content result when it was saved (that one knows the GIF is animated).
- **Why it matters:** An animated GIF is often ten times the size of the same clip as a video.
- **Fix:** Convert animated GIFs to <video autoplay muted loop playsinline> (MP4/WebM).
- **Can be wrong when:** Operator only: from the address alone we cannot tell an animation from a still GIF.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-legacy-js: Polyfills and old-browser code

- **Checks:** Script files whose address names a polyfill library (polyfill, core-js, babel-polyfill, es5-shim, html5shiv, respond.js ...), and the home page's Lighthouse legacy-javascript result when it was saved. A script from polyfill.io is a problem: that domain was taken over in 2024 and served malware.
- **Why it matters:** Today's browsers do not need this code, but every visitor downloads it.
- **Fix:** Remove the polyfill script or build for current browsers; replace polyfill.io at once.
- **Can be wrong when:** Operator only: advice; a polyfill bundled inside another file is seen only by Lighthouse.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-duplicate-js: The same JavaScript library loaded twice

- **Checks:** Pages that load one known library (jQuery, Bootstrap, Lodash, React, Vue, Swiper, GSAP ...) from two different script addresses; the home page's Lighthouse duplicated-javascript result when it was saved.
- **Why it matters:** Two copies double the download and can break each other.
- **Fix:** Keep one copy (usually the theme's) and remove the plugin's.
- **Can be wrong when:** Operator only: advice; recognised by file name only (jquery-migrate is its own library and not counted).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### pf-source-maps: Source maps published with the page

- **Checks:** Inline scripts or styles that name a sourceMappingURL, and SourceMap / X-SourceMap answer headers.
- **Why it matters:** A source map lets anyone read the original, unminified code (and its comments).
- **Fix:** Stop publishing source maps on the live site (a build setting).
- **Can be wrong when:** Operator only: no speed or search cost; some teams publish maps on purpose. Maps named inside script files are not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## JavaScript Rendering (21 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `js-title-missing-rendered` | Rendered pages without a title | client | medium | yes |
| `js-description-missing-rendered` | Rendered pages without a meta description | client | low | yes |
| `js-h1-missing-rendered` | Rendered pages without a main heading (H1) | client | low | yes |
| `js-canonical-missing-rendered` | Rendered pages without a canonical tag | client | low | yes |
| `js-canonical-changed` | Pages whose canonical tag is changed by JavaScript | client | medium | no |
| `js-robots-changed` | Pages whose noindex or nofollow is changed by JavaScript | client | high | no |
| `js-title-changed` | Pages whose title is changed by JavaScript | client | medium | yes |
| `js-description-changed` | Pages whose meta description is changed by JavaScript | client | low | no |
| `js-h1-changed` | Pages whose H1 headings are changed by JavaScript | client | low | no |
| `js-content-rendered` | Pages whose text appears only after JavaScript runs | client | high | yes |
| `js-server-rendering` | Site renders its pages in the browser instead of the server | client | high | yes |
| `js-links-rendered` | Pages whose links are mostly added by JavaScript | operator | low | no |
| `js-hashbang-links` | Pages that link with #! addresses (the retired AJAX crawling scheme) | client | medium | no |
| `js-document-write` | Pages whose inline scripts use document.write | operator | low | no |
| `js-console-errors` | Pages with script errors in the browser | operator | low | no |
| `js-failed-files` | Pages that load files which fail | client | medium | no |
| `js-own-files-refused` | Pages whose own files the server refused (429) during the render | operator | low | no |
| `js-content-after-5s` | Pages that add content more than 5 seconds after they load | client | high | no |
| `js-scroll-only-content` | Pages that load items only when a visitor scrolls | client | high | no |
| `js-schema-only-rendered` | Pages whose structured data exists only after JavaScript runs | client | medium | no |
| `js-script-only-links` | Pages linked only by links that scripts add | client | medium | no |

Scripts and stylesheets robots.txt blocks: see `cr-robots-blocks-css-js`. It reads robots.txt for Googlebot (Allow lines too) against the site's own scripts and stylesheets.

### js-title-missing-rendered: Rendered pages without a title

- **Checks:** Pages of the browser render whose title is missing or empty after the page's scripts run.
- **Why it matters:** Google indexes the page as its browser sees it; with no title there, Google writes its own headline.
- **Fix:** Write the title in the page's HTML on the server, so it is there before and after scripts run.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown).
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** the crawl's missing-title finding (raw HTML) and checks-to-findings.py 'JavaScript rewrites your page titles' (a title the scripts removed); this rule adds no finding. This rule adds no finding of its own.

### js-description-missing-rendered: Rendered pages without a meta description

- **Checks:** Pages of the browser render with no meta description (or an empty one) after the scripts run.
- **Why it matters:** Without a description Google picks a sentence from the page for the text under the headline.
- **Fix:** Write the meta description in the page's HTML on the server.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown).
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** build-crawl-report.js missing meta description finding (raw HTML) and js-description-changed (a description the scripts removed); this rule adds no finding. This rule adds no finding of its own.

### js-h1-missing-rendered: Rendered pages without a main heading (H1)

- **Checks:** Pages of the browser render with no H1 heading (or only empty ones) after the scripts run.
- **Why it matters:** The H1 tells readers and Google what the page is about.
- **Fix:** Put the page's main heading in its HTML as an H1.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). A heading drawn as an image or styled <div> is not an H1.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** the crawl's missing-H1 finding (raw HTML) and checks-to-findings.py 'empty shells until JavaScript runs'; this rule adds no finding. This rule adds no finding of its own.

### js-canonical-missing-rendered: Rendered pages without a canonical tag

- **Checks:** Pages of the browser render with no <link rel=canonical> after the scripts run.
- **Why it matters:** The canonical tells Google which address to keep when one page answers at several addresses.
- **Fix:** Write the canonical tag in the page's HTML on the server.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). A canonical is optional on a page with one address.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** co-canonical-missing (the same fact in the raw HTML) and js-canonical-changed (a canonical the scripts removed); this rule adds no finding. This rule adds no finding of its own.

### js-canonical-changed: Pages whose canonical tag is changed by JavaScript

- **Checks:** The canonical address in the raw HTML compared with the one after the scripts run: a different address, or a canonical the scripts removed, is a problem; a canonical added only by scripts is a warning.
- **Why it matters:** Google reads the raw HTML first and the rendered page later. Two different canonicals make Google choose, and its choice may not be the page you want in search.
- **Fix:** Write the one correct canonical in the HTML on the server and stop the script (or plugin) from changing it.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). The same address written differently (a trailing slash, letter case of the host) is the same canonical. X-Robots-Tag and Link headers are not compared.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages change their canonical tag with JavaScript"

### js-robots-changed: Pages whose noindex or nofollow is changed by JavaScript

- **Checks:** noindex and nofollow in <meta name=robots> (and googlebot) in the raw HTML compared with the page after the scripts run: a different noindex is a problem, a different nofollow a warning.
- **Why it matters:** Google stops at a noindex in the raw HTML and may never run the scripts that remove it; a noindex added by a script can drop a page from search that the raw HTML lets in.
- **Fix:** Set the robots tag in the HTML on the server, the same as the page should end up, and remove the script that changes it.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). The X-Robots-Tag header is not compared (scripts cannot change it).
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages change their noindex or nofollow setting with JavaScript"

### js-title-changed: Pages whose title is changed by JavaScript

- **Checks:** The <title> in the raw HTML compared with the title after the scripts run (spaces ignored).
- **Why it matters:** Google may index either title, depending on whether its rendering pass runs; other search engines and some AI crawlers read only the raw one.
- **Fix:** Write the final title in the HTML on the server; retire the script or tag-manager test that changes it.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). A title that changes on its own (a counter, a rotating test) reads as changed.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** checks-to-findings.py 'JavaScript rewrites your page titles' (render-check.py TITLE DIFFERS, the same pages); this rule adds no finding. This rule adds no finding of its own.

### js-description-changed: Pages whose meta description is changed by JavaScript

- **Checks:** The meta description in the raw HTML compared with the one after the scripts run. A warning.
- **Why it matters:** Which description Google shows then depends on its rendering pass.
- **Fix:** Write the final description in the HTML on the server.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). A warning only: the description is a suggestion to Google, not a ranking signal.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages change their meta description with JavaScript"

### js-h1-changed: Pages whose H1 headings are changed by JavaScript

- **Checks:** The H1 headings in the raw HTML compared with those after the scripts run (text and order). A warning.
- **Why it matters:** Crawlers that do not run scripts, some AI crawlers among them, read a different main heading than visitors and Google's renderer.
- **Fix:** Write the final H1 in the HTML on the server.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). Sliders and typing effects that rewrite a heading read as changed; a warning.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages change their main heading with JavaScript"

### js-content-rendered: Pages whose text appears only after JavaScript runs

- **Checks:** render-check.py's verdict per rendered page, with the rendered page read at 5 seconds of page time in a window as tall as the page (the way Google's renderer reads it): the raw HTML holds under 40% of the words the browser shows (client-rendered) is a problem; 40% to 85% (partly rendered) is a warning.
- **Why it matters:** Some AI crawlers never or almost never run a page's scripts (ClaudeBot and GPTBot when measured), so for them the raw HTML is the whole page; others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts. GPTBot and OAI-SearchBot are both OpenAI's: GPTBot gathers training data, OAI-SearchBot feeds ChatGPT search. Google and Bing read the raw HTML first and render later. Text that only scripts add is missed by some AI crawlers, is not guaranteed to reach any of them, and can be late or missing in Google and Bing.
- **Fix:** Render the page's text on the server (server-side rendering or static generation).
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). Review widgets, chat boxes and sliders that add text count as script-only words (content-attribution.py names the block); carousel copies are not counted (render-check.py). Text a script adds after 5 seconds of page time is not in the rendered side (Google's renderer has stopped by then). A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** high
- **Overlaps:** checks-to-findings.py 'pages are empty shells until JavaScript runs' (render-check.py CONTENT: CSR) and content-attribution.py (which block holds the script-only words); this rule adds no finding. This rule adds no finding of its own.

### js-server-rendering: Site renders its pages in the browser instead of the server

- **Checks:** Whether render-check.py found any rendered page client-rendered (the raw HTML under 40% of the words the browser shows at 5 seconds of page time): one is a problem for the site.
- **Why it matters:** A client-rendered site depends on Google's deferred rendering pass for every page. Some AI crawlers never or almost never run a page's scripts (ClaudeBot and GPTBot when measured), so they see empty pages; others do run scripts, but no AI crawler is sure to. GPTBot gathers OpenAI's training data; ChatGPT search reads through OAI-SearchBot, which did run scripts when measured.
- **Fix:** Turn on server-side rendering, static generation or pre-rendering in the site's framework.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). One page built by a widget can be client-rendered on an otherwise server-rendered site: the note lists which. A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** client · **scope:** site · **max severity:** high
- **Overlaps:** checks-to-findings.py 'pages are empty shells until JavaScript runs' (the same verdict); this rule adds no finding. This rule adds no finding of its own.

### js-links-rendered: Pages whose links are mostly added by JavaScript

- **Checks:** Rendered pages (read at 5 seconds of page time in a window as tall as the page) with more than twice the links of their raw HTML and at least 10 more (a convention). Operator only: the line is not Google's.
- **Why it matters:** Links that exist only after scripts run are found late by Google and are missed by crawlers that do not run scripts. Some AI crawlers are of that kind (ClaudeBot ran none and GPTBot almost none when measured); others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts, but no AI crawler is sure to.
- **Fix:** Write the menu and the main links in the HTML on the server.
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). Cookie boxes, chat and share widgets add links that are not navigation. Links a script adds after 5 seconds of page time are not counted. A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### js-hashbang-links: Pages that link with #! addresses (the retired AJAX crawling scheme)

- **Checks:** HTML pages with links to #! routes on this site (/#!/page) or <meta name=fragment content="!". A bare href="#!" (a do-nothing link) is not counted.
- **Why it matters:** Google stopped supporting the #! scheme in 2018 and drops everything after # from an address, so every #! route reads as one page.
- **Fix:** Give each view a real address (the History API: /page instead of /#!/page) and link to those.
- **Can be wrong when:** Links written by scripts after load are not in the raw crawl. A site that only uses #! for in-page widgets (tabs) is listed too: check that the links lead to content of their own.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages link with #! addresses Google no longer reads"

### js-document-write: Pages whose inline scripts use document.write

- **Checks:** HTML pages with an inline script that calls document.write() or document.writeln(). Operator only: advice, no fault on its own.
- **Why it matters:** Chrome refuses scripts inserted with document.write on slow connections, and it delays the page.
- **Fix:** Insert the element with the DOM (appendChild) or load the script with async.
- **Can be wrong when:** Operator only (no fault on its own). Scripts loaded from files are not read; a call inside a branch that never runs is counted.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### js-console-errors: Pages with script errors in the browser

- **Checks:** Uncaught script errors (a problem) and console errors (a warning) while the browser rendered the page (up to 5 seconds of page time), and inline scripts or event handlers of the page that its own Content-Security-Policy refuses (a warning). Operator only: no number of errors is a Google line.
- **Why it matters:** A script that stops can leave menus, forms or content missing for visitors and for Google's renderer.
- **Fix:** Open the page with the browser's developer tools and fix the first error listed.
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). Our headless browser has no extensions or logins. What the site's own security policy refuses is not counted as a console error; refused inline code of the page itself is a warning (a report-only policy refuses nothing and is not counted). An inline script that a third-party script inserts is counted as the page's own. A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### js-failed-files: Pages that load files which fail

- **Checks:** Files the browser requested while rendering the page (up to 5 seconds of page time) that answered 404, 410 or 5xx or did not load (a network error): this site's scripts, stylesheets, fonts and frames are a problem; images, data requests and other sites' files are warnings. This site's own scripts that the page's own Content-Security-Policy refuses are warnings.
- **Why it matters:** A missing script or stylesheet can break the menu, the layout or a form, for visitors and for Google's renderer. Google's renderer asks for each file once and does not try again, so a file that fails during the render is missing from what Google sees.
- **Fix:** Fix or remove the reference to each failing file (the address is listed); allow the site's own scripts in its security policy.
- **Can be wrong when:** A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). The browser's own /favicon.ico request is left out unless the page names that icon. Answers 401, 403, 406 and 429 are unknown (a refusal of our browser; a 429 on the site's own code and data files is listed by js-own-files-refused, operator only). Files the browser refused under the site's security policy are not failures, except the site's own scripts (a warning); a cancelled request is not counted. A file that redirects to an error is listed by rd-resource-redirect-broken. A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages load files that fail"

### js-own-files-refused: Pages whose own files the server refused (429) during the render

- **Checks:** The site's own scripts, stylesheets and data requests (fetch, XHR) that the server answered 429 (too many requests) while the browser rendered the page, up to 5 seconds of page time. A warning. Operator only: the server refused the audit's request, and whether it refuses Google too only the server's log shows.
- **Why it matters:** Google's renderer asks for each file once and does not retry a failed one, so a file the server refuses during a render is missing from what Google indexes for that page.
- **Fix:** Check the server's log for 429 answers to verified Googlebot on script, style and data paths; if there are any, exempt those paths from rate limits or serve them from a cache.
- **Can be wrong when:** Operator only (a refusal of the audit's own request is not a client finding until the server's log shows Google refused too). A sample: the pages render-check.py renders (home, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. A page whose code changed between the crawl and the render (render-check.py's own raw fetch disagrees with the crawl) is not judged. Pages the browser could not load, a bot-check page, and answers 401, 403 or 429 are left out (unknown). Bot protection that limits the audit server's address but not Googlebot reads the same. Other sites' files are not listed. A render record made before the 5-second read is not judged.
- **Needs:** render · **audience:** operator · **scope:** page · **max severity:** low

### js-content-after-5s: Pages that add content more than 5 seconds after they load

- **Checks:** The browser render read at 5 seconds of page time (the way Google's phone renderer reads a page) compared with a second read at 15 seconds: internal links, structured data (JSON-LD types), a changed title, canonical or meta robots, or main text (headings, paragraphs and list items with words, not only numbers) that appear only in the later read are a problem. Pop-ups, cookie notices and chat widgets are left out, and so are clocks and counters (text whose only change is a number).
- **Why it matters:** Google's renderer runs a page's scripts for only about 5 seconds of page time. Text, links or business details your page adds after that are not in the version Google indexes.
- **Fix:** Put that content in the page's HTML, or insert it as soon as the page loads instead of after a delay.
- **Can be wrong when:** Pop-ups, cookie notices, chat and review widgets that appear late are not page content; they are filtered by position and name, but some will slip through. A third-party script that is slow only from the audit server can push content past 5 s; page time pauses while files are loading, so this is rare. Hydration that re-renders the same words is not new content (text is compared by content). A slider or typing effect that swaps one text for another after 5 seconds reads as late text; the note quotes it. Google's desktop renderer stops earlier (about 3 seconds), which is not checked here. Only the pages rendered for the audit are judged (the home page, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. Pages the browser could not load, a bot-check page, answers 401, 403 or 429, and a render not read at 5 seconds of page time are left out. A render record made before these reads is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages add content too late for Google to see it"

### js-scroll-only-content: Pages that load items only when a visitor scrolls

- **Checks:** After the 5-second read in a window as tall as the page (the way Google's renderer reads a page: it never scrolls), the page is set to a visitor's screen, scrolled to the bottom in 5 steps and read again. A second, clean load of the page (no cookies or stored data), never scrolled, read at the same page time, tells scrolling from timers; a page that changes on its own without scrolling is left out. Internal links that appear only after scrolling and that no crawled page links with a plain link are a problem; main text or links that crawled pages already link, appearing only after scrolling, are a warning. Bars fixed or sticky on the screen are left out. Content that loads when it comes into view (lazy loading) is already in the tall window and is not counted.
- **Why it matters:** Google and Bing never scroll a page. Items your page loads only when someone scrolls (infinite scroll) are never seen by them, and pages linked only from those items are not found.
- **Fix:** Give the list numbered pages with normal links (page 2, page 3), or load the next items when they come into view instead of on scroll.
- **Can be wrong when:** Back-to-top buttons, sticky headers and scroll animations change on scroll but add no new words or links. A loader that combines a scroll listener with an in-view test loads in the tall window too and is correctly not flagged. The tall window is capped at 30,000 px; on longer pages content below that can read as scroll-only. Content a timer adds is told apart by a second load that is never scrolled; a page that changes on its own (a rotating testimonial, a news ticker) is not judged, so scroll loading on such a page is missed. Only the pages rendered for the audit are judged (the home page, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. Pages the browser could not load, a bot-check page, answers 401, 403 or 429, and a render not read at 5 seconds of page time are left out. A render record made before these reads is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages load items only when a visitor scrolls"

### js-schema-only-rendered: Pages whose structured data exists only after JavaScript runs

- **Checks:** The JSON-LD types in the browser render at 5 seconds of page time compared with those in the raw HTML: a type that only scripts add is a problem. A second copy of a type already in the raw HTML is not counted. Text and links that only scripts add are reported in their own findings, and a page whose text appears only after JavaScript runs is left to that finding.
- **Why it matters:** Some AI crawlers read only the HTML your server sends: ClaudeBot ran no scripts and GPTBot almost none when measured. Others, such as OAI-SearchBot and Meta-ExternalAgent, do run scripts. GPTBot and OAI-SearchBot are both OpenAI's: GPTBot gathers training data, OAI-SearchBot feeds ChatGPT search. Business details in structured data that scripts add are invisible to the first kind and not guaranteed to reach any AI crawler.
- **Fix:** Have the server put the structured data in the page's HTML (server-side rendering, static generation or prerendering).
- **Can be wrong when:** Cookie, chat and review widgets can add structured data that is not the site's own. A page whose code changed between the crawl and the render is not judged (render-check.py's own raw fetch decides). Some AI crawlers ran no page scripts or almost none when measured (ClaudeBot, GPTBot) and others did run them (OAI-SearchBot, Meta-ExternalAgent); how much AI tools use structured data is not known, so the severity is at most medium. Structured data a script adds after 5 seconds is reported as late content, not here. Only the pages rendered for the audit are judged (the home page, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. Pages the browser could not load, a bot-check page, answers 401, 403 or 429, and a render not read at 5 seconds of page time are left out. A render record made before these reads is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have structured data that exists only after JavaScript runs"

### js-script-only-links: Pages linked only by links that scripts add

- **Checks:** For each rendered page, the addresses of its internal links in the browser render at 5 seconds of page time, minus those in its raw HTML and minus every address that any crawled page links in its raw HTML. Cookie, chat and share boxes and login, cart and account addresses are left out. A page linked this way that is indexable or that the crawl never reached is a problem; one listed in the sitemap is a warning. Only the rendered pages are compared, a sample of the site; a page whose text appears only after JavaScript runs is left to that finding.
- **Why it matters:** Some of your menu or page links are written by JavaScript in the visitor's browser. Crawlers that do not run JavaScript, some AI crawlers among them, do not see them (ClaudeBot ran no scripts and GPTBot almost none when measured), and Google follows such links late and only some of the time. GPTBot gathers OpenAI's training data; ChatGPT search reads through OAI-SearchBot, which did run scripts when measured, though no AI crawler is sure to.
- **Fix:** Write the menu and the main links into the page's HTML on the server (most site builders have a server-rendered menu option).
- **Can be wrong when:** A sample: only the rendered pages are compared, so on a crawl stopped at its page limit the HTML link may sit on a page not reached (every item is then a warning). Personalised, rotating or test-variant links differ between renders. Links a script adds after 5 seconds of page time are reported as late content, not here. Only the pages rendered for the audit are judged (the home page, the service and deep pages named for the audit, up to two pages the crawl read with no words), not the whole site. Pages the browser could not load, a bot-check page, answers 401, 403 or 429, and a render not read at 5 seconds of page time are left out. A render record made before these reads is not judged.
- **Needs:** render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages link to pages only through links that scripts add"

## Mobile (13 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `mb-viewport-fixed-width` | Pages whose viewport is set to a fixed width | client | medium | no |
| `mb-viewport-several` | Pages with viewport tags that disagree | client | low | no |
| `mb-viewport-settings` | Viewport tags without the usual settings | operator | low | no |
| `mb-image-map` | Pages with image maps | operator | low | no |
| `mb-mobile-alternate` | Separate phone addresses that fail or do not point back | client | medium | no |
| `mb-horizontal-scroll` | Pages wider than a phone screen | client | medium | no |
| `mb-small-text` | Pages with mostly small text on a phone | operator | low | no |
| `mb-screen-cover` | Pages with a box covering much of the phone screen | operator | low | no |
| `mb-parity-title` | Pages with a different title or description on phones | client | medium | no |
| `mb-parity-canonical` | Pages with a different canonical on phones | client | medium | no |
| `mb-parity-schema` | Pages that lose structured data on phones | client | medium | no |
| `mb-parity-content` | Pages with much less text on phones | operator | low | no |
| `mb-parity-links` | Pages with far fewer links on phones | operator | low | no |

### mb-viewport-fixed-width: Pages whose viewport is set to a fixed width

- **Checks:** HTML pages whose viewport tag (the last one, as browsers read it) sets width to a number of pixels instead of device-width.
- **Why it matters:** A fixed width makes phones lay the page out at desktop size and shrink it, so text is tiny and visitors must zoom; Google ranks by the phone version.
- **Fix:** Use <meta name="viewport" content="width=device-width, initial-scale=1"> and a layout that fits phones.
- **Can be wrong when:** Pages with no viewport tag are co-viewport-missing's. A viewport changed later by a script is not seen by the raw crawl.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are set to a fixed desktop width on phones"

### mb-viewport-several: Pages with viewport tags that disagree

- **Checks:** HTML pages with two or more <meta name=viewport> tags whose settings differ (browsers use the last one). Identical copies pass.
- **Why it matters:** Two different viewport settings leave the phone layout to the order of the tags; a plugin or theme change can flip it.
- **Fix:** Keep one viewport tag (width=device-width, initial-scale=1) and remove the others.
- **Can be wrong when:** Copies with the same settings in another order or spacing are the same tag and pass.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "{n} pages have viewport tags that disagree"

### mb-viewport-settings: Viewport tags without the usual settings

- **Checks:** Pages whose viewport tag has no width, an initial-scale other than 1 (or none without width=device-width), or a minimum-scale above 1. Operator only: advice, no fault on its own.
- **Why it matters:** width=device-width, initial-scale=1 is the setting Google's mobile guide shows; minimum-scale limits zooming out.
- **Fix:** Use <meta name="viewport" content="width=device-width, initial-scale=1">.
- **Can be wrong when:** Operator only (no fault on its own). width=device-width without initial-scale passes (browsers start at scale 1 then), and minimum-scale=1 limits nothing. Zoom blocking (user-scalable=no) is ax-zoom-disabled's.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### mb-image-map: Pages with image maps

- **Checks:** HTML pages with a <map> of clickable <area> regions. Operator only: advice, no fault on its own.
- **Why it matters:** Image-map regions sit at fixed pixel positions and do not scale with the image, so they are hard to tap on a phone.
- **Fix:** Replace the image map with ordinary links or buttons over a responsive image.
- **Can be wrong when:** Operator only. A map scaled by a script (imageMapResize) works on phones and is still listed.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### mb-mobile-alternate: Separate phone addresses that fail or do not point back

- **Checks:** Pages with <link rel=alternate media=...> naming a phone version: a phone address that answers an error is a problem; one whose canonical does not name this page is a warning. Only phone addresses the crawl read are judged.
- **Why it matters:** Google pairs a desktop page with its phone page only when both tags agree; a broken phone address loses the phone version in search.
- **Fix:** Make each phone address load, and give it a canonical tag naming the desktop page.
- **Can be wrong when:** Phone addresses the crawl did not read (most: the crawler follows links, not alternate tags) are not judged; if none was read the rule is not measured. 401, 403 and 429 answers are unknown.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages name a phone version that fails or does not point back"

### mb-horizontal-scroll: Pages wider than a phone screen

- **Checks:** Rendered at phone width (412 px), content is wider than the screen: the page scrolls sideways, or the browser had to zoom out to fit it (its visible width grew past the screen's layout width).
- **Why it matters:** Content wider than the screen was a failure of Google's mobile-friendly test; visitors pan sideways or read a shrunken page.
- **Fix:** Give the wide element (named in the note) max-width: 100%, wrap tables in a scrolling box, and use responsive embeds.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. A box the page deliberately scrolls sideways inside (a carousel, a table in a scrolling box) and content the page clips (overflow hidden) do not count. A page with a fixed-width viewport (mb-viewport-fixed-width) or none (co-viewport-missing) is laid out wider on purpose and is not listed here.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages are wider than a phone screen"

### mb-small-text: Pages with mostly small text on a phone

- **Checks:** Rendered at phone width, more than 40% of the visible text is smaller than 12 px (the line of Lighthouse's retired legible-font-size audit). Operator only: not a Google Search line.
- **Why it matters:** Small text makes visitors zoom; Google retired its mobile-friendly test, so no published line remains.
- **Fix:** Use at least 16 px for body text.
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. Footer and legal text are counted like the rest; text in images is not seen.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### mb-screen-cover: Pages with a box covering much of the phone screen

- **Checks:** Rendered at phone width, a fixed or sticky element covers 25% or more of the screen when the page opens (cookie, age and login boxes are left out). Operator only: Google publishes no size.
- **Why it matters:** Google demotes pages whose pop-ups cover the content on phones (intrusive interstitials).
- **Fix:** Use a small banner instead of a pop-up, or open it only after the visitor acts.
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. A tall sticky header, an open menu or a chat button counts when it covers 25%; the note gives the element and its words.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### mb-parity-title: Pages with a different title or description on phones

- **Checks:** The title (a problem) and meta description (a warning) of the phone render compared with the desktop render of the same page (spaces ignored).
- **Why it matters:** Google indexes the phone version: a different phone title is the one that shows in search.
- **Fix:** Serve the same title and description to phones and desktops.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. A page that sends phones to a separate address (an m. site) is not judged here (mb-mobile-alternate). A title that changes on its own (a counter, a test) reads as different. Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds later is not compared. A render record made before the 5-second read is not judged.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages show a different title or description on phones"

### mb-parity-canonical: Pages with a different canonical on phones

- **Checks:** The canonical address of the phone render compared with the desktop render of the same page.
- **Why it matters:** Google indexes the phone version; a different phone canonical sends Google to another address.
- **Fix:** Serve the same canonical tag to phones and desktops (a separate phone page names the desktop page).
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. The same address written differently (a trailing slash) is the same canonical. Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds later is not compared. A render record made before the 5-second read is not judged.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have a different canonical on phones"

### mb-parity-schema: Pages that lose structured data on phones

- **Checks:** JSON-LD types of the desktop render that the phone render of the same page does not have.
- **Why it matters:** Google indexes the phone version: structured data missing there cannot produce rich results.
- **Fix:** Serve the same JSON-LD to phones and desktops.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. Only types are compared, not every property. Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds later is not compared. A render record made before the 5-second read is not judged.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages lose their structured data on phones"

### mb-parity-content: Pages with much less text on phones

- **Checks:** Words of the phone render against the desktop render: under 50% is a problem, under 80% a warning (our own lines). Operator only.
- **Why it matters:** Google indexes the phone version; text left out there is not indexed.
- **Fix:** Serve the same content to phones; hide it in tabs or accordions if space is short (that is fine).
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. Words in tabs and accordions count (they are in the page), so only text the phone page does not have at all lowers the share. Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds later is not compared. A render record made before the 5-second read is not judged.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### mb-parity-links: Pages with far fewer links on phones

- **Checks:** Links of the phone render against the desktop render: fewer than half is a warning (a convention). Operator only.
- **Why it matters:** Links missing on the phone version are links Google's phone crawler does not see.
- **Fix:** Keep the same menu and links on phones (a collapsed menu is fine).
- **Can be wrong when:** Operator only (no search engine publishes a limit). A sample: the pages render-check.py renders at phone width (at most 10, one render each), not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. One render with a generic phone (412 px wide); other phones differ. A menu built only when tapped has no links until then. Both renders are read at 5 seconds of page time in a window as tall as the page; what a script adds later is not compared. A render record made before the 5-second read is not judged.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

## Accessibility (45 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `ax-control-names` | Controls without a name (menus, switches, input buttons) | client | medium | no |
| `ax-color-contrast` | Text with too little colour contrast | client | medium | no |
| `ax-form-labels` | Form fields without a label | client | high | no |
| `ax-link-names` | Links without text | client | high | no |
| `ax-table-headers` | Data tables whose cells are not tied to headers | client | medium | no |
| `ax-touch-targets` | Tap targets smaller than 24 px on a phone | client | low | no |
| `ax-video-captions` | Videos without a captions track | client | low | no |
| `ax-names-other` | Image maps, dialogs, tabs and other widgets without a name | client | medium | no |
| `ax-keyboard` | Parts of the page a keyboard cannot reach | client | medium | no |
| `ax-definition-lists` | Definition lists built wrong | client | low | no |
| `ax-media-motion` | Blinking, scrolling or auto-playing media | client | low | no |
| `ax-frame-titles-unique` | Frames sharing one title | client | low | no |
| `ax-aria-attributes` | ARIA attributes that do not fit their element | client | medium | no |
| `ax-aria-hidden-focus` | Hidden content a keyboard can still focus | client | medium | no |
| `ax-aria-roles` | Misspelled ARIA roles or attributes | client | medium | no |
| `ax-duplicate-aria-ids` | Repeated ids that labels or ARIA point to | client | medium | no |
| `ax-frame-titles` | Frames without a title | client | low | no |
| `ax-image-button-alt` | Image buttons without alt text | client | medium | no |
| `ax-button-names` | Buttons without a name | client | medium | no |
| `ax-hidden-body` | Whole page hidden from screen readers | client | high | no |
| `ax-aria-structure` | ARIA widgets missing their parts | client | medium | no |
| `ax-list-structure` | Lists built wrong | client | low | no |
| `ax-object-alt` | Embedded objects without a text alternative | client | low | no |
| `ax-svg-img-alt` | SVG images without a name | client | low | no |
| `ax-element-lang` | Parts of a page with an invalid language code | client | low | no |
| `ax-main-landmark` | Pages without a main content area | client | low | no |
| `ax-landmark-structure` | Content outside landmarks and nested landmarks | operator | low | no |
| `ax-table-markup` | Table markup details | operator | low | no |
| `ax-accesskeys` | Keyboard shortcuts (accesskey) used twice | operator | low | no |
| `ax-empty-headings` | Empty headings | operator | low | no |
| `ax-multiple-labels` | Form fields with more than one label | operator | low | no |
| `ax-identical-links` | Links with the same text leading to different pages | operator | low | no |
| `ax-label-in-name` | Controls whose spoken name differs from the visible text | operator | low | no |
| `ax-xml-lang-mismatch` | lang and xml:lang naming different languages | operator | low | no |
| `ax-presentation-conflict` | Decorative elements that are still announced | operator | low | no |
| `ax-redundant-alt` | Alt text repeating the text beside it | operator | low | no |
| `ax-fake-table-caption` | Tables using a spanning cell as their caption | operator | low | no |
| `ax-positive-tabindex` | Elements that jump the keyboard order | operator | low | no |
| `ax-axe-other` | Other accessibility problems found by axe | client | medium | no |
| `ax-autocomplete` | Form fields with a wrong or missing autocomplete token | client | low | no |
| `ax-focus-outline-removed` | Stylesheets that hide the keyboard focus outline | operator | low | no |
| `ax-landmarks-missing` | Pages without a header, menu or footer landmark | operator | low | no |
| `ax-skip-link` | Pages without a skip-to-content link | operator | low | no |
| `ax-zoom-disabled` | Pages that stop visitors from zooming | client | medium | no |
| `ax-page-language` | Pages without a valid page language | client | medium | no |

Headings that skip a level: see `ct-heading-skip`. It reads every crawled page's heading sequence (operator only: Google has said heading order is not a ranking matter; axe rates it moderate, best practice).

### ax-control-names: Controls without a name (menus, switches, input buttons)

- **Checks:** Interactive controls built with ARIA roles (menu items, switches, combo boxes, search fields) and <input type=button/submit/reset> that have no name a screen reader can read (axe-core: aria-command-name, aria-input-field-name, aria-toggle-field-name, input-button-name)
- **Why it matters:** A screen reader announces such a control as 'button' or 'edit text' with nothing else: the visitor cannot tell what it does.
- **Fix:** Give each control visible text, an aria-label, or a label linked with aria-labelledby; give input buttons a value.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Controls without a name on {n} of {m} sampled pages"

### ax-color-contrast: Text with too little colour contrast

- **Checks:** Text whose colour against its background is below WCAG's minimum ratio (4.5:1, or 3:1 for large text), measured on the rendered colours (axe-core: color-contrast)
- **Why it matters:** Low-contrast text is hard to read for visitors with weak eyesight and for everyone on a phone in sunlight.
- **Fix:** Darken the text or lighten the background until the pair reaches 4.5:1 (any contrast checker shows the ratio); the note names the elements.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Text over images or gradients cannot be measured and is left out (axe: needs review); disabled controls and logos are exempt in WCAG and in axe.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Text with too little colour contrast on {n} of {m} sampled pages"

### ax-form-labels: Form fields without a label

- **Checks:** Text fields, checkboxes, radio buttons and drop-downs with no label a screen reader can read (a placeholder alone does not count) (axe-core: label, select-name)
- **Why it matters:** Visitors using screen readers or voice control cannot tell what to type, so contact and quote forms lose them.
- **Fix:** Give each field a <label for=...> (or wrap it in the label); aria-label works when no visible label fits the design.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "Form fields without a label on {n} of {m} sampled pages"

### ax-link-names: Links without text

- **Checks:** Links with no text a screen reader can read (an icon or image link with no alt text or aria-label) (axe-core: link-name)
- **Why it matters:** A screen reader reads such a link as 'link' or its address; search engines also read the link text to learn what the target page is about.
- **Fix:** Add text to the link, or alt text to its image, or an aria-label (social icons: 'Facebook').
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Generic text such as 'read more' is lk-generic-anchor's (operator), not this rule.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "Links without text on {n} of {m} sampled pages"

### ax-table-headers: Data tables whose cells are not tied to headers

- **Checks:** Table header cells with no data cells, headers attributes naming cells outside the table, and (in larger tables) data cells with no header (axe-core: th-has-data-cells, td-headers-attr, td-has-header)
- **Why it matters:** A screen reader reads table cells with their column and row headers; without them a price table is a list of numbers.
- **Fix:** Use <th> for header cells (scope=col or scope=row) and keep headers= pointing at cells of the same table.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Layout tables that should have no headers at all (role=presentation) are not data tables.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Data tables whose cells are not tied to headers on {n} of {m} sampled pages"

### ax-touch-targets: Tap targets smaller than 24 px on a phone

- **Checks:** Links, buttons and fields smaller than 24 by 24 px with too little space around them, on the phone-width render (WCAG 2.2's minimum, the line axe uses) (axe-core: target-size)
- **Why it matters:** Small targets close together make visitors tap the wrong link, especially on phones.
- **Fix:** Give menu, footer and icon links at least 24 px of height (padding) or space between them.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Links inside a sentence are exempt (WCAG and axe). Measured at 412 px wide only; the 44 px of WCAG AAA is not used.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Tap targets smaller than 24 px on {n} of {m} sampled pages"

### ax-video-captions: Videos without a captions track

- **Checks:** <video> elements with no <track kind=captions>; axe cannot see captions burned into the picture, so a video without a track is a warning unless axe itself fails it (axe-core: video-caption)
- **Why it matters:** Deaf visitors and visitors with the sound off cannot follow a video without captions.
- **Fix:** Add a captions file (<track kind="captions" src="...vtt">) or burned-in captions, or a transcript beside the video.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Captions burned into the video and transcripts beside it are not seen; embedded YouTube or Vimeo players sit in frames and are not tested.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Videos without captions on {n} of {m} sampled pages"

### ax-names-other: Image maps, dialogs, tabs and other widgets without a name

- **Checks:** Image map areas, role=img elements, <summary> toggles, dialogs, meters, progress bars, tooltips, tree items and tabs with no accessible name (axe-core: area-alt, role-img-alt, summary-name, aria-dialog-name, aria-meter-name, aria-progressbar-name, aria-tooltip-name, aria-treeitem-name, aria-tab-name)
- **Why it matters:** A screen reader cannot say what the widget is or does.
- **Fix:** Add alt text to map areas, aria-label or aria-labelledby to the widget, text to <summary>.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Widgets without a name on {n} of {m} sampled pages"

### ax-keyboard: Parts of the page a keyboard cannot reach

- **Checks:** Scrolling boxes the keyboard cannot reach, frames with tabindex=-1 hiding focusable content, controls nested inside other controls, and pages with no way to skip repeated blocks (no landmark, heading or skip link) (axe-core: scrollable-region-focusable, frame-focusable-content, nested-interactive, bypass)
- **Why it matters:** Visitors who use a keyboard or switch device cannot scroll, open or skip past these parts.
- **Fix:** Make scrolling boxes focusable (tabindex=0), do not put links or buttons inside other links or buttons, and use landmarks or a skip link.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Lighthouse turns nested-interactive off for known false alarms (axe issue 2958): check the listed element.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Parts a keyboard cannot reach on {n} of {m} sampled pages"

### ax-definition-lists: Definition lists built wrong

- **Checks:** <dl> lists holding other elements than <dt>/<dd> groups, and <dt>/<dd> outside a <dl> (axe-core: definition-list, dlitem)
- **Why it matters:** A screen reader announces a broken list wrongly or not as a list.
- **Fix:** Keep only <dt> and <dd> (or <div> groups of them) inside each <dl>.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Definition lists built wrong on {n} of {m} sampled pages"

### ax-media-motion: Blinking, scrolling or auto-playing media

- **Checks:** <blink> and <marquee> elements (problems) and audio or video that plays sound on its own for more than 3 seconds without a way to stop it (a warning) (axe-core: no-autoplay-audio, blink, marquee)
- **Why it matters:** Moving text cannot be read by many visitors and can trigger seizures; sound that starts on its own drowns a screen reader.
- **Fix:** Remove <blink> and <marquee>; start media muted or on a click.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Blinking or scrolling text on {n} of {m} sampled pages"

### ax-frame-titles-unique: Frames sharing one title

- **Checks:** Two or more frames (<iframe>) on a page with the same title attribute (axe-core: frame-title-unique)
- **Why it matters:** Screen reader users choose a frame by its title; two identical titles hide which is which.
- **Fix:** Give each frame its own title ('Map to our office', 'Booking calendar').
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Frames sharing one title on {n} of {m} sampled pages"

### ax-aria-attributes: ARIA attributes that do not fit their element

- **Checks:** aria-* attributes an element's role does not allow, required ones missing, values that are not valid (problems); roles not fitting the element and deprecated roles (warnings) (axe-core: aria-allowed-attr, aria-required-attr, aria-valid-attr-value, aria-prohibited-attr, aria-conditional-attr, aria-braille-equivalent, aria-allowed-role, aria-deprecated-role, aria-text, aria-roledescription)
- **Why it matters:** Wrong ARIA makes a screen reader announce a control wrongly or not at all: no ARIA is better than wrong ARIA.
- **Fix:** Remove the aria-* attributes the note lists, or correct their values; the axe rule id in the note explains each.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "ARIA attributes that do not fit their element on {n} of {m} sampled pages"

### ax-aria-hidden-focus: Hidden content a keyboard can still focus

- **Checks:** Elements hidden from screen readers (aria-hidden=true) that are, or contain, links, buttons or fields the keyboard can still reach (axe-core: aria-hidden-focus)
- **Why it matters:** A keyboard visitor lands on a control the screen reader says nothing about.
- **Fix:** Hide the whole block (display:none or the hidden attribute) or add tabindex=-1 to its focusable parts.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Hidden content a keyboard can still focus on {n} of {m} sampled pages"

### ax-aria-roles: Misspelled ARIA roles or attributes

- **Checks:** role values that are not ARIA roles and aria-* attributes that do not exist (aria-lable) (axe-core: aria-roles, aria-valid-attr)
- **Why it matters:** A screen reader ignores the misspelled role or attribute, so the control is announced wrongly.
- **Fix:** Correct the spelling or remove the attribute (the note names it).
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Misspelled ARIA roles or attributes on {n} of {m} sampled pages"

### ax-duplicate-aria-ids: Repeated ids that labels or ARIA point to

- **Checks:** id values used twice on a page where a <label for>, aria-labelledby or aria-describedby points to them (axe-core: duplicate-id-aria)
- **Why it matters:** The label or description is read for the wrong element, or not at all.
- **Fix:** Make each id that a label or ARIA attribute names unique on the page.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. ids repeated but named by nothing are ct-duplicate-ids' (operator), not this rule; ids inside SVG <defs> are not checked by axe.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Repeated ids that labels point to on {n} of {m} sampled pages"

### ax-frame-titles: Frames without a title

- **Checks:** <iframe> and <frame> elements with no title (or other accessible name) (axe-core: frame-title)
- **Why it matters:** Screen reader users hear 'frame' with no hint of what is inside (a map, a video, a booking form).
- **Fix:** Add title="..." to each <iframe>, saying what it holds.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Hidden tracking frames are exempt when hidden from screen readers.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Frames without a title on {n} of {m} sampled pages"

### ax-image-button-alt: Image buttons without alt text

- **Checks:** <input type=image> buttons with no alt text (axe-core: input-image-alt)
- **Why it matters:** A screen reader cannot say what the button does (send, search, subscribe).
- **Fix:** Add alt="..." naming the action.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Image buttons without alt text on {n} of {m} sampled pages"

### ax-button-names: Buttons without a name

- **Checks:** <button> elements and role=button controls with no text, aria-label or title (icon-only buttons) (axe-core: button-name)
- **Why it matters:** A screen reader announces 'button' and nothing else; menu, search and slider buttons become guesswork.
- **Fix:** Add text (it can be visually hidden) or an aria-label to each icon button.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Buttons without a name on {n} of {m} sampled pages"

### ax-hidden-body: Whole page hidden from screen readers

- **Checks:** aria-hidden="true" on the page's <body> (axe-core: aria-hidden-body)
- **Why it matters:** Screen readers then read nothing of the page; it is usually a pop-up script that failed to clean up.
- **Fix:** Remove aria-hidden from <body>; hide only the content behind a dialog while it is open.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "The whole page is hidden from screen readers on {n} of {m} sampled pages"

### ax-aria-structure: ARIA widgets missing their parts

- **Checks:** Elements with an ARIA role missing the parent or child roles it requires (a tab outside a tablist, a menu without menu items) (axe-core: aria-required-children, aria-required-parent)
- **Why it matters:** The screen reader cannot present the widget as a menu, list or set of tabs.
- **Fix:** Wrap the items in an element with the required role, or remove the roles and use plain HTML.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "ARIA widgets missing their parts on {n} of {m} sampled pages"

### ax-list-structure: Lists built wrong

- **Checks:** <ul> and <ol> holding other elements than <li>, and <li> outside a list (axe-core: list, listitem)
- **Why it matters:** A screen reader announces how many items a list has and lets visitors jump past it; a broken list loses that.
- **Fix:** Put only <li> directly inside <ul> and <ol> (wrap other elements inside an <li>).
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Lists built wrong on {n} of {m} sampled pages"

### ax-object-alt: Embedded objects without a text alternative

- **Checks:** <object> elements with no text alternative (fallback text, aria-label or title) (axe-core: object-alt)
- **Why it matters:** A screen reader cannot say what the embedded file or player is.
- **Fix:** Put a short description inside the <object> or add aria-label.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Embedded objects without a text alternative on {n} of {m} sampled pages"

### ax-svg-img-alt: SVG images without a name

- **Checks:** <svg> elements marked role=img with no <title>, aria-label or aria-labelledby (axe-core: svg-img-alt)
- **Why it matters:** The page says 'this is an image' but gives the screen reader nothing to read.
- **Fix:** Add a <title> as the SVG's first child or an aria-label; decorative SVGs get aria-hidden="true" instead.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "SVG images without a name on {n} of {m} sampled pages"

### ax-element-lang: Parts of a page with an invalid language code

- **Checks:** lang attributes on elements inside the page whose value is not a language code (axe-core: valid-lang)
- **Why it matters:** A screen reader switches pronunciation by the lang code; a wrong one reads the passage with the wrong voice.
- **Fix:** Use a language code (en, es, pt-BR) or remove the attribute.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Invalid language codes inside the page on {n} of {m} sampled pages"

### ax-main-landmark: Pages without a main content area

- **Checks:** Pages with no <main> element (or role=main) are a problem; pages with more than one are a warning (axe-core: landmark-one-main, landmark-no-duplicate-main)
- **Why it matters:** Screen reader users jump straight to the main content with one key; without a <main> they wade through the menu on every page.
- **Fix:** Wrap the page's main content (not the header, menu or footer) in one <main>.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Page builders that wrap everything in a <div> are listed even when the page looks fine: the fix is one template change.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "No main content area on {n} of {m} sampled pages"

### ax-landmark-structure: Content outside landmarks and nested landmarks

- **Checks:** Content outside any landmark region, header/footer/main nested inside another landmark, two page headers or footers, and landmarks of one kind without telling names. Operator only (axe-core: region, landmark-banner-is-top-level, landmark-contentinfo-is-top-level, landmark-main-is-top-level, landmark-no-duplicate-banner, landmark-no-duplicate-contentinfo, landmark-complementary-is-top-level, landmark-unique)
- **Why it matters:** Landmarks let screen reader users jump between the parts of a page.
- **Fix:** Put all content inside header, nav, main, aside or footer; keep one page-level header and footer.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-table-markup: Table markup details

- **Checks:** Empty header cells, scope attributes used wrong, a caption repeating the summary. Operator only (axe-core: empty-table-header, scope-attr-valid, table-duplicate-name)
- **Why it matters:** Small table markup slips that make a screen reader read a table less clearly.
- **Fix:** Give header cells text, use scope=col/row on <th> only.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-accesskeys: Keyboard shortcuts (accesskey) used twice

- **Checks:** accesskey values given to more than one element. Operator only (axe-core: accesskeys)
- **Why it matters:** The shortcut opens only one of the elements, and accesskeys clash with browser shortcuts.
- **Fix:** Give each accesskey its own value, or remove them.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-empty-headings: Empty headings

- **Checks:** Heading elements (H1-H6) with no text a screen reader can read. Operator only (axe-core: empty-heading)
- **Why it matters:** Screen reader users who list a page's headings hear an empty entry.
- **Fix:** Give the heading text, or remove it; an image inside a heading needs alt text.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Headings a slider fills later are empty when axe runs.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-multiple-labels: Form fields with more than one label

- **Checks:** Form fields that two or more <label> elements point to. Operator only (axe-core: form-field-multiple-labels)
- **Why it matters:** Screen readers read only one of the labels, not always the right one.
- **Fix:** Keep one label per field; move extra text to aria-describedby.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-identical-links: Links with the same text leading to different pages

- **Checks:** Links whose text is the same but whose targets differ (axe usually cannot decide and asks for a review). Operator only (WCAG AAA) (axe-core: identical-links-same-purpose)
- **Why it matters:** Two 'Learn more' links to different pages sound the same in a screen reader's list of links.
- **Fix:** Make the link text say where each goes.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-label-in-name: Controls whose spoken name differs from the visible text

- **Checks:** Controls whose aria-label does not contain the text shown on them. Operator only (axe marks the rule experimental) (axe-core: label-content-name-mismatch)
- **Why it matters:** Voice-control users say the words they see; if the control's name differs, the command fails.
- **Fix:** Start the aria-label with the visible text, or remove the aria-label.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-xml-lang-mismatch: lang and xml:lang naming different languages

- **Checks:** <html> elements whose lang and xml:lang attributes name different base languages. Operator only (axe-core: html-xml-lang-mismatch)
- **Why it matters:** Screen readers may pick the wrong pronunciation.
- **Fix:** Make both name the same language, or drop xml:lang.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-presentation-conflict: Decorative elements that are still announced

- **Checks:** Elements marked role=none or role=presentation that are focusable or carry global ARIA attributes, so the role is ignored. Operator only (axe-core: presentation-role-conflict)
- **Why it matters:** The element was meant to be silent but a screen reader still announces it.
- **Fix:** Remove the ARIA attributes and the tabindex from decorative elements.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-redundant-alt: Alt text repeating the text beside it

- **Checks:** Images whose alt text repeats the text of the link or button they sit in. Operator only (axe-core: image-redundant-alt)
- **Why it matters:** A screen reader reads the same words twice.
- **Fix:** Use alt="" for an image next to text that says the same.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-fake-table-caption: Tables using a spanning cell as their caption

- **Checks:** Data tables whose first row is one cell spanning the table instead of a <caption>. Operator only (axe marks the rule experimental) (axe-core: table-fake-caption)
- **Why it matters:** A screen reader does not announce the spanning cell as the table's name.
- **Fix:** Move the text into <caption>.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-positive-tabindex: Elements that jump the keyboard order

- **Checks:** Elements with a tabindex above 0. Operator only (axe best practice) (axe-core: tabindex)
- **Why it matters:** A positive tabindex moves the element ahead of the whole page in the keyboard order.
- **Fix:** Use tabindex="0" and the page's own order.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-axe-other: Other accessibility problems found by axe

- **Checks:** Every other axe-core rule (links told apart by colour only, labels given only by title, text spacing locked, server-side image maps ...), each named in the note; violations rated critical or serious under WCAG A/AA are problems, the rest warnings. Rules another check already covers are left out (image alt text, page title, H1, heading order, meta refresh, zoom, page language)
- **Why it matters:** Each is a barrier for visitors who use screen readers, keyboards or zoom; the axe rule id in the note says which.
- **Fix:** Look up the axe rule id in the note (dequeuniversity.com/rules/axe) for the exact fix.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "Other accessibility problems on {n} of {m} sampled pages"

### ax-autocomplete: Form fields with a wrong or missing autocomplete token

- **Checks:** autocomplete attributes whose value is not a valid token (a problem; axe-core autocomplete-valid), and email or phone fields without the matching token (email, tel) (a warning)
- **Why it matters:** Browsers fill a contact form in one tap when the fields say what they hold; a wrong token fills in the wrong data.
- **Fix:** Use autocomplete="email" on email fields, autocomplete="tel" on phone fields, and only the standard tokens elsewhere.
- **Can be wrong when:** A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. The missing-token part is advice (no fault on its own) and stays a warning; hidden fields are not counted.
- **Needs:** mobile-render · **audience:** client · **scope:** page · **max severity:** low
- **Finding title:** "Form fields with a wrong autocomplete value on {n} of {m} sampled pages"

### ax-focus-outline-removed: Stylesheets that hide the keyboard focus outline

- **Checks:** :focus rules in the page's readable stylesheets that set the outline to none or 0 and draw nothing else (no shadow, border, background, colour or underline), on pages with no :focus-visible style to replace it. Operator only (read from the CSS, not seen on screen)
- **Why it matters:** Keyboard users cannot see where they are on the page without a focus indicator (WCAG 2.4.7).
- **Fix:** Remove outline:none from :focus rules, or give :focus-visible its own visible style.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Stylesheets from other sites cannot be read (counted in the note); a focus style drawn by a pseudo-element or a script is not seen; :focus:not(:focus-visible) is the right pattern and is not counted.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-landmarks-missing: Pages without a header, menu or footer landmark

- **Checks:** Rendered pages with no page header (<header> or role=banner), no navigation (<nav>) or no page footer (<footer> or role=contentinfo), or with several <nav> elements not all named. The main area is ax-main-landmark's. Operator only (axe best practice)
- **Why it matters:** Landmarks let screen reader users jump to the menu or footer with one key.
- **Fix:** Use <header>, <nav> and <footer> for those parts of the template; name each <nav> with aria-label when there are several.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. A <header> or <footer> inside an article or section is not a page landmark (as browsers read it); elements hidden at phone width (a desktop-only menu) are not counted.
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-skip-link: Pages without a skip-to-content link

- **Checks:** Rendered pages whose first three links include no in-page link to an existing target (a skip link), and skip links whose target is missing (axe-core skip-link). Operator only (best practice)
- **Why it matters:** A skip link lets keyboard users pass the menu on every page.
- **Fix:** Add <a href="#main" class="skip-link">Skip to content</a> as the first link, pointing at the main area.
- **Can be wrong when:** Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a full accessibility review. Any in-page link among the first three counts as a skip link; a page with landmarks already offers a way to skip (WCAG accepts either).
- **Needs:** mobile-render · **audience:** operator · **scope:** page · **max severity:** low

### ax-zoom-disabled: Pages that stop visitors from zooming

- **Checks:** HTML pages of the crawl whose viewport tag (the last one, as browsers read it) sets user-scalable=no (or 0) or a maximum-scale under 2, so a phone cannot enlarge the page to 200% (WCAG 1.4.4's line, as axe and Lighthouse read it)
- **Why it matters:** Visitors with weak eyesight enlarge text with two fingers; a page that blocks it is unreadable for them.
- **Fix:** Remove user-scalable=no and maximum-scale from the viewport tag: <meta name="viewport" content="width=device-width, initial-scale=1">.
- **Can be wrong when:** Every crawled page, not a sample. iPhones ignore the setting since iOS 10, Android browsers honour it. A viewport changed later by a script is not seen; pages with no viewport tag are co-viewport-missing's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages stop visitors from zooming"

### ax-page-language: Pages without a valid page language

- **Checks:** HTML pages of the crawl whose <html> element has no lang attribute, an empty one, or one that is not a language code (en, en-US, es); 'en_US' with an underscore is not a code
- **Why it matters:** Screen readers pick their voice and pronunciation from the page language, and browsers offer translation by it.
- **Fix:** Set the language on the <html> tag of the template: <html lang="en">.
- **Can be wrong when:** Every crawled page, not a sample. XHTML pages that declare only xml:lang are listed (the crawl records lang only); a well-formed code that names no real language passes. The Internationalization category points at this rule for the page language.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages do not say which language they are in"

## Internationalization (15 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `in-lang-unknown-code` | Page language codes that name no language or no country | client | medium | no |
| `in-hreflang-bad-code` | Language links with a code Google cannot read | client | medium | no |
| `in-hreflang-relative-url` | Language links written as relative addresses | client | medium | no |
| `in-hreflang-target-broken` | Language links that point at a broken address | client | high | no |
| `in-hreflang-target-redirects` | Language links that point at an address that redirects | client | medium | no |
| `in-hreflang-conflict` | Language links on one page that contradict each other | client | medium | no |
| `in-hreflang-no-self-reference` | Language link sets that leave out the page itself | client | medium | no |
| `in-hreflang-on-noindex-page` | Language versions that tell Google not to index them | client | high | no |
| `in-hreflang-target-not-canonical` | Language links that point at a page whose canonical names another address | client | medium | no |
| `in-hreflang-lang-mismatch` | Pages whose language tag and own hreflang code disagree | client | medium | no |
| `in-hreflang-incoming-bad-code` | Addresses other pages name with an unreadable language code | client | medium | yes |
| `in-hreflang-no-x-default` | Language link sets without x-default | operator | low | no |
| `in-hreflang-x-default-shared` | x-default naming the same page as a language code (to confirm) | operator | low | no |
| `in-hreflang-two-methods` | hreflang declared both in the page and in the HTTP Link header | operator | low | no |
| `in-hreflang-missing-locale-twin` | Pages under a language folder that link to their twin in another language without hreflang | operator | low | no |

Pages without a valid <html lang>: see `ax-page-language`. It judges the <html lang> of every crawled page (missing, empty or not a language code); a well-formed code that names no language or no country is in-lang-unknown-code.

### in-lang-unknown-code: Page language codes that name no language or no country

- **Checks:** The <html lang> of every crawled page that is written as a language code (ax-page-language judges a missing or malformed one): a two-letter language that does not exist (lang="gb", "jp") is a problem; a region that is not a country code (en-UK: the United Kingdom is GB) is a warning.
- **Why it matters:** Screen readers and browser translation read the language from this code; a code that names no language is the same as none.
- **Fix:** Use the language's two-letter code, and a country code after it only when it matters: en, en-GB, ja, pt-BR.
- **Can be wrong when:** Three-letter languages (fil, haw, yue), private-use and old registered tags are not judged; registered groups (EU, UN) and three-digit regions (es-419) are valid in a page language. Deprecated codes browsers still accept (in, iw, ji) pass.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have a language code that names no real language or country"

### in-hreflang-bad-code: Language links with a code Google cannot read

- **Checks:** Every <link rel=alternate hreflang> of indexable pages: an empty value, an underscore (en_US), a language that is not a two-letter ISO 639-1 code, a region that is not a country code (en-UK, es-419) or extra parts are problems; a three-letter language or a group region (EU) is a warning.
- **Why it matters:** Google ignores an hreflang line whose code it cannot read, so that language version drops out of the set.
- **Fix:** Write each code as language or language-COUNTRY: en, en-GB, es-MX, zh-Hant, x-default.
- **Can be wrong when:** Codes compare in any case (en-gb = en-GB). 'uk' alone is Ukrainian, a valid code. Pages that carry noindex are left out (their annotations are moot).
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have language links with codes outside Google's format"

### in-hreflang-relative-url: Language links written as relative addresses

- **Checks:** hreflang links whose href is not a full address with http:// or https:// (/fr/, fr/page, //example.com/fr/).
- **Why it matters:** Google requires fully written addresses in hreflang; a relative one can make it drop the annotation.
- **Fix:** Write every hreflang href in full: https://example.com/fr/.
- **Can be wrong when:** An empty or javascript: href is the broken-target rule's. Pages that carry noindex are left out.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages write their language links as relative addresses"

### in-hreflang-target-broken: Language links that point at a broken address

- **Checks:** hreflang hrefs that are empty, only a #fragment, javascript:, another protocol or not an address, and targets the crawl fetched that answered 404, 410 or a server error (5xx); a target that gave no answer is a warning.
- **Why it matters:** A language version that does not load cannot be shown to anyone, and Google drops the pair.
- **Fix:** Point each hreflang link at the live address of that language version, or remove it.
- **Can be wrong when:** Targets the crawl did not fetch are not judged (none fetched and no bad href = not measured). Answers 401, 403, 429 and other refusals of our crawler are unknown, never broken.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} pages have language links to an address that does not load"

### in-hreflang-target-redirects: Language links that point at an address that redirects

- **Checks:** hreflang targets the crawl fetched that answered with a redirect, and http:// targets on an https page (they redirect on almost every site).
- **Why it matters:** Google wants hreflang to name the final address; a redirect makes it guess which page the pair means.
- **Fix:** Write the final address (the one the redirect lands on) in each hreflang link.
- **Can be wrong when:** A warning only: Google usually follows one redirect. Targets the crawl did not fetch are judged only by their http:// form.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### in-hreflang-conflict: Language links on one page that contradict each other

- **Checks:** On one page: one hreflang code that names two different addresses, or one address named with codes of two different languages (the page itself included).
- **Why it matters:** Google cannot tell which page is for which searchers, and may ignore the whole set.
- **Fix:** Give every language-country code one address, and every address one language.
- **Can be wrong when:** Not a conflict (Google allows them): x-default naming the same address as a language code; one address named for several countries of one language (en-GB and en-IE); the same line written twice. Addresses compare without www., scheme and trailing slash; codes in any case.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have language links that contradict each other"

### in-hreflang-no-self-reference: Language link sets that leave out the page itself

- **Checks:** Indexable pages with hreflang links where no link names the page itself.
- **Why it matters:** Google asks each language version to list every version, itself included; without its own line the page may not be counted in the set.
- **Fix:** Add an hreflang line for the page's own language that points at its own address.
- **Can be wrong when:** A warning only. Addresses compare without www., scheme and trailing slash, so a self line that differs only in those passes (the redirect rule notes an http one). That the other versions link back is cr-hreflang-no-return-link.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### in-hreflang-on-noindex-page: Language versions that tell Google not to index them

- **Checks:** Pages that carry hreflang links and also noindex (robots or googlebot meta tag, or X-Robots-Tag).
- **Why it matters:** A language version marked noindex never shows in search, so the searchers it was made for are sent elsewhere, and its language links are ignored.
- **Fix:** Remove the noindex from the language versions that should be found, or remove their hreflang links.
- **Can be wrong when:** Login, cart and search pages (noindex on purpose) are left out. A page that another crawled page names in its hreflang is a warning here: cr-hreflang-target-noindex already lists that pair by the naming page.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** high
- **Finding title:** "{n} language versions tell Google not to index them"

### in-hreflang-target-not-canonical: Language links that point at a page whose canonical names another address

- **Checks:** hreflang targets the crawl fetched (the page's own line included) that answered 200 and whose canonical tag names a different address.
- **Why it matters:** Google uses hreflang only between canonical pages; a link to a copy is ignored.
- **Fix:** Point each hreflang link at the address the target names as canonical.
- **Can be wrong when:** Addresses compare without www., scheme and trailing slash (the query string counts: a ?utm copy is a copy). Targets that are noindexed are cr-hreflang-target-noindex's; redirecting ones the redirect rule's.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have language links to pages that name another address as canonical"

### in-hreflang-lang-mismatch: Pages whose language tag and own hreflang code disagree

- **Checks:** Indexable pages whose <html lang> names one language and whose own hreflang line (the line that names the page itself) names another; only the language part is compared (en-US = en).
- **Why it matters:** It usually means a template sends the wrong language on one version, and the searchers of that language are shown the wrong page.
- **Fix:** Make the page's <html lang> and its own hreflang code name the same language.
- **Can be wrong when:** A warning only: Google reads the language from the text, not from lang. Pages without lang or without a line for themselves are not judged; x-default is not a language.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium

### in-hreflang-incoming-bad-code: Addresses other pages name with an unreadable language code

- **Checks:** The mirror view of in-hreflang-bad-code: addresses on this site that other crawled pages name in an hreflang line whose code Google cannot read.
- **Why it matters:** The address loses its place in the language set those pages meant to declare.
- **Fix:** Fix the codes on the pages listed in the note.
- **Can be wrong when:** Same as in-hreflang-bad-code. Only addresses on this site are listed.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Overlaps:** in-hreflang-bad-code ships the same fact listed by the page that writes the code. This rule adds no finding of its own.

### in-hreflang-no-x-default: Language link sets without x-default

- **Checks:** Indexable pages with two or more hreflang lines and none of them x-default.
- **Why it matters:** x-default names the page for searchers whose language is not in the set; without it Google picks one.
- **Fix:** Add <link rel=alternate hreflang=x-default href=...> naming the language chooser or the main version.
- **Can be wrong when:** Operator only: x-default is optional (Google recommends it, nothing breaks without it).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### in-hreflang-x-default-shared: x-default naming the same page as a language code (to confirm)

- **Checks:** Indexable pages whose x-default line names the same address as one of their language lines.
- **Why it matters:** Allowed and common (the English page is also the fallback); listed so the operator can confirm it is meant.
- **Fix:** Nothing, when it is meant.
- **Can be wrong when:** Not a fault: a note for the operator.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### in-hreflang-two-methods: hreflang declared both in the page and in the HTTP Link header

- **Checks:** Pages whose answer carries hreflang in a Link header and whose HTML also has hreflang links.
- **Why it matters:** Two places to keep in step; when they drift apart Google sees contradicting sets.
- **Fix:** Keep hreflang in one place: the HTML links, the Link header or the sitemap.
- **Can be wrong when:** Operator only: Google accepts all methods together; it is a maintenance risk, not a fault.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### in-hreflang-missing-locale-twin: Pages under a language folder that link to their twin in another language without hreflang

- **Checks:** Indexable pages with no hreflang lines whose first path folder is their own language (/en/ on an lang=en page) and that link to the same path under another language folder (/en/docs/x to /fr/docs/x).
- **Why it matters:** The site is translated but Google is not told which version is for whom.
- **Fix:** Add hreflang lines for every language version of the page (on each version).
- **Can be wrong when:** Operator only: a guess from the address shape. A language switcher that links to the other language's home page only is not counted. hreflang in the sitemap or the Link header is not read.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## Social (14 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `so-og-title` | Pages without a share title (og:title) | client | low | yes |
| `so-og-description` | Pages without a share description (og:description) | client | low | no |
| `so-og-image` | Pages without a share image (og:image) | client | low | yes |
| `so-share-image-relative` | Share images written as relative addresses | client | medium | no |
| `so-og-image-reachable` | Share images that do not load | client | medium | no |
| `so-og-url-canonical` | Share address (og:url) that names another page | client | medium | no |
| `so-og-shared-text` | Pages that share their share title or description | client | low | no |
| `so-og-image-size` | Declared share image sizes that are not pixel counts | operator | low | no |
| `so-meta-repeated` | Share tags declared twice with different values | operator | low | no |
| `so-twitter-property-attr` | Twitter/X card tags written with property= instead of name= | operator | low | no |
| `so-og-url` | Pages without a share address (og:url), or with one written wrong | operator | low | no |
| `so-twitter-card` | Pages without a Twitter/X card type, or an unknown one | operator | low | no |
| `so-share-buttons` | Articles without share links | operator | low | no |
| `so-profile-links` | No link to the business's social profiles | operator | low | no |

### so-og-title: Pages without a share title (og:title)

- **Checks:** Indexable pages with no og:title tag, or an empty one; a tag written with name= instead of property= is a warning (platforms read it, the Open Graph markup does not define it).
- **Why it matters:** When the page is shared on Facebook, LinkedIn or in a message, the preview headline comes from og:title; without it each platform guesses.
- **Fix:** Add <meta property="og:title" content="..."> to the page template, filled with the page's own title.
- **Can be wrong when:** Facebook falls back to the <title>, so the preview is rarely empty. The name= warning needs extract schema 8.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** build-crawl-report.js finding 'N pages have no share image / title set for social media'. This rule adds no finding of its own.
- **Finding title:** "{n} pages have no share title"

### so-og-description: Pages without a share description (og:description)

- **Checks:** Indexable pages with no og:description tag, or an empty one, or one written with name= instead of property=. All warnings.
- **Why it matters:** The line of text under the share preview comes from og:description; without it platforms use the meta description or the first text they find.
- **Fix:** Add <meta property="og:description" content="..."> to the page template, filled with the page's description.
- **Can be wrong when:** Warnings only: Facebook and LinkedIn fall back to the meta description. The name= case needs extract schema 8.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### so-og-image: Pages without a share image (og:image)

- **Checks:** Indexable pages with no og:image tag (or an empty one); a page that has only twitter:image, or an og:image written with name=, is a warning.
- **Why it matters:** Without og:image the share preview on Facebook, LinkedIn and in messages shows no picture, or a random one from the page.
- **Fix:** Add <meta property="og:image" content="https://.../share.jpg"> to the page template (one picture for the page).
- **Can be wrong when:** X reads twitter:image, so a page with only that shows a picture there (a warning). The name= warning needs extract schema 8.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** build-crawl-report.js finding 'N pages have no share image / title set for social media'. This rule adds no finding of its own.
- **Finding title:** "{n} pages have no share image"

### so-share-image-relative: Share images written as relative addresses

- **Checks:** og:image and twitter:image values that are not a full address: a relative one (/images/share.jpg) is a problem; one without its scheme (//cdn.example.com/x.jpg) is a warning.
- **Why it matters:** Platforms fetch the share image from the value as written; most cannot load a relative address, so the preview shows no picture.
- **Fix:** Write the full address, https:// included, in og:image and twitter:image.
- **Can be wrong when:** Values filled in by JavaScript are not seen by the platforms either.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages write their share image as a relative address"

### so-og-image-reachable: Share images that do not load

- **Checks:** og:image and twitter:image addresses whose answer the crawl already has (an image row, or the optional capped image check, CHECK_IMAGES=N): 404, 410 or a server error, or an answer that is not an image.
- **Why it matters:** Platforms show the preview without a picture when the image does not load.
- **Fix:** Upload the share image again, or point the tag at an image that exists.
- **Can be wrong when:** No extra request is made: a share image the crawl and the image check did not fetch is not judged (none = not measured). Answers 401, 403, 405, 429 are unknown. Pixel size and file size are not judged.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages have a share image that does not load"

### so-og-url-canonical: Share address (og:url) that names another page

- **Checks:** Indexable pages whose og:url names a different page than their canonical (or than their own address when they declare no canonical). A difference only in http/https, www. or the trailing slash is a warning.
- **Why it matters:** Platforms file shares and likes under og:url: shares of this page are counted for, and preview, the other page.
- **Fix:** Set og:url to the page's canonical address, written exactly the same way.
- **Can be wrong when:** Pages without og:url are not judged here (so-og-url, operator). Numbered list pages (page 2, 3 ...) are left out: themes often point them at page 1.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** medium
- **Finding title:** "{n} pages give social platforms another address than their canonical"

### so-og-shared-text: Pages that share their share title or description

- **Checks:** Indexable pages that name themselves as the main version and whose og:title or og:description is the same as another such page's (case and extra spaces ignored), per language. The first page of each group is not listed. Warnings.
- **Why it matters:** Every share of these pages shows the same headline or text, so people cannot tell them apart in a feed.
- **Fix:** Fill og:title and og:description from each page's own title and description in the template.
- **Can be wrong when:** Warnings only. Numbered list pages, category, tag and author lists (also as ?author=, ?s= addresses) are skipped.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low

### so-og-image-size: Declared share image sizes that are not pixel counts

- **Checks:** og:image:width and og:image:height values that are not whole numbers. Whether they match the real image is not measured: the crawl does not read image pixel sizes.
- **Why it matters:** Platforms use the declared size to lay out the preview before the image loads.
- **Fix:** Write the image's real width and height in pixels: 1200 and 630.
- **Can be wrong when:** Operator only (advice). Only the declared numbers are judged; a declared size that differs from the real image is not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-meta-repeated: Share tags declared twice with different values

- **Checks:** og:, twitter:, article: and fb: tags written more than once on a page with different values (the Open Graph array tags, og:image and its sizes, og:video, og:audio, og:locale:alternate, article:tag and article:author, are allowed to repeat).
- **Why it matters:** Each platform picks a different one of the two (Facebook the first, others the last).
- **Fix:** Remove the extra tag; usually two plugins (theme and SEO plugin) both write it.
- **Can be wrong when:** Operator only (the preview still works).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-twitter-property-attr: Twitter/X card tags written with property= instead of name=

- **Checks:** twitter: tags declared with the property attribute.
- **Why it matters:** X reads them, but its card markup is name=; other tools may not.
- **Fix:** Write <meta name="twitter:card" ...>.
- **Can be wrong when:** Operator only: X accepts property= (no visible fault).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-og-url: Pages without a share address (og:url), or with one written wrong

- **Checks:** Indexable pages with no og:url, an og:url that is not a full http(s) address, or one written with name=.
- **Why it matters:** og:url is the address platforms file the share under; without it they use the shared address as is.
- **Fix:** Add <meta property="og:url" content="https://..."> with the page's canonical address.
- **Can be wrong when:** Operator only: without og:url platforms use the shared address, which works. An og:url that names another page is so-og-url-canonical (client).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-twitter-card: Pages without a Twitter/X card type, or an unknown one

- **Checks:** Indexable pages with no twitter:card tag (or an empty one), or a value other than summary, summary_large_image, app or player.
- **Why it matters:** twitter:card tells X which preview to draw; an unknown value is ignored.
- **Fix:** Add <meta name="twitter:card" content="summary_large_image">.
- **Can be wrong when:** Operator only: X draws a small preview from the Open Graph tags without twitter:card.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-share-buttons: Articles without share links

- **Checks:** Indexable pages marked as articles (Article, BlogPosting or NewsArticle JSON-LD) with no link to a platform's share address (facebook.com/sharer, x.com/intent, linkedin.com/sharing ...).
- **Why it matters:** Readers share what is one tap away.
- **Fix:** Add share links for the platforms the readers use.
- **Can be wrong when:** Operator only (social links are never a finding). Share buttons drawn by a script (AddToAny, ShareThis) are not seen in the page code.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### so-profile-links: No link to the business's social profiles

- **Checks:** Site level: no crawled page links to a profile on a social platform (an address with a path, not a share link) and no JSON-LD sameAs names one. Links to a platform's home page are counted apart.
- **Why it matters:** Profiles linked from the site and in sameAs help Google tie the business to its accounts.
- **Fix:** Link the real profiles in the footer and list them in the Organization sameAs.
- **Can be wrong when:** Operator only (social links are never a finding; some sites link a platform's home page in the footer without having an account there). Links drawn by a script are not seen.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

## E-E-A-T (16 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `ee-about-page` | No About page | client | low | no |
| `ee-contact-page` | No way to contact the business | client | medium | no |
| `ee-privacy-page` | No privacy policy | client | low | no |
| `ee-nap-consistency` | One business name with several phone numbers or street addresses in the structured data | client | low | yes |
| `ee-affiliate-disclosure` | Pages with affiliate links and no disclosure | operator | low | no |
| `ee-author-byline` | Articles without an author | operator | low | no |
| `ee-author-expertise` | Article authors given by name only | operator | low | no |
| `ee-citations` | Articles that link out but never to a recognised source | operator | low | no |
| `ee-content-dates` | Articles without a published or updated date | operator | low | no |
| `ee-ymyl-topics` | Pages on money, health, legal or safety topics (for the operator) | operator | low | no |
| `ee-disclaimers` | Money, health or legal pages without a disclaimer | operator | low | no |
| `ee-editorial-policy` | Sites with articles and no editorial policy | operator | low | no |
| `ee-physical-address` | Local business sites with no street address in the markup | operator | low | yes |
| `ee-terms-page` | No terms of service page | operator | low | no |
| `ee-trust-signals` | Trust marks found on the site (for the operator) | operator | low | no |
| `ee-geo-meta` | Local business pages without geo meta tags | operator | low | no |

### ee-about-page: No About page

- **Checks:** Site level, business sites only: no crawled address and no link on a crawled page (address or link text) names an About page (about, about us, who we are, our story, our team).
- **Why it matters:** Visitors and Google look for who stands behind a business; an About page is where they find it.
- **Fix:** Add an About page (who you are, how long you have done this, where you work) and link it in the menu or footer.
- **Can be wrong when:** Not measured when the crawl stopped at its page limit, when the site is not in English, or when the crawl shows no business (no local evidence and no Organization markup with its own address or phone: blogs, news sites and directories are not judged). An About section on the home page with no page or link of its own is listed.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low
- **Finding title:** "Your site has no About page"

### ee-contact-page: No way to contact the business

- **Checks:** Site level, business sites only: no Contact page (address or link text: contact, contact us, get in touch), no click-to-call or email link and no form with text fields on any crawled page.
- **Why it matters:** A visitor who wants to hire you has no way to reach you, and Google's quality raters look for contact details first.
- **Fix:** Add a Contact page with the phone number, an email address or a form, and link it in the menu.
- **Can be wrong when:** A phone number written as plain text (no tel: link) is not seen here; check 9 reads the phone numbers. Not measured on a capped crawl that found nothing, on a non-English site, or when the crawl shows no business. Search forms do not count as contact forms.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "Your site gives visitors no way to contact you"

### ee-privacy-page: No privacy policy

- **Checks:** Site level, business sites only: no crawled address and no link on a crawled page names a privacy policy (the word privacy in the address or the link text; a policy hosted by a policy service counts).
- **Why it matters:** A site that takes names, emails or phone numbers through a form is expected, and in many places required, to say what it does with them.
- **Fix:** Publish a privacy policy page and link it in the footer of every page.
- **Can be wrong when:** Not measured on a capped crawl that found nothing, on a non-English site (datenschutz, privacidad addresses are still found), or when the crawl shows no business.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** low
- **Finding title:** "Your site has no privacy policy"

### ee-nap-consistency: One business name with several phone numbers or street addresses in the structured data

- **Checks:** Across the crawl's JSON-LD: an object with a name that is given more than one phone number or street address on different pages (or in one page). Warnings.
- **Why it matters:** Google cross-checks the name, address and phone on the site with the business profile; two of them make it unsure which is right.
- **Fix:** Use one phone number and one address per location name in the markup, the ones on the business profile.
- **Can be wrong when:** Different names are different places (branches named by city pass). A business with branches under one name is listed: confirm before calling it a fault. Phone numbers compare by their last 10 digits.
- **Needs:** crawl · **audience:** client · **scope:** page · **max severity:** low
- **Overlaps:** check 9 (the phone numbers shown across the site) and check 16 (the home page schema's phone and address). This rule adds no finding of its own.

### ee-affiliate-disclosure: Pages with affiliate links and no disclosure

- **Checks:** Pages with affiliate links (rel=sponsored, an Amazon tag=, a known affiliate network's address) whose visible text carries no disclosure (affiliate link, we earn a commission, as an Amazon Associate, sponsored).
- **Why it matters:** The FTC and most networks require a clear disclosure near affiliate links; Google's raters look for it.
- **Fix:** Add a short disclosure near the top of the page: 'This post contains affiliate links; we may earn a commission.'
- **Can be wrong when:** Operator only (advice). A disclosure on a separate page or in an image is not seen; English words only.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-author-byline: Articles without an author

- **Checks:** Indexable pages marked as articles (Article, BlogPosting, NewsArticle JSON-LD) with no author in the markup, no <meta name=author>, no rel=author link and no element named author or byline.
- **Why it matters:** Readers and Google's raters want to know who wrote a piece.
- **Fix:** Show the writer's name on each article, linked to an author page, and add it to the Article markup.
- **Can be wrong when:** Operator only (authorship is advice). sd-article warns on a missing author in the markup alone.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-author-expertise: Article authors given by name only

- **Checks:** Articles whose markup names an author as plain text, or as a Person with none of url, sameAs, jobTitle, description, knowsAbout, alumniOf or hasCredential.
- **Why it matters:** A name alone does not show who the writer is or why they know the subject.
- **Fix:** Give the author an author page (url) and their profiles (sameAs) in the Article markup.
- **Can be wrong when:** Operator only (advice). Articles with no author in the markup are not judged (none = not measured); a bio shown on the page but not in the markup is not seen.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-citations: Articles that link out but never to a recognised source

- **Checks:** Articles whose own text (not the header, footer, menu or sidebar) links to other sites, none of them a government, university or research address or a major reference or news site. Articles with no outbound link pass.
- **Why it matters:** Citing primary sources is one of the things Google's raters look for on informational pages.
- **Fix:** Link the claims to their sources: the study, the agency page, the standard.
- **Can be wrong when:** Operator only (advice; the source list is a guess at 'authoritative'). Links to social platforms and the site's own other domains count as outbound.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-content-dates: Articles without a published or updated date

- **Checks:** Articles with no datePublished or dateModified in their markup, no article:published_time or article:modified_time tag and no <time datetime> in the article.
- **Why it matters:** Readers and Google use the date to judge whether the piece is current.
- **Fix:** Show the date on the page and add datePublished and dateModified to the Article markup.
- **Can be wrong when:** Operator only (advice). sd-article warns on a missing datePublished in the markup alone. The article: tags need extract schema 8 (before it, only the markup and <time> are read).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-ymyl-topics: Pages on money, health, legal or safety topics (for the operator)

- **Checks:** Indexable pages whose title, H1 or address names a 'your money or your life' topic (health, money, legal, safety). Listed, not judged.
- **Why it matters:** Google's raters hold these topics to a higher standard (authorship, sources, disclaimers).
- **Fix:** Nothing by itself; check the author, sources and disclaimer of these pages.
- **Can be wrong when:** Operator only: a note, never a fault. Word lists in English; a pest control page about 'treatments' is listed under health.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-disclaimers: Money, health or legal pages without a disclaimer

- **Checks:** Indexable pages ee-ymyl-topics lists under health, money or legal whose visible text carries no disclaimer (disclaimer, not medical/legal/financial advice, for informational purposes only, consult a doctor/attorney).
- **Why it matters:** Readers should know the page is not personal advice; Google's raters look for it on these topics.
- **Fix:** Add a short disclaimer to these pages (or to their template).
- **Can be wrong when:** Operator only (advice): a business's own service page (a law firm's 'divorce lawyer' page) needs no disclaimer. English words only.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ee-editorial-policy: Sites with articles and no editorial policy

- **Checks:** Site level: the crawl has article pages (Article, BlogPosting, NewsArticle JSON-LD) and no crawled address or link names an editorial policy, fact-checking or corrections page.
- **Why it matters:** Publishers explain how they write and correct their pieces; Google's raters look for it on news and advice sites.
- **Fix:** Publish a short editorial policy page and link it in the footer.
- **Can be wrong when:** Operator only (advice): a business blog needs no editorial policy.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ee-physical-address: Local business sites with no street address in the markup

- **Checks:** Site level, sites site_identity calls local: no JSON-LD object on any crawled page carries a streetAddress.
- **Why it matters:** The address ties the site to the business profile and to the area it serves.
- **Fix:** Add the street address (PostalAddress) to the LocalBusiness markup, the one on the business profile.
- **Can be wrong when:** Operator only: service-area businesses hide their address on purpose (Google allows it). An address shown only as text is not seen here.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low
- **Overlaps:** check 16 (the home page schema's phone and address) and sd-local-business. This rule adds no finding of its own.

### ee-terms-page: No terms of service page

- **Checks:** Site level: no crawled address and no link names terms of service, terms of use or terms and conditions.
- **Why it matters:** Sites that sell or take bookings online usually state their terms.
- **Fix:** Publish the terms and link them in the footer.
- **Can be wrong when:** Operator only (advice): a local service business needs no terms page. A capped crawl that found none is not measured.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ee-trust-signals: Trust marks found on the site (for the operator)

- **Checks:** Site level: links to review platforms, and image alt text or link text naming certifications, licences, awards or security seals. The kinds found are listed in the note; none of them found is a warning.
- **Why it matters:** Visitors look for proof that others trust the business.
- **Fix:** Show the real reviews, licences and memberships, and link to the review profiles.
- **Can be wrong when:** Operator only (trust signals are advice). Marks drawn by a script or shown as an image without alt text are not seen; star ratings are not read.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ee-geo-meta: Local business pages without geo meta tags

- **Checks:** Pages whose JSON-LD names a LocalBusiness type and that carry no geo.position, geo.placename, geo.region or ICBM meta tag.
- **Why it matters:** Some directories and older tools read these tags.
- **Fix:** Optional: add <meta name=geo.position content="lat;long"> and geo.region.
- **Can be wrong when:** Operator only: Google does not read geo meta tags; the coordinates belong in the LocalBusiness markup (geo).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

## AI/GEO Readiness (13 rules)

| id | name | audience | max severity | overlaps an existing check |
|---|---|---|---|---|
| `ai-search-bots-blocked` | robots.txt blocks AI search crawlers from the home page | client | medium | no |
| `ai-content-signal` | robots.txt Content-Signal lines that are malformed or contradict the Disallow rules | operator | low | no |
| `ai-llms-txt` | No llms.txt referenced or fetched (for the operator) | operator | low | no |
| `ai-noai-directives` | Pages that carry noai or noimageai (for the operator) | operator | low | no |
| `ai-semantic-html` | Pages with no <main> or <article> element | operator | low | no |
| `ai-content-structure` | Long pages with no subheadings | operator | low | no |
| `ai-schema-drift` | Markup headlines that share no word with the page's title or H1 | operator | low | no |
| `ai-agents-md` | AGENTS.md that is a page, not the file | operator | low | no |
| `ai-well-known-agent` | Agent manifests under .well-known that are a page, not the file | operator | low | no |
| `ai-robots-license` | robots.txt License addresses that do not lead to a licence | operator | low | no |
| `ai-markdown-home` | Markdown version of the home page that is a page, not Markdown | operator | low | no |
| `ai-markdown-pages` | Markdown versions of pages that are a page, not Markdown | operator | low | no |
| `ai-pay-per-crawl` | Pages that answered 402 Payment Required | operator | low | no |

### ai-search-bots-blocked: robots.txt blocks AI search crawlers from the home page

- **Checks:** Site level: robots.txt rules that stop the crawlers AI answer engines use to read a page for a user (OAI-SearchBot and ChatGPT-User, PerplexityBot, Claude-SearchBot, DuckAssistBot, Applebot ...) from fetching the home page, by name or through User-agent: *. All of them blocked is a problem; some is a warning. Training crawlers (GPTBot, CCBot, ClaudeBot, Google-Extended ...) blocked are listed in the note and never counted.
- **Why it matters:** A page those crawlers may not read cannot be quoted or linked in ChatGPT search, Perplexity, Claude or Siri answers.
- **Fix:** Remove the Disallow lines for the AI search crawlers you want to be found by (training crawlers can stay blocked).
- **Can be wrong when:** Blocking can be a deliberate choice (some hosts add these lines by default: confirm with the owner). robots.txt that blocks every crawler, Google included, is cr-robots-blocked-page (always serious), not repeated here. robots.txt answering 401/403/429/5xx is unknown.
- **Needs:** crawl · **audience:** client · **scope:** site · **max severity:** medium
- **Finding title:** "robots.txt blocks AI search crawlers from your home page"

### ai-content-signal: robots.txt Content-Signal lines that are malformed or contradict the Disallow rules

- **Checks:** Site level: Content-Signal lines whose keys are not search, ai-input or ai-train or whose values are not yes or no, and ai-train=yes while a training crawler (GPTBot, CCBot, Google-Extended, ClaudeBot, Bytespider) is blocked from the home page.
- **Why it matters:** The line is meant to state the site's AI policy; a malformed or contradicting one states nothing.
- **Fix:** Write Content-Signal: search=yes, ai-input=yes, ai-train=no (yes or no each) and keep it in step with the Disallow lines.
- **Can be wrong when:** Operator only: Google ignores the line. No Content-Signal line passes.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ai-llms-txt: No llms.txt referenced or fetched (for the operator)

- **Checks:** Site level: no crawled page links to an llms.txt file (<a>, <link rel=llms>, <meta name=llms>) and the crawl did not fetch one. An entry in the sitemap files counts as a reference.
- **Why it matters:** Some AI tools read /llms.txt as a summary of the site.
- **Fix:** Optional: publish /llms.txt.
- **Can be wrong when:** Operator only (llms.txt is never a finding, and listing it in the sitemap is fine). The file itself is not requested. <link rel=llms> and <meta name=llms> need extract schema 8.
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ai-noai-directives: Pages that carry noai or noimageai (for the operator)

- **Checks:** Pages whose robots meta tags or X-Robots-Tag headers say noai or noimageai. Listed, not judged.
- **Why it matters:** They ask AI tools not to use the page or its images; worth knowing when the owner wants AI visibility.
- **Fix:** Nothing, when it is meant.
- **Can be wrong when:** Operator only: a note. Google and most AI crawlers do not read these words.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-semantic-html: Pages with no <main> or <article> element

- **Checks:** Indexable pages whose code has neither a <main> nor an <article> element (the note lists the other HTML5 section elements found).
- **Why it matters:** Answer engines and screen readers find the page's own content faster when it sits in <main> or <article>.
- **Fix:** Wrap the page's own content in <main> (and each post in <article>) in the template.
- **Can be wrong when:** Operator only: Google reads pages without these elements. The accessibility side is ax-main-landmark (on the rendered sample).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-content-structure: Long pages with no subheadings

- **Checks:** Indexable pages of 300 visible words or more with no H2 to H6.
- **Why it matters:** Answer engines quote passages; subheadings mark where a passage starts and what it answers.
- **Fix:** Break the text into sections with H2 subheadings that say what each section answers.
- **Can be wrong when:** Operator only: 300 words is a convention, not a limit.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-schema-drift: Markup headlines that share no word with the page's title or H1

- **Checks:** Indexable pages whose Article headline or Product name in the JSON-LD shares no word of four letters or more with the page's title and H1.
- **Why it matters:** Markup that describes another page (a template copied across pages) misleads the tools that read it.
- **Fix:** Fill the markup's headline and name from the page's own title.
- **Can be wrong when:** Operator only: a word test, not a meaning test (a translated title or an abbreviation is listed). Other markup properties are not compared with the visible text (the crawl keeps no page text).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-agents-md: AGENTS.md that is a page, not the file

- **Checks:** An /AGENTS.md address the crawl fetched that answers with an HTML page or 404.
- **Why it matters:** Coding agents read AGENTS.md as instructions; an HTML fallback gives them a web page instead.
- **Fix:** Optional: publish AGENTS.md as plain text, or leave it out.
- **Can be wrong when:** Operator only (advice for software sites). Not measured unless the crawl fetched it.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-well-known-agent: Agent manifests under .well-known that are a page, not the file

- **Checks:** /.well-known/ agent or MCP manifests (agent.json, agent-card.json, mcp.json, mcp) the crawl fetched that answer with an HTML page or 404.
- **Why it matters:** Agents read these files to learn what a site offers them.
- **Fix:** Optional: serve the manifest as JSON, or leave it out.
- **Can be wrong when:** Operator only. Not measured unless the crawl fetched one.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-robots-license: robots.txt License addresses that do not lead to a licence

- **Checks:** Site level: License: lines in robots.txt whose address the crawl fetched and that answered 404/410 or with an HTML page.
- **Why it matters:** The line points AI crawlers at the site's licence terms (RSL); a dead address states nothing.
- **Fix:** Point the License line at the licence document, or remove it.
- **Can be wrong when:** Operator only. No License line passes; a License address the crawl did not fetch is not measured (no extra request).
- **Needs:** crawl · **audience:** operator · **scope:** site · **max severity:** low

### ai-markdown-home: Markdown version of the home page that is a page, not Markdown

- **Checks:** /index.md (the Markdown version of the home page) when the crawl fetched it: an HTML page or 404.
- **Why it matters:** Some AI tools ask for a Markdown version of a page; an HTML fallback gives them the full page code.
- **Fix:** Optional: serve /index.md as text/markdown, or leave it out.
- **Can be wrong when:** Operator only. The crawl never asks for Markdown (Accept: text/markdown): not measured unless it fetched /index.md.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-markdown-pages: Markdown versions of pages that are a page, not Markdown

- **Checks:** .md addresses other than /index.md, /AGENTS.md and README.md that the crawl fetched: an HTML page or 404.
- **Why it matters:** Same as the home page's Markdown version.
- **Fix:** Optional: serve each .md version as text/markdown, or remove the links to it.
- **Can be wrong when:** Operator only. Not measured unless the crawl fetched a .md address.
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low

### ai-pay-per-crawl: Pages that answered 402 Payment Required

- **Checks:** Crawled addresses that answered 402 (a pay-per-crawl gate asking crawlers to pay).
- **Why it matters:** Crawlers that do not pay never read these pages; the owner should know the gate is on.
- **Fix:** Confirm the pay-per-crawl setting with the host (Cloudflare) if search crawlers should read the pages.
- **Can be wrong when:** Operator only. Whether the answer carried payment terms is not recorded (the crawl keeps a fixed set of headers).
- **Needs:** crawl · **audience:** operator · **scope:** page · **max severity:** low
