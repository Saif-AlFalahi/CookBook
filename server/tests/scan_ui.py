"""UI test: ingredients page (not entered, estimates) and label scanning with the server's answer faked. Run: python server/tests/scan_ui.py (CHROME=path optional)"""
import base64, functools, http.server, json, os, sys, tempfile, threading
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()
from playwright.sync_api import sync_playwright
ok = lambda c, m: (print(("PASS " if c else "FAIL ") + m), c or sys.exit(1))
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get("CHROME"))
    p = b.new_context(viewport={"width": 390, "height": 844}, service_workers="block").new_page()
    p.on("pageerror", lambda e: ok(False, "page error %s" % e))
    p.on("dialog", lambda d: ok(False, "native dialog " + d.type))
    p.goto("http://127.0.0.1:%d/index.html" % srv.server_port); p.wait_for_selector("#cards")
    p.evaluate("()=>{db.completedBatches??=[];db.recipes.slice(0,3).forEach((r,i)=>{for(let n=0;n<=i;n++)db.completedBatches.push({...makeCookingBatch(r),id:uuid(),finished:true,finishedAt:new Date().toISOString()})});window.extra=db.products.find(x=>complete(x)&&x.kcal>0);persist()}")
    # Ingredients page: what is not entered, and estimates, most cooked first.
    p.evaluate("()=>{window.gap=db.products.find(x=>complete(x)&&x.name.length<20);gap.fiber=null;extra.status='estimate';productMode=true;render()}")
    p.click("[data-product-filter=missing]")
    ok(p.evaluate("document.querySelectorAll('[data-product]').length===db.products.filter(x=>notEntered(x).length).length && document.querySelector(`[data-product='${gap.id}']`).textContent.includes('Not entered: fiber')"), "Not entered lists every gap and names it")
    p.click("[data-product-filter=estimate]")
    ok(p.evaluate("""()=>{const n=[...document.querySelectorAll('[data-product]')].map(b=>db.completedBatches.filter(c=>c.ingredients.some(i=>i.productId===b.dataset.product)).length);
        return n.length>1 && n.every((x,i)=>!i||n[i-1]>=x)}"""), "estimates are sorted by how often they are cooked")
    if os.environ.get("SHOT"): p.screenshot(path=os.environ["SHOT"] + "-pantry.png")
    ok(p.evaluate("[...document.querySelectorAll('#productList button,#productFilters button,#main .toolbar .btn')].every(b=>b.offsetHeight>=44) && document.documentElement.scrollWidth<=390"), "ingredients page: 44px targets, no sideways scroll")
    # Label scan, with the server's answer faked. The photo goes through the real file picker and resize.
    pic = os.path.join(tempfile.mkdtemp(), "label.png"); q = p.context.new_page(); q.set_viewport_size({"width": 3000, "height": 2000})
    q.set_content("<body style='font:90px Arial;padding:80px;background:#fff'><h3>Nutrition Facts per 100 g</h3><p>Energy 1590 kJ / 380 kcal<p>Fat 8 g<p>Carbohydrate 65 g<p>Protein 12 g<p>Salt 0.1 g"); q.screenshot(path=pic); q.close()
    sent, answer = [], {}
    def scan_api(route):
        sent.append(json.loads(route.request.post_data)["images"]); code, body = answer["r"]
        route.fulfill(status=code, content_type="application/json", body=json.dumps(body))
    p.route("**/api/scan-label", scan_api)
    def shoot(selector):
        with p.expect_file_chooser() as fc: p.click(selector)
        fc.value.set_files(pic)
    good = {"name": "Test Oats", "basis": 100, "unit": "g", "values": {"kcal": 380, "protein": 12, "carbs": 65, "fat": 8}, "conflicts": {}, "missing": ["fiber"], "once": [], "warnings": [], "verified": True, "source": "label"}
    answer["r"] = (200, good); p.evaluate("sync.token=''"); shoot("#scanProduct"); p.wait_for_selector("#scanRetry")
    ok(not sent and "Set up Sync" in p.locator("#scanBox").inner_text(), "without a sync token it explains and sends nothing")
    p.evaluate("sync.token='t'"); p.click("#scanRetry"); p.wait_for_function("document.querySelector('#p_kcal').value==='380'")
    ok(p.evaluate("[pName.value,pBasis.value,pUnit.value,p_protein.value,p_carbs.value,p_fat.value,p_fiber.value,pVerified.checked].join()") == "Test Oats,100,g,12,65,8,,true", "one tap from the ingredients page fills a new product")
    jpg = base64.b64decode(sent[0][0]); size = p.evaluate("async d=>{const i=new Image();i.src='data:image/jpeg;base64,'+d;await i.decode();return [i.naturalWidth,i.naturalHeight]}", sent[0][0])
    ok(jpg[:3] == b"\xff\xd8\xff" and max(size) == 2000 and abs(size[0] / size[1] - 1.5) < .01, "photo is sent as JPEG at the largest useful size, undistorted")
    if os.environ.get("SHOT"): p.wait_for_timeout(300); p.screenshot(path=os.environ["SHOT"] + "-scan.png")
    p.click("#productSave"); ok(p.evaluate("(x=>x.status==='verified'&&x.fiber===null&&x.kcal===380&&x.note.startsWith('Label scanned')&&validDB(db))(db.products.at(-1))"), "saved as label confirmed; unlisted fiber stays empty, not 0")
    # The two reads disagree on fat: left blank, never guessed. Rescan keeps the name, note and earlier fiber.
    answer["r"] = (200, {**good, "basis": 50, "values": {"kcal": 190, "protein": 6, "carbs": 32.5}, "conflicts": {"fat": [8, 3]}, "warnings": ["Check <b>this</b>"], "once": ["carbs"], "verified": False})
    p.evaluate("()=>{gap.fiber=10;gap.basis=100;gap.unit='g';gap.note='mine';productFilter='all';render()}"); shoot("[data-scan-product='%s']" % p.evaluate("gap.id"))
    p.wait_for_function("document.querySelector('#p_kcal').value==='190'")
    ok(p.evaluate("p_fat.value==='' && p_fat.closest('.field').textContent.includes('read as 8 and 3') && p_carbs.closest('.field').textContent.includes('Only one') && p_fiber.value==='5' && pName.value===gap.name && pNote.value.endsWith('Before: mine') && !document.querySelector('#scanBox b')"), "disagreement is left blank and explained; earlier fiber rescaled to the new basis")
    p.locator("#p_fat").evaluate("e=>e.scrollIntoView({block:'center'})")
    ok(p.evaluate("()=>{const i=document.querySelector('.scan-photos img').getBoundingClientRect(),h=document.querySelector('#productDialog .dialog-head').getBoundingClientRect(),f=p_fat.getBoundingClientRect();return i.top>=h.bottom-2 && i.height>100 && i.bottom<=f.top && f.bottom<innerHeight-70}"), "photo stays in view beside the values")
    if os.environ.get("SHOT"): p.locator("#p_fat").scroll_into_view_if_needed(); p.screenshot(path=os.environ["SHOT"] + "-clash.png")
    p.click("#productSave"); ok(p.evaluate("(x=>x.fat===null&&x.status==='missing'&&notEntered(x).join()==='fat')(getProduct(gap.id))"), "saving with a gap marks it as not entered")
    # Barcode only: database values are filled but never marked as label confirmed.
    answer["r"] = (200, {**good, "name": "Bar Code", "source": "database", "verified": False}); shoot("#scanProduct"); p.wait_for_function("document.querySelector('#p_kcal').value==='380'")
    ok("not read from the label" in p.locator("#scanBox").inner_text() and not p.is_checked("#pVerified"), "barcode result says where it came from")
    p.click("#productSave"); ok(p.evaluate("(x=>x.name==='Bar Code'&&x.status==='estimate'&&x.note.startsWith('From Open Food Facts'))(db.products.at(-1))"), "database values are saved as an estimate")
    # Failure keeps the photo and offers a retry; a late answer never lands in another product.
    answer["r"] = (503, {"error": "The label reader is not installed on the server yet."}); shoot("#scanProduct"); p.wait_for_selector("#scanRetry")
    ok("not installed" in p.locator("#scanBox").inner_text() and p.locator(".scan-photos img").count() == 1 and p.locator("#productSave").is_visible(), "server error is shown, photo kept, typing still possible")
    held = []; p.unroute("**/api/scan-label"); p.route("**/api/scan-label", lambda r: held.append(r)); p.click("#scanRetry"); p.wait_for_function("scanState.busy")
    p.fill("#pName", "Early"); p.click("#productSave"); ok(p.locator("#productDialog").is_visible(), "cannot save while the label is being read")
    p.click("#cancelProduct"); p.evaluate("openProduct()"); p.wait_for_timeout(100)
    held[0].fulfill(status=200, content_type="application/json", body=json.dumps(good)); p.wait_for_timeout(300)
    ok(p.evaluate("p_kcal.value==='' && !scanState.busy"), "a late answer is dropped"); p.click("#cancelProduct")
    # From a recipe: scan, save, and it is in the recipe.
    p.unroute("**/api/scan-label"); p.route("**/api/scan-label", scan_api); answer["r"] = (200, {**good, "name": "Scanned Honey"})
    p.evaluate("()=>{productMode=false;render();draft=clone(db.recipes[0]);recipeTab='ingredients';$('#recipeDialog').showModal();renderRecipe();openPicker(-1)}")
    if os.environ.get("SHOT"): p.screenshot(path=os.environ["SHOT"] + "-picker.png")
    shoot("#pickerScan"); p.wait_for_function("document.querySelector('#p_kcal').value==='380'"); p.click("#productSave")
    ok(p.evaluate("!$('#pickerDialog').open && draft.ingredients.some(i=>getProduct(i.productId).name==='Scanned Honey')"), "scan from a recipe adds the ingredient")
    p.evaluate("$('#recipeDialog').close();sync.token='';clearTimeout(syncTimer);extra.status='verified'"); p.unroute("**/api/scan-label")
    b.close()
    print("ALL SCAN UI CHECKS PASSED")
