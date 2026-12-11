"""List technical terms shown in Simple mode without an explanation (Stage 12 addendum).

    .venv/bin/python scripts/check_readability.py        # exit code 1 if anything needs fixing

Checks the text a Simple-mode reader sees: every plain-language summary written by campustwin/plain.py (runs in
output/runs/index.json, output/ensembles, output/sensitivity) and the text in web/js/plain.js + web/js/uncertainty.js
(outside the "@detailed-start ... @detailed-end" part, which only Detailed mode shows).
  REPLACE  = jargon that must not appear in Simple mode at all (say it in everyday words instead)
  EXPLAIN  = terms that may appear, but only if web/glossary.json explains them (the viewer adds a tooltip)
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from campustwin.config import OUTPUT  # noqa: E402

REPLACE = {"agent": "people", "agents": "people", "median": "typical", "percentile": "best case / worst case",
           "confidence interval": "likely range", "p/m²": "people per m²", "p/m2": "people per m²", "seed": "run",
           "seeds": "runs", "bootstrap": "(leave out)", "standard deviation": "(Detailed mode only)", "kpi": "result",
           "egress": "leaving", "ingress": "arriving", "baseline": "today's setup", "metric": "result",
           "sensitivity": "which assumption matters", "tornado": "chart", "pre-movement": "how long people take to start moving",
           "premovement": "how long people take to start moving", "throughput": "how many people get through",
           "hydraulic": "(leave out)", "jupedsim": "(leave out)", "sumo": "(leave out)", "wilson": "(Detailed mode only)",
           "ensemble": "many runs", "threshold": "limit", "convergence": "settled"}
EXPLAIN = ["people per m²", "simulated run", "simulated runs", "assumed inputs", "calibrated", "best case", "worst case",
           "typical", "likely range", "Fast Preview", "safe meeting point", "danger level", "Low risk", "High risk", "settled"]


def plain_texts(d, where: str):
    """(where, text) for every string inside a plain-language dict."""
    if isinstance(d, dict):
        for k, v in d.items():
            if k not in ("level", "category", "key", "unit", "xy", "labels"):
                yield from plain_texts(v, f"{where}.{k}")
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from plain_texts(v, f"{where}[{i}]")
    elif isinstance(d, str):
        yield where, d


def js_texts(path: Path):
    """Visible text in a JS file: string literals outside comments and the Detailed-only part, tags removed."""
    src = path.read_text()
    src = re.sub(r"// @detailed-start.*?// @detailed-end", "", src, flags=re.S)
    src = re.sub(r"^\s*//.*$", "", src, flags=re.M)
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    for m in re.finditer(r'`(?:[^`\\]|\\.)*`|"(?:[^"\\\n]|\\.)*"', src):
        t = m.group(0)[1:-1]
        while re.search(r"\$\{[^{}]*\}", t):                          # ${...} code, also nested
            t = re.sub(r"\$\{[^{}]*\}", " ", t)
        t = re.sub(r"\$\{.*?(\}|$)|^[^{]*?\}", " ", t, flags=re.S)  # pieces of a template split by an inner one
        t = re.sub(r"<code>.*?</code>", " ", t, flags=re.S)           # commands shown on purpose for the operator
        t = re.sub(r"<[^>]*>", " ", t)
        t = re.sub(r'class="[^"]*"|data-[a-z]+="[^"]*"', " ", t)
        bare = re.sub(r"\$\{[^{}]*\}", "", m.group(0)[1:-1])
        if re.search(r"[A-Za-z]{3}", t) and " " in re.sub(r"<[^>]*>", "", bare).strip():   # sentences, not ids / URLs
            yield f"{path.relative_to(ROOT)}:{src[:m.start()].count(chr(10)) + 1}", t


def sources():
    idx = OUTPUT / "runs" / "index.json"
    for e in json.loads(idx.read_text()) if idx.exists() else []:
        if e.get("plain") and not e.get("hidden"):
            yield from plain_texts(e["plain"], f"run {e['id']}")
    for kind in ("ensembles", "sensitivity"):
        for f in sorted((OUTPUT / kind).glob("*/summary.json")):
            yield from plain_texts(json.loads(f.read_text()).get("plain") or {}, f"{kind}/{f.parent.name}")
    for js in ("web/js/plain.js", "web/js/uncertainty.js"):
        yield from js_texts(ROOT / js)


def check() -> list[str]:
    glossary = {k.lower() for k in json.loads((ROOT / "web/glossary.json").read_text())}
    problems = set()
    for where, text in sources():
        low = text.lower()
        for term, fix in REPLACE.items():
            if re.search(rf"(?<![\w-]){re.escape(term)}(?![\w-])", low):
                problems.add(f"REPLACE  '{term}' -> {fix}    ({where})")
        for key in re.findall(r"\b[a-z]+_[a-z_]+(?:\.[a-z_]+)*\b", text):     # config keys like density_thresholds.warn
            problems.add(f"REPLACE  '{key}' (a settings name) -> everyday words    ({where})")
        for term in EXPLAIN:
            if re.search(rf"(?<!\w){re.escape(term.lower())}(?!\w)", low) and term.lower() not in glossary:
                problems.add(f"EXPLAIN  '{term}' has no glossary entry    ({where})")
    return sorted(problems)


if __name__ == "__main__":
    found = check()
    for p in found:
        print(p)
    print(f"{len(found)} problem(s)" if found else "OK: every technical term in Simple mode is explained or replaced.")
    sys.exit(1 if found else 0)
