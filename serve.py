# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Huy Long 4-Phase Physical Engineering Agent Harness for Kaggle PLE.

Architecture:
  - Short tasks (<= 10 min, e.g. `kit check` smoke/MCP/cancel tests): single
    fast ENGINEER phase using `engine.Agent(session)` directly.
  - Full engineering tasks (6-hour budget):
      Phase 1 (RECON, read-only, RECON_EFFORT, ~10% time): inspects /app, MCP
        servers, and local bundled engineering knowledge, producing a
        Deliverables Manifest, Hard Constraints Register, and Optimization Plan.
      Phase 2+3 (ENGINEER & OPTIMIZER, full tools + local knowledge,
        ENGINEER_EFFORT, ~68% time): computes via Python scripts, satisfies
        100% of hard safety gates first, writes early compliant deliverables,
        then optimizes objectives.
      Phase 4 (INDEPENDENT AUDITOR, fresh context, read-only + local knowledge,
        AUDIT_EFFORT, ~22% time, up to MAX_AUDIT_ROUNDS fix loops at
        AUDIT_EFFORT): audits deliverables on disk against the prompt, checks
        formats/formulas/units/safety gates, and returns PASS or concrete FIX
        ITEMS routed back to the Engineer.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from typing import Any

import engine
import knowledge_loader
import prompts
import taskbridge

SHORT_TASK_SEC = int(os.environ.get("SHORT_TASK_SEC", "600"))
PLAN_TIME_SHARE = float(os.environ.get("PLAN_TIME_SHARE", "0.08"))
AUDIT_TIME_SHARE = float(os.environ.get("AUDIT_TIME_SHARE", "0.20"))
MAX_AUDIT_ROUNDS = int(os.environ.get("MAX_AUDIT_ROUNDS", "1"))
MIN_PHASE_SEC = int(os.environ.get("MIN_PHASE_SEC", "180"))
RECON_EFFORT = os.environ.get("RECON_EFFORT", "medium").strip()
ENGINEER_EFFORT = os.environ.get("ENGINEER_EFFORT", "high").strip()
AUDIT_EFFORT = os.environ.get("AUDIT_EFFORT", "high").strip()
RECON_MAX_TURNS = int(os.environ.get("RECON_MAX_TURNS", "25"))
ENGINEER_MAX_TURNS = int(os.environ.get("ENGINEER_MAX_TURNS", "240"))
AUDITOR_MAX_TURNS = int(os.environ.get("AUDITOR_MAX_TURNS", "45"))
FIX_MAX_TURNS = int(os.environ.get("FIX_MAX_TURNS", "60"))
TURN_WARN_REMAINING = 5
_UNSET = object()
PASS_RE = re.compile(
    r"^\s*[*_`\"']*PASS[*_`\"']*(?:[.!][*_`\"']*)?\s*$",
    re.I,
)
_PASS_FINAL_LINE_RE = re.compile(
    r"^\s*(?:[*_`\"'#>\-\s]*)(?:(?:final\s+|audit\s+)?verdict\s*[:\-]\s*)?"
    r"[*_`\"']*PASS[*_`\"']*(?:[.!][*_`\"']*)?\s*$",
    re.I,
)
_OPEN_DEFECT_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,4}\s*)?(?:FIX\s+ITEMS|VERDICT\s*:\s*FIX|REQUIRED\s+FIXES)"
    r"|\[(?:CRITICAL(?:-[A-Z0-9_-]+)?|MISSING-DELIVERABLE|HIGH)\]"
    r"|(?:^|\n)\s*(?:[-*]\s*|\d+[.)]\s+)(?:FIX\b|FAIL\b|CRITICAL\b|ERROR\b|MUST\s+FIX\b)"
    r"|\bstatus\s*[:=]\s*[\"']?OPEN\b",
    re.I,
)
_TRANSIENT_ERRORS = (
    engine.openai.OpenAIError,
    engine.StreamCut,
    engine.OutOfTime,
    engine.CutOff,
) + engine._TRANSPORT_ERRORS


def _step_down_effort(level: str) -> str:
  """Lowers reasoning effort by one notch for transient recovery."""
  order = ("max", "high", "medium", "low", "")
  cleaned = (level or "").strip().lower()
  if cleaned in order:
    idx = order.index(cleaned)
    return order[min(idx + 1, len(order) - 1)]
  return "low"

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

