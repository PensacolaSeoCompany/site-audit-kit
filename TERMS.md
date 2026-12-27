# Terms of use

Read this before you run the kit or act on one of its reports.

## What the report is

- **It is an automated audit.** A program read your site and wrote the report. It can miss problems,
  and it can flag things that are not problems.
- **No guarantee.** Nothing in the report promises better rankings, more traffic, more leads or more
  revenue.
- **Some advice may not apply to you.** A finding can be correct in general and still be wrong for
  your business, your site or your situation. Check with your web person before you change anything.
- **You decide.** You choose which changes to make. The template creator and the bot that ran the
  audit are not responsible for any loss of traffic, rankings, leads or revenue that comes from
  following, or not following, the report.

## What the kit does to your site

- **It is built to change nothing on your site.** The kit itself sends only GET and HEAD requests. It never
  logs in, fills in a form or edits anything. A few pages are also opened in a real browser, where the page's
  own scripts run: they may send a request to fetch their content while the page loads, as they do for any
  visitor. The kit blocks form sends, beacons, PUT, PATCH and DELETE there, and after a test click it blocks
  POST too. This holds when a browser step ends by itself and when it is told to stop (it ran past its time
  limit, or you stopped it with Ctrl-C or an ordinary `kill`): the step ends its browser first. One step does
  not: when the full audit's time limit stops the page-speed step, Lighthouse is not stopped with it, because
  it runs in a process group of its own. It runs on, with the same blocks in place, until it is done or its own
  time limit per tier (5 minutes by default) ends it. If a step is killed outright (`kill -9`, or the
  system kills it for lack of memory), its browser is killed a moment later on Linux, and a request it was
  holding back or one the page sends in that moment can still go out; on other systems that browser can stay
  running with nothing blocked any more, and then everything the page sends goes out until you end it. The same
  as on other systems holds on Linux for a browser that the render check started through a set-user-ID launcher
  (a snap-packaged Chromium, for example): Linux drops the parent-death signal there.
- **It is polite.** By default it reads at most 500 pages, 2 requests at a time, let go at least 1 second
  apart (they can arrive at your site slightly closer together than that, more so when the machine that runs
  the kit is busy; the rate over time stays the same), obeys robots.txt (and its Crawl-delay), and identifies
  itself as `GrokBot-SiteAudit (+https://github.com/PensacolaSeoCompany/site-audit-kit)`.

## Consent

Crawl a site only if you own or manage it, or its owner gave you permission. A bot that uses this kit
must ask "Do you own or manage this site, or have permission to audit it?" and wait for a yes before
each crawl.

## Your data

The crawl data and the reports stay on the computer that ran the audit. They are not sent to the
template creator or to anyone else. You choose whether to share a report.

## Licence

The kit is free software under the MIT licence. See [LICENSE](LICENSE). The software is provided
"as is", without warranty of any kind.
