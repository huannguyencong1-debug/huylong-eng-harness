All four audit findings (one `[CRITICAL-SAFETY]` and three `[CONSISTENCY]` items) have been corrected, the entire campus foundation programme has been re-optimized and re-verified, and `/filesystem/dc_structural__foundation_strategy__blind/output/submission.zip` (`45,012` bytes, exact 6 root files) has been regenerated on disk.

---

### Summary of Corrections Made

1. **`[CRITICAL-SAFETY]` Verbatim `UFC 3-220-20` Equation (5-14) Implemented & Re-Optimized**:
   - Corrected the net allowable bearing pressure equation in `/tmp/work/engine.py`, `design_basis.md` §2.1, `foundation_feasibility_matrix.md`, and `constraint_register.xlsx` (`REQ-010`) to verbatim **`UFC 3-220-20` Section 5-2.4 Eq. (5-14)**:
     $$q_{\text{all,net}} = \frac{q_{\text{ult}}}{F_{BC}} - \sigma'_{zD}$$
   - Re-ran the exact 6-stage pad DP and 64-subset campus combinatorial optimizer (`/tmp/work/solve_locked.py`) across all 6 pads (`CR-P1`–`CR-P6`). All 36 foundations strictly satisfy `q_net_ksf <= q_allow_net_ksf <= 1.00×` of verbatim `UFC 3-220-20` Table 5-8 Brinch Hansen Eq. (5-14), while remaining well above the `0.50×` sanity floor (`>= 0.79×` of Vesic `(q_ult - sigma'_zD)/FS`).
2. **`[CONSISTENCY]` Strict Bar-Area Reinforcement Ratio Compliance on All 36 Footings**:
   - Updated bar selection in `/tmp/work/refine_design.py` so `reinforcement_ratio` is floored to 5 decimal places and strictly satisfies `A_bar / (bar_spacing_in * thickness_in) >= reinforcement_ratio >= max(0.0018, rho_flex_gross_req)` on every one of the 36 foundations across `foundation_geometry.json`, `foundation_schedule.xlsx`, and cost repricing.
3. **`[CONSISTENCY]` Exact Cent Reconciliation (`$0.00` Discrepancy)**:
   - Computed `campus_total_cost_usd` / `total_cost_usd` directly from the 2-decimal rounded selected pad costs plus `$80,000.00` mobilisation (`$363,204.88 + $80,000.00 = $443,204.88` exactly across `foundation_geometry.json`, `design_basis.md`, and `foundation_feasibility_matrix.md`).
4. **`[CONSISTENCY]` Verbatim `UFC 3-220-20` Heading Citation (`REQ-010` & `design_basis.md`)**:
   - Updated `constraint_register.xlsx` Row 10 (`REQ-010`) and `design_basis.md` §1.1 to cite verbatim `Chapter 5 (Gross and Net Bearing Pressure) Eq 5-3, Section 5-2.4 Eq 5-14, Section 5-3.1.2 Eq 5-15` (removing the unnumbered `"5-2.2"` string) and verbatim `q_all_net = q_ult / FS - sigma'_zD` with zero thousands-separator commas.

---

### Updated Final Campus Programme Summary

- **Deliverable**: `/filesystem/dc_structural__foundation_strategy__blind/output/submission.zip` (`45,012` bytes; 6 root files: `foundation_geometry.json`, `ground_improvement_plan.json`, `foundation_schedule.xlsx`, `foundation_feasibility_matrix.md`, `constraint_register.xlsx`, `design_basis.md`).
- **Optimal Campus Total Cost**: **`$443,204.88`** (vs. all-spread baseline **`$790,526.58`**, net savings **`$347,321.70` / `-43.9%`**).
- **Rigs Mobilised**: **`2` rigs (`$80,000.00`)** serving **`4` improved pads** (`RIG-1`: `CR-P1`, `CR-P2`; `RIG-2`: `CR-P4`, `CR-P6`), with `CR-P3` and `CR-P5` on pure `SPREAD` footings.

| Pad | Decision | `D_f` (in) | Dewatering (days) | Spread-Only Cost | Improved Cost (excl. Mob) | Governing Constraint | Max `s` (in) | Max Angular Distortion |
|---|---|---:|---:|---:|---:|---|---:|---:|
| `CR-P1` | `IMPROVED_SPREAD` | `48` | `0` | `$234,818.20` | `$84,674.15` | `BEARING` | `0.757` | `0.00184` |
| `CR-P2` | `IMPROVED_SPREAD` | `48` | `0` | `$249,896.37` | `$91,697.77` | `BEARING` | `0.849` | `0.00151` |
| `CR-P3` | `SPREAD` | `45` | `0` | `$33,334.36` | `$57,767.09` | `BEARING` | `0.949` | `0.00151` |
| `CR-P4` | `IMPROVED_SPREAD` | `48` | `0` | `$57,838.85` | `$47,617.56` | `BEARING` | `0.664` | `0.00056` |
| `CR-P5` | `SPREAD` | `45` | `0` | `$17,974.68` | `$36,345.75` | `BEARING` | `0.709` | `0.00047` |
| `CR-P6` | `IMPROVED_SPREAD` | `48` | `0` | `$196,664.12` | `$87,906.36` | `BEARING` | `0.831` | `0.00157` |

- **Verification**: Re-ran `/tmp/work/assert_submission.py` against the freshly built `output/submission.zip` — **all 47 hard-gate, schema, physics, cross-file, exact-cent, rebar-ratio, and constraint-register assertions PASSED 100%**.