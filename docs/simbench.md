# SimBench in GRIDFORM

## What SimBench is

SimBench is a public benchmark dataset of German electricity grids at every voltage level, made for
comparing grid-planning and grid-operation methods. It was built by the University of Kassel,
Fraunhofer IEE, RWTH Aachen and TU Dortmund. Each grid comes with one year of
15-minute load and generation profiles, a set of "study cases" (worst-case operating points),
and future scenarios with more EVs, heat pumps, PV and home batteries.

Neither grid is a real operator's network. They are synthetic but realistic in structure.

## Codes

A SimBench code reads `1-LV-rural3--2-sw`:

| Part | Meaning |
|---|---|
| `1` | dataset version |
| `LV` | voltage level: low voltage (0.4 kV, fed from a 20 kV / 0.4 kV transformer) |
| `rural3` | the grid: rural village no. 3 (`urban6` = urban district no. 6) |
| `2` | scenario: `0` today, `1` 2024, `2` 2034 |
| `sw` | switches are modelled as switches |

## Networks GRIDFORM ships

| GRIDFORM id | SimBench code | Label in the network list |
|---|---|---|
| `simbench_rural3_v1` | `1-LV-rural3--0-sw` | SimBench rural village (118 connection points) |
| `simbench_rural3_2024_v1` | `1-LV-rural3--1-sw` | Village · 2024 scenario |
| `simbench_rural3_2034_v1` | `1-LV-rural3--2-sw` | Village · 2034 scenario |
| `simbench_urban6_v1` | `1-LV-urban6--0-sw` | SimBench urban district (53 connection points, 111 customers) |
| `simbench_urban6_2024_v1` | `1-LV-urban6--1-sw` | District · 2024 scenario |
| `simbench_urban6_2034_v1` | `1-LV-urban6--2-sw` | District · 2034 scenario |

The future scenarios keep the same buses, cables and transformer as today (checked when the
snapshots were built). They add devices at existing connection points, so the bus names
(`home_24` and so on) are the same in all three years. Sample request files work on all of them.

Devices per network (from `topology()["device_counts"]`):

| Network | household | ev | heat_pump | pv | battery | other |
|---|---|---|---|---|---|---|
| rural3 today | 113 | 0 | 0 | 17 | 0 | 5 |
| rural3 2024 | 113 | 12 | 15 | 25 | 14 | 5 |
| rural3 2034 | 113 | 17 | 18 | 27 | 16 | 5 |
| urban6 today | 102 | 0 | 0 | 5 | 0 | 9 |
| urban6 2024 | 102 | 0 | 1 | 7 | 0 | 9 |
| urban6 2034 | 102 | 10 | 14 | 12 | 7 | 9 |

## Study cases

SimBench publishes six study cases in `net.loadcases`. Each one is a set of factors that multiply
the rated values of every device. They are the same for all SimBench LV grids:

| Case | Meaning | pload | qload | Wind_p | PV_p | RES_p | Slack_vm (p.u.) |
|---|---|---|---|---|---|---|---|
| hL | high load | 1.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.965 |
| n1 | high load used for n-1 studies | 1.0 | 1.0 | 0.0 | 0.0 | 0.0 | 0.965 |
| hW | high load + high wind | 1.0 | 1.0 | 1.0 | 0.8 | 1.0 | 0.965 |
| hPV | high load + high PV | 1.0 | 1.0 | 0.85 | 0.95 | 1.0 | 0.965 |
| lW | low load + high wind | 0.1 | 0.1225 | 1.0 | 0.8 | 1.0 | 1.055 |
| lPV | low load + high PV | 0.1 | 0.1225 | 0.85 | 0.95 | 1.0 | 1.055 |

`Slack_vm` is the voltage of the 20 kV source. `Wind_p` only scales wind generators and `RES_p`
only scales other renewables, such as biomass or hydro. SimBench LV grids have neither: every
generator is PV, so those two factors have no effect here. In a radial LV grid with one
transformer there is no outage to simulate, so `n1` gives the same result as `hL`. The engine
solves identical cases only once.

In GRIDFORM, every SimBench network (and every imported network) is checked in all six cases. Studies saved before the six-case update have a different study hash; compare the verdict.
`study_profile()["scenarios"]` lists them. Each entry has an `id`, a `simbench_case` code, a
`label` and a `description`:

| GRIDFORM id | SimBench | Batch-result key |
|---|---|---|
| `high_demand` | hL | `last_<m>` |
| `high_generation` | lPV | `pv_<m>` |
| `n1_high_demand` | n1 | `n1_<m>` |
| `high_wind` | hW | `hW_<m>` |
| `high_demand_high_pv` | hPV | `hPV_<m>` |
| `low_demand_high_wind` | lW | `lW_<m>` |

`hL` and `lPV` keep their old ids and stay first in the list. Hosting capacity, growth studies and
the report choose "the" high-load or high-generation case by these ids or by their position.
The existing household-load samples (70, 80 and 90 % of the coincident peak) still apply.
hL assumes that every customer's peak falls in the same quarter-hour, so the samples test lower
coincidence. The engine applies them to every case, as before.

On today's two grids, the four new cases never bind more than hL or lPV. hW and hPV have the
same load as hL, but PV offsets part of it. lW has the same load as lPV, but less PV. So
verdicts on today's networks do not change.

## Device types and profiles

Every load, PV system and battery in a SimBench grid names its profile. GRIDFORM sorts devices
into kinds by the start of the profile name (`network.PROFILE_KINDS`, `network.device_kind`):

