#!/usr/bin/env python3
"""Little by Little sync API. Stdlib only. Binds to loopback; nginx terminates TLS and serves the static site."""
import hashlib, hmac, json, os, sqlite3, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import scan

DATA = os.environ.get("LBL_DATA", "/var/lib/littlebylittle")
PORT = int(os.environ.get("LBL_PORT", "8787"))
MAX_BODY = 20 * 1024 * 1024
KEEP_HISTORY = 50
FAIL_LIMIT, FAIL_WINDOW = 10, 300  # failed auths per client per 5 min

_fails, _lock = {}, threading.Lock()


def connect():
    c = sqlite3.connect(os.path.join(DATA, "notebook.db"), timeout=10, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
      CREATE TABLE IF NOT EXISTS notebook(id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, updated_at TEXT NOT NULL, db TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS history(version INTEGER PRIMARY KEY, updated_at TEXT NOT NULL, db TEXT NOT NULL);""")
    return c


def token_hash():
    try:
        with open(os.path.join(DATA, "token.sha256")) as f: return f.read().strip()
    except FileNotFoundError:
        return None


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class H(BaseHTTPRequestHandler):
    server_version = "lbl"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):  # never log headers/bodies, so the token cannot leak
        sys.stderr.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    def send(self, code, obj):
        body = json.dumps(obj, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def client(self):
        return self.headers.get("X-Real-IP") or self.client_address[0]

    def authed(self):
        ip, t = self.client(), time.time()
        with _lock:
            recent = [x for x in _fails.get(ip, []) if t - x < FAIL_WINDOW]
            _fails[ip] = recent
            if len(recent) >= FAIL_LIMIT:
                self.send(429, {"error": "too many failed attempts"})
                return False
        h, stored = self.headers.get("Authorization", ""), token_hash()
        tok = h[7:].strip() if h.startswith("Bearer ") else ""
        if stored and tok and hmac.compare_digest(hashlib.sha256(tok.encode()).hexdigest(), stored):
            return True
        with _lock:
            _fails[ip].append(t)
        self.send(401, {"error": "unauthorized"})
        return False

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/health":
            return self.send(200, {"ok": True})
        if p == "/api/notebook":
            if not self.authed():
                return
            c = connect()
            try: state = self.read_state(c)
            finally: c.close()
            return self.send(200, state)
        self.send(404, {"error": "not found"})

    def read_state(self, c=None):
        r = c.execute("SELECT version, updated_at, db FROM notebook WHERE id=1").fetchone()
        return {"db": None, "version": 0, "updatedAt": None} if not r else {"db": json.loads(r[2]), "version": r[0], "updatedAt": r[1]}

    def do_POST(self):
        if self.path.split("?")[0] != "/api/scan-label":
            return self.send(404, {"error": "not found"})
        if not self.authed():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send(413 if n else 400, {"error": "bad body size"})
        try: images = json.loads(self.rfile.read(n))["images"]
        except Exception: return self.send(400, {"error": "expected {images:[base64 jpeg]}"})
        try: return self.send(200, scan.scan(images))
        except scan.ScanError as e: return self.send(e.code, {"error": str(e)})

    def do_PUT(self):
        if self.path.split("?")[0] != "/api/notebook":
            return self.send(404, {"error": "not found"})
        if not self.authed():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send(413 if n else 400, {"error": "bad body size"})
        try:
            body = json.loads(self.rfile.read(n))
            db, base = body["db"], body["baseVersion"]
            ok = (isinstance(db, dict) and db.get("schema") == 1 and isinstance(db.get("recipes"), list)
                  and isinstance(db.get("products"), list) and isinstance(base, int) and not isinstance(base, bool) and base >= 0)
        except Exception:
            ok = False
        if not ok:
            return self.send(400, {"error": "expected {db:{schema:1,recipes,products}, baseVersion:int}"})
        c = connect()
        c.execute("BEGIN IMMEDIATE")  # serialises concurrent writers
        try:
            cur = self.read_state(c)
            if base > cur["version"]:
                c.execute("ROLLBACK")
                return self.send(400, {"error": "baseVersion is ahead of server"})
            if base < cur["version"]:
                c.execute("ROLLBACK")
                return self.send(409, cur)
            v, ts, js = cur["version"] + 1, now(), json.dumps(db, separators=(",", ":"))
            c.execute("INSERT OR REPLACE INTO notebook(id,version,updated_at,db) VALUES(1,?,?,?)", (v, ts, js))
            c.execute("INSERT INTO history(version,updated_at,db) VALUES(?,?,?)", (v, ts, js))
            c.execute("DELETE FROM history WHERE version<=?", (v - KEEP_HISTORY,))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK") if c.in_transaction else None
            raise
        finally:
            c.close()
        self.send(200, {"version": v, "updatedAt": ts})


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    connect().close()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
