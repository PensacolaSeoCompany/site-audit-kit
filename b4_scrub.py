"""The ONE credential mask, for stages other than the crawl (render-check.py, lh-summary.py). READ-ONLY, no network.

full-extract.py holds the definition (_b4_scrub and the patterns it uses) and cannot be imported: it parses its
command line and opens its output when loaded. This module compiles exactly those definitions out of full-extract.py's
source (ast; nothing else of that file runs), so a stage that stores page text or addresses masks them with the same
function, the same patterns and the same masked form as the crawl record. One masking function, applied at the point
of storing.

    from b4_scrub import scrub
    record = scrub(record, raw_html, rendered_html)     # every credential found in any of them is masked everywhere
"""
import ast
import json
import os
import re
from collections import Counter

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "full-extract.py")
NAMES = ("_NW", "_B4_SECRETS", "_B4_PASSWORD_KINDS", "_B4_PLACEHOLDER", "_B4_MASKED",
         "_b4_value_ok", "_b4_find", "_b4_mask", "_b4_scrub")


def _load():
    with open(SRC, encoding="utf-8") as f:
        tree = ast.parse(f.read(), SRC)
    keep = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in NAMES:
            keep.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in NAMES for t in node.targets):
            keep.append(node)
    got = {n.name if isinstance(n, ast.FunctionDef) else n.targets[0].id for n in keep}
    missing = set(NAMES) - got
    if missing:
        raise ImportError(f"full-extract.py no longer defines {sorted(missing)}: b4_scrub.py must follow it")
    ns = {"re": re, "json": json, "Counter": Counter}
    exec(compile(ast.Module(body=keep, type_ignores=[]), SRC, "exec"), ns)
    return ns


_NS = _load()
scrub = _NS["_b4_scrub"]
find = _NS["_b4_find"]
