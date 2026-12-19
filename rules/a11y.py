"""Accessibility rules. Ids: ax-*.

INPUT, no new request:
  1. axe-core (a dependency of Lighthouse, from node_modules) run by render-check.py inside its phone-width render
     (render.json, page.phone.axe): the same capped sample (the first 10 rendered pages), the same time limit, the same
     stop rules (rules/renderdata.py decides which renders can be judged: this site, this run, answer 200, no bot-check
     page). page.phone.a11y holds what axe has no rule for (landmarks, a skip link, :focus CSS, autocomplete tokens),
     read in the same page.
  2. The audit's own Lighthouse phone test (perf-audit.sh asks for the accessibility category in the mobile-4g tier of
     the SAME run; lh-summary.py keeps a11y_audits). Its audits are axe rules too; they stand in for the home page only
     when the browser render has no axe result for it (or no render at all), and only when the test is of this site,
     loaded the page and is within 3 days of the crawl.
  3. The crawl record for two rules that every page carries (the viewport tag and <html lang>): the whole crawl, not a
     sample.
SAMPLED DATA: an axe rule's share is of the sampled pages axe reported it on; every client title says "on N of M
sampled pages" (never the whole site). A page where the rule found no element of its kind counts as judged and passing
(axe: inapplicable); a rule axe reported on no sampled page is not measured.
LEVELS: a violation axe rates critical or serious under a WCAG A or AA criterion is a problem; moderate and minor ones,
best-practice-only rules, AAA and axe's experimental rules are warnings (the checklist shows them; no finding). Rules
made only of those are OPERATOR ONLY. Contrast and target size use WCAG's own published lines (4.5:1 / 3:1, 24 px), as
axe does; the 44 px of WCAG AAA is not used.
CLIENT FINDINGS: checks-to-findings.py ships the failing client rules of this category as ONE finding with a group per
rule, under the heading "Accessibility".
OVERLAPS, no second fact: axe's image-alt is im-alt-missing, document-title co-title-missing, page-has-heading-one
co-h1-missing, heading-order ct-heading-skip, meta-refresh rd-meta-refresh, meta-viewport and html-has-lang /
html-lang-valid this module's crawl rules (ax-zoom-disabled, ax-page-language).
"""
import re

from rules.core import rule, Item, Outcome, NotMeasured
from rules.context import url_key, bare_host
from rules.links import on_site
from rules.security import real
from rules import renderdata as R

CAT = "Accessibility"

POINTERS = [
    {"category": CAT, "subject": "Headings that skip a level", "points_at": "ct-heading-skip",
     "why": "It reads every crawled page's heading sequence (operator only: Google has said heading order is not a "
            "ranking matter; axe rates it moderate, best practice)."},
]

FRESH_DAYS = 3
SERIOUS = ("critical", "serious")

# axe rule ids each rule reads (the rest of axe's rules go to ax-axe-other, except LEFT_OUT)
MAP = {
    "ax-control-names": ("aria-command-name", "aria-input-field-name", "aria-toggle-field-name", "input-button-name"),
    "ax-color-contrast": ("color-contrast",),
    "ax-form-labels": ("label", "select-name"),
    "ax-link-names": ("link-name",),
    "ax-table-headers": ("th-has-data-cells", "td-headers-attr", "td-has-header"),
    "ax-touch-targets": ("target-size",),
    "ax-video-captions": ("video-caption",),
    "ax-names-other": ("area-alt", "role-img-alt", "summary-name", "aria-dialog-name", "aria-meter-name",
                       "aria-progressbar-name", "aria-tooltip-name", "aria-treeitem-name", "aria-tab-name"),
    "ax-landmark-structure": ("region", "landmark-banner-is-top-level", "landmark-contentinfo-is-top-level",
                              "landmark-main-is-top-level", "landmark-no-duplicate-banner",
                              "landmark-no-duplicate-contentinfo", "landmark-complementary-is-top-level",
                              "landmark-unique"),
    "ax-keyboard": ("scrollable-region-focusable", "frame-focusable-content", "nested-interactive", "bypass"),
    "ax-table-markup": ("empty-table-header", "scope-attr-valid", "table-duplicate-name"),
    "ax-definition-lists": ("definition-list", "dlitem"),
    "ax-media-motion": ("no-autoplay-audio", "blink", "marquee"),
    "ax-frame-titles-unique": ("frame-title-unique",),
    "ax-aria-attributes": ("aria-allowed-attr", "aria-required-attr", "aria-valid-attr-value", "aria-prohibited-attr",
                           "aria-conditional-attr", "aria-braille-equivalent", "aria-allowed-role",
                           "aria-deprecated-role", "aria-text", "aria-roledescription"),
    "ax-aria-hidden-focus": ("aria-hidden-focus",),
    "ax-aria-roles": ("aria-roles", "aria-valid-attr"),
    "ax-accesskeys": ("accesskeys",),
    "ax-duplicate-aria-ids": ("duplicate-id-aria",),
    "ax-empty-headings": ("empty-heading",),
    "ax-multiple-labels": ("form-field-multiple-labels",),
    "ax-identical-links": ("identical-links-same-purpose",),
    "ax-frame-titles": ("frame-title",),
    "ax-image-button-alt": ("input-image-alt",),
    "ax-label-in-name": ("label-content-name-mismatch",),
    "ax-button-names": ("button-name",),
    "ax-autocomplete": ("autocomplete-valid",),
    "ax-xml-lang-mismatch": ("html-xml-lang-mismatch",),
    "ax-hidden-body": ("aria-hidden-body",),
    "ax-aria-structure": ("aria-required-children", "aria-required-parent"),
    "ax-list-structure": ("list", "listitem"),
    "ax-main-landmark": ("landmark-one-main", "landmark-no-duplicate-main"),
    "ax-object-alt": ("object-alt",),
    "ax-presentation-conflict": ("presentation-role-conflict",),
    "ax-redundant-alt": ("image-redundant-alt",),
    "ax-svg-img-alt": ("svg-img-alt",),
    "ax-fake-table-caption": ("table-fake-caption",),
    "ax-positive-tabindex": ("tabindex",),
    "ax-element-lang": ("valid-lang",),
    "ax-skip-link": ("skip-link",),
}
# axe rules another rule of ours already measures (no second fact), and frame-tested (frames are not entered)
LEFT_OUT = {"image-alt": "im-alt-missing", "document-title": "co-title-missing", "page-has-heading-one": "co-h1-missing",
            "heading-order": "ct-heading-skip", "meta-refresh": "rd-meta-refresh",
            "meta-refresh-no-exceptions": "rd-meta-refresh", "meta-viewport": "ax-zoom-disabled",
            "html-has-lang": "ax-page-language", "html-lang-valid": "ax-page-language", "frame-tested": "-"}
