"""Turn one page of OCR observations into an invoice row (two layouts)."""
import re
from common import match_county

INV = re.compile(r"\b((?:19|20)\d\d)\s*[-–—]\s*(\d{1,4})\b")
DATE = re.compile(r"\b(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*((?:19|20)\d\d)\b")
MONTHS = "january february march april may june july august september october november december".split()
LONGDATE = re.compile(r"\b(" + "|".join(MONTHS) + r")\.?\s*(\d{1,2})\s*[,.]?\s*((?:19|20)\d\d)", re.I)
COUNTY_WORD = r"(?:counties|county|cty|conty|coun?ty|counrty|jcounty)"
ENTITY = r"\b(?:L\.?L\.?L?\.?C|L\.?L\.?L?\.?P|Inc|Corp|Corporation|Company|Co|Trust|Trustees?|Authority|Bank|Estate|Association|Assoc|etal|et al)\b\.?,?"
ROAD = r"\b(?:road|raod|rd|street|st|highway|hwy|drive|dr|lane|ln|court|ct|avenue|ave|boulevard|blvd|way|parkway|pkwy|trail|circle|cir|place|pl|terrace|loop|pike)\b"


def lines_of(obs):
    """Observations in reading order, grouped into visual lines."""
    out = []
    for o in sorted(obs, key=lambda o: o["y"] + o["h"] / 2):
        mid = o["y"] + o["h"] / 2
        if out and abs(out[-1]["mid"] - mid) < 0.008:
            out[-1]["parts"].append(o)
        else:
            out.append({"mid": mid, "parts": [o]})
    for ln in out:
        ln["parts"].sort(key=lambda o: o["x"])
        ln["t"] = " ".join(o["t"] for o in ln["parts"]).strip()
    return out


def clean(s):
    return re.sub(r"\s+", " ", s).strip(" ,;:-|_.")


def split_county(text):
    """'... Macon Bibb County, GA' -> ('... Macon', 'Bibb', flags)."""
    t = clean(re.sub(r"[,\s]+(?:GA|Ga|Georgia)\.?\s*$", "", clean(text)))
    t = re.sub(r"([a-z])(County)\b", r"\1 \2", t)      # "BibbCounty"
    had_word = bool(re.search(r"\b" + COUNTY_WORD + r"\.?\s*$", t, re.I))
    t = clean(re.sub(r"\b" + COUNTY_WORD + r"\.?\s*$", "", t, flags=re.I))
    tokens = t.split()
    if not tokens:
        return "", "", ["county"]
    if len(tokens) >= 3 and tokens[-2] in ("&", "and"):
        a, b = match_county(tokens[-3]), match_county(tokens[-1])
        if a and b:
            return clean(" ".join(tokens[:-3])), f"{a} & {b}", []
    if len(tokens) >= 3 and tokens[-1] == "Macon" and tokens[-2] == "Bibb":
        return clean(" ".join(tokens[:-2]) + " Macon"), "Bibb", []
    for n in (2, 1):
        if len(tokens) >= n:
            c = match_county(" ".join(tokens[-n:]))
            if c and (n == 1 or " " in c):
                flags = ["city-or-county"] if c == "Macon" and not had_word else []
                return clean(" ".join(tokens[:-n])), c, flags
    # "... Pulaski County Smith Rd": a county named mid-line with the word County
    for m in re.finditer(r"\b([A-Z][A-Za-z]+)\s+(?:County|Cty|county|cty)\b\.?", t):
        c = match_county(m[1])
        if c:
            return clean(t[: m.start()] + " " + t[m.end():]), c, []
    return t, "", ["county"]


def split_name_address(text):
    t = clean(text)
    if not t:
        return "", "", ["name"]
    lot = re.search(r"\b(?:Lots?)\b[\s|]*\d", t, re.I)
    if lot and lot.start() > 0:
        return clean(t[: lot.start()]), clean(t[lot.start():]), []
    m = re.search(r"(?<![#\w])\d+[A-Za-z]?\b(?=.)", t)
    if m and m.start() > 0:
        head, tail = clean(t[: m.start()]), clean(t[m.start():])
        if head:
            return head, tail, []
    ents = list(re.finditer(ENTITY, t, re.I))
    if ents and ents[-1].end() < len(t):
        return clean(t[: ents[-1].end()]), clean(t[ents[-1].end():]), []
    if re.search(ROAD, t, re.I):
        return t, "", ["split"]          # road without a number: needs eyes
    if ents:
        return t, "", []
    return t, "", ["split"]


def find_date(text):
    m = DATE.search(text)
    if m:
        return f"{int(m[1])}/{int(m[2])}/{m[3]}"
    m = LONGDATE.search(text)
    if m:
        return f"{MONTHS.index(m[1].lower()) + 1}/{int(m[2])}/{m[3]}"
    return ""


