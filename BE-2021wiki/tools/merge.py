#!/usr/bin/env python3
"""Apply review fixes, merge one PDF into the master sheet, rebuild the wiki.

  merge.py --pdf "NAME.pdf"          merge (refuses if flagged rows have no fixes file)
  merge.py --pdf "NAME.pdf" --dry-run
  merge.py --rebuild                 regenerate wiki pages from the master sheet
  merge.py --lint                    consistency report, changes nothing
"""
import argparse, csv, datetime, re, shutil, sys
from pathlib import Path

from common import (COUNTIES, FIELDS, MASTER, REVIEW, SITE_CSV, STAGING, WIKI,
                    load_ledger, read_csv, save_ledger, similar, write_csv)


def load_fixes(path):
    """Fix rows are keyed by page. Blank cell = keep the parsed value,
    '-' = make it empty, invoice_number SKIP = drop the page."""
    fixes = {}
    for r in read_csv(path) if path.exists() else []:
        fixes.setdefault(r["page"].strip(), []).append(r)
    return fixes


def apply_fixes(rows, fixes):
    out = []
    for parsed in rows:
        # several fix rows for one page = one page billing several invoices
        for fix in fixes.get(parsed["page"], [{}]):
            if (fix.get("invoice_number") or "").strip().upper() == "SKIP":
                continue
            r = dict(parsed)
            for k in ("invoice_number", "date", "name", "address", "county"):
                v = (fix.get(k) or "").strip()
                if v:
                    r[k] = "" if v == "-" else v
            out.append(r)
    return out


def merge_rows(master, new):
    by_inv = {}
    for r in master:
        by_inv.setdefault(r["invoice_number"], []).append(r)
    added, dup, conflicts, dropped = 0, 0, [], []
    for r in new:
        name, inv = r["name"].strip(), r["invoice_number"].strip()
        if not name or not inv:
            dropped.append(r["page"])
            continue
        same = by_inv.get(inv, [])
        if any(similar(name, s["name"]) >= 0.6 for s in same):
            dup += 1
            continue
        if same:
            conflicts.append(f"{inv}: '{same[0]['name']}' vs '{name}'")
        m = re.match(r"(\d{4})-", inv)
        row = {"name": name, "address": r["address"].strip(),
               "county": r["county"].strip() or "Unresolved",
               "invoice_number": inv, "date": r["date"].strip(),
               "year": m[1] if m else ""}
        master.append(row)
        by_inv.setdefault(inv, []).append(row)
        added += 1
    return added, dup, conflicts, dropped


def slug(s):
    return s.replace(" ", "-").replace("/", "-")


def date_key(d):
    try:
        m, day, y = d.split("/")
        return (int(y), int(m), int(day))
    except ValueError:
        return (0, 0, 0)


def cell(s):
    return s.replace("|", "/")


