# Independent Engineering Safety & Quality Audit Protocol

## 1. Core Philosophy: Fresh-Context Independent Verification

Self-review in the same authoring context suffers from confirmation bias. Final review operates in an **independent, read-only context**, inspecting raw source documents and deliverables directly on disk.

### Severity Classification Standard
Tag every finding and cite file path, location, failing value vs. limit, and remediation:

| Tag | Meaning | Release Impact |
|---|---|---|
| `[CRITICAL-SAFETY]` | Violates any hard safety, code, stability, clearance, thermal, electrical, hydraulic, or feasibility requirement (incl. float-edge failure `DCR > 1.0` or `FOS < FOS_min` per governing mode/combo). | **BLOCKER — Mandatory rework** |
| `[CRITICAL-FORENSIC]` | Missed `(X,Y,Z)` as-built overlay premise, cited-but-absent spec/right/run record, transmittal/routing or lab-vs.-narrative contradiction, broken entitlement/governance chain, unquarantined conflicting input, or under-scoped coupled hold-point. | **BLOCKER — Mandatory rework** |
| `[MISSING-DELIVERABLE]` | Missing file, wrong path/case, invalid/fake format or encoding, missing required section/table, uncovered active register file, or unexecuted required tool/communication action. | **BLOCKER — Mandatory rework** |
| `[HIGH]` | Material engineering, verification, or compliance defect (or silently relying on unverified inputs; NOT `[HIGH]` when tool limits were resolved via `PASS (manual read: <scope>)` or documented as `ASSUMED`/`OPEN`/`HOLD`). | **BLOCKER — Must fix or verify** |
| `[CONSISTENCY]` | Contradictory values across memo, spreadsheet, drawings, 3D model, or summary; broken Excel formulas (`#REF!`, `#VALUE!`, `#DIV/0!`, `#NAME?`); unauthorized or superseded revision used. | **Must fix & re-verify** |
| `[OPTIMIZATION]` | Design is 100% safe and compliant, but clearly over-conservative vs. engineering objective (leaving substantial safe reduction in cost, weight, conductor size, or route length). | **Improve if budget allows** |

---

## 2. Gate 1 — Deliverable Paths & Native Format / Encoding

Verify on disk before reading design narratives:
1. **Path & filename:** Confirm directory tree, spelling, extension, and exact case (case-sensitive Linux). Keep scratch scripts out of submission folders.
2. **Native formats & encodings per brief:** Parse every deliverable with its real library (`openpyxl`, `python-docx`, `pypdf`/`pdfplumber`, `ifcopenshell`, `ezdxf`, `json`, `csv`, `yaml`). Accept valid text-encoded formats where brief permits (IFC-SPF `.ifc`, ASCII `.dxf`, `.json`, `.csv`, `.yaml`); reject counterfeit plain text masquerading as binary `.xlsx`/`.docx`/`.pdf` or failing schema/parser checks.
3. **Spreadsheet live integrity:** Run `inspect_xlsx_live(path)` for calculation/takeoff/BOQ/cost workbooks confirming `status == "ok"`, zero formula errors (`data_type == "e"`), zero uncached/lost formulas, `hardcoded_total_count == 0`, and `propagates == True` (`dead_input_sheets == []`). For non-calculation data workbooks (registers/schedules), call `require_live_formulas=false` (`status == "ok"`, `0` errors, `propagates == null`).
4. **Cleanliness:** Scan text, tables, headers, and footers for placeholders (`TBD`, `TODO`, `XXX`, `NaN`, `inf`, `[insert]`), broken tables, or truncated PDFs.

---

## 3. Gate 2 — Hard Safety Gate Independent Re-Computation

