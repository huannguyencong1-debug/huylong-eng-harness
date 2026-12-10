# Electrical Power & Solar PV Interconnection Reference Handbook

## 1. NEC (NFPA 70) Low-Voltage & Medium-Voltage (13.8 kV) Cable Sizing

### Minimum Required Ampacity & Continuous Load Rule
- **Feeder / branch circuit sizing (NEC 210.20, 215.2, 240.4):**
  - Standard (80%-rated) OCPD: `I_amp_req >= 1.25 * I_cont + 1.00 * I_noncont` (continuous = expected to run `>= 3 hours` continuously).
  - Full-load current:
    - 1-Phase: `I = P / (V_LL * PF)` or `S / V_LL`
    - 3-Phase: `I = P / (sqrt(3) * V_LL * PF)` or `S / (sqrt(3) * V_LL)`
  - Motor circuits (NEC 430.22 / 430.24): single motor `1.25 * FLA` (from NEC Tables 430.247–430.250, NOT motor nameplate, for conductor sizing!); multi-motor feeder `1.25 * FLA_largest + sum(FLA_others)`.
- **Dual-check termination temperature rule (NEC 110.14(C)) — CRITICAL TRAP:**
  1. *Terminal limit check:* Select cable so its **un-derated** ampacity in the **75°C column** (for circuits `> 100 A` or `> #1 AWG`, or `<= 100 A` when equipment terminals are listed 75°C; otherwise **60°C column**) is `>= I_amp_req`.
  2. *Derated ambient/fill check:* Start from the **90°C column** (for THHN/THWN-2/XHHW-2 insulated conductors), multiply by all derating factors (`I_derated = I_90C * F_temp * F_fill`), and verify `I_derated >= I_load_actual`. Then apply **NEC 240.4(B) / 240.4(C)** for OCPD coordination: for **OCPD `<= 800 A`** (NEC 240.4(B), when eligible), you **may round up** to the next higher standard OCPD rating (`I_OCPD > I_derated` allowed); for **OCPD `> 800 A`** (NEC 240.4(C)), rounding up is **prohibited** and **`I_derated >= I_OCPD`** is mandatory!
  3. Effective allowable ampacity is `I_eff = min(I_term_col, I_90C * F_temp * F_fill)`. Never exceed the terminal temperature rating!

### Ampacity Correction & Adjustment Factors
- **Ambient temperature `F_temp` (NEC Table 310.15(B)(1), 30°C base):**
  - 90°C insulation: `31–35°C -> 0.96`, `36–40°C -> 0.91`, `41–45°C -> 0.87`, `46–50°C -> 0.82`, `51–55°C -> 0.76`.
  - Rooftop exposed conduit: verify whether NEC 310.15(B)(2) ambient adder (`+33°C` if `< 7/8 in` above roof in older editions; NEC 2017/2020/2023 keeps `+33°C` ONLY when `<= 7/8 in` above roof).
- **Conduit bundling `F_fill` (NEC Table 310.15(C)(1)):**
  - `1–3` current-carrying conductors (CCC): `1.00`; `4–6`: `0.80`; `7–9`: `0.70`; `10–20`: `0.50`; `21–30`: `0.45`.
  - **Neutral conductor trap (NEC 310.15(E)):** In a 3-phase 4-wire wye circuit supplying mainly nonlinear loads (VFD/IT/LED harmonics), the neutral COUNTS as a CCC (so 4 CCCs per circuit -> `0.80` derating!). In balanced linear 3-phase wye loads, neutral carries only imbalance and is not counted.
- **Conduit fill area (NEC Ch. 9 Table 1):** `1` wire `<= 53%`, `2` wires `<= 31%`, `3+` wires `<= 40%` of conduit internal area (`60%` for nipples `<= 24 in`). Check jam ratio (`D_conduit / d_cable` between `2.8` and `3.2` for 3 equal cables risks jamming during pulls!).
- **Equipment Grounding Conductor (EGC — NEC 250.122):** Size from OCPD rating using Table 250.122; **if ungrounded phase conductors are upsized for voltage drop, NEC 250.122(B) requires upsizing the EGC proportionally by circular mil ratio!**

