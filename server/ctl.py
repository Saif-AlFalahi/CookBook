#!/usr/bin/env python3
"""Admin tool: token | backup | restore [file|latest] | history | rollback N | import FILE.json"""
import hashlib, json, os, re, secrets, shutil, sqlite3, subprocess, sys, time

DATA = os.environ.get("LBL_DATA", "/var/lib/littlebylittle")
BACK = os.path.join(DATA, "backups")
DB = os.path.join(DATA, "notebook.db")
KEEP = 14
ROOT = hasattr(os, "geteuid") and os.geteuid() == 0 and not os.environ.get("LBL_NO_SERVICE")


def backup():
    os.makedirs(BACK, exist_ok=True)
    dst = os.path.join(BACK, time.strftime("notebook-%Y%m%d-%H%M%S.db"))
    src, out = sqlite3.connect(DB), sqlite3.connect(dst)
    src.backup(out)  # consistent even while the server is writing
    out.close(); src.close()
    for old in sorted(f for f in os.listdir(BACK) if f.startswith("notebook-"))[:-KEEP]:
        os.remove(os.path.join(BACK, old))
    print(dst)


def restore(arg):
    files = sorted(f for f in os.listdir(BACK) if f.startswith("notebook-"))
    pick = files[-1] if arg in (None, "latest") else os.path.basename(arg)
    src = os.path.join(BACK, pick)
    assert os.path.exists(src), "no such backup: " + src
    chk = sqlite3.connect(src); chk.execute("SELECT count(*) FROM notebook").fetchone(); chk.close()  # sanity: readable sqlite
    if ROOT: subprocess.run(["systemctl", "stop", "littlebylittle"])
    if os.path.exists(DB):
        shutil.copy(DB, DB + ".before-restore")
    for ext in ("-wal", "-shm"):
        if os.path.exists(DB + ext): os.remove(DB + ext)
    shutil.copy(src, DB)
    if ROOT:
        subprocess.run(["chown", "lbl:lbl", DB]); subprocess.run(["systemctl", "start", "littlebylittle"])
    print("restored", pick)


def history():
    for v, ts, n in sqlite3.connect(DB).execute("SELECT version, updated_at, length(db) FROM history ORDER BY version DESC"):
        print(v, ts, n, "bytes")


def rollback(n):
    c = sqlite3.connect(DB, isolation_level=None); c.execute("BEGIN IMMEDIATE")
    r = c.execute("SELECT db FROM history WHERE version=?", (n,)).fetchone()
    assert r, "version %s not in history (see: ctl.py history)" % n
    v = c.execute("SELECT version FROM notebook").fetchone()[0] + 1
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    c.execute("UPDATE notebook SET version=?, updated_at=?, db=? WHERE id=1", (v, ts, r[0]))
    c.execute("INSERT INTO history VALUES(?,?,?)", (v, ts, r[0])); c.execute("COMMIT")
    print("version %s content is now live as version %s. On each device: Settings > Sync > Restore from server." % (n, v))


def prepare(d):
    """App export -> sync format: stamp records lacking an ISO updatedAt with the export time."""
    ts = d.pop("exportedAt", None) or time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    for c in ("recipes", "products", "cooking"):
        for r in d.get(c, []):
            if not re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z", str(r.get("updatedAt") or "")): r["updatedAt"] = ts
    d.setdefault("cooking", []); d.setdefault("completedBatches", []); d.setdefault("tombstones", {})
    assert d.get("schema") == 1 and d["recipes"] and d["products"], "not a notebook export"
    return d


def import_(path):
    d = prepare(json.load(open(path, encoding="utf-8")))
    c = sqlite3.connect(DB, isolation_level=None); c.execute("BEGIN IMMEDIATE")
    r = c.execute("SELECT version FROM notebook WHERE id=1").fetchone()
    v, ts, js = (r[0] if r else 0) + 1, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), json.dumps(d, separators=(",", ":"))
    c.execute("INSERT OR REPLACE INTO notebook(id,version,updated_at,db) VALUES(1,?,?,?)", (v, ts, js))
    c.execute("INSERT INTO history VALUES(?,?,?)", (v, ts, js)); c.execute("COMMIT")
    print("imported as version", v, "(previous version stays in history; ctl.py rollback N undoes it)")


def token():
    t = secrets.token_urlsafe(32)
    os.makedirs(DATA, exist_ok=True)
    p = os.path.join(DATA, "token.sha256")
    open(p, "w").write(hashlib.sha256(t.encode()).hexdigest() + "\n"); os.chmod(p, 0o640)
    if ROOT: shutil.chown(p, "lbl", "lbl")
    print(t)  # shown once; only the hash is stored


def scan_key():
    """Store the Claude API key for label scanning. Typed hidden, so it stays out of shell history."""
    import getpass
    k = getpass.getpass("Paste the Claude API key (hidden), then Enter: ").strip()
    assert k.startswith("sk-ant-") and k.isascii() and not any(c.isspace() for c in k), "that does not look like a Claude API key; nothing saved"
    p = os.path.join(DATA, "anthropic.key")
    with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: f.write(k + "\n")
    os.chmod(p, 0o600)
    if ROOT: shutil.chown(p, "lbl", "lbl")
    print("Saved. Label scanning is on.")


if __name__ == "__main__":
    cmd, arg = (sys.argv + [None, None])[1:3]
    {"token": token, "backup": backup, "restore": lambda: restore(arg), "history": history, "rollback": lambda: rollback(int(arg)), "scan-key": scan_key, "import": lambda: import_(arg)}[cmd]()
