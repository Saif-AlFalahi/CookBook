---
name: recipe-craft
description: Improve, adapt, scale, fix and suggest recipes for the Little by Little notebook using cooking and baking science (cookies, pancakes, brownies and chocolate, cakes and bakes, protein and low-sugar baking, Creami, overnight oats, savoury lunches). Use whenever the user wants to scale a recipe up or down, swap ingredients they do not have, fit a reviewed recipe to their pantry or macros, diagnose a bad texture, improve flavour (for example MSG, salt, coffee in chocolate), or get recipe suggestions.
---

# recipe-craft

Goal: take any good recipe (reviewed, from a book, or the user's own) and adapt it to the user's quantities, pantry and macros while keeping, or improving, texture and flavour. Think like a recipe developer: every ingredient has a job; change the amount or the ingredient, keep the job done.

## Evidence tags (use them when you explain a change)
- **S** = found in sources while writing this skill (cited in the reference files).
- **K** = general culinary knowledge, not re-verified. Treat as a strong starting point, test it.
- **A** = anecdote or chef claim, not tested. Offer as an optional experiment, never as fact.
Never present A as established. Say "unverified" when unsure. If a number is not in the references, derive it from the baker's percentages and say so.

## Workflow
1. **Classify** the dish: cookie, pancake/waffle, brownie/chocolate, cake/muffin/quick bread, protein bake, Creami, overnight oats, savoury. Open the matching reference file (table below).
2. **Normalise to grams and baker's percentages** (flour = 100%; for non-flour dishes use the main base). Convert cups/spoons with `references/scaling.md` weights. Work in ratios, not in the original units.
3. **Diagnose** against the dish's healthy ranges in the reference. Note what is out of range and what the reviews complain about.
4. **Apply the change** in this order: (a) scale (`scaling.md`), (b) substitute missing or unwanted ingredients (`substitutions.md`, plus `protein-and-low-sugar.md` if macros change), (c) flavour upgrades (`chocolate.md`, `savory.md`).
5. **Check the chemistry after the change**: total fat, sugar, liquid, protein and leavening ratios still inside the dish's range? Acid and base still balanced? Pan depth, time and temperature adjusted?
6. **Macros**: the app stores ingredients as products with label macros per basis (g or ml). Recompute kcal, protein, carbs, fat with the same formula the app uses (amount / basis x label value); never count missing nutrition as zero; report the delta vs the original.
7. **Answer in this format** (short): the adapted ingredient list in grams (flag changed lines), method changes, what changed and why (with S/K/A tags), expected texture/flavour result, one thing to taste or check, and the biggest risk. Offer a one-variable-at-a-time test plan when several risky swaps stack.

## Hard rules
- Change as few things as possible. A recipe with great reviews is a working system; the more swaps, the more you are inventing a new recipe. If more than three functional swaps are needed, say so and lower expectations.
- Never replace a structural ingredient with something of a different function without compensating (flour with protein powder, eggs with a purée, sugar with a non-bulking sweetener, butter with oil).
- Do not trust a single review. Read the 3-star and 4-star comments for repeated problems and repeated fixes; adopt a fix only if several commenters report it.
- Safety: raw egg or flour, undercooked meat and poultry temperatures, allergen swaps. Do not lower cooking temperatures of meat below safe doneness to "fix" texture.
- Respect the notebook: keep ids, use existing products when possible, do not write to the live notebook without the user's yes (use `server/remote.py`, see repo CLAUDE.md).

## Reference index
| Open | When |
|---|---|
| `references/scaling.md` | Quantities too big/small, different pan, different yield, doubling/halving |
| `references/substitutions.md` | Missing ingredient or swap request (eggs, fat, dairy, flour, sugar, leavening, acids) |
| `references/cookies.md` | Cookies, spread, chew, crispness |
| `references/chocolate.md` | Chocolate, cocoa, MSG/salt/coffee, chocolate cakes |
| `references/brownies.md` | Brownie texture (fudgy vs cakey vs airy), protein brownies, lower-calorie fudge |
| `references/bakes-and-batters.md` | Pancakes, waffles, muffins, quick breads, cakes |
| `references/protein-and-low-sugar.md` | Whey/casein, Greek yogurt, sweeteners, lower-calorie versions |
| `references/creami-and-oats.md` | Ninja Creami pints, overnight oats, no-bake |
| `references/savory.md` | Lunches, Arabic dishes, sauces, meat, scaling savoury |
| `references/reviewed-recipes.md` | Finding and judging reviewed recipes, free sources, suggesting recipes |

## Feedback loop: use the cook log
Each recipe has a cook log in the app (rating 1-5, texture chips such as "Too airy" / "Too dry" / "Too dense", a note, and the amounts used). Before changing a recipe, read it: in `nb.json` from `remote.py get`, look at `db.completedBatches` entries for that `recipeId` (fields `rating`, `texture` list, `note`, `finishedAt`).
- Map the complaint to ONE lever from the relevant reference (e.g. "Too airy" -> drop leavener, fewer whites; "Too dry" -> less flour/whey, shorter bake, more fat) and change only that, saying which.
- If a type repeatedly rates 4-5 with "Perfect", leave it alone. If a type is never cooked, do not rewrite it.
- Every recipe has `dish` (id, e.g. brownies), `style` (type, e.g. Fudgy, Cakey, Chewy), optional `archived` and `dupOf` (id of the recipe it duplicates). Keep types genuinely different: a new recipe must differ in a texture or method lever, not just the flavour. Archive rather than delete duplicates.
- New recipes need `dish`, `style`, `category`, `servings`, valid ingredient product ids and a stamped `updatedAt` (remote.py stamps it).
