# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

if __package__:
  from .test_harness import RealFsSession, _make_reply, engine, serve
else:
  from test_harness import RealFsSession, _make_reply, engine, serve


def _payload(verdict, tag=None, status="OPEN"):
  items = [] if tag is None else [{"tag": tag, "status": status, "summary": "Check report.md."}]
  return json.dumps({"verdict": verdict, "items": items})


def _fence(payload, language="hl-verdict"):
  return f"```{language}\n{payload}\n```"


def _parse(text, round_num=2):
  return serve._parse_audit_verdict(text, completed=True, round_num=round_num)


class TestV39AuditVerdict(unittest.TestCase):
  def test_A01_normalizes_serious_tags_and_statuses(self):
    for raw, canonical in (
        ("CRITICAL", "CRITICAL-SAFETY"),
        (" [CRITICAL SAFETY] ", "CRITICAL-SAFETY"),
        ("(CRITICAL_SAFETY)", "CRITICAL-SAFETY"),
        ("critical-safety", "CRITICAL-SAFETY"),
        ("MISSING DELIVERABLE", "MISSING-DELIVERABLE"),
        ("SAFETY", "CRITICAL-SAFETY"),
        ("BLOCKER", "HIGH"),
        ("HIGH-SEVERITY", "HIGH"),
        ("MAJOR", "HIGH"),
    ):
      for verdict in ("PASS", "FIX"):
        with self.subTest(tag=raw, verdict=verdict):
          result = _parse(_fence(_payload(verdict, raw)))
          self.assertEqual(result.status, "FIX")
          self.assertEqual(result.blocking_tags, [f"[{canonical}]"])
          self.assertEqual(result.critical_tags, [] if canonical == "HIGH" else [f"[{canonical}]"])

    for status in (
        "OPEN - pending", "Open", "Open/Pending", "UNRESOLVED", "NOT RESOLVED", "NOT VERIFIED",
        "UNVERIFIED", "FAIL", "FAILED - unsafe", "PENDING", "WAIVED", "ACCEPTED", "INFO", "", "  ",
        "?", "PASSING", "COMPLETELY", "OKAY", "N/ABLE",
        "COMPLETE", "COMPLETED", "CLOSED - verified", "PASS (manual read: pages 1-4)",
        "RESOLVED (verified on disk)", "not applicable (out of scope)",
        "RESOLVED..", "RESOLVED .", "NOT\tAPPLICABLE", None, True, 1, ["RESOLVED"],
    ):
      with self.subTest(status=status):
        self.assertEqual(_parse(_fence(_payload("PASS", "CRITICAL", status))).status, "FIX")

    for status in (
        "RESOLVED", "Closed", "PASS", "FIXED", "PASSED", "VERIFIED", "OK", "DONE",
        "N/A", "NA", "NOT APPLICABLE", "  Resolved.", "\u00a0\tVerified.\t\u00a0",
    ):
      with self.subTest(status=status):
        self.assertEqual(_parse(_fence(_payload("PASS", "CRITICAL", status))).status, "PASS")
        self.assertEqual(_parse(_fence(_payload("FIX", "CRITICAL", status))).status, "INCONCLUSIVE")

    for tag in ("LOW", "INFO", "TYPO"):
      self.assertEqual(_parse(_fence(_payload("PASS", tag))).status, "PASS")
      self.assertEqual(_parse(_fence(_payload("FIX", tag))).status, "INCONCLUSIVE")

    for status, expected in (
        ("UNRESOLVED", "FIX"), ("NOT VERIFIED", "FIX"), ("Resolved.", "INCONCLUSIVE"),
        ("\u00a0\tVerified.\t\u00a0", "INCONCLUSIVE"), ("NA", "INCONCLUSIVE"),
        ("CLOSED - checked on disk", "FIX"), ("N/A (out of scope)", "FIX"),
        ("RESOLVED..", "FIX"), (None, "FIX"),
    ):
      malformed = _payload("PASS", "critical_safety", status) + " extra text"
      self.assertEqual(_parse(_fence(malformed)).status, expected)

  def test_A02_recovers_weak_json_open_items_without_granting_pass(self):
    strong_pass = _fence(_payload("PASS"))
    for wrap in (
        lambda body: body,
        lambda body: "hl-verdict\n" + json.dumps(json.loads(body), indent=2),
        lambda body: _fence(body, ""),
        lambda body: _fence(body, "text"),
        lambda body: _fence(body, "jsonc"),
        lambda body: _fence(body, "hl_verdict"),
        lambda body: _fence(body, "hl-verdict json"),
        lambda body: "\n".join("> " + line for line in _fence(body).splitlines()),
    ):
      with self.subTest(wrapped=wrap(_payload("PASS"))):
        active = wrap(_payload("PASS", "critical_safety", "OPEN - pending"))
        closed = wrap(_payload("PASS", "CRITICAL-SAFETY", "FIXED"))
        decorated = wrap(_payload("PASS", "CRITICAL-SAFETY", "FIXED - verified on disk"))
        self.assertEqual(_parse(active).critical_tags, ["[CRITICAL-SAFETY]"])
        self.assertEqual(_parse(strong_pass + "\n" + active).status, "FIX")
        self.assertEqual(_parse(closed).status, "INCONCLUSIVE")
        self.assertEqual(_parse(strong_pass + "\n" + closed).status, "PASS")
        self.assertEqual(_parse(decorated).status, "FIX")
        self.assertEqual(_parse(strong_pass + "\n" + decorated).status, "FIX")

    evidence = '{"items":[{"tag":"CRITICAL-SAFETY","status":"OPEN"}]}'
    for source in (evidence, _fence(evidence, "text"), _fence(evidence, "json")):
      self.assertEqual(_parse(strong_pass + "\n" + source).status, "PASS")
    tool = _fence('{"tool":"scan","verdict":"ok","items":[]}', "json")
    self.assertEqual(_parse(strong_pass + "\n" + tool).status, "PASS")

  def test_A03_legacy_conflict_applies_only_to_current_prose(self):
    strong_pass = _fence(_payload("PASS"))
    finding = "1. [HIGH] The revision label is missing."
    clean_markers = (
        "VERDICT: FIX (round 1)",
        "VERDICT: FIX (round 3, detail)",
        "**VERDICT: FIX** (round 1)",
        '"VERDICT: FIX"',
        "'VERDICT: FIX'",
        "`VERDICT: FIX`",
        "\u201cVERDICT: FIX\u201d",
        "> VERDICT: FIX",
        "### Audit history\nVERDICT: FIX",
        "Round-1 recap:\nVERDICT: FIX",
    )
    for marker in clean_markers:
      with self.subTest(marker=marker):
        self.assertEqual(_parse(f"{marker}\n{finding}\n{strong_pass}").status, "PASS")

    for marker in ("VERDICT: FIX", "Final verdict: FIX", "### **VERDICT: FIX** (round 2)"):
      with self.subTest(marker=marker):
        result = _parse(f"### Audit history\nNotes.\n### Current review\n{marker}\n{finding}\n{strong_pass}")
        self.assertEqual(result.status, "FIX")
        self.assertEqual(result.blocking_tags, ["[HIGH]"])

    self.assertEqual(_parse(f"VERDICT: FIX\n{finding} - RESOLVED\n{strong_pass}").status, "PASS")
    round_note = "1. [HIGH] Revision missing (round 2). Rechecked on disk: "
    current_heading = "### VERDICT: FIX (round 2)\n"
    self.assertEqual(_parse(current_heading + round_note + "Revision label is present.\n" + strong_pass).status,
                     "PASS")
    self.assertEqual(_parse(current_heading + round_note + "Revision still missing - FAIL\n" + strong_pass).status,
                     "FIX")

  def test_A04_inconclusive_keeps_latest_delivery_while_fix_rechecks(self):
    clean = _fence(_payload("PASS"))
    for audit, status, fixed in (
        ("VERDICT: PASS", "INCONCLUSIVE", False),
        (clean, "PASS", False),
        (_fence(_payload("PASS", "CRITICAL SAFETY", "UNRESOLVED")), "FIX", True),
        (_fence(_payload("FIX", "CRITICAL-SAFETY"), "text"), "FIX", True),
    ):
      with self.subTest(audit=audit):
        self._check_pipeline(audit, status, fixed, "Original report", "Corrected report")

  def test_B01_pipeline_keeps_verified_delivery(self):
    for status in ("RESOLVED", "VERIFIED", "N/A", "PASSED"):
      with self.subTest(status=status):
        closed = _fence(_payload("PASS", "CRITICAL-SAFETY", status))
        self._check_pipeline(closed, "PASS", False, "FOS=1.65", "Unexpected rewrite")
    still_open = _fence(_payload("PASS", "CRITICAL-SAFETY", "NOT VERIFIED"))
    self._check_pipeline(still_open, "FIX", True, "FOS=1.20", "FOS=1.65")

  def test_B02_fallback_keeps_open_findings_under_history_headings(self):
    for heading in (
        "## Recap", "History", "**Previous round findings:**",
        "## Prior rounds\n### Current round", "## Audit History\n### Findings",
    ):
      with self.subTest(heading=heading):
        report = f"{heading}\n1. [CRITICAL-SAFETY] The support failed its capacity check."
        result = _parse(report + "\nVERDICT: FIX")
        self.assertEqual(result.status, "FIX")
        self.assertEqual(result.critical_tags, ["[CRITICAL-SAFETY]"])
        self.assertEqual(_parse(report + " - RESOLVED\nVERDICT: FIX").status, "INCONCLUSIVE")

    quoted = "## Recap\n> 1. [CRITICAL-SAFETY] A finding copied from the previous report."
    self.assertEqual(_parse(quoted + "\nVERDICT: FIX").status, "INCONCLUSIVE")

  def test_B02_generic_headings_do_not_hide_current_verdict_markers(self):
    clean = _fence(_payload("PASS"))
    finding = "1. [CRITICAL-SAFETY] The support failed its capacity check."
    for heading in ("## Recap", "### History"):
      with self.subTest(heading=heading):
        self.assertEqual(_parse(f"{heading}\nVERDICT: FIX\n{finding}\n{clean}").status, "FIX")

    retired = f"Round-1 recap:\nVERDICT: FIX (round 1)\n{finding}\n{clean}"
    self.assertEqual(_parse(retired).status, "PASS")

  def test_B02_pipeline_repairs_open_finding_under_recap(self):
    report = "## Recap\n1. [CRITICAL-SAFETY] The FOS failed its check."
    self._check_pipeline(report + "\nVERDICT: FIX", "FIX", True, "FOS=1.20", "FOS=1.65")
    self._check_pipeline(report + " - RESOLVED\nVERDICT: PASS", "INCONCLUSIVE", False, "FOS=1.65",
                         "Unexpected rewrite")

  def _check_pipeline(self, audit, status, fixed, original, corrected):
    clean = _fence(_payload("PASS"))
    with tempfile.TemporaryDirectory() as directory:
      root = Path(directory)
      work = root / "work"
      work.mkdir()
      session = RealFsSession(str(work), snap_root=str(root), instruction="Deliver output/report.md.")
      roles = []

      async def complete(agent, **_):
        role = agent.role_name
        if role in roles:
          return _make_reply(text="Report saved.")
        roles.append(role)
        if role == "RECON":
          return _make_reply(text="Review the report.")
        if role.startswith("AUDITOR"):
          return _make_reply(text=audit if role == "AUDITOR-1" else clean)
        return _make_reply(calls=[("write", "write_file", {
            "path": "output/report.md",
            "content": corrected if role == "ENGINEER-FIX-1" else original,
        })])

      with (
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
          mock.patch.object(serve.PhaseAgent, "complete", complete),
          mock.patch.object(serve, "time") as clock,
      ):
        clock.monotonic.return_value = 1_000.0
        asyncio.run(serve.solve(session))

      expected_roles = ["RECON", "ENGINEER", "AUDITOR-1"]
      if fixed:
        expected_roles.extend(["ENGINEER-FIX-1", "AUDITOR-2"])
      self.assertEqual(roles, expected_roles)
      self.assertTrue(any(f"phase[AUDITOR-1]: status={status}" in line for line in session.logs))
      self.assertEqual((work / "output" / "report.md").read_text(encoding="utf-8"),
                       corrected if fixed else original)
