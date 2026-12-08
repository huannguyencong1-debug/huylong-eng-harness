# Independent Engineering Safety & Quality Audit Protocol

## 1. Core Philosophy: Fresh-Context Independent Verification

Self-review inside the same authoring context suffers from confirmation bias: the author silently re-assumes the same unit conversion, misread clause, or stale revision. An effective final review therefore operates in a **fresh, read-only context**, inspecting raw source documents and delivered files directly on disk.

### Severity Classification Standard
Every audit finding MUST be tagged with one of four severities and cite exact file path, location/sheet/cell, failing value vs. required limit, and concrete remediation:

| Tag | Meaning | Release Impact |
|---|---|---|
| `[CRITICAL-SAFETY]` | Violates any hard safety, code, stability, clearance, thermal, electrical, hydraulic, or feasibility requirement (including floating-point edge failure like `DCR = 1.001` or `FOS = 2.99 < 3.00`). | **BLOCKER — Mandatory rework** |
| `[MISSING-DELIVERABLE]` | Missing file, wrong directory/case-sensitive filename, unreadable/fake binary format, missing required section/table, or unexecuted required tool/communication action. | **BLOCKER — Mandatory rework** |
| `[CONSISTENCY]` | Contradictory values across report/memo, spreadsheet, drawings, 3D model, or summary; broken Excel formulas (`#REF!`, `#VALUE!`, `#DIV/0!`, `#NAME?`); stale superseded input revision used. | **Must fix before release** |
| `[OPTIMIZATION]` | Design is 100% safe and compliant, but clearly over-conservative compared to engineering objective (leaving substantial safe reduction in cost, weight, conductor size, or route length on the table). | **Improve if budget allows without risking safety** |

---

## 2. Gate 1 — Exact Deliverable Path & Binary Format Validation

Verify every item directly on disk before reading any design narrative:
1. **Path & filename exactness:** Confirm directory tree, spelling, extension, and exact case match (Linux filesystems are case-sensitive). Ensure no leftover temporary/scratch scripts pollute submission directories.
2. **Non-empty native binaries:** Parse every deliverable with its real library (`openpyxl`, `python-docx`, `pypdf`/`pdfplumber`, `ifcopenshell`, `ezdxf`, `json`, `csv`, `yaml`). Reject plain-text files disguised with binary extensions.
3. **Spreadsheet formula integrity:** Recalculate every `.xlsx` via headless LibreOffice and verify zero formula error tokens (`#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`, `#NUM!`), zero missing cached formula results, and no hard-coded totals where dynamic formulas were requested.
4. **Document cleanliness:** Scan text, tables, headers, and footers for residual placeholders (`TBD`, `TODO`, `XXX`, `NaN`, `inf`, `[insert]`), broken Markdown tables, or truncated PDF pages.

---

## 3. Gate 2 — Hard Safety Gate Independent Re-Computation

Never copy-paste the designer's script to verify itself. Write a clean, minimal, independent verification script from raw source inputs:
1. **Governing load case & boundary condition check:**
   - *Structural:* Did the design check BOTH uplift (`0.9D + 1.0W` / `0.6D + 0.6W`) and gravity/lateral; BOTH `+e_acc` and `-e_acc` torsion without subtracting beneficial torsion; seismic `Omega_0` on collectors; size-effect `lambda_s` on unreinforced concrete shear; proper LRFD `1.0W` vs. ASD `0.6W`?
   - *Civil/Geotech:* Did the design apply groundwater buoyancy (`gamma'`) within depth `B` below footings; independently satisfy **native soil bearing capacity `q_allow,native`** (without claiming unauthorized composite bearing credit on settlement-control ground improvement unless explicitly allowed in writing); separate hydrostatic water pressure from `Ka * sigma'_v` on shoring walls; check piping/heave/uplift; use `log10` (not `ln`) and both `Cr`/`Cc` for OC clay consolidation; verify ZAV saturation bound on Proctor data; confirm spillway freeboard at peak routed elevation?
   - *Electrical/Solar:* Did the design enforce the `75°C` (or `60°C`) NEC 110.14(C) terminal cap alongside `90°C` derating; count nonlinear neutrals as CCCs; include reactance `X_L` and steel-conduit columns in voltage drop; scale EGC per NEC 250.122(B) when phase conductors are upsized; distinguish AC inverter `kW_AC` from DC `kW_DC` on interconnection screens?
   - *Mechanical/Fire/MEP:* Did the design account for glycol `SG * c_p`, static head on VFD pump curves, real vs. nominal LCCA discounting, `4 <= D*/dx <= 16` LES fire mesh resolution, mass/energy balance + physical monitor convergence, insulated pipe OD, NEC 110.26 electrical dedicated space, and NFPA 13 `18 in` sprinkler clearance?