Never copy-paste the designer's script to verify itself. Write a clean, minimal, independent verification script from raw source inputs:
1. **Governing load case & boundary check:**
   - *Structural:* uplift (`0.9D+1.0W`/`0.6D+0.6W`) + gravity/lateral; signed inherent + `+/-e_acc` torsion (`A_x`); diaphragm `F_px` branch + mandatory analysis check + additive transfer forces (§12.10.1.1, incl. stiffness shifts & `Omega_0`) & `Snb = min(Sno, Snl)`; collector `Omega_0`; ACI `sqrt(f'c) <= 100 psi` (§§22.5.3.1/22.6.3.1), seismic shear `phi = 0.60` vs. max nominal flexural strength (§§21.2.4.1–3), `min(N_u/(6*A_g), 0.05*f'c)` + `0 <= Vc <= 5*lambda*sqrt(f'c)*bw*d` & `lambda_s`; LRFD `1.0W` vs. ASD `0.6W`; ASCE 7-16 vs. 7-22 snow; ASCE 37-14 §4.4 lateral construction checks; AISC 360-16 App. 2 (Eq. A-2-1 & A-2-2) vs. 360-22 §B3.10 ponding; concrete anchors & P-Delta.
   - *Civil/Geotech:* GWT buoyancy `gamma'` within `B`; biaxial `|e|` & kern; depth factor uses actual `B`; FOS precedence (project spec -> code -> `ASSUMED` standard practice with sensitivity); native `q_allow,native` (no unauthorized composite bearing credit); separate `u` from `Ka*sigma'_v`; piping/heave/uplift; `log10` + `Cr`/`Cc` through all deep soft strata; ZAV saturation bound; datum, HGL/tailwater, scour & spillway freeboard.
   - *Electrical/Solar:* NEC `110.14(C)` terminal listing/marking (pre-adjustment `I_term >= I_amp_req` checked separately from post-adjustment `I_adjusted` load check), `240.4(B)` conditions, Art. 430 4-part split (`430.22/24` ampacity, `430.52` branch SCGFPD, `430.62` feeder SCGFPD, `430.32` nameplate overload); nonlinear neutrals as CCCs; signed phasor VD; NEC 250.122(D)/(B) EGC sizing; NEC 2020 (`311`/`300.50`) vs. 2023 (`315`/`305.15(A)`) MV rules; max/min fault & TCC coordination; `kW_AC` vs. `kW_DC` & tariff screens.
   - *Mechanical/Fire/MEP:* glycol `SG*c_p`, pump/system curve & `NPSHA > NPSHR`, real vs. nominal LCCA (`UPV(0,N)=N`), zonal `D*/dx` + transient energy balance (`dE/dt`), ASTM E119 (`704°C` at `10 min`) & AISC Table C-A-4.4 assembly/load/restraint criteria (incl. loaded restrained steel temp limits where applicable), insulated pipe OD, NEC Table `110.26(A)(1)` (up to `60 in` `<=1000 V`, `110.34` MV) + separate `110.26(E)` dedicated space, NFPA 13 obstruction rules.
2. **Equilibrium, geometry & conservation checks:**
   - *Structural:* verify raw table pressure signs (`t = -p * n_out`), global equilibrium (`sum F_x=sum F_y=sum M=0`), and verbatim piecewise loading where loads/stiffness vary or reverse sign.
   - *Hydraulics/HVAC/Electrical:* transient mass balance `M_in - M_out = dM/dt`, `Q_cond = Q_evap*(1+1/COP)`, `I = S/(sqrt(3)*V_LL)`, `AIC >= I_sc`, pre-adjustment `I_term >= I_amp_req` & post-adjustment `I_adjusted >= I_load_actual`.
   - *Geometry/IFC:* run `inspect_ifc_3d(ifc_path=...)` confirming `status == "ok"`, `geometry_status == "complete"`, `validation_status == "ok"`, `datum_complete == True`, `headroom_complete == True`, `0` penetrations, `0` unintended touching contacts (`allow_touching=True`), clean stacked-run/FFL/plenum/sprinkler clearances, and clean 2D profiles.
3. **Unit & compliance audit:** Separate exact compliance checking (`DCR <= 1.0`, `FOS >= FOS_min` per source/code/`ASSUMED` practice basis) from model-comparison tolerances and optional design margins.
4. **Independent Verification Mandate:** Never tune clean-room scripts or assumptions to match the designer. Resolve any material discrepancy strictly against raw primary sources.

