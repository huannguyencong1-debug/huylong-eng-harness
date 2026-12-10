# Electrical Power & Solar PV Interconnection Reference Handbook

## 1. NEC (NFPA 70) Low-Voltage & Medium-Voltage (13.8 kV) Cable Sizing

### Minimum Required Ampacity & Continuous Load Rule
- **Feeder / branch circuit sizing (NEC 210.20, 215.2, 240.4):**
  - Standard (80%-rated) OCPD: `I_amp_req >= 1.25 * I_cont + 1.00 * I_noncont` (continuous = expected to run `>= 3 hours` continuously).
  - Full-load current:
    - 1-Phase: `I = P / (V_LL * PF)` or `S / V_LL`
    - 3-Phase: `I = P / (sqrt(3) * V_LL * PF)` or `S / (sqrt(3) * V_LL)`
  - **Motor circuits (NEC Art. 430 — four separate checks, never merge conductor ampacity with SCGFPD!):**
    1. *Branch & feeder conductor ampacity (`430.22`, `430.24`):* use **NEC Table FLC** (`430.247–430.250` per `430.6(A)(1)`): `>= 1.25 * FLC` (single continuous motor) or `>= 1.25 * FLC_largest + sum(FLC_others)` (multi-motor feeder).
    2. *Branch-circuit short-circuit & ground-fault protective device (`430.52`):* size from **Table 430.52** percentages by protective device type and motor type (with `430.52(C)(1)` exceptions), NOT `125% FLC`.
    3. *Feeder SCGFPD (`430.62`):* rating/setting `<=` largest branch SCGFPD permitted by `430.52` plus sum of FLCs of remaining motors — **noting `430.62(A)` Exception No. 1** when a branch uses an instantaneous-trip CB or motor short-circuit protector (substitute the Table 430.52 rating matching the **actual feeder protective device type** — inverse-time CB or dual-element fuse — rather than the high instantaneous trip setting!).
    4. *Motor overload protection (`430.6(A)(2)`, `430.32`):* size strictly from **motor nameplate FLA** and service factor / temperature rise.
- **Dual-check termination temperature & OCPD protection rule (NEC 110.14(C), 210.19/215.2, 240.4) — CRITICAL TRAP:**
  1. *Pre-adjustment terminal limit check (`110.14(C)`):* Determine the governing terminal column strictly from **equipment termination listing, marking, marked conductor-size range, lowest-rated terminal, and exceptions** (equipment `<= 100 A` or marked `#14–#1 AWG` defaults to **60°C** unless listed/marked for **75°C**; for NEMA Design B/C/D motors under `110.14(C)(1)(a)(4)`, `>= 75°C`-insulated conductors may use the **75°C** ampacity column; equipment `> 100 A` or marked `> #1 AWG` defaults to **75°C** unless marked otherwise — NEVER upgrade to 75°C merely by upsizing the wire!). Verify un-derated `I_term_col >= I_amp_req`.
  2. *Post-adjustment ambient/fill check:* Compute `I_adjusted = I_90C * F_temp * F_fill` (for 90°C insulation) and effective ampacity **`I_eff = min(I_term_col, I_adjusted)`**. Verify `I_adjusted >= I_load_actual` (non-continuous + continuous actual load as required) and `I_eff >= I_amp_req` where required by `210.19`/`215.2` (separating the pre-adjustment terminal check from the post-adjustment load check).
  3. *OCPD coordination:* For general branch/feeder circuits (separate from Art. 430 motors), **NEC 240.4(B)** allows rounding up to the next standard OCPD `<= 800 A` ONLY when all three conditions of `240.4(B)(1)–(3)` hold (not multi-outlet receptacle branch, ampacity does not match a standard rating, next rating `<= 800 A`, and `I_eff` still serves the calculated load). Above `800 A` (`240.4(C)`), **`I_eff >= I_OCPD`** is mandatory.

