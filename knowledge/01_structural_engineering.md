# Structural Engineering Reference Handbook (US & International Codes)

## 1. ASCE 7-22 / 7-16 Load Combinations (LRFD & ASD)

Always confirm whether the governing code edition is **ASCE 7-16** or **ASCE 7-22** (critical differences in snow load factors and wind `Kd` placement!) and NEVER mix LRFD factored loads with ASD allowable capacities.

### Strength Design (LRFD — ASCE 7 Sec. 2.3.1 & 2.3.6)
1. `1.4 D`
2. `1.2 D + 1.6 L + (0.5 Lr or 0.5 R or 0.5 S [7-16] or 0.3 S [7-22])`
3. `1.2 D + (1.6 Lr or 1.6 R or 1.6 S [7-16] or 1.0 S [7-22]) + (L or 0.5 W)` *(L factor may be 0.5 if Lo <= 100 psf except garages/assembly)*
4. `1.2 D + 1.0 W + L + (0.5 Lr or 0.5 R or 0.5 S [7-16] or 0.3 S [7-22])`
5. `0.9 D + 1.0 W` *(critical for uplift, overturning, and tension anchors)*
6. Seismic basic: `(1.2 + 0.2 SDS) D + rho * QE + L + 0.2 S` *(LRFD Ev = +0.2 SDS D)*
7. Seismic uplift: `(0.9 - 0.2 SDS) D + rho * QE` *(LRFD Ev = -0.2 SDS D)*
8. Overstrength (collectors, transfer elements, discontinuous systems): replace `rho * QE` with `Omega_0 * QE`.

