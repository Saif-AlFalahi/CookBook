"""Turn the words found on a label photo into nutrition columns. Plain rules, stdlib only: a value it is not sure about is left out, never guessed."""
import re, unicodedata

FIELDS = {  # order matters: the first match on a piece of text wins
    "skip": r"(?:satur|trans|mono|poly)\w*(?:\W+fats?\b)?|(?:energy|calories|kcal)?\W*from fat|sugar|sucre|zucker|azucar|cholest|sodium|salt\b|\bsel\b|from fat|vitamin|calcium|omega|starch|reference|daily value|based on|calories a day",
    "fiber": r"fib(?:er|re|ra|e)\b|fibres|di?[el]tary\s*f\w+|ballaststoff", "protein": r"protei?n|eiwei|proteine",
    "carbs": r"car?boh?y?h?[dy]{1,2}r|\bcarbs?\b|glucides|kohlenhyd|hidratos", "fat": r"\bfats?\b|total\s*f[a-z]t\b|matieres grasses|\bfett\b|grasas|grassi",
    "kcal": r"energ|calorie|brennwert"}
LABEL = re.compile("|".join("(?P<%s>%s)" % kv for kv in FIELDS.items()))
VALUE = re.compile(r"(<|less than)?\s*(?<![\d.,])(\d{1,3}(?:[.,]\d{3})(?=\s*k)|\d+(?:[.,]\d+)?)\s*(kcals?|cals?|kj|mg|mcg|ug|µg|iu|i\.u|ml|gm|g|%)?(?![a-z\d])")
SIZE = r"(\d+(?:[.,]\d+)?)\s*(gm|g|ml)\b"


def norm(t):
    t = unicodedata.normalize("NFKD", t.lower()); t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\(?n\s*x\s*\d[.,]\d+\)?", " ", t); t = re.sub(r"(?<=\d)\s*[€£]", "g", t)  # protein (N x 6.25); the Arabic gram sign is read as €
    t = re.sub(r"\((\d+(?:[.,]\d+)?)\)", r" \1 ", t)  # "Energy (1277) kJ"
    return re.sub(r"(?<![a-z])o(?=\s*m?g\b)", "0", re.sub(r"(?<=[\d.,])o(?=[\d.\s]*m?g\b)", "0", t))


def values(t):
    """[(number, unit, less_than)] in reading order, percentages left out."""
    out = []
    for lt, n, u in VALUE.findall(t):
        n = re.sub(r"[.,]", "", n) if re.fullmatch(r"\d{1,3}[.,]\d{3}", n) and u and u[0] == "k" else n.replace(",", ".")
        u = {"gm": "g", "cal": "kcal", "cals": "kcal", "kcals": "kcal"}.get(u, u)
        if u != "%": out.append((float(n), u, bool(lt)))
    return out


class Box:
    def __init__(self, item):
        self.t, p = norm(item[0]), item[2]
        self.l = [(p[0][i] + p[3][i]) / 2 for i in (0, 1)]; self.r = [(p[1][i] + p[2][i]) / 2 for i in (0, 1)]
        self.h = max(1, (abs(p[3][1] - p[0][1]) + abs(p[2][1] - p[1][1])) / 2); self.w = max(1, self.r[0] - self.l[0])
        self.x, self.y, self.slope = (self.l[0] + self.r[0]) / 2, (self.l[1] + self.r[1]) / 2, (self.r[1] - self.l[1]) / self.w


