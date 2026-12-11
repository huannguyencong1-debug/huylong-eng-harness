# Civil, Geotechnical & Hydrology Engineering Reference Handbook

## 1. Shallow Spread Footings vs. Ground Improvement (Aggregate Piers)

### Bearing Capacity (Terzaghi / Meyerhof / Vesic)
- General ultimate bearing capacity for shallow foundation (`Df`, width `B`, length `L`):
  `q_ult = c' * Nc * sc * dc * ic + q' * Nq * sq * dq * iq + 0.5 * gamma' * B' * Ngamma * sgamma * dgamma * igamma`
  - Meyerhof/Vesic factors (`phi'` in radians):
    - `Nq = exp(pi * tan(phi')) * tan^2(pi/4 + phi'/2)`
    - `Nc = (Nq - 1) / tan(phi')` (`5.14` for undrained clay `phi = 0`)
    - `Ngamma = 2 * (Nq + 1) * tan(phi')` (Vesic) or `(Nq - 1) * tan(1.4 * phi')` (Meyerhof) — always match shape/depth factors to the same author!
  - **Eccentricity (Meyerhof effective area):** Use absolute eccentricities `B' = B - 2*|e_B|`, `L' = L - 2*|e_L|` (verifying `B' > 0`, `L' > 0`, where `e = M / P`). Full-contact linear kern requires biaxial **`6*|e_B|/B + 6*|e_L|/L <= 1.0`**; when exceeded, use a no-tension (compression-only) contact model while keeping bearing capacity checks on effective area `B' * L'`.
  - **Groundwater table (GWT) correction:**
    - If GWT is above footing base (`z_w < Df`): overburden `q' = gamma_moist * z_w + gamma' * (Df - z_w)` and soil below footing uses `gamma' = gamma_sat - gamma_w`.
    - If GWT is within depth `B_eff` (verify whether governing method uses `B` or `B'`) below base (`0 <= d_w <= B_eff`): interpolate effective unit weight `gamma_eff = gamma' + (d_w / B_eff) * (gamma_moist - gamma')`.
  - **Allowable bearing pressure & source-governed FOS:**
    - Precedence for required `FOS` (or LRFD resistance factors) **by failure mode and load combination**: (1) governing geotechnical report / project specification, (2) applicable code (FHWA GEC No. 6 / IBC), (3) standard engineering practice (`3.0` bearing, `1.5` sliding, `2.0` overturning static). When (1) and (2) are silent, apply standard practice, label it explicitly **`ASSUMED`** with source and sensitivity (do NOT block release); reserve `UNVERIFIED` only when no defensible basis exists or an assumption is unstated.
    - Net ultimate `q_ult,net = q_ult - q'`; net allowable `q_all,net = q_ult,net / FOS_bearing` (illustrative static values in typical specs: `3.0` for dead+live, reduced only where the governing spec authorizes lower transient-load factors). Gross allowable `q_all,gross = q_all,net + q'`.
    - Sliding: `FOS_slide = (P_v * tan(delta) + c_a * A_base) / P_h >= FOS_slide,req` (typical spec value `>= 1.5`; `delta ≈ 2/3 * phi'` where specified; neglect passive resistance in front of shallow footing unless permanently confined and mobilized deflection is tolerable). Overturning: `FOS_OT >= FOS_OT,req` (typical spec values `2.0` static / `1.5` transient when specified).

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
  - Depth (`k = Df/B` if `Df/B <= 1`, else `atan(Df/B)` in rad; use actual footing width `B`, do NOT replace `B` with `B'` for depth factors): `dq = 1 + 2*tan(phi')*(1 - sin(phi'))^2*k`; `dgamma = 1.0`; **`dc = 1 + 0.4*k`** applies for `phi' = 0` (or simplified Hansen/Das form), while the strict Vesic form for `phi' > 0` is **`dc = dq - (1 - dq) / (Nc * tan(phi'))`** (verify which textbook equation the governing project specification adopts!).

### Ground Improvement: Rammed Aggregate Piers (RAP) / Stone Columns
- **Composite mechanics:** Area replacement ratio `R_a = A_p / A_footing` (typically 20–40%); obtain stress concentration ratio `n_s` (note: field `n_s` depends on strain compatibility and load level, not simply `E_p / E_m`), bulging parameters, and settlement limits from the governing geotechnical basis.
  - Stress on pier `q_p = q * n_s / (n_s * R_a - R_a + 1)`; stress on matrix `q_m = q / (n_s * R_a - R_a + 1)`.
  - Composite modulus `E_comp = E_p * R_a + E_m * (1 - R_a)` (state equal-strain assumption explicitly).
- **Dual-zone failure & settlement check (critical!):**
  1. *Upper-zone (improved):* Pier bulging capacity `q_p,ult = sigma_r,lim * Kp,p` (lateral confining stress from surrounding soil) AND matrix bearing capacity; upper-zone compression `S_upper = q * H_pier / E_comp`.
  2. *Lower-zone (unimproved clay below pier tips!):* Spread footing load down to pier tip elevation and integrate 1D consolidation settlement through **every underlying compressible stratum that contributes meaningfully** (do NOT stop prematurely at the first layer with `Delta_sigma < 0.1 * sigma'_v0` if a softer deep clay layer sits below!).