def rebuild(master):
    by_county = {}
    for r in master:
        by_county.setdefault(r["county"], []).append(r)
    ordered = sorted(master, key=lambda r: (r["county"], r["name"].lower(), date_key(r["date"])))
    write_csv(MASTER, ordered, FIELDS)
    shutil.copyfile(MASTER, SITE_CSV)

    counties = WIKI / "counties"
    counties.mkdir(parents=True, exist_ok=True)
    wanted = set()
    for county, recs in by_county.items():
        recs = sorted(recs, key=lambda r: (r["name"].lower(), date_key(r["date"])))
        lines = [f"# {county} County", "",
                 f"{len(recs)} invoice(s) from title-examination invoices (Mid State Title Associates, LLC).", "",
                 "| Name | Address | Invoice # | Date |", "|---|---|---|---|"]
        lines += [f"| {cell(r['name'])} | {cell(r['address'])} | {cell(r['invoice_number'])} | {cell(r['date'])} |"
                  for r in recs]
        path = counties / f"{slug(county)}-County.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        wanted.add(path.name)
    for old in counties.glob("*-County.md"):
        if old.name not in wanted:
            old.unlink()

    years = {}
    for r in master:
        years[r["year"]] = years.get(r["year"], 0) + 1
    ledger = load_ledger()
    merged = sorted(n for n, v in ledger.items() if v["status"] == "merged")
    lines = ["# Examinees Index", "",
             "Source: Mid State Title Associates, LLC title-examination invoices.", "",
             f"Total invoices with examinee data: {len(master)}", "", "## By County", ""]
    lines += [f"- [{c} County](counties/{slug(c)}-County.md) — {len(v)}"
              for c, v in sorted(by_county.items(), key=lambda x: (-len(x[1]), x[0]))]
    lines += ["", "## By Invoice Year", ""]
    lines += [f"- {y or 'unknown'} — {n}" for y, n in sorted(years.items())]
    lines += ["", "## Sources", "", "- `MTA 2016 INVOICES.pdf`", "- `MTA 2018 INVOICES.pdf`"]
    lines += [f"- `{n}` — {ledger[n].get('added', 0)} added" for n in merged]
    (WIKI / "index.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def lint(master):
    seen, problems = {}, []
    valid = set(COUNTIES) | {"Unresolved"}
    for r in master:
        inv = r["invoice_number"]
        if inv in seen and similar(seen[inv], r["name"]) < 0.6:
            problems.append(f"duplicate number {inv}: '{seen[inv]}' / '{r['name']}'")
        seen.setdefault(inv, r["name"])
        if any(c not in valid for c in r["county"].split(" & ")):
            problems.append(f"{inv}: county '{r['county']}' is not a Georgia county")
        m = re.search(r"/(\d{4})$", r["date"])
        if m and r["year"] and abs(int(m[1]) - int(r["year"])) > 1:
            problems.append(f"{inv}: date {r['date']} far from invoice year")
    print(f"{len(problems)} lint findings")
    for p in problems[:25]:
        print(" ", p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--lint", action="store_true")
    ap.add_argument("--accept-unreviewed", action="store_true")
    args = ap.parse_args()
    master = read_csv(MASTER)
    if args.lint:
        return lint(master)
    if args.rebuild:
        rebuild(master)
        return print(f"rebuilt from {len(master)} rows")
    if not args.pdf:
        ap.error("--pdf, --rebuild or --lint")

    stem = Path(args.pdf).stem
    name = f"{stem}.pdf"
    staged = STAGING / f"{stem}.csv"
    if not staged.exists():
        sys.exit(f"no staging file; run extract.py first: {staged}")
    rows = read_csv(staged)
    flagged = sum(1 for r in rows if r["flags"])
    fixfile = REVIEW / f"{stem}-fixes.csv"
    if flagged and not fixfile.exists() and not args.accept_unreviewed:
        sys.exit(f"{flagged} flagged rows are unreviewed. Read the sheets, then write {fixfile}")
    fixes = load_fixes(fixfile)
    rows = apply_fixes(rows, fixes)
    before = len(master)
    added, dup, conflicts, dropped = merge_rows(master, rows)
    print(f"{name}: +{added} added, {dup} already present, {len(dropped)} without name/number, "
          f"{len(conflicts)} number conflicts ({before} -> {len(master)})")
    if dropped:
        print("  dropped pages:", " ".join(dropped[:40]))
    for c in conflicts[:10]:
        print("  conflict", c)
    if args.dry_run:
        return

    ledger = load_ledger()
    entry = ledger.setdefault(name, {})
    entry.update(status="merged", added=added, reviewed=len(fixes), dropped=len(dropped))
    save_ledger(ledger)
    if not MASTER.with_suffix(".bak").exists():
        shutil.copyfile(MASTER, MASTER.with_suffix(".bak"))     # one-time original
    rebuild(master)
    log = WIKI / "log.md"
    if not log.exists():
        log.write_text("# Log\n\n", encoding="utf-8")
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"## [{datetime.date.today()}] ingest | {name} | {added} added, "
                f"{dup} duplicates, {len(fixes)} reviewed, {len(dropped)} dropped\n")
    done = sum(1 for v in ledger.values() if v["status"] == "merged")
    print(f"  wiki rebuilt. {done}/{len(ledger)} PDFs merged.")
    if done % 5 == 0:
        lint(master)


if __name__ == "__main__":
    main()
