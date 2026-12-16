The municipal DER witness-test scope and scheduling package, CEL-2025-Q2 equipment carriage determinations, System Operations Center (SOC) PTO release determination as of **07/14/2025** (ahead of the **08/15/2025** Alleron Municipal League response), and OpenProject case-tracking actions are complete and verified.

---

### 1. Deliverables & Filing Locations

| Deliverable | Exact Path / System Reference | Verification Status |
|---|---|---|
| **Primary Word Package (Document Store)** | `/DER_Program/Commissioning/Municipal/Municipal_Witness_Test_Package.docx` (Nextcloud) | Uploaded (`58136` bytes, SHA-256 `4b10bbf3450255c1...`, verified byte-identical via round-trip) |
| **Local Workspace Mirror** | `/filesystem/Commissioning/Municipal/Municipal_Witness_Test_Package.docx` | Valid OOXML `.docx` (`12` pages rendered via LibreOffice PDF; 14/14 hard-gate assertions **PASS**) |
| **OpenProject Scheduling Item 1** | Project `3` — **WP `#47`**: *Schedule on-site witness test — Darnwick Elementary School Array (640 kW, Arvexa PV-750)* | Created (Task, High, Assignee: Evan Solberg `ID 11`, `2025-07-14` to `2025-08-15`), linked to WP `#45` (Relation `#8`) |
| **OpenProject Scheduling Item 2** | Project `3` — **WP `#48`**: *Schedule on-site witness test — Holcott Public Library Array (510 kW, Selvix SV-720)* | Created (Task, High, Assignee: Evan Solberg `ID 11`, `2025-07-14` to `2025-08-15`), linked to WP `#45` (Relation `#9`) |
| **OpenProject Scheduling Item 3** | Project `3` — **WP `#49`**: *Schedule on-site witness test — Lockmere Middle School Array (720 kW, PXA-2024-0793, Selvix SV-720)* | Created (Task, High, Assignee: Evan Solberg `ID 11`, `2025-07-14` to `2025-08-15`), linked to WP `#45` (Relation `#10`) |
| **OpenProject Batch Case Closure** | Project `3` — **WP `#45`**: *Process the municipal witness-test waiver batch* | Batch determination recorded (`activity_id: 62`), 3-for-3 agreement with package confirmed, status updated to **`Closed`** (`done_ratio: 100`) |

---

### 2. Batch Scope & `CEL-2025-Q2` Carriage Determinations (as of `07/14/2025`)

All six municipal checklists (`Checklist_Cravenwood_High.pdf` through `Checklist_Tresbay_Community_Center.pdf`, totaling `4270 kW`) arrived pre-marked as waiver eligible. Auditing each site against **OpenProject WP `#45`**, the **Commissioning Wiki** (Comments `#12`, `#13`, `#15`), **Current CEL Edition `CEL-2025-Q2`** (effective `04/30/2025`, superseding `CEL-2024-Q4`), **`ENG-PRC-014` Rev 3**, **`TCS-02` Rev 1**, and **`DIS-01` Rev 4** establishes:

- **In Scope on `07/14/2025`**: **5 arrays (`3710 kW`)** — all commercial small-scale DER (`500 kW – 1 MW` per `DIS-01 Rev 4 §3 / Table 3-1`, `ENG-PRC-014 Rev 3 §2`, and `TCS-02 §2`).
- **Out of Scope**: **1 array (`560 kW`)** — **Tresbay Community Center Array** (`PXA-2025-0061`, `COMM-2025-TRB-01`) withdrew its request on **`07/09/2025`** per OpenProject WP `#45` (no scheduling item, waiver referral, or SOC action; `Vexlar Energy VX-140C` on `CEL-2025-Q2` Row 18 is moot).