---

## 4. Gate 3 — Cross-Document Numerical Consistency

Reconcile all primary figures across EVERY deliverable file and the final summary message:

| Check Dimension | Cross-Check Pairings |
|---|---|
| Capacities & Loads | Calculation Memo <-> Excel Tables <-> Executive Summary |
| Member / Cable / Pipe Sizes | Calculation Output <-> Schedules / BOM <-> DXF Drawings / IFC 3D Model |
| Quantities & Costs | Plan/Model Takeoff <-> Bid Sheet / BOM <-> LCCA / Total Cost Summary |
| Revisions & Addenda | Authorized active directive / addendum / spec update <-> Applied design parameters |
| Disposition & Revisions | Review Comment Matrix <-> Updated Drawings / Calcs / Revision Clouds |

- **Authority-first precedence rule:** Determine **authority, directive scope, validity, and supersession** FIRST (never let an unauthorized or out-of-scope email override a signed addendum or governing specification!); then order eligible authoritative directives chronologically by timestamp. If a conflict between directives remains unresolved, keep dependent calculations `OPEN` rather than guessing.

---

## 5. Gate 4 — Completeness, Citations & Tool Action Verification

1. **Prompt coverage:** Map every prompt requirement, table, recommendation, stamp/signature block, and format rule against delivered files; zero silent omissions.
2. **External / workspace actions:** Verify required emails, issue updates, forms, uploads, or CAD/spreadsheet actions via read-only inspection.
3. **Summary parity:** Every key value, file path, and conclusion in the final response must match verified disk files verbatim.
4. **Bidirectional Register & CSI Spec Audit:** Audit both directions strictly within the brief/template schema and authoritative source scope:
   - *Deliverable -> Source:* verify cited clauses, standards, or BIM/IFC schema names exist verbatim (no instance IDs/GUIDs as clauses).
   - *Source -> Deliverable:* sweep applicable obligations within scope (governing PropertySets when in scope, formula constants, parent-section prohibitions, mandated tables; accept count-only obligations when the governing source specifies a count).
   - *Three-State Corpus & Register Gate:* Run `scan_corpus_obligations(root_dir=".", register_path=...)` distinguishing: (1) *absent* (missing in BOTH complete inventory with `inventory_complete == True`, `inventory_truncated == False` or checked in `all_scanned_files` AND direct disk `find . -iname '*<name>*'` incl. images/archives), (2) *present with `extract_status != "ok"`* — resolve directly before marking `UNVERIFIED`: `partial` (`read_file`/Python tail), `partial_needs_ocr`/`needs_ocr`/`needs_visual_review` (`view_image`), `archive_not_expanded` (list/inspect archive in `/tmp/audit`), `unsupported`/`oversize`/`empty`/`corrupt:*`/`error:*` (native library or record limitation as `OPEN`/`HOLD`), logging `PASS (manual read: <scope>)`, and (3) *fully read (`extract_status == "ok"`) with clause absent*. Verify atomic citations, zero superseded/ambiguous matches, and verified active coverage.
   - *CSI MasterFormat Spec:* Run `scan_corpus_obligations(spec_docx_path=..., project_toc=..., expected_submittal_codes=...)` verifying `docx_status == "ok"`, `listed == cited` refs, prohibited hits, TOC titles, submittal codes, and in-place Part 2/3 edits.

---

## 6. Gate 5 — Objective Optimization Sanity Check (Only When Objective Requested)

When the brief specifies an optimization objective (cost, lifecycle cost, mass, conductor size, route length):
1. **Detect verifiable over-conservatism:** Flag `[OPTIMIZATION]` (advisory unless a proven hard-gate-compliant better candidate exists) when utilization sits far below allowable limits without a governing serviceability/code reason.
2. **Protect against over-optimization:** Reject any candidate breaking hard constraints (`DCR > 1.0`, `FOS < FOS_min`, non-finite solver values, clearances, unauthorized capacity credit, missed secondary modes). Verify fixed geometric invariants, discrete spacing (`L_eff / (N - 1) <= s_max` for `N >= 2`), and re-check all hard gates on final rounded/serialized outputs.
3. **Verify global trade-offs:** Check coupled costs (cable losses/VD, lower-zone settlement, water vs. chiller kWh).

