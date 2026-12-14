# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import unittest

if __package__:
  from . import test_verdict_v39 as verdict_cases
else:
  import test_verdict_v39 as verdict_cases


_OPEN_STATUSES = (
    "PASS -> FAIL", "VERIFIED (capacity < required)", "RESOLVED -> REOPENED",
    "Resolved? no", "PASS pending re-check", "OK to defer", "FIXED (partial)",
    "FIXED (not verified)", "RESOLVED - pending recheck", "FIXED in draft, not re-verified",
    "DONE \u2192 REVIEW", "CLOSED - no longer adequate", "PASS (FAILED)",
    "VERIFIED (failing)", "RESOLVED (open)", "PASSED (reopen)", "COMPLETE (partially)",
    "DONE (still due)", "OK (deferred)", "FIXED (outstanding)", "PASSED (unverified)",
    "CLOSED (unresolved)", "VERIFIED (TODO)", "N/A (tbd)",
)
_CLOSED_PROSE_STATUSES = (
    "RESOLVED (verified on disk)", "Resolved.", "CLOSED - verified", "PASS (manual read: appendix)",
    "N/A (reason)", "RESOLVED - rechecked on disk", "FIXED (no issues)", "NOT APPLICABLE",
    "PASS (fallback analysis)", "OK (reopening check completed)",
)
_CLOSED_JSON_STATUSES = ("Resolved.", "NOT APPLICABLE")
_CLEAN_PASS = verdict_cases._fence(verdict_cases._payload("PASS"))


