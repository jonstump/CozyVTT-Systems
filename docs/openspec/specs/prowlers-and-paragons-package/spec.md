---
status: draft
date: 2026-12-14
implements: [ADR-0001]
---

# SPEC-0001: Prowlers & Paragons Package

## Graph Edges

- **Implements:** [ADR-0001](../../../adrs/ADR-0001-prowlers-and-paragons-dice-pools.md) — the pool-native package design for Prowlers & Paragons on CozyVTT 1.9.0's dice-pool format

## Overview

This spec formalizes the CozyVTT game system package for Prowlers & Paragons Ultimate Edition (P&P): what the package file must contain, how its rolls and derived numbers behave at the table, how it is validated offline, tested against the release candidate, and versioned. See ADR-0001 for the decision and its rationale. The package format itself is documented in CozyVTT's `docs/GAME_SYSTEM_PACKAGES.md` at tag `v1.9.0-rc.1`; the rules source is Prowlers & Paragons Ultimate Edition (LakeSide Games), core book and Quickstart, as cited in ADR-0001.

## Requirements

### Requirement: Package File and Identity

The package MUST live at `packages/prowlers-and-paragons.json` as a single UTF-8 JSON object no larger than 1 MB. It MUST declare `cozyVttPackage: 1`, package id `prowlers-and-paragons`, name "Prowlers & Paragons", a semver `version` starting at `1.0.0`, `authors`, a `licence` object, a `description`, and `tint: "red"`. The licence MUST be named `CC BY-NC 4.0`, and its notice MUST credit LakeSide Games, state that Prowlers & Paragons and related marks are trademarks of LakeSide Games, Inc., and state that the administrator installing the package is responsible for having the right to use it on their CozyVTT instance. No individual author names MAY appear in the package or the repository. The description MUST end with a note that the package needs CozyVTT 1.9.0 or later.

#### Scenario: Import preview accepts the package

- **WHEN** an administrator imports the package file through CozyVTT's Admin Panel Game Systems tab
- **THEN** Preview lists the findings for the file and the install proceeds without format refusals

#### Scenario: Licence shows while the package is enabled

- **WHEN** a signed-in user opens About CozyVTT while the package is enabled
- **THEN** the licence name CC BY-NC 4.0 and its notice are shown as plain text with line breaks kept

### Requirement: Identity and Narrative Sections

The sheet's `nameField` MUST be a `name` text field. The sheet MUST provide: `real_name` (text); `motivation` (select with the book's twelve motivations — Adventure, Altruism, Career, Devotion, Idealism, Justice, Knowledge, Nature, Redemption, Responsibility, Trouble, Virtue); `quote` (text); `perks`, `flaws`, `connections`, and `details` (lists); `origin` (longtext); and `gm_notes` (longtext marked `gmOnly`).

#### Scenario: A new character is created

- **WHEN** a player creates a character on the package with no preset chosen
- **THEN** the sheet shows the identity, narrative, and GM-notes sections, and the character can be saved with a name

#### Scenario: GM notes stay with the GM

- **WHEN** a player who does not own the character opens the sheet
- **THEN** the GM's notes section is not shown to that player

### Requirement: Challenge Roll Pools

The sheet MUST provide an `abilities` table with fixed rows `agility`, `intellect`, `might`, `perception`, `toughness`, and `willpower`, and a `talents` table with fixed rows `academics`, `charm`, `command`, `covert`, `investigation`, `medicine`, `professional`, `science`, `streetwise`, `survival`, `technology`, and `vehicles`. Each table MUST have a `trait` label column, a `rating` number column (min 0, max 30), and a `pool` computed column with formula `rating + dice_mod`. Each table's `rowRoll` MUST be `{ "dice": "{pool}d6=2,4,6x2", "target": "difficulty" }`, so a roll counts one success for every die showing 2 or 4 and two successes for every die showing 6.

#### Scenario: An Ability is rolled

