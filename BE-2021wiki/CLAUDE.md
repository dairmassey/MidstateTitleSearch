# Invoice wiki: ingest runbook

Source PDFs are scanned Mid State Title invoices. The wiki records only the person or
entity examined, the address, county, invoice number and date. Ignore Bill To / TO,
amounts and handwritten billing notes.

## Rules
- **Never read whole page images or PDFs into context.** Local OCR (Apple Vision) does
  the reading; you only check what the scripts flag.
- **One PDF at a time, in this session.** No subagents, no parallel extraction.
- Working state lives in `_work/` (never `/tmp`). It survives rate limits and restarts.
- The PDFs are read-only. Do not hand-edit `wiki/`; change data through the scripts.

## Loop (run from `BE-2021wiki/`)
1. `python3 tools/extract.py --next`
   Picks the oldest unfinished PDF (chronological, then file suffix), OCRs it, and lists
   review files. A PDF still waiting on review is shown before any new one is started.
2. Review only the listed files:
   - `_work/review/<pdf>-split.txt`: lines of `page|name|address`. The OCR text is right.
     Check only the name/address boundary, and that no county is hiding in either field.
     Policy or file numbers are not addresses (`-`).
   - `_work/review/<pdf>-sheet-NN.png`: one strip per row, labelled with page, flags and
     the parsed values. Check each against the image.
3. Write `_work/review/<pdf>-fixes.csv`, **only for rows that need a change**:
   ```
   page,invoice_number,date,name,address,county
   3,,,Margaret C Bowden,Rosewood Lane,
   72,,,Macon Bibb County,Swamp Raod Macon,
   9,SKIP,,,,
   ```
   Blank cell = keep parsed value. `-` = make empty. `SKIP` = drop the page (not an
   invoice, or a bad duplicate). Repeat a page number on several lines when
   one page bills several invoice numbers. Quote values containing commas. If nothing needs
   changing, write just the header line.
4. `python3 tools/merge.py --pdf "<name>.pdf"`
   Merges into `wiki/examinees_all.csv`, rebuilds county pages and `index.md`, appends
   `log.md`, copies the CSV to the search app (`../examinees_all.csv`), updates the ledger.
5. The search site does not update by itself. When a batch is done, the user runs
   `npm run encrypt` from the project root (it asks for the site password; never type
   it for them), then commits `data/records.enc`. The plain CSV is never committed.
6. Check the output line. Investigate if it reports many dropped pages or number
   conflicts. Then go to step 1.

`python3 tools/extract.py --status` shows progress. New PDFs dropped into
`Midstate Title/` are picked up automatically.

## Review judgement
- Copy what is printed. Do not correct spellings of names or streets. Counties must be
  real Georgia county names.
- Law-firm payment cover letters ("Dear ...") are skipped automatically; `SKIP` any
  that slip through.
- Older letters sometimes print no address or county at all: leave blank (county becomes
  `Unresolved`). That is not an error.
- No street given (rural road): address is the road, name is everything before it.
- A row with no name or invoice number is not merged. The merge reports its page number.

## Flags
| flag | meaning |
|---|---|
| split | name/address boundary unclear |
| county | no Georgia county recognised |
| city-or-county | "Macon" may be the city, with the county missing |
| invoice, date, name | field not found |
| low-conf | OCR was unsure |
| same-number-different-name | OCR slip, or two real invoices sharing a number |
| sequence, year | invoice number looks misread |
| layout | page does not match either known template |

## Layouts
Letters ("INVOICE FOR REPORT OF FINDINGS", examinee under `RE:`) are used up to about
early 2009; the QuickBooks form (examinee line above "Total") after that. Both are
detected per page by `tools/parse.py`. If a new layout makes most rows flag, fix the
parser rather than reviewing hundreds of rows. OCR is cached in `_work/ocr/`, so
re-running `extract.py --pdf` after a parser change is instant. Do that **before**
writing fixes, and do not re-extract a merged PDF to correct it (merge only adds rows).

## Health check
`python3 tools/merge.py --lint` (also runs automatically every 5 merged PDFs).
