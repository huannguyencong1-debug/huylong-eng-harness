# Independent Engineering Safety & Quality Audit Protocol

## 1. Core Philosophy: Fresh-Context Independent Verification

Self-review in the same authoring context suffers from confirmation bias. Final review operates in an **independent, read-only context**, inspecting raw source documents and deliverables directly on disk.

### Severity Classification Standard
Tag every finding and cite file path, location, failing value vs. limit, and remediation:

| Tag | Meaning | Release Impact |
|---|---|---|
| `[CRITICAL-SAFETY]` | Violates any hard safety, code, stability, clearance, thermal, electrical, hydraulic, or feasibility requirement (including floating-point edge failure like `DCR = 1.001` or `FOS = 2.99 < 3.00`). | **BLOCKER — Mandatory rework** |
| `[CRITICAL-FORENSIC]` | Missed physical/spatial as-built overlay premise, cited-but-absent spec/right/run record, transmittal/routing or lab-vs.-narrative contradiction, broken entitlement/governance chain, unquarantined conflicting input, or under-scoped coupled hold-point. | **BLOCKER — Mandatory rework** |
| `[MISSING-DELIVERABLE]` | Missing file, wrong directory/case-sensitive filename, unreadable/fake binary format, missing required section/table, uncovered active register file, or unexecuted required tool/communication action. | **BLOCKER — Mandatory rework** |
| `[CONSISTENCY]` | Contradictory values across report/memo, spreadsheet, drawings, 3D model, or summary; broken Excel formulas (`#REF!`, `#VALUE!`, `#DIV/0!`, `#NAME?`); stale superseded input revision used. | **Must fix before release** |
| `[OPTIMIZATION]` | Design is 100% safe and compliant, but clearly over-conservative compared to engineering objective (leaving substantial safe reduction in cost, weight, conductor size, or route length on the table). | **Improve if budget allows without risking safety** |

---

## 2. Gate 1 — Exact Deliverable Path & Binary Format Validation

Verify every item directly on disk before reading any design narrative:
1. **Path & filename exactness:** Confirm directory tree, spelling, extension, and exact case match (Linux filesystems are case-sensitive). Ensure no leftover temporary/scratch scripts pollute submission directories.
2. **Non-empty native binaries:** Parse every deliverable with its real library (`openpyxl`, `python-docx`, `pypdf`/`pdfplumber`, `ifcopenshell`, `ezdxf`, `json`, `csv`, `yaml`). Reject plain-text files disguised with binary extensions.
3. **Spreadsheet formula & live-propagation integrity:** Run `inspect_xlsx_live(path)` to confirm zero formula error tokens (`#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`, `#NUM!`, `#SPILL!`, `Err:*`), zero uncached (`None`) formula values on disk, zero hardcoded static floats inside Takeoff/BOQ/total columns, AND `propagates == True` (`dead_input_sheets == []`) under numeric input perturbation (unless formulas are explicitly prohibited).
4. **Document cleanliness:** Scan text, tables, headers, and footers for residual placeholders (`TBD`, `TODO`, `XXX`, `NaN`, `inf`, `[insert]`), broken Markdown tables, or truncated PDF pages.

---

## 3. Gate 2 — Hard Safety Gate Independent Re-Computation

Never copy-paste the designer's script to verify itself. Write a clean, minimal, independent verification script from raw source inputs:
1. **Governing load case & boundary check:**
   - *Structural:* uplift (`0.9D+1.0W`/`0.6D+0.6W`) + gravity/lateral; `+e_acc`/`-e_acc` torsion (no beneficial subtraction); collector `Omega_0`; ACI size-effect `lambda_s`; LRFD `1.0W` vs. ASD `0.6W`.
   - *Civil/Geotech:* GWT buoyancy `gamma'` within `B`; native `q_allow,native` (no unauthorized composite bearing credit); separate `u` from `Ka*sigma'_v`; piping/heave/uplift; `log10` + `Cr`/`Cc` OC clay; ZAV saturation bound; spillway peak freeboard.
   - *Electrical/Solar:* NEC 110.14(C) `75°C` terminal cap + `90°C` derating; nonlinear neutrals as CCCs; `X_L` + steel-conduit VD; NEC 250.122(B) EGC scaling; `kW_AC` vs. `kW_DC` on screens.
   - *Mechanical/Fire/MEP:* glycol `SG*c_p`, VFD static head, real vs. nominal LCCA, `4<=D*/dx<=16`, mass/energy + monitor convergence, insulated pipe OD, NEC 110.26 dedicated space, NFPA 13 `18 in` sprinkler clearance.
