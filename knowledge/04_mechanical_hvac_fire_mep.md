# Mechanical HVAC, Fire Modeling & 3D MEP Coordination Reference Handbook

## 1. ASHRAE Cooling Load & Condenser-Water Heat Rejection

### Fundamental Psychrometric & Hydronic Equations
- **Airside sensible & total heat transfer:**
  - US Customary (std air `0.075 lb_da/ft^3`): `Q_s = 1.08 * CFM * Delta_T` (`BTU/h`, `°F`); `Q_lat = 4840 * CFM * Delta_W` (`BTU/h`, `Delta_W` in `lb_w/lb_da`); `Q_tot = 4.5 * CFM * Delta_h` (`BTU/h`, `Delta_h` in `BTU/lb_da`). Adjust constants for local air density at elevation and check psychrometric condensation / dew-point margin!
  - SI: `Q_s = rho * c_p * V_dot * Delta_T` (`≈ 1.21 * V_dot [L/s] * Delta_T [K]` in Watts); `Q_tot = rho * V_dot * Delta_h`.
  - Refrigeration ton: `1 RT = 12,000 BTU/h = 3.51685 kW`.
- **Waterside heat transfer:**
  - Pure water (US): `Q = 500 * GPM * Delta_T` (`BTU/h`, `°F`). For propylene/ethylene glycol, compute `8.337 * 60 * SG * c_p` at the actual glycol type, concentration, and operating temperature (never use `500` blindly on glycol loops!).
  - Pure water (SI): `Q [kW] = m_dot [kg/s] * 4.186 * Delta_T [K]`.
- **Condenser heat rejection:**
  - `Q_cond = Q_evap + W_comp = Q_evap * (1 + 1 / COP) = Q_evap * (1 + (kW/ton) / 3.517)`.
  - Rule-of-thumb water-cooled chiller heat rejection: `~15,000 BTU/h` per ton (`1.25 * Q_evap`), requiring `~3.0 GPM/ton` at `10°F` condenser range (vs. `2.4 GPM/ton` at `10°F` evaporator `Delta_T`).

### Cooling Towers, Dry Coolers & Hybrid/Adiabatic Heat Rejection
- **Key thermal definitions:**
  - **Range:** `R = T_CWR - T_CWS` (hot entering water minus cold leaving water).
  - **Approach:** `A = T_CWS - T_wb` (evaporative cooling tower vs. ambient wet-bulb; typical design `5–8°F` / `2.8–4.5°C`) or `T_fluid_out - T_db` (dry cooler vs. dry-bulb; typically `10–15°F` / `5.5–8.5°C`).
  - **Cooling tower water balance (accounting for drift at recirculating concentration):**
    - Evaporation: `E ≈ 0.00085 * GPM * Range [°F]` (verify latent heat `h_fg` and sensible fraction).
    - Drift loss: `D ≈ 0.000005` to `0.00005 * GPM` (per eliminator spec).
    - Blowdown / bleed (with no other water losses): **`B = E / (COC - 1) - D`** (verify `B >= 0`; if `D >= E/(COC-1)`, drift alone limits achievable `COC`!).
    - Total makeup water: `M = E + B + D = E * COC / (COC - 1)`.
  - **Selection & energy pitfall:** Compare evaporative, dry, and adiabatic/hybrid options across **annual hourly weather bins** (accounting for water/sewer cost, fan power, pumping head, freeze protection, and chiller lift penalty at elevated condensing temperatures), NOT solely at peak full-load design day! Use AHRI 550/590 **IPLV / NPLV** for part-load chiller comparison.

