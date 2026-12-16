The resolution-basis technical note has been prepared from the existing file-server artifacts (no new CFD runs executed) and saved to:

- **Deliverable:** `/filesystem/CFDME-2025-041_resolution_note_revA.docx` (4-page formatted Word technical note with summary callouts, three engineering verification tables, SI units throughout per `CFDME_Units_SOP_rev2.pdf` §§1–2, and a Reviewing Engineer disposition block for Marguerite Falk, PE, AZ PE #42798).

### Summary of Key Engineering Findings

1. **Plume Resolution Index (`D*/dx`), Underlying `dx` and `D*`, and `[5, 10]` Band Verdict**
   - **Result Phase 1 rev B rests on:** The **fine grid** of the fluid-only three-grid study (`Case/verification/three_grid_study_outputs.txt`, 11,196,000 cells, domain `120 m × 120 m × 60 m`, `fireFoam` with EDC combustion and fvDOM radiation, sampled at `t = 40.00 s`). None of the six SOW §3.1 transient production runs on the conjugate mesh exist yet (deferred to Sprint 2, 10/20/2025), and `Case/logs/log.solve_20251009_attempt3.txt` is a stalled, non-compliant steady-SIMPLE run unused in rev B.
   - **Cell size (`dx`) & plume length scale (`D*`):** Report Appendix C computed `D*/dx = 7.5` (dimensionless) using `D* = 3.76 m` and the **outer background cell size `dx_bg = 0.5 m`**. However, `fireRefinementZone` (`1,256,640` cells, `~2,454 m³` cylinder over the `3.0 m` fire source at `Q_dot = 30.1 MW`) carries two additional `snappyHexMesh` octree levels above background, giving an actual fire-region cell size of **`dx_fire = 0.125 m`** (independently confirmed by `checkMesh`: `Min volume = 0.001936 m³ → 0.1246 m`; `Minimum face area = 0.01547 m² → 0.1244 m`). On the `11,214,862`-cell conjugate production mesh (`log.snappyHexMesh_20251009.txt`, `z_top = 40 m`), `refinementBox_plume` is L4 (`dx = 0.25 m`) and cells within `3.00 m` of `plumeSource.eMesh` are L5 (`dx = 0.125 m`).
   - **Where `D*/dx` actually lands:**
     - Using quoted `D* = 3.76 m`: **`D*/dx = 30.08` (`~30.1`)**
     - Using exact sea-level arithmetic (`D* = 3.742 m`, correcting the `+0.47%` slip in Scoping Memo §5.1 where `27.09^(2/5) = 3.742 m`, not `3.76 m`): **`D*/dx = 29.94` (`~29.9`)**
     - Using Avra Valley site air (`D* = 3.877 m ≈ 3.88 m`): **`D*/dx = 31.02` (`~31.0`)**
   - **Band verdict:** **NOT met.** The `[5, 10]` band of `CFDME_QA_Verification_Standard_rev3.pdf` §5.1 is exceeded by ~3× on the fine grid (and exceeded on coarse `15.0–15.5`, medium `21.4–22.2`, and conjugate production L4/L5 `15.0–31.0` as well). This is **over-resolution** (compute inefficiency), not under-resolution (`< 5`).

2. **What Resolution Acceptance Rests On & Decisions Needed from Marguerite**
   - With §5.1 unmet, acceptance rests **solely on §5.2 (Pope resolved-TKE criterion)**: `k_res / (k_res + k_sgs) = 0.84` (**`84% ≥ 80%`**, `+4` percentage-point margin, averaged from `t ≈ 8.0 s` to `40.00 s` = `32.0 s` / `~27.7` puffing cycles at the `1.15 s` period [`f = 0.87 Hz`]).
   - **Three written decisions required from Marguerite Falk, PE:**
     1. Whether to accept §5.2 alone (waiving the §5.2 "both preferred" default expectation for life-safety / residential WUI work) and formally disposition `D*/dx ≈ 30–31 > 10` as benign over-resolution.
     2. Whether a single vertical-axis probe on the fluid-only mesh (`z_top = 60 m`) is acceptable as an interim proxy for the unrun `11,214,862`-cell conjugate production mesh (`z_top = 40 m`, whose own `snappyHexMesh` log line 1106 defers Pope verification to post-solve) under `5–12 m/s` crosswind (`Fr = 0.92–2.21`).
     3. Whether written confirmation of the omitted SGS closure (Dynamic Smagorinsky vs. WALE per QA Standard §3(a) & Fire Standard §5) from the archived `case_fine` dictionary is required before accepting `84%`.

3. **Whether the Resolved-Energy Probe Was Taken Inside the Index Region**
   - Probe location: `(x, y) = plume axis, z = 0.75·D* = 2.82 m` above the source top surface (`2.91 m` site-adjusted), well below the `5.4 m` wind-tilted Byram flame length.
   - **Inside the buoyancy-dominated fire core (`fireRefinementZone`, `dx = 0.125 m`) that `D*/dx` is meant to describe:** **YES** (and inside the `3.00 m` L5 `0.125 m` envelope on the conjugate production mesh — satisfies §5.2's no-periphery-probe rule).
   - **Inside the `dx = 0.5 m` background region rev B Appendix C plugged into `D*/dx = 7.5`:** **NO** — direct `4×` cell-edge (`64×` cell-volume) spatial mismatch. Caveats: cylinder radius/height are not explicitly printed in `three_grid_study_outputs.txt`, and a single vertical-axis probe does not sample the downwind-tilted plume trajectory or exposed-wall thermal boundary layer.

4. **Ambient Basis Behind `D*` vs. Avra Valley Site Conditions**
   - **Represent the site? NO.** Appendix C uses sea-level `20.0 °C` air (`ρ_∞ = 1.204 kg/m³`, `c_p = 1005 J/(kg·K)`, `T_∞ = 293.15 K`, implied `P_∞ = 101.32 kPa`). Avra Valley design conditions (`site_met_avra_valley_2015-2024.csv`, SOW §3.1, `CFDME-2025-041_windload_basis_memo.pdf` §2.1a) are **`35–42 °C` (`308.15–315.15 K`)** (75 hot hours: mean `39.0 °C`, max `41.8 °C`, RH `10–24%`) at **`~750 m` ground elevation** (ISA `P_site = 92.63 kPa`, `-8.58%`), giving actual dry-air density **`1.024–1.047 kg/m³`** (`13.0–15.0%` lower).
   - **Site impact on `D*`:** Via ideal-gas cancellation (`ρ_∞ · T_∞ = P_∞ / R_air`), raising temperature alone (`20.0 °C → 42.0 °C` at sea level) shifts `D*` by only **`-0.06%`** (`3.742 m → 3.740 m`, from dry-air `c_p` rising to `1006.5 J/(kg·K)`). **Elevation (`750 m`, lower `P_∞`) drives `D*` upward by `+3.6%`**, from exact sea-level `3.742 m` to **`3.877 m` (`~3.88 m`)** across `35–42 °C` (`3.874 m` with `15% RH` moisture; `+3.1%` above quoted `3.76 m`), pushing fire-region `D*/dx` up to **`31.02` (`~31.0`)**.

5. **Item 4 Closure Verdict & Settlement Paths**
   - **Verdict:** **CANNOT CLOSE on Phase 1 Report rev B as written** due to five `CFDME_QA_Verification_Standard_rev3.pdf` (§§3, 5, 6) blockers: (1) LES metrics buried in Appendix C instead of §6 body, (2) prohibited three-grid table in §6.1 body, (3) missing SGS closure, averaging window, and §3(d) single-sentence acceptance statement, (4) wrong `dx = 0.5 m` / `D*/dx = 7.5` / sea-level air, and (5) unverified conjugate production mesh.
   - **Path A (Scoped Paper Closure on Existing Files):** Rewrite rev B §6 to clear Blockers 1–4 + confirm SGS closure from `case_fine` + record Marguerite's written waiver accepting §5.2 alone, dispositioning `D*/dx ≈ 31.0 > 10` as benign over-resolution, and tracking post-solve conjugate Pope confirmation in Sprint 2.
   - **Path B (Full Unconditional Closure):** Execute the six Sprint 2 transient `fireFoam` conjugate runs, verify multi-probe Pope resolved-TKE `≥ 80%` across the wind-tilted plume and near-wall boundary layer over `≥ 20` puffing cycles (`≥ 23.1 s`), and either carry the over-resolution waiver or coarsen the free-plume refinement box to `dx = 0.40–0.50 m` (`D*/dx = 7.8–9.7`).
   - *Reminder:* Checklist Items 2, 3, 5, 6, 7, 9, and 10 also remain open prior to Phase 1 rev B PE sign-off.

### Hard-Gate Verification
- Ran `/tmp/work/assert_resolution_note.py` after LibreOffice PDF export: **40 / 40 checks PASS** (file integrity, exact numerical match to `/tmp/work/resolution_calc.json`, Units SOP rev 2 SI-unit enforcement in all dimensional table cells, crisp 4-page layout with zero margin overflows and zero split tables, and clean `/filesystem` root).