2. **Equilibrium, geometry & conservation checks:**
   - *Structural:* verify raw table pressure signs (windward face pushes WITH incoming load), global equilibrium (`sum F_x=sum F_y=sum M=0`), and piecewise integration (`max/min > 1.10`; reporting averages != solver inputs—block `PASS` if smeared sensitivity `>= 1%`).
   - *Hydraulics/HVAC/Electrical:* `Q_in==Q_out`, `Q_cond==Q_evap*(1+1/COP)`, `I=S/(sqrt(3)*V_LL)`, `AIC>=I_sc`, `I_eff>=I_req`.
   - *Geometry/IFC:* run `inspect_ifc_3d` returning `0` penetration clashes, `0` coplanar `bvh:0` touching collisions (`allow_touching=False`), `0` stacked-run headroom violations (`>= 300 mm` overhead & under-floor), and verified full overhead clear-height & upper-boundary headroom across all elements.
3. **Unit & margin audit:** Verify conversions and safe numeric margins.
4. **Zero-Fitting Mandate:** NEVER tune audit scripts/assumptions to match the designer. Any discrepancy `> 2–3%` is a mandatory blocker resolved strictly against primary sources.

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
   - *Atomic Physical-Value, Precision & Zero-Forfeit Register Gate:* Run `scan_corpus_obligations(root_dir=".", register_path=...)` and enforce: (i) `0` active project files with `0` citations (cover all 6 pillars including as-built drawings, budgets/caps, prohibitions, and deliverable formats); (ii) `<= 1` document and `<= 2` clauses per row, `<= 6` numbers in `value` and **`<= 8` numbers across the entire row**; (iii) every cited number appears in the cited clause (zero cross-clause contamination or superseded doc citations); (iv) zero thousands-separator commas (`125000`, never `125,000`), zero fused-hyphen false negatives, zero GUID/instance-ID clauses, and zero collapsed `count`-only rows.
   - *CSI MasterFormat Spec Hygiene:* Run `scan_corpus_obligations(spec_docx_path=...)` to verify `listed == cited` references, zero design-criteria/agency citations (`UFC`/`OPR`/`SOW`), exact TOC cross-ref titles, valid submittal action codes, and clean in-place Part 2/3 edits.

---

## 6. Gate 5 — Objective Optimization Sanity Check

When an optimization objective applies (cost, lifecycle cost, mass, conductor size, route length):
1. **Detect over-conservative baselines:** Flag `[OPTIMIZATION]` when peak utilization sits far below allowable limits (e.g., `DCR < 0.50`) or routes take unnecessary detours.
2. **Protect against over-optimization:** Reject any candidate breaking hard constraints (`DCR > 1.0`, `FOS < FOS_min`, clearances, unauthorized capacity credit, missed secondary modes). Verify 100% of fixed geometric invariants (`B == L`, locked lengths/pitches/elevations), discrete spacing (`L_eff / (N - 1) <= s_max`), and safety buffers (`3–5%` FEA/CFD/deflection; `>= 1%` analytical at full float precision).
3. **Verify global trade-offs:** Check coupled costs (cable losses/VD, lower-zone settlement, water vs. chiller kWh).

---

## 6B. Gate 6 — Mode B Forensic Peer-Review & 5-Point Adversarial Falsification Gate