### Pump & Fan Affinity Laws & Hydronic Limits
- **Affinity laws (constant system curve without static head):**
  - Flow: `Q_2 / Q_1 = N_2 / N_1`
  - Head / pressure: `H_2 / H_1 = (N_2 / N_1)^2`
  - Shaft power: `P_2 / P_1 = (N_2 / N_1)^3`
  - **Static-head, NPSH & minimum-speed trap:** Open cooling-tower circuits have fixed static lift `H_static`! Find operating points and minimum VFD speed from the intersection of the actual pump/fan curve with `H_sys(Q) = H_static + k * Q^2` (subject to `Q >= Q_min` and motor/VFD protection), and ALWAYS verify **`NPSHA > NPSHR` + safety margin** against cavitation (especially at high water temperature or suction lift!).
- **Pump power:** US `BHP = (GPM * H_ft * SG) / (3960 * eta_pump)`; electric `kW = BHP * 0.7457 / (eta_motor * eta_vfd)`. SI `P_elec [kW] = (rho * g * Q [m3/s] * H [m]) / (1000 * eta_pump * eta_motor * eta_vfd)`.
- **Piping velocity & friction targets:** Main chilled/condenser water velocity `<= 6–10 ft/s` (`1.8–3.0 m/s`; branches `<= 4–6 ft/s`), friction `<= 4 ft H2O / 100 ft` (`~392 Pa/m` for standard water). Protect minimum chiller evaporator flow in variable-primary-flow (VPF) loops and verify controls fail-safe / loss-of-power / loss-of-sensor sequences of operations (SOO).

---

## 2. Federal / NIST Life-Cycle Cost Analysis (LCCA — NIST HB 135 / 10 CFR 436)

- **Core Present-Value Equation:**
  `LCC = I + Repl - Res + E + W + OM&R`
  - `I` = Initial capital investment (base date PV); `Repl` = PV of capital replacements; `Res` = PV of residual/salvage value at end of study period `N`; `E` = PV of energy costs; `W` = PV of water/sewer costs; `OM&R` = PV of recurring/non-recurring operations, maintenance & repair.
- **Discounting formulas (NEVER mix real discount rate with nominal/inflated cash flows!):**
  - Single Present Value (year `t` cost): `SPV(d, t) = 1 / (1 + d)^t`.
  - Uniform Present Value (constant real annual cost over `N` years):
    `UPV(d, N) = ((1 + d)^N - 1) / (d * (1 + d)^N)` for `d != 0`, and **`UPV(0, N) = N`** for `d == 0`.
  - Modified Uniform Present Value (`UPV*` for annually recurring cost escalating at constant real rate `e`):
    - If `e != d`: `UPV*(d, e, N) = ((1 + e) / (d - e)) * [ 1 - ((1 + e) / (1 + d))^N ]`
    - If `e == d`: `UPV*(d, e, N) = N` (end-of-year escalated from base) — verify NIST Handbook 135 Table `UPV*` factors when project supplies DOE/NIST energy price indices!
  - Real vs. nominal discount rate (Fisher relation): `(1 + d_nom) = (1 + d_real) * (1 + i_inf)`.
- **Decision metrics:**
  - Net Savings: `NS = LCC_base - LCC_alt` (cost-effective if `NS > 0`).
  - Savings-to-Investment Ratio: `SIR = (Delta_E + Delta_W + Delta_OMR) / (Delta_I + Delta_Repl - Delta_Res)` (cost-effective if `SIR > 1.0` when denominator `> 0`; if net capital delta `<= 0` and operational savings `>= 0`, report strictly dominant / `SIR` not applicable!).
  - Simple Payback `SPB = Delta_I / Annual_Year1_Savings` (screening only; never overrides LCC/NS).
  - Residual value: linear prorated remaining useful life `(RUL / Life) * Initial_or_Repl_Cost`, discounted by `SPV(d, N)`.

---

## 3. Cooling-Water Cleaning, Flushing & Passivation Turnover Plans

