#!/usr/bin/env python3
"""Edit the live notebook from anywhere (e.g. a Claude cloud session) over the API. Stdlib only.
  LBL_URL=https://HOST LBL_TOKEN=... python server/remote.py get  > nb.json     # {db, version, updatedAt}
  (edit nb.json: change db.recipes / db.products / db.cooking)
  LBL_URL=https://HOST LBL_TOKEN=... python server/remote.py put nb.json
`put` stamps changed records, tombstones removed ones, and sends baseVersion from the file, so it fails
with 409 (nothing overwritten) if the notebook changed since `get`. Never print or commit the token."""
import json, os, sys, time, urllib.error, urllib.request

COLLS = ("recipes", "products", "cooking")
key = lambda c, r: c + ":" + (r["recipeId"] if c == "cooking" else r["id"])
body = lambda r: json.dumps({k: v for k, v in r.items() if k != "updatedAt"}, sort_keys=True)


def call(method, data=None):
    req = urllib.request.Request(os.environ["LBL_URL"].rstrip("/") + "/api/notebook", method=method,
                                 data=json.dumps(data).encode() if data else None,
                                 headers={"Authorization": "Bearer " + os.environ["LBL_TOKEN"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
    except urllib.error.HTTPError as e: sys.exit("HTTP %s: %s" % (e.code, e.read()[:300].decode()))


def put(path):
    mine = json.load(open(path, encoding="utf-8")); live = call("GET")
    if live["version"] != mine["version"]: sys.exit("server is at version %s, file is from %s: run get again" % (live["version"], mine["version"]))
    old = {key(c, r): body(r) for c in COLLS for r in live["db"].get(c, [])}
    db, now, seen = mine["db"], time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), set()
    t = db.setdefault("tombstones", {})
    for c in COLLS:
        for r in db.get(c, []):
            k = key(c, r); seen.add(k)
            if old.get(k) != body(r): r["updatedAt"] = now; t.pop(k, None)
    for k in old.keys() - seen: t[k] = now
    res = call("PUT", {"db": db, "baseVersion": mine["version"]})
    print("saved as version", res["version"], "| changed:", sum(1 for k in seen if old.get(k) != body_of(db, k)), "removed:", len(old.keys() - seen))


def body_of(db, k):
    c, _, i = k.partition(":")
    return next(body(r) for r in db[c] if key(c, r) == k)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["get"]: sys.stdout.write(json.dumps(call("GET")))  # ASCII-escaped: safe on any console encoding
    elif a[:1] == ["put"] and len(a) == 2: put(a[1])
    else: sys.exit(__doc__)
