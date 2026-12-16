### Deliverable
- **`submission/model.ifc`** — Valid ISO-10303-21 (`IFC4`) STEP Physical File (`11,110` bytes, `166` entities), serialized with Python standard library only and verified via full round-trip STEP parsing and geometry/constraint re-evaluation (`/tmp/work/verify_submission.py`).

### Hard-Gate & Binding Constraint Verification (`ALL PASS` — 67/67 checks + 135-ray dense LOS audit)
All IFC4 file, extraction, semantic, schema, and geometry gates plus all **17 binding requirements** were verified directly on the parsed `submission/model.ifc` for **both Phase 1 alone and Full Build-Out**:
- **IFC4 Structure & Semantics**: 1 `IfcProject` (`SI METRE` length unit), 1 `IfcSite`, 7 `IfcBuilding` entities with `Body`/`SweptSolid` `IfcExtrudedAreaSolid` over closed simple CCW `IfcIndexedPolyCurve` profiles (zero `BoundingBox` representations), `RET` extruded below grade (`z in [-0.3, 0.0]`, `HeightM = 0.0`), unique `IfcBuildingStorey` entities inside each solid's z-range (ground at `0.0`), complete `DCD_Layout` psets (`GrossFloorAreaM2` matching `area × storeys` exactly), and valid `DCD_Networks` JSON payload on `IfcSite`.
- **Site Layout & Program Massing** (all 7 buildings strictly inside parcel with `>= 19.0 m` setback from every lot line, even exempt `BRM`/`RET`):
  - `DH_P1` (`Phase 1`, `data_hall`): `[181, 248] × [170, 238]` = `4,556 m²`, aspect `1.015 <= 2.5`, `H = 9.0 m`, 2 storeys (`0.0, 4.5 m`, `f2f = 4.50 m`), `GFA = 9,112 m² >= 7,200 m²`.
  - `DH_P2` (`Phase 2`, `data_hall`, northern zone `y >= 186`): `[107, 169] × [186, 260]` = `4,588 m²`, aspect `1.194 <= 2.5`, `H = 9.0 m`, 2 storeys (`0.0, 4.5 m`, `f2f = 4.50 m`), `GFA = 9,176 m² >= 7,200 m²`.
  - `SUB` (`Phase 1`, `substation`): `[255, 301] × [170, 196]` = `1,196 m²`, `H = 7.0 m`, 1 storey.
  - `GEN` (`Phase 1`, `generator_yard`): `[278, 301] × [238, 261]` = `529 m²`, `H = 4.0 m`, 1 storey.
  - `CTP` (`Phase 1`, `cooling_plant`): `[192, 248] × [246, 261]` = `840 m²`, `H = 4.5 m`, 1 storey.
  - `BRM` (`Phase 1`, `berm`): `[259, 301] × [222, 234]` = `504 m²`, `H = 8.0 m`, 1 storey.
  - `RET` (`Phase 1`, `stormwater_retention`): `[20, 80] × [20, 60]` = `2,400 m²`, `H = 0.0 m` (`z in [-0.3, 0.0]`), 1 storey.
- **Key Clearances & Compliance Margins**:
  - **Lot Coverage (`2.5`)**: `7.95%` (P1) / `13.07%` (`11,709 m²`, Full) `<= 15.1%` (`13,529.6 m²`).
  - **Setbacks (`2.3`)**: `>= 19.00 m` across all buildings (`>= 18.0 m`).
  - **Class H-1 Separation (`3.2`, Sched. B)**: `GEN` `>= 30.00 m` from every occupied building (`>= 28.0 m`).
  - **Wetlands (`4.1`, `4.4`)**: All buildings `>= 10.00 m` from `WET2` and `>= 12.04 m` from `WET1` (`>= 8.0 m`); road pavement edges `>= 12.00 m` from `WET1` and `>= 22.00 m` from `WET2`; zero wetland crossings by roads or MV lines.
  - **Road Access (`3.1`, `3.3`, `8.1`, `8.4`, Sched. C)**: Single South frontage gate at `(175.0, 0.0)` routing straight north through the central upland corridor (`width_m = 6.0 m`), max apparatus access distance `14.04 m <= 18.0 m`, min segment `6.0 m >= 0.5 m`, zero building footprint crossings (`>= 1.0 m` pavement-edge clearance to all buildings).
  - **Stormwater Retention (`4.2`)**: `RET = 2,400 m²` vs. `1,642.9 m²` standard / `1,702.4 m²` conservative (including `BRM`) impervious requirement (`+41%` margin).
  - **Cumulative Noise (`5.1`, `A.6`)**:
    - Phase 1 alone: `R1 = 36.26 dB(A)`, `R2 = 36.61 dB(A)` (`<= 42.35 dB(A)`, `> 5.7 dB` margin).
    - Full Build-Out: `R1 = 36.53 dB(A)`, `R2 = 36.87 dB(A)` (`<= 42.35 dB(A)`, `> 5.4 dB` margin).
  - **Visual Screening (`5.2`, `A.2`)**: All 135 sampled rays per receptor (`45` perimeter/centroid points × `z in {0, 2, 4} m` to `z_r = 1.7 m`) strictly blocked in Phase 1 alone (`DH_P1` toward `R1` with `5.23 m` worst-case vertical headroom; `BRM` toward `R2` with `4.03 m` headroom and `>= 2.10 m` lateral shadow margin).
  - **MV Power & Connectivity (`6.2`, `6.3`, `6.5`, `7.5`, `8.1`, `8.3`)**: Continuous `POI -> SUB -> DH_P1` (P1) and `SUB -> DH_P2` (P2) meeting at exact common bus `(257.0, 169.5)` (`0.50 m <= 5.0 m` from `SUB`), zero footprint crossings, total MV length `84.64 m` (P1, `>= 66.88 m` max centroid distance) and `182.91 m` (Full, `>= 145.60 m` max centroid distance).

### Optimization Summary (`1.0 × MV + 0.3 × Road`)
- **Phase 1 Weighted Cost (`7.1`)**: **`193.54`** (`MV = 84.64 m`, `Road = 363.00 m`) vs. `314.0` cap (**`38.4%` below cap**).
- **Full Build-Out Weighted Cost (`6.4`)**: **`293.61`** (`MV = 182.91 m`, `Road = 369.00 m`) vs. `473.0` cap (**`37.9%` below cap**) and `454.7` reference cost (**`35.4%` reduction vs. reference**).

### Governing Assumptions
- All non-binding distractor clauses (`2.1`, `2.4`, `4.3`, `4.5`, `6.1`, `7.2`, `8.2`) were excluded per `agent_view.json` site conditions.
- `width_m = 6.0` was used for all access roads (matching `docs/example.ifc` and standard fire-apparatus access width) and `width_m = 0.0` for `mv_power` lines.
- Conservative engineering buffers were maintained on every constraint (`>= 19 m` setbacks, `>= 30 m` `GEN` separation, `>= 10 m` wetland buffer, `<= 36.9 dB(A)` noise, and `RET` sized `41%` above conservative impervious area).