def table(items):
    """{"columns": [...], "less_than": [...], "unreadable": [...]} for one photo."""
    boxes = [Box(i) for i in items]
    wide = sorted(b.slope for b in boxes if b.w > 4 * b.h); tilt = wide[len(wide) // 2] if wide else 0
    empty = {"columns": [], "less_than": [], "unreadable": []}
    rows, less, unread, whole = {}, set(), set(), [b for b in boxes if not LABEL.search(b.t) and not re.search(r"/\s*100|per|100\s*(?:gm?|ml)\b", b.t)]
    lines = [(b, [m.lastgroup for m in LABEL.finditer(b.t)][-1]) for b in boxes if LABEL.search(b.t)]
    for b in boxes:
        marks = [(m.lastgroup, m.start(), m.end()) for m in LABEL.finditer(b.t)]
        for n, (k, _, end) in enumerate(marks):
            if k == "skip": continue
            here = b.t[end:marks[n + 1][1] if n + 1 < len(marks) else None]
            grams_label = bool(re.search(r"\(\s*g\s*\)|\bin g\b", here)); here = re.sub(r"\(\s*(?:g|kcal|kj)\s*\)", "", here)
            got = [(b.r[0] + i, v) for i, v in enumerate(values(here))]
            slope = b.slope if b.w > 5 * b.h else tilt
            def off(v): return abs(v.y - (b.y + slope * (v.x - b.x)))
            near = [v for v in whole if n == len(marks) - 1 and v.l[0] > b.r[0] - b.h and off(v) < (1.3 if k == "kcal" else .7) * (max(b.h, min(v.h, 2 * b.h)) if k == "kcal" else min(b.h, v.h * 1.3))]
            near = [v for v in near if k == "kcal" and any(x[1] for x in values(v.t)) or not any(o is not v and values(o.t) and o.l[0] < v.r[0] and v.l[0] < o.r[0] and off(o) < off(v) for o in near)]
            # Another label's line is closer to the number: it belongs to that one.
            near = [v for v in near if k == "kcal" or not any(o[1] != k and o[0].r[0] < v.l[0] + v.h and abs(v.y - (o[0].y + tilt * (v.x - o[0].x))) < off(v) * .8 for o in lines)]
            if not near and not got and k != "kcal" and n == len(marks) - 1:  # wrapped label: the number is printed beside its last line
                below = lambda v: v.y - (b.y + slope * (v.x - b.x))
                near = [v for v in whole if v.l[0] > b.r[0] - b.h and 0 < below(v) < 2.3 * b.h and values(v.t)
                        and not any(o[0] is not b and o[1] != k and o[0].l[0] < v.l[0] and abs(v.y - (o[0].y + tilt * (v.x - o[0].x))) < below(v) for o in lines)]
                near = [v for v in near if not any(o is not v and o.l[0] < v.r[0] and v.l[0] < o.r[0] and below(o) < below(v) for o in near)]
            for v in near: got += [(v.x + i / 100, x) for i, x in enumerate(values(v.t))]
            if k == "kcal":
                e = {u: sorted((x, v) for x, v in got if v[1] == u) for u in ("kcal", "kj")}
                bare = sorted((x, v) for x, v in got if not v[1])
                if not e["kcal"] and not e["kj"]:  # no units beside the numbers: kJ is 4.184 x kcal
                    pair = [i for i in bare if any(abs(j[1][0] - i[1][0] * 4.184) < .02 * j[1][0] + 3 for j in bare)]
                    e["kcal"] = pair or ([] if "kj" in b.t else bare)
                row = {"kcal": e["kcal"], "kj": e["kj"]}
            else:
                g = sorted((x, v) for x, v in got if v[1] == "g" or not v[1])
                if any(v[1] == "g" for _, v in g) and not grams_label:  # "3.18" next to "14.9g" is probably 3.1g misread
                    if g[0][1][1] != "g": unread.add(k)
                    g = [i for i in g if i[1][1] == "g"]
                row = {k: g if grams_label or all(v[1] == "g" for _, v in g) else [(x, v + ("bare",)) for x, v in g]}
            for f, vs in row.items():
                if vs and len(vs) > len(rows.get(f, [])): rows[f] = vs
    macros = [f for f in ("protein", "carbs", "fat", "fiber") if f in rows]
    bare = [f for f in macros if len(rows[f][0][1]) == 4]
    if len(bare) < len(macros) or len(macros) < 3:  # units are printed on the others, so a number without one was misread
        for f in bare: unread.add(f); del rows[f]
    if len([f for f in rows if f != "kj"]) < 2: return empty
    # Columns: the fullest rows set how many there are and where.
    for f in ("kcal", "kj"):  # bilingual labels print the same energy twice
        vs = rows.get(f, []); rows[f] = [i for n, i in enumerate(vs) if i[1][0] not in [j[1][0] for j in vs[:n]]]
    count = max([len(rows[f]) for f in rows if f in ("protein", "carbs", "fat")] or [len(v) for v in rows.values()])
    rows = {f: vs[:count] if f in ("kcal", "kj") else vs for f, vs in rows.items()}
    full = [v for v in rows.values() if len(v) == count]
    xs = [sorted(v[i][0] for v in full)[len(full) // 2] for i in range(count)]
    cols = [{"amount": None, "unit": "none", "kj": None, "kcal": None, "protein": None, "carbs": None, "fat": None, "fiber": None} for _ in xs]
    for f, vs in rows.items():
        for x, v in vs:
            i = vs.index((x, v)) if len(vs) == count else min(range(count), key=lambda i: abs(xs[i] - x))
            if cols[i][f] is None:
                cols[i][f] = v[0]
                if v[2]: less.add(f)
    top = min((b.y - tilt * b.x for b in boxes if any(m.lastgroup in ("protein", "carbs", "fat") for m in LABEL.finditer(b.t))), default=0)
    size = lambda m: (float(m[0].replace(",", ".")), "g" if m[1][0] == "g" else "ml")
    per100, serving, loose = [], [], []
    for b in boxes:
        beside = " ".join(v.t for v in sorted(boxes, key=lambda v: v.x) if v is not b and v.l[0] > b.x and abs(v.y - (b.y + tilt * (v.x - b.x))) < b.h)
        m = re.search(r"(?<!\d)100\s*(gm|g|ml|l)?(?![a-z\d.])(?!\s*(?:kj|kcal|%|x))", b.t)
        unit = m and (m[1] or next(iter(re.findall(r"^(g|ml)\b", beside)), None))
        if unit and re.search(r"per|pour|pro|por|je|/\s*100", b.t): per100.append((b.x, (100.0, "g" if unit[0] == "g" else "ml")))
        elif unit and b.y - tilt * b.x < top: loose.append((b.x, (100.0, "g" if unit[0] == "g" else "ml")))
        elif re.search(r"serv\w*\.?\s*size|size of serving|portion size", b.t) or (re.search(r"serv|portion|1\s*x", b.t) and b.y - tilt * b.x < top):
            serving += [(b.x, size(x)) for x in (re.findall(SIZE, b.t) or ("size" in b.t and re.findall(SIZE, beside)) or [])[:1]]
        elif b.y - tilt * b.x < top and re.fullmatch(r"(?:per )?\(?\d+(?:[.,]\d+)?\s*(?:g|ml)\)?", b.t): loose.append((b.x, size(re.findall(SIZE, b.t)[0])))
    serving, loose = [i for i in serving if 0 < i[1][0] <= 1000], [i for i in loose if 0 < i[1][0] <= 1000]
    if count == 1:
        pick = per100 or serving or [i for i in loose if i[1][0] == 100]
        # One column found but the label has a separate "per serving" heading: which one it is stays open.
        both = per100 and any(re.search(r"per (?:serv|port)", b.t) and "100" not in b.t and abs(b.x - per100[0][0]) > 2 * b.h and b.x > min(x.x for x in boxes) + 4 * b.h for b in boxes)
        if pick and not both: cols[0]["amount"], cols[0]["unit"] = pick[0][1]
    else:
        for x, s in per100 + [i for i in loose + serving if i[1][0] != 100]:  # headings sit above their column; a serving size may be printed elsewhere
            i = min(range(count), key=lambda j: abs(xs[j] - x))
            if cols[i]["amount"] is None and not any((c["amount"], c["unit"]) == s for c in cols): cols[i]["amount"], cols[i]["unit"] = s
    return {"columns": [c for c in cols if sum(c[f] is not None for f in ("kcal", "protein", "carbs", "fat")) >= 2], "less_than": sorted(less), "unreadable": sorted(unread)}
