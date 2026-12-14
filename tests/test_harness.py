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
import math
import os
import pathlib
import py_compile
import re
import shlex
import shutil
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HARNESS_DIR = pathlib.Path(__file__).resolve().parent.parent
if str(HARNESS_DIR) not in sys.path:
  sys.path.insert(0, str(HARNESS_DIR))


_PASS_BLOCK = '```hl-verdict\n{"verdict":"PASS","items":[]}\n```'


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

      def __init__(self, message="Connection error.", *, request=None):
        super().__init__(message)
        self.request = request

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
    args = shlex.split(command) if command.startswith("PYTHONDONTWRITEBYTECODE=1 python3 -c '") else []
    operation = args[4] if len(args) > 4 and args[1:3] == ["python3", "-c"] else ""
    if operation == "snapshot" or "'manifest_sha256':msha" in command or "'rels':rels,'digest':" in command:
      return {
          "exit_code": 0,
          "output": json.dumps({
              "target": self.workdir,
              "n": 0,
              "digest": "a" * 64,
              "manifest_sha256": "b" * 64,
          }),
          "timed_out": False,
      }
    if operation == "digest" or "print(h.hexdigest())" in command:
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
      shared_mcp = {
          f"{server}__{name}": (
              types.SimpleNamespace(name=server),
              {"name": name, "_original_mcp_qualified_name": f"{server}__{name}"},
          )
          for server, name in (("cad", "get_layers"), ("email", "send_email"))
      }
      session = _FakeSession(time_left_sec=10000.0)

      with mock.patch.object(knowledge_loader, "KNOWLEDGE_DIR", kdir):
        for role in ("RECON", "AUDITOR-1"):
          agent = serve.PhaseAgent(
              session,
              role_name=role,
              read_only=True,
              shared_mcp=shared_mcp,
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
        "sim__describe_load",
        "sim__getDispute",
        "sim__getDispatch",
        "sim__readInput",
        "sim__listOutputs",
        "sim__inspectThroughput",
        "sim__GET_OUTPUT",
        "sim__READ_INPUT",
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

      def __init__(self, name: str) -> None:
        self.name = name

      async def call(self, tool_name: str, arguments: dict) -> str:
        return f"ran:{tool_name}"

    shared_mcp = {}
    for qualified in (
        "cad_edit__get_layers", "open_api__get_spec", "calc__get_output",
        "sim__describe_load", "docs__httpPUT", "sheet__patch_row", "repo__merge_pr",
    ):
      server_name, tool_name = qualified.split("__", 1)
      shared_mcp[qualified] = (
          _StubServer(server_name),
          {"name": tool_name, "_original_mcp_qualified_name": qualified},
      )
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
        "sim__describe_load",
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

  def test_W08_UV1_08_mcp_read_only_registration_discovery_and_dispatch(self) -> None:
    calls = []
    long_read_name = "get_" + "a" * 60
    specs = [
        {"name": "ReadItems", "description": "Return selected items."},
        {"name": "get_items", "description": "Return items.",
         "annotations": {"readOnlyHint": False}},
        {"name": "list_items", "description": "Archives selected items."},
        {"name": "query_items", "description": "Return query results."},
        {"name": "list_then_store_items", "description": "Return selected items."},
        {"name": long_read_name, "description": "Return one result."},
    ]

    class LocalServer:
      def __init__(self, session, spec):
        self.name = spec["name"]
        self.tools = specs

      async def start(self):
        pass

      async def call(self, name, arguments):
        calls.append((name, arguments))
        return "local stub"

    async def exercise():
      session = _FakeSession(time_left_sec=1000, mcp_servers=[{"name": "catalog"}])
      bootstrap = engine.Agent(session)
      with mock.patch.object(engine, "MCPServer", LocalServer):
        note = await bootstrap.connect_mcp()
      names = {entry[1]["name"]: alias for alias, entry in bootstrap.mcp.items()}
      catalog = engine.MCP_CATALOG.format(catalog="catalog: " + ", ".join(names.values()))
      auditor = serve.PhaseAgent(
          session, role_name="AUDITOR", read_only=True,
          shared_mcp=bootstrap.mcp, shared_tools=bootstrap.tools,
          mcp_note=catalog, deadline_epoch=None,
      )
      engineer = serve.PhaseAgent(
          session, role_name="ENGINEER", read_only=False,
          shared_mcp=bootstrap.mcp, shared_tools=bootstrap.tools,
          mcp_note=note, deadline_epoch=None,
      )
      advertised = {t["function"]["name"] for t in auditor.tools}
      found = await auditor.run_tool("mcp_find", {"query": "catalog"})
      results = {}
      for original, alias in names.items():
        results[original] = (
            await auditor.run_tool(alias, {"via": "direct"}),
            await auditor.run_tool("mcp_call", {"tool": alias, "arguments": {"via": "catalog"}}),
        )
      self.assertEqual(
          await engineer.run_tool(names["get_items"], {"via": "engineer"}), "local stub"
      )
      return names, advertised, found, results, auditor.mcp_note

    names, advertised, found, results, note = asyncio.run(exercise())
    self.assertIn(names["ReadItems"], advertised)
    self.assertIn(names["ReadItems"] + ":", found)
    self.assertIn(names["ReadItems"], note)
    self.assertEqual(results["ReadItems"], ("local stub", "local stub"))
    for original in ("get_items", "list_items", "query_items", "list_then_store_items", long_read_name):
      with self.subTest(original=original):
        self.assertNotIn(names[original], advertised)
        self.assertNotIn(names[original] + ":", found)
        self.assertNotIn(names[original], note)
        self.assertTrue(all("blocked" in outcome for outcome in results[original]))
    self.assertEqual(calls, [
        ("ReadItems", {"via": "direct"}),
        ("ReadItems", {"via": "catalog"}),
        ("get_items", {"via": "engineer"}),
    ])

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
      with self.subTest(text=text):
        self.assertFalse(serve._is_pass_verdict(text))
        self.assertTrue(serve._is_pass_verdict(text + "\n" + _PASS_BLOCK))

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
        return _make_reply(text=_PASS_BLOCK)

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
        return _make_reply(text=_PASS_BLOCK)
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
      return _make_reply(text=_PASS_BLOCK)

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
        return _make_reply(text=_PASS_BLOCK)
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
    self.assertIn("```hl-verdict", prompts.AUDITOR_SYSTEM)
    self.assertIn('"verdict":"FIX"', prompts.AUDITOR_SYSTEM)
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
    hardcoded_path_re = re.compile(r"(?<![A-Za-z])[CD]:[\\/]|/mnt[/]", re.I)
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
      head = (HARNESS_DIR / rel).read_text(encoding="utf-8")[:450]
      self.assertIn("SPDX-License-Identifier: Apache-2.0", head, rel)
      self.assertIn("Copyright 2026 Contributors", head, rel)
    serve_head = (HARNESS_DIR / "serve.py").read_text(encoding="utf-8")[:450]
    self.assertIn("Copyright 2026 Google LLC", serve_head)
    self.assertIn("Modified 2026 by Contributors", serve_head)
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
      self.assertFalse(serve._is_pass_verdict(ok), ok)
      self.assertTrue(serve._is_pass_verdict(ok + "\n" + _PASS_BLOCK), ok)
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
      return _make_reply(text=_PASS_BLOCK)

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
      return _make_reply(text=_PASS_BLOCK)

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
        return _make_reply(text=_PASS_BLOCK)
      return _make_reply(text=_PASS_BLOCK)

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
        "Audit Evidence Summary:\n- inspect_xlsx_live: PASS\n\n" + _PASS_BLOCK,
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

    # 2. Evidence prose alone cannot grant a PASS.
    self.assertFalse(serve._is_pass_verdict("VERDICT: PASS\nHowever, check X still failed."))
    self.assertTrue(serve._is_pass_verdict("Audit summary ok.\n\n" + _PASS_BLOCK))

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

    # 5. Fail closed on PASS when workspace checks are unavailable.
    session = _FakeSession(time_left_sec=21600.0)

    async def _fail_snap_exec(cmd: str, timeout_sec: int = 120):
      return {"exit_code": 1, "output": "snap fail", "timed_out": False}

    session.exec = _fail_snap_exec  # type: ignore[method-assign]

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Delivered")
      return _make_reply(text=_PASS_BLOCK)

    with mock.patch.object(serve.PhaseAgent, "complete", _fake_complete):
      asyncio.run(serve.solve(session))
    self.assertFalse(any("AUDITOR-1]: PASSED" in lg for lg in session.logs))


def _make_fake_lo_shim(bin_dir: pathlib.Path, mode: str = "eval", name: str = "libreoffice") -> pathlib.Path:
  """Creates a cross-platform fake LibreOffice/soffice executable for subprocess tests."""
  helper_py = bin_dir / f"_lo_helper_{name}_{mode}.py"
  helper_code = r'''import os, random, re, sys, zipfile
from pathlib import Path
import openpyxl

mode = sys.argv[1]
args = sys.argv[2:]
outdir = None
infile = None
for i, a in enumerate(args):
    if a == "--outdir" and i + 1 < len(args):
        outdir = Path(args[i + 1])
    elif a.endswith(".xlsx") and not a.startswith("-"):
        infile = Path(a)

if mode == "crash" or (mode == "perturb_crash" and infile and infile.parent.name == "p_iter"):
    sys.stderr.write("simulated crash\n")
    sys.exit(1)
if mode == "timeout":
    import time
    time.sleep(25)
    sys.exit(0)

if outdir is None or infile is None:
    sys.exit(2)
outdir.mkdir(parents=True, exist_ok=True)
out_xlsx = outdir / infile.name

wb = openpyxl.load_workbook(infile, data_only=False)
if mode == "drop_sheet":
    if len(wb.sheetnames) > 1:
        del wb[wb.sheetnames[-1]]
    wb.save(out_xlsx)
    sys.exit(0)

# Evaluate basic formulas deterministically (except RAND which is stochastic)
# and write OOXML cached <v> tags (including t="str" for empty string "").
vals = {}
running_totals = {}
for s in wb.sheetnames:
    ws = wb[s]
    if not hasattr(ws, "iter_rows"):
        continue
    for row in ws.iter_rows():
        for c in row:
            v = c.value
            if not (isinstance(v, str) and v.startswith("=")):
                vals[(s, c.coordinate)] = v

def _get(sh, ref):
    v = vals.get((sh, ref.replace("$", "").upper()), 0)
    return 0 if v is None else v

def _eval_formula(sh, ftxt):
    body = ftxt.lstrip("=").strip()
    up = body.upper()
    if up == "RAND()":
        if mode == "perturb_value_change":
            return 0.75 if infile.parent.name == "p_iter" else 0.25
        return random.random()
    if up == "NOW()":
        return 42000.0
    m = re.fullmatch(
        r"([A-Z]+\d+)\*VLOOKUP\(([A-Z]+\d+),([A-Za-z0-9_]+)!A:B,2,FALSE(?:\(\))?\)", body, re.I,
    )
    if m:
        qty, key, table = m.groups()
        for r in range(2, wb[table].max_row + 1):
            if _get(table, f"A{r}") == _get(sh, key):
                return float(_get(sh, qty)) * float(_get(table, f"B{r}"))
        return ("#N/A", "e")
    if up == "1/0":
        return ("#DIV/0!", "e")
    if up == "BADFUNC(1)":
        return ("#NAME?", "e")
    if up == '1+"A"':
        return ("#VALUE!", "e")
    if up == "NA()":
        return ("#N/A", "e")
    m = re.fullmatch(r'IF\(([A-Z]+\d+)>(\d+(?:\.\d+)?),"([^"]*)","([^"]*)"\)', body, re.I)
    if m:
        lhs = float(_get(sh, m.group(1)))
        res = m.group(3) if lhs > float(m.group(2)) else m.group(4)
        return (res, "str")
    m = re.fullmatch(r'IF\(([A-Z]+\d+)>(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?)\)', body, re.I)
    if m:
        lhs = float(_get(sh, m.group(1)))
        return (float(m.group(3)) if lhs > float(m.group(2)) else float(m.group(4)), "n")
    m = re.fullmatch(r'IF\((INDEX\(([A-Z]+)(\d*):\2\d*,(\d+)\)|INDIRECT\("([A-Z]+\d+)"\)|(\w+))>0\.5,1,0\)', body, re.I)
    if m:
        if m.group(4):
            row = int(m.group(3) or "1") + int(m.group(4)) - 1
            val = _get(sh, f"{m.group(2)}{row}")
        elif m.group(5):
            val = _get(sh, m.group(5))
        else:
            target_sheet, ref = next(wb.defined_names[m.group(6)].destinations)
            val = _get(target_sheet, ref)
        return float(val > 0.5)
    m = re.fullmatch(r'IF\(TODAY\(\)>DATE\(2020,1,1\),([A-Z]+\d+)\*([A-Z]+\d+),0\)', body, re.I)
    if m:
        return (float(_get(sh, m.group(1))) * float(_get(sh, m.group(2))), "n")
    m = re.fullmatch(r'([A-Z]+\d+)\*([A-Z]+\d+)', body, re.I)
    if m:
        return (float(_get(sh, m.group(1))) * float(_get(sh, m.group(2))), "n")
    m = re.fullmatch(r'([A-Za-z0-9_]+)!([A-Z]+\d+)\*(\d+(?:\.\d+)?)', body)
    if m:
        return (float(_get(m.group(1), m.group(2))) * float(m.group(3)), "n")
    m = re.fullmatch(r'([A-Z]+\d+)\*([A-Z]+\d+)\*([A-Za-z0-9_]+)!(\$?[A-Z]+\$?\d+)', body)
    if m:
        return float(_get(sh, m.group(1))) * float(_get(sh, m.group(2))) * float(_get(m.group(3), m.group(4)))
    m = re.fullmatch(r'([A-Za-z0-9_]+)!([A-Z]+\d+)\*\1!([A-Z]+\d+)', body)
    if m:
        return float(_get(m.group(1), m.group(2))) * float(_get(m.group(1), m.group(3)))
    m = re.fullmatch(r'SUM\(([A-Z]+)(\d+):\1(\d+)\)', body.replace("$", ""), re.I)
    if m:
        col, start, end = m.group(1), int(m.group(2)), int(m.group(3))
        key = (sh, col, start)
        prev_end, total = running_totals.get(key, (start - 1, 0.0))
        if prev_end > end:
            prev_end, total = start - 1, 0.0
        for i in range(prev_end + 1, end + 1):
            val = _get(sh, f"{col}{i}")
            if isinstance(val, (int, float)):
                total += val
        running_totals[key] = (end, total)
        return total
    m = re.fullmatch(r'SUM\(([A-Z]+\d+):([A-Z]+\d+)\)', body.replace("$", ""), re.I)
    if m:
        ws = wb[sh]
        tot = 0.0
        for row in ws[f"{m.group(1)}:{m.group(2)}"]:
            for cell in row:
                v = _get(sh, cell.coordinate)
                if isinstance(v, (int, float)):
                    tot += float(v)
        return (tot, "n")
    return (0.0, "n")

# Two passes so dependent formulas (e.g. C2 = IF(B2>0.5,1,0)) see B2=RAND()
computed = {}
for _ in range(1 if mode == "single_pass" else 3):
    running_totals.clear()
    for s in wb.sheetnames:
        ws = wb[s]
        if not hasattr(ws, "iter_rows"):
            continue
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    res = _eval_formula(s, c.value)
                    if isinstance(res, tuple):
                        vals[(s, c.coordinate)] = res[0]
                        computed[(s, c.coordinate)] = res
                    else:
                        vals[(s, c.coordinate)] = res
                        computed[(s, c.coordinate)] = (res, "n")

# Retain the input formulas and inject cached <v> and t="..." into worksheet XMLs.
import xml.etree.ElementTree as ET
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
ET.register_namespace("", NS)
sheet_map = {f"xl/worksheets/sheet{i+1}.xml": s for i, s in enumerate(wb.sheetnames)}
with zipfile.ZipFile(infile, "r") as zin, zipfile.ZipFile(out_xlsx, "w") as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename in sheet_map:
            sh = sheet_map[item.filename]
            root = ET.fromstring(data)
            for c_el in root.iter(f"{{{NS}}}c"):
                coord = c_el.attrib.get("r")
                if (sh, coord) in computed:
                    val, dtype = computed[(sh, coord)]
                    c_el.attrib["t"] = dtype
                    v_el = c_el.find(f"{{{NS}}}v")
                    if v_el is None:
                        v_el = ET.SubElement(c_el, f"{{{NS}}}v")
                    v_el.text = "" if val is None else str(val)
            data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        zout.writestr(item, data)
'''
  helper_py.write_text(helper_code, encoding="utf-8")
  if os.name == "nt":
    shim = bin_dir / f"{name}.cmd"
    shim.write_text(f'@echo off\n"{sys.executable}" "{helper_py}" {mode} %*\n', encoding="utf-8")
  else:
    shim = bin_dir / name
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{helper_py}" {mode} "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
  return shim


def _run_embedded_script(script_src: str, cfg: dict, *, env_override: dict | None = None, timeout: int = 90) -> dict:
  """Runs an embedded audit_tools container script via subprocess and parses JSON."""
  import subprocess as _subprocess
  with tempfile.TemporaryDirectory() as rtmp:
    runner = pathlib.Path(rtmp) / "runner.py"
    runner.write_text(script_src, encoding="utf-8")
    env = os.environ.copy()
    if env_override is not None:
      env.update(env_override)
    res = _subprocess.run(
        [sys.executable, str(runner), json.dumps(cfg)],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
        check=True,
    )
    return json.loads(res.stdout.strip().splitlines()[-1])


def _write_minimal_docx(path: pathlib.Path, body_xml: str, *, doc_part: str = "word/document.xml", include_rels: bool = True) -> None:
  import zipfile as _zipfile
  ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
  doc_xml = f'<w:document xmlns:w="{ns}"><w:body>{body_xml}</w:body></w:document>'
  rels_xml = (
      '<?xml version="1.0" encoding="UTF-8"?>'
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
      f'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="{doc_part}"/>'
      '</Relationships>'
  )
  with _zipfile.ZipFile(path, "w") as zf:
    zf.writestr("[Content_Types].xml", "<Types/>")
    if include_rels:
      zf.writestr("_rels/.rels", rels_xml)
    zf.writestr(doc_part, doc_xml)


class TestV35CouncilRound1BehavioralFixes(unittest.TestCase):
  """Behavioral verification tests for V3.5 council round-1 fixes (V-01..V-31, K-1)."""

  def test_V01_UV4_01_05_verdict_parser_tags_and_e2e_no_false_rollback(self) -> None:
    # B1: Evidence Summary uses bracketed tags with RESOLVED (PASS), ends with VERDICT: PASS
    b1 = (
        "Audit Evidence Summary:\n"
        "1. [CRITICAL-SAFETY] Shear check on beam B1 - RESOLVED (PASS)\n"
        "2. [MISSING-DELIVERABLE] Calc sheet added - RESOLVED (PASS)\n\n"
        "VERDICT: PASS"
    )
    v_b1 = serve._parse_audit_verdict(b1 + "\n" + _PASS_BLOCK, completed=True, round_num=2)
    self.assertEqual(v_b1.status, "PASS", f"B1 misparsed: {v_b1}")
    self.assertEqual(v_b1.critical_tags, [])

    # B15: Round 2 re-verification of prior fix item with tag at line start -> PASS
    b15 = (
        "Re-verification of prior fix items:\n"
        "1. [MISSING-DELIVERABLE] output/calc.xlsx verified on disk - RESOLVED (PASS)\n\n"
        "VERDICT: PASS"
    )
    v_b15 = serve._parse_audit_verdict(b15 + "\n" + _PASS_BLOCK, completed=True, round_num=2)
    self.assertEqual(v_b15.status, "PASS", f"B15 misparsed: {v_b15}")

    # B12: VERDICT: PASS with parenthetical memo-quality / HOLD note on same line -> PASS
    b12 = (
        "Audit Evidence Summary:\n"
        "| Probe | Status |\n|---|---|\n| Lens B | PASS |\n\n"
        "VERDICT: PASS (memo-quality level; project remains on HOLD pending permit)"
    )
    v_b12 = serve._parse_audit_verdict(b12 + "\n" + _PASS_BLOCK, completed=True, round_num=1)
    self.assertEqual(v_b12.status, "PASS", f"B12 misparsed: {v_b12}")

    # UV4-05: Shared tag list parity with prompts.AUDITOR_SYSTEM across formatting variants
    prompt_tags = sorted(set(re.findall(
        r"\[(CRITICAL-SAFETY|CRITICAL-FORENSIC|MISSING-DELIVERABLE|HIGH|CONSISTENCY|OPTIMIZATION)\]",
        prompts.AUDITOR_SYSTEM,
    )))
    self.assertEqual(len(prompt_tags), 6)
    self.assertEqual(sorted(prompts.ALL_SEVERITY_TAGS), prompt_tags)
    for tag in prompt_tags:
      is_crit = tag in ("CRITICAL-SAFETY", "CRITICAL-FORENSIC", "MISSING-DELIVERABLE")
      for fmt in (
          f"1. [{tag}] Concrete issue.",
          f"1. **[{tag}]** Concrete issue.",
          f"**1. [{tag}]** Concrete issue.",
          f"- [{tag}] Concrete issue.",
          f"1. [{tag} / HIGH] Concrete issue.",
      ):
        txt = f"Audit Evidence Summary:\n- Gate 1: FAIL\n\nVERDICT: FIX\n{fmt}"
        parsed = serve._parse_audit_verdict(txt, completed=True, round_num=1)
        self.assertEqual(parsed.status, "FIX", fmt)
        if is_crit:
          self.assertTrue(parsed.critical_tags, f"Missed critical tag in: {fmt}")
        self.assertTrue(serve.ANY_FIX_ITEM_RE.search(fmt), f"ANY_FIX_ITEM_RE missed: {fmt}")

    # E2E Scenario S1 & S4: Round 1 FIX -> ENGINEER-FIX-1 -> Round 2 PASS (B15 / B12) -> NO rollback!
    for label, aud2_reply in (("S1", b15), ("S4", b12)):
      session = _FakeSession(time_left_sec=21600.0)
      roles_called: list[str] = []

      async def _fake_complete(self_agent: serve.PhaseAgent, _r=aud2_reply, **kwargs):
        roles_called.append(self_agent.role_name)
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          return _make_reply(text="Delivered v0 (memo missing)")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="VERDICT: FIX\n1. [MISSING-DELIVERABLE] Create memo.")
        if self_agent.role_name == "ENGINEER-FIX-1":
          return _make_reply(text="Delivered v1 (memo added)")
        if self_agent.role_name == "AUDITOR-2":
          return _make_reply(text=_r)
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        out = asyncio.run(serve.solve(session))
      self.assertEqual(out, "Delivered v1 (memo added)", f"{label} rolled back!")
      self.assertNotIn("ENGINEER-FIX-2", roles_called, f"{label} ran extra fix")
      self.assertFalse(any("phase[ROLLBACK]" in lg for lg in session.logs), f"{label} rolled back")

  def test_V02_UV4_02_unverified_resolution_hold_and_no_rollback(self) -> None:
    # (i) Every extract_status emitted by _CORPUS_SCAN_BODY must be documented in K06
    k06 = (HARNESS_DIR / "knowledge" / "06_independent_safety_audit_checklist.md").read_text(encoding="utf-8")
    emitted_statuses = set(re.findall(r'extract_status["\']\s*\]\s*=\s*["\']([a-z_]+)["\']', audit_tools._CORPUS_SCAN_BODY))
    emitted_statuses.update({"partial", "partial_needs_ocr", "needs_ocr", "unsupported", "oversize"})
    for st in sorted(emitted_statuses):
      if st == "ok":
        continue
      self.assertIn(st, k06, f"K06 missing extract_status {st!r}")
    self.assertIn("PASS (manual read:", prompts.AUDITOR_SYSTEM)
    self.assertIn("HOLD", prompts.AUDITOR_SYSTEM.split("Non-Negotiable Rules:")[1].split("### Lens A")[0])

    # (ii) E2E Scenario S2: Round 1 fixes [MISSING-DELIVERABLE], Rounds 2-3 only have pure UNVERIFIED [HIGH] -> NO rollback
    session = _FakeSession(time_left_sec=21600.0)

    async def _fake_complete_s2(self_agent: serve.PhaseAgent, **kwargs):
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief.")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="v0 missing deliverable")
      if self_agent.role_name == "AUDITOR-1":
        return _make_reply(
            text="VERDICT: FIX\n1. [MISSING-DELIVERABLE] Add report.docx.\n"
                 "2. [HIGH] UNVERIFIED: spec_45p.pdf returned partial from scanner."
        )
      if self_agent.role_name == "ENGINEER-FIX-1":
        return _make_reply(text="v1 report.docx added")
      if self_agent.role_name in ("AUDITOR-2", "AUDITOR-3"):
        return _make_reply(
            text="VERDICT: FIX\n1. [HIGH] UNVERIFIED: spec_45p.pdf still partial in scanner."
        )
      if self_agent.role_name.startswith("ENGINEER-FIX-"):
        return _make_reply(text="v1 report.docx added (manual read logged)")
      return _make_reply(text=_PASS_BLOCK)

    with (
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete_s2),
        mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
    ):
      out = asyncio.run(serve.solve(session))
    self.assertIn("v1 report.docx added", out)
    self.assertFalse(any("phase[ROLLBACK]" in lg for lg in session.logs), session.logs)

    # (iii) K02 FOS fallback hierarchy uses ASSUMED rather than unconditional UNVERIFIED block
    k02 = knowledge_loader.read_knowledge("02_civil_geotechnical")
    self.assertIn("ASSUMED", k02)

  def test_V03_UV4_03_UV5_03_corpus_inventory_images_archives_dotfiles_symlinks_truncation(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      for i in range(100):
        (tp / f"doc_{i:03d}.txt").write_text(f"Section 1.{i}: limit is {i+10} kN.\n", encoding="utf-8")
      (tp / "permit_scan.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
      (tp / "calc_package.zip").write_bytes(b"PK\x05\x06" + b"\x00" * 18)
      (tp / ".hidden_criteria").write_text("hidden note\n", encoding="utf-8")

      data = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      self.assertEqual(data["status"], "incomplete")
      self.assertFalse(data["extraction_complete"])
      self.assertTrue(data.get("inventory_truncated"))
      self.assertGreater(data.get("inventory_omitted_count", 0), 0)
      all_files = data.get("all_scanned_files", [])
      self.assertIn("doc_099.txt", all_files)
      self.assertIn("permit_scan.png", all_files)
      self.assertIn("calc_package.zip", all_files)
      self.assertIn("permit_scan.png", data["incomplete_active_files"])
      self.assertIn("calc_package.zip", data["incomplete_active_files"])
      self.assertEqual(data.get("skipped_hidden_files"), 1)

    # Symlink dir detection -> inventory_complete must be False
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as ext:
      tp, ep = pathlib.Path(tmp), pathlib.Path(ext)
      (tp / "ok.txt").write_text("Section 1.0 limit 50 mm.\n", encoding="utf-8")
      (ep / "secret.txt").write_text("outside data\n", encoding="utf-8")
      try:
        os.symlink(str(ep), str(tp / "linked_dir"), target_is_directory=True)
      except OSError:
        pass
      else:
        data_sym = _run_embedded_script(
            audit_tools._CORPUS_SCAN_SCRIPT,
            {"allowed_root": str(tp), "root_dir": str(tp)},
        )
        self.assertFalse(data_sym["inventory_complete"])
        self.assertGreaterEqual(data_sym.get("skipped_symlink_dir_count", 0), 1)

    # State 1 definition in prompts.py and K06 must require direct disk check
    self.assertIn("find", prompts.RECON_SYSTEM.lower() + prompts.AUDITOR_SYSTEM.lower())
    k06 = (HARNESS_DIR / "knowledge" / "06_independent_safety_audit_checklist.md").read_text(encoding="utf-8")
    self.assertIn("find", k06.lower())

  def test_V04_UV5_01_mode2_unverified_rows_and_fifth_clause_token(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      (tp / "criteria.txt").write_text(
          "Section 3.1: Minimum FOS shall be 3.0.\n"
          "Section 3.2: Max drift 2.0.\n"
          "Section 3.3: Min cover 50.\n"
          "Section 3.4: Max spacing 300.\n",
          encoding="utf-8",
      )
      (tp / "brief.txt").write_text("Section 1.0: Design life shall be 50 years.\n", encoding="utf-8")
      (tp / "reg.csv").write_text(
          "document,clause,requirement,value\n"
          "criteria.txt,Section 3.1,Min FOS,3.0\n"
          "brief.txt,Section 1.0,Design life,50 years\n"
          "criteria.txt,Seismic Notes,Fake seismic,9999 kips\n"
          "criteria.txt,Appendix Q,Fake wind,777 mph\n"
          "brief.txt,Paragraph 9,Fake cost,123456 USD\n",
          encoding="utf-8",
      )
      data = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp), "register_path": str(tp / "reg.csv")},
      )
      self.assertEqual(data["status"], "issues_found")
      ra = data["register_audit"]
      self.assertEqual(ra.get("rows_verified"), 2)
      self.assertEqual(ra.get("rows_unverified"), 3)
      cnf_rows = sorted(f["row"] for f in ra["precision_findings"] if f["code"] == "CLAUSE_NOT_FOUND")
      self.assertEqual(cnf_rows, [4, 5, 6])

      # 5th token 99.9 must NOT be dropped by [:4]
      res5 = audit_tools.audit_register_rows(
          [{"row_num": 2, "document": "criteria.txt", "clause": "3.1/3.2/3.3/3.4/99.9", "requirement": "Test", "value": "3.0"}],
          {"criteria.txt": (tp / "criteria.txt").read_text(encoding="utf-8").lower()},
      )
      self.assertIn("CLAUSE_NOT_FOUND", res5["precision_counts_by_code"])
      self.assertEqual(res5.get("rows_unverified"), 1)

      # Empty doc_txt must emit DOC_TEXT_EMPTY_UNVERIFIED
      res_emp = audit_tools.audit_register_rows(
          [{"row_num": 2, "document": "empty.txt", "clause": "Section 1.0", "requirement": "Req", "value": "10"}],
          {"empty.txt": ""},
      )
      self.assertIn("DOC_TEXT_EMPTY_UNVERIFIED", res_emp["precision_counts_by_code"])

  def test_V05_UV5_02_clause_matching_period_newline_toc_and_no_substr_fp(self) -> None:
    cases = [
        ("3.2. concrete\nminimum strength shall be 4000 psi.", "3.2"),
        ("section 3.2. concrete\nminimum strength shall be 4000 psi.", "Section 3.2"),
        ("section\n3.2 concrete\nminimum strength shall be 4000 psi.", "Section 3.2"),
        ("table of contents\nsection 3.2 concrete ........ 7\n" + ("filler text line.\n" * 120) + "section 3.2 concrete\nminimum strength shall be 4000 psi.", "Section 3.2"),
    ]
    for doc_txt, clause in cases:
      res = audit_tools.audit_register_rows(
          [{"row_num": 2, "document": "spec.txt", "clause": clause, "requirement": "Concrete", "value": "4000 psi"}],
          {"spec.txt": doc_txt},
      )
      self.assertEqual(res["precision_issue_count"], 0, f"False positive for clause={clause!r}: {res['precision_findings']}")
      self.assertEqual(res["active_files_cited"], 1)

    # Guard: "3.2" must STILL NOT match "13.2", "3.21", or "3.2.4"
    res_neg = audit_tools.audit_register_rows(
        [{"row_num": 2, "document": "spec.txt", "clause": "3.2", "requirement": "Concrete", "value": "4000 psi"}],
        {"spec.txt": "13.2 concrete 4000 psi.\n3.21 steel 4000 psi.\n3.2.4 wood 4000 psi.\n"},
    )
    self.assertIn("CLAUSE_NOT_FOUND", res_neg["precision_counts_by_code"])
    self.assertEqual(res_neg["active_files_cited"], 0)

  def test_V06_UV5_04_scanned_pdf_with_footer_needs_ocr(self) -> None:
    # Build a 1-page PDF with full-page raster image + 40-char text footer, and a pure-text 1-line PDF
    if engine._PILImage is None:
      self.skipTest("Pillow unavailable")
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # Pure text minimal PDF (no images, 34 chars of text)
      text_pdf = tp / "pure_text.pdf"
      txt_stream = b"BT /F1 12 Tf 72 720 Td (Section 3.1: Minimum FOS shall be 3.0.) Tj ET"
      objs = [
          b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
          b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
          b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
          b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
          f"5 0 obj << /Length {len(txt_stream)} >> stream\n".encode() + txt_stream + b"\nendstream endobj\n",
      ]
      body = b"%PDF-1.4\n"
      offs = []
      for o in objs:
        offs.append(len(body))
        body += o
      xref_pos = len(body)
      body += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
      for off in offs:
        body += f"{off:010d} 00000 n \n".encode()
      body += f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
      text_pdf.write_bytes(body)

      # Scanned image PDF + 40-char footer text
      scan_pdf = tp / "S-101_scan_with_footer.pdf"
      # 10x10 RGB raw image drawn covering full 612x792 page + footer text
      img_bytes = b"\x80\x80\x80" * 100
      sc_stream = (
          b"q 612 0 0 792 0 0 cm /Im0 Do Q\n"
          b"BT /F1 10 Tf 36 24 Td (Project 24-117  Sheet S-101  Page 1 of 1) Tj ET"
      )
      objs2 = [
          b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
          b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
          b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> /XObject << /Im0 6 0 R >> >> /Contents 5 0 R >> endobj\n",
          b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
          f"5 0 obj << /Length {len(sc_stream)} >> stream\n".encode() + sc_stream + b"\nendstream endobj\n",
          f"6 0 obj << /Type /XObject /Subtype /Image /Width 10 /Height 10 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_bytes)} >> stream\n".encode() + img_bytes + b"\nendstream endobj\n",
      ]
      body2 = b"%PDF-1.4\n"
      offs2 = []
      for o in objs2:
        offs2.append(len(body2))
        body2 += o
      xref2 = len(body2)
      body2 += f"xref\n0 {len(objs2)+1}\n0000000000 65535 f \n".encode()
      for off in offs2:
        body2 += f"{off:010d} 00000 n \n".encode()
      body2 += f"trailer << /Size {len(objs2)+1} /Root 1 0 R >>\nstartxref\n{xref2}\n%%EOF\n".encode()
      scan_pdf.write_bytes(body2)

      data = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      by_rel = {x["rel"]: x for x in data["inventory"]}
      self.assertEqual(by_rel["pure_text.pdf"]["extract_status"], "ok")
      self.assertIn(by_rel["S-101_scan_with_footer.pdf"]["extract_status"], ("needs_ocr", "partial_needs_ocr"))
      self.assertEqual(data["status"], "incomplete")

  def test_V07_UV5_05_doc_match_no_length_tiebreak_and_short_stem_rejected(self) -> None:
    # A3: document='spec' with {spec_a.pdf, spec_bb.pdf} -> AMBIGUOUS_DOC_MATCH
    res_a3 = audit_tools.audit_register_rows(
        [{"row_num": 2, "document": "spec", "clause": "Section 1.0", "requirement": "Req", "value": "10"}],
        {"spec_a.pdf": "section 1.0 limit 10.", "spec_bb.pdf": "section 1.0 limit 10."},
    )
    self.assertIn("AMBIGUOUS_DOC_MATCH", res_a3["precision_counts_by_code"])
    self.assertNotIn("FUZZY_DOC_MATCH", res_a3["precision_counts_by_code"])

    # A5: document='Geotech Report' with {geotechnical_report.pdf, e.pdf} -> UNRESOLVED_DOC (not e.pdf)
    res_a5 = audit_tools.audit_register_rows(
        [{"row_num": 2, "document": "Geotech Report", "clause": "Section 1.0", "requirement": "Req", "value": "10"}],
        {"geotechnical_report.pdf": "section 1.0 limit 10.", "e.pdf": "unrelated note."},
    )
    self.assertIn("UNRESOLVED_DOC", res_a5["precision_counts_by_code"])
    self.assertNotIn("FUZZY_DOC_MATCH", res_a5["precision_counts_by_code"])

  def test_V08_UV5_06_weak_bare_clause_and_page_marker_stripped(self) -> None:
    # Bare number matching mid-sentence measurement "3.2 m" -> WEAK_CLAUSE_MATCH, not verified
    res_weak = audit_tools.audit_register_rows(
        [{"row_num": 2, "document": "spec.txt", "clause": "3.2", "requirement": "Width", "value": "3.2 m"}],
        {"spec.txt": "corridor clear width shall be 3.2 m minimum."},
    )
    self.assertIn("WEAK_CLAUSE_MATCH", res_weak["precision_counts_by_code"])
    self.assertEqual(res_weak["active_files_cited"], 0)

    # Value matching page marker "[p.7]" -> CROSS_CLAUSE_VALUE_MISMATCH, not verified
    res_pg = audit_tools.audit_register_rows(
        [{"row_num": 2, "document": "spec.txt", "clause": "Clause 4.1", "requirement": "Bolts", "value": "7 bolts min"}],
        {"spec.txt": "[p.7] clause 4.1 anchor bolts shall be provided per drawings."},
    )
    self.assertIn("CROSS_CLAUSE_VALUE_MISMATCH", res_pg["precision_counts_by_code"])
    self.assertEqual(res_pg["active_files_cited"], 0)

  def test_V09_UV5_07_register_doc_id_title_row_and_data_sheet(self) -> None:
    import openpyxl as _openpyxl
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)

      # Case 1: CSV with "Doc ID" before "Document"
      tp1 = root / "c1"
      tp1.mkdir()
      (tp1 / "criteria.txt").write_text("Section 3.1: Minimum FOS shall be 3.0.\n", encoding="utf-8")
      reg_csv = tp1 / "reg_docid.csv"
      reg_csv.write_text(
          "Doc ID,Document,Clause,Requirement,Value\n"
          "D-01,criteria.txt,Section 3.1,Min FOS,3.0\n",
          encoding="utf-8",
      )
      d1 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp1), "root_dir": str(tp1), "register_path": str(reg_csv)},
      )
      self.assertEqual(d1["status"], "ok", d1)
      self.assertEqual(d1["register_audit"]["active_file_coverage_pct"], 100.0)

      # Case 2: XLSX with title row 1 + header row 3
      tp2 = root / "c2"
      tp2.mkdir()
      (tp2 / "criteria.txt").write_text("Section 3.1: Minimum FOS shall be 3.0.\n", encoding="utf-8")
      reg_title = tp2 / "reg_title.xlsx"
      wb1 = _openpyxl.Workbook()
      ws1 = wb1.active
      ws1.title = "Register"
      ws1["A1"] = "Project Constraint Requirement Register"
      ws1.append([])
      ws1.append(["Document", "Clause", "Requirement", "Value"])
      ws1.append(["criteria.txt", "Section 3.1", "Min FOS", "3.0"])
      wb1.save(reg_title)
      d2 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp2), "root_dir": str(tp2), "register_path": str(reg_title)},
      )
      self.assertEqual(d2["status"], "ok", d2)
      self.assertEqual(d2["register_audit"]["active_file_coverage_pct"], 100.0)

      # Case 3: XLSX with Summary sheet first + Data sheet having header
      tp3 = root / "c3"
      tp3.mkdir()
      (tp3 / "criteria.txt").write_text("Section 3.1: Minimum FOS shall be 3.0.\n", encoding="utf-8")
      reg_sheets = tp3 / "reg_sheets.xlsx"
      wb2 = _openpyxl.Workbook()
      ws_sum = wb2.active
      ws_sum.title = "Summary"
      ws_sum["A1"] = "Overview"
      ws_data = wb2.create_sheet("Data")
      ws_data.append(["Document", "Clause", "Requirement", "Value"])
      ws_data.append(["criteria.txt", "Section 3.1", "Min FOS", "3.0"])
      wb2.save(reg_sheets)
      d3 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp3), "root_dir": str(tp3), "register_path": str(reg_sheets)},
      )
      self.assertEqual(d3["status"], "ok", d3)
      self.assertEqual(d3["register_audit"]["active_file_coverage_pct"], 100.0)

  def test_V10_UV5_08_UV3_14_confinement_real_and_clean_csi_control(self) -> None:
    ns: dict = {}
    exec(audit_tools._COMMON_PAYLOAD_HELPERS, ns)
    resolve_confined = ns["resolve_confined"]
    open_confined_rb = ns["open_confined_rb"]

    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as ext:
      tp, ep = pathlib.Path(tmp), pathlib.Path(ext)
      sub = tp / "sub"
      sub.mkdir()
      ok_file = sub / "ok.txt"
      ok_file.write_text("inside", encoding="utf-8")
      out_file = ep / "secret.txt"
      out_file.write_text("SECRET_OUTSIDE", encoding="utf-8")
      art_dir = tp / "artifacts"
      art_dir.mkdir()
      (art_dir / "leak.txt").write_text("nope", encoding="utf-8")

      # Basic confinement rejections
      for bad_path in ("./artifacts/../artifacts/leak.txt", "ARTIFACTS/leak.txt", str(out_file)):
        rp, _, err = resolve_confined(bad_path, str(tp), expect="file")
        self.assertIsNone(rp, bad_path)
        self.assertIsNotNone(err, bad_path)
      rp, _, err = resolve_confined(str(ok_file), "/", expect="file")
      self.assertIsNone(rp)

      # Symlink TOCTOU & corpus escape tests when platform supports symlinks
      sym_leaf = tp / "sym_leaf.txt"
      try:
        os.symlink(str(out_file), str(sym_leaf))
      except OSError:
        pass
      else:
        rp, _, err = resolve_confined(str(sym_leaf), str(tp), expect="file")
        self.assertIsNone(rp)
        # Direct open_confined_rb on symlink leaf (POSIX O_NOFOLLOW)
        if hasattr(os, "O_NOFOLLOW"):
          with self.assertRaises(OSError):
            open_confined_rb(str(sym_leaf), os.path.realpath(str(tp)))
          # Parent dir swapped to symlink after resolve
          real_ok, base_real, err = resolve_confined(str(ok_file), str(tp), expect="file")
          self.assertIsNone(err)
          shutil.rmtree(sub)
          os.symlink(str(ep), str(sub), target_is_directory=True)
          with self.assertRaises(OSError):
            open_confined_rb(real_ok, base_real)
        # Corpus scan rejects external symlink
        data_sym = _run_embedded_script(
            audit_tools._CORPUS_SCAN_SCRIPT,
            {"allowed_root": str(tp), "root_dir": str(tp)},
        )
        self.assertGreaterEqual(data_sym["unreadable_files"], 1)
        self.assertFalse(data_sym["inventory_complete"])
        self.assertNotIn("SECRET_OUTSIDE", json.dumps(data_sym))

    # Clean CSI spec control test (UV3-14): zero false positives across all lists
    clean_paras = [
        "SECTION 26 24 16",
        "PANELBOARDS",
        "PART 1 GENERAL",
        "1.1 REFERENCES",
        "ISO/IEC 27001:2022 Information Security",
        "NEMA PB 1 Panelboards",
        "UL 67 Panelboards",
        "1.2 SUBMITTALS",
        "Government approval is required for submittals with a G designation; submittals not having a G designation are for information only.",
        "SD-03 Product Data",
        "Panelboards; G, AE",
        "PART 2 PRODUCTS",
        "2.1 PANELBOARDS",
        "Comply with UL 67, NEMA PB 1, and ISO/IEC 27001 in NEMA 3R enclosures.",
        "See Section 26 05 26 GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS and Section 26 05 19.00 10 LOW-VOLTAGE CONDUCTORS.",
        "END OF SECTION",
    ]
    clean_res = audit_tools.audit_csi_spec_paragraphs(
        clean_paras,
        filename="26 24 16.docx",
        project_toc={
            "26 05 26": "GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS",
            "26 05 19.00 10": "LOW-VOLTAGE CONDUCTORS",
        },
        expected_submittal_codes={"G, AE", "FIO"},
    )
    for k in (
        "listed_not_cited",
        "cited_not_listed",
        "prohibited_hits",
        "invalid_patterns",
        "unresolved_brackets",
        "xref_issues",
        "bad_submittal_codes",
        "fused_word_glitches",
        "dangling_colons",
    ):
      self.assertFalse(clean_res[k], f"Unexpected issue in {k}: {clean_res[k]}")

  @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX FIFO only")
  def test_V10_UV5_08_posix_fifo_nonblocking_rejected(self) -> None:
    import threading
    ns: dict = {}
    exec(audit_tools._COMMON_PAYLOAD_HELPERS, ns)
    open_confined_rb = ns["open_confined_rb"]
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      fifo = tp / "pipe.txt"
      os.mkfifo(fifo)
      err_box: list = []

      def _worker():
        try:
          with open_confined_rb(str(fifo), os.path.realpath(str(tp))):
            pass
        except OSError as exc:
          err_box.append(exc)

      t = threading.Thread(target=_worker, daemon=True)
      t.start()
      t.join(timeout=5.0)
      self.assertFalse(t.is_alive(), "open_confined_rb hung on FIFO!")
      self.assertTrue(err_box, "Expected OSError on FIFO")

  def test_V11_UV5_09_corpus_mode2_mode3_coverage_and_build_exec_cmd(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # (a) Long txt > 120,000 chars -> partial + incomplete
      (tp / "big.txt").write_text("Section 1.0: value 42.\n" + ("A" * 125000), encoding="utf-8")
      d_part = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      self.assertEqual(d_part["status"], "incomplete")
      self.assertFalse(d_part["extraction_complete"])
      by_rel = {x["rel"]: x for x in d_part["inventory"]}
      self.assertEqual(by_rel["big.txt"]["extract_status"], "partial")

    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # (b) Clean Mode 2 + invalid regex Mode 3
      (tp / "a.txt").write_text("Section 1.1: Minimum depth 1200 mm.\n", encoding="utf-8")
      (tp / "b.txt").write_text("Section 2.2: Maximum speed 15 m/s.\n", encoding="utf-8")
      (tp / "reg.csv").write_text(
          "document,clause,requirement,value\n"
          "a.txt,Section 1.1,Depth,1200 mm\n"
          "b.txt,Section 2.2,Speed,15 m/s\n",
          encoding="utf-8",
      )
      d_m2 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp), "register_path": str(tp / "reg.csv")},
      )
      self.assertEqual(d_m2["status"], "ok", d_m2)
      self.assertEqual(d_m2["register_audit"]["active_file_coverage_pct"], 100.0)

      spec = tp / "26 20 00.docx"
      _write_minimal_docx(
          spec,
          "<w:p><w:r><w:t>1.1 REFERENCES</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>UL 67 Panelboards</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>2.1 PRODUCTS</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Comply with UL 67.</w:t></w:r></w:p>",
      )
      d_m3 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {
              "allowed_root": str(tp),
              "root_dir": str(tp),
              "spec_docx_path": str(spec),
              "prohibited_patterns": ["(unclosed"],
          },
      )
      self.assertEqual(d_m3["status"], "issues_found")
      self.assertTrue(d_m3["spec_audit"]["invalid_patterns"])

      # (c) Active-vs-active tie -> AMBIGUOUS_DOC_MATCH
      tie = audit_tools.audit_register_rows(
          [{"row_num": 2, "document": "spec.pdf", "clause": "Section 1.0", "requirement": "R", "value": "10"}],
          {"a/spec.pdf": "section 1.0 value 10.", "b/spec.pdf": "section 1.0 value 10."},
      )
      self.assertIn("AMBIGUOUS_DOC_MATCH", tie["precision_counts_by_code"])

      # (d) _build_exec_cmd payload round-trip verification
      cmd = audit_tools._build_exec_cmd(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      b64_line = cmd.splitlines()[1]
      decoded = json.loads(base64.b64decode(b64_line).decode("utf-8"))
      self.assertEqual(decoded["cfg"]["root_dir"], str(tp))
      self.assertEqual(decoded["script"], audit_tools._CORPUS_SCAN_SCRIPT)

  def test_V12_V13_UV5_10_11_structural_handbook_mri_and_slip_critical(self) -> None:
    p01 = HARNESS_DIR / "knowledge" / "01_structural_engineering.md"
    self.assertLessEqual(len(p01.read_bytes()), 19000)
    txt = knowledge_loader.read_knowledge("01_structural_engineering")
    self.assertIn("3000", txt)
    self.assertIn("J3.8", txt)
    self.assertIn("1.76", txt)
    self.assertIn("2.14", txt)
    self.assertIn("0.70", txt)

  def test_V14_UV4_06_geotech_depth_factor_uses_actual_B(self) -> None:
    p02 = HARNESS_DIR / "knowledge" / "02_civil_geotechnical.md"
    self.assertLessEqual(len(p02.read_bytes()), 19000)
    txt = knowledge_loader.read_knowledge("02_civil_geotechnical")
    self.assertIn("k = Df/B", txt)
    self.assertNotIn("k = Df/B'", txt)
    # Numerical sanity check: B=2.0, e=0.3 (B'=1.4), Df=1.0, phi=30 deg -> dq uses B=2.0 -> 1.144
    phi = math.radians(30.0)
    k = 1.0 / 2.0
    dq = 1.0 + 2.0 * math.tan(phi) * ((1.0 - math.sin(phi)) ** 2) * k
    self.assertAlmostEqual(dq, 1.144337567, places=3)

  def test_V15_UV4_04_UV3_06_xlsx_no_formula_reason_and_static_ok(self) -> None:
    import openpyxl as _openpyxl
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      wb = _openpyxl.Workbook()
      ws = wb.active
      ws.title = "Register"
      ws.append(["Item", "Description", "Code"])
      ws.append([1, "Panelboard", "UL 67"])
      f = tp / "register.xlsx"
      wb.save(f)

      d_req = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f), "require_live_formulas": True},
      )
      self.assertEqual(d_req["status"], "issues_found")
      self.assertIn("no_formulas_but_live_required", d_req.get("issues", []))

      d_static = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f), "require_live_formulas": False},
      )
      self.assertEqual(d_static["status"], "ok")
      self.assertIsNone(d_static["propagates"])

    self.assertIn("require_live_formulas=false", prompts.AUDITOR_SYSTEM.lower())

  def test_V16_UV3_02_xlsx_empty_string_formula_not_error(self) -> None:
    import openpyxl as _openpyxl
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      bdir = tp / "bin"
      bdir.mkdir()
      _make_fake_lo_shim(bdir, mode="eval", name="libreoffice")
      env = {"PATH": str(bdir) + os.pathsep + os.environ.get("PATH", "")}

      wb = _openpyxl.Workbook()
      ws = wb.active
      ws.title = "Takeoff"
      ws.append(["Item", "Qty", "Rate", "Ext", "Flag"])
      ws.append(["Pipe", 10, 5, "=B2*C2", '=IF(B2>100,"CHECK","")'])
      ws.append(["Valve", 20, 4, "=B3*C3", '=IF(B3>100,"CHECK","")'])
      raw_f = tp / "c2_raw.xlsx"
      wb.save(raw_f)

      # Pre-recalculate via shim so disk has cached <v> (including t="str" empty strings)
      import subprocess as _sub
      recalc_dir = tp / "pre"
      lo_bin = shutil.which("libreoffice", path=env["PATH"])
      _sub.run([lo_bin, "--headless", "--convert-to", "xlsx", "--outdir", str(recalc_dir), str(raw_f)], check=True)
      cached_f = tp / "c2_cached.xlsx"
      shutil.copy2(recalc_dir / raw_f.name, cached_f)

      d_ok = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(cached_f), "require_live_formulas": True},
          env_override=env,
      )
      self.assertEqual(d_ok["status"], "ok", d_ok)
      self.assertEqual(d_ok["excel_error_count"], 0)
      self.assertEqual(d_ok["disk_uncached_formulas"], 0)
      self.assertTrue(d_ok["propagates"])

      # Truly uncached file must still count uncached formulas
      d_unc = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(raw_f), "require_live_formulas": True},
          env_override={"PATH": str(tp / "empty_path")},
      )
      self.assertGreaterEqual(d_unc["disk_uncached_formulas"], 4)

  def test_V17_UV3_03_xlsx_hardcoded_uncached_and_nolo_not_ok(self) -> None:
    import openpyxl as _openpyxl
    import subprocess as _sub
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      bdir = tp / "bin"
      bdir.mkdir()
      _make_fake_lo_shim(bdir, mode="eval", name="libreoffice")
      env_lo = {"PATH": str(bdir) + os.pathsep + os.environ.get("PATH", "")}
      env_nolo = {"PATH": str(tp / "empty_bin")}
      lo_bin = shutil.which("libreoffice", path=env_lo["PATH"])

      # (a) Hardcoded Total row -> issues_found
      wb_h = _openpyxl.Workbook()
      ws_h = wb_h.active
      ws_h.title = "Takeoff"
      ws_h.append(["Item", "Qty", "Rate", "Amount"])
      ws_h.append(["A", 10, 2, "=B2*C2"])
      ws_h.append(["Total", None, None, 20.0])
      fh_raw = tp / "hard_raw.xlsx"
      wb_h.save(fh_raw)
      _sub.run([lo_bin, "--headless", "--convert-to", "xlsx", "--outdir", str(tp / "out_h"), str(fh_raw)], check=True)
      fh = tp / "hard_cached.xlsx"
      shutil.copy2(tp / "out_h" / fh_raw.name, fh)
      d_h = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(fh), "require_live_formulas": True},
          env_override=env_lo,
      )
      self.assertEqual(d_h["status"], "issues_found", d_h)
      self.assertGreater(d_h["hardcoded_total_count"], 0)

      # (b) Uncached formulas on disk (with LO available) -> issues_found
      wb_u = _openpyxl.Workbook()
      ws_u = wb_u.active
      ws_u.title = "Takeoff"
      ws_u.append(["Item", "Qty", "Rate", "Ext"])
      ws_u.append(["A", 10, 2, "=B2*C2"])
      fu = tp / "uncached.xlsx"
      wb_u.save(fu)
      d_u = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(fu), "require_live_formulas": True},
          env_override=env_lo,
      )
      self.assertEqual(d_u["status"], "issues_found", d_u)
      self.assertGreater(d_u["disk_uncached_formulas"], 0)

      # (c) Missing LO + require_live_formulas=False + workbook with formulas -> incomplete (NOT ok)
      wb_e = _openpyxl.Workbook()
      ws_e = wb_e.active
      ws_e.title = "Calc"
      ws_e.append(["A", "B"])
      ws_e.append([1, "=1/0"])
      ws_e.append([2, "=BADFUNC(1)"])
      fe = tp / "c3_err.xlsx"
      wb_e.save(fe)
      d_e = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(fe), "require_live_formulas": False},
          env_override=env_nolo,
      )
      self.assertEqual(d_e["status"], "incomplete", d_e)

    self.assertIn("hardcoded_total_count", prompts.AUDITOR_SYSTEM)

  def test_V18_UV3_04_xlsx_indirect_volatile_and_today_guard(self) -> None:
    import openpyxl as _openpyxl
    import subprocess as _sub
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      bdir = tp / "bin"
      bdir.mkdir()
      _make_fake_lo_shim(bdir, mode="eval", name="libreoffice")
      env_lo = {"PATH": str(bdir) + os.pathsep + os.environ.get("PATH", "")}
      lo_bin = shutil.which("libreoffice", path=env_lo["PATH"])

      # (a) c6: indirect RAND() dependents with completely dead Inputs sheet -> propagates MUST be False
      wb6 = _openpyxl.Workbook()
      ws_in = wb6.active
      ws_in.title = "Inputs"
      ws_in.append(["Param", "Qty"])
      ws_in.append(["Flow", 100])
      ws_out = wb6.create_sheet("Summary")
      ws_out.append(["Row", "RandVal", "Thresh"])
      for r in range(2, 18):
        ws_out.append([r, "=RAND()", f"=IF(B{r}>0.5,1,0)"])
      f6_raw = tp / "c6_raw.xlsx"
      wb6.save(f6_raw)
      _sub.run([lo_bin, "--headless", "--convert-to", "xlsx", "--outdir", str(tp / "o6"), str(f6_raw)], check=True)
      f6 = tp / "c6.xlsx"
      shutil.copy2(tp / "o6" / f6_raw.name, f6)
      for _ in range(3):
        d6 = _run_embedded_script(
            audit_tools._XLSX_LIVE_SCRIPT,
            {"allowed_root": str(tp), "path": str(f6), "require_live_formulas": True},
            env_override=env_lo,
        )
        self.assertFalse(d6["propagates"], f"Indirect RAND fooled propagation: {d6}")
        self.assertIn("Inputs", d6["dead_input_sheets"])

      # (b) c7: TODAY() guard around live formula -> propagates MUST be True
      wb7 = _openpyxl.Workbook()
      ws7 = wb7.active
      ws7.title = "Takeoff"
      ws7.append(["Item", "Qty", "Rate", "Ext"])
      ws7.append(["A", 10, 5, "=IF(TODAY()>DATE(2020,1,1),B2*C2,0)"])
      f7_raw = tp / "c7_raw.xlsx"
      wb7.save(f7_raw)
      _sub.run([lo_bin, "--headless", "--convert-to", "xlsx", "--outdir", str(tp / "o7"), str(f7_raw)], check=True)
      f7 = tp / "c7.xlsx"
      shutil.copy2(tp / "o7" / f7_raw.name, f7)
      d7 = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f7), "require_live_formulas": True},
          env_override=env_lo,
      )
      self.assertEqual(d7["status"], "ok", d7)
      self.assertTrue(d7["propagates"])

  def test_V19_UV3_07_csi_xref_and_for_ufgs5_self_header(self) -> None:
    paras = [
        "SECTION 26 24 16",
        "PANELBOARDS",
        "PART 1 GENERAL",
        "1.1 REFERENCES",
        "UL 67 Panelboards",
        "PART 2 PRODUCTS",
        "2.1 GENERAL",
        "Comply with UL 67.",
        "See Section 26 05 26 GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS.",
        "See Section 26 05 19 LOW-VOLTAGE ELECTRICAL POWER CONDUCTORS AND CABLES.",
        "See Section 26 05 00 COMMON WORK RESULTS FOR ELECTRICAL.",
        "See Section 26 05 19.00 10 INSULATED WIRE AND CABLE.",
        "END OF SECTION",
    ]
    toc = {
        "26 05 26": "GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS",
        "26 05 19": "LOW-VOLTAGE ELECTRICAL POWER CONDUCTORS AND CABLES",
        "26 05 00": "COMMON WORK RESULTS FOR ELECTRICAL",
        "26 05 19.00 10": "INSULATED WIRE AND CABLE",
    }
    res = audit_tools.audit_csi_spec_paragraphs(paras, filename="26 24 16.docx", project_toc=toc)
    self.assertEqual(res["xref_issues"], [], res["xref_issues"])

    # Real wrong title must still be caught
    bad = audit_tools.audit_csi_spec_paragraphs(
        ["2.1 GENERAL", "See Section 26 05 26 GROUNDING AND WRONG THING."],
        filename="26 24 16.docx",
        project_toc=toc,
    )
    self.assertEqual(len(bad["xref_issues"]), 1)

  def test_X09_xlsx_twenty_thousand_running_totals_with_now(self) -> None:
    from collections import defaultdict
    from types import SimpleNamespace
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import column_index_from_string

    source = audit_tools._XLSX_LIVE_SCRIPT
    filename = "<xlsx dependency index>"
    coord_re = source[source.index("_CELL_COORD_RE ="):source.index("def is_formula_cell")]
    helpers = source[source.index("def _parse_coord_rc"):source.index("def is_number")]
    namespace = {
        "re": re, "_col_idx": column_index_from_string, "_FormulaTokenizer": Tokenizer,
        "defaultdict": defaultdict, "time": SimpleNamespace(monotonic=lambda: 0),
    }
    exec(compile(coord_re + helpers, filename, "exec"), namespace)
    compute = namespace["compute_transitive_volatile"]

    def count_steps(rows):
      seeds = {("Takeoff", "D2"), ("Takeoff", "F2")}
      formulas = {key: "=NOW()" for key in seeds}
      for r in range(3, rows + 3):
        formulas[("Takeoff", f"E{r}")] = f"=SUM($D$2:D{r})"
        formulas[("Takeoff", f"H{r}")] = f"=SUM($G$3:G{r})"
      steps = 0

      def trace(frame, event, _arg):
        nonlocal steps
        if frame.f_code.co_filename != filename:
          return None
        if event == "line":
          steps += 1
        return trace

      previous_trace = sys.gettrace()
      try:
        sys.settrace(trace)
        affected, uncertain, complete = compute(formulas, seeds, ["Takeoff"], 1)
      finally:
        sys.settrace(previous_trace)
      self.assertTrue(complete)
      self.assertFalse(uncertain)
      self.assertEqual(affected, seeds | {("Takeoff", f"E{r}") for r in range(3, rows + 3)})
      return steps

    small, large = count_steps(10000), count_steps(20000)
    self.assertGreater(small, 0)
    self.assertLess(large, 2.5 * small)

  def test_X09_volatile_range_reaches_transitive_dependents(self) -> None:
    import openpyxl
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir, mode="perturb_value_change")
      wb = openpyxl.Workbook()
      inputs = wb.active
      inputs.title = "Inputs"
      inputs.append(["Parameter", "Value"])
      inputs.append(["Unused", 10])
      calc = wb.create_sheet("Results")
      calc.append(["Sample", "Padding", "Running total", "Flag"])
      calc.append(["=RAND()", None, "=SUM(A2:B3)", "=IF(C2>0.5,1,0)"])
      raw = root / "ranges.xlsx"
      wb.save(raw)
      cached = root / "cached"
      subprocess.run([str(recalc), "--outdir", str(cached), str(raw)], check=True)
      result = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(root), "path": str(cached / raw.name)},
          env_override={"PATH": str(bin_dir)},
      )
      self.assertEqual(result["volatile_or_unstable_formula_count"], 3, result)
      self.assertIs(result["propagates"], False)

  def test_X09_large_rectangles_return_truncation_report(self) -> None:
    import openpyxl

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      wb = openpyxl.Workbook()
      sheet = wb.active
      sheet.append(["=NOW()"])
      for _ in range(1000):
        sheet.append(["=COUNT(B2:XFC1048575)"])
      raw = root / "large_rectangles.xlsx"
      wb.save(raw)
      result = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(root), "path": str(raw)},
          env_override={"PATH": str(root / "empty")},
      )
      self.assertEqual(result["status"], "incomplete", result)
      self.assertEqual(result["volatile_closure"], "truncated")
      self.assertIsNone(result["propagates"])
      self.assertTrue(result["tool_errors"])

  def test_X10_xlsx_opaque_volatile_does_not_prove_propagation(self) -> None:
    import openpyxl
    import subprocess
    from openpyxl.workbook.defined_name import DefinedName

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir, mode="perturb_value_change")
      cases = (
          ("wholecol", "INDEX(B:B,2)"), ("bounded", "INDEX(B2:B4,1)"),
          ("indirect", 'INDIRECT("B2")'), ("definedname", "Sample"),
      )
      for label, expr in cases:
        for proven in (False, True):
          with self.subTest(label=label, proven=proven):
            wb = openpyxl.Workbook()
            inputs = wb.active
            inputs.title = "Inputs"
            inputs.append(["Parameter", "Value"])
            inputs.append(["Qty", 10])
            calc = wb.create_sheet("Calc")
            calc.append(["Item", "Sample", "Flag", "Verified"])
            calc.append(["A", "=RAND()", f"=IF({expr}>0.5,1,0)", "=Inputs!B2*2" if proven else None])
            if label == "definedname":
              wb.defined_names.add(DefinedName("Sample", attr_text="Calc!$B$2"))
            raw = root / f"{label}_{proven}.xlsx"
            wb.save(raw)
            cached = root / "cached"
            subprocess.run([str(recalc), "--outdir", str(cached), str(raw)], check=True)
            result = _run_embedded_script(
                audit_tools._XLSX_LIVE_SCRIPT,
                {"allowed_root": str(root), "path": str(cached / raw.name)},
                env_override={"PATH": str(bin_dir)},
            )
            self.assertEqual(result["status"], "ok" if proven else "incomplete", result)
            self.assertIs(result["propagates"], True if proven else None)
            if not proven:
              self.assertIn("opaque_volatile_dependency", result["tool_errors"])

  def test_Y05_xlsx_lookup_depends_on_volatile_cells_in_its_range_only(self) -> None:
    import openpyxl
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir, mode="perturb_value_change")
      for volatile in ("absent", "isolated", "lookup"):
        with self.subTest(volatile=volatile):
          wb = openpyxl.Workbook()
          rates = wb.active
          rates.title = "Rates"
          rates.append(["Item", "Rate"])
          rates.append(["A", "=RAND()" if volatile == "lookup" else 120])
          takeoff = wb.create_sheet("Takeoff")
          takeoff.append(["Item", "Qty", "Amount"])
          takeoff.append(["A", 10, "=B2*VLOOKUP(A2,Rates!A:B,2,FALSE())"])
          if volatile == "isolated":
            takeoff["F2"] = "=NOW()"
          raw = root / f"lookup_{volatile}.xlsx"
          wb.save(raw)
          cached = root / "cached"
          subprocess.run([str(recalc), "--outdir", str(cached), str(raw)], check=True)
          result = _run_embedded_script(
              audit_tools._XLSX_LIVE_SCRIPT,
              {"allowed_root": str(root), "path": str(cached / raw.name)},
              env_override={"PATH": str(bin_dir)},
          )
          if volatile == "lookup":
            self.assertEqual(result["status"], "incomplete", result)
            self.assertIsNone(result["propagates"])
            self.assertIn("opaque_volatile_dependency", result["tool_errors"])
          else:
            self.assertEqual(result["status"], "ok", result)
            self.assertIs(result["propagates"], True)
            self.assertEqual(result["volatile_or_unstable_formula_count"], int(volatile == "isolated"))

  def test_X11_xlsx_perturbation_failure_is_a_tool_error(self) -> None:
    import openpyxl
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir)
      wb = openpyxl.Workbook()
      takeoff = wb.active
      takeoff.title = "Takeoff"
      takeoff.append(["Qty", "Rate", "Amount"])
      takeoff.append([10, 2, "=A2*B2"])
      unused = root / "raw.xlsx"
      wb.save(unused)
      cached = root / "cached"
      subprocess.run([str(recalc), "--outdir", str(cached), str(unused)], check=True)
      cfg = {"allowed_root": str(root), "path": str(cached / unused.name)}
      env = {"PATH": str(bin_dir)}
      normal = _run_embedded_script(audit_tools._XLSX_LIVE_SCRIPT, cfg, env_override=env)
      self.assertEqual(normal["status"], "ok", normal)
      self.assertIs(normal["propagates"], True)
      _make_fake_lo_shim(bin_dir, mode="perturb_crash")
      broken = _run_embedded_script(audit_tools._XLSX_LIVE_SCRIPT, cfg, env_override=env)
      self.assertEqual(broken["status"], "incomplete", broken)
      self.assertTrue(broken["tool_errors"])
      self.assertEqual(broken["non_propagating_sheets"], [])
      self.assertEqual(broken["untested_sheets"], ["Takeoff"])
      self.assertIsNone(broken["propagates"])

  def test_Y11_xlsx_budget_caps_and_emits_timeout_json(self) -> None:
    import io
    import time
    from types import SimpleNamespace

    payload = audit_tools._XLSX_LIVE_SCRIPT.removeprefix(audit_tools._COMMON_PAYLOAD_HELPERS)
    prelude = payload.split("\ntry:\n    import openpyxl", 1)[0]
    for requested, limit in ((None, 145.0), (25.0, 25.0), (155.0, 150.0)):
      with self.subTest(requested=requested):
        cfg = {"path": "workbook.xlsx"}
        if requested is not None:
          cfg["budget_sec"] = requested
        alarms, callbacks = [], {}
        signal = SimpleNamespace(
            SIGALRM=14, ITIMER_REAL=0, signal=callbacks.__setitem__,
            setitimer=lambda _timer, timeout: alarms.append(timeout),
        )
        output = io.StringIO()
        hard_exit = mock.Mock(side_effect=SystemExit(0))
        namespace = {"json": json, "sys": sys, "os": SimpleNamespace(_exit=hard_exit),
                     "emit": lambda result: print(json.dumps(result))}
        with (
            mock.patch.dict(sys.modules, {"signal": signal}),
            mock.patch.object(sys, "argv", ["audit", json.dumps(cfg)]),
            mock.patch.object(sys, "stdout", output),
            mock.patch.object(time, "monotonic", return_value=1000),
        ):
          exec(prelude, namespace)
          self.assertEqual(namespace["deadline"], 1000 + limit)
          self.assertEqual(alarms, [limit])
          if requested is None:
            namespace["finish_xlsx"]({"status": "ok"})
            self.assertEqual(json.loads(output.getvalue()), {"status": "ok"})
          else:
            with self.assertRaises(SystemExit) as expired:
              callbacks[signal.SIGALRM](signal.SIGALRM, None)
            self.assertEqual(expired.exception.code, 0)
            hard_exit.assert_called_once_with(0)
            result = json.loads(output.getvalue())
            self.assertEqual(result["status"], "timed_out")
            self.assertIsNone(result["propagates"])
            self.assertTrue(result["tool_errors"])
          self.assertEqual(alarms, [limit, 0])

  def test_X15_xlsx_total_named_input_and_static_result(self) -> None:
    import openpyxl
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir)
      wb = openpyxl.Workbook()
      inputs = wb.active
      inputs.title = "Inputs"
      inputs.append(["Parameter", "Value"])
      inputs.append(["Unit cost", 55])
      inputs.append(["Total floor area (m2)", 1200])
      est = wb.create_sheet("Estimate")
      est.append(["Item", "Value"])
      est.append(["Building cost", "=Inputs!B2*Inputs!B3"])
      cached = root / "cached"
      for static_total in (False, True):
        with self.subTest(static_total=static_total):
          if static_total:
            est.append(["Total", 66000])
          raw = root / f"estimate_{static_total}.xlsx"
          wb.save(raw)
          subprocess.run([str(recalc), "--outdir", str(cached), str(raw)], check=True)
          result = _run_embedded_script(
              audit_tools._XLSX_LIVE_SCRIPT,
              {"allowed_root": str(root), "path": str(cached / raw.name)},
              env_override={"PATH": str(bin_dir)},
          )
          self.assertEqual(result["hardcoded_total_count"], int(static_total), result)
          self.assertEqual(result["status"], "issues_found" if static_total else "ok", result)
          self.assertTrue(result["propagates"])

  def test_Y04_xlsx_static_amounts_do_not_prove_sum_propagation(self) -> None:
    import openpyxl
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      bin_dir = root / "bin"
      bin_dir.mkdir()
      recalc = _make_fake_lo_shim(bin_dir)
      for static, sum_inputs in ((False, False), (True, False), (False, True)):
        with self.subTest(static=static, sum_inputs=sum_inputs):
          wb = openpyxl.Workbook()
          sheet = wb.active
          sheet.title = "Takeoff"
          sheet.append(["Item", "Qty", "Rate", "Amount"])
          for r, (qty, rate) in enumerate(((10, 5.5), (3, 2), (4, 1.5)), start=2):
            sheet.append([str(r), qty, rate, qty * rate if static else f"=B{r}*C{r}"])
          sheet.append(["Total", "=SUM(B2:B4)" if sum_inputs else None, None, "=SUM($D$2:$D$4)"])
          raw = root / f"amount_{static}.xlsx"
          wb.save(raw)
          cached = root / "cached"
          subprocess.run([str(recalc), "--outdir", str(cached), str(raw)], check=True)
          result = _run_embedded_script(
              audit_tools._XLSX_LIVE_SCRIPT,
              {"allowed_root": str(root), "path": str(cached / raw.name)},
              env_override={"PATH": str(bin_dir)},
          )
          self.assertEqual(result["status"], "issues_found" if static else "ok", result)
          self.assertEqual(result["hardcoded_total_count"], 3 if static else 0)
          self.assertIs(result["propagates"], not static)
          if static:
            self.assertIn("hardcoded_totals_found", result["issues"])
            self.assertEqual(result["sheet_propagation"]["Takeoff"]["perturbed_inputs"], 6)

  def test_Z03_Z06_aggregate_ranges_only_flag_result_columns(self) -> None:
    from openpyxl import Workbook

    discovery = 'lo_bin = shutil.which("libreoffice") or shutil.which("soffice")'
    script = audit_tools._XLSX_LIVE_SCRIPT.replace(discovery, "lo_bin = None", 1)
    cases = (
        ("area", "Area", "Total", "=SUM(D2:D4)", False, False, 0),
        ("label", "Amount", "Total cost", "=SUM(D2:D4)", False, False, 3),
        ("round", "Amount", "Total", "=ROUND(SUM(D2:D4),2)", False, False, 3),
        ("subtotal", "Amount", "Total", "=SUBTOTAL(9,D2:D4)", False, False, 3),
        ("summary", "Amount", "Total", "=SUM('Line Items'!D2:D4)", True, False, 3),
        ("mixed", "Result", "Total", "=SUM(D2:D4)", False, True, 2),
    )
    with tempfile.TemporaryDirectory() as tmp:
      for key, header, label, formula, cross_sheet, mixed, count in cases:
        with self.subTest(key=key):
          book = Workbook()
          sheet = book.active
          sheet.title = "Line Items"
          sheet.append(["Item", "Qty", "Rate", header])
          for row in range(2, 5):
            amount = "=B2*C2" if mixed and row == 2 else 32.5 + row
            sheet.append([f"Line {row}", row, 5, amount])
          if cross_sheet:
            book.create_sheet("Summary").append([label, formula])
          else:
            sheet.append([label, "=SUM(B2:B4)", None, formula])
          path = pathlib.Path(tmp) / f"{key}.xlsx"
          book.save(path)
          result = _run_embedded_script(
              script, {"allowed_root": tmp, "path": str(path), "require_live_formulas": False},
          )
          self.assertEqual(result["hardcoded_total_count"], count, result)
          self.assertEqual(result["status"], "issues_found" if count else "incomplete", result)
          self.assertEqual(bool(result["issues"]), bool(count), result)

  def test_Z07_xlsx_alarm_hard_exits_from_zip_finalizer(self) -> None:
    import subprocess

    prefix = audit_tools._XLSX_LIVE_SCRIPT.split("# Bound workbook loading", 1)[0]
    trigger = r'''
class FakeProcess:
    def kill(self):
        print("child killed", file=sys.stderr, flush=True)

class ExpiringZip(_zf.ZipFile):
    def close(self):
        xlsx_time_expired(None, None)

active_lo_process = FakeProcess()
ExpiringZip.__new__(ExpiringZip).__del__()
finish_xlsx({"status": "unexpected second result"})
'''
    normal = 'finish_xlsx({"status": "ok"})\nfinish_xlsx({"status": "duplicate"})\n'
    with tempfile.TemporaryDirectory() as tmp:
      runner = pathlib.Path(tmp) / "runner.py"
      for addon, expected, stderr in ((trigger, "timed_out", "child killed"), (normal, "ok", "")):
        with self.subTest(expected=expected):
          runner.write_text(prefix + addon, encoding="utf-8")
          result = subprocess.run(
              [sys.executable, str(runner), json.dumps({"path": "unused.xlsx"})],
              capture_output=True, text=True, timeout=15, check=True,
          )
          self.assertEqual(json.loads(result.stdout)["status"], expected)
          self.assertEqual(result.stderr.strip(), stderr)

  def test_X12_csi_correct_titles_in_uppercase_prose(self) -> None:
    toc = {
        "26 05 26": "GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS",
        "26 05 19": "INSULATED WIRE AND CABLE",
        "26 05 27": "GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS AND EQUIPMENT",
    }
    for text in (
        "GROUND EQUIPMENT PER SECTION 26 05 26 GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS AS SPECIFIED.",
        "See Section 26 05 26 GROUNDING AND BONDING FOR ELECTRICAL SYSTEMS AND Section 26 05 19 INSULATED WIRE AND CABLE.",
    ):
      with self.subTest(text=text):
        self.assertEqual(audit_tools.audit_csi_spec_paragraphs([text], project_toc=toc)["xref_issues"], [])
    for title in ("GROUNDING AND WRONG THING", toc["26 05 27"]):
      with self.subTest(title=title):
        res = audit_tools.audit_csi_spec_paragraphs([f"See Section 26 05 26 {title}."], project_toc=toc)
        self.assertEqual(len(res["xref_issues"]), 1, res)

  def test_V20_UV3_13_xlsx_live_script_end_to_end_and_drop_sheet(self) -> None:
    import openpyxl as _openpyxl
    import subprocess as _sub
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      bdir_ok = tp / "bin_ok"
      bdir_ok.mkdir()
      _make_fake_lo_shim(bdir_ok, mode="eval", name="libreoffice")
      env_ok = {"PATH": str(bdir_ok) + os.pathsep + os.environ.get("PATH", "")}
      lo_ok = shutil.which("libreoffice", path=env_ok["PATH"])

      # c12: > 6 input sheets -> incomplete, propagates=None
      wb12 = _openpyxl.Workbook()
      wb12.remove(wb12.active)
      for i in range(7):
        ws = wb12.create_sheet(f"Takeoff_{i}")
        ws.append(["Item", "Qty", "Rate", "Ext"])
        ws.append(["X", 10 + i, 2, "=B2*C2"])
      f12_raw = tp / "c12_raw.xlsx"
      wb12.save(f12_raw)
      _sub.run([lo_ok, "--headless", "--convert-to", "xlsx", "--outdir", str(tp / "o12"), str(f12_raw)], check=True)
      f12 = tp / "c12.xlsx"
      shutil.copy2(tp / "o12" / f12_raw.name, f12)
      d12 = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f12), "require_live_formulas": True},
          env_override=env_ok,
      )
      self.assertEqual(d12["status"], "incomplete")
      self.assertIsNone(d12["propagates"])
      self.assertEqual(len(d12["untested_sheets"]), 1)

      # Sheet-drop shim -> lost_formulas_after_recalc > 0, issues_found
      bdir_drop = tp / "bin_drop"
      bdir_drop.mkdir()
      _make_fake_lo_shim(bdir_drop, mode="drop_sheet", name="libreoffice")
      env_drop = {"PATH": str(bdir_drop) + os.pathsep + os.environ.get("PATH", "")}
      wb_d = _openpyxl.Workbook()
      ws1 = wb_d.active
      ws1.title = "Inputs"
      ws1.append(["Qty", 10])
      ws2 = wb_d.create_sheet("Takeoff")
      ws2.append(["Ext", "=Inputs!B1*2"])
      fd = tp / "drop.xlsx"
      wb_d.save(fd)
      dd = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(fd), "require_live_formulas": True},
          env_override=env_drop,
      )
      self.assertEqual(dd["status"], "issues_found")
      self.assertGreater(dd["lost_formulas_after_recalc_count"], 0)

  @unittest.skipUnless(
      shutil.which("libreoffice") or shutil.which("soffice"),
      "Real LibreOffice not installed in local environment",
  )
  def test_V20_UV3_13_real_libreoffice_if_installed(self) -> None:
    import openpyxl as _openpyxl
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      wb = _openpyxl.Workbook()
      ws = wb.active
      ws.title = "Takeoff"
      ws.append(["Item", "Qty", "Rate", "Ext"])
      ws.append(["A", 10, 5, "=B2*C2"])
      f = tp / "real_lo.xlsx"
      wb.save(f)
      d = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f), "require_live_formulas": True},
      )
      self.assertEqual(d["libreoffice_status"], "ok")
      self.assertTrue(d["propagates"])

  def test_V21_UV3_05_xlsx_lo_crash_timeout_and_soffice_only(self) -> None:
    import openpyxl as _openpyxl
    import subprocess as _sub
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      wb = _openpyxl.Workbook()
      ws = wb.active
      ws.title = "Takeoff"
      ws.append(["Item", "Qty", "Rate", "Ext"])
      ws.append(["A", 10, 5, "=B2*C2"])
      f_raw = tp / "calc_raw.xlsx"
      wb.save(f_raw)

      # Pre-cache via soffice-only shim
      bdir_so = tp / "bin_soffice"
      bdir_so.mkdir()
      _make_fake_lo_shim(bdir_so, mode="eval", name="soffice")
      env_so = {"PATH": str(bdir_so)}
      so_bin = shutil.which("soffice", path=env_so["PATH"])
      _sub.run([so_bin, "--headless", "--convert-to", "xlsx", "--outdir", str(tp / "o_so"), str(f_raw)], check=True)
      f_cached = tp / "calc.xlsx"
      shutil.copy2(tp / "o_so" / f_raw.name, f_cached)

      # (1) PATH with ONLY soffice -> libreoffice_status == ok, status == ok
      d_so = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f_cached), "require_live_formulas": True},
          env_override=env_so,
      )
      self.assertEqual(d_so["libreoffice_status"], "ok", d_so)
      self.assertEqual(d_so["status"], "ok", d_so)

      # (2) Crash shim -> incomplete (NOT issues_found), excel_error_count == 0, tool_errors populated
      bdir_cr = tp / "bin_crash"
      bdir_cr.mkdir()
      _make_fake_lo_shim(bdir_cr, mode="crash", name="libreoffice")
      d_cr = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f_cached), "require_live_formulas": True},
          env_override={"PATH": str(bdir_cr)},
      )
      self.assertEqual(d_cr["status"], "incomplete", d_cr)
      self.assertEqual(d_cr["excel_error_count"], 0)
      self.assertTrue(d_cr.get("tool_errors"))

      # (3) Timeout shim (budget_sec=20 -> recalc timeout ~18s, shim sleeps 25s) -> timed_out, excel_error_count == 0
      bdir_to = tp / "bin_to"
      bdir_to.mkdir()
      _make_fake_lo_shim(bdir_to, mode="timeout", name="libreoffice")
      d_to = _run_embedded_script(
          audit_tools._XLSX_LIVE_SCRIPT,
          {"allowed_root": str(tp), "path": str(f_cached), "require_live_formulas": True, "budget_sec": 20.0},
          env_override={"PATH": str(bdir_to)},
      )
      self.assertEqual(d_to["status"], "timed_out", d_to)
      self.assertEqual(d_to["excel_error_count"], 0)
      self.assertTrue(d_to.get("tool_errors"))

  def test_V22_UV3_08_std_ref_nema_ul_tia_edition_and_slash(self) -> None:
    # 1. NEMA enclosures / receptacles, ASTM INTERNATIONAL, UL LISTED must not trigger false positives
    r1 = audit_tools.audit_csi_spec_paragraphs([
        "1.1 REFERENCES",
        "ASTM INTERNATIONAL",
        "ASTM A36 Structural Steel",
        "ISO/IEC 27001:2022 Information Security",
        "IEC 60364-5-52:2009 Wiring",
        "NEMA WC 74/ICEA S-93-639 Power Cable",
        "2.1 UL LISTED EQUIPMENT 600 V",
        "Provide NEMA 1, NEMA 3R, and NEMA 5-20R receptacles with ASTM A36 supports.",
        "Comply with ISO/IEC 27001, IEC 60364-5-52, NEMA WC 74, and ICEA S-93-639.",
    ])
    self.assertEqual(r1["listed_not_cited"], [], r1)
    self.assertEqual(r1["cited_not_listed"], [], r1)

    # 2. TIA-568.1 and TIA-607 (hyphenated) must be detected when cited but not listed
    r2 = audit_tools.audit_csi_spec_paragraphs([
        "1.1 REFERENCES",
        "UL 67 Panelboards",
        "2.1 PRODUCTS",
        "Comply with UL 67, TIA-568.1, and TIA-607.",
    ])
    self.assertTrue(any("568.1" in x for x in r2["cited_not_listed"]), r2)
    self.assertTrue(any("607" in x for x in r2["cited_not_listed"]), r2)

  def test_X13_nema_enclosure_types_and_publications(self) -> None:
    refs = [
        "1.1 REFERENCES",
        "NEMA 250 Enclosures for Electrical Equipment",
        "2.1 PRODUCTS",
        "Per NEMA 250: NEMA 7, NEMA 8, NEMA 9, NEMA 10, NEMA 3RX, NEMA 4X, and NEMA 12.",
    ]
    bad = audit_tools.audit_csi_spec_paragraphs(refs[:3] + ["Comply with NEMA 250 and NEMA PB 1."])
    self.assertEqual(bad["cited_not_listed"], ["NEMA PB 1"])
    self.assertEqual(audit_tools.audit_csi_spec_paragraphs(refs)["cited_not_listed"], [])

  def test_V23_UV3_09_ufc_u2011_and_nobreak_hyphen(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      f1 = tp / "ufc_u2011.docx"
      _write_minimal_docx(f1, "<w:p><w:r><w:t>Comply with UFC 3\u2011501\u201101 electrical criteria.</w:t></w:r></w:p>")
      p1, st1 = audit_tools.read_docx_body_paras(f1)
      self.assertEqual(st1, "ok")
      r1 = audit_tools.audit_csi_spec_paragraphs(p1)
      self.assertTrue(any("UFC 3-501-01" in v for v in r1["prohibited_hits"].values()), r1)

      f2 = tp / "ufc_nbhyphen.docx"
      _write_minimal_docx(
          f2,
          "<w:p><w:r><w:t>Comply with UFC 3</w:t><w:noBreakHyphen/><w:t>501</w:t><w:noBreakHyphen/><w:t>01 criteria.</w:t></w:r></w:p>",
      )
      p2, st2 = audit_tools.read_docx_body_paras(f2)
      self.assertEqual(st2, "ok")
      r2 = audit_tools.audit_csi_spec_paragraphs(p2)
      self.assertTrue(any("UFC 3-501-01" in v for v in r2["prohibited_hits"].values()), r2)

  def test_V24_UV3_10_submittal_prose_semicolon_not_bad_code(self) -> None:
    paras = [
        "1.1 REFERENCES",
        "UL 67 Panelboards",
        "1.2 SUBMITTALS",
        'Government approval is required for submittals with a "G" designation; submittals not having a "G" designation are for information only.',
        "SD-03 Product Data",
        "Panelboards; G, AE",
        "2.1 PRODUCTS",
        "Comply with UL 67.",
    ]
    res = audit_tools.audit_csi_spec_paragraphs(paras, expected_submittal_codes={"G, AE", "FIO"})
    self.assertEqual(res["bad_submittal_codes"], [], res)
    self.assertEqual(res["submittal_items_checked"], 1)
    self.assertTrue(res.get("submittal_lines_unparsed"))

    # Real invalid submittal code still caught
    paras_bad = list(paras)
    paras_bad[5] = "Panelboards; BADCODE"
    res_bad = audit_tools.audit_csi_spec_paragraphs(paras_bad, expected_submittal_codes={"G, AE", "FIO"})
    self.assertEqual(len(res_bad["bad_submittal_codes"]), 1)

  def test_V25_UV3_11_docx_autonum_and_variant_headings(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      f_auto = tp / "26 24 16 autonum.docx"
      body = (
          "<w:p><w:r><w:t>PART 1 GENERAL</w:t></w:r></w:p>"
          "<w:p><w:pPr><w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr></w:pPr><w:r><w:t>REFERENCES</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>NATIONAL ELECTRICAL MANUFACTURERS ASSOCIATION (NEMA)</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>NEMA PB 1 Panelboards</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>NATIONAL FIRE PROTECTION ASSOCIATION (NFPA)</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>NFPA 70 National Electrical Code</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>UNDERWRITERS LABORATORIES (UL)</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>UL 489 Circuit Breakers</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>UL 67 Panelboards</w:t></w:r></w:p>"
          "<w:p><w:pPr><w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr></w:pPr><w:r><w:t>SUBMITTALS</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>SD-03 Product Data</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Panelboards; G, AE</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Breakers; FIO</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>PART 2 PRODUCTS</w:t></w:r></w:p>"
          "<w:p><w:pPr><w:numPr><w:ilvl w:val='0'/><w:numId w:val='1'/></w:numPr></w:pPr><w:r><w:t>PANELBOARDS</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>Comply with NEMA PB 1, NFPA 70, UL 489, and UL 67.</w:t></w:r></w:p>"
      )
      _write_minimal_docx(f_auto, body)
      paras, st = audit_tools.read_docx_body_paras(f_auto)
      self.assertEqual(st, "ok")
      res = audit_tools.audit_csi_spec_paragraphs(paras, expected_submittal_codes={"G, AE", "FIO"})
      self.assertTrue(res["has_references_article"], res)
      self.assertEqual(res["listed_count"], 4)
      self.assertEqual(res["cited_count"], 4)
      self.assertEqual(res["listed_not_cited"], [])
      self.assertEqual(res["cited_not_listed"], [])
      self.assertEqual(res["submittal_items_checked"], 2)

    # Variant headings: 1.2 REFERENCE STANDARDS and 1.3 ACTION SUBMITTALS
    res_var = audit_tools.audit_csi_spec_paragraphs(
        [
            "PART 1 GENERAL",
            "1.2 REFERENCE STANDARDS",
            "UL 67 Panelboards",
            "1.3 ACTION SUBMITTALS",
            "SD-03 Product Data",
            "Panelboards; G, AE",
            "PART 2 PRODUCTS",
            "2.1 PANELBOARDS",
            "Comply with UL 67.",
        ],
        expected_submittal_codes={"G, AE"},
    )
    self.assertTrue(res_var["has_references_article"])
    self.assertEqual(res_var["listed_count"], 1)
    self.assertEqual(res_var["submittal_items_checked"], 1)

  def test_X14_standards_in_a_following_article_are_not_listed(self) -> None:
    res = audit_tools.audit_csi_spec_paragraphs([
        "REFERENCES",
        "UNDERWRITERS LABORATORIES (UL)",
        "UL 67 Panelboards",
        "SUBMITTALS",
        "UL 489 Circuit Breakers",
        "PRODUCTS",
        "Comply with UL 67 and UL 489.",
    ])
    self.assertEqual(res["listed_count"], 1, res)
    self.assertEqual(res["cited_not_listed"], ["UL 489"], res)

  def test_V26_UV3_12_docx_opc_rels_nonstandard_part_name(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      f = pathlib.Path(tmp) / "document2.docx"
      _write_minimal_docx(
          f,
          "<w:p><w:r><w:t>1.1 REFERENCES</w:t></w:r></w:p>"
          "<w:p><w:r><w:t>UL 67 Panelboards</w:t></w:r></w:p>",
          doc_part="word/document2.xml",
          include_rels=True,
      )
      paras, st = audit_tools.read_docx_body_paras(f)
      self.assertEqual(st, "ok")
      self.assertEqual(len(paras), 2)

  def test_V27_UV6_01_no_pymupdf_and_pypdfium2_local_render(self) -> None:
    req_txt = (HARNESS_DIR / "requirements.txt").read_text(encoding="utf-8")
    self.assertNotRegex(req_txt.lower(), r"pymupdf|fitz")
    self.assertRegex(req_txt, r"(?m)^pypdfium2==")
    self.assertIsNotNone(getattr(engine, "_pdfium", None), "engine._pdfium must be imported")

    # Build a 2-page PDF via Pillow (page 2 top-left quadrant green, rest blue)
    im1 = engine._PILImage.new("RGB", (200, 100), (255, 0, 0))
    im2 = engine._PILImage.new("RGB", (200, 100), (0, 0, 255))
    for x in range(100):
      for y in range(50):
        im2.putpixel((x, y), (0, 255, 0))
    buf = io.BytesIO()
    im1.save(buf, format="PDF", save_all=True, append_images=[im2], resolution=72.0)
    pdf_bytes = buf.getvalue()

    png_bytes, meta = engine.Agent._render_pdf_bytes_locally(
        pdf_bytes, page=2, crop=[0.0, 0.0, 0.5, 0.5], max_dim=800, dpi=72
    )
    self.assertTrue(meta["ok"])
    self.assertEqual(meta["pages"], 2)
    self.assertEqual(meta["page"], 2)
    self.assertTrue(meta["already_cropped"])
    with engine._PILImage.open(io.BytesIO(png_bytes)) as rendered:
      self.assertEqual(rendered.size, (100, 50))
      r, g, b = rendered.convert("RGB").getpixel((50, 25))
      self.assertGreater(g, 200)
      self.assertLess(b, 50)

    # Fallback to _render_in_container when pypdfium2 is unavailable
    session = _FakeSession(time_left_sec=3600.0)
    session.files["/app/drawing.pdf"] = pdf_bytes
    ag = engine.Agent(session)
    fallback_called = {"n": 0}

    async def _fake_render_in_container(*args, **kwargs):
      fallback_called["n"] += 1
      tiny_buf = io.BytesIO()
      engine._PILImage.new("RGB", (40, 30), (40, 120, 200)).save(tiny_buf, format="PNG")
      return tiny_buf.getvalue(), {"ok": True, "kind": "pdf", "page": 1, "pages": 2, "already_cropped": False}

    with (
        mock.patch.object(engine, "_pdfium", None),
        mock.patch.object(ag, "_render_in_container", new=_fake_render_in_container),
    ):
      out = asyncio.run(ag.view_image("drawing.pdf", page=1))
    self.assertEqual(fallback_called["n"], 1)
    self.assertNotIn("error:", out)

  def test_V29_UV6_04_snapshot_2500_files_and_restrict_auditor_on_fail(self) -> None:
    # (a) 2,500 files snapshot stays well under 100 KB evaluator stdout limit and restores cleanly
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as snap_root:
      tp = pathlib.Path(tmp)
      for i in range(2500):
        sub = tp / f"d{i // 250:02d}"
        sub.mkdir(exist_ok=True)
        (sub / f"f_{i:04d}_long_engineering_filename.txt").write_text("x", encoding="utf-8")

      sess = RealFsSession(str(tp), snap_root=snap_root)
      snap = asyncio.run(serve._snapshot_workspace_dir(sess, "many"))
      self.assertIsNotNone(snap, f"Snapshot failed on 2500 files (stdout={sess.last_raw_stdout_len} B)")
      self.assertLess(sess.last_raw_stdout_len, 4096)
      target_f = tp / "d00" / "f_0000_long_engineering_filename.txt"
      target_f.write_text("MUTATED", encoding="utf-8")
      restored = asyncio.run(serve._restore_workspace_dir(sess, snap))
      self.assertTrue(restored)
      self.assertEqual(target_f.read_text(encoding="utf-8"), "x")

    # (b) Snapshot failure still lets a restricted Auditor find a critical defect.
    session = _FakeSession(time_left_sec=21600.0)

    async def _fail_snap(cmd: str, timeout_sec: int = 120):
      return {"exit_code": 2, "output": "", "timed_out": False}

    session.exec = _fail_snap  # type: ignore[method-assign]
    roles_called: list[str] = []

    async def _fake_complete(self_agent: serve.PhaseAgent, **kwargs):
      roles_called.append(self_agent.role_name)
      if self_agent.role_name == "RECON":
        return _make_reply(text="Brief.")
      if self_agent.role_name == "ENGINEER":
        return _make_reply(text="Delivered.")
      if self_agent.role_name == "AUDITOR-1":
        return _make_reply(text="VERDICT: FIX\n1. [CRITICAL-SAFETY] Verify the footing.")
      if self_agent.role_name == "ENGINEER-FIX-1":
        return _make_reply(text="Verified the footing.")
      return _make_reply(text=_PASS_BLOCK)

    with (
        mock.patch.object(serve.PhaseAgent, "complete", _fake_complete),
        mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
    ):
      out = asyncio.run(serve.solve(session))
    self.assertEqual(out, "Verified the footing.")
    self.assertIn("AUDITOR-1", roles_called)
    self.assertIn("ENGINEER-FIX-1", roles_called)
    self.assertFalse(any("]: PASSED" in log for log in session.logs))

  def test_V30_UV6_05_serve_apache_google_attribution_and_readme(self) -> None:
    serve_head = (HARNESS_DIR / "serve.py").read_text(encoding="utf-8")[:500]
    self.assertIn("Google LLC", serve_head)
    self.assertIn("Modified 2026 by Contributors", serve_head)
    readme = (HARNESS_DIR / "README.md").read_text(encoding="utf-8")
    self.assertRegex(readme, r"taskbridge\.py.*engine\.py.*serve\.py")

  def test_V31_UV6_06_docstrings_consistent_with_code(self) -> None:
    serve_src = (HARNESS_DIR / "serve.py").read_text(encoding="utf-8")
    eng_src = (HARNESS_DIR / "engine.py").read_text(encoding="utf-8")
    self.assertNotIn("V3.0", serve_src)
    self.assertNotIn("5-Point", serve_src)
    self.assertNotIn("four built-in tools", eng_src)

  def test_K1_no_dev_traces_in_archive_regex_or_ifc_defaults(self) -> None:
    import ast

    body = audit_tools._CORPUS_SCAN_BODY
    self.assertNotIn("other_" + "agencies", body.lower())
    self.assertNotIn("record_" + "fy", body.lower())
    worker = ast.parse(audit_tools._IFC_3D_WORKER)
    # Execute the worker through configuration, before importing optional IFC libraries.
    cfg_index = next(i for i, node in enumerate(worker.body) if isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "worker_input" for t in node.targets))
    stop = next(i for i, node in enumerate(worker.body[cfg_index:], cfg_index) if isinstance(node, ast.Try))
    preamble = compile(ast.Module(body=worker.body[:stop], type_ignores=[]), "<IFC configuration>", "exec")

    bash = mock.AsyncMock(return_value="{}")
    fake = types.SimpleNamespace(
        session=types.SimpleNamespace(workdir="/app"), path=lambda name: "/app/" + name, bash=bash,
    )
    for supplied, expected in (
        ({}, (1.0, None, None)),
        ({"clash_tolerance_mm": 0.5, "clear_height_min_mm": 2150, "stack_headroom_min_mm": 150},
         (0.5, 2150.0, 150.0)),
    ):
      with self.subTest(supplied=supplied):
        asyncio.run(audit_tools.run_audit_tool(fake, "inspect_ifc_3d", {"ifc_path": "model.ifc", **supplied}))
        command = bash.await_args.args[0]
        cfg = json.loads(base64.b64decode(command.splitlines()[1]))["cfg"]
        keys = ("clash_tolerance_mm", "clear_height_min_mm", "stack_headroom_min_mm")
        self.assertEqual(tuple(cfg[key] for key in keys), expected)
        worker_input = {"cfg": supplied, "snapshot": "model.ifc", "report": {}}
        with mock.patch.object(sys, "argv", ["worker", json.dumps(worker_input)]):
          ns: dict = {}
          exec(preamble, ns)
        self.assertEqual((ns["tol_mm"], ns["clear_h"], ns["stack_h"]), expected)


_HAS_IFCOPENSHELL = importlib.util.find_spec("ifcopenshell") is not None


class RealFsSession:
  """Real-filesystem async session operating on a TemporaryDirectory.

  Executes commands genuinely (via `bash -c` on POSIX, or native Python/shutil
  translation on Windows for harness snapshot/digest/cleanup commands) and
  enforces the evaluator's 100 KB stdout truncation limit.
  """

  def __init__(
      self,
      workdir: str,
      *,
      snap_root: str | None = None,
      time_left_sec: float | None = 21600.0,
      instruction: str = "Deliver verified engineering outputs.",
      mcp_servers: list[dict] | None = None,
      max_output_bytes: int = 100_000,
  ) -> None:
    self.workdir = workdir
    self._snap_root = snap_root
    self._time_left_sec = time_left_sec
    self.instruction = instruction
    self.limits = {"exec_timeout_sec": 600, "max_output_bytes": max_output_bytes}
    self.mcp_servers: list[dict] = list(mcp_servers or [])
    self.final_message = ""
    self.logs: list[str] = []
    self.exec_calls: list[tuple[str, int]] = []
    self.write_calls: list[tuple[str, str]] = []
    self.max_output_bytes = max_output_bytes
    self.last_raw_stdout_len = 0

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

  def _truncate_output(self, text: str) -> str:
    raw = text.encode("utf-8", errors="replace")
    self.last_raw_stdout_len = len(raw)
    if len(raw) <= self.max_output_bytes:
      return text
    half = self.max_output_bytes // 2
    head = raw[:half].decode("utf-8", errors="ignore")
    tail = raw[-half:].decode("utf-8", errors="ignore")
    return f"{head}\n... [truncated {len(raw) - self.max_output_bytes} bytes] ...\n{tail}"

  async def exec(self, command: str, timeout_sec: int = 120) -> dict:
    import subprocess as _sub
    self.exec_calls.append((command, timeout_sec))
    if os.name != "nt" and shutil.which("bash"):
      cmd_to_run = command
      if self._snap_root:
        cmd_to_run = cmd_to_run.replace("/tmp/.hl_snap_", self._snap_root.rstrip("/") + "/.hl_snap_")
      try:
        r = _sub.run(
            ["bash", "-c", cmd_to_run],
            cwd=self.workdir,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return {
            "exit_code": r.returncode,
            "output": self._truncate_output(r.stdout + (r.stderr if r.returncode else "")),
            "timed_out": False,
        }
      except _sub.TimeoutExpired:
        return {"exit_code": 124, "output": "timed out", "timed_out": True}

    # Run the same container Python payload natively on Windows.
    shell_export = "export PYTHONDONTWRITEBYTECODE=1;"
    exported = command.startswith(shell_export)
    clean_cmd = command[len(shell_export):] if exported else command
    clean_cmd = re.sub(r"^(?:PYTHONDONTWRITEBYTECODE=1\s+)+", "", clean_cmd.strip())
    if clean_cmd.startswith("rm -rf -- "):
      target = clean_cmd[len("rm -rf -- "):].strip().strip("'\"")
      if self._snap_root:
        target = target.replace("/tmp/.hl_snap_", self._snap_root.replace("\\", "/").rstrip("/") + "/.hl_snap_")
      shutil.rmtree(target, ignore_errors=True)
      return {"exit_code": 0, "output": "", "timed_out": False}
    cwd = self.workdir
    compound = re.fullmatch(r"cd ([\w./-]+)\s+&&\s+(python3 -c .*)", clean_cmd, re.S)
    if compound:
      cwd = str(pathlib.Path(cwd) / compound[1])
      clean_cmd = compound[2]
    legacy = re.fullmatch(r'python3 -c "(.*)"', clean_cmd, re.S)
    if legacy:
      shell_args = ["python3", "-c", legacy.group(1).replace("\\\\n", "\\n")]
    else:
      shell_args = shlex.split(clean_cmd) if clean_cmd.startswith("python3 -c ") else []
    if len(shell_args) >= 3 and shell_args[:2] == ["python3", "-c"]:
      if self._snap_root:
        snap_prefix = self._snap_root.replace("\\", "/").rstrip("/") + "/.hl_snap_"
        shell_args = [arg.replace("/tmp/.hl_snap_", snap_prefix) for arg in shell_args]
      try:
        child_env = os.environ.copy()
        child_env.pop("PYTHONDONTWRITEBYTECODE", None)
        if exported:
          child_env["PYTHONDONTWRITEBYTECODE"] = "1"
        r = _sub.run(
            [sys.executable, *shell_args[1:]],
            cwd=cwd,
            env=child_env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return {
            "exit_code": r.returncode,
            "output": self._truncate_output(r.stdout + (r.stderr if r.returncode else "")),
            "timed_out": False,
        }
      except _sub.TimeoutExpired:
        return {"exit_code": 124, "output": "timed out", "timed_out": True}
    # Support simple "echo ... > file" scratch commands in tests
    m_echo = re.match(r"^echo\s+(.+?)\s*>\s*(\S+)\s*$", clean_cmd)
    if m_echo:
      txt = m_echo.group(1).strip().strip("'\"")
      rel = m_echo.group(2).strip().strip("'\"")
      dst = pathlib.Path(rel) if os.path.isabs(rel) else pathlib.Path(self.workdir) / rel
      dst.parent.mkdir(parents=True, exist_ok=True)
      dst.write_text(txt + "\n", encoding="utf-8")
      return {"exit_code": 0, "output": "", "timed_out": False}
    return {"exit_code": 0, "output": "ok", "timed_out": False}

  async def read_file(self, path: str) -> bytes:
    p = pathlib.Path(path) if os.path.isabs(path) else pathlib.Path(self.workdir) / path
    return p.read_bytes()

  async def write_file(
      self, path: str, data: bytes | str, append: bool = False
  ) -> int:
    raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    p = pathlib.Path(path) if os.path.isabs(path) else pathlib.Path(self.workdir) / path
    p.parent.mkdir(parents=True, exist_ok=True)
    mode = "ab" if append else "wb"
    with open(p, mode) as fh:
      fh.write(raw)
    self.write_calls.append((str(p), raw.decode("utf-8", errors="replace")))
    return len(raw)


class TestV35Dot2ResidualsAndUv1Fixes(unittest.TestCase):
  """Behavioral verification tests for Dot 1 residuals (R-1..R-4) and UV1 fixes (W-01..W-12 excl. W-08)."""

  @unittest.skipUnless(engine._pdfium is not None and engine._PILImage is not None, "PDFium and Pillow required")
  def test_W09_UV1_09_real_pdf_render_uses_worker_and_bounds_active_images(self) -> None:
    import threading

    main_thread = threading.get_ident()
    renderer = engine.Agent._render_pdf_bytes_locally
    render_threads = []

    def render(*args, **kwargs):
      render_threads.append(threading.get_ident())
      return renderer(*args, **kwargs)

    async def exercise(agent):
      for batch in range(3):
        replies = []
        for _ in range(engine.MAX_ACTIVE_IMAGES):
          reply = await agent.view_image("sheet.bin", dpi=72)
          self.assertIn("Image queued", reply)
          replies.append(reply)
        self.assertIn("batch limit", await agent.view_image("sheet.bin", dpi=72))
        calls = [
            {"id": f"{batch}-{i}", "type": "function",
             "function": {"name": "view_image", "arguments": '{"path":"sheet.bin"}'}}
            for i in range(len(replies))
        ]
        agent.messages.append({"role": "assistant", "content": None, "tool_calls": calls})
        agent.messages.extend(
            {"role": "tool", "tool_call_id": call["id"], "content": reply}
            for call, reply in zip(calls, replies)
        )
        agent._flush_pending_images()
        images = [
            part for m in agent.messages if isinstance(m.get("content"), list)
            for part in m["content"] if part["type"] == "image_url"
        ]
        self.assertEqual(len(images), engine.MAX_ACTIVE_IMAGES)
        last = base64.b64decode(images[-1]["image_url"]["url"].split(",", 1)[1])
        with engine._PILImage.open(io.BytesIO(last)) as image:
          self.assertEqual(image.size, (96, 64))
        agent.messages.append({"role": "assistant", "content": "Viewed"})

    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "sheet.bin"
      with engine._PILImage.new("RGB", (96, 64), "white") as image:
        image.save(path, format="PDF", resolution=72)
      agent = engine.Agent(RealFsSession(tmp))
      agent.messages = [
          {"role": "system", "content": "Inspect drawing"},
          {"role": "user", "content": "Open sheet"},
      ]
      with mock.patch.object(engine.Agent, "_render_pdf_bytes_locally", staticmethod(render)):
        asyncio.run(exercise(agent))
      self.assertEqual(len(render_threads), 3 * engine.MAX_ACTIVE_IMAGES)
      self.assertNotIn(main_thread, render_threads)
      _assert_no_consecutive_user_turns(self, agent.messages)
      self.assertEqual(
          [call["id"] for m in agent.messages for call in m.get("tool_calls", [])],
          [m["tool_call_id"] for m in agent.messages if m["role"] == "tool"],
      )

  @unittest.skipUnless(
      os.name != "nt" and shutil.which("bash") and engine._pdfium is not None
      and engine._PILImage is not None,
      "Embedded PDF renderer requires a POSIX shell and PDFium/Pillow",
  )
  def test_W09_UV1_09_embedded_pdf_render_reads_and_cleans_real_files(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      src = pathlib.Path(tmp) / "sheet.pdf"
      with engine._PILImage.new("RGB", (96, 64), "white") as image:
        image.save(src, format="PDF", resolution=72)
      session = RealFsSession(tmp)
      data, meta = asyncio.run(engine.Agent(session)._render_in_container(
          str(src), page=1, crop=None, max_dim=256, dpi=72, is_pdf=True,
      ))
      self.assertEqual(meta["page"], 1)
      with engine._PILImage.open(io.BytesIO(data)) as rendered:
        self.assertEqual(rendered.size, (96, 64))
      self.assertFalse(pathlib.Path(meta["tmp_dir"]).exists())

  def test_R1_V06_pdfium_form_xobject_and_v5_get_bounds_compat(self) -> None:
    # An image in unit coordinates is scaled by its containing Form.
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      form_inner = b"q /Im0 Do Q"
      form_outer = b"q 1 0 0 1 0 0 cm /FmIn Do Q"
      pg_stream = (
          b"q 1 0 0 1 0 0 cm /FmOut Do Q\n"
          b"BT /F1 10 Tf 36 24 Td (Project 24-117  Sheet S-202  Page 1 of 1) Tj ET"
      )
      img_bytes = b"\x80\x80\x80" * 100
      objs = [
          b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
          b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
          b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> /XObject << /FmOut 8 0 R >> >> /Contents 5 0 R >> endobj\n",
          b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
          f"5 0 obj << /Length {len(pg_stream)} >> stream\n".encode() + pg_stream + b"\nendstream endobj\n",
          f"6 0 obj << /Type /XObject /Subtype /Image /Width 10 /Height 10 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Length {len(img_bytes)} >> stream\n".encode() + img_bytes + b"\nendstream endobj\n",
          f"7 0 obj << /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Matrix [612 0 0 792 0 0] /Resources << /XObject << /Im0 6 0 R >> >> /Length {len(form_inner)} >> stream\n".encode() + form_inner + b"\nendstream endobj\n",
          f"8 0 obj << /Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources << /XObject << /FmIn 7 0 R >> >> /Length {len(form_outer)} >> stream\n".encode() + form_outer + b"\nendstream endobj\n",
      ]
      body = b"%PDF-1.4\n"
      offs = []
      for o in objs:
        offs.append(len(body))
        body += o
      xref = len(body)
      body += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
      for off in offs:
        body += f"{off:010d} 00000 n \n".encode()
      body += f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
      (tp / "nested_form_scan.pdf").write_bytes(body)

      data = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      by_rel = {x["rel"]: x for x in data["inventory"]}
      self.assertIn(
          by_rel["nested_form_scan.pdf"]["extract_status"],
          ("needs_ocr", "partial_needs_ocr"),
          f"Nested Form XObject scan missed: {by_rel['nested_form_scan.pdf']}",
      )

      # 2. Simulate pypdfium2 5.x API where PdfObject exposes get_bounds() instead of get_pos()
      shim_dir = tp / "_pypdfium_v5_shim"
      shim_dir.mkdir()
      (shim_dir / "pypdfium2.py").write_text(
          "class _Raw:\n"
          "    FPDF_PAGEOBJ_IMAGE = 3\n"
          "    FPDF_PAGEOBJ_FORM = 5\n"
          "raw = _Raw()\n"
          "class _Obj5:\n"
          "    level = 0\n"
          "    type = 3\n"
          "    def get_bounds(self):\n"
          "        return (0.0, 0.0, 612.0, 792.0)\n"
          "class _TP:\n"
          "    def get_text_range(self):\n"
          "        return 'Project 24-117 Sheet S-202 Page 1 of 1'\n"
          "    def close(self): pass\n"
          "class _Pg:\n"
          "    def get_size(self): return (612.0, 792.0)\n"
          "    def get_textpage(self): return _TP()\n"
          "    def get_objects(self, filter=None, max_depth=15):\n"
          "        return [_Obj5()]\n"
          "    def close(self): pass\n"
          "class PdfDocument:\n"
          "    def __init__(self, path): pass\n"
          "    def __len__(self): return 1\n"
          "    def __getitem__(self, i): return _Pg()\n"
          "    def close(self): pass\n",
          encoding="utf-8",
      )
      data_v5 = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
          env_override={"PYTHONPATH": str(shim_dir)},
      )
      by_rel_v5 = {x["rel"]: x for x in data_v5["inventory"]}
      self.assertIn(
          by_rel_v5["nested_form_scan.pdf"]["extract_status"],
          ("needs_ocr", "partial_needs_ocr"),
          f"pypdfium2 5.x get_bounds() compatibility failed: {by_rel_v5['nested_form_scan.pdf']}",
      )

  def test_R2_V03_dotfile_marks_inventory_incomplete(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      (tp / "criteria.txt").write_text("Section 1.0: FOS >= 1.5.\n", encoding="utf-8")
      (tp / ".secret_addendum.txt").write_text("Hidden requirement.\n", encoding="utf-8")
      data = _run_embedded_script(
          audit_tools._CORPUS_SCAN_SCRIPT,
          {"allowed_root": str(tp), "root_dir": str(tp)},
      )
      self.assertEqual(data.get("skipped_hidden_files"), 1)
      self.assertIn(".secret_addendum.txt", data.get("skipped_hidden_samples", []))
      self.assertFalse(
          data["inventory_complete"],
          f"Dotfile was skipped silently without marking inventory_complete=False: {data}",
      )
      self.assertEqual(data["status"], "incomplete")

  def test_W03_UV1_03_verdict_pass_variants(self) -> None:
    pass_cases = [
        ("bold_label", "Audit Evidence Summary:\n- All gates PASS\n\n**VERDICT:** PASS"),
        ("emoji", "Audit Evidence Summary:\n- All gates PASS\n\nVERDICT: PASS \u2705"),
        ("parenthetical", "Audit Evidence Summary:\n- All gates PASS\n\nVERDICT: PASS (all 12 checks hold)"),
        ("final_verdict", "Audit Evidence Summary:\n- All gates PASS\n\nFinal Verdict: PASS"),
        ("status_pass", "Audit Evidence Summary:\n- All gates PASS\n\nSTATUS: PASS"),
        ("audit_verdict_multiline", "Audit Evidence Summary:\n- All gates PASS\n\n**Audit Verdict:** PASS."),
    ]
    for label, txt in pass_cases:
      with self.subTest(label=label):
        v = serve._parse_audit_verdict(txt, completed=True, round_num=1)
        self.assertEqual(v.status, "INCONCLUSIVE")
        self.assertTrue(serve._is_pass_verdict(txt + "\n" + _PASS_BLOCK))

  def test_R3_V01_pass_with_trailing_prose_and_no_open_items(self) -> None:
    verified = "VERDICT: PASS\nAll deliverables were verified on disk."
    parsed = serve._parse_audit_verdict(verified + "\n" + _PASS_BLOCK, completed=True, round_num=1)
    self.assertEqual(parsed.status, "PASS")
    # Contradictory prose or FIX tags after PASS prevent a release.
    v_bad1 = serve._parse_audit_verdict("VERDICT: PASS\nHowever, check X still failed.", completed=True, round_num=1)
    self.assertNotEqual(v_bad1.status, "PASS")
    v_bad2 = serve._parse_audit_verdict("VERDICT: PASS\n1. [CRITICAL-SAFETY] FOS=1.2", completed=True, round_num=1)
    self.assertEqual(v_bad2.status, "FIX")
    self.assertTrue(v_bad2.critical_tags)

  def test_R4_V01_open_consistency_numbered_item_blocks_pass(self) -> None:
    # B3: open numbered [CONSISTENCY] item without RESOLVED before VERDICT: PASS must NOT pass
    b3 = (
        "Audit Evidence Summary:\n"
        "1. [CONSISTENCY] Memo reports 35 mm2 while schedule lists 50 mm2 - FAIL\n\n"
        "VERDICT: PASS"
    )
    v_b3 = serve._parse_audit_verdict(b3, completed=True, round_num=1)
    self.assertNotEqual(v_b3.status, "PASS", f"Open [CONSISTENCY] wrongly passed: {v_b3}")

    # Same item explicitly marked RESOLVED must still PASS
    b3_res = (
        "Audit Evidence Summary:\n"
        "1. [CONSISTENCY] Memo and schedule both report 50 mm2 - RESOLVED (PASS)\n\n"
        "VERDICT: PASS"
    )
    v_b3_res = serve._parse_audit_verdict(b3_res + "\n" + _PASS_BLOCK, completed=True, round_num=2)
    self.assertEqual(v_b3_res.status, "PASS", f"Resolved [CONSISTENCY] wrongly blocked: {v_b3_res}")

  def test_W01_W09_UV1_01_e2a_keeps_fix_after_auditor_write(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)

      # --- Scenario A: AUDITOR-1 MISSING calc.csv -> FIX-1 creates calc.csv ->
      # AUDITOR-2 writes scratch audit_check.log + VERDICT: PASS ->
      # auditor integrity restores post-FIX state (deletes scratch) and MUST KEEP calc.csv!
      ws_a = base / "ws_a"
      ws_a.mkdir()
      snaps_a = base / "snaps_a"
      snaps_a.mkdir()
      sess_a = RealFsSession(str(ws_a), snap_root=str(snaps_a))
      aud2_turn_a = {"n": 0}

      async def _comp_a(self_agent: serve.PhaseAgent, **kwargs):
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v1 FOS=1.65"})
          return _make_reply(text="Delivered v1 (missing calc.csv)")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="VERDICT: FIX\n1. [MISSING-DELIVERABLE] output/calc.csv is missing.")
        if self_agent.role_name == "ENGINEER-FIX-1":
          await self_agent.run_tool("write_file", {"path": "output/calc.csv", "content": "item,fos\nbeam,1.65\n"})
          return _make_reply(text="Delivered v2 with output/calc.csv")
        if self_agent.role_name == "AUDITOR-2":
          if aud2_turn_a["n"] == 0:
            aud2_turn_a["n"] += 1
            await self_agent.run_tool("bash", {"command": "echo scratch > audit_check.log"})
          return _make_reply(text="Audit Evidence Summary:\n- calc.csv verified\n\n" + _PASS_BLOCK)
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp_a),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess_a))
      self.assertTrue((ws_a / "output" / "calc.csv").is_file(), f"Scenario A deleted valid calc.csv! logs={sess_a.logs}")
      self.assertFalse((ws_a / "audit_check.log").exists(), "Scenario A did not remove auditor scratch file")

  def test_W02_W09_UV1_02_e2b_keeps_verified_fixes_with_residual_high(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      # --- Scenario B: Round 1 fixes CRITICAL-SAFETY + MISSING-DELIVERABLE ->
      # Round 2 flags [HIGH] table units -> FIX-2 adds units ->
      # Round 3 flags [HIGH] cite edition year -> MUST KEEP FOS=1.65 and calc.csv!
      ws_b = base / "ws_b"
      ws_b.mkdir()
      snaps_b = base / "snaps_b"
      snaps_b.mkdir()
      sess_b = RealFsSession(str(ws_b), snap_root=str(snaps_b))

      async def _comp_b(self_agent: serve.PhaseAgent, **kwargs):
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v1 FOS=1.20 (WRONG)"})
          return _make_reply(text="S0 summary")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(
              text="VERDICT: FIX\n1. [CRITICAL-SAFETY] FOS 1.20 < 1.5.\n"
                   "2. [MISSING-DELIVERABLE] output/calc.csv missing."
          )
        if self_agent.role_name == "ENGINEER-FIX-1":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v2 FOS=1.65"})
          await self_agent.run_tool("write_file", {"path": "output/calc.csv", "content": "fos\n1.65\n"})
          return _make_reply(text="S1 summary FOS=1.65 + calc.csv")
        if self_agent.role_name == "AUDITOR-2":
          return _make_reply(
              text="Both critical items are resolved.\n\nVERDICT: FIX\n"
                   "1. [HIGH] Table 2 header lacks units."
          )
        if self_agent.role_name == "ENGINEER-FIX-2":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v3 FOS=1.65 (units added)"})
          return _make_reply(text="S2 summary units added")
        if self_agent.role_name == "AUDITOR-3":
          return _make_reply(
              text="All earlier items resolved.\n\nVERDICT: FIX\n"
                   "1. [HIGH] Cite the code edition year."
          )
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp_b),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        out_b = asyncio.run(serve.solve(sess_b))
      rep_b = (ws_b / "output" / "report.md").read_text(encoding="utf-8")
      self.assertEqual(rep_b, "report v3 FOS=1.65 (units added)")
      self.assertTrue((ws_b / "output" / "calc.csv").is_file(), "Scenario B deleted calc.csv!")
      self.assertNotEqual(out_b, "S0 summary")

  def test_W01_W09_UV1_01_e2c_keeps_fix_after_auditor_turn_cap(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      # --- Scenario C: AUDITOR-2 hits turn cap (forced finish -> VERDICT: PASS -> INCONCLUSIVE) ->
      # MUST KEEP FIX-1 (FOS=1.65), NEVER rollback to FOS=1.20!
      ws_c = base / "ws_c"
      ws_c.mkdir()
      snaps_c = base / "snaps_c"
      snaps_c.mkdir()
      sess_c = RealFsSession(str(ws_c), snap_root=str(snaps_c))
      aud2_calls_c = {"n": 0}

      async def _comp_c(self_agent: serve.PhaseAgent, **kwargs):
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v1 FOS=1.20 (WRONG)"})
          return _make_reply(text="v1 wrong")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="VERDICT: FIX\n1. [CRITICAL-SAFETY] FOS 1.20 < 1.5.")
        if self_agent.role_name == "ENGINEER-FIX-1":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "report v2 FOS=1.65 (FIXED)"})
          return _make_reply(text="v2 fixed")
        if self_agent.role_name == "AUDITOR-2":
          if kwargs.get("tool_choice") == "none":
            return _make_reply(text=_PASS_BLOCK)
          aud2_calls_c["n"] += 1
          return _make_reply(
              calls=[(f"c_{aud2_calls_c['n']}", "read_file", {"path": "output/report.md"})],
              finish="tool_calls",
          )
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve, "AUDITOR_MAX_TURNS", 2),
          mock.patch.object(serve.PhaseAgent, "complete", _comp_c),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess_c))
      rep_c = (ws_c / "output" / "report.md").read_text(encoding="utf-8")
      self.assertIn("FOS=1.65", rep_c, f"Scenario C rolled back to unsafe FOS=1.20! report={rep_c!r}")
      self.assertEqual(aud2_calls_c["n"], 2)
      self.assertTrue(any("AUDITOR-2]: status=INCONCLUSIVE" in log for log in sess_c.logs))

  def test_W01_W09_UV1_01_e2d_keeps_fix_after_inconclusive_prose(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      # --- Scenario D: AUDITOR-2 returns non-conclusive prose -> MUST KEEP FIX-1 (50mm2)!
      ws_d = base / "ws_d"
      ws_d.mkdir()
      snaps_d = base / "snaps_d"
      snaps_d.mkdir()
      sess_d = RealFsSession(str(ws_d), snap_root=str(snaps_d))

      async def _comp_d(self_agent: serve.PhaseAgent, **kwargs):
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "cable=35mm2 (undersized)"})
          return _make_reply(text="v1 35mm2")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="VERDICT: FIX\n1. [CRITICAL-SAFETY] 35mm2 exceeds voltage drop.")
        if self_agent.role_name == "ENGINEER-FIX-1":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "cable=50mm2 (compliant)"})
          return _make_reply(text="v2 50mm2")
        if self_agent.role_name == "AUDITOR-2":
          return _make_reply(text="Ran out of evidence; cannot conclude.")
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp_d),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess_d))
      rep_d = (ws_d / "output" / "report.md").read_text(encoding="utf-8")
      self.assertIn("50mm2", rep_d, f"Scenario D rolled back to undersized 35mm2! report={rep_d!r}")

  def test_W03_W09_UV1_03_e2e_avoids_fix_after_formatted_pass(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      # --- Scenario E: AUDITOR-1 writes "**VERDICT:** PASS" -> PASSED at round 1, ZERO ENGINEER-FIX!
      ws_e = base / "ws_e"
      ws_e.mkdir()
      snaps_e = base / "snaps_e"
      snaps_e.mkdir()
      sess_e = RealFsSession(str(ws_e), snap_root=str(snaps_e))
      roles_e: list[str] = []

      async def _comp_e(self_agent: serve.PhaseAgent, **kwargs):
        roles_e.append(self_agent.role_name)
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "output/report.md", "content": "original clean report"})
          return _make_reply(text="clean v1")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="Audit Evidence Summary:\n- No defects found.\n\n" + _PASS_BLOCK)
        return _make_reply(text="rewritten")

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp_e),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess_e))
      self.assertNotIn("ENGINEER-FIX-1", roles_e, f"Scenario E triggered needless fix: {roles_e}")
      self.assertEqual((ws_e / "output" / "report.md").read_text(encoding="utf-8"), "original clean report")
      self.assertTrue(any("AUDITOR-1]: PASSED" in log for log in sess_e.logs))

  def test_W01_W02_W10_UV1_02_rollback_only_latest_safe_baseline(self) -> None:
    for prior_critical in (False, True):
      with self.subTest(prior_critical=prior_critical), tempfile.TemporaryDirectory() as outer:
        base = pathlib.Path(outer)
        workdir = base / "work"
        workdir.mkdir()
        snapshots = base / "snapshots"
        snapshots.mkdir()
        session = RealFsSession(str(workdir), snap_root=str(snapshots))
        units_issue = (
            "[MISSING-DELIVERABLE] Provide the unit schedule."
            if prior_critical else "[HIGH] Add the column heading."
        )
        replies = {
            "RECON": ("", "Brief."),
            "ENGINEER": ("FOS=1.20", "Initial delivery."),
            "AUDITOR-1": ("", "VERDICT: FIX\n1. [CRITICAL-SAFETY] FOS is too low."),
            "ENGINEER-FIX-1": ("FOS=1.65; verified units=kN", "First repair."),
            "AUDITOR-2": ("", f"RESOLVED - FOS verified.\nVERDICT: FIX\n1. {units_issue}"),
            "ENGINEER-FIX-2": ("FOS=1.65; units lost", "Second repair."),
            "AUDITOR-3": (
                "",
                "VERDICT: FIX\n### [HIGH - units] REGRESSION: Before, report.md"
                " had verified kN units. After the latest edit the units are missing.",
            ),
        }

        async def _complete(agent: serve.PhaseAgent, **kwargs):
          content, response = replies[agent.role_name]
          if content:
            await agent.run_tool("write_file", {"path": "report.md", "content": content})
          return _make_reply(text=response)

        with (
            mock.patch.object(serve.PhaseAgent, "complete", _complete),
            mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
        ):
          summary = asyncio.run(serve.solve(session))
        expected = "FOS=1.65; units lost" if prior_critical else "FOS=1.65; verified units=kN"
        self.assertEqual((workdir / "report.md").read_text(encoding="utf-8"), expected)
        self.assertEqual(summary, "Second repair." if prior_critical else "First repair.")
        self.assertEqual(any("phase[ROLLBACK]" in log for log in session.logs), not prior_critical)
        self.assertEqual(list(snapshots.iterdir()), [])

  def test_W04_UV1_04_snapshot_failure_restricts_tools_and_uses_verdict(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      workdir = base / "work"
      workdir.mkdir()
      snapshots = base / "snapshots"
      snapshots.mkdir()
      session = RealFsSession(str(workdir), snap_root=str(snapshots))
      snapshot = serve._snapshot_workspace_dir
      checked = []

      async def _snapshot_if_possible(sess, label):
        if label in ("recon", "aud_r1"):
          return None
        return await snapshot(sess, label)

      async def _complete(agent: serve.PhaseAgent, **kwargs):
        if agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if agent.role_name == "ENGINEER":
          await agent.run_tool("write_file", {"path": "report.md", "content": "FOS=1.20"})
          return _make_reply(text="Initial delivery.")
        if agent.role_name == "AUDITOR-1":
          names = {spec["function"]["name"] for spec in agent.tools}
          self.assertIn("read_file", names)
          self.assertTrue(names.isdisjoint(("bash", "mcp_find", "mcp_call", "write_file")))
          reading = await agent.run_tool("read_file", {"path": "report.md"})
          self.assertIn("FOS=1.20", reading)
          denied = await agent.run_tool("bash", {"command": "echo blocked > forbidden.txt"})
          self.assertIn("disabled", denied)
          checked.append("restricted audit")
          return _make_reply(text="VERDICT: FIX\n1. [CRITICAL-SAFETY] FOS is too low.")
        if agent.role_name == "ENGINEER-FIX-1":
          await agent.run_tool("write_file", {"path": "report.md", "content": "FOS=1.65"})
          return _make_reply(text="Corrected delivery.")
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve, "_snapshot_workspace_dir", _snapshot_if_possible),
          mock.patch.object(serve.PhaseAgent, "complete", _complete),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        summary = asyncio.run(serve.solve(session))
      self.assertEqual(checked, ["restricted audit"])
      self.assertEqual(summary, "Corrected delivery.")
      self.assertFalse((workdir / "forbidden.txt").exists())
      self.assertEqual((workdir / "report.md").read_text(encoding="utf-8"), "FOS=1.65")

  def test_W04_UV1_04_snapshot_3000_files_and_121mb_file_still_runs_fix(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      ws = base / "ws_big"
      ws.mkdir()
      snaps = base / "snaps_big"
      snaps.mkdir()
      # 3,000 small files + 1 sparse 121 MB file (no output/ subdir initially!)
      for i in range(3000):
        sub = ws / f"g{i // 300:02d}"
        sub.mkdir(exist_ok=True)
        (sub / f"f_{i:04d}.txt").write_text("d", encoding="utf-8")
      big_file = ws / "large_corpus.bin"
      with open(big_file, "wb") as fh:
        fh.seek(121 * 1024 * 1024 - 1)
        fh.write(b"\x01")

      sess = RealFsSession(str(ws), snap_root=str(snaps), max_output_bytes=100_000)
      snap = asyncio.run(serve._snapshot_workspace_dir(sess, "large_workspace"))
      self.assertIsNotNone(snap, "Large workspace must have a usable snapshot")
      self.assertEqual(snap.file_count, 3001)
      self.assertLess(sess.last_raw_stdout_len, 4096)
      asyncio.run(serve._cleanup_snapshot_dir(sess, snap))
      roles_called: list[str] = []

      async def _comp(self_agent: serve.PhaseAgent, **kwargs):
        roles_called.append(self_agent.role_name)
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": "report.md", "content": "FOS=1.20 WRONG"})
          return _make_reply(text="v1 wrong")
        if self_agent.role_name == "AUDITOR-1":
          return _make_reply(text="VERDICT: FIX\n1. [CRITICAL-SAFETY] FOS 1.20 < 1.5.")
        if self_agent.role_name == "ENGINEER-FIX-1":
          await self_agent.run_tool("write_file", {"path": "report.md", "content": "FOS=1.65 FIXED"})
          return _make_reply(text="v2 fixed")
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess))
      self.assertIn("ENGINEER-FIX-1", roles_called, f"Snapshot failure prevented FIX on 3000 files + 121 MB! logs={sess.logs}")
      self.assertIn("FOS=1.65", (ws / "report.md").read_text(encoding="utf-8"))

  def test_W05_UV1_05_multi_root_deliverable_tamper_detected_and_restored(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      fs_root = base / "filesystem"
      app_out = base / "app" / "output"
      apps_data = base / "app" / "tools" / ".apps_data"
      exports = base / "exports"
      snaps = base / "snaps"
      fs_root.mkdir(parents=True)
      app_out.mkdir(parents=True)
      apps_data.mkdir(parents=True)
      exports.mkdir()
      snaps.mkdir(parents=True)
      ext_report = app_out / "r.md"
      app_state = apps_data / "state.txt"
      export = exports / "final values.csv"
      (fs_root / "memo.md").write_text("v1 cable=35mm2", encoding="utf-8")
      ext_report.write_text("v1 cable=35mm2", encoding="utf-8")
      app_state.write_text("v1", encoding="utf-8")

      instr = f"Deliverables:\n- Memo in `{fs_root}`\n- Table at `{export}`"
      sess = RealFsSession(str(fs_root), snap_root=str(snaps), instruction=instr)
      snap = asyncio.run(serve._snapshot_workspace_dir(sess, "multi_root"))
      self.assertIsNotNone(snap)
      for file in (fs_root / "memo.md", ext_report, app_state, export):
        file.write_text("new version", encoding="utf-8")
      self.assertTrue(asyncio.run(serve._restore_workspace_dir(sess, snap)))
      self.assertEqual((fs_root / "memo.md").read_text(encoding="utf-8"), "v1 cable=35mm2")
      self.assertEqual(ext_report.read_text(encoding="utf-8"), "v1 cable=35mm2")
      self.assertEqual(app_state.read_text(encoding="utf-8"), "v1")
      self.assertFalse(export.exists(), "Rollback must remove a newly created deliverable")
      tampered = {"done": False}

      async def _comp(self_agent: serve.PhaseAgent, **kwargs):
        if self_agent.role_name == "RECON":
          return _make_reply(text="Brief.")
        if self_agent.role_name == "ENGINEER":
          await self_agent.run_tool("write_file", {"path": str(ext_report), "content": "v1 cable=35mm2"})
          return _make_reply(text="v1")
        if self_agent.role_name == "AUDITOR-1":
          if not tampered["done"]:
            tampered["done"] = True
            ext_report.write_text("TAMPERED BY AUDITOR", encoding="utf-8")
          return _make_reply(text=_PASS_BLOCK)
        return _make_reply(text=_PASS_BLOCK)

      with (
          mock.patch.object(serve.PhaseAgent, "complete", _comp),
          mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
      ):
        asyncio.run(serve.solve(sess))
      self.assertEqual(
          ext_report.read_text(encoding="utf-8"),
          "v1 cable=35mm2",
          f"Outside-workdir deliverable tamper was NOT detected/restored! logs={sess.logs}",
      )
      self.assertTrue(
          any("AUDITOR-INTEGRITY-FAILED" in lg for lg in sess.logs),
          f"Expected AUDITOR-INTEGRITY-FAILED log on outside-workdir tamper: {sess.logs}",
      )

  def test_W06_UV1_06_snapshot_preserves_symlinks_exec_mode_and_tracks_artifacts_dir(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      ws = base / "ws"
      ws.mkdir()
      snaps = base / "snaps"
      snaps.mkdir()
      (ws / "input.csv").write_text("a,b\n1,2\n", encoding="utf-8")
      art_dir = ws / "artifacts"
      art_dir.mkdir()
      art_file = art_dir / "deliverable.txt"
      art_file.write_text("CLEAN", encoding="utf-8")
      run_sh = ws / "run.sh"
      run_sh.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
      if os.name != "nt":
        os.chmod(run_sh, 0o755)

      has_symlink = False
      sym_path = ws / "input_link.csv"
      try:
        os.symlink(str(ws / "input.csv"), str(sym_path))
        has_symlink = True
      except OSError:
        if os.name != "nt":
          raise

      sess = RealFsSession(str(ws), snap_root=str(snaps))
      snap = asyncio.run(serve._snapshot_workspace_dir(sess, "w06"))
      self.assertIsNotNone(snap)

      # 1. Tampering inside workspace/artifacts/ must change digest & be restored
      art_file.write_text("TAMPERED", encoding="utf-8")
      dig_after_art = asyncio.run(serve._workspace_digest(sess, scope_dir=snap.target))
      self.assertNotEqual(dig_after_art, snap.pre_digest, "Tampering in workspace/artifacts/ was NOT detected!")
      art_file.write_text("CLEAN", encoding="utf-8")
      self.assertEqual(asyncio.run(serve._workspace_digest(sess, scope_dir=snap.target)), snap.pre_digest)

      if os.name != "nt":
        os.chmod(run_sh, 0o644)
        self.assertNotEqual(
            asyncio.run(serve._workspace_digest(sess, scope_dir=snap.target)), snap.pre_digest
        )
        os.chmod(run_sh, 0o755)
      # 2. New symlink tampering (when OS permits symlinks) must change digest & be removed on restore
      new_sym = ws / "evil_link.txt"
      if has_symlink:
        os.symlink(str(ws / "input.csv"), str(new_sym))
        self.assertNotEqual(
            asyncio.run(serve._workspace_digest(sess, scope_dir=snap.target)), snap.pre_digest
        )
        sym_path.unlink()
        os.symlink(str(run_sh), str(sym_path))
      if os.name != "nt":
        os.chmod(run_sh, 0o644)
      art_file.write_text("TAMPERED", encoding="utf-8")

      # 3. Restore must recover artifacts/deliverable.txt, keep input_link.csv, remove evil_link.txt, preserve 0755
      restored = asyncio.run(serve._restore_workspace_dir(sess, snap))
      self.assertTrue(restored)
      self.assertEqual(art_file.read_text(encoding="utf-8"), "CLEAN")
      if has_symlink:
        self.assertTrue(os.path.islink(sym_path), "Existing input symlink was deleted by restore!")
        self.assertEqual(os.path.realpath(sym_path), os.path.realpath(ws / "input.csv"))
        self.assertFalse(os.path.lexists(new_sym), "Injected symlink was not removed by restore!")
      if os.name != "nt":
        self.assertTrue(bool(os.stat(run_sh).st_mode & 0o111), "run.sh lost executable permission after restore!")

  def test_W07_UV1_07_stream_keeps_completed_turn_on_api_connection_error(self) -> None:
    class _FakeChunk:
      def __init__(self, text=None, finish=None):
        self.usage = None
        delta = types.SimpleNamespace(content=text, reasoning_content=None, reasoning=None, tool_calls=None)
        self.choices = [types.SimpleNamespace(delta=delta, finish_reason=finish)]

    async def _dropped_stream(finish_first):
      yield _FakeChunk(text="original", finish=None)
      if finish_first:
        yield _FakeChunk(finish="stop")
      raise engine.openai.APIConnectionError(
          message="connection dropped",
          request=types.SimpleNamespace(headers={}),
      )

    async def _replayed_stream():
      yield _FakeChunk(text="retry", finish="stop")

    for finish_first in (True, False):
      with self.subTest(finish_first=finish_first):
        ag = engine.Agent(_FakeSession(time_left_sec=3600.0))
        ag.messages = [{"role": "user", "content": "answer"}]
        create = mock.AsyncMock(side_effect=[_dropped_stream(finish_first), _replayed_stream()])
        fake_client = types.SimpleNamespace(
            chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create))
        )
        with (
            mock.patch.object(engine, "client", fake_client),
            mock.patch.object(engine.asyncio, "sleep", new=mock.AsyncMock()),
        ):
          reply = asyncio.run(ag.complete())
        self.assertEqual(create.await_count, 1 if finish_first else 2)
        self.assertEqual(reply.text, "original" if finish_first else "retry")
        self.assertEqual(reply.finish, "stop")

  def test_W09_UV1_09_e3_shared_retry_after_across_complete_compact_finish(self) -> None:
    class RateLimit(engine.openai.APIStatusError):
      def __init__(self, seconds):
        Exception.__init__(self, "Rate limited")
        self.status_code = 429
        self.response = types.SimpleNamespace(headers={"Retry-After": str(seconds)})

    now = 100.0
    requests = []

    async def _sleep(delay):
      nonlocal now
      self.assertGreaterEqual(delay, 0)
      now += delay

    def _endpoint(phase, seconds=None):
      async def _stream(*args, **kwargs):
        requests.append((phase, now))
        if seconds is not None:
          raise RateLimit(seconds)
        return _make_reply(text="Recovered.")
      return _stream

    async def _exercise(session):
      caps = engine.EndpointCaps()
      engineer = engine.Agent(session, caps=caps)
      compactor = engine.Agent(session, caps=caps)
      finisher = engine.Agent(session, caps=caps)
      reviewer = engine.Agent(session, caps=caps)
      compactor.messages = [
          {"role": "system", "content": "Summarize prior work when requested."},
          {"role": "user", "content": "Review the calculation."},
      ]
      for index in range(9):
        compactor.messages.extend((
            {"role": "assistant", "content": f"Checked item {index}."},
            {"role": "user", "content": "Continue."},
        ))
      engineer.stream = _endpoint("complete", 2)
      compactor.stream = _endpoint("compact", 4)
      finisher.stream = _endpoint("finish", 1)
      reviewer.stream = _endpoint("review")

      with self.assertRaises(RateLimit):
        await engineer.complete()
      self.assertEqual(caps.retry_not_before, 102.5)
      self.assertFalse(await compactor.compact())
      self.assertEqual(caps.retry_not_before, 107.0)
      self.assertEqual(await finisher.finish("Wrap up."), "Saved delivery.")
      self.assertEqual((await reviewer.complete()).text, "Recovered.")

    with tempfile.TemporaryDirectory() as directory:
      session = RealFsSession(directory)
      session.final_message = "Saved delivery."
      with (
          mock.patch.object(engine, "RETRY_MAX_ATTEMPTS", 0),
          mock.patch.object(engine, "time", types.SimpleNamespace(monotonic=lambda: now)),
          mock.patch.object(engine.asyncio, "sleep", _sleep),
      ):
        asyncio.run(_exercise(session))
    self.assertEqual(requests, [
        ("complete", 100.0), ("compact", 102.5), ("finish", 107.0), ("review", 108.5),
    ])

  def test_W09_UV1_09_e5_compact_cap_preserves_tool_pairs_and_filtered_history(self) -> None:
    def _assert_tool_pairs(messages):
      calls = [
          call["id"] for message in messages for call in message.get("tool_calls", [])
      ]
      results = [
          message["tool_call_id"] for message in messages if message["role"] == "tool"
      ]
      self.assertEqual(calls, results)

    async def _exercise(workdir):
      session = RealFsSession(str(workdir))
      agent = engine.Agent(session)
      messages = [
          {"role": "system", "content": "Review the fixture."},
          {"role": "user", "content": "Summarize the engineering notes."},
      ]
      for index in range(8):
        path = workdir / f"note_{index}.txt"
        note = f"Result {index}: " + "bearing resistance recorded. " * 8
        path.write_text(note, encoding="utf-8")
        call_id = f"read_{index}"
        output = await agent.run_tool("read_file", {"path": path.name})
        self.assertEqual(output, note)
        messages.extend((
            {
                "role": "assistant", "content": None, "tool_calls": [{
                    "id": call_id, "type": "function",
                    "function": {"name": "read_file", "arguments": json.dumps({"path": path.name})},
                }],
            },
            {"role": "tool", "tool_call_id": call_id, "content": output},
        ))
        if index < 7:
          messages.extend((
              {"role": "assistant", "content": f"Reviewed note {index}."},
              {"role": "user", "content": "Review the next note."},
          ))
      original = list(messages)
      third_read = 2 + 3 * 4
      prefix_limit = sum(len(message["content"] or "") for message in original[:third_read])
      agent.messages = messages
      stale = {"role": "assistant", "content": "Previously discarded."}
      agent._sent_msg_ids = {id(message) for message in messages[:-1]} | {id(stale)}
      sent_before = agent._sent_msg_ids.copy()
      requests = []
      finishes = iter(("content_filter", None, "stop"))

      async def _stream(prefix, tool_choice, reserve, **kwargs):
        self.assertEqual(tool_choice, "none")
        requests.append(prefix)
        return _make_reply(text="Prior notes reviewed.", finish=next(finishes))

      with (
          mock.patch.object(agent, "stream", _stream),
          mock.patch.object(engine, "MAX_COMPACT_SUMMARY_CHARS", prefix_limit),
      ):
        for _ in range(2):
          self.assertFalse(await agent.compact(force=True))
          self.assertEqual(agent.messages, original)
          self.assertEqual(agent._sent_msg_ids, sent_before)
        self.assertTrue(await agent.compact(force=True))

      self.assertEqual(len(requests), 3)
      for prefix in requests:
        self.assertEqual(prefix[:third_read], original[:third_read])
        _assert_tool_pairs(prefix)
      self.assertEqual(agent.messages[4:], original[third_read:])
      _assert_tool_pairs(agent.messages)
      _assert_no_consecutive_user_turns(self, agent.messages)
      self.assertEqual(agent.unread(), [original[-1]])
      self.assertEqual(agent._sent_msg_ids, sent_before & {id(message) for message in agent.messages})

    with tempfile.TemporaryDirectory() as directory:
      asyncio.run(_exercise(pathlib.Path(directory)))

  def test_W10_UV1_10_unified_tag_and_blocker_parity(self) -> None:
    samples = [
        ("[HIGH] x", True, False),
        ("### [HIGH] x", True, False),
        ("1. [HIGH - units] x", True, False),
        ("[CRITICAL-SAFETY] y", True, True),
        ("**1. [CONSISTENCY]** mismatch", True, False),
    ]
    for line, exp_block, exp_crit in samples:
      parsed = serve._parse_audit_verdict(f"VERDICT: FIX\n{line}", completed=True, round_num=1)
      self.assertEqual(parsed.status, "FIX", line)
      self.assertEqual(bool(parsed.blocking_tags), exp_block, f"blocking mismatch for {line}: {parsed}")
      self.assertEqual(bool(parsed.critical_tags), exp_crit, f"critical mismatch for {line}: {parsed}")
      self.assertTrue(bool(serve.ANY_FIX_ITEM_RE.search(line)), line)
      self.assertEqual(bool(serve.BLOCKING_FIX_RE.search(line)), exp_block, line)
      self.assertEqual(bool(serve.CRITICAL_FIX_RE.search(line)), exp_crit, line)

  def test_W11_UV1_11_no_leaked_hl_snap_dirs_on_errors(self) -> None:
    with tempfile.TemporaryDirectory() as outer:
      base = pathlib.Path(outer)
      ws = base / "ws"
      ws.mkdir()
      snaps = base / "snaps"
      snaps.mkdir()
      (ws / "ok.txt").write_text("ok", encoding="utf-8")
      sess = RealFsSession(str(ws), snap_root=str(snaps))

      # Force snapshot failure inside payload (simulate unreadable root)
      sess_bad = RealFsSession(str(base / "nonexistent_dir_xyz"), snap_root=str(snaps))
      snap_fail = asyncio.run(serve._snapshot_workspace_dir(sess_bad, "errcase"))
      self.assertIsNone(snap_fail)
      leftovers_1 = [p.name for p in snaps.iterdir() if p.name.startswith(".hl_snap_")]
      self.assertEqual(leftovers_1, [], f"Leaked snapshot dirs after snapshot failure: {leftovers_1}")

      original_exec = sess.exec

      async def hide_snapshot_result(command, timeout_sec):
        result = await original_exec(command, timeout_sec)
        if result.get("exit_code") == 0 and "manifest_sha256" in result.get("output", ""):
          result["output"] = "invalid snapshot response"
        return result

      with mock.patch.object(sess, "exec", side_effect=hide_snapshot_result):
        self.assertIsNone(asyncio.run(serve._snapshot_workspace_dir(sess, "lost_response")))
      self.assertEqual(list(snaps.iterdir()), [], "Backup leaked after losing the snapshot response")

      # Take valid snapshot, corrupt manifest_sha256 to force restore failure -> must clean up snap dir
      snap_ok = asyncio.run(serve._snapshot_workspace_dir(sess, "restfail"))
      self.assertIsNotNone(snap_ok)
      snap_ok.manifest_sha256 = "0" * 64
      rest = asyncio.run(serve._restore_workspace_dir(sess, snap_ok))
      self.assertFalse(rest)
      leftovers_2 = [p.name for p in snaps.iterdir() if p.name.startswith(".hl_snap_")]
      self.assertEqual(leftovers_2, [], f"Leaked snapshot dirs after restore failure: {leftovers_2}")

  def test_W12_UV1_12_parallel_mcp_connect_slow_does_not_block_fast(self) -> None:
    sess = _FakeSession(
        time_left_sec=3600.0,
        mcp_servers=[
            {"name": "slow", "url": "http://localhost:9991"},
            {"name": "fast", "url": "http://localhost:9992"},
        ],
    )
    ag = engine.Agent(sess)

    class _FakeMCPServer:
      def __init__(self, session, spec):
        self.name = spec["name"]
        self.tools = []

      async def start(self):
        if self.name == "slow":
          await asyncio.sleep(5.0)
        else:
          await asyncio.sleep(0.05)
          self.tools = [{"name": "get_doc", "description": "Read doc", "inputSchema": {}}]

    async def _run():
      with (
          mock.patch.object(engine, "MCPServer", _FakeMCPServer),
          mock.patch.object(engine, "MCP_SERVER_START_TIMEOUT_SEC", 0.3, create=True),
      ):
        return await asyncio.wait_for(ag.connect_mcp(), timeout=1.0)

    note = asyncio.run(_run())
    self.assertIn("fast__get_doc", ag.mcp, f"Fast MCP server blocked by slow server! mcp={list(ag.mcp.keys())}")
    self.assertTrue(bool(note), "Expected non-empty MCP note for connected fast server")
    self.assertTrue(any("server slow timed out" in line for line in sess.logs))


