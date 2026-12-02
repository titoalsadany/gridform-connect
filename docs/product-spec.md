# GRIDFORM Connect — product and engineering specification

Version 0.1 · 11 November 2026 · Student engineering portfolio project

## Purpose and intended outcome

Help a German low-voltage network planner prepare an inspectable preliminary connection assessment: determine what a proposed PV or EV installation changes, identify the limiting equipment or voltage constraint, and expose which assumptions affect that conclusion.

The user's stated goal is useful engineering software for German electrical-engineering job applications, combined with advanced UI/UX. This specification assumes a student working alongside university and employment, without access to confidential utility models or licensed planning software. It therefore begins with a synthetic model and public methods. It does not assume a utility has agreed to use the product.

Success is a reproducible assessment an interviewer can inspect, challenge and rerun. Commercial usefulness and time savings remain hypotheses until tested with practitioners. This is decision support for technical review, not an official connection permission or a German compliance certificate.

## Product decision

| Approach | Workplace value | Student feasibility | Decision |
|---|---|---|---|
| Generic automated connection checker | Repeats baseline/proposed studies and reporting | High for a small model, but established commercial category | Use as foundation |
| Assessment evidence and assumption sensitivity | Shows whether selected plausible inputs change the modeled conclusion; supports targeted data review | High for a narrow, explicit scenario set; sophisticated general uncertainty inference is harder | Core portfolio direction |
| Field data collection and asset reconciliation | Improves source records and GIS/model consistency | Requires field workflow access, equipment taxonomy and integrations | Possible later collaboration project |

The selected product is an **assessment evidence workbench**. Its differentiator for a portfolio is a coherent, inspectable implementation, not an assertion that competitors lack these features. Research already identifies commercial data validation and issue prioritization. See [competitive research](research.md).

### The experience worth building

A planner enters an 11 kW charger request at the end of a feeder. The application runs the same operating assumptions before and after the connection. The planner can see existing violations separately from newly introduced ones. A bounded sensitivity study then reruns explicitly chosen load multipliers. If some evaluated cases remain within the selected limits and others exceed them, the result says **“Outcome changes across evaluated cases.”**

Later, a data-review panel can link that variation to a concrete action: verify the demand assumption for the affected feeder, record the evidence, and rerun. That recommendation must be based on an implemented sensitivity comparison; a language model must not invent it. A full value-of-information ranking requires a later method, measured data-quality costs, and validation.

## German workplace fit

The relevant work vocabulary is Netzberechnung, Netzanschlussprüfung, Netzdatenqualität, Betriebsmittelbelastung, Spannungsband, and nachvollziehbare Dokumentation. The primary user is a junior network planner; the secondary user is an experienced engineer reviewing the assessment.

VDE FNN publishes a data set for digital connection processes covering request information and phases. A later input adapter should map the product's fields to the applicable published version and explain unsupported fields. Phase 1 does not implement that full data set. It does not infer compliance from its voltage preset.

