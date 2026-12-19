"""The browser render of this audit, read once for the rendering, mobile and file-redirect rules.

render-check.py (step 4 of run-full-audit.sh) writes <case>/render.json (schema render.v1) for the pages it renders:
the home page, the service and deep pages the operator named, and up to two pages the crawl read with no words; ten
at most get a phone-width render. rules/run.py hands it over as crawl["_render"] (--render FILE; by default
render.json beside --out). Nothing here starts a browser.

sample(ctx)  -> [Page] the rendered pages a rule may judge, or NotMeasured with the reason:
                no render record for this run; a record of another site or from another day than the crawl
                (more than 3 days apart); Chrome went direct while the crawl used a proxy with a password
                (render-check.py prints RENDER TRANSPORT MISMATCH: the render may be the firewall's page); no page
                rendered. A page is left out (with its reason) when the render failed, Chrome got a near-empty page
                while the raw HTML was full (RENDER BLOCKED), the render is a bot-check page, or the browser's answer
                for the page was not 200 (401, 403 and 429 are unknown, never a fault).
phone(ctx)   -> [Page] the same, for rules that need the phone-width render.
pairs(ctx)   -> [Page] pages with both renders judged (the desktop vs phone parity rules).
timed_sample(ctx), timed_pairs(ctx) -> the same, only pages whose render was read the way Google's renderer reads a
                page (at 5,000 ms of page time, in a window stretched to the page's height; render-check.py
                records desktop.clock and phone.clock). An older record (read after 8 to 10 s in a fixed
                window) raises NotMeasured for the rules that judge that read: the content verdict, the link count,
                the files and console of the render, and the desktop vs phone parity rules.
snapped(ctx, need) -> [Page] of timed_sample(ctx) whose render holds the item-by-item reads named in need
                ('snap' = the 5 s read, 'late' = the late read, 'scrolled' = the scroll read, 'raw' = the raw HTML's link
                addresses). NotMeasured when no page has them (an older render record).
Page.snap(which) -> Snap of one read ('snap', 'late' or 'scrolled'), None when the record has none.
SAMPLED DATA: every rule's share is of the pages judged in the sample (sampled data is
scaled by its sample); the note says "N of M rendered pages".
"""
from datetime import datetime, timezone

from rules.core import NotMeasured
from rules.context import url_key, bare_host

FRESH_DAYS = 3
VERDICT_MS = 5000        # render-check.py VERDICT_MS
UNKNOWN_ST = (401, 403, 406, 429)