2. **First-principles equilibrium & conservation sanity checks:**
   - Structural: verify input load/pressure **sign conventions directly from raw data tables** (especially on non-convex/re-entrant faces), confirm global equilibrium (`sum F_x = 0`, `sum F_y = 0`, `sum M = 0`; `sum(R_vertical) == Total Gravity Load` within `< 1–2%`; `sum(V_walls) == Base Shear`), and independently re-integrate directly over the **piecewise** spatial load distribution whenever `max / min > 1.10`.
     - *Directional sign priority:* on asymmetric footprints, verify the **direct action on the loaded/windward face** first (peak positive pressure pushes **WITH** the incoming load vector, NEVER against it) before interpreting secondary transverse residuals.
     - *Solver vs. report-table separation:* keep summary-table averages strictly for reporting and feed **piecewise** loads to the solver; whenever `uniform vs. piecewise` sensitivity is **`>= 1%`** and the solver still uses a smeared uniform load, **MUST flag `[CRITICAL-SAFETY]` and block `PASS`**.
   - Hydraulics/HVAC: continuity `Q_in == Q_out`, `Q_cond == Q_evap * (1 + 1/COP)`, `E + B + D == Makeup`.
   - Electrical: `I = S / (sqrt(3)*V_LL)`, `AIC >= I_sc`, `I_eff >= I_req`.
   - Geometry/IFC: independent 3D AABB + mesh clash check returning `0` hard clashes and `0` clearance violations at tightest beam soffits and column grid intersections, verifying **full overhead clear-height envelopes across all suspended components** AND **top-of-tray headroom (`Z_upper_boundary - Z_tray_top >= required_headroom`)** against the tightest upper limiting plane (beam soffit, overlying tier, or sprinkler exclusion plane).
3. **Unit & margin audit:** Verify every conversion factor and confirm safe numeric margin (flag razor-thin floating-point violations or unverified extrapolations).
4. **Zero-Fitting / Anti-Confirmation-Bias Mandate:** NEVER tweak your independent audit script, parameter assumptions, or sign conventions to force agreement with the designer's reported numbers. Any discrepancy **`> 2–3%`** between clean-room independent verification and the deliverable MUST be flagged as `[CRITICAL-SAFETY]` or `[CONSISTENCY]` and resolved strictly against the verbatim primary source drawings, specifications, and code clauses.

---

## 4. Gate 3 — Cross-Document Numerical Consistency

Reconcile all primary figures across EVERY deliverable file and the final summary message:

| Check Dimension | Cross-Check Pairings |
|---|---|
| Capacities & Loads | Calculation Memo <-> Excel Tables <-> Executive Summary |
| Member / Cable / Pipe Sizes | Calculation Output <-> Schedules / BOM <-> DXF Drawings / IFC 3D Model |
| Quantities & Costs | Plan/Model Takeoff <-> Bid Sheet / BOM <-> LCCA / Total Cost Summary |
| Revisions & Addenda | Latest dated email / addendum / spec update <-> Applied design parameters |
| Disposition & Revisions | Review Comment Matrix <-> Updated Drawings / Calcs / Revision Clouds |

- **Latest-revision precedence rule:** Always scan all project correspondence, emails, addenda, and soil/spec revisions by timestamp. If a later directive modified a load, budget, clearance, or equipment rating, confirm the final deliverable reflects the **latest** requirement everywhere—not a hybrid of old and new inputs.

