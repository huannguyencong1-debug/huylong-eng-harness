# Structural Engineering Reference Handbook (US & International Codes)

## 1. ASCE 7-22 / 7-16 Load Combinations (LRFD & ASD)

Always confirm whether the governing code edition is **ASCE 7-16** or **ASCE 7-22** (critical differences in snow load factors and wind `Kd` placement!) and NEVER mix LRFD factored loads with ASD allowable capacities.

### Strength Design (LRFD — ASCE 7 Sec. 2.3.1 & 2.3.6)
1. `1.4 D`
2. `1.2 D + 1.6 L + (0.5 Lr or 0.5 R or 0.5 S [7-16] or 0.3 S [7-22])`
3. `1.2 D + (1.6 Lr or 1.6 R or 1.6 S [7-16] or 1.0 S [7-22]) + (L or 0.5 W)` *(L factor may be 0.5 if Lo <= 100 psf except garages/assembly)*
4. `1.2 D + 1.0 W + L + (0.5 Lr or 0.5 R or 0.5 S [7-16] or 0.3 S [7-22])`
5. `0.9 D + 1.0 W` *(critical for uplift, overturning, and tension anchors)*
6. Seismic basic: `(1.2 + 0.2 SDS) D + rho * QE + L + (0.2 S [7-16] or 0.15 S [7-22])` *(LRFD Ev = +0.2 SDS D)*
7. Seismic uplift: `(0.9 - 0.2 SDS) D + rho * QE` *(LRFD Ev = -0.2 SDS D)*
8. Overstrength (collectors, transfer elements, discontinuous systems): replace `rho * QE` with `Omega_0 * QE`. Also check tornado (`W_T` in ASCE 7-22 Ch. 32), earth (`H`), fluid (`F`), and self-straining (`T`) load combinations when applicable.