Follow the governing specification, code, and OEM equipment limits before placing hydronic loops into service:
1. **Mechanical completion & pressure test:** Verify test pressure, medium, temperature, hold duration, and acceptance criteria from governing code/spec AND confirm no component in each isolated test segment exceeds its OEM maximum working/test pressure.
2. **Sensitive equipment isolation:** Install temporary **bypass jumpers** around chillers, plate-and-frame heat exchangers, automatic control valves, and terminal coils; define isolated test/flush segments so debris cannot foul heat-transfer passages and dead legs are explicitly flushed.
3. **Dynamic flush:** Calculate branch-by-branch flushing flow rates required to meet spec scouring velocity, flush until effluent passes strainer/turbidity criteria at representative sampling points.
4. **Chemical degreasing & alkaline cleaning:** Circulate compatible cleaner per spec/water-treatment program, monitoring iron/oil/turbidity to project acceptance criteria; rinse thoroughly.
5. **Passivation & metallurgy protection:** Match passivation pH/chemistry strictly to loop metallurgy and OEM instructions (especially galvanized cooling towers to form zinc carbonate film without stripping zinc).
6. **Final charge, biological control & turnover dossier:** Restore normal valve/bypass alignment, verify permanent strainers, glycol/inhibitor residuals, Legionella management per **ASHRAE Standard 188**, acceptance testing per SOO, and signed turnover logs/certificates.

---

## 4. CFD / FDS Fire Modeling & Furnace Fire-Resistance Validation

- **FDS Large-Eddy Simulation (LES) mesh resolution (NUREG-1824 / FDS Validation Guide):**
  - Characteristic fire diameter (ideal-gas constant-`c_p` form): `D* = [ Q_dot / (rho_inf * c_p * T_inf * sqrt(g)) ]^(2/5)` (`Q_dot` in kW; at standard sea-level `rho_inf = 1.204 kg/m^3`, `c_p = 1.005 kJ/(kg·K)`, `T_inf = 293 K`, `g = 9.81 m/s^2`; note ambient altitude pressure scales `D*` by `(p_0/p_inf)^(2/5)` under ideal-gas `rho*T = p/R`).
  - Use `4 <= D* / dx <= 16` as a **zonal indicator** (not a sole pass criterion — fine jets, gaps, and near-wall plumes often need finer grids!). State target QoIs explicitly and check mesh/timestep sensitivity and cell aspect ratio. Verify CFL and mesh-interface alignment rules against the specific solver version.
- **Steady-state & transient CFD solver convergence diagnostics:**
  - Scaled residuals alone are NOT sufficient! Verify: (1) normalized residuals converged per solver criteria, (2) global **mass and energy balance** including transient storage accumulation `dE/dt` (never require a false steady plateau on physically transient fires!), and (3) QoI time-series / monitor convergence.
- **Furnace fire-resistance validation (ASTM E119 / UL 263 / ISO 834):**
  - Standard furnace gas curves:
    - **ISO 834:** `T(t) = T_0 + 345 * log10(8*t + 1)` (`°C`, `t` in minutes).
    - **ASTM E119 checkpoints:** `538°C` (`5 min`), **`704°C` (`10 min`)**, `843°C` (`30 min`), `927°C` (`60 min`), `1010°C` (`120 min`), `1093°C` (`240 min`), `1260°C` (`480 min / 8 hr`).
  - **Separate acceptance criteria by exact assembly, loading, restraint & beam/deck configuration (ASTM E119 / UL 263 / AISC 360-22 Commentary Table C-A-4.4):**
    - *Unexposed-face thermal insulation:* avg rise `<= 139°C` (`250°F`), single-point rise `<= 181°C` (`325°F`), plus integrity / hose-stream / load-bearing stability as applicable to the assembly.
    - *Steel temperature limits:* check the governing **Table C-A-4.4** row for the exact assembly type, loading state (loaded vs. unloaded), restraint condition (restrained vs. unrestrained), and deck/beam geometry — steel temperature limits (e.g., columns `538°C` avg / `649°C` max; beams `593°C` avg / `704°C` max) apply both to unloaded alternate tests AND to certain **loaded restrained** floor/roof assemblies alongside load-bearing performance!
