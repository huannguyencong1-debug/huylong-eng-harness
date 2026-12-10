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
import base64
import importlib.util
import io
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

    class APIConnectionError(APIError):
      pass

    class APITimeoutError(APIConnectionError):
      pass

    class InternalServerError(APIStatusError):
      pass

    class RateLimitError(APIStatusError):
      pass

    class AsyncOpenAI:

      def __init__(self, **kwargs):
        self.kwargs = kwargs

    openai_mod.OpenAIError = OpenAIError
    openai_mod.APIError = APIError
    openai_mod.APIStatusError = APIStatusError
    openai_mod.APIConnectionError = APIConnectionError
    openai_mod.APITimeoutError = APITimeoutError
    openai_mod.InternalServerError = InternalServerError
    openai_mod.RateLimitError = RateLimitError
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

import audit_tools  # noqa: E402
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
    self.files: dict[str, bytes] = {}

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
    if "'rels':rels,'digest':" in command:
      return {
          "exit_code": 0,
          "output": json.dumps({
              "target": self.workdir,
              "rels": [],
              "digest": "a" * 64,
          }),
          "timed_out": False,
      }
    if "print(h.hexdigest())" in command:
      return {"exit_code": 0, "output": "a" * 64, "timed_out": False}
    return {"exit_code": 0, "output": "ok", "timed_out": False}

  async def read_file(self, path: str) -> bytes:
    return self.files.get(path, b"sample content")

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

    # Insufficient time for BOTH min fix and next audit returns 0.0 (M10).
    self.assertEqual(
        serve._compute_fix_budget(
            rem_after=400.0, round_idx=1, max_rounds=2, min_phase_sec=180
        ),
        0.0,
    )

    # Final round (2 of 2): reserves min_phase_sec + 30s for mandatory recheck (H11).
    final_budget = serve._compute_fix_budget(
        rem_after=1000.0, round_idx=2, max_rounds=2, min_phase_sec=180
    )
    self.assertEqual(final_budget, 790.0)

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
        mock.patch.object(
            engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")
        ),
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
    ):
      result = asyncio.run(serve.solve(session))

    self.assertEqual(result, "Optimized cable size cleanly.")
    self.assertEqual(serve.RECON_EFFORT, "medium")
    self.assertEqual(serve.ENGINEER_EFFORT, "medium")
    self.assertEqual(serve.AUDIT_EFFORT, "high")
    self.assertEqual(serve.RECON_MAX_TURNS, 45)
    self.assertEqual(serve.ENGINEER_MAX_TURNS, 140)
    self.assertEqual(serve.AUDITOR_MAX_TURNS, 55)
    self.assertEqual(serve.FIX_MAX_TURNS, 50)
    self.assertEqual(efforts_by_role["RECON"], {"reasoning_effort": "medium"})
    self.assertEqual(
        efforts_by_role["ENGINEER"], {"reasoning_effort": "medium"}
    )
    self.assertEqual(efforts_by_role["AUDITOR-1"], {"reasoning_effort": "high"})
    self.assertEqual(
        efforts_by_role["ENGINEER-FIX-1"], {"reasoning_effort": "high"}
    )
    self.assertEqual(efforts_by_role["AUDITOR-2"], {"reasoning_effort": "high"})

    joined_logs = "\n".join(session.logs)
    self.assertIn("phase[RECON]: starting", joined_logs)
    self.assertIn("effort=medium, max_turns=45", joined_logs)
    self.assertIn("effort=medium, max_turns=140", joined_logs)
    self.assertIn("effort=high, max_turns=55", joined_logs)
    self.assertIn("effort=high, max_turns=50", joined_logs)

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
    self.assertEqual(seen["ENGINEER"], {"reasoning_effort": "medium"})
    self.assertEqual(seen["AUDITOR-1"], {"reasoning_effort": "high"})
    self.assertIn("effort=none, max_turns=45", "\n".join(e2e_session.logs))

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
      agent.tools = serve._with_local_tools(agent.tools)
      with mock.patch.object(engine, "MCPServer", _FakeMCPServer):
        note = asyncio.run(agent.connect_mcp())
      return agent.tools, note

    # Dynamic boundary: 5 built-in (incl. view_image) + 3 knowledge + 3 audit = 11 local tools
    local_count = len(serve._with_local_tools(list(engine.TOOLS)))
    direct_slots = engine.MAX_TOOLS - local_count

    tools_fit, note_fit = _run_with_mcp_count(direct_slots)
    self.assertEqual(len(tools_fit), engine.MAX_TOOLS)
    self.assertEqual(note_fit, engine.MCP_DIRECT)

    tools_over, note_over = _run_with_mcp_count(direct_slots + 1)
    self.assertLessEqual(len(tools_over), engine.MAX_TOOLS)
    self.assertEqual(len(tools_over), local_count + 2)
    self.assertIn("mcp_find", note_over)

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
      roles = []

      async def _fake_run_phase(self_agent: serve.PhaseAgent, *args, **kwargs):
        roles.append((self_agent.role_name, len(self_agent.tools)))
        return "done"

      with mock.patch.object(serve.PhaseAgent, "run_phase", new=_fake_run_phase):
        res = asyncio.run(serve.solve(session))
        self.assertEqual(res, "done")
      self.assertEqual(len(roles), 1)
      self.assertEqual(roles[0][0], "ENGINEER-FAST")
      self.assertGreaterEqual(roles[0][1], 10)

  def test_prompts_mention_knowledge_tools(self) -> None:
    for role_prompt in (
        prompts.RECON_SYSTEM,
        prompts.ENGINEER_SYSTEM,
        prompts.AUDITOR_SYSTEM,
    ):
      self.assertIn("list_knowledge", role_prompt)
      self.assertIn("search_knowledge", role_prompt)
      self.assertIn("read_knowledge", role_prompt)
      self.assertIn("view_image", role_prompt)
      self.assertIn("scan_corpus_obligations", role_prompt)
      self.assertIn("inspect_xlsx_live", role_prompt)
      self.assertIn("inspect_ifc_3d", role_prompt)

    # Verify V3.1 Dual-Mode (A + B) domain-general principles & verdict contract.
    self.assertIn("Mode A", prompts.RECON_SYSTEM)
    self.assertIn("Mode B", prompts.RECON_SYSTEM)
    self.assertIn("piecewise", prompts.RECON_SYSTEM)
    self.assertIn("extract_status", prompts.RECON_SYSTEM)

    self.assertIn("L / (N - 1)", prompts.ENGINEER_SYSTEM)
    self.assertIn("math.isfinite()", prompts.ENGINEER_SYSTEM)
    self.assertIn("propagates == True", prompts.ENGINEER_SYSTEM)
    self.assertIn("geometry_status", prompts.ENGINEER_SYSTEM)
    self.assertIn("Premise-First Verification", prompts.ENGINEER_SYSTEM)
    self.assertIn("(-sin(az), -cos(az), 0)", prompts.ENGINEER_SYSTEM)

    self.assertIn("Independent Clean-Room Verification", prompts.AUDITOR_SYSTEM)
    self.assertIn("VERDICT: PASS", prompts.AUDITOR_SYSTEM)
    self.assertIn("VERDICT: FIX", prompts.AUDITOR_SYSTEM)
    self.assertIn("Lens A", prompts.AUDITOR_SYSTEM)
    self.assertIn("Lens B", prompts.AUDITOR_SYSTEM)
    self.assertIn("[CRITICAL-FORENSIC]", prompts.AUDITOR_SYSTEM)
    self.assertIn("N - 1", prompts.AUDITOR_SYSTEM)

    self.assertIn("Pinned critical warnings", prompts.SUMMARY_PROMPT)
    self.assertIn("piecewise", prompts.SUMMARY_PROMPT)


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

    expected_v30_env = {
        "MAX_OUTPUT_TOKENS": "32000",
        "COMPACT_AT_TOKENS": "500000",
        "RECON_EFFORT": "medium",
        "ENGINEER_EFFORT": "medium",
        "AUDIT_EFFORT": "high",
        "RECON_MAX_TURNS": "45",
        "ENGINEER_MAX_TURNS": "140",
        "AUDITOR_MAX_TURNS": "55",
        "FIX_MAX_TURNS": "50",
        "MAX_AUDIT_ROUNDS": "3",
        "PLAN_TIME_SHARE": "0.10",
        "AUDIT_TIME_SHARE": "0.25",
        "RETRY_MAX_ATTEMPTS": "12",
        "RETRY_MAX_WAIT_SEC": "180",
    }
    self.assertNotIn("WORK_EFFORT", env)
    for key, val in expected_v30_env.items():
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
    hardcoded_path_re = re.compile(r"(?<![A-Za-z])[CD]:[\\/]|/mnt/", re.I)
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
        "audit_tools.py",
        "knowledge_loader.py",
        "tests/test_harness.py",
    ):
      head = (HARNESS_DIR / rel).read_text(encoding="utf-8")[:220]
      self.assertIn("SPDX-License-Identifier: Apache-2.0", head, rel)
      self.assertIn("Copyright 2026 Contributors", head, rel)
    eng_head = (HARNESS_DIR / "engine.py").read_text(encoding="utf-8")[:350]
    self.assertIn("Copyright 2026 Google LLC", eng_head)
    self.assertIn("Modified 2026 by Contributors", eng_head)

  def test_py_compile_all_python_files(self) -> None:
    py_files = [
        p
        for p in sorted(HARNESS_DIR.rglob("*.py"))
        if "__pycache__" not in p.parts
        and ".git" not in p.parts
        and "artifacts" not in p.parts
    ]
    self.assertGreaterEqual(len(py_files), 7)
    for py_file in py_files:
      py_compile.compile(str(py_file), doraise=True)


