Historical document from an earlier milestone. See README.md for the current state.

# Phase 2 — from calculation script to engineering service

11 November 2026. This milestone retains the Phase 1 calculation engine and adds a local service, immutable assessment storage and a first usable workspace. It implements part of the previously planned Phase 3 interface so the workflow is visible.

## What changes for the user

Instead of editing a JSON file and reading a large result, the user selects a supported network and PV/EV connection in a browser, runs an assessment, and inspects the evaluated cases. The browser sends explicit inputs to the same Python engine; it does not estimate voltages. Saved assessments can be reopened, exported and reproduced.

## Foundation details

| Component | Behavior | Boundary |
|---|---|---|
| Supported model registry | Stable network/bus IDs, schematic topology, source, license and actual-model fingerprint | Two allowlisted models; no general-purpose network importer |
| Public reference model | pandapower 3.2.1 `simple_four_bus_system`, with stable display names | Four-bus demonstration circuit, not a realistic German feeder or an independent solver |
| HTTP service | Typed input, field errors, bounded study inputs, one calculation at a time | Local single-worker service; authentication and internet deployment are outside this release |
| SQLite storage | Append-only API snapshots of input, result, identity and UTC creation time | Local file; backup and access permissions remain the operator's responsibility |
| Reproduction | Rerun saved inputs as a new child assessment; compare study hash and exact result | A differing environment/model is detected through provenance; exact equality is not a tolerance-based engineering equivalence claim |
| JSON export | Complete saved assessment, including assumptions and limitations | Engineering report/PDF formatting is a later step |
| First workspace | Request controls, schematic and case/result inspection backed by the API | Schematic layout represents connectivity, not real geographical coordinates |

The public example is useful because it exercises a second model and separates application assumptions from one handmade feeder. It does not establish field validity. Its factory source and license are identified in `THIRD_PARTY_NOTICES.md` and network metadata.

## API contract

- `GET /api/health`: local service status.
- `GET /api/networks`: supported model catalogue with topology and source metadata.
- `GET /api/networks/{id}`: one supported model.
- `POST /api/studies`: typed study input → new saved assessment.
- `GET /api/studies?limit=20`: recent summaries; limit is 1–100.
- `GET /api/studies/{id}`: complete saved input and result.
- `GET /api/studies/{id}/export`: JSON attachment.
- `POST /api/studies/{id}/reproduce`: a new child record plus original/new comparisons.

HTTP 201 means the assessment record was created; inspect `result.status` and `summary.robustness` for its engineering outcome. Nonconverged cases are saved as inconclusive. Invalid input is 422, missing records/models are 404, and an already-busy calculation service returns 409. There are no update/delete endpoints that overwrite historical results.

## German workplace relevance

This foundation demonstrates typed engineering data, model provenance, network calculations, immutable records, error recovery and reviewable evidence. Those capabilities support Netzberechnung, Netzdatenmanagement and energy-software work. The existing desk research explains the employer evidence; no practitioner has yet confirmed productivity benefits.

The study preset is not a German connection rule. Operator application documents, VDE FNN field mapping, TAB policy profiles, ZEREZ document/certificate checks, protection and phase/neutral studies remain separate work.

## Next acceptance gate

1. Review the workflow with a lecturer or network planner using a synthetic task.
2. Add a larger documented public LV benchmark and independently matched reference results.
3. Implement report formatting with baseline violations separated from newly introduced problems.
4. Add review notes and explicit assumption sources before attempting multi-input next-information ranking.
5. Validate richer electrical models separately before presenting them as covered.

See `validation-phase2.md` for executed verification and its limits. The command-line interface remains available for reproducibility and debugging.