MAPPED = {i for ids in MAP.values() for i in ids}

_FP = ("A sample: the pages render-check.py renders at phone width (at most 10, axe-core run once in each), plus the "
       "home page from the audit's Lighthouse phone test when the render has no axe result for it; not the whole site. "
       "Pages the browser could not load, bot-check pages and answers 401, 403 or 429 are left out. Content inside "
       "frames (maps, video players, booking widgets) is not tested. axe finds what code can find; a pass is not a "
       "full accessibility review.")
_OPS = "Operator only (moderate or minor in axe, best practice, AAA or experimental: advice, no fault on its own). "


# ============================================================================================ the sample
class APage:
    """One judged page: res = {axe rule id: {st: violation|incomplete|passed|inapplicable, impact, wcag, bp, n, sel}};
    dom = render-check.py's phone.a11y (None for the Lighthouse page); src = 'browser' or 'Lighthouse'."""

    def __init__(self, url, row, res, src, dom=None, engine=""):
        self.url, self.row, self.res, self.src, self.dom, self.engine = url, row, res, src, dom, engine


def _from_axe(ax):
    res = {}
    for st, key in (("inapplicable", "inapplicable"), ("passed", "passed")):
        for i in ax.get(key) or []:
            if isinstance(i, str):
                res[i] = {"st": st}
    for v in ax.get("incomplete") or []:
        if isinstance(v, dict) and v.get("id"):
            res[v["id"]] = {"st": "incomplete", "impact": v.get("impact"), "sel": v.get("sel") or []}
    for v in ax.get("violations") or []:
        if isinstance(v, dict) and v.get("id"):
            res[v["id"]] = {"st": "violation", "impact": v.get("impact"), "wcag": v.get("wcag") or [],
                            "bp": bool(v.get("bp")), "exp": bool(v.get("exp")), "n": v.get("n") or 0,
                            "sel": v.get("sel") or []}
    return res


def _from_lh(audits):
    res = {}
    for i, a in (audits or {}).items():
        if not isinstance(a, dict):
            continue
        mode, sc = a.get("mode"), a.get("score")
        if mode == "notApplicable":
            res[i] = {"st": "inapplicable"}
        elif mode == "binary" and sc == 1:
            res[i] = {"st": "passed"}
        elif mode == "binary" and sc == 0:
            res[i] = {"st": "violation", "impact": a.get("impact"), "wcag": a.get("wcag") or [], "bp": bool(a.get("bp")),
                      "exp": False, "n": a.get("n") or 0, "sel": a.get("sel") or []}
    return res


def _lh(ctx):
    """-> (url, results) of the Lighthouse phone test's accessibility audits, or (None, why)."""
    from rules.performance import crawl_time, _iso
    d = (ctx.crawl.get("_lighthouse") or {}).get("mobile-4g")
    if not d:
        return None, "no Lighthouse phone test of this run"
    if d.get("_error"):
        return None, "the Lighthouse phone test file could not be read"
    if not isinstance(d.get("a11y_audits"), dict) or not d["a11y_audits"]:
        return None, ("the Lighthouse phone test kept no accessibility audits"
                      + (f" ({d['a11y_error']})" if d.get("a11y_error") else " (saved by an older version)"))
    if d.get("runtimeError") or ((d.get("categories") or {}).get("performance") or {}).get("score") is None:
        return None, "Lighthouse could not load the page"
    u = d.get("finalDisplayedUrl") or d.get("requestedUrl") or ""
    if not on_site(ctx, u):
        return None, f"the Lighthouse test measured {bare_host(u) or 'an unknown address'}, not {ctx.site}"
    ct, ft = crawl_time(ctx), _iso(d.get("fetchTime"))
    if ct and ft and abs((ft - ct).total_seconds()) > FRESH_DAYS * 86400:
        return None, f"the Lighthouse test is from {ft:%Y-%m-%d}, the crawl from {ct:%Y-%m-%d}"
    return (u, _from_lh(d["a11y_audits"])), None


def _build(ctx):
    pages, why = [], []
    try:
        ph = R.phone(ctx)
    except NotMeasured as e:
        ph = []
        why.append(f"browser render: {e}")
    for p in ph:
        ax = p.phone.get("axe")
        if not isinstance(ax, dict):
            why.append(f"{p.url}: axe-core did not run in this render (an older render-check.py, or RENDER_AXE=0)")
            continue
        if ax.get("error"):
            why.append(f"{p.url}: axe-core did not finish ({str(ax['error'])[:90]})")
            continue
        dom = p.phone.get("a11y") if isinstance(p.phone.get("a11y"), dict) else None
        pages.append(APage(p.url, p.row, _from_axe(ax), "browser", dom,
                           (ax.get("engine") or "axe-core") + " in the phone-width render"))
    if ph:
        why += [w for w in R.left_out(ctx, "phone")]
    got, lwhy = _lh(ctx)
    if got:
        u, res = got
        if url_key(u) not in {url_key(p.url) for p in pages}:
            pages.append(APage(u, ctx.page(u), res, "Lighthouse", None, "Lighthouse phone test"))
            why = [w for w in why if not w.startswith("http") or url_key(w.split(": ", 1)[0]) != url_key(u)]
    elif not pages:
        why.append(f"Lighthouse: {lwhy}")
    return pages, why


