# cozyvtt-systems

Tracks game system packages for [CozyVTT](https://github.com/CheekyChinchilla/CozyVTT) — the systems Jonathan wants to add:

- **Forge in the Dark**
- **Wicked Ones**
- **Prowlers & Paragons**

Testing is done against the CozyVTT `1.9.0-rc.1` release candidate, which adds dice-pool support to game system packages ([announcement](https://github.com/CheekyChinchilla/CozyVTT/issues/125#issuecomment-7691596308)). Key RC features:

- Pool size from the sheet: `{rating}d6kh1` rolls as many dice as the sheet says
- Empty pool: `"zeroPool": "2d6kl1"` beside `dice` rolls when the pool comes to 0
- Counting successes: `6d6>=5` / `6d6<=2` for a plain threshold, `10d6=2,4,6x2` for face lists (a 6 counts twice)
- Extra dice for one roll: a number field marked `"afterRoll": "reset"` goes back to 0 after a roll that used it
- Tables: columns can be computed from other columns on their row; a row can have several roll buttons

Reference material:

- Example pool-game package: `Examples/game_system_package_dice_pool.json` on the `dev` branch
- Author guide at the candidate: `docs/GAME_SYSTEM_PACKAGES.md` (see "A pool read by its highest die", "A pool that counts some faces", "A number that goes back after a roll")
- A package written for 1.9.0 is refused by 1.8.x; test the RC in a throwaway instance (set `COZYVTT_IMAGE_TAG=1.9.0-rc.1` in `.env`, import the package via the Admin Panel's Game Systems tab)

## Architecture Context

This project uses the [SDD plugin](https://github.com/joestump/claude-plugin-sdd) for architecture governance.

- Architecture Decision Records are in `docs/adrs/`
- Specifications are in `docs/openspec/specs/`
- Product Requirements Documents are in `docs/prds/`

### qmd Dependency

Starting with SDD plugin v5.0.0, [qmd](https://github.com/tobi/qmd) is a hard dependency — `/sdd:init` enforces qmd presence at setup, and every qmd-aware consumer skill (`/sdd:prime`, `/sdd:check`, `/sdd:audit`, `/sdd:discover`, `/sdd:adr`, `/sdd:spec`, `/sdd:plan`, `/sdd:work`, `/sdd:review`) MAY assume qmd is installed and MUST NOT include conditional fallback paths. If a skill needs to handle "qmd installed but this repo not yet indexed", it routes to `/sdd:index` rather than silently degrading. This invariant lets every skill be designed for hybrid retrieval rather than around its absence.

### SDD Skills

| Skill | Purpose |
|-------|---------|
| `/sdd:prd` | Create a Product Requirements Document (PRD) for a client-facing capability |
| `/sdd:adr` | Create a new Architecture Decision Record (ADR) using MADR format |
| `/sdd:spec` | Create a specification with requirements, scenarios, and design rationale |
| `/sdd:list` | List all PRDs, architecture decisions, and specs with their status |
| `/sdd:status` | Change the status of a PRD, ADR, or spec (e.g., proposed to accepted, draft to… |
| `/sdd:docs` | Generate a documentation site from your ADRs and specs |
| `/sdd:init` | Set up CLAUDE.md with SDD plugin references for architecture-aware sessions |
| `/sdd:prime` | Load ADR and spec context into the session for architecture-aware responses |
| `/sdd:check` | Quick-check code against ADRs and specs for drift |
| `/sdd:audit` | Comprehensive audit of design artifact alignment across the project |
| `/sdd:discover` | Discover implicit architectural decisions and spec-worthy subsystems in an… |
| `/sdd:plan` | Break an existing spec into trackable issues in your issue tracker |
| `/sdd:organize` | Retroactively group existing issues into tracker-native projects |
| `/sdd:enrich` | Retroactively add branch naming and PR convention sections to existing issue… |
| `/sdd:triage` | Triage and size tracker issues — give every open issue a verdict (OK, STALE,… |
| `/sdd:work` | Pick up tracker issues and implement them in parallel using git worktrees |
| `/sdd:review` | Review and merge PRs produced by the work skill using reviewer-responder agent… |
| `/sdd:graph` | Build and query the SDD artifact graph |
| `/sdd:index` | Index a repository's ADRs, OpenSpec specs, and source code into qmd collections… |
| `/sdd:report-friction` | File a feedback issue against the SDD plugin (joestump/claude-plugin-sdd) when… |
| `/sdd:respond` | Respond to review feedback on a PR — gather review comments, requested changes,… |
| `/sdd:search` | Unified semantic exploration skill combining qmd hybrid retrieval with cgg call… |

Run `/sdd:prime [topic]` at the start of a session to load relevant ADRs and specs into context.

### Governing Comments

When implementing code governed by ADRs or specs, leave comments referencing the governing artifacts:

```
// Governing: ADR-0001 (chose JWT over sessions), SPEC-0003 REQ "Token Validation"
```

These comments help future sessions (and `/sdd:check`) trace implementation back to decisions.

### Workflow

1. **Capture intent** (optional, client-facing capabilities only): `/sdd:prd` — interrogate the request grill-first and produce a client-ready PRD for sign-off. Pure engineering decisions skip this step, and the absence of a PRD is never a finding
2. **Decide**: `/sdd:adr` — record the architectural decision
3. **Specify**: `/sdd:spec` — formalize requirements with RFC 2119 language
4. **Plan**: `/sdd:plan` — break the spec into trackable issues in your tracker
5. **Enrich**: `/sdd:organize` and `/sdd:enrich` — add projects and branch conventions
6. **Build**: `/sdd:work` — pick up issues and implement in parallel using git worktrees
7. **Review**: `/sdd:review` — review and merge PRs with spec-aware code review
8. **Validate**: `/sdd:check` and `/sdd:audit` to catch drift

### Session Coordination

When orchestrating multiple SDD plugin skills in a single session (e.g., running `/sdd:work` on several issues), use `TeamCreate` to coordinate agents. Do not spawn ad-hoc background agents for work that requires coordination — `SendMessage` only works within a Team, and isolated agents cannot see sibling file claims or type creations.

### SDD Configuration

#### Tracker
- **Type**: github
- **Owner**: jonstump
- **Repo**: CozyVTT-Systems

#### Branch Conventions
- **Enabled**: true
- **Prefix**: feature
- **Epic Prefix**: epic
- **Slug Max Length**: 50

#### PR Conventions
- **Enabled**: true
- **Close Keyword**: Closes
- **Ref Keyword**: Part of
- **Include Spec Reference**: true

#### Review
- **Max Pairs**: 2
- **Merge Strategy**: squash
- **Auto Cleanup**: false

#### Worktrees
- **Base Dir**: .claude/worktrees/
- **Max Agents**: 3
- **Auto Cleanup**: false
- **PR Mode**: ready

#### Projects
- **Default Mode**: per-epic
- **Views**: All Work, Board, Roadmap
- **Columns**: Todo, In Progress, In Review, Done
- **Iteration Weeks**: 2

#### Sizing
- **Enabled**: true
- **S**: an older Haiku
- **M**: Opus 4.6 Max
- **L**: Sonnet 5
- **XL**: Opus 5 / Fable 5