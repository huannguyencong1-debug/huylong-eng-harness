# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Huy Long V3.0 4-Phase Physical Engineering Agent Harness for Kaggle PLE.

Architecture:
  - Short tasks (<= 10 min, e.g. `kit check` smoke/MCP/cancel tests): single
    fast ENGINEER phase using `engine.Agent(session)` directly.
  - Full engineering tasks (6-hour budget):
      Phase 1 (RECON, read-only, RECON_EFFORT, ~10% time): runs
        `scan_corpus_obligations`, `view_image`, and local bundled knowledge to
        produce a structured Dual-Mode (Design/Optimization & Forensic
        Peer-Review) Engineering Execution Brief.
      Phase 2+3 (ENGINEER & OPTIMIZER, full tools + deterministic audit tools +
        view_image + local knowledge, ENGINEER_EFFORT, ~65% time): computes via
        Python scripts in /tmp/work/, locks hard safety & geometric invariants
        first, verifies deliverables with `inspect_xlsx_live`, `inspect_ifc_3d`,
        `scan_corpus_obligations`, and `view_image`, and optimizes objectives.
      Phase 4 (INDEPENDENT AUDITOR + FIX LOOP, fresh context on Round 1 with
        cache-preserving independent session reuse on Rounds 2–3, read-only,
        AUDIT_EFFORT, ~25% time, up to MAX_AUDIT_ROUNDS=3): executes Dual-Mode
        adversarial QA-QC (Lens A Quantitative/Geometry/Register/Spec + Lens B
        5-Point Forensic Peer-Review Falsification), returning PASS or severity-
        ranked FIX ITEMS routed back to the Engineer with phase fault containment.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import os
import re
import sys
import time
from typing import Any

import audit_tools
import engine
import knowledge_loader
import prompts
import taskbridge

SHORT_TASK_SEC = int(os.environ.get("SHORT_TASK_SEC", "600"))
DONE_RESERVE_SEC = float(os.environ.get("DONE_RESERVE_SEC", "25"))
PLAN_TIME_SHARE = float(os.environ.get("PLAN_TIME_SHARE", "0.10"))
AUDIT_TIME_SHARE = float(os.environ.get("AUDIT_TIME_SHARE", "0.25"))
MAX_AUDIT_ROUNDS = int(os.environ.get("MAX_AUDIT_ROUNDS", "3"))
AUDITOR_REUSE_MAX_TOKENS = int(
    os.environ.get("AUDITOR_REUSE_MAX_TOKENS", "250000")
)
MIN_PHASE_SEC = int(os.environ.get("MIN_PHASE_SEC", "180"))
RECON_EFFORT = os.environ.get("RECON_EFFORT", "medium").strip()
ENGINEER_EFFORT = os.environ.get("ENGINEER_EFFORT", "medium").strip()
AUDIT_EFFORT = os.environ.get("AUDIT_EFFORT", "high").strip()
RECON_MAX_TURNS = int(os.environ.get("RECON_MAX_TURNS", "45"))
ENGINEER_MAX_TURNS = int(os.environ.get("ENGINEER_MAX_TURNS", "140"))
AUDITOR_MAX_TURNS = int(os.environ.get("AUDITOR_MAX_TURNS", "55"))
FIX_MAX_TURNS = int(os.environ.get("FIX_MAX_TURNS", "50"))
TURN_WARN_REMAINING = 5
_UNSET = object()

PASS_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?"
    r"(?:[*_`\"']*(?:audit\s+)?(?:verdict|status|result)[*_`\"']*\s*"
    r"[:\-–—][*_`\"']*\s*)?"
    r"[*_`\"']*PASS[*_`\"']*(?:[.!][*_`\"']*)?\s*$",
    re.I,
)
STRUCTURED_PASS_LINE_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?[*_`\"']*(?:audit\s+)?verdict[*_`\"']*\s*[:\-–—]\s*[*_`\"']*PASS[*_`\"']*(?:[.!][*_`\"']*)?\s*$"
)
STRUCTURED_FIX_LINE_RE = re.compile(
    r"(?im)^\s*(?:#{1,6}\s*)?[*_`\"']*(?:audit\s+)?verdict[*_`\"']*\s*[:\-–—]\s*[*_`\"']*FIX[*_`\"']*"
)
ANY_FIX_ITEM_RE = re.compile(
    r"(?im)^\s*(?:[-*•]|\d+[.)]|#{1,6})?\s*[*_`]*\[(?:CRITICAL-SAFETY|CRITICAL-FORENSIC|MISSING-DELIVERABLE|HIGH|MEDIUM|LOW|FIX)[^\]]*\]"
)
CRITICAL_FIX_RE = re.compile(
    r"(?im)^\s*(?:[-*•]|\d+[.)]|#{1,6})?\s*[*_`]*\[(?:CRITICAL-SAFETY|CRITICAL-FORENSIC|MISSING-DELIVERABLE)\]"
)


@dataclass
class AuditVerdict:
  """Validated result of one independent Auditor round."""

  status: str  # "PASS" | "FIX" | "INCONCLUSIVE"
  completed: bool
  round_num: int
  critical_tags: list[str] = field(default_factory=list)
  raw_text: str = ""

KNOWLEDGE_TOOLS = [
    engine.tool(
        "list_knowledge",
        "List local engineering reference guides (.md) bundled with the"
        " harness, including titles, level-2 section headings, and sizes."
        " Read-only and instant (runs locally without touching the task"
        " container or network).",
        [],
    ),
    engine.tool(
        "read_knowledge",
        "Read a local bundled engineering reference guide by exact filename,"
        " stem, or unique prefix/keyword (e.g. '01_structural_engineering.md',"
        " 'structural', '05_units'). Pass 'query' to extract only the"
        " highest-ranked matching sections.",
        ["topic"],
        topic={
            "type": "string",
            "description": (
                "Reference filename, stem, or unique keyword from"
                " list_knowledge."
            ),
        },
        query={
            "type": "string",
            "description": (
                "Optional keywords to filter and return only the most relevant"
                " sections."
            ),
        },
        max_chars={
            "type": "integer",
            "description": "Maximum characters to return (default 20000).",
        },
    ),
    engine.tool(
        "search_knowledge",
        "Search across all local bundled engineering reference guides for"
        " formulas, codes/standards, unit conversions, Python verification"
        " snippets, or safety audit checklists.",
        ["query"],
        query={
            "type": "string",
            "description": (
                "One or more keywords to search across all reference guides."
            ),
        },
        max_results={
            "type": "integer",
            "description": (
                "Maximum number of matching sections to return (default 6)."
            ),
        },
    ),
]
KNOWLEDGE_TOOL_NAMES = frozenset(
    t["function"]["name"] for t in KNOWLEDGE_TOOLS
)
AUDIT_TOOL_NAMES = audit_tools.AUDIT_TOOL_NAMES
INSPECT_TOOL_PREFIXES = ("inspect_", "scan_")
READ_ONLY_BUILTIN = (
    {"bash", "read_file", "view_image"}
    | KNOWLEDGE_TOOL_NAMES
    | AUDIT_TOOL_NAMES
)
MUTATING_BUILTIN = frozenset({"write_file", "edit_file"})