def sample(ctx):
    if not hasattr(ctx, "_b6"):
        ctx._b6 = _build(ctx)
    pages, why = ctx._b6
    if not pages:
        raise NotMeasured("no sampled page has an accessibility test (axe-core in the browser render, or the "
                          "Lighthouse phone test): " + ("; ".join(why[:3]) or "none"))
    return pages


def dom_pages(ctx, key):
    """Pages of the browser render with render-check.py's phone.a11y[key] (the Lighthouse page has none)."""
    pages = [p for p in sample(ctx) if p.dom and isinstance(p.dom.get(key), dict)]
    if not pages:
        raise NotMeasured("no page of the browser render recorded the accessibility facts (an older render-check.py, "
                          "or the read failed)")
    return pages


def snote(ctx, judged):
    pages, why = ctx._b6
    srcs = sorted({p.engine for p in pages})
    return (f"{judged} sampled page{'s' if judged != 1 else ''} judged ({', '.join(srcs)})"
            + (f"; {len(why)} left out ({why[0]})" if why else "") + "; a sample, not the whole site")


def _wcag_aa(r):
    return any(not t.endswith("aaa") for t in r.get("wcag") or [])


def level(policy, i, r):
    if isinstance(policy, dict):
        return policy.get(i, "warn")
    if policy == "fail":
        return "fail"
    if policy == "warn":
        return "warn"
    return "fail" if (r.get("impact") in SERIOUS and _wcag_aa(r) and not r.get("bp") and not r.get("exp")) else "warn"


def _vnote(i, r):
    n = r.get("n") or 0
    sel = [s for s in r.get("sel") or [] if s][:2]
    return (f"{i}: {n} element{'s' if n != 1 else ''}" + (f" ({r['impact']})" if r.get("impact") else "")
            + (", e.g. " + ", ".join(sel) if sel else ""))


def axe_check(ctx, ids, policy="wcag", incomplete=False):
    """The shared axe rule: a page is judged when axe reported any of ids on it; it is listed when one of them was
    violated (incomplete=True: also when axe could not decide, a warning)."""
    pages = sample(ctx)
    judged, applied, items = 0, 0, []
    for p in pages:
        got = {i: p.res[i] for i in ids if i in p.res}
        if not got:
            continue
        judged += 1
        if any(r["st"] != "inapplicable" for r in got.values()):
            applied += 1
        viol = [(i, r) for i, r in got.items() if r["st"] == "violation"]
        inc = [(i, r) for i, r in got.items() if r["st"] == "incomplete"] if incomplete else []
        if not viol and not inc:
            continue
        lvl = "fail" if any(level(policy, i, r) == "fail" for i, r in viol) else "warn"
        if lvl == "fail":                    # a problem's note names only the problems (warnings are operator-only)
            viol, inc = [(i, r) for i, r in viol if level(policy, i, r) == "fail"], []
        parts = [_vnote(i, r) for i, r in viol[:3]] + [
            f"{i}: axe could not decide" + (f", e.g. {r['sel'][0]}" if r.get("sel") else "") for i, r in inc[:2]]
        items.append(Item(p.url, "; ".join(parts) + (" (Lighthouse phone test)" if p.src == "Lighthouse" else ""), lvl))
    if not judged:
        raise NotMeasured("axe-core reported none of " + ", ".join(ids) + " on the sampled pages")
    note = snote(ctx, judged) + ("" if applied else "; no element of this kind on them")
    return Outcome(judged, items, population=judged, note=note)


def _ax(rid, ids, name, checks, why, fix, audience, fp="", max_severity="medium", policy="wcag", incomplete=False):
    """Register an axe-backed rule."""
    def fn(ctx):
        return axe_check(ctx, ids, policy, incomplete)
    fn.__name__ = "r_" + rid.replace("-", "_")
    fp_text = ((_OPS if audience == "operator" else "") + _FP + (" " + fp if fp else ""))
    rule(id=rid, category=CAT, name=name,
         checks=checks + " (axe-core: " + ", ".join(ids) + ")", why=why, fix=fix,
         needs="mobile-render", audience=audience, max_severity=max_severity, false_positives=fp_text)(fn)
    return fn


# ============================================================================================ axe rules: client
_ax("ax-control-names", MAP["ax-control-names"], 
    name="Controls without a name (menus, switches, input buttons)",
    checks="Interactive controls built with ARIA roles (menu items, switches, combo boxes, search fields) and "
           "<input type=button/submit/reset> that have no name a screen reader can read",
    why="A screen reader announces such a control as 'button' or 'edit text' with nothing else: the visitor cannot "
        "tell what it does.",
    fix="Give each control visible text, an aria-label, or a label linked with aria-labelledby; give input buttons a "
        "value.", audience="client")
_ax("ax-color-contrast", MAP["ax-color-contrast"], 
    name="Text with too little colour contrast",
    checks="Text whose colour against its background is below WCAG's minimum ratio (4.5:1, or 3:1 for large text), "
           "measured on the rendered colours",
    why="Low-contrast text is hard to read for visitors with weak eyesight and for everyone on a phone in sunlight.",
    fix="Darken the text or lighten the background until the pair reaches 4.5:1 (any contrast checker shows the "
        "ratio); the note names the elements.", audience="client",
    fp="Text over images or gradients cannot be measured and is left out (axe: needs review); disabled controls and "
       "logos are exempt in WCAG and in axe.")
_ax("ax-form-labels", MAP["ax-form-labels"], policy="fail",
    name="Form fields without a label",
    checks="Text fields, checkboxes, radio buttons and drop-downs with no label a screen reader can read (a "
           "placeholder alone does not count)",
    why="Visitors using screen readers or voice control cannot tell what to type, so contact and quote forms lose "
        "them.", fix="Give each field a <label for=...> (or wrap it in the label); aria-label works when no visible "
                     "label fits the design.", audience="client", max_severity="high")
_ax("ax-link-names", MAP["ax-link-names"], policy="fail",
    name="Links without text",
    checks="Links with no text a screen reader can read (an icon or image link with no alt text or aria-label)",
    why="A screen reader reads such a link as 'link' or its address; search engines also read the link text to learn "
        "what the target page is about.",
    fix="Add text to the link, or alt text to its image, or an aria-label (social icons: 'Facebook').",
    audience="client", max_severity="high",
    fp="Generic text such as 'read more' is lk-generic-anchor's (operator), not this rule.")