READ_ONLY_BUILTIN = {"bash", "read_file"} | KNOWLEDGE_TOOL_NAMES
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
    "open",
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
)
_LOWER_VERBS = "|".join(_MUTATING_VERBS)
_TITLE_VERBS = "|".join(v.capitalize() for v in _MUTATING_VERBS)
_UPPER_VERBS = "|".join(v.upper() for v in _MUTATING_VERBS)
MUTATING_MCP_HINT = re.compile(
    rf"(?<![A-Za-z0-9])(?:{_LOWER_VERBS})(?![a-z0-9])"
    rf"|(?:{_TITLE_VERBS})(?![a-z0-9])"
    rf"|(?<![A-Z])(?:{_UPPER_VERBS})(?![A-Z](?![a-z])|[a-z0-9])"
)


def _strip_code_fences(text: str) -> str:
  """Removes fenced code blocks so verdicts inside examples are ignored."""
  out: list[str] = []
  in_fence = False
  for line in text.splitlines():
    if re.match(r"^\s*```", line):
      in_fence = not in_fence
      continue
    if not in_fence:
      out.append(line)
  return "\n".join(out)


def _is_pass_verdict(text: str) -> bool:
  """Returns True for standalone PASS or clean audit summary ending in PASS."""
  if not isinstance(text, str) or not text.strip():
    return False
  if PASS_RE.fullmatch(text):
    return True
  plain = _strip_code_fences(text)
  if _OPEN_DEFECT_RE.search(plain):
    return False
  non_empty = [ln.strip() for ln in plain.splitlines() if ln.strip()]
  if not non_empty:
    return False
  return bool(_PASS_FINAL_LINE_RE.fullmatch(non_empty[-1]))


def _is_mutating_mcp_tool(name: str) -> bool:
  """Inspects only the tool part after `<server>__` for mutating verb tokens."""
  tool_part = name.split("__", 1)[-1]
  return bool(MUTATING_MCP_HINT.search(tool_part))


def _compute_fix_budget(
    rem_after: float | None,
    round_idx: int,
    max_rounds: int,
    min_phase_sec: int = MIN_PHASE_SEC,
) -> float | None:
  """Computes the time budget (seconds) for an ENGINEER-FIX round.

  When another AUDITOR round will follow (`round_idx < max_rounds`), reserves
  at least `2 * min_phase_sec` (plus a small 15 s safety buffer) so the next
  audit round still clears its `2 * MIN_PHASE_SEC` entry gate. On the final
  round, reserves `min_phase_sec` for wrap-up.
  """
  if rem_after is None:
    return None
  if round_idx < max_rounds:
    next_audit_reserve = max(
        min_phase_sec * 2 + 15.0, min(rem_after * 0.35, 1800.0)
    )
    if rem_after > next_audit_reserve:
      return rem_after - next_audit_reserve
  return max(float(min_phase_sec), rem_after - min_phase_sec)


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


