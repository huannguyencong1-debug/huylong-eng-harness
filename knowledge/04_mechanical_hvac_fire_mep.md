# Mechanical HVAC, Fire Modeling & 3D MEP Coordination Reference Handbook

## 1. ASHRAE Cooling Load & Condenser-Water Heat Rejection

### Fundamental Psychrometric & Hydronic Equations
- **Airside sensible & total heat transfer:**
  - US Customary (std air `0.075 lb/ft^3`): `Q_s = 1.08 * CFM * Delta_T` (BTU/h, `°F`); `Q_lat = 4840 * CFM * Delta_W` (`lb_w/lb_da`); `Q_tot = 4.5 * CFM * Delta_h` (`BTU/lb`). Adjust constants proportionally at high altitude!
  - SI: `Q_s = rho * c_p * V_dot * Delta_T` (`≈ 1.21 * V_dot [L/s] * Delta_T [K]` in Watts); `Q_tot = rho * V_dot * Delta_h`.
  - Refrigeration ton: `1 RT = 12,000 BTU/h = 3.51685 kW`.
- **Waterside heat transfer:**
  - Pure water (US): `Q = 500 * GPM * Delta_T` (BTU/h, `°F`). For propylene/ethylene glycol, replace `500` with `8.337 * 60 * SG * c_p` (e.g., 30% PG at `45°F` uses `~483`, 40% PG uses `~468` — never use `500` blindly on glycol loops!).
  - Pure water (SI): `Q [kW] = m_dot [kg/s] * 4.186 * Delta_T [K]`.
- **Condenser heat rejection:**
  - `Q_cond = Q_evap + W_comp = Q_evap * (1 + 1 / COP) = Q_evap * (1 + (kW/ton) / 3.517)`.
  - Rule-of-thumb water-cooled chiller heat rejection: `~15,000 BTU/h` per ton (`1.25 * Q_evap`), requiring `~3.0 GPM/ton` at `10°F` condenser range (vs. `2.4 GPM/ton` at `10°F` evaporator `Delta_T`).

### Cooling Towers, Dry Coolers & Hybrid/Adiabatic Heat Rejection
- **Key thermal definitions:**
  - **Range:** `R = T_CWR - T_CWS` (hot entering water minus cold leaving water).
  - **Approach:** `A = T_CWS - T_wb` (evaporative cooling tower vs. ambient wet-bulb; typical design `5–8°F` / `2.8–4.5°C`) or `T_fluid_out - T_db` (dry cooler vs. dry-bulb; typically `10–15°F` / `5.5–8.5°C`).
  - **Cooling tower water balance:**
    - Evaporation: `E ≈ 0.00085 * GPM * Range [°F]` (`~1%` of flow per `12°F` range; verify latent heat `h_fg ≈ 1040 BTU/lb` and sensible fraction).
    - Blowdown / bleed: `B = E / (COC - 1)`, where `COC` = Cycles of Concentration (typically `3–6` depending on makeup silica/hardness/chlorides).
    - Drift loss: `D ≈ 0.000005` to `0.00005 * GPM` (`0.0005%–0.005%` with high-efficiency eliminators).
    - Total makeup water: `M = E + B + D`.
  - **Selection & energy pitfall:** Compare evaporative, dry, and adiabatic/hybrid options across **annual hourly weather bins** (accounting for water/sewer cost, fan power, pumping head, freeze protection, and chiller lift penalty at elevated condensing temperatures), NOT solely at peak full-load design day! Use AHRI 550/590 **IPLV / NPLV** for part-load chiller comparison.

### Pump & Fan Affinity Laws & Hydronic Limits
- **Affinity laws (constant system curve without static head):**
  - Flow: `Q_2 / Q_1 = N_2 / N_1`
  - Head / pressure: `H_2 / H_1 = (N_2 / N_1)^2`
  - Shaft power: `P_2 / P_1 = (N_2 / N_1)^3`
  - **Static-head trap:** Open cooling-tower circuits have fixed static lift `H_static`! System curve is `H_sys(Q) = H_static + k * Q^2`, so VFD power does NOT follow a pure cube law and minimum speed must stay above `H_static` to prevent zero-flow deadheading.
