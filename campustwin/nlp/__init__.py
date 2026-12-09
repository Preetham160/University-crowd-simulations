"""Stage 10 natural-language control: parse(text) -> ParsedRequest, explain(run, base) -> short text.

parse: AI parser when a key is set (CAMPUSTWIN_ANTHROPIC_KEY), else — or when it fails — the keyword parser.
Both produce the RAW dict of schema.SCHEMA; schema.validate() checks it against the campus + assumptions and
returns what to run (route run | optimise | ask). Nothing from the text is executed or used as a path.
"""
import re

from campustwin.config import load_assumptions
from campustwin.nlp import ai
from campustwin.nlp.keywords import keyword_parse
from campustwin.nlp.schema import Vocab, validate


def parse(text: str, a: dict | None = None) -> dict:
    a = a or load_assumptions()
    v = Vocab(a)
    text = (text or "").strip()[: a["nlp"]["max_text_chars"]]
    try:
        raw, hit = ai.ai_parse(text, v)
        return validate(raw, v, "ai", "AI parser" + (" (answer from cache)" if hit else ""))
    except ai.AIUnavailable as e:
        why = str(e)
        note = ("No AI key — using keyword parser" if why == "no AI key" else f"{why[0].upper() + why[1:]} — using keyword parser")
        return validate(keyword_parse(text, v), v, "keyword", note)


# ------------------------------------------------------------------ result explanation
def fmt(v, unit):
    if v is None:
        return "–"
    if unit == "s":
        s = int(v + 0.5)                       # round halves up, like the viewer
        return f"{s // 60}:{s % 60:02d}"
    if unit == "p/m2":
        return f"{v:.2f} people/m²"
    return f"{v:,.0f}"


def facts(run: dict, base: dict | None) -> list[dict]:
    """KPI changes as plain facts: [{label, before, after, pct, verdict, text}] (numbers pre-formatted)."""
    out = []
    for k in run["kpis"]:
        if k["v"] is None:
            continue
        b = next((x for x in (base or {}).get("kpis", []) if x["k"] == k["k"]), None)
        f = {"label": k["label"], "after": fmt(k["v"], k["unit"]), "better": k["better"]}
        if b and b["v"] is not None:
            f["before"] = fmt(b["v"], k["unit"])
            d = k["v"] - b["v"]
            f["pct"] = round(100 * d / b["v"]) if b["v"] else None
            good = (d < 0) == (k["better"] == "lower")
            f["verdict"] = "same" if abs(d) < 1e-9 or f["before"] == f["after"] or k["better"] == "none" else ("better" if good else "worse")
            pct = f" ({abs(f['pct'])}% {f['verdict']})" if f["pct"] is not None and f["verdict"] != "same" else ""
            f["text"] = f"{k['label']}: {f['before']} before, {f['after']} after{pct}"
        else:
            f["text"] = f"{k['label']}: {f['after']}"
        out.append(f)
    return out


def template(fs: list[dict], has_base: bool) -> str:
    """Explanation without AI: the main number, the biggest win and the biggest downside."""
    main = next((f for f in fs if f["better"] != "none"), None)
    if not main:
        return "This run has no headline numbers to explain."
    if not has_base:
        return f"{main['label']}: {main['after']}. " + " ".join(f"{f['label']}: {f['after']}." for f in fs[1:3] if f["better"] != "none")
    by = lambda verdict: sorted((f for f in fs if f.get("verdict") == verdict and f is not main and f.get("pct") is not None),
                                key=lambda f: -abs(f["pct"]))
    s = (f"{main['label']} went from {main['before']} to {main['after']}"
         + (f", {abs(main['pct'])}% {main['verdict']}." if main.get("verdict") in ("better", "worse") and main.get("pct") is not None
            else ", about the same."))
    if by("better"):
        f = by("better")[0]
        s += f" Biggest improvement: {f['label'].lower()} ({f['before']} → {f['after']})."
    if by("worse"):
        f = by("worse")[0]
        s += f" Downside: {f['label'].lower()} got worse ({f['before']} → {f['after']})."
    return s


NUM = re.compile(r"\d[\d,]*(?:[.:]\d+)?")


def explain(run: dict, base: dict | None, a: dict | None = None) -> dict:
    """{text, by: ai|template, note}. AI text is used only if every number in it appears in the facts."""
    a = a or load_assumptions()
    fs = facts(run, base)
    tmpl = template(fs, base is not None)
    lines = [f["text"] for f in fs]
    try:
        text = ai.ai_explain(a, lines, f"{run['id']}|{base and base['id']}")
    except ai.AIUnavailable as e:
        return {"text": tmpl, "by": "template", "note": str(e)}
    allowed = set(NUM.findall(" ".join(lines)))
    invented = [n for n in NUM.findall(text) if n not in allowed]
    if invented or not text:
        return {"text": tmpl, "by": "template", "note": "AI explanation used numbers not in the run — replaced by the standard text"}
    return {"text": text, "by": "ai", "note": None}