### Quick Reference — NEC Table 310.16 (Copper, 30°C Ambient, <=3 CCC) & Table 250.122 EGC
| Size (AWG / kcmil) | Area (`kcmil`) | `60°C` (A) | `75°C` (A) | `90°C` (A) | Cu EGC Rating (Table 250.122) |
|---|---:|---:|---:|---:|---|
| `14 AWG` * | `4.11` | `15` | `20` | `25` | `<= 15 A` OCPD (`14 AWG` Cu EGC) |
| `12 AWG` * | `6.53` | `20` | `25` | `30` | `<= 20 A` OCPD (`12 AWG` Cu EGC) |
| `10 AWG` * | `10.38` | `30` | `35` | `40` | `<= 60 A` OCPD (`10 AWG` Cu EGC) |
| `8 AWG` | `16.51` | `40` | `50` | `55` | `<= 100 A` OCPD (`8 AWG` Cu EGC) |
| `6 AWG` | `26.24` | `55` | `65` | `75` | `<= 200 A` OCPD (`6 AWG` Cu EGC) |
| `4 AWG` | `41.74` | `70` | `85` | `95` | `<= 300 A` OCPD (`4 AWG` Cu EGC) |
| `3 AWG` | `52.62` | `85` | `100` | `115` | `<= 400 A` OCPD (`3 AWG` Cu EGC) |
| `2 AWG` | `66.36` | `95` | `115` | `130` | `<= 500 A` OCPD (`2 AWG` Cu EGC) |
| `1 AWG` | `83.69` | `110` | `130` | `145` | `<= 600 A` OCPD (`1 AWG` Cu EGC) |
| `1/0 AWG` | `105.6` | `125` | `150` | `170` | `<= 800 A` OCPD (`1/0 AWG` Cu EGC) |
| `2/0 AWG` | `133.1` | `145` | `175` | `195` | `<= 1000 A` OCPD (`2/0 AWG` Cu EGC) |
| `3/0 AWG` | `167.8` | `165` | `200` | `225` | `<= 1200 A` OCPD (`3/0 AWG` Cu EGC) |
| `4/0 AWG` | `211.6` | `195` | `230` | `260` | `<= 1600 A` OCPD (`4/0 AWG` Cu EGC) |
| `250 kcmil` | `250` | `215` | `255` | `290` | `<= 2000 A` OCPD (`250 kcmil` Cu EGC) |
| `300 kcmil` | `300` | `240` | `285` | `320` | — |
| `350 kcmil` | `350` | `260` | `310` | `350` | `<= 2500 A` OCPD (`350 kcmil` Cu EGC) |
| `400 kcmil` | `400` | `280` | `335` | `380` | `<= 3000 A` OCPD (`400 kcmil` Cu EGC) |
| `500 kcmil` | `500` | `320` | `380` | `430` | `<= 4000 A` OCPD (`500 kcmil` Cu EGC) |
| `600 kcmil` | `600` | `350` | `420` | `475` | — |
| `750 kcmil` | `750` | `400` | `475` | `535` | — |

*\*NEC 240.4(D) small-conductor OCPD caps: `#14 -> 15 A`, `#12 -> 20 A`, `#10 -> 30 A` (unless motor/HVAC exception applies). For Aluminum/CCA conductors, always use the separate NEC Table 310.16 Al columns (typically ~2 AWG sizes larger than Cu).*

### Medium-Voltage (13.8 kV / 5–35 kV) Cable & Underground Duct-Bank Sizing
- Governed by **NEC Article 311** (formerly 310.60), **IEEE 835**, and **Neher-McGrath** (`I = sqrt((T_c - (T_a + Delta_T_d)) / (R_dc * (1 + Y_c) * R_ca))`).
- Key MV parameters for 15 kV class (13.8 kV nominal, 100% vs. 133% insulation level for grounded vs. ungrounded/impedance-grounded systems, MV-105 EPR/XLPE shielded):
  - Check **soil thermal resistivity `rho`** (`90 °C·cm/W` baseline; higher dry/sandy soil `120–150` drastically cuts ampacity!), minimum cover depth (**NEC Table 300.50** for `> 1,000 V` to `22 kV`: **`30 in`** direct-buried, **`18 in`** rigid nonmetallic conduit encased in `>= 2 in` concrete; check vehicular/driveway `24 in` and `> 22 kV` columns), ambient earth temperature (`20°C` base), **load factor `LF`** (`100%` continuous vs. `75%` cyclic), and **mutual heating** from all loaded circuits in a multi-way duct bank (`3x3`, `2x4`, etc. — center ducts run hottest!).
  - Account for **shield circulating current losses** when single-conductor shielded cables are solidly bonded at both ends (or specify single-point / cross-bonding with surge voltage limiters on long runs).
  - Minimum bending radius: `>= 12 * D_overall` for shielded MV cables (ICEA/NEC 300.34).

