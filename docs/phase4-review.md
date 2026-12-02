# Phase 4 reconciliation and acceptance board

Reviewed 2 December 2026 against the source in this candidate and the newly
uploaded documents. The intended direction remains: baseline diagnosis → saved
repairs → requests → joint alternatives → versioned evidence and export.

## What the uploads contribute

| Material | Use in this release | Treatment |
| --- | --- | --- |
| phase3.md, phase4.md | Saved-state semantics, evidence and acceptance gates | Retained as scope; newer implementation notes supersede early checkpoints |
| product-spec.md | Preliminary decision support, explicit assumptions, baseline/proposed comparison | Core product direction; historical feature tables are not current status |
| research.md and both HTML pages | Separate explanation and evidence pages, violet design | Rebuilt with a reproducible generator; integrated into Evidence |
| Pasted handoff | Later work descriptions and recommendations | Leads for review, not proof that missing source/logs are present |
| github-release.md, deploy.md | Credential/data exclusions, license and deployment boundaries | Release checklist; publication not executed |
| finalization.md, start-and-demo.md, demo-video-script.md | Interview story and Windows instructions | Historical numbers/screens are not new acceptance evidence; use current walkthrough |
| case-study.md, simbench.md | Research questions and comparison ideas | Do not republish older numerical claims without their exact supporting runs |
| PLAN.md, roadmap.md, phase2.md | Development history | Historical; do not reintroduce removed parallel screens |
| validation.md, validation-phase2.md | Analytical reference methods and boundaries | Retained; counts apply to those revisions only |
| skill-audit.md | Applicable engineering and code-review practices | Retained; generic industrial guidance is not German LV compliance authority |

## Current work

- Native graphics writer, default-on export selection, electrical-only fallback.
- Small native import pack with source, two buses, cable and load; transformer,
  solar and fixed-tap progression.
- Generated public project/research pages linked from Evidence. Every baseline
  row retains its full input hash. External observations remain transcribed data.
- Solar loading explanation corrected to a hypothesis pending detailed currents.
- Added test dependencies used by existing report tests. Batch invalid-input IDs
  avoid embedding a megabyte parameter in Windows test node identifiers.
- Structural, numerical, API, language and regression checks are recorded in
  evidence/phase4-native-*.log. Read actual exits/counts in verification.md.

## Open gates

| Gate | Owner / evidence needed |
| --- | --- |
| Native diagram appearance/editability | User's PowerFactory import of case 00, then cases 01–03 |
| City baseline and repaired plan comparison | Full bus/current/loading/loss observations under equivalent settings |
| Solar loading convention | Unrounded currents, apparent powers and rating definition |
| Windows clean installation | Run the delivered launcher from a fresh extracted folder |
| Public source-code license | Author chooses license; upstream data terms remain separate |
| Publication | Repository review and actual GitHub push are still pending |

Software delivery does not close external gates. Retain the candidate status
until results exist. Do not transfer a different checkout's 386/391 test claims
into this candidate's record without its actual logs.

## Next research, within the existing product

Use saved, matched baseline/repair/request states. Compare equal delivered
service before costs; show limited service separately. Run EV-only, PV-only and
joint additions under the same scenarios and source voltages. Record first
binding equipment, margins, losses, assumed costs, failed cases and runtime.
Representative days retain plug-in/energy assumptions; do not generalize to a
year. Single-home headrooms are alternatives, never an additive street total.

Future priorities after release: validated full-network interoperability,
clearer saved-step German titles, measured workflow/runtime evidence, then richer
customer schedules or explicit asymmetry with separate validation. Bidirectional
DGS import and advanced VeraGrid-like studies are later bounded projects.

## Final candidate checks

394 broad regression passes, 6 optional source-comparison skips; 43 final focused
passes; generated-page checks, German dictionaries, installed-wheel smoke and
the changed browser workflow pass. Read evidence/phase4-native-verification.md.
No external diagram rendering or city numerical verdict is implied.
