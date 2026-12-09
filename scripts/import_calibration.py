"""Load real measurements from a CSV into data/calibration.yaml (checked first; nothing is written if a row is wrong).

    .venv/bin/python scripts/import_calibration.py my_counts.csv [--dry-run]
    .venv/bin/python scripts/import_calibration.py --status

CSV columns: key, value, file (assumptions | campus_overrides, default assumptions), source, date, notes.
Rows with an empty value are skipped, so data/calibration_template.csv can be filled in gradually.
Values are read as YAML: 1.8, 4, [20, 75], true. A row with the same key + file replaces the earlier entry.
Privacy: only these columns are accepted, and values must be numbers (or lists / true-false) — counts and averages,
never data about a single person.
"""
import argparse
import csv
import sys

import yaml

from campustwin import calibration as cal
from campustwin.config import ASSUMPTIONS_FILE, ROOT, load_assumptions

COLUMNS = {"key", "value", "file", "source", "date", "notes"}
BASE = {"assumptions": lambda: load_assumptions(measured=False),
        "campus_overrides": lambda: yaml.safe_load((ROOT / "data/campus_overrides.yaml").read_text())}


def status() -> None:
    s = cal.status(yaml.safe_load(ASSUMPTIONS_FILE.read_text()))
    print(f"{s['measured']} of {s['inputs']} assumed numbers are measured; {s['campus_measured']} campus values measured.")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("csv", nargs="?")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    if args.status or not args.csv:
        return status()
    with open(args.csv, newline="") as f:
        rows = list(csv.DictReader(f))
    extra = set(rows[0] if rows else []) - COLUMNS
    if extra:
        sys.exit(f"Refused: unknown column(s) {sorted(extra)}. Allowed: {sorted(COLUMNS)} (no personal data).")
    new, problems = [], []
    for n, r in enumerate(rows, start=2):
        if not (r.get("value") or "").strip():
            continue
        e = {"key": r["key"].strip(), "value": yaml.safe_load(r["value"]), "file": (r.get("file") or "assumptions").strip(),
             "source": (r.get("source") or "").strip(), "date": (r.get("date") or "").strip()}
        if (r.get("notes") or "").strip():
            e["notes"] = r["notes"].strip()
        if e["file"] not in BASE:
            problems.append(f"line {n}: file must be one of {list(BASE)}")
            continue
        p = cal.check(e, BASE[e["file"]]())
        (problems.append(f"line {n} ({e['key']}): {p}") if p else new.append(e))
    if problems:
        sys.exit("Nothing written. Fix these rows:\n  " + "\n  ".join(problems))
    keep = [e for e in cal.entries() if (e["key"], e.get("file", "assumptions")) not in {(x["key"], x["file"]) for x in new}]
    merged = keep + new
    for e in new:
        print(f"  {e['file']}: {e['key']} = {e['value']}   ({e['source']}, {e['date']})")
    if args.dry_run:
        return print(f"dry run: {len(new)} value(s) OK, nothing written")
    text = cal.FILE.read_text().split("measured:")[0] if cal.FILE.exists() else ""
    cal.FILE.write_text(text + yaml.safe_dump({"measured": merged}, sort_keys=False, allow_unicode=True))
    print(f"wrote {cal.FILE} ({len(merged)} measured values)")
    if any(e["file"] == "campus_overrides" for e in new):
        print("campus values changed: re-run  .venv/bin/python scripts/build_campus.py")
    status()


if __name__ == "__main__":
    main()
