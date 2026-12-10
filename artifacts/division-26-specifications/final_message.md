All eight Round 1 Independent Audit findings have been resolved, verified programmatically, and repackaged into:

- **Deliverable archive:** `/filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip`

### Summary of Audit Fixes Implemented

1. **Restored Complete `SUBMITTALS` (`SD-01`–`SD-11`) with SOW Table 2 Reviewer Codes (`AE` / `DO` / `RO`) in All 6 `.docx` Sections:**
   - Fixed the `.SEC` XML parser to emit sibling `<LST>` (`SD-01`..`SD-11`) headings and `<ITM>` submittal rows directly under `<SPT>`, pruning all non-project items (photometric plans, luminaire samples, TM-30, lighting control panels, scene wallstations, load centers/housing units, aluminum/MC/AC/busway/cable tray, paralleling, day tanks, fire pumps, UPS, submetering) and stripping `; S` third-party sustainability markers (`SOW 2.1`).
   - Verified zero uncoded `G` items across all six sections:
     - `26 05 73.docx`: 4 `SD` groups, 8 `G`-coded items (`AE`)
     - `26 20 00.docx`: 6 `SD` groups, 25 `G`-coded items (`AE`/`RO`)
     - `26 24 13.docx`: 6 `SD` groups, 12 `G`-coded items (`DO`/`RO`)
     - `26 32 15.docx`: 8 `SD` groups, 35 `G`-coded items (`DO`/`RO`)
     - `26 36 23.docx`: 5 `SD` groups, 11 `G`-coded items (`DO`/`RO`)
     - `26 51 00.docx`: 6 `SD` groups, 31 `G`-coded items (`AE`/`RO`)

2. **Resolved Contradictions, Placeholders, Over-Restrictive Limits, Non-Project Systems & SI Units in `specs/26 32 15.docx`:**
   - Replaced `2.1.1 ENGINE-GENERATOR PARAMETER SCHEDULE` directly with exact Building 4410 `GEN-1` / `OPR Rev B 5.5` / `IES-26 10.1–10.7` values (`150 kW / 187.5 kVA`, `480Y/277 V`, `ISO 8528 Class G2`, `<= 15%` dip, `<= 2%` within `3 s`, `<= 5%` frequency deviation, `Class H 125°C rise over 40°C`, `Xd'' = 0.12 pu`, `96-hr` UL 142 double-wall sub-base tank, aluminum enclosure `<= 72 dBA` at `23 ft`, `24 V DC`, `NFPA 110 Class 96 Type 10 Level 1`, `EPA 40 CFR 60 Subpart IIII`, zero `"as indicated"` placeholders or `Prime`/`UPS` rows).
   - Fixed `Class G2` (removed `ClassG1`), `125 degrees C` rise (removed `130`/`105 degrees C`), aluminum enclosure (removed `16 gage minimum sheet steel`), `10 ohms` grounding (removed `5 ohms` and `25 ohms`), `24-volt` battery charger, and removed SI units (`7 meters` → `23 feet`, `4 liters` → `1 gallon`).
   - Removed non-project systems/tests (`NFPA 99`, medium-voltage cable tests, day tanks/remote fuel transfer pumps, remote radiator, heat exchanger, generator paralleling, and on-site EPA Method 7 stack emissions test).

3. **Cleaned Prohibited Systems, Grounding, Transformer Clauses & Formatting in `specs/26 20 00.docx`:**
   - Removed all aluminum conductor/splicing/conduit, IMC, 400 Hz conduit, fire pump room, load center/housing unit, and prisoner device-plate clauses, plus unused `1.1 REFERENCES` (`Busway`, `Cable Tray`, `Hazardous`, `Medium-Voltage Controllers`, `Armored/MC Cable`, `Rigid Aluminum Conduit`, `IMC`).
   - Deleted superseded `5 ohms` and `25 ohms` grounding clauses so `10 ohms maximum` (`IES-26 6.1`) governs consistently.
   - Eliminated duplicate list markers (`d. d.`, `e. e.`) and glued text (`toSection`, `ofsurface-mounted`, `minimum 0.03`, `to each`, `standard and`, `UL 44`/`UL 83` insulation), and differentiated `T-C1` (`80°C` rise / `130%` / `K-13` / `>= 3 dB` below NEMA ST 20) from `T-1A`/`T-2A`/`T-E1` (`115°C` rise / `115%` / standard NEMA ST 20) alongside `10 CFR 431.196(a)(3)` April 23, 2029 efficiencies (`98.72%`, `98.88%`, `98.99%`).