_ax("ax-table-headers", MAP["ax-table-headers"], 
    name="Data tables whose cells are not tied to headers",
    checks="Table header cells with no data cells, headers attributes naming cells outside the table, and (in larger "
           "tables) data cells with no header",
    why="A screen reader reads table cells with their column and row headers; without them a price table is a list "
        "of numbers.", fix="Use <th> for header cells (scope=col or scope=row) and keep headers= pointing at cells of "
                          "the same table.", audience="client",
    fp="Layout tables that should have no headers at all (role=presentation) are not data tables.")
_ax("ax-touch-targets", MAP["ax-touch-targets"], 
    name="Tap targets smaller than 24 px on a phone",
    checks="Links, buttons and fields smaller than 24 by 24 px with too little space around them, on the phone-width "
           "render (WCAG 2.2's minimum, the line axe uses)",
    why="Small targets close together make visitors tap the wrong link, especially on phones.",
    fix="Give menu, footer and icon links at least 24 px of height (padding) or space between them.",
    audience="client", max_severity="low",
    fp="Links inside a sentence are exempt (WCAG and axe). Measured at 412 px wide only; the 44 px of WCAG AAA is not "
       "used.")
_ax("ax-video-captions", MAP["ax-video-captions"], incomplete=True,
    name="Videos without a captions track",
    checks="<video> elements with no <track kind=captions>; axe cannot see captions burned into the picture, so a "
           "video without a track is a warning unless axe itself fails it",
    why="Deaf visitors and visitors with the sound off cannot follow a video without captions.",
    fix="Add a captions file (<track kind=\"captions\" src=\"...vtt\">) or burned-in captions, or a transcript beside "
        "the video.", audience="client", max_severity="low",
    fp="Captions burned into the video and transcripts beside it are not seen; embedded YouTube or Vimeo players sit "
       "in frames and are not tested.")
_ax("ax-names-other", MAP["ax-names-other"], 
    name="Image maps, dialogs, tabs and other widgets without a name",
    checks="Image map areas, role=img elements, <summary> toggles, dialogs, meters, progress bars, tooltips, tree "
           "items and tabs with no accessible name",
    why="A screen reader cannot say what the widget is or does.",
    fix="Add alt text to map areas, aria-label or aria-labelledby to the widget, text to <summary>.",
    audience="client")
_ax("ax-keyboard", MAP["ax-keyboard"], 
    name="Parts of the page a keyboard cannot reach",
    checks="Scrolling boxes the keyboard cannot reach, frames with tabindex=-1 hiding focusable content, controls "
           "nested inside other controls, and pages with no way to skip repeated blocks (no landmark, heading or "
           "skip link)",
    why="Visitors who use a keyboard or switch device cannot scroll, open or skip past these parts.",
    fix="Make scrolling boxes focusable (tabindex=0), do not put links or buttons inside other links or buttons, and "
        "use landmarks or a skip link.", audience="client",
    fp="Lighthouse turns nested-interactive off for known false alarms (axe issue 2958): check the listed element.")
_ax("ax-definition-lists", MAP["ax-definition-lists"], 
    name="Definition lists built wrong",
    checks="<dl> lists holding other elements than <dt>/<dd> groups, and <dt>/<dd> outside a <dl>",
    why="A screen reader announces a broken list wrongly or not as a list.",
    fix="Keep only <dt> and <dd> (or <div> groups of them) inside each <dl>.", audience="client", max_severity="low")
_ax("ax-media-motion", MAP["ax-media-motion"], 
    name="Blinking, scrolling or auto-playing media",
    checks="<blink> and <marquee> elements (problems) and audio or video that plays sound on its own for more than 3 "
           "seconds without a way to stop it (a warning)",
    why="Moving text cannot be read by many visitors and can trigger seizures; sound that starts on its own drowns a "
        "screen reader.", fix="Remove <blink> and <marquee>; start media muted or on a click.", audience="client",
    max_severity="low")
_ax("ax-frame-titles-unique", MAP["ax-frame-titles-unique"], 
    name="Frames sharing one title",
    checks="Two or more frames (<iframe>) on a page with the same title attribute",
    why="Screen reader users choose a frame by its title; two identical titles hide which is which.",
    fix="Give each frame its own title ('Map to our office', 'Booking calendar').", audience="client",
    max_severity="low")
_ax("ax-aria-attributes", MAP["ax-aria-attributes"], 
    name="ARIA attributes that do not fit their element",
    checks="aria-* attributes an element's role does not allow, required ones missing, values that are not valid "
           "(problems); roles not fitting the element and deprecated roles (warnings)",
    why="Wrong ARIA makes a screen reader announce a control wrongly or not at all: no ARIA is better than wrong ARIA.",
    fix="Remove the aria-* attributes the note lists, or correct their values; the axe rule id in the note explains "
        "each.", audience="client")
_ax("ax-aria-hidden-focus", MAP["ax-aria-hidden-focus"], 
    name="Hidden content a keyboard can still focus",
    checks="Elements hidden from screen readers (aria-hidden=true) that are, or contain, links, buttons or fields "
           "the keyboard can still reach",
    why="A keyboard visitor lands on a control the screen reader says nothing about.",
    fix="Hide the whole block (display:none or the hidden attribute) or add tabindex=-1 to its focusable parts.",
    audience="client")
_ax("ax-aria-roles", MAP["ax-aria-roles"], 
    name="Misspelled ARIA roles or attributes",
    checks="role values that are not ARIA roles and aria-* attributes that do not exist (aria-lable)",
    why="A screen reader ignores the misspelled role or attribute, so the control is announced wrongly.",
    fix="Correct the spelling or remove the attribute (the note names it).", audience="client")