---

## 6B. Gate 6 — Mode B Peer-Review & Claim-Triggered Adversarial Probes

**Evidence-Grounded Directive:** On any peer-review, hold-point verification, entitlement, validation, or cost-estimate memo, **DO NOT issue `VERDICT: PASS`** solely because formatting is clean. Activate ONLY the probes whose conclusions/claims apply to the task (mark irrelevant probes `N/A` with a 1-line reason; a well-supported `HOLD` memo that verifies blockers and holds dependent engineering decisions `OPEN` CAN earn `VERDICT: PASS` at the memo-quality level):
1. **Physical / Spatial Overlay (`view_image` + Python — when conclusions depend on geometry, elevations, clearances, or datums):** Reconstruct existing built structures, elevations, headroom, and receiving infrastructure vs. proposed work on one verified `(X, Y, Z)` datum; reject impossible assumed premises (`[CRITICAL-FORENSIC]`).
2. **Document Existence & Three-State Evidence Bounds:** Distinguish *absent in complete inventory* vs. *present but unreadable/partial/needs-OCR (`UNVERIFIED`)* vs. *read and clause absent*; flag unstated absences, premature checklist closures, or over-claiming corpus absence as legal proof (`[CRITICAL-FORENSIC]`).
3. **Metadata, Routing & Raw-Appendix Reconciliation:** Audit title-block revision dates vs. citations, `From/To/Cc` authority/routing against contract clauses, and raw lab/test appendices vs. narrative ranges (`[CRITICAL-FORENSIC]` / `[CONSISTENCY]`).
4. **Authority Chain, Input Quarantine & Coupled Holds:** Verify ownership/authority sequence, quarantined calculations under conflicting inputs, coupled upstream/downstream hold-points, and concrete blocking actions (`[CRITICAL-FORENSIC]`).
5. **Vectors, Conservative Rounding, V&V Scope & QTO Proof (when applicable):** Verify compass wind-from vector & North alignment, exact `Decimal` conservative rounding, quantitative `E = S - D` & `u_val` causal scope where simulation `S`, experimental `D`, and required uncertainties exist (if any V&V input is absent, record the missing quantity and keep dependent conclusions `OPEN`), explicit plan/RFI proof for QTO revisions (zero double-counting, unrounded subtotals), and master-study values preserved verbatim in revised notes (`[CRITICAL-SAFETY]` / `[CONSISTENCY]`).

---

## 7. Rapid Independent Audit Script Pattern