---

## 5. Gate 4 — Completeness & External / Tool Action Verification

1. **Line-by-line prompt coverage:** Map every requirement, sub-question, required table, required recommendation, stamp/signature block, and formatting rule against the delivered files. Confirm zero silent omissions.
2. **External / workspace actions:** Where the assignment requires sending an email, updating an issue tracker, submitting a form, uploading to a shared repository, or invoking a CAD/spreadsheet tool action, verify via read-only inspection that the action actually succeeded with accurate content and attachments.
3. **Final summary accuracy:** Verify that every key value, deliverable path, and conclusion stated in the final response matches the actual verified files on disk verbatim.
4. **Bidirectional Audit, Schema-Level Citations & Physical-Value/Formula-Constant Register:** For any compliance register or requirement matrix, audit **both directions** via script:
   - *Deliverable -> Source:* verify every cited clause, standard section, or BIM/IFC schema reference exists verbatim in authoritative source documents (never mis-cite individual BIM/IFC element instance IDs or GUIDs in place of official PropertySet/schema attribute names or standard clause numbers).
   - *Source -> Deliverable:* sweep back through ALL source BIM PropertySets, governing formula constants, parent-section introductory prohibitions (disallowed methods/exclusions), and mandated table/schedule requirements to confirm zero dropped obligations.
   - *Atomic Physical-Value & Formula-Constant Fidelity:* decompose multi-obligation clauses into atomic checkable rows; **never collapse a BIM PropertySet into a single `count` row** that omits governing physical values (dimensions, ratings, capacities); state every governing formula constant as an **explicit unambiguous numeric magnitude** (no vague prose and no stray minus sign/hyphen fused onto a bare constant); and **forbid thousands-separator commas** inside numbers across every column (`value` and `requirement`/prose) of compliance registers (write `125000`, never `125,000`) so automated numeric extractors never split figures into spurious fragments.

---

## 6. Gate 5 — Objective Optimization Sanity Check

When the assignment includes a quantitative optimization objective (minimizing total cost, lifecycle cost, structural weight, cable cross-section, or 3D routing length subject to hard safety constraints):
1. **Detect over-conservative baselines:** Inspect governing utilization ratios (`DCR`, `FOS / FOS_min`, `%VD / %VD_max`, spare routing detours). If the highest-utilized element sits far below its allowable limit (e.g., `DCR = 0.45` when smaller standard catalog sections satisfy `DCR <= 0.95`, or a 3D pipe route takes unnecessary detours adding substantial length), flag an `[OPTIMIZATION]` opportunity with estimated safe improvement.
2. **Protect against over-optimization (Fixed Invariants, Spacing & Sensitivity Buffer):** Reject any "optimized" candidate that encroaches on a hard constraint (`DCR > 1.0`, `FOS < FOS_min`, clearance `< minimum`, unconstructible non-standard dimension, unauthorized capacity credit, or ignoring a secondary failure mode such as punching shear, deflection, lower-zone clay settlement, or voltage drop). Verify 100% of **fixed geometric invariants & locked dimensions** (`B == L`, fixed member lengths, grid pitches, mandated elevations) were NEVER relaxed by the optimizer, confirm discrete geometric spacing (**`L_eff / (N - 1) <= s_max`**, preventing fencepost off-by-one under-counts), and enforce a **sensitivity-aware safety buffer** (`3–5%` headroom on numerically sensitive FEA/CFD/deflection constraints; `>= 1%` headroom plus exact standard catalog rounding checked at full IEEE-754 precision on closed-form analytical equations) — never trade the hard feasibility gate (`G = 1`) for a tiny marginal cost reduction.
3. **Verify global trade-offs:** Confirm optimization considered coupled system costs (e.g., smaller cable increases losses or fails voltage drop; cheaper ground improvement fails lower-zone settlement; dry cooler saves water but increases chiller electrical kWh in LCCA).

---

## 7. Rapid Independent Audit Script Pattern

