# Current architecture and engineering contracts

The product is one saved project workflow. Map, Capacity, Grid data and Evidence
are views of that project. The browser sends inputs and displays server results.

```mermaid
flowchart TD
  UI["Project workspace"] --> API["Owned FastAPI endpoints"]
  API --> State["Version and step resolution"]
  State --> Engine["Assessment and pandapower"]
  Engine --> Store["SQLite project and research records"]
  Engine --> Reports["PDF and German Excel"]
  State --> Snapshot["Matched operating snapshots"]
  Snapshot --> Electrical["DGS electrical tables"]
  Electrical --> Graphics["Optional native graphics"]
  Graphics --> Export["Validated DGS and manifest"]
```

- `engine.py`: topology/parameter checks, isolated cases and solver results.
- `gridprojects.py`, `projects.py`, `store.py`: ownership and saved state.
- `project_report.step_states`: resolves the selected historical workflow step.
- `project_capacity.py`, `project_research.py`, `project_profiles.py`: studies on
  that selected state, with their own explicit bounds and schedule assumptions.
- `project_powerfactory.py`: rebuilds sampled operating points through the same
  assessment path and rejects numerical drift before creating the bundle.
- `powerfactory.py`: supported-scope checks and electrical mapping.
- `powerfactory_layout.py`: deterministic coordinates independent of physics.
- `powerfactory_graphics.py`: reference-bound graphical tables and side routes.
- `scripts/build_research_page.py`: generates public tables from evidence files;
  documentation generator never invents or recalculates observed external data.

Failures remain errors or unresolved results. Graphics do not change electrical
parameters. Runtime data and credentials stay outside distributable source.
A report/export is bound to the selected version; external validation is a
separate evidence record. One server process is supported. A second solver,
additional electrical device semantics or multi-worker deployment require their
own contract and validation rather than being inferred from a new UI control.
