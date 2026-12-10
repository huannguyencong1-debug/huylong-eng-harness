### Fix Applied & Verified

- **Deliverable**: `submission/model.ifc` (regenerated and independently verified from raw STEP text).
- **Auditor Issue #1 Resolved**: Updated `DCD_Networks` (`#164`) `graph.edges` entry for `SUB` from `{"u": "GATE", "v": "SUB", "type": "vehicle_access", "via": "road_p1"}` (`21.000 m`) to `{"u": "GATE", "v": "SUB", "type": "vehicle_access", "via": "road_p1_gen"}` (`15.000 m <= 18.0 m`).
- **Per-Edge Schedule C `vehicle_access` Verification (all `<= 18.0 m`)**:
  - `DH_P1` via `road_p1`: `5.000 m`
  - `SUB` via `road_p1_gen`: `15.000 m`
  - `CTP` via `road_p1_ctp`: `14.213 m`
  - `GEN` via `road_p1_gen`: `15.000 m`
  - `DH_P2` via `road_p1`: `15.556 m`

### Updated Verification Summary

- **Independent STEP/IFC4 + 17-Requirement Audit**: **149/149 checks PASS** (IFC4 schema, extraction, semantic gates, per-edge `vehicle_access` proximity, and all 17 binding requirements in both Phase 1 standalone and Full Build-out).
- **Objective & Cost Caps**:
  - Phase 1: `184.93 m` (`MV = 85.00 m`, `Road = 333.09 m`) `<= 314.0 m`
  - Full Build-out: **`308.99 m`** (`MV = 209.06 m`, `Road = 333.09 m`) `<= 473.0 m` (`reference_cost = 454.7 m`)
- **MV Bus Proximity Note**: All 3 MV polylines join at the exact shared endpoint `(275.0, 207.0)`, which lies `√2 = 1.414 m` (`<= 5.0 m`) from `SUB`'s northwest corner `(276.0, 206.0)`.