---

## 2. Voltage Drop Calculations (1-Phase & 3-Phase with R and X)

- **Effective AC impedance (NEC Ch. 9 Table 9, ohms per 1,000 ft):**
  - `Z_eff = R_ac * cos(theta) + X_L * sin(theta)`, where `cos(theta) = PF`, `sin(theta) = sqrt(1 - PF^2)`.
  - **1-Phase (2-wire):** `V_drop = 2 * I * (L / 1000) * Z_eff`, `%VD = (V_drop / V_nominal) * 100%`.
  - **3-Phase (line-to-line):** `V_drop = sqrt(3) * I * (L / 1000) * Z_eff`, `%VD = (V_drop / V_LL) * 100%`.
  - **Exact vector check** (needed for large cables with high `X/R` or heavy voltage drop):
    `V_S = sqrt((V_R * cos(theta) + I*R_tot)^2 + (V_R * sin(theta) + I*X_tot)^2)` (per-phase; multiply by `sqrt(3)` for 3-phase L-L).
  - **Parallel conductors (`N_p` sets per phase):** Divide `R_ac` and `X_L` by `N_p` (or divide `I` by `N_p` per run).
- **Conduit & temperature adjustments:**
  - Steel conduit increases both `X_L` and AC skin/proximity `R_ac` relative to PVC or aluminum conduit! Always pick the matching Table 9 column (PVC vs. Al vs. Steel).
  - Temperature adjustment of conductor resistance from `T_1` (75°C in Table 9) to operating temperature `T_2`:
    `R_T2 = R_T1 * (234.5 + T_2) / (234.5 + T_1)` (Copper); use `228.1` for Aluminum.
- **NEC recommended limits (Informational Notes 210.19, 215.2):** `<= 3.0%` for feeder or branch circuit individually; `<= 5.0%` combined feeder + branch circuit. Motor starting voltage dip typically limited to `<= 10–15%` at motor terminals.

---

## 3. Short-Circuit Current & Thermal Withstand

- **Available fault current (3-phase bolted):**
  - Infinite-bus transformer secondary upper bound: `I_sc,sym = I_FLA / Z_pu` (where `Z_pu = %Z / 100`).
  - Including utility impedance (`MVA_sc`) + transformer + feeder cable: sum `R_pu` and `X_pu` on common `MVA_base` (`Z_base = kV_LL^2 / MVA_base`), then `I_sc = I_base / sqrt(R_tot^2 + X_tot^2)`.
  - Verify OCPD interrupting rating `AIC >= I_sc,available` (NEC 110.9) and equipment short-circuit current rating `SCCR >= I_sc` (NEC 110.10).
- **Cable adiabatic short-circuit thermal withstand (ICEA P-32-382):**
  - Copper (Cu, temperature constant `234`): `(I_sc / A_cmil)^2 * t = 0.0297 * log10((T_2 + 234) / (T_1 + 234))`
  - Aluminum (Al, temperature constant `228`): `(I_sc / A_cmil)^2 * t = 0.0125 * log10((T_2 + 228) / (T_1 + 228))`
  - *(Typical `T_1 -> T_2`: `90°C -> 250°C` for XLPE/EPR; `75°C -> 150°C` for PVC/THWN.)*
  - IEC 60949 equivalent: `I_sc * sqrt(t) <= k * S_mm2` (`k = 143` Cu XLPE `90->250°C`, `115` Cu PVC `70->160°C`, `94` Al XLPE).
  - Check conductor AND metallic shield fault withstand against actual upstream relay/breaker/fuse clearing time `t` (for fast current-limiting fuses/MCCBs `< 0.1 s`, check manufacturer let-through `I^2*t`).

---

## 4. Electrical CSI MasterFormat Specs (Div. 26) & BOM Audit

