"""UI flow test: Save keeps automatic History, Cook -> Done writes a cook log, dish tiles. Run: python server/tests/flow.py (CHROME=path optional)"""
import os, sys, http.server, threading, functools
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT))
threading.Thread(target=srv.serve_forever, daemon=True).start()
from playwright.sync_api import sync_playwright
ok = lambda c, m: (print(("PASS " if c else "FAIL ") + m), c or sys.exit(1))
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.environ.get("CHROME"))
    p = b.new_context(viewport={"width": 390, "height": 844}, service_workers="block").new_page()
    p.on("pageerror", lambda e: ok(False, "page error %s" % e))
    p.on("dialog", lambda d: ok(False, "native dialog " + d.type))
    p.goto("http://127.0.0.1:%d/index.html" % srv.server_port); p.wait_for_selector("#cards")
    ok(p.locator(".dish-tile").count() >= 2, "dish tiles shown")
    p.evaluate("setCategory('sweets')"); p.click("[data-dish=brownies]"); ok(p.locator("#cards article, #cards .card, #cards button").count() > 0, "dish page lists recipes")
    p.click("#dishBack"); ok(p.locator(".dish-tile").count() >= 2, "back to dishes")
    rid = p.evaluate("db.recipes.find(r=>r.title.toLowerCase().includes('brownie')).id")
    p.evaluate("id=>{draft=clone(db.recipes.find(r=>r.id===id));recipeTab='ingredients';$('#recipeDialog').showModal();renderRecipe();}", rid)
    ok(p.locator("#saveVariation").count() == 0 and p.locator("#saveRecipe").inner_text().strip() == "Save", "single Save button")
    p.evaluate("draft.ingredients[0].amount+=5"); p.click("#saveRecipe")
    ok(p.evaluate("db.recipes.find(r=>r.id==='%s').history.length" % rid) == 1, "save kept previous version automatically")
    p.evaluate("id=>{draft=clone(db.recipes.find(r=>r.id===id));recipeTab='ingredients';$('#recipeDialog').open||$('#recipeDialog').showModal();renderRecipe();}", rid); p.click("#startCooking"); p.wait_for_selector("#cookFinish")
    p.click("#cookFinish"); p.wait_for_selector("#doneSave"); p.click("[data-star='4']"); p.click("[data-tex='Too dry']"); p.click("#doneSave")
    ok(p.evaluate("db.completedBatches.some(b=>b.recipeId==='%s'&&b.rating===4&&b.texture[0]==='Too dry')" % rid), "cook log saved with rating + texture")
    ok(p.evaluate("!db.cooking.some(b=>b.recipeId==='%s')" % rid), "cooking batch cleared")
    # Convert a flat draft, retaining whole-batch nutrition and history.
    p.evaluate("draft.ingredients.forEach(i=>i.group='');window.beforeKcal=calc(draft).kcal")
    for name in ("Base", "Top"):
        p.click("#addPart"); p.fill("#askTextInput", name); p.click("#confirmYes")
        p.wait_for_function("draft.components?.some(c=>c.name==='%s')" % name)
    p.click("#recipePane [data-part='0']")
    p.select_option("[data-assign='0']", "1")
    p.click("#recipeDialog [data-tab=method]"); p.fill("#method", "Mix base")
    p.click("#recipePane [data-part='1']"); p.fill("#method", "Spread topping")
    p.click("#renamePart"); p.fill("#askTextInput", "Topping"); p.click("#confirmYes")
    p.wait_for_function("draft.ingredients[0].group==='Topping'")
    ok(p.evaluate("calc(draft).kcal===beforeKcal"), "assignment and rename preserve totals")
    p.click("#saveRecipe")
    p.evaluate("id=>openRecipe(id)", rid)
    p.evaluate("draft.notes+=' Test edit'"); p.click("#saveRecipe")
    p.evaluate("id=>openRecipe(id)", rid)
    ok(p.evaluate("draft.history.at(-1).snapshot.components[1].instructions==='Spread topping' && validDB(db)"), "component snapshot validates")
    p.click("#startCooking")
    p.click("[data-cook-step='0']")
    p.click("#cookDialog [data-part='1']")
    ok(p.locator("[data-cook-swap]").count()==1 and p.locator(".cook-step span").inner_text()=="Spread topping", "Cook shows only topping ingredients and steps")
    p.click("#cookDialog [data-part='0']")
    ok(p.evaluate("document.querySelector('[data-cook-step]').checked"), "step progress survives tab switch")

    p.click("#cookFinish"); p.click("#rateLater")
    p.evaluate("window.older=clone(db);document.querySelector('#recipeDialog').close()")
    p.click("#historyBtn"); p.click("#historyDialog [data-tab=cooked]")
    ok(p.locator("#historyDialog [data-rate] >> nth=0").inner_text()=="Rate", "unrated cook has a Rate action")
    p.locator("#historyDialog [data-rate] >> nth=0").click()
    p.click("[data-star='5']"); p.click("[data-tex='Too dry']"); p.fill("#doneNote","After dinner"); p.click("#doneSave")
    ok(p.evaluate("""()=>{const log=db.completedBatches.at(-1), merged=mergeDB(older,db,{},false);
        return log.updatedAt>older.completedBatches.at(-1).updatedAt && merged.completedBatches.length===older.completedBatches.length
          && merged.completedBatches.some(x=>x.id===log.id&&x.rating===5&&x.texture[0]==='Too dry'&&x.note==='After dinner')}"""), "later feedback merges into the original batch")
    p.evaluate("document.querySelector('#historyDialog').close()")
    p.evaluate("id=>openRecipe(id)", rid); p.click("#openVersions")
    ok(p.locator("#recipePane [data-log-health]").count() > 0, "recipe History tab can log a cook to Health")
    if os.environ.get("SHOT"): p.locator("#recipePane").screenshot(path=os.environ["SHOT"] + "-recipe.png")
    p.locator("#recipePane [data-rate] >> nth=0").click()
    ok(p.evaluate("document.querySelector('#doneNote').value==='After dinner' && document.querySelector('[data-star].on').classList.contains('on')"), "recipe cook log reopens saved feedback")
    p.click("#doneBack")

    # Capture the Shortcut URLs without launching an external app.
    p.evaluate("""()=>{document.querySelector('#recipeDialog').close();
        document.addEventListener('click',e=>{if(e.target.closest('a'))e.preventDefault()},true);
        openHealthLog(db.recipes.find(r=>healthPortion(r,'servings',1))) }""")
    p.fill("#healthAmount","0.5")
    p.evaluate("window.original=document.querySelector('#healthOpen').href")
    p.click("#healthOpen"); p.click("#healthCancel"); p.click("#historyBtn")
    ok(p.evaluate("document.querySelector('[data-repeat]').href.split('date')[0]===original.split('date')[0] && document.querySelector('[data-repeat]').offsetHeight>=44"), "Repeat uses original Shortcut URL and 44px target")
    p.click("[data-repeat='0']")
    p.wait_for_selector("#historyDialog .toast")
    ok(p.evaluate("""()=>{const [{at:a,...first},{at:b,...second}]=db.healthLog.slice(-2);
        return b>a && JSON.stringify(first)===JSON.stringify(second)}"""), "Repeat keeps portion and macros with a new timestamp")
    # Repeating an entry from before fiber existed fills fiber in, in the Shortcut and in the new entry.
    p.evaluate("""()=>{const r=db.recipes.find(r=>healthPortion(r,'servings',1));r.ingredients.forEach(i=>getProduct(i.productId).fiber=4);
        const {fiber,...old}=healthPayload(healthPortion(r,'servings',1));window.wantFiber=fiber;
        db.healthLog.push({at:new Date().toISOString(),recipeId:r.id,...old,how:'servings 1'});showHistory('health')}""")
    p.click("[data-repeat='0']"); p.wait_for_selector("#historyDialog .toast")
    ok(p.evaluate("""()=>{const sent=JSON.parse(new URL(document.querySelector('[data-repeat]').href).searchParams.get('text')).fiber;
        return wantFiber>0 && Math.abs(sent-wantFiber)<=.1 && db.healthLog.at(-1).fiber===sent && !('fiber' in db.healthLog.at(-2))}"""), "Repeat of a pre-fiber entry sends and saves fiber")
    p.evaluate("db.healthLog.splice(-2);showHistory('health')")
    # Remove from Health: cancel does nothing; confirm sends minus values on the meal's date and survives a merge.
    n = p.evaluate("window.beforeUndo=clone(db);db.healthLog.length")
    cards = p.locator("[data-unlog]").count()
    p.click("[data-unlog='0']"); p.click("#confirmNo")
    ok(p.evaluate("db.healthLog.length") == n, "cancel removes nothing")
    p.click("[data-unlog='0']")
    ok(p.locator("#confirmDialog .warning").count() == 0, "no date warning for a meal logged today")
    if os.environ.get("SHOT"): p.screenshot(path=os.environ["SHOT"] + "-undo.png")
    p.evaluate("window.sent=JSON.parse(new URL(document.querySelector('#unlogOpen').href).searchParams.get('text'))")
    p.click("#unlogOpen"); p.wait_for_selector("#historyDialog .toast")
    ok(p.evaluate("""()=>{const u=db.healthLog.at(-1), e=db.healthLog.find(x=>x.at===u.undoes), t=new Date(e.at), z=v=>String(v).padStart(2,'0');
        return e.kcal>0 && [...nutrients,'fiber'].every(k=>sent[k]+(e[k]??0)===0) && sent.date===t.getFullYear()+'-'+z(t.getMonth()+1)+'-'+z(t.getDate())+' '+z(t.getHours())+':'+z(t.getMinutes())}"""), "removal sends exact negatives with the meal's own date")
    ok(p.locator("[data-unlog]").count() == cards and p.locator("[data-unlog='0']").inner_text() == "Send removal again", "meal is marked removed; no extra card")
    ok(p.evaluate("mergeDB(beforeUndo,clone(db),{},false).healthLog.filter(e=>e.undoes).length===1 && checkedNotebook(clone(db)).healthLog.some(e=>e.undoes)"), "removal survives sync and backup")
    if os.environ.get("SHOT"): p.wait_for_selector("#historyDialog .toast", state="detached"); p.screenshot(path=os.environ["SHOT"] + "-removed.png")
    p.click("[data-unlog='0']")
    ok("already sent a removal" in p.locator("#confirmDialog").inner_text(), "second removal is warned about"); p.click("#confirmNo")
    p.evaluate("window.keepPersist=persist;persist=()=>false"); p.click("[data-unlog='1']"); p.click("#unlogOpen")
    ok(p.evaluate("db.healthLog.length") == n + 1 and p.locator("[data-unlog='1']").inner_text() == "Remove from Health", "failed save records nothing"); p.evaluate("persist=keepPersist")
    p.evaluate("db.healthLog.push({at:'2026-01-05T10:00:00.000Z',recipeId:'',name:'Old meal',kcal:100,protein:1,carbs:1,fat:1,how:'servings 1'});showHistory('health')")
    p.locator("[data-unlog]").last.click()
    ok("today's total drops" in p.locator("#confirmDialog").inner_text(), "older meal explains the date step"); p.click("#confirmNo")
    # Log a cooked batch straight from History, with servings eaten and an extra ingredient.
    p.evaluate("""()=>{const r=db.recipes.find(r=>healthPortion(r,'servings',1)), b=makeCookingBatch(r);
        b.id=uuid();b.finished=true;b.finishedAt='2099-01-01T00:00:00.000Z';db.completedBatches.push(b);window.cookedBatch=b;
        window.extra=db.products.find(p=>complete(p)&&p.kcal>0);b.ingredients.forEach(i=>getProduct(i.productId).fiber=4);extra.fiber=10;showHistory('cooked')}""")
    logged = p.evaluate("db.healthLog.length")
    p.locator("#historyDialog [data-log-health]").first.click(); p.fill("#healthAmount", "2")
    p.click("#healthAddExtra")
    ok(p.locator("#ingredientPlacement").count() == 0, "extra picker has no recipe placement")
    p.fill("#pickerSearch", p.evaluate("extra.name")); p.click("[data-select='%s']" % p.evaluate("extra.id"))
    ok(p.locator("#healthOpen").is_hidden(), "cannot log until the extra has an amount")
    p.fill("#healthExtra0", "20")
    ok(p.evaluate("""()=>{const got=JSON.parse(new URL(document.querySelector('#healthOpen').href).searchParams.get('text'));
        return got.fiber>=2 && !('fiberMissing' in got) && [...nutrients,'fiber'].every(n=>Math.abs(got[n]-(calc(cookedBatch)[n]*2/cookedBatch.servings+extra[n]*20/extra.basis))<=(n==='kcal'?.5:.05)+1e-9)}"""), "macros = servings eaten + whole extra")
    if os.environ.get("SHOT"): p.screenshot(path=os.environ["SHOT"] + "-log.png")
    p.click("#healthOpen"); p.click("#healthCancel")
    ok(p.evaluate("n=>db.healthLog.length===n+1 && db.healthLog.at(-1).how.includes(extra.name) && !cookedBatch.ingredients.some(i=>i.amount===20&&i.productId===extra.id&&!i.plannedAmount)", logged), "entry saved with extra; cooked batch unchanged")
    p.wait_for_function("n=>document.querySelector('#historyDialog [data-tab=health]').textContent.includes('('+n+')')", arg=p.evaluate("db.healthLog.filter(e=>!e.undoes).length"))
    ok(p.evaluate("[...document.querySelectorAll('#historyDialog .log-card button')].every(b=>b.offsetHeight>=44) && document.querySelector('#historyDialog').scrollWidth<=390"), "History count refreshes; 44px targets, no sideways scroll")
    if os.environ.get("SHOT"): p.screenshot(path=os.environ["SHOT"] + "-history.png")
    p.locator("#historyDialog [data-log-health]").first.click(); p.click("#healthAddExtra"); p.locator("[data-select]").first.click(); p.click("[data-remove-extra='0']")
    ok(p.locator("[data-extra]").count() == 0 and p.locator("#healthOpen").is_visible(), "extra can be removed")
    p.click("#healthCancel")
    p.evaluate("document.querySelector('#historyDialog').close()")
    # Fiber is optional: a label without it still logs, and the gap is named.
    ok(p.evaluate("""()=>{delete extra.fiber;const x=healthPortion(cookedBatch,'servings',1,0,'',[{productId:extra.id,amount:20}]);
        return x.fiberMissing.includes(extra.name) && macroHTML(x).includes('Fiber not counted for') && complete(extra)
          && JSON.parse(new URL(healthShortcutURL({name:'old',kcal:1,protein:0,carbs:0,fat:0})).searchParams.get('text')).fiber===0}"""), "missing fiber is named, old entries send 0")
    p.evaluate("productMode=false;openProduct(extra.id)"); p.fill("#p_fiber", "7.5"); p.click("#productForm [type=submit]")
    ok(p.evaluate("getProduct(extra.id).fiber===7.5 && validDB(db)"), "product label saves fiber")
    # Container weight: optional, first in the ingredient list, kept in the cook log.
    p.evaluate("()=>{db.cooking=[];persist();openCooking(db.recipes[0])}")
    ok(p.evaluate("!!(document.querySelector('#cookContainer').compareDocumentPosition(document.querySelector('[data-cook-amount]'))&4) && !('containerWeight' in cookingBatch)"), "container field comes before the first ingredient and starts empty")
    p.fill("#cookContainer", "412.5"); ok(p.evaluate("db.cooking[0].containerWeight===412.5 && validCooking(db)"), "container weight saved")
    p.fill("#cookContainer", ""); ok(p.evaluate("!('containerWeight' in db.cooking[0])"), "container weight can be cleared")
    p.fill("#cookContainer", "412.5")
    if os.environ.get("SHOT"): p.locator("#cookContainer").scroll_into_view_if_needed(); p.screenshot(path=os.environ["SHOT"] + "-container.png")
    p.click("#cookFinish"); p.click("#rateLater")
    ok(p.evaluate("db.completedBatches.at(-1).containerWeight===412.5 && cookCard(db.completedBatches.at(-1)).includes('412.5 g')"), "cook log shows the container weight")
    # Unfinished cooks: only old ones are listed; cancel keeps, discard removes, finished keeps the original day.
    p.evaluate("""()=>{const old='2026-01-05T10:00:00.000Z';db.cooking=db.recipes.slice(0,3).map(r=>makeCookingBatch(r));persist();
        db.cooking.slice(0,2).forEach(b=>{b.startedAt=b.updatedAt=old});sigReset();productMode=false;render()}""")
    ok(p.locator("[data-stale-discard]").count() == 2, "only cooks untouched for 2 days are listed")
    p.click("#staleCooks summary")
    if os.environ.get("SHOT"): p.locator("#staleCooks").scroll_into_view_if_needed(); p.screenshot(path=os.environ["SHOT"] + "-stale.png")
    ok(p.evaluate("[...document.querySelectorAll('#staleCooks .btn')].every(b=>b.offsetHeight>=44) && document.documentElement.scrollWidth<=390"), "unfinished cooks: 44px targets, no sideways scroll")
    done = p.evaluate("db.completedBatches.length")
    p.click("[data-stale-discard='0']"); p.click("#confirmNo"); ok(p.evaluate("db.cooking.length") == 3, "cancel keeps the cook")
    p.click("[data-stale-discard='0']"); p.click("#confirmYes"); p.wait_for_function("db.cooking.length===2")
    ok(p.evaluate("db.completedBatches.length") == done and p.evaluate("!!db.tombstones['cooking:'+db.recipes[0].id]"), "discard removes it for all devices, nothing logged")
    p.click("[data-stale-done='0']"); p.click("#rateLater")
    ok(p.evaluate("db.cooking.length===1 && db.completedBatches.at(-1).finishedAt==='2026-01-05T10:00:00.000Z' && !document.querySelector('#staleCooks details')"), "finished logs it on its original day")
    p.evaluate("db.cooking=[];persist()")
    # Delete: cancel keeps it; confirm removes it for good, including a seed recipe the app would re-add on load.
    gone = "honey-kiri-stuffed-baked-oats"
    p.evaluate("id=>{const r=db.recipes.find(r=>r.id===id);db.completedBatches.push({...makeCookingBatch(r),id:uuid(),finished:true,finishedAt:'2099-01-02T00:00:00.000Z'});db.cooking=db.cooking.filter(b=>b.recipeId!==id);db.cooking.push(makeCookingBatch(r));persist();openRecipe(id)}", gone)
    n = p.evaluate("db.recipes.length")
    p.click("#deleteRecipe"); p.click("#confirmNo")
    ok(p.evaluate("db.recipes.length") == n and p.locator("#recipeDialog").is_visible(), "cancel keeps the recipe")
    if os.environ.get("SHOT"): p.locator("#deleteRecipe").scroll_into_view_if_needed(); p.screenshot(path=os.environ["SHOT"] + "-delete.png")
    p.click("#deleteRecipe"); p.click("#confirmYes"); p.wait_for_function("!document.querySelector('#recipeDialog').open")
    ok(p.evaluate("id=>!db.recipes.some(r=>r.id===id)&&!db.cooking.some(b=>b.recipeId===id)&&!!db.tombstones['recipes:'+id]", gone), "delete removes recipe and its cooking session")
    ok(p.evaluate("""id=>{const old=clone(db);old.tombstones['recipes:'+id]='2020-01-01T00:00:00.000Z';
        return !finishMerge(mergeDB(db,clone(db),{},false)).recipes.some(r=>r.id===id)&&!!mergeDB(old,clone(old),{},false).tombstones['recipes:'+id]&&!!checkedNotebook(clone(db))}""", gone), "old deletion survives a merge; backup with its past cook still valid")
    p.reload(); p.wait_for_selector("#cards")
    ok(p.evaluate("id=>!db.recipes.some(r=>r.id===id)&&db.recipes.length>0", gone), "deleted recipe stays deleted after reload")
    p.click("#historyBtn"); p.click("#historyDialog [data-tab=cooked]"); p.locator("#historyDialog [data-open='%s']" % gone).first.click()
    ok(p.locator("#recipeDialog").is_hidden(), "past cook of a deleted recipe stays listed")
    p.evaluate("document.querySelector('#historyDialog').close()")
    for components in (False, True):
        original = p.evaluate("""parts=>{
            openRecipe();
            draft.ingredients=clone(db.recipes.find(r=>r.ingredients.length>=5).ingredients.slice(0,5));
            if(parts)draft.components=[{name:'Base',instructions:''},{name:'Top',instructions:''}];
            draft.ingredients.forEach((item,i)=>item.group=parts&&i%2?'Top':'Base');
            renderPane();
            return draft.ingredients;
        }""", components)
        grips = p.locator(".ingredient-grip")
        ok(grips.count() == (3 if components else 5), "handles match visible ingredients")
        p.evaluate("document.querySelector('.ingredient-grip').scrollIntoView({block:'center'})")
        first, second = [grips.nth(i).bounding_box() for i in range(2)]
        p.mouse.move(first["x"]+22, first["y"]+22)
        p.mouse.down()
        p.mouse.move(second["x"]+22, second["y"]+22, steps=10)
        p.mouse.up()
        target = 2 if components else 1
        original[0], original[target] = original[target], original[0]
        rid = p.evaluate("draft.id")
        p.click("#saveRecipe")
        saved = p.evaluate("id=>JSON.parse(localStorage.getItem(KEY)).recipes.find(r=>r.id===id).ingredients", rid)
        ok(saved == original, "drag order saved with groups and hidden positions intact (components=%s)" % components)
    b.close()