class TestV3ResilienceVisionAndAuditTools(unittest.TestCase):
  """Comprehensive V3.0 unit & E2E tests for retry, vision, reuse, and tools."""

  def _make_tiny_png(self, w: int = 32, h: int = 24) -> bytes:
    if engine._PILImage is not None:
      buf = io.BytesIO()
      im = engine._PILImage.new("RGB", (w, h), (40, 120, 200))
      im.save(buf, format="PNG")
      return buf.getvalue()
    # Minimal valid 1x1 PNG fallback if Pillow is absent locally
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
    )

  def test_retry_after_header_parsing_and_backoff(self) -> None:
    class _FakeResp:
      def __init__(self, headers):
        self.headers = headers

    class _FakeExc(Exception):
      def __init__(self, headers):
        self.response = _FakeResp(headers)

    self.assertAlmostEqual(
        engine._parse_retry_after(_FakeExc({"Retry-After": "45"})), 45.0
    )
    self.assertAlmostEqual(
        engine._parse_retry_after(_FakeExc({"retry-after-ms": "12000"})), 12.0
    )
    self.assertIsNone(engine._parse_retry_after(_FakeExc({})))
    w = engine._retry_wait_sec(0, _FakeExc({"Retry-After": "60"}))
    self.assertGreaterEqual(w, 60.5)
    self.assertLessEqual(w, 183.0)

  def test_stream_transport_error_retried_and_succeeds(self) -> None:
    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    agent.messages = [{"role": "user", "content": "hi"}]
    calls = {"n": 0}

    async def _flaky_stream(*args, **kwargs):
      calls["n"] += 1
      if calls["n"] <= 6:
        raise engine.StreamCut("stream transport error: ConnectionError")
      return _make_reply(text="recovered after 6 cuts")

    with (
        mock.patch.object(agent, "stream", _flaky_stream),
        mock.patch.object(engine.asyncio, "sleep", new=mock.AsyncMock()),
    ):
      reply = asyncio.run(agent.complete())
    self.assertEqual(calls["n"], 7)
    self.assertEqual(reply.text, "recovered after 6 cuts")

  def test_view_image_raster_crop_and_validation(self) -> None:
    png_bytes = self._make_tiny_png(64, 48)
    session = _FakeSession(time_left_sec=3600.0)
    session.files["/app/plan.png"] = png_bytes
    session.files["/app/data.bin"] = b"\x00\x01\x02notanimage"
    agent = engine.Agent(session)

    # Reject bad types / bools / inverted crop
    self.assertIn("error:", asyncio.run(agent.view_image("")))
    self.assertIn("error:", asyncio.run(agent.view_image("plan.png", page=True)))
    self.assertIn(
        "error:",
        asyncio.run(agent.view_image("plan.png", crop=[0.5, 0.5, 0.2, 0.8])),
    )
    self.assertIn("error:", asyncio.run(agent.view_image("data.bin")))

    # Valid direct raster + normalized crop
    crop_arg = [0.0, 0.0, 0.5, 0.5] if engine._PILImage is not None else None
    out = asyncio.run(agent.view_image("plan.png", crop=crop_arg, max_dim=1024))
    self.assertIn("Image queued", out)
    self.assertEqual(len(agent._pending_images), 1)
    agent.messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "Check plan"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "view_image", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": out},
    ]
    agent._flush_pending_images()
    self.assertEqual(agent.messages[-1]["role"], "user")
    self.assertIsInstance(agent.messages[-1]["content"], list)
    self.assertEqual(agent.messages[-1]["content"][1]["type"], "image_url")

  def test_multimodal_tokens_marked_responses_and_compact(self) -> None:
    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    huge_b64 = "A" * 1_200_000  # 1.2M chars would be 300k fake tokens if naive!
    agent.messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "Task"},
        {"role": "assistant", "content": "ok"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Attached image"},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{huge_b64}",
                        "detail": "high",
                    },
                },
            ],
        },
    ]
    # 1. Token estimate stays tiny (~1600 + text), NOT 300,000!
    est = agent.estimate_prompt_tokens()
    self.assertLess(est, 3000)

    # 2. Claude marked() puts cache_control on content[-1], never top-level
    with mock.patch.object(engine, "CACHE_MARK", True):
      mk = engine.marked(agent.messages)
      self.assertNotIn("cache_control", mk[-1])
      self.assertEqual(mk[-1]["content"][-1]["cache_control"], {"type": "ephemeral"})
      # Original message not mutated
      self.assertNotIn("cache_control", agent.messages[-1]["content"][-1])

    # 3. Responses API maps image_url dict -> flat input_image string
    ri = engine.response_input(agent.messages)
    user_parts = ri[-1]["content"]
    self.assertEqual(user_parts[0]["type"], "input_text")
    self.assertEqual(user_parts[1]["type"], "input_image")
    self.assertIsInstance(user_parts[1]["image_url"], str)

    # 4. drop_vision disables vision, strips images, flattens user turns to str
    self.assertTrue(agent.drop_vision("model does not support image_url"))
    self.assertFalse(agent.vision_supported)
    self.assertIsInstance(agent.messages[-1]["content"], str)
    self.assertFalse(agent._has_active_images())

  def test_remedy_413_evicts_images_without_killing_vision(self) -> None:
    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    agent.messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "Task"},
        {"role": "assistant", "content": "Looking"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "img"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
            ],
        },
    ]
    fixed = asyncio.run(agent.remedy("Payload too large", status_code=413))
    self.assertTrue(fixed)
    self.assertTrue(agent.vision_supported)
    self.assertFalse(agent._has_active_images())

  def test_pass_verdict_extended_and_negative_cases(self) -> None:
    for ok in ("PASS", "## PASS", "**Audit Verdict:** PASS.", "Verdict: `PASS`!"):
      self.assertTrue(serve._is_pass_verdict(ok), ok)
    for bad in ("NOT PASS", "Cannot PASS", "PASS\n1. Fix X", "FAIL", ""):
      self.assertFalse(serve._is_pass_verdict(bad), bad)

  def test_read_only_allows_v3_tools_and_blocks_unknown(self) -> None:
    session = _FakeSession(time_left_sec=3600.0)
    aud = serve.PhaseAgent(
        session,
        role_name="AUDITOR-1",
        read_only=True,
        shared_mcp={},
        shared_tools=serve._with_local_tools(list(engine.TOOLS)),
        mcp_note="",
        deadline_epoch=time.monotonic() + 1800.0,
    )
    names = {t["function"]["name"] for t in aud.tools}
    for allowed in (
        "bash",
        "read_file",
        "view_image",
        "list_knowledge",
        "inspect_xlsx_live",
        "inspect_ifc_3d",
        "scan_corpus_obligations",
    ):
      self.assertIn(allowed, names)
    self.assertNotIn("write_file", names)
    self.assertNotIn("edit_file", names)
    res = asyncio.run(aud.run_tool("mutate_something", {}))
    self.assertIn("not permitted", res)

  def test_audit_round_3_reuses_auditor_and_gates_final_fix(self) -> None:
    session = _FakeSession(time_left_sec=21600.0)
    calls = []

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      calls.append((self_agent.role_name, len(self_agent.messages)))
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief ready")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Initial delivery")
      if self_agent.role_name == "AUDITOR-1":
        return _make_reply(text="1. [CRITICAL-SAFETY] Fix clearance")
      if self_agent.role_name == "ENGINEER-FIX-1":
        return _make_reply(text="Fixed clearance")
      if self_agent.role_name == "AUDITOR-2":
        return _make_reply(text="1. [MISSING-DELIVERABLE] Missing sheet")
      if self_agent.role_name == "ENGINEER-FIX-2":
        return _make_reply(text="Added sheet")
      if self_agent.role_name == "AUDITOR-3":
        # Non-critical note only -> should stop cleanly without ENGINEER-FIX-3
        return _make_reply(text="1. [OPTIMIZATION] Optional minor polish")
      return _make_reply(text="PASS")

    with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete):
      out = asyncio.run(serve.solve(session))
    roles = [r for r, _ in calls]
    self.assertEqual(
        roles,
        [
            "RECON",
            "ENGINEER",
            "AUDITOR-1",
            "ENGINEER-FIX-1",
            "AUDITOR-2",
            "ENGINEER-FIX-2",
            "AUDITOR-3",
        ],
    )
    # AUDITOR-2 and AUDITOR-3 reused the independent auditor session (messages grew!)
    aud_lens = [n for r, n in calls if r.startswith("AUDITOR-")]
    self.assertLess(aud_lens[0], aud_lens[1])
    self.assertLess(aud_lens[1], aud_lens[2])
    self.assertEqual(out, "Added sheet")

  def test_phase_fault_containment_preserves_deliverables_and_propagates_cancel(
      self,
  ) -> None:
    # 1. Exhausted transient failure during ENGINEER-FIX-1 falls back cleanly
    session = _FakeSession(time_left_sec=21600.0)
    fix_attempts = {"n": 0}

    async def _fail_fix(self_agent: serve.PhaseAgent, **kwargs):
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Solid verified delivery")
      if self_agent.role_name == "AUDITOR-1":
        return _make_reply(text="1. [CONSISTENCY] Update typo")
      if self_agent.role_name == "ENGINEER-FIX-1":
        fix_attempts["n"] += 1
        raise engine.StreamCut("persistent 429")
      return _make_reply(text="PASS")

    with (
        mock.patch.object(serve.PhaseAgent, "complete", _fail_fix),
        mock.patch.object(serve.asyncio, "sleep", new=mock.AsyncMock()),
    ):
      out = asyncio.run(serve.solve(session))
    self.assertEqual(fix_attempts["n"], 2)  # initial + 1 stepped-down retry
    self.assertEqual(out, "Solid verified delivery")

    # 2. taskbridge.Cancelled is NEVER swallowed
    cancel_session = _FakeSession(time_left_sec=21600.0)

    async def _raise_cancel(self_agent: serve.PhaseAgent, **kwargs):
      raise taskbridge.Cancelled("cancelled by host")

    with mock.patch.object(serve.PhaseAgent, "complete", _raise_cancel):
      with self.assertRaises(taskbridge.Cancelled):
        asyncio.run(serve.solve(cancel_session))

  def test_audit_register_rows_catches_all_precision_and_recall_traps(self) -> None:
    active_docs = {
        "specs/criteria.pdf": "section 3.1 minimum factor of safety 3.0. section 5.2 capital cap 395000 usd.",
        "drawings/asbuilt_plan.pdf": "parapet height 3 ft along north wall.",
    }
    superseded_docs = {
        "archive/old_rev0.pdf": "superseded preliminary criteria 1.5",
    }
    rows = [
        {
            "row_num": 2,
            "document": "specs/criteria.pdf",
            "clause": "Section 3.1",
            "requirement": "Min FOS",
            "value": "3.0",
            "applies_to": "all",
        },
        {
            "row_num": 3,
            "document": "archive/old_rev0.pdf",
            "clause": "Section 1.0",
            "requirement": "Old cap 125,000 USD",
            "value": "SCREW-10 1 2 3 4 5 6 7",
            "applies_to": "all",
        },
        {
            "row_num": 4,
            "document": "specs/criteria.pdf",
            "clause": "#1422",
            "requirement": "TBD verify slope",
            "value": "12 panels",
            "applies_to": "roof",
        },
    ]
    res = audit_tools.audit_register_rows(rows, active_docs, superseded_docs)
    self.assertEqual(res["zero_citation_active_files"], ["drawings/asbuilt_plan.pdf"])
    codes = set(res["precision_counts_by_code"].keys())
    for expected in (
        "SUPERSEDED_OR_NON_GOVERNING_DOC",
        "THOUSANDS_COMMA",
        "NUMBER_COUNT_EXCEEDED",
        "AMBIGUOUS_HYPHEN_NUMBER",
        "INSTANCE_ID_OR_GUID_AS_CLAUSE",
        "COLLAPSED_COUNT_ROW",
        "PLACEHOLDER_OR_GENERIC",
    ):
      self.assertIn(expected, codes)

  def test_audit_csi_spec_paragraphs_catches_parity_and_criteria_leaks(self) -> None:
    paras = [
        "PART 1 GENERAL",
        "1.1 REFERENCES",
        "UL 67 Panelboards",
        "ANSI C12.1 Meters",
        "1.2 SUBMITTALS",
        "SD-03 Product Data",
        "Panelboards; G, WRONG",
        "PART 2 PRODUCTS",
        "2.1 PANELBOARDS",
        "Comply with UL 67 and NEMA PB 1 per UFC 3-501-01 and Section 26 36 23 WRONG TITLE.",
        "Also see Section 26 08 00 and [insert rating] for115 amps:.",
    ]
    res = audit_tools.audit_csi_spec_paragraphs(
        paras,
        filename="26 20 00.docx",
        project_toc={"26 36 23": "AUTOMATIC TRANSFER SWITCHES"},
        expected_submittal_codes={"G, AE", "G, RO"},
    )
    self.assertEqual(res["listed_not_cited"], ["ANSI C12.1"])
    self.assertEqual(res["cited_not_listed"], ["NEMA PB 1", "UFC 3-501-01"])
    self.assertTrue(res["prohibited_hits"])
    self.assertEqual(len(res["xref_issues"]), 2)
    self.assertEqual(len(res["bad_submittal_codes"]), 1)
    self.assertIn("[insert rating]", res["unresolved_brackets"])
    self.assertTrue(res["fused_word_glitches"])
    self.assertTrue(res["dangling_colons"])

  def test_compact_with_images_and_role_alternation(self) -> None:
    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    img_part = lambda tag: {
        "type": "image_url",
        "image_url": {"url": f"data:image/png;base64,{tag}" * 20, "detail": "high"},
    }
    agent.messages = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "Solve task"},
        {"role": "assistant", "content": "turn 1"},
        {"role": "user", "content": [{"type": "text", "text": "i1"}, img_part("A")]},
        {"role": "assistant", "content": "turn 2"},
        {"role": "user", "content": [{"type": "text", "text": "i2"}, img_part("B")]},
        {"role": "assistant", "content": "turn 3"},
        {"role": "user", "content": [{"type": "text", "text": "i3"}, img_part("C")]},
        {"role": "assistant", "content": "turn 4"},
        {"role": "user", "content": [{"type": "text", "text": "unread"}, img_part("U")]},
    ]
    did = asyncio.run(agent.compact(force=False))
    self.assertTrue(did)
    # Oldest read image i1 evicted (KEEP_RECENT=2 read images i2, i3 kept), unread U preserved!
    self.assertNotIn("image_url", str(agent.messages[3]["content"]))
    self.assertIn("image_url", str(agent.messages[5]["content"]))
    self.assertIn("image_url", str(agent.messages[7]["content"]))
    self.assertIn("image_url", str(agent.messages[9]["content"]))
    _assert_no_consecutive_user_turns(self, agent.messages)

  def test_embedded_container_scripts_ast_and_live_corpus_scan(self) -> None:
    import ast as _ast
    import inspect as _inspect
    import subprocess as _subprocess
    import textwrap as _textwrap

    for attr in ("_XLSX_LIVE_SCRIPT", "_IFC_3D_SCRIPT", "_CORPUS_SCAN_SCRIPT"):
      src = getattr(audit_tools, attr)
      _ast.parse(src, filename=attr)
      compile(src, attr, "exec")

    # Also AST- and compile()-verify engine.Agent._render_in_container embedded Python payload
    eng_tree = _ast.parse((HARNESS_DIR / "engine.py").read_text(encoding="utf-8"))
    payloads = []
    for node in _ast.walk(eng_tree):
      if isinstance(node, _ast.AsyncFunctionDef) and node.name == "_render_in_container":
        for sub in _ast.walk(node):
          if (
              isinstance(sub, _ast.Assign)
              and any(isinstance(t, _ast.Name) and t.id == "payload" for t in sub.targets)
              and isinstance(sub.value, _ast.Constant)
              and isinstance(sub.value.value, str)
          ):
            payloads.append(sub.value.value)
    self.assertEqual(len(payloads), 1)
    _ast.parse(payloads[0], filename="_render_in_container.payload")
    compile(payloads[0], "_render_in_container.payload", "exec")

    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      (tp / "criteria.md").write_text(
          "Section 3.1: Minimum FOS shall be 3.0. Capital cap shall not exceed"
          " 250000 USD.\n",
          encoding="utf-8",
      )
      (tp / "asbuilt_notes.txt").write_text(
          "Parapet height 3 ft along north wall.\n", encoding="utf-8"
      )
      (tp / "archive").mkdir()
      (tp / "archive" / "old_rev0.txt").write_text(
          "Superseded preliminary factor 1.5\n", encoding="utf-8"
      )
      (tp / "register.csv").write_text(
          "document,clause,requirement,value,applies_to\n"
          "criteria.md,Section 3.1,Min FOS,3.0,all\n"
          'archive/old_rev0.txt,Section 1.0,"Bad cap 125,000",SCREW-10 1 2 3 4 5 6 7,all\n',
          encoding="utf-8",
      )
      cfg = json.dumps({
          "allowed_root": str(tp),
          "root_dir": str(tp),
          "register_path": str(tp / "register.csv"),
      })
      runner_py = tp.parent / f"_hl_test_corpus_{os.getpid()}.py"
      runner_py.write_text(audit_tools._CORPUS_SCAN_SCRIPT, encoding="utf-8")
      try:
        res = _subprocess.run(
            [sys.executable, str(runner_py), cfg],
            capture_output=True,
            text=True,
            check=True,
        )
      finally:
        runner_py.unlink(missing_ok=True)
      data = json.loads(res.stdout)
      ra = data["register_audit"]
      self.assertEqual(ra["zero_citation_active_files"], ["asbuilt_notes.txt"])
      codes = ra["precision_counts_by_code"]
      self.assertIn("SUPERSEDED_OR_NON_GOVERNING_DOC", codes)
      self.assertIn("THOUSANDS_COMMA", codes)
      self.assertIn("NUMBER_COUNT_EXCEEDED", codes)

  def test_auditor_reuse_transient_retry_uses_full_fresh_prompt(self) -> None:
    session = _FakeSession(
        time_left_sec=21600.0, instruction="UNIQUE_TASK_INSTRUCTION_MARKER"
    )
    aud2_prompts = []

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      if self_agent.role_name == "RECON":
        return _make_reply(text="UNIQUE_RECON_BRIEF_MARKER")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Delivery v1")
      if self_agent.role_name == "AUDITOR-1":
        return _make_reply(text="1. [CONSISTENCY] Fix item")
      if self_agent.role_name == "ENGINEER-FIX-1":
        return _make_reply(text="Delivery v2")
      if self_agent.role_name == "AUDITOR-2":
        aud2_prompts.append(str(self_agent.messages))
        if len(aud2_prompts) == 1:
          raise engine.StreamCut("transient 429 on reused AUDITOR-2")
        return _make_reply(text="PASS")
      return _make_reply(text="PASS")

    with (
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
        mock.patch.object(serve.asyncio, "sleep", new=mock.AsyncMock()),
    ):
      out = asyncio.run(serve.solve(session))
    self.assertEqual(out, "Delivery v2")
    self.assertEqual(len(aud2_prompts), 2)
    # Fresh retry must carry BOTH the full task instruction and Phase 1 brief!
    self.assertIn("UNIQUE_TASK_INSTRUCTION_MARKER", aud2_prompts[1])
    self.assertIn("UNIQUE_RECON_BRIEF_MARKER", aud2_prompts[1])

  def test_v31_stale_pass_cleared_and_inconclusive_no_blind_fix(self) -> None:
    v_inc = serve._parse_audit_verdict("VERDICT: PASS", completed=False, round_num=2)
    self.assertEqual(v_inc.status, "INCONCLUSIVE")
    v_ok = serve._parse_audit_verdict(
        "Audit Evidence Summary:\n- inspect_xlsx_live: PASS\n\nVERDICT: PASS",
        completed=True,
        round_num=2,
    )
    self.assertEqual(v_ok.status, "PASS")
    v_prose = serve._parse_audit_verdict(
        "Audit Summary: no [CRITICAL-SAFETY] found, only 1 minor note.\n1. [OPTIMIZATION] Trim cost.",
        completed=True,
        round_num=3,
    )
    self.assertEqual(v_prose.status, "FIX")
    self.assertEqual(v_prose.critical_tags, [])
    v_crit = serve._parse_audit_verdict(
        "VERDICT: FIX\n1. [CRITICAL-FORENSIC] Missing spatial overlay.",
        completed=True,
        round_num=3,
    )
    self.assertEqual(v_crit.status, "FIX")
    self.assertEqual(len(v_crit.critical_tags), 1)

  def test_v31_read_only_allows_open_document_and_blocks_generator_script(self) -> None:
    self.assertTrue(serve._is_tool_permitted("docs__read_document", read_only=True))
    self.assertFalse(serve._is_tool_permitted("docs__open_document", read_only=True))
    self.assertFalse(serve._is_tool_permitted("docs__export_data", read_only=True))
    self.assertFalse(serve._is_tool_permitted("docs__neutral_tool", read_only=True))
    self.assertFalse(serve._is_tool_permitted("docs__write_doc", read_only=True))
    session = _FakeSession(time_left_sec=3600.0)
    auditor = serve.PhaseAgent(
        session,
        role_name="AUDITOR-1",
        read_only=True,
        shared_mcp={},
        shared_tools=list(engine.TOOLS),
        mcp_note="",
        deadline_epoch=None,
    )
    res = asyncio.run(
        auditor.run_tool(
            "inspect_ifc_3d",
            {"ifc_path": "output/model.ifc", "generator_script": "output/gen.py"},
        )
    )
    self.assertIn("blocked in read-only", res)

  def test_v31_parse_arguments_rejects_1e309_and_413_evicts_single_unread(self) -> None:
    call = {"arguments": '{"x": 1e309}'}
    parsed = engine.parse_arguments(call)
    self.assertIsInstance(parsed, str)
    self.assertIn("not a finite JSON number", parsed)
    self.assertEqual(call["arguments"], "{}")

    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    agent.messages = [
        {"role": "system", "content": "SYS"},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "imgs"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA", "detail": "high"}},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,BBB", "detail": "high"}},
            ],
        },
    ]
    self.assertTrue(asyncio.run(agent.remedy("invalid field image_url.detail unsupported", status_code=400)))
    self.assertTrue(agent.vision_supported)
    self.assertFalse(agent.caps.image_detail_supported)
    self.assertEqual(len(agent._active_image_positions(include_unread=True)), 2)

    self.assertTrue(asyncio.run(agent.remedy("payload too large", status_code=413)))
    self.assertEqual(len(agent._active_image_positions(include_unread=True)), 1)
    self.assertTrue(agent.vision_supported)

  def test_v31_register_signed_decimal_and_csi_std_ref_strictness(self) -> None:
    active = {"specs/thermal_spec.txt": "section 2.1: minimum temperature is 25 c and max load 25 kn."}
    sup = {"archive/thermal_spec_rev0.txt": "section 2.1: legacy limit 10."}
    rows = [
        {"row_num": 1, "document": "thermal_spec_rev0.txt", "clause": "Section 2.1", "requirement": "Old", "value": "10", "applies_to": "all"},
        {"row_num": 2, "document": "thermal_spec.txt", "clause": "Section 2.1", "requirement": "Temp", "value": "-25", "applies_to": "all"},
        {"row_num": 3, "document": "thermal_spec.txt", "clause": "Section 2.1", "requirement": "Load", "value": "2500", "applies_to": "all"},
    ]
    res = audit_tools.audit_register_rows(rows, active, sup)
    by_row = {f["row"]: f["code"] for f in res["precision_findings"]}
    self.assertEqual(by_row.get(1), "SUPERSEDED_OR_NON_GOVERNING_DOC")
    self.assertEqual(by_row.get(2), "CROSS_CLAUSE_VALUE_MISMATCH")
    self.assertEqual(by_row.get(3), "CROSS_CLAUSE_VALUE_MISMATCH")

    csi = audit_tools.audit_csi_spec_paragraphs(
        [
            "1.1 REFERENCES",
            "ASTM INTERNATIONAL publishes ASTM A36 steel.",
            "2.1 MATERIALS",
            "Use ASTM A36 per UFC 3-501-01 and CUSTOM_BAN.",
        ],
        prohibited_patterns=[r"\bCUSTOM_BAN\b"],
    )
    self.assertEqual(csi["listed_not_cited"], [])
    self.assertEqual(csi["cited_not_listed"], ["UFC 3-501-01"])
    self.assertEqual(len(csi["prohibited_hits"]), 2)

  def test_v31_retry_after_floor_and_bounded_jitter(self) -> None:
    fake_exc = Exception("429")
    for att in range(10):
      w = engine._retry_wait_sec(att, fake_exc)
      self.assertLessEqual(w, engine.RETRY_MAX_WAIT_SEC)
    with mock.patch.object(engine, "MODEL_API", "google-cloud/gemini-4-neon"):
      ag = engine.Agent(_FakeSession(time_left_sec=3600.0))
      self.assertFalse(ag.use_responses("use /v1/responses instead"))
      self.assertFalse(ag.responses)

  def test_v32_mcp_prefix_bypass_fenced_verdict_and_retry_floor(self) -> None:
    # 1. MCP server named inspect_*/scan_* must NEVER bypass read-only mutating block
    self.assertFalse(serve._is_tool_permitted("inspect_srv__write_file", read_only=True))
    self.assertFalse(serve._is_tool_permitted("scan_srv__delete_row", read_only=True))
    self.assertTrue(serve._is_tool_permitted("inspect_srv__get_layers", read_only=True))

    # 2. Fenced code block quoting VERDICT: PASS must NEVER fool verdict parser
    fenced_fix = (
        "Audit Evidence Summary:\n"
        "```text\nVERDICT: PASS\n```\n"
        "VERDICT: FIX\n"
        "1. [HIGH] Fix broken formula.\n"
    )
    self.assertFalse(serve._is_pass_verdict(fenced_fix))
    parsed = serve._parse_audit_verdict(fenced_fix, completed=True, round_num=1)
    self.assertEqual(parsed.status, "FIX")

    # 3. Shared caps.retry_not_before floor respected by _cooldown_sec
    caps = engine.EndpointCaps()
    caps.retry_not_before = time.monotonic() + 25.0
    wait = serve._cooldown_sec(500.0, cap=60.0, caps=caps)
    self.assertGreaterEqual(wait, 24.0)

    # 4. _sent_msg_ids survives message slicing/compaction cleanly
    session = _FakeSession(time_left_sec=3600.0)
    agent = engine.Agent(session)
    m_unread = {
        "role": "user",
        "content": [
            {"type": "text", "text": "fresh img"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
        ],
    }
    m_read = {
        "role": "user",
        "content": [
            {"type": "text", "text": "old img"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,BBBB"}},
        ],
    }
    agent.messages = [{"role": "system", "content": "SYS"}, m_read, {"role": "assistant", "content": "ok"}, m_unread]
    agent._sent_msg_ids.add(id(m_read))
    self.assertEqual(len(agent._active_image_positions(include_unread=False)), 1)
    self.assertEqual(len(agent._active_image_positions(include_unread=True)), 2)

  def test_v32_confinement_emitter_ooxml_ambiguity_and_all_numbers(self) -> None:
    import subprocess as _subprocess
    import zipfile as _zipfile

    # 1. Host workspace confinement rejects artifacts inside workdir, /tmp targets, and missing/'/' workdir
    self.assertTrue(audit_tools._is_forbidden_path("/app/artifacts/out.xlsx", workdir="/app"))
    self.assertTrue(audit_tools._is_forbidden_path("/tmp/leak.xlsx", workdir="/app"))
    self.assertFalse(audit_tools._is_forbidden_path("/tmp/work/gen.py", workdir="/app", allow_tmp_work=True))
    self.assertTrue(audit_tools._is_forbidden_path("/app/ok.xlsx", workdir="/"))
    self.assertTrue(audit_tools._is_forbidden_path("/app/ok.xlsx", workdir=None))
    self.assertFalse(audit_tools._is_forbidden_path("/app/deliverables/out.xlsx", workdir="/app"))

    # 2. Register ambiguity on active-vs-archive tie AND partial numeric mismatch ("300 / 999")
    active = {
        "active/spec.pdf": "section 4.1: minimum gap is 300 mm and depth 500 mm.",
    }
    sup = {
        "archive/spec.pdf": "section 4.1: old gap 200 mm.",
    }
    rows = [
        {"row_num": 2, "document": "spec.pdf", "clause": "Section 4.1", "requirement": "Tie", "value": "300 mm"},
        {"row_num": 3, "document": "active/spec.pdf", "clause": "Section 4.1", "requirement": "Bad pair", "value": "300 / 999 mm"},
    ]
    r_res = audit_tools.audit_register_rows(rows, active, sup)
    by_row = {f["row"]: f["code"] for f in r_res["precision_findings"]}
    self.assertEqual(by_row.get(2), "AMBIGUOUS_DOC_MATCH")
    self.assertEqual(by_row.get(3), "CROSS_CLAUSE_VALUE_MISMATCH")
    self.assertEqual(r_res["active_files_cited"], 0)

    # 3. ISO/IEC standard citation parsing
    csi = audit_tools.audit_csi_spec_paragraphs([
        "1.1 REFERENCES",
        "ISO/IEC 27001:2022 Information Security",
        "2.1 GENERAL",
        "Comply with ISO/IEC 27001:2022 throughout.",
    ])
    self.assertEqual(csi["listed_not_cited"], [])
    self.assertEqual(csi["cited_not_listed"], [])
    self.assertEqual(csi["listed_count"], 1)

    # 4. OOXML strict body check + container fail-closed + submittal check + bulletproof emit()
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      bad_docx = tp / "bad.docx"
      with _zipfile.ZipFile(bad_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<bogus><p>Fake</p></bogus>")
      _, bad_st = audit_tools.read_docx_body_paras(bad_docx)
      self.assertEqual(bad_st, "corrupt:invalid_ooxml_root")

      good_docx = tp / "26 20 00.docx"
      ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
      xml_doc = (
          f'<w:document xmlns:w="{ns}"><w:body>'
          "<w:p><w:r><w:t>1.1 REFERENCES</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>ISO/IEC 27001 Security</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>1.2 SUBMITTALS</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>SD-03 Product Data</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Panelboards; BADCODE</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>2.1 PRODUCTS</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Follow ISO/IEC 27001 requirements.</w:t></w:r></w:p>"
          "</w:body></w:document>"
      )
      with _zipfile.ZipFile(good_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", xml_doc)

      runner_py = tp.parent / f"_hl_test_v32_{os.getpid()}.py"
      runner_py.write_text(audit_tools._CORPUS_SCAN_SCRIPT, encoding="utf-8")
      try:
        # Fail closed when allowed_root is missing
        r_fail = _subprocess.run(
            [sys.executable, str(runner_py), json.dumps({"root_dir": str(tp)})],
            capture_output=True, text=True, check=True,
        )
        self.assertEqual(json.loads(r_fail.stdout)["status"], "error")

        # Mode 3 submittal code verification inside container payload
        r_ok = _subprocess.run(
            [
                sys.executable, str(runner_py),
                json.dumps({
                    "allowed_root": str(tp),
                    "root_dir": str(tp),
                    "spec_docx_path": str(good_docx),
                    "expected_submittal_codes": ["G, AE", "FIO"],
                }),
            ],
            capture_output=True, text=True, check=True,
        )
        sa = json.loads(r_ok.stdout)["spec_audit"]
        self.assertEqual(sa["submittal_check_status"], "checked")
        self.assertEqual(len(sa["bad_submittal_codes"]), 1)
        self.assertEqual(sa["listed_not_cited"], [])
        self.assertEqual(sa["cited_not_listed"], [])
      finally:
        runner_py.unlink(missing_ok=True)

      # Bulletproof emit() never produces broken JSON on >80 KiB payload
      ns_emit: dict = {}
      exec(audit_tools._COMMON_PAYLOAD_HELPERS, ns_emit)
      buf = io.StringIO()
      with mock.patch.object(sys, "stdout", buf):
        ns_emit["emit"]({
            "status": "issues_found",
            "giant_list": ["X" * 5000 for _ in range(30)],
            "giant_str": "Y" * 100000,
        }, max_bytes=2000)
      raw_out = buf.getvalue()
      self.assertLessEqual(len(raw_out.encode("utf-8")), 2000)
      parsed_out = json.loads(raw_out)
      self.assertEqual(parsed_out["status"], "issues_found")
      self.assertTrue(parsed_out.get("output_truncated_to_summary"))

  def test_v33_nonfinite_emit_anchored_pass_filtered_catalog_and_fail_closed(self) -> None:
    # 1. emit() sanitizes NaN/Inf cleanly without crashing
    ns_emit: dict = {}
    exec(audit_tools._COMMON_PAYLOAD_HELPERS, ns_emit)
    buf = io.StringIO()
    with mock.patch.object(sys, "stdout", buf):
      ns_emit["emit"]({"status": "issues_found", "bad_f": float("nan"), "inf_f": float("inf")})
    out_nf = json.loads(buf.getvalue())
    self.assertTrue(out_nf.get("non_finite_values_sanitized"))
    self.assertEqual(out_nf["bad_f"], "nan")

    # 2. PASS must be on final non-empty line, never buried mid-report
    self.assertFalse(serve._is_pass_verdict("VERDICT: PASS\nHowever, check X still failed."))
    self.assertTrue(serve._is_pass_verdict("Audit summary ok.\n\nVERDICT: PASS"))

    # 3. Read-only MCP catalog strips mutating MCP tools from prompt note
    class _Srv:
      def __init__(self, name):
        self.name = name

    shared_mcp = {
        "cad__get_layers": (_Srv("cad"), {"name": "get_layers"}),
        "cad__write_layer": (_Srv("cad"), {"name": "write_layer"}),
    }
    ro_note = serve._filter_mcp_note_for_read_only(shared_mcp, "catalog: cad__get_layers, cad__write_layer")
    self.assertIn("cad__get_layers", ro_note)
    self.assertNotIn("cad__write_layer", ro_note)

    # 4. CSI Mode 3 distinguishes empty SUBMITTALS parse from verified check
    csi_empty_sub = audit_tools.audit_csi_spec_paragraphs(
        ["1.1 REFERENCES", "UL 67", "1.2 SUBMITTALS", "Submit product data.", "2.1 PRODUCTS", "Per UL 67."],
        expected_submittal_codes={"G, AE"},
    )
    self.assertEqual(csi_empty_sub["submittal_check_status"], "no_submittal_items_parsed")

    # 5. Fail-closed Auditor integrity: if snapshot fails, PASS is rejected as INCONCLUSIVE
    session = _FakeSession(time_left_sec=21600.0)

    async def _fail_snap_exec(cmd: str, timeout_sec: int = 120):
      return {"exit_code": 1, "output": "snap fail", "timed_out": False}

    session.exec = _fail_snap_exec  # type: ignore[method-assign]

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Delivered")
      return _make_reply(text="VERDICT: PASS")

    with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete):
      asyncio.run(serve.solve(session))
    self.assertTrue(any("status=INCONCLUSIVE" in lg for lg in session.logs))
    self.assertFalse(any("AUDITOR-1]: PASSED" in lg for lg in session.logs))


if __name__ == "__main__":
  unittest.main()
