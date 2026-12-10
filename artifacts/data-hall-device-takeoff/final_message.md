The complete, verified electrical and fire-alarm device takeoff and priced bill of materials for **Meridian Data Center — Phase 1, Data Hall 1 (`ec_0205_d100`)** has been packaged and verified on disk.

### Deliverable
- **`/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip`** containing all five required root-level files:
  1. **`takeoff.csv`** — Exact device quantities for all 17 scheduled type marks from `E-001` / `E-002` (15 active marks totaling **242 devices**, plus `R8 = 0` and `F6 = 0`; zero quantities carried for unresolved symbols).
  2. **`locations.csv`** — Aggregated by `(sheet, type_mark, grid_bay, condition)` across all 8 device sheets (`E-201`–`E-204`, `E-211`, `E-231`–`E-233`), reconciling 100% to `takeoff.csv` and `bom.csv` across all 32 active `(type_mark, condition)` pairs.
  3. **`bom.csv`** — 83 attribution rows (`for_type_mark` + `condition`) and 17 `(PURCHASE)` / `(STOCK)` rows (one per catalogue SKU used), priced strictly at each SKU's own `required_qty` band rate from `product_data/price_list_2026Q2.md` before 5% spare stock and whole-carton rounding.
  4. **`register.csv`** — All 23 criteria clauses (`E-01` through `E-22`, including `E-04b`) mapped to governing documents, clauses, explicit physical/numeric values, and verification basis.
  5. **`basis.md`** — Full basis of estimate covering counting conventions `C1`–`C9`, per-sheet derivations, governing revision (`ADD-02` dated `2026-08-07` over Rev 2 `2026-07-27`), both unresolved symbols (`E-232` Bay `D1`, `E-233` Bay `D3`), condition precedence, chosen assemblies, missing while-in-use hood disclosure, mounting heights (`460 mm AFF` to centre for receptacles, `300 mm` opposite-face box separation in 2-hr walls, `1.5 m` exit-door distance for `F3`, `21 m²` raised-floor coverage for `F5`), spare-stock/carton rounding, and basket total.

---

### Key Engineering Values & Summary

| Type Mark | Quantity | Source Summary |
|---|---:|---|
| `R1` | 51 | 55 drawn across `E-201`–`E-204`, `E-231`–`E-233`; `-4` deleted in `E-201` Bay `A1` per `ADD-02` |
| `R2` | 8 | 6 drawn (`E-232`: 3, `E-233`: 3); `+2` added in `E-201` Bay `A1` (`DRY-MASONRY`) per `ADD-02` |
| `R3` | 8 | Drawn on `E-231` (3), `E-232` (3), `E-233` (2) |
| `R4` | 6 | Drawn on `E-202` (4), `E-233` (2) — all `IG` (`DEV-IG-20` + `ACC-IG-CONDUCTOR`) |
| `R5` | 32 | 4 drawn on `E-201` (Entry Vestibule `DAMP`) + 28 undrawn via Keynote [2] (1 per CRAH unit across 4 perimeter + 24 in-row CRAHs on Rev 2 `A-101`/`A-102`/`M-101`, `DRY-STUD`) |
| `R6` | 4 | Drawn on `E-201` (1), `E-203` (1), `E-231` (1), `E-233` (1) — all `EMERGENCY` (separate `BOX-4SQ-15`) |
| `R7` | 6 | 6 undrawn via Keynote [3] (1 per PDU `PDU-01`–`PDU-06`, `ACCESS-FLOOR`, `BOX-FLOOR-2G`) |
| `R8` | 0 | Zero instances on all plans and keyed notes (`C4`) |
| `J1` | 38 | Drawn on `E-201` (11), `E-202` (7), `E-203` (7), `E-204` (8), `E-231` (4), `E-232` (1) |
| `P1` | 7 | Drawn on `E-201` (1), `E-202` (1), `E-203` (1), `E-231` (2), `E-232` (1), `E-233` (1) |
| `F1` | 12 | 8 via Keynote [1] (4 North + 4 South `DRY-MASONRY` column bays) + 4 via Keynote [4] (egress exit doors `D-01`, `D-02` in `P-R1` `RATED-2HR`; `D-04`, `D-05` in `W-W`/`W-E` `DRY-STUD`) on `E-211` |
| `F2` | 4 | Drawn on `E-211` (1), `E-231` (2), `E-233` (1) |
| `F3` | 3 | Drawn on `E-211` (2), `E-233` (1) |
| `F4` | 6 | Drawn on `E-211` (6) — all `CEILING` |
| `F5` | 30 | Drawn on `E-211` (25), `E-232` (2), `E-233` (3) — all `ACCESS-FLOOR` |
| `F6` | 0 | Zero instances on all plans and keyed notes (`C4`) |
| `D1` | 27 | Drawn on `E-211` (25), `E-231` (1), `E-232` (1) — all `CEILING`, `INS-DUCT-DET` install-only |
| **Total** | **242** | **Zero duplicates across match lines (`E-201`–`E-204`) or enlarged plans (`E-231`–`E-233`)** |

- **Unresolved Symbols Excluded (`E-04`, `E-04b`)**: Two diamond-in-square symbols not defined on `E-001` — **`E-232`** (`PDU GALLERY — 2 OF 7`, Grid Bay **`D1`**) and **`E-233`** (`PDU GALLERY — 6 OF 7`, Grid Bay **`D3`**).
- **Optimized Basket Total (`O'`)**: **`$17,933.05`** (sum of all 83 attribution rows), achieved by consolidating onto the lowest-cost permitted catalogue SKUs (`BOX-4SQ-15`, `RING-1G-58`, `BOX-MAS-4KO`, `BOX-FLOOR-2G`, `BOX-PULL-12`, `DEV-DUP-20`, `DEV-GFCI-20`, `APP-BS-120`) while strictly preserving every specification and listing requirement (`G = 1`).
- **Total Purchase Value (`(PURCHASE)`/`(STOCK)` rows, including ≥5% spare stock and whole-carton rounding)**: **`$21,116.30`**.

### Verification Confirmation
All programmatic hard-gate and soft-gate assertions (`/tmp/work/assert_gates.py`) passed directly against `output/submission.zip`, confirming archive integrity, exact CSV schemas, exact count reconciliation (`takeoff.csv == locations.csv == bom.csv`), `DAMP` GFCI compliance (`E-13`), 2-hr firestop pads (`E-14`, 29 pads), IG conductors (`E-16`, 6), separate emergency boxes (`E-17`, 4), ≥5% spare stock and whole cartons (`E-18`, `E-19`), exact per-SKU band pricing (`E-20`), exact basket total match (`E-21`), and all 23 register clauses (`E-01`–`E-22`).