# Design: Prowlers & Paragons Package

## Context

CozyVTT models a game system as a single-file JSON package: the character sheet's sections and fields, worked-out values, roll buttons, and what the table needs (hit points, initiative, conditions). CozyVTT `1.9.0-rc.1` adds sheet-sized dice pools — a placeholder beside `d` rolls a pool sized by a rating, rolls can count successes (`6d6>=5`, `10d6=2,4,6x2`), number fields marked `"afterRoll": "reset"` go back to their default after a roll that used them, table columns can be `computed` from their row, and a row can carry several roll buttons. The format is documented in CozyVTT's `docs/GAME_SYSTEM_PACKAGES.md` at the `v1.9.0-rc.1` tag; the pool example package (`Examples/game_system_package_dice_pool.json`, "Kettle & Crumb", on `dev`) is the shape this design mirrors.

Prowlers & Paragons Ultimate Edition (P&P, LakeSide Games) is a superhero RPG in which every roll is a pool of six-sided dice equal to a Trait's rank: each 2 and 4 scores one success and each 6 scores two. Traits are six Abilities, twelve Talents, and Powers with a Source. Edge = Perception + the greater of Agility or Intellect; Health = the better of avg(Toughness, Might) and avg(Toughness, Willpower), and can go negative under the Fatal Damage track. Resolve resets every issue and buys extra dice one-for-one. Minions have only Threat and act in groups with size-based attack bonuses; foes and villains have full stat blocks.

This spec implements [ADR-0001](../../../adrs/ADR-0001-prowlers-and-paragons-dice-pools.md), which chose the pool-native architecture and settled the sheet's shape. The repository tracks the CozyVTT packages under development: `packages/` holds one JSON per system, `docs/adrs/` the decisions, `docs/openspec/specs/` the paired spec/design artifacts, `docs/testing/` the per-system test notes, and `tools/` the offline validator.

## Goals / Non-Goals

### Goals

- One button per P&P roll — Ability, Talent, Power, gear — with the success count as the roll's total.
- Derived numbers worked out by the sheet: each row's effective pool, Edge, and Health.
- Per-roll modifiers (assist, Resolve spent, situational, multiple-action penalties) that apply and return to baseline automatically.
- P&P-shaped creature stat blocks: Threat minions with group bonuses, Edge/Health foes and villains.
- Offline validation of the package JSON before it ever touches a CozyVTT instance.
- A feedback loop with the CozyVTT RC author, captured in per-system test notes.
- Recoverable versioning: every published version tagged and kept in git history.

### Non-Goals

- Forge in the Dark and Wicked Ones packages — their own ADRs and specs.
- CozyVTT server-side features or renderer changes; the package rides CozyVTT's existing sheet, dice log, and creature editors.
- Transcribing the full rulebook (power lists, gear tables, villain stat blocks); that is narrative content players and GMs type in.
- Automated testing against a live CozyVTT instance; testing happens on a manual throwaway instance.

## Decisions

### Pool-native sheet architecture

**Choice**: Abilities and Talents as two fixed-row tables, each with a `rating` number column and a `pool` computed column (`rating + dice_mod`), and a `rowRoll` of `{pool}d6=2,4,6x2` with `difficulty` as target.
**Rationale**: P&P rolls are pools by construction, and this mirrors the Kettle & Crumb example almost exactly, so the design exercises proven format ground. Tables keep the dense sheet compact — 6 and 12 fixed rows instead of 18 scattered fields — and the computed Pool column shows the player the effective dice count they are about to roll.
**Alternatives considered**:
- Field-native (one number field per Trait): terser formulas, but far more vertical space and no natural home for a per-trait worked-out pool.
- Text-first (dice kept as text, typed into the roller): works on any CozyVTT version but gives up exactly what 1.9.0 adds.

### Single resetting dice-modifier field

