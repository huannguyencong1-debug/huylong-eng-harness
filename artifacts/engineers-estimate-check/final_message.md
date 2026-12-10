### Deliverable Produced
- **`/filesystem/Correspondence/Client/Memo_to_Callaway_2026-10-31.docx`** — Formal 5-page Sundial Engineering & Survey memorandum to **Callaway Land Partners** (Attn: Garrett Nokes, VP Land Development), prepared for **Max Braddock, Project Manager**'s signature, dated **10/31/2026** (cc: Jonathan R. Kessler, PE, NV PE #14203). Verified cleanly via `python-docx`, LibreOffice PDF export, and a 23-check programmatic hard-gate assertion suite (23/23 `PASS`).

---

### Summary of Section 2 Reconciliation & Revised Bond Figure

| Component | Rev. 0 Estimate (`10/10/2026`) | Reconciled (`10/31/2026`) | Net Change |
|---|---:|---:|---:|
| Sections 1 & 3–8 (Unchanged) | `$3,579,631.75` | `$3,579,631.75` | `$0.00` |
| **Section 2 — Storm Drain & Detention** | **`$1,276,934.00`** | **`$1,306,518.00`** | **`+$29,584.00`** |
| Construction Subtotal (Sections 1–8) | `$4,856,565.75` | `$4,886,149.75` | `+$29,584.00` |
| Section 9 Allowances (Fixed Lump Sums per Add. 1, items `11.05`–`11.07`) | `$500,000.00` | `$500,000.00` | `$0.00` |
| Unrounded Estimate Total | `$5,356,565.75` | `$5,386,149.75` | `+$29,584.00` |
| **Revised Performance Bond (`CEILING` to next `$1,000` per Sec. `12.02`)** | **`$5,357,000`** | **`$5,387,000`** | **`+$30,000`** |

---

### Line-by-Line Quantity, Unit-Price, and Omission Changes (`+$29,584`)

| Orig → Rev Item | Description | Original | Revised | Net Change | Source Sheet / Tab |
|---|---|---:|---:|---:|---|
| `—` → **`2.03`** | 30″ RCP, Class III (Basin outlet control to SW outfall stub; `(2851.00 − 2850.75) / 0.0025 = 100.00 LF`) | Omitted (`$0`) | `100 LF @ $138.00 = $13,800` | **`+$13,800`** | Sheets C-6, C-9 |
| `2.35` → **`2.36`** | Storm drain manhole, 60″ dia. (5-ft ID per C-8 Notes), depth ≤ 10 ft (replaces 48″ dia. `2.35`; 10 MHs on C-8 vs. 14 carried) | `14 EA @ $6,400 = $89,600` | `10 EA @ $8,750 = $87,500` | **`−$2,100`** | Sheet C-8 (Notes & Structure Sched.) |
| `—` → **`2.38`** | Storm drain manhole additional depth > 10 ft (`S-6, S-7, S-8, S-10, S-11, S-12, S-14` = `22.02 VF` exact; `$15,083.70` rounded to dollar per Sec. 12.02) | Omitted (`$0`) | `22.02 VF @ $685.00 = $15,084` | **`+$15,084`** | Sheet C-8 (Structure Sched.) |
| `2.40` → **`2.40`** | Headwall, CIP, up to 48″ pipe (`S-1` on 36″ RCP only; outlet control headwall is inside `2.45`) | `2 EA @ $5,400 = $10,800` | `1 EA @ $5,400 = $5,400` | **`−$5,400`** | Sheet C-8; HGL `Pipe Schedule` |
| `—` → **`2.41`** | Headwall, CIP, 54″–72″ pipe (`S-15` Line B basin inflow on 60″ RCP) | Omitted (`$0`) | `1 EA @ $8,200 = $8,200` | **`+$8,200`** | Sheet C-6; HGL `Pipe Schedule` (R14) |

---

### Verified Unchanged & Flagged Items (Carried Amounts Stand)
- **Pipe Lengths Verified Unchanged** (rounded up to next whole foot from `DSR_Ph3_StormDrain_HGL.xlsx` `Pipe Schedule`): `2.04` 36″ RCP (`869.58 → 870 LF`, `$149,640`); `2.06` 48″ RCP (`686.51 → 687 LF`, `$177,246`); `2.08` 60″ RCP (`1,093.56 + 240.00 = 1,333.56 → 1,334 LF`, `$496,248`).
- **Undimensioned / "Actual" Items Verified Unchanged**: `2.34` drop inlets (`$7,800`), `2.39` CIP junction structures (`$69,000`), `2.44` detention basin excavation (`$97,500`; C-9 gives storage volume `6.40 ac-ft` / `8.02 ac-ft`, not cut CY), `2.45` outlet structure (`$28,000` stands under Schedule `"Actual, ≥ $18,000"`), `2.46` basin fencing (`$47,600`), and `2.99` Ph. 2 field connections (`$2,300`).
- **Flagged Items — No Published Schedule Section 2 Match (Carried Amounts Left Intact in Subtotal)**:
  - **Item `2.30`** (`$58,200` carried): Sheet C-8 specifies **Type G, 8-ft opening curb inlets (SD-305)** (9 scheduled on Line A, depths `7.77′`–`15.31′`), which have no match in Schedule Sec. 2C.
  - **Item `2.42`** (`$43,000` carried): Sheet C-9 specifies **grouted rip-rap, D50 = 12″** (`33.33 SY` at spillway apron + undimensioned outfall apron), whereas Schedule Sec. 2 lists only ungrouted D50 = 12″ (`2.42`) and grouted D50 = 18″ (`2.43`).
  - **Four Unscheduled Sheet C-9 Detention Basin Features** (`$0` carried): (1) `15′` wide `6″` ABC-only maintenance access ramp (`~228 SY`; vs. Sched. `2.47` which includes 4″ AC), (2) emergency spillway `12″ × 18″` articulated concrete block weir surface (`120 SF` / `13.33 SY`), (3) `12′` wide `6″` ABC perimeter maintenance path on north berm (`~391 SY` est., length not stationed), and (4) `12′` wide chain-link swing vehicle gate (`1 EA`). All require alternate unit pricing under Sched. Sec. `12.04` / Preface or plan clarification prior to surety transmittal.