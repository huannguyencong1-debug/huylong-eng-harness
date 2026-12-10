### Deliverables Completed

One formal client memorandum to **Callaway Land Partners** (Attn: Garrett Nokes, VP Land Development; dated **October 31, 2026**; prepared for signature by **Max Braddock, Project Manager**, with Principal-in-Charge concurrence by **Jonathan R. Kessler, PE**, NV PE #14203, Sundial Engineering & Survey, NV COA #C-3874) has been generated in both editable Word and print-ready PDF formats under `output/`:

* `output/DSR_Ph3_Landscape_Resubmittal_Memo_10312026.docx` (native Word `.docx`, 9 tables including all 5 engineering audit/action tables, letterhead, callout box, and signature block)
* `output/DSR_Ph3_Landscape_Resubmittal_Memo_10312026.pdf` (clean PDF rendered via LibreOffice Writer and verified page-by-page)

All programmatic hard-gate and deliverable integrity checks passed (**45/45 PASS, 0 FAIL** via `/tmp/work/compute_and_verify.py` and `/tmp/work/assert_deliverables.py`).

---

### Executive Answer & Key Engineering Findings

1. **Direct Answer — Can Sundial Commit to 11/30/2026 on an L-4 Redline Alone? NO.**
   * Treating Comment L-4 (and L-2) as a "clerical redline" against Sheets L-1–L-4 will not yield an approvable package, and a **11/30/2026** resubmittal cannot mathematically achieve the **12/18/2026** target recordation or safely clear the true **12/23/2026** statutory NRS 278.360 deadline.

2. **Comment L-4 Street Frontage Tree Audit (Locked Piecewise — Table 1)**:
   * Under Clark County Code Title 30 `sec. 30.64.030(k)` (1 medium-canopy tree per 20 lf), total dedicated HOA street frontage of **4,160 lf** requires **208 trees** vs. **58 shown** (**+150 trees**, raising total project trees from 74 to 224):
     * **Windmill Ln.** (south boundary / north ROW strip): `2,560 lf` → `128 req` vs. `34 shown` (**+94**, current `75.3 ft/tree`)
     * **Interior Collector** (both sides): `1,180 lf` → `59 req` vs. `16 shown` (**+43**, current `73.8 ft/tree`)
     * **Rainbow Blvd.** (entry frontage, east side): `420 lf` → `21 req` vs. `8 shown` (**+13**, current `52.5 ft/tree`)
   * Existing spacing varies by `1.434× > 1.10`, requiring segment-by-segment redesign plus a **30% 15-year Shade Coverage Exhibit** (`CP-PW-GM-2025-04`), sight-visibility checks (Cond. 6 / `sec. 30.52.025`), utility-easement checks (L-1 Note 12), Detail 6 24-in root barriers, L-1 PLA seal, L-5 curb setbacks, L-6 plant-schedule reconciliation, and cleanup of internal naming discrepancies (`Parcel A` vs. civil `Parcel D`; Windmill Ln. `"north frontage"` vs. `"south frontage"`).

3. **L-2 / L-3 Functional Turf Classification, Counsel Rebuttal & SNWA Water Budget (Table 2)**:
   * Vogel & Marsh LLP's 10/20/2026 R-2 zoning exemption position is directly contradicted by SNWA Compliance Bulletin `WRC-2024-07` Sections 1–2 (*lot-based, not project-based* — HOA common-area park parcels are expressly subject to AB 356), TM Condition 20 (no vesting), Title 30 `sec. 30.64.030(j)` / `30.64.050` (non-waivable), and LVVWD Will-Serve Condition 6. Following Callaway's July 2026 VE cut of playground equipment, Parcel A has **0 sf** of qualifying functional turf.
   * **Annual Irrigation Demand Comparison (SNWA rates: 5.5 ft/yr turf, 1.0 ft/yr drip, 2,000 gal/tree/yr)**:
     * *Baseline (08/21/2026)*: **3.28 ac-ft/yr** (3.287 exact) — Noncompliant (L-2/L-4).
     * *Scenario A (L-4 trees only, keeping 18,400 sf passive turf)*: **4.20 ac-ft/yr** (4.208 exact, **+28.0%**) — **Noncompliant** (fails L-2/L-3 & AB 356).
     * *Scenario B (L-4 + full conversion of 18,400 sf turf to drip)*: **2.30 ac-ft/yr** (2.307 exact, **-29.8%**) — Compliant, but highest Condition 14 TAB hearing & homeowner pushback risk.
     * *Scenario C (Recommended — L-4 + Phase 1/2 parity: 4,200 sf functional playground turf with installed slides/swings/climbing structures + 14,200 sf drip [C1] or 11,800 sf drip + 2,400 sf wood fiber [C2])*: **2.74 ac-ft/yr** (`-16.6%`) / **2.68 ac-ft/yr** (`-18.3%`) — **Compliant**, preserves 2022-approved park character to minimize Condition 14 TAB risk, and defuses HOA/homeowner opposition ahead of the 11/18/2026 Enterprise TAB meeting.

4. **Engineer's Estimate, Performance Bond & Cost Impacts (Table 3)**:
   * Adding +150 24" box trees (`+$72,750` @ `$485/EA`, Item 7.09) + 150 point-source drip emitter assemblies (`+$1,875` @ `$12.50/EA`, Item 7.42) adds **+$74,625** minimum to Section 6 (`$389,340` → `$463,965`), raising the Performance Bond from **$5,357,000** to **$5,432,000** (**+$75,000** rounded up to the next `$1,000` per Sched. Sec. 12.02, excluding unitemized Detail 6 root barriers). Converting nonfunctional turf now avoids an estimated **$52,440** post-build HOA retrofit liability (`$2.85/sf` per Sagebrook's 10/17/2026 letter).

5. **Statutory Clock, Review Turnaround & Non-Landscape Critical-Path Blockers (Tables 4 & 5)**:
   * **True NRS 278.360 Deadline = 12/23/2026** (2 years from the 12/23/2024 recordation of Phases 1 & 2, `NFM-24-0118`, Book 175, Page 60 — correcting both Hallenbeck's 03/14/2026 and Petrosyan's 03/14/2028 emails).
   * **20-Business-Day Turnaround Math**: Submitting on **11/30/2026** completes 2nd-round CCPW review on **12/29/2026** (excluding 12/25/2026) — past both 12/18 and 12/23. Technical approval by 12/11 (for 12/18 recordation) requires resubmittal by **11/10/2026** (or **11/16/2026** at the absolute latest to reach 12/23).
   * **Enterprise TAB Cutoff**: The 21-day cutoff for the **11/18/2026** TAB meeting was **10/28/2026** (already missed); the next meeting is **12/16/2026** (cutoff **11/25/2026**), too late for Planning Commission action before 12/23/2026.
   * **Five Independent Non-Landscape Tracker Blockers**: (1) **Expired** CCWRD Sewer Capacity Confirmation (`CCWRD-SCC-2025-1187`, expired **09/30/2026** — U-2 / Cond. 22); (2) **Temporary** CCFD Ph 2 Secondary Access (`FPB-2023-0417`) relinquished at Ph 3 buildout (F-1/F-2/F-4 / Cond. 11); (3) **Omitted 20-ft recorded private dry utility easement** along the north boundary (Inst. `20241223-0004421`, Title Report `SBT-2026-04188` Special Exception 4(b) — U-1/U-5/M-2/M-4/A-1); (4) **Terminated** NDEP NVR100000 coverage (`NDEP-NOT-2025-0442` on 03/24/2025 — G-8 / Cond. 10); and (5) open drainage/storm drain items (G-3–G-6) and Callaway authorized signatory confirmation (M-5).

---

### Governing Assumptions
* Business-day calendar counts observe 2026 Clark County holidays (Veterans Day 11/11, Thanksgiving 11/26, Nevada Family Day 11/27, Christmas Day 12/25).
* Cost and bonding deltas use the Clark County Uniform Unit Cost Schedule (effective 01/01/2026) and the agreed lump-sum Section 9 allowances (`$500,000`) from the sealed 10/10/2026 Engineer's Estimate; Detail 6 root barriers, playground equipment, and any civil realignment adjustments are flagged as additional items to be finalized once Path 1 and Storm Drain Line A realignment are confirmed.