### Allowable Stress Design (ASD — ASCE 7 Sec. 2.4.1 & 2.4.5)
1. `D`
2. `D + L`
3. `D + (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
4. `D + 0.75 L + 0.75 (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
5. `D + 0.6 W`
6. `D + 0.75 L + 0.75 (0.6 W) + 0.75 (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
7. `0.6 D + 0.6 W` *(uplift/overturning)*
8. Seismic: `(1.0 + 0.14 SDS) D + 0.7 rho * QE`; `(1.0 + 0.105 SDS) D + 0.75 L + 0.75 (0.7 rho * QE) + 0.75 (1.0 S [7-16] or 0.7 S [7-22])`; `(0.6 - 0.14 SDS) D + 0.7 rho * QE`.

- **ASCE 7-16 vs. ASCE 7-22 Snow & Wind Pitfall:** ASCE 7-22 shifted ground snow loads `p_g` to strength-level reliability (300–1700 yr MRI by Risk Category), lowering LRFD snow factors from `1.6 S / 0.5 S` (7-16) to **`1.0 S / 0.3 S`** (7-22) and ASD from `1.0 S` to **`0.7 S`**. Similarly, ASCE 7-22 moved wind directionality `Kd` OUT of `qz` into the component/MWFRS pressure equation — never double-count or omit `Kd`!

### Wind & Seismic Key Equations
- **Wind velocity pressure (ASCE 7 Ch. 26–27):**
  - **ASCE 7-16:** `qz = 0.00256 * Kz * Kzt * Kd * Ke * V^2` (psf, `V` in mph) | SI: `qz = 0.613 * Kz * Kzt * Kd * Ke * V^2` (Pa, `V` in m/s).
  - **ASCE 7-22:** `qz = 0.00256 * Kz * Kzt * Ke * V^2` (psf; `0.613` in SI), then apply `Kd` in wind pressure equations (`p = q * G * Cp * Kd - qi * (GCpi) * Kd` for MWFRS).
  - Internal pressure `GCpi = +/-0.18` (enclosed) or `+/-0.55` (partially enclosed). Check BOTH `+GCpi` and `-GCpi` for net roof uplift and wall suction.
  - **Pitfall:** ASCE 7-10/16/22 wind speeds `V` are strength-level (MRI 300–1700 yr) so LRFD uses `1.0 W` and ASD uses `0.6 W`. Never apply legacy ASCE 7-05 `1.6 W` to strength-level wind pressures.
- **Seismic ELF (ASCE 7 Ch. 12):**
  - Base shear `V = Cs * W`, vertical distribution `Cvx = (wx * hx^k) / sum(wi * hi^k)` (`k = 1` for `T <= 0.5 s`, `2` for `T >= 2.5 s`, linear between).
  - Diaphragm design force (Sec. 12.10.1.1): `Fpx = (sum_i=x..n Fi / sum_i=x..n wi) * wpx`, bounded by `0.2 * SDS * Ie * wpx <= Fpx <= 0.4 * SDS * Ie * wpx`. Verify both LRFD and ASD scaling when checking diaphragm unit shear.

---

## 2. Diaphragm Shear, Chord & Collector Forces

- **Simple-span uniform diaphragm (length `L` between supports, width/depth `d` parallel to load):**
  - End reaction `V_max = w * L / 2`; unit diaphragm shear `v = V_max / d` (plf or kN/m).
  - Chord tension/compression at midspan: `T_c = C_c = M_max / d = (w * L^2) / (8 * d)`. Reduce `d` at major openings or check sub-diaphragm chords around openings!
- **Drag struts / collectors:**
  - Along any shear-wall line of total depth `d` with wall segment length `L_w < d`, the collector delivers the unbalanced diaphragm shear into the wall:
    - Unit diaphragm shear delivered along line: `v_d = R_line / d`.
    - Unit shear resisted by wall: `v_w = R_line / L_w`.
    - Maximum axial collector force occurs at wall ends: integrate `(v_d - v_w)` along the line (for a single wall at one end of line `d`, `F_coll = v_d * (d - L_w)`).
  - **Seismic collector amplification:** In SDC C–F, collectors and their connections to vertical elements must be designed with seismic overstrength `Omega_0` (ASCE 7 Sec. 12.10.2.1), except where limited by system capacity.

---

## 3. Shear-Wall Distribution (Flexible vs. Rigid Diaphragm)

| Diaphragm Model | Lateral Load Distribution | Torsion |
|---|---|---|
| **Flexible** (untopped wood/bare steel deck meeting ASCE 7 Sec. 12.3.1.1/12.3.1.3) | Tributary area to each parallel shear-wall line | None (except local cantilever overhang) |
| **Rigid** (concrete slabs / stiff topped composite decks) | Proportional to relative wall stiffness `k_i` + torsional shear | Required: actual `e = |x_cm - x_cr|` plus `+/- 5%` accidental eccentricity |

- **Wall lateral stiffness `k_i`** (shear + flexural deformation):
  - Cantilever wall: `k_i = 1 / [ h^3 / (3 * E * I_eff) + 1.2 * h / (G * A_w) ]`
  - Fixed-fixed pier: `k_i = 1 / [ h^3 / (12 * E * I_eff) + 1.2 * h / (G * A_w) ]`
  - For cracked concrete walls (ACI 318 Table 6.6.3.1.1(a)), use `I_eff = 0.35 Ig` (cracked) or `0.70 Ig` (uncracked), `G ≈ 0.4 Ec`.
- **Center of rigidity & torsional distribution:**
  - `x_cr = sum(k_yi * x_i) / sum(k_yi)`, `y_cr = sum(k_xi * y_i) / sum(k_xi)`
  - Polar rotational stiffness `J = sum(k_yi * (x_i - x_cr)^2) + sum(k_xi * (y_i - y_cr)^2)`
  - Total shear on wall `i` (load `V_y` along Y): `V_yi = V_y * (k_yi / sum(k_y)) + M_t * k_yi * (x_i - x_cr) / J`
  - **Critical rule:** Check BOTH `+e_acc` and `-e_acc` (`e_acc = 0.05 * B_perp`), and NEVER subtract torsional shear when it opposes direct shear (ASCE 7 Sec. 12.8.4.2; neglect negative/beneficial torsion).
  - When diaphragm classification is semi-rigid or uncertain, envelope flexible and rigid distributions if specified by code/brief.

---

## 4. AISC 360 Steel Member & Connection Limit States

| Limit State | Nominal Strength `Rn` / `Pn` / `Mn` | LRFD `phi` | ASD `Omega` |
|---|---|---|---|
| Tension yielding (D2) | `Fy * Ag` | `0.90` | `1.67` |
| Tension rupture (D2) | `Fu * Ae` (`Ae = U * An`) | `0.75` | `2.00` |
| Compression flexural buckling (E3) | `Fcr * Ag` (`KL/r <= 200` recommended) | `0.90` | `1.67` |
| Flexure yielding / LTB (F2) | `Mp = Fy * Zx` or LTB `Mn(Lb, Lp, Lr, Cb)` | `0.90` | `1.67` |
| Shear rolled I-shape (G2) | `0.6 * Fy * Aw * Cv1` | `1.00` (`h/tw <= 2.24*sqrt(E/Fy)`), else `0.90` | `1.50` / `1.67` |
| Bolt shear / tension (J3) | `Fnv * Ab` / `Fnt * Ab` | `0.75` | `2.00` |
| Bolt bearing & tearout (J3.10) | `min(1.2*lc*t*Fu, 2.4*d*t*Fu)` (deformation considered) | `0.75` | `2.00` |
| Fillet weld (J2.4) | `0.60 * FEXX * (0.707 * w * L_eff)` (+ base-metal check!) | `0.75` | `2.00` |
| Block shear (J4.3) | `0.6*Fu*Anv + Ubs*Fu*Ant <= 0.6*Fy*Agv + Ubs*Fu*Ant` | `0.75` | `2.00` |

- **Compression `Fcr` (AISC E3):** `Fe = pi^2 * E / (KL/r)^2`. If `KL/r <= 4.71 * sqrt(E/Fy)` (i.e. `Fy/Fe <= 2.25`), `Fcr = 0.658^(Fy/Fe) * Fy`; else `Fcr = 0.877 * Fe`. Always verify local buckling (`b/t`, `h/tw`) for slender elements (E7).
- **Combined axial + flexure (AISC H1):**
  - If `Pr / Pc >= 0.2`: `Pr/Pc + (8/9) * (Mrx/Mcx + Mry/Mcy) <= 1.0`
  - If `Pr / Pc < 0.2`: `Pr/(2*Pc) + (Mrx/Mcx + Mry/Mcy) <= 1.0`
- **Pitfalls:** Using `A325-X` (threads excluded) without verifying grip length; forgetting `Cb = 1.0` conservatively vs. unbraced bottom flange under wind uplift; omitting prying action (`Q`) on tension flange bolts/hangers; skipping base-metal shear rupture next to thick fillet welds.

---

## 5. ACI 318 Concrete Flexure, Shear & Punching

- **Flexure (ACI 318-19 Ch. 9/22):**
  - Rectangular stress block: `a = As * fy / (0.85 * f'c * b)`, `c = a / beta_1` (`beta_1 = 0.85` for `f'c <= 4000 psi`, minus `0.05` per `1000 psi` above `4000`, min `0.65`).
  - `Mn = As * fy * (d - a / 2)`. Net tensile strain `epsilon_t = 0.003 * (dt - c) / c`. Tension-controlled (`phi = 0.90`) requires `epsilon_t >= epsilon_ty + 0.003` (`0.005` for Grade 60).
  - Minimum beam reinforcement: `As,min = max(3*sqrt(f'c)/fy, 200/fy) * bw * d` (psi). Minimum slab shrinkage/temp: `0.0018 * Ag` (Grade 60).
- **One-way shear (ACI 318-19 Table 22.5.5.1, `phi = 0.75`):**
  - With `Av >= Av,min`: `Vc = 2 * lambda * sqrt(f'c) * bw * d` (or `8 * lambda * rho_w^(1/3) * sqrt(f'c) * bw * d`, psi).
  - With `Av < Av,min` (slabs, footings, joists without stirrups): **size-effect factor applies!** `Vc = 8 * lambda_s * lambda * rho_w^(1/3) * sqrt(f'c) * bw * d`, where `lambda_s = min(sqrt(2 / (1 + d/10)), 1.0)` (`d` in inches).
  - Stirrup shear: `Vs = Av * fyt * d / s`, capped at `Vs <= 8 * sqrt(f'c) * bw * d`.
- **Two-way (punching) shear (ACI 318-19 Sec. 22.6, `phi = 0.75`):**
  - Critical section `b_0` at `d/2` around column/baseplate perimeter.
  - `vc = min(4, 2 + 4/beta, alpha_s * d / b_0 + 2) * lambda_s * lambda * sqrt(f'c)` (psi), where `alpha_s = 40` (interior), `30` (edge), `20` (corner), `beta = c_long / c_short`.
  - Check unbalanced moment transfer `v_u = Vu / (b_0 * d) + gamma_v * Mu * c_AB / J_c`!
- **SI conversion note:** In `sqrt(f'c)` formulas, `1*sqrt(f'c [psi]) = 0.083*sqrt(f'c [MPa])` (so `2*sqrt(f'c [psi]) -> 0.17*sqrt(f'c [MPa])`, `4*sqrt(f'c [psi]) -> 0.33*sqrt(f'c [MPa])`). Never substitute MPa directly into US psi constants!

---

## 6. SDI Steel Roof Deck Gravity & Diaphragm Capacity

- **Gravity (SDI RD / AISI S100):** Verify bare deck type (e.g., 1.5" Type B wide-rib, Type F, 3" Type N), base steel thickness (22 ga `0.0295 in`, 20 ga `0.0358 in`, 18 ga `0.0474 in`, 16 ga `0.0598 in`), span condition (1-, 2-, or 3-span continuous), superimposed uniform load vs. catalog ASD/LRFD capacity, interior/exterior web crippling at bearing length `N`, construction point load (`200 lb` per ft width), and live deflection (`L/240` or `L/360`). Check roof ponding stiffness on flat roofs (`Cp + 0.9*Cs <= 0.25` per AISC Appendix 2).
- **Diaphragm (SDI DDM04 / AISI S310):**
  - Nominal shear strength `Sn = min(Snf, Snb)` (plf), where `Snf` is fastener-controlled (support pattern such as `36/4`, `36/7`, `36/9` puddle welds, #12/#14 screws, or PAFs + sidelap screw/button-punch count per span) and `Snb` is panel out-of-plane buckling.
  - **Resistance / Safety Factors (AISI S310 Table B1.1 — check load type!):**
    - Wind: Screws `phi = 0.70` (`Omega = 2.35`); Welds `phi = 0.55` (`Omega = 3.00`, or `0.70`/`2.35` only if special criteria met — check governing catalog notes).
    - Seismic / Other: Screws `phi = 0.65` (`Omega = 2.50`); Welds `phi = 0.55` (`Omega = 3.00`).
    - Out-of-plane buckling `Snb`: `phi = 0.80` (`Omega = 2.00`).
  - Always check **diaphragm flexibility/drift** using shear stiffness `G'` (kip/in): `Delta_diaph = (5*w*L^4)/(384*E*I_chord) + (w*L^2)/(8*d*G')`.

---

## 7. Temporary Frames & Shoring Over Occupied Floors

- **Design loads (ASCE/SEI 37 Sec. 4.2):** Dead load of formwork/equipment + construction live load by work class (`20 psf` very light duty, `25 psf` light duty, `50 psf` medium duty / material staging, `75 psf` heavy duty / motorized buggies, plus concentrated wheel/jack loads) + minimum horizontal stability load (`max(2% of total dead + live vertical load, 100 plf, or reduced wind)`).
- **Load path onto existing structure:**
  - Verify existing slab/beam/column reserve capacity (`phi*Mn`, `phi*Vn`, punching shear under shore baseplates/cribbing, and beam torsion/web crippling). Spread concentrated post loads using timber/steel sill spreader beams aligned over existing beams or columns whenever possible!
  - Multi-story reshoring: share loads proportionally to slab flexural stiffness `EI` across shored levels; never exceed any supporting slab's factored capacity.
- **Occupied-space protection:** Strict deflection/vibration control to prevent ceiling cracking or partition distress below, verified anchorage/friction against sliding (`FOS >= 1.5`), continuous lateral X-bracing on tall posts (check unbraced `KL/r` of telescoping shore jacks), and zero intrusion into occupied egress or active MEP zones.

---

## 8. Discrete Spacing, Sign Fidelity & Spatially Varying Loads

- **Discrete Spacing (Fencepost Check):** For any maximum center-to-center spacing `s_max` along `L` (bolts, tie-downs, anchors, stirrups, braces), enforce `s_actual = L_eff / (N - 1) <= s_max`, requiring `N >= max(N_min, ceil(L_eff / s_max) + 1)` (`L_eff = L` or `L - 2*e_end`; `ceil(L_eff / s_max)` counts intervals, not elements!).
- **Spatially Varying / Piecewise Loads (`max / min > 1.10`):** Probe `min`/`max` load intensity and stiffness along every boundary/segment; integrate piecewise verbatim whenever `max / min > 1.10` (never smear unless proven `< 1%` across all governing reactions, shear, moment, chords, and drift).
- **Data-Driven Sign Convention & Global Equilibrium:** Verify raw input pressure/load table signs against physical load direction and global equilibrium (`sum F_x`, `sum F_y`, `sum M`)—especially on re-entrant corners and non-convex faces—never inferring signs from geometry normals alone.

---

## 9. Review-Comment Disposition & Drawing Revision Discipline

- **Disposition workflow:** Log every review comment in a structured matrix (`ID`, `Sheet/Calc Ref`, `Comment Summary`, `Technical Verification`, `Disposition`, `Action Taken / Cloud Rev`).
- **Verify before accepting:** Never blindly concede an erroneous comment, and never dismiss a valid safety comment. Re-compute independently with code citations:
  - `Accept`: update calculations, drawings, schedules, and revision clouds/deltas consistently.
  - `Accept with Modification`: explain alternative compliant detail and prove equal/superior safety.
  - `Clarify / Reject`: cite exact code section, load combination, and verified calculation proving compliance.
- **Cross-sheet & equilibrium audit:** Sum of column/wall vertical reactions must match total gravity load within `< 1–2%`; base shear must match `Cs * W` (or total wind pressure integral); member sizes, bolt counts, weld sizes, and rebar callouts must match identically across calculation memo, schedules, plans, and section details.
- **Net mass, `w_px` axis convention & staged-erection equilibrium:** Deduct permanent door/louver/dock openings from tributary wall seismic weights consistently with roof-opening deductions unless criteria prescribe gross area. Verify explicitly whether reported distributed load `w_px` (`plf`) divides by perpendicular diaphragm span or load-parallel wall-line length when `L_x != L_y`. During partial erection when a roof zone is unfastened, an erected parallel shear wall **never carries zero force**—it still carries its own in-plane seismic self-inertia (`factor_stage * Cs * W_wall,net`) directly to foundations/bracing, reconciled across every required envelope (`flexible`/`rigid`/`semi-rigid`) so `sum(F_walls) == V_total`. For multi-zone semi-rigid FEA shear panels in series, combine shear stiffnesses in **series** (`1/G'_eff = sum(alpha_i / G'_i)`) and re-verify mesh discretization when competing limit states sit within `5%` DCR.
- **Issue-state added-sheet numbering, index ordering & void-markup completeness:**
  - *Pre-advertisement reissue*: number added sheets sequentially in the matching sheet-type series.
  - *Post-advertisement (`Amendment`/`Addendum`/`Modification`)*: advertised sheet numbers are **frozen**; inserted sheets MUST append an **alphanumeric Supplemental Drawing Designator** (`A`, `B`, `C`...) to the preceding sheet of that type (e.g., `X-101A`) rather than inventing new sequential numbers, and propagate identical sheet IDs from one single-source table across index, register, revision log, and issue plan.
  - *Canonical drawing index order*: keep front-matter cover/index sheets (`G-001` Cover -> `GI-001` Drawing Index -> `GI-002` General Notes) in order; within technical disciplines, place General Notes (`X-00N`) before Plans/Elevations/Sections/Details and verify discipline order (`S` vs `A`) against the governing CAD standard.
  - *Non-directive / void markups*: classify EVERY comment unable to legally direct a change—including **comments previously closed/elevated in an earlier review phase and never reopened**, annotations on superseded prints, unauthorized authors, or wrong-discipline reviewers—consistently as `VOID` in both the disposition register and `void_markups` basis table with its governing ground.

### Common Structural Pitfalls
| Structural Pitfall | Consequence | Prevention |
|---|---|---|
| Mixing ASCE 7-16 (`1.6 S`) and 7-22 (`1.0 S` / moved `Kd`) | Over-designs snow by `60%` or double-counts/omits `Kd` | State governing ASCE 7 edition at top of calcs |
| Subtracting beneficial torsion on rigid-diaphragm walls | Under-designs windward/stiff shear walls | Check `+e_acc` & `-e_acc`; set negative torsional shear to `0` |
| Omitting `Omega_0` on seismic collectors (SDC C–F) | Premature brittle drag-strut connection failure | Apply `Omega_0 * QE` to collector members & wall ties |
| Forgetting ACI 318-19 size-effect `lambda_s` on thick slabs | Overestimates unreinforced shear capacity `Vc` | Always compute `lambda_s = min(sqrt(2/(1+d/10)), 1.0)` |
| Using `phi = 0.70` wind screw factor for seismic deck welds | Unconservative diaphragm shear capacity (`0.55` req'd) | Match AISI S310 Table B1.1 `phi/Omega` to fastener & load |
| Checking shoring only for post axial buckling | Punches through or cracks occupied slab below | Check existing slab `phi*Mn`, punching, and spreader beams |
| Using `ceil(L / s_max)` without `+ 1` for discrete connectors | Fencepost error; actual spacing `L/(N-1)` exceeds `s_max` | Enforce `N >= max(N_min, ceil(L_eff/s_max) + 1)` explicitly |
| Smearing stepped/localized loads (`max/min > 1.10`) or stiffnesses | Underestimates peak shear, reactions, or local drift | Integrate piecewise loads & stiffness zones verbatim (`< 1%` check) |
| Inferring pressure signs from geometry normals on non-convex faces | Reversed force vector; global equilibrium & base shear wrong | Reconcile raw pressure-table signs with `sum F_x`, `sum F_y`, `sum M` |
