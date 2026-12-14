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
_CLOSED_STATUSES = (
    "RESOLVED (verified on disk)", "Resolved.", "CLOSED - verified", "PASS (manual read: appendix)",
    "N/A (reason)", "RESOLVED - rechecked on disk", "FIXED (no issues)", "NOT APPLICABLE", "Completed",
    "PASS (fallback analysis)", "OK (reopening check completed)",
)
_CLEAN_PASS = verdict_cases._fence(verdict_cases._payload("PASS"))


class TestV311AuditVerdict(unittest.TestCase):
  def test_C01_status_tails_in_structured_and_recovered_findings(self):
    for is_open, statuses in ((True, _OPEN_STATUSES), (False, _CLOSED_STATUSES)):
      for status in statuses:
        for verdict, trailer, language, closed_verdict in (
            ("PASS", "", "hl-verdict", "PASS"), ("FIX", "", "hl-verdict", "INCONCLUSIVE"),
            ("PASS", " trailing", "hl-verdict", "INCONCLUSIVE"), ("PASS", "", "text", "INCONCLUSIVE"),
        ):
          with self.subTest(status=status, verdict=verdict, trailer=trailer, language=language):
            payload = verdict_cases._payload(verdict, "CRITICAL-SAFETY", status) + trailer
            result = verdict_cases._parse(verdict_cases._fence(payload, language))
            self.assertEqual(result.status, "FIX" if is_open else closed_verdict)

  def test_C01_status_tails_in_prose_findings(self):
    for expected, statuses in (("FIX", _OPEN_STATUSES), ("PASS", _CLOSED_STATUSES)):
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
        ("VERIFIED (on disk, no issues)", False),
    ):
      with self.subTest(status=status):
        verdict = "FIX" if fixed else "PASS"
        audit = verdict_cases._fence(verdict_cases._payload(verdict, "CRITICAL-SAFETY", status))
        original = "Capacity check needs correction" if fixed else "FOS=1.65"
        verdict_cases.TestV39AuditVerdict._check_pipeline(self, audit, verdict, fixed, original, "FOS=1.65")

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
