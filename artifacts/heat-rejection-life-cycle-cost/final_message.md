The complete, globally optimized 95% CD deliverable package for the Papago Federal Center condenser water heat rejection replacement has been written and verified at:

- **`/filesystem/final_batch4__mechanical_task3_ct_heat_lcc__blind/output/submission.zip`** (8 files, 106,772 bytes)

### Deliverables Inside `submission.zip`
1. **`CT_SCHEDULE_CUP.dxf`**, **`CT_SCHEDULE_ANNEX.dxf`**, **`CT_SCHEDULE_LAB.dxf`** — Native DXF R2010 drawings in feet using `M-401 Revision C` plan coordinates, containing required layers `M-CTWR-SCHD` (`<TAG> <KEY> <VALUE>` cell and plant rows), `M-CTWR-PLAN` (exact closed rectangular support-frame `LWPOLYLINE` per installed cell), and `G-TBLK` (title block with Revision C), plus reference equipment zone, framing zone, and OAI geometry.
2. **`CT_CALC_CUP.xlsx`**, **`CT_CALC_ANNEX.xlsx`**, **`CT_CALC_LAB.xlsx`** — Five-sheet calculation workbooks (`DesignPoint` reporting achieved equipment performance, `OffDesign` with all 180 Phoenix POR scenario bins summing to `8,760.0 hr/yr`, `WaterBalance`, `Energy`, and `LifeCycleCost`) with zero blanks, zero placeholders, and zero formula/NaN errors.
3. **`constraint_register.csv`** — 130 atomic constraint rows (`id,document,clause,requirement,value,items_bound`) covering every governing requirement across adopted standards, project criteria, drawings, schedules, site letters, RFIs, submittals, and EnergyPlus reference files, with **zero** rows citing superseded, cancelled, or non-adopted documents as authority.
4. **`design_basis.md`** — Concise design basis including the exact machine-parsed `GOVERNING CONSTRAINT` lines for CUP, ANNEX, and LAB, the three `CONFLICT 1–3` resolution lines, climatic/freeze determinations, evaporation formulation (`SATURATED-EXIT`), methodology, and optimization margins.

---

### Selected Plant Designs & Optimization Summary

| Parameter | CUP | ANNEX | LAB |
|---|---|---|---|
| **Cell Model & Count** | `4 × CTX-0600-S` | `4 × CTX-0600-S` | `3 × CTX-0900-H` |
| **Material / Eliminator / Motor** | `SS-304` / `DE-2` (0.002%) / 20 hp Prem (91.7%) | `SS-304` / `DE-2` (0.002%) / 20 hp Prem (91.7%) | `SS-304` / `DE-2` (0.002%) / 20 hp Prem (91.7%) |
| **Design Flow (`GPMTOTAL` / per cell)** | `1,800 gpm` (`450 gpm/cell`, `WFR = 0.7500`) | `1,800 gpm` (`450 gpm/cell`, `WFR = 0.7500`) | `2,025 gpm` (`675 gpm/cell`, `WFR = 0.7500`) |
| **Achieved Design CWS / CWR / Range / Approach** | `85.36 / 98.02 / 12.66 / 5.36 °F` | `85.69 / 99.38 / 13.68 / 5.69 °F` | `85.99 / 100.58 / 14.60 / 5.99 °F` |
| **Scheduled `CWSDESIGN` / `APPROACHDESIGN`** | `86.0 °F` / `6.0 °F` | `86.5 °F` / `6.5 °F` | `87.0 °F` / `7.0 °F` |
| **Reset Schedule (`CWSMIN` / `CWSOFFSET`)** | `65.4 °F` / `+11.5 °F` | `79.5 °F` / `+11.5 °F` | `57.5 °F` / `+8.7 °F` |
| **COC (Scheduled / Max Allowable / PSI)** | `4.14` / `4.1421` / `5.6004` | `4.00` / `4.0009` / `5.6002` | `3.87` / `3.8794` / `5.6019` |
| **N-1 Redundancy Cap @ 81 °F (vs Load)** | `905.2 tons` (≥ `820 t`, ECW `88.87 °F`) | `932.9 tons` (≥ `880 t`, ECW `89.35 °F`) | `1,207.3 tons` (≥ `1,070 t`, ECW `91.20 °F`) |
| **Annual Plant Energy (`kWh/yr`)** | `2,286,401` | `3,646,160` | `3,486,936` |
| **Peak Coincident Demand / MCC Limit (`kW`)** | `515.07 / 528.00` | `570.73 / 590.00` | `633.86 / 641.14` (RFI-034 net) |
| **Annual Makeup / Allocation (`kgal/yr`)** | `9,569.1 / 10,300` | `12,578.6 / 12,600` (PW-LTR-019) | `16,945.7 / 17,400` |
| **Peak-Day Makeup / Blowdown (`gal/day`)** | `49,050` (≤ `58,000`) / `12,213` (≤ `14,500`) | `52,850` (≤ `62,000`) / `13,183` (≤ `15,800`) | `74,078` (≤ `80,000`) / `19,098` (≤ `20,800`) |
| **Investment / LCC / Basic Design LCC (USD)** | `$667,960` / `$5,645,560` / `$5,891,393` | `$667,960` / `$7,639,771` / `$7,900,880` | `$855,780` / `$7,774,700` / `$8,064,008` |
| **Net Savings (USD)** | **`$245,833.55`** (`100.0%` of `NS*`) | **`$261,109.82`** (`99.45%` of `NS*`) | **`$289,307.83`** (`99.997%` of `NS*`) |
| **Governing Constraint (Relative Margin)** | `electrical capacity (0.0245)` | `water allocation (0.0017)` | `electrical capacity (0.0114)` |