**Anti-Rubber-Stamp Directive:** On any peer-review, hold-point verification, entitlement, validation, or cost-estimate memo, **DO NOT issue `PASS`** solely because formatting is clean and the Engineer's equations reproduce. Independently verify ALL FIVE probes against raw workspace files (including `Correspondence`, `As-Builts`, `Logs`, `Appendices`, and drawings via `view_image`):
1. **Physical / Spatial Overlay Falsification:** Reconstruct existing built structures, elevations, headroom, and accepted offsite receiving infrastructure vs. proposed work on one `(X, Y, Z)` datum; reject impossible assumed grades/water levels/surcharges (`[CRITICAL-FORENSIC]`).
2. **Negative-Evidence & Cited-Doc Existence Falsification:** Confirm every cited spec, permit, discharge right, determination, sealed design, or QA run record/ID actually exists on disk; flag unstated absences and premature checklist closures (`[CRITICAL-FORENSIC]`).
3. **Metadata, Routing & Raw-Appendix Falsification:** Audit title-block revision dates vs. citations, `From/To/Cc` routing vs. contract clauses, and raw lab/test appendices vs. narrative ranges (`[CRITICAL-FORENSIC]` / `[CONSISTENCY]`).
4. **Governance Chain, Input Quarantine & Coupled Hold-Point Falsification:** Verify parcel/facility ownership, advisory-vs.-final authority sequence, non-committable dates, single immediate blocking action, quarantined calculations under conflicting inputs, and coupled upstream/adjacent hold-points (`[CRITICAL-FORENSIC]`).
5. **Vector, Rounding, Causal Scope & QTO Proof-Bar Falsification:** Verify compass wind-from vector `(-sin, -cos, 0)`, conservative `ceil`/`floor` rounding, strict causal rework scope / unaffected certifications / past+planned restrictions / zero-margin disclosures, verbatim plan proof for every QTO change (zero double-counting, unrounded subtotals), and master-study values preserved verbatim in revised notes (`[CRITICAL-SAFETY]` / `[CONSISTENCY]`).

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
| Submittal math verified without `(X,Y,Z)` as-built overlay | Endorses impossible boundary/headroom/footprint premise | Inspect drawings via `view_image`; overlay completed structures first |
| Cited spec, discharge right, or QA run record assumed present | Misses fatal negative-evidence & non-closure blockers | Verify existence on disk; state absences & block premature closure |
| Static floats in Takeoff/BOQ or `> 8` numbers in register row | Fails live-formula propagation or register precision gate | Run `inspect_xlsx_live` & `scan_corpus_obligations` before `PASS` |
| Only `clash_intersection_many` run on exported `.ifc` | Misses `0 mm` coplanar `bvh:0` clashes & stacked headroom | Run `inspect_ifc_3d` (dual BVH + `allow_touching=False` + Z-envelope) |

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
| Gate 6 — Mode B Forensics | 5-point adversarial falsification against raw corpus + `view_image` | Zero `[CRITICAL-FORENSIC]` premise, absence, routing, or QTO defects |

- **Release (`PASS`):** Issue `PASS` ONLY when Gates 1 through 6 (as applicable) are independently verified on disk with zero `[CRITICAL-SAFETY]`, `[CRITICAL-FORENSIC]`, `[MISSING-DELIVERABLE]`, or `[CONSISTENCY]` defects, and no obvious unexploited `[OPTIMIZATION]` gap.
- **Reject (`FIX LIST`):** Return a concise numbered list ranked strictly by severity (`[CRITICAL-SAFETY]` first, then `[MISSING-DELIVERABLE]`, `[CONSISTENCY]`, `[OPTIMIZATION]`), giving exact file paths, computed vs. required numbers, and minimal targeted remediation steps so the design engineer can resolve every item cleanly and re-submit for verification.
- **Audit Independence Rule:** The auditor NEVER edits deliverable files directly. Report clear, verifiable facts so the design engineer applies fixes, re-runs full assertions, and re-submits for clean confirmation.
