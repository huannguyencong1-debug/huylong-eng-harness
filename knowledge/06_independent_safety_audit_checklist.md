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
3. **Spreadsheet formula & live-propagation integrity:** Run `inspect_xlsx_live(path)` to confirm zero formula errors (`data_type == "e"`), zero uncached or lost formulas, zero hardcoded static floats in total/calculated columns, AND `propagates == True` (`dead_input_sheets == []`) under numeric input perturbation (unless the brief requires static snapshots).
4. **Document cleanliness:** Scan text, tables, headers, and footers for residual placeholders (`TBD`, `TODO`, `XXX`, `NaN`, `inf`, `[insert]`), broken Markdown tables, or truncated PDF pages.

---

## 3. Gate 2 — Hard Safety Gate Independent Re-Computation

Never copy-paste the designer's script to verify itself. Write a clean, minimal, independent verification script from raw source inputs:
1. **Governing load case & boundary check:**
   - *Structural:* uplift (`0.9D+1.0W`/`0.6D+0.6W`) + gravity/lateral; signed inherent + `+/-e_acc` torsion (`A_x` where applicable); collector `Omega_0`; ACI `N_u/(6*A_g)` & size-effect `lambda_s`; LRFD `1.0W` vs. ASD `0.6W`; ASCE 7-16 vs. 7-22 snow factors; concrete anchor breakout/pryout & P-Delta stability.
   - *Civil/Geotech:* GWT buoyancy `gamma'` within `B`; biaxial `|e|` & kern; native `q_allow,native` (no unauthorized composite bearing credit); separate `u` from `Ka*sigma'_v`; piping/heave/uplift; `log10` + `Cr`/`Cc` through all deep soft strata; ZAV saturation bound; datum, HGL/tailwater, scour & spillway freeboard.
   - *Electrical/Solar:* NEC 110.14(C) `min(I_term, I_adjusted)`, 240.4(B) conditions, Art. 430 table FLC vs. nameplate; nonlinear neutrals as CCCs; signed phasor VD; NEC 250.122(D)/(B) EGC sizing; max/min fault & TCC coordination; `kW_AC` vs. `kW_DC` & tariff screens.
   - *Mechanical/Fire/MEP:* glycol `SG*c_p`, pump/system curve & `NPSHA > NPSHR`, real vs. nominal LCCA (`UPV(0,N)=N`), zonal `D*/dx` + transient energy balance (`dE/dt`), ASTM E119 (`704°C` at `10 min`) & loaded vs. unloaded limits, insulated pipe OD, NEC 110.26 `width >= max(30 in, equip_w)`, NFPA 13 obstruction rules.
2. **Equilibrium, geometry & conservation checks:**
   - *Structural:* verify raw table pressure signs (`t = -p * n_out`), global equilibrium (`sum F_x=sum F_y=sum M=0`), and verbatim piecewise loading where loads/stiffness vary or reverse sign.
   - *Hydraulics/HVAC/Electrical:* transient mass balance `M_in - M_out = dM/dt`, `Q_cond = Q_evap*(1+1/COP)`, `I = S/(sqrt(3)*V_LL)`, `AIC >= I_sc`, `I_eff >= I_req`.
   - *Geometry/IFC:* run `inspect_ifc_3d(ifc_path=...)` confirming `geometry_status == "complete"`, `0` penetration clashes, `0` unintended touching contacts (`allow_touching=True` with intentional IFC connections separated), clean stacked-run/FFL/plenum/sprinkler clearances, and clean 2D profiles.
3. **Unit & compliance audit:** Separate exact compliance checking (`DCR <= 1.0`, `FOS >= FOS_min`) from model-comparison tolerances and optional design margins.
4. **Independent Verification Mandate:** Never tune clean-room scripts or assumptions to match the designer. Resolve any material discrepancy strictly against raw primary sources.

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
   - *Atomic Physical-Value & Coverage Register Gate:* Run `scan_corpus_obligations(root_dir=".", register_path=...)` and verify against the project brief/template's exact schema: (i) `inventory_complete` and active governing file coverage (no unintended active files omitted); (ii) atomic 1-source, 1-clause rows with values matching the cited clause (zero superseded-doc citations, zero GUID/instance-ID clauses, zero ambiguous number formatting or bare count-only rows).
   - *CSI MasterFormat Spec Hygiene:* Run `scan_corpus_obligations(spec_docx_path=...)` to verify `docx_status == "ok"`, `listed == cited` references per project manual, prohibited criteria/placeholder hits, exact TOC cross-ref titles, valid submittal action codes, and clean in-place Part 2/3 edits.

---

## 6. Gate 5 — Objective Optimization Sanity Check (Only When Objective Requested)

When the brief specifies an optimization objective (cost, lifecycle cost, mass, conductor size, route length):
1. **Detect verifiable over-conservatism:** Flag `[OPTIMIZATION]` (advisory unless a proven hard-gate-compliant better candidate exists) when utilization sits far below allowable limits without a governing serviceability/code reason.
2. **Protect against over-optimization:** Reject any candidate breaking hard constraints (`DCR > 1.0`, `FOS < FOS_min`, non-finite solver values, clearances, unauthorized capacity credit, missed secondary modes). Verify fixed geometric invariants, discrete spacing (`L_eff / (N - 1) <= s_max` for `N >= 2`), and re-check all hard gates on final rounded/serialized outputs.
3. **Verify global trade-offs:** Check coupled costs (cable losses/VD, lower-zone settlement, water vs. chiller kWh).