_MUTATING_VERBS = (
    "create",
    "write",
    "update",
    "edit",
    "delete",
    "remove",
    "send",
    "post",
    "put",
    "patch",
    "upsert",
    "merge",
    "upload",
    "publish",
    "rename",
    "move",
    "replace",
    "assign",
    "submit",
    "close",
    "cancel",
    "revoke",
    "modify",
    "set",
    "add",
    "insert",
    "append",
    "save",
    "reply",
    "approve",
    "reject",
    "drop",
    "clear",
    "commit",
    "apply",
    "exec",
)
_LOWER_VERBS = "|".join(_MUTATING_VERBS)
_TITLE_VERBS = "|".join(v.capitalize() for v in _MUTATING_VERBS)
_UPPER_VERBS = "|".join(v.upper() for v in _MUTATING_VERBS)
MUTATING_MCP_HINT = re.compile(
    rf"(?<![A-Za-z0-9])(?:{_LOWER_VERBS})(?![a-z0-9])"
    rf"|(?:{_TITLE_VERBS})(?![a-z0-9])"
    rf"|(?<![A-Z])(?:{_UPPER_VERBS})(?![A-Z](?![a-z])|[a-z0-9])"
)
_READ_ONLY_MCP_VERBS = (
    "read",
    "get",
    "list",
    "search",
    "find",
    "describe",
    "inspect",
    "view",
    "open",
    "show",
    "query",
    "count",
    "check",
    "stat",
    "info",
    "schema",
    "fetch",
    "lookup",
    "export",
    "extract",
    "parse",
    "preview",
    "summary",
    "summarize",
    "validate",
    "verify",
    "measure",
    "calc",
    "compute",
)
READ_ONLY_MCP_HINT = re.compile(
    r"(?i)(?:^|[_\-\s])(?:" + "|".join(_READ_ONLY_MCP_VERBS) + r")(?:$|[_\-\s]|[A-Z])"
)


_FENCED_BLOCK_RE = re.compile(r"```.*?```", re.S)


def _strip_code_fences(text: str) -> str:
  return _FENCED_BLOCK_RE.sub("", text)


def _is_pass_verdict(text: str) -> bool:
  """Returns True iff `text` is a valid PASS verdict outside fenced code blocks."""
  if not isinstance(text, str) or not text.strip():
    return False
  cleaned = _strip_code_fences(text)
  if PASS_RE.fullmatch(cleaned):
    return True
  if (
      STRUCTURED_PASS_LINE_RE.search(cleaned)
      and not ANY_FIX_ITEM_RE.search(cleaned)
      and not STRUCTURED_FIX_LINE_RE.search(cleaned)
  ):
    return True
  return False