def _filter_tools(
    all_tools: list[dict[str, Any]], *, read_only: bool
) -> list[dict[str, Any]]:
  """Returns either full tools or a read-only subset for RECON / AUDITOR."""
  if not read_only:
    return list(all_tools)
  filtered: list[dict[str, Any]] = []
  for spec in all_tools:
    fn_name = spec.get("function", {}).get("name", "")
    if fn_name in READ_ONLY_BUILTIN or fn_name == "mcp_find":
      filtered.append(spec)
    elif fn_name == "mcp_call":
      filtered.append(spec)
    elif "__" in fn_name and not _is_mutating_mcp_tool(fn_name):
      filtered.append(spec)
  return filtered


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
  ) -> None:
    self._raw_session = session
    self.role_name = role_name
    self.read_only = read_only
    self.deadline_epoch = deadline_epoch
    self._update_final_message = False
    self._effort_dropped = False
    super().__init__(_PhaseSessionProxy(session, self))
    if reasoning_effort is not _UNSET:
      self.set_effort(reasoning_effort)
    self.mcp = shared_mcp
    self.tools = _filter_tools(
        _with_knowledge_tools(shared_tools), read_only=read_only
    )
    self.mcp_note = mcp_note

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
    """Returns remaining seconds in the current phase, clamped by the session."""
    sess_left = self._raw_session.time_left()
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

  def _append_user_message(self, content: str) -> None:
    """Appends a `user` message while guaranteeing strict role alternation.

    Prevents consecutive `user` turns (which Anthropic rejects with HTTP 400)
    when resuming a conversation after `finish()`, cutoffs, or empty nudges.
    """
    if self.messages and self.messages[-1].get("role") == "user":
      self.messages.append({
          "role": "assistant",
          "content": "(acknowledged; continuing)",
      })
    self.messages.append({"role": "user", "content": content})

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
    if name in KNOWLEDGE_TOOL_NAMES:
      await self.session.log(f"{name} {json.dumps(args)[:400]}")
      return engine.clip(self._run_knowledge_tool(name, args))
    if self.read_only and name in ("write_file", "edit_file"):
      return (
          f"error: {name} is disabled in {self.role_name} (read-only) phase."
      )
    if self.read_only and name == "mcp_call":
      target = str(args.get("tool", ""))
      if _is_mutating_mcp_tool(target):
        return (
            f"error: MCP tool {target!r} appears mutating and is blocked in"
            f" {self.role_name} (read-only) phase."
        )
    if self.read_only and "__" in name and _is_mutating_mcp_tool(name):
      return (
          f"error: MCP tool {name!r} appears mutating and is blocked in"
          f" {self.role_name} (read-only) phase."
      )
    return await super().run_tool(name, args)

  async def finish(self, why: str) -> str:
    """Prompts the model to wrap up the current phase without tool calls.

    Always leaves `self.messages` ending on an `assistant` turn so a subsequent
    `run_phase(..., continue_existing=True)` call never sends consecutive `user`
    messages to the model endpoint.
    """
    if self._update_final_message:
      wrap_prompt = (
          f"{why} Stop working now and answer with your final summary: what"
          " you delivered, where, and the key results."
      )
    elif self.role_name.startswith("AUDITOR"):
      wrap_prompt = (
          f"{why} Stop calling tools now and output your audit verdict: reply"
          " `PASS` if all deliverables hold, or a concise numbered list of"
          " concrete FIX ITEMS."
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
    except (
        engine.CutOff,
        engine.openai.OpenAIError,
        engine.OutOfTime,
    ) + engine._TRANSPORT_ERRORS:
      text = ""
    out = text or self.session.final_message
    if self.messages and self.messages[-1].get("role") == "user":
      if reply is not None and text:
        self.messages.append(reply.message())
      else:
        self.messages.append({
            "role": "assistant",
            "content": (
                out
                or "(phase time limit reached; partial deliverables saved on"
                " disk)"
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
    if not continue_existing and not update_final_message:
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
        f" effort={effort_label}, max_turns={turns_label})"
    )

    nudges, head, tool_turns = 0, "", 0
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

      arguments = [engine.parse_arguments(c) for c in reply.calls.values()]
      if reply.text or reply.calls:
        self.messages.append(reply.message())
      text = engine.visible(head + reply.text)
      if text:
        self.session.final_message = text

      if not reply.calls:
        if engine.visible(reply.text) and reply.finish == "length":
          nudges, head = 0, head + reply.text
          self._append_user_message(
              f"Your reply was cut off at the {self.max_output}-token output"
              " limit. Continue where it stopped, and put long content in"
              " files rather than in a reply."
          )
          continue
        if engine.visible(reply.text) or nudges >= 2:
          return text or self.session.final_message
        nudges += 1
        self._append_user_message(
            f"Continue the {self.role_name} phase; when done, reply with your"
            " final output without calling a tool."
        )
        continue

      nudges, head = 0, ""
      tool_turns += 1
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit;"
              " write large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      left = self._phase_left()
      if left is not None:
        self.messages[-1]["content"] += (
            f"\n[{self.role_name}: {int(left // 60)} min left in phase]"
        )
      if max_turns is not None:
        remaining_turns = max_turns - tool_turns
        if 0 < remaining_turns <= TURN_WARN_REMAINING:
          self.messages[-1]["content"] += (
              f"\n[{self.role_name}: {remaining_turns} tool turn(s) remaining"
              " in phase — finalize your outputs and conclude cleanly soon]"
          )
      if (
          max(self.prompt_tokens, self.estimate_prompt_tokens())
          > self.compact_at()
      ):
        await self.compact()


async def solve(session: taskbridge.Session) -> str:
  """Runs the 4-phase engineering harness on a PLE task session."""
  engine.SUMMARY_PROMPT = prompts.SUMMARY_PROMPT
  total_left = session.time_left()
  print(
      f"huylong-eng-harness: workdir={session.workdir}, model={engine.MODEL},"
      f" mcp={len(session.mcp_servers)}, budget={total_left}s,"
      f" recon_effort={RECON_EFFORT or 'none'},"
      f" engineer_effort={ENGINEER_EFFORT or 'none'},"
      f" audit_effort={AUDIT_EFFORT or 'none'}",
      file=sys.stderr,
  )

  # Fast single-phase mode for short smoke/MCP/cancel checks
  if total_left is not None and total_left <= SHORT_TASK_SEC:
    return await engine.Agent(session).run()

  # Register local knowledge tools before connect_mcp so MAX_TOOLS accounts
  # for them, then connect MCP once and share across all phases.
  bootstrap = engine.Agent(session)
  bootstrap.tools = _with_knowledge_tools(bootstrap.tools)
  mcp_note = await bootstrap.connect_mcp()
  shared_mcp = bootstrap.mcp
  shared_tools = bootstrap.tools

  now = time.monotonic()
  total_sec = total_left if total_left is not None else 21600.0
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
  )
  try:
    brief = await recon.run_phase(
        prompts.RECON_SYSTEM.format(workdir=session.workdir, mcp=mcp_note),
        session.instruction,
        update_final_message=False,
        max_turns=RECON_MAX_TURNS,
    )
  except _TRANSIENT_ERRORS as exc:
    await session.log(
        f"phase[RECON]: degraded ({type(exc).__name__}: {str(exc)[:200]});"
        " proceeding directly to ENGINEER"
    )
    brief = recon.session.final_message or (
        "(Phase 1 reconnaissance interrupted by transient model error; inspect"
        " workspace directly before building deliverables.)"
    )
  effort_dropped = recon._effort_dropped
  shared_cooldown = recon._retry_not_before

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
  )
  engineer._retry_not_before = shared_cooldown
  if effort_dropped:
    engineer._effort_dropped = True
    engineer.effort = {}
  engineer_prompt = (
      f"## Original Task Instruction\n{session.instruction}\n\n"
      f"## Phase 1 Engineering Execution Brief\n{brief}\n\n"
      "Execute the task now: compute with Python scripts, verify all hard "
      "safety constraints programmatically, write compliant deliverables early, "
      "optimize any design objective without breaking hard constraints, and "
      "reply with a clear summary of every deliverable and key result."
  )
  try:
    summary = await engineer.run_phase(
        prompts.ENGINEER_SYSTEM.format(
            workdir=session.workdir, mcp=mcp_note, minutes=eng_left_min
        ),
        engineer_prompt,
        update_final_message=True,
        max_turns=ENGINEER_MAX_TURNS,
    )
  except _TRANSIENT_ERRORS as exc:
    rem_eng = engineer._phase_left()
    if rem_eng is None or rem_eng > MIN_PHASE_SEC:
      await session.log(
          f"phase[ENGINEER]: transient error ({type(exc).__name__}); cooling"
          " 30s and retrying at stepped-down effort"
      )
      await asyncio.sleep(min(30.0, max(1.0, (rem_eng or 60.0) / 10.0)))
      engineer.set_effort(_step_down_effort(ENGINEER_EFFORT))
      try:
        summary = await engineer.run_phase(
            "",
            "Continue from your saved files on disk, finish any remaining"
            " deliverables and verification, and return your concise delivery"
            " summary.",
            continue_existing=True,
            update_final_message=True,
            max_turns=FIX_MAX_TURNS,
        )
      except _TRANSIENT_ERRORS as exc2:
        await session.log(
            f"phase[ENGINEER]: degraded after retry ({type(exc2).__name__});"
            " preserving saved deliverables on disk"
        )
        summary = session.final_message
    else:
      await session.log(
          f"phase[ENGINEER]: degraded ({type(exc).__name__}); preserving saved"
          " deliverables on disk"
      )
      summary = session.final_message
  effort_dropped = effort_dropped or engineer._effort_dropped
  shared_cooldown = max(shared_cooldown, engineer._retry_not_before)

  # Phase 4: Independent Fresh-Context Safety & Quality Audit + Fix Loop
  for round_idx in range(1, MAX_AUDIT_ROUNDS + 1):
    rem = session.time_left()
    if rem is not None and rem < MIN_PHASE_SEC * 2:
      await session.log(
          f"phase[AUDITOR]: skipped round {round_idx} (remaining {rem:.0f}s)"
      )
      break

    audit_slice = (
        None if rem is None else time.monotonic() + min(rem * 0.45, 1800.0)
    )
    auditor = PhaseAgent(
        session,
        role_name=f"AUDITOR-{round_idx}",
        read_only=True,
        shared_mcp=shared_mcp,
        shared_tools=shared_tools,
        mcp_note=mcp_note,
        deadline_epoch=audit_slice,
        reasoning_effort=AUDIT_EFFORT,
    )
    auditor._retry_not_before = shared_cooldown
    if effort_dropped:
      auditor._effort_dropped = True
      auditor.effort = {}
    audit_prompt = (
        f"## Original Task Instruction\n{session.instruction}\n\n"
        f"## Phase 1 Execution Brief\n{brief}\n\n"
        f"## Lead Engineer Delivery Summary (Round {round_idx})\n{summary}\n\n"
        "Independently audit every deliverable on disk now. Reply `PASS` if "
        "everything holds, or provide a numbered list of concrete fix items."
    )
    try:
      verdict = await auditor.run_phase(
          prompts.AUDITOR_SYSTEM.format(workdir=session.workdir, mcp=mcp_note),
          audit_prompt,
          update_final_message=False,
          max_turns=AUDITOR_MAX_TURNS,
      )
    except _TRANSIENT_ERRORS as exc:
      await session.log(
          f"phase[AUDITOR-{round_idx}]: degraded ({type(exc).__name__});"
          " retaining verified deliverables on disk"
      )
      break
    effort_dropped = effort_dropped or auditor._effort_dropped
    shared_cooldown = max(shared_cooldown, auditor._retry_not_before)
    await session.log(f"phase[AUDITOR-{round_idx}]: {verdict[:400]}")

    if _is_pass_verdict(verdict):
      await session.log(f"phase[AUDITOR-{round_idx}]: PASSED")
      break

    # Route audit gaps back to the Engineer in its existing conversation
    rem_after = session.time_left()
    if rem_after is not None and rem_after < MIN_PHASE_SEC:
      break
    fix_budget = _compute_fix_budget(
        rem_after, round_idx, MAX_AUDIT_ROUNDS, MIN_PHASE_SEC
    )
    fix_deadline = (
        None if fix_budget is None else time.monotonic() + fix_budget
    )
    engineer.role_name = f"ENGINEER-FIX-{round_idx}"
    engineer.deadline_epoch = fix_deadline
    engineer._retry_not_before = shared_cooldown
    if effort_dropped:
      engineer._effort_dropped = True
    engineer.set_effort(AUDIT_EFFORT)
    fix_prompt = (
        f"An Independent Engineering Auditor inspected your deliverables on "
        f"disk and found the following gaps (Round {round_idx}):\n\n"
        f"{verdict}\n\n"
        "Fix ONLY the verified defects above while preserving all already-"
        "passing hard constraints, geometry, and deliverables. Re-run your "
        "complete hard-gate assertion script on disk after editing and return "
        "an updated concise delivery summary."
    )
    try:
      summary = await engineer.run_phase(
          "",
          fix_prompt,
          continue_existing=True,
          update_final_message=True,
          max_turns=FIX_MAX_TURNS,
      )
    except _TRANSIENT_ERRORS as exc:
      await session.log(
          f"phase[ENGINEER-FIX-{round_idx}]: degraded ({type(exc).__name__});"
          " retaining saved deliverables on disk"
      )
      break
    effort_dropped = effort_dropped or engineer._effort_dropped
    shared_cooldown = max(shared_cooldown, engineer._retry_not_before)

  return summary or session.final_message or "(completed without summary)"


if __name__ == "__main__":
  taskbridge.run(solve)
