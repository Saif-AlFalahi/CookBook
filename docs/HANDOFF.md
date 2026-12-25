# Handoff: changing Little by Little from a fresh session

Read this first, then `CLAUDE.md` (repo root) and, for recipe work, `.claude/skills/recipe-craft/SKILL.md`.

## What it is
Single-file offline-first recipe/pantry/cooking PWA (`index.html`, no build). Used mainly on an iPhone in Safari. A small stdlib Python + SQLite server on a VPS syncs one notebook between devices.

- **Use this URL on all devices:** https://cookbook.tags-dev.com (the app and the sync API share this origin; Cloudflare proxied, vhost in `server/deploy/nginx-cookbook.tags-dev.com.conf`). https://89-117-49-67.sslip.io still serves the same app and server data, but browsers keep separate localStorage per address, so a device needs Settings > Sync set up once on the new one.
- Repo: github.com/Saif-AlFalahi/CookBook, branch `main`. **A push to `main` goes live on that URL within about a minute. There is no staging.**
- The GitHub Pages copy (https://saif-alfalahi.github.io/CookBook/) has no sync API and its own separate localStorage, so data entered there never reaches the other devices. Don't use it for real data.
- The live data is in SQLite on the VPS (`/var/lib/littlebylittle/notebook.db`), not in git. Never commit tokens, backups or exports.

## Two kinds of change
### 1. Change the app (index.html, server code)
1. Clone/pull the repo. Keep the iPhone rules: inputs >= 16px, tap targets >= 44px, no `alert()`/`confirm()`/`prompt()` (use `ask()`, `askText()`, `toast`).
2. Any code that changes `db` must go through `persist()` (it stamps `updatedAt`, records deletions as tombstones, schedules sync). New record fields must be optional/additive.
3. Test before pushing:
   - `python server/tests/test_api.py`
   - `CHROME=<chrome path if needed> python server/tests/e2e.py` (two-device sync)
   - `CHROME=... python server/tests/flow.py` (Save/History, Cook/Done, dish tiles)
   - needs `pip install playwright`; all use temp data.
4. Syntax check: the inline `<script>` must parse (`node -e` with `new Function`).
5. Commit and push to `main` (or open a PR). Verify with `curl -s https://89-117-49-67.sslip.io/ | grep -c <new string>` after a minute.
6. Bump the cache name in `sw.js` if the offline shell must refresh.

### 2. Change recipes/products/cooking data (no code)
Needs `LBL_URL=https://89-117-49-67.sslip.io` and `LBL_TOKEN` in the session environment (secret; never print or commit).
```
python server/remote.py get > nb.json
# edit nb.json: db.recipes / db.products / db.cooking (keep ids; servings > 0; valid category; ingredient productIds must exist)
python server/remote.py put nb.json     # 409 if the notebook changed since get: get again
```
Devices pick it up within ~60 s of opening the app. Every write is a new server version (last 50 kept).
From a machine with SSH to the VPS you can also edit the SQLite DB directly in one transaction (insert into `history` too); that is how the dish/style migration was done.

## Data model (db)
`{schema:1, recipes, products, cooking, completedBatches, tombstones}`
- Recipe: `id, title, category (lunch|sweets|oats|sauces|drinks|bakes|creami...), servings, ingredients[{productId,amount,group}], instructions, notes, rating, favorite, history[], custom, dish, style, archived?, dupOf?, updatedAt`.
- `dish` = browse tile id (brownies, cookies, pancakes, overnight, baked-oats, creami, puddings, loaves, pasta, chicken, beef, turkey-egg, pizza-wraps, drinks, sauces). `style` = type chip inside the dish (Fudgy, Cakey, Chewy, ...). Archived recipes show only under the Archived filter.
- Saving a recipe pushes the previous version into `history` automatically (`auto:true`). Restore is in the History tab.
- Cook then Done writes to `completedBatches`: `rating`, `texture[]`, `note`, `finishedAt`. One active `cooking` batch per recipe.
- Sync merges per record (key `collection:id`, cooking by `recipeId`), newest `updatedAt` wins, deletions are tombstones, conflicting edits keep a copy.

## Server and operations (needs SSH, root@89.117.49.67; not available to cloud sessions)
- Services: `littlebylittle` (API on 127.0.0.1:8787), nginx + certbot, `lbl-backup.timer` (daily, keeps 14), `lbl-deploy.timer` (every minute: fetch + hard reset of the repo clone).
- `server/ctl.py` (run as root on the VPS): `token` (rotate; shown once, then re-enter in each device's Settings > Sync), `backup`, `restore [file|latest]`, `history`, `rollback N`, `import FILE.json`. After a rollback, each device: Settings > Sync > Restore from server.
- Changing only `server/deploy/*` needs a manual re-run of `server/setup.sh` on the VPS.
- Firewall: 22/80/443 only. Token: only its SHA-256 is stored; 10 failed attempts per 5 min per IP are blocked.

## Recipe work
Use the `recipe-craft` skill. It routes to references (scaling, substitutions, brownies, cookies, chocolate and MSG, etc.) and tags claims S/K/A. Read the cook log (`completedBatches`) before changing a recipe and change one lever at a time. New recipes must differ in a texture or method lever, and carry `dish` and `style`.

## Current state (2026-12-04)
- Server data version 6: 109 recipes, all with dish and style; 10 duplicates archived (`dupOf` set); 3 new untested recipes (Cakey and Chewy brownies, Crispy-Edge cookies).
- Rollback points: server version 4 (before dish migration), 5 (after dish tags).
- Open ideas: distinct new recipes for other dishes (pancakes, loaves), savoury-lunch MSG, first cook-log entries to tune the untested recipes, decide on the "my variation" lasagna vs the original.

## Gotchas
- Never `git push --force`; the server does a hard reset to `origin/main`.
- Windows: set `PYTHONIOENCODING=utf-8` for scripts that print recipe text; `remote.py get` already ASCII-escapes.
- A seed recipe deleted by the user stays deleted via tombstones; don't re-add seed ids.
- New fields on records the sync layer merges must be backwards compatible with older cached app versions.