_ax("ax-duplicate-aria-ids", MAP["ax-duplicate-aria-ids"], 
    name="Repeated ids that labels or ARIA point to",
    checks="id values used twice on a page where a <label for>, aria-labelledby or aria-describedby points to them",
    why="The label or description is read for the wrong element, or not at all.",
    fix="Make each id that a label or ARIA attribute names unique on the page.", audience="client",
    fp="ids repeated but named by nothing are ct-duplicate-ids' (operator), not this rule; ids inside SVG "
       "<defs> are not checked by axe.")
_ax("ax-frame-titles", MAP["ax-frame-titles"], 
    name="Frames without a title",
    checks="<iframe> and <frame> elements with no title (or other accessible name)",
    why="Screen reader users hear 'frame' with no hint of what is inside (a map, a video, a booking form).",
    fix="Add title=\"...\" to each <iframe>, saying what it holds.", audience="client", max_severity="low",
    fp="Hidden tracking frames are exempt when hidden from screen readers.")
_ax("ax-image-button-alt", MAP["ax-image-button-alt"], 
    name="Image buttons without alt text",
    checks="<input type=image> buttons with no alt text",
    why="A screen reader cannot say what the button does (send, search, subscribe).",
    fix="Add alt=\"...\" naming the action.", audience="client")
_ax("ax-button-names", MAP["ax-button-names"], 
    name="Buttons without a name",
    checks="<button> elements and role=button controls with no text, aria-label or title (icon-only buttons)",
    why="A screen reader announces 'button' and nothing else; menu, search and slider buttons become guesswork.",
    fix="Add text (it can be visually hidden) or an aria-label to each icon button.", audience="client")
_ax("ax-hidden-body", MAP["ax-hidden-body"], 
    name="Whole page hidden from screen readers",
    checks="aria-hidden=\"true\" on the page's <body>",
    why="Screen readers then read nothing of the page; it is usually a pop-up script that failed to clean up.",
    fix="Remove aria-hidden from <body>; hide only the content behind a dialog while it is open.", audience="client",
    max_severity="high")
_ax("ax-aria-structure", MAP["ax-aria-structure"], 
    name="ARIA widgets missing their parts",
    checks="Elements with an ARIA role missing the parent or child roles it requires (a tab outside a tablist, a "
           "menu without menu items)",
    why="The screen reader cannot present the widget as a menu, list or set of tabs.",
    fix="Wrap the items in an element with the required role, or remove the roles and use plain HTML.",
    audience="client")
_ax("ax-list-structure", MAP["ax-list-structure"], 
    name="Lists built wrong",
    checks="<ul> and <ol> holding other elements than <li>, and <li> outside a list",
    why="A screen reader announces how many items a list has and lets visitors jump past it; a broken list loses "
        "that.", fix="Put only <li> directly inside <ul> and <ol> (wrap other elements inside an <li>).",
    audience="client", max_severity="low")
_ax("ax-object-alt", MAP["ax-object-alt"], 
    name="Embedded objects without a text alternative",
    checks="<object> elements with no text alternative (fallback text, aria-label or title)",
    why="A screen reader cannot say what the embedded file or player is.",
    fix="Put a short description inside the <object> or add aria-label.", audience="client", max_severity="low")
_ax("ax-svg-img-alt", MAP["ax-svg-img-alt"], 
    name="SVG images without a name",
    checks="<svg> elements marked role=img with no <title>, aria-label or aria-labelledby",
    why="The page says 'this is an image' but gives the screen reader nothing to read.",
    fix="Add a <title> as the SVG's first child or an aria-label; decorative SVGs get aria-hidden=\"true\" instead.",
    audience="client", max_severity="low")
_ax("ax-element-lang", MAP["ax-element-lang"], 
    name="Parts of a page with an invalid language code",
    checks="lang attributes on elements inside the page whose value is not a language code",
    why="A screen reader switches pronunciation by the lang code; a wrong one reads the passage with the wrong "
        "voice.", fix="Use a language code (en, es, pt-BR) or remove the attribute.", audience="client",
    max_severity="low")
_ax("ax-main-landmark", MAP["ax-main-landmark"], 
    policy={"landmark-one-main": "fail", "landmark-no-duplicate-main": "warn"},
    name="Pages without a main content area",
    checks="Pages with no <main> element (or role=main) are a problem; pages with more than one are a warning",
    why="Screen reader users jump straight to the main content with one key; without a <main> they wade through the "
        "menu on every page.", fix="Wrap the page's main content (not the header, menu or footer) in one <main>.",
    audience="client", max_severity="low",
    fp="Page builders that wrap everything in a <div> are listed even when the page looks fine: the fix is one "
       "template change.")


# ============================================================================================ axe rules: operator
_ax("ax-landmark-structure", MAP["ax-landmark-structure"], policy="warn",
    name="Content outside landmarks and nested landmarks",
    checks="Content outside any landmark region, header/footer/main nested inside another landmark, two page headers "
           "or footers, and landmarks of one kind without telling names. Operator only",
    why="Landmarks let screen reader users jump between the parts of a page.",
    fix="Put all content inside header, nav, main, aside or footer; keep one page-level header and footer.",
    audience="operator", max_severity="low")
_ax("ax-table-markup", MAP["ax-table-markup"], policy="warn",
    name="Table markup details",
    checks="Empty header cells, scope attributes used wrong, a caption repeating the summary. Operator only",
    why="Small table markup slips that make a screen reader read a table less clearly.",
    fix="Give header cells text, use scope=col/row on <th> only.", audience="operator", max_severity="low")
_ax("ax-accesskeys", MAP["ax-accesskeys"], policy="warn",
    name="Keyboard shortcuts (accesskey) used twice",
    checks="accesskey values given to more than one element. Operator only",
    why="The shortcut opens only one of the elements, and accesskeys clash with browser shortcuts.",
    fix="Give each accesskey its own value, or remove them.", audience="operator", max_severity="low")
_ax("ax-empty-headings", MAP["ax-empty-headings"], policy="warn",
    name="Empty headings",
    checks="Heading elements (H1-H6) with no text a screen reader can read. Operator only",
    why="Screen reader users who list a page's headings hear an empty entry.",
    fix="Give the heading text, or remove it; an image inside a heading needs alt text.", audience="operator",
    max_severity="low", fp="Headings a slider fills later are empty when axe runs.")
