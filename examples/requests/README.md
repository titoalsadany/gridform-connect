# Sample request lists

CSV files for the batch check on the Requests page ("Upload requests"). One row is one connection
request. Pick the file that belongs to the network selected in the app; a bus that does not exist
in the selected network is reported as a row error and skipped.

## Columns

Header names are case-insensitive. Required: `kind`, `bus`, `p_kw`. Optional: `id`, `q_kvar`.

| Column | Meaning | Accepted |
|---|---|---|
| `id` | Your reference for the request | Letters, digits, `_` and `-`; other characters are dropped. At most 24 characters (longer is a row error). Must be unique; if empty, `R1`, `R2`, ... is used. Alias: `request`, `request_id`. |
| `kind` | Type of request | `ev` (also `charger`, `wallbox`, `ev charger`) or `pv` (also `solar`, `pv system`). Alias: `type`. Batteries are not supported. |
| `bus` | Connection point | A house number (`5`) or `house_5` / `home_5` / `haus 5`. Alias: `house`, `connection_point`. |
| `p_kw` | Power in kW | Positive number; the decimal comma (`7,4`) is accepted. Alias: `power_kw`, `kw`. |
| `q_kvar` | Reactive power in kvar | Optional, default 0. |

Limits: at most 50 rows, at most 1 MB, UTF-8. `.csv` (comma or semicolon separated) and `.xlsx`
(first sheet) are read. There is no comment syntax: every non-empty line is a row, so a line
starting with `#` is reported as a row error.

## Files

| File | Network | Shows |
|---|---|---|
| `training_street_two_chargers.csv` | Five-house teaching feeder (`five_house_v1`) | Two 11 kW chargers at `house_4` and `house_5`, the smallest case for the Planning Studio. |
| `village_today_mixed.csv` | SimBench rural village (`simbench_rural3_v1`, 118 connection points) | 14 mixed EV and PV requests spread over the feeders. Same file the app offers as its sample. |
| `village_many_chargers.csv` | SimBench rural village | 20 EV chargers (7.4 / 11 / 22 kW) on four feeders (homes 1-24, 25-45, 46-73, 97-118): what happens when a whole neighbourhood charges. |
| `city_today_mixed.csv` | SimBench urban network (`simbench_urban6_v1`) | 12 mixed requests on one dense area. Same file the app offers as its sample. |
| `template.csv` | Five-house teaching feeder | Header plus two valid example rows (one EV, one PV). Replace the rows with your own. |

The app downloads its own copies from `src/gridform/web/sample_requests*.csv`; those are kept in
sync with `village_today_mixed.csv` and `city_today_mixed.csv` (a test checks this).
