All deliverables have been generated, verified against all hard gates and code-compliance rules, and optimized for minimal total centreline route length.

### Deliverables
- `output/solution.py` — Self-contained deterministic Python script (`ifcopenshell==0.8.4` + `numpy` + stdlib only; zero runtime PNG/file reads; executes headlessly in `2.84 s`, well under the `300 s` limit; writes IFC4 to `sys.argv[1]` defaulting to `output/model.ifc`).
- `output/model.ifc` — Generated IFC4 coordination & MEP routing model (`426 KB`, `329` 3D solids, `0` schema errors under `ifcopenshell.validate(..., express_rules=True)`).
- `output/reconciliation.json` — Diagnostic drawing-note reconciliation log covering `12` verified numeric entries extracted across all seven sheets (`A-101`, `A-301`, `A-601`, `A-602`, `M-101`, `E-101`, `F-101`).

### Reconciled Background Coordination Model (`27000 × 21000 mm`, `600 × 600 mm` tile grid)
- **Cabinets (`128` total)**: `119` `C1` (`600 × 1200 × 2000 mm`) + `9` `N1` (`800 × 1200 × 2000 mm`) modeled as `IfcFurniture` / `USERDEFINED` / `"Rack"` with `Pset_DCM_Rack`, accumulated piecewise west-to-east from `X = 1800 mm` and restarting east of the cross-aisle at the common east edge `X = 11400 mm` (`A-101` Note 5, `A-601` Note 3). All row first/last tile addresses (`D05..AF05`, `D10..AG10`, `D14..AF14`, `D19..AG19`, `D23..AF23`, `D28..AG28`) and facings (`NORTH = +Y`, `SOUTH = -Y`, rotated about footprint centre) match `A-601` and `A-101`.
- **CRAHs (`22` total)**: `4` perimeter units (`CRAH-01..04`, `1200 × 900 × 2000 mm`, tiles `B01, P01, AC01, AQ01`, facing North) + `18` in-row units (`CRAH-A/B/C/D/E/F-01..03`, `600 × 1200 × 2000 mm`) modeled as `IfcUnitaryEquipment` / `AIRCONDITIONINGUNIT` / `"CRAH"` with `Pset_DCM_CRAH`.
- **PDUs (`6` total)**: `PDU-01..06` (`762 × 813 × 1959 mm`, `1800 mm` east of each row's east end, front flush with row front, tiles `AJ05, AK10, AJ14, AK19, AJ23, AK28`) modeled as `IfcElectricDistributionBoard` / `DISTRIBUTIONBOARD` / `"PDU"` with `Pset_DCM_PDU`.
- **Structural Columns (`6` total)**: `600 × 600 mm` (`Z = 0..3600 mm`, grid `8400 × 8400 mm` at `X = 8400, 16800, 25200` and `Y = 8400, 16800`) modeled as `IfcColumn` / `COLUMN` with `Pset_DCM_Column`.
- **Slabs & Cold-Aisle Containment**: `35 mm` access-floor panel (`Z = -35..0`, `IfcSlab`/`FLOOR`), structural slab (`Z = -1100..-900`), ceiling slab (`Z = 3600..3800`), plus `CAC-BC` and `CAC-DE` (`4` roof panels `8400 × 1400 × 55.5 mm` at `Z = 2000..2055.5` + `8` end doors `60 × 1200 × 2055.5 mm` flush outside roof ends).
- **Sprinkler Heads (`79` total)**: `63` ceiling pendent heads at deflector `Z = +3575 mm` (`25 mm` below `+3600` soffit per `A-301` & `A-602`, with column-relocated heads `SPR-C48` at `X = 16435` and `SPR-C51` at `Y = 16435` verified from `F-101`) + `16` in-aisle heads at deflector `Z = +1900 mm` beneath `CAC-BC` and `CAC-DE`.

### Optimized MEP Routing & Hard-Gate Audit Summary
Because the overhead pathway band is `515 mm` tall (`+2600` to `+3115 mm`), stacking `CT-1` (`127 mm`) + `300 mm` TIA-569 separation + `BW-1` (`147 mm`) vertically requires `574 mm > 515 mm`. Routing `BW-1` cleanly in the authorized under-floor plenum (`A-602` Table 2, `A-301` Note 3) while keeping `CT-1` and `CHW-1` overhead eliminates crossing detours, places dry `CT-1` above wet `CHW-1`, keeps all three spines inside the `1800 mm` west service strip, and uses shared hot-aisle dual-row branches (`AB`, `CD`, `EF`) plus a south perimeter CHW branch:

| Service | Section (mm) | Tier / Elevation `Z` (mm) | Segments | Centreline Length | Min Row Coverage (strict X / 2D / 3D) |
|---|---|---|---:|---:|---|
| **CT-1 (Telecom Cable Tray)** | `603 × 127` | Overhead `2835.0 .. 2962.0` (`Zc = +2898.5`) | `5` | `58.457 m` | `83.1%` / `94.2%` / `86.5%` |
| **BW-1 (Power Busway)** | `120 × 147` | Under-Floor `-220.0 .. -73.0` (`Zc = -146.5`) | `5` | `56.360 m` | `81.9%` / `91.4%` / `89.1%` |
| **CHW-1 (Chilled Water Pipe)** | `OD 165.1` (`114.3` + `2×25.4` insul.) | Overhead `2632.45 .. 2797.55` (`Zc = +2715.0`) | `6` | `83.282 m` | `81.9%` / `93.1%` / `87.6%` |
| **Total (`L_yours`)** | — | Overhead `141.739 m` / Under-Floor `56.360 m` / Clear-Height Band `0.000 m` | `16` | **`198.099 m`** | All rows `>= 80%` (optimized from `201.58 m` baseline) |

All 31 programmatic hard-gate and diagnostic checks on the reloaded `output/model.ifc` geometry **PASSED**:
- **Schema & Modelling Contract**: IFC4, `MILLIMETRE` length units, 2D profile points only, exact spatial hierarchy & `Pset_DCM_*` sets, deterministic byte-for-byte body, `0` errors under `ifcopenshell.validate(..., express_rules=True)`.
- **Zero Hard Clashes**: `0` overlaps `> 2.0 mm` (and `0` overlaps `> 0.5 mm`) across all `329` solids using exact butt-jointed segment junctions, plus `0` clashes under a `+25.4 mm` extra double-insulation stress test on `CHW-1`.
- **Connectivity & Coverage**: Each service forms `1` connected component touching West-wall entry `(0, 9900)` (`0.00 mm` distance); every row `A..F` exceeds `80%` coverage under strict X-projection, 2D, and 3D centroid metrics; `CHW-1` reaches all `22` CRAHs within `1671.2 mm` 2D (`2394.6 mm` 3D centroid, `<= 2500 mm`).
- **Code Compliance (`1.00`)**: Min overhead bottom `Z = +2632.57 mm >= 2600 mm`; under-floor `Z = -220.0 .. -73.0 mm` (`38.0 mm >= 20 mm` below `-35 mm` panel underside); min ceiling sprinkler standoff `613.00 mm >= 460 mm` (clear of `450 mm` NFPA 13 zone); max overhead run width `603.0 mm <= 1200 mm`; min Tray–Busway separation `2908.0 mm >= 300 mm`; `0` PDU dedicated-space violations (`>= 817.5 mm` horizontal clearance to all 6 PDUs); `47` under-floor `BuswaySupport` pedestals at `<= 1410.0 mm <= 1500 mm` max spacing (`N - 1` interval check) and `10` `ServiceTermination` diagnostic caps.

### Governing Assumptions
- Chilled water is modeled as one connected DN 100 network (`165.1 mm` insulated OD solid envelope) to satisfy the single-connected-component Connectivity Gate and length efficiency objective while maintaining `>= 25.4 mm` extra clearance around the insulated OD against all other elements.
- Local element front face is `+Y` (`0°` rotation for `NORTH`, `180°` about Z for `SOUTH` about each unit's footprint centre), recorded explicitly in `Pset_DCM_*` `Facing`.