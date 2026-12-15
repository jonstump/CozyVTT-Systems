---
status: proposed
date: 2026-12-14
decision-makers: Jonathan Stump
---

# ADR-0001: Prowlers & Paragons support via CozyVTT 1.9.0 dice pools

## Context and Problem Statement

CozyVTT models a game system as a single-file JSON "game system package": the character sheet's sections and fields, worked-out values, roll buttons, and what the table needs (hit points, initiative, conditions). CozyVTT `1.9.0-rc.1` adds sheet-sized dice pools: a placeholder beside `d` rolls a pool sized by a rating (`{rating}d6kh1`), rolls can count successes (`6d6>=5`, `10d6=2,4,6x2`), a `zeroPool` roll covers empty pools, number fields marked `"afterRoll": "reset"` go back to their default after a roll that used them, table columns can be `computed` from their row, and a row can carry several roll buttons.

Prowlers & Paragons Ultimate Edition (P&P, LakeSide Games) is a superhero RPG in which every roll is a pool of six-sided dice equal to a Trait's rank: each 2 and 4 scores one success and each 6 scores two (Quickstart p. 8). Traits are Abilities (Agility, Intellect, Might, Perception, Toughness, Willpower), twelve Talents, and Powers with a Source (Innate, Magic, Psychic, Super, Tech, Trained). Edge, Health, and Resolve are derived characteristics (core p. 63). How should the P&P package map the game onto the package format so that every roll is one button press and every derived number is worked out by the sheet?

## Decision Drivers

* P&P's success count is exactly the RC's face-counting syntax: `{pool}d6=2,4,6x2` counts each 2 and 4 once and each 6 twice — the same shape as the RC's own example roll.
* Trait ranks are dice counts (Xd), so pool size must come from the sheet, not be typed into the roller.
* Per-roll modifiers are constant in P&P: assisting grants +1d/+2d/+3d (Quickstart p. 9), spending Resolve adds dice one-for-one (core p. 87), the GM applies ±4d situational modifiers (core p. 70), multiple actions cost −2d each, and charge/team/all-out actions grant +2d. These must apply per roll and return to baseline afterwards.
* Edge = Perception + the greater of Agility or Intellect, and Health = the better of avg(Toughness, Might) and avg(Toughness, Willpower) (core p. 63), so both must be computed from the trait tables.
* Health can go negative under the Fatal Damage track — death at −full Health, dying at −1 or less on lethal damage (core p. 82) — so hit points need `belowZero`.
* Minions have only Threat and act in groups with +2d/+4d/+6d/+8d attack bonuses by group size (core pp. 80–81); foes and villains have full stat blocks. The package needs a `creatures` block shaped like P&P, not like 5E.
* The package is one JSON file of at most 1 MB that must declare its CozyVTT 1.9.0 requirement in `description`, since 1.8.x refuses it.

## Considered Options

* **Pool-native package**: two fixed trait tables with `computed` Pool columns, one resetting dice-modifier field, difficulty field as roll target
* **Field-native package**: individual number fields per Trait, each with its own roll button
* **Wait for CozyVTT 1.9.0 stable**: design nothing until the release candidate becomes the release
* **Text-first package**: keep dice as text on the sheet and have players type expressions into the dice roller

## Decision Outcome

Chosen option: "Pool-native package", because P&P's rolls are pools by construction, and 1.9.0's pool features map onto them one-for-one: the success count is literally `{pool}d6=2,4,6x2`, pool size comes from the sheet's rating column, and `afterRoll: "reset"` reproduces the game's per-roll modifiers without bookkeeping. The design follows the shape of the RC's own pool example (the Kettle & Crumb package), so it exercises proven format ground rather than novel corners.

### The package

Lives at `packages/prowlers-and-paragons.json` in this repo. Package id `prowlers-and-paragons`, name "Prowlers & Paragons", version `1.0.0`, authors `["Jonathan Stump"]`, tint `red`.

