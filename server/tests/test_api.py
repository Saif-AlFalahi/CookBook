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

    def test_4_rate_limit_last(self):
        codes = [call("GET", "/api/notebook", tok="x")[0] for _ in range(12)]
        self.assertEqual(codes[-1], 429); self.assertEqual(call("GET", "/api/notebook")[0], 429)


if __name__ == "__main__": unittest.main(verbosity=2)