def _parse_audit_verdict(
    text: str, *, completed: bool, round_num: int
) -> AuditVerdict:
  """Parses a completed Auditor round output into a validated AuditVerdict."""
  if not completed or not isinstance(text, str) or not text.strip():
    return AuditVerdict(
        status="INCONCLUSIVE",
        completed=completed,
        round_num=round_num,
        raw_text=text or "",
    )
  cleaned = _strip_code_fences(text)
  if _is_pass_verdict(cleaned):
    return AuditVerdict(
        status="PASS",
        completed=True,
        round_num=round_num,
        raw_text=text,
    )
  crit_tags = [m.group(0).strip() for m in CRITICAL_FIX_RE.finditer(cleaned)]
  has_actionable = bool(
      crit_tags
      or ANY_FIX_ITEM_RE.search(cleaned)
      or STRUCTURED_FIX_LINE_RE.search(cleaned)
      or re.search(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+\S", cleaned)
  )
  if not has_actionable:
    return AuditVerdict(
        status="INCONCLUSIVE",
        completed=True,
        round_num=round_num,
        raw_text=text,
    )
  return AuditVerdict(
      status="FIX",
      completed=True,
      round_num=round_num,
      critical_tags=crit_tags,
      raw_text=text,
  )


def _is_mutating_mcp_tool(name: str) -> bool:
  """Returns True if MCP tool looks mutating or fails read-only verification."""
  tool_part = name.split("__", 1)[-1]
  if MUTATING_MCP_HINT.search(tool_part):
    return True
  return False


def _is_read_only_mcp_allowed(name: str) -> bool:
  """Strict read-only MCP policy: must not look mutating and must look read-only."""
  tool_part = name.split("__", 1)[-1]
  if MUTATING_MCP_HINT.search(tool_part):
    return False
  return bool(READ_ONLY_MCP_HINT.search(tool_part))


def _is_read_only_local_tool(name: str) -> bool:
  """Returns True iff `name` is an allowed read-only local/inspection tool."""
  return name in READ_ONLY_BUILTIN or name.startswith(INSPECT_TOOL_PREFIXES)


def _is_tool_permitted(name: str, *, read_only: bool) -> bool:
  """Single canonical permission check used by advertisement, mcp_find, and dispatch.

  Checks MCP names (`<server>__<tool>`) BEFORE local prefix checks so an MCP
  server whose name begins with `inspect_` or `scan_` can never bypass MCP
  mutation filtering (#3).
  """
  if not read_only:
    return True
  if "__" in name:
    return _is_read_only_mcp_allowed(name)
  if name in MUTATING_BUILTIN:
    return False
  if _is_read_only_local_tool(name) or name in ("mcp_find", "mcp_call"):
    return True
  return False


def _compute_fix_budget(
    rem_after: float | None,
    round_idx: int,
    max_rounds: int,
    min_phase_sec: int = MIN_PHASE_SEC,
) -> float | None:
  """Computes the time budget (seconds) for an ENGINEER-FIX round.

  When another AUDITOR round will follow (`round_idx < max_rounds`), reserves
  at least `2 * min_phase_sec + 15` so the next audit round clears its entry
  gate. If remaining time cannot afford BOTH a minimum fix and the mandatory
  next audit reserve, returns `0.0` so no unverified fix mutates deliverables.
  """
  if rem_after is None:
    return None
  if round_idx < max_rounds:
    next_audit_reserve = max(
        min_phase_sec * 2 + 15.0, min(rem_after * 0.35, 1800.0)
    )
    if rem_after < min_phase_sec + next_audit_reserve:
      return 0.0
    return rem_after - next_audit_reserve
  # On final round, reserve enough time for mandatory final re-verification + done.
  recheck_reserve = float(min_phase_sec + 30)
  if rem_after < min_phase_sec + recheck_reserve:
    return 0.0
  return rem_after - recheck_reserve


def _with_knowledge_tools(
    tools: list[dict[str, Any]],
) -> list[dict[str, Any]]:
  """Returns `tools` with `KNOWLEDGE_TOOLS` appended once (no duplicates)."""
  existing = {spec.get("function", {}).get("name", "") for spec in tools}
  extras = [
      spec
      for spec in KNOWLEDGE_TOOLS
      if spec["function"]["name"] not in existing
  ]
  return list(tools) + extras


def _with_local_tools(
    tools: list[dict[str, Any]],
) -> list[dict[str, Any]]:
  """Returns `tools` with `KNOWLEDGE_TOOLS` and `AUDIT_TOOLS` appended once."""
  combined = _with_knowledge_tools(tools)
  existing = {spec.get("function", {}).get("name", "") for spec in combined}
  extras = [
      spec
      for spec in audit_tools.AUDIT_TOOLS
      if spec["function"]["name"] not in existing
  ]
  return combined + extras


def _filter_tools(
    all_tools: list[dict[str, Any]], *, read_only: bool
) -> list[dict[str, Any]]:
  """Returns either full tools or a read-only subset using canonical policy."""
  if not read_only:
    return list(all_tools)
  return [
      spec
      for spec in all_tools
      if _is_tool_permitted(
          spec.get("function", {}).get("name", ""), read_only=True
      )
  ]


class _PhaseSessionProxy:
  """Phase-scoped view of `taskbridge.Session`.

  Ensures inherited `engine.Agent` methods (`bash`, `complete`, `stream`,
  `compact`, `finish`) all read the active phase's remaining budget from
  `agent._phase_left()` instead of the full session deadline, and isolates
  `final_message` during non-delivery phases (RECON / AUDITOR) so cutoffs never
  overwrite the Engineer's delivery summary.
  """

  def __init__(
      self, raw_session: taskbridge.Session, agent: PhaseAgent
  ) -> None:
    self._raw = raw_session
    self._agent = agent
    self._local_final_message = ""

  def time_left(self) -> float | None:
    return self._agent._phase_left()

  @property
  def final_message(self) -> str:
    if self._agent._update_final_message:
      return self._raw.final_message
    return self._local_final_message

  @final_message.setter
  def final_message(self, value: str) -> None:
    if self._agent._update_final_message:
      self._raw.final_message = value
    else:
      self._local_final_message = value

  def __getattr__(self, name: str) -> Any:
    return getattr(self._raw, name)


class PhaseAgent(engine.Agent):
  """Subclass of `engine.Agent` with phase budgets, turn caps, and effort levels."""

  def __init__(
      self,
      session: taskbridge.Session,
      *,
      role_name: str,
      read_only: bool,
      shared_mcp: dict[str, tuple[Any, dict[str, Any]]],
      shared_tools: list[dict[str, Any]],
      mcp_note: str,
      deadline_epoch: float | None,
      reasoning_effort: Any = _UNSET,
      caps: engine.EndpointCaps | None = None,
  ) -> None:
    self._raw_session = session
    self.role_name = role_name
    self.read_only = read_only
    self.deadline_epoch = deadline_epoch
    self._update_final_message = False
    self._last_phase_tool_turns = 0
    self._last_phase_clean_finish = False
    self._last_phase_mutated = False
    super().__init__(_PhaseSessionProxy(session, self), caps=caps)
    if reasoning_effort is not _UNSET:
      self.set_effort(reasoning_effort)
    self.mcp = shared_mcp
    self.tools = _filter_tools(
        _with_local_tools(shared_tools), read_only=read_only
    )
    self.mcp_note = mcp_note

  @property
  def _effort_dropped(self) -> bool:
    return self.caps.effort_dropped

  @_effort_dropped.setter
  def _effort_dropped(self, value: bool) -> None:
    self.caps.effort_dropped = bool(value)

  def set_effort(self, level: str | None) -> None:
    """Sets reasoning effort unless the endpoint previously rejected it."""
    if self._effort_dropped:
      self.effort = {}
      return
    cleaned = level.strip() if isinstance(level, str) else ""
    self.effort = {"reasoning_effort": cleaned} if cleaned else {}

  def drop_effort(self, error: str) -> bool:
    """Latches `_effort_dropped` once the endpoint refuses `reasoning_effort`."""
    dropped = super().drop_effort(error)
    if dropped:
      self._effort_dropped = True
    return dropped

  def _phase_left(self) -> float | None:
    """Returns remaining seconds in the current phase, reserving done buffer."""
    raw_sess = self._raw_session.time_left()
    sess_left = None if raw_sess is None else max(0.0, raw_sess - DONE_RESERVE_SEC)
    phase_left = (
        None
        if self.deadline_epoch is None
        else max(0.0, self.deadline_epoch - time.monotonic())
    )
    if sess_left is None:
      return phase_left
    if phase_left is None:
      return sess_left
    return min(sess_left, phase_left)

  def find_mcp(self, query: str) -> str:
    """Filters MCP catalog search through the same read-only permission registry."""
    if not self.read_only:
      return super().find_mcp(query)
    orig_mcp = self.mcp
    try:
      self.mcp = {
          k: v
          for k, v in orig_mcp.items()
          if _is_tool_permitted(k, read_only=True)
      }
      return super().find_mcp(query)
    finally:
      self.mcp = orig_mcp

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Runs bash with bytecode writes disabled during read-only phases."""
    if self.read_only:
      command = f"PYTHONDONTWRITEBYTECODE=1 {command}"
    return await super().bash(command, timeout_sec=timeout_sec)

  def _run_knowledge_tool(self, name: str, args: dict[str, Any]) -> str:
    """Executes one local read-only knowledge tool inside the serve container."""
    try:
      if name == "list_knowledge":
        return knowledge_loader.list_knowledge()
      if name == "read_knowledge":
        topic = args.get("topic")
        if not isinstance(topic, str) or not topic.strip():
          return "error: read_knowledge requires a non-empty 'topic' string."
        query = args.get("query")
        if query is not None and not isinstance(query, str):
          query = str(query)
        max_chars = args.get("max_chars", knowledge_loader.DEFAULT_MAX_CHARS)
        return knowledge_loader.read_knowledge(
            topic=topic, query=query, max_chars=max_chars
        )
      if name == "search_knowledge":
        query = args.get("query")
        if not isinstance(query, str) or not query.strip():
          return "error: search_knowledge requires a non-empty 'query' string."
        max_results = args.get(
            "max_results", knowledge_loader.DEFAULT_MAX_RESULTS
        )
        return knowledge_loader.search_knowledge(
            query=query, max_results=max_results
        )
      return f"error: unknown knowledge tool {name!r}"
    except (TypeError, ValueError, OSError) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    if self.read_only:
      if not _is_tool_permitted(name, read_only=True):
        return (
            f"error: tool {name!r} is disabled (blocked / not permitted) in"
            f" {self.role_name} (read-only) phase."
        )
      if name == "inspect_ifc_3d" and args.get("generator_script") is not None:
        return (
            "error: generator_script execution is blocked in read-only"
            f" {self.role_name} mode; audit the delivered ifc_path directly."
        )
      if name == "mcp_call":
        target = str(args.get("tool", ""))
        if not _is_tool_permitted(target, read_only=True):
          return (
              f"error: MCP tool {target!r} is disabled (blocked / not"
              f" permitted) in {self.role_name} (read-only) phase."
          )
    if name in KNOWLEDGE_TOOL_NAMES:
      await self.session.log(f"{name} {json.dumps(args)[:400]}")
      return engine.clip(self._run_knowledge_tool(name, args))
    if name in AUDIT_TOOL_NAMES:
      await self.session.log(f"{name} {json.dumps(args)[:400]}")
      return engine.clip(await audit_tools.run_audit_tool(self, name, args))
    if not self.read_only and name in ("write_file", "edit_file", "bash"):
      self._last_phase_mutated = True
    return await super().run_tool(name, args)

  async def finish(self, why: str) -> str:
    """Prompts the model to wrap up the current phase without tool calls.

    Always leaves `self.messages` ending on a clean tool-free `assistant` turn.
    """
    if self._update_final_message:
      wrap_prompt = (
          f"{why} Stop working now and answer with your final summary: what"
          " you delivered, where, and the key results."
      )
    elif self.role_name.startswith("AUDITOR"):
      wrap_prompt = (
          f"{why} Stop calling tools now and output your structured audit"
          " report ending with `VERDICT: PASS` (only if all checked deliverables"
          " hold) or `VERDICT: FIX` followed by numbered concrete FIX ITEMS."
      )
    else:
      wrap_prompt = (
          f"{why} Stop calling tools now and output your structured"
          " Engineering Execution Brief based on what you observed."
      )
    self._append_user_message(wrap_prompt)
    left = self.session.time_left()
    reserve = (
        0
        if left is None
        else left - max(5, taskbridge.time_share(left, 30))
    )
    reply: engine.Reply | None = None
    try:
      reply = await self.complete(tool_choice="none", reserve=reserve, head="")
      text = engine.visible(reply.text)
    except (engine.CutOff, engine.openai.OpenAIError, engine.OutOfTime):
      text = ""
    # Forced timeout/turn-limit wrap-up for AUDITOR never auto-certifies PASS (#4).
    clean_wrap = bool(
        reply is not None
        and reply.finish == "stop"
        and not reply.calls
        and bool(text.strip())
        and not self.role_name.startswith("AUDITOR")
    )
    self._last_phase_clean_finish = clean_wrap
    out = text if clean_wrap else (text or self.session.final_message)
    if self.messages and self.messages[-1].get("role") == "user":
      # Never append dangling tool_calls returned contrary to tool_choice=none (M5).
      self.messages.append({
          "role": "assistant",
          "content": (
              text
              if text
              else (
                  out
                  or "(phase time limit reached; partial deliverables saved on"
                  " disk)"
              )
          ),
      })
    return out

  async def run_phase(
      self,
      system_prompt: str,
      user_prompt: str,
      *,
      continue_existing: bool = False,
      update_final_message: bool = False,
      max_turns: int | None = None,
  ) -> str:
    """Runs or continues a tool-calling loop until completion, time, or turn budget."""
    self._update_final_message = update_final_message
    self._last_phase_tool_turns = 0
    self._last_phase_clean_finish = False
    self._last_phase_mutated = False
    # Always clear non-delivery phase verdict state at the start of EVERY round,
    # including reused Auditor rounds, so stale PASS text can never leak (C3).
    if not update_final_message:
      self.session.final_message = ""

    left = self._phase_left()
    self.finish_margin = (
        engine.FINISH_MARGIN_SEC
        if left is None
        else min(engine.FINISH_MARGIN_SEC, max(left, 0.0) / 4)
    )
    if not continue_existing:
      self.messages = [
          {"role": "system", "content": system_prompt},
          {"role": "user", "content": user_prompt},
      ]
      self.prompt_tokens = self.estimate_prompt_tokens()
    else:
      self._append_user_message(user_prompt)
      self.prompt_tokens = self.estimate_prompt_tokens()

    budget_label = (
        f"{int(left // 60)} min" if left is not None else "unlimited"
    )
    effort_label = self.effort.get("reasoning_effort") or "none"
    turns_label = str(max_turns) if max_turns is not None else "unlimited"
    await self.session.log(
        f"phase[{self.role_name}]: starting (budget ~{budget_label},"
        f" effort={effort_label}, max_turns={turns_label},"
        f" reuse={continue_existing})"
    )

    nudges, head, tool_turns, continuations = 0, "", 0, 0
    while True:
      left = self._phase_left()
      if left is not None and left <= self.finish_margin:
        out = await self.finish(
            f"Time for the {self.role_name} phase is up."
        )
        if update_final_message and out:
          self._raw_session.final_message = out
        return out
      if max_turns is not None and tool_turns >= max_turns:
        out = await self.finish(
            f"Turn budget ({max_turns}) for the {self.role_name} phase"
            " reached."
        )
        if update_final_message and out:
          self._raw_session.final_message = out
        return out
      try:
        reply = await self.complete(head=head)
      except engine.OutOfTime:
        out = await self.finish(
            f"Time is up for {self.role_name}, and the model is not answering."
        )
        if update_final_message and out:
          self._raw_session.final_message = out
        return out
      except engine.CutOff:
        out = await self.finish(f"Time is up for {self.role_name}.")
        if update_final_message and out:
          self._raw_session.final_message = out
        return out

      # Reject truncated or content-filtered tool-call batches (H9).
      if reply.calls and reply.finish in ("length", "content_filter"):
        if reply.text:
          self.messages.append({"role": "assistant", "content": reply.text})
        self._append_user_message(
            f"Your previous tool-call turn was stopped early (finish={reply.finish})"
            " and was NOT executed. Re-emit smaller, complete tool calls."
        )
        if (
            max(self.prompt_tokens, self.estimate_prompt_tokens())
            > self.compact_at()
        ):
          await self.compact()
        continue

      arguments = [engine.parse_arguments(c) for c in reply.calls.values()]
      if reply.text or reply.calls:
        self.messages.append(reply.message())
      text = engine.visible(head + reply.text)
      # Only record final_message for non-delivery phases on tool-free turns so
      # mid-tool prose mentioning PASS can never be returned as a verdict (C3).
      if text and (update_final_message or not reply.calls):
        self.session.final_message = text

      if not reply.calls:
        if engine.visible(reply.text) and reply.finish == "length" and continuations < 6:
          nudges, head, continuations = 0, head + reply.text, continuations + 1
          self._append_user_message(
              f"Your reply was cut off at the {self.max_output}-token output"
              " limit. Continue where it stopped, and put long content in"
              " files rather than in a reply."
          )
          if (
              max(self.prompt_tokens, self.estimate_prompt_tokens())
              > self.compact_at()
          ):
            await self.compact()
          continue
        if engine.visible(reply.text) or nudges >= 2:
          # Require non-empty final turn text (not stale head from cut turn) for clean finish (#4).
          self._last_phase_clean_finish = bool(
              reply.finish == "stop" and bool(engine.visible(reply.text).strip())
          )
          return text or self.session.final_message
        nudges += 1
        self._append_user_message(
            f"Continue the {self.role_name} phase; when done, reply with your"
            " final output without calling a tool."
        )
        continue

      nudges, head, continuations = 0, "", 0
      tool_turns += 1
      self._last_phase_tool_turns = tool_turns
      for call, args in zip(reply.calls.values(), arguments):
        left_now = self._phase_left()
        if left_now is not None and left_now <= self.finish_margin:
          result = (
              f"skipped: {self.role_name} phase deadline reached before"
              " executing this tool call."
          )
        elif isinstance(args, dict):
          tool_budget = None if left_now is None else max(5.0, left_now - self.finish_margin)
          try:
            result = await asyncio.wait_for(
                self.run_tool(call["name"], args), timeout=tool_budget
            )
          except (taskbridge.Cancelled, asyncio.CancelledError):
            raise
          except asyncio.TimeoutError:
            result = (
                f"error: tool {call['name']!r} timed out against remaining"
                f" {self.role_name} phase budget."
            )
          except Exception as exc:  # pylint: disable=broad-exception-caught
            result = f"error: unexpected tool failure ({type(exc).__name__}: {exc})"
        else:
          result = args
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      left = self._phase_left()
      if left is not None:
        engine._append_text(
            self.messages[-1],
            f"\n[{self.role_name}: {int(left // 60)} min left in phase]",
        )
      if max_turns is not None:
        remaining_turns = max_turns - tool_turns
        if 0 < remaining_turns <= TURN_WARN_REMAINING:
          engine._append_text(
              self.messages[-1],
              f"\n[{self.role_name}: {remaining_turns} tool turn(s) remaining"
              " in phase — finalize your outputs and conclude cleanly soon]",
          )
      self._flush_pending_images()
      if (
          max(self.prompt_tokens, self.estimate_prompt_tokens())
          > self.compact_at()
      ):
        await self.compact()


def _cooldown_sec(
    rem: float | None,
    cap: float = 60.0,
    caps: engine.EndpointCaps | None = None,
) -> float:
  base = cap if rem is None else max(5.0, min(cap, rem * 0.1))
  if caps is not None:
    floor_wait = caps.retry_not_before - time.monotonic()
    if floor_wait > base:
      return round(floor_wait, 2)
  return base


async def _snapshot_workspace_dir(
    session: taskbridge.Session, snap_dir: str
) -> bool:
  """Takes an isolated pre-edit snapshot (full workdir <=120MB, else output/) with manifest."""
  wd = session.workdir or "/app"
  cmd = (
      "PYTHONDONTWRITEBYTECODE=1 python3 -c \"import json,os,shutil,sys;"
      f"wd={wd!r};dst={snap_dir!r};"
      "shutil.rmtree(dst,ignore_errors=True);"
      "fdir=os.path.join(dst,'files');os.makedirs(fdir,exist_ok=True);os.chmod(dst,0o700);"
      "excl={'.git','__pycache__','artifacts'}\n"
      "def collect(base,cap):\n"
      " items=[]; tot=0\n"
      " for dp,dns,fns in os.walk(base):\n"
      "  dns[:]=[d for d in sorted(dns) if d not in excl]\n"
      "  for f in sorted(fns):\n"
      "   p=os.path.join(dp,f)\n"
      "   if os.path.islink(p): continue\n"
      "   try: sz=os.path.getsize(p)\n"
      "   except OSError: continue\n"
      "   tot+=sz\n"
      "   if tot>cap: return None\n"
      "   items.append((p,os.path.relpath(p,base)))\n"
      " return items\n"
      "target=wd; items=collect(wd,120_000_000)\n"
      "if items is None:\n"
      " outd=os.path.join(wd,'output')\n"
      " if os.path.isdir(outd): target=outd; items=collect(outd,120_000_000)\n"
      "if items is None: sys.exit(2)\n"
      "rels=[]\n"
      "for p,rel in items:\n"
      " tp=os.path.join(fdir,rel); os.makedirs(os.path.dirname(tp),exist_ok=True); shutil.copy2(p,tp); rels.append(rel)\n"
      "open(os.path.join(dst,'manifest.json'),'w').write(json.dumps({'target':target,'rels':rels}))\""
  )
  try:
    res = await asyncio.wait_for(session.exec(cmd, 25), timeout=30.0)
    return res.get("exit_code") == 0
  except Exception:  # pylint: disable=broad-exception-caught
    return False


async def _restore_workspace_dir(
    session: taskbridge.Session, snap_dir: str
) -> bool:
  """Restores exact snapshot state (deleting stray new files created after snapshot)."""
  cmd = (
      "PYTHONDONTWRITEBYTECODE=1 python3 -c \"import json,os,shutil,sys;"
      f"src={snap_dir!r};mp=os.path.join(src,'manifest.json')\n"
      "if not os.path.isfile(mp): sys.exit(1)\n"
      "m=json.loads(open(mp).read()); target=m['target']; keep=set(m['rels']); fdir=os.path.join(src,'files')\n"
      "excl={'.git','__pycache__','artifacts'}\n"
      "for dp,dns,fns in os.walk(target,topdown=False):\n"
      " dns[:]=[d for d in dns if d not in excl]\n"
      " rel_dp=os.path.relpath(dp,target)\n"
      " if any(pt in excl for pt in rel_dp.split(os.sep)): continue\n"
      " for f in fns:\n"
      "  p=os.path.join(dp,f); rel=os.path.relpath(p,target)\n"
      "  if rel not in keep:\n"
      "   try: os.unlink(p)\n"
      "   except OSError: pass\n"
      "for rel in keep:\n"
      " sp=os.path.join(fdir,rel); dp=os.path.join(target,rel)\n"
      " if os.path.isfile(sp): os.makedirs(os.path.dirname(dp),exist_ok=True); shutil.copy2(sp,dp)\n"
      "shutil.rmtree(src,ignore_errors=True)\""
  )
  try:
    res = await asyncio.wait_for(session.exec(cmd, 25), timeout=30.0)
    return res.get("exit_code") == 0
  except Exception:  # pylint: disable=broad-exception-caught
    return False


async def _cleanup_snapshot_dir(
    session: taskbridge.Session, snap_dir: str
) -> None:
  try:
    await asyncio.wait_for(session.exec(f"rm -rf -- {snap_dir}", 5), timeout=10.0)
  except Exception:  # pylint: disable=broad-exception-caught
    pass


async def _workspace_digest(session: taskbridge.Session) -> str:
  """Lightweight mtime+size digest of workdir to detect accidental Auditor writes (#1)."""
  wd = session.workdir or "/app"
  cmd = (
      "PYTHONDONTWRITEBYTECODE=1 python3 -c \"import hashlib,os;"
      f"wd={wd!r};h=hashlib.sha256()\n"
      "for dp,dns,fns in os.walk(wd):\n"
      " dns[:]=sorted(d for d in dns if d not in ('.git','__pycache__','artifacts'))\n"
      " for f in sorted(fns):\n"
      "  p=os.path.join(dp,f)\n"
      "  try: st=os.stat(p); h.update(f'{os.path.relpath(p,wd)}:{st.st_size}:{st.st_mtime_ns}\\n'.encode())\n"
      "  except OSError: pass\n"
      "print(h.hexdigest())\""
  )
  try:
    res = await asyncio.wait_for(session.exec(cmd, 15), timeout=20.0)
    return (res.get("output") or "").strip().splitlines()[-1] if res.get("exit_code") == 0 else ""
  except Exception:  # pylint: disable=broad-exception-caught
    return ""


def _step_down_effort(level: str) -> str:
  return "medium" if level.lower() == "high" else level


async def solve(session: taskbridge.Session) -> str:
  """Runs the V3.0 4-phase engineering harness on a PLE task session."""
  engine.SUMMARY_PROMPT = prompts.SUMMARY_PROMPT
  total_left = session.time_left()
  print(
      f"huylong-eng-harness: workdir={session.workdir}, model={engine.MODEL},"
      f" mcp={len(session.mcp_servers)}, budget={total_left}s,"
      f" recon_effort={RECON_EFFORT or 'none'},"
      f" engineer_effort={ENGINEER_EFFORT or 'none'},"
      f" audit_effort={AUDIT_EFFORT or 'none'},"
      f" max_audit_rounds={MAX_AUDIT_ROUNDS}",
      file=sys.stderr,
  )

  # Shared bootstrap for BOTH short smoke tasks and full 4-phase tasks (M9, bounded timeout #6).
  caps = engine.EndpointCaps()
  bootstrap = engine.Agent(session, caps=caps)
  bootstrap.tools = _with_local_tools(bootstrap.tools)
  mcp_to = 90.0 if total_left is None else max(15.0, min(90.0, total_left * 0.25))
  try:
    mcp_note = await asyncio.wait_for(bootstrap.connect_mcp(), timeout=mcp_to)
  except asyncio.TimeoutError:
    await session.log(
        f"bootstrap: connect_mcp timed out after {mcp_to:.0f}s; continuing with"
        f" {len(bootstrap.mcp)} connected MCP tool(s)"
    )
    mcp_note = ""
  shared_mcp = bootstrap.mcp
  shared_tools = bootstrap.tools

  # Fast single-phase mode for short smoke/MCP/cancel checks using shared stack
  if total_left is not None and total_left <= SHORT_TASK_SEC:
    fast = PhaseAgent(
        session,
        role_name="ENGINEER-FAST",
        read_only=False,
        shared_mcp=shared_mcp,
        shared_tools=shared_tools,
        mcp_note=mcp_note,
        deadline_epoch=None,
        reasoning_effort=ENGINEER_EFFORT,
        caps=caps,
    )
    return await fast.run_phase(
        engine.SYSTEM.format(
            workdir=session.workdir,
            mcp=mcp_note,
            minutes=max(1, int(total_left / 60)),
        ),
        session.instruction,
        update_final_message=True,
    )

  now = time.monotonic()
  total_sec = total_left if total_left is not None else 21600.0
  session_end = None if total_left is None else now + max(0.0, total_left - DONE_RESERVE_SEC)
  recon_deadline = now + max(MIN_PHASE_SEC, total_sec * PLAN_TIME_SHARE)
  audit_reserve = max(MIN_PHASE_SEC * 2, total_sec * AUDIT_TIME_SHARE)
  engineer_deadline = now + max(MIN_PHASE_SEC, total_sec - audit_reserve)

  # Phase 1: Read-only Reconnaissance & Specification Brief
  recon = PhaseAgent(
      session,
      role_name="RECON",
      read_only=True,
      shared_mcp=shared_mcp,
      shared_tools=shared_tools,
      mcp_note=mcp_note,
      deadline_epoch=recon_deadline,
      reasoning_effort=RECON_EFFORT,
      caps=caps,
  )
  try:
    brief = await recon.run_phase(
        prompts.RECON_SYSTEM.format(workdir=session.workdir, mcp=mcp_note),
        session.instruction,
        update_final_message=False,
        max_turns=RECON_MAX_TURNS,
    )
  except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc:
    await session.log(
        f"phase[RECON]: degraded ({type(exc).__name__}: {str(exc)[:200]});"
        " proceeding directly to ENGINEER"
    )
    brief = ""
  finally:
    # Free RECON history & image payloads from 4 GB container RAM (M8).
    recon.messages.clear()
    recon._pending_images.clear()

  if not brief or not brief.strip():
    brief = (
        "(Phase 1 RECON did not return a brief; perform full workspace"
        " reconnaissance directly via scan_corpus_obligations and view_image.)"
    )

  # Prevent Engineer starvation on small (>600s) task budgets
  post_recon = time.monotonic()
  if engineer_deadline < post_recon + MIN_PHASE_SEC:
    engineer_deadline = post_recon + MIN_PHASE_SEC
  if session_end is not None:
    engineer_deadline = min(engineer_deadline, session_end - MIN_PHASE_SEC)

  # Phase 2 & 3: Lead Engineer + Optimizer (full tools)
  eng_left_min = max(1, int((engineer_deadline - time.monotonic()) // 60))
  engineer = PhaseAgent(
      session,
      role_name="ENGINEER",
      read_only=False,
      shared_mcp=shared_mcp,
      shared_tools=shared_tools,
      mcp_note=mcp_note,
      deadline_epoch=engineer_deadline,
      reasoning_effort=ENGINEER_EFFORT,
      caps=caps,
  )
  engineer_prompt = (
      f"## Original Task Instruction\n{session.instruction}\n\n"
      f"## Phase 1 Engineering Execution Brief\n{brief}\n\n"
      "Execute the task now: compute with Python scripts in /tmp/work/, verify"
      " all hard safety and forensic constraints programmatically using"
      " inspect_xlsx_live / inspect_ifc_3d / scan_corpus_obligations /"
      " view_image as applicable, write compliant deliverables early, optimize"
      " any design objective without breaking hard invariants, and reply with a"
      " clear summary of every deliverable and key result."
  )
  summary = ""
  try:
    summary = await engineer.run_phase(
        prompts.ENGINEER_SYSTEM.format(
            workdir=session.workdir, mcp=mcp_note, minutes=eng_left_min
        ),
        engineer_prompt,
        update_final_message=True,
        max_turns=ENGINEER_MAX_TURNS,
    )
  except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc:
    rem_eng = engineer._phase_left()
    wait_eng = _cooldown_sec(rem_eng, cap=90.0, caps=caps)
    if (
        engine.is_transient_error(exc)
        and (rem_eng is None or rem_eng - wait_eng >= MIN_PHASE_SEC)
    ):
      await session.log(
          f"phase[ENGINEER]: transient error ({type(exc).__name__}); cooling"
          f" down {wait_eng:.0f}s and retrying once"
      )
      await asyncio.sleep(wait_eng)
      engineer.set_effort(_step_down_effort(ENGINEER_EFFORT))
      try:
        summary = await engineer.run_phase(
            "",
            "Resume from your saved progress on disk, complete any remaining"
            " deliverables and assertions, and return your final summary.",
            continue_existing=True,
            update_final_message=True,
            max_turns=max(20, ENGINEER_MAX_TURNS - engineer._last_phase_tool_turns),
        )
      except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc2:
        if engineer._last_phase_tool_turns > 0 or session.final_message:
          await session.log(
              f"phase[ENGINEER]: degraded after retry ({type(exc2).__name__});"
              " preserving saved deliverables"
          )
          summary = session.final_message or summary
        else:
          raise
    elif engineer._last_phase_tool_turns > 0 or session.final_message:
      await session.log(
          f"phase[ENGINEER]: degraded ({type(exc).__name__}); preserving saved"
          " deliverables"
      )
      summary = session.final_message or summary
    else:
      raise

  # Phase 4: Independent Safety & Forensic Quality Audit + Fix Loop
  # Round 1 ALWAYS starts fresh (zero confirmation bias against Engineer).
  # Rounds 2..MAX_AUDIT_ROUNDS reuse the independent Auditor's own session
  # to keep prefix tokens cached unless prompt tokens exceed cap.
  # Every ENGINEER-FIX snapshots the workspace first; if the fix degrades or
  # subsequent verification cannot confirm the edited state, rollback restores
  # the last verified snapshot cleanly (#1, #2).
  auditor: PhaseAgent | None = None
  pending_fix_snap: str | None = None
  pending_prev_summary: str = ""

  async def _rollback_pending_fix(reason: str) -> None:
    nonlocal pending_fix_snap, summary
    if pending_fix_snap:
      restored = await _restore_workspace_dir(session, pending_fix_snap)
      await session.log(
          f"phase[ROLLBACK]: {reason}; snapshot_restored={restored}"
      )
      pending_fix_snap = None
      if pending_prev_summary:
        summary = pending_prev_summary
        session.final_message = summary

  for round_idx in range(1, MAX_AUDIT_ROUNDS + 1):
    rem = session.time_left()
    if rem is not None and rem < MIN_PHASE_SEC * 2:
      await session.log(
          f"phase[AUDITOR]: skipped round {round_idx} (remaining {rem:.0f}s)"
      )
      await _rollback_pending_fix(
          f"round {round_idx} verification skipped due to low remaining budget"
      )
      break

    audit_slice = (
        None if rem is None else time.monotonic() + min(rem * 0.45, 1800.0)
    )
    reuse_auditor = (
        auditor is not None
        and round_idx > 1
        and auditor.prompt_tokens <= AUDITOR_REUSE_MAX_TOKENS
    )
    fresh_audit_prompt = (
        f"## Original Task Instruction\n{session.instruction}\n\n"
        f"## Phase 1 Execution Brief\n{brief}\n\n"
        f"## Lead Engineer Delivery Summary (Round {round_idx})\n{summary}\n\n"
        "Independently audit every deliverable directly against raw source"
        " files on disk now (a polished summary or passing arithmetic is NOT"
        " sufficient without running applicable deterministic tools and"
        " adversarial probes). End with `VERDICT: PASS` only if all checked"
        " deliverables hold, or `VERDICT: FIX` followed by numbered concrete"
        " FIX ITEMS."
    )
    if reuse_auditor and auditor is not None:
      auditor.role_name = f"AUDITOR-{round_idx}"
      auditor.deadline_epoch = audit_slice
      auditor.set_effort(AUDIT_EFFORT)
      audit_prompt = (
          f"## Updated Lead Engineer Delivery Summary (Round {round_idx})\n"
          f"{summary}\n\n"
          "Re-verify every prior fix item directly on disk (re-running"
          " inspect_xlsx_live / inspect_ifc_3d / scan_corpus_obligations /"
          " view_image as applicable) and confirm no regressions were"
          " introduced. End with `VERDICT: PASS` if all deliverables hold, or"
          " `VERDICT: FIX` followed by any remaining concrete FIX ITEMS."
      )
      audit_sys = ""
    else:
      auditor = PhaseAgent(
          session,
          role_name=f"AUDITOR-{round_idx}",
          read_only=True,
          shared_mcp=shared_mcp,
          shared_tools=shared_tools,
          mcp_note=mcp_note,
          deadline_epoch=audit_slice,
          reasoning_effort=AUDIT_EFFORT,
          caps=caps,
      )
      audit_prompt = fresh_audit_prompt
      audit_sys = prompts.AUDITOR_SYSTEM.format(
          workdir=session.workdir, mcp=mcp_note
      )

    audit_max_turns = (
        min(AUDITOR_MAX_TURNS, 30) if round_idx == MAX_AUDIT_ROUNDS else AUDITOR_MAX_TURNS
    )
    audit_snap = f"/tmp/_hl_aud_snap_r{round_idx}"
    have_aud_snap = await _snapshot_workspace_dir(session, audit_snap)
    pre_audit_digest = await _workspace_digest(session)
    verdict = ""
    audit_degraded = False
    try:
      verdict = await auditor.run_phase(
          audit_sys,
          audit_prompt,
          continue_existing=reuse_auditor,
          update_final_message=False,
          max_turns=audit_max_turns,
      )
    except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc:
      rem_a = None if audit_slice is None else max(0.0, audit_slice - time.monotonic())
      wait = _cooldown_sec(rem_a, cap=60.0, caps=caps)
      if (
          engine.is_transient_error(exc)
          and (rem_a is None or rem_a - wait >= MIN_PHASE_SEC)
      ):
        await session.log(
            f"phase[AUDITOR-{round_idx}]: transient error ({type(exc).__name__});"
            f" cooling down {wait:.0f}s and retrying fresh within phase deadline"
        )
        await asyncio.sleep(wait)
        auditor = PhaseAgent(
            session,
            role_name=f"AUDITOR-{round_idx}",
            read_only=True,
            shared_mcp=shared_mcp,
            shared_tools=shared_tools,
            mcp_note=mcp_note,
            deadline_epoch=audit_slice,
            reasoning_effort=_step_down_effort(AUDIT_EFFORT),
            caps=caps,
        )
        try:
          verdict = await auditor.run_phase(
              prompts.AUDITOR_SYSTEM.format(
                  workdir=session.workdir, mcp=mcp_note
              ),
              fresh_audit_prompt,
              continue_existing=False,
              update_final_message=False,
              max_turns=audit_max_turns,
          )
        except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc2:
          await session.log(
              f"phase[AUDITOR-{round_idx}]: degraded after retry"
              f" ({type(exc2).__name__}); preserving verified deliverables"
          )
          audit_degraded = True
      else:
        await session.log(
            f"phase[AUDITOR-{round_idx}]: degraded ({type(exc).__name__});"
            " preserving verified deliverables"
        )
        audit_degraded = True
    post_audit_digest = await _workspace_digest(session)
    auditor_mutated = bool(
        pre_audit_digest and post_audit_digest and pre_audit_digest != post_audit_digest
    )
    if auditor_mutated:
      restored_aud = have_aud_snap and await _restore_workspace_dir(session, audit_snap)
      await session.log(
          f"phase[AUDITOR-{round_idx}]: WARNING [AUDITOR-MUTATION-DETECTED]"
          f" workspace digest changed during read-only audit; restored={restored_aud}"
      )
    elif have_aud_snap:
      await _cleanup_snapshot_dir(session, audit_snap)

    if audit_degraded:
      await _rollback_pending_fix(
          f"AUDITOR-{round_idx} degraded before verifying prior fix"
      )
      break

    verdict_obj = _parse_audit_verdict(
        verdict,
        completed=auditor._last_phase_clean_finish and not auditor_mutated,
        round_num=round_idx,
    )
    await session.log(
        f"phase[AUDITOR-{round_idx}]: status={verdict_obj.status}"
        f" completed={verdict_obj.completed} crits={len(verdict_obj.critical_tags)}"
        f" preview={verdict[:300]}"
    )

    if verdict_obj.status == "INCONCLUSIVE":
      await session.log(
          f"phase[AUDITOR-{round_idx}]: inconclusive/incomplete verdict;"
          " skipping blind fix to protect verified deliverables"
      )
      await _rollback_pending_fix(
          f"AUDITOR-{round_idx} returned INCONCLUSIVE on prior fix"
      )
      break

    # Current disk state has now been independently audited (PASS or concrete FIX).
    if pending_fix_snap:
      await _cleanup_snapshot_dir(session, pending_fix_snap)
      pending_fix_snap = None

    if verdict_obj.status == "PASS":
      await session.log(f"phase[AUDITOR-{round_idx}]: PASSED")
      break

    # Final verification round only triggers an emergency fix for explicit
    # critical blockers AND only if enough budget remains to re-verify (H11).
    rem_after = session.time_left()
    if round_idx == MAX_AUDIT_ROUNDS and not verdict_obj.critical_tags:
      await session.log(
          f"phase[AUDITOR-{round_idx}]: residual non-critical items only;"
          " concluding cleanly without unverified final edit"
      )
      break

    fix_budget = _compute_fix_budget(
        rem_after, round_idx, MAX_AUDIT_ROUNDS, MIN_PHASE_SEC
    )
    if fix_budget is not None and fix_budget <= 0:
      await session.log(
          f"phase[AUDITOR-{round_idx}]: remaining time ({rem_after:.0f}s)"
          " insufficient for both fix and mandatory re-verification; stopping cleanly"
      )
      break

    fix_deadline = (
        None if fix_budget is None else time.monotonic() + fix_budget
    )
    engineer.role_name = f"ENGINEER-FIX-{round_idx}"
    engineer.deadline_epoch = fix_deadline
    engineer.set_effort(AUDIT_EFFORT)
    fix_prompt = (
        f"An Independent Engineering Auditor inspected your deliverables on"
        f" disk and found the following gaps (Round {round_idx}):\n\n"
        f"{verdict}\n\n"
        "Address every valid issue using code verification and the"
        " deterministic audit tools (inspect_xlsx_live / inspect_ifc_3d /"
        " scan_corpus_obligations / view_image), re-check all hard safety and"
        " forensic constraints, and return an updated concise delivery summary."
    )

    prev_summary = summary
    prev_msg_len = len(engineer.messages)
    fix_succeeded = False
    snap_dir = f"/tmp/_hl_prefix_snap_r{round_idx}"
    have_snap = await _snapshot_workspace_dir(session, snap_dir)
    if have_snap:
      pending_fix_snap = snap_dir
      pending_prev_summary = prev_summary or session.final_message
    try:
      updated = await engineer.run_phase(
          "",
          fix_prompt,
          continue_existing=True,
          update_final_message=True,
          max_turns=FIX_MAX_TURNS,
      )
      if updated and updated.strip():
        summary = updated
        fix_succeeded = True
    except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc:
      rem_f = None if fix_deadline is None else max(0.0, fix_deadline - time.monotonic())
      wait = _cooldown_sec(rem_f, cap=90.0, caps=caps)
      if (
          engine.is_transient_error(exc)
          and (rem_f is None or rem_f - wait >= MIN_PHASE_SEC)
      ):
        if engineer._last_phase_tool_turns == 0:
          del engineer.messages[prev_msg_len:]
        await session.log(
            f"phase[ENGINEER-FIX-{round_idx}]: transient error"
            f" ({type(exc).__name__}); cooling down {wait:.0f}s and retrying"
            " within original fix deadline"
        )
        await asyncio.sleep(wait)
        engineer.set_effort(_step_down_effort(AUDIT_EFFORT))
        try:
          updated = await engineer.run_phase(
              "",
              fix_prompt
              if engineer._last_phase_tool_turns == 0
              else "Continue resolving the remaining Round audit items and"
              " return an updated delivery summary.",
              continue_existing=True,
              update_final_message=True,
              max_turns=FIX_MAX_TURNS,
          )
          if updated and updated.strip():
            summary = updated
            fix_succeeded = True
        except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc2:
          await session.log(
              f"phase[ENGINEER-FIX-{round_idx}]: degraded after retry"
              f" ({type(exc2).__name__}); rolling back partial fix"
          )
          await _rollback_pending_fix(
              f"ENGINEER-FIX-{round_idx} failed after retry"
          )
          if not have_snap and engineer._last_phase_mutated:
            summary = (
                (prev_summary or session.final_message)
                + f"\n\n[Note: Round {round_idx} fix phase modified workspace"
                " files before a transient API interruption; verify final disk"
                " artifacts.]"
            )
            session.final_message = summary
          break
      else:
        await session.log(
            f"phase[ENGINEER-FIX-{round_idx}]: degraded ({type(exc).__name__});"
            " rolling back partial fix"
        )
        await _rollback_pending_fix(f"ENGINEER-FIX-{round_idx} failed")
        if not have_snap and engineer._last_phase_mutated:
          summary = (
              (prev_summary or session.final_message)
              + f"\n\n[Note: Round {round_idx} fix phase modified workspace"
              " files before an API error; verify final disk artifacts.]"
          )
          session.final_message = summary
        break

    if not fix_succeeded:
      await _rollback_pending_fix(
          f"ENGINEER-FIX-{round_idx} produced no delivery summary"
      )
      break

    # Mandatory fast post-fix verification + rollback if unverified/regressed (#2, H11).
    if round_idx == MAX_AUDIT_ROUNDS and fix_succeeded:
      rem_recheck = session.time_left()
      recheck_passed = False
      if rem_recheck is None or rem_recheck >= MIN_PHASE_SEC:
        auditor.role_name = f"AUDITOR-{round_idx}-RECHECK"
        auditor.deadline_epoch = (
            None
            if rem_recheck is None
            else time.monotonic() + min(rem_recheck - DONE_RESERVE_SEC, 600.0)
        )
        rc_pre_digest = await _workspace_digest(session)
        try:
          recheck_verdict = await auditor.run_phase(
              "",
              f"## Post-Emergency-Fix Delivery Summary\n{summary}\n\n"
              "Run deterministic re-verification on the modified deliverables"
              " to confirm the critical blocker is resolved with zero"
              " regressions. End with `VERDICT: PASS` or `VERDICT: FIX`.",
              continue_existing=True,
              update_final_message=False,
              max_turns=min(15, AUDITOR_MAX_TURNS),
          )
          rc_post_digest = await _workspace_digest(session)
          rc_mutated = bool(
              rc_pre_digest and rc_post_digest and rc_pre_digest != rc_post_digest
          )
          rc_obj = _parse_audit_verdict(
              recheck_verdict,
              completed=auditor._last_phase_clean_finish and not rc_mutated,
              round_num=round_idx,
          )
          recheck_passed = rc_obj.status == "PASS"
          await session.log(
              f"phase[AUDITOR-{round_idx}-RECHECK]: status={rc_obj.status}"
              f" mutated={rc_mutated} preview={recheck_verdict[:300]}"
          )
        except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as rc_exc:
          await session.log(
              f"phase[AUDITOR-{round_idx}-RECHECK]: degraded"
              f" ({type(rc_exc).__name__})"
          )
      if not recheck_passed:
        await _rollback_pending_fix(
            f"AUDITOR-{round_idx}-RECHECK did not confirm PASS"
        )
      elif pending_fix_snap:
        await _cleanup_snapshot_dir(session, pending_fix_snap)
        pending_fix_snap = None

  return summary or session.final_message or "(completed without summary)"


if __name__ == "__main__":
  taskbridge.run(solve)
