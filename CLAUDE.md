# Little by Little (recipe notebook) — notes for Claude sessions

Single-user recipe/pantry/cooking app, used mainly on an iPhone in Safari. Phone-first, must work offline.

Fresh session? Read `docs/HANDOFF.md` first.

## Recipe skill
For improving, scaling, substituting or suggesting recipes, use the `recipe-craft` skill (`.claude/skills/recipe-craft/`). Read its SKILL.md first; it routes to the reference files and tags claims S (sourced) / K (general knowledge) / A (anecdote).

## Layout
- `index.html` — the whole app (one file, no build step). Data = JS object `db = {schema:1, recipes, products, cooking, completedBatches, tombstones}`; `localStorage` is what the UI reads. Seed data is JSON in `<script id="seed">`.
- `assets/`, `tierlist/`, `sw.js` (offline shell) — static files.
- `server/` — sync backend (stdlib Python + SQLite). `app.py` API, `ctl.py` admin (token/backup/restore/rollback/import), `remote.py` edit live data over the API, `setup.sh` + `deploy/` VPS setup, `tests/`. See `server/README.md`.

## How it ships (important)
- Live site: https://cookbook.tags-dev.com (VPS, nginx + systemd, behind Cloudflare; https://89-117-49-67.sslip.io is the same app and data, direct). **Pushing to `main` deploys automatically within ~1 minute** (`lbl-deploy.timer` does a fetch + hard reset). There is no staging: test before merging.
- Changing only `server/deploy/lbl-deploy.sh` or the units needs a manual re-run of `server/setup.sh` on the VPS (root-owned copies).
- The live database is on the VPS (`/var/lib/littlebylittle/notebook.db`), NOT in git. Never commit backups, tokens or recipe exports.

## Changing the app (index.html)
- Keep every existing feature, the look, iPhone rules (inputs >= 16px, tap targets >= 44px, no `alert()`/`confirm()`; use the in-page dialogs and `toast`).
- Sync hooks: `persist()` calls `syncTrack()` (stamps `updatedAt`, records deletions as tombstones) and `syncSchedule()`. Any new code that changes `db` must go through `persist()`. Records are merged per id (cooking items by `recipeId`), newest `updatedAt` wins.
- Run: `python server/tests/test_api.py` (API) and `CHROME=<chrome path if needed> python server/tests/e2e.py` (two browser contexts; needs `pip install playwright`), plus `flow.py` and `scan_ui.py` the same way. Both use temp DBs.

## Changing live data from a session (recipes, products, cooking)
Needs env vars `LBL_URL=https://89-117-49-67.sslip.io` and `LBL_TOKEN` (set as a secret in the session environment; never print or commit it).
```
python server/remote.py get > nb.json     # {db, version, updatedAt}
# edit db.recipes / db.products / db.cooking in nb.json (keep ids; recipes need servings > 0, a valid category,
# and ingredients that reference existing product ids)
python server/remote.py put nb.json       # refuses with an error if the notebook changed since `get`
```
Devices pick the change up within ~60 s of opening the app. Every write is a new version (last 50 kept), so a bad edit can be rolled back on the VPS with `ctl.py rollback N`, followed by "Restore from server" on each device.

## Data model additions (2026-12-03)
Recipes have optional `dish` (a browse tile), `style` (type within the dish), `archived`, `dupOf`. Cooking finished with Done goes to `db.completedBatches` with `rating`, `texture[]`, `note`. Saving a recipe adds an automatic `history` entry (`auto:true`). See the recipe-craft skill for how to use the cook log.

Cooking batches (and their cook-log copies) have an optional `containerWeight` (g, 2026-12-31). Sessions untouched for 2 days are listed on the home screen (`renderStaleCooks`).

Products have an optional `fiber` (g per `basis`, 2026-12-30). It is not one of the four required `nutrients`: a product without it stays complete, and `calc()` lists it in `fiberMissing`. The Apple Health Shortcut payload includes `fiber` and `date` (local time). Remove from Health appends a `healthLog` entry with minus values and `undoes` = the original's `at`; History hides it and marks the original. Deleting a recipe leaves its cook log; `recipes:` tombstones never expire.

Label scanning (2026-12-31): `POST /api/scan-label` (`server/scan.py`) takes up to 3 JPEGs. Free and local, no API key: `ocr.py` (RapidOCR + zxing-cpp in the venv `/opt/littlebylittle/ocr`, not in git) reads the photo at two sizes, `label.py` turns words into columns, `scan.py` compares. What the reads disagree on is left blank unless the energy sum or the barcode's Open Food Facts entry settles it; never fill such a gap with a guess. Open Food Facts values alone are saved as an estimate (they are often outdated). Changing `ocr-requirements.txt` needs `setup.sh` (or its pip line) run on the VPS. In the app: `pickPhoto` > `scanPhoto` > `readLabel` > `fillLabel`.

## Not available to a cloud session
SSH to the VPS (backup/restore/rollback/token rotation/`ctl.py import`) — ask the user to run those; commands are in `server/README.md`.
