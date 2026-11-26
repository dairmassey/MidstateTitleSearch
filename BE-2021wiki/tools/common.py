"""Shared paths and helpers for the invoice ingest pipeline."""
import csv, difflib, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # BE-2021wiki/
PDF_DIR = ROOT / "Midstate Title"
WIKI = ROOT / "wiki"
WORK = ROOT / "_work"
LEDGER = WORK / "ledger.json"
STAGING = WORK / "staging"
REVIEW = WORK / "review"
OCRDIR = WORK / "ocr"
CROPS = WORK / "crops"
MASTER = WIKI / "examinees_all.csv"
SITE_CSV = ROOT.parent / "examinees_all.csv"
FIELDS = ["name", "address", "county", "invoice_number", "date", "year"]
STAGE_FIELDS = ["page", "invoice_number", "date", "name", "address", "county",
                "layout", "conf", "flags", "dup_pages", "y"]
COUNTIES = (ROOT / "tools" / "georgia_counties.txt").read_text().strip().split(",")


def pdf_sort_key(p):
    m = re.search(r"((?:19|20)\d\d)\s*(\d+)?", p.stem)
    return (int(m.group(1)), int(m.group(2) or 0), p.name) if m else (9999, 0, p.name)


def load_ledger():
    led = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    for p in PDF_DIR.glob("*.pdf"):              # new drops become pending
        led.setdefault(p.name, {"status": "pending"})
    return led


def save_ledger(led):
    WORK.mkdir(exist_ok=True)
    tmp = LEDGER.with_suffix(".tmp")
    tmp.write_text(json.dumps(led, indent=1, sort_keys=True))
    tmp.replace(LEDGER)


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def similar(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def match_county(word):
    w = re.sub(r"[^A-Za-z ]", "", word).strip()
    if not w:
        return None
    lower = {c.lower(): c for c in COUNTIES}
    if w.lower() in lower:
        return lower[w.lower()]
    hit = difflib.get_close_matches(w.lower(), lower, n=1, cutoff=0.8)
    return lower[hit[0]] if hit else None