_ax("ax-multiple-labels", MAP["ax-multiple-labels"], policy="warn",
    name="Form fields with more than one label",
    checks="Form fields that two or more <label> elements point to. Operator only",
    why="Screen readers read only one of the labels, not always the right one.",
    fix="Keep one label per field; move extra text to aria-describedby.", audience="operator", max_severity="low")
_ax("ax-identical-links", MAP["ax-identical-links"], policy="warn",
    incomplete=True,
    name="Links with the same text leading to different pages",
    checks="Links whose text is the same but whose targets differ (axe usually cannot decide and asks for a review). "
           "Operator only (WCAG AAA)",
    why="Two 'Learn more' links to different pages sound the same in a screen reader's list of links.",
    fix="Make the link text say where each goes.", audience="operator", max_severity="low")
_ax("ax-label-in-name", MAP["ax-label-in-name"], policy="warn",
    name="Controls whose spoken name differs from the visible text",
    checks="Controls whose aria-label does not contain the text shown on them. Operator only (axe marks the rule "
           "experimental)",
    why="Voice-control users say the words they see; if the control's name differs, the command fails.",
    fix="Start the aria-label with the visible text, or remove the aria-label.", audience="operator",
    max_severity="low")
_ax("ax-xml-lang-mismatch", MAP["ax-xml-lang-mismatch"], policy="warn",
    name="lang and xml:lang naming different languages",
    checks="<html> elements whose lang and xml:lang attributes name different base languages. Operator only",
    why="Screen readers may pick the wrong pronunciation.", fix="Make both name the same language, or drop xml:lang.",
    audience="operator", max_severity="low")
_ax("ax-presentation-conflict", MAP["ax-presentation-conflict"], 
    policy="warn", name="Decorative elements that are still announced",
    checks="Elements marked role=none or role=presentation that are focusable or carry global ARIA attributes, so "
           "the role is ignored. Operator only",
    why="The element was meant to be silent but a screen reader still announces it.",
    fix="Remove the ARIA attributes and the tabindex from decorative elements.", audience="operator",
    max_severity="low")
_ax("ax-redundant-alt", MAP["ax-redundant-alt"], policy="warn",
    name="Alt text repeating the text beside it",
    checks="Images whose alt text repeats the text of the link or button they sit in. Operator only",
    why="A screen reader reads the same words twice.", fix="Use alt=\"\" for an image next to text that says the same.",
    audience="operator", max_severity="low")
_ax("ax-fake-table-caption", MAP["ax-fake-table-caption"], policy="warn",
    name="Tables using a spanning cell as their caption",
    checks="Data tables whose first row is one cell spanning the table instead of a <caption>. Operator only (axe "
           "marks the rule experimental)",
    why="A screen reader does not announce the spanning cell as the table's name.",
    fix="Move the text into <caption>.", audience="operator", max_severity="low")
_ax("ax-positive-tabindex", MAP["ax-positive-tabindex"], policy="warn",
    name="Elements that jump the keyboard order",
    checks="Elements with a tabindex above 0. Operator only (axe best practice)",
    why="A positive tabindex moves the element ahead of the whole page in the keyboard order.",
    fix="Use tabindex=\"0\" and the page's own order.", audience="operator", max_severity="low")


# ============================================================================================ axe: the rest
@rule(id="ax-axe-other", category=CAT,
      name="Other accessibility problems found by axe",
      checks="Every other axe-core rule (links told apart by colour only, labels given only by title, text spacing "
             "locked, server-side image maps ...), each named in the note; violations rated critical or serious under "
             "WCAG A/AA are problems, the rest warnings. Rules another check already covers are left out (image alt "
             "text, page title, H1, heading order, meta refresh, zoom, page language)",
      why="Each is a barrier for visitors who use screen readers, keyboards or zoom; the axe rule id in the note says "
          "which.",
      fix="Look up the axe rule id in the note (dequeuniversity.com/rules/axe) for the exact fix.",
      needs="mobile-render", audience="client", max_severity="medium",
      false_positives=_FP)
def r_axe_other(ctx):
    pages = sample(ctx)
    items = []
    for p in pages:
        viol = [(i, r) for i, r in p.res.items() if r["st"] == "violation" and i not in MAPPED and i not in LEFT_OUT]
        if viol:
            viol.sort(key=lambda x: (level("wcag", *x) != "fail", x[0]))
            lvl = "fail" if level("wcag", *viol[0]) == "fail" else "warn"
            if lvl == "fail":                # a problem's note names only the problems (warnings are operator-only)
                viol = [x for x in viol if level("wcag", *x) == "fail"]
            items.append(Item(p.url, "; ".join(_vnote(i, r) for i, r in viol[:3])
                              + (f"; and {len(viol) - 3} more rule(s)" if len(viol) > 3 else "")
                              + (" (Lighthouse phone test)" if p.src == "Lighthouse" else ""), lvl))
    return Outcome(len(pages), items, population=len(pages), note=snote(ctx, len(pages)))


# ============================================================================================ rendered DOM
@rule(id="ax-autocomplete", category=CAT,
      name="Form fields with a wrong or missing autocomplete token",
      checks="autocomplete attributes whose value is not a valid token (a problem; axe-core autocomplete-valid), and "
             "email or phone fields without the matching token (email, tel) (a warning)",
      why="Browsers fill a contact form in one tap when the fields say what they hold; a wrong token fills in the "
          "wrong data.",
      fix='Use autocomplete="email" on email fields, autocomplete="tel" on phone fields, and only the standard '
          "tokens elsewhere.",
      needs="mobile-render", audience="client", max_severity="low",
      false_positives=_FP + " The missing-token part is advice (no fault on its own) and stays a warning; hidden "
                      "fields are not counted.")