Keep audit scripts short, isolated in a temporary audit folder (never inside submission folders), and completely independent from authoring code. For deep format, formula, and 3D clash verification, invoke the companion verification functions (`audit_xlsx`, `audit_docx`, `extract_pdf_summary`, `check_aabb_clashes`, `audit_dxf`) in `05_units_codes_python_recipes.md`:

```python
from pathlib import Path

def run_quick_audit(deliverables: list[str]) -> list[str]:
    findings = []
    for p in deliverables:
        fp = Path(p)
        if not fp.exists():
            findings.append(f"[MISSING-DELIVERABLE] Not found: {p}")
        elif fp.stat().st_size == 0:
            findings.append(f"[MISSING-DELIVERABLE] Empty file: {p}")
    return findings
```

### Red-Flag Engineering Anti-Patterns (Instant Deep-Dive Triggers)
| Red Flag Observed | Likely Root Defect | Required Independent Check |
|---|---|---|
| Exact round ratios (`FOS = 3.00`, `VD = 3.00%`) without margin | Rounding or formula truncation masking `2.99` / `3.01%` | Re-compute at full IEEE-754 float precision from raw inputs |
| Excel cells holding static numbers inside a "Totals" column | Broken or overwritten formulas; silent arithmetic drift | Inspect `wb(data_only=False)` vs. LibreOffice recalculated values |
| Memo states one cable/footing/pipe size while schedule/IFC shows another | Partial revision after last-minute edit or optimization loop | Diff extracted sizes across every deliverable programmatically |
| Structural/geotech design checks only gravity or only one load direction | Missed wind uplift, seismic `+e/-e` torsion, or groundwater buoyancy | Independently test opposite sign / uplift / worst GWT case |
| 3D IFC routing shows zero clashes on bare pipes | Missing insulation envelope, beam depth, or sprinkler `18 in` zone | Inflate pipe radii by insulation + verify soft clearance boxes |
| Cost estimate or BOM lacks mobilization, fittings, risers, or contingency | Incomplete takeoff underpricing real scope | Audit plan geometry vs. bid schedule line-by-line |
| Deliverable uses specs from an older email/revision date | Superseded input mixed into final design | Sort all emails/addenda chronologically; verify latest values won |
| Overly uniform huge margins (`DCR < 0.50`, oversized catalog picks) | Stopped at first feasible baseline without optimizing | Flag `[OPTIMIZATION]` with safe discrete-catalog alternative |

---

## 8. Audit Output Decision Protocol

### Pre-Release Gate Sign-Off Matrix
| Gate | Mandatory Evidence Verified Independently on Disk | Pass Criterion |
|---|---|---|
| Gate 1 — Deliverables | Exact paths, non-zero size, binary parse, LibreOffice recalc | Zero missing/broken files or Excel errors |
| Gate 2 — Hard Safety | Independent Python re-check of governing load, FOS, DCR, clearances | `100%` pass (`0` violations, safe float margin) |
| Gate 3 — Consistency | Cross-file numeric diff + latest dated addendum/email check | Zero contradictions across all outputs |
| Gate 4 — Completeness | Prompt checklist + verified MCP/email/tracker state | `100%` required items and actions complete |
| Gate 5 — Optimization | Utilization ratio & catalog/route trade-off review | No major safe objective gain left unexploited |

- **Release (`PASS`):** Issue `PASS` ONLY when Gates 1 through 5 are independently verified on disk with zero `[CRITICAL-SAFETY]`, zero `[MISSING-DELIVERABLE]`, zero `[CONSISTENCY]` defects, and no obvious unexploited `[OPTIMIZATION]` gap.
- **Reject (`FIX LIST`):** Return a concise numbered list ranked strictly by severity (`[CRITICAL-SAFETY]` first, then `[MISSING-DELIVERABLE]`, `[CONSISTENCY]`, `[OPTIMIZATION]`), giving exact file paths, computed vs. required numbers, and minimal targeted remediation steps so the design engineer can resolve every item cleanly and re-submit for verification.
- **Audit Independence Rule:** The auditor NEVER edits deliverable files directly. Report clear, verifiable facts so the design engineer applies fixes, re-runs full assertions, and re-submits for clean confirmation.