| Profile prefix | Example | Kind | What it is |
|---|---|---|---|
| `H0-A` … `H0-L` | `H0-B` | `household` | household standard load profiles |
| `HLS` | `HLS_A_11.0` | `ev` | EV home charging station; the number is the charger rating in kW (3.7, 11, 22) |
| `APLS` | `APLS_B_11.0` | `ev` | EV charging station away from home (workplace or public) |
| `Air` | `Air_Parallel_1` | `heat_pump` | air-source heat pump (parallel, semi-parallel or alternative operation) |
| `Soil` | `Soil_Alternative_1` | `heat_pump` | ground-source heat pump |
| `G0`–`G6`, `L0`–`L2`, anything else | `G1-C` | `other` | commercial and agricultural standard load profiles |
| PV system (`net.sgen`, `PV1`–`PV8`) | `PV3` | `pv` | rooftop PV |
| storage (`net.storage`) | `Storage_PV3_H0-G` | `battery` | PV home battery; the profile pairs the PV and household profiles it follows |

The SimBench package does not spell out what HLS and APLS stand for. Three things show they are
EV charging: the chargers are only on in about 2–3 % of quarter-hours, the profiles barely change
between seasons, and the number in each name (3.7, 11 or 22) is the rated kW of the device.
Heat-pump profiles (`Air`, `Soil`), by contrast, are 15 to 20 times higher in January than in July.

`topology(network_id)` returns the devices of each bus:

```json
"devices": [{"kind": "household", "p_kw": 2.0, "profile": "H0-A", "source": "simbench"},
            {"kind": "ev", "p_kw": 10.9, "profile": "HLS_A_11.0", "source": "simbench"},
            {"kind": "battery", "p_kw": 3.4, "e_kwh": 6.8, "profile": "Storage_PV3_H0-G", "source": "simbench"}]
```

`p_kw` is the rated power. `e_kwh` is set for batteries only. The network as a whole has
`device_counts`, with all six kinds as keys. Networks that are not from SimBench have no profile
names, so their buses have `devices: []` and the network has `device_counts: {}`.
`totals.customers` counts households and other customers, not their chargers and heat pumps.

## How the calculations model future devices

- **EV chargers and heat pumps** are loads in the snapshot, at their rated power. In every study
  case they scale with `pload` and `qload`, like every other load. That is how SimBench defines the
  cases. In hL, every charger and heat pump runs at full rating at the same time.
- **PV** scales with `PV_p`.
- **Home batteries** are not part of the load-flow model. They are stored as device data in the
  snapshot's meta file (`storage`) and assumed to deliver **0 kW in every study case**. That is
  the conservative choice: a battery that is full at the solar peak or empty at the evening load
  peak does not help. The day and year simulations do not dispatch SimBench batteries either.
  Only the battery the user adds in the day simulation is modelled.
- A connection request is added on top of all of these devices, just as on today's grids.

## What GRIDFORM imports and how

`scripts/build_simbench_snapshot.py <grid> [scenario]` copies one SimBench grid into
`src/gridform/data/`:

- `<stem>.json` holds the pandapower model: buses renamed `station_mv`, `station_lv`, `home_N`
  and `node_N`, feeders numbered clockwise from north, closed switches removed, and electrical
  parameters copied unchanged. The model has loads with their profile names and PV as `sgen`.
- `<stem>.meta.json` holds the SimBench code, the scenario and year, every study case
  (`loadcases`; `load_cases` keeps the old hL/lPV subset), the batteries (`storage`), the import
  report and the counts.
- `<stem>.profiles.json` (`build_profiles.py`) holds two representative days: the day with the
  highest demand and the day with the largest solar surplus.
- `<stem>.year.npz` (`build_year_profiles.py`) holds the whole year of 15-minute factors as uint16
  codes, about 1 MB per network. This is well under the 8 MB limit, so the future scenarios get a
  year file too.

Stems: `simbench_rural3`, `simbench_rural3_2024`, `simbench_rural3_2034`, and the same for `urban6`.
Rerunning the builder for scenario 0 reproduces today's `.json` files byte for byte, so their
model hashes and the shipped validation file stay valid.

## Limits

- These are benchmark grids, not operator data. The device sizes and locations are the SimBench
  authors' assumptions for 2024 and 2034.
- The study cases are static worst cases. They assume coincident peaks and are not probabilities.
- The model is balanced three-phase only: no phase imbalance, which matters for single-phase
  chargers.
- Batteries are fixed at 0 kW. Heat pumps and chargers are not controlled (no §14a EnWG dimming
  in the static check).
- The hosting-capacity maps shipped in `hosting_simbench_<grid>.json` exist for today's grids
  only. For the 2024 and 2034 networks they are calculated on first request, which takes minutes.

## Licence

The SimBench data is published under the Open Database License (ODbL) 1.0. Individual contents
fall under the Database Contents License 1.0. The `simbench` Python package is BSD-3-Clause. The
snapshots in `src/gridform/data/` are a derived database and are shared under ODbL with
attribution. See `THIRD_PARTY_NOTICES.md`.

## Sources

- S. Meinecke, D. Sarajlić, S. R. Drauz, A. Klettke, L.-P. Lauven, C. Rehtanz, A. Moser,
  M. Braun: "SimBench—A Benchmark Dataset of Electric Power Systems to Compare Innovative
  Solutions Based on Power Flow Analysis", *Energies* 13(12), 3290, 2020.
  doi:10.3390/en13123290
- SimBench website and data: https://simbench.de/en/
- `simbench` Python package 1.6.1 (data included), https://github.com/e2nIEE/simbench
