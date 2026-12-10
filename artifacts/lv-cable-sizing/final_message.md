All three defects identified by the Independent Engineering Auditor have been resolved, verified programmatically (`37/37 PASSED, 0 FAILED`), and repackaged into `/filesystem/electrical__lv_cable_sizing__blind/output/submission.zip` (`45.9 KB`, 5 top-level files).

### Fixes Applied

1. **DB-2 Peak Mutual Heating Consistency (`calc_book.xlsx` `front_sheet`, Row 14)**
   - Replaced the stale hardcoded `DB-2 peak 1.31 K` text in `front_sheet` (`mutual_heating_rise_k` clause note) with the programmatically computed value **`DB-2 peak 1.54 K at E1`** (`1.535 K`), matching `design_basis.md` §5 and the independent Neher-McGrath calculation for `F-05` (`3x 600 kcmil AL` in `E1, E2, E3`).

2. **Exact Cumulative Voltage-Drop Rounding Consistency (`design_basis.md` §3 & `constraint_register.xlsx`)**
   - Programmatically interpolated all cumulative voltage-drop values in `design_basis.md` §3 prose and `constraint_register.xlsx` from the exact solver outputs (`cum_vd`), resolving both rounding mismatches:
     - `SE-1 -> F-02` (`DP-2` upstream VD inherited by `F-08, F-09, F-13`): updated `1.406%` → **`1.407%`** across `design_basis.md` §3 prose (matching `wire_schedule.csv` and `design_basis.md` JSON).
     - `SE-1 -> F-03` (Fire pump FLA cumulative VD): updated `1.338%` → **`1.339%`** in `design_basis.md` §3 prose and `constraint_register.xlsx` (`R-061`), matching `wire_schedule.csv`.

3. **Atomic Splitting & Complete Source Coverage in `constraint_register.xlsx` (74 → 92 Atomic Rows)**
   - Split every bundled multi-obligation row into single-requirement atomic rows:
     - `EDS-26 Rev 4` `3.4.4`: split max parallel sets (`6`, `sets`) and min parallel conductor size (`1/0`, `AWG`).
     - `EDS-26 Rev 4` `3.3`: split max conductor terminal size and max parallel terminals per phase.
     - `EDS-26 Rev 4` `5.4`: separated `S = 1030 W/m2`, `alpha_s = 0.6`, `h = 14.0 W/(m2.K)`, and `k_t = 1 + 0.06*(N - 3)` into four dedicated atomic rows.
     - `EDS-26 Rev 4` `5.2`: split ambient factor `k_a` (`90 deg C`) and bundling adjustment `k_g` (`3 CCC`).
     - `EDS-26 Rev 4` `5.5`: split `60 deg C` (`<= 100 A`), `75 deg C` (`> 100 A`), and the equipment listed-lug / limiting-table cap into three atomic rows.
     - `UFC 3-501-01` `3-2.7.4.3.2`: split transformer primary (`106%`) and secondary (`100%`) VD loads.
     - `UFC 3-501-01` `3-2.7.4.3.3`: split receptacle (`80%` OCPD) and lighting/appliance (`100%` connected load) VD loads.
     - `UFC 3-520-01` `3-6.3.1`: split `#6 AWG` and smaller copper requirement and `#4 AWG` and larger aluminium allowance.
     - `EDS-26 Rev 4` `3.1` & `4.2.4`: split phase vs. EGC insulation and `8 ft` termination allowance vs. total orthogonal routing rule.
     - `EDS-26 Rev 4` `6.2` & `26 05 33` `3.2`: removed the inline cross-clause citation and split into dedicated rows for one set per duct (`EDS-26 Rev 4` `6.2`) and no added ducts / empty reserved ducts (`26 05 33` `3.2`).
   - Updated `EDS-26 Rev 4` `6.1` jam-ratio prohibited range `value` to **`2.8-3.2`**.
   - Added missing source rows: `UFC 1-200-01` `1-6.2` (directing IBC NFPA 70 references to `UFC 3-501-01`), `26 05 33` `2.3` (`CT-R1` 18 in usable width, open air, direct sunlight), `26 05 33` `3.5` (single-layer tray installation), and `Cascadia 2026-1` `4.1` (`0.00393 /K` Cu and `0.00403 /K` Al resistance temperature coefficients).

### Verification Confirmation
- Re-ran `/tmp/work/verify_all.py` directly on `/filesystem/electrical__lv_cable_sizing__blind/output/submission.zip`: **37/37 checks PASSED (0 FAILED)**, confirming all 32 circuits' ampacity/VD/terminal/fill/jam/EGC/standardization gates, zero Excel formulas, exact cost agreement (`$150,510.39`), exact cross-file consistency (`DB-2 peak 1.54 K`, `F-02 1.407%`, `F-03 1.339%`), and 92 clean atomic rows in `constraint_register.xlsx` with zero thousands-separator commas and zero superseded/non-BOD documents cited as governing.