### Ampacity Correction & Adjustment Factors
- **Ambient temperature `F_temp` (NEC Table 310.15(B)(1), 30°C base):**
  - 90°C insulation: `31–35°C -> 0.96`, `36–40°C -> 0.91`, `41–45°C -> 0.87`, `46–50°C -> 0.82`, `51–55°C -> 0.76`.
  - Rooftop exposed **raceways or cables** in direct sunlight (measured to the **bottom** of the raceway/cable): apply the `+33°C` (`+60°F`) adder when distance above roof is **`< 7/8 in`** (NEC 2017/2020) or **`< 3/4 in`** (NEC 2023 `310.15(B)(2)`), noting the **XHHW-2** insulation exception across 2017/2020/2023.
- **Conduit bundling `F_fill` (NEC Table 310.15(C)(1)):**
  - `1–3` current-carrying conductors (CCC): `1.00`; `4–6`: `0.80`; `7–9`: `0.70`; `10–20`: `0.50`; `21–30`: `0.45`.
  - **Neutral conductor trap (NEC 310.15(E)):** In a 3-phase 4-wire wye circuit supplying mainly nonlinear loads (VFD/IT/LED harmonics), the neutral COUNTS as a CCC (4 CCCs per circuit -> `0.80` derating!). In balanced linear 3-phase wye loads, neutral carries only imbalance and is not counted.
- **Conduit fill area (NEC Ch. 9 Table 1):** `1` wire `<= 53%`, `2` wires `<= 31%`, `3+` wires `<= 40%` of conduit internal area (`60%` for nipples `<= 24 in`). Check jam ratio (`D_conduit / d_cable` between `2.8` and `3.2` for 3 equal cables).
- **Equipment Grounding Conductor (EGC — NEC 250.122):** Size from OCPD rating via Table 250.122; for motor circuits use **250.122(D)(1)** (or for instantaneous-trip motor circuit protectors, **250.122(D)(2)** based on the maximum permitted dual-element time-delay fuse rating, NOT the instantaneous trip rating!). When phase conductors are upsized (e.g. voltage drop), **250.122(B)** requires proportional circular-mil upsizing (check governing edition and 250.122(A) cap vs. stricter project specs).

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

### Medium-Voltage (5–35 kV) Cable & Underground Duct-Bank Sizing
- Verify the governing NEC edition! **NEC 2020** governs MV cables under **Article 311**, cover depth under **Table 300.50**, and bending radius under **Sec. 300.34**; **NEC 2023** reorganized MV rules into **Article 315** (MV cables), **Table 305.15(A)** (minimum cover depth), and **Sec. 305.5** (minimum bending radius). Apply **IEEE 835** and **Neher-McGrath** (`I = sqrt((T_c - (T_a + Delta_T_d)) / (R_dc * (1 + Y_c) * R_ca))`, stating thermal model conditions explicitly).
- Key MV parameters (e.g., 15 kV class MV-105 EPR/XLPE shielded; select **100% vs. 133% insulation level** by BOTH grounding method AND fault clearing time — `<= 1 min` for 100%, `<= 1 hr` for 133% per AEIC/ICEA!):
  - Check **soil thermal resistivity `rho`**, minimum cover depth per exact voltage/raceway/traffic/concrete column (**Table 300.50** [2020] / **Table 305.15(A)** [2023]), ambient earth temperature, **load factor `LF`**, and **mutual heating** from all loaded circuits in a multi-way duct bank.
  - Account for **shield circulating current losses** when single-conductor shielded cables are bonded at both ends, and verify cable **pulling tension**, **sidewall bearing pressure (SWBP)**, and **minimum bending radius** per cable listing, manufacturer limits, and ICEA / NEC `300.34` (2020) or `305.5` (2023).

---

## 2. Voltage Drop Calculations (1-Phase & 3-Phase with Signed Phasor R & X)