- **Wind-direction azimuth, directional rounding & CFD/ASME V&V 20 discipline:**
  - *Meteorological "wind FROM" azimuth -> ENU Cartesian flow vector*: Confirm wind direction is "FROM", check true-North vs. model grid-North rotation, then convert `theta_from` (rad) via **`(-sin(theta_from), -cos(theta_from), 0)`** (`0° N -> (0,-1,0)`, `90° E -> (-1,0,0)`, `180° S -> (0,+1,0)`, `270° W -> (+1,0,0)`).
  - *Directional conservative rounding & discrete conformance*: Use exact `Decimal` with `ROUND_CEILING` for required minimums (`endTime`, clearances, counts) and `ROUND_FLOOR` for maximum limits (`deltaT`, `maxCo`, `s_max`), re-checking every inequality after serialization (check solver `writeControl` before treating `writeInterval` as time vs. step count!).
  - *Mesh topology & LES V&V*: Report full topology for EVERY compared grid (cells, points, bounding box, `cellZones`, `boundaryPatches`, `dx_min`/`dx_max`, mesh quality). Evaluate `D*/dx` and resolved-TKE probes (`k_res/(k_res+k_sgs)`) by zone; do not apply RANS GCI tables directly to LES without accounting for grid-dependent SGS modeling.
  - *ASME V&V 20 validation & governance*: Report signed comparison error `E = S - D` and validation uncertainty `u_val` (combining numerical `u_num`, input `u_input`, and experimental `u_D`, noting correlations) by variable and probe against project acceptance criteria. Test causal hypotheses quantitatively before bounding remediation scope, and inventory affected runs, certifications, missing QA/run records, and schedule/cost bases strictly from project records.

---

## 5. Clash-Free 3D MEP Routing & IFC4 Modeling Conventions

- **Vertical elevation stratification (corridors, mechanical rooms & technical halls):**
  - Allocate non-overlapping elevation bands from slab soffit downward to finished ceiling: (1) gravity sanitary/storm drainage (`1–2%` slope) & fire mains, (2) large HVAC ductwork, (3) pressurized chilled/condenser piping (using **insulated OD** = `OD + 2*t_insul` + valve/flange envelopes!), (4) electrical equipment/switchboards/panelboards/MCCs with dedicated equipment space per **NEC 110.26(E)** (protecting against leaks/condensation where foreign systems are permitted above the dedicated volume), (5) branch sprinkler drops, diffusers, luminaires.
- **Code-grounded clearance matrix (verify governing code edition & project spec):**
  - **Electrical working space vs. dedicated space (NEC 110.26 / 110.34):**
    - *Working space (`110.26(A)`):* look up exact clear depth in **NEC Table 110.26(A)(1)** by nominal voltage to ground and Condition 1/2/3 (e.g., `36–48 in` up to `600 V`, up to **`60 in`** for `601–1000 V` Condition 3 in NEC 2023; use **Table 110.34(A)** for `> 1000 V` MV!), with **`width >= max(30 in, width_equipment)`**, **`height >= max(6.5 ft, height_equipment)`**, and 90° door-opening clearance.
    - *Dedicated equipment space (`110.26(E)`):* separate volume applying specifically to **service equipment, switchboards, switchgear, panelboards, and motor control centers (MCCs)** — indoor footprint extending from floor to **`6 ft` above the equipment or to the structural ceiling, whichever is lower** (no foreign piping/ducts inside this volume; foreign systems routed ABOVE it require leak/condensation protection per `110.26(E)(1)(b)`).
  - **Overhead Clear-Height, Stacked-Run Clearance & Dual-BVH Clash Audit:**
    - Verify minimum clear height above local **FFL** below the outer envelope of ALL suspended components (mains, fittings, valves, hangers, trays, busways, drops, taps, terminals — including under deep girders and transfer beams!).
    - **Stacked-run clearance:** Check project-required vertical access clearance between XY-overlapping runs (e.g., open cable trays / maintenance access zones) against local floor/soffit/plenum bounds; if plenum depth is infeasible, offset horizontally in non-overlapping `XY` lanes.
    - **Dual BVH mesh clash check:** Run `inspect_ifc_3d(ifc_path=...)` checking BOTH penetration (`clash_intersection_many`) AND touching contacts (`clash_collision_many(allow_touching=True)`), verifying `geometry_status == "complete"` and separating intentional IFC port/opening connections from unintended structural/equipment clashes!
  - **Sprinkler obstruction rules (NFPA 13):** Verify sprinkler type, deflector distance below deck, minimum clearance below deflectors (typically `18 in` / `450 mm` for standard spray storage/obstructions per NFPA 13 applicability), and wide-obstruction (`> 4 ft` / `1.2 m`) under-head rules against BOTH overhead MEP and structural beams/soffits.