---

### Verification & Governing Assumptions
- **Hard-Gate Verification (`verify_submission.py`):** Unpacked `output/submission.zip` from scratch and confirmed **0 failures** across all 180+ checks covering DXF schema/layers, support-frame geometry, `M-401 Rev C` equipment zone & OAI separations (≥ 25 ft), `S-401 Rev C` single-zone bearing & psf limits, `VD-01` inter-cell and perimeter air-inlet clearances, `YorkCalc` validity envelope (`WFR`, `Range`, `Approach`, `L/G`) across design point, N-1 redundancy, and all 180 bins, water chemistry (`PSI ≥ 5.60` at achieved design CWR, silica limit `9.375`), `PW-LTR-014`/`PW-LTR-019` annual and peak-day water/blowdown caps, `E-601`/`RFI-034` MCC spare capacities, `10 CFR 431.25(h) Table 5` motor efficiency, `23 65 00` sound/drift/material rules, workbook internal arithmetic, `constraint_register.csv` integrity, and `design_basis.md` conflict/governing-constraint formatting.
- **Key Engineering Decisions & Governing Basis:**
  - **Weather & Freeze Basis:** Phoenix Sky Harbor LCD 2022–2024 (`FM-15`/`FM-16` only), mean station pressure `28.7221 inHg` (`97,264.08 Pa`); design WB `75.0 + 5.0 = 80.0 °F` (`UFC 3-410-01 2-4.2.4`), N-1 redundancy WB `76.0 + 5.0 = 81.0 °F` (`GSA PBS-P100 5.1.3`, `RFI-031`), 99.6% DB `41.0 °F > 32.0 °F` (`BASINHEATER = NO`).
  - **Evaporation Formulation:** `SATURATED-EXIT` (verbatim EnergyPlus moist-air routine with `DC-02 7` water density formula) used consistently for workbook water balances, allocation checks, and `EC-01` LCC pricing (notably required for ANNEX to comply with the amended `12,600 kgal/yr` `PW-LTR-019` cap).
  - **LCC Basis:** 2025 NIST Handbook 135 (`NISTIR 85-3273-40`) DOE FEMP 3.0% real discount rate (`i = 1.5%`), 1-year construction + 25-year service (`StudyPeriod_yr = 26`), delayed factors `UPVStarElectricity = 15.335223`, `UPVNonFuel = 16.905969`, and `UPVStarWater = 21.777005` (`e_real = 1.035/1.015 - 1 = 1.9704%`). `SS-304` (25-year life, no replacement) and `DE-2` strictly dominate `FRP-PV`, `SS-316`, and `DE-3` across all three plants.