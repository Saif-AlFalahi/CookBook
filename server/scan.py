"""Read a nutrition label photo, free and on this server: ocr.py finds the text (twice), label.py turns it into columns, this file compares.
A value the two reads disagree on is returned blank, never guessed. The barcode, if visible, is looked up on Open Food Facts (only the number is sent)."""
import base64, itertools, json, os, subprocess, threading, urllib.request
import label

PYTHON = os.environ.get("LBL_OCR_PYTHON", "/opt/littlebylittle/ocr/bin/python")
OFF = os.environ.get("LBL_OFF_URL", "https://world.openfoodfacts.org/api/v2/product/")
MACROS = ("kcal", "protein", "carbs", "fat", "fiber")
MAX_PHOTOS = 3
TIMEOUT = 70  # stays under nginx's 95 s and Cloudflare's 100 s
busy = threading.Lock()  # one scan at a time: it uses every core


class ScanError(Exception):
    def __init__(self, code, msg): super().__init__(msg); self.code = code


def ocr(images):
    if not os.path.exists(PYTHON): raise ScanError(503, "The label reader is not installed on the server yet.")
    if not busy.acquire(timeout=10): raise ScanError(503, "Another scan is running. Try again in a moment.")
    try:
        p = subprocess.run([PYTHON, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr.py")], input=json.dumps(images).encode(), capture_output=True, timeout=TIMEOUT)
        if p.returncode: print(p.stderr.decode(errors="replace")[-800:], flush=True); raise ScanError(422, "This photo could not be read. Try another one.")
        return json.loads(p.stdout)
    except subprocess.TimeoutExpired: raise ScanError(504, "Reading took too long. Try one photo, closer to the table.")
    finally: busy.release()


def lookup(barcode):
    """What Open Food Facts has: {"name", "unit", "values" per 100}. Entered by shoppers and often outdated, so it never overrules the label."""
    try:
        req = urllib.request.Request(OFF + barcode + "?fields=product_name,product_name_en,brands,nutriments,product_quantity_unit,serving_quantity_unit",
                                     headers={"User-Agent": "LittleByLittleCookbook/1.0"})
        with urllib.request.urlopen(req, timeout=6) as r: p = json.load(r)["product"]
        n = p.get("nutriments") or {}
        got = {k: n.get(f + "_100g") for k, f in zip(MACROS, ("energy-kcal", "proteins", "carbohydrates", "fat", "fiber"))}
        name = (p.get("product_name_en") or p.get("product_name") or "").strip(); brand = (p.get("brands") or "").split(",")[0].strip()
        if brand and brand.lower() not in name.lower(): name = (brand + " " + name).strip()
        return {"name": name[:120] or None, "unit": "ml" if "ml" in (p.get("product_quantity_unit"), p.get("serving_quantity_unit")) else "g",
                "values": {k: round(float(v), 2) for k, v in got.items() if isinstance(v, (int, float)) and 0 <= v <= 900}}
    except Exception: return None  # not listed, offline or changed: the label is enough


def pick(read):
    """The column to save: per 100 g/ml if printed, else the fullest one with a weight."""
    sized = lambda c: bool(c["amount"] and c["amount"] > 0 and c["unit"] != "none")
    return max(read["columns"], key=lambda c: (sized(c), sized(c) and c["amount"] == 100, sum(c[k] is not None for k in MACROS)), default=None)


def near(a, b, tol): return abs(a - b) <= tol


def adds_up(v):
    """Do protein, carbs and fat give the printed energy? Fibre may or may not be counted in the carbs."""
    fib, base = v.get("fiber", 0), 4 * v["protein"] + 9 * v["fat"]
    tol = 0.05 * v["kcal"] + 8
    return base + 4 * max(0, v["carbs"] - fib) - tol <= v["kcal"] <= base + 4 * v["carbs"] + 2 * fib + tol


def merge(a, b, db=None):
    """Combine two reads. values: agreed numbers; conflicts: {field: [read1, read2]}; once: only one read saw it; warnings: checks that did not add up.
    verified: energy matches the macros. db: Open Food Facts, used to settle a disagreement."""
    ca, cb = pick(a), pick(b)
    if not ca and not cb: raise ScanError(422, "No nutrition table found. Photograph the table straight on, filling the frame.")
    blank = {k: None for k in MACROS + ("kj", "amount")}
    ca, cb = ca or {**blank, "unit": "none"}, cb or {**blank, "unit": "none"}
    out = {"name": None, "basis": None, "unit": None, "values": {}, "conflicts": {}, "missing": [], "once": [], "warnings": [], "verified": False}
    warn = out["warnings"].append
    sizes = {(c["amount"], c["unit"]) for c in (ca, cb) if c["amount"] and c["unit"] != "none"}
    if len(sizes) == 1:
        out["basis"], out["unit"] = sizes.pop()
        if ca["amount"] != cb["amount"]: out["once"].append("basis")
    elif sizes: warn("The amount these values are for is unclear (%s). Enter it from the label." % " or ".join("%g %s" % s for s in sorted(sizes)))
    else: warn("No weight or volume found for these values. Enter it from the label.")
    unread = set(a["unreadable"]) | set(b["unreadable"])
    for k in MACROS:
        x, y = ca[k], cb[k]
        if x != y: out["conflicts"][k] = [x, y]
        elif x is None: out["missing"].append(k)
        else: out["values"][k] = x
        if x is None and y is None and k in unread: out["conflicts"][k] = [None, None]; out["missing"].remove(k)
    v, basis = out["values"], out["basis"]
    seen = {k: sorted({x for x in c if x is not None}) for k, c in out["conflicts"].items()}
    def settle(k, x): v[k] = x; del out["conflicts"][k], seen[k]
    if db and basis and out["unit"] == db["unit"]:
        for k in list(seen):
            hit = [x for x in seen[k] if k in db["values"] and near(x, db["values"][k] * basis / 100, .06 + .01 * x)]
            if len(hit) == 1: settle(k, hit[0])
    # Only one combination gives the printed energy: that settles it.
    split = [k for k in MACROS[:4] if k in seen]
    if split and all(seen[k] for k in split) and not any(k in out["missing"] for k in MACROS[:4]):
        fits = [c for c in itertools.product(*(seen[k] for k in split)) if adds_up({**v, **dict(zip(split, c))})]
        if len(fits) == 1:
            for k, x in zip(split, fits[0]):
                if k != "kcal" and None in out["conflicts"][k] and adds_up({**v, **dict(zip(split, fits[0])), k: 0}): out["once"].append(k)  # too small for the energy to prove
            for k, x in zip(split, fits[0]): settle(k, x)
            if len(seen.get("fiber", [])) == 1: out["once"].append("fiber"); settle("fiber", seen["fiber"][0])
    kj = ca["kj"] if ca["kj"] == cb["kj"] else None
    if kj and "kcal" in seen and len([x for x in seen["kcal"] if near(x * 4.184, kj, .02 * kj + 4)]) == 1: settle("kcal", next(x for x in seen["kcal"] if near(x * 4.184, kj, .02 * kj + 4)))
    if kj and "kcal" in v and not near(v["kcal"] * 4.184, kj, 0.03 * kj + 6):
        warn("The label's kJ (%g) and kcal (%g) do not match. Check the energy value." % (kj, v["kcal"]))
    if kj and "kcal" in out["missing"]:
        out["missing"].remove("kcal"); v["kcal"] = round(kj / 4.184); warn("Only kJ is printed. %g kJ is %g kcal." % (kj, v["kcal"]))
    if all(k in v for k in MACROS[:4]):
        base = 4 * v["protein"] + 9 * v["fat"]; out["verified"] = adds_up(v)
        if not out["verified"]:
            warn("Energy does not add up: the label says %g kcal, the macros give about %d. Normal for sugar-free products; otherwise check each number." % (v["kcal"], round(base + 4 * v["carbs"])))
        if basis and out["unit"] == "g" and v["protein"] + v["carbs"] + v["fat"] > basis * 1.03 + 1:
            warn("Protein, carbs and fat weigh more than the %g g they are for. Check them." % basis)
    if basis:  # a second column (per serving) must be the same food at another size
        for c in a["columns"]:
            if c["unit"] != out["unit"] or not c["amount"] or c["amount"] == basis or c not in b["columns"]: continue
            f = c["amount"] / basis
            off = [k for k in v if c[k] is not None and not near(v[k] * f, c[k], (6 if k == "kcal" else 0.6) * max(1, f) + 0.03 * c[k])]
            if off: warn("Does not match the label's %g %s column: %s. Check these." % (c["amount"], c["unit"], ", ".join(off)))
    less = [k for k in MACROS if k in v and k in set(a["less_than"]) | set(b["less_than"])]
    if less: warn("Printed as \"less than\": %s. The upper limit is used." % ", ".join(less))
    return out


def scan(images):
    if not (isinstance(images, list) and 1 <= len(images) <= MAX_PHOTOS): raise ScanError(400, "Send 1 to %d photos." % MAX_PHOTOS)
    for i in images:
        try: ok = base64.b64decode(i, validate=True)[:3] == b"\xff\xd8\xff"
        except Exception: ok = False
        if not ok: raise ScanError(400, "Photos must be JPEG.")
    found = ocr(images); code = found["barcode"]
    db = lookup(code) if code else None
    reads = []
    for photos in found["reads"]:
        t = [label.table(p) for p in photos]
        reads.append({"columns": [c for x in t for c in x["columns"]], **{f: sorted({k for x in t for k in x[f]}) for f in ("less_than", "unreadable")}})
    try: out = {**merge(*reads, db), "source": "label"}
    except ScanError:
        if not db or len(db["values"]) < 3:
            if db and db["name"]: raise ScanError(422, "Found %s by its barcode, but not its nutrition. Now photograph the nutrition table." % db["name"])
            if code: raise ScanError(422, "This barcode is not in the free database. Photograph the nutrition table instead.")
            raise
        out = {"basis": 100, "unit": db["unit"], "values": db["values"], "conflicts": {}, "missing": [k for k in MACROS if k not in db["values"]],
               "once": [], "warnings": [], "verified": False, "source": "database"}
    return {**out, "name": db and db["name"]}
