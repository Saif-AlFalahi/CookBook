# Plan: simplify recipes, versions and cooking (drafted 2026-12-03, not started)

## 1. What is confusing today (from the code in index.html)
- **Seven words for "keep a change":** Save main recipe, Save as version, Separate copy, Save batch as version, Make main recipe, Saved versions, versionName. `saveVariation()` even uses a blocking `prompt()` to name a version (breaks the iPhone no-dialog rule).
- **A hidden "batch" per recipe:** Start cooking batch / Resume in-progress batch / Review finished batch, then inside it Close & resume later vs Finish batch vs Start new batch. Edits inside a batch do not change the recipe unless you press Save batch as version. State lives in `db.cooking` (one per recipe, enforced by `validCooking`) plus `db.completedBatches`.
- **Recipes are flat:** 106 recipes in 6 collections. Brownies alone are 9 recipes spread through "Bakes" with near-identical batters. There are also visible duplicates (overnight oats r22-r31 and r53-r62 are near-pairs).
- Data today: 16 recipes have history, 8 cooking sessions exist, 4 completed batches, 10 legacy, 20 needsReview.

## 2. Target mental model (3 nouns, 3 verbs)
- **Dish** (Brownies) contains **Recipes** (Fudgy slab, Mug, Blondie, No-bake...). A recipe is always ONE current version. Old states are **History** (automatic, restorable), not things the user manages.
- **Cook** produces a **Cook log** entry (date, servings, what I actually used, rating, texture note).
- Verbs the user sees: **Save**, **Save as new recipe**, **Cook** (and **Done**). Nothing else.

## 3. Screens (phone-first)
1. Home: collections (Lunch, Oats, Bakes, Creami, Drinks, Sauces) then Dish tiles with counts.
2. Dish page (e.g. Brownies): cards for each type with chips (texture: fudgy/cakey/chewy; method: oven/microwave/no-bake; kcal; protein; time; my rating; last cooked). A one-line "how it differs".
3. Recipe page: title + style chip + macros + one big **Cook** button; tabs Ingredients / Method / Notes / History. Footer: **Save** | **Save as new recipe**.
4. Cook mode: current recipe scaled by servings, tick ingredients/steps, edit amounts. Progress autosaves; closing just pauses (card shows "In progress"). **Done** asks 2 optional things: rating + one-tap texture note (airy, fudgy, dry, perfect...), and a switch "Keep these changes for next time" (replaces Save batch as version). Done saves to the Cook log and returns to the dish page.
5. History tab: dated entries with an automatic "what changed" list (reuse `changesFromMain`), **Restore** button. No naming prompt.

## 4. Data model (additive, schema stays 1, sync-safe)
- Recipe gets `dish` (string), `style` (string), `tags` (array), `archived` (bool). Existing `history` keeps its shape (entries gain no required fields).
- Cook log reuses `completedBatches`, entries gain `rating` and `texture`. `cooking` stays one-per-recipe (autosaved session).
- Duplicates are archived, not deleted (tombstones only if the user confirms), so sync and rollback stay safe.
- Migration is a script (remote.py) with a dry-run preview file the user approves; server version before it is the rollback point.

## 5. The recipe redo (needs the user's decisions)
- Build a **dish map**: every recipe to a dish and a style. Proposed dishes: Brownies, Cookies, Pancakes and waffles, Overnight oats, Baked oats, Creami and frozen, Loaves and muffins, Cakes and cheesecakes, Pasta and lasagna, Chicken, Beef, Turkey and eggs, Pizza and wraps, Drinks, Sauces.
- **Make types really different** (Brownies as the model): axes = texture (fudgy / cakey / chewy-blondie), method (oven slab / mug / bowl / no-bake), flavour (classic / PB / mocha). Keep one recipe per useful combination, merge near-identical ones (r37/r39/r40/r75 are 4 oven slabs with the same batter), and write the missing anchors with the recipe-craft skill (e.g. a true cakey-light one).
- Dedupe pairs (oats r22-r31 vs r53-r62): keep one, archive the other, user decides per pair from a side-by-side list.

## 6. Phases (each ships on its own; sync and tests stay green)
- **Phase 0 (safety):** export backup + note server version; freeze edits during migration.
- **Phase 1 (UX only, no data change):** one Save + Save as new recipe; History tab with auto entries and Restore; remove `prompt()`; replace cook states with Cook / Continue and Done; Done writes the Cook log. Update e2e tests (no prompt/confirm, 44px/16px, sync merge of the new fields).
- **Phase 2 (data):** add dish/style, run the dish map migration, archive approved duplicates.
- **Phase 3 (browse):** Dish tiles and type cards with comparison chips and filters.
- **Phase 4 (loop):** rating + texture note feed recipe-craft ("last brownie was airy: apply the next lever").
- **Phase 5 (new recipes):** fill gaps per dish (distinct types) using recipe-craft, one dish at a time, with taste-test feedback.

## 7. Risks
- Existing devices have local data: new fields must be optional and merged by the existing per-record sync (tested in e2e).
- Cook sessions in progress (3 not finished) must survive the migration: keep `db.cooking` shape.
- Changing button labels breaks muscle memory: ship Phase 1 first and live with it before Phase 2.
- Taste results are not testable by me: new "distinct types" are predictions until baked.

## 8. Decisions needed
1. Dish list above OK, or different grouping?
2. Dedupe: show me each pair and I choose, or you choose by macros/rating?
3. Keep a Cook log with rating + texture note, or only "last cooked"?
4. Start with Phase 1 now?
