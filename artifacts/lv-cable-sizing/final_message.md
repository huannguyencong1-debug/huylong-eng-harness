The completed, globally optimized low-voltage wire schedule package for **Project P-4210 (Building 4210, Consolidated Support Facility)** has been generated, verified against all hard safety and schema gates, and archived to:

- **`/filesystem/electrical__lv_cable_sizing__blind/output/submission.zip`** (`43,530 bytes`, 5 top-level files):
  1. `wire_schedule.csv` — 32 circuits, exact 27-column schema, verified lengths (`E-611`–`E-616` + `E-618` + `16 ft`), ampacities, EGCs, raceways/ducts, voltage drops, and governing constraints.
  2. `E-621_wire_schedule.dxf` — Contract sheet `E-621` (`R2010` DXF) with `P-4210` / `E-621` title block, abbreviation legend, and 32 fixed-width `TEXT` schedule rows matching `wire_schedule.csv` in exact column order, circuit designation, and conductor size.
  3. `calc_book.xlsx` — Exactly 3 sheets (`front_sheet`, `duct_assignment`, `cost_ledger`), stored values only (zero formulas, zero errors), including all 17 mandatory front-sheet parameters plus the rejected native-soil resistivity row (`0.95 K·m/W`), all 11 duct-set assignments, and penny-reconciled material/labor cost ledger.
  4. `design_basis.md` — Opens with the required fenced JSON block (`codes_of_record`, `environment`, `sources`, `voltage_drop`, `cost`, `duct_assignment`, `mutual_heating_rise_k`) followed by the complete engineering narrative covering precedence, provenance, voltage-drop allocation and transformer inheritance, `SE-1` sizing, duct-bank placement/mutual heating, material/tray/5-size standardisation, and cost reconciliation.
  5. `constraint_register.xlsx` — 101 atomic, single-obligation code-compliance rows (`req_id, document, clause, requirement, value, unit, kind, applies_to, resolution`), stored values only, zero thousands-separator commas in numbers, and zero superseded or non-BOD documents (`EDS-26 Rev 2`, `E-601 Rev A`, `Meridian Cable MC-BW-2025`) cited as governing.

---

