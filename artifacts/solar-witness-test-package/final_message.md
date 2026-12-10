The municipal witness-test scope, scheduling package, and System Operations Center (SOC) release determination as of **07/14/2025** (ahead of the **08/15/2025** Alleron Municipal League response and **09/10/2025** APUC briefing) are complete, verified, and filed.

### 1. Deliverables & Filing Verification
- **Primary Document Deliverable (Nextcloud Document Store)**:
  - **Path**: `/DER_Program/Commissioning/Municipal/Municipal_Witness_Test_Package.docx`
  - **Integrity**: Valid OOXML `.docx` (`54,835` bytes, 12 rendered pages), verified via verbatim binary round-trip download and `python-docx` / LibreOffice PDF inspection.
- **OpenProject Case Tracking (Project 3 — `DER Program Backlog Review`)**:
  - **WP #47** (linked to WP #45 via Relation #8): *Schedule on-site witness test — Darnwick Elementary School Array (`Arvexa PV-750`)* — Assigned to Evan Solberg, High Priority, Due `2025-08-15`.
  - **WP #48** (linked to WP #45 via Relation #9): *Schedule on-site witness test — Holcott Public Library Array (`Selvix SV-720`)* — Assigned to Evan Solberg, High Priority, Due `2025-08-15`.
  - **WP #49** (linked to WP #45 via Relation #10): *Schedule on-site witness test — Lockmere Middle School Array (`Selvix SV-720`, on-site substitution)* — Assigned to Evan Solberg, High Priority, Due `2025-08-15`.
  - **WP #45** (*Process the municipal witness-test waiver batch*): Full six-array batch determination, CEL carriage calls, SOC release list, linked scheduling WP IDs (`#47`, `#48`, `#49`), and Nextcloud filing path recorded in Activity `#62`; case **Closed** (`status: Closed`, `done_ratio: 100`) after confirming exact 1-to-1 agreement between the 3 non-carried arrays in `Municipal_Witness_Test_Package.docx` and the 3 scheduling items in OpenProject.

---

### 2. Summary of Batch Determinations (As of 07/14/2025)
Governing standards: `ENG-PRC-014 Rev 3` (eff. `04/30/2025`), `CEL-2025-Q2` (published `04/30/2025`, superseding `CEL-2024-Q4`), `DIS-01 Rev 4` (eff. `03/01/2024`), `TCS-02 Rev 1` (`§5`, eff. `06/01/2021`), `IEEE 1547-2018`, and `IEEE 1547.1`.

| Array | Nameplate | Scope (07/14/2025) | Actually Installed Inverter | `CEL-2025-Q2` Carriage Call & Basis | Disposition / OP WP | RTU (`TCS-02 §5`) / SOC Posture |
|---|---|---|---|---|---|---|
| **Cravenwood High School** (`COMM-CK-CRV-HS-01`, `PXA-2024-0779`, `ALN-137`) | 860 kW *(wiki desc: 850 kW)* | **IN SCOPE** | `Solmery Power SM-215K-3P` | **CARRIED** — `CEL-2025-Q2` Inverters Row 6 (UL 1741-SB, eff. `11/18/2024`) | Waiver eligible *(disposition reserved to Standards Eng.)* | **Pending** (Sec. 5.1–5.4) — **DO NOT RELEASE** |
| **Darnwick Elementary School** (`COMM-CHK-DARN-ELEM`) | 640 kW | **IN SCOPE** | `Arvexa PV-750` | **NOT CARRIED** — Absent from `CEL-2025-Q2` (and `CEL-2024-Q4`); batch copy-forward invalid; Wiki Comment #13 | **WITNESS TEST REQUIRED** (**WP #47**) | **Pending** (Sec. 5.1–5.4) — **DO NOT RELEASE** |
| **Holcott Public Library** (`CX-HOL-LIB-01`) | 510 kW | **IN SCOPE** | `Selvix SV-720` | **NOT CARRIED** — Superseded `CEL-2024-Q4` Row 29 only; removed `04/30/2025`; Footnote 1 invalid (`ENG-PRC-014 §3` Cor. 1,3,4,5); Wiki Comment #12 | **WITNESS TEST REQUIRED** (**WP #48**) | **Pending** (Sec. E-1, E-2, E-4) — **DO NOT RELEASE** |
| **Lockmere Middle School** (`COMM-LKM-MS-2025-06`, `PXA-2024-0793`, `ALN-152`) | 720 kW | **IN SCOPE** | **`Selvix SV-720`** *(substituted on site per Wiki Comment #15; checklist says 4× `Torvane TE-180K`)* | **NOT CARRIED** — Physical equipment governs (`DIS-01 §3.3`, `ENG-PRC-014 §3` Cor. 2); `Selvix SV-720` removed from `CEL-2025-Q2` | **WITNESS TEST REQUIRED** (**WP #49**) + checklist rev & `DIS-01 §7` ISA change order | **Pass — Live** (`RTU-LKM-171-04`, `TKT-25-04188`; re-verify gateway) — **DO NOT RELEASE** |
| **Marden Falls WRF** (`DER-CX-2025-0624-MFWRF`) | 980 kW | **IN SCOPE** | `Solmery Power SM-245K-3P` (4×245 kW) | **CARRIED** — `CEL-2025-Q2` Inverters Row 7 (UL 1741-SB, eff. `01/27/2025`) | Waiver eligible *(disposition reserved to Standards Eng.)* | **Pass — Live** (`TCS-02 §5`) — **HOLD PENDING SE WAIVER SIGNATURE (Sole post-waiver release candidate)** |
| **Tresbay Community Center** (`COMM-2025-TRB-01`, `PXA-2025-0061`, `ALN-176`) | 560 kW | **OUT OF SCOPE** *(Withdrawn `07/09/2025`)* | `Vexlar Energy VX-140C` *(info only)* | **N/A — WITHDRAWN** (OpenProject WP #45) | Out of scope / No action | Pending (info only) — **OUT OF SCOPE** |

---

### 3. SOC Release List (As of 07/14/2025) & Hard-Gate Compliance
- **Immediate SOC Release List on 07/14/2025**: **None (`0` arrays)**.
- **Sole Immediate Release Candidate Upon Standards Engineering Signature**: **Marden Falls Water Reclamation Facility Array (`980 kW`)** — the only in-scope array that is both carried on `CEL-2025-Q2` (Row 7) and verified live on utility-owned RTU/SCADA telemetry (`TCS-02 §5` Pass). It awaits only Standards Engineering's signed written waiver disposition under `ENG-PRC-014 Rev 3 §4.3` (and confirmation of manufacturer conformance documentation on file).
- **Hard-Gate Verification**: All automated assertions in `/tmp/work/verify_gates.py` passed (`G = 1`), confirming binary round-trip integrity, exact standard/row citations, strict preservation of Standards Engineering's sole waiver authority, no post-PTO deferral or conditional PTO, and exact 1-to-1 reconciliation across the Word package and OpenProject prior to closing WP #45.