### Allowable Stress Design (ASD — ASCE 7 Sec. 2.4.1 & 2.4.5)
1. `D`
2. `D + L`
3. `D + (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
4. `D + 0.75 L + 0.75 (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
5. `D + 0.6 W`
6. `D + 0.75 L + 0.75 (0.6 W) + 0.75 (Lr or R or 1.0 S [7-16] or 0.7 S [7-22])`
7. `0.6 D + 0.6 W` *(uplift/overturning)*
8. Seismic: `(1.0 + 0.14 SDS) D + 0.7 rho * QE`; `(1.0 + 0.105 SDS) D + 0.75 L + 0.75 (0.7 rho * QE) + (0.75 S [7-16] or 0.1 S [7-22])`; `(0.6 - 0.14 SDS) D + 0.7 rho * QE`.

- **ASCE 7-16 vs. 7-22 Snow & Wind:** ASCE 7-22 moved ground snow `p_g` to strength-level, lowering LRFD snow factors from `1.6S/0.5S/0.2S` (7-16) to **`1.0S/0.3S/0.15S`** (7-22) and ASD from `1.0S/0.75S` to **`0.7S/0.1S`**. ASCE 7-22 also moved `Kd` OUT of `qz` into the pressure equations — never double-count or omit `Kd`. Check both lateral axes and orthogonal combinations (`100%+30%`) when required.

### Wind & Seismic Key Equations
- **Wind velocity pressure (ASCE 7 Ch. 26–27):**
  - **ASCE 7-16:** `qz = 0.00256 * Kz * Kzt * Kd * Ke * V^2` (psf, `V` in mph) | SI: `qz = 0.613 * Kz * Kzt * Kd * Ke * V^2` (Pa, `V` in m/s).
  - **ASCE 7-22:** `qz = 0.00256 * Kz * Kzt * Ke * V^2` (psf; `0.613` in SI), then apply `Kd` in wind pressure equations (`p = q * G * Cp * Kd - qi * (GCpi) * Kd` for MWFRS).
  - Internal pressure `GCpi = +/-0.18` (enclosed) or `+/-0.55` (partially enclosed). Check BOTH `+GCpi` and `-GCpi` for net roof uplift and wall suction.
  - **Pitfall:** ASCE 7-10/16/22 wind speeds `V` are strength-level (MRI 300–1700 yr) so LRFD uses `1.0 W` and ASD uses `0.6 W`. Never apply legacy ASCE 7-05 `1.6 W` to strength-level wind pressures.
- **Seismic ELF (ASCE 7 Ch. 12):**
  - Base shear `V = Cs * W`, vertical distribution `Cvx = (wx * hx^k) / sum(wi * hi^k)` (`k = 1` for `T <= 0.5 s`, `2` for `T >= 2.5 s`, linear between).
  - Diaphragm design force (ASCE 7-22 Sec. 12.10.1.1): compute equation branch `F_px = (sum_i=x..n F_i / sum_i=x..n w_i) * W_px` (bounded **for this branch** by `0.2*SDS*Ie*W_px <= F_px <= 0.4*SDS*Ie*W_px`), ALSO perform the mandatory structural-analysis check, and **add applicable transfer forces** (from vertical SFRS discontinuities OR relative lateral stiffness changes above/below the diaphragm, amplified by `Omega_0` for Type 4 out-of-plane offsets) into Eq. `(12.10-1)`–`(12.10-3)` even when `F_px` governs. Distinguish `W_px`, `F_px`, and `q(s)` (`integral q ds == F_px`).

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
  - **Torsion & amplification rule:** Retain signed inherent torsion `M_t = V * e_actual` from actual mass-vs-rigidity eccentricity, apply `+e_acc` and `-e_acc` (`e_acc = 0.05 * B_perp`) per governing ASCE 7 edition/SDC/irregularity rules (amplifying by `A_x` where horizontal torsional irregularity exists), and do not allow accidental torsion to reduce direct shear below the zero-accidental-torsion value.
  - When diaphragm classification is semi-rigid or uncertain, envelope flexible and rigid distributions if specified by code/brief.

---

## 4. AISC 360 Steel Member & Connection Limit States

| Limit State | Nominal Strength `Rn` / `Pn` / `Mn` | LRFD `phi` | ASD `Omega` |
|---|---|---|---|
| Tension yielding (D2) | `Fy * Ag` | `0.90` | `1.67` |
| Tension rupture (D2) | `Fu * Ae` (`Ae = U * An`) | `0.75` | `2.00` |
| Compression flexural buckling (E3) | `Fcr * Ag` (`KL/r <= 200` recommended) | `0.90` | `1.67` |
| Flexure compact I-shape (F2) | `Mp = Fy * Zx` or LTB `Mn(Lb, Lp, Lr, Cb)` *(check FLB F3/F4 if noncompact/slender)* | `0.90` | `1.67` |
| Shear rolled I-shape (G2) | `0.6 * Fy * Aw * Cv1` | `1.00` (`h/tw <= 2.24*sqrt(E/Fy)`), else `0.90` | `1.50` / `1.67` |
| Bolt shear / tension / slip (J3) | `Fnv * Ab` / `Fnt * Ab` *(check combined J3.7 & slip J3.8)* | `0.75` | `2.00` |
| Bolt bearing & tearout (J3.10/J3.11) | Separate bearing `2.4*d*t*Fu` & tearout `1.2*lc*t*Fu` *(std/oversize/short-slotted; adjust for long-slotted perp to load)* | `0.75` | `2.00` |
| Fillet weld (J2.4) | `0.60 * FEXX * (0.707 * w * L_eff)` (+ base-metal J4 check!) | `0.75` | `2.00` |
| Block shear (J4.3) | `min(0.6*Fu*Anv + Ubs*Fu*Ant, 0.6*Fy*Agv + Ubs*Fu*Ant)` | `0.75` | `2.00` |

- **Compression `Fcr` (AISC E3):** `Fe = pi^2 * E / (KL/r)^2`. If `KL/r <= 4.71 * sqrt(E/Fy)` (i.e. `Fy/Fe <= 2.25`), `Fcr = 0.658^(Fy/Fe) * Fy`; else `Fcr = 0.877 * Fe`. Always verify local buckling (`b/t`, `h/tw`) for slender elements (E7).
- **Combined axial + flexure (AISC H1):**
  - If `Pr / Pc >= 0.2`: `Pr/Pc + (8/9) * (Mrx/Mcx + Mry/Mcy) <= 1.0`
  - If `Pr / Pc < 0.2`: `Pr/(2*Pc) + (Mrx/Mcx + Mry/Mcy) <= 1.0`
- **Pitfalls:** Using `A325-X` (threads excluded) without verifying grip length; forgetting `Cb = 1.0` conservatively vs. unbraced bottom flange under wind uplift; omitting prying action (`Q`) on tension flange bolts/hangers; skipping base-metal shear rupture next to thick fillet welds.

---

## 5. ACI 318 Concrete Flexure, Shear & Punching

- **Flexure (ACI 318-19 Ch. 9/22):**
  - Rectangular stress block (verify steel yields via strain compatibility `epsilon_s >= epsilon_ty` before using `As * fy`): `a = As * fy / (0.85 * f'c * b)`, `c = a / beta_1` (`beta_1 = 0.85` for `f'c <= 4000 psi`, minus `0.05` per `1000 psi` above `4000`, min `0.65`).
  - `Mn = As * fy * (d - a / 2)`. Net tensile strain `epsilon_t = 0.003 * (dt - c) / c`. Tension-controlled (`phi = 0.90`) requires `epsilon_t >= epsilon_ty + 0.003` (`0.005` for Grade 60).
  - Minimum beam reinforcement: `As,min = max(3*sqrt(f'c)/fy, 200/fy) * bw * d` (psi). Minimum slab shrinkage/temp: `0.0018 * Ag` (Grade 60).
- **One-way shear (ACI 318-19 §§22.5.3.1–2, 22.5.5.1, Table 22.5.5.1, inch-pound):**
  - Strength reduction `phi`: standard `0.75`, EXCEPT **seismic shear `phi = 0.60`** per **§21.2.4.1** for members resisting `E` whose nominal shear strength is less than the shear corresponding to **maximum nominal flexural strength** (with factored axial loads from combos including `E`); under **§§21.2.4.2–3**, diaphragm and foundation shear `phi` shall not exceed the least shear `phi` used for vertical elements of the primary SFRS.
  - Concrete strength cap: enforce **`sqrt(f'c) <= 100 psi`** (§22.5.3.1; §22.5.3.2 exception ONLY for beams/joists meeting §§9.6.3.4/9.6.4.2 min transverse reinforcement).
  - Axial term: **`min(N_u / (6 * A_g), 0.05 * f'c)`** (`N_u` concurrent with shear, compression positive, tension negative), and clamp total **`0 <= Vc <= 5 * lambda * sqrt(f'c) * bw * d`** (can govern even at `N_u = 0`).
  - With `Av >= Av,min`: `Vc = [2*lambda*sqrt(f'c) + min(N_u/(6*A_g), 0.05*f'c)] * bw * d` (or `8*lambda*rho_w^(1/3)*sqrt(f'c) + ...`), clamped to `[0, 5*lambda*sqrt(f'c)*bw*d]`.
  - With `Av < Av,min` (check ACI edition footing/mat exemptions): `Vc = [8*lambda_s*lambda*rho_w^(1/3)*sqrt(f'c) + min(N_u/(6*A_g), 0.05*f'c)] * bw * d`, `lambda_s = min(sqrt(2/(1+d/10)), 1.0)` (`d` in.), clamped to `[0, 5*lambda*sqrt(f'c)*bw*d]`.
  - Stirrup shear: `Vs = Av * fyt * d / s <= 8 * sqrt(f'c) * bw * d`.
- **Two-way (punching) shear (ACI 318-19 §§22.6.3.1, 22.6.5, `phi = 0.75` or seismic `§21.2.4`):**
  - Enforce **`sqrt(f'c) <= 100 psi`** (§22.6.3.1). Critical perimeter `b_0` at `d/2` (deduct nearby openings §22.6.4.3; adjust edge/corner columns).
  - `vc = min(4, 2 + 4/beta, alpha_s * d / b_0 + 2) * lambda_s * lambda * sqrt(f'c)` (psi), `alpha_s = 40/30/20` (int/edge/corner), `beta = c_long / c_short`. Check biaxial unbalanced moment transfer `v_u = Vu/(b_0*d) + gamma_vx*Mux*c_x/J_cx + gamma_vy*Muy*c_y/J_cy`.
- **Concrete anchors (ACI 318 Ch. 17) & second-order stability:** Check brittle concrete breakout, pullout, side-face blowout, and pryout alongside steel strength (with tension-shear interaction), plus P-Delta second-order amplification (`B_1`/`B_2` or Direct Analysis) and service drift/vibration limits.
- **SI conversion note:** For stress `v_c = C * sqrt(f'c)` in psi -> MPa, `0.006894757 * C * sqrt(f'c_psi) = 0.083035 * C * sqrt(f'c_MPa)` (`2*sqrt(f'c_psi) -> 0.166*sqrt(f'c_MPa)`). Never substitute MPa directly into US psi constants!

---

## 6. SDI Steel Roof Deck Gravity & Diaphragm Capacity

- **Gravity (SDI RD / AISI S100):** Verify bare deck type (1.5" B, F, 3" N), catalog base-metal thickness (never nominal gauge alone), span condition (1/2/3-span), catalog ASD/LRFD capacity, web crippling at bearing `N`, construction point load (`200 lb`/ft), live deflection (`L/240` or `L/360`), and roof ponding per edition: **AISC 360-16 App. 2 §2.1** requires **BOTH** Eq. `A-2-1` (`Cp + 0.9*Cs <= 0.25`) **AND** Eq. `A-2-2` (`I_d >= 25*S^4/10^6`, `S` in ft, `I_d` in `in^4/ft`) within flat-roof rectangular equally-spaced uniformly-loaded primary-member limits; **AISC 360-22 §B3.10** requires strength & stability ponding analysis whenever roof geometry can impound water.
- **Diaphragm (SDI DDM04 / AISI S310-20 w/ S1-22):**
  - For fluted panels where AISI S310 Sec. D2 applies, compute stability strength **`Snb = min(Sno, Snl)`** (combining out-of-plane panel buckling `Sno` AND exterior-support local web buckling `Snl`). Apply `phi` (LRFD) or `Omega` (ASD) to **each limit state individually** (`phi_f*Snf` vs `phi_b*Snb`, or `Snf/Omega_f` vs `Snb/Omega_b`) BEFORE taking the minimum!
  - **Resistance / Safety Factors (AISI S310-20/S1-22 Table B1.1-1 — verify governing edition/catalog):**
    - Wind: Welds `phi = 0.75` (`Omega = 2.15`); Screws `phi = 0.80` (`Omega = 2.00`).
    - Seismic / Other: Welds `phi = 0.55` (`Omega = 3.00`); Screws `phi = 0.70` (`Omega = 2.30`).
    - Panel stability `Snb = min(Sno, Snl)`: `phi = 0.80` (`Omega = 2.00`).
  - Check **diaphragm deflection** with consistent units (`w`, `L`, `d`, equivalent chord `I_chord`, and shear stiffness `G'`): `Delta_diaph = (5*w*L^4)/(384*E*I_chord) + (w*L^2)/(8*d*G')` (adjust coefficient for non-uniform loads or overhangs).

---

## 7. Temporary Frames & Shoring Over Occupied Floors

- **Design loads (ASCE/SEI 37-14 §§2.3.1, 4.2, 4.4 & Ch. 6):** Gravity dead load + construction live load (`20–75 psf` + concentrated wheel/jack loads). For lateral construction loads (§4.4), envelope the **most adverse structural effect** in each direction from: (a) loaded material buggies at runway level (**`20%`** for 1 buggy, **`10%`** for `>= 2`), (b) equipment reactions (**`max(computed, rated)`**), (c) personnel (`50 lb/person`), and (d) **`2%` of total vertical load distributed by mass** (evaluated separately from wind/seismic per §4.4), and separately check construction wind/seismic combinations per §2.3.1 / Ch. 6.
- **Load path onto existing structure:**
  - Verify existing slab/beam/column reserve capacity (`phi*Mn`, `phi*Vn`, punching shear under shore baseplates/cribbing, beam torsion/web crippling) across every construction/stripping/reshoring stage—modeling concrete age/strength, shore axial stiffness, and preload rather than assuming rigid `EI` sharing alone.
  - Spread concentrated post loads using sill spreader beams aligned over existing beams or columns whenever possible.
- **Occupied-space protection:** Control deflection/vibration, verify anchorage/friction against sliding per governing criteria, provide continuous lateral bracing on tall posts (`KL/r` of telescoping jacks), and maintain zero intrusion into occupied egress or active MEP zones.

---

## 8. Discrete Spacing, Sign Fidelity & Spatially Varying Loads

- **Discrete Spacing (Fencepost Check):** For maximum center-to-center spacing `s_max` along `L_eff` (`L` or `L - 2*e_end`, verifying end-distance rules separately), enforce `s_actual = L_eff / (N - 1) <= s_max` for `N >= 2`, requiring `N >= max(N_min, ceil(L_eff / s_max) + 1)` (guard `N <= 1` before dividing).
- **Spatially Varying / Piecewise Loads:** Preserve verbatim piecewise loading whenever intensity varies across zones, reverses sign, or contains point loads/discontinuities (never use `max/min` ratios across zero or sign flips). Only simplify if proven within published absolute and relative tolerances across all governing reactions, shear, moment, chords, and drift.
- **Coordinate System, Surface Traction & Global Equilibrium:** Confirm coordinate axes, sign conventions, and outward surface normals (`t = -p * n_out` for positive compressive pressure) directly against primary input tables, then verify global equilibrium (`sum F_x`, `sum F_y`, `sum M`) as an independent second check.

---

## 9. Review-Comment Disposition & Drawing Revision Discipline

- **Disposition workflow:** Log each review comment (`ID`, `Sheet/Calc Ref`, `Summary`, `Verification`, `Disposition`, `Action / Cloud Rev`); recompute with code citations before dispositioning.
- **Cross-sheet & equilibrium audit:** Reconcile gravity reactions, base shear, and member/fastener/rebar callouts across memo, schedules, plans, and details.
- **Net seismic mass, `q(s)` & erection-stage load path:** Account consistently for permanent openings and remaining components in tributary seismic weight per governing criteria. Distinguish `W_px`, `F_px` (equation branch + analysis/transfer forces per §12.10.1.1), and line load `q(s)` (`integral q ds = F_px`) when `L_x != L_y`. During partial erection, verify active bracing/connections/foundations across required distributions (`flexible`/`rigid`/`semi-rigid`). Combine multi-zone semi-rigid shear panels in **series** (`1/G'_eff = sum(alpha_i / G'_i)`) and check mesh convergence near governing limits.
- **Drawing numbering, index & non-directive comments:** Follow the governing CAD/issue standard for added sheets (pre-bid sequential vs. post-advertisement supplemental designators), keep one single-source sheet index, and classify out-of-authority or closed comments per their governing basis.

### Common Structural Pitfalls
| Structural Pitfall | Consequence | Prevention |
|---|---|---|
| Mixing ASCE 7-16 (`1.6S`/`0.2S`) and 7-22 (`1.0S`/`0.15S`, moved `Kd`) | Distorts snow/seismic combinations or double-counts/omits `Kd` | State governing ASCE 7 edition at top of calcs |
| Dropping signed inherent torsion or under-applying accidental torsion | Distorts lateral shear distribution on rigid diaphragms | Keep signed `e_actual`, envelope `+/-e_acc` & `A_x` per edition |
| Omitting `Omega_0` on seismic collectors (SDC C–F) | Premature brittle drag-strut connection failure | Apply `Omega_0 * QE` to collector members & wall ties |
| Omitting `N_u/(6*A_g)` cap, `Vc` cap, or `lambda_s` in shear | Overestimates concrete shear capacity `Vc` | Apply `min(N_u/(6*A_g), 0.05*f'c)` & clamp `Vc in [0, 5*lambda*sqrt(f'c)*bw*d]` |
| Skipping `Snl` or taking `min(Snf, Snb)` before `phi/Omega` | Misses web buckling or wrong governing diaphragm mode | Set `Snb = min(Sno, Snl)` (§D2) & apply `phi/Omega` per mode first |
| Checking shoring only for post axial buckling | Punches through or cracks occupied slab below | Model staged slab-shore stiffness, punching & spreader beams |
| Using `ceil(L / s_max)` without `+ 1` for discrete connectors | Fencepost error; actual spacing `L/(N-1)` exceeds `s_max` | Enforce `N >= max(N_min, ceil(L_eff/s_max) + 1)` (`N >= 2`) |
| Smearing stepped/sign-reversing loads or stiffness zones | Underestimates peak shear, reactions, or local drift | Integrate piecewise loads & stiffness zones verbatim |
| Assuming normal sign without checking pressure axis convention | Reversed surface traction vector despite zero net balance | Verify `t = -p * n_out` on raw tables + global equilibrium |
