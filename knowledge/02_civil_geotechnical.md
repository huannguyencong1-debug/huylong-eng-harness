# Civil, Geotechnical & Hydrology Engineering Reference Handbook

## 1. Shallow Spread Footings vs. Ground Improvement (Aggregate Piers)

### Bearing Capacity (Terzaghi / Meyerhof / Vesic)
- General ultimate bearing capacity for shallow foundation (`Df`, width `B`, length `L`):
  `q_ult = c' * Nc * sc * dc * ic + q' * Nq * sq * dq * iq + 0.5 * gamma' * B' * Ngamma * sgamma * dgamma * igamma`
  - Meyerhof/Vesic factors (`phi'` in radians):
    - `Nq = exp(pi * tan(phi')) * tan^2(pi/4 + phi'/2)`
    - `Nc = (Nq - 1) / tan(phi')` (`5.14` for undrained clay `phi = 0`)
    - `Ngamma = 2 * (Nq + 1) * tan(phi')` (Vesic) or `(Nq - 1) * tan(1.4 * phi')` (Meyerhof) — always match shape/depth factors to the same author!
  - **Eccentricity (Meyerhof effective area):** `B' = B - 2*e_B`, `L' = L - 2*e_L` (where `e = M / P`). Check service kern `e <= B/6` for zero uplift (`q_min >= 0`); bearing pressure `q_max = (P / (B*L)) * (1 + 6*e/B)` or uniform equivalent `q_eff = P / (B' * L')`.
  - **Groundwater table (GWT) correction:**
    - If GWT is above footing base (`z_w < Df`): overburden `q' = gamma_moist * z_w + gamma' * (Df - z_w)` and soil below footing uses `gamma' = gamma_sat - gamma_w`.
    - If GWT is within depth `B` below base (`0 <= d_w <= B`): interpolate effective unit weight `gamma_eff = gamma' + (d_w / B) * (gamma_moist - gamma')`.
  - **Allowable bearing pressure & FOS:**
    - Net ultimate `q_ult,net = q_ult - q'`; net allowable `q_all,net = q_ult,net / FOS` (`FOS >= 3.0` static dead + live; `>= 2.0` with wind/seismic transient loads). Gross allowable `q_all,gross = q_all,net + q'`.
    - Sliding: `FOS_slide = (P_v * tan(delta) + c_a * A_base) / P_h >= 1.5` (`delta ≈ 2/3 * phi'` for cast-in-place/precast as specified; neglect passive resistance in front of shallow footing unless permanently confined and mobilized deflection is tolerable). Overturning: `FOS_OT >= 2.0` (static) or `>= 1.5` (transient).

#### Quick Reference — Vesic Bearing Capacity & Rankine Earth-Pressure Factors
| `phi'` (deg) | `Nc` | `Nq` | `Ngamma` (Vesic) | `Ka` | `Kp` | Typical Soil |
|---:|---:|---:|---:|---:|---:|---|
| `0` | `5.14` | `1.00` | `0.00` | `1.000` | `1.000` | Undrained saturated clay (`s_u`) |
| `20` | `14.83` | `6.40` | `5.39` | `0.490` | `2.040` | Soft/medium silty clay (drained) |
| `25` | `20.72` | `10.66` | `10.88` | `0.406` | `2.464` | Loose silty sand / stiff clay |
| `30` | `30.14` | `18.40` | `22.40` | `0.333` | `3.000` | Medium dense sand |
| `35` | `46.12` | `33.30` | `48.03` | `0.271` | `3.690` | Dense sand / sandy gravel |
| `40` | `75.31` | `64.20` | `109.41` | `0.217` | `4.599` | Very dense gravel / crushed stone |

- **Vesic shape & depth factors (`B' <= L'`):**
  - `sc = 1 + (B'/L')*(Nq/Nc)`; `sq = 1 + (B'/L')*tan(phi')`; `sgamma = 1 - 0.4*(B'/L')` (`>= 0.6`).
  - Depth (`k = Df/B'` if `Df/B' <= 1`, else `atan(Df/B')` in rad): `dq = 1 + 2*tan(phi')*(1 - sin(phi'))^2*k`; `dgamma = 1.0`; **`dc = 1 + 0.4*k`** applies for `phi' = 0` (or simplified Hansen/Das form), while the strict Vesic form for `phi' > 0` is **`dc = dq - (1 - dq) / (Nc * tan(phi'))`** (verify which textbook equation the governing project specification adopts!).

