All four Round 1 consistency defects in `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx` have been corrected and verified on disk:

1. **Source Line-Number Citations Corrected**:
   - **Section 3.1**: Updated initial transient clearance citation from `line 125` to **`three_grid_study_outputs.txt, line 120`**.
   - **Section 4.1**: Updated non-comparability warning span from `lines 1089–1095` to **`log.snappyHexMesh_20251009.txt lines 1089–1098`**.
   - **Section 4.2**: Updated deferred Pope resolved-TKE citation from `line 1104` to **`log.snappyHexMesh_20251009.txt lines 1106–1107`**.
2. **Unit-Bearing Values Restored (`CFDME_Units_SOP_rev2.pdf` §1)**:
   - **Section 2** (Setup Compliance Audit table, `Time-Step Control` row): Updated `deltaT 0.01` to **`deltaT 0.01 s (pseudo-step)`**.
   - **Section 5.4** (Attempt 3 Consumption table): Updated `exited at forced endTime = 800 without convergence` to **`exited at forced endTime = 800 iterations without convergence`**.
3. **Time-Step Arithmetic Reconciled**:
   - **Section 5.3**: Updated `~14,132 time steps for 31.10 s` to **`~14,136 time steps for 31.10 s`** (`31.10 s / 0.0022 s = 14,136.4`).
4. **Single-Line Footer Layout Fixed**:
   - Adjusted footer typography to `6.8 pt` with a right-aligned tab stop at `7.00 in`; LibreOffice PDF re-export confirms the filename, verbatim stamp boundary, and `Page X of 8` render cleanly on a single non-overlapping line (`y_height = 8.4 pt`) across all 8 pages.

**Verification Results**: Re-running `/tmp/work/verify_deliverable.py` (45/45 `PASS`) and `/tmp/work/check_audit_fixes.py` (11/11 `PASS`) confirmed all hard gates and Round 1 fixes pass cleanly on `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx` (`213 KB`, 8 pages).