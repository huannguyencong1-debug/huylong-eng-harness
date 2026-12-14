# Copyright 2026 Contributors
# Portions of PhaseAgent.run_phase and PhaseAgent.finish are adapted from
# sample_submissions/custom-openai/serve.py, Copyright 2026 Google LLC
# (Apache-2.0). Modified 2026 by Contributors: phase deadlines, turn caps,
# read-only policy, verdict handling.
# SPDX-License-Identifier: Apache-2.0

"""Huy Long V3.5 4-Phase Physical Engineering Agent Harness for Kaggle PLE.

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
        Claim-Triggered Forensic Peer-Review Probes), returning PASS or severity-
        ranked FIX ITEMS routed back to the Engineer with phase fault containment.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import ntpath
import os
import posixpath
import re
import secrets
import shlex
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

_VERDICT_LINE_RE = re.compile(
    r"\s*(?:#{1,6}\s*)?[*_`\"']*"
    r"(?:(?P<label>(?:(?:final|audit)\s+)?(?:verdict|status|result))"
    r"[*_`\"']*\s*[:\-–—][*_`\"']*\s*)?"
    r"[*_`\"']*(?P<verdict>PASS|FIX)[*_`\"']*"
    r"(?:[.!][*_`\"']*)?(?:\s*\([^)\n]*\))?"
    r"(?:[.!][*_`\"']*)?(?:\s*[\u2705\u2713\u2714]\ufe0f?)?\s*",
    re.I,
)


def _fix_item_re(tags: tuple[str, ...]) -> re.Pattern[str]:
  alternatives = [re.escape(tag) for tag in tags]
  if "CRITICAL-SAFETY" in tags:
    alternatives.append(r"CRITICAL-[A-Z0-9]+(?:-[A-Z0-9]+)*")
  return re.compile(
      r"(?<![\w-])(?P<opening>[\[(])?"
      r"(?(opening)(?:[A-Z][A-Z0-9-]*[ \t]*/[ \t]*)*?)"
      rf"(?P<tag>{'|'.join(alternatives)})(?![\w-])"
      r"(?(opening)[^\]\r\n)]*[\])]|[*_`]*[ \t]*(?::|[-\u2013\u2014](?=\s|$)|(?=\|)))",
      re.I,
  )


ANY_FIX_ITEM_RE = _fix_item_re(prompts.ALL_SEVERITY_TAGS)
BLOCKING_FIX_RE = _fix_item_re(prompts.BLOCKING_SEVERITY_TAGS)
CRITICAL_FIX_RE = _fix_item_re(prompts.CRITICAL_SEVERITY_TAGS)
_CLOSED_AUDIT_STATUSES = (
    "RESOLVED", "CLOSED", "FIXED", "PASS", "PASSED", "VERIFIED", "DONE", "OK", "N/A", "NA", "NOT APPLICABLE",
)
_OPEN_PROSE_TAIL_RE = re.compile(
    r"\?|->|\u2192|\\u2192|<|\b(?:not|no\s+longer|fail(?:s|ed|ing|ure)?|below|exceed(?:s|ed|ing)?|missing|inadequate|insufficient|unsafe|overstress(?:ed)?|but|open|reopen(?:ed)?|pending|"
    r"partial(?:ly)?|still|defer(?:red)?|outstanding|unverified|unresolved|todo|tbd)\b",
    re.I,
)
_FINDING_STATUS_RE = re.compile(
    r"(?:[|:;]|\s[-\u2013\u2014]\s+|\bnow\s+|^\s*(?:\d+[.)]\s*)?)"
    rf"\s*(?:\(\s*)?(?:NA(?=\s*(?:\.?\s*$|\|))|RESOLVED\s+ON\s+DISK|{'|'.join(w for w in _CLOSED_AUDIT_STATUSES if w != 'NA')})"
    r"(?=\s*(?:$|[(),.;\]|\u2013\u2014]|-(?=\s|>|$)))",
    re.I,
)
_FINDING_MARKUP_RE = re.compile(r"[*_`]+")
_FINDING_START_RE = re.compile(r"\s*(?:(?:#{1,6}|[-+>])\s+|\d+[.)]\s*)*")
_GROUPED_TAG_RE = re.compile(r"\]\s*/\s*\[")
_NO_FINDINGS_RE = re.compile(
    r"(?:^|:\s*)\s*(?:no|zero|0|without)\s+(?:open\s+)?[\[(]"
    r"|^\s*(?:[-+]\s+)?no\b[^;.!?]*\b(?:remain|remaining)\b",
    re.I,
)
_EVIDENCE_ONLY_RE = re.compile(
    r"^\s*severity\s+legend\s*:"
    r"|\bproject blocker\b[^;\n]*\bnot a (?:deliverable|memo) defect\b",
    re.I,
)
_CLOSED_DESCRIPTION_RE = re.compile(
    r"^\s*[:|\-\u2013\u2014]*\s*none\b"
    r"|\b(?:is|are|was|were)\s+(?:(?:now|already)\s+)?(?:resolved|fixed)"
    r"(?=\s*(?:$|[(),.;\]|\u2013\u2014]|-(?=\s|>|$)))"
    r"|\bfixed and re[- ]verified\b",
    re.I,
)
_CLOSED_ITEM_PREFIX_RE = re.compile(r"\bRESOLVED\s*[:\-\u2013\u2014]\s*$", re.I)
_EXPLICIT_ITEM_RE = re.compile(r"(?:\bopen|;\s*new)\s*$", re.I)
_ADVERSE_ITEM_RE = re.compile(r"\b(?:is|are)\s+(?:inadequate|missing|unsafe|unresolved)\s*$", re.I)
_REGRESSION_RE = re.compile(r"\bREGRESSION:\s*\S", re.I)
_TRAILING_FAILURE_RE = re.compile(
    r"\b(?:still\s+(?:failed|fails|failing|unverified|unresolved)"
    r"|remains?\s+(?:unverified|unresolved|open)"
    r"|(?:status|verdict|result)\s*:\s*(?:FAIL|UNVERIFIED|INCONCLUSIVE))\b",
    re.I,
)
_UNVERIFIED_HINT_RE = re.compile(
    r"\b(?:unverified|partial|needs_ocr|partial_needs_ocr|needs_visual_review|"
    r"archive_not_expanded|oversize|unsupported|cannot\s+verify|not\s+verified)\b",
    re.I,
)


@dataclass
class AuditVerdict:
  """Validated result of one independent Auditor round."""

  status: str  # "PASS" | "FIX" | "INCONCLUSIVE"
  completed: bool
  round_num: int
  critical_tags: list[str] = field(default_factory=list)
  blocking_tags: list[str] = field(default_factory=list)
  unverified_only_high: bool = False
  raw_text: str = ""
  regression_tags: list[str] = field(default_factory=list)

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

_MUTATING_VERBS = frozenset((
    "create write update edit delete remove send post put patch upsert merge "
    "upload publish rename move replace assign submit close cancel revoke "
    "modify set add insert append save reply approve reject drop clear commit "
    "apply exec execute run overwrite archive mark flag fix reset purge wipe "
    "store persist restore sign toggle lock checkout checkin generate record "
    "convert fill import sync trigger start stop enable disable open export "
    "substitute recalculate listen alter truncate grant"
).split())
_READ_ONLY_MCP_VERBS = frozenset((
    "get list read search find inspect scan describe"
).split())
_MCP_CONNECTORS = frozenset((
    "and then or also after before followed plus while"
).split())
_MCP_WRITE_PAIRS = frozenset({("check", "in"), ("check", "out")})
_MCP_DESCRIPTION_WRITE_WORDS = (
    _MUTATING_VERBS
    | {
        verb + suffix
        for verb in _MUTATING_VERBS
        for suffix in ("s", "es", "ed", "ing")
    }
    | {
        verb[:-1] + suffix
        for verb in _MUTATING_VERBS
        if verb.endswith("e")
        for suffix in ("ed", "ing")
    }
    | {"dropping", "putting", "running", "setting", "stopping"}
)
_MCP_NAME_LIMIT = 64
_MCP_SERVER_NAME_RE = re.compile(r"[A-Za-z0-9_-]+")
_MCP_TOOL_NAME_RE = re.compile(
    r"[A-Za-z][A-Za-z0-9]*(?:[_\s-]+[A-Za-z0-9]+)*", re.ASCII
)
_MCP_ACRONYM_BOUNDARY_RE = re.compile(r"([A-Z]+)([A-Z][a-z])")
_MCP_CAMEL_BOUNDARY_RE = re.compile(r"([a-z0-9])([A-Z])")
_MCP_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_MCP_COLLISION_SUFFIX_RE = re.compile(r"_(?:[2-9]|[1-9][0-9]+)")


def _mcp_words(text: str) -> list[str]:
  text = _MCP_ACRONYM_BOUNDARY_RE.sub(r"\1 \2", text)
  text = _MCP_CAMEL_BOUNDARY_RE.sub(r"\1 \2", text)
  return _MCP_WORD_RE.findall(text.lower())


_QUOTE_PREFIX_RE = re.compile(r"^[ \t]*(?:>[ \t]*)+")
_FENCE_LINE_RE = re.compile(r"^[ \t]*(?P<quote>(?:>[ \t]*)*)(?P<marker>`{3,}|~{3,})(?P<rest>.*)$")
_AUDIT_BLOCK_LANGUAGES = {"hl-verdict", "json"}
_VERDICT_FIELDS_RE = re.compile(r'"(verdict|items)"\s*:', re.I)
_BARE_JSON_START_RE = re.compile(r"^[ \t]*\{", re.M)
_TRAILING_JSON_COMMA_RE = re.compile(r'("(?:[^"\\]|\\.)*")|(?<=[\w"}\]])\s*,(?=\s*[]}])')
_AUDIT_ITEM_FIELDS_RE = re.compile(r'"(tag|status)"\s*:\s*("(?:[^"\\\r\n]|\\.)*")?', re.I)
_AUDIT_TAG_ALIASES = {
    "CRITICAL": "CRITICAL-SAFETY",
    "SAFETY": "CRITICAL-SAFETY",
    "BLOCKER": "HIGH",
    "HIGH-SEVERITY": "HIGH",
    "MAJOR": "HIGH",
}
_NUMBERED_FINDING_RE = re.compile(r"^\s*\d+[.)]\s+\S")
_LEGACY_FIX_RE = re.compile(r"\s*(?:#{1,6}\s*)?[*_]*(?:(?:final|audit)\s+)?VERDICT[*_]*\s*[:\-–—]", re.I)
_VERDICT_ROUND_RE = re.compile(r"\(\s*round[ -]+(\d+)\b", re.I)
_MARKDOWN_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$")
_HISTORY_HEADING_RE = re.compile(
    r"(?:audit history|historical (?:findings|verdicts)|"
    r"(?:prior|previous|earlier)[ -](?:rounds?|audits?)(?:[ -]+(?:recap|history|findings))?|"
    r"round[ -]+\d+[ -]+(?:recap|history))\s*:?[ \t]*", re.I,
)
_CURRENT_HEADING_RE = re.compile(
    r"(?:(?:current|this) round(?: findings)?|current (?:audit|review|findings)|"
    r"round[ -]+(?P<number>\d+)(?: findings)?)\s*:?", re.I,
)
_QUOTED_PROSE_RE = re.compile(r"^\s*(?:#{1,6}\s+)?[*_]*[`'\"\u2018\u2019\u201c\u201d>]")
_ROUND_RECHECK_RE = re.compile(r"\(\s*round[ -]+\d+\s*\)[.!]?\s+rechecked on disk\s*:\s*(\S.*)", re.I)
_RECHECK_FAILURE_RE = re.compile(r"\b(?:fail(?:ed|ing|s)?|open|unresolved|unverified|unsafe)\b", re.I)
_CLOSED_COUNTS_RE = re.compile(
    r"^\s*(?:[:|\-]*\s*(?:0\s+open\b|probes?\s*:\s*all\s+PASS\b)|items?\s*:\s*(?:none|0)\b)",
    re.I,
)
_LEGACY_FINDINGS_PREFIX_RE = re.compile(r"^\s*(?:findings?|severity)\s*:\s*$", re.I)
_LEGACY_FAILED_GATE_RE = re.compile(r"\bgate\s+fail(?:s|ed)\b", re.I)


def _audit_response_parts(text: str) -> tuple[list[str], list[tuple[str, bool]], list[str]]:
  """Collect verdict fences and JSON candidates that cannot establish PASS."""
  visible = []
  blocks = []
  weak = []
  payload = []
  opening = ""
  language = ""
  quoted = False

  def collect(closed: bool) -> None:
    body = "\n".join(payload)
    if not quoted and language == "hl-verdict":
      blocks.append((body, closed))
    elif not quoted and language == "json" and {
        field.lower() for field in _VERDICT_FIELDS_RE.findall(body)
    } == {"verdict", "items"}:
      decoded = _read_audit_json(body)
      if decoded is None or (isinstance(decoded, dict) and decoded.get("verdict") in ("PASS", "FIX")):
        blocks.append((body, closed))
      else:
        weak.append(body)
    elif body.lstrip().startswith("{"):
      weak.append(body)

  for line in text.splitlines():
    fence = _FENCE_LINE_RE.fullmatch(line)
    info = fence["rest"].strip() if fence else ""
    next_language = info.lower() if fence else ""
    next_quoted = bool(fence and fence["quote"])
    if opening:
      recognized = not quoted and language in _AUDIT_BLOCK_LANGUAGES
      if recognized and not next_quoted and next_language in _AUDIT_BLOCK_LANGUAGES:
        collect(False)
        payload.clear()
        opening, language = fence["marker"], next_language
        continue
      if fence and fence["marker"].startswith(opening) and quoted == next_quoted and (not info or recognized):
        collect(True)
        if recognized and info:
          visible.append(info)
        opening = ""
        payload.clear()
      else:
        payload.append(_QUOTE_PREFIX_RE.sub("", line) if quoted else line)
      continue
    if fence:
      opening = fence["marker"]
      language = next_language
      quoted = next_quoted
      visible.append("")
    elif line.strip():
      visible.append(line)
  if opening:
    collect(False)
  return visible, blocks, weak


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
  result: dict[str, Any] = {}
  for key, value in pairs:
    if key in result:
      raise ValueError("Duplicate verdict key")
    result[key] = value
  return result


_AUDIT_JSON_DECODER = json.JSONDecoder(object_pairs_hook=_unique_json_object)


def _read_audit_json(payload: str) -> Any:
  try:
    normalized = _TRAILING_JSON_COMMA_RE.sub(lambda match: match[1] or "", payload)
    return _AUDIT_JSON_DECODER.decode(normalized)
  except (ValueError, RecursionError):
    return None


def _structured_audit_findings(
    result: Any,
) -> tuple[str, list[tuple[str, str, str]]] | None:
  if (
      not isinstance(result, dict)
      or result.get("verdict") not in ("PASS", "FIX") or not isinstance(result.get("items"), list)
  ):
    return None
  findings = []
  for item in result["items"]:
    if not isinstance(item, dict) or "status" not in item or not all(
        isinstance(item.get(key), str) for key in ("tag", "summary")
    ):
      return None
    tag = _normalize_audit_tag(item["tag"])
    if not item["summary"].strip():
      return None
    if _is_open_audit_status(item["status"]) and (tag in prompts.ALL_SEVERITY_TAGS or _is_blocking_tag(tag)):
      findings.append((tag, f"[{tag}]", item["summary"]))
  return result["verdict"], findings


def _normalize_audit_tag(tag: str) -> str:
  normalized = re.sub(r"[\s_]+", "-", tag.strip().strip("[]()").strip().upper())
  return _AUDIT_TAG_ALIASES.get(normalized, normalized)


def _is_open_audit_status(status: Any) -> bool:
  return not isinstance(status, str) or status.strip().removesuffix(".").upper() not in _CLOSED_AUDIT_STATUSES


def _is_blocking_tag(tag: str) -> bool:
  return tag in prompts.BLOCKING_SEVERITY_TAGS or tag.startswith("CRITICAL-") or tag == "REGRESSION"


def _weak_audit_findings(lines: list[str], fenced: list[str]) -> list[tuple[str, str, str]]:
  """Recover findings only from JSON objects with the verdict report shape."""
  findings = []

  def collect(result: Any) -> None:
    if not isinstance(result, dict) or "verdict" not in result or not isinstance(result.get("items"), list):
      return
    for item in result["items"]:
      if not isinstance(item, dict) or "status" not in item or not isinstance(item.get("tag"), str):
        continue
      tag = _normalize_audit_tag(item["tag"])
      if _is_open_audit_status(item["status"]) and (tag in prompts.ALL_SEVERITY_TAGS or _is_blocking_tag(tag)):
        summary = item.get("summary", "")
        findings.append((tag, f"[{tag}]", summary if isinstance(summary, str) else ""))

  for payload in fenced:
    collect(_read_audit_json(payload))
  prose = "\n".join(lines)
  end = 0
  for start in _BARE_JSON_START_RE.finditer(prose):
    if start.start() < end:
      continue
    try:
      result, end = _AUDIT_JSON_DECODER.raw_decode(prose, start.end() - 1)
    except (ValueError, RecursionError):
      continue
    line_end = prose.find("\n", end)
    if not prose[end:line_end if line_end >= 0 else len(prose)].strip():
      collect(result)
  return findings


def _recover_audit_findings(payload: str) -> list[tuple[str, str, str]]:
  """Recover an OPEN blocking tag from the same item in malformed JSON."""
  body = payload.translate(str.maketrans({"“": '"', "”": '"'}))
  items = re.search(r'"items"\s*:\s*\[', body, re.I)
  content = body[items.end():] if items else body
  findings = []
  for fragment in re.findall(r"\{([^{}]*)", content):
    fields = {}
    for field in _AUDIT_ITEM_FIELDS_RE.finditer(fragment):
      key, literal = field[1].lower(), field[2]
      value = None
      if literal is not None:
        try:
          value = json.loads(literal, strict=False)
        except ValueError:
          pass
      if value is not None or key == "status":
        fields.setdefault(key, set()).add(value)
    if not any(_is_open_audit_status(status) for status in fields.get("status", (None,))):
      continue
    for raw_tag in sorted(fields.get("tag", ())):
      tag = _normalize_audit_tag(raw_tag)
      if _is_blocking_tag(tag):
        summary = f"REGRESSION: {fragment}" if tag == "REGRESSION" else fragment
        findings.append((tag, f"[{tag}]", summary))
  return findings


def _legacy_audit_findings(line: str, *, explicit_fix: bool) -> list[tuple[str, str, str]]:
  if _EVIDENCE_ONLY_RE.search(line):
    return []
  clean = _FINDING_MARKUP_RE.sub("", line)
  if ";" not in clean and _NO_FINDINGS_RE.search(clean):
    return []
  clean = _GROUPED_TAG_RE.sub(" / ", clean)
  items = list(ANY_FIX_ITEM_RE.finditer(clean))
  findings = []
  table = clean.lstrip().startswith("|")
  cells = [cell.strip() for cell in clean.strip().strip("|").split("|")] if table else []
  if len(cells) >= 2 and ANY_FIX_ITEM_RE.search(f"{cells[0]} |") and cells[1] == "0":
    return []
  for index, item in enumerate(items):
    start = items[index - 1].end() if index else 0
    end = items[index + 1].start() if index + 1 < len(items) else len(clean)
    prefix = clean[start:item.start()]
    suffix = clean[item.end():end]
    if _NO_FINDINGS_RE.search(prefix.rsplit(";", 1)[-1] + item.group() + suffix.split(";", 1)[0]):
      continue
    status_text = suffix
    status = _FINDING_STATUS_RE.search(suffix)
    remaining = suffix[status.end():] if status else suffix
    if not status:
      status_text = prefix.lstrip(" >-+")
      status = _FINDING_STATUS_RE.match(status_text)
    if status:
      tail = status_text[status.end():]
      if table:
        tail = tail.partition("|")[0]
      closed = not _OPEN_PROSE_TAIL_RE.search(tail)
    else:
      description = _CLOSED_DESCRIPTION_RE.search(suffix)
      closed = (
          _CLOSED_ITEM_PREFIX_RE.search(prefix)
          or (description and not _OPEN_PROSE_TAIL_RE.search(suffix, description.end()))
          or _CLOSED_COUNTS_RE.search(suffix)
      )
    if closed and not _TRAILING_FAILURE_RE.search(remaining):
      continue
    item_start = (
        (index == 0 and _FINDING_START_RE.fullmatch(prefix))
        or (table and not prefix.rsplit("|", 1)[-1].strip())
        or (_EXPLICIT_ITEM_RE.search(prefix) and re.match(r"\s+(?:issue|defect|finding)\b", suffix, re.I))
        or (item.group().startswith("(") and not suffix.strip() and _ADVERSE_ITEM_RE.search(prefix))
        or (explicit_fix and (
            _NUMBERED_FINDING_RE.match(clean) or _LEGACY_FINDINGS_PREFIX_RE.fullmatch(prefix)
            or _LEGACY_FAILED_GATE_RE.search(suffix)
        ))
    )
    if not item_start:
      continue
    label = item.group().strip()
    severity = CRITICAL_FIX_RE.match(label) or item
    findings.append((severity["tag"].upper(), label, line))
  return findings


def _current_audit_prose(lines: list[str], round_num: int) -> list[str]:
  """Scope legacy verdict markers and contradictions to the current round."""
  current = []
  history_level = 0
  for line in lines:
    heading = _MARKDOWN_HEADING_RE.fullmatch(line)
    title = (heading[2] if heading else line).strip().strip("*_").strip()
    level = len(heading[1]) if heading else 6
    current_heading = _CURRENT_HEADING_RE.fullmatch(title)
    number = current_heading["number"] if current_heading else None
    if _HISTORY_HEADING_RE.fullmatch(title) or (
        number and (number.lstrip("0") or "0") != str(round_num)
    ):
      history_level = min(history_level or level, level)
      continue
    if history_level:
      if (not heading or level > history_level) and not current_heading:
        continue
      history_level = 0
    marker = _VERDICT_LINE_RE.fullmatch(line)
    if marker and (round_ref := _VERDICT_ROUND_RE.search(line)):
      if str(round_num) != (round_ref[1].lstrip("0") or "0") or re.search(r"\bsuperseded\b", line, re.I):
        continue
    current.append(line)
  return current


def _is_pass_verdict(text: str) -> bool:
  """Recognizes a valid structured PASS."""
  return _parse_audit_verdict(text, completed=True, round_num=0).status == "PASS"


def _filter_mcp_note_for_read_only(
    shared_mcp: dict[str, tuple[Any, dict[str, Any]]], mcp_note: str
) -> str:
  """Builds a read-only MCP prompt note advertising ONLY permitted read-only MCP tools."""
  if not shared_mcp or not mcp_note:
    return ""
  allowed = [
      (name, server)
      for name, (server, _) in shared_mcp.items()
      if _is_tool_permitted(name, read_only=True)
  ]
  if not allowed:
    return ""
  if mcp_note == engine.MCP_DIRECT:
    return engine.MCP_DIRECT
  servers: dict[str, list[str]] = {}
  for name, server in allowed:
    servers.setdefault(server.name, []).append(name)
  return engine.MCP_CATALOG.format(
      catalog="\n".join(f"{s}: {', '.join(names)}" for s, names in servers.items())
  )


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
  lines, blocks, weak = _audit_response_parts(text)
  visible_prose = [line for line in lines if not _QUOTED_PROSE_RE.match(line)]
  current_prose = _current_audit_prose(visible_prose, round_num)
  verdict = ""
  findings = _weak_audit_findings(lines, weak)
  malformed_lines = []
  for index, (payload, closed) in enumerate(blocks):
    structured = _structured_audit_findings(_read_audit_json(payload))
    last = index == len(blocks) - 1
    if structured is None or not closed:
      malformed_lines.extend(payload.splitlines())
      findings.extend(_recover_audit_findings(payload) if structured is None else (
          finding for finding in structured[1] if _is_blocking_tag(finding[0])
      ))
      continue
    choice, items = structured
    if last:
      verdict = choice
    findings.extend(finding for finding in items if last or _is_blocking_tag(finding[0]))

  legacy_fix = any(
      (marker := _VERDICT_LINE_RE.fullmatch(line)) and marker["verdict"].upper() == "FIX"
      and _LEGACY_FIX_RE.match(line)
      for line in current_prose
  )
  legacy_pass = any(
      (marker := _VERDICT_LINE_RE.fullmatch(line)) and marker["verdict"].upper() == "PASS"
      for line in current_prose
  )
  for line in malformed_lines:
    findings.extend(finding for finding in _legacy_audit_findings(line, explicit_fix=False)
                    if _is_blocking_tag(finding[0]))
  for line in current_prose if verdict == "PASS" else visible_prose:
    numbered = bool(_NUMBERED_FINDING_RE.match(line))
    line_findings = _legacy_audit_findings(line, explicit_fix=legacy_fix)
    if verdict == "PASS":
      if legacy_fix and numbered:
        recheck = _ROUND_RECHECK_RE.search(line)
        if recheck and not _RECHECK_FAILURE_RE.search(recheck[1]):
          continue
        findings.extend(
            finding for finding in line_findings
            if finding[0] == "HIGH" or finding[0] in prompts.CRITICAL_SEVERITY_TAGS
            or finding[0].startswith("CRITICAL-")
        )
    elif not verdict:
      findings.extend(finding for finding in line_findings if legacy_fix or not legacy_pass
                      or _is_blocking_tag(finding[0]))
      if legacy_fix and numbered and not ANY_FIX_ITEM_RE.search(line):
        findings.append(("", "", line))
  findings = list(dict.fromkeys(findings))
  status = "FIX" if findings else "PASS" if verdict == "PASS" else "INCONCLUSIVE"
  critical = [
      label for tag, label, _ in findings
      if tag in prompts.CRITICAL_SEVERITY_TAGS or tag.startswith("CRITICAL-")
  ]
  blocking = [
      (tag, label, line) for tag, label, line in findings
      if _is_blocking_tag(tag)
  ]
  return AuditVerdict(
      status=status,
      completed=True,
      round_num=round_num,
      critical_tags=critical,
      blocking_tags=[label for _, label, _ in blocking],
      unverified_only_high=bool(blocking) and all(
          tag == "HIGH" and _UNVERIFIED_HINT_RE.search(line) for tag, _, line in blocking
      ),
      raw_text=text,
      regression_tags=[
          label for tag, label, line in blocking
          if (tag == "REGRESSION" or _REGRESSION_RE.search(line)) and not _UNVERIFIED_HINT_RE.search(line)
      ],
  )


def _is_mutating_mcp_tool(name: str) -> bool:
  """Returns True when an MCP name fails the read-only name policy."""
  server, separator, tool = name.partition("__")
  if (
      len(name) > _MCP_NAME_LIMIT
      or not separator
      or not _MCP_SERVER_NAME_RE.fullmatch(server)
      or not _MCP_TOOL_NAME_RE.fullmatch(tool)
  ):
    return True
  words = _mcp_words(tool)
  return (
      words[0] not in _READ_ONLY_MCP_VERBS
      or not _MUTATING_VERBS.isdisjoint(words)
      or not _MCP_CONNECTORS.isdisjoint(words)
      or not _MCP_WRITE_PAIRS.isdisjoint(zip(words, words[1:]))
  )


def _is_read_only_mcp_allowed(name: str) -> bool:
  """Checks the original qualified MCP name."""
  return not _is_mutating_mcp_tool(name)


def _is_registered_mcp_permitted(
    alias: str,
    entry: tuple[Any, dict[str, Any]] | None,
    *,
    read_only: bool,
) -> bool:
  """Checks the exact registry entry that would be advertised or invoked."""
  if entry is None:
    return False
  if not read_only:
    return True
  server, tool = entry
  original = tool.get("_original_mcp_qualified_name")
  raw_tool = tool.get("name")
  server_name = getattr(server, "name", None)
  if (
      not isinstance(original, str)
      or "__" not in original
      or len(original) > _MCP_NAME_LIMIT
      or len(alias) > _MCP_NAME_LIMIT
      or not isinstance(raw_tool, str)
      or not isinstance(server_name, str)
      or "__" in server_name
  ):
    return False
  if alias != original and (
      not alias.startswith(original)
      or not _MCP_COLLISION_SUFFIX_RE.fullmatch(alias[len(original):])
  ):
    return False
  qualified = f"{server_name}__{raw_tool}"
  if (
      original != re.sub(r"[^A-Za-z0-9_-]", "_", qualified)
      or not _is_tool_permitted(qualified, read_only=True)
  ):
    return False
  annotations = tool.get("annotations", {})
  if not isinstance(annotations, dict) or (
      annotations.get("readOnlyHint", True) is not True
  ):
    return False
  description = tool.get("description", "")
  if not isinstance(description, str):
    return False
  words = _mcp_words(description)
  return (
      _MCP_DESCRIPTION_WRITE_WORDS.isdisjoint(words)
      and _MCP_WRITE_PAIRS.isdisjoint(zip(words, words[1:]))
  )


def _is_phase_tool_permitted(
    name: str,
    entry: tuple[Any, dict[str, Any]] | None,
    *,
    read_only: bool,
) -> bool:
  """Resolves MCP permissions before considering local prefixes."""
  if read_only and (entry is not None or "__" in name):
    return _is_registered_mcp_permitted(name, entry, read_only=True)
  return _is_tool_permitted(name, read_only=read_only)


def _is_read_only_local_tool(name: str) -> bool:
  """Returns True iff name is an allowed read-only local/inspection tool."""
  return name in READ_ONLY_BUILTIN or name.startswith(INSPECT_TOOL_PREFIXES)


def _is_tool_permitted(name: str, *, read_only: bool) -> bool:
  """Checks a local name or an original qualified MCP name."""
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
    all_tools: list[dict[str, Any]],
    registry: dict[str, tuple[Any, dict[str, Any]]],
    *,
    read_only: bool,
) -> list[dict[str, Any]]:
  """Returns either full tools or a read-only subset using canonical policy."""
  if not read_only:
    return list(all_tools)
  allowed = []
  for spec in all_tools:
    name = spec.get("function", {}).get("name", "")
    if _is_phase_tool_permitted(name, registry.get(name), read_only=True):
      allowed.append(spec)
  return allowed


def _read_only_mcp_registry(
    registry: dict[str, tuple[Any, dict[str, Any]]],
) -> dict[str, tuple[Any, dict[str, Any]]]:
  return {
      name: entry
      for name, entry in registry.items()
      if _is_registered_mcp_permitted(name, entry, read_only=True)
  }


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

  _snapshot_restricted = False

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
        _with_local_tools(shared_tools), shared_mcp, read_only=read_only
    )
    self.mcp_note = (
        _filter_mcp_note_for_read_only(_read_only_mcp_registry(shared_mcp), mcp_note)
        if read_only else mcp_note
    )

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
    registry = _read_only_mcp_registry(self.mcp) if self.read_only else self.mcp
    return super().find_mcp(query, registry=registry)

  def _registered_mcp_permitted(
      self, name: str, entry: tuple[Any, dict[str, Any]]
  ) -> bool:
    return _is_registered_mcp_permitted(name, entry, read_only=self.read_only)

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Runs bash with bytecode writes disabled during read-only phases."""
    if self._snapshot_restricted:
      return "error: bash is disabled without a workspace snapshot."
    if self.read_only:
      command = f"export PYTHONDONTWRITEBYTECODE=1;\n{command}"
    return await super().bash(command, timeout_sec=timeout_sec)

  def restrict_to_local_readers(self) -> None:
    """Drops tools that can write when the workspace cannot be restored."""
    self._snapshot_restricted = True
    self.mcp = {}
    self.tools = [
        spec for spec in self.tools
        if spec["function"]["name"] in READ_ONLY_BUILTIN - AUDIT_TOOL_NAMES - {"bash"}
    ]
    self.mcp_note = ""

  def read_only_system(self, normal: str, restricted: str) -> str:
    template = restricted if self._snapshot_restricted else normal
    return template.format(workdir=self._raw_session.workdir, mcp=self.mcp_note)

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
      if self._snapshot_restricted and name in AUDIT_TOOL_NAMES:
        return f"error: tool {name!r} is disabled without a workspace snapshot."
      if not _is_phase_tool_permitted(name, self.mcp.get(name), read_only=True):
        return (
            f"error: tool {name!r} is disabled (blocked / not permitted) in"
            f" {self.role_name} (read-only) phase."
        )
      if name == "inspect_ifc_3d" and args.get("generator_script") is not None:
        return (
            "error: generator_script execution is blocked in read-only"
            f" {self.role_name} mode; audit the delivered ifc_path directly."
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
          " report ending with one `hl-verdict` JSON block in the required format."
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


_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_DECLARED_PATH_RE = re.compile(
    r"(?P<quote>['\"\x60])(?P<quoted>(?:[A-Za-z]:[\\/]|/(?!/)).+?)(?P=quote)"
    r"|(?<![:\w/\\])(?P<bare>(?:[A-Za-z]:[\\/]|/(?!/))[^\s'\"\x60<>{}\[\](),;]+)"
)
_DELIVERY_LINE_RE = re.compile(
    r"\b(?:deliver(?:ables?|ed|ing)?|outputs?|save|write|export|submit|produce|place)\b",
    re.I,
)
_DELIVERY_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass
class _WorkspaceSnapshot:
  """Host-held integrity metadata; the file manifest stays in the container."""

  snap_dir: str
  target: str
  scopes: tuple[str, ...]
  file_count: int
  manifest_sha256: str
  pre_digest: str


def _snapshot_scopes(session: taskbridge.Session) -> tuple[str, ...]:
  """Protect the working tree and task-declared deliverable paths."""
  workdir = session.workdir or "/app"
  path = ntpath if ntpath.splitdrive(workdir)[0] else posixpath
  workdir = path.normpath(workdir)
  candidates = [workdir]
  # These are sibling writable session mounts, regardless of which is workdir.
  if path.basename(workdir) in {"app", "filesystem"}:
    parent = path.dirname(workdir)
    candidates.extend((
        path.join(parent, "filesystem"),
        path.join(parent, "app", "output"),
        path.join(parent, "app", "tools", ".apps_data"),
    ))
  delivery_list = False
  for line in session.instruction.splitlines():
    declaration = _DELIVERY_LINE_RE.search(line) is not None
    bullet = delivery_list and _DELIVERY_BULLET_RE.match(line) is not None
    if declaration or bullet:
      for match in _DECLARED_PATH_RE.finditer(line):
        raw = match["quoted"] or match["bare"].rstrip(".:!?")
        candidate = path.normpath(raw)
        if path.isabs(raw) and candidate != path.dirname(candidate):
          candidates.append(candidate)
    delivery_list = bullet or (delivery_list and not line.strip()) or (
        declaration and line.rstrip().endswith(":")
    )

  # Keep one copy of each tree and never let an instruction broaden workdir
  # to one of its ancestors (for example, a mount's parent).
  roots = [workdir]
  for candidate in sorted(set(candidates[1:]), key=lambda item: (len(item), item)):
    try:
      if any(path.commonpath((root, candidate)) in (root, candidate) for root in roots):
        continue
    except ValueError:
      continue  # a different drive in a native filesystem test
    roots.append(candidate)
  return tuple(roots)


_WORKSPACE_SNAPSHOT_SCRIPT = r"""
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile

def file_state(path, copy_to=None):
  digest = hashlib.sha256()
  with open(path, "rb") as source:
    if copy_to is None:
      for data in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(data)
    else:
      with open(copy_to, "xb") as target:
        for data in iter(lambda: source.read(1024 * 1024), b""):
          target.write(data)
          digest.update(data)
  return digest.hexdigest()

def require_safe_parent(path):
  parent = os.path.dirname(path)
  while parent != path:
    if os.path.islink(parent):
      raise OSError("snapshot scope has a symlink parent")
    path, parent = parent, os.path.dirname(parent)

def scan(scopes, backup=None, require_primary=True):
  entries = []
  special = []

  def visit(path):
    st = os.lstat(path)
    mode = stat.S_IMODE(st.st_mode)
    if stat.S_ISLNK(st.st_mode):
      link_dir = bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY)
      entries.append([path, "link", mode, [os.readlink(path), link_dir]])
    elif stat.S_ISDIR(st.st_mode):
      if os.path.basename(path) in ("__pycache__", ".pytest_cache"):
        return
      entries.append([path, "dir", mode, None])
      with os.scandir(path) as children:
        names = sorted(entry.name for entry in children)
      for name in names:
        visit(os.path.join(path, name))
    elif stat.S_ISREG(st.st_mode):
      if path.endswith(".pyc"):
        return
      blob = os.path.join(backup, str(len(entries))) if backup is not None else None
      entries.append([path, "file", mode, file_state(path, blob)])
    else:
      special.append([path, mode, stat.S_IFMT(st.st_mode)])

  for index, scope in enumerate(scopes):
    require_safe_parent(scope)
    if os.path.lexists(scope):
      visit(scope)
    elif index == 0 and require_primary:
      raise FileNotFoundError(scope)
  return entries, special

def canonical(entries):
  return json.dumps(entries, separators=(",", ":")).encode("ascii")

def restore(scopes, source, manifest_sha, expected_digest):
  with open(os.path.join(source, "manifest.json"), "rb") as manifest:
    raw = manifest.read()
  if hashlib.sha256(raw).hexdigest() != manifest_sha:
    return False
  entries = json.loads(raw)["entries"]
  expected = {path: kind for path, kind, _, _ in entries}
  for index, (_, kind, _, data) in enumerate(entries):
    if kind == "file":
      blob = os.path.join(source, "files", str(index))
      if os.path.islink(blob) or file_state(blob) != data:
        return False

  current, special = scan(scopes, require_primary=False)
  current_by_path = {item[0]: item[1:] for item in current}
  for path, _, _ in special:
    if path in expected:
      os.unlink(path)
  for path, kind, _, _ in reversed(current):
    if expected.get(path) != kind:
      if kind == "dir":
        shutil.rmtree(path)
      else:
        os.unlink(path)
  for index, (path, kind, mode, data) in enumerate(entries):
    if kind == "dir":
      os.makedirs(path, exist_ok=True)
    elif kind == "link":
      if current_by_path.get(path) != [kind, mode, data]:
        if os.path.islink(path):
          os.unlink(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(data[0], path, target_is_directory=data[1])
    else:
      if current_by_path.get(path) != [kind, mode, data]:
        parent = os.path.dirname(path)
        os.makedirs(parent, exist_ok=True)
        fd, staging = tempfile.mkstemp(prefix=".hl_restore_", dir=parent)
        os.close(fd)
        try:
          shutil.copyfile(os.path.join(source, "files", str(index)), staging)
          os.chmod(staging, mode)
          os.replace(staging, path)
        finally:
          if os.path.exists(staging):
            os.unlink(staging)
  for path, kind, mode, _ in reversed(entries):
    if kind == "dir":
      os.chmod(path, mode)
  restored, _ = scan(scopes)
  return hashlib.sha256(canonical(restored)).hexdigest() == expected_digest

action, roots = sys.argv[1:3]
roots = json.loads(roots)
if action == "digest":
  entries, _ = scan(roots)
  print(hashlib.sha256(canonical(entries)).hexdigest())
elif action == "snapshot":
  destination = sys.argv[3]
  for root in roots:
    try:
      common = os.path.commonpath((destination, root))
    except ValueError:
      continue
    if common == root:
      raise OSError("snapshot storage is inside a protected scope")
  os.mkdir(destination, 0o700)
  keep = False
  try:
    files = os.path.join(destination, "files")
    os.mkdir(files)
    entries, special = scan(roots, files)
    raw = canonical({"entries": entries, "skipped_special": special})
    with open(os.path.join(destination, "manifest.json"), "xb") as manifest:
      manifest.write(raw)
    print(json.dumps({
        "n": sum(kind in ("file", "link") for _, kind, _, _ in entries),
        "digest": hashlib.sha256(canonical(entries)).hexdigest(),
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "skipped_special_count": len(special),
        "skipped_special_samples": [path[:300] for path, _, _ in special[:12]],
    }), flush=True)
    keep = True
  finally:
    if not keep:
      shutil.rmtree(destination, ignore_errors=True)
elif action == "restore":
  if not restore(roots, *sys.argv[3:]):
    sys.exit(4)
"""


def _workspace_command(action: str, scopes: tuple[str, ...], *args: str) -> str:
  parts = (
      "python3", "-c", _WORKSPACE_SNAPSHOT_SCRIPT, action, json.dumps(scopes), *args,
  )
  return "PYTHONDONTWRITEBYTECODE=1 " + shlex.join(parts)


async def _workspace_digest(
    session: taskbridge.Session, scope_dir: str | tuple[str, ...] | None = None
) -> str:
  """Return a fail-closed digest of file content, symlinks and modes."""
  if isinstance(scope_dir, str):
    scopes = (scope_dir,)
  else:
    scopes = scope_dir or _snapshot_scopes(session)
  cmd = _workspace_command("digest", scopes)
  try:
    res = await asyncio.wait_for(session.exec(cmd, 60), timeout=65.0)
    if res.get("exit_code") != 0:
      return ""
    lines = (res.get("output") or "").strip().splitlines()
    candidate = lines[-1] if lines else ""
    return candidate if _HEX64_RE.fullmatch(candidate) else ""
  except taskbridge.Cancelled:
    raise
  except Exception:  # pylint: disable=broad-exception-caught
    return ""


async def _snapshot_workspace_dir(
    session: taskbridge.Session, tag: str
) -> _WorkspaceSnapshot | None:
  """Take a private snapshot without emitting the workspace manifest."""
  scopes = _snapshot_scopes(session)
  snap_dir = f"/tmp/.hl_snap_{tag}_{secrets.token_hex(8)}"
  cmd = _workspace_command("snapshot", scopes, snap_dir)
  snapshot = None
  try:
    res = await asyncio.wait_for(session.exec(cmd, 90), timeout=95.0)
    if res.get("exit_code") == 0:
      data = json.loads((res.get("output") or "").strip().splitlines()[-1])
      digest = str(data["digest"])
      manifest_sha256 = str(data["manifest_sha256"])
      if _HEX64_RE.fullmatch(digest) and _HEX64_RE.fullmatch(manifest_sha256):
        snapshot = _WorkspaceSnapshot(
            snap_dir=snap_dir,
            target=scopes[0],
            scopes=scopes,
            file_count=int(data["n"]),
            manifest_sha256=manifest_sha256,
            pre_digest=digest,
        )
        if data.get("skipped_special_count"):
          await session.log(
              f"snapshot[{tag}]: skipped {data['skipped_special_count']} special"
              f" file(s); samples={data['skipped_special_samples']}"
          )
    return snapshot
  except taskbridge.Cancelled:
    raise
  except Exception:  # pylint: disable=broad-exception-caught
    return None
  finally:
    if snapshot is None:
      await _remove_workspace_backup(session, snap_dir)


async def _restore_workspace_dir(
    session: taskbridge.Session, snap: _WorkspaceSnapshot
) -> bool:
  """Verify the backup before restoring, then verify the restored workspace."""
  cmd = _workspace_command(
      "restore", snap.scopes, snap.snap_dir, snap.manifest_sha256, snap.pre_digest,
  )
  try:
    for _ in range(2):
      try:
        res = await asyncio.wait_for(session.exec(cmd, 90), timeout=95.0)
        if res.get("exit_code") == 0:
          return True
        if res.get("exit_code") == 4:
          return False
      except taskbridge.Cancelled:
        raise
      except Exception:  # pylint: disable=broad-exception-caught
        continue
    return False
  finally:
    await _cleanup_snapshot_dir(session, snap)


async def _remove_workspace_backup(session: taskbridge.Session, snap_dir: str) -> None:
  try:
    cmd = "rm -rf -- " + shlex.quote(snap_dir)
    await asyncio.wait_for(session.exec(cmd, 5), timeout=10.0)
  except Exception:  # pylint: disable=broad-exception-caught
    pass


async def _cleanup_snapshot_dir(
    session: taskbridge.Session, snap: _WorkspaceSnapshot | None
) -> None:
  if snap is not None:
    await _remove_workspace_backup(session, snap.snap_dir)


def _step_down_effort(level: str) -> str:
  return "medium" if level.lower() == "high" else level


async def _check_audit_integrity(
    session: taskbridge.Session,
    role_name: str,
    snap: _WorkspaceSnapshot | None,
    fallback_digest: str | None,
) -> bool:
  if snap is None:
    return bool(fallback_digest and fallback_digest == await _workspace_digest(session))
  post_digest = await _workspace_digest(session, scope_dir=snap.scopes)
  if post_digest == snap.pre_digest:
    await _cleanup_snapshot_dir(session, snap)
    return True
  restored = await _restore_workspace_dir(session, snap)
  await session.log(
      f"phase[{role_name}]: WARNING [AUDITOR-INTEGRITY-FAILED]"
      f" pre/post content digest mismatch or unreadable; restored={restored}"
  )
  return False


def _adjudicate_audit(
    verdict: str, *, completed: bool, integrity_ok: bool, restricted: bool,
    round_num: int,
) -> AuditVerdict:
  result = _parse_audit_verdict(verdict, completed=completed, round_num=round_num)
  if integrity_ok or (restricted and result.critical_tags):
    return result
  return _parse_audit_verdict(verdict, completed=False, round_num=round_num)


async def solve(session: taskbridge.Session) -> str:
  """Runs the V3.5 4-phase engineering harness on a PLE task session."""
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
    mcp_note = bootstrap.finalize_mcp_registration()
    await session.log(
        f"bootstrap: connect_mcp timed out after {mcp_to:.0f}s; continuing with"
        f" {len(bootstrap.mcp)} connected MCP tool(s)"
    )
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

  # Phase 1: Read-only Reconnaissance & Specification Brief (snapshot-protected)
  recon_snap = await _snapshot_workspace_dir(session, "recon")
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
  if recon_snap is None:
    recon.restrict_to_local_readers()
  try:
    brief = await recon.run_phase(
        recon.read_only_system(prompts.RECON_SYSTEM, prompts.RESTRICTED_RECON_SYSTEM),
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
    if recon_snap is not None:
      post_recon_dig = await _workspace_digest(session, scope_dir=recon_snap.scopes)
      if not post_recon_dig or post_recon_dig != recon_snap.pre_digest:
        r_ok = await _restore_workspace_dir(session, recon_snap)
        await session.log(
            f"phase[RECON]: WARNING workspace digest changed during read-only RECON;"
            f" restored={r_ok}"
        )
      else:
        await _cleanup_snapshot_dir(session, recon_snap)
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
  # Only the immediate pre-fix state is eligible for rollback, and only
  # verification of a regression can justify restoring it. Never restore a
  # state whose audit found a critical issue.
  auditor: PhaseAgent | None = None
  pending_fix_snap: _WorkspaceSnapshot | None = None
  pending_prev_summary: str = ""
  pending_had_critical = False

  async def _settle_pending_fix(regression: AuditVerdict | None = None) -> bool:
    nonlocal pending_fix_snap, summary
    snap, pending_fix_snap = pending_fix_snap, None
    if snap is None:
      return False
    if pending_had_critical or regression is None or not regression.regression_tags:
      await _cleanup_snapshot_dir(session, snap)
      return False
    restored = await _restore_workspace_dir(session, snap)
    await session.log(
        f"phase[ROLLBACK]: confirmed regression after the latest fix"
        f" (audit round {regression.round_num}); snapshot_restored={restored}"
    )
    if restored:
      summary = pending_prev_summary
    else:
      summary = (
          (summary or pending_prev_summary or session.final_message)
          + "\n\n[WARNING: rollback failed after a confirmed regression;"
          " the disk workspace may retain unverified edits.]"
      )
    session.final_message = summary
    return True

  try:
    for round_idx in range(1, MAX_AUDIT_ROUNDS + 1):
      rem = session.time_left()
      if rem is not None and rem < MIN_PHASE_SEC * 2:
        await session.log(
            f"phase[AUDITOR]: skipped round {round_idx} (remaining {rem:.0f}s)"
        )
        break

      aud_snap = await _snapshot_workspace_dir(session, f"aud_r{round_idx}")
      fallback_digest = None
      if aud_snap is None:
        await session.log(
            f"phase[AUDITOR-{round_idx}]: WARNING [AUDITOR-SNAPSHOT-FAILED]"
            " using restricted local read-only tools"
        )
        fallback_digest = await _workspace_digest(session)

      audit_slice = (
          None if rem is None else time.monotonic() + min(rem * 0.45, 1800.0)
      )
      reuse_auditor = (
          auditor is not None
          and round_idx > 1
          and auditor.prompt_tokens <= AUDITOR_REUSE_MAX_TOKENS
          and auditor._snapshot_restricted == (aud_snap is None)
      )
      fresh_audit_prompt = (
          f"## Original Task Instruction\n{session.instruction}\n\n"
          f"## Phase 1 Execution Brief\n{brief}\n\n"
          f"## Lead Engineer Delivery Summary (Round {round_idx})\n{summary}\n\n"
          "Independently audit every deliverable directly against raw source"
          " files on disk now (a polished summary or passing arithmetic is NOT"
          " sufficient without independent checks and applicable adversarial"
          " probes within the available tool scope). Never start Evidence"
          " Summary lines with bracketed severity tags; put any HOLD or memo"
          " quality note above the verdict and use the required verdict format."
      )
      if reuse_auditor and auditor is not None:
        auditor.role_name = f"AUDITOR-{round_idx}"
        auditor.deadline_epoch = audit_slice
        auditor.set_effort(AUDIT_EFFORT)
        audit_prompt = (
            f"## Updated Lead Engineer Delivery Summary (Round {round_idx})\n"
            f"{summary}\n\n"
            "Re-verify every prior fix item directly on disk, repeating the"
            " applicable available checks, and confirm no regressions were"
            " introduced. In `hl-verdict`, use exactly `OPEN` or `RESOLVED`"
            " as the item status. Other values are treated as `OPEN`. Put"
            " the evidence in `summary`. Keep"
            " bracketed severity tags out of evidence headings and any HOLD"
            " or memo quality note above the verdict."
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
        if aud_snap is None:
          auditor.restrict_to_local_readers()
        audit_prompt = fresh_audit_prompt
        audit_sys = auditor.read_only_system(
            prompts.AUDITOR_SYSTEM, prompts.RESTRICTED_AUDITOR_SYSTEM,
        )

      audit_max_turns = (
          min(AUDITOR_MAX_TURNS, 30) if round_idx == MAX_AUDIT_ROUNDS else AUDITOR_MAX_TURNS
      )
      verdict = ""
      audit_degraded = False
      aud_integrity_ok = False
      try:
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
            if aud_snap is None:
              auditor.restrict_to_local_readers()
            try:
              verdict = await auditor.run_phase(
                  auditor.read_only_system(
                      prompts.AUDITOR_SYSTEM, prompts.RESTRICTED_AUDITOR_SYSTEM,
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
      finally:
        aud_integrity_ok = await _check_audit_integrity(
            session, f"AUDITOR-{round_idx}", aud_snap, fallback_digest
        )

      if audit_degraded:
        break

      verdict_obj = _adjudicate_audit(
          verdict,
          completed=auditor._last_phase_clean_finish,
          integrity_ok=aud_integrity_ok,
          restricted=aud_snap is None and not fallback_digest,
          round_num=round_idx,
      )
      await session.log(
          f"phase[AUDITOR-{round_idx}]: status={verdict_obj.status}"
          f" completed={verdict_obj.completed} integrity_ok={aud_integrity_ok}"
          f" crits={len(verdict_obj.critical_tags)} preview={verdict[:300]}"
      )
      if await _settle_pending_fix(verdict_obj if aud_integrity_ok else None):
        break

      if verdict_obj.status == "INCONCLUSIVE":
        await session.log(
            f"phase[AUDITOR-{round_idx}]: inconclusive/incomplete verdict;"
            " retaining the latest deliverables"
        )
        break

      if verdict_obj.status == "PASS":
        await session.log(f"phase[AUDITOR-{round_idx}]: PASSED")
        break

      rem_after = session.time_left()
      if round_idx == MAX_AUDIT_ROUNDS and not verdict_obj.critical_tags:
        await session.log(
            f"phase[AUDITOR-{round_idx}]: residual"
            + (
                " UNVERIFIED-only [HIGH]"
                if verdict_obj.unverified_only_high
                else " non-critical"
            )
            + " items only; concluding cleanly without unverified final edit"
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

      # A critical baseline is already known unfit for rollback. A restricted
      # audit can still supply a concrete critical fix when copying it fails.
      new_snap = await _snapshot_workspace_dir(session, f"fix_r{round_idx}")
      if new_snap is None and not verdict_obj.critical_tags:
        await session.log(
            f"phase[ENGINEER-FIX-{round_idx}]: snapshot failed; refusing unguarded"
            " workspace mutation"
        )
        break
      pending_fix_snap = new_snap
      pending_prev_summary = summary or session.final_message
      pending_had_critical = bool(verdict_obj.critical_tags)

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

      prev_msg_len = len(engineer.messages)
      fix_succeeded = False
      try:
        updated = await engineer.run_phase(
            "",
            fix_prompt,
            continue_existing=True,
            update_final_message=True,
            max_turns=FIX_MAX_TURNS,
        )
        if updated and updated.strip() and engineer._last_phase_clean_finish:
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
            if updated and updated.strip() and engineer._last_phase_clean_finish:
              summary = updated
              fix_succeeded = True
          except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as exc2:
            await session.log(
                f"phase[ENGINEER-FIX-{round_idx}]: degraded after retry"
                f" ({type(exc2).__name__}); retaining unverified edits"
            )
            break
        else:
          await session.log(
              f"phase[ENGINEER-FIX-{round_idx}]: degraded ({type(exc).__name__});"
              " retaining unverified edits"
          )
          break

      if not fix_succeeded:
        await session.log(
            f"phase[ENGINEER-FIX-{round_idx}]: did not finish cleanly;"
            " retaining unverified edits"
        )
        break

      # Make a final verification attempt after the emergency critical fix.
      if round_idx == MAX_AUDIT_ROUNDS:
        rem_recheck = session.time_left()
        if rem_recheck is None or rem_recheck >= MIN_PHASE_SEC:
          recheck_role = f"AUDITOR-{round_idx}-RECHECK"
          recheck_deadline = (
              None
              if rem_recheck is None
              else time.monotonic() + min(rem_recheck - DONE_RESERVE_SEC, 600.0)
          )
          rc_snap = await _snapshot_workspace_dir(session, f"recheck_r{round_idx}")
          rc_fallback_digest = await _workspace_digest(session) if rc_snap is None else None
          rc_reuse = auditor._snapshot_restricted == (rc_snap is None)
          rc_system = ""
          if rc_reuse:
            auditor.role_name = recheck_role
            auditor.deadline_epoch = recheck_deadline
          else:
            auditor = PhaseAgent(
                session,
                role_name=recheck_role,
                read_only=True,
                shared_mcp=shared_mcp,
                shared_tools=shared_tools,
                mcp_note=mcp_note,
                deadline_epoch=recheck_deadline,
                reasoning_effort=AUDIT_EFFORT,
                caps=caps,
            )
            if rc_snap is None:
              auditor.restrict_to_local_readers()
            rc_system = auditor.read_only_system(
                prompts.AUDITOR_SYSTEM, prompts.RESTRICTED_AUDITOR_SYSTEM,
            )
          rc_integrity_ok = False
          recheck_verdict = ""
          rc_degraded = False
          try:
            try:
              recheck_verdict = await auditor.run_phase(
                  rc_system,
                  ("" if rc_reuse else f"## Prior Critical Audit Findings\n{verdict}\n\n")
                  + f"## Post-Emergency-Fix Delivery Summary\n{summary}\n\n"
                  "Repeat the applicable available checks on the modified deliverables"
                  " to confirm the critical blocker is resolved with zero"
                  " regressions. Use exactly `OPEN` or `RESOLVED` for each"
                  " verdict item status. Other values are treated as `OPEN`."
                  " Put the evidence in `summary`. Keep"
                  " bracketed severity tags out of evidence headings and any"
                  " HOLD note above the verdict.",
                  continue_existing=rc_reuse,
                  update_final_message=False,
                  max_turns=min(15, AUDITOR_MAX_TURNS),
              )
            except (engine.openai.OpenAIError, engine.StreamCut) + engine._TRANSPORT_ERRORS as rc_exc:
              await session.log(
                  f"phase[AUDITOR-{round_idx}-RECHECK]: degraded"
                  f" ({type(rc_exc).__name__})"
              )
              rc_degraded = True
          finally:
            rc_integrity_ok = await _check_audit_integrity(
                session, auditor.role_name, rc_snap, rc_fallback_digest
            )
          if not rc_degraded:
            rc_obj = _adjudicate_audit(
                recheck_verdict,
                completed=auditor._last_phase_clean_finish,
                integrity_ok=rc_integrity_ok,
                restricted=rc_snap is None and not rc_fallback_digest,
                round_num=round_idx,
            )
            await session.log(
                f"phase[AUDITOR-{round_idx}-RECHECK]: status={rc_obj.status}"
                f" integrity_ok={rc_integrity_ok} preview={recheck_verdict[:300]}"
            )
  finally:
    await _settle_pending_fix()

  return summary or session.final_message or "(completed without summary)"


if __name__ == "__main__":
  taskbridge.run(solve)