### Hard-Constraint Verification Summary (`/tmp/work/assert_submission.py`)
All **47 automated hard-gate and cross-file consistency assertions PASSED**:
- **Codes of Record**: `UFC 1-200-01` (Change 4, 17 Dec 2024) adopting **IBC 2024** and **NFPA 70 (NEC) 2023** (via `UFC 3-501-01`), plus `UFC 3-520-01` and `EDS-26 Rev 4`; most-restrictive requirement governs.
- **Ampacity Basis**: Calculated under engineering supervision per **NFPA 70 Article 310 (`310.14(B)`)** on basis-of-design **Cascadia Wire 2026-1** data, capped at `60 °C` / `75 °C` termination ratings (including `LP-1`'s `60 °C` lugs on `F-07` and `B-01`–`B-10`). Every circuit passes under both published table values and Cascadia's §4.1 heat-balance formula (including upgrading `B-15` from `1x #3 AL` to `1x #4 CU` for `+13.8%` ampacity margin at `+$137`).
- **Underground Duct Banks (`LF = 1.0`, `Ta_e = 27.45 °C`, `rho_e = 0.60 K·m/W`, `rho_c = 0.55 K·m/W`)**:
  - **`DB-1` (10 available `D1`–`D10`; `D11`, `D12` reserved & empty)**: `SE-1` (`6x 500 kcmil CU`, `2088.7 A >= 2000 A`, `1.04%` VD) placed in `D1, D2, D5, D6, D9, D10`; Column 3 (`D3, D7`) left empty as an 18-inch thermal separation buffer; `F-10` (`2x 500 kcmil AL`, `604.5 A >= 600 A`, `2.78%` cumulative VD) placed in `D4, D8`. Worst-case `DB-1` mutual heating rise `dT_m = 31.09 K` at `D6`; passes under both bank-center `L = 44.8 in`, grid-center `L = 45.0 in`, individual duct depths `L_i`, and 365-day/366-day earth ambients.
  - **`DB-2` (3 available `E1`–`E3`; `E4` reserved & empty)**: `F-05` (`3x 600 kcmil AL`, `EGC = 250 kcmil CU` per `250.122(B)`, `1008 A >> 400 A`, `1.54%` VD, `dT_m = 1.54 K`) occupies `E1, E2, E3`.
- **Roof Cable Tray `CT-R1` (`46 °C`, `S = 1030 W/m²`, `alpha_s = 0.6`, `h = 14.0 W/(m²·K)`)**: All four roof circuits (`F-04`, `F-12` at `2x 4/0 AL`; `F-08`, `F-13` at `1x 4/0 AL`) share `4/0 AL` with `N_tray = 18 CCC` (`> 10%` ampacity margin) and total cable OD sum **`12.206 in`** including all 6 EGCs (`10.404 in` phase-only), well below the `16.20 in` (`90%` of `18 in`) limit.
- **Voltage Drop (`start_point = T-1 secondary lugs`, `transformer_reset = false`)**:
  - All feeder chains `<= 3.0%` (`MSB-1 = 1.04%`, `DP-2 = 1.41%`, `K-13 = 1.57%`, `MCC-1 = 2.58%`, `DP-3 = 2.58%`, `LP-1 = 2.77%`, `ATS-1 = 2.78%`).
  - All branch and equipment circuits `<= 3.0%` own and `<= 5.0%` cumulative (worst non-fire-pump load: `B-17` at `4.93%`, `B-06` and `B-09` at `4.86%`), with **zero reduced termination tails** required anywhere in the project.
  - Fire pump `F-03` (`NFPA 70 Art. 695`): `1.34%` at `96 A` FLA (`<= 5.0%`) and `2.71%` at `543 A` LRA (`<= 15.0%`).
- **Standardisation, Raceway & EGC Gates**: Exactly **5** distinct large phase sizes (`> #1 AWG`): `4/0`, `300 kcmil`, `400 kcmil`, `500 kcmil`, `600 kcmil`; all `#6 AWG` and smaller phase conductors and all 32 EGCs are Copper; proportional `NFPA 70 250.122(B)` EGC upsizing applied on every upsized circuit; all interior RSC trade sizes `>=` Cascadia §4.4 reference sizes with fill `<= 40%` (max `19.2%`) and jam ratio clear of `[2.8, 3.2]` (min `3.87`).

---

### Optimization & Installed Cost Summary
Exhaustive global optimization across all `C(11, 5) = 462` five-large-size subsets, all `DB-1`/`DB-2` duct placements, all `CT-R1` parallel-set combinations, and all coupled feeder/branch VD splits achieved:
- **Total Conductor Length (Phase + EGC)**: **`40,888 ft`** (`>= 38,000 ft` -> triggers **6% campus quantity break**, saving **`$5,973.92`** on conductor material and labor).
- **Net Conductor Cost**: `$93,591.47` (`$99,565.39` gross less `$5,973.92` discount)
- **Terminations Cost**: `$11,932.24` (`116 set-ends`)
- **Interior RSC Raceway Cost**: `$45,213.98` (`4,104 ft`; existing `DB-1`, `DB-2`, `CT-R1` = `$0.00`)
- **Total Installed Cost**: **`$150,737.69`** (`$97,061.14` material + `$53,676.55` labor), reconciled to the exact cent across `calc_book.xlsx`, `design_basis.md`, and independent recomputation from `wire_schedule.csv`.

### Governing Assumptions Noted
- `SE-1` voltage-drop load is `1600 A` (main OCPD rating, explicitly accepted per `EDS-26 Rev 4` §2.3 and declared on `wire_schedule.csv`).
- All 32 circuits terminate directly within listed equipment lug size and terminal-count limits (`P-4210 Equipment Schedule`) without reduced termination tails.
- `tray_sum_od_in` on `front_sheet` conservatively includes both phase and EGC single-conductor cables (`12.206 in <= 16.20 in`), with phase-only (`10.404 in`) reported on an adjacent row.