- **3-Part CSI SectionFormat discipline:**
  - *Part 1 — General:* Summary, References (NEC, UL, NEMA, IEEE, NETA ATS), Submittals (shop drawings, short-circuit/arc-flash studies), Quality Assurance, Closeout/Warranty.
  - *Part 2 — Products:* Basis-of-design & approved equivalents, ratings (voltage, bus ampacity, bracing/SCCR, NEMA enclosure, copper vs. aluminum bus), accessories, factory tests.
  - *Part 3 — Execution:* Installation, separation/clearances, labeling/arc-flash placards, Field Quality Control (NETA ATS Megger insulation resistance, hi-pot/VLF testing for MV cables, contact resistance, torque witness), Commissioning.
- **Core Division 26 numbering:** `26 05 13` MV Cables, `26 05 19` LV Conductors, `26 05 26` Grounding & Bonding, `26 05 33` Raceways & Boxes, `26 05 73` Power System Studies (SC/Coord/Arc Flash), `26 12/13` MV Transformers/Switchgear, `26 24` Switchboards/Panelboards, `26 27/28` Wiring Devices/OCPD, `26 32/36` Generators/ATS, `26 51/56` Lighting.
- **Electrical BOM device takeoff, underground MV routing & live-workbook discipline:**
  1. Cross-check 100% of switchgear, transformers, panels, disconnects, VFDs, and feeder schedules between One-Line Diagram, Panel Schedules, Floor Plans, and BOM; verify enclosure ratings (`NEMA 1`/`3R`/`4/4X`), spare vs. space breakers, and pull-box vs. elbow takeoff (**a pull box at a 90° turn replaces rigid elbows—never double-count elbows at pull-box corners**).
  2. **Underground MV conveyance hard gates:** Cross existing buried utilities near-perpendicular (`>= 60–90°`, never shallow oblique cuts) holding full crossing cover (`>= 12 in` vertical edge-to-edge from verified SUE/pothole depths) for `>= 5 ft` beyond both outer edges; check **continuous segment-to-segment edge-to-edge clearance** (ductbank half-width + utility radius, never vertex-only); place manholes/pull-boxes at sharp deflections (`> 45°`/`> 90°`), within max pulling span (`<= 600 ft`), AND within required proximity to riser poles/transformers/entries (even when total run `< 200 ft`); always re-run ALL geometric/safety gates after any late cost-cutting route edit.
  3. **Motor-circuit NEC 250.122(B) EGC edge case:** When a motor circuit (`I_des = 1.25 * FLA` < OCPD) is upsized for voltage drop, Table 250.122 base EGC can exceed `min_ampacity_phase`, making literal circular-mil scaling `A_egc * (A_phase / A_min_phase)` exceed `A_phase`. Check the governing project spec verbatim before applying a 250.122(A) cap and document the exact code interpretation in the Basis of Design.
  4. **CSI MasterFormat editing discipline:**
     - *Never cite design criteria in contract specs*: translate owner design criteria, OPR/BOD, SOW, and criteria manuals (e.g., UFCs) into explicit contractor requirements—never leave criteria IDs or wrong agency names inside edited spec sections.
     - *Edit Part 2 & Part 3 articles in place*: insert equipment ratings directly inside their own Part 2 product article (never prepend generic summaries or splice by raw paragraph index under the wrong heading) and delete excluded product/study/test articles completely.
     - *Reference & cross-reference parity*: programmatically verify Part 1 `REFERENCES` equals cited body standards (`listed == cited`, zero orphans), every `Section XX XX XX` cross-reference exists in the project manual with its exact full title verbatim, every submittal line carries the exact required approval/reviewer action code, and zero XML fused-word glitches or unresolved brackets remain.
  5. **Basis-of-Design & live-spreadsheet completeness:** Explicitly document BOTH active AND non-binding conditional governing rules (e.g., terminal tap-reduction limits, spare capacity `%`, starting-dip limits, rejected superseded revisions/catalogs) in narrative prose, and keep one atomic requirement per compliance-register row. In cost/takeoff workbooks, link every extended cost cell by live Excel formula to rate/markup tabs (never paste static Python floats in Takeoff dollar columns), recalculate via headless LibreOffice, and verify `propagates == True` & `dead_input_sheets == []`.

---

## 5. IEEE 1547 & Utility Solar PV Interconnection

