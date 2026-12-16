All three verified audit findings have been resolved in `output/solution.py`, `output/model.ifc` and `output/reconciliation.json` have been regenerated on disk, and all hard-gate and consistency checks pass:

### Fixes Applied
1. **`Pset_DCM_Rack` Electrical Load & Mass (`A-601` Cabinet Schedule)**:
   - Updated `output/solution.py` (`CABINET_IT_LOAD_KW = 8.0`, `CABINET_LOAD_W = 8000.0`, `CABINET_MASS_KG = 1363.0`) so every one of the 94 racks in `output/model.ifc` now carries `"DesignLoad_W": 8000.0`, `"ITLoad_kW": 8.0`, and `"Load_kg": 1363.0`.
2. **`Pset_DCM_CRAH` In-Row CRAH Capacity & Airflow (`A-601` CRAH Schedule)**:
   - Updated `expand_rows()` in `output/solution.py` to `"kw": 50.0, "airflow": 9000.0` so all 12 in-row CRAHs carry `"CoolingCapacity_kW": 50.0` and `"Airflow_m3h": 9000.0` (matching the 4 perimeter CRAHs at `100.0 kW` / `22000.0 m³/h`).
3. **Deterministic `IfcUnitAssignment` Ordering**:
   - Added `ua.Units = tuple(sorted(ua.Units, key=lambda u: u.id()))` in Section K of `output/solution.py`. Verified **100% byte-identical `DATA;` section** across independent subprocess runs with `PYTHONHASHSEED=1`, `42`, and `99999`.

### Verified Deliverables & Hard-Gate Status
- **`output/solution.py`** (runs in **2.93 s**, `ifcopenshell` + `numpy` + stdlib only, 100% deterministic)
- **`output/model.ifc`** (regenerated and validated)
- **`output/reconciliation.json`** (regenerated alongside model)
- **Verification (`26 / 26 PASS` + all 3 audit checks `PASS`)**:
  - `ifcopenshell.validate(..., express_rules=True)`: **0 errors**
  - All-pairs 3D clash check across all 368 solids (`67,528` pairs): **0 hard clashes (`> 2 mm`)**
  - Total optimized route length preserved at **`143.522 m`** (`CT-1 = 43.465 m`, `BUS-1 = 43.475 m`, `CHW-1 = 56.582 m`), `>= 82.0%` strict 1D row coverage, `<= 1825.8 mm` 2D / `<= 2431.0 mm` 3D CRAH reach, `310.0 mm` tray–busway separation, `>= 1955.0 mm` sprinkler clearance, zero CHW over/under any PDU, and `1340.0 mm <= 1500 mm` max busway unsupported span.