- **Pump power:** US `BHP = (GPM * H_ft * SG) / (3960 * eta_pump)`; electric `kW = BHP * 0.7457 / (eta_motor * eta_vfd)`. SI `P_elec [kW] = (rho * g * Q [m3/s] * H [m]) / (1000 * eta_pump * eta_motor * eta_vfd)`.
- **Piping velocity & friction targets:** Main chilled/condenser water velocity `<= 6–10 ft/s` (`1.8–3.0 m/s` large headers; `<= 4–6 ft/s` small branch pipes), head loss `<= 4 ft/100 ft` (`<= 400 Pa/m`). Always protect minimum chiller evaporator flow in variable-primary-flow (VPF) loops with a modulated bypass valve.

---

## 2. Federal / NIST Life-Cycle Cost Analysis (LCCA — NIST HB 135 / 10 CFR 436)

- **Core Present-Value Equation:**
  `LCC = I + Repl - Res + E + W + OM&R`
  - `I` = Initial capital investment (base date PV); `Repl` = PV of capital replacements; `Res` = PV of residual/salvage value at end of study period `N`; `E` = PV of energy costs; `W` = PV of water/sewer costs; `OM&R` = PV of recurring/non-recurring operations, maintenance & repair.
- **Discounting formulas (NEVER mix real discount rate with nominal/inflated cash flows!):**
  - Single Present Value (year `t` cost): `SPV(d, t) = 1 / (1 + d)^t`.
  - Uniform Present Value (constant real annual cost over `N` years):
    `UPV(d, N) = ((1 + d)^N - 1) / (d * (1 + d)^N)`
  - Modified Uniform Present Value (`UPV*` for annually recurring cost escalating at constant real rate `e`):
    - If `e != d`: `UPV*(d, e, N) = ((1 + e) / (d - e)) * [ 1 - ((1 + e) / (1 + d))^N ]`
    - If `e == d`: `UPV*(d, e, N) = N` (end-of-year escalated from base) — verify NIST Handbook 135 Table `UPV*` factors when project supplies DOE/NIST energy price indices!
  - Real vs. nominal discount rate (Fisher relation): `(1 + d_nom) = (1 + d_real) * (1 + i_inf)`.
- **Decision metrics:**
  - Net Savings: `NS = LCC_base - LCC_alt` (cost-effective if `NS > 0`).
  - Savings-to-Investment Ratio: `SIR = (Delta_E + Delta_W + Delta_OMR) / (Delta_I + Delta_Repl - Delta_Res)` (cost-effective if `SIR > 1.0`).
  - Simple Payback `SPB = Delta_I / Annual_Year1_Savings` (screening only; never overrides LCC/NS).
  - Residual value: linear prorated remaining useful life `(RUL / Life) * Initial_or_Repl_Cost`, discounted by `SPV(d, N)`.

---

## 3. Cooling-Water Cleaning, Flushing & Passivation Turnover Plans

Follow strict commissioning sequence before placing heat-rejection / chilled-water loops into service:
1. **Mechanical completion & pressure test:** Hydrostatic test at `1.5x` max working pressure (minimum `2–4 hr` zero-drop hold); repair leaks before insulation/flush.
2. **Sensitive equipment isolation:** Install temporary **bypass jumpers** around chillers, plate-and-frame heat exchangers, automatic control valves, and terminal coils; remove check-valve flappers/strainer baskets as required so construction debris cannot foul narrow heat-transfer passages!
3. **High-velocity dynamic flush:** Flush with clean potable/filtered water at `>= 3–6 ft/s` (`1.0–2.0 m/s`) until effluent runs visually clear and passes temporary fine-mesh basket checks.
4. **Chemical degreasing & alkaline cleaning:** Circulate mild alkaline dispersant/surfactant cleaner (`pH ~9–10.5`, heated if specified) for `12–48 hr` to remove mill scale, cutting oils, and flux, monitoring iron/oil/turbidity plateau; drain and rinse to acceptance (`turbidity < 5–10 NTU`, `pH 6.5–8.5`, total Fe `< 1–2 mg/L`, conductivity within `~10%` of makeup water).
5. **Passivation & white-rust prevention:** Immediately apply corrosion-inhibitor passivation chemistry (orthophosphate/nitrite/molybdate/azoles for carbon steel & copper alloys; controlled low-pH/phosphate passivation for **new galvanized cooling towers** to form protective zinc carbonate film and prevent white rust!).
6. **Final charge, biological control & turnover dossier:** Remove bypass jumpers, clean permanent strainers, verify glycol % and inhibitor residuals, establish biocide dosing & Legionella control per **ASHRAE Standard 188**, and compile signed water-lab certificates, pressure-test logs, flushing velocity records, and MSDS/SDS turnover package.