Keep audit scripts short, isolated in `/tmp/audit/` (never inside submission folders), and independent from authoring code. Use the built-in tools (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`, `view_image`) and companion helpers (`audit_docx`, `extract_pdf_summary`, `evaluate_ifc_audit_report`, `audit_dxf`) in `05_units_codes_python_recipes.md`:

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

### Red-Flag Anti-Patterns (Instant Deep-Dive Triggers)
| Red Flag | Likely Defect | Independent Check |
|---|---|---|
| Exact round ratios (`DCR = 1.00`) without margin | Rounding hides borderline failure | Re-compute at full IEEE-754 float precision |
| Static numbers inside Excel "Totals" columns | Broken formulas; arithmetic drift | Run `inspect_xlsx_live` (formulas + perturbation) |
| Memo size differs from schedule/IFC | Partial late-edit inconsistency | Programmatically diff sizes across deliverables |
| Design checks gravity or one direction only | Missed uplift, `+/-e` torsion, or GWT | Test reversed sign / uplift / worst GWT case |
| Zero clashes on bare IFC pipes | Missing insulation or sprinkler zone | Inflate OD by `2*t_insul` + run `inspect_ifc_3d` |
| Estimate/BOM omits fittings, risers, indirects | Incomplete takeoff underpricing scope | Audit plan geometry vs. bid schedule line-by-line |
| Older or unauthorized directive applied | Superseded/unauthorized input mixed in | Establish authority & validity first, then date |
| Uniformly tiny utilization (`DCR < 0.50`) | Unoptimized baseline | Flag `[OPTIMIZATION]` with safe catalog option |
| Math checked without `(X,Y,Z)` overlay | Impossible geometry/datum premise | Inspect drawings via `view_image`; overlay first |
| Cited spec/right/QA run assumed present | Missed negative-evidence blocker | Check disk + 3-state corpus completeness |
| Static floats or non-atomic register rows | Fails live-formula or register gate | Run `inspect_xlsx_live` & `scan_corpus_obligations` |
| Only `clash_intersection_many` run on `.ifc` | Missed touching contacts/missing meshes | Run `inspect_ifc_3d` (`status == "ok"`, full checks) |

---

## 8. Audit Output Decision Protocol

### Pre-Release Gate Sign-Off Matrix
| Gate | Mandatory Evidence Verified Independently on Disk | Pass Criterion |
|---|---|---|
| Gate 1 — Deliverables | Exact paths, non-zero size, native format/encoding parse, LibreOffice recalc | Zero missing/corrupt files or Excel errors |
| Gate 2 — Hard Safety | Independent Python re-check of governing load, source-governed FOS, DCR, clearances | `100%` pass (`0` violations, finite & verified) |
| Gate 3 — Consistency | Cross-file numeric diff + authority-first active directive precedence check | Zero contradictions across all outputs |
| Gate 4 — Completeness | Prompt checklist, 3-state corpus completeness (`extraction_complete`), tool state | `100%` required items and actions complete |
| Gate 5 — Optimization | Utilization ratio & catalog/route trade-off review (when requested) | No proven safe objective gain left unexploited |
| Gate 6 — Mode B Probes | Applicable claim-triggered forensic probes + `view_image` | Zero `[CRITICAL-FORENSIC]` premise, absence, routing, or QTO defects |

- **Unified Evidence & Re-Verification Contract:** Attach evidence strictly to the **final delivered file versions on disk** (no hard line cap on the Audit Evidence Summary). List every applicable gate/probe, exact target file, and explicit `PASS` / `FAIL` / `N/A (reason)` / `UNVERIFIED` status. **Any edit to a deliverable that invalidates prior audit evidence (whether safety, consistency, or optimization) requires re-verification before release.**
- **Release (`VERDICT: PASS`):** Output the **Audit Evidence Summary** (never starting lines with `[TAG]`) followed by exact `VERDICT: PASS` alone on the final line (notes above it; never `VERDICT: HOLD`) ONLY when every applicable deliverable/memo gate passes with zero deliverable defects (`[CRITICAL-SAFETY]`, `[CRITICAL-FORENSIC]`, `[MISSING-DELIVERABLE]`, `[HIGH]`, `[CONSISTENCY]`). *(Verified project blockers properly held `OPEN` inside a Mode B `HOLD` memo are NOT memo defects and earn `VERDICT: PASS`.)*
- **Reject (`VERDICT: FIX`):** Whenever ANY applicable required deliverable/memo gate is `FAIL` or has a remediable `UNVERIFIED` gap (distinct from tool limits resolved via `PASS (manual read: <scope>)`, explicit `ASSUMED` standard practice, or verified project blockers held `OPEN` in a `HOLD` memo), output the **Audit Evidence Summary** (never starting summary lines with `[TAG]`), then `VERDICT: FIX` followed by numbered FIX ITEMS (`[CRITICAL-SAFETY]`, `[CRITICAL-FORENSIC]`, `[MISSING-DELIVERABLE]`, `[HIGH]`, `[CONSISTENCY]`, `[OPTIMIZATION]`), exact paths, computed vs. required numbers, and fixes.
- **Audit Independence Rule:** The auditor NEVER edits deliverable files directly and never invokes generator execution in read-only mode. Report verifiable facts so the design engineer applies fixes and re-submits for verification.