def r_autocomplete(ctx):
    pages = sample(ctx)
    judged, applied, items = 0, 0, []
    for p in pages:
        r = p.res.get("autocomplete-valid")
        ac = (p.dom or {}).get("autocomplete") if p.dom else None
        if r is None and not isinstance(ac, dict):
            continue
        judged += 1
        if (r and r["st"] != "inapplicable") or (isinstance(ac, dict) and ac.get("n")):
            applied += 1
        parts, lvl = [], None
        if r and r["st"] == "violation":
            parts.append(_vnote("autocomplete-valid", r))
            lvl = level("wcag", "autocomplete-valid", r)
        if isinstance(ac, dict) and ac.get("missing"):
            parts.append(f"{ac['missing']} of {ac.get('n')} email/phone field(s) without the token"
                         + (f", e.g. {ac['sel'][0]}" if ac.get("sel") else ""))
            lvl = lvl or "warn"
        if parts:
            items.append(Item(p.url, "; ".join(parts), lvl))
    if not judged:
        raise NotMeasured("neither axe-core's autocomplete-valid nor the form-field facts were recorded")
    return Outcome(judged, items, population=judged, note=snote(ctx, judged) + ("" if applied else
                                                                                  "; no such field on them"))


@rule(id="ax-focus-outline-removed", category=CAT,
      name="Stylesheets that hide the keyboard focus outline",
      checks=":focus rules in the page's readable stylesheets that set the outline to none or 0 and draw nothing else "
             "(no shadow, border, background, colour or underline), on pages with no :focus-visible style to replace "
             "it. Operator only (read from the CSS, not seen on screen)",
      why="Keyboard users cannot see where they are on the page without a focus indicator (WCAG 2.4.7).",
      fix="Remove outline:none from :focus rules, or give :focus-visible its own visible style.",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives=_OPS + _FP + " Stylesheets from other sites cannot be read (counted in the note); a focus style "
                      "drawn by a pseudo-element or a script is not seen; :focus:not(:focus-visible) is the right "
                      "pattern and is not counted.")
def r_focus(ctx):
    pages = [p for p in dom_pages(ctx, "focus")
             if not (p.dom["focus"].get("sheets") and p.dom["focus"].get("unreadable") == p.dom["focus"]["sheets"])]
    if not pages:
        raise NotMeasured("no rendered page had a stylesheet we could read (all from other sites)")
    items = []
    for p in pages:
        f = p.dom["focus"]
        if f.get("removed") and not f.get("replaced"):
            items.append(Item(p.url, f"{f['removed']} :focus rule(s) remove the outline, e.g. "
                                     f"{(f.get('sel') or [''])[0]}"
                              + (f"; {f['unreadable']} stylesheet(s) from other sites not read" if f.get("unreadable")
                                 else ""), "warn"))
    return Outcome(len(pages), items, population=len(pages), note=snote(ctx, len(pages)))


@rule(id="ax-landmarks-missing", category=CAT,
      name="Pages without a header, menu or footer landmark",
      checks="Rendered pages with no page header (<header> or role=banner), no navigation (<nav>) or no page footer "
             "(<footer> or role=contentinfo), or with several <nav> elements not all named. The main area is "
             "ax-main-landmark's. Operator only (axe best practice)",
      why="Landmarks let screen reader users jump to the menu or footer with one key.",
      fix="Use <header>, <nav> and <footer> for those parts of the template; name each <nav> with aria-label when "
          "there are several.",
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives=_OPS + _FP + " A <header> or <footer> inside an article or section is not a page landmark (as "
                      "browsers read it); elements hidden at phone width (a desktop-only menu) are not counted.")
def r_landmarks(ctx):
    pages = dom_pages(ctx, "landmarks")
    items = []
    for p in pages:
        lm = p.dom["landmarks"]
        miss = [w for k, w in (("banner", "header"), ("nav", "navigation"), ("contentinfo", "footer")) if not lm.get(k)]
        if (lm.get("nav") or 0) >= 2 and lm.get("nav_unlabelled"):
            miss.append(f"{lm['nav_unlabelled']} of {lm['nav']} <nav> unnamed")
        if miss:
            items.append(Item(p.url, "no " + ", no ".join(m for m in miss if "unnamed" not in m)
                              + ("; " if any("unnamed" not in m for m in miss) and any("unnamed" in m for m in miss)
                                 else "") + "; ".join(m for m in miss if "unnamed" in m), "warn"))
    return Outcome(len(pages), items, population=len(pages), note=snote(ctx, len(pages)))


@rule(id="ax-skip-link", category=CAT,
      name="Pages without a skip-to-content link",
      checks="Rendered pages whose first three links include no in-page link to an existing target (a skip link), and "
             "skip links whose target is missing (axe-core skip-link). Operator only (best practice)",
      why="A skip link lets keyboard users pass the menu on every page.",
      fix='Add <a href="#main" class="skip-link">Skip to content</a> as the first link, pointing at the main area.',
      needs="mobile-render", audience="operator", max_severity="low",
      false_positives=_OPS + _FP + " Any in-page link among the first three counts as a skip link; a page with "
                      "landmarks already offers a way to skip (WCAG accepts either).")
def r_skip(ctx):
    pages = dom_pages(ctx, "skip")
    items = []
    for p in pages:
        sk = p.dom["skip"]
        r = p.res.get("skip-link")
        if r and r["st"] == "violation":
            items.append(Item(p.url, _vnote("skip-link", r) + " (the target is missing or cannot take focus)", "warn"))
        elif not sk.get("found"):
            items.append(Item(p.url, "no skip link; first links: " + ", ".join(x or "(empty)" for x in sk.get("first") or []),
                              "warn"))
    return Outcome(len(pages), items, population=len(pages), note=snote(ctx, len(pages)))


# ============================================================================================ crawl record
def _vp_rows(ctx):
    from rules.mobile import _vp
    rows = real(ctx)
    if not rows or not any("viewport" in p or "viewport_tags" in p for p in rows):
        raise NotMeasured("this crawl did not record the viewport tag")
    return rows, [(p, _vp(p)) for p in rows if (_vp(p) or "").strip()]