- **Ground Improvement Scope (Settlement vs. Native Bearing):** Distinguish settlement-control ground improvement from the native bearing gate (`q_allow,native` with full groundwater buoyancy `gamma'`). Never claim composite bearing credit above `q_allow,native` unless written criteria explicitly authorize it. Compare cost, schedule, and project settlement criteria across options.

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
  - Cohesion reduces active pressure `p_a = Ka * sigma'_v - 2 * c' * sqrt(Ka)` (never allow negative tension — check water-filled tension crack and project minimum fluid pressure criteria rather than assuming a universal default).
- **Groundwater & seepage discipline:**
  - **NEVER multiply water pressure by `Ka`!** Compute effective vertical stress `sigma'_v` using submerged unit weight `gamma' = gamma_sat - gamma_w` below GWT, multiply `sigma'_v` by `Ka`, and ADD full hydrostatic water pressure `u = gamma_w * z_w` separately!
  - With head difference `Delta_H` across a sheet-pile wall of embedment `D`, `i_avg = Delta_H / (2 * D)` is only a rough 1D average — local exit gradient `i_exit` at the toe can be substantially higher; verify exit gradient, seepage pressures, and dewatering-induced off-site settlement via flow-net/staged analysis!
- **Embedment, bending, displacement & stability checks:**
  - Analyze excavation stages sequentially (earth/water pressure, strut/tieback preloads, bending moment `M_max`, wall deflection, adjacent building settlement/tilt, and global slope stability). Extend tieback bond zones beyond the governing global failure surface (not just a simplified Rankine wedge).
  - Verify hydraulic failure gates (`FOS_piping = i_crit / i_exit`, basal heave, clay-plug uplift) against governing project/code criteria and run sensitivity across soil strata and GWT levels.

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
  - Rational Method (verify agency drainage area limit and negligible storage; use `i(T_c, T_r)`): `Q = 1.00833 * C * i * A` (`cfs` from `in/hr` and `acres`; `1.0` approx only if allowed; SI: `Q [m3/s] = C * i [mm/hr] * A [ha] / 360`).
  - SCS/NRCS Curve Number runoff depth (inches): `S = (1000 / CN) - 10`, `I_a = 0.2 * S` (verify if agency specifies `0.05 * S`), `Q_runoff = (P - I_a)^2 / (P - I_a + S)` for `P > I_a` (else `0`).
  - Detention & network hydraulics: enforce transient mass continuity `I(t) - O(t) = dS/dt` (never assume `Q_in == Q_out` while storage is changing!), check hydraulic grade line (HGL), culvert inlet vs. outlet/tailwater control, and channel/bridge scour!