4. **Fixed CCT, TM-30, Warranty & Stand-Alone Controls in `specs/26 51 00.docx`:**
   - Fixed CCT to `3500 Kelvin` (removed `30003500`), deleted `ANSI/IES TM-30 Test Report` and fidelity/gamut color-critical criteria (`OPR Rev B 5.6`, `FAR 11.002`), updated `1.6.1` luminaire warranty to `ten year minimum` (`OPR Rev B 6.2`), and deleted `"As-built" lighting control panel schedules`, `scene wallstation`, and `25 05 11` cybersecurity clauses.

5. **Fixed PE Experience, Study Scope & New-Construction Wording in `specs/26 05 73.docx`:**
   - Updated `1.4.1 System Analyzer` to `minimum of 5 years` (`SOW 3.5`), deleted bare `as indicated`, updated `3.2.1 Scope of Studies` to cover the utility transformer secondary through all 11 building buses (`MSB` through `LE1`) for normal and generator sources (removing the `10,000 amperes` cutoff), and removed renovation/`existing equipment` boilerplate.

6. **Fixed Metering, Grounding Depth & Cross-References in `specs/26 24 13.docx` and `specs/26 36 23.docx`:**
   - In `26 24 13.docx`: removed `ASHRAE 90.1 - IP`, replaced `Modbus RTU`/`RS232C`/`RS485` with `Form 9S ANSI C12.20 Class 0.2` Ethernet `Modbus TCP` (`IES-26 8.1`), updated grounding loop burial depth to `30 inches` (`IES-26 12.2`) and `10 ohms` (`IES-26 6.1`), and fixed all corrupted `Section 26 20 00` titles.
   - In `26 36 23.docx`: deleted `Fire Pump Service` and `NFPA 99`, explicitly limited `2.2` bypass-isolation to `ATS-L` only, and fixed typos/glued text (`acceptable`, `the following`, `conforming to Section`).
   - Normalized all cross-reference titles across all 6 sections to exact `SOW Appendix A` and `SOW 3.9` titles (`Section 09 90 00 PAINTS AND COATINGS`, `Section 26 20 00 INTERIOR DISTRIBUTION SYSTEM`, `Section 26 36 23 AUTOMATIC TRANSFER SWITCHES`).

7. **Expanded `design_basis.xlsx` → `Register` Sheet (Now 78 Atomic Rows, Zero Thousands-Separator Commas):**
   - Added dedicated atomic rows for `10 CFR 431 Subpart K` (`431.196(a)(3) Table 3` for `45`, `75`, and `112.5 kVA`), `DD-03`, `UFC 3-501-01` (`3-2.5`, `3-2.6`, `3-2.7.1`), `UFC 3-520-01` (`3-2` and `3-2.11`, `3-2.7`, `3-4.1`), `UFC 1-200-01`, `UFS 1-300-02`, `48 CFR 36.202`, `29 CFR 1910 Subpart S` (`1910.303`), `10 CFR 433`, and `G-001`.

8. **Verification:** Re-ran `/tmp/work/verify_submission.py` and defect regex scans over all 6 `.docx` files and `design_basis.xlsx`: **ALL HARD-GATE CHECKS PASSED** (`0` brackets, `0` blanks, `0` uncoded `G` submittals, `0` spreadsheet errors, all 4 engineering analyses unchanged and verified).