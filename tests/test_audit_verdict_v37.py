# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from test_harness import RealFsSession, _make_reply, engine, prompts, serve


def verdict_block(verdict, *items):
  return "```hl-verdict\n" + json.dumps({"verdict": verdict, "items": items}) + "\n```"


def item(tag, status, summary):
  return {"tag": tag, "status": status, "summary": summary}


def parse(text, completed=True):
  return serve._parse_audit_verdict(text, completed=completed, round_num=1)


class TestV37AuditVerdict(unittest.TestCase):
  def test_Y01_structured_verdict_controls_status_and_open_items(self):
    resolved = item("MISSING-DELIVERABLE", "RESOLVED", "Verified the annex.")
    critical = item("CRITICAL-SAFETY", "OPEN", "The support failed its capacity check.")
    regression = item("HIGH", "OPEN", "REGRESSION: Units matched before and are absent after.")
    optimization = item("OPTIMIZATION", "OPEN", "Use the verified lower-mass layout.")
    reports = (
        ("1. [CRITICAL-SAFETY] failed\nVERDICT: FIX\n" + verdict_block("PASS", resolved),
         "PASS", [], [], []),
        ("VERDICT: PASS\n" + verdict_block("PASS", resolved, critical, regression),
         "FIX", ["[CRITICAL-SAFETY]"], ["[CRITICAL-SAFETY]", "[HIGH]"], ["[HIGH]"]),
        (verdict_block("PASS", optimization), "FIX", [], [], []),
        (verdict_block("FIX", resolved), "INCONCLUSIVE", [], [], []),
    )
    for text, status, critical_tags, blocking_tags, regression_tags in reports:
      with self.subTest(text=text):
        verdict = parse(text)
        self.assertEqual(verdict.status, status)
        self.assertEqual(verdict.critical_tags, critical_tags)
        self.assertEqual(verdict.blocking_tags, blocking_tags)
        self.assertEqual(verdict.regression_tags, regression_tags)
    self.assertEqual(parse(verdict_block("PASS"), completed=False).status, "INCONCLUSIVE")

  def test_Y01_malformed_duplicate_and_nonterminal_blocks_use_legacy(self):
    valid_pass = verdict_block("PASS")
    legacy_fix = "1. [CRITICAL-SAFETY] Support is inadequate - FAIL\nVERDICT: FIX\n"
    malformed = (
        "",
        "```hl-verdict\n}{\n```",
        "```hl-verdict\n{\"verdict\":\"FIX\",\"verdict\":\"PASS\",\"items\":[]}\n```",
        "```hl-verdict\n{\"verdict\":\"PASS\",\"items\":[]}",
        verdict_block("PASS", item("TYPO", "OPEN", "A finding.")),
        verdict_block("PASS", item("HIGH", "unknown", "A finding.")),
        verdict_block("PASS", item("HIGH", "OPEN", "")),
        valid_pass + "\n" + valid_pass,
        valid_pass + "\nExtra prose.",
        "````text\n" + valid_pass + "\n````",
    )
    for block in malformed:
      with self.subTest(block=block):
        result = parse(legacy_fix + block)
        self.assertEqual(result.status, "FIX")
        self.assertEqual(result.critical_tags, ["[CRITICAL-SAFETY]"])
    self.assertEqual(parse(valid_pass).status, "PASS")

  def test_Y01_legacy_closed_mentions_and_ambiguous_prose(self):
    clean_examples = (
        "- Probe 3 Metadata (`[CRITICAL-FORENSIC]` / `[CONSISTENCY]`): PASS",
        "- Probe 5 Rounding (`[CRITICAL-SAFETY]` / `[CONSISTENCY]`): N/A (outside scope)",
        "- Probe 1 Overlay (`[CRITICAL-FORENSIC]`): PASS - overlay verified",
        "Severity legend: [CRITICAL-SAFETY] = safety gate; [HIGH] = material defect.",
        "No [CRITICAL-SAFETY] or [HIGH] findings remain.",
        "- Previously reported [HIGH] units: fixed and re-verified on disk.",
        "- RESOLVED - [HIGH] units were rechecked.",
        "- Project blocker (held OPEN, not a memo defect): permit missing [CRITICAL-FORENSIC]",
        "| Check | Severity | Status |\n|---|---|---|\n| Overlay | [CRITICAL-FORENSIC] | PASS |",
        "- Hard gates: CRITICAL-SAFETY: none found",
        "| Severity | Open |\n|---|---|\n| CRITICAL-SAFETY | 0 |\n| HIGH | 0 |",
        "Result: 0 [CRITICAL-SAFETY] findings, 0 [HIGH] findings.",
        "All prior [CRITICAL-SAFETY] items are resolved.",
        "The [MISSING-DELIVERABLE] item was fixed.",
        "No open [HIGH] or [CRITICAL-SAFETY] items remain.",
        "Lens B: CRITICAL-FORENSIC - not applicable (no memo)",
    )
    for example in clean_examples:
      with self.subTest(example=example):
        verdict = parse(example + "\nVERDICT: PASS")
        self.assertEqual(verdict.status, "PASS")
        self.assertEqual(verdict.critical_tags, [])
        self.assertEqual(verdict.blocking_tags, [])
    ambiguous = parse("The report discusses the [CRITICAL-SAFETY] designation.\nVERDICT: PASS")
    self.assertEqual(ambiguous.status, "INCONCLUSIVE")
    self.assertEqual(ambiguous.critical_tags, [])
    failed = parse("| 1 | CRITICAL-SAFETY | Support capacity FAIL |\nVERDICT: PASS")
    self.assertEqual(failed.status, "FIX")
    self.assertEqual(len(failed.critical_tags), 1)

  def test_Y01_shared_contract_in_standard_and_restricted_auditor_prompts(self):
    for template in (prompts.AUDITOR_SYSTEM, prompts.RESTRICTED_AUDITOR_SYSTEM):
      with self.subTest(template=template[:60]):
        system = template.format(workdir="/app", mcp="")
        self.assertEqual(system.count("```hl-verdict"), 1)
        body = system.split("```hl-verdict\n", 1)[1].split("\n```", 1)[0]
        self.assertEqual(json.loads(body), {"verdict": "PASS", "items": []})
        self.assertIn("`RESOLVED`", system)
        self.assertNotIn("VERDICT: PASS", system)

  def test_Y01_zero_count_does_not_rewrite_approved_delivery(self):
    clean = ("Evidence summary\n| Severity | Open |\n|---|---|\n"
             "| CRITICAL-SAFETY | 0 |\n| HIGH | 0 |\nVERDICT: PASS")
    roles, report, logs = self._solve(clean, critical=False)
    self.assertEqual(roles, ["RECON", "ENGINEER", "AUDITOR-1"])
    self.assertEqual(report, "v0 FOS=1.65")
    self.assertTrue(any("phase[AUDITOR-1]: PASSED" in log for log in logs))

  def test_Y01_final_critical_report_runs_emergency_fix_and_recheck(self):
    for final_audit in (
        "1. [CRITICAL-SAFETY] FOS 1.20 < 1.50 in report.md\nVERDICT: FIX",
        verdict_block("PASS", item("CRITICAL-SAFETY", "OPEN", "FOS 1.20 < 1.50 in report.md")),
    ):
      with self.subTest(final_audit=final_audit):
        roles, report, logs = self._solve(final_audit, critical=True)
        self.assertEqual(roles[-3:], ["AUDITOR-3", "ENGINEER-FIX-3", "AUDITOR-3-RECHECK"])
        self.assertEqual(report, "v3 FOS=1.65")
        self.assertTrue(any("AUDITOR-3-RECHECK]: status=PASS" in log for log in logs))

  def _solve(self, report, *, critical):
    with tempfile.TemporaryDirectory() as directory:
      root = Path(directory)
      work = root / "work"
      work.mkdir()
      session = RealFsSession(str(work), snap_root=str(root), instruction="Deliver output/report.md")
      roles = []
      high = "VERDICT: FIX\n1. [HIGH] Correct the calculation report."

      async def complete(agent, **_):
        role = agent.role_name
        if role == "RECON":
          roles.append(role)
          return _make_reply(text="Review the calculation.")
        if role.startswith("AUDITOR"):
          roles.append(role)
          if role.endswith("RECHECK"):
            return _make_reply(text="VERDICT: PASS\n" + verdict_block("PASS"))
          reply = high if critical and role in ("AUDITOR-1", "AUDITOR-2") else report
          return _make_reply(text=reply)
        if role in roles:
          return _make_reply(text="Wrote the report.")
        roles.append(role)
        version = 0 if role == "ENGINEER" else int(role[-1])
        fos = "1.20" if critical and version < 3 else "1.65"
        return _make_reply(calls=[("write", "write_file", {
            "path": "output/report.md",
            "content": f"v{version} FOS={fos}",
        })])

      with (
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
          mock.patch.object(serve.PhaseAgent, "complete", complete),
      ):
        asyncio.run(serve.solve(session))
      return roles, (work / "output" / "report.md").read_text(encoding="utf-8"), session.logs