class TestV311AuditVerdict(unittest.TestCase):
  def test_D01_status_enum_in_structured_and_recovered_findings(self):
    for status in _OPEN_STATUSES + _CLOSED_PROSE_STATUSES + ("Completed",):
      for verdict, trailer, language, closed_verdict in (
          ("PASS", "", "hl-verdict", "PASS"), ("FIX", "", "hl-verdict", "INCONCLUSIVE"),
          ("PASS", " trailing", "hl-verdict", "INCONCLUSIVE"), ("PASS", "", "text", "INCONCLUSIVE"),
      ):
        with self.subTest(status=status, verdict=verdict, trailer=trailer, language=language):
          payload = verdict_cases._payload(verdict, "CRITICAL-SAFETY", status) + trailer
          result = verdict_cases._parse(verdict_cases._fence(payload, language))
          self.assertEqual(result.status, closed_verdict if status in _CLOSED_JSON_STATUSES else "FIX")

  def test_C01_status_tails_in_prose_findings(self):
    for expected, statuses in (("FIX", _OPEN_STATUSES + ("Completed",)), ("PASS", _CLOSED_PROSE_STATUSES)):
      for status in statuses:
        with self.subTest(status=status):
          report = f"VERDICT: FIX\n1. [CRITICAL-SAFETY] Independent check - {status}\n{_CLEAN_PASS}"
          result = verdict_cases._parse(report)
          self.assertEqual(result.status, expected)
          self.assertEqual(result.critical_tags, ["[CRITICAL-SAFETY]"] if expected == "FIX" else [])
    inline = "1. [CRITICAL-SAFETY] Independent check - PASS | FAIL"
    table = "| 1 | [CRITICAL-SAFETY] | PASS | FAIL was the prior status. |"
    self.assertEqual(verdict_cases._parse(f"VERDICT: FIX\n{inline}\n{_CLEAN_PASS}").status, "FIX")
    self.assertEqual(verdict_cases._parse(f"VERDICT: FIX\n{table}").status, "INCONCLUSIVE")

  def test_C01_pipeline_repairs_open_items_and_preserves_clean_delivery(self):
    for status, fixed in (
        ("PASS -> FAIL", True), ("VERIFIED (capacity < required)", True),
        ("RESOLVED -> REOPENED", True), ("NOT VERIFIED", True), ("OPEN", True),
        ("VERIFIED (on disk, no issues)", True), ("VERIFIED", False),
    ):
      with self.subTest(status=status):
        verdict = "FIX" if fixed else "PASS"
        audit = verdict_cases._fence(verdict_cases._payload(verdict, "CRITICAL-SAFETY", status))
        original = "Capacity check needs correction" if fixed else "FOS=1.65"
        verdict_cases.TestV39AuditVerdict._check_pipeline(self, audit, verdict, fixed, original, "FOS=1.65")

  def test_D02_prose_status_requires_a_boundary_in_each_position(self):
    for finding, expected in (
        ("1. [CRITICAL-SAFETY] fixed base assumed but detail pinned", "FIX"),
        ("1. [CRITICAL-SAFETY] Column base: fixed base assumed but detail pinned", "FIX"),
        ("1. [CRITICAL-SAFETY] Weld throat - verified capacity is too low", "FIX"),
        ("1. [CRITICAL-SAFETY] Weld throat now verified capacity is too low", "FIX"),
        ("1. [CRITICAL-SAFETY] Hand check: done by hand with an unsafe load", "FIX"),
        ("1. [CRITICAL-SAFETY] Frame: closed-form check omits torsion", "FIX"),
        ("1. [CRITICAL-SAFETY] Lateral system: complete load path is missing", "FIX"),
        ("1. [CRITICAL-SAFETY] Lateral system: ADVISORY", "FIX"),
        ("1. ADVISORY: [CRITICAL-SAFETY] Column base is inadequate", "FIX"),
        ("1. [CRITICAL-SAFETY] N/A does not apply to this load case", "FIX"),
        ("1. [CRITICAL-SAFETY] The base is fixed only in the model", "FIX"),
        ("1. [CRITICAL-SAFETY] RESOLVED load was applied in the wrong direction", "FIX"),
        ("1. [CRITICAL-SAFETY] RESOLVED. Checked on disk", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base: RESOLVED, checked on disk", "PASS"),
        ("1. [CRITICAL-SAFETY] Weld throat - VERIFIED; checked on disk", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base now CLOSED]", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base: (DONE)", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base: OK - checked on disk", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base: PASSED-", "PASS"),
        ("1. [CRITICAL-SAFETY] Column base: PASS -> FAIL", "FIX"),
        ("1. [CRITICAL-SAFETY] Column base: NA", "PASS"),
    ):
      with self.subTest(finding=finding):
        report = f"VERDICT: FIX\n{finding}\n{_CLEAN_PASS}"
        self.assertEqual(verdict_cases._parse(report).status, expected)

  def test_D06_nested_old_round_retains_parent_history_scope(self):
    history = "## Audit history\n### Round 1\n### Old checks\nVERDICT: FIX\n1. [HIGH] Old issue."
    current = "## Current review\nVERDICT: FIX\n1. [HIGH] Current issue."
    self.assertEqual(verdict_cases._parse(f"{history}\n{_CLEAN_PASS}").status, "PASS")
    self.assertEqual(verdict_cases._parse(f"{history}\n{current}\n{_CLEAN_PASS}").status, "FIX")

  def test_C06_current_round_headings_end_the_history_section(self):
    finding = "1. [CRITICAL-SAFETY] The support failed its capacity check."
    history = f"## Audit history\nVERDICT: FIX\n{finding}\n"
    for heading, body, expected in (
        ("## Current review", "VERDICT: FIX\n1. [HIGH] Load table (round 1) rechecked on disk: present.", "PASS"),
        ("### Current round", "VERDICT: FIX\n2. [HIGH] Load table is missing.", "FIX"),
        ("### Current round findings", f"VERDICT: FIX\n{finding}", "FIX"),
        ("### Current findings", "All rechecked.", "PASS"),
        ("### This round", f"VERDICT: FIX\n{finding}", "FIX"),
        ("This round:", f"VERDICT: FIX\n{finding}", "FIX"),
        ("### Round 2", f"VERDICT: FIX\n{finding}", "FIX"),
        ("### Round 02", f"VERDICT: FIX\n{finding}", "FIX"),
        ("Round 2 findings:", f"VERDICT: FIX\n{finding}", "FIX"),
        ("## Round 1", f"VERDICT: FIX\n{finding}", "PASS"),
        ("### Round 20", f"VERDICT: FIX\n{finding}", "PASS"),
    ):
      with self.subTest(heading=heading):
        self.assertEqual(verdict_cases._parse(f"{history}{heading}\n{body}\n{_CLEAN_PASS}").status, expected)
    future_heading = "### Round " + "9" * 4_500
    different_round = f"{history}{future_heading}\nVERDICT: FIX\n{finding}\n{_CLEAN_PASS}"
    self.assertEqual(verdict_cases._parse(different_round).status, "PASS")