### Ground Improvement: Rammed Aggregate Piers (RAP) / Stone Columns
- **Composite mechanics:** Area replacement ratio `R_a = A_p / A_footing` (typically 20–40%); stiffness / stress concentration ratio `n_s = E_p / E_m` (typically 3–10 depending on matrix clay stiffness).
  - Stress on pier `q_p = q * n_s / (n_s * R_a - R_a + 1)`; stress on matrix `q_m = q / (n_s * R_a - R_a + 1)`.
  - Composite modulus `E_comp = E_p * R_a + E_m * (1 - R_a)`.
- **Dual-zone failure & settlement check (critical!):**
  1. *Upper-zone (improved):* Pier bulging capacity `q_p,ult = sigma_r,lim * Kp,p` (pier friction angle `phi_p ≈ 45–50°`, lateral confining stress from surrounding soil) AND matrix bearing capacity; upper-zone compression `S_upper = q * H_pier / E_comp`.
  2. *Lower-zone (unimproved clay below pier tips!):* Spread footing load down to pier tip elevation (e.g., 2:1 or Boussinesq from equivalent raft at tip) and compute 1D consolidation settlement in the remaining unimproved compressible clay! **Pitfall:** Stopping piers too short leaves excessive lower-zone consolidation settlement.
- **Ground Improvement Scope (Settlement vs. Native Bearing):** Distinguish settlement-control ground improvement (aggregate piers/stone columns) from the native bearing gate (`q_allow,native` with full groundwater buoyancy `gamma'`). Never claim composite bearing credit above `q_allow,native` unless written criteria explicitly authorize it. Compare total cost, schedule, and settlement (`<= 25 mm` / `1 in` total, `<= 12 mm` / `0.5 in` differential) across options.

---

## 2. 1D Consolidation Settlement on Clay

- **Stress distribution with depth:** Subdivide clay stratum into sublayers (`H_i <= 1–2 m` or `B/2`). Compute vertical stress increment `Delta_sigma_v` at each sublayer mid-depth using Boussinesq (exact chart/Newmark/Fadum corner method) or 2:1 approximation `Delta_sigma_v = P / ((B + z) * (L + z))`. Remember overlapping influence bulbs of adjacent footings!
- **Stress history (`OCR = sigma'_p / sigma'_v0`):**
  1. *Normally consolidated (`OCR = 1`, `sigma'_v0 == sigma'_p`):*
     `S_c = (H_0 / (1 + e_0)) * C_c * log10((sigma'_v0 + Delta_sigma_v) / sigma'_v0)`
  2. *Overconsolidated Case 1 (`sigma'_v0 + Delta_sigma_v <= sigma'_p`):*
     `S_c = (H_0 / (1 + e_0)) * C_r * log10((sigma'_v0 + Delta_sigma_v) / sigma'_v0)`
  3. *Overconsolidated Case 2 (`sigma'_v0 < sigma'_p < sigma'_v0 + Delta_sigma_v`):*
     `S_c = (H_0 / (1 + e_0)) * [ C_r * log10(sigma'_p / sigma'_v0) + C_c * log10((sigma'_v0 + Delta_sigma_v) / sigma'_p) ]`
  - **Common traps:** Using natural `ln` instead of base-10 `log10` (overpredicts settlement by `2.303x`!); using total stress instead of effective stress `sigma'_v0`; omitting fill/surcharge or groundwater drawdown that adds effective stress across the entire site.
- **Time-rate of consolidation:**
  - Time factor `T_v = c_v * t / H_dr^2` (`H_dr = H/2` double drainage sand top & bottom; `H_dr = H` single drainage).
  - Degree of consolidation `U` (decimal):
    - For `U <= 0.60`: `T_v = (pi / 4) * U^2` (`T_50 = 0.197`)
    - For `U > 0.60`: `T_v = 1.781 - 0.933 * log10(100 * (1 - U))` (`T_90 = 0.848`)
  - Total settlement `S_total = S_immediate (elastic) + S_consolidation + S_secondary (creep)`.

---

## 3. Excavation Shoring & Retaining Walls with Groundwater

