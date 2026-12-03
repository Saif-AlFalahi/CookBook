"""Two isolated browser contexts (= two devices) against a throwaway local server + the repo's index.html.
Run: pip install playwright && python server/tests/e2e.py     (uses a temp DB, never touches real data)"""
import hashlib, os, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
D = tempfile.mkdtemp(); os.environ["LBL_DATA"] = D
sys.path.insert(0, os.path.join(ROOT, "server"))
import app
TOK = "e2e-token"
open(os.path.join(D, "token.sha256"), "w").write(hashlib.sha256(TOK.encode()).hexdigest())

class Dev(app.H):  # same-origin static + API, like nginx in production
    def do_GET(self):
        if self.path.startswith("/api/"): return super().do_GET()
        f = os.path.join(ROOT, "index.html" if self.path in ("/", "") else self.path.lstrip("/").split("?")[0])
        if not os.path.isfile(f): return self.send(404, {})
        b = open(f, "rb").read(); self.send_response(200); self.send_header("Content-Type", "text/html" if f.endswith("html") else "application/javascript")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
srv = ThreadingHTTPServer(("127.0.0.1", 0), Dev); BASE = "http://127.0.0.1:%d/" % srv.server_port
threading.Thread(target=srv.serve_forever, daemon=True).start()

from playwright.sync_api import sync_playwright
ok = lambda c, m: (print(("PASS " if c else "FAIL ") + m), c or sys.exit(1))
def cyc(p): p.wait_for_function("!syncBusy", timeout=60000); p.evaluate("syncCycle()")
titles = lambda p: p.evaluate("db.recipes.map(r=>r.title)")
def edit(p, i, title): p.evaluate("([i,t])=>{db.recipes[i].title=t;persist();}", [i, title])
def connect(p):
    p.goto(BASE); p.wait_for_selector("#settingsBtn"); p.click("#settingsBtn")
    p.fill("#lblToken", TOK); p.click("#lblNow"); p.wait_for_function("syncState.kind==='ok'", timeout=15000); p.keyboard.press("Escape")

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get("CHROME"))  # CHROME=path to chrome if playwright's own browser is not installed
    mk = lambda: b.new_context(viewport={"width": 390, "height": 844}, service_workers="block")
    ca, cb = mk(), mk(); A, B = ca.new_page(), cb.new_page()
    A.on("pageerror", lambda e: ok(False, "page error A: %s" % e)); B.on("pageerror", lambda e: ok(False, "page error B: %s" % e))

    connect(A); n = A.evaluate("db.recipes.length")
    ok(app.connect().execute("select version from notebook").fetchone()[0] == 1, "A first run uploaded local data to the empty server")
    connect(B); ok(B.evaluate("db.recipes.length") == n, "B (fresh, empty local) downloaded the server data")
    ok(TOK in B.evaluate("localStorage.getItem(KEY+':sync')") and TOK not in A.content(), "token is stored in localStorage and not rendered into the page")

    edit(A, 0, "Edited in A"); A.wait_for_function("syncState.kind==='ok'&&!syncBusy", timeout=15000); time.sleep(3.5)
    t0 = time.time(); B.wait_for_function("db.recipes[0].title==='Edited in A'", timeout=90000, polling=1000)
    ok(True, "edit in A reached B on its own in %.0fs (no manual sync)" % (time.time() - t0))

    ca.set_offline(True); cb.set_offline(True)
    edit(A, 1, "Offline edit A"); edit(B, 2, "Offline edit B"); time.sleep(3); cyc(A); cyc(B)
    ok(A.evaluate("syncState.text") == "Offline, will sync", "offline shows 'Offline, will sync'")
    ca.set_offline(False); cb.set_offline(False)
    t1 = time.time(); [p.wait_for_function('!syncBusy', timeout=60000) for p in (A, B)]; print('busy cleared after %.1fs' % (time.time() - t1))
    for p in (A, B, A, B): cyc(p)
    if os.environ.get("DBG"): print([ (x[:20]) for x in titles(A)[:5]], [(x[:20]) for x in titles(B)[:5]], A.evaluate("[syncState,syncBusy,syncAgain,sync.linked,sync.version,JSON.stringify(sync.dirty)]"), B.evaluate("[syncState,syncBusy,sync.version]"))
    for p in (A, B): ok({"Offline edit A", "Offline edit B"} <= set(titles(p)), "both offline edits survive on " + ("A" if p is A else "B"))

    ca.set_offline(True); cb.set_offline(True)
    edit(A, 3, "Clash A"); time.sleep(0.05); edit(B, 3, "Clash B")
    ca.set_offline(False); cb.set_offline(False)
    for p in (B, A, B, A): p.wait_for_function('!syncBusy', timeout=60000); cyc(p)
    for p in (A, B): p.wait_for_function('!syncBusy', timeout=60000)
    for p in (B, A, B): cyc(p)
    for p in (A, B):
        t = titles(p); ok("Clash B" in t and any(x.startswith("Clash A (conflict copy") for x in t), "same-recipe clash keeps newest + a copy of the other on " + ("A" if p is A else "B"))

    rid = A.evaluate("db.recipes.find(r=>!db.cooking.some(c=>c.recipeId===r.id)&&r.title==='Offline edit A').id")
    A.evaluate("id=>{db.recipes=db.recipes.filter(r=>r.id!==id);persist();}", rid)
    for p in (A, B, A, B, A): cyc(p)
    if os.environ.get("DBG"): print([p.evaluate("[id=>db.recipes.some(r=>r.id===id),Object.keys(db.tombstones||{}),syncState,sync.version]".replace("id=>db.recipes.some(r=>r.id===id)","1"))  for p in (A,B)], rid, [p.evaluate("id=>[db.recipes.some(r=>r.id===id), db.recipes.filter(r=>r.id===id).map(r=>r.updatedAt), db.tombstones['recipes:'+id]]", rid) for p in (A,B)])
    ok(not B.evaluate("id=>db.recipes.some(r=>r.id===id)", rid) and not A.evaluate("id=>db.recipes.some(r=>r.id===id)", rid), "delete in A stays deleted on B (no resurrection)")
    B.reload(); B.wait_for_selector("#settingsBtn"); cyc(B)
    ok(not B.evaluate("id=>db.recipes.some(r=>r.id===id)", rid), "still deleted after B reload")
    ok(B.evaluate("validDB(db)&&validCooking(db)"), "merged data passes the app's own validation")

    C = mk().new_page(); C.goto(BASE); C.click("#settingsBtn"); C.fill("#lblToken", "wrong"); C.click("#lblNow")
    C.wait_for_function("syncState.kind==='err'"); ok(C.evaluate("syncState.text") == "Error: wrong token", "wrong token rejected in the UI")
    for p in (A,):  # 16px inputs / 44px targets in the new section
        p.click("#settingsBtn"); fs = p.evaluate("['#lblUrl','#lblToken'].map(s=>parseFloat(getComputedStyle(document.querySelector(s)).fontSize))")
        h = p.evaluate("['#lblNow','#lblRestore'].map(s=>document.querySelector(s).getBoundingClientRect().height)")
        ok(min(fs) >= 16 and min(h) >= 44, "Sync inputs >=16px (%s) and buttons >=44px (%s)" % (fs, [round(x) for x in h]))
    D2 = mk().new_page(); D2.goto(BASE); D2.wait_for_selector("#settingsBtn"); edit(D2, 0, "Local only edit")
    D2.click("#settingsBtn"); D2.fill("#lblToken", TOK); D2.click("#lblNow"); D2.wait_for_selector("#syncDialog[open]", timeout=15000)
    ok(D2.evaluate("!!localStorage.getItem(KEY+':before-sync')") is False, "choice shown before anything is replaced")
    D2.click("#chMerge"); D2.wait_for_function("syncState.kind==='ok'", timeout=15000)
    ok(D2.evaluate("!!localStorage.getItem(KEY+':before-sync')") and D2.evaluate("validDB(db)&&validCooking(db)") and "Local only edit" in titles(D2), "choice dialog: merge keeps the local edit, backs up local first, data valid")
    b.close()
print("ALL E2E CHECKS PASSED")
