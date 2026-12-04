# Native PowerFactory diagram export

The minimal reference network imports with a visible native diagram and produces load-flow results. Editing, larger diagrams and complete-city numerical comparisons are still being checked.

`export_snapshot(net, include_diagram=True)` emits native IntGrfnet, IntGrf and
IntGrfcon objects alongside the electrical tables. Graphical objects reference
the actual exported equipment. GCO_1/GCO_2 follow the electrical cubicle side
ordering. Coordinates are deterministic millimetres. Each expanded parallel
circuit gets its own graphic and bus port. No geographic coordinates are needed.

Download → Include native single-line diagram is checked by default. Uncheck it
for the electrical-only fallback. The owned export endpoint accepts
`include_diagram=false`; project version and selected step still determine the
snapshot. The manifest explicitly records pending external graphical acceptance.

## Reference binding

The IEEE_14.dgs reference establishes the DGS 5 fields, array-length attributes,
blank diagram parent, ShortTermStrip, d_lin, d_tr2 and d_load symbols. Transformer
ports are offset 4.375 mm on each side of the centre in the observed example.
Load rotation and connection offsets follow that reference. Static generation
retains its electrical negative-PQ-load representation and therefore d_load.

The external-grid symbol d_net is observed in the VeraGrid fixture
`src/tests/data/grids/DGS/ThreePhasePowerGroundedStar.dgs`. That fixture comes
from a newer export target; its presence is not proof of support in every target.
The minimal import tests this explicitly. No modern FID/OP fields or the rest of
its electrical schema were transferred into the GRIDFORM DGS 5 exporter.

The writer validates unique identifiers, row shapes, finite connection
coordinates and nonempty references before serialization. Tests check graphical
inventory, port order, orthogonal routes, parallel circuits, determinism and
unchanged electrical tables. Dense diagrams can still have route crossings or
label crowding; native labels use installation defaults. A structural test cannot
establish rendered readability or editability.

## Acceptance order

Run `PYTHONPATH=src python scripts/build_native_diagram_acceptance.py`.
Import 00_Minimal_Diagram first, then transformer, solar and fixed tap cases.
The pack includes an electrical-only fallback, expected results, model JSON,
mapping and hashes. Follow START_HERE.txt. Record import warnings, screenshot,
editability and enough decimals for numerical comparison. Then proceed to the
city baseline and repaired project. Never substitute a successful solver message
for the complete comparison.

Switches, storage and controls remain outside the electrical export scope; their
presence fails explicitly. Do not infer new support from the layout feature.

The packaged five-house training circuit lacks an explicit supported transformer
vector group and is therefore rejected by the exporter. This is a declared
boundary; do not infer missing winding data or silently guess it. The six
packaged SimBench snapshots pass the export inventory checks. Imported models
must satisfy the same supported-scope checks.
