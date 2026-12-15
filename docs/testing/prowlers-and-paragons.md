# Prowlers & Paragons: test notes

Each round of testing `packages/prowlers-and-paragons.json` on a CozyVTT
instance gets a section here, newest last. A round records:

- the CozyVTT version and the instance setup;
- the characters and creatures made;
- every roll button pressed and its result;
- for an update, what the preview said moved;
- findings, and the feedback sent to the CozyVTT author.

Update these notes whenever the package is tested (SPEC-0001 REQ "Test Notes").
The release steps that call for a round are in [../RELEASING.md](../RELEASING.md).

Rules are scoped to the free *Prowlers & Paragons Ultimate Edition* Quickstart.
Each result below was checked by hand against its rule: each 2 or 4 rolled is one
success, and each 6 is two.

---

## Round 1: CozyVTT 1.9.0-rc.1, 2026-12-15

### Setup

- **CozyVTT:** tag `v1.9.0-rc.1` (commit `64fd686e`, frontend `package.json`
  1.9.0), from the CozyVTT repository.
- **Instance:** a throwaway production Docker stack
  (`docker compose -p cozyvtt-rc1`) on plain HTTP at `localhost:8091`. Fresh
  database, setup wizard, one admin account.
- **Package:** version 1.0.0 at `33c81d4` (#9) for the sheet. The creature
  part, below, used the #5 file as a local test version 1.0.1. That number was
  never published, and `main` still says 1.0.0.

### Install

- **Preview:** accepted with no issues. It listed both starting sheets, and
  showed `dice_mod: 0` filled into each from the field's default.
- **Import:** `201`, "Game system imported", enabled.
- **Campaign:** "RC1 roll test", on Prowlers & Paragons.

### Characters made

| Character | Starting sheet | Result |
|---|---|---|
| Citizen Soldier | `citizen_soldier` | Every value as printed: Edge 12, Health 12/12, Resolve 3/3, Hero Points 125 and Motivation Idealism. All 6 Abilities, all 12 Talents, 3 Powers and 3 Flaws. The quick reference shows its 10 lines. |
| Blank Hero | `blank` | Every value is empty. **No roll buttons anywhere**, and Health and Resolve show "— / —" (finding 1). |

### Character roll buttons

| Roll | Sheet state | Dice log | Check |
|---|---|---|---|
| Might | Rank 12, modifier 0, Threshold blank | `12d6=2,4,6x2` [4 4 1 1 5 1 2 1 3 6 6 5] = 7, named "Might" | 1+1+1+2+2 = 7 ✓; no target ✓ |
| Might | Rank 12, modifier +2, Threshold 2 | `14d6=2,4,6x2` = 11, named "Might - target: 2" | 14 dice ✓; count ✓; target ✓. The modifier went back to 0, and "Dice modifier set back to 0" was announced ✓ |
| Command (Talent) | Rank 6, modifier 0, Threshold 2 | `6d6=2,4,6x2` [1 1 1 2 4 5] = 2 | ✓ |
| Armor (Power) | Rank 12, modifier 0, Threshold 2 | `12d6=2,4,6x2` = 9 (four 6s, one 2) | ✓ |
| Shield (a Gear row added in the editor) | Dice 6, modifier −8 | `6d6=2,4,6x2` [2 6 3 4 2 2] = 6 | ✓. The modifier stayed at −8, since Gear doesn't read it ✓ |
| Academics (Talent) | Rank 3, modifier −8, so the pool is −5 | `0d6=2,4,6x2` [no dice] = 0 | An empty pool totals 0 ✓; the modifier went back to 0 ✓ |

- **Health:** 15 Damage from the roster took Health to −3/12, so `belowZero`
  works ✓. Heal 15 brought it back. The roster's bar and its Damage/Heal
  controls are labelled "Health", from `table.hitPoints` ✓.

### Update path: 1.0.0 → 1.0.1 (the creature block)

The installed 1.0.0 was updated in place to the #5 file (`PUT
/api/admin/game-systems/prowlers-and-paragons`, the endpoint behind **Update**).

- **What the preview said:** it listed only added parts, all of them from the
  new `creatures` block. Nothing was listed as changed or moved, as expected
  for a change that only adds.
- **Not re-checked after the update:** the two characters' values and roll
  buttons. The next update round should check them.

### Creatures made

- **The creature form:** a new creature starts from each number field's
  `default`. It shows Edge 4, group attack bonus 2 and Health 2 ✓. These are
  worked out from Abilities at 2 and a group size of 1.
- **"Test Foe":** Toughness 8, Might 10, Perception 5, group size 4, and one
  Power, "Blast", at rank 10.

| Shown | Value | Check |
|---|---|---|
| Edge | 7 | Perception 5 + max(Agility 2, Intellect 2) ✓ |
| Group attack bonus (dice) | 4 | Group size 4 is in the 3–5 band ✓ |
| Health | 9 | max(floor((8 + 10) / 2), floor((8 + 2) / 2)) = max(9, 5) ✓ |

- **Token:** Test Foe placed on map "Test Arena". Its card shows Health 9/9 ✓.
- **Roll...:** the token's picker lists one roll, "Blast (10d6=2,4,6x2)". It
  rolled 1 success, which matched the dice ✓.
- **Initiative:** added through the Initiative tab's **Add Combatant**. It took
  initiative 7, Test Foe's Edge, from `creatures.initiative` ✓.

### Not exercised

- **Character initiative from Edge.** Only the creature token was put in
  initiative. A character token is left for the next round.
- **The creature text lists ("Perks & Flaws", "Special Rules").** Nothing was
  entered in them.

### Findings

1. **A blank hero has no roll buttons** (package). The `blank` starting sheet
   leaves every rank empty. A placeholder with no number gives no button, and
   table number columns take no `default`, so a new blank character can't roll
   until each rank is typed. Health also has no maximum until Toughness, Might
   and Willpower are filled in, so the roster bar is empty. CozyVTT behaves as
   documented, but a new player would expect something to roll. Options:
   - give `blank` starting ranks, e.g. 2 like the creature defaults. That is a
     spec change: REQ "Presets" says blank holds no values.
   - or say so in the package description.
2. **Negative pools show as negative numbers** (package, cosmetic). With the
   modifier at −8, the Dice column shows −5 and so on. The roll correctly rolls
   0 dice. `max(0, rating + dice_mod)` would show 0 instead, with no change to
   the roll.
3. **The modifier is only editable in the sheet editor** (CozyVTT). Setting it
   takes Edit, a change and Save, and only then a roll from the sheet. That's
   fine for a test, but slow at the table for a per-roll number. Possible
   feedback for the author: let an `afterRoll` field be edited on the sheet in
   view mode.
4. **The starting-sheet radios are named by their ids** (CozyVTT,
   accessibility). In the Create Character dialog the visible labels are
   "Blank hero" and "Citizen Soldier", but the radios' accessible names are
   `blank` and `citizen_soldier`. Possible feedback for the author.
5. **A creature's Abilities, Talents and Threat can't be rolled from Roll...**
   (package). Per REQ "Creature Stat Blocks" they are plain number fields with
   no `roll`, so the picker offers only the Powers and Gear rows. A GM rolling
   a minion's Threat or a foe's Might types the pool into the dice roller by
   hand. Giving those fields a `roll` (e.g. `{threat}d6=2,4,6x2`) would fix it.
   That is a spec change, so it needs its own story.

### Feedback sent to the CozyVTT author

None yet. Findings 3 and 4 are the candidates. Record here what is sent, and
when.
