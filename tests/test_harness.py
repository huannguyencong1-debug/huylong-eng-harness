# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Offline unit tests for the Huy Long Kaggle PLE engineering harness.

Runs standalone on Windows and Linux using Python's standard library (`unittest`)
with no Docker dependency. Automatically stubs `openai` and `websockets` when
not installed in the local test interpreter, and uses PyYAML when available
(with a minimal stdlib fallback for `submission.yaml`).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import pathlib
import py_compile
import re
import shlex
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HARNESS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
  sys.path.insert(0, str(HARNESS_DIR))


def _install_missing_dependency_stubs() -> None:
  """Installs minimal stubs for `openai` and `websockets` if unavailable."""
  if importlib.util.find_spec("openai") is None and "openai" not in sys.modules:
    openai_mod = types.ModuleType("openai")

    class OpenAIError(Exception):
      pass

    class APIError(OpenAIError):
      pass

    class APIStatusError(APIError):

      def __init__(self, message: str = "", status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code

    class AsyncOpenAI:

      def __init__(self, **kwargs):
        self.kwargs = kwargs

    openai_mod.OpenAIError = OpenAIError
    openai_mod.APIError = APIError
    openai_mod.APIStatusError = APIStatusError
    openai_mod.AsyncOpenAI = AsyncOpenAI
    sys.modules["openai"] = openai_mod

  if (
      importlib.util.find_spec("websockets") is None
      and "websockets" not in sys.modules
  ):
    ws_mod = types.ModuleType("websockets")
    ws_asyncio = types.ModuleType("websockets.asyncio")
    ws_server = types.ModuleType("websockets.asyncio.server")
    ws_exc = types.ModuleType("websockets.exceptions")

    class ConnectionClosed(Exception):
      pass

    async def _dummy_serve(*args, **kwargs):
      raise RuntimeError("stub websockets server should not run in unit tests")

    ws_server.serve = _dummy_serve
    ws_exc.ConnectionClosed = ConnectionClosed
    ws_asyncio.server = ws_server
    ws_mod.asyncio = ws_asyncio
    ws_mod.exceptions = ws_exc

    sys.modules["websockets"] = ws_mod
    sys.modules["websockets.asyncio"] = ws_asyncio
    sys.modules["websockets.asyncio.server"] = ws_server
    sys.modules["websockets.exceptions"] = ws_exc


_install_missing_dependency_stubs()

import engine  # noqa: E402
import knowledge_loader  # noqa: E402
import prompts  # noqa: E402
import serve  # noqa: E402
import taskbridge  # noqa: E402


def _parse_yaml_with_fallback(text: str) -> dict:
  """Parses `submission.yaml` via PyYAML, falling back to stdlib if absent."""
  if importlib.util.find_spec("yaml") is not None:
    import yaml  # pylint: disable=import-outside-toplevel

    return yaml.safe_load(text)

  # Minimal fallback parser supporting simple mappings, folded scalars (>-),
  # and one-level nested `env:` mappings as used in `submission.yaml`.
  data: dict = {}
  lines = text.splitlines()
  idx = 0
  while idx < len(lines):
    line = lines[idx]
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
      idx += 1
      continue
    key, _, raw_val = line.partition(":")
    key = key.strip()
    val = raw_val.strip()
    idx += 1
    if val in (">-", ">"):
      parts: list[str] = []
      while idx < len(lines) and (
          lines[idx].startswith("  ") or not lines[idx].strip()
      ):
        if lines[idx].strip():
          parts.append(lines[idx].strip())
        idx += 1
      data[key] = " ".join(parts)
    elif val == "":
      nested: dict[str, str] = {}
      while idx < len(lines) and lines[idx].startswith("  "):
        sub = lines[idx].strip()
        if sub and not sub.startswith("#"):
          sk, _, sv = sub.partition(":")
          sv = sv.strip()
          if len(sv) >= 2 and sv[0] == sv[-1] and sv[0] in ("'", '"'):
            sv = sv[1:-1]
          nested[sk.strip()] = sv
        idx += 1
      data[key] = nested
    else:
      if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1]
      data[key] = val
  return data


def _make_reply(
    text: str = "",
    calls: list[tuple[str, str, dict]] | None = None,
    finish: str = "stop",
) -> engine.Reply:
  """Builds a synthetic `engine.Reply` for offline E2E and loop tests."""
  reply = engine.Reply()
  reply.text = text
  reply.finish = "tool_calls" if calls else finish
  for idx, (call_id, name, args) in enumerate(calls or []):
    reply.calls[idx] = {
        "id": call_id,
        "name": name,
        "arguments": json.dumps(args),
        "extra": {},
        "function_extra": {},
    }
  return reply


def _assert_no_consecutive_user_turns(
    test_case: unittest.TestCase, messages: list[dict]
) -> None:
  """Asserts no two consecutive turns in `messages` both have `role == 'user'`."""
  roles = [m.get("role") for m in messages]
  for prev, curr in zip(roles, roles[1:]):
    test_case.assertFalse(
        prev == "user" and curr == "user",
        f"Consecutive user messages detected in conversation roles: {roles}",
    )


class _FakeSession:
  """Minimal async stand-in for `taskbridge.Session` in offline unit tests."""

  def __init__(
      self,
      *,
      time_left_sec: float | None = 3600.0,
      workdir: str = "/app",
      instruction: str = "Test engineering task.",
      limits: dict | None = None,
      mcp_servers: list[dict] | None = None,
  ) -> None:
    self._time_left_sec = time_left_sec
    self.workdir = workdir
    self.instruction = instruction
    self.limits = limits if limits is not None else {"exec_timeout_sec": 600}
    self.mcp_servers: list[dict] = list(mcp_servers or [])
    self.final_message = ""
    self.logs: list[str] = []
    self.exec_calls: list[tuple[str, int]] = []
    self.write_calls: list[tuple[str, str]] = []

  def time_left(self) -> float | None:
    return self._time_left_sec

  async def log(self, text: str) -> None:
    self.logs.append(text)

  async def usage(
      self,
      model: str,
      input_tokens: int = 0,
      output_tokens: int = 0,
      cache_read_tokens: int = 0,
  ) -> None:
    return None

  async def exec(self, command: str, timeout_sec: int = 120) -> dict:
    self.exec_calls.append((command, timeout_sec))
    return {"exit_code": 0, "output": "ok", "timed_out": False}

  async def read_file(self, path: str) -> bytes:
    return b"sample content"

  async def write_file(
      self, path: str, data: bytes | str, append: bool = False
  ) -> int:
    text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else data
    self.write_calls.append((path, text))
    return len(text.encode("utf-8"))