---

## 4. CFD / FDS Fire Modeling & Furnace Fire-Resistance Validation

- **FDS Large-Eddy Simulation (LES) mesh resolution (NUREG-1824 / FDS Validation Guide):**
  - Characteristic fire diameter: `D* = [ Q_dot / (rho_inf * c_p * T_inf * sqrt(g)) ]^(2/5)`
    - Standard ambient constants: `rho_inf = 1.204 kg/m^3`, `c_p = 1.005 kJ/(kg·K)`, `T_inf = 293 K`, `g = 9.81 m/s^2`, `Q_dot` in **kW** (so denominator `≈ 1110.4 kW / m^(5/2)`).
  - Target dimensionless mesh resolution: **`4 <= D* / dx <= 16`** (`4` coarse screening, `10` standard engineering accuracy, `16` fine resolution). Always check mesh sensitivity (e.g., halving `dx`) and keep cell aspect ratio `<= 2:1` (cubic preferred near fire plume and vents).
  - Numerical stability: maintain CFL number `0.8 <= CFL <= 1.0` (Von Neumann stability checked automatically in FDS), ensure MPI mesh interfaces align integrally (`1:1` or `2:1` cell ratio) and do not bisect the fire seat.
- **Steady-state & transient CFD solver convergence diagnostics:**
  - Scaled residuals alone are NOT sufficient! Verify ALL THREE criteria:
    1. Normalized residuals dropped `>= 3–4` orders of magnitude (`< 1e-4` continuity/momentum, `< 1e-6` energy/radiation).
    2. Global domain **mass and energy flux imbalances** `< 1%` (inlet vs. outlet + source terms).
    3. Key physical **monitor points** (peak temperature, ceiling jet velocity, heat flux, mass flow) have stabilized / plateaued (oscillation amplitude `< 0.5–1%` over trailing iterations).
- **Furnace fire-resistance validation (ASTM E119 / UL 263 / ISO 834):**
  - Standard furnace gas curves:
    - **ISO 834:** `T(t) = T_0 + 345 * log10(8*t + 1)` (`°C`, `t` in minutes).
    - **ASTM E119 checkpoints:** `538°C` (5 min), `704°C` (15 min), `843°C` (30 min), `927°C` (60 min), `1010°C` (120 min), `1093°C` (240 min).
  - Standard failure criteria:
    - *Thermal insulation (unexposed face):* average temperature rise `<= 140°C` (`250°F`) or max single-point rise `<= 180°C` (`325°F`) above ambient.
    - *Structural steel (ASTM E119 loaded/unloaded thresholds):* average cross-section `<= 538°C` (`1000°F`), single thermocouple `<= 649°C` (`1200°F`) for columns (beams: `593°C` avg / `704°C` max).
  - Validate convective + radiative furnace boundary conditions (`h_c ≈ 25 W/(m^2·K)` exposed, `~9` unexposed; emissivity `epsilon ≈ 0.7–0.9`) and moisture evaporation plateau at `100°C` for concrete/gypsum assemblies.
