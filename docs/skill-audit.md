# Uploaded skill applicability

Reviewed for this project on 2026-11-11. Uploaded guidance is a workflow aid, not an engineering authority. No unrelated plugin, agent runtime, or user configuration was installed or modified.

| Uploaded material | Application to GRIDFORM | Boundary |
|---|---|---|
| `SKILL.md` — electrical-engineer | Explicit assumptions, units, requirements, calculation evidence and scoped verification | Primarily industrial/US-oriented; its persona does not establish professional credentials. Do not copy NEC rules into German LV connection logic. |
| `overview.md`, `philosophy.md`, `workflow.md` | Requirements → model → calculations → documented review | Industrial protection/commissioning steps are outside this steady-state prototype. |
| `standards.md`, `toolkit.md` | Distinguish standards from chosen software and study limits | Incomplete pointers/tables are not sources for numerical acceptance thresholds. |
| `risks.md`, `pitfalls.md` | Avoid presenting modeled thermal loading as protection adequacy | Their generic numerical device recommendations are not implemented. |
| `scenarios.md`, `cases.md` | Use concrete use cases and measurable acceptance criteria | Placeholder percentages and unnamed success stories are not evidence and are not repeated as project outcomes. |
| `SKILL(1).md` — codex-qa | Separate real-engine evidence from mocks; preserve captured test evidence | Specifically tests omo/lazycodex. That repository and helper scripts are absent and irrelevant; no claim that plugin QA ran. |
| `app-server.md`, `components-hooks.md` | Favor observable structured outcomes over reassuring logs | Codex hook protocol is unrelated to power-flow correctness. No app-server or hook probes are needed. |
| `docker-qa.md`, `install-verify.md`, `isolation.md` | Keep environment changes project-local; document actual dependencies | These are omo installation recipes, not GRIDFORM deployment instructions. No host Codex settings are touched. |
| `logging-debug.md` | Preserve execution evidence and distinguish output from proof | No Codex runtime log scraping; pytest assertions and CLI exit statuses provide project evidence. |
| `SKILL(4).md` — REA CI audit | Negative paths, real producers, independent oracles, no blanket retries or unsupported speedup claims | REA checkout/CI is absent. This is initial engineering verification, not an executed REA audit. |
| `SKILL(2).md` — orchestration-team | Bounded assignments, explicit owners, independent validation and handoffs | Available collaboration tools substitute for absent OpenRig infrastructure; no claim to have run a rig. |
| `SKILL(3).md` — brainstorming | Investigate purpose, alternatives, scope, interfaces and risks before implementation | User explicitly requested orchestration and starting Phase 1; that authorization governs execution. No fabricated approvals are recorded. |

Some uploaded electrical statements are overly broad, including universal grounding and safety-circuit assertions. The prototype does not implement those claims. Its numerical thresholds are explicitly selected study limits, not a declaration of VDE/TAB compliance. Applicable German requirements must be separately sourced and reviewed before any future compliance module.
