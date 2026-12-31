import hashlib, json, os, subprocess, sys, tempfile, threading, time, unittest, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
D = tempfile.mkdtemp(); os.environ["LBL_DATA"] = D; os.environ["LBL_NO_SERVICE"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import app, ctl
TOK = "test-token-123"
open(os.path.join(D, "token.sha256"), "w").write(hashlib.sha256(TOK.encode()).hexdigest())
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.H); URL = "http://127.0.0.1:%d" % srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()
DB = lambda n=0: {"schema": 1, "recipes": [{"id": "r", "n": n}], "products": []}


def call(method, path, body=None, tok=TOK):
    req = urllib.request.Request(URL + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + tok} if tok else {})
    try:
        with urllib.request.urlopen(req) as r: return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, json.load(e)


class T(unittest.TestCase):
    def test_1_auth(self):
        self.assertEqual(call("GET", "/api/health", tok=None)[0], 200)
        self.assertEqual(call("GET", "/api/notebook", tok=None)[0], 401)
        self.assertEqual(call("GET", "/api/notebook", tok="wrong")[0], 401)
        self.assertEqual(call("GET", "/api/notebook")[1], {"db": None, "version": 0, "updatedAt": None})

    def test_2_conflict_and_history(self):
        self.assertEqual(call("PUT", "/api/notebook", {"db": {"bad": 1}, "baseVersion": 0})[0], 400)
        for i in range(1, 56):
            s, r = call("PUT", "/api/notebook", {"db": DB(i), "baseVersion": i - 1}); self.assertEqual((s, r["version"]), (200, i))
        s, r = call("PUT", "/api/notebook", {"db": DB(99), "baseVersion": 3})
        self.assertEqual((s, r["version"], r["db"]["recipes"][0]["n"]), (409, 55, 55))
        self.assertEqual(call("PUT", "/api/notebook", {"db": DB(), "baseVersion": 70})[0], 400)
        import sqlite3; c = sqlite3.connect(os.path.join(D, "notebook.db")); vs = [v for (v,) in c.execute("SELECT version FROM history ORDER BY 1")]; c.close()
        self.assertEqual((len(vs), vs[0], vs[-1]), (50, 6, 55))

    def test_3_backup_restore_rollback(self):
        ctl.DATA, ctl.BACK, ctl.DB = D, D + "/backups", D + "/notebook.db"
        run = lambda *a: subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "ctl.py"), *a], check=True, capture_output=True)  # separate process, like real use
        run("backup"); call("PUT", "/api/notebook", {"db": DB(777), "baseVersion": 55})
        run("restore", "latest"); self.assertEqual(call("GET", "/api/notebook")[1]["version"], 55)
        run("rollback", "50"); s = call("GET", "/api/notebook")[1]; self.assertEqual((s["version"], s["db"]["recipes"][0]["n"]), (56, 50))

    def test_35_scan_label(self):
        import scan, label; from unittest import mock
        jpg = __import__("base64").b64encode(b"\xff\xd8\xff\xe0fake").decode()
        post = lambda images=[jpg], tok=TOK: call("POST", "/api/scan-label", {"images": images}, tok)
        self.assertEqual(post(tok=None)[0], 401)
        self.assertEqual((post(["bm90IGpwZWc="])[0], post([])[0], post([jpg] * 4)[0]), (400, 400, 400))
        with mock.patch.object(scan, "PYTHON", "/nope"): self.assertEqual(post()[0], 503)  # reader not installed
        # A two-column table as the text reader returns it: (text, x, y), tilted like a hand-held photo.
        def photo(*words): return [[t, .99, [[x, y + x * .05], [x + 12 * len(t), y + (x + 12 * len(t)) * .05], [x + 12 * len(t), y + 20 + (x + 12 * len(t)) * .05], [x, y + 20 + x * .05]]] for t, x, y in words]
        def rows(fat="8.0 g", **k): return photo(("Serving size: 30 g", 0, 0), ("per serving", 300, 30), ("per 100 g", 520, 30), ("Energy", 0, 60), ("477 kJ/114 kcal", 300, 60), ("1590 kJ/380 kcal", 520, 60),
            ("Fat", 0, 90), ("2.4 g", 300, 90), (fat, 520, 90), ("of which saturates", 0, 120), ("0.4 g", 300, 120), ("1,2 g", 520, 120), ("Carbohydrate", 0, 150), ("19.5 g", 300, 150), ("65 g", 520, 150),
            ("of which sugars", 0, 180), ("1 g", 300, 180), ("3 g", 520, 180), ("Fibre", 0, 210), ("<0.5 g", 300, 210), ("1,5g", 520, 210), ("Protein (N x 6.25)", 0, 240), ("3.6 g", 300, 240), ("12g", 520, 240), ("Salt", 0, 270), ("0.1g", 520, 270))
        found = lambda a, b, code=None: mock.patch.object(scan, "ocr", lambda images: {"barcode": code, "reads": [[a], [b]]})
        full = {"kcal": 380, "protein": 12, "carbs": 65, "fat": 8, "fiber": 1.5}
        with found(rows(), rows()): s, r = post(); self.assertEqual((s, r["basis"], r["unit"], r["values"], r["conflicts"], r["verified"], r["source"]), (200, 100, "g", full, {}, True, "label"))
        with found(rows(), rows(fat="80 g")): r = post()[1]; self.assertEqual((r["values"], r["verified"]), (full, True))  # the energy settles 8 or 80
        with found(rows(), rows(fat="8.5 g")): r = post()[1]; self.assertEqual((r["conflicts"], "fat" in r["values"], r["verified"]), ({"fat": [8, 8.5]}, False, False))  # it cannot settle 8 or 8.5
        with found(rows(), []): r = post()[1]; self.assertEqual((r["basis"], r["values"], "basis" in r["once"]), (100, full, True))
        both80 = rows(fat="80 g")
        with found(both80, both80): r = post()[1]; self.assertFalse(r["verified"]); self.assertIn("does not add up", " ".join(r["warnings"]))
        self.assertIsNone(label.table(photo(("Calories", 0, 0), ("200", 200, 0), ("Fat", 0, 40), ("3.18", 200, 40), ("Carbs", 0, 80), ("5g", 200, 80), ("Protein", 0, 120), ("9g", 200, 120)))["columns"][0]["fat"])  # "3.1g" misread
        # Barcode: a stand-in when there is no table, a tie-breaker when there is one, never an override.
        db = {"name": "Oats", "unit": "g", "values": {**full, "fat": 8.5}}
        with mock.patch.object(scan, "lookup", lambda c: db):
            with found([], [], "123"): r = post()[1]; self.assertEqual((r["source"], r["name"], r["verified"], r["values"]), ("database", "Oats", False, db["values"]))
            with found(rows(), rows(fat="8.5 g"), "123"): self.assertEqual(post()[1]["values"]["fat"], 8.5)
            with found(rows(), rows(), "123"): self.assertEqual(post()[1]["values"]["fat"], 8)
        with mock.patch.object(scan, "lookup", lambda c: None), found([], [], "123"): self.assertIn("not in the free database", post()[1]["error"])
        with found([], []): self.assertEqual(post()[0], 422)
        # Checks on one label.
        col = lambda amount=100, unit="g", kj=1590, **k: {"amount": amount, "unit": unit, "kj": kj, "kcal": 380, "protein": 12, "carbs": 65, "fat": 8, "fiber": None, **k}
        def warns(*c, **k): r = {"columns": list(c), "less_than": [], "unreadable": [], **k}; return " ".join(scan.merge(r, r)["warnings"])
        self.assertIn("kJ", warns(col(kj=900)))
        self.assertIn("30 g column: protein", warns(col(), col(30, kcal=114, kj=477, protein=8, carbs=19.5, fat=2.4)))
        self.assertEqual(warns(col(), col(30, kcal=114, kj=477, protein=3.6, carbs=19.5, fat=2.4)), "")
        self.assertIn("less than", warns(col(fiber=0.5), less_than=["fiber"])); self.assertIn("No weight", warns(col(None, "none")))

    def test_4_rate_limit_last(self):
        codes = [call("GET", "/api/notebook", tok="x")[0] for _ in range(12)]
        self.assertEqual(codes[-1], 429); self.assertEqual(call("GET", "/api/notebook")[0], 429)


if __name__ == "__main__": unittest.main(verbosity=2)