- **Signed complex phasor method (exact for BOTH lagging and leading PF!):**
  - `V_S = V_R + I * (R_tot + j * X_tot)` where phase current angle `phi < 0` for lagging PF and `phi > 0` for leading PF (`I = |I|*(cos(phi) + j*sin(phi))`).
  - Scalar approximation (lagging loads, `sin(theta) > 0`; invert sign of `X_L * sin(theta)` for leading PF!): `Z_eff = R_ac * cos(theta) + X_L * sin(theta)` (ohms/kft from NEC Ch. 9 Table 9).
  - **1-Phase (2-wire):** `V_drop ≈ 2 * I * (L / 1000) * Z_eff`, `%VD = (V_drop / V_nominal) * 100%`.
  - **3-Phase (line-to-line):** `V_drop ≈ sqrt(3) * I * (L / 1000) * Z_eff`, `%VD = (V_drop / V_LL) * 100%`.
  - **Parallel conductors (`N_p` identical symmetric sets):** Divide `R_ac` and `X_L` by `N_p`; when parallel sets have unequal routing/geometry, model mutual impedance and current sharing explicitly!
- **Conduit & temperature adjustments:**
  - Steel conduit increases both `X_L` and AC skin/proximity `R_ac` relative to PVC or aluminum conduit! Always pick the matching Table 9 column (PVC vs. Al vs. Steel).
  - Temperature adjustment of conductor resistance from `T_1` (75°C in Table 9) to operating temperature `T_2`:
    `R_T2 = R_T1 * (234.5 + T_2) / (234.5 + T_1)` (Copper); use `228.1` for Aluminum.
- **NEC recommended limits (Informational Notes 210.19, 215.2):** `<= 3.0%` feeder or branch individually; `<= 5.0%` combined; check phase voltage unbalance, harmonics, and motor-starting voltage dip per project criteria.

---

## 3. Short-Circuit Current, Coordination & Thermal Withstand

- **Available fault current (maximum AND minimum fault duty):**
  - Compute **maximum bolted 3-phase & L-G fault** including utility impedance (`MVA_sc`, `X/R`), transformer `%Z`, **motor and DER fault contributions**, and feeder impedance on common `MVA_base` (`Z_base = kV_LL^2 / MVA_base`). Verify OCPD interrupting/closing duty (`AIC >= I_sc,available`, accounting for high `X/R` asymmetry, NEC 110.9) and equipment `SCCR >= I_sc` (NEC 110.10).
  - Compute **minimum end-of-line fault** (worst-case weak source / backup generator) to verify protective relays/breakers trip reliably, check **selective coordination** via time-current curves (TCCs), and verify ground-fault return path / touch-and-step voltage where applicable.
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
  1. Cross-check 100% of switchgear, transformers, panels, disconnects, VFDs, and feeder schedules between One-Line Diagram, Panel Schedules, Floor Plans, and BOM; verify enclosure ratings (`NEMA 1`/`3R`/`4/4X`), spare vs. space breakers, and pull-box vs. elbow takeoff (do not double-count rigid elbows at corners where a pull box/manhole makes the turn).
  2. **Underground MV conveyance hard gates:** Follow the project/utility clearance matrix for crossing angles, vertical/horizontal edge-to-edge clearances (accounting for ductbank half-width + utility outer radius continuously along every segment, not just vertices), manhole/pull-box spacing, pulling tension, bending radius, and sidewall pressure; re-run ALL geometric/safety gates after any late cost-cutting route edit.
  3. **Motor-circuit EGC verification:** Apply NEC 250.122(D)(1)/(D)(2) first for motor circuits, then 250.122(B) proportional scaling when upsized for voltage drop, checking 250.122(A) vs. any stricter governing project spec and documenting the interpretation in the Basis of Design.
  4. **CSI MasterFormat editing discipline:**
     - *Contract-spec authority:* Follow the project manual regarding excluded design-criteria references (translating owner criteria/OPR/SOW into contractor-actionable requirements unless contractually required), edit Part 2/3 articles in place (preserving document styles/XML), and remove excluded articles cleanly.
     - *Reference, cross-reference & submittal parity:* Programmatically verify Part 1 `REFERENCES` vs. body citations (`listed == cited` per project manual rules), exact TOC section titles, valid submittal action codes, and clean formatting via `scan_corpus_obligations(spec_docx_path=...)`.
  5. **Basis-of-Design & live-spreadsheet completeness:** Explicitly document both binding and non-binding conditional checks in narrative prose. In cost/takeoff workbooks, link calculated dollar/total cells by live Excel formulas unless static values are specified, recalculate via headless LibreOffice, and verify via `inspect_xlsx_live`.

