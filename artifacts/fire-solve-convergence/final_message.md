The signed engineering disposition technical note for Ocotillo WUI Wildfire Phase 1 (`CFDME-2025-041`), dated **10/10/2025**, has been generated, verified against all hard-constraint and formatting gates, and saved to disk.

### Deliverable
- **Path**: `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx` (`7 pages`, Microsoft Word `.docx` on **The CFD ME** letterhead with Gordon Selby, PE #48213 stamp block, Marguerite Falk, PE #42798 reviewer concurrence block, and verbatim stamp boundary language: *"CFD thermal analysis only. Fire-resistance rating certified separately by others."*)

### Summary of Key Engineering Findings & Authorized Disposition
1. **Disposition & Residual Plateau Diagnosis**:
   - **Disposition**: **Reject Attempt 3** (SLURM Job `41304`) and **deny any fourth steady-solve attempt** (rejecting all three of S. Bhatia's proposed remedies). **Authorize** a clean transient LES production run from `t = 0.00 s`.
   - **Physical Mechanism**: The periodic residual plateau (`Ux` initial residual `3.0×10⁻⁴` to `8.0×10⁻⁴`; `p` initial residual `2.0×10⁻⁵` to `3.0×10⁻⁵`) is the physical buoyancy-driven plume puffing/necking instability, not numerical stalling or pressure-solver noise.
   - **Theory vs. Attempt 3**: For `D = 3.0 m`, Cetegen–Ahmed theory (`CFDME_Modeling_Standards_Fire_rev4.pdf` §4) predicts **`f = 0.87 Hz`** (`0.8660 Hz` unrounded) and **`T = 1.15 s`** (`1.1547 s` unrounded). Attempt 3 recovered **`T = 1.15 s`** and **`f = 0.87 Hz`** (`0.8696 Hz` unrounded) via residual autocorrelation and Probe 0 (`x = 1.5 m, y = 0.0 m, z = 8.0 m AGL`, `~40 K` peak-to-peak `T`, `~2.4 m/s` peak-to-peak `Uz`) — a **`0.41%` relative difference** (`99.59%` agreement) against unrounded theory, and **`0.00%` difference** at two-decimal reporting precision.
   - **Existence of a Steady Solution**: **None exists** (`Modeling Standard rev 4` §4, *"No time-invariant resolution"*).

2. **Delivered Setup Conformance & Authorized Transient LES Run**:
   - **Non-Conforming Items Corrected**: Steady SIMPLE override (`pimple.nOuterCorrectors = 1`, `adjustTimeStep no`, `writeControl timeStep`) → adaptive Courant-limited PIMPLE/LES; prohibited RAS `kEpsilon` bring-up → **LES** with **WALE** (preferred per §5) or Dynamic Smagorinsky + matching `atmBoundaryLayer*` inlet turbulence fields; single-region fluid-only solve → **5-region CHT** (`atmosphere`, `outerLeaf`, `cavity`, `innerLeaf`, `ties`) with `chtMultiRegion*` coupling, cavity `fvDOM` radiation (`0.90` concrete / `0.25` galvanized steel tie emissivity), and temperature-dependent/Appendix A solid properties; 5-iteration chemistry sub-stepping → coupled every physical time step; verify Appendix A 2-wavelength-band `fvDOM` split at `2.5 µm`. Archived Dry Wash Aerospace file (`OAS_case_setup_from_DWA.txt`) remains quarantined per §7.
   - **Authorized `system/controlDict`** (governed by `Modeling Standard rev 4` §4 and firm reference dictionary `fireFoam_transient_controlDict.txt` for case-specific ceilings `maxDeltaT = 0.01 s`, `deltaT = 0.001 s`, `startFrom = latestTime`, `writePrecision = 8`):
     - Largest permitted **`writeInterval = 0.0461 s`** (`25.05 >= 25` samples/puffing period; `0.0462 s` yields `24.99 < 25`).
     - Shortest permitted **`endTime = 31.09 s`** (`8.00 s` initial transient clearing on record + `23.09 s` for `20` puffing cycles).
     - All **9 differing entries** vs. Mulshi's delivered `controlDict` are documented side-by-side in Table 3.

3. **Mesh Identity, Verification Coverage & Carry-Forward Settings**:
   - **Mesh**: Production fine mesh (`log.snappyHexMesh_20251009.txt`, Job `borrego/41287`, `OAS-WUI-01_revC.FCStd`, `11,214,862` cells across 5 cellZones, `checkMesh` PASS).
   - **Coverage**: Covered — `checkMesh` quality and the separate fluid-only 3-grid `dx = 0.5 m` LES resolution basis (`D*/dx = 7.52` in `[5, 10]`, Pope TKE `= 84% >= 80%`). Not covered — conjugate solid/cavity regions, domain top height difference (`z = 40.0 m` vs. `z = 60.0 m`), post-solve Pope TKE and wall `y+` on the production mesh, and uncontracted `OAS-WUI-01_revD` parapet geometry (requires SOW §8 Change Order). GCI is explicitly excluded as invalid for LES (`QA Verification Standard rev 3` §4).
   - **Carry-Forward Inlet Defining Settings** (`atmBoundaryLayerInletVelocity`): `Uref = 8.0 m/s` (Case 3.1-B; `5.0 m/s`, `8.0 m/s`, `12.0 m/s` across SOW §3.1), `Zref = 6.1 m` (`20 ft`), `z0 = 0.03 m`, `d = 0.0 m`, `flowDir = (cos(240°), sin(240°), 0) = (−0.500, −0.866, 0.000)` (and `270° = (−1.000, 0.000, 0.000)`).

4. **Solver Wall-Clock Cost, Basis Audit & Attempt 3 Accounting**:
   - **Firm Basis Projection** (`5 h 45 min` for `40.00 s` → `8.625 min/s`, solver wall clock only): **`4 h 28 min`** for one authorized `31.09 s` case and **`26 h 49 min`** for the 6-case SOW §3.1 matrix (`3 h 19 min` / `19 h 55 min` for the `23.09 s` sampling window alone).
   - **Basis Audit**: **Cannot be met** — Condition 1 (fixed mesh, fixed solver stack, fixed core count) and Condition 2 (rate from production grid) **fail**.
   - **Time Step & Courant Margin**: Study FINE run operated at `maxCo = 0.90` against limit `0.9` (**zero Courant margin**) with average `deltaT = 0.0022 s` (`<< maxDeltaT = 0.01 s`), confirming a strictly Courant-limited solve. Production mesh (`minVolume = 3.02×10⁻⁶ m³`, `641×` smaller), `12.0 m/s` wind cases, and 5-region CHT will strictly increase runtime. The **`4 h 28 min` / `26 h 49 min`** figures are worth **only a strict lower-bound planning floor**; a `5.00 s` to `10.00 s` production-mesh CHT benchmark on fixed cores is required to establish a valid rate of record.
   - **Attempt 3 Consumption & Usability**: Attempt 3 consumed **`6 h 41 min`** (`424.3 user CPU-hours`, 64 cores) — **`2 h 13 min` more (`1.50×` / `149.5%`)** than one projected authorized case, with **zero usability of the Attempt 3 solution fields** (must start clean at `t = 0.00 s`).

### Verification Confirmation
- Programmatic hard-gate audit (`/tmp/work/verify_gates.py`): **ALL 25 HARD GATES PASSED** (exact path, date `10/10/2025`, letterhead, PE stamp & reviewer blocks, verbatim stamp boundary language, all SI units and required decimal precisions, and zero error tokens).
- LibreOffice PDF rendering check: **7 cleanly formatted pages** with intact `controlDict` listing, fixed-width tables, and repeating table headers.