- **Earth pressure coefficients:**
  - Rankine (level backfill, smooth wall): `Ka = tan^2(45° - phi'/2)`, `Kp = tan^2(45° + phi'/2)`.
  - At-rest (rigid/basement walls): `K0 = (1 - sin(phi')) * OCR^(sin(phi'))`.
  - Uniform surface surcharge `q_s` adds horizontal pressure `Ka * q_s` (or `K0 * q_s`).
  - Cohesion reduces active pressure `p_a = Ka * sigma'_v - 2 * c' * sqrt(Ka)` (never allow negative tension — crack depth `z_c = 2*c'/(gamma*sqrt(Ka))`, enforce minimum fluid pressure `>= 0.25*gamma*z` or water-filled tension crack!).
- **Groundwater & seepage discipline:**
  - **NEVER multiply water pressure by `Ka`!** Compute effective vertical stress `sigma'_v` using submerged unit weight `gamma' = gamma_sat - gamma_w` below GWT, multiply `sigma'_v` by `Ka`, and ADD full hydrostatic water pressure `u = gamma_w * z_w` separately!
  - With head difference `Delta_H` across a sheet-pile wall of embedment `D`, seepage flow around the toe reduces effective unit weight on the passive side (`gamma'_p = gamma' - i_avg * gamma_w`) and increases it on the active side (`gamma'_a = gamma' + i_avg * gamma_w`), where `i_avg ≈ Delta_H / (2 * D)` (approximate 1D vertical gradient; verify with flow net).
- **Embedment, bending & stability checks:**
  - Cantilever wall: sum moments about toe/pivot using factored passive resistance (`Kp,des = Kp / FOS_p`, `FOS_p = 1.5–2.0`, or Gross/Net pressure method with `1.2x` embedment increase). Check maximum bending moment `M_max` at zero-shear depth (`S_req = M_max / F_b`).
  - Braced/anchored excavation: use Terzaghi-Peck apparent earth pressure envelopes for strut/tieback loads; check anchor free length extends past the active failure wedge (`45° + phi'/2` from excavation base).
  - **Hydraulic failure gates:**
    - Piping / boiling at excavation toe: `FOS_piping = i_crit / i_exit >= 1.5–2.0`, where `i_crit = (G_s - 1)/(1 + e) ≈ 1.0`.
    - Basal heave in soft clay (Terzaghi / Bjerrum-Eide): `FOS_heave = N_c * s_u / (gamma * H + q_s) >= 1.5`.
    - Uplift of low-permeability clay plug over artesian sand: `FOS_uplift = (gamma_sat * t_plug) / (gamma_w * h_artesian) >= 1.25–1.5`.

---

## 4. Engineered Fill Compaction & Earthwork QA/QC

- **Proctor standards:** Standard Proctor (`ASTM D698`, `12,400 ft-lbf/ft^3`) vs. Modified Proctor (`ASTM D1557`, `56,000 ft-lbf/ft^3`). Always verify which test standard the specification cites!
- **Acceptance criteria:**
  - Relative compaction `RC = (gamma_d,field / MDD) * 100%`: structural fill under footings/slabs typically `>= 95%` ASTM D1557 (or `>= 98%` ASTM D698); paved subgrades `>= 95%`; general landscape fills `>= 90%`.
  - Moisture content window: typically `OMC - 2%` to `OMC + 2%` (granular) or `OMC` to `OMC + 3%` (expansive/low-permeability clay).
  - Lift thickness: `6–8 in` (`150–200 mm`) loose for hand/walk-behind compactors in trenches; `8–12 in` (`200–300 mm`) loose for heavy vibratory rollers.
- **Physical sanity check — Zero-Air-Voids (ZAV) curve:**
  `gamma_zav = (G_s * gamma_w) / (1 + w * G_s)` (`w` as decimal, `G_s ≈ 2.65–2.75`). Any field compaction test reporting `gamma_d > gamma_zav` at the measured moisture content is physically impossible (degree of saturation `S > 100%`) and flags a faulty nuclear gauge calibration, wrong Proctor curve match, or oversize rock correction error (ASTM D4718).
- **Earthwork volume conversions:** Bank CY (`BCY`) -> Loose CY (`LCY = BCY * (1 + swell%)`) -> Compacted CY (`CCY = BCY * (1 - shrink%)`). Never balance raw cut BCY 1:1 against fill CCY without shrinkage!

---

## 5. Stormwater Hydrology & Emergency Spillway Hydraulics