- **IFC4 modeling discipline:** Verify `IfcProject` length unit declaration (`METRE` vs `MILLIMETRE`), clean spatial hierarchy (`IfcSite -> IfcBuilding -> IfcBuildingStorey`), valid 2D profiles, and watertight solids.

### Quick Reference — HVAC, Fire & 3D MEP Hard-Constraint Thresholds
| Domain / System | Key Metric | Standard / Reference Check |
|---|---|---|
| Hydronic Piping / Pumps | Velocity / NPSH | `<= 4–6 ft/s` branch (`<= 8–10 ft/s` main); `<= 4 ft/100 ft` (`~392 Pa/m`); `NPSHA > NPSHR` |
| Cooling Tower Water | Approach / Blowdown | Approach `5–8°F` above `T_wb`; `B = E / (COC - 1) - D` (`B >= 0`) |
| Federal / NIST LCCA | Cost Effectiveness | `NS > 0`, `SIR > 1.0` (consistent real/nominal `d`; `UPV(0,N) = N`) |
| Hydronic Turnover | Test / Flush / Passivate | Per spec + OEM pressure/chemistry limits; isolate chillers/HX & dead legs |
| FDS LES Fire Mesh | Resolution & Balance | Zonal `D*/dx` + grid sensitivity; transient energy balance incl. `dE/dt` |
| ASTM E119 / ISO 834 | Gas Curve & Criteria | `704°C` at `10 min` (`1260°C` at `8 hr`); match AISC Table C-A-4.4 (loaded/restrained & unloaded) |
| NEC 110.26 / 110.34 | Working & Dedicated | Table `110.26(A)(1)` (up to `60 in` `<=1000 V`, `110.34` MV), `w>=max(30 in,equip)`, separate `110.26(E)` |
| NFPA 13 Sprinkler | Deflector & Obstruction | Per sprinkler type/obstruction geometry (MEP + structural beams/soffits) |

### Common Mechanical, Fire & 3D MEP Audit Traps
- **Bare-pipe clash checking:** Checking bare pipe OD without adding `2 * t_insul` plus flanges/hangers guarantees field clashes.
- **Mid-bay clearance illusion:** Measuring ceiling headroom at slab midspan while ignoring deep structural girders, transfer beams, or diagonal bracing causes collision along corridors.
- **Wet-over-dry routing:** Routing foreign chilled-water or condensate lines inside a switchboard/panelboard/MCC dedicated equipment space—or above it without leak/condensation protection—violates NEC 110.26(E).
- **LCCA rate / edge-case mismatch:** Mixing real vs. nominal discount rates, dividing by zero at `d = 0`, or misreporting `SIR` when net capital delta `<= 0`.
- **Residual-only CFD sign-off or wrong E119 checkpoints:** Declaring convergence from flat residuals without mass/energy balance, or shifting ASTM E119 `704°C` from `10 min`.
- **Unisolated flush or OEM over-pressurization:** Flushing debris through chiller/HX passages or hydro-testing components above OEM pressure ratings.
