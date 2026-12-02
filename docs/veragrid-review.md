# VeraGrid: targeted source review

Inspected 2 December 2026. Recorded source hashes and repository commit lookup:
`evidence/veragrid-reference-audit.json`. No VeraGrid source is bundled or copied.

- Exporter: https://github.com/SanPen/VeraGrid/blob/master/src/VeraGridEngine/IO/dgs/veragrid_to_dgs.py
  The convert_bus_graphic helper exists, but its call in bus conversion is
  commented out. It is not a ready-made complete diagram exporter for this task.
  Switch/cubicle mappings and voltage-sorted transformer terminals are useful
  checklists for future supported scope, not automatic new feature support.
- Layout: https://github.com/SanPen/VeraGrid/blob/master/src/VeraGrid/Gui/Diagrams/SchematicWidget/schematic_auto_layout.py
  Root selection, connectivity, subtree spans and voltage-level treatment are
  relevant design ideas. GRIDFORM implements its own small deterministic layout
  without Qt, NetworkX or VeraGrid as additional runtime dependencies. Dense-label
  clearance is not guaranteed by either reading this code or writing coordinates.
- Reference: https://github.com/SanPen/VeraGrid/blob/master/Grids_and_profiles/grids/IEEE_14.dgs
  Used to inspect graphical schemas and symbol/port conventions. Equipment values
  and vendor graphics are not copied into GRIDFORM's reference circuit.
- Source fixture for d_net:
  https://github.com/SanPen/VeraGrid/blob/master/src/tests/data/grids/DGS/ThreePhasePowerGroundedStar.dgs
  This newer-target fixture establishes the observed symbol name only, not
  acceptance in the target installation.

The inspected Python files carry MPL-2.0 notices. Any future direct reuse needs
applicable notices and file-level obligations reviewed. Example-data provenance
is separate from code licensing. Neither downloaded raw files nor upstream
vendor symbols are redistributed in this release. Native built-in symbol names
are referenced by identifier.

Immediate benefit: reference schema and review checklist. Next benefit:
independent solver comparison on matched inputs. Later: a bounded DGS importer.
Retain pandapower and the single project workflow for this release.