- **Capacity rating trap:** Interconnection tiers, utility screening thresholds, and inverter export limits are governed by **aggregate AC inverter nameplate (`kW_AC` / `kVA_AC`)**, NOT DC module array `kW_DC` (typical DC/AC ratio 1.15–1.35). State both explicitly!
- **IEEE 1547-2018 / FERC SGIP Supplemental Review Screens:**
  - *Fast Track Penetration Screen:* Aggregate DER `<= 15%` of line section annual peak load (fails -> triggers Supplemental Review).
  - *Screen M (Minimum Daytime Load — MDL):* Aggregate DER `<= 100%` of minimum daytime load on the line section (avoids reverse power flow through line regulators/reclosers lacking bidirectional sensing).
  - *Screen N (Voltage & Power Quality):* Steady-state voltage rise `Delta_V <= 3%` (or within ANSI C84.1 Range A `+/-5%`), rapid voltage change/flicker `<= 3%` on cloud transients or inverter trip.
  - *Screen O (Safety & Reliability):* Fault current contribution (inverter-based DER typically `1.1–1.2x` rated current) must not disrupt utility fuse/recloser coordination (`<= 10%` fault increase) or cause temporary overvoltage (`3V0` effective grounding check on MV utility interconnections); anti-islanding per UL 1741 SA/SB & IEEE 1547.1.
- **Feeder Hosting Capacity, Witness Test, Backfeed & PTO Checklist:**
  - *Pre-construction / Engineering package:* PE-stamped three-line/one-line diagram, site plan showing utility-accessible lockable visible-open AC disconnect, UL 1741 SB / IEEE 1547-2018 Category II/III ride-through & Volt-VAR/Volt-Watt setting sheet, transformer winding configuration (`Yg-Yg` vs. `Delta-Yg` — watch ground-fault overvoltage!), relay coordination & trip matrix.
  - *Commissioning & Witness Test package:* Insulation resistance & polarity tests, AC/DC VOC & IV curves, protective relay injection tests, witnessed **loss-of-grid anti-islanding test** (cease to energize within `<= 2.0 s`), **reconnect delay verification** (`>= 300 s / 5 min` after grid restoration), export curtailment / zero-export controller verification (if limited export).
  - *Backfeed energization & PTO:* LOTO isolation clearance, utility revenue bidirectional meter installation, AHJ electrical final inspection sign-off, finalized as-built one-line, utility written **Permission to Operate (PTO)** before leaving system energized for commercial export.

### Common Electrical & Solar Audit Traps
| Audit Trap | Consequence | Prevention |
|---|---|---|
| Sizing terminal ampacity from the `90°C` column | Terminal overheating; NEC 110.14(C) violation | Always enforce `I_eff = min(I_75C, I_90C * F_temp * F_fill)` |
| Ignoring `X_L` or steel conduit in voltage drop | Underestimates VD on `#2/0`–`500 kcmil` feeders by `25–60%` | Always use `R_ac * cos(theta) + X_L * sin(theta)` with conduit column |
| Forgetting NEC 250.122(B) EGC upsize | Undersized ground fault path on long feeders | Multiply Table 250.122 EGC cmil by `(A_actual / A_min_phase)` |
| Omitting mutual heating / soil `rho` in MV duct banks | Thermal runaway in center ducts at `13.8 kV` | Apply Neher-McGrath / IEEE 835 with exact `rho`, `LF`, duct layout |
| Using DC `kW_DC` instead of AC `kW_AC` for screens | Wrong utility tier, wrong MDL penetration ratio | Base all interconnection & tariff checks on aggregate AC inverter kW |
| Skipping `3V0` grounding check on MV solar tie-in | Temporary overvoltage (TOV) damages utility arresters | Verify transformer vector group and effective grounding ratio (`X0/X1 <= 3`) |
| Pasting Python floats in Takeoff/BOQ dollar columns | Formulas fail live input-perturbation propagation | Link Takeoff rows via live `INDEX/MATCH` formulas + LibreOffice recalc |
| Citing design criteria (UFC/OPR) or leaving orphan CSI refs | Hard spec format/exclusion failure (`listed != cited`) | Edit Part 2/3 in place, delete excluded articles, run `scan_corpus_obligations` |
| Shallow oblique MV crossings or deleting riser manholes | Breaks horizontal clearance / pulling-box hard gates | Cross near `90°`, keep riser/deflection manholes, re-gate after edits |