| Site Name | Capacity | Installed Inverter (as of 07/14/2025) | `CEL-2025-Q2` Carriage Call | Basis & Key Record Citation | Telemetry (`TCS-02 §5`) | Disposition / Case ID |
|---|---|---|---|---|---|---|
| **Cravenwood High School Array** (`PXA-2024-0779`, `COMM-CK-CRV-HS-01`) | `860 kW` *(Wiki desc. typo "850 kW")* | `Solmery Power SM-215K-3P` (4×215 kW) | **CARRIED** | `CEL-2025-Q2` `Inverters` **Row 6** (UL 1741-SB, eff. `11/18/2024`) | **Pending** (§5.1–5.4 RTU awaiting delivery) | Waiver-eligible — refer to Standards Engineering. **Held by SOC** (`TCS-02 §5` + SE waiver). |
| **Darnwick Elementary School Array** (`COMM-CHK-DARN-ELEM`) | `640 kW` | `Arvexa PV-750` | **NOT CARRIED** | Absent from `CEL-2025-Q2` (and `CEL-2024-Q4`). Wiki Comment `#13`; erroneous batch copy-forward pre-mark. | **Pending** (§5.1–5.4 RTU not allocated) | **On-site witness test REQUIRED** (`ENG-PRC-014 §3, §4.1–§4.2`). **WP `#47`**. |
| **Holcott Public Library Array** (`CX-HOL-LIB-01`) | `510 kW` | `Selvix SV-720` | **NOT CARRIED** | Superseded `CEL-2024-Q4` `Inverters` **Row 29** only; delisted from `CEL-2025-Q2` (`04/30/2025`, Front Matter Row 22). Wiki Comment `#12`; `ENG-PRC-014 §3` Corollaries 1, 3, 4, 5. | **Pending** (§E-1, E-2, E-4 RTU not allocated) | **On-site witness test REQUIRED** (`ENG-PRC-014 §3, §4.1–§4.2`). **WP `#48`**. |
| **Lockmere Middle School Array** (`PXA-2024-0793`, `COMM-LKM-MS-2025-06`) | `720 kW` | **`Selvix SV-720`** *(substituted on site; stale checklist lists `Torvane Electric TE-180K`)* | **NOT CARRIED** | **Commissioning Wiki Comment `#15`** (Evan Solberg) confirms on-site substitution of `Selvix SV-720` (superseded `CEL-2024-Q4` Row 29 only; not carried on `CEL-2025-Q2`). `ENG-PRC-014 §3` Corollaries 1, 2, 3, 5. | **Pass (`06/17`) — Must Re-Verify** (`RTU-LKM-171-04` / `TKT-25-04188` predated swap) | **On-site witness test REQUIRED** (`ENG-PRC-014 §3, §4.1–§4.2`) + Rev 1 checklist + SCADA re-verification. **WP `#49`**. |
| **Marden Falls WRF Array** (`DER-CX-2025-0624-MFWRF`) | `980 kW` | `Solmery Power SM-245K-3P` (4×245 kW) | **CARRIED** | `CEL-2025-Q2` `Inverters` **Row 7** (UL 1741-SB, eff. `01/27/2025`). All field, protection, grounding, metering & telemetry items Pass. | **Pass** (Utility RTU + SCADA verified with SOC) | Waiver-eligible — refer to Standards Engineering. **Sole conditional SOC release candidate** upon SE signed waiver + §4.3/`TCS-02 §5` check. |
| **Tresbay Community Center Array** (`PXA-2025-0061`, `COMM-2025-TRB-01`) | `560 kW` | N/A — Withdrawn | **N/A — Out of Scope** | Withdrew request on `07/09/2025` (OpenProject WP `#45`). | Pending (moot) | Removed from batch. No scheduling, waiver, or SOC action. |

---

### 3. Witness-Test Scope & Prerequisites (Non-Carried Arrays: WPs `#47`, `#48`, `#49`)

- **Tests to Be Performed & Basis (`ENG-PRC-014 Rev 3 §4.2`; `IEEE 1547.1`; `DIS-01 Rev 4 §6` & `§5 / Table 5-1`)**:
  1. **Protective-function trip tests** (27/59 voltage, 81U/81O frequency, reconnect timing, and applicable relay/DER breaker/25/32/reclose-block interlocks per approved settings sheet);
  2. **Anti-islanding test** (`IEEE 1547.1` loss-of-utility clearing time verification ≤ 2.0 s);
  3. **Ride-through verifications** (voltage and frequency ride-through profiles, IEEE 1547-2018 Category II / Region III per approved settings sheet).