- **Open-channel flow (Manning's equation):**
  - `Q = (k / n) * A * R_h^(2/3) * S^(1/2)`, where `k = 1.0` (SI) or `1.486` (US Customary), `R_h = A / P_w`, `n` = roughness (`0.013` concrete, `0.025–0.035` earth/grass, `0.035–0.045` riprap).
  - Froude number `Fr = V / sqrt(g * D_h)` (`D_h = A / T`, top width `T`): `Fr < 1` subcritical, `Fr > 1` supercritical. Check channel lining permissible shear stress `tau_0 = gamma_w * R_h * S <= tau_allow` (and permissible velocity).
- **Spillway, weir & orifice hydraulics:**
  - Broad-crested weir: `Q = C_w * L_eff * H_e^(3/2)` (`C_w` depends on weir geometry/crest breadth and `H/L_crest`; include approach velocity head `H_e = H + V_a^2/(2g)` and end contractions).
  - Sharp-crested weir: `C_w ≈ 3.33` US (`1.84` SI); Francis contraction `L_eff = L - 0.1 * n_c * H`.
  - **Submerged weir correction:** Verify modular limit and rating curve for the specific weir type (Villemonte `Q_sub = Q_free * [1 - (H_2/H_1)^n]^0.385` with `n=1.5` rectangular / `2.5` V-notch applies to sharp-crested weirs; broad-crested weirs have higher modular submergence thresholds per USBR/HEC-RAS!).
  - **Orifice / outlet riser:** Free discharge `Q = C_d * A * sqrt(2 * g * H)`; **submerged orifice** uses signed total head differential `Delta_H = H_1 - H_2`: `Q_sub = sign(Delta_H) * C_d * A * sqrt(2 * g * |Delta_H|)` (guard against reverse flow and NEVER apply Villemonte's weir factor to an orifice!).
  - **Freeboard & survey datum gate:** Reconcile all elevations to one vertical datum (NAVD88 vs. NGVD29 vs. local) and verify embankment crest exceeds routed peak WSE (under governing storm and blockage assumptions) by the mandated freeboard.

---

## 6. Site Layout, Grading & Engineer's Estimate QTO Audit

- **Site grading & utility constraints:**
  - ADA pedestrian accessibility (use exact governing ratios, separate design targets from code limits): walkways `<= 1:20` (`5.0%`), ramps `<= 1:12` (`8.333%`) with level landings, cross-slope **`<= 1:48` (`2.083%`)**.
  - Positive surface drainage away from buildings, road slopes, fire apparatus lanes/turning radii, and underground utility separation/cover per governing spec and AHJ.
- **Engineer's Estimate & Quantity Takeoff (QTO) audit methodology:**
  1. Re-compute every bid item directly from plans/sections/details/RFIs (never trust summary totals!). Check unit consistency (`CY` vs `SY` vs `SF` vs `LF` vs `TON` vs `EA` vs `LS` — `SY <-> SF` is `9x`, `CY <-> CF` is `27x`).
  2. Verify earthwork average-end-area / grid volumes and shrink/swell factors; verify pavement/base/subbase thickness multiplied by exact plan area minus structures/curbs.
  3. Audit arithmetic (`Qty * Unit_Price`, subtotal ranges, markup percentages) and flag double-counted overhead/profit/tax or omitted indirects.
  4. Document every finding with Bid Item #, Plan Sheet reference, Original vs. Verified Quantity/Unit Cost, Dollar Delta, and engineering justification.

---

## 7. Peer-Review, Record-Integrity & Governance Verification

When reviewing a submittal, hold-point item, plan revision, agency review comment, or cost estimate against a multi-file project record, verify premises and governance **before** validating equations:
1. **3D Spatial & As-Built Overlay:** Plot existing/completed permanent structures (slabs, pile caps, headroom, utilities, offsite receiving works) and proposed work (excavations, tiebacks, inverts, overflows, equipment) on one verified `(X, Y, Z)` datum. Separate *inside footprint* vs. *adjacent*, check headroom/clearances, flag undermined foundations, and reject submittal load cases built on physically impossible premises (plus downstream checks fed by them).
2. **Record Forensics (Absences, Metadata, Routing & Quarantine):** Check disk existence/signed status for EVERY cited spec, permit, right, determination, sealed design, or test record. State verified corpus scope and record absences clearly without claiming absence in the corpus proves legal non-existence unless confirmed by record. Audit title-block dates vs. citations, `From/To/Cc` authority/routing against contract provisions (do not let an unauthorized email override a signed addendum!), and raw lab appendices vs. narrative ranges. Hold dependent calculations OPEN under conflicting inputs and trace coupled upstream/downstream hold-points via dependency graph.
3. **Offsite Interfaces & Plan-Note Carry-Through:** Check acceptance/closeout records for receiving infrastructure and legal discharge/access status within the evidence provided. Confirm governing master-study flows/elevations carry through verbatim into revised plan notes.
4. **Authority & Approval Chain:** Establish asset ownership, condition applicability, advisory vs. final authority sequence, and prerequisite approvals from project documents; state schedule/date impacts and concrete blocking actions explicitly.
5. **QTO / Estimate Evidence Bar:** Modify or reclassify carried items only with explicit drawing, schedule, measurement, or approved-RFI proof; audit unique structure IDs 1-to-1 against double-counting; maintain full decimal precision through line extensions and subtotals.

### Common Civil & Geotech Audit Traps
| Audit Trap | Engineering Consequence | Prevention |
|---|---|---|
| Multiplying hydrostatic water pressure `u` by `Ka` | Drops `(1 - Ka) * u` from lateral wall thrust | Separate `sigma'_v * Ka` from full `u = gamma_w * z_w` |
| Using `ln` instead of `log10` in `S_c` | Scales `C_c`/`C_r` consolidation by `ln(10) ≈ 2.303x` | Explicitly call `math.log10(...)` in code |
| Stopping settlement check above a deep soft clay layer | Underpredicts long-term consolidation settlement | Integrate `S_upper + S_lower` through all significant compressible strata |
| Using signed `B - 2*e` when `e < 0` or checking uniaxial kern only | Overstates `B'` or misses corner uplift under biaxial moment | Use `|e_B|`, `|e_L|` and biaxial `6|e_B|/B + 6|e_L|/L <= 1` |
| Accepting field dry density above ZAV curve | Physically impossible compaction sign-off (`S > 100%`) | Compute `gamma_zav` for every Proctor/nuclear test |
| Missing `SY <-> SF` (`9x`) or `CY <-> CF` (`27x`) unit slip | Severe cost estimate error | Enforce unit-suffixed variables and cross-check unit prices |
| Ignoring datum shifts, tailwater, or clogged principal outlet | Overtopping or false hydraulic clearance | Reconcile vertical datum, HGL/tailwater & blockage cases |
| Crediting unauthorized composite bearing on ground-improved footings | Undersized footings fail native `q_allow,native` gate | Keep `q_net <= q_allow,native` (with GWT) unless written spec permits |
| Checking submittal math without `(X,Y,Z)` as-built overlay | Endorses impossible grade/water/tieback/headroom premises | Overlay completed structures, headroom & offsite works first |
| Reclassifying carried QTO items without explicit plan/RFI proof | Speculative subtotal shift or double-counting | Require verifiable plan/RFI evidence, 1-to-1 ID audit & full precision |