Top-level keys:

* `licence`: `{ "name": "CC BY-NC 4.0", "notice": ... }` — the notice credits LakeSide Games and states that the administrator installing the package is responsible for having the right to use it. No individual author names appear in the package or repo.
* `description`: one or two lines about the game, ending with "Needs CozyVTT 1.9.0 or later."
* `dice`: `{ "check": "d20-high" }` — P&P reads a roll as better the higher it is (more net successes). `advantage` is left out: P&P has no roll-twice mechanic, and a Resolve reroll is not advantage.
* `table`:
  * `hitPoints`: `"health"` (the resource below; labelled "Health" at the table)
  * `initiative`: `{ "kind": "field", "field": "edge" }` — characters act in Edge order, highest first (core p. 14)
  * `conditions`: Stunned (ST), Blinded (BL), Ensnared (EN), Dazzled (DZ), Surprised (SU), Dying (DY), Stable (SB) — the minimal set confirmed from the rules text (Stun/Blind powers, Ensnare, ambush surprise, the dying/stable tracks); GMs can type custom conditions regardless

Sheet sections, in order:

1. `identity` (group, 2 columns): `name` (text — the `nameField`), `real_name` (text), `motivation` (select with the book's twelve motivations: Adventure, Altruism, Career, Devotion, Idealism, Justice, Knowledge, Nature, Redemption, Responsibility, Trouble, Virtue), `quote` (text)
2. `derived` (group, 3 columns):
   * `edge` (computed): `abilities.perception.rating + max(abilities.agility.rating, abilities.intellect.rating)`
   * `resolve` (resource field): no `max` formula, so the player types the maximum — starting Resolve depends on the highest Ability/Power rank against the game's Trait Cap (core p. 86), which the sheet cannot know; `starts` is the default `"full"`, and Resolve resets every issue, which is table practice noted in the quick reference
   * `hero_points` (number, min 0, max 9999)
3. `health` (resource section): `max` formula `max(floor((abilities.toughness.rating + abilities.might.rating) / 2), floor((abilities.toughness.rating + abilities.willpower.rating) / 2))` — the better of the two averages (core p. 63); `belowZero: true` for the Fatal Damage track (core p. 82)
4. `the_roll` (group):
   * `dice_mod` (number, label "Dice modifier", min −8, max 16, default 0, `"afterRoll": "reset"`) — the player totals assist dice, Resolve spent, situational modifiers, multiple-action penalties, and any +2d bonuses into this one box before each roll; it returns to 0 after every roll that reads it
   * `difficulty` (number, label "Threshold", min 0, max 7, no default) — used as the `target` of every challenge roll, so the dice log shows e.g. "Might - target: 2"; left blank for opposed rolls, where the roll is simply named without a target
5. `abilities` (table, fixed rows): columns `trait` (label), `rating` (number, min 0, max 30), `pool` (computed, formula `rating + dice_mod`); fixed rows `agility`, `intellect`, `might`, `perception`, `toughness`, `willpower`; `rowRoll`: `{ "dice": "{pool}d6=2,4,6x2", "target": "difficulty" }`
6. `talents` (table, fixed rows): same columns and roll; fixed rows `academics`, `charm`, `command`, `covert`, `investigation`, `medicine`, `professional`, `science`, `streetwise`, `survival`, `technology`, `vehicles`
7. `powers` (table, free rows): columns `power` (text), `source` (select: Innate, Magic, Psychic, Super, Tech, Trained), `rank` (number, min 0, max 30), `notes` (text), `pool` (computed, formula `rank + dice_mod`); `rowRoll`: `{ "dice": "{pool}d6=2,4,6x2", "target": "difficulty" }`
8. `gear` (table, free rows): columns `item` (text), `dice` (number, min 0, max 30 — the item's own rating, as the book's gear lists carry, e.g. "Bow: 6d"), `notes` (text); `rowRoll`: `{ "dice": "{dice}d6=2,4,6x2", "target": "difficulty" }`
9. `perks` (list), 10. `flaws` (list), 11. `connections` (list), 12. `details` (list) — the narrative finishing touches (core pp. 64–65)
13. `origin` (longtext)
14. `quickref` (longtext): the threshold table (Easy 0, Average 1, Hard 2, Daunting 3, Brutal 4, Inhuman 5, Superhuman 6+), net-success bands (−2 or less: Opponent; −1 to 0: Opponent with Embellishment; 1 to 2: Actor with Embellishment; 3 or more: Actor), the traditional results table, assisting bonuses, the minion group attack table, special-effect duration (half the net successes, rounded up, in pages), recovery (a Hard (2) Toughness roll heals 1 Health per net success), the 1-automatic-success-per-2-dice-not-rolled rule, and the Resolve uses
15. `gm_notes` (longtext, `gmOnly`)

Presets:

* `blank`: `{}` — the defaults and nothing else
* `citizen_soldier`: the Quickstart's sample hero (Quickstart p. 33) — Might 12d, Toughness 12d, Agility/Intellect/Perception 6d, Willpower 9d, the twelve Talents, Armor 12d, Regeneration 12d, Leadership 9d, Resolve maximum 3, 125 Hero Points, Motivation Idealism, and the Flaws Enemy (Doctor Berlin), Quirk (Old Fashioned), Secret Identity. Edge computes to 12 and Health to 12, matching the printed sheet.

Creatures block:

* `combat_stats` (group): the six Abilities as number fields (min 0, max 30, default 2 — the ordinary-human average) plus `edge` (computed, `perception + max(agility, intellect)`)
* `talents` (group): the twelve Talents as number fields, default 2
* `minions` (group): `threat` (number, default 3), `group_size` (number, min 1, max 12, default 1), and `group_bonus` (computed, `if(group_size <= 2, 2, if(group_size <= 5, 4, if(group_size <= 8, 6, 8)))`) — the minion group attack bonus (core p. 81)
* `powers` (table, free rows): power, source, rank, notes; `rowRoll`: `{ "dice": "{rank}d6=2,4,6x2" }`
* `gear` (table, free rows): item, dice, notes; `rowRoll`: `{ "dice": "{dice}d6=2,4,6x2" }`
* `hitPoints`: `{ "label": "Health", "max": { "formula": "max(floor((toughness + might) / 2), floor((toughness + willpower) / 2))" } }` over the creature's own parts; Foes use half this value (core p. 63), which the GM sets when making the creature
* `initiative`: `{ "kind": "field", "field": "edge" }`
* `texts`: `[{ "list": "traits", "title": "Perks & Flaws" }, { "list": "actions", "title": "Special Rules" }]`

Roll semantics the package relies on:

* `{pool}d6=2,4,6x2` rolls the pool once; the dice log marks each counting die and dims the rest, so the table reads successes at a glance. A pool of 0 rolls no dice and totals 0 — correct for a counting game, so no `zeroPool` is needed.
* `afterRoll: "reset"` sets `dice_mod` back to its default (0) after any roll that reads it, directly or through the `pool` computed column, so bonuses do not leak into the next roll.
* Rolls take their number of dice from the sheet, so they roll as written whatever the Roll mode; with no `1d20` rolls and `advantage` left out, the mode offers nothing to change.
* Exploding 6s (Defining Moments, team attacks) and the automatic successes for dice not rolled are not roller features; the quick reference states them as table practice.

### Consequences

* Good, because every P&P roll — an Ability, a Talent, a Power, a piece of gear — is one button press, with the success count as the roll's total.
* Good, because Edge, Health, and each row's effective pool are worked out by the sheet, so no arithmetic happens at the table.
* Good, because `afterRoll` reset reproduces the game's per-roll modifiers exactly: set the dice, roll, and the box is clean for the next roll.
* Bad, because the package needs CozyVTT 1.9.0 or later; 1.8.x refuses it at Preview, and characters made on it do not travel back cleanly, so testing happens on a throwaway instance (`COZYVTT_IMAGE_TAG=1.9.0-rc.1`).
* Bad, because thresholds are one sheet-level field: opposed rolls show no target and are adjudicated at the table, since CozyVTT shows the target and does not judge the roll.
* Bad, because ids are forever once sheets exist: renaming a part later moves every stored value off the sheets, so the ids above are chosen to be kept.

### Confirmation

* Import the package into a throwaway CozyVTT instance running `1.9.0-rc.1`; Preview lists what it found before anything is installed.
* Make a character from the `citizen_soldier` preset and check that Edge shows 12 and Health shows 12, matching the printed sheet.
* Press every roll button (Ability, Talent, Power, gear rows): each rolls `{pool}d6=2,4,6x2`, the dice log marks the counting dice, `dice_mod` adds into the pool and is back at 0 after the roll, and a blank `difficulty` leaves the roll named without a target.
* Check that initiative orders characters by Edge and that the Health token bar works, including below 0.
* Exercise the update path: install version 1.0.0, fill in a sheet and a creature, then Update with a bumped test version and read what Preview says moves.

## Pros and Cons of the Options

### Pool-native package

Two fixed trait tables with `computed` Pool columns, one resetting dice-modifier field, and the difficulty field as roll target — the shape of the RC's own pool example.

* Good, because it mirrors the Kettle & Crumb example package almost exactly, so the design exercises proven format ground.
* Good, because tables are compact: 6 Ability rows and 12 Talent rows scan faster than 18 scattered fields, and each row carries its own roll button.
* Good, because the computed Pool column shows the player the effective dice count including modifiers, which is what the player actually rolls.
* Neutral, because formulas read table cells (`abilities.might.rating`), which is slightly more verbose than reading plain fields.
* Bad, because ids are fixed once characters exist on the package; the two tables deliberately share `rating` and `pool` column ids, which is allowed but constrains later renaming.

### Field-native package

Individual number fields per Trait in groups, each with its own roll button.

* Good, because formulas read fields directly (`perception + max(agility, intellect)`), which is terser than cell paths.
* Good, because per-field roll buttons can carry custom labels.
* Bad, because 18 number fields consume far more vertical space than two tables, and P&P sheets are dense.
* Bad, because there is no natural home for a per-trait computed pool without repeating `rating + dice_mod` in every field's roll, and roll buttons on plain fields show no worked-out pool.

### Wait for CozyVTT 1.9.0 stable

Design nothing until the release candidate becomes the release.

* Good, because the RC author is not confident the pools are exactly right and may still change them, so rework is possible either way.
* Bad, because it delays play for a release that is importable today; a package written for 1.9.0 is accepted by the stable release, so building now does not paint into a corner.
* Bad, because validating the sheet design against the RC now is exactly what de-risks the stable release — the feedback the RC asks for is the fastest way to settle the pool semantics.

### Text-first package

Keep dice as text on the sheet and have players type expressions into the dice roller.

* Good, because it works on any CozyVTT version.
* Bad, because it gives up precisely what 1.9.0 adds: sheet-sized pools, face counting, and resetting modifiers all become manual typing.
* Bad, because there are no per-trait buttons, so every roll is a context switch away from the sheet.

## Architecture Diagram

<!-- Call graph: cgg --filter "prowler|paragon|dice|pool|cozyvtt|trait|edge|health|resolve", generated 2026-12-14; 0 callables (docs-only repo), diagram hand-authored. -->

```mermaid
graph TD
    subgraph Before the roll
        DM["dice_mod (number)<br/>afterRoll: reset"]
        DF["difficulty (number, 0-7)<br/>blank = contested roll"]
    end
    subgraph Trait tables
        AB["abilities (fixed, 6 rows)"]
        TA["talents (fixed, 12 rows)"]
        PW["powers (free)"]
        GE["gear (free)"]
    end
    subgraph Worked out
        PC1["pool = rating + dice_mod"]
        PC2["pool = rank + dice_mod"]
        ED["edge = perception + max(agility, intellect)"]
        HL["health (resource)<br/>max = better of the two averages"]
    end
    subgraph Rolls
        RR["rowRoll: {pool}d6=2,4,6x2<br/>target: difficulty"]
    end
    AB --> PC1
    TA --> PC1
    DM --> PC1
    PW --> PC2
    DM --> PC2
    PC1 --> RR
    PC2 --> RR
    GE -- "{dice}d6=2,4,6x2" --> RR
    DF --> RR
    ED --> INI["table.initiative: field edge"]
    HL --> HP["table.hitPoints: health"]
```

## More Information

* CozyVTT: https://github.com/CheekyChinchilla/CozyVTT — the package format guide is `docs/GAME_SYSTEM_PACKAGES.md` at tag `v1.9.0-rc.1`; the pool example package is `Examples/game_system_package_dice_pool.json` (Kettle & Crumb) on the `dev` branch.
* Release candidate announcement: https://github.com/CheekyChinchilla/CozyVTT/issues/125#issuecomment-7691596308 — the RC's counting example (`2, 4, 5, 6, 1, 1, 3, 5, 6, 2` coming to 7) is P&P's own scoring.
* Rules source: Prowlers & Paragons Ultimate Edition (LakeSide Games), core book and Quickstart, as cited above; the Quickstart's sample heroes (pp. 29–35) supplied the preset.
* Sibling systems to follow: Forge in the Dark and Wicked Ones, each with its own ADR in this repo; packages live under `packages/` one file per system.
* Testing setup: a throwaway instance per the RC announcement — `docker compose` with `COZYVTT_IMAGE_TAG=1.9.0-rc.1`, import via the Admin Panel's Game Systems tab, and use Preview before installing.

## Clarification Log

Grilled per `shared-patterns.md § "Grill-First Interrogation Pattern"` before drafting.

**Round 1 — structure**

1. Scope: this ADR covers Prowlers & Paragons only; Forge in the Dark and Wicked Ones get their own ADRs. → *P&P only*
2. Repo layout: packages live under `packages/`, one JSON per system. → *packages/ directory*
3. Traits layout: Abilities and Talents as two fixed tables with computed Pool columns. → *Two fixed tables*
4. Per-roll modifiers: one "Dice modifier" number field with `afterRoll` reset; Pool = rating + modifier. → *Single modifier field*
5. Thresholds: a sheet-level "Threshold" field (0–7) used as the roll target; blank means contested. → *Threshold field as target*

**Round 2 — combat and resources**

6. Initiative: `table.initiative` as a field on the computed Edge. → *Field: computed Edge*
7. Resolve and Hero Points: Resolve as a resource whose maximum the player types, Hero Points as a number field; presets `blank` and `citizen_soldier`. → *Resource + presets*
8. Powers: a free table with a Source select and a roll button per power. → *Free table*
9. Conditions: the minimal set confirmed from the rules (Stunned, Blinded, Ensnared, Dazzled, Surprised, Dying, Stable). → *Minimal book set*
10. Creatures: a full creatures block — minions with Threat and a computed group-size bonus, foes and villains with Edge, Health, Abilities, Talents, Powers. → *Full creatures block*

**Round 3 — licensing and tooling**

11. Licence: CC BY-NC 4.0, notice crediting LakeSide Games; no individual author names in the package or repo. → *CC BY-NC 4.0, LakeSide Games credited*
12. Call graph: opted in; cgg found no callables (docs-only repo), so the Architecture Diagram is hand-authored. → *Yes; hand-authored fallback*