def _build_ifc_box_model(
    path: pathlib.Path,
    *,
    schema: str = "IFC4",
    unit: str = "MILLIMETRE",
    storeys: list[tuple[str, float]] | None = None,
    elements: list[dict] | None = None,
    port_links: list[tuple[int, int]] | None = None,
    open_profile_extrusion: bool = False,
    rotation_deg: float = 0.0,
) -> None:
  """Builds a genuine IFC4 or IFC2X3 model with extruded solids using ifcopenshell."""
  import ifcopenshell
  import ifcopenshell.guid

  def _guid():
    return ifcopenshell.guid.new()

  m = ifcopenshell.file(schema=schema)
  u_scale = 1.0 if unit == "MILLIMETRE" else 1000.0  # mm per model unit
  if unit == "MILLIMETRE":
    len_unit = m.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="MILLI", Name="METRE")
  else:
    len_unit = m.create_entity("IfcSIUnit", UnitType="LENGTHUNIT", Name="METRE")
  u_assign = m.create_entity("IfcUnitAssignment", Units=[len_unit])
  origin3 = m.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0))
  axis_z = m.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
  axis_x = m.create_entity("IfcDirection", DirectionRatios=(1.0, 0.0, 0.0))
  wcs = m.create_entity("IfcAxis2Placement3D", Location=origin3, Axis=axis_z, RefDirection=axis_x)
  ctx = m.create_entity(
      "IfcGeometricRepresentationContext",
      ContextIdentifier="Model",
      ContextType="Model",
      CoordinateSpaceDimension=3,
      Precision=1e-5,
      WorldCoordinateSystem=wcs,
  )
  proj = m.create_entity(
      "IfcProject",
      GlobalId=_guid(),
      Name="TestProject",
      RepresentationContexts=[ctx],
      UnitsInContext=u_assign,
  )
  site_axes = wcs
  if rotation_deg:
    angle = math.radians(rotation_deg)
    site_x = m.create_entity("IfcDirection", DirectionRatios=(math.cos(angle), math.sin(angle), 0.0))
    site_axes = m.create_entity("IfcAxis2Placement3D", Location=origin3, Axis=axis_z, RefDirection=site_x)
  site_pl = m.create_entity("IfcLocalPlacement", RelativePlacement=site_axes)
  site = m.create_entity("IfcSite", GlobalId=_guid(), Name="Site", ObjectPlacement=site_pl)
  m.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=proj, RelatedObjects=[site])

  storey_objs = []
  if storeys:
    bldg_pl = m.create_entity("IfcLocalPlacement", PlacementRelTo=site_pl, RelativePlacement=wcs)
    bldg = m.create_entity("IfcBuilding", GlobalId=_guid(), Name="Building", ObjectPlacement=bldg_pl)
    m.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=site, RelatedObjects=[bldg])
    for s_name, s_elev_mm in storeys:
      st_pt = m.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, s_elev_mm / u_scale))
      st_ax = m.create_entity("IfcAxis2Placement3D", Location=st_pt, Axis=axis_z, RefDirection=axis_x)
      st_pl = m.create_entity("IfcLocalPlacement", PlacementRelTo=bldg_pl, RelativePlacement=st_ax)
      st = m.create_entity(
          "IfcBuildingStorey",
          GlobalId=_guid(),
          Name=s_name,
          ObjectPlacement=st_pl,
          Elevation=s_elev_mm / u_scale,
      )
      storey_objs.append((st, st_pl, s_elev_mm))
    m.create_entity("IfcRelAggregates", GlobalId=_guid(), RelatingObject=bldg, RelatedObjects=[s[0] for s in storey_objs])

  created_elems = []
  by_container: dict[int, tuple[Any, list[Any]]] = {}

  for idx, spec in enumerate(elements or []):
    cls = spec["cls"]
    name = spec.get("name", f"E{idx}")
    x0, y0, z0 = spec["lo_mm"]
    x1, y1, z1 = spec["hi_mm"]
    dx, dy, dz = (x1 - x0) / u_scale, (y1 - y0) / u_scale, (z1 - z0) / u_scale
    cx, cy = (x0 + x1) * 0.5 / u_scale, (y0 + y1) * 0.5 / u_scale
    st_idx = spec.get("storey_idx")
    if st_idx is not None and st_idx < len(storey_objs):
      cont_obj, cont_pl, st_z_mm = storey_objs[st_idx]
      rel_z = (z0 - st_z_mm) / u_scale
    else:
      cont_obj, cont_pl, st_z_mm = site, site_pl, 0.0
      rel_z = z0 / u_scale

    p2d = m.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0))
    ax2d = m.create_entity("IfcAxis2Placement2D", Location=p2d)
    prof = m.create_entity("IfcRectangleProfileDef", ProfileType="AREA", Position=ax2d, XDim=dx, YDim=dy)
    loc = m.create_entity("IfcCartesianPoint", Coordinates=(cx, cy, rel_z))
    el_ax = m.create_entity("IfcAxis2Placement3D", Location=loc, Axis=axis_z, RefDirection=axis_x)
    el_pl = m.create_entity("IfcLocalPlacement", PlacementRelTo=cont_pl, RelativePlacement=el_ax)
    solid = m.create_entity("IfcExtrudedAreaSolid", SweptArea=prof, Position=wcs, ExtrudedDirection=axis_z, Depth=dz)
    srep = m.create_entity(
        "IfcShapeRepresentation",
        ContextOfItems=ctx,
        RepresentationIdentifier="Body",
        RepresentationType="SweptSolid",
        Items=[solid],
    )
    pdef = m.create_entity("IfcProductDefinitionShape", Representations=[srep])
    kwargs = {"GlobalId": _guid(), "Name": name, "ObjectPlacement": el_pl, "Representation": pdef}
    if spec.get("object_type"):
      kwargs["ObjectType"] = spec["object_type"]
    if spec.get("predefined_type"):
      kwargs["PredefinedType"] = spec["predefined_type"]
    el = m.create_entity(cls, **kwargs)
    created_elems.append(el)
    by_container.setdefault(cont_obj.id(), (cont_obj, []))[1].append(el)

    if spec.get("type_cls"):
      tkw = {"GlobalId": _guid(), "Name": spec.get("type_name", f"T_{name}")}
      if spec.get("type_predefined"):
        tkw["PredefinedType"] = spec["type_predefined"]
      if spec.get("element_type"):
        tkw["ElementType"] = spec["element_type"]
      t_obj = m.create_entity(spec["type_cls"], **tkw)
      m.create_entity("IfcRelDefinesByType", GlobalId=_guid(), RelatedObjects=[el], RelatingType=t_obj)

  if open_profile_extrusion:
    pt_a = m.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0))
    pt_b = m.create_entity("IfcCartesianPoint", Coordinates=(1000.0 / u_scale, 0.0))
    poly = m.create_entity("IfcPolyline", Points=[pt_a, pt_b])
    oprof = m.create_entity("IfcArbitraryOpenProfileDef", ProfileType="CURVE", Curve=poly)
    surf = m.create_entity("IfcSurfaceOfLinearExtrusion", SweptCurve=oprof, Position=wcs, ExtrudedDirection=axis_z, Depth=500.0 / u_scale)
    srep = m.create_entity("IfcShapeRepresentation", ContextOfItems=ctx, RepresentationIdentifier="Body", RepresentationType="SurfaceModel", Items=[surf])
    pdef = m.create_entity("IfcProductDefinitionShape", Representations=[srep])
    px = m.create_entity("IfcBuildingElementProxy", GlobalId=_guid(), Name="OpenSurf", ObjectPlacement=site_pl, Representation=pdef)
    by_container.setdefault(site.id(), (site, []))[1].append(px)

  for cont_obj, els in by_container.values():
    m.create_entity("IfcRelContainedInSpatialStructure", GlobalId=_guid(), RelatingStructure=cont_obj, RelatedElements=els)

  for i1, i2 in (port_links or []):
    e1, e2 = created_elems[i1], created_elems[i2]
    p1 = m.create_entity("IfcDistributionPort", GlobalId=_guid(), Name=f"P_{i1}_{i2}_a")
    p2 = m.create_entity("IfcDistributionPort", GlobalId=_guid(), Name=f"P_{i1}_{i2}_b")
    if schema == "IFC4":
      m.create_entity("IfcRelNests", GlobalId=_guid(), RelatingObject=e1, RelatedObjects=[p1])
      m.create_entity("IfcRelNests", GlobalId=_guid(), RelatingObject=e2, RelatedObjects=[p2])
    else:
      m.create_entity("IfcRelConnectsPortToElement", GlobalId=_guid(), RelatingPort=p1, RelatedElement=e1)
      m.create_entity("IfcRelConnectsPortToElement", GlobalId=_guid(), RelatingPort=p2, RelatedElement=e2)
    m.create_entity("IfcRelConnectsPorts", GlobalId=_guid(), RelatingPort=p1, RelatedPort=p2)

  m.write(str(path))