**Choice**: one `dice_mod` number field (min −8, max 16, default 0) with `"afterRoll": "reset"`; every pool is `rating + dice_mod`.
**Rationale**: P&P's per-roll modifiers (assist +1d..+3d, Resolve spent 1:1, GM ±4d, multiple actions −2d, charge/team/all-out +2d) all land in the same box before the roll, and `afterRoll` returns it to 0 afterwards so bonuses never leak into the next roll. One box beats three at the table.
**Alternatives considered**:
- Separate Assist / Resolve spent / Situation fields summed by the computed column: maps 1:1 to the book's categories but adds boxes without adding information.

### Threshold field as roll target

**Choice**: a sheet-level `difficulty` number field (0–7, no default) used as the `target` of every challenge roll.
**Rationale**: static thresholds (Easy 0 … Superhuman 6+) are set per roll, and the dice log then names the roll with its target ("Might - target: 2"). Left blank for opposed rolls, where CozyVTT shows no target and the table adjudicates — which is how the game already works.
**Alternatives considered**:
- No target at all: loses the difficulty reminder in the dice log.

### Derived characteristics as a computed field and a resource max

**Choice**: `edge` as a computed field reading the ability table's cells; `health` as a resource section whose `max` formula takes the better of the two Toughness averages, with `belowZero: true`; `table.initiative` as a field on `edge`; `table.hitPoints` naming `health`.
**Rationale**: Edge and Health are pure functions of the trait ratings, so the sheet should do the arithmetic. `belowZero` matches the Fatal Damage track (death at −full Health). Field initiative settles turn order by Edge without a roll; the random variant (roll Edge, use successes as effective Edge) stays table practice in the quick reference.
**Alternatives considered**:
- Roll-based initiative: matches the random variant but not the default Edge order.

### Presets blank and citizen_soldier

