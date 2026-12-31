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
        import scan; from unittest import mock
        jpg = __import__("base64").b64encode(b"\xff\xd8\xff\xe0fake").decode()
        col = lambda amount=100, unit="g", prepared=False, kj=1590, **k: {"heading": "", "amount": amount, "unit": unit, "prepared": prepared, "kj": kj,
                                                                       "kcal": 380, "protein": 12, "carbs": 65, "fat": 8, "fiber": None, **k}
        read = lambda *c, **k: {"name": None, "columns": list(c), "less_than": [], "unreadable": [], **k}
        post = lambda images=[jpg], tok=TOK: call("POST", "/api/scan-label", {"images": images}, tok)
        self.assertEqual(post(tok=None)[0], 401)
        self.assertEqual((post(["bm90IGpwZWc="])[0], post([])[0], post([jpg] * 4)[0]), (400, 400, 400))
        self.assertEqual(post()[0], 503)  # no key yet
        # Real HTTP to a fake Claude: request shape, one retry on overload, a clear error for a bad key.
        from http.server import BaseHTTPRequestHandler
        seen, replies = [], []
        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                seen.append((self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                code, obj = replies.pop(0) if replies else (200, {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": json.dumps(read(col()))}]})
                b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=fake.serve_forever, daemon=True).start()
        with open(os.path.join(D, "anthropic.key"), "w") as f: f.write("sk-ant-test\n")
        with mock.patch.object(scan, "API", "http://127.0.0.1:%d" % fake.server_port), mock.patch.object(scan.time, "sleep"):
            s, r = post(); self.assertEqual((s, r["basis"], r["unit"], r["values"], r["missing"], r["conflicts"], r["warnings"]),
                                            (200, 100, "g", {"kcal": 380, "protein": 12, "carbs": 65, "fat": 8}, ["fiber"], {}, []))
            self.assertEqual((len(seen), seen[0][0]["x-api-key"], seen[0][1]["messages"][0]["content"][0]["source"]["data"]), (2, "sk-ant-test", jpg))
            replies[:] = [(529, {})]; self.assertEqual(post()[0], 200)
            replies[:] = [(401, {}), (401, {})]; s, r = post(); self.assertEqual(s, 503); self.assertNotIn("sk-ant", json.dumps(r))
            replies[:] = [(200, {"stop_reason": "refusal", "content": []})] * 4; self.assertEqual(post()[0], 502)
        # Comparing the two reads.
        m = scan.merge(read(col(fat=8)), read(col(fat=3)))
        self.assertEqual((m["conflicts"], "fat" in m["values"]), ({"fat": [8, 3]}, False))
        m = scan.merge(read(col(33, kcal=120, kj=None, protein=24, carbs=2, fat=2), col(kcal=364, kj=None, protein=73, carbs=6, fat=6)), read(col(kcal=364, kj=None, protein=73, carbs=6, fat=6)))
        self.assertEqual((m["basis"], m["values"]["protein"]), (100, 73))  # per 100 g wins over the scoop
        def warns(*c, **k): r = read(*c, **k); return " ".join(scan.merge(r, r)["warnings"])
        self.assertIn("does not add up", warns(col(fat=18))); self.assertIn("kJ", warns(col(kj=900)))
        self.assertIn("30 g column: protein", warns(col(), col(30, kcal=114, kj=477, protein=8, carbs=19.5, fat=2.4)))
        self.assertEqual(warns(col(), col(30, kcal=114, kj=477, protein=3.6, carbs=19.5, fat=2.4)), "")
        self.assertIn("less than", warns(col(fiber=0.5), less_than=["fiber"]))
        self.assertIn("no weight", warns(col(None, "none")))
        r = read(col(protein=None), unreadable=["protein"]); self.assertEqual(scan.merge(r, r)["conflicts"], {"protein": [None, None]})
        r = read(col(kcal=None)); self.assertEqual(scan.merge(r, r)["values"]["kcal"], 380)
        for bad in ((read(), read()), (read(col(30)), read(col(80)))):
            with self.assertRaises(scan.ScanError): scan.merge(*bad)

    def test_4_rate_limit_last(self):
        codes = [call("GET", "/api/notebook", tok="x")[0] for _ in range(12)]
        self.assertEqual(codes[-1], 429); self.assertEqual(call("GET", "/api/notebook")[0], 429)


if __name__ == "__main__": unittest.main(verbosity=2)