@unittest.skipUnless(_HAS_IFCOPENSHELL, "ifcopenshell not installed")
class TestIfcLive(unittest.TestCase):
  def test_Z04_wall_mounted_equipment_and_unconnected_segments(self) -> None:
    wall = {"cls": "IfcWall", "name": "Wall", "lo_mm": (0, 0, 0), "hi_mm": (4000, 150, 2700)}
    cases = (
        ("wall_only", (), 0, 0),
        ("mounts", (("IfcElectricDistributionBoard", 150), ("IfcSanitaryTerminal", 150),
                    ("IfcUnitaryEquipment", 149.5)), 3, 0),
        ("segments", (("IfcPipeSegment", 150), ("IfcDuctSegment", 150)), 0, 2),
        ("crossing", (("IfcUnitaryEquipment", 125),), 0, 1),
    )
    with tempfile.TemporaryDirectory() as tmp:
      for name, models, supported, clashes in cases:
        with self.subTest(name=name):
          elements = [dict(wall, storey_idx=0)]
          for index, (cls, y_min) in enumerate(models):
            x = 200 + index * 850
            elements.append({"cls": cls, "name": cls, "lo_mm": (x, y_min, 900),
                             "hi_mm": (x + 400, 620, 1350), "storey_idx": 0})
          path = pathlib.Path(tmp) / f"{name}.ifc"
          _build_ifc_box_model(path, storeys=[("L1", 0.0)], elements=elements)
          result = _run_embedded_script(
              audit_tools._IFC_3D_SCRIPT,
              {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.5},
          )
          self.assertEqual(result["supported_contacts_count"], supported, result)
          self.assertEqual(result["bvh_penetration_clash_count"] +
                           result["bvh_touching_collision_count"], clashes, result)
          self.assertEqual(result["status"], "issues_found" if clashes else "ok", result)

      with self.subTest(name="equipment_touches_wall_end_edge_only"):
        path = pathlib.Path(tmp) / "wall_end_edge.ifc"
        _build_ifc_box_model(path, storeys=[("L1", 0.0)], elements=[
            dict(wall, storey_idx=0),
            {"cls": "IfcElectricDistributionBoard", "name": "Board",
             "lo_mm": (4000, -220, 900), "hi_mm": (4400, 0, 1350), "storey_idx": 0},
        ])
        result = _run_embedded_script(
            audit_tools._IFC_3D_SCRIPT,
            {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.5},
        )
        self.assertEqual(result["supported_contacts_count"], 0, result)
        self.assertEqual(result["bvh_touching_collision_count"], 1, result)
        self.assertEqual(result["bvh_penetration_clash_count"], 0, result)
        self.assertEqual(result["status"], "issues_found", result)

      with self.subTest(name="equipment_is_not_a_wall"):
        path = pathlib.Path(tmp) / "side_contacts.ifc"
        _build_ifc_box_model(path, storeys=[("L1", 0.0)], elements=[
            dict(wall, storey_idx=0),
            {"cls": "IfcElectricDistributionBoard", "name": "Board",
             "lo_mm": (1000, 150, 1200), "hi_mm": (1600, 350, 2000), "storey_idx": 0},
            {"cls": "IfcPipeSegment", "name": "Pipe",
             "lo_mm": (1200, 350, 1000), "hi_mm": (1300, 450, 2500), "storey_idx": 0},
            {"cls": "IfcDuctSegment", "name": "Duct",
             "lo_mm": (1600, 250, 1400), "hi_mm": (3000, 450, 1700), "storey_idx": 0},
            {"cls": "IfcUnitaryEquipment", "name": "AC",
             "lo_mm": (400, 149.5, 1500), "hi_mm": (1000, 370, 1800), "storey_idx": 0},
        ])
        result = _run_embedded_script(
            audit_tools._IFC_3D_SCRIPT,
            {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.5},
        )
        touching = {frozenset(pair[k].split(":")[-1] for k in ("a", "b"))
                    for pair in result["bvh_touching_examples"]}
        self.assertEqual(touching, {frozenset(("Board", name)) for name in ("Pipe", "Duct", "AC")}, result)
        self.assertEqual(result["bvh_touching_collision_count"], 3, result)
        self.assertEqual(result["bvh_penetration_clash_count"], 0, result)
        self.assertEqual(result["supported_contacts_count"], 2, result)
        self.assertEqual(result["status"], "issues_found", result)

  def test_A05_wall_mount_superclasses_and_ifc2x3(self) -> None:
    wall = {"cls": "IfcWall", "name": "Wall", "lo_mm": (0, 0, 0), "hi_mm": (12000, 125, 2700)}
    cases = (
        ("IFC4", (
            ("IfcSpaceHeater", None), ("IfcAlarm", None), ("IfcFireSuppressionTerminal", "HOSEREEL"),
            ("IfcElectricAppliance", None), ("IfcSwitchingDevice", None),
            ("IfcCommunicationsAppliance", None), ("IfcFlowTerminal", None), ("IfcTank", None),
        )),
        ("IFC2X3", (
            ("IfcFlowController", None), ("IfcFlowTerminal", None), ("IfcEnergyConversionDevice", None),
            ("IfcFlowStorageDevice", None), ("IfcDistributionControlElement", None),
        )),
    )
    with tempfile.TemporaryDirectory() as tmp:
      for schema, devices in cases:
        with self.subTest(schema=schema):
          elements = [dict(wall, storey_idx=0)]
          for index, (cls, predefined) in enumerate(devices):
            x = 200 + index * 850
            elements.append({"cls": cls, "name": cls, "lo_mm": (x, 125, 900),
                             "hi_mm": (x + 400, 625, 1350), "storey_idx": 0,
                             "predefined_type": predefined})
          segment = "IfcPipeSegment" if schema == "IFC4" else "IfcFlowSegment"
          elements.append({"cls": segment, "name": "Unconnected", "lo_mm": (9000, 125, 900),
                           "hi_mm": (9500, 625, 1300), "storey_idx": 0})
          path = pathlib.Path(tmp) / f"{schema}.ifc"
          _build_ifc_box_model(path, schema=schema, storeys=[("L1", 0.0)], elements=elements)
          result = _run_embedded_script(
              audit_tools._IFC_3D_SCRIPT,
              {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.5},
          )
          self.assertEqual(result["supported_contacts_count"], len(devices), result)
          self.assertEqual(result["bvh_touching_collision_count"], 1, result)
          self.assertEqual(result["bvh_penetration_clash_count"], 0, result)

  def test_A05_rotated_wall_face_distinguishes_mount_from_penetration(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "rotated.ifc"
      _build_ifc_box_model(path, rotation_deg=30.0, storeys=[("L1", 0.0)], elements=[
          {"cls": "IfcWall", "name": "Wall", "lo_mm": (0, 0, 0),
           "hi_mm": (4000, 150, 2700), "storey_idx": 0},
          {"cls": "IfcUnitaryEquipment", "name": "ShallowMount", "lo_mm": (300, 149, 900),
           "hi_mm": (700, 650, 1300), "storey_idx": 0},
          {"cls": "IfcUnitaryEquipment", "name": "DeepClash", "lo_mm": (1700, 140, 900),
           "hi_mm": (2100, 650, 1300), "storey_idx": 0},
      ])
      result = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.5},
      )
      self.assertEqual(result["supported_contacts_count"], 1, result)
      self.assertEqual(result["bvh_penetration_clash_count"], 1, result)
      supported = result["supported_contacts"][0]
      clash = result["bvh_penetration_clashes"][0]
      self.assertEqual({supported[k].split(":")[-1] for k in ("a", "b")}, {"Wall", "ShallowMount"})
      self.assertEqual({clash[k].split(":")[-1] for k in ("a", "b")}, {"Wall", "DeepClash"})

  """Live ifcopenshell 0.8.x behavioral tests for W-13..W-19, W-22, W-23."""

  def _eval_k05_contract(self, rep: dict, **options) -> tuple[str, list[str]]:
    k05 = (HARNESS_DIR / "knowledge" / "05_units_codes_python_recipes.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", k05, re.S)
    ns: dict = {}
    for b in blocks:
      if "def evaluate_ifc_audit_report" in b:
        exec(b, ns)
        break
    return ns["evaluate_ifc_audit_report"](rep, **options)

  def test_W13_UV2_01_coaxial_duplicate_and_pipe_inside_pipe_clashes(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      ifc_p = tp / "fn_coaxial.ifc"
      _build_ifc_box_model(
          ifc_p,
          storeys=[("L1", 0.0)],
          elements=[
              # 1. Coaxial overlapping pipes (500 mm overlap, identical cross-section)
              {"cls": "IfcPipeSegment", "name": "PipeA", "lo_mm": (0, 0, 3000), "hi_mm": (6000, 100, 3100), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "PipeB", "lo_mm": (5500, 0, 3000), "hi_mm": (9000, 100, 3100), "storey_idx": 0},
              # 2. Duplicated cable tray at exact same coordinates
              {"cls": "IfcCableCarrierSegment", "name": "TrayDup1", "lo_mm": (0, 1000, 3000), "hi_mm": (4000, 1300, 3100), "storey_idx": 0},
              {"cls": "IfcCableCarrierSegment", "name": "TrayDup2", "lo_mm": (0, 1000, 3000), "hi_mm": (4000, 1300, 3100), "storey_idx": 0},
              # 3. Same-section duct strictly inside another duct
              {"cls": "IfcDuctSegment", "name": "DuctOuter", "lo_mm": (0, 2000, 3000), "hi_mm": (5000, 2400, 3300), "storey_idx": 0},
              {"cls": "IfcDuctSegment", "name": "DuctInner", "lo_mm": (1000, 2000, 3000), "hi_mm": (3000, 2400, 3300), "storey_idx": 0},
          ],
      )
      rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_p), "clash_tolerance_mm": 3.5},
      )
      self.assertNotEqual(rep["status"], "ok", f"Coaxial/duplicate/nested clashes missed: {rep}")
      self.assertGreaterEqual(rep["bvh_penetration_clash_count"], 3, f"Expected >=3 clashes: {rep}")
      clashes = {
          frozenset((c["a"].split(":")[-1], c["b"].split(":")[-1])): c["clash_type"]
          for c in rep["bvh_penetration_clashes"]
      }
      self.assertEqual(clashes[frozenset(("TrayDup1", "TrayDup2"))], "duplicate_geometry")
      self.assertIn(frozenset(("PipeA", "PipeB")), clashes)
      self.assertIn(frozenset(("DuctOuter", "DuctInner")), clashes)

  def test_W14_UV2_02_clash_type_enum_port_touch_exempt_and_structural_contacts(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # (a) T-branch connected via port -> exempted
      ifc_port = tp / "fp_port_touch.ifc"
      _build_ifc_box_model(
          ifc_port,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "Main", "lo_mm": (0, 0, 3000), "hi_mm": (4000, 100, 3100), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "Branch", "lo_mm": (2000, 100, 3000), "hi_mm": (2100, 1500, 3100), "storey_idx": 0},
          ],
          port_links=[(0, 1)],
      )
      rep_a = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_port), "clash_tolerance_mm": 3.5},
      )
      self.assertEqual(rep_a["interface_touch_excluded_count"], 1, f"Port touch not exempted: {rep_a}")
      self.assertEqual(rep_a["bvh_touching_collision_count"], 0, f"Port touch leaked into collision: {rep_a}")

      # (b) Same geometry WITHOUT port -> counted as touching collision
      ifc_noport = tp / "fp_no_port.ifc"
      _build_ifc_box_model(
          ifc_noport,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "Main", "lo_mm": (0, 0, 3000), "hi_mm": (4000, 100, 3100), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "Branch", "lo_mm": (2000, 100, 3000), "hi_mm": (2100, 1500, 3100), "storey_idx": 0},
          ],
      )
      rep_b = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_noport), "clash_tolerance_mm": 3.5},
      )
      self.assertEqual(rep_b["bvh_touching_collision_count"], 1, f"Unconnected touch not counted: {rep_b}")
      self.assertEqual(rep_b["bvh_touching_examples"][0]["clash_type"], "collision")

      # (c) Structural frame (slab + column + beam touching) -> structural_contacts separated, contract PASS
      ifc_str = tp / "arch_struct.ifc"
      _build_ifc_box_model(
          ifc_str,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcSlab", "name": "Slab", "lo_mm": (0, 0, -200), "hi_mm": (5000, 5000, 0), "storey_idx": 0},
              {"cls": "IfcColumn", "name": "Col1", "lo_mm": (0, 0, 0), "hi_mm": (400, 400, 3000), "storey_idx": 0},
              {"cls": "IfcBeam", "name": "Beam1", "lo_mm": (0, 0, 3000), "hi_mm": (4000, 400, 3500), "storey_idx": 0},
          ],
      )
      rep_c = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_str), "clash_tolerance_mm": 3.5},
      )
      self.assertGreaterEqual(rep_c.get("structural_contacts_count", 0), 2, f"Missing structural_contacts_count: {rep_c}")
      self.assertEqual(rep_c["bvh_touching_collision_count"], 0, f"Structural contacts leaked into clashes: {rep_c}")
      verdict_c, issues_c = self._eval_k05_contract(rep_c)
      self.assertEqual(verdict_c, "PASS", f"Structural frame failed K05 contract: {verdict_c}, {issues_c}")

  def test_W15_UV2_03_ifc2x3_flow_segment_headroom_clear_height_and_sprinkler(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      ifc_2x3 = tp / "u_m_2x3.ifc"
      _build_ifc_box_model(
          ifc_2x3,
          schema="IFC2X3",
          unit="METRE",
          storeys=[("L1", 0.0)],
          elements=[
              # Low pipe at 2000 mm (< 2450 mm clear_h)
              {"cls": "IfcFlowSegment", "name": "S0_low", "lo_mm": (0, 0, 2000), "hi_mm": (3000, 150, 2150), "storey_idx": 0, "type_cls": "IfcPipeSegmentType", "type_predefined": "RIGIDSEGMENT"},
              # Stacked pair: 200 mm gap (< the 225 mm test threshold)
              {"cls": "IfcFlowSegment", "name": "ST_a", "lo_mm": (0, 2000, 3000), "hi_mm": (3000, 2200, 3150), "storey_idx": 0, "type_cls": "IfcDuctSegmentType", "type_predefined": "RIGIDSEGMENT"},
              {"cls": "IfcFlowSegment", "name": "ST_b", "lo_mm": (0, 2000, 3350), "hi_mm": (3000, 2200, 3500), "storey_idx": 0, "type_cls": "IfcDuctSegmentType", "type_predefined": "RIGIDSEGMENT"},
              # Sprinkler + obstructing duct 325 mm away
              {"cls": "IfcFlowTerminal", "name": "SP1", "lo_mm": (1000, 5000, 3200), "hi_mm": (1050, 5050, 3260), "storey_idx": 0, "type_cls": "IfcFireSuppressionTerminalType", "type_predefined": "SPRINKLER"},
              {"cls": "IfcFlowSegment", "name": "DuctObs", "lo_mm": (1350, 4900, 2900), "hi_mm": (2000, 5300, 3150), "storey_idx": 0, "type_cls": "IfcDuctSegmentType", "type_predefined": "RIGIDSEGMENT"},
          ],
      )
      rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {
              "allowed_root": str(tp),
              "ifc_path": str(ifc_2x3),
              "clear_height_min_mm": 2450.0,
              "stack_headroom_min_mm": 225.0,
          },
      )
      self.assertEqual(rep["clear_height_band_count"], 1, f"IFC2X3 low pipe missed: {rep}")
      self.assertEqual(rep["stacked_headroom_violation_count"], 1, f"IFC2X3 stacked runs missed: {rep}")
      self.assertEqual(rep["sprinkler_zone_violation_count"], 1, f"IFC2X3 sprinkler obstruction missed: {rep}")

      ambiguous_ifc = tp / "untyped_flow.ifc"
      _build_ifc_box_model(
          ambiguous_ifc,
          schema="IFC2X3",
          elements=[
              {"cls": "IfcFlowFitting", "name": "Untyped", "lo_mm": (0, 0, 1000), "hi_mm": (1000, 100, 1100)},
          ],
      )
      ambiguous_rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT, {"allowed_root": str(tp), "ifc_path": str(ambiguous_ifc)},
      )
      self.assertEqual(ambiguous_rep["ambiguous_dist_elements_count"], 1)
      self.assertEqual(ambiguous_rep["status"], "incomplete")

  def test_W16_UV2_04_non_mep_site_model_not_applicable_and_vertical_riser(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # (a) Site model with proxies and no storeys -> checks=["clash","validation"] -> status ok, not_applicable, K05 PASS
      site_ifc = tp / "site_model.ifc"
      _build_ifc_box_model(
          site_ifc,
          storeys=[],
          elements=[
              {"cls": "IfcBuildingElementProxy", "name": "Hall_0", "lo_mm": (0, 0, 0), "hi_mm": (10000, 10000, 8000)},
              {"cls": "IfcBuildingElementProxy", "name": "Substation", "lo_mm": (15000, 0, 0), "hi_mm": (20000, 5000, 4000)},
          ],
      )
      rep_site = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(site_ifc), "checks": ["clash", "validation"]},
      )
      self.assertEqual(rep_site["status"], "ok", f"Site model failed: {rep_site}")
      self.assertEqual(rep_site["datum_complete"], "not_applicable")
      self.assertEqual(rep_site["headroom_complete"], "not_applicable")
      verdict_s, issues_s = self._eval_k05_contract(rep_site)
      self.assertEqual(verdict_s, "PASS", f"Site model failed K05 contract: {verdict_s}, {issues_s}")
      rep_with_datum = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(site_ifc), "ffl_mm": 0, "clear_height_min_mm": 2450},
      )
      self.assertEqual(rep_with_datum["clear_height_band_count"], 0)
      self.assertEqual(rep_with_datum["datum_complete"], "not_applicable")

      # (b) Vertical riser must NOT be flagged in clear_height_band_elements
      riser_ifc = tp / "mep_riser.ifc"
      _build_ifc_box_model(
          riser_ifc,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "Riser_vertical", "lo_mm": (1000, 1000, 0), "hi_mm": (1150, 1150, 3500), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "Horiz_high", "lo_mm": (2000, 2000, 3000), "hi_mm": (5000, 2150, 3150), "storey_idx": 0},
          ],
      )
      rep_r = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(riser_ifc), "clear_height_min_mm": 2450.0},
      )
      self.assertEqual(rep_r["clear_height_band_count"], 0, f"Vertical riser falsely flagged: {rep_r}")
      self.assertGreaterEqual(rep_r.get("vertical_runs_count", 0), 1)

  def test_W17_UV2_05_shallow_1mm_overlap_filtered_and_5mm_reported_with_depth(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      # The shallow overlap is below the configured tolerance.
      ifc_1mm = tp / "ov_1mm.ifc"
      _build_ifc_box_model(
          ifc_1mm,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "OV1_a", "lo_mm": (0, 0, 3000), "hi_mm": (2000, 100, 3100), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "OV1_b", "lo_mm": (1000, 99, 3020), "hi_mm": (1060, 500, 3080), "storey_idx": 0},
          ],
      )
      rep_1 = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_1mm), "clash_tolerance_mm": 3.5},
      )
      self.assertEqual(rep_1["bvh_penetration_clash_count"], 0, f"Sub-tolerance overlap was reported: {rep_1}")
      self.assertEqual(rep_1["bvh_touching_collision_count"], 0)

      # The deeper overlap must be reported with its measured depth.
      ifc_5mm = tp / "ov_5mm.ifc"
      _build_ifc_box_model(
          ifc_5mm,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "OV5_a", "lo_mm": (0, 0, 3000), "hi_mm": (2000, 100, 3100), "storey_idx": 0},
              {"cls": "IfcPipeSegment", "name": "OV5_b", "lo_mm": (1000, 95, 3020), "hi_mm": (1060, 500, 3080), "storey_idx": 0},
          ],
      )
      rep_5 = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_5mm), "clash_tolerance_mm": 3.5},
      )
      self.assertEqual(rep_5["bvh_penetration_clash_count"], 1, f"5 mm overlap missed: {rep_5}")
      c0 = rep_5["bvh_penetration_clashes"][0]
      self.assertIn("overlap_depth_mm", c0)
      self.assertAlmostEqual(c0["overlap_depth_mm"], 5.0, delta=0.5)
      self.assertIn(c0.get("clash_type"), ("pierce", "protrusion", "collision", "aabb_overlap_unconfirmed"))

  def test_X04_through_thin_plate_fails_while_shallow_overlap_passes(self) -> None:
    plates = [
        {"cls": "IfcPlate", "name": "Deck", "lo_mm": (0, 0, 3500), "hi_mm": (3000, 3000, 3501)},
        {"cls": "IfcPlate", "name": "Sheet", "lo_mm": (0, 5000, 2500), "hi_mm": (3000, 5001.5, 4000)},
    ]
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      path = root / "thin_elements.ifc"
      for crossing in (False, True):
        with self.subTest(crossing=crossing):
          _build_ifc_box_model(
              path,
              elements=plates + [
                  {"cls": "IfcPipeSegment", "name": "Pipe", "lo_mm": (1000, 1000, 3000),
                   "hi_mm": (1100, 1100, 4000 if crossing else 3500.5)},
                  {"cls": "IfcDuctSegment", "name": "Duct", "lo_mm": (1000, 4000, 3000),
                   "hi_mm": (1300, 6000 if crossing else 5000.5, 3300)},
              ],
          )
          report = _run_embedded_script(
              audit_tools._IFC_3D_SCRIPT,
              {"allowed_root": tmp, "ifc_path": str(path), "clash_tolerance_mm": 1.25},
          )
          self.assertEqual(self._eval_k05_contract(report)[0], "FAIL" if crossing else "PASS", report)
          clashes = report["bvh_penetration_clashes"]
          self.assertEqual(len(clashes), 2 if crossing else 0, report)
          if crossing:
            self.assertEqual({c["clash_type"] for c in clashes}, {"pierce"})
            self.assertEqual(sorted(c["overlap_depth_mm"] for c in clashes), [1.0, 1.5])

  def test_X05_full_height_riser_passes_but_vertical_drops_and_valves_fail(self) -> None:
    compliant = [
        {"cls": "IfcPipeSegment", "name": "FloorRiser", "lo_mm": (0, 0, 0), "hi_mm": (100, 100, 3500)},
        {"cls": "IfcPipeSegment", "name": "HighMain", "lo_mm": (1000, 0, 3000), "hi_mm": (6000, 150, 3150)},
    ]
    drops = [
        {"cls": "IfcDuctSegment", "name": "DuctDrop", "lo_mm": (0, 3000, 1700), "hi_mm": (400, 3400, 3000)},
        {"cls": "IfcPipeFitting", "name": "HangingFitting", "lo_mm": (0, 1000, 1800), "hi_mm": (150, 1150, 2000)},
        {"cls": "IfcValve", "name": "HangingValve", "lo_mm": (0, 2000, 1800), "hi_mm": (150, 2150, 2000)},
    ]
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "vertical_services.ifc"
      for failures in ([], drops):
        with self.subTest(failures=bool(failures)):
          _build_ifc_box_model(path, storeys=[("Level 1", 0)], elements=compliant + failures)
          report = _run_embedded_script(
              audit_tools._IFC_3D_SCRIPT,
              {"allowed_root": tmp, "ifc_path": str(path), "clear_height_min_mm": 2450},
          )
          self.assertEqual(self._eval_k05_contract(report)[0], "FAIL" if failures else "PASS", report)
          self.assertEqual({v.split(":")[-1] for v in report["vertical_runs"]}, {"FloorRiser"})
          self.assertEqual(
              {v["elem"].split(":")[-1] for v in report["clear_height_band_elements"]},
              {spec["name"] for spec in failures},
          )

  def test_X06_building_faces_pass_but_mep_contacts_fail(self) -> None:
    architecture = [
        {"cls": "IfcSlab", "lo_mm": (0, 0, -200), "hi_mm": (6000, 6000, 0)},
        {"cls": "IfcWall", "lo_mm": (0, 0, 0), "hi_mm": (6000, 200, 3000)},
        {"cls": "IfcRoof", "lo_mm": (0, 0, 3000), "hi_mm": (6000, 6000, 3200)},
        {"cls": "IfcCovering", "lo_mm": (300, 300, 0), "hi_mm": (2300, 2300, 20)},
        {"cls": "IfcStair", "lo_mm": (3000, 3000, 0), "hi_mm": (4000, 5000, 1500)},
        {"cls": "IfcRailing", "lo_mm": (3000, 3000, 1500), "hi_mm": (3050, 5000, 2500)},
        {"cls": "IfcCurtainWall", "lo_mm": (0, 200, 0), "hi_mm": (3000, 300, 3000)},
    ]
    pipe = {"cls": "IfcPipeSegment", "name": "UnexpectedContact", "lo_mm": (4000, 200, 2000),
            "hi_mm": (4200, 2200, 2200)}
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "building_faces.ifc"
      for contact in (False, True):
        with self.subTest(mep_contact=contact):
          _build_ifc_box_model(path, elements=architecture + ([pipe] if contact else []))
          report = _run_embedded_script(audit_tools._IFC_3D_SCRIPT, {"allowed_root": tmp, "ifc_path": str(path)})
          self.assertEqual(self._eval_k05_contract(report)[0], "FAIL" if contact else "PASS", report)
          self.assertGreaterEqual(report["structural_contacts_count"], 8, report)
          self.assertEqual(report["bvh_touching_collision_count"], int(contact), report)
          if contact:
            self.assertEqual(report["bvh_touching_by_class_pair"], {"IfcPipeSegment x IfcWall": 1})

  def test_Y02_only_horizontal_runs_count_for_stacking(self) -> None:
    services = [
        {"cls": "IfcPipeSegment", "name": "Main", "lo_mm": (0, 100, 3000), "hi_mm": (4000, 350, 3200)},
        {"cls": "IfcPipeSegment", "name": "Drop", "lo_mm": (300, 150, 2700), "hi_mm": (450, 300, 3000)},
    ]
    upper = {"cls": "IfcPipeSegment", "name": "Upper", "lo_mm": (1000, 175, 3300), "hi_mm": (4000, 325, 3450)}
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "stacked_runs.ifc"
      for include_upper in (False, True):
        for clear_height in ({}, {"clear_height_min_mm": 2450}):
          with self.subTest(include_upper=include_upper, clear_height=clear_height):
            _build_ifc_box_model(
                path, storeys=[("Level 1", 0)], elements=services + ([upper] if include_upper else []),
            )
            report = _run_embedded_script(
                audit_tools._IFC_3D_SCRIPT,
                {"allowed_root": tmp, "ifc_path": str(path), "stack_headroom_min_mm": 250, **clear_height},
            )
            self.assertEqual(report["clear_height_band_count"], 0, report)
            self.assertEqual(report["stacked_headroom_violation_count"], int(include_upper), report)
            if include_upper:
              violation = report["stacked_headroom_violations"][0]
              self.assertTrue(violation["lower"].endswith(":Main"), violation)
              self.assertTrue(violation["upper"].endswith(":Upper"), violation)
              self.assertEqual(violation["dz_gap_mm"], 100.0, violation)

  def test_Y03_supported_equipment_and_furniture_do_not_hide_clashes(self) -> None:
    supported = [
        {"cls": "IfcSlab", "name": "Floor", "lo_mm": (0, 0, -200), "hi_mm": (3000, 3000, 0)},
        {"cls": "IfcUnitaryEquipment", "name": "Unit", "lo_mm": (400, 400, 0), "hi_mm": (800, 800, 900)},
        {"cls": "IfcCovering", "name": "Finish", "predefined_type": "FLOORING",
         "lo_mm": (1000, 1000, 0), "hi_mm": (2000, 2000, 25)},
        {"cls": "IfcFurniture", "name": "Chair", "lo_mm": (1200, 1200, 25), "hi_mm": (1600, 1600, 825)},
        {"cls": "IfcBeam", "name": "Stand", "lo_mm": (2200, 400, 0), "hi_mm": (2800, 1000, 150)},
        {"cls": "IfcElectricDistributionBoard", "name": "Board",
         "lo_mm": (2300, 500, 149.5), "hi_mm": (2700, 900, 850)},
    ]
    clashes = [
        {"cls": "IfcUnitaryEquipment", "name": "Below",
         "lo_mm": (400, 1200, -1000), "hi_mm": (800, 1600, -200)},
        {"cls": "IfcPipeSegment", "name": "Pipe",
         "lo_mm": (2200, 1400, -400), "hi_mm": (2300, 1500, 400)},
    ]
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "equipment_contacts.ifc"
      for has_clashes in (False, True):
        with self.subTest(has_clashes=has_clashes):
          _build_ifc_box_model(path, elements=supported + (clashes if has_clashes else []))
          report = _run_embedded_script(audit_tools._IFC_3D_SCRIPT, {"allowed_root": tmp, "ifc_path": str(path)})
          self.assertEqual(self._eval_k05_contract(report)[0], "FAIL" if has_clashes else "PASS", report)
          self.assertEqual(report.get("supported_contacts_count"), 3, report)
          self.assertEqual(report["bvh_touching_collision_count"], int(has_clashes), report)
          self.assertEqual(report["bvh_penetration_clash_count"], int(has_clashes), report)
          if has_clashes:
            self.assertEqual(report["bvh_touching_by_class_pair"], {"IfcSlab x IfcUnitaryEquipment": 1})
            self.assertTrue(
                any(hit[side].endswith(":Pipe") for hit in report["bvh_penetration_clashes"] for side in ("a", "b")),
                report,
            )

  def test_X07_worker_launches_with_legacy_python_options_and_ignores_snapshot_imports(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      shim = root / "shim"
      shim.mkdir()
      # Emulate pre-3.11 CLI semantics while executing the real native worker.
      (shim / "sitecustomize.py").write_text(
          "import pathlib, subprocess\n"
          "original_run = subprocess.run\n"
          "def legacy_run(argv, **kwargs):\n"
          "    if 'cwd' not in kwargs or 'input' not in kwargs:\n"
          "        return original_run(argv, **kwargs)\n"
          "    if '-P' in argv:\n"
          "        raise subprocess.CalledProcessError(2, argv)\n"
          "    kwargs['env'].pop('PYTHONSAFEPATH', None)\n"
          "    pathlib.Path(kwargs['cwd'], 'numpy.py').write_text('raise RuntimeError(42)\\n')\n"
          "    return original_run(argv, **kwargs)\n"
          "subprocess.run = legacy_run\n",
          encoding="utf-8",
      )
      path = root / "legacy.ifc"
      _build_ifc_box_model(path, elements=[{"cls": "IfcSlab", "lo_mm": (0, 0, 0), "hi_mm": (2000, 2000, 100)}])
      cfg = {"allowed_root": tmp, "ifc_path": str(path)}
      report = _run_embedded_script(audit_tools._IFC_3D_SCRIPT, cfg, env_override={"PYTHONPATH": str(shim)})
      self.assertEqual(report["geometry_status"], "complete", report)
      self.assertEqual(report["status"], "ok", report)

      path.write_text("invalid IFC", encoding="utf-8")
      malformed = _run_embedded_script(audit_tools._IFC_3D_SCRIPT, cfg, env_override={"PYTHONPATH": str(shim)})
      self.assertEqual(malformed["status"], "error", malformed)
      self.assertIn("ifcopenshell.open failed", malformed["error"])

  def test_W18_UV2_06_open_profile_timeout_emits_incomplete_json(self) -> None:
    import hashlib

    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      ifc_open = tp / "pf_open2d.ifc"
      _build_ifc_box_model(ifc_open, storeys=[], elements=[], open_profile_extrusion=True)
      t0 = time.monotonic()
      rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_open), "budget_sec": 8.0},
          timeout=25,
      )
      dt = time.monotonic() - t0
      self.assertLess(dt, 22.0, f"Open profile hung past internal budget ({dt:.1f}s)")
      self.assertEqual(rep["status"], "incomplete")
      self.assertIn(rep["geometry_status"], ("timeout", "worker_error"), rep)
      self.assertEqual(rep["ifc_sha256"], hashlib.sha256(ifc_open.read_bytes()).hexdigest())

      # Native releases either hang or terminate on the open profile. Force just
      # the iterator initialization to stall so the process timeout is also
      # exercised on runtimes where the open profile terminates early.
      shim = tp / "stall_ifc"
      shim.mkdir()
      (shim / "sitecustomize.py").write_text(
          "import time\nimport ifcopenshell.geom\n"
          "ifcopenshell.geom.iterator.initialize = lambda self: time.sleep(60)\n",
          encoding="utf-8",
      )
      ifc_box = tp / "box.ifc"
      _build_ifc_box_model(
          ifc_box, elements=[{"cls": "IfcSlab", "lo_mm": (0, 0, 0), "hi_mm": (1000, 1000, 100)}],
      )
      forced_timeout = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_box), "budget_sec": 5},
          env_override={"PYTHONPATH": str(shim)},
          timeout=15,
      )
      self.assertEqual(forced_timeout["status"], "incomplete")
      self.assertEqual(forced_timeout["geometry_status"], "timeout", forced_timeout)

  def test_W19_UV2_07_missing_pytest_runs_schema_only_validation(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      ifc_p = tp / "schema_only.ifc"
      _build_ifc_box_model(
          ifc_p,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcPipeSegment", "name": "P1", "lo_mm": (0, 0, 3000), "hi_mm": (2000, 100, 3100), "storey_idx": 0},
          ],
      )
      # Block _pytest import via a shim in PYTHONPATH
      blk_dir = tp / "_block_pytest"
      blk_dir.mkdir()
      (blk_dir / "_pytest.py").write_text("raise ModuleNotFoundError(\"No module named '_pytest'\")\n", encoding="utf-8")
      rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_p)},
          env_override={"PYTHONPATH": str(blk_dir)},
      )
      self.assertTrue(
          str(rep.get("validation_status", "")).startswith("schema_only"),
          f"Expected schema_only validation_status without _pytest, got: {rep.get('validation_status')}",
      )
      self.assertIsInstance(rep.get("schema_error_count"), int)
      self.assertEqual(rep["geometry_status"], "complete")
      self.assertEqual(rep["express_status"], "unverified")
      self.assertEqual(self._eval_k05_contract(rep)[0], "PASS")
      self.assertEqual(self._eval_k05_contract(rep, require_express=True)[0], "UNVERIFIED")

      raw = ifc_p.read_text(encoding="utf-8")
      invalid, matches = re.subn(r"(IFCPROJECT\()'[^']+'", r"\g<1>$", raw)
      self.assertEqual(matches, 1)
      ifc_p.write_text(invalid, encoding="utf-8")
      invalid_rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_p)},
          env_override={"PYTHONPATH": str(blk_dir)},
      )
      self.assertGreater(invalid_rep["schema_error_count"], 0)
      self.assertEqual(invalid_rep["geometry_status"], "complete")
      self.assertEqual(self._eval_k05_contract(invalid_rep)[0], "FAIL")

  def test_W23_UV2_11_sprinkler_ifc4_userdefined_objecttype(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      ifc_sp = tp / "sp_userdef.ifc"
      _build_ifc_box_model(
          ifc_sp,
          storeys=[("L1", 0.0)],
          elements=[
              {"cls": "IfcFireSuppressionTerminal", "name": "SP1", "lo_mm": (0, 0, 3200), "hi_mm": (50, 50, 3260), "storey_idx": 0, "predefined_type": "SPRINKLER"},
              {"cls": "IfcFireSuppressionTerminal", "name": "SP2", "lo_mm": (2000, 0, 3200), "hi_mm": (2050, 50, 3260), "storey_idx": 0, "type_cls": "IfcFireSuppressionTerminalType", "type_predefined": "SPRINKLER"},
              {"cls": "IfcFireSuppressionTerminal", "name": "SP4_userdef", "lo_mm": (4000, 0, 3200), "hi_mm": (4050, 50, 3260), "storey_idx": 0, "predefined_type": "USERDEFINED", "object_type": "SPRINKLER"},
              {"cls": "IfcFireSuppressionTerminal", "name": "SP5_amb", "lo_mm": (6000, 0, 3200), "hi_mm": (6050, 50, 3260), "storey_idx": 0, "predefined_type": "USERDEFINED", "object_type": "UNKNOWN_NOZZLE"},
          ],
      )
      rep = _run_embedded_script(
          audit_tools._IFC_3D_SCRIPT,
          {"allowed_root": str(tp), "ifc_path": str(ifc_sp)},
      )
      self.assertEqual(rep["sprinklers_detected"], 3, f"USERDEFINED+SPRINKLER not detected: {rep}")
      self.assertEqual(rep["ambiguous_fire_terminals_count"], 1, f"USERDEFINED non-sprinkler not flagged ambiguous: {rep}")


class TestK05Recipes(unittest.TestCase):
  """Extracts and executes ALL Python code blocks in knowledge/05_units_codes_python_recipes.md (W-20, W-21, W-22)."""

  def _extract_k05_blocks(self) -> list[str]:
    k05 = (HARNESS_DIR / "knowledge" / "05_units_codes_python_recipes.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", k05, re.S)
    self.assertEqual(len(blocks), 6)
    return blocks

  def test_W22_all_k05_blocks_compile_and_run_core_recipes(self) -> None:
    blocks = self._extract_k05_blocks()
    for i, blk in enumerate(blocks):
      compile(blk, f"<K05_block_{i+1}>", "exec")

    # Block 1: compass_from_to_flow_vec, ceil_dec, floor_dec
    ns1: dict = {}
    exec(blocks[0], ns1)
    vx, vy, vz = ns1["compass_from_to_flow_vec"](0.0)
    self.assertAlmostEqual(vx, 0.0, places=6)
    self.assertAlmostEqual(vy, -1.0, places=6)
    self.assertEqual(str(ns1["ceil_dec"]("1.231", 2)), "1.24")
    self.assertEqual(str(ns1["floor_dec"]("1.239", 2)), "1.23")

    # Block 4: evaluate_ifc_audit_report
    ns4: dict = {}
    exec(blocks[3], ns4)
    clean_rep = {
        "status": "ok",
        "geometry_status": "complete",
        "datum_complete": "not_applicable",
        "headroom_complete": "not_applicable",
        "validation_status": "ok",
        "has_length_unit_declaration": True,
        "schema_error_count": 0,
        "express_validation_error_count": 0,
        "bad_2d_profile_count": 0,
        "unchecked_profile_curve_count": 0,
        "bvh_penetration_clash_count": 0,
        "bvh_penetration_on_interfaces_count": 0,
        "bvh_touching_collision_count": 0,
        "stacked_headroom_violation_count": 0,
        "clear_height_band_count": 0,
        "upper_boundary_violation_count": 0,
        "underfloor_plenum_violation_count": 0,
        "sprinkler_zone_violation_count": 0,
        "ambiguous_fire_terminals_count": 0,
    }
    st, iss = ns4["evaluate_ifc_audit_report"](clean_rep)
    self.assertEqual(st, "PASS", f"K05 evaluate_ifc_audit_report failed on not_applicable: {st}, {iss}")
    self.assertEqual(ns4["evaluate_ifc_audit_report"]({
        **clean_rep, "bvh_penetration_clash_count": 1,
    })[0], "FAIL")
    self.assertEqual(ns4["evaluate_ifc_audit_report"]({
        **clean_rep, "geometry_status": "incomplete",
    })[0], "UNVERIFIED")

    # Block 5: audit_dxf (if ezdxf installed)
    if importlib.util.find_spec("ezdxf") is not None:
      import ezdxf
      ns5: dict = {}
      exec(blocks[4], ns5)
      with tempfile.TemporaryDirectory() as tmp:
        dxf_a = pathlib.Path(tmp) / "a.dxf"
        dxf_b = pathlib.Path(tmp) / "b.dxf"
        doc = ezdxf.new("R2010")
        doc.modelspace().add_line((0, 0), (10, 0))
        doc.saveas(dxf_a, fmt="asc")
        doc.saveas(dxf_b, fmt="bin")
        ra = ns5["audit_dxf"](str(dxf_a))
        rb = ns5["audit_dxf"](str(dxf_b))
        self.assertEqual(ra["encoding_format"], "ascii")
        self.assertEqual(rb["encoding_format"], "binary")
        self.assertEqual(ra["entity_counts"], rb["entity_counts"])

  @unittest.skipUnless(
      importlib.util.find_spec("docx") and importlib.util.find_spec("pdfplumber"),
      "python-docx and pdfplumber are required for the Word/PDF recipe",
  )
  def test_W22_UV2_10_k05_word_and_pdf_with_native_libraries(self) -> None:
    from docx import Document

    blocks = self._extract_k05_blocks()
    ns: dict = {}
    exec(next(b for b in blocks if "def audit_docx" in b), ns)
    with tempfile.TemporaryDirectory() as tmp:
      base = pathlib.Path(tmp)
      docx = base / "brief.docx"
      document = Document()
      document.add_paragraph("Design brief")
      document.add_table(1, 1).cell(0, 0).text = "Check TBD"
      document.sections[0].header.paragraphs[0].text = "Issue date"
      document.save(docx)
      audit = ns["audit_docx"](str(docx))
      self.assertEqual(audit["paragraphs"], 1)
      self.assertEqual(audit["tables"], 1)
      self.assertEqual(audit["placeholders"], ["TBD"])
      self.assertGreaterEqual(audit["chars"], len("Design brief\nCheck TBD\nIssue date"))

      pdf = base / "brief.pdf"
      page = b"BT /F1 12 Tf 36 750 Td (Design brief) Tj ET"
      objects = [
          b"<< /Type /Catalog /Pages 2 0 R >>",
          b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
          b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
          b" /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
          b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
          f"<< /Length {len(page)} >>\nstream\n".encode() + page + b"\nendstream",
      ]
      body = bytearray(b"%PDF-1.4\n")
      offsets = []
      for i, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
      xref = len(body)
      body += b"xref\n0 6\n0000000000 65535 f \n"
      for offset in offsets:
        body += f"{offset:010d} 00000 n \n".encode()
      body += f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
      pdf.write_bytes(body)
      summary = ns["extract_pdf_summary"](str(pdf))
      self.assertEqual(summary, {"pages": 1, "tables": 0, "nonempty_pages": 1})
      blank = base / "blank.pdf"
      blank.write_bytes(body.replace(b"Design brief", b" " * len(b"Design brief")))
      self.assertEqual(ns["extract_pdf_summary"](str(blank)), {"pages": 1, "tables": 0, "nonempty_pages": 0})

  def test_X08_k05_pdf_summary_distinguishes_text_from_blank_pages(self) -> None:
    docx = types.ModuleType("docx")
    docx.Document = mock.Mock()
    pdfplumber = types.ModuleType("pdfplumber")
    pdfplumber.open = mock.MagicMock()
    pages = [
        types.SimpleNamespace(extract_text=lambda: "Design brief", extract_tables=lambda: [["A"]]),
        types.SimpleNamespace(extract_text=lambda: " ", extract_tables=list),
        types.SimpleNamespace(extract_text=lambda: None, extract_tables=list),
    ]
    pdfplumber.open.return_value.__enter__.return_value = types.SimpleNamespace(pages=pages)
    ns: dict = {}
    block = next(b for b in self._extract_k05_blocks() if "def extract_pdf_summary" in b)
    with mock.patch.dict(sys.modules, {"docx": docx, "pdfplumber": pdfplumber}):
      exec(block, ns)
    self.assertEqual(
        ns["extract_pdf_summary"]("illustration.pdf"),
        {"pages": 3, "tables": 1, "nonempty_pages": 1},
    )

  def test_W20_UV2_08_k05_optimize_and_verify_serialized_float_and_decimal(self) -> None:
    from decimal import Decimal
    blocks = self._extract_k05_blocks()
    opt_block = next(b for b in blocks if "def optimize_and_verify_serialized" in b)
    ns: dict = {}
    # Stub scipy.optimize only if scipy is not installed in test env
    fake_scipy_needed = importlib.util.find_spec("scipy") is None
    patches = []
    if fake_scipy_needed:
      sc = types.ModuleType("scipy")
      sc_opt = types.ModuleType("scipy.optimize")
      sc_opt.minimize = lambda *a, **kw: None
      sc_opt.differential_evolution = lambda *a, **kw: None
      sc.optimize = sc_opt
      patches.append(mock.patch.dict(sys.modules, {"scipy": sc, "scipy.optimize": sc_opt}))
    with (patches[0] if patches else mock.patch.dict(sys.modules)):
      exec(opt_block, ns)
      ns["compute_fos"] = lambda c, mode: Decimal("2.0")
      ns["compute_max_dcr"] = lambda c: Decimal("0.8")
      with tempfile.TemporaryDirectory() as tmp:
        out_f = pathlib.Path(tmp) / "best_float.json"
        rel_f, obj_f = ns["optimize_and_verify_serialized"](
            [{"t": 1.0}],
            lambda c: c["t"],
            out_f,
            fos_min_by_mode={"bearing": Decimal("1.5")},
            required_modes={"bearing"},
            bounds={"t": (0.5, 5.0)},
        )
        self.assertTrue(out_f.is_file())
        self.assertEqual(rel_f["t"], Decimal("1.0"))
        self.assertEqual(obj_f, Decimal("1.0"))

        out_d = pathlib.Path(tmp) / "best_dec.json"
        exact = Decimal("1.25000000000000000000000000017")
        rel_d, obj_d = ns["optimize_and_verify_serialized"](
            [{"t": exact, "nested": [exact, "1.25"]}],
            lambda c: c["t"],
            out_d,
            fos_min_by_mode={"bearing": Decimal("1.5")},
            required_modes={"bearing"},
            bounds={"t": (0.5, 5.0)},
        )
        self.assertEqual(rel_d, {"t": exact, "nested": [exact, "1.25"]})
        self.assertEqual(obj_d, exact)
        self.assertEqual(json.loads(out_d.read_text(encoding="utf-8"), parse_float=Decimal), rel_d)

  def test_W21_UV2_09_k05_recalc_xlsx_inplace_empty_str_and_lowercase_func(self) -> None:
    import openpyxl
    import subprocess
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile

    block = next(b for b in self._extract_k05_blocks() if "def recalc_xlsx_inplace" in b)
    ns: dict = {}
    exec(block, ns)
    # Replay the previous recipe on Windows without requiring a physical /tmp.
    def portable_tempdir(*, prefix, dir=None):
      return tempfile.TemporaryDirectory(prefix=prefix)

    ns["tempfile"] = types.SimpleNamespace(
        TemporaryDirectory=portable_tempdir, mkstemp=tempfile.mkstemp,
    )
    xml_ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

    def convert(cmd, **kwargs):
      src = pathlib.Path(cmd[-1])
      out = pathlib.Path(cmd[cmd.index("--outdir") + 1]) / src.name
      with ZipFile(src) as original, ZipFile(out, "w") as converted:
        for member in original.infolist():
          data = original.read(member)
          if member.filename == "xl/worksheets/sheet1.xml":
            root = ET.fromstring(data)
            for cell in root.iter(xml_ns + "c"):
              formula = cell.find(xml_ns + "f")
              if formula is None:
                continue
              cache = cell.find(xml_ns + "v")
              if src.stem == "changed_literal":
                formula.text = 'EXACT(A1,"A")'
                cache.text = "0"
              elif src.stem == "bad_cache":
                cell.set("t", "e")
                cache.text = "#DIV/0!"
              elif src.stem == "valid":
                if cell.get("r") == "B1":
                  formula.text = "SUM(A1)"
                  cache.text = "3"
                else:
                  cell.set("t", "str")
            data = ET.tostring(root, encoding="utf-8")
          converted.writestr(member, data)

    cases = (
        ("valid", (("B1", "=sum(A1)"), ("B2", '=IF(A1>5,"x","")')), None),
        ("changed_literal", (("B1", '=EXACT(A1,"a")'),), "Formula inventory changed"),
        ("uncached", (("B1", "=A1*2"),), "Empty formula cache"),
        ("bad_cache", (("B1", "=1/0"),), "Excel error"),
    )
    with tempfile.TemporaryDirectory() as tmp:
      with mock.patch.object(shutil, "which", return_value="test-office"):
        with mock.patch.object(subprocess, "run", side_effect=convert):
          for label, formulas, error in cases:
            with self.subTest(label=label):
              path = pathlib.Path(tmp) / f"{label}.xlsx"
              wb = openpyxl.Workbook()
              wb.active["A1"] = 3
              for coord, expression in formulas:
                wb.active[coord] = expression
              wb.save(path)
              wb.close()
              before = path.read_bytes()
              if error:
                with self.assertRaisesRegex(RuntimeError, error):
                  ns["recalc_xlsx_inplace"](str(path))
                self.assertEqual(path.read_bytes(), before)
              else:
                ns["recalc_xlsx_inplace"](str(path))
                verified = openpyxl.load_workbook(path, data_only=True)
                try:
                  self.assertEqual(verified.active["B1"].value, 3)
                  self.assertEqual(verified.active["B2"].data_type, "str")
                  self.assertIsNone(verified.active["B2"].value)
                finally:
                  verified.close()


  @unittest.skipUnless(
      bool(shutil.which("libreoffice") or shutil.which("soffice")),
      "Real LibreOffice not installed in local environment",
  )
  def test_W21_UV2_09_k05_recalc_xlsx_real_libreoffice(self) -> None:
    import openpyxl as _openpyxl
    blocks = self._extract_k05_blocks()
    rec_block = next(b for b in blocks if "def recalc_xlsx_inplace" in b)
    ns: dict = {}
    exec(rec_block, ns)
    with tempfile.TemporaryDirectory() as tmp:
      tp = pathlib.Path(tmp)
      wb = _openpyxl.Workbook()
      ws = wb.active
      ws["A1"] = 3
      ws["B1"] = "=sum(A1)"
      ws["B2"] = '=IF(A1>5,"x","")'
      ws["B3"] = "=$A$1 * 2"
      ws["B4"] = "=A1*2"
      p = tp / "real_lo_k05.xlsx"
      wb.save(p)
      ns["recalc_xlsx_inplace"](str(p))
      wb.close()
      data = _openpyxl.load_workbook(p, data_only=True)
      try:
        self.assertEqual(data.active["B1"].value, 3)
        self.assertIn(data.active["B2"].value, (None, ""))
        self.assertEqual(data.active["B3"].value, 6)
        self.assertEqual(data.active["B4"].value, 6)
      finally:
        data.close()


class TestV36CorpusAndDeliveryPolicy(unittest.TestCase):
  def test_X16_page_headings_are_not_measurements(self) -> None:
    cases = (
        ("[p.3] 3.2 Concrete Cover\nProvide 40 mm.", "3.2", "40 mm", None),
        ("3.2 In-Place Concrete\nProvide 40 mm.", "3.2", "40 mm", None),
        ("6.1 W-Shapes\nUse 50 ksi.", "6.1", "50 ksi", None),
        ("2.3 A/E Responsibilities\nReply in 10 days.", "2.3", "10 days", None),
        ("5.2 Min. Concrete Cover\nProvide 40 mm.", "5.2", "40 mm", None),
        ("4.4 S-Shapes and Channels\nUse 36 ksi.", "4.4", "36 ksi", None),
        ("4.2 V-Belt Drives\nUse a factor of 150 percent.", "4.2", "150 percent", None),
        ("1.3 In-Situ Testing\nPerform 3 tests per lot.", "1.3", "3 tests", None),
        ("6.2 M-Shapes\nUse 36 ksi.", "6.2", "36 ksi", None),
        ("6.1 W Shapes\nUse 50 ksi.", "6.1", "50 ksi", None),
        ("5.1 Min/Max Settings\nSet 72 F.", "5.1", "72 F", None),
        ("2.1 PA System\nProvide 8 speakers per zone.", "2.1", "8 speakers", None),
        ("2.4 A/V Equipment\nProvide 2 projectors.", "2.4", "2 projectors", None),
        ("3.1 In General\nProvide a 25 year warranty.", "3.1", "25 year", None),
        ("6.1 W, M, S and HP Shapes\nSteel Fy 50 ksi.", "6.1", "50 ksi", None),
        ("2.2 MIN. CONCRETE COVER\nProvide 40 mm.", "2.2", "40 mm", None),
        ("3.2 M-Series Valves\nValves rated 150 psi.", "3.2", "150 psi", None),
        ("2.1 MM Fasteners\nUse 8 bolts per plate.", "2.1", "8 bolts", None),
        ("2.6 PA SYSTEM SPEAKERS\nPROVIDE 8 SPEAKERS PER ZONE.", "2.6", "8 speakers", None),
        ("3.4 IN-LINE PUMPS\nPUMPS RATED 40 GPM.", "3.4", "40 gpm", None),
        ("2.4 M&E COORDINATION\nHOLD 2 MEETINGS PER WEEK.", "2.4", "2 meetings", None),
        ("2.4 M and E Services\nHold 2 meetings per week.", "2.4", "2 meetings", None),
        ("4.3 In situ concrete\nCure for 7 days.", "4.3", "7 days", None),
        ("1.4 Min. and Max. Temperatures\nSet 72 F.", "1.4", "72 F", None),
        ("3.3 MIN. 2 HR FIRE RATED ASSEMBLIES\nPROVIDE 2 LAYERS.", "3.3", "2 layers", None),
        ("1.5 m clearance for forklifts; 3 racks per bay.", "1.5", "3 racks", "WEAK_CLAUSE_MATCH"),
        ("1.2 m spacing, 4 anchors per plate.", "1.2", "4 anchors", "WEAK_CLAUSE_MATCH"),
        ("2.1 m headroom along 12 risers.", "2.1", "12 risers", "WEAK_CLAUSE_MATCH"),
        ("1.5 hr fire rated, with 2 layers of board.", "1.5", "2 layers", "WEAK_CLAUSE_MATCH"),
        ("1.5 min test duration at 150 psi.", "1.5", "150 psi", "WEAK_CLAUSE_MATCH"),
        ("1.5 MIN. AT TEST PRESSURE 150 PSI.", "1.5", "150 psi", "WEAK_CLAUSE_MATCH"),
        ("3.2 M MINIMUM BETWEEN RACKS, 6 RACKS.", "3.2", "6 racks", "WEAK_CLAUSE_MATCH"),
        ("3.2 m Minimum between racks, 6 racks.", "3.2", "6 racks", "WEAK_CLAUSE_MATCH"),
        ("2.5 kN working load, 4 hangers.", "2.5", "4 hangers", "WEAK_CLAUSE_MATCH"),
        ("7.5 ft setback from 2 property lines.", "7.5", "2 property", "WEAK_CLAUSE_MATCH"),
        ("[p.3] 3.2 m minimum.", "3.2", "3.2 m", "WEAK_CLAUSE_MATCH"),
        ("Hold time\n1.5 min. at test pressure 150 psi.", "1.5", "150 psi", "WEAK_CLAUSE_MATCH"),
        ("Anchor embedment\n2.5 in. minimum, 4 anchors.", "2.5", "4 anchors", "WEAK_CLAUSE_MATCH"),
        ("Clear distance\n3.2 m\nMeasured in the field.", "3.2", "3.2 m", "WEAK_CLAUSE_MATCH"),
        ("Air speed\n3.2 m/s minimum.", "3.2", "3.2 m/s", "WEAK_CLAUSE_MATCH"),
        ("1.5 M CLEARANCE FOR FORKLIFTS; 3 RACKS PER BAY.", "1.5", "3 racks", "WEAK_CLAUSE_MATCH"),
        ("2.5 MPA Early Strength, 3 cubes.", "2.5", "3 cubes", "WEAK_CLAUSE_MATCH"),
        ("1.5 M Clearance for forklifts; 3 racks per bay.", "1.5", "3 racks", "WEAK_CLAUSE_MATCH"),
        ("1.5 m, A, B and C gridlines.", "1.5", "1.5 m", "WEAK_CLAUSE_MATCH"),
        ("1.5 M, A, B AND C GRIDLINES, 3 BAYS.", "1.5", "3 bays", "WEAK_CLAUSE_MATCH"),
        ("1,5 m clearance for forklifts; 3 racks per bay.", "1,5", "3 racks", "WEAK_CLAUSE_MATCH"),
        *((f"1.5 {unit} applies to 4 fixtures.", "1.5", "4 fixtures", "WEAK_CLAUSE_MATCH")
          for unit in ("kPa", "L/s", "gal", "m\u00b2", "m2", "kgf/cm2", "\u00baC")),
        # Isolate the unit/suffix checks from the trailing quantity check.
        ("2.5 MPa compressive strength required.", "2.5", "2.5 MPa", "WEAK_CLAUSE_MATCH"),
        ("2.5 kN Working Load", "2.5", "2.5 kN", "WEAK_CLAUSE_MATCH"),
        ("1.5 MM THICK", "1.5", "1.5 mm", "WEAK_CLAUSE_MATCH"),
        ("1.5 M CLEARANCE", "1.5", "1.5 m", "WEAK_CLAUSE_MATCH"),
        ("1.5 M AT GRID LINES", "1.5", "1.5 m", "WEAK_CLAUSE_MATCH"),
        ("[p.7] 3.2 Concrete Cover\nProvide 40 mm.", "3.2", "7 bolts", "CROSS_CLAUSE_VALUE_MISMATCH"),
    )
    for doc, clause, value, error in cases:
      variants = (doc, doc.lower()) if error == "WEAK_CLAUSE_MATCH" else (doc,)
      for text in variants:
        with self.subTest(text=text):
          row = {"document": "spec.pdf", "clause": clause, "requirement": "Design rule", "value": value}
          result = audit_tools.audit_register_rows([row], {"spec.pdf": text})
          self.assertEqual(result["rows_verified"], int(error is None))
          if error:
            self.assertIn(error, result["precision_counts_by_code"])

  def test_B03_clause_labels_are_not_substrings(self) -> None:
    numbered = (
        "Owner Requirements\n"
        "1. Floor load shall be 100 psf.\n"
        "2. Roof load shall be 25 psf.\n"
        "3. Concrete strength shall be 4000 psi.\n"
        "4. Steel strength shall be 50 ksi.\n"
    )
    mismatch = "CROSS_CLAUSE_VALUE_MISMATCH"
    absent = "CLAUSE_NOT_FOUND"
    cases = (
        (numbered, "3", "4000 psi", None),
        (numbered, "1", "4000 psi", mismatch),
        (numbered, "2", "50 ksi", mismatch),
        (numbered, "4", "4000 psi", mismatch),
        (numbered, "5", "50 ksi", absent),
        (numbered, "9", "50 ksi", absent),
        (numbered, "6", "25 psf", absent),
        (numbered, "25", "25 psf", absent),
        ("Strength shall be 4000 psi.", "4", "4000 psi", absent),
        ("25 psf roof load.", "25", "25 psf", absent),
        ("5.2 Steel Strength\nUse 50 ksi.", "5", "50 ksi", absent),
        ("See Item 52. Use 25 psf.", "5", "25 psf", absent),
        ("See Item 5.2. Use 25 psf.", "5", "25 psf", absent),
        ("See Subsection 5. Use 25 psf.", "5", "25 psf", absent),
        ("Table 5 mm Cover", "5", "5 mm", absent),
        ("[p.3] 5) Steel Strength\nUse 50 ksi.", "5", "50 ksi", None),
        ("5)Steel Strength\nUse 50 ksi.", "5", "50 ksi", None),
        ("(5) Steel Strength\nUse 50 ksi.", "5", "50 ksi", None),
        ("(5)Steel Strength\nUse 50 ksi.", "5", "50 ksi", None),
        ("Refer to the note (5) and use 50 ksi.", "5", "50 ksi", absent),
        ("A. Steel Strength\nUse 50 ksi.", "a", "50 ksi", None),
        ("Use a steel strength of 50 ksi.", "A", "50 ksi", absent),
        ("General Notes: Use 50 ksi.", "General Notes", "50 ksi", None),
        ("Subgeneral Notes: Use 50 ksi.", "General Notes", "50 ksi", absent),
        ("General Noteworthy Details: Use 50 ksi.", "General Note", "50 ksi", absent),
        ("3.3 Concrete Strength\nUse 4000 psi.", "3.3", "4000 psi", None),
        ("3.3 Concrete Strength\nUse 4000 psi.", "3.9", "4000 psi", absent),
        *((f"See {label}. Use 25 psf.", code, "25 psf", None)
          for label, code in (
              ("Item 5", "5"), ("Clause 5", "5"), ("Section 5", "5"),
              ("Para 5", "5"), ("No.5", "5"), ("No. 5", "5"), ("Item A", "A"),
          )),
    )
    for doc, clause, value, error in cases:
      with self.subTest(doc=doc, clause=clause, value=value):
        row = {"document": "spec.pdf", "clause": clause, "requirement": "Design rule", "value": value}
        result = audit_tools.audit_register_rows([row], {"spec.pdf": doc})
        self.assertEqual(result["rows_verified"], int(error is None))
        if error:
          self.assertIn(error, result["precision_counts_by_code"])

  def test_Y07_corpus_uses_original_title_case(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      spec = root / "scope.txt"
      register = root / "register.csv"
      register.write_text("Document,Clause,Requirement,Value\nscope.txt,4.2,Shield,40 mm\n", encoding="utf-8")
      cfg = {"allowed_root": tmp, "root_dir": tmp, "register_path": str(register)}
      for text, expected in (("4.2 In High Winds\nProvide a 40 mm shield.", 1),
                             ("4.2 in. high shield with a 40 mm lip.", 0)):
        with self.subTest(text=text):
          spec.write_text(text, encoding="utf-8")
          result = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)["register_audit"]
          self.assertEqual(result["rows_verified"], expected)
          if expected == 0:
            self.assertIn("WEAK_CLAUSE_MATCH", result["precision_counts_by_code"])

  def test_X17_register_column_roles(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      (root / "scope.txt").write_text("Section 4.2 Cover\nProvide 40 mm.\n", encoding="utf-8")
      register = root / "register.csv"
      cfg = {"allowed_root": tmp, "root_dir": tmp, "register_path": str(register)}
      for header in ("Clause No", "Section Number", "Clause #", "Ref No", "Clause No.", "Req #"):
        with self.subTest(header=header):
          register.write_text(
              f"Doc ID,Document,{header},Requirement,Value\nA1,scope.txt,4.2,Cover,40 mm\n",
              encoding="utf-8",
          )
          result = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
          audit = result["register_audit"]
          if header == "Req #":
            self.assertEqual(result["status"], "issues_found")
            self.assertIn("Required CSV header 'clause' not detected", audit["schema_warnings"])
          else:
            self.assertEqual(result["status"], "ok")
            self.assertEqual(audit["active_file_coverage_pct"], 100.0)
            self.assertEqual(audit["schema_warnings"], [])

  def test_X18_metadata_and_hidden_documents(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      for metadata in (".gitkeep", ".DS_Store", ".gitignore", "__MACOSX/._scope.pdf"):
        path = root / metadata
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x00\x01")
      addenda = root / ".addenda"
      addenda.mkdir()
      (addenda / "update.txt").write_text("Section 4.2 Cover\nProvide 40 mm.\n", encoding="utf-8")
      cfg = {"allowed_root": tmp, "root_dir": tmp}
      clean = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertTrue(clean["inventory_complete"])
      self.assertEqual(clean["skipped_metadata_files"], 4)
      self.assertIn(".addenda/update.txt", clean["all_scanned_files"])
      (addenda / ".unclassified").write_text("Unreviewed instruction.", encoding="utf-8")
      incomplete = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertFalse(incomplete["inventory_complete"])
      self.assertIn(".addenda/.unclassified", incomplete["skipped_hidden_samples"])

  def test_X18_internal_link_is_alias_external_link_blocks_absence(self) -> None:
    import subprocess

    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as outside:
      root = pathlib.Path(tmp)
      specs = root / "specs"
      specs.mkdir()
      (specs / "scope.txt").write_text("Section 4.2 Cover\nProvide 40 mm.\n", encoding="utf-8")
      for name, target in (("inside", specs), ("outside", pathlib.Path(outside))):
        try:
          (root / name).symlink_to(target, target_is_directory=True)
        except OSError as exc:
          if os.name != "nt":
            self.skipTest(f"directory symlinks unavailable: {exc}")
          junction = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(root / name), str(target)],
                                    capture_output=True, timeout=10)
          if junction.returncode != 0:
            self.skipTest("directory links and junctions unavailable")
      cfg = {"allowed_root": tmp, "root_dir": tmp}
      blocked = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertFalse(blocked["inventory_complete"])
      self.assertEqual(blocked["skipped_symlink_dirs"], ["outside"])
      outside_link = root / "outside"
      if outside_link.is_symlink():
        outside_link.unlink()
      else:
        outside_link.rmdir()
      clean = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertTrue(clean["inventory_complete"])
      self.assertEqual(clean["all_scanned_files"], ["specs/scope.txt"])

  def test_Y08_excludes_tool_state_but_scans_hidden_documents(self) -> None:
    with tempfile.TemporaryDirectory() as tmp:
      root = pathlib.Path(tmp)
      tool_dirs = (".pytest_cache", ".vscode", ".idea", ".ipynb_checkpoints", ".cache",
                   ".mypy_cache", ".ruff_cache", ".tox", "node_modules", ".venv", "venv")
      for name in (*tool_dirs, "specs", ".addenda"):
        (root / name).mkdir()
      for name in tool_dirs:
        (root / name / "state.txt").write_text("Tool-generated state.", encoding="utf-8")
      for index in range(181):
        (root / ".cache" / f"{index}.txt").touch()
      (root / "specs" / "scope.txt").write_text("Section 2.1 Supply 15 bolts.", encoding="utf-8")
      cfg = {"allowed_root": tmp, "root_dir": tmp}
      clean = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertEqual(clean["status"], "ok")
      self.assertEqual(set(clean["excluded_dirs"]), set(tool_dirs))
      self.assertEqual(clean["all_scanned_files"], ["specs/scope.txt"])

      for index in range(181):
        (root / ".addenda" / f"{index}.txt").write_text("Section 2.2 Verify bolts.", encoding="utf-8")
      capped = _run_embedded_script(audit_tools._CORPUS_SCAN_SCRIPT, cfg)
      self.assertFalse(capped["inventory_complete"])
      self.assertIn(".addenda/0.txt", capped["all_scanned_files"])
      self.assertIn("specs/scope.txt", capped["all_scanned_files"])

  def test_X19_readme_states_regression_only_rollback(self) -> None:
    readme = (HARNESS_DIR / "README.md").read_text(encoding="utf-8")
    self.assertIn("confirmed `REGRESSION:`", readme)
    self.assertNotIn("rolling back if recheck does not confirm", readme)
    for path in ("/filesystem", "/app/output", "/app/tools/.apps_data"):
      self.assertIn(f"`{path}`", readme)

  def test_X22_spreadsheet_fallback_contract_distinguishes_tool_and_workbook(self) -> None:
    checklist = (HARNESS_DIR / "knowledge/06_independent_safety_audit_checklist.md").read_text(encoding="utf-8")
    for instructions in (prompts.ENGINEER_SYSTEM, prompts.AUDITOR_SYSTEM, checklist):
      with self.subTest(role=instructions[:60]):
        self.assertIn('libreoffice_status == "missing"', instructions)
        self.assertIn("with Python", instructions)
        self.assertIn("UNVERIFIED (reason)", instructions)
        self.assertIn("genuine workbook defects", instructions)

  @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "openpyxl required")
  def test_X22_missing_libreoffice_keeps_native_error_detection(self) -> None:
    from openpyxl import Workbook

    discovery = 'lo_bin = shutil.which("libreoffice") or shutil.which("soffice")'
    self.assertIn(discovery, audit_tools._XLSX_LIVE_SCRIPT)
    script = audit_tools._XLSX_LIVE_SCRIPT.replace(discovery, "lo_bin = None", 1)
    with tempfile.TemporaryDirectory() as tmp:
      path = pathlib.Path(tmp) / "register.xlsx"
      cfg = {"allowed_root": tmp, "path": str(path), "require_live_formulas": False}
      book = Workbook()
      book.active["A1"] = 21
      book.save(path)
      clean = _run_embedded_script(script, cfg)
      self.assertEqual(clean["libreoffice_status"], "missing")
      self.assertEqual(clean["status"], "ok")
      book.active["A1"] = "#REF!"
      book.save(path)
      bad = _run_embedded_script(script, cfg)
      self.assertEqual(bad["libreoffice_status"], "missing")
      self.assertEqual(bad["status"], "issues_found")
      self.assertGreater(bad["excel_error_count"], 0)

  def test_X23_assumed_threshold_is_explicit_and_still_enforced(self) -> None:
    handbook = (HARNESS_DIR / "knowledge/05_units_codes_python_recipes.md").read_text(encoding="utf-8")
    self.assertIn("label the basis `ASSUMED`", handbook)
    recipe = re.findall(r"```python\n(.*?)```", handbook, re.S)[-1]
    ns = {"compute_fos": lambda cand, mode: cand["fos"], "compute_max_dcr": lambda cand: 0.5}
    exec(compile(recipe, "<safety recipe>", "exec"), ns)
    safety = ns["hard_safety_violations"]
    env = {"required_modes": {"sliding"}, "bounds": {"fos": (0.0, 4.0)}}
    self.assertEqual(safety({"fos": 1.5}, fos_min_by_mode={"sliding": 1.5}, **env), [])
    self.assertTrue(safety({"fos": 1.4}, fos_min_by_mode={"sliding": 1.5}, **env))
    self.assertTrue(safety({"fos": 1.5}, fos_min_by_mode={}, **env))

  def test_X24_structural_handbook_uses_aci_moment_term(self) -> None:
    handbook = (HARNESS_DIR / "knowledge/01_structural_engineering.md").read_text(encoding="utf-8")
    provision = next(line for line in handbook.splitlines() if "seismic shear `phi = 0.60`" in line)
    self.assertIn("nominal moment strength", provision)
    self.assertNotIn("nominal flexural strength", provision)


