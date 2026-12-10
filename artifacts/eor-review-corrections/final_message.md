Both findings from the Round 1 independent audit have been corrected, verified programmatically, and repackaged into `/filesystem/dc_structural__eor_revision__blind/output/submission.zip` (26.2 KB compressed, 51.6 KB uncompressed, exact 7 top-level deliverables):

1. **Delivered PDF Bundle Filenames Fixed (`FC 1-300-09N` `12-3.5.5`, `Figure 12-5`, `12-3.5.6`)**
   - Updated `issue_plan.csv`, `continuation_sheet.md`, and `constraint_register.xlsx` consistently to exact Figure 12-5 / paragraph 12-3.5.6 naming:
     - **BP-2 (`AMENDMENT 0003`):** `74213Amend0003dwg1of3.pdf`, `74213Amend0003dwg2of3.pdf`, `74213Amend0003dwg3of3.pdf`
     - **BP-3 (`PRE_ADVERTISEMENT_REISSUE`):** `74213dwg1of2.pdf`, `74213dwg2of2.pdf`

2. **Constraint Register Expanded to Atomic, Uncollapsed Coverage (`constraint_register.xlsx` — 79 rows on `CONSTRAINT REGISTER`)**
   - Added dedicated `A/E/C Graphics Standard Release 2.2` `4.2.4.4` Enlarged Area (`XX4NN`, `value = 4`, `unit = sheet_type`, `applies_to = Added sheet A-402 (EOR-3-024)`).
   - Split `FC 1-300-09N` `12-3.5.1` into separate explicit rows for `50 MB` and `50 sheets`.
   - Added explicit governing rows for `FC 1-300-09N` `Figure 12-5`, `18-1`, `18-5`, `12-3.5.2`, and `12-3.3.4.1` (`22x34 inches` ANSI D).
   - Added `A/E/C Graphics Standard Release 2.2` `2.1.8` and split `7.3` into atomic rows (`8 rows`, `MMM YYYY` date format, set-wide Option 1/Option 2 rule).
   - Registered `ER 1165-2-217` atomic sub-paragraphs `5.8.3.1`–`5.8.3.4` and `5.8.7.1`–`5.8.7.3`.
   - Registered `CO Memorandum dated 26 August 2026` `Paragraph 2`, `Paragraph 6`, and `Paragraph 7`, and split all CO Memo / A-E Production Rate Schedule multi-value rows into dedicated single-parameter rows (`2600 USD/day`, `140 USD/day^2`, `4800 USD/bundle`, `1150 USD/sheet`, `26 USD/in2`, `6400 USD/sheet`, `5.5 MB`, `240 USD/sheet`, `520 USD/sheet`, `880 USD/sheet`, `2400 USD/comment`, `4 sheet/day`, `3 day/bundle`, `1 day/comment`) with zero thousands-separator commas.

3. **Re-Verification Results**
   - `/tmp/work/audit_submission.py` returned **`Total FAILs: 0`**: exact 7 files in `output/submission.zip`, all bundle filenames and caps verified (`≤ 50 MB`, `≤ 50 sheets`, zero split disciplines), all ledgers unchanged and exact (`BP-2 = $57,618.64`, `BP-3 = $46,003.04`), **0** verbatim matches ≥ 12 consecutive words against all shipped standards (strictly below the 16-word hard licensing gate), and **100%** clause-existence verification across all 79 constraint register rows.