def _iso(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


class Snap:
    """One item-by-item read of the desktop render (render-check.py SNAP_JS): blocks {hash: (shape, words)},
    the same-site link addresses, the text samples it kept (the blocks an earlier read lacked), and whether a list was
    cut (capped)."""

    def __init__(self, d):
        self.blocks = {b[0]: (b[1], b[2]) for b in d.get("blocks") or [] if isinstance(b, list) and len(b) == 3}
        self.shapes = {v[0] for v in self.blocks.values()}
        self.links = [u for u in d.get("links") or [] if isinstance(u, str)]
        self.samples = d.get("samples") or {}
        self.capped = bool(d.get("capped"))
        self.t0 = d.get("t0")
        self.pinned_blocks = set(d.get("pinned_blocks") or [])      # inside a fixed or sticky element
        self.pinned_links = set(d.get("pinned_links") or [])


class Page:
    """One rendered page: rec = its render.json row; row = the crawl's row for the same address (None when the crawl
    did not read it)."""

    def __init__(self, rec, row):
        self.rec, self.row = rec, row
        self.url = rec.get("url") or ""
        self.raw = rec.get("raw") or {}
        self.desktop = rec.get("desktop") or {}
        self.phone = rec.get("phone") or {}

    def snap(self, which="snap"):
        """The 5 s read ('snap'), the late read ('late') or the scroll read ('scrolled') item by item."""
        d = self.desktop.get("snap") if which == "snap" else (self.desktop.get(which) or {}).get("snap")
        return Snap(d) if isinstance(d, dict) and not d.get("error") and "blocks" in d else None

    def control(self):
        """The no-scroll control read (a second load, never scrolled, read at the scroll read's
        page time), None when it was not made (the scroll read added nothing) or failed."""
        d = (self.desktop.get("scrolled") or {}).get("control")
        return Snap(d) if isinstance(d, dict) and not d.get("error") and "blocks" in d else None

    @property
    def raw_links(self):
        """The same-site link addresses of render-check.py's own raw fetch, None on an older record."""
        v = self.raw.get("link_targets")
        return v if isinstance(v, list) else None


def _crawl_time(ctx):
    from rules.performance import crawl_time
    return crawl_time(ctx)


def _load(ctx):
    if hasattr(ctx, "_memo_render"):
        if isinstance(ctx._memo_render, NotMeasured):
            raise ctx._memo_render
        return ctx._memo_render
    rd = ctx.crawl.get("_render")
    res = None
    if rd is None:
        res = NotMeasured("rules/run.py was not given this run's browser render (render.json, step 4)")
    elif rd.get("_error"):
        res = NotMeasured("the browser render record could not be read")
    elif rd.get("masking_error"):
        res = NotMeasured("the browser render could not be masked for passwords and keys, so render-check.py stored "
                          "none of it")
    elif rd.get("schema") != "render.v1":
        res = NotMeasured("the browser render record is not in a form this check reads")
    elif not rd.get("pages"):
        res = NotMeasured("the browser render record holds no page")
    else:
        seed = rd.get("seed") or (rd["pages"][0].get("url") if rd.get("pages") else "")
        h = bare_host(seed)
        ct, gt = _crawl_time(ctx), _iso(rd.get("generated"))
        if h != ctx.site and not h.endswith("." + ctx.site):
            res = NotMeasured(f"the browser render is of {h or 'an unknown site'}, not {ctx.site}")
        elif ct and gt and abs((gt - ct).total_seconds()) > FRESH_DAYS * 86400:
            res = NotMeasured(f"the browser render is from {gt:%Y-%m-%d}, the crawl from {ct:%Y-%m-%d}")
        elif (rd.get("transport") or {}).get("chrome_direct"):
            res = NotMeasured("the crawl went through a proxy that our browser cannot use, so the browser may have "
                              "seen the site's firewall page instead of the site")
        else:
            res = rd
    ctx._memo_render = res
    if isinstance(res, NotMeasured):
        raise res
    return res


def _judged(ctx, side):
    rd = _load(ctx)
    out, why = [], []
    for rec in rd.get("pages") or []:
        if not isinstance(rec, dict) or not rec.get("url"):
            continue
        u = rec["url"]
        st = rec.get("status")
        d = rec.get(side) or {}
        if st != "ok":
            why.append(f"{u}: {rec.get('why') or st}")
            continue
        if rec.get("challenge"):
            why.append(f"{u}: the browser got a bot-check page")
            continue
        if not d or d.get("collect_error"):
            why.append(f"{u}: no {'phone-width ' if side == 'phone' else ''}render"
                       + (f" ({rec.get('phone_status')})" if side == "phone" and rec.get("phone_status") else ""))
            continue
        ds = d.get("doc_status")
        if ds != 200:
            why.append(f"{u}: the browser's answer was {ds if ds is not None else 'none'}"
                       + (" (unknown: a refusal of our browser, not a page fault)" if ds in UNKNOWN_ST else ""))
            continue
        row = ctx.row(u)
        if row is None or row.get("status") != 200 or row.get("redirected"):
            row = ctx.page(u) or row         # a redirect's 200 destination holds the content
        out.append(Page(rec, row))
    seen, uniq = set(), []
    for p in out:                                  # each address once (url_key)
        k = url_key(p.url)
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq, why


def sample(ctx):
    """-> [Page] rendered pages to judge (desktop render). NotMeasured when none."""
    key = "_memo_desktop"
    if not hasattr(ctx, key):
        setattr(ctx, key, _judged(ctx, "desktop"))
    pages, why = getattr(ctx, key)
    if not pages:
        raise NotMeasured("no page of the browser render could be judged: " + ("; ".join(why[:3]) or "none rendered"))
    return pages


def phone(ctx):
    key = "_memo_phone"
    if not hasattr(ctx, key):
        setattr(ctx, key, _judged(ctx, "phone"))
    pages, why = getattr(ctx, key)
    if not pages:
        rd = _load(ctx)
        st = (rd.get("phone") or {}).get("stopped")
        raise NotMeasured("no page was rendered at phone width"
                          + (f" ({st})" if st else "") + (": " + "; ".join(why[:3]) if why else ""))
    return pages


def pairs(ctx):
    """-> [Page] pages whose desktop AND phone renders can both be judged (the parity rules compare the two)."""
    keys = {url_key(p.url) for p in sample(ctx)}
    got = [p for p in phone(ctx) if url_key(p.url) in keys]
    if not got:
        raise NotMeasured("no page has both a desktop and a phone-width render that can be judged")
    return got


OLD_READ = ("the browser render was read late (after 8 to 10 seconds of page time, in a fixed 3,000 px window), not at "
            "5 seconds of page time in a window as tall as the page, the way Google's renderer reads it; render the "
            "pages again")


SLACK_MS = 300           # render-check.py VERDICT_SLACK_MS: a read past 5,300 ms of page time is late


def _clock(p, side):
    c = (p.desktop if side == "desktop" else p.phone).get("clock")
    return c if isinstance(c, dict) else None


def is_late(p, side="desktop"):
    """The render was timed but read past 5,300 ms of page time (render-check.py clock.late_read)."""
    c = _clock(p, side)
    if c is None:
        return False
    r = c.get("read_ms")
    return bool(c.get("late_read")) or not isinstance(r, (int, float)) or r > (c.get("verdict_ms") or 5000) + SLACK_MS


def is_timed(p, side="desktop"):
    """The page's render of that side was read at 5 s of page time (at most 5,300 ms) in a stretched window."""
    return _clock(p, side) is not None and not is_late(p, side)


def _none_timed(pages, sides):
    late = [p for p in pages if any(is_late(p, s) for s in sides)]
    if late:
        c = _clock(late[0], next(s for s in sides if is_late(late[0], s))) or {}
        return NotMeasured(f"the browser render was read after {VERDICT_MS + SLACK_MS:,} ms of page time, past the "
                           f"5-second read (e.g. {late[0].url} at {c.get('read_ms')} ms: the page was still loading); "
                           f"no page was read in time")
    return NotMeasured(OLD_READ)


def timed_sample(ctx):
    """-> [Page] of sample(ctx) read at 5 s of page time (is_timed). NotMeasured when none (an
    older record, or every page's timing failed)."""
    pages = sample(ctx)
    got = [p for p in pages if is_timed(p)]
    if not got:
        raise _none_timed(pages, ("desktop",))
    return got


def timed_pairs(ctx):
    """-> [Page] of pairs(ctx) whose desktop AND phone renders were both read at 5 s of page time."""
    pages = pairs(ctx)
    got = [p for p in pages if is_timed(p) and is_timed(p, "phone")]
    if not got:
        raise _none_timed(pages, ("desktop", "phone"))
    return got


def untimed_note(ctx, judged, side="desktop"):
    """sample_note plus the judged pages left out for an untimed read or a read past 5,300 ms of page time."""
    sides = ("desktop",) if side == "desktop" else ("desktop", "phone")
    try:
        out = [p for p in (sample(ctx) if side == "desktop" else pairs(ctx)) if not all(is_timed(p, s) for s in sides)]
    except NotMeasured:
        out = []
    late = [p for p in out if any(is_late(p, s) for s in sides)]
    n = len(out) - len(late)
    return (sample_note(ctx, judged, side) + (f"; {n} read untimed, left out" if n else "")
            + (f"; {len(late)} read after {VERDICT_MS + SLACK_MS:,} ms of page time (still loading), left out, e.g. "
               f"{late[0].url}" if late else ""))


def left_out(ctx, side="desktop"):
    """Pages of the record not judged, with the reason (for the rule's note)."""
    try:
        _load(ctx)
    except NotMeasured:
        return []
    return _judged(ctx, side)[1]


def sample_note(ctx, judged, side="desktop"):
    lo = left_out(ctx, side)
    return (f"{judged} rendered page{'s' if judged != 1 else ''} judged"
            + (f"; {len(lo)} left out ({lo[0]})" if lo else "")
            + "; a sample, not the whole site")


def same_text(a, b):
    """Two texts are the same when they match after spaces are collapsed (a line break is not a change)."""
    return " ".join((a or "").split()) == " ".join((b or "").split())


SNAP_OLD = ("the browser render was made before it was read item by item (text blocks and link addresses at 5 seconds, "
            "after 15 seconds and after scrolling); render the pages again")


def snapped(ctx, need):
    """-> [Page] of timed_sample(ctx) whose record holds every read in need ('snap', 'late', 'scrolled', 'raw')."""
    pages = timed_sample(ctx)
    ok = lambda p: all((p.raw_links is not None) if n == "raw" else (p.snap(n) is not None) for n in need)
    got = [p for p in pages if ok(p)]
    if not got:
        raise NotMeasured(SNAP_OLD)
    return got