def parse_form(obs, lines):
    flags = []
    head = " ".join(o["t"] for o in obs if o["y"] < 0.2 and o["x"] > 0.5)
    # the invoice box sits at the far right; widen only if it is not there
    near = " ".join(o["t"] for o in obs if o["y"] < 0.2 and o["x"] > 0.72)
    m = INV.search(near) or INV.search(head)
    inv = f"{m[1]}-{int(m[2])}" if m else ""
    date = find_date(head)
    total = [o["y"] for o in obs if o["t"].strip().lower() == "total" and o["y"] > 0.6]
    anchor = total[0] if total else 0.757
    body = [o for o in obs if anchor - 0.035 <= o["y"] <= anchor + 0.04 and o["x"] < 0.55]
    printed = [ln["t"] for ln in lines_of(body)]
    text = " ".join(printed)
    rest, county, cf = split_county(text)
    name, address, sf = split_name_address(rest)
    # the form usually prints the name on line 1 and the address under it
    if len(printed) >= 2:
        first = clean(printed[0])
        wrapped = re.search(r"\d", first) or re.search(ROAD + r"|\b(?:county|cty)\b", first, re.I)
        if not wrapped and rest.startswith(first) and len(rest) > len(first):
            name, address, sf = first, clean(rest[len(first):]), []
    flags += cf + sf
    if not inv:
        flags.append("invoice")
    if not date:
        flags.append("date")
    conf = min([o["c"] for o in body] or [0])
    return dict(invoice_number=inv, date=date, name=name, address=address,
                county=county, layout="form", conf=conf, flags=flags, y=anchor)


def parse_letter(obs, lines):
    flags = []
    full = "\n".join(ln["t"] for ln in lines)
    m = re.search(r"REPORT\s+OF\s+FINDINGS\D{0,6}" + INV.pattern, full, re.I) or INV.search(full)
    inv = f"{m[1]}-{int(m[2])}" if m else ""
    dated = re.search(r"DATE\s*:?\s*(.+)", full)
    date = (find_date(dated[1]) if dated else "") or find_date(full)
    start = next((i for i, ln in enumerate(lines) if re.match(r"[^A-Za-z]{0,4}R0?E\b\s*[:;]?", ln["t"])), None)
    block, used, y = [], [], 0.3
    if start is not None:
        y = lines[start]["mid"]
        for ln in lines[start:start + 7]:
            # typed block starts at the left; anything further right is handwriting
            parts = [o for o in ln["parts"] if o["x"] < 0.55]
            if not parts:
                continue
            ln = dict(ln, parts=parts, t=" ".join(o["t"] for o in parts))
            t = clean(re.sub(r"^[^A-Za-z]{0,4}R0?E\b\s*[:;]?", "", ln["t"]))
            if re.match(r"(FEE|DATE|EXPENSES|TOTAL)\b", t):
                break
            if block and ln["mid"] - used[-1]["mid"] > 0.045:
                break
            if t:
                block.append(t)
                used.append(ln)
    name = block[0] if block else ""
    address, county, cf = "", "", ["county"]
    rest = block[1:]
    for i, t in enumerate(rest):
        if re.search(r"\b" + COUNTY_WORD + r"\b(?:[,.\s]+(?:GA|Georgia))?[.\s]*$", t, re.I):
            before, county, cf = split_county(t)
            address = clean(", ".join(rest[:i] + ([before] if before else [])))
            break
    else:
        address = clean(", ".join(rest))
    flags += cf
    if not inv:
        flags.append("invoice")
    if not name:
        flags.append("name")
    # many typed letters carry no date; it only matters alongside another problem
    # (hand-filled blank forms also lack the county, so they still get reviewed)
    if not date and flags:
        flags.append("date")
    conf = min([o["c"] for ln in used for o in ln["parts"]] or [0])
    return dict(invoice_number=inv, date=date, name=name, address=address,
                county=county, layout="letter", conf=conf, flags=flags, y=y)


def parse_page(obs):
    """Return a row dict, or None when the page is not an invoice."""
    lines = lines_of(obs)
    full = " ".join(ln["t"] for ln in lines)
    if re.search(r"AMOUNT\s+(DUE|ENC)|Balance\s+forward", full, re.I):
        return None          # account statement, lists many invoice numbers
    if re.search(r"REPORT\s+OF\s+FINDINGS", full, re.I):
        row = parse_letter(obs, lines)
    elif re.search(r"Bill\s*To|Balance\s+Due", full, re.I):
        row = parse_form(obs, lines)
    elif re.search(r"\bDear\b", full):
        return None          # a law firm's payment cover letter, not an invoice
    elif re.search(r"mid\s*state\s+title|invoice", full, re.I):
        row = parse_letter(obs, lines)
        row["flags"].append("layout")
    else:
        return None
    if "layout" in row["flags"] and not row["invoice_number"] and not row["name"]:
        return None          # stray letter or attachment: nothing to record
    if row["conf"] < 0.5 and (row["name"] or row["county"]):
        row["flags"].append("low-conf")
    return row