- **Peak runoff & hydrology:**
  - Rational Method (small catchments `< 200 acres`): `Q = C * i * A` (`cfs = C * [in/hr] * [acres]`; SI: `Q [m3/s] = C * i [mm/hr] * A [ha] / 360`).
  - SCS/NRCS Curve Number runoff depth (inches): `S = (1000 / CN) - 10`, `I_a = 0.2 * S`, `Q_runoff = (P - I_a)^2 / (P - I_a + S)` for `P > I_a` (else `0`).
  - Detention routing: continuity `I(t) - O(t) = dS/dt` (Modified Puls storage-indication curve `2S/dt + O` vs `O`). Verify pre-development vs. post-development peak discharge for all required return periods (2-, 10-, 25-, 100-yr).
- **Open-channel flow (Manning's equation):**
  - `Q = (k / n) * A * R_h^(2/3) * S^(1/2)`, where `k = 1.0` (SI) or `1.486` (US Customary), `R_h = A / P_w`, `n` = roughness (`0.013` concrete, `0.025–0.035` earth/grass, `0.035–0.045` riprap).
  - Froude number `Fr = V / sqrt(g * D_h)` (`D_h = A / T`, top width `T`): `Fr < 1` subcritical, `Fr > 1` supercritical. Check channel lining permissible shear stress `tau_0 = gamma_w * R_h * S <= tau_allow` (and permissible velocity).
- **Spillway, weir & orifice hydraulics:**
  - Broad-crested weir (emergency spillway): `Q = C_w * L_eff * H^(3/2)` (`C_w ≈ 2.6–3.0` US Customary `ft^(1/2)/s`, `1.44–1.66` SI `m^(1/2)/s`; account for side-slope end contractions and approach velocity head `H_e = H + V_a^2/(2g)`).
  - Sharp-crested weir: `C_w ≈ 3.33` US (`1.84` SI); Francis contraction `L_eff = L - 0.1 * n_c * H`.
  - **Submerged weir correction (Villemonte equation — WEIRS ONLY):** `Q_sub = Q_free * [1 - (H_2 / H_1)^n]^0.385`, where `H_1`, `H_2` are upstream and tailwater heads above the weir crest, with **`n = 1.5`** for rectangular / broad-crested weirs and **`n = 2.5`** for triangular V-notch weirs.
  - **Orifice / outlet riser:** Free discharge `Q = C_d * A * sqrt(2 * g * H)` (`C_d ≈ 0.60–0.62`, `H` to orifice centroid); **submerged orifice** discharge uses net head differential: **`Q_sub = C_d * A * sqrt(2 * g * (H_1 - H_2))`** (NEVER apply Villemonte's weir factor to an orifice!).
  - **Freeboard gate:** Top of embankment elevation MUST exceed maximum routed emergency spillway water surface elevation (e.g., 100-yr or PMF storm with principal spillway clogged if required) by the mandated freeboard (typically `>= 1.0–2.0 ft` / `0.3–0.6 m`).

---

## 6. Site Layout, Grading & Engineer's Estimate QTO Audit

- **Site grading & utility constraints:**
  - ADA pedestrian accessibility: walkways `<= 5.0%`, ramps `<= 8.33%` (1:12) with level landings, cross-slope `<= 2.0%`.
  - Positive surface drainage away from buildings (`>= 2%` pavement, `>= 5%` unpaved for first `10 ft` / `3 m`); road longitudinal slope typically `0.5%–10%`; fire apparatus lane width (`>= 20 ft` / `6 m`) and turning radius.
  - Underground utility separation: potable water above sanitary/storm sewer by `>= 18 in` (`0.45 m`) vertically and `>= 10 ft` (`3.0 m`) horizontally; minimum frost/traffic cover depth.
- **Engineer's Estimate & Quantity Takeoff (QTO) audit methodology:**
  1. Re-compute every bid item directly from plans/sections/details (never trust summary totals!). Check unit consistency (`CY` vs `SY` vs `SF` vs `LF` vs `TON` vs `EA` vs `LS`) — a `SY` vs `SF` (`9x`) or `CY` vs `CF` (`27x`) error is among the most frequent estimate defects.
  2. Verify earthwork average-end-area / grid volumes and shrink/swell factors; verify pavement/base/subbase thickness multiplied by exact plan area minus structures/curbs.
  3. Audit all arithmetic (`Qty * Unit_Price`, subtotal ranges, markup percentages) and flag double-counted overhead/profit/tax or omitted indirects (mobilization, traffic control, SWPPP/erosion control, material testing, utility relocation, contingency, inflation escalation).
  4. Document every finding with Bid Item #, Plan Sheet reference, Original vs. Verified Quantity/Unit Cost, Dollar Delta, and engineering justification.

---

## 7. Forensic Peer-Review, Record-Integrity & Entitlement Verification

When reviewing a submittal, hold-point item, plan revision, agency review comment, or cost estimate against a multi-file project record, verify premises and governance **before** validating equations:
1. **3D Spatial & As-Built Overlay:** Plot existing/completed permanent structures (mats/slabs, pile caps, headroom, utilities, accepted offsite works) and proposed work (excavations, tiebacks, inverts, overflows, equipment) on one `(X, Y, Z)` datum. Separate *inside footprint* vs. *adjacent*, check headroom (`equipment + pile <= clear height`), flag undermined foundations, and reject submittal load cases built on non-existent grades/water/surcharges (plus downstream checks fed by them).
2. **Record Forensics (Absences, Metadata, Routing & Quarantine):** Check disk existence/signed status for EVERY cited spec, permit, discharge right, determination, sealed design, or QA run record—state absences affirmatively. Audit title-block dates vs. citations, `From/To/Cc` routing vs. contract clauses (flag contractor-only routing bypassing Owner's Rep/EOR), and raw lab appendices (LL, PI, gradations) vs. narrative ranges. Hold dependent calculations OPEN under conflicting inputs and extend stop-work holds to coupled upstream/adjacent pours or milestones.
3. **Offsite Receiving Works & Plan-Note Carry-Through:** Check agency closeout/acceptance records for offsite curbs, gutters, or drains receiving overflow; explicitly state when no legal discharge right exists. Confirm every governing master-study flow/elevation appears verbatim in revised plan notes.
4. **Entitlement & Governance Chain:** Explicitly establish ownership (private, HOA-owned common area, public ROW), condition applicability, advisory-board vs. final-commission sequence, mandatory design reviews, and unissued determinations. When a prerequisite determination is unissued, declare target dates **non-committable** and isolate obtaining that written determination as the single immediate blocking action.
5. **QTO / Estimate Evidence Bar:** Modify/reclassify carried items ONLY with explicit plan/schedule callouts (no speculative swaps), audit unique structure IDs 1-to-1 against double-counting, and keep unrounded decimals through line extensions and subtotals.

### Common Civil & Geotech Audit Traps
| Audit Trap | Engineering Consequence | Prevention |
|---|---|---|
| Multiplying hydrostatic water pressure `u` by `Ka` | Underestimates wall lateral thrust by `60–75%` | Separate `sigma'_v * Ka` from full `u = gamma_w * z_w` |
| Using `ln` instead of `log10` in `S_c` | Overpredicts consolidation settlement by `2.303x` | Explicitly call `math.log10(...)` in code |
| Ignoring lower-zone clay below aggregate pier tips | Excessive long-term settlement despite stiff upper zone | Always sum `S_upper + S_lower` down to `Delta_sigma < 0.1 * sigma'_v0` |
| Accepting field dry density above ZAV curve | Physically impossible compaction sign-off (`S > 100%`) | Compute `gamma_zav` for every Proctor/nuclear test |
| Missing `SY <-> SF` (`9x`) or `CY <-> CF` (`27x`) unit slip | Severe cost estimate error | Enforce unit-suffixed variables and cross-check unit prices |
| Ignoring clogged principal outlet on emergency spillway | Embankment overtopping failure | Check peak WSE + required freeboard per dam/drainage rules |
| Crediting unauthorized composite bearing on ground-improved footings | Undersized footings fail native `q_allow,native` gate | Keep `q_net <= q_allow,native` (with GWT) unless written spec permits |
| Checking submittal math without `(X,Y,Z)` as-built overlay | Endorses impossible grade/water/tieback/headroom premises | Overlay completed mats, pile caps, headroom & offsite works first |
| Assuming cited specs, discharge rights, or determinations exist | Misses fatal record-absence and legal-gate blockers | Verify every cited doc/right/routing/appendix on disk; state absences |
| Reclassifying carried QTO items without verbatim plan proof | Speculative subtotal shift or cross-schedule double-counting | Require explicit plan callout, 1-to-1 ID audit & unrounded subtotals |