- **Wind-direction azimuth, directional rounding & CFD mesh/V&V discipline:**
  - *Meteorological "wind FROM" azimuth -> Cartesian flow vector*: Compass azimuth `theta_from` (deg clockwise from North `+Y`) points **FROM** the wind source; in East (`+X`) / North (`+Y`) Cartesian coordinates, the fluid motion unit vector is **`flowDir = (-sin(theta_from), -cos(theta_from), 0)`** (`0° N -> (0,-1,0)`, `90° E -> (-1,0,0)`, `180° S -> (0,+1,0)`, `270° W -> (+1,0,0)`). Never apply polar `(cos, sin, 0)` to compass wind-from angles!
  - *Directional conservative rounding & discrete conformance*: Always round **UP** (`ceil`) for required minimums (`endTime`, sampling duration, clearance, count) and **DOWN** (`floor`) for maximum limits (`writeInterval`, `deltaT`, `maxCo`, `s_max`). Treat specified discrete quadrature/ray settings as exact conformance requirements unless stated as a minimum.
  - *Mesh topology & piecewise LES verification*: Report full topology for EVERY compared grid (cell/point counts, bounding box, **cell-zone count & names**, **boundary-patch count & names**, `dx_min`/`dx_max`). Evaluate `D*/dx` piecewise by refinement region, verify spatial co-location of Pope resolved-TKE probes (`k_res/(k_res+k_sgs) >= 80%`) with `D*/dx`, never apply RANS GCI/three-grid tables to LES, and account for site altitude pressure in `D*` (`rho*T = p/R` cancels pure `T` change, while elevation pressure drop increases `D*` by `(p_0/p_inf)^(2/5)`).
  - *ASME V&V 20 causal scope, provenance & schedule disclosures*: Report signed error `E = S - D` and validation uncertainty `u_val`. When both field-mean and local thermal-bridge criteria lag identically, state explicitly that (a) field-mean lag rules out the local bridge as sole error source, (b) corrective scope is strictly limited to shared bulk through-wall transport, (c) matching relative criterion separation cancels common bias leaving absolute accuracy of both paths undetermined, and (d) decompose spread `T_max - T_mean` across BOTH terms (an under-predicted field mean inflates spread!). State explicitly that validation-failure restrictions cover **both already-computed AND planned runs**, that **existing third-party physical test certifications remain unaffected**, and flag every absent site parameter, missing temperature-dependent material table, missing QA run record, or missing run ID (never substitute a CSV filename for a run ID, and never close a checklist item when mandatory run records are absent). Evaluate compute-scaling prerequisites individually per sub-condition and disclose explicitly both **zero contingency/margin/risk multiplier** and **zero overhead percentage** on raw solver wall-clock floors.

---

## 5. Clash-Free 3D MEP Routing & IFC4 Modeling Conventions

- **Vertical elevation stratification (corridors, mechanical rooms & technical halls):**
  - Allocate non-overlapping elevation bands from slab soffit downward to finished ceiling:
    1. Top zone (tightest slope priority): gravity sanitary/storm drainage (`1–2%` slope) & fire-protection mains.
    2. Upper-mid zone: large HVAC supply/return ductwork.
    3. Mid zone: pressurized chilled-water / condenser-water piping (account for **insulated OD** = `OD_pipe + 2*t_insul` + valve/flange envelopes!).
    4. Electrical zone: cable trays and busways — **strictly segregated from wet piping** (never route water/drain pipes directly over switchgear/panelboards per **NEC 110.26(E)** dedicated equipment space, and avoid wet pipe crossings directly over open cable trays without drip shields/clearance).
    5. Ceiling / terminal zone: branch sprinkler drops, diffusers, luminaires.
- **Hard clearance & obstruction rules:**
  - **Electrical working space (NEC 110.26):** clear depth `36–48 in` (`0.9–1.2 m` by voltage/condition), width `>= 30 in` (`760 mm`), height `>= 6.5 ft` (`2.0 m`), plus dedicated vertical zone from floor to `6 ft` above equipment or structural ceiling free of foreign piping/ducts.
  - **Cable tray / busway maintenance clearance:** `>= 12 in` (`300 mm`) clear above open cable trays for cable pulling and heat dissipation; respect manufacturer busway ventilation & plug-in box swing clearances.
  - **Overhead Clear-Height Envelope, Stacked-Run Access & Zero-Gap BVH Clashes:**
    - Verify minimum clear height below the outer envelope of **every suspended/overhead component** (insulated mains, fittings, valves, hangers, trays, busways, drops, taps, terminals — never inspect only main straight runs!).
    - **Stacked-run vertical access headroom (overhead AND under-floor):** Whenever **any two distribution runs** overlap in plan (`XY`), enforce `Z_upper_min - Z_lower_max >= 300 mm` (`12 in`) in addition to top-of-tray headroom against the tightest upper boundary plane (beam soffit, overlying tier, or sprinkler exclusion zone). Verify plenum depth feasibility (`plenum_depth >= h_upper + h_lower + 300 mm + margins`) first; if infeasible, offset services horizontally in non-overlapping `XY` lanes.
    - **Zero-gap coplanar BVH collisions:** Always run **both** penetration (`clash_intersection_many`) AND zero-gap touching (`clash_collision_many(allow_touching=False)`) via `inspect_ifc_3d` across ALL `IfcProduct` shapes—flush `0.0 mm` coplanar contacts (e.g., equipment or slabs touching walls) pass penetration tests yet fail strict BVH clash gates!
  - **Sprinkler head clearance zones (NFPA 13):** deflector distance below ceiling/deck (typically `1–12 in` unobstructed), **`>= 18 in` (`450 mm`) vertical clearance** below deflectors to top of racks/trays/equipment, and **obstruction rule**: continuous ducts/cable trays wider than `4 ft` (`1.2 m`) generally require dedicated sprinkler coverage underneath!
  - **Structural grid & soffit audit:** ALWAYS check worst-case clearance underneath **deep girders, transfer beams, drop panels, and cross-bracing**, never only at mid-bay slab soffit!