@rule(id="ax-zoom-disabled", category=CAT,
      name="Pages that stop visitors from zooming",
      checks="HTML pages of the crawl whose viewport tag (the last one, as browsers read it) sets user-scalable=no (or "
             "0) or a maximum-scale under 2, so a phone cannot enlarge the page to 200% (WCAG 1.4.4's line, as axe "
             "and Lighthouse read it)",
      why="Visitors with weak eyesight enlarge text with two fingers; a page that blocks it is unreadable for them.",
      fix='Remove user-scalable=no and maximum-scale from the viewport tag: <meta name="viewport" '
          'content="width=device-width, initial-scale=1">.',
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Every crawled page, not a sample. iPhones ignore the setting since iOS 10, Android browsers "
                      "honour it. A viewport changed later by a script is not seen; pages with no viewport tag are "
                      "co-viewport-missing's.")
def r_zoom(ctx):
    from rules.mobile import _directives, _num
    rows, vps = _vp_rows(ctx)
    items = []
    for p, vp in vps:
        d = _directives(vp)
        why = []
        if d.get("user-scalable") in ("no", "0"):
            why.append(f"user-scalable={d['user-scalable']}")
        ms = _num(d.get("maximum-scale"))
        if ms is not None and ms < 2:
            why.append(f"maximum-scale={d['maximum-scale']}")
        if why:
            items.append(Item(p["url"], ", ".join(why)))
    return Outcome(len(vps), items, population=len(rows))


_LANG = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{1,8})*$|^(x|i)(-[a-z0-9]{1,8})+$", re.I)


@rule(id="ax-page-language", category=CAT,
      name="Pages without a valid page language",
      checks="HTML pages of the crawl whose <html> element has no lang attribute, an empty one, or one that is not "
             "a language code (en, en-US, es); 'en_US' with an underscore is not a code",
      why="Screen readers pick their voice and pronunciation from the page language, and browsers offer translation "
          "by it.",
      fix='Set the language on the <html> tag of the template: <html lang="en">.',
      needs="crawl", audience="client", max_severity="medium",
      false_positives="Every crawled page, not a sample. XHTML pages that declare only xml:lang are listed (the crawl "
                      "records lang only); a well-formed code that names no real language passes. The "
                      "Internationalization category points at this rule for the page language.")
def r_lang(ctx):
    rows = real(ctx)
    if not rows or not any("lang" in p for p in rows):
        raise NotMeasured("this crawl did not record the page language")
    items = []
    for p in rows:
        v = (p.get("lang") or "").strip()
        if not v:
            items.append(Item(p["url"], "no lang attribute" if p.get("lang") is None or p.get("lang") == ""
                              else "empty lang attribute"))
        elif not _LANG.match(v):
            items.append(Item(p["url"], f"lang=\"{v[:30]}\" is not a language code"))
    return Outcome(len(rows), items, population=len(rows))


# ============================================================================================ titles
_S = " on {n} of {m} sampled pages"
_S1 = " on 1 of {m} sampled pages"


def _t(one, many):
    return (one + _S1, many + _S)


CLIENT_TITLES = {
    "ax-control-names": _t("Controls without a name", "Controls without a name"),
    "ax-color-contrast": _t("Text with too little colour contrast", "Text with too little colour contrast"),
    "ax-form-labels": _t("Form fields without a label", "Form fields without a label"),
    "ax-link-names": _t("Links without text", "Links without text"),
    "ax-table-headers": _t("Data tables whose cells are not tied to headers",
                           "Data tables whose cells are not tied to headers"),
    "ax-touch-targets": _t("Tap targets smaller than 24 px", "Tap targets smaller than 24 px"),
    "ax-video-captions": _t("Videos without captions", "Videos without captions"),
    "ax-names-other": _t("Widgets without a name", "Widgets without a name"),
    "ax-keyboard": _t("Parts a keyboard cannot reach", "Parts a keyboard cannot reach"),
    "ax-definition-lists": _t("Definition lists built wrong", "Definition lists built wrong"),
    "ax-media-motion": _t("Blinking or scrolling text", "Blinking or scrolling text"),
    "ax-frame-titles-unique": _t("Frames sharing one title", "Frames sharing one title"),
    "ax-aria-attributes": _t("ARIA attributes that do not fit their element",
                             "ARIA attributes that do not fit their element"),
    "ax-aria-hidden-focus": _t("Hidden content a keyboard can still focus", "Hidden content a keyboard can still focus"),
    "ax-aria-roles": _t("Misspelled ARIA roles or attributes", "Misspelled ARIA roles or attributes"),
    "ax-duplicate-aria-ids": _t("Repeated ids that labels point to", "Repeated ids that labels point to"),
    "ax-frame-titles": _t("Frames without a title", "Frames without a title"),
    "ax-image-button-alt": _t("Image buttons without alt text", "Image buttons without alt text"),
    "ax-button-names": _t("Buttons without a name", "Buttons without a name"),
    "ax-hidden-body": _t("The whole page is hidden from screen readers", "The whole page is hidden from screen readers"),
    "ax-aria-structure": _t("ARIA widgets missing their parts", "ARIA widgets missing their parts"),
    "ax-list-structure": _t("Lists built wrong", "Lists built wrong"),
    "ax-object-alt": _t("Embedded objects without a text alternative", "Embedded objects without a text alternative"),
    "ax-svg-img-alt": _t("SVG images without a name", "SVG images without a name"),
    "ax-element-lang": _t("Invalid language codes inside the page", "Invalid language codes inside the page"),
    "ax-main-landmark": _t("No main content area", "No main content area"),
    "ax-axe-other": _t("Other accessibility problems", "Other accessibility problems"),
    "ax-autocomplete": _t("Form fields with a wrong autocomplete value", "Form fields with a wrong autocomplete value"),
    "ax-zoom-disabled": ("1 page stops visitors from zooming", "{n} pages stop visitors from zooming"),
    "ax-page-language": ("1 page does not say which language it is in",
                         "{n} pages do not say which language they are in"),
}


def _attach_titles():
    from rules.core import REGISTRY
    for r in REGISTRY:
        if r.id in CLIENT_TITLES:
            r.client_title = CLIENT_TITLES[r.id]


_attach_titles()