Reference: [VDE FNN digital connection process](https://www.vde.com/de/fnn/themen/tar/tar-niederspannung/digitalisierung-netzanschlussprozess).

The first workplace hypothesis is modest: consolidating inputs, comparisons and evidence may reduce transcription and review effort. It must be tested against an equivalent manual workflow, with the same network and calculations.

## Scope and delivery boundary

| Capability | Phase 1 foundation | Subsequent delivery |
|---|---|---|
| Synthetic five-house LV feeder and transformer | Implement | Add public benchmark model after license review |
| One PV or EV request at a known house bus | Implement | More equipment types after their behavior is specified |
| Balanced three-phase steady-state AC load flow | Implement with pandapower | Explicit unbalanced extension after independent validation |
| Baseline/proposed cases and selected thresholds | Implement | Configurable scenario editor with versioning |
| Uniform load multiplier samples | Implement and label finite samples | Multiple uncertain inputs with defensible sampling and interaction analysis |
| JSON input/output and command line | Implement | FastAPI and React workspace |
| Input validity and failure handling | Implement for supported schema | Asset-quality checks for imported networks |
| Traceable study identity | Implement | Persistent revision history and review notes |
| PDF assessment | Planned | Versioned report template after API/UI contract settles |
| Next information recommendation | Planned | Explicit sensitivity-based ranking; verify with practitioner |
| GIS, SAP, NEPLAN connectors | Outside initial scope | Only with a real partner and authorized data |
| Protection, short-circuit, harmonics, flicker, dynamics | Outside current model | Separate engineering modules, never implied covered |

The current fixture is new synthetic data, not the user's earlier notebook and not a German operator network. The original notebook was not supplied in this build context.

## Architecture and contracts

Phase 1 is a small Python package. The typed input layer validates the request, selected limits and bounded load sensitivity. The network factory creates a fresh model. The assessment service constructs isolated baseline and proposed cases, calls pandapower, extracts results and produces JSON-safe evidence. A command-line adapter reads and writes files.

Future components are deliberately separated:

```mermaid
flowchart TD
    UI["Assessment workspace"] --> API["Study API"]
    API --> V["Input and model validation"]
    V --> E["Assessment engine"]
    E --> PF["pandapower solver"]
    E --> R["Versioned results"]
    R --> UI
    R --> D["Report export"]
```

The browser displays backend calculations; presentation code cannot substitute plausible voltages. All alternatives use the same calculation path. Jobs may become asynchronous when representative runtime justifies it; a queue, multi-user database and cloud deployment are unnecessary for the first CLI milestone.

### Input semantics

- Request type is PV or EV; the connection point must be a supported existing house bus.
- Active power uses kW at the interface and MW internally. Reactive power uses kvar at the interface and Mvar internally. Signs must follow the documented equipment convention, not a shared ambiguous net-power field.
- PV is generation; EV is consumption. Existing generation and demand receive explicit scenario factors.
- Thresholds are configurable study assumptions. The initial 0.95–1.05 p.u. interval is a demonstration preset, not a universal German connection rule.
- A selected uncertainty interval is a range of load multipliers, not a probability distribution. Every executed sample must be recoverable from the result.
- Defaults provide a documented demonstration preset; unknown bus identifiers, nonfinite numbers and invalid bounds are rejected. Explicit nulls do not substitute for defaults. Unsupported fields should be rejected rather than silently ignored.

### Result semantics

Each case must retain convergence state, evaluated inputs, bus voltages, line and transformer loading, selected limits, and violations. Comparisons must preserve baseline results so an existing constraint is not blamed on the request. Provenance identifies model version, input, solver version and settings sufficiently to reconstruct the run.

For a successful finite sample study, distinguish all evaluated proposed cases within limits, all evaluated cases with an exceedance, and mixed outcomes. None proves that every point in a continuous interval was checked. Solver failure makes the affected result indeterminate; it cannot be counted as a passing sample. Every exported result includes scope limitations.

## Advanced UI/UX specification — planned

### Workspace hierarchy

Design a desktop engineering workspace around three synchronized regions: request and assumptions on the left; single-line diagram in the center; evidence inspector on the right. A results table is accessible below or in a dedicated tab. Network selection, table rows and constraint cards share stable equipment identifiers.

The default header shows network revision, request identifier, calculation state and selected scenario. It also shows when inputs have changed since the displayed result. “Run assessment” commits an input snapshot; editing afterward marks the results stale until recalculated.

### Five interactions that justify the design effort

1. **Evidence navigation:** selecting a voltage violation highlights its bus and opens the baseline/proposed values, threshold, margin and controlling scenario. The table remains available for precision and keyboard use.
2. **Difference inspector:** show baseline, proposed and signed difference in aligned columns. Display units at the column level and retain enough precision to understand a near-limit result without implying measurement precision.
3. **Assumption trace:** selecting a sampled result reveals the exact demand/PV assumptions and the input source status: measured, user-provided, or demonstration fixture. Do not fabricate source confidence percentages.
4. **Outcome sensitivity:** a small chart places evaluated points against the threshold. Its caption names the sampled input and explicitly says other conditions remain fixed. Discrete points are visually distinct from any interpolated line.
5. **Review handoff:** a later report includes unresolved items and scope exclusions alongside results, so the reviewer receives the same evidence as the screen.

### States and language

| State | Required behavior |
|---|---|
| No assessment | Explain supported model and required request fields |
| Invalid input | Inline error identifies field, unit and valid range; no calculation |
| Running | Show activity and immutable request summary; prevent duplicate submissions |
| Converged with no selected-limit exceedance | “Within selected study limits in evaluated cases” |
| Exceedance | Identify equipment, limit and controlling case |
| Mixed sampled outcomes | “Outcome changes across evaluated cases” |
| Solver failure | “Assessment incomplete”; retain diagnostic context; no green verdict |
| Edited inputs | Mark previous results stale and identify changed fields |
| Export | Include model/request identity and limitations, not a standalone green badge |

German UI labels should be reviewed by a German-speaking engineer. Persist numeric values independent of locale; format commas, decimal points and CSV delimiters deliberately. Do not let locale parsing convert 11,0 kW into 110 kW.

### Visual system

Use a light technical workspace with high-contrast typography, tabular numerals, restrained grid geometry and status colors paired with text and icons. Reserve motion for selected-element focus, panel continuity and calculation transitions. Reduced-motion mode must remove nonessential animation. Keyboard focus, accessible names, table navigation, readable contrast and non-color status distinctions are acceptance requirements.

A later 3D view can share the same selected equipment and model identity. Without authentic coordinates it is labeled schematic. It is optional and never required to finish an assessment. Its portfolio value must not displace readable evidence or engineering verification.

## Engineering validation strategy

Use a hierarchy of evidence rather than treating agreement with the same solver as independence:

1. Analytic small-network cases test physics and result extraction against independently derived expected values.
2. Conservation checks test total generation, consumption and calculated losses within a stated tolerance.
3. Behavioral tests distinguish PV injection from EV demand, repeat runs without accumulating equipment, and detect baseline versus new violations.
4. Boundary tests reject malformed inputs, NaN/infinity and unsupported buses; forced solver failures remain indeterminate.
5. Integration tests run the public CLI against saved inputs and inspect real serialized outputs.
6. Later matched-model comparison with a second solver provides additional evidence, only after transformer, line, load and voltage assumptions are aligned.

Numerical tolerances must be chosen and explained before interpreting results. A same-solver regression is valuable but does not independently validate the power-flow algorithm. Practitioner review evaluates assumptions and usefulness; it is not certification. Executed evidence belongs in [validation](validation.md).

## Discovery and workplace validation

Interview two or three planners, utility-experienced students or researchers. Use synthetic examples so no private operator data is needed. Do not lead with “Would you use my AI tool?” Ask:

1. Walk through the last simple PV or charger connection assessment you handled. Which inputs arrived, and which were missing?
2. Which data problem most often forced a rerun or clarification?
3. How do you record existing network problems separately from the proposed connection's impact?
4. Which operating scenarios and limits do you choose, and who reviews them?
5. What evidence must be present before you trust a colleague's calculation?
6. Would a sampled sensitivity comparison change what data you request next? Show a concrete example.
7. Which part of this prototype duplicates an existing tool, and which would save a real step?
8. What would make the report unusable in your workflow?

Record role, date, anonymized observations and changes made. Recruiter interest and user preference are separate from technical correctness.

For the workflow experiment, define three equivalent synthetic tasks: clear within-limit case, existing baseline violation, and mixed sensitivity outcome. Compare a documented notebook/spreadsheet workflow with GRIDFORM using identical inputs and output requirements. Counterbalance task order, include a practice task, record completion time, transcription errors, missed constraints and review completeness. Report per-participant results and sample size; a handful of students supports usability learning, not a broad utility productivity claim.

## Employer and portfolio evidence

| Role family | Demonstration | Artifact a reviewer can inspect |
|---|---|---|
| Netzplanung / Netzberechnung | Correct setup, limits, scenarios and baseline/proposed reasoning | Saved study, analytic tests and assumptions |
| Netzdatenmanagement | Explicit schema, rejection of bad input, later provenance and import checks | Negative tests and data-quality issue examples |
| Energy software / digitalization | Typed boundaries, immutable runs, CLI/API, reproducibility | Source, setup instructions and test evidence |
| Engineering UI/UX | Fast evidence inspection and recoverable errors | Task-based prototype and usability observations |

The portfolio narrative should demonstrate a real calculation in the first minute, then offer a deeper engineering walkthrough. Describe AI assistance honestly and be able to explain power balance, per-unit voltage, reactive-power conventions, scenario selection and the meaning of the limits without relying on generated prose.

## Risks and decision rules

| Risk | Response / next decision |
|---|---|
| Product duplicates mature software | Position as inspectable student implementation; interview users before broadening |
| Demo network mistaken for field evidence | Label synthetic fixture and avoid real-site claims |
| Finite samples mistaken for robust interval proof | Name evaluated cases; no confidence percentage or global guarantee |
| Balanced model hides phase/neutral effects | State limitation on screen and export; gate unbalanced extension separately |
| Unverified German requirements | Version and source any future policy profile; require expert review |
| Scope growth prevents finishing | Protect one supported model, request and evidence path before integrations |
| Attractive interface masks bad inputs | Blocking errors and stale-state behavior precede visual polish |
| Practitioner access unavailable | Deliver technical portfolio evidence; leave workplace benefit unvalidated |

This specification is a proposed product direction and a Phase 1 implementation contract. It does not claim that later UI, integrations, reports or workplace validation have already been delivered.