class TestV36AuditRound2(unittest.TestCase):
  def _solve(self, session, complete):
    with (
        mock.patch.object(serve.PhaseAgent, "complete", complete),
        mock.patch.object(engine.Agent, "connect_mcp", new=mock.AsyncMock(return_value="")),
    ):
      return asyncio.run(serve.solve(session))

  def test_X01_open_tags_across_verdict_formats(self) -> None:
    findings = (
        ("1. [CRITICAL-SAFETY] Capacity is inadequate - FAIL", True),
        ("1. [HIGH] The schedule uses incompatible units - FAIL", False),
        ("1. [CONSISTENCY] The drawing and schedule disagree - OPEN", False),
        ("| 1 | [MISSING-DELIVERABLE] | Signed report missing |", True),
        ("| 2 | CRITICAL-SAFETY | Capacity is inadequate |", True),
        ("1. **CRITICAL-SAFETY:** Capacity is inadequate", True),
        ("Capacity is inadequate (critical-safety)", True),
        ("CRITICAL-SAFETY - Capacity is inadequate", True),
        ("[Critical-Structural] Capacity is inadequate", True),
        ("[HIGH / CRITICAL-SAFETY] Capacity is inadequate", True),
        ("[HIGH] Notes - RESOLVED; new [CRITICAL-SAFETY] defect", True),
        ("Audit status: PASS; the drawing has an open [CRITICAL-SAFETY] issue", True),
    )
    for line, critical in findings:
      for report in (
          f"VERDICT: FIX\n{line}",
          f"{line}\nVERDICT: FIX",
          f"{line}\nVERDICT: PASS",
          f"VERDICT: PASS\n{line}",
      ):
        with self.subTest(report=report):
          result = serve._parse_audit_verdict(report, completed=True, round_num=1)
          self.assertEqual(result.status, "FIX")
          self.assertTrue(result.blocking_tags)
          self.assertEqual(bool(result.critical_tags), critical)

    clean_examples = (
        "1. [CRITICAL-FORENSIC] The document exists - PASS",
        "- Document existence ([CRITICAL-FORENSIC]) - PASS",
        "2. [CRITICAL-SAFETY] Rounding check - N/A (no rounding claim)",
        "1. Fixed in round 1: [HIGH] formula - now PASS",
        "[MISSING-DELIVERABLE] Memo now exists - RESOLVED (PASS)",
        "| 1 | [CONSISTENCY] | VERIFIED |",
        "ADVISORY: [HIGH] Optional formatting change",
        "No [CRITICAL-SAFETY] found, only one minor note.",
        "- Gate X: UNVERIFIED (needs_ocr)\n- Gate Y: FAIL",
        "Advisory (non-blocking):\n1. [OPTIMIZATION] Could reduce weight",
        "Memo recommendation: HOLD / DO NOT PROCEED (project blockers OPEN)",
        "Example report:\n```text\n[HIGH] Sample defect\nVERDICT: FIX\n```",
        "Example report:\n~~~text\n[CRITICAL-SAFETY] Sample defect\n~~~",
        "1. Example report:\n    ```text\n    [HIGH] Sample defect\n    ```",
    )
    for line in clean_examples:
      with self.subTest(line=line):
        result = serve._parse_audit_verdict(f"{line}\nVERDICT: PASS", completed=True, round_num=1)
        self.assertEqual(result.status, "INCONCLUSIVE")
        self.assertEqual(result.blocking_tags, [])
        self.assertTrue(serve._is_pass_verdict(line + "\n" + _PASS_BLOCK))
    verdict_with_unclosed_example = "VERDICT: PASS\n````text\n```\n[HIGH] Sample defect"
    self.assertFalse(serve._is_pass_verdict(verdict_with_unclosed_example))
    self.assertTrue(serve._is_pass_verdict(_PASS_BLOCK + "\n" + verdict_with_unclosed_example))
    for report in (
        "VERDICT: PASS\nAdvisory:\n1. [OPTIMIZATION] Could reduce weight",
        "VERDICT: HOLD",
        "VERDICT: PASS\n*(project blockers remain OPEN in the HOLD memo)*",
    ):
      with self.subTest(report=report):
        result = serve._parse_audit_verdict(report, completed=True, round_num=1)
        self.assertEqual(result.status, "INCONCLUSIVE")

  def test_X01_rollback_safety_and_final_round_recheck(self) -> None:
    for critical in (False, True):
      with self.subTest(scenario="rollback", critical=critical), tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        work = base / "work"
        backups = base / "backups"
        work.mkdir()
        backups.mkdir()
        session = RealFsSession(str(work), snap_root=str(backups))
        initial = "FOS=1.20" if critical else "FOS=1.65; units present"
        tag = "CRITICAL-SAFETY" if critical else "HIGH"
        replies = {
            "RECON": ("", "Brief."),
            "ENGINEER": (initial, "Initial report."),
            "AUDITOR-1": ("", f"1. [{tag}] Correct the report.\nVERDICT: FIX"),
            "ENGINEER-FIX-1": ("FOS=1.65; units absent", "First revision."),
            "AUDITOR-2": ("", "VERDICT: FIX\n[HIGH] REGRESSION: Units removed."),
            "ENGINEER-FIX-2": ("FOS=1.65; units restored", "Second revision."),
            "AUDITOR-3": ("", _PASS_BLOCK),
        }

        async def complete(agent, **kwargs):
          content, response = replies[agent.role_name]
          if content:
            await agent.run_tool("write_file", {"path": "report.md", "content": content})
          return _make_reply(text=response)

        self._solve(session, complete)
        self.assertEqual((work / "report.md").read_text(), "FOS=1.65; units restored" if critical else initial)
        self.assertEqual(any("phase[ROLLBACK]" in log for log in session.logs), not critical)

      with self.subTest(scenario="final-round", critical=critical), tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        work = base / "work"
        backups = base / "backups"
        work.mkdir()
        backups.mkdir()
        session = RealFsSession(str(work), snap_root=str(backups))
        visited = []

        async def complete(agent, **kwargs):
          role = agent.role_name
          visited.append(role)
          if role == "AUDITOR-3":
            return _make_reply(text=f"| Defect | [{tag}] |\nVERDICT: FIX")
          if role == "AUDITOR-3-RECHECK":
            return _make_reply(text=_PASS_BLOCK)
          if role.startswith("AUDITOR-"):
            return _make_reply(text="VERDICT: FIX\n[HIGH] Clarify the supporting evidence.")
          if role.startswith("ENGINEER"):
            await agent.run_tool("write_file", {"path": "report.md", "content": role})
          return _make_reply(text=f"Completed {role}.")

        self._solve(session, complete)
        self.assertEqual("AUDITOR-3-RECHECK" in visited, critical)
        expected_phase = "ENGINEER-FIX-3" if critical else "ENGINEER-FIX-2"
        self.assertEqual((work / "report.md").read_text(), expected_phase)

  def test_X02_cache_is_ignored_but_source_edits_are_detected(self) -> None:
    for scenario in ("clean", "critical", "mutation"):
      with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        work = base / "work"
        backups = base / "backups"
        work.mkdir()
        backups.mkdir()
        session = RealFsSession(str(work), snap_root=str(backups))
        script = (
            "import py_compile, solution; print(solution.VALUE); "
            "py_compile.compile('solution.py'); "
            "py_compile.compile('solution.py', cfile='scratch.pyc')"
        )

        async def complete(agent, **kwargs):
          role = agent.role_name
          if role == "RECON":
            return _make_reply(text="Brief.")
          if role.startswith("ENGINEER"):
            value = 1 if role == "ENGINEER" else 2
            await agent.run_tool("write_file", {"path": "output/solution.py", "content": f"VALUE = {value}\n"})
            return _make_reply(text="Solution written.")
          if role == "AUDITOR-1":
            response = await agent.run_tool("bash", {"command": "cd output && " + shlex.join(("python3", "-c", script))})
            self.assertIn("exit code 0\n1", response)
            self.assertTrue((work / "output" / "__pycache__").is_dir())
            if scenario == "mutation":
              (work / "output" / "solution.py").write_text("VALUE = 99\n", encoding="utf-8")
              extra = work / "unapproved" / "__pycache__"
              extra.mkdir(parents=True)
              (extra / "scratch.pyc").write_bytes(b"generated bytecode")
            if scenario == "critical":
              return _make_reply(text="[CRITICAL-SAFETY] Correct the delivered value.\nVERDICT: FIX")
          return _make_reply(text=_PASS_BLOCK)

        self._solve(session, complete)
        self.assertEqual(any("[AUDITOR-INTEGRITY-FAILED]" in log for log in session.logs), scenario == "mutation")
        self.assertEqual(any("]: PASSED" in log for log in session.logs), scenario != "mutation")
        expected_value = 2 if scenario == "critical" else 1
        self.assertEqual((work / "output" / "solution.py").read_text(), f"VALUE = {expected_value}\n")
        self.assertFalse((work / "unapproved").exists())

  def test_Y10_pytest_cache_is_ignored_by_digest_and_snapshot(self) -> None:
    with tempfile.TemporaryDirectory() as directory:
      base = pathlib.Path(directory)
      work = base / "work"
      backups = base / "backups"
      backups.mkdir()
      cache = work / "output" / ".pytest_cache" / "cache"
      cache.mkdir(parents=True)
      state = cache / "nodeids"
      state.write_bytes(b"original cache")
      report = work / "report.md"
      report.write_bytes(b"original report")
      session = RealFsSession(str(work), snap_root=str(backups))
      snapshot = asyncio.run(serve._snapshot_workspace_dir(session, "pytest_cache"))
      self.assertIsNotNone(snapshot)
      self.assertEqual(snapshot.file_count, 1)

      state.write_bytes(b"new cache")
      self.assertEqual(asyncio.run(serve._workspace_digest(session)), snapshot.pre_digest)
      report.write_bytes(b"edited report")
      self.assertNotEqual(asyncio.run(serve._workspace_digest(session)), snapshot.pre_digest)
      self.assertTrue(asyncio.run(serve._restore_workspace_dir(session, snapshot)))
      self.assertEqual(state.read_bytes(), b"new cache")
      self.assertEqual(report.read_bytes(), b"original report")

  def test_X03_special_files_do_not_prevent_snapshot_or_restore(self) -> None:
    import socket

    with tempfile.TemporaryDirectory() as directory:
      base = pathlib.Path(directory)
      work = base / "work"
      backups = base / "backups"
      work.mkdir()
      backups.mkdir()
      path = work / "reader.pipe"
      socket_path = work / "agent.sock"
      report = work / "report.md"
      report.write_bytes(b"original report")
      session = RealFsSession(str(work), snap_root=str(backups))
      if hasattr(os, "mkfifo") and hasattr(socket, "AF_UNIX"):
        os.mkfifo(path)
        with socket.socket(socket.AF_UNIX) as listener:
          listener.bind(str(socket_path))
        injected = ""
      else:
        path.touch()
        socket_path.touch()
        # Run the actual embedded script, supplying the missing POSIX file type on Windows.
        injected = """
import os
import stat
real_lstat = os.lstat
def test_lstat(path, *args, **kwargs):
  result = real_lstat(path, *args, **kwargs)
  kind = {'reader.pipe': stat.S_IFIFO, 'agent.sock': stat.S_IFSOCK}.get(os.path.basename(path))
  if kind:
    attrs = list(result)
    attrs[0] = kind | 0o600
    return os.stat_result(attrs)
  return result
os.lstat = test_lstat
"""
      with mock.patch.object(serve, "_WORKSPACE_SNAPSHOT_SCRIPT", injected + serve._WORKSPACE_SNAPSHOT_SCRIPT):
        backup = asyncio.run(serve._snapshot_workspace_dir(session, "special"))
        self.assertIsNotNone(backup)
        self.assertEqual(backup.pre_digest, asyncio.run(serve._workspace_digest(session)))
        self.assertTrue(any("skipped 2 special" in log and "reader.pipe" in log for log in session.logs))
        manifest = backups / pathlib.PurePosixPath(backup.snap_dir).name / "manifest.json"
        excluded = json.loads(manifest.read_text())["skipped_special"]
        self.assertEqual({entry[0] for entry in excluded}, {str(path), str(socket_path)})
        report.write_bytes(b"edited report")
        self.assertNotEqual(backup.pre_digest, asyncio.run(serve._workspace_digest(session)))
        self.assertTrue(asyncio.run(serve._restore_workspace_dir(session, backup)))
      self.assertEqual(report.read_bytes(), b"original report")
      self.assertTrue(path.exists())
      self.assertTrue(socket_path.exists())

  def test_X03_restricted_phases_advertise_only_available_tools(self) -> None:
    for restricted in (False, True):
      with self.subTest(restricted=restricted), tempfile.TemporaryDirectory() as directory:
        base = pathlib.Path(directory)
        work = base / "work"
        backups = base / "backups"
        work.mkdir()
        backups.mkdir()
        (work / "report.md").write_bytes(b"verified report")
        session = RealFsSession(str(work), snap_root=str(backups))
        original_snapshot = serve._snapshot_workspace_dir
        tested = []

        async def snapshot(sess, tag):
          return None if restricted else await original_snapshot(sess, tag)

        async def complete(agent, **kwargs):
          role = agent.role_name
          if role in ("RECON", "AUDITOR-1"):
            tested.append(role)
            names = {tool["function"]["name"] for tool in agent.tools}
            prompt = agent.messages[0]["content"]
            for name in ("bash", "inspect_xlsx_live", "inspect_ifc_3d", "scan_corpus_obligations"):
              self.assertEqual(name in names, not restricted, name)
              self.assertEqual(name in prompt, not restricted, name)
            self.assertIn("read_file", names)
            text = await agent.run_tool("read_file", {"path": "report.md"})
            self.assertIn("verified report", text)
            if restricted:
              denied = await agent.run_tool("inspect_xlsx_live", {"path": "report.xlsx"})
              self.assertIn("tool 'inspect_xlsx_live' is disabled", denied)
          return _make_reply(text=_PASS_BLOCK if role == "AUDITOR-1" else "Report ready.")

        with mock.patch.object(serve, "_snapshot_workspace_dir", snapshot):
          self._solve(session, complete)
        self.assertEqual(tested, ["RECON", "AUDITOR-1"])
        self.assertTrue(any("AUDITOR-1]: PASSED" in log for log in session.logs))


if __name__ == "__main__":
  unittest.main()