- **IFC4 modeling discipline:**
  - Verify `IfcProject` length unit scale (`METRE` vs. `MILLIMETRE` — 1000x trap!).
  - Maintain clean spatial tree (`IfcSite -> IfcBuilding -> IfcBuildingStorey`) and consistent structural-grid `IfcLocalPlacement` offsets.
  - Use proper semantic IFC4 classes (`IfcPipeSegment`, `IfcPipeFitting`, `IfcDuctSegment`, `IfcCableCarrierSegment`, `IfcFireSuppressionTerminal`, `IfcBeam`, `IfcColumn`, `IfcSlab`) with watertight solid geometry (`IfcExtrudedAreaSolid` / `IfcSweptDiskSolid`) so automated 3D AABB and mesh clash checks verify **zero hard intersections** and **zero clearance-zone violations**.

### Quick Reference — HVAC, Fire & 3D MEP Hard-Constraint Thresholds
| Domain / System | Key Metric | Standard / Reference Threshold |
|---|---|---|
| Hydronic Chilled / Condenser Pipe | Velocity / Friction | `<= 4–6 ft/s` branch (`<= 8–10 ft/s` main); `<= 4 ft/100 ft` (`400 Pa/m`) |
| Cooling Tower Heat Rejection | Approach / Blowdown | Approach `5–8°F` above `T_wb`; `B = E / (COC - 1)` |
| Federal / NIST LCCA | Cost Effectiveness | `NS = LCC_base - LCC_alt > 0`, `SIR > 1.0` (consistent real/nominal `d`) |
| Cooling-Water Turnover Flush | Velocity / Cleanliness | Flush `>= 3–6 ft/s` (`1–2 m/s`), bypass chillers/HX, turbidity `< 5–10 NTU` |
| FDS LES Fire Mesh | Resolution Ratio | `4 <= D* / dx <= 16` (`D* / dx ~ 10` typical), aspect ratio `<= 2:1` |
| CFD Solver Convergence | Residuals & Balance | Residuals `< 1e-4` (energy `< 1e-6`), global mass/energy imbalance `< 1%` |
| ASTM E119 / ISO 834 Furnace | Unexposed / Steel Limit | Unexposed avg `+140°C` / max `+180°C`; steel col `538°C` avg / `649°C` max |
| NEC 110.26 Electrical Space | Working & Dedicated | `36–48 in` depth, `30 in` width, `6.5 ft` height; zero wet piping above panels |
| Cable Tray / Busway Access | Top Pull / Vent Clear | `>= 12 in` (`300 mm`) clear above open trays; respect busway plug-in zones |
| NFPA 13 Sprinkler Clearance | Deflector & Obstruction | `>= 18 in` (`450 mm`) below deflectors; ducts/trays `> 4 ft` wide need under-heads |

### Common Mechanical, Fire & 3D MEP Audit Traps
- **Bare-pipe clash checking:** Checking bare pipe OD without adding `2 * t_insul` (often `1–2 in` per side on chilled-water mains) plus flanges/hangers guarantees field clashes.
- **Mid-bay clearance illusion:** Measuring ceiling headroom at slab midspan while ignoring deep structural girders, transfer beams, or diagonal bracing causes instant collision along corridors.
- **Wet-over-dry routing:** Placing chilled-water or condensate lines directly over electrical switchgear, busways, or unshielded cable trays violates NEC 110.26(E) and invites catastrophic water damage.
- **LCCA rate mismatch:** Combining DOE real discount rates (~`3%`) with nominal inflated energy prices, or omitting replacement cycles and residual value at study-period end, distorts alternative rankings.
- **Residual-only CFD sign-off:** Declaring convergence from flat residuals while global heat balance drifts `> 5%` or ceiling-jet temperature is still climbing produces invalid fire/smoke predictions.
- **Unisolated flush damage:** Running chemical cleaner or flush velocity through chiller evaporator tubes or brazed plate heat exchangers without temporary bypass jumpers clogs narrow channels permanently.