class TestKnowledgeLoader(unittest.TestCase):
  """Tests for local relative knowledge loading and path-traversal defense."""

  def _create_mock_knowledge(self, root: pathlib.Path) -> pathlib.Path:
    kdir = root / "knowledge"
    kdir.mkdir(parents=True, exist_ok=True)
    (kdir / "01_structural_engineering.md").write_text(
        "# Structural Engineering Reference\n\n"
        "Core structural checks for steel and concrete members.\n\n"
        "## Load Combinations (ASCE 7)\n"
        "LRFD governing check: 1.2D + 1.6L + 0.5Lr.\n"
        "```python\n"
        "# Not an H1 title\n"
        "## Not an H2 heading inside code block\n"
        "u = 1.2 * D + 1.6 * L\n"
        "```\n\n"
        "## Deflection Limits\n"
        "Floor live-load deflection limit L/360; total load L/240.\n",
        encoding="utf-8",
    )
    (kdir / "05_units_and_verification.md").write_text(
        "# Units and Verification Snippets\n\n"
        "## SI to US Customary Conversions\n"
        "1 kip = 4.44822 kN; 1 ksi = 6.89476 MPa; 1 ft = 0.3048 m.\n\n"
        "## Excel Formula Audit\n"
        "Inspect openpyxl sheets for #REF!, #DIV/0!, #VALUE!, #NAME?.\n",
        encoding="utf-8",
    )
    return kdir

  def test_empty_and_missing_knowledge_dir(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      missing = pathlib.Path(tmp) / "does_not_exist"
      empty = pathlib.Path(tmp) / "empty_knowledge"
      empty.mkdir()

      for target in (missing, empty):
        with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", target):
          listed = knowledge_loader.list_knowledge()
          self.assertIn("empty", listed.lower())
          read_res = knowledge_loader.read_knowledge("structural")
          self.assertIn("empty", read_res.lower())
          search_res = knowledge_loader.search_knowledge("deflection")
          self.assertIn("empty", search_res.lower())

  def test_mock_knowledge_operations_and_cwd_independence(self) -> None:
    orig_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp_data, tempfile.TemporaryDirectory() as tmp_cwd:
      kdir = self._create_mock_knowledge(pathlib.Path(tmp_data))
      try:
        os.chdir(tmp_cwd)
        with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
          # 1. list_knowledge: sorted filenames, H1, H2 (ignoring code fence), size/lines
          listed = knowledge_loader.list_knowledge()
          self.assertIn("01_structural_engineering.md", listed)
          self.assertIn("05_units_and_verification.md", listed)
          self.assertLess(
              listed.index("01_structural_engineering.md"),
              listed.index("05_units_and_verification.md"),
          )
          self.assertIn("Structural Engineering Reference", listed)
          self.assertIn("Load Combinations (ASCE 7)", listed)
          self.assertIn("Deflection Limits", listed)
          self.assertNotIn("Not an H2 heading inside code block", listed)
          self.assertIn("bytes", listed)
          self.assertIn("lines", listed)

          # 2. read_knowledge: exact, stem, prefix, unique keyword
          for topic in (
              "01_structural_engineering.md",
              "01_structural_engineering",
              "01_structural",
              "structural",
          ):
            text = knowledge_loader.read_knowledge(topic)
            self.assertIn("1.2D + 1.6L", text)
            self.assertIn("L/360", text)

          units_text = knowledge_loader.read_knowledge("05_units")
          self.assertIn("4.44822 kN", units_text)

          # 3. read_knowledge with query ranks matching section first
          filtered = knowledge_loader.read_knowledge(
              "structural", query="deflection L/360"
          )
          self.assertIn("Deflection Limits", filtered)
          self.assertIn("L/360", filtered)

          # 4. read_knowledge honors max_chars truncation
          clipped = knowledge_loader.read_knowledge("structural", max_chars=220)
          self.assertLessEqual(len(clipped), 220)
          self.assertIn("truncated", clipped.lower())

          # 5. search_knowledge finds across files
          found = knowledge_loader.search_knowledge(
              "openpyxl #REF! formula", max_results=3
          )
          self.assertIn("05_units_and_verification.md", found)
          self.assertIn("Excel Formula Audit", found)
      finally:
        os.chdir(orig_cwd)

  def test_knowledge_loader_bool_guard(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      kdir = self._create_mock_knowledge(pathlib.Path(tmp))
      with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
        for flag in (True, False):
          full = knowledge_loader.read_knowledge(
              "01_structural_engineering.md", max_chars=flag
          )
          self.assertNotIn("[... truncated", full)
          self.assertIn("Deflection Limits", full)

          found = knowledge_loader.search_knowledge("load", max_results=flag)
          # Both Load Combinations and Deflection Limits match "load" (2 > 1).
          self.assertIn("showing 2 of 2", found)

  def test_real_knowledge_dir_from_temp_cwd(self) -> None:
    expected = (HARNESS_DIR / "knowledge").resolve()
    self.assertEqual(knowledge_loader.KNOWLEDGE_DIR.resolve(), expected)
    self.assertEqual(knowledge_loader.DEFAULT_MAX_CHARS, 20000)

    orig_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp_cwd:
      try:
        os.chdir(tmp_cwd)
        listed = knowledge_loader.list_knowledge()
        self.assertIsInstance(listed, str)
        self.assertTrue(len(listed) > 0)
        real_md = sorted(expected.glob("*.md")) if expected.is_dir() else []
        if real_md:
          self.assertEqual(
              len(real_md),
              6,
              f"Expected 6 real knowledge files, found {len(real_md)}",
          )
          for md_file in real_md:
            self.assertIn(md_file.name, listed)
            raw_text = md_file.read_text(encoding="utf-8-sig")
            full_out = knowledge_loader.read_knowledge(md_file.name)
            self.assertFalse(
                full_out.startswith("error:"),
                f"Unexpected error reading {md_file.name}: {full_out[:200]}",
            )
            self.assertNotIn(
                "[... truncated",
                full_out,
                f"{md_file.name} was truncated at default max_chars",
            )
            self.assertIn(
                raw_text,
                full_out,
                f"{md_file.name} content was not returned verbatim",
            )
        else:
          self.assertIn("empty", listed.lower())
      finally:
        os.chdir(orig_cwd)

  def test_path_traversal_and_absolute_paths_blocked(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      kdir = self._create_mock_knowledge(pathlib.Path(tmp))
      with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
        bad_topics = [
            "../serve.py",
            "../../etc/passwd",
            "..\\serve.py",
            "C:\\Windows\\win.ini",
            "C:/Windows/win.ini",
            "/etc/passwd",
            "subdir/01_structural_engineering.md",
            "..",
            ".env",
            "",
        ]
        for bad in bad_topics:
          res = knowledge_loader.read_knowledge(bad)
          self.assertTrue(
              res.startswith("error:"),
              f"Expected error for unsafe topic {bad!r}, got: {res!r}",
          )

  def test_symlink_escape_blocked(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      kdir = self._create_mock_knowledge(root)
      outside = root / "secret_outside.md"
      outside.write_text("# Secret\nTOP_SECRET_MARKER\n", encoding="utf-8")

      link = kdir / "99_escape.md"
      symlink_created = False
      try:
        link.symlink_to(outside)
        symlink_created = True
      except OSError:
        symlink_created = False

      with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
        if symlink_created:
          self.assertNotIn("99_escape.md", knowledge_loader.list_knowledge())
          res = knowledge_loader.read_knowledge("99_escape.md")
          self.assertTrue(res.startswith("error:"))
          self.assertNotIn("TOP_SECRET_MARKER", res)
        else:
          fake_escape = kdir / "99_escape.md"
          fake_escape.write_text("# Dummy\n", encoding="utf-8")
          orig_resolve = pathlib.Path.resolve

          def _fake_resolve(self_path: pathlib.Path, strict: bool = False):
            if self_path.name == "99_escape.md":
              return outside.resolve()
            return orig_resolve(self_path, strict=strict)

          with (
              mock.patch.object(pathlib.Path, "resolve", _fake_resolve),
              mock.patch.object(
                  pathlib.Path,
                  "is_symlink",
                  lambda p: p.name == "99_escape.md",
              ),
          ):
            self.assertNotIn("99_escape.md", knowledge_loader.list_knowledge())
            res = knowledge_loader.read_knowledge("99_escape.md")
            self.assertTrue(res.startswith("error:"))


class TestPhaseAgentAndServe(unittest.TestCase):
  """Tests for PhaseAgent permissions, verdicts, deadlines, and 4-phase E2E."""

  def _make_shared_tools(self) -> list[dict]:
    return (
        list(engine.TOOLS)
        + list(serve.KNOWLEDGE_TOOLS)
        + list(engine.MCP_TOOLS)
        + [
            engine.tool("cad__get_layers", "Read CAD layers", []),
            engine.tool("email__send_email", "Send an email", ["to"]),
        ]
    )

  def test_recon_and_auditor_permissions_and_knowledge_tools(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      kdir = pathlib.Path(tmp) / "knowledge"
      kdir.mkdir()
      (kdir / "01_structural.md").write_text(
          "# Structural Guide\n\n## Safety Factors\nMinimum FOS = 1.50.\n",
          encoding="utf-8",
      )

      shared_tools = self._make_shared_tools()
      session = _FakeSession(time_left_sec=10000.0)

      with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
        for role in ("RECON", "AUDITOR-1"):
          agent = serve.PhaseAgent(
              session,
              role_name=role,
              read_only=True,
              shared_mcp={},
              shared_tools=shared_tools,
              mcp_note="",
              deadline_epoch=time.monotonic() + 600.0,
          )
          names = {t["function"]["name"] for t in agent.tools}
          self.assertIn("bash", names)
          self.assertIn("read_file", names)
          self.assertIn("list_knowledge", names)
          self.assertIn("read_knowledge", names)
          self.assertIn("search_knowledge", names)
          self.assertIn("cad__get_layers", names)
          self.assertNotIn("write_file", names)
          self.assertNotIn("edit_file", names)
          self.assertNotIn("email__send_email", names)

          async def _exercise(ag: serve.PhaseAgent):
            w_res = await ag.run_tool(
                "write_file", {"path": "/app/x.txt", "content": "nope"}
            )
            e_res = await ag.run_tool(
                "edit_file",
                {"path": "/app/x.txt", "old_text": "a", "new_text": "b"},
            )
            m_call_res = await ag.run_tool(
                "mcp_call",
                {"tool": "email__send_email", "arguments": {"to": "a@b.c"}},
            )
            m_direct_res = await ag.run_tool(
                "email__send_email", {"to": "a@b.c"}
            )
            lk_res = await ag.run_tool("list_knowledge", {})
            sk_res = await ag.run_tool("search_knowledge", {"query": "FOS"})
            rk_res = await ag.run_tool(
                "read_knowledge",
                {"topic": "structural", "query": "Safety Factors"},
            )
            return (
                w_res,
                e_res,
                m_call_res,
                m_direct_res,
                lk_res,
                sk_res,
                rk_res,
            )

          (
              w_res,
              e_res,
              m_call_res,
              m_direct_res,
              lk_res,
              sk_res,
              rk_res,
          ) = asyncio.run(_exercise(agent))

          self.assertIn("disabled", w_res)
          self.assertIn("disabled", e_res)
          self.assertIn("blocked", m_call_res)
          self.assertIn("blocked", m_direct_res)
          self.assertIn("01_structural.md", lk_res)
          self.assertIn("Safety Factors", sk_res)
          self.assertIn("1.50", rk_res)
          self.assertEqual(session.exec_calls, [])
          self.assertEqual(session.write_calls, [])

  def test_mutating_mcp_hint_boundaries(self) -> None:
    read_only_names = [
        "get_output",
        "read_input",
        "compute_load",
        "list_outputs",
        "inspect_throughput",
        "check_repute",
        "get_dispute",
        "get_dispatch",
        "getOutput",
        "readInput",
        "computeLoad",
        "listOutputs",
        "inspectThroughput",
        "GET_OUTPUT",
        "READ_INPUT",
        "COMPUTE_LOAD",
        "sim__compute_load",
        "calc__get_output",
        "net__inspect_throughput",
        # Server names containing mutating words must NOT block read-only tools:
        "cad_edit__get_layers",
        "open_api__get_spec",
        "post_office__read_inbox",
        "put_store__list_outputs",
    ]
    for name in read_only_names:
      self.assertFalse(
          serve._is_mutating_mcp_tool(name),
          f"Read-only tool {name!r} was falsely flagged as mutating",
      )

    mutating_names = [
        "put_record",
        "http_put",
        "putItem",
        "httpPut",
        "httpPUT",
        "HTTP_PUT",
        "httpPOST",
        "httpDELETE",
        "create_issue",
        "create_item",
        "update_sheet",
        "update_row",
        "send_email",
        "send_mail",
        "write_doc",
        "delete_row",
        "delete_entry",
        "submit_form",
        "save_file",
        "post_comment",
        "set_value",
        "add_row",
        "patch_row",
        "patchRow",
        "upsert_item",
        "merge_pr",
        "upload_file",
        "publish_release",
        "rename_file",
        "move_file",
        "replace_text",
        "assign_task",
        "cancel_run",
        "revoke_token",
        "docs__httpPUT",
        "sheet__patch_row",
        "repo__merge_pr",
        "api__put_record",
        "api__putItem",
    ]
    for name in mutating_names:
      self.assertTrue(
          serve._is_mutating_mcp_tool(name),
          f"Mutating tool {name!r} was NOT flagged as mutating",
      )

    class _StubServer:

      async def call(self, tool_name: str, arguments: dict) -> str:
        return f"ran:{tool_name}"

    stub_server = _StubServer()
    shared_mcp = {
        "cad_edit__get_layers": (stub_server, {"name": "get_layers"}),
        "open_api__get_spec": (stub_server, {"name": "get_spec"}),
        "calc__get_output": (stub_server, {"name": "get_output"}),
        "sim__compute_load": (stub_server, {"name": "compute_load"}),
        "docs__httpPUT": (stub_server, {"name": "httpPUT"}),
        "sheet__patch_row": (stub_server, {"name": "patch_row"}),
        "repo__merge_pr": (stub_server, {"name": "merge_pr"}),
    }
    shared_tools = list(engine.TOOLS) + list(engine.MCP_TOOLS) + [
        engine.tool(k, k, []) for k in shared_mcp
    ]
    session = _FakeSession(time_left_sec=10000.0)
    recon = serve.PhaseAgent(
        session,
        role_name="RECON",
        read_only=True,
        shared_mcp=shared_mcp,
        shared_tools=shared_tools,
        mcp_note="",
        deadline_epoch=time.monotonic() + 600.0,
    )
    tool_names = {t["function"]["name"] for t in recon.tools}
    for allowed in (
        "cad_edit__get_layers",
        "open_api__get_spec",
        "calc__get_output",
        "sim__compute_load",
    ):
      self.assertIn(allowed, tool_names)
    for blocked in ("docs__httpPUT", "sheet__patch_row", "repo__merge_pr"):
      self.assertNotIn(blocked, tool_names)

    async def _run_checks():
      ok_srv = await recon.run_tool("cad_edit__get_layers", {})
      ok_spec = await recon.run_tool(
          "mcp_call", {"tool": "open_api__get_spec", "arguments": {}}
      )
      bad_put = await recon.run_tool(
          "mcp_call", {"tool": "docs__httpPUT", "arguments": {}}
      )
      bad_patch = await recon.run_tool("sheet__patch_row", {})
      bad_merge = await recon.run_tool("repo__merge_pr", {})
      return ok_srv, ok_spec, bad_put, bad_patch, bad_merge

    ok_srv, ok_spec, bad_put, bad_patch, bad_merge = asyncio.run(_run_checks())
    self.assertEqual(ok_srv, "ran:get_layers")
    self.assertEqual(ok_spec, "ran:get_spec")
    self.assertIn("blocked", bad_put)
    self.assertIn("blocked", bad_patch)
    self.assertIn("blocked", bad_merge)

  def test_pass_verdict_variants(self) -> None:
    valid_passes = [
        "PASS",
        "PASS.",
        "PASS!",
        "`PASS`",
        "**PASS**",
        "**`PASS`**",
        "  **`PASS`.**  \n",
        "pass",
    ]
    for text in valid_passes:
      self.assertTrue(
          serve._is_pass_verdict(text),
          f"Expected PASS verdict for {text!r}",
      )

    non_passes = [
        "PASS with 1 minor fix",
        "PASS\n1. [OPTIMIZATION] reduce cable size",
        "1. [CRITICAL-SAFETY] FOS < 1.5",
        "NOT PASS",
        "PASSED",
        "",
    ]
    for text in non_passes:
      self.assertFalse(
          serve._is_pass_verdict(text),
          f"Expected non-PASS verdict for {text!r}",
      )

  def test_fix_deadline_reserves_budget_for_next_audit_round(self) -> None:
    # Round 1 of 2: must leave >= 2 * MIN_PHASE_SEC so AUDITOR-2 is not skipped.
    for rem in (1000.0, 3600.0, 600.0):
      budget = serve._compute_fix_budget(
          rem_after=rem, round_idx=1, max_rounds=2, min_phase_sec=180
      )
      self.assertIsNotNone(budget)
      self.assertGreater(budget, 0.0)
      self.assertGreaterEqual(rem - budget, 2 * 180)

    # Final round (2 of 2): only needs 1 * MIN_PHASE_SEC wrap-up reserve.
    final_budget = serve._compute_fix_budget(
        rem_after=1000.0, round_idx=2, max_rounds=2, min_phase_sec=180
    )
    self.assertEqual(final_budget, 820.0)

    # Unlimited session stays None.
    self.assertIsNone(
        serve._compute_fix_budget(
            rem_after=None, round_idx=1, max_rounds=2, min_phase_sec=180
        )
    )

  def test_finish_then_continue_existing_never_has_consecutive_user_messages(
      self,
  ) -> None:
    # Case A: ENGINEER hits left <= finish_margin (including 0.0 <= 0.0), calls
    # finish(), then resumes with continue_existing=True for ENGINEER-FIX-1.
    session = _FakeSession(time_left_sec=10000.0)
    engineer = serve.PhaseAgent(
        session,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() - 1.0,  # left == 0.0, finish_margin == 0.0
    )
    observed_snapshots: list[list[dict]] = []
    call_idx = {"n": 0}

    async def _fake_complete(self_agent, **kwargs):
      observed_snapshots.append([dict(m) for m in self_agent.messages])
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      call_idx["n"] += 1
      if call_idx["n"] == 1:
        # Called inside finish() — NOT a normal tool turn!
        self.assertEqual(kwargs.get("tool_choice"), "none")
        return _make_reply(text="Partial baseline written to /app/out.xlsx")
      return _make_reply(text="Fixed all audit findings in /app/out.xlsx")

    async def _run_case_a():
      with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete):
        first = await engineer.run_phase(
            "SYS", "Build deliverable", update_final_message=True
        )
        engineer.role_name = "ENGINEER-FIX-1"
        engineer.deadline_epoch = time.monotonic() + 1800.0
        second = await engineer.run_phase(
            "",
            "Fix item 1: update FOS check",
            continue_existing=True,
            update_final_message=True,
        )
        return first, second

    first, second = asyncio.run(_run_case_a())
    self.assertIn("Partial baseline", first)
    self.assertIn("Fixed all audit findings", second)
    self.assertEqual(len(observed_snapshots), 2)
    _assert_no_consecutive_user_turns(self, engineer.messages)

    # Case B: First complete() raises CutOff AND finish()'s complete() also raises CutOff,
    # then ENGINEER-FIX-1 resumes with continue_existing=True.
    session_b = _FakeSession(time_left_sec=10000.0)
    eng_b = serve.PhaseAgent(
        session_b,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 1800.0,
    )
    calls_b = {"n": 0}

    async def _fake_complete_b(self_agent, **kwargs):
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      calls_b["n"] += 1
      if calls_b["n"] <= 2:
        raise engine.CutOff()
      return _make_reply(text="Recovered in fix round")

    async def _run_case_b():
      with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete_b):
        await eng_b.run_phase(
            "SYS", "Build deliverable", update_final_message=True
        )
        eng_b.role_name = "ENGINEER-FIX-1"
        eng_b.deadline_epoch = time.monotonic() + 1800.0
        return await eng_b.run_phase(
            "",
            "Fix item 1: complete deliverable",
            continue_existing=True,
            update_final_message=True,
        )

    recovered = asyncio.run(_run_case_b())
    self.assertEqual(recovered, "Recovered in fix round")
    self.assertEqual(calls_b["n"], 3)
    _assert_no_consecutive_user_turns(self, eng_b.messages)

  def test_four_phase_e2e_flow_recon_engineer_audit_fix_pass(self) -> None:
    session = _FakeSession(
        time_left_sec=21600.0,
        instruction="Design beam and write /app/report.md.",
    )
    phase_trace: list[str] = []
    phase_turn: dict[str, int] = {}

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      role = self_agent.role_name
      turn = phase_turn.get(role, 0) + 1
      phase_turn[role] = turn
      if turn == 1:
        phase_trace.append(role)

      if role == "RECON":
        if turn == 1:
          return _make_reply(calls=[("c_r1", "list_knowledge", {})])
        return _make_reply(text="Brief: deliver /app/report.md with FOS >= 1.5")

      if role == "ENGINEER":
        if turn == 1:
          return _make_reply(
              calls=[(
                  "c_e1",
                  "write_file",
                  {"path": "/app/report.md", "content": "Draft v1"},
              )]
          )
        return _make_reply(text="Delivered /app/report.md (draft v1)")

      if role == "AUDITOR-1":
        if turn == 1:
          return _make_reply(
              calls=[("c_a1", "search_knowledge", {"query": "safety"})]
          )
        return _make_reply(
            text="1. [CRITICAL-SAFETY] Include computed FOS >= 1.5 in report."
        )

      if role == "ENGINEER-FIX-1":
        if turn == 1:
          return _make_reply(
              calls=[(
                  "c_f1",
                  "write_file",
                  {"path": "/app/report.md", "content": "Final v2 FOS=1.65"},
              )]
          )
        return _make_reply(text="Updated /app/report.md with FOS=1.65")

      if role == "AUDITOR-2":
        return _make_reply(text="**`PASS`**")

      raise AssertionError(f"Unexpected role/turn: {role} #{turn}")

    with (
        mock.patch.object(serve, "MAX_AUDIT_ROUNDS", 2),
        mock.patch.object(
            engine.Agent,
            "connect_mcp",
            new=mock.AsyncMock(return_value=""),
        ),
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
    ):
      result = asyncio.run(serve.solve(session))

    self.assertEqual(
        phase_trace,
        ["RECON", "ENGINEER", "AUDITOR-1", "ENGINEER-FIX-1", "AUDITOR-2"],
    )
    self.assertEqual(result, "Updated /app/report.md with FOS=1.65")
    self.assertEqual(
        session.final_message, "Updated /app/report.md with FOS=1.65"
    )
    self.assertEqual(
        session.write_calls,
        [
            ("/app/report.md", "Draft v1"),
            ("/app/report.md", "Final v2 FOS=1.65"),
        ],
    )

  def test_three_tier_reasoning_effort_across_four_phases(self) -> None:
    session = _FakeSession(
        time_left_sec=21600.0,
        instruction="Size feeder and write /app/calc.md.",
    )
    efforts_by_role: dict[str, dict] = {}

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      role = self_agent.role_name
      efforts_by_role[role] = dict(self_agent.effort)
      if role == "RECON":
        return _make_reply(text="Brief ready.")
      if role == "ENGINEER":
        return _make_reply(text="Baseline delivered.")
      if role == "AUDITOR-1":
        return _make_reply(text="1. [OPTIMIZATION] Reduce cable size safely.")
      if role == "ENGINEER-FIX-1":
        return _make_reply(text="Optimized cable size cleanly.")
      if role == "AUDITOR-2":
        return _make_reply(text="PASS")
      raise AssertionError(f"Unexpected role: {role}")

    with (
        mock.patch.object(serve, "MAX_AUDIT_ROUNDS", 2),
        mock.patch.object(
            engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")
        ),
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
    ):
      result = asyncio.run(serve.solve(session))

    self.assertEqual(result, "Optimized cable size cleanly.")
    self.assertEqual(serve.RECON_EFFORT, "medium")
    self.assertEqual(serve.ENGINEER_EFFORT, "high")
    self.assertEqual(serve.AUDIT_EFFORT, "high")
    self.assertEqual(serve.RECON_MAX_TURNS, 25)
    self.assertEqual(serve.ENGINEER_MAX_TURNS, 240)
    self.assertEqual(serve.AUDITOR_MAX_TURNS, 45)
    self.assertEqual(serve.FIX_MAX_TURNS, 60)
    self.assertEqual(serve.MAX_AUDIT_ROUNDS, 1)
    self.assertEqual(efforts_by_role["RECON"], {"reasoning_effort": "medium"})
    self.assertEqual(
        efforts_by_role["ENGINEER"], {"reasoning_effort": "high"}
    )
    self.assertEqual(efforts_by_role["AUDITOR-1"], {"reasoning_effort": "high"})
    self.assertEqual(
        efforts_by_role["ENGINEER-FIX-1"], {"reasoning_effort": "high"}
    )
    self.assertEqual(efforts_by_role["AUDITOR-2"], {"reasoning_effort": "high"})

    joined_logs = "\n".join(session.logs)
    self.assertIn("phase[RECON]: starting", joined_logs)
    self.assertIn("effort=medium, max_turns=25", joined_logs)
    self.assertIn("effort=high, max_turns=240", joined_logs)
    self.assertIn("effort=high, max_turns=45", joined_logs)
    self.assertIn("effort=high, max_turns=60", joined_logs)

  def test_empty_effort_consistent_in_init_and_set_effort(self) -> None:
    session = _FakeSession(time_left_sec=10000.0)

    # Omitting reasoning_effort keeps engine.Agent default.
    default_agent = serve.PhaseAgent(
        session,
        role_name="RECON",
        read_only=True,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 600.0,
    )
    self.assertEqual(default_agent.effort, {"reasoning_effort": engine.EFFORT})

    # Passing empty string, whitespace, or None clears self.effort consistently.
    for empty_val in ("", "   ", None):
      ag = serve.PhaseAgent(
          session,
          role_name="RECON",
          read_only=True,
          shared_mcp={},
          shared_tools=list(engine.TOOLS),
          mcp_note="",
          deadline_epoch=time.monotonic() + 600.0,
          reasoning_effort=empty_val,
      )
      self.assertEqual(ag.effort, {})
      ag.set_effort("medium")
      self.assertEqual(ag.effort, {"reasoning_effort": "medium"})
      ag.set_effort(empty_val)
      self.assertEqual(ag.effort, {})

    # Empty RECON_EFFORT inside solve() runs RECON with {} (never falls back to high).
    e2e_session = _FakeSession(time_left_sec=21600.0)
    seen: dict[str, dict] = {}

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      seen[self_agent.role_name] = dict(self_agent.effort)
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief.")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Delivered.")
      return _make_reply(text="PASS")

    with (
        mock.patch.object(serve, "RECON_EFFORT", ""),
        mock.patch.object(
            engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")
        ),
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
    ):
      asyncio.run(serve.solve(e2e_session))

    self.assertEqual(seen["RECON"], {})
    self.assertEqual(seen["ENGINEER"], {"reasoning_effort": "high"})
    self.assertEqual(seen["AUDITOR-1"], {"reasoning_effort": "high"})
    self.assertIn("effort=none, max_turns=25", "\n".join(e2e_session.logs))

  def test_drop_effort_latch_stays_disabled_in_engineer_fix(self) -> None:
    session = _FakeSession(time_left_sec=10000.0)
    agent = serve.PhaseAgent(
        session,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 3600.0,
        reasoning_effort="medium",
    )
    self.assertEqual(agent.effort, {"reasoning_effort": "medium"})
    self.assertFalse(agent._effort_dropped)

    dropped = agent.drop_effort("400 unsupported parameter: reasoning_effort")
    self.assertTrue(dropped)
    self.assertTrue(agent._effort_dropped)
    self.assertEqual(agent.effort, {})

    # Promoting to ENGINEER-FIX with AUDIT_EFFORT must NOT re-enable effort.
    agent.set_effort("high")
    self.assertEqual(agent.effort, {})

    # End-to-end check inside solve(): once ENGINEER drops effort, AUDITOR and
    # ENGINEER-FIX stay with empty effort dict.
    e2e_session = _FakeSession(time_left_sec=21600.0)
    observed: dict[str, dict] = {}

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      role = self_agent.role_name
      if role == "ENGINEER":
        self_agent.drop_effort("400 unknown field reasoning_effort")
      observed[role] = dict(self_agent.effort)
      if role == "RECON":
        return _make_reply(text="Brief.")
      if role == "ENGINEER":
        return _make_reply(text="Delivered.")
      if role == "AUDITOR-1":
        return _make_reply(text="1. [CONSISTENCY] Align table 2.")
      if role == "ENGINEER-FIX-1":
        return _make_reply(text="Aligned table 2.")
      if role == "AUDITOR-2":
        return _make_reply(text="PASS")
      raise AssertionError(f"Unexpected role: {role}")

    with (
        mock.patch.object(serve, "MAX_AUDIT_ROUNDS", 2),
        mock.patch.object(
            engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")
        ),
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
    ):
      asyncio.run(serve.solve(e2e_session))

    self.assertEqual(observed["ENGINEER"], {})
    self.assertEqual(observed["AUDITOR-1"], {})
    self.assertEqual(observed["ENGINEER-FIX-1"], {})
    self.assertEqual(observed["AUDITOR-2"], {})

  def test_max_turns_soft_warning_and_finish_without_consecutive_users(
      self,
  ) -> None:
    session = _FakeSession(time_left_sec=10000.0)
    engineer = serve.PhaseAgent(
        session,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 3600.0,
        reasoning_effort="medium",
    )
    tool_calls_seen = {"n": 0}
    finish_prompts: list[str] = []

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      if kwargs.get("tool_choice") == "none":
        finish_prompts.append(self_agent.messages[-1]["content"])
        return _make_reply(text="Wrapped up cleanly at turn budget.")
      if self_agent.role_name == "ENGINEER-FIX-1":
        return _make_reply(text="Applied follow-up fix cleanly.")
      tool_calls_seen["n"] += 1
      return _make_reply(
          calls=[(f"tc_{tool_calls_seen['n']}", "list_knowledge", {})]
      )

    async def _exercise():
      with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete):
        first = await engineer.run_phase(
            "SYS",
            "Execute work",
            update_final_message=True,
            max_turns=3,
        )
        engineer.role_name = "ENGINEER-FIX-1"
        engineer.set_effort("high")
        second = await engineer.run_phase(
            "",
            "Apply fix item 1",
            continue_existing=True,
            update_final_message=True,
            max_turns=5,
        )
        return first, second

    first, second = asyncio.run(_exercise())
    self.assertEqual(tool_calls_seen["n"], 3)
    self.assertEqual(first, "Wrapped up cleanly at turn budget.")
    self.assertEqual(second, "Applied follow-up fix cleanly.")
    self.assertEqual(session.final_message, "Applied follow-up fix cleanly.")
    self.assertEqual(len(finish_prompts), 1)
    self.assertIn("Turn budget (3)", finish_prompts[0])
    _assert_no_consecutive_user_turns(self, engineer.messages)

    tool_msgs = [
        m["content"] for m in engineer.messages if m.get("role") == "tool"
    ]
    self.assertEqual(len(tool_msgs), 3)
    self.assertIn("2 tool turn(s) remaining", tool_msgs[0])
    self.assertIn("1 tool turn(s) remaining", tool_msgs[1])
    self.assertNotIn("0 tool turn(s) remaining", tool_msgs[2])

    # Non-delivery phase hitting max_turns must NOT overwrite raw final_message.
    recon = serve.PhaseAgent(
        session,
        role_name="RECON",
        read_only=True,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 600.0,
        reasoning_effort="medium",
    )

    async def _recon_complete(self_agent: serve.PhaseAgent, **kwargs):
      _assert_no_consecutive_user_turns(self, self_agent.messages)
      if kwargs.get("tool_choice") == "none":
        return _make_reply(text="RECON brief on turn cap")
      return _make_reply(calls=[("r1", "list_knowledge", {})])

    with mock.patch.object(serve.PhaseAgent, "complete", _recon_complete):
      brief = asyncio.run(
          recon.run_phase(
              "SYS",
              "Inspect workspace",
              update_final_message=False,
              max_turns=1,
          )
      )
    self.assertEqual(brief, "RECON brief on turn cap")
    self.assertEqual(session.final_message, "Applied follow-up fix cleanly.")

  def test_max_tools_128_boundary_with_knowledge_tools(self) -> None:
    def _run_with_mcp_count(count: int) -> tuple[list[dict], str]:
      session = _FakeSession(
          time_left_sec=21600.0,
          mcp_servers=[{"name": "s", "url": "http://127.0.0.1:8000/mcp/"}],
      )

      class _FakeMCPServer:

        def __init__(self, sess, spec):
          self.name = spec["name"]
          self.tools = [
              {
                  "name": f"t{i}",
                  "description": "d",
                  "inputSchema": {"type": "object", "properties": {}},
              }
              for i in range(count)
          ]

        async def start(self) -> None:
          return None

      agent = engine.Agent(session)
      agent.tools = serve._with_knowledge_tools(agent.tools)
      with mock.patch.object(engine, "MCPServer", _FakeMCPServer):
        note = asyncio.run(agent.connect_mcp())
      return agent.tools, note

    # 4 built-in + 3 knowledge + 121 MCP = 128 -> direct mode fits MAX_TOOLS.
    tools_121, note_121 = _run_with_mcp_count(121)
    self.assertEqual(len(tools_121), engine.MAX_TOOLS)
    self.assertEqual(note_121, engine.MCP_DIRECT)

    # 4 built-in + 3 knowledge + 122 MCP = 129 > 128 -> catalog mode (mcp_find/mcp_call).
    tools_122, note_122 = _run_with_mcp_count(122)
    self.assertLessEqual(len(tools_122), engine.MAX_TOOLS)
    self.assertEqual(len(tools_122), 4 + 3 + 2)
    self.assertIn("mcp_find", note_122)

  def test_engineer_gets_full_tools_and_knowledge(self) -> None:
    session = _FakeSession(time_left_sec=10000.0)
    agent = serve.PhaseAgent(
        session,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 3600.0,
    )
    names = {t["function"]["name"] for t in agent.tools}
    for expected in (
        "bash",
        "read_file",
        "write_file",
        "edit_file",
        "list_knowledge",
        "read_knowledge",
        "search_knowledge",
    ):
      self.assertIn(expected, names)

  def test_phase_deadlines_none_time_left_and_final_message_isolation(
      self,
  ) -> None:
    session = _FakeSession(time_left_sec=18000.0)
    agent = serve.PhaseAgent(
        session,
        role_name="RECON",
        read_only=True,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=time.monotonic() + 210.0,
    )
    agent.finish_margin = 180.0
    asyncio.run(agent.bash("echo hi", timeout_sec=500))
    self.assertEqual(len(session.exec_calls), 1)
    _, used_timeout = session.exec_calls[0]
    self.assertLessEqual(used_timeout, 35)
    self.assertGreaterEqual(used_timeout, 1)

    unlimited_session = _FakeSession(time_left_sec=None)
    unlimited_agent = serve.PhaseAgent(
        unlimited_session,
        role_name="ENGINEER",
        read_only=False,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=None,
    )
    self.assertIsNone(unlimited_agent._phase_left())
    self.assertIsNone(unlimited_agent.session.time_left())
    asyncio.run(unlimited_agent.bash("echo unlimited", timeout_sec=120))
    self.assertEqual(unlimited_session.exec_calls[-1][1], 120)

    unlimited_agent.deadline_epoch = time.monotonic() + 500.0
    phase_left = unlimited_agent.session.time_left()
    self.assertIsNotNone(phase_left)
    self.assertLessEqual(phase_left, 500.0)

    session.final_message = "ENGINEER_VERIFIED_SUMMARY"
    agent._update_final_message = False
    agent.session.final_message = "AUDITOR_DRAFT"
    self.assertEqual(session.final_message, "ENGINEER_VERIFIED_SUMMARY")
    self.assertEqual(agent.session.final_message, "AUDITOR_DRAFT")

    agent._update_final_message = True
    agent.session.final_message = "UPDATED_DELIVERY_SUMMARY"
    self.assertEqual(session.final_message, "UPDATED_DELIVERY_SUMMARY")

    for attr in (
        "complete",
        "finish",
        "compact",
        "estimate_prompt_tokens",
        "compact_at",
        "output_ceiling",
        "output_limit",
        "stream",
    ):
      self.assertTrue(hasattr(agent, attr), f"Missing engine.Agent attr {attr}")

  def test_short_task_uses_single_phase_engine_agent(self) -> None:
    for budget in (420.0, 600.0):
      session = _FakeSession(time_left_sec=budget)
      with mock.patch.object(
          engine.Agent, "run", new=mock.AsyncMock(return_value="done")
      ) as mock_run:
        res = asyncio.run(serve.solve(session))
        self.assertEqual(res, "done")
        mock_run.assert_awaited_once()

  def test_prompts_mention_knowledge_tools(self) -> None:
    for role_prompt in (
        prompts.RECON_SYSTEM,
        prompts.ENGINEER_SYSTEM,
        prompts.AUDITOR_SYSTEM,
    ):
      self.assertIn("list_knowledge", role_prompt)
      self.assertIn("search_knowledge", role_prompt)
      self.assertIn("read_knowledge", role_prompt)

    # Verify the 7 V2.1 + 4 V2.2 + 3 V2.3 universal engineering principles are encoded cleanly.
    self.assertIn("PropertySet", prompts.RECON_SYSTEM)
    self.assertIn("atomic", prompts.RECON_SYSTEM.lower())
    self.assertIn("max / min > 1.10", prompts.RECON_SYSTEM)
    self.assertIn("re-entrant corners", prompts.RECON_SYSTEM)
    self.assertIn("physical values", prompts.RECON_SYSTEM)
    self.assertIn("parent-section", prompts.RECON_SYSTEM)
    self.assertIn(
        "Loaded/Windward-Face Direction Precedence", prompts.RECON_SYSTEM
    )

    self.assertIn("L / (N - 1)", prompts.ENGINEER_SYSTEM)
    self.assertIn("uniform averages", prompts.ENGINEER_SYSTEM)
    self.assertIn("3–5%", prompts.ENGINEER_SYSTEM)
    self.assertIn("re-entrant corners", prompts.ENGINEER_SYSTEM)
    self.assertIn("max / min > 1.10", prompts.ENGINEER_SYSTEM)
    self.assertIn("physical values", prompts.ENGINEER_SYSTEM)
    self.assertIn(
        "Loaded/Windward-Face Direction Precedence", prompts.ENGINEER_SYSTEM
    )
    self.assertIn(
        "Reporting Averages != Solver Inputs", prompts.ENGINEER_SYSTEM
    )
    self.assertIn(
        "No Thousands-Separator Commas in Registers", prompts.ENGINEER_SYSTEM
    )
    self.assertIn(
        "Hard Geometric & Schema Invariants Inside Optimizer",
        prompts.ENGINEER_SYSTEM,
    )
    self.assertIn(
        "No Unverified Credit Beyond Spec Scope", prompts.ENGINEER_SYSTEM
    )
    self.assertIn(
        "Full Overhead Clear-Height & Upper-Boundary Headroom",
        prompts.ENGINEER_SYSTEM,
    )

    self.assertIn("Zero-Fitting Mandate", prompts.AUDITOR_SYSTEM)
    self.assertIn("L / (N - 1)", prompts.AUDITOR_SYSTEM)
    self.assertIn("Bidirectional Source-to-Register Audit", prompts.AUDITOR_SYSTEM)
    self.assertIn("Backward (source -> deliverables)", prompts.AUDITOR_SYSTEM)
    self.assertIn("max / min > 1.10", prompts.AUDITOR_SYSTEM)
    self.assertIn("re-entrant corners", prompts.AUDITOR_SYSTEM)
    self.assertIn(
        "Loaded/Windward-Face Direction Precedence", prompts.AUDITOR_SYSTEM
    )
    self.assertIn("Reporting Averages != Solver Inputs", prompts.AUDITOR_SYSTEM)
    self.assertIn("MUST NOT reply `PASS`", prompts.AUDITOR_SYSTEM)
    self.assertIn(
        "No Thousands-Separator Commas in Registers", prompts.AUDITOR_SYSTEM
    )
    self.assertIn(
        "Hard Geometric & Schema Invariants Inside Optimizer",
        prompts.AUDITOR_SYSTEM,
    )
    self.assertIn(
        "No Unverified Credit Beyond Spec Scope", prompts.AUDITOR_SYSTEM
    )
    self.assertIn(
        "Full Overhead Clear-Height & Upper-Boundary Headroom",
        prompts.AUDITOR_SYSTEM,
    )

    self.assertIn("Pinned critical warnings", prompts.SUMMARY_PROMPT)
    self.assertIn("max / min > 1.10", prompts.SUMMARY_PROMPT)


class TestSubmissionComplianceAndHygiene(unittest.TestCase):
  """Tests for submission.yaml schema, hygiene, line endings, and py_compile."""

  def test_submission_yaml_schema_matches_ple_kit(self) -> None:
    sub_path = HARNESS_DIR / "submission.yaml"
    self.assertTrue(sub_path.is_file(), "submission.yaml is missing")

    raw_bytes = sub_path.read_bytes()
    self.assertLessEqual(
        len(raw_bytes),
        16 * 1024,
        "submission.yaml exceeds 16 KiB limit",
    )
    text = raw_bytes.decode("utf-8")
    data = _parse_yaml_with_fallback(text)
    self.assertIsInstance(data, dict)

    allowed_keys = {
        "name",
        "model_api",
        "model_base_url",
        "install",
        "serve",
        "env",
    }
    self.assertTrue(
        set(data.keys()).issubset(allowed_keys),
        f"Unexpected keys in submission.yaml: {set(data.keys()) - allowed_keys}",
    )
    self.assertNotIn("secrets", data)
    self.assertNotIn("egress", data)

    name = data.get("name", "")
    self.assertRegex(name, r"^[a-z0-9][a-z0-9-]{1,38}$")

    model_api = data.get("model_api", "")
    self.assertEqual(
        model_api,
        "google-cloud/gemini-4-neon",
        f"Expected google-cloud/gemini-4-neon, got {model_api!r}",
    )

    serve_cmd = data.get("serve", "")
    self.assertTrue(isinstance(serve_cmd, str) and serve_cmd.strip())
    serve_words = shlex.split(serve_cmd, comments=True)
    self.assertTrue(serve_words)
    serve_src_args = [w for w in serve_words if w.startswith("{src}/")]
    self.assertTrue(
        any(w == "{src}/serve.py" for w in serve_src_args),
        f"serve must point to {{src}}/serve.py, got {serve_cmd!r}",
    )
    for rel in serve_src_args:
      target = HARNESS_DIR / rel.removeprefix("{src}/")
      self.assertTrue(
          target.is_file(), f"Missing target referenced in serve: {rel}"
      )

    install_cmd = data.get("install", "")
    if install_cmd:
      for word in shlex.split(install_cmd, comments=True):
        if word.startswith("{src}/"):
          target = HARNESS_DIR / word.removeprefix("{src}/")
          self.assertTrue(
              target.is_file(), f"Missing target referenced in install: {word}"
          )

    env = data.get("env") or {}
    self.assertIsInstance(env, dict)
    reserved = {
        "PORT",
        "HOME",
        "USER",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "NODE_USE_ENV_PROXY",
        "MODEL_API",
        "MODEL_NAME",
        "MODEL_BASE_URL",
        "MODEL_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_API_KEY",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_API_KEY",
        "GOOGLE_GEMINI_BASE_URL",
        "GEMINI_API_KEY",
    }
    for k, v in env.items():
      self.assertRegex(k, r"^[A-Z_][A-Z0-9_]{0,63}$")
      self.assertNotIn(k, reserved)
      self.assertIsInstance(v, str)
      self.assertNotIn("${", v)
      self.assertNotIn("\n", v)

    expected_v26_env = {
        "MAX_OUTPUT_TOKENS": "48000",
        "COMPACT_AT_TOKENS": "650000",
        "RECON_EFFORT": "medium",
        "ENGINEER_EFFORT": "high",
        "AUDIT_EFFORT": "high",
        "RECON_MAX_TURNS": "25",
        "ENGINEER_MAX_TURNS": "240",
        "AUDITOR_MAX_TURNS": "45",
        "FIX_MAX_TURNS": "60",
        "MAX_AUDIT_ROUNDS": "1",
        "PLAN_TIME_SHARE": "0.08",
        "AUDIT_TIME_SHARE": "0.20",
        "RETRY_MAX_ATTEMPTS": "12",
        "RETRY_MAX_WAIT_SEC": "180",
    }
    self.assertNotIn("WORK_EFFORT", env)
    for key, val in expected_v26_env.items():
      self.assertEqual(
          env.get(key), val, f"Expected env.{key}={val!r}, got {env.get(key)!r}"
      )

    ple_kit_root = HARNESS_DIR.parent / "ple-kit"
    if (
        importlib.util.find_spec("yaml") is not None
        and (ple_kit_root / "kit" / "spec.py").is_file()
    ):
      if str(ple_kit_root) not in sys.path:
        sys.path.insert(0, str(ple_kit_root))
      from kit import spec as kit_spec  # pylint: disable=import-outside-toplevel

      parsed = kit_spec.load(HARNESS_DIR)
      self.assertEqual(parsed.name, name)
      self.assertEqual(kit_spec.local_only(parsed.model), "")

  def test_no_hardcoded_paths_api_keys_or_crlf(self) -> None:
    hardcoded_path_re = re.compile(r"(?<![A-Za-z])[CD]:[\\/]|/" r"mnt/", re.I)
    api_key_re = re.compile(
        r"(?<![A-Za-z0-9])(?:sk-(?:ant-|proj-)?|hf_|AIza|gh[pousr]_|xox[baprs]-)"
        r"|-----BEGIN [A-Z ]{0,64}PRIVATE KEY-----"
    )
    vietnamese_diacritic_re = re.compile(
        r"[\u1E00-\u1EFF"
        r"\u0102\u0103\u0110\u0111\u0128\u0129\u0168\u0169\u01A0\u01A1\u01AF\u01B0"
        r"\u00C0-\u00C3\u00C8-\u00CA\u00CC\u00CD\u00D2-\u00D5\u00D9\u00DA\u00DD"
        r"\u00E0-\u00E3\u00E8-\u00EA\u00EC\u00ED\u00F2-\u00F5\u00F9\u00FA\u00FD]"
    )

    self.assertTrue((HARNESS_DIR / "README.md").is_file(), "README.md missing")
    self.assertTrue((HARNESS_DIR / "LICENSE").is_file(), "LICENSE missing")
    self.assertFalse(
        (HARNESS_DIR / "ARCHITECTURE.md").exists(),
        "Internal ARCHITECTURE.md must not remain in the submission repo",
    )
    gitignore_text = (HARNESS_DIR / ".gitignore").read_text(encoding="utf-8")
    self.assertIn(".env.*", gitignore_text)

    scanned_all_crlf = 0
    scanned_hygiene = 0
    for path in sorted(HARNESS_DIR.rglob("*")):
      if not path.is_file():
        continue
      rel_parts = path.relative_to(HARNESS_DIR).parts
      if any(part in ("__pycache__", ".git", "artifacts") for part in rel_parts):
        continue

      # 100% of tracked/text repo files (including tests/ and requirements.txt) must be LF.
      raw = path.read_bytes()
      scanned_all_crlf += 1
      self.assertNotIn(
          b"\r\n",
          raw,
          f"CRLF line endings found in {path.relative_to(HARNESS_DIR)}",
      )

      if "tests" in rel_parts:
        continue
      if (
          path.suffix.lower() not in (".py", ".yaml", ".yml", ".md")
          and path.name != "LICENSE"
      ):
        continue
      scanned_hygiene += 1
      text = raw.decode("utf-8")
      self.assertIsNone(
          hardcoded_path_re.search(text),
          f"Hardcoded path found in {path.relative_to(HARNESS_DIR)}",
      )
      self.assertIsNone(
          vietnamese_diacritic_re.search(text),
          f"Vietnamese diacritics found in {path.relative_to(HARNESS_DIR)}",
      )
      self.assertIsNone(
          api_key_re.search(text),
          f"Possible API key found in {path.relative_to(HARNESS_DIR)}",
      )
    self.assertGreaterEqual(scanned_all_crlf, 17)
    self.assertGreaterEqual(scanned_hygiene, 13)

  def test_apache_headers_on_authored_python_files(self) -> None:
    for rel in (
        "serve.py",
        "prompts.py",
        "knowledge_loader.py",
        "tests/test_harness.py",
    ):
      head = (HARNESS_DIR / rel).read_text(encoding="utf-8")[:200]
      self.assertIn("SPDX-License-Identifier: Apache-2.0", head, rel)
      self.assertIn("Copyright 2026 Contributors", head, rel)

  def test_py_compile_all_python_files(self) -> None:
    py_files = [
        p
        for p in sorted(HARNESS_DIR.rglob("*.py"))
        if "__pycache__" not in p.parts and ".git" not in p.parts
    ]
    self.assertGreaterEqual(len(py_files), 6)
    for py_file in py_files:
      py_compile.compile(str(py_file), doraise=True)


if __name__ == "__main__":
  unittest.main()