---

## 5. IEEE 1547 & Utility Solar PV Interconnection

- **Capacity & export rating check:** Distinguish aggregate AC inverter nameplate (`kW_AC` / `kVA_AC`), DC module array (`kW_DC`), and utility-recognized limited-export capacity under the governing tariff (never substitute `kW_DC` for `kW_AC`!).
- **Separate technical standard (IEEE 1547-2018) from interconnection tariff / FERC SGIP screens:**
  - *FERC SGIP / Utility Fast-Track & Supplemental Review Screens (verify governing utility tariff!):* Penetration screen (commonly `<= 15%` line-section annual peak load), Supplemental Review Minimum Daytime Load (MDL), Voltage/Power Quality (steady-state voltage rise / ANSI C84.1 Range A / rapid voltage change), and Safety/Reliability (fault contribution, fuse/recloser coordination, `<= 10%` fault screen where specified, effective grounding `X0/X1` AND `R0/X1` for TOV, and anti-islanding per UL 1741 SB / IEEE 1547.1).
- **Feeder Hosting Capacity, Witness Test, Backfeed & PTO Checklist:**
  - *Engineering package:* PE-stamped three-line/one-line diagram, utility-accessible visible-open lockable AC disconnect, UL 1741 SB / IEEE 1547-2018 ride-through & Volt-VAR/Volt-Watt settings, transformer vector group (`Yg-Yg` vs. `Delta-Yg`), and relay coordination/reclose settings per utility spec.
  - *Commissioning & Witness Test:* Insulation resistance & polarity tests, AC/DC curves, relay injection, witnessed anti-islanding and reconnect-delay tests (per governing IEEE 1547 / utility requirements), and export-control verification if limited export.
  - *Backfeed & PTO:* LOTO isolation, utility bidirectional meter, AHJ electrical sign-off, as-built one-line, and written utility **Permission to Operate (PTO)** before commercial export.

### Common Electrical & Solar Audit Traps
| Audit Trap | Consequence | Prevention |
|---|---|---|
| Merging Art. 430 motor ampacity & SCGFPD or assuming 75°C from wire size | Wrong breaker/fuse sizing or terminal overheating | Separate `430.22/24`, `430.52`, `430.62`, `430.32`; base `110.14(C)` on terminal listing |
| Ignoring `X_L`, conduit material, or leading PF sign in VD | Distorts voltage drop magnitude and sign | Use signed phasor `V_S = V_R + I*Z` with matching Table 9 column |
| Wrong NEC 250.122(D)/(B) motor EGC basis or missing upsize | Undersized ground-fault path | Use 250.122(D)(1)/(D)(2) basis + proportional 250.122(B) scaling |
| Omitting mutual heating, soil `rho`, or clearing time on MV cables | Thermal runaway or wrong 100%/133% insulation level | Apply Neher-McGrath / IEEE 835 + check fault clearing time & SWBP |
| Mixing `kW_DC`, `kW_AC`, or IEEE 1547 vs. utility tariff screens | Wrong interconnection tier or screen result | Separate `kW_AC` / export limit and check governing utility tariff |
| Checking only `X0/X1` without `R0/X1` or omitting motor/DER fault | Misses TOV hazard or understates breaker duty | Verify both `X0/X1`, `R0/X1`, max/min fault & TCC coordination |
| Static floats in Takeoff/BOQ dollar columns | Formulas fail live input-perturbation propagation | Link Takeoff rows via live Excel formulas + `inspect_xlsx_live` |
| Orphan CSI refs or wrong-section edits | Spec parity/cross-ref failure (`listed != cited`) | Edit Part 2/3 in place, verify via `scan_corpus_obligations` |
| Vertex-only MV clearance check or skipping post-edit re-check | Breaks continuous clearance / pulling tension gates | Check segment-to-segment clearances & re-gate after any route edit |