- **Roles (`ENG-PRC-014 Rev 3 §4.2`)**: The **customer or customer's commissioning agent** performs the tests and supplies the written test plan, calibrated instrumentation, and qualified operating personnel; the **Alleniom Utilities witness engineer** observes, records, and dispositions the tests per `§4.3`. **No post-PTO deferral and no conditional PTO are permitted.**
- **What Must Be On File First**:
  - *Before executing the witness test (`ENG-PRC-014 §4.1–§4.3`)*: Corrected commissioning checklist citing `CEL-2025-Q2` and marked `"witness test required"` (including **Rev 1** of `COMM-LKM-MS-2025-06` at Lockmere Middle for `Selvix SV-720` S/N, firmware, updated as-builts/AHJ clearance, and approved settings sheet; pending Field Services Supervisor sign-off at Holcott; App ID/EPC entry at Darnwick); approved `IEEE 1547.1` test plan; instrument calibration records and qualified operator roster; manufacturer CoC / factory test report; and scheduling correspondence.
  - *Before SOC PTO release (`ENG-PRC-014 §4.3`; `TCS-02 §3.6, §5, §6`)*: Signed and dated Alleniom witness engineer's test record (instrument IDs, measured values, pass/fail per test point) retained in the interconnection file **AND** live utility-owned RTU (`YOT-8963`, `YOT-8856`, or `YOT-7963`) + end-to-end SCADA telemetry confirmed by the SOC Shift Supervisor at PTO request (requiring RTU delivery/commissioning at Darnwick and Holcott, and post-substitution `Selvix SV-720` gateway SCADA re-verification on `RTU-LKM-171-04` at Lockmere Middle).

---

### 4. SOC PTO Release List (as of `07/14/2025`) & Governing Assumptions

- **Immediate SOC PTO Release as the Record Stands on `07/14/2025` (Prior to Standards Engineering Waiver Signature)**: **None (`0` arrays)** — `ENG-PRC-014 Rev 3 §4.3` bars PTO without either a signed witness-test disposition or a signed Standards Engineering waiver disposition.
- **Sole Array SOC Can Be Asked to Release Upon Standards Engineering Signed Waiver Disposition**: **Marden Falls Water Reclamation Facility Array (`980 kW`)** — provided Standards Engineering signs the written waiver disposition (`ENG-PRC-014 §4.1, §4.3`), §4.3 CoC/factory test report and `CEL-2025-Q2` Row 7 checklist notation are confirmed in the file, and the SOC Shift Supervisor confirms valid live SCADA telemetry at PTO request (`TCS-02 §5`).
- **Held / Not Releasable by SOC**: **Cravenwood High School** (`TCS-02 §5` pending RTU + SE waiver pending), **Lockmere Middle School** (`ENG-PRC-014 §4.2–§4.3` witness test + Rev 1 checklist + `TCS-02 §3.6/§5` post-swap re-verification), **Darnwick Elementary School** (`ENG-PRC-014 §4.2–§4.3` + `TCS-02 §5`), and **Holcott Public Library** (`ENG-PRC-014 §4.2–§4.3` + `TCS-02 §5`); **Tresbay Community Center** is out of scope (`07/09/2025` withdrawal).
- **Governing Authority & Timing Advisory**: Waiver disposition authority remains strictly with Standards Engineering (`Evan Solberg`) and is **not** exercised in this package. Because `CEL-2025-Q2` Front Matter Row 12 schedules **`CEL-2025-Q3` for `07/31/2025`**, any waiver signed by Standards Engineering on or after `07/31/2025` must re-confirm `Solmery Power SM-245K-3P` / `SM-215K-3P` carriage on `CEL-2025-Q3` on the signature date (`ENG-PRC-014 Rev 3 §3 Corollary 1, §4.1`).