---

## 6B. Gate 6 — Mode B Peer-Review & Claim-Triggered Adversarial Probes

**Evidence-Grounded Directive:** On any peer-review, hold-point verification, entitlement, validation, or cost-estimate memo, **DO NOT issue `VERDICT: PASS`** solely because formatting is clean. Activate ONLY the probes relevant to the task's claims and deliverables (mark irrelevant probes `N/A` with a 1-line reason; a well-supported `HOLD` memo that honestly scopes blockers and next actions CAN pass):
1. **Physical / Spatial Overlay (`view_image` + Python):** Reconstruct existing built structures, elevations, headroom, and receiving infrastructure vs. proposed work on one verified `(X, Y, Z)` datum; reject impossible assumed premises (`[CRITICAL-FORENSIC]`).
2. **Document Existence & Evidence Bounds:** Verify whether cited specs, permits, rights, determinations, sealed designs, or QA run records exist in the corpus; flag unstated absences, premature checklist closures, or over-claiming absence as legal proof (`[CRITICAL-FORENSIC]`).
3. **Metadata, Routing & Raw-Appendix Reconciliation:** Audit title-block revision dates vs. citations, `From/To/Cc` authority/routing against contract clauses, and raw lab/test appendices vs. narrative ranges (`[CRITICAL-FORENSIC]` / `[CONSISTENCY]`).
4. **Authority Chain, Input Quarantine & Coupled Holds:** Verify ownership/authority sequence, quarantined calculations under conflicting inputs, coupled upstream/downstream hold-points, and concrete blocking actions (`[CRITICAL-FORENSIC]`).
5. **Vectors, Conservative Rounding, V&V Scope & QTO Proof:** Verify compass wind-from vector & North alignment, exact `Decimal` conservative rounding, quantitative `E = S - D` & `u_val` causal scope, explicit plan/RFI proof for QTO revisions (zero double-counting, unrounded subtotals), and master-study values preserved verbatim in revised notes (`[CRITICAL-SAFETY]` / `[CONSISTENCY]`).

---

## 7. Rapid Independent Audit Script Pattern

Keep audit scripts short, isolated in `/tmp/audit/` (never inside submission folders), and independent from authoring code. Use the built-in tools (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`, `view_image`) and companion helpers (`audit_docx`, `extract_pdf_summary`, `audit_ifc_3d`, `audit_dxf`) in `05_units_codes_python_recipes.md`:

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
| Static floats in Takeoff/BOQ or non-atomic register rows | Fails live-formula propagation or register audit gate | Run `inspect_xlsx_live` & `scan_corpus_obligations` before `VERDICT: PASS` |
| Only `clash_intersection_many` run on exported `.ifc` | Misses touching contacts, missing meshes & headroom | Run `inspect_ifc_3d` (complete geometry + `allow_touching=True` + FFL/headroom) |

---

## 8. Audit Output Decision Protocol

### Pre-Release Gate Sign-Off Matrix
| Gate | Mandatory Evidence Verified Independently on Disk | Pass Criterion |
|---|---|---|
| Gate 1 — Deliverables | Exact paths, non-zero size, binary parse, LibreOffice recalc | Zero missing/broken files or Excel errors |
| Gate 2 — Hard Safety | Independent Python re-check of governing load, FOS, DCR, clearances | `100%` pass (`0` violations, finite & verified) |
| Gate 3 — Consistency | Cross-file numeric diff + latest authorized addendum/email check | Zero contradictions across all outputs |
| Gate 4 — Completeness | Prompt checklist + verified MCP/email/tracker state | `100%` required items and actions complete |
| Gate 5 — Optimization | Utilization ratio & catalog/route trade-off review (when requested) | No proven safe objective gain left unexploited |
| Gate 6 — Mode B Probes | Relevant claim-triggered forensic probes + `view_image` | Zero `[CRITICAL-FORENSIC]` premise, absence, routing, or QTO defects |

- **Release (`VERDICT: PASS`):** Provide a concise **Audit Evidence Summary** (listing each executed tool/probe and `PASS` / `N/A` status) followed by `VERDICT: PASS` ONLY when applicable gates pass with zero `[CRITICAL-SAFETY]`, `[CRITICAL-FORENSIC]`, `[MISSING-DELIVERABLE]`, or `[CONSISTENCY]` blockers.
- **Reject (`VERDICT: FIX`):** Output the **Audit Evidence Summary**, then `VERDICT: FIX` followed by a numbered list ranked strictly by severity (`[CRITICAL-SAFETY]`, `[CRITICAL-FORENSIC]`, `[MISSING-DELIVERABLE]`, `[HIGH]`, `[CONSISTENCY]`, `[OPTIMIZATION]`), giving exact file paths, computed vs. required numbers, and targeted remediation steps.
- **Audit Independence Rule:** The auditor NEVER edits deliverable files directly and never invokes generator execution in read-only mode. Report verifiable facts so the design engineer applies fixes and re-submits for verification.