- **WHEN** a player presses the roll button on the Might row with Might at 12 and a dice modifier of 0
- **THEN** the roll is `12d6=2,4,6x2` and its total is the success count: one per die showing 2 or 4, two per die showing 6

#### Scenario: An empty pool rolls nothing

- **WHEN** a player presses the roll button on a row whose rating is 0 and whose dice modifier is 0
- **THEN** the roll shows no dice and a total of 0

### Requirement: Per-Roll Dice Modifier

The sheet MUST provide a `dice_mod` number field labelled "Dice modifier" with min −8, max 16, default 0, and `"afterRoll": "reset"`. Every roll that reads the field — directly or through the `pool` computed column — MUST set it back to its default once the roll is in the dice log.

#### Scenario: A bonus does not leak into the next roll

- **WHEN** a player sets the Dice modifier to 2 and presses a roll button
- **THEN** the roll's pool includes the 2 extra dice, and after the roll the field shows 0 again

### Requirement: Thresholds

The sheet MUST provide a `difficulty` number field labelled "Threshold" with min 0, max 7, and no default. It MUST be the `target` of every challenge roll on the sheet — abilities, talents, powers, and gear rows alike.

#### Scenario: A static threshold is shown

- **WHEN** a player sets the Threshold to 2 and presses a roll button
- **THEN** the dice log names the roll with its target, such as "Might - target: 2"

#### Scenario: An opposed roll shows no target

- **WHEN** the Threshold field is left empty and a roll button is pressed
- **THEN** the roll is named without a target

### Requirement: Derived Characteristics

The sheet MUST provide an `edge` computed field with formula `abilities.perception.rating + max(abilities.agility.rating, abilities.intellect.rating)`, and a `health` resource section labelled "Health" with max formula `max(floor((abilities.toughness.rating + abilities.might.rating) / 2), floor((abilities.toughness.rating + abilities.willpower.rating) / 2))` and `belowZero: true`. `table.hitPoints` MUST name `health`, and `table.initiative` MUST be `{ "kind": "field", "field": "edge" }`.

#### Scenario: The sample hero's derived numbers match the book

- **WHEN** a character is made from the citizen_soldier preset
- **THEN** Edge shows 12 and Health shows 12, matching the printed sheet

#### Scenario: Health goes negative

- **WHEN** damage takes a character's Health below 0
- **THEN** the Health resource keeps counting below 0, as the Fatal Damage rules allow

### Requirement: Powers and Gear Tables

The sheet MUST provide a `powers` table with free rows and columns `power` (text), `source` (select with options Innate, Magic, Psychic, Super, Tech, Trained), `rank` (number, min 0, max 30), `notes` (text), and `pool` (computed, formula `rank + dice_mod`), with `rowRoll` `{ "dice": "{pool}d6=2,4,6x2", "target": "difficulty" }`. It MUST also provide a `gear` table with free rows and columns `item` (text), `dice` (number, min 0, max 30), and `notes` (text), with `rowRoll` `{ "dice": "{dice}d6=2,4,6x2", "target": "difficulty" }`.

#### Scenario: A power is rolled

- **WHEN** a player adds a power row with rank 10 and presses its roll button with a dice modifier of 0
- **THEN** the roll is `10d6=2,4,6x2` and its total is the success count

#### Scenario: Gear rolls its own dice

- **WHEN** a player adds a gear row with dice 6 and presses its roll button
- **THEN** the roll is `6d6=2,4,6x2`

### Requirement: Resolve and Hero Points

The sheet MUST provide a `resolve` resource field with no maximum formula, so the player types the maximum, starting full, and a `hero_points` number field with min 0 and max 9999.

#### Scenario: Resolve starts at the typed maximum

- **WHEN** a player types 3 as a character's Resolve maximum
- **THEN** the character's Resolve starts the issue at 3 and counts down as Resolve is spent

### Requirement: Presets

The package MUST ship two presets: `blank`, holding no values, and `citizen_soldier`, holding the Quickstart's sample hero — Agility 6, Intellect 6, Might 12, Perception 6, Toughness 12, Willpower 9; the twelve Talents at their printed ranks; powers Armor 12, Regeneration 12, and Leadership 9; Resolve maximum 3; 125 Hero Points; Motivation Idealism; and the Flaws Enemy (Doctor Berlin), Quirk (Old Fashioned), and Secret Identity.

#### Scenario: A character is made from the sample preset

- **WHEN** a player creates a character from the citizen_soldier preset
- **THEN** the sheet shows the preset's trait ranks, and Edge computes to 12 and Health to 12

### Requirement: Conditions

`table.conditions` MUST list Stunned (ST), Blinded (BL), Ensnared (EN), Dazzled (DZ), Surprised (SU), Dying (DY), and Stable (SB).

#### Scenario: Conditions are offered at the token

- **WHEN** a GM opens the token editor for a character in a campaign on the package
- **THEN** the seven condition names are offered, and a token's badge shows the condition's abbreviation

### Requirement: Creature Stat Blocks

The package MUST provide a `creatures` block. It MUST include a `combat_stats` group with the six Abilities as number fields (min 0, max 30, default 2) and an `edge` computed field with formula `perception + max(agility, intellect)`; a `talents` group with the twelve Talents as number fields defaulting to 2; a `minions` group with `threat` (number, default 3), `group_size` (number, min 1, max 12, default 1), and `group_bonus` (computed, formula `if(group_size <= 2, 2, if(group_size <= 5, 4, if(group_size <= 8, 6, 8)))`); a `powers` free table whose `rowRoll` is `{ "dice": "{rank}d6=2,4,6x2" }`; a `gear` free table whose `rowRoll` is `{ "dice": "{dice}d6=2,4,6x2" }`; `hitPoints` labelled "Health" with max formula `max(floor((toughness + might) / 2), floor((toughness + willpower) / 2))`; `initiative` `{ "kind": "field", "field": "edge" }`; and `texts` naming the lists `traits` titled "Perks & Flaws" and `actions` titled "Special Rules".

#### Scenario: A minion group's attack bonus is worked out

- **WHEN** a GM creates a minion creature with group size 4
- **THEN** the stat block shows a group bonus of 4

#### Scenario: A creature's Health is worked out

- **WHEN** a GM creates a foe with Toughness 8 and Might 10
- **THEN** the creature's Health maximum shows 9, the better of the two averages

### Requirement: Quick Reference

The sheet MUST provide a `quickref` longtext section holding: the threshold table (Easy 0, Average 1, Hard 2, Daunting 3, Brutal 4, Inhuman 5, Superhuman 6 or more); the net-success bands (−2 or less: Opponent; −1 to 0: Opponent with Embellishment; 1 to 2: Actor with Embellishment; 3 or more: Actor); the traditional results table (Complete Failure; Failure with Silver Lining; Success with Complication; Complete Success); the assisting bonuses (+1d for one assistant, +2d for a few, +3d for many); the minion group attack table (+2d for 1–2 minions, +4d for 3–5, +6d for 6–8, +8d for 9–12); the special-effect duration rule (half the net successes, rounded up, in pages); the recovery rule (a Hard (2) Toughness roll heals 1 Health per net success); the automatic-success rule (1 automatic success for every 2 dice not rolled); and the Resolve uses.

#### Scenario: The quick reference is on the sheet

- **WHEN** a player opens a character sheet on the package
- **THEN** the quick reference section is present with the threshold, net-success, and minion tables

### Requirement: Offline Validation

The repository MUST ship a stdlib-only Python validator under `tools/` with a `make` target that runs it. The validator MUST check the package against the documented format rules and exit non-zero when it finds problems:

- JSON that cannot be read MUST be reported with the line and column of its first mistake
- The required top-level keys (`cozyVttPackage`, `id`, `name`, `version`, `licence`, `sheet`) and the package id rules (3 to 40 lowercase letters, digits and hyphens, starting with a letter or digit; reserved names refused) MUST be checked
- The ids of sections, fields, and lookups MUST be unique across the whole package; the ids of a table's columns and fixed rows unique within that table; and a column's id MUST NOT be the id of any section, field, or lookup
- The reserved ids (`retired`, `converted`, `sections`, `id`, `constructor`, `prototype`) and the formula words (`and`, `or`, `not`) MUST be checked
- The format limits MUST be checked: at most 100 sections, 1,000 fields, 50 columns per table, 500 fixed rows, 1 to 6 rolls in a `rowRolls` list, at most 2,000 formulas of at most 500 characters each, and the creature limits (20 sections, 200 fields, 10 columns, 100 fixed rows)
- Roll syntax MUST be checked: placeholders well-formed (`{id}`, `{id.current}`, `{id.maximum}`, `{id.temporary}`), counting terms written as `>=n`, `<=n`, or `=faces` with optional `x2`, and a table carrying either `rowRoll` or `rowRolls`, not both
- `afterRoll` MUST be checked: the value `"reset"` only, on number fields only, with a default present when min is above 0 or max is below 0
- Formulas MUST be checked for self-reference through other formulas (no circles)

#### Scenario: A valid package passes

- **WHEN** the validator runs against the package as specified
- **THEN** it exits 0 and reports no findings

#### Scenario: A duplicate id is caught

- **WHEN** the package is edited so that two fields share an id, and the validator runs
- **THEN** it exits non-zero and names both locations of the collision

#### Scenario: Broken JSON is located

- **WHEN** the package file has a syntax error and the validator runs
- **THEN** it exits non-zero and reports the line and column of the first mistake

### Requirement: Error Handling Standards

All error-producing operations MUST follow structured error handling:

- Errors MUST be wrapped with contextual information at each layer boundary (e.g., "failed to read package: packages/prowlers-and-paragons.json: line 24: missing comma")
- Sentinel errors MUST be defined for domain-specific failure modes that callers need to distinguish programmatically (unreadable JSON, unknown top-level keys, limit violations)
- Silent error swallowing MUST NOT occur — every error MUST be either returned to the caller, logged with sufficient context, or explicitly handled with a documented reason for suppression
- Structured logging MUST be used for error reporting (key-value pairs, not string interpolation)

#### Scenario: Findings name their place

- **WHEN** the validator reports a finding about a field deep in the sheet
- **THEN** the finding names the section, the field, and the key it concerns, in the spirit of CozyVTT's Preview output

### Requirement: Test Notes

The repository MUST keep test notes at `docs/testing/prowlers-and-paragons.md`. They MUST record, for each testing round: the CozyVTT version tested; the instance setup; the characters and creatures made; every roll button exercised and its observed result; findings; and the feedback sent back to the CozyVTT author. The notes MUST be updated whenever the package is tested.

#### Scenario: The RC round is recorded

- **WHEN** the package is tested against CozyVTT 1.9.0-rc.1
- **THEN** the notes record the setup, every roll button exercised, and the findings sent to the author

### Requirement: Versioning and Update Path

The package's id MUST stay `prowlers-and-paragons` across versions. Every published version MUST bump the semver `version`, and each published version MUST be tagged in git as `<package-id>-v<version>`, such as `prowlers-and-paragons-v1.0.0`. Before publishing an update, the update path MUST be exercised: install the previous version on a throwaway instance, fill in a sheet and a creature, run Update with the new version, and read what Preview says moves.

#### Scenario: A published version is tagged

- **WHEN** version 1.1.0 of the package is published
- **THEN** the git tag `prowlers-and-paragons-v1.1.0` exists and points at the commit carrying the package file

#### Scenario: The update path is tested

- **WHEN** an update is prepared from version 1.0.0 to 1.1.0
- **THEN** the test notes record what Preview said moved on the throwaway instance