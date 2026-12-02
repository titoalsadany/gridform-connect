Historical milestone document. Current status and supported claims: [Phase 4 acceptance board](phase4-review.md), [Project overview](project-overview.html), and [Research & Evidence](research-evidence.html). Earlier screen names, study numbers and test counts are not current release acceptance.

# GRIDFORM Connect — execution roadmap

11 November 2026 · Milestones are evidence gates, not promises tied to dates.

## Team and ownership

| Owner | Responsibility | Closure evidence |
|---|---|---|
| Lead orchestrator | Scope, integration, final verification and delivery | Packaged project with accurate status |
| Research agent | German workflow, competitors, employer evidence | `research.md` with primary-source links and novelty caveats |
| Engine agent | Python model, scenario assessment, CLI and examples | Runnable package and real calculated outputs |
| Validation agent | Independent tests, failure review and skill applicability | Executed test evidence and `validation.md` |
| Product planning agent | Product contract, roadmap and usage documentation | Spec and README aligned to actual package |

The uploaded orchestration guidance is adapted to the available native agent tools: the `rig` runtime is absent. Independent review occurs at the engine milestone. No repository publication, external deployment or utility contact is implied by this task.

## Phase 0 — product research and decision

**Outcome:** choose a useful workflow and a defensible portfolio contribution.

- Compare established connection checking, assumption-sensitive assessment and field data capture.
- Verify German domain sources and distinguish closed role evidence from current vacancies.
- Record that commercial tools already cover automation and data-quality prioritization.
- Select baseline/proposed evidence plus explicit bounded sensitivity as the narrow build.

**Exit:** a written product contract, known user, supported model boundary and measurable validation plan. Practitioner validation remains a future research activity; desk research cannot replace it.

## Phase 1 — calculation foundation, current build

**Outcome:** a local command can evaluate one PV/EV request on a fresh synthetic LV model and write inspectable JSON.

Sequence:

1. Define typed request, limits and load-sampling schema; reject nonfinite inputs and unsupported buses.
2. Create a named, versioned five-house network with transformer and explicit equipment parameters.
3. Implement baseline/proposed studies under documented demand and generation conditions.
4. Add finite load-multiplier sampling and honest aggregate status.
5. Preserve case data, input identity, solver metadata and model limitations.
6. Run independent analytic/conservation tests and meaningful invalid-input/failure tests.
7. Exercise CLI examples, inspect serialized results, and package reproducible setup instructions.

**Exit gate:** real solver runs; no accumulated requests; no silent pass after failure; clear units and parameter bounds; independent small-case evidence; repeatable outputs; saved examples. See `validation.md` for actual results, rather than interpreting this checklist as completed tests.

**Explicit exclusions:** web app, general network import, live operator integration, official connection approval, PDF reports, phase imbalance, protection studies and AI recommendations.

## Phase 2 — trustworthy engineering service

Estimated student effort: 25–40 focused hours after Phase 1 verification.

- Add FastAPI around the same validated assessment function; avoid a second calculation implementation.
- Define request/result versioning, structured error codes and bounded job sizes.
- Add one supported public benchmark network, with attribution and license review.
- Add model preflight checks appropriate to that import format: IDs, units, missing ratings, connectivity and voltage levels.
- Store immutable input/result snapshots in SQLite or versioned files.
- Add API integration tests including invalid requests, solver failures and stale input identities.

**Exit:** a clean environment can submit a saved request, retrieve its result and reproduce the result with the documented package. Every included model has a declared origin and supported equipment scope.

## Phase 3 — assessment workspace

Estimated effort: 35–55 hours, including usability revisions.

- Design the single-line view, request panel and synchronized evidence inspector.
- Connect all displayed values to API results.
- Implement baseline/proposed/difference views and evaluated-case sensitivity chart.
- Implement stale-result, failure, loading and empty states before optional motion.
- Add accessible keyboard workflows and locale-aware display without ambiguous input parsing.
- Test one full task with students and obtain one engineering review where possible.

**Exit:** a new tester completes the standard assessment and identifies the controlling case without instruction. Task observations and unresolved issues are documented. Screen results can be traced to saved backend evidence.

## Phase 4 — review handoff and alternatives

Estimated effort: 25–45 hours.

- Add alternative existing-bus selection and explicitly specified parameter alternatives, all recalculated through the same engine.
- Export a report containing assumptions, limits, baseline and proposed results, failures, open questions, model identity and software versions.
- Add structured review notes without changing historical results.
- Map a small, useful subset of the current VDE FNN request data set; document unsupported fields and version.
- Perform the counterbalanced manual-versus-product workflow experiment from the product specification.

**Exit:** a reviewer reconstructs the assessment from its export; report totals match the saved result; measured workflow evidence is reported with sample size and limitations.

## Phase 5 — choose one advanced engineering extension

Choose only after the initial workflow is useful and verified.

| Option | Prerequisite | Evidence required |
|---|---|---|
| Unbalanced three-phase studies | Sequence parameters, phase assignments and explicit neutral/model assumptions | Matched analytic/reference cases and independently checked scope |
| Multi-input sensitivity and next-information ranking | Plausible bounded inputs, interaction strategy, defined ranking objective | Cases where ranking changes appropriately; practitioner review |
| Time-series studies | Licensed profiles, aggregation semantics and scenario management | Energy consistency, timestamp handling and benchmark checks |
| Cross-solver comparison | Matched models and conventions | Documented differences and justified tolerances |

A 3D view is a separate presentation enhancement after the technical task is complete. An AI assistant, if added, may retrieve cited results and explain scope; it cannot silently modify engineering assumptions or issue approval.

## Job-application deliverables

Start using the project in applications once Phase 1 is verified, describing it accurately as an engineering engine under development. Upgrade the evidence as later phases ship.

1. A readable source package with quick-start instructions.
2. One saved PV and one EV assessment with engineering commentary.
3. A validation ledger distinguishing analytic, regression and practitioner evidence.
4. A concise architecture and assumptions page.
5. Later: a live UI demo, short walkthrough and task-based usability evidence.

For interviews, prepare to derive the small-case test, explain why an existing baseline violation matters, show how the request remains immutable, and explain why finite samples do not prove all operating conditions safe.

## Status handling

At this handoff, the Phase 1 CLI foundation is implemented and its 39-test suite passes. Saved EV, PV and mixed examples run through the public CLI. Research, specification, roadmap and usage instructions are included. The validation record carries the executed evidence and remaining limits. Phases 2–5 are planned work; no time saving, deployment, practitioner endorsement or formal compliance is claimed.

Approximate later effort totals are planning estimates, not a committed schedule. At 10–15 hours per week, university demands, feedback and engineering issues can substantially change calendar duration. The next phase begins when the preceding exit gate is satisfied, not when a calendar week expires.

## Phase 2 delivery update

The local API, immutable SQLite study snapshots, public four-bus library example, actual model hashes and replay comparisons are implemented. The initial Phase 3 workspace slice is also implemented and browser-tested: request controls, schematic selection, baseline/proposed tables, stale results, history, export and reproduction. See `validation-phase2.md`. The larger benchmark, independent second-solver comparison, broader usability work, richer imports, reports and deployment remain planned.
