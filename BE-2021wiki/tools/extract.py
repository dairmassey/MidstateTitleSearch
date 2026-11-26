#!/usr/bin/env python3
"""OCR one invoice PDF, parse it, and build review sheets for unsure rows.

  extract.py --next              first pending PDF in the ledger
  extract.py --pdf "NAME.pdf"    a specific PDF (name or path)
  extract.py --status            ledger summary
  add --no-ledger to calibrate on a PDF without recording it
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from common import (CROPS, MASTER, OCRDIR, PDF_DIR, REVIEW, ROOT, STAGING, STAGE_FIELDS,
                    load_ledger, pdf_sort_key, read_csv, save_ledger, similar, write_csv)
from parse import parse_page

SCALE = 2.0
SHEET_W, SHEET_MAX_H = 1000, 1500


def render(doc, page):
    return doc[page].render(scale=SCALE).to_pil().convert("L")


def binary():
    src, exe = ROOT / "tools" / "ocr.swift", ROOT / "tools" / "ocr"
    if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
        subprocess.run(["swiftc", "-O", str(src), "-o", str(exe)], check=True)
    return exe


def ocr(pdf):
    """OCR every page, cached in _work/ocr so reruns cost nothing."""
    cache = OCRDIR / f"{pdf.stem}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    tmp = CROPS / pdf.stem
    tmp.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf))
    paths = []
    for i in range(len(doc)):
        path = tmp / f"p{i:04d}.png"
        render(doc, i).save(path)
        paths.append(str(path))
    (tmp / "list.txt").write_text("\n".join(paths))
    subprocess.run([str(binary()), str(tmp / "list.txt"), str(tmp / "out.json")], check=True)
    raw = json.loads((tmp / "out.json").read_text())
    pages = [raw.get(p, []) for p in paths]
    OCRDIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(pages))
    for f in tmp.iterdir():
        f.unlink()
    tmp.rmdir()
    return pages


def collapse(rows):
    """Merge repeat scans of one invoice, keeping the cleanest reading."""
    groups, out = {}, []
    for r in rows:
        inv = r["invoice_number"]
        if not inv:
            out.append(r)
            continue
        for g in groups.setdefault(inv, []):
            names = (g[0]["name"], r["name"])
            if not all(names) or similar(*names) >= 0.6:
                g.append(r)
                break
        else:
            groups[inv].append([r])
    for inv, gs in groups.items():
        for g in gs:
            best = min(g, key=lambda r: (not r["name"], len(r["flags"]), -r["conf"], r["page"]))
            best["dup_pages"] = " ".join(str(r["page"]) for r in g if r is not best)
            for field in ("date", "county", "address"):
                if not best[field]:
                    donor = next((r[field] for r in g if r[field]), "")
                    if donor:
                        best[field] = donor
                        if field in best["flags"]:
                            best["flags"].remove(field)
            if best["date"] and "date" in best["flags"]:
                best["flags"].remove("date")
            if len(gs) > 1:
                best["flags"].append("same-number-different-name")
            out.append(best)
    return sorted(out, key=lambda r: r["page"])


def check_sequence(rows, file_year):
    nums = []
    for r in rows:
        m = re.match(r"(\d{4})-(\d+)$", r["invoice_number"])
        nums.append((int(m[1]), int(m[2])) if m else None)
    for i, r in enumerate(rows):
        if not nums[i]:
            continue
        year, n = nums[i]
        if file_year and abs(year - file_year) > 1:
            r["flags"].append("year")
        near = [x for x in nums[max(0, i - 2): i] + nums[i + 1: i + 3] if x]
        if r["layout"] == "form" and near and not r["dup_pages"] and all(abs(x[1] - n) > 50 for x in near):
            pass          # scans are often shuffled; not worth a review


def row_image(doc, r):
    """The few inches of the page a reviewer needs to check one row."""
    img = render(doc, r["page"] - 1)
    w, h = img.size

    def box(x0, y0, x1, y1):
        return img.crop((int(x0 * w), int(max(0, y0) * h), int(x1 * w), int(min(1, y1) * h)))

    y = float(r["y"])
    if "layout" in r["flags"]:
        parts = [box(0, 0.05, 1, 0.65)]
    elif r["layout"] == "form":
        parts = [box(0.03, y - 0.035, 0.62, y + 0.045), box(0.58, 0.08, 0.97, 0.165)]
    else:
        parts = [box(0.04, y - 0.085, 0.94, y + 0.13)]
    height = max(p.height for p in parts)
    strip = Image.new("L", (sum(p.width for p in parts), height), 255)
    x = 0
    for p in parts:
        strip.paste(p, (x, 0))
        x += p.width
    ratio = min(1.0, SHEET_W / strip.width) * 0.85
    return strip.resize((int(strip.width * ratio), int(strip.height * ratio)))


def ascii_(s):
    return s.encode("ascii", "replace").decode()


def sheets(pdf, flagged):
    REVIEW.mkdir(parents=True, exist_ok=True)
    for old in REVIEW.glob(f"{pdf.stem}-sheet-*.png"):
        old.unlink()
    doc = pdfium.PdfDocument(str(pdf))
    made, batch, height = [], [], 0

    def flush():
        sheet = Image.new("L", (SHEET_W, height), 255)
        draw, top = ImageDraw.Draw(sheet), 0
        for label, img in batch:
            draw.line((0, top, SHEET_W, top), fill=0, width=3)
            draw.text((6, top + 6), label[0], fill=0)
            draw.text((6, top + 19), label[1], fill=0)
            sheet.paste(img, (6, top + 34))
            top += img.height + 42
        path = REVIEW / f"{pdf.stem}-sheet-{len(made) + 1:02d}.png"
        sheet.save(path)
        made.append(path)

    for r in flagged:
        label = (
            ascii_(f"PAGE {r['page']}  [{', '.join(r['flags'])}]  inv={r['invoice_number']}  date={r['date']}"),
            ascii_(f"name={r['name']} | address={r['address']} | county={r['county']}"),
        )
        img = row_image(doc, r)
        if batch and height + img.height + 42 > SHEET_MAX_H:
            flush()
            batch, height = [], 0
        batch.append((label, img))
        height += img.height + 42
    if batch:
        flush()
    return made


def resolve(name):
    p = Path(name)
    for c in (p, ROOT / p, PDF_DIR / p, PDF_DIR / f"{name}.pdf"):
        if c.is_file():
            return c.resolve()
    sys.exit(f"PDF not found: {name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf")
    ap.add_argument("--next", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--no-ledger", action="store_true")
    args = ap.parse_args()
    ledger = load_ledger()
    order = sorted(ledger, key=lambda n: pdf_sort_key(Path(n)))

    if args.status:
        counts = {}
        for v in ledger.values():
            counts[v["status"]] = counts.get(v["status"], 0) + 1
        print(counts)
        todo = [n for n in order if ledger[n]["status"] != "merged"]
        print("next:", todo[0] if todo else "none")
        return
    if args.next:
        # a PDF waiting on review comes before starting a new one
        waiting = [n for n in order if ledger[n]["status"] == "ocr_done"]
        todo = waiting or [n for n in order if ledger[n]["status"] == "pending"]
        if not todo:
            print("Nothing pending. All PDFs are merged.")
            return
        if waiting:
            n = waiting[0]
            stem = Path(n).stem
            print(f"WAITING FOR REVIEW: {n}")
            for s in sorted(REVIEW.glob(f"{stem}-sheet-*.png")) + sorted(REVIEW.glob(f"{stem}-split.txt")):
                print("  review:", s)
            print(f'  then: python3 tools/merge.py --pdf "{n}"')
            return
        pdf = resolve(todo[0])
    elif args.pdf:
        pdf = resolve(args.pdf)
    else:
        ap.error("use --next, --pdf or --status")

    pages = ocr(pdf)
    rows, skipped = [], []
    for i, obs in enumerate(pages):
        r = parse_page(obs)
        if r is None:
            skipped.append(i + 1)
            continue
        r.update(page=i + 1, dup_pages="")
        rows.append(r)
    invoice_pages = len(rows)
    rows = collapse(rows)
    m = re.search(r"(20\d\d)", pdf.stem)
    check_sequence(rows, int(m[1]) if m else None)
    # repeat scans of invoices already in the wiki need no second review
    known = {}
    for m_ in read_csv(MASTER):
        known.setdefault(m_["invoice_number"], []).append(m_)
    for r in rows:
        if not r["flags"] or not r["name"]:
            continue
        text = f"{r['name']} {r['address']}"
        for old in known.get(r["invoice_number"], []):
            if similar(text, f"{old['name']} {old['address']}") >= 0.75 or similar(r["name"], old["name"]) >= 0.85:
                r.update(name=old["name"], address=old["address"], county=old["county"], flags=[])
                break
    flagged = [r for r in rows if r["flags"]]
    # split-only rows have trustworthy text: review them as text, not images
    # so are letters that simply print no county
    def text_only(r):
        # typed rows missing only a county or a clear name/address boundary
        return bool(r["name"]) and set(r["flags"]) <= {"county", "split"}

    splits = [r for r in flagged if text_only(r)]
    made = sheets(pdf, [r for r in flagged if not text_only(r)])
    listing = REVIEW / f"{pdf.stem}-split.txt"
    listing.unlink(missing_ok=True)
    if splits:
        listing.write_text("".join(f"{r['page']}|{r['name']}|{r['address']}\n"
                                   for r in splits), encoding="utf-8")
        made.append(listing)
    write_csv(STAGING / f"{pdf.stem}.csv",
              [dict(r, flags=" ".join(r["flags"])) for r in rows], STAGE_FIELDS)
    if not args.no_ledger:
        ledger[pdf.name] = {"status": "ocr_done", "pages": len(pages), "invoices": len(rows),
                            "flagged": len(flagged), "review_files": len(made)}
        save_ledger(ledger)
    print(f"{pdf.name}: {len(pages)} pages, {invoice_pages} invoice pages, "
          f"{len(rows)} unique, {len(flagged)} flagged ({len(splits)} text-only)")
    if skipped:
        print(f"  non-invoice pages skipped ({len(skipped)}): {skipped[:30]}")
    for s in made:
        print("  review:", s)
    print(f'  then: python3 tools/merge.py --pdf "{pdf.name}"')


if __name__ == "__main__":
    main()
