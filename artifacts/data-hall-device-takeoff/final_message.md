The requested citation fixes in `register.csv` have been applied and `/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip` has been re-packaged and re-verified.

### Changes Applied (`register.csv` only)
1. **Row `E-18` (`clause`):** Updated `project/OPR.md` reference from `Section 3 Spare Stock / Clause E-18` to **`Section 4 Spare Stock / Clause E-18`** (matching `## 4. Spare stock` in `project/OPR.md`).
2. **Row `E-12` (`clause`):** Updated `spec/26_05_33_raceways_and_boxes.md` reference from `Sections 2.2-2.8 & 3.2` to **`Sections 2.2-2.9 & 3.2`** (covering §2.9 `BOXES FOR DETECTORS` for `F4`/`F5`).
3. **Row `E-07` (`how_satisfied`):** Rephrased `(net -4 R1 +2 R2)` to **`(4 R1 deleted and 2 R2 added)`** to eliminate any fused minus sign in register prose.

### Verification Results
- **Byte-for-Byte Preservation:** Confirmed identical SHA-256 hashes before and after re-zipping for `takeoff.csv` (`f53f1384169a55c1`), `locations.csv` (`dc730b691ba34dc0`), `bom.csv` (`260b144d92de15a1`), and `basis.md` (`d81941da5cf0ff2a`).
- **Hard-Gate Assertions (`/tmp/work/assert_hard_gates.py`):** **`22 PASS, 0 FAIL`** against `/filesystem/final_batch4__electrical_task17_ec_0205_d100__blind/output/submission.zip` (exact 5 files at zip root; `242` total devices across `15` active type marks; `2` unresolved symbols excluded and documented; all `23` clauses `E-01`–`E-22` present; **BASKET TOTAL = `$17,995.21`**, Purchase Total = `$21,168.10`).