**Choice**: two presets — `blank` (defaults only) and `citizen_soldier` (the Quickstart's sample hero, whose printed Edge 12 and Health 12 double as a check on the computed formulas).
**Rationale**: a named sample hero gives new campaigns a ready-to-roll character and gives the package a self-test: if Edge and Health compute to the printed values, the formulas are right.
**Alternatives considered**:
- More sample heroes (the Quickstart has four): deferred; the other heroes can be presets in a later version.

### Creatures block shaped like P&P

**Choice**: a `creatures` block with a `combat_stats` group (six Abilities, default 2, plus computed `edge`), a `talents` group (default 2), a `minions` group (`threat`, `group_size`, computed `group_bonus` via an if-chain), free `powers` and `gear` tables, `hitPoints` labelled "Health" with a max formula, field initiative on `edge`, and `texts` for Perks & Flaws and Special Rules.
**Rationale**: minions are not shaped like 5E creatures (no AC, no six scores — just Threat and group size), and foes/villains carry Edge and Health. The group bonus is a pure function of group size, so the sheet computes it.
**Alternatives considered**:
- No creatures block: creatures would fall back to the 5E-shaped default stat block, which fits neither minions nor P&P foes.

### Stdlib-only Python validator with a make target

**Choice**: `tools/` holds a stdlib-only Python validator; `make validate` runs it over the packages.
**Rationale**: CozyVTT's Preview is the only other format check and it lives inside a throwaway instance — catching a duplicate id or a bad roll string offline is cheaper. Stdlib-only keeps the repo dependency-free.
**Alternatives considered**:
- JSON only: Preview becomes the first line of defence, at the cost of instance round-trips.
- Full JSON Schema validation: a schema would drift from CozyVTT's documented rules; the guide's rule families are the contract, so the validator checks those directly.

### Prefixed version tags

**Choice**: each published package version is tagged `<package-id>-v<version>` (e.g., `prowlers-and-paragons-v1.0.0`).
**Rationale**: CozyVTT's Restore version goes back only one version, so the file of every published version must stay recoverable; prefixed tags stay unambiguous once several systems share the repo.
**Alternatives considered**:
- Bare `v1.0.0` tags: ambiguous across systems.
- No tags: versions live only in history and the version field.

## Architecture

```mermaid
graph LR
    subgraph Repo
        ADR["docs/adrs/ADR-0001"]
        SPEC["docs/openspec/specs/prowlers-and-paragons-package"]
        PKG["packages/prowlers-and-paragons.json"]
        VAL["tools/ validator (make validate)"]
        NOTES["docs/testing/prowlers-and-paragons.md"]
    end
    subgraph "Throwaway CozyVTT instance (COZYVTT_IMAGE_TAG=1.9.0-rc.1)"
        PREV["Admin Panel: Preview"]
        SHEET["Character sheet"]
        LOG["Dice log"]
        CRE["Creature stat blocks"]
    end
    ADR --> SPEC
    SPEC --> PKG
    VAL --> PKG
    PKG --> PREV
    PREV --> SHEET
    SHEET --> LOG
    PKG --> CRE
    SHEET -.-> NOTES
    CRE -.-> NOTES
```

Inside the sheet, the data flow the requirements pin down is:

```mermaid
graph TD
    DM["dice_mod (number)<br/>afterRoll: reset"]
    DF["difficulty (number, 0-7)<br/>blank = contested roll"]
    AB["abilities (fixed, 6 rows)"]
    TA["talents (fixed, 12 rows)"]
    PW["powers (free)"]
    GE["gear (free)"]
    PC1["pool = rating + dice_mod"]
    PC2["pool = rank + dice_mod"]
    ED["edge = perception + max(agility, intellect)"]
    HL["health (resource)<br/>max = better of the two averages"]
    RR["rowRoll: {pool}d6=2,4,6x2<br/>target: difficulty"]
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

## Risks / Trade-offs

- **1.9.0 semantics may change before stable** — the RC author is not confident the pools are exactly right → hold version 1.0.0 until the package is retested against the stable release, and record any deltas in the test notes.
- **Ids are forever once sheets exist** → ids were chosen up front in ADR-0001; labels carry presentation, ids carry storage, and renames after publishing move values off every sheet.
- **Validator drift from CozyVTT's format rules** → the check families are pinned to the guide's sections; re-compare them whenever CozyVTT documents format changes.
- **Opposed rolls show no target** → the quick reference states the net-success bands, and CozyVTT shows the target and does not judge the roll by design.
- **1.8.x refuses the package** → throwaway instances run `COZYVTT_IMAGE_TAG=1.9.0-rc.1`, and the package description states the 1.9.0 requirement.

## Migration Plan

Greenfield for the package itself; the rollout path is:

1. Author `packages/prowlers-and-paragons.json` against the RC and pass `make validate`.
2. Import into a throwaway instance on `1.9.0-rc.1`; make a character from `citizen_soldier` and a minion and a foe; press every roll button; record results in `docs/testing/prowlers-and-paragons.md`.
3. Send the findings to the CozyVTT author; adjust the package and re-validate.
4. When CozyVTT 1.9.0 stable ships, retest on it; if pool semantics changed, adjust and note the delta.
5. Publish: bump nothing if still 1.0.0, tag `prowlers-and-paragons-v1.0.0`. Rollback for a later version is CozyVTT's Restore version (one step back) plus the tagged file in git.

## Open Questions

- Will CozyVTT 1.9.0 stable change pool semantics from the RC? The author: "I'm not confident I got pools exactly right."
- Will exploding dice arrive in the roller (Defining Moments, team attacks)? Until then they stay table practice in the quick reference.
- Is the minimal conditions set complete against the core book's full conditions list?
- Should later versions ship more hero presets (the Quickstart's other sample heroes)?

## Clarification Log

Grilled per `shared-patterns.md § "Grill-First Interrogation Pattern"` before drafting; ADR-0001's clarification log covers the package-design rounds.

1. Validation tooling → *Validator script*: stdlib-only Python under `tools/` with a make target.
2. Test notes → *Test notes file*: `docs/testing/prowlers-and-paragons.md` per testing round, doubling as feedback to the CozyVTT author.
3. Version tags → *Prefixed tags*: `<package-id>-v<version>`, e.g. `prowlers-and-paragons-v1.0.0`.
4. Call graph → *No*: the repo has no source code for cgg to analyze yet, so spec.md carries no `## Implementation` section.
5. Frontmatter edges → qmd pre-search found ADR-0001 (score 0.93); the spec declares `implements: [ADR-0001]`, mirrored in Graph Edges.