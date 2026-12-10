# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Deterministic read-only engineering audit primitives for the task container.

All three tools (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`)
are domain-general, offline, workspace-confined, and read-only on deliverable
paths: temporary recalculation happens exclusively inside isolated per-step
subdirectories under `/tmp/`, and every embedded script enforces a strict 80 KiB
compact JSON output cap so container stdout limits never corrupt JSON payloads.

Pure-Python core functions (`audit_register_rows`, `audit_csi_spec_paragraphs`)
are exposed at module level so unit tests can exercise them directly.
"""

from __future__ import annotations

import base64
from decimal import Decimal, InvalidOperation
import json
import math
import posixpath
import re
from typing import Any

import engine

AUDIT_TOOLS = [
    engine.tool(
        "inspect_xlsx_live",
        "Deterministically audit an Excel (.xlsx) workbook using headless"
        " LibreOffice recalculation on an isolated /tmp copy: inventories"
        " original formulas (including ArrayFormula/DataTableFormula) before"
        " conversion, checks uncached disk formulas, lost formulas after"
        " recalculation, cell error types (#REF!, #DIV/0!, #VALUE!, #NAME?,"
        " #N/A, #NUM!, #SPILL!, Err:*), hardcoded values in total/calculated"
        " rows/columns, and runs bounded per-input-sheet perturbation to verify"
        " live propagation. Strictly read-only on target file.",
        ["path"],
        path={
            "type": "string",
            "description": "Path to the .xlsx workbook inside the container.",
        },
        require_live_formulas={
            "type": "boolean",
            "description": (
                "If true (default), run input-sheet perturbation propagation"
                " checks. Set false only when the brief requires static values."
            ),
        },
    ),
    engine.tool(
        "inspect_ifc_3d",
        "Deterministically audit an IFC 3D model on disk: checks allowlisted"
        " schema/EXPRESS rules from an isolated /tmp working directory, project"
        " length units, full 2D profile curve vertices (OuterCurve, InnerCurves,"
        " IndexedPolyCurve), complete geometry coverage (expected Body vs"
        " meshed elements), dual BVH mesh clashes (penetration > tol AND"
        " touching contacts via allow_touching=True with intentional IFC"
        " port/opening connections separated), spatial-indexed stacked-run"
        " vertical clearance, FFL-relative clear-height & plenum checks, and"
        " sprinkler obstruction clearance. Note: generator_script re-execution"
        " is permitted only in Engineer mode (blocked in read-only Auditor).",
        ["ifc_path"],
        ifc_path={
            "type": "string",
            "description": "Path to the delivered .ifc file to audit on disk.",
        },
        generator_script={
            "type": "string",
            "description": (
                "Engineer-only optional path to a Python script to re-run into"
                " /tmp for determinism comparison against ifc_path. Blocked in"
                " read-only Auditor phases."
            ),
        },
        check_determinism={
            "type": "boolean",
            "description": (
                "Engineer-only: when generator_script is given, run twice under"
                " distinct PYTHONHASHSEED values and compare SHA-256 hashes."
            ),
        },
        clash_tolerance_mm={
            "type": "number",
            "description": (
                "Penetration tolerance in mm for hard intersection clashes"
                " (default 2.0)."
            ),
        },
        clear_height_min_mm={
            "type": "number",
            "description": (
                "Minimum overhead clear height above FFL in mm (default 2600)."
            ),
        },
        ffl_mm={
            "type": "number",
            "description": (
                "Optional Finished Floor Level elevation in mm (default 0.0,"
                " or lowest IfcBuildingStorey elevation when omitted)."
            ),
        },
        stack_headroom_min_mm={
            "type": "number",
            "description": (
                "Minimum vertical clear gap in mm between XY-overlapping"
                " distribution runs (default 300)."
            ),
        },
        upper_boundary_z_mm={
            "type": "number",
            "description": (
                "Optional upper limiting elevation in mm (e.g. beam soffit or"
                " exclusion plane)."
            ),
        },
        underfloor_bounds_mm={
            "type": "array",
            "items": {"type": "number"},
            "description": (
                "Optional [z_slab_top_mm, z_access_floor_bot_mm] bounds for"
                " under-floor plenum audit (must satisfy z_slab < z_floor)."
            ),
        },
        script_timeout_sec={
            "type": "integer",
            "description": (
                "Timeout in seconds for Engineer-only generator_script"
                " execution (default 120, range 10..240)."
            ),
        },
    ),
    engine.tool(
        "scan_corpus_obligations",
        "Read-only workspace corpus crawler and compliance auditor. Mode 1"
        " (default): inventories project files (PDF, DOCX, XLSX, CSV, EML, TXT,"
        " MD, SEC, JSON, XML, IFC PropertySets, DXF notes/paperspace), reports"
        " extraction status per file and inventory completeness, classifies"
        " ACTIVE vs ARCHIVE_SUPERSEDED/TEMPLATE/LIBRARY, and indexes"
        " obligations. Mode 2 (register_path given): audits constraint register"
        " coverage and precision against corpus documents (excluding the"
        " register itself from evidence). Mode 3 (spec_docx_path given): audits"
        " CSI MasterFormat .docx reference parity, prohibited patterns, TOC"
        " cross-references, submittal codes, and XML formatting.",
        [],
        root_dir={
            "type": "string",
            "description": (
                "Workspace directory to scan (default '.' = session workdir)."
            ),
        },
        register_path={
            "type": "string",
            "description": (
                "Optional path to a constraint register (.xlsx or .csv) for"
                " Mode 2 bidirectional recall & precision audit."
            ),
        },
        spec_docx_path={
            "type": "string",
            "description": (
                "Optional path to a CSI MasterFormat .docx specification for"
                " Mode 3 reference parity, prohibition, and cross-ref audit."
            ),
        },
        project_toc={
            "type": "object",
            "description": (
                "Optional mapping of CSI section number -> exact uppercase"
                " title (e.g. {'26 05 73': 'POWER SYSTEM STUDIES'}) for Mode 3"
                " cross-reference title verification."
            ),
        },
        prohibited_patterns={
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Optional additional regex patterns prohibited inside"
                " spec_docx_path (Mode 3; merged with mandatory defaults)."
            ),
        },
        max_numbers_per_row={
            "type": "integer",
            "description": (
                "Optional row-level numeric token warning threshold for Mode 2"
                " (default 8; align with project brief when specified)."
            ),
        },
    ),
]
AUDIT_TOOL_NAMES = frozenset(t["function"]["name"] for t in AUDIT_TOOLS)

# Pure-Python regexes shared by local unit tests and container payloads.
THOUSANDS_COMMA_RE = re.compile(r"(?<!\w)\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\w)")
NUMERIC_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])[-−]?\d+(?:\.\d+)?")
FUSED_HYPHEN_NUM_RE = re.compile(
    r"(?:[A-Za-z]-\d+(?:\.\d+)?|\b\d+\s*ft-\d+\s*in\b|(?<=\s)-\s+\d+(?:\.\d+)?)"
)
GUID_OR_ID_RE = re.compile(
    r"(?:^|[\s(])#\d+\b"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|(?<![A-Za-z0-9_$])[0-3][0-9A-Za-z_$]{21}(?![A-Za-z0-9_$])",
    re.I,
)
COUNT_ONLY_RE = re.compile(
    r"^\s*\d+\s+(?:panels?|frames?|openings?|units?|rows?|sheets?|items?|"
    r"elements?|objects?|instances?|doors?|columns?|beams?|piers?|walls?)\s*$",
    re.I,
)
PLACEHOLDER_RE = re.compile(
    r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER)\b", re.I
)
# Require at least one digit in the standard designation so generic org names
# like "ASTM INTERNATIONAL" are never captured as standard citations.
STD_REF_RE = re.compile(
    r"\b(?:ANSI/(?:IES|IEEE|NEMA|NFPA|UL|ASME|ASHRAE|TIA)|"
    r"AEIC|ANSI|ASHRAE|ASME|ASTM|AWS|CSA|EIA|FCC|ICEA|IEC|IEEE|IES|ISO|"
    r"MSS|NEMA|NETA|NFPA|SSPC|TIA|UFM|UFC|UL)"
    r"\s+(?=[A-Z0-9.\-–—/\s]*\d)"
    r"[A-Z0-9]+(?:[.\-–—/][A-Z0-9]+)*(?:\s+\d+(?:[.\-–—/][A-Z0-9]+)*)?\b"
)
CSI_XREF_RE = re.compile(
    r"\bSection\s+(\d{2}\s+\d{2}\s+\d{2}(?:\.\d{2})?)(?:\s+([A-Z0-9][A-Z0-9\s/\-,&()]+?))?"
    r"(?=[.;,\n]|(?:\s+(?:and|or|for|in|to|as|is|are|applies|apply|paragraph|"
    r"part|regarding)\b)|$)",
    re.I,
)
BRACKET_RE = re.compile(r"\[[^\]]{1,120}\]")
FUSED_WORD_RE = re.compile(
    r"(?:\b(?:for|to|of|at|in|by|is|as|and)\d+\b|[a-z],[A-Za-z])"
)
DEFAULT_PROHIBITED_SPEC_PATTERNS = [
    r"\bUFC\s+\d+[\-–—]\d+[\-–—]\d+\b",
    r"\bSPECIFIER\s+NOTE\b",
    r"\*{3,}",
]

_FORBIDDEN_ROOT_PREFIXES = (
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/root",
    "/opt/harness",
)


def _is_forbidden_path(path: str, workdir: str | None = None) -> bool:
  """Rejects sensitive system paths, harness internals, and escapes outside workdir."""
  norm = posixpath.normpath(path.replace("\\", "/"))
  for pref in _FORBIDDEN_ROOT_PREFIXES:
    if norm == pref or norm.startswith(pref + "/"):
      return True
  parts = [p for p in norm.split("/") if p]
  if "artifacts" in parts and (not workdir or not norm.startswith(posixpath.normpath(workdir.replace("\\", "/")))):
    return True
  if workdir:
    w_norm = posixpath.normpath(workdir.replace("\\", "/"))
    if w_norm != "/":
      in_work = norm == w_norm or norm.startswith(w_norm + "/")
      in_tmp = norm == "/tmp" or norm.startswith("/tmp/")
      if not (in_work or in_tmp):
        return True
  return False


def _reject_bool_number(
    val: Any,
    name: str,
    *,
    allow_none: bool = False,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float | None:
  if val is None:
    if allow_none:
      return None
    raise ValueError(f"{name} cannot be null")
  if isinstance(val, bool) or not isinstance(val, (int, float)):
    raise ValueError(f"{name} must be a number, got {type(val).__name__}")
  fval = float(val)
  if not math.isfinite(fval):
    raise ValueError(f"{name} must be finite, got {val!r}")
  if min_val is not None and fval < min_val:
    raise ValueError(f"{name} must be >= {min_val}, got {fval}")
  if max_val is not None and fval > max_val:
    raise ValueError(f"{name} must be <= {max_val}, got {fval}")
  return fval


def _norm_std_ref(raw: str) -> str:
  """Normalizes dashes and internal whitespace in a standard citation."""
  s = re.sub(r"[\u2010-\u2015\u2212]", "-", raw.strip())
  s = re.sub(r"\s+", " ", s)
  return s.upper()


def _extract_signed_decimals(text: str) -> set[Decimal]:
  """Extracts exact signed Decimal numbers from text (handling commas/unicode minus)."""
  out: set[Decimal] = set()
  cleaned = text.replace("\u2212", "-")
  for m in re.finditer(r"(?<![A-Za-z0-9_])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?", cleaned):
    raw = m.group(0).replace(",", "")
    try:
      out.add(Decimal(raw).normalize())
    except InvalidOperation:
      pass
  return out


def _safe_str(val: Any) -> str:
  """Stringifies cell value while preserving numeric 0 (never treating 0 as empty)."""
  if val is None:
    return ""
  return str(val).strip()


def audit_register_rows(
    rows: list[dict[str, Any]],
    active_docs: dict[str, str],
    superseded_docs: dict[str, str] | None = None,
    row_cap_warn: int = 380,
    max_numbers_per_row: int = 8,
    max_numbers_in_value: int = 6,
) -> dict[str, Any]:
  """Pure-Python bidirectional precision & recall audit on register rows."""
  superseded_docs = superseded_docs or {}

  def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

  active_keys = {
      rel: (_norm_key(posixpath.basename(rel)), _norm_key(rel))
      for rel in active_docs
  }
  sup_keys = {
      rel: (_norm_key(posixpath.basename(rel)), _norm_key(rel))
      for rel in superseded_docs
  }

  def _best_doc_match(
      doc_field: str, mapping: dict[str, tuple[str, str]]
  ) -> tuple[str | None, float]:
    dn = _norm_key(doc_field)
    if not dn:
      return None, 0.0
    d_tokens = [t for t in dn.split() if len(t) >= 2]
    best, best_score = None, 0.0
    for rel, (base_k, full_k) in mapping.items():
      stem_k = re.sub(
          r"\s+(pdf|docx|xlsx|csv|txt|md|eml|ifc|dxf|json|xml|sec)$",
          "",
          base_k,
      )
      if dn == base_k or dn == stem_k or dn == full_k:
        score = 2.0 + len(stem_k) / 1000.0
      elif len(dn) >= 4 and (dn in full_k or stem_k in dn):
        score = 1.0 + len(stem_k) / 1000.0
      else:
        f_tokens = set(full_k.split())
        if not d_tokens:
          continue
        overlap = sum(1 for t in d_tokens if t in f_tokens)
        score = overlap / max(len(d_tokens), 1)
        if score < 0.6:
          continue
      if score > best_score:
        best, best_score = rel, score
    return best, best_score

  cited_active: set[str] = set()
  findings: list[dict[str, Any]] = []
  non_empty_rows = 0

  for idx, row in enumerate(rows, 1):
    rnum = row.get("row_num", idx)
    doc_s = _safe_str(row.get("document"))
    clause_s = _safe_str(row.get("clause"))
    req_s = _safe_str(row.get("requirement"))
    val_s = _safe_str(row.get("value"))
    all_text = " ".join(
        _safe_str(v) for k, v in row.items() if k != "row_num"
    )

    if not (doc_s or clause_s or req_s or val_s):
      continue
    non_empty_rows += 1

    # 1. Resolve simultaneously across active AND archive so exact archive
    #    citations are never masked by a weaker fuzzy active match (H24).
    ma, sa = _best_doc_match(doc_s, active_keys)
    ms, ss = _best_doc_match(doc_s, sup_keys)
    matched_active, matched_sup = None, None
    if ms and ss > sa:
      matched_sup = ms
    elif ma:
      matched_active = ma
    elif ms:
      matched_sup = ms

    if matched_sup:
      findings.append({
          "row": rnum,
          "code": "SUPERSEDED_OR_NON_GOVERNING_DOC",
          "detail": f"document={doc_s!r} matches archived/superseded {matched_sup}",
      })
    elif matched_active:
      cited_active.add(matched_active)
    elif doc_s:
      findings.append({
          "row": rnum,
          "code": "UNRESOLVED_DOC",
          "detail": f"document={doc_s!r} did not match any active workspace file",
      })

    # 2. Multi-document or multi-clause overload
    if ";" in doc_s:
      findings.append({
          "row": rnum,
          "code": "MULTI_DOC_OR_CLAUSE_OVERLOAD",
          "detail": f"multiple documents bundled in one row: {doc_s[:80]!r}",
      })
    clause_parts = [
        p.strip()
        for p in re.split(r"[;,]|(?:\band\b)", clause_s, flags=re.I)
        if p.strip()
    ]
    if len(clause_parts) > 2:
      findings.append({
          "row": rnum,
          "code": "MULTI_DOC_OR_CLAUSE_OVERLOAD",
          "detail": f"{len(clause_parts)} clauses bundled in one row: {clause_s[:80]!r}",
      })

    # 3. GUID / STEP instance ID cited as clause
    if GUID_OR_ID_RE.search(clause_s):
      findings.append({
          "row": rnum,
          "code": "INSTANCE_ID_OR_GUID_AS_CLAUSE",
          "detail": f"clause looks like an instance ID/GUID: {clause_s[:60]!r}",
      })

    # 4. Thousands-separator commas anywhere in row
    commas = THOUSANDS_COMMA_RE.findall(all_text)
    if commas:
      findings.append({
          "row": rnum,
          "code": "THOUSANDS_COMMA",
          "detail": f"thousands-separator commas in numbers: {commas[:5]}",
      })

    # 5. Full-row & value number-count caps
    val_nums = NUMERIC_TOKEN_RE.findall(val_s)
    row_nums = NUMERIC_TOKEN_RE.findall(all_text)
    if len(val_nums) > max_numbers_in_value or len(row_nums) > max_numbers_per_row:
      findings.append({
          "row": rnum,
          "code": "NUMBER_COUNT_EXCEEDED",
          "detail": (
              f"value has {len(val_nums)} numbers (cap {max_numbers_in_value}),"
              f" full row has {len(row_nums)} numbers (cap {max_numbers_per_row})"
          ),
      })

    # 6. Ambiguous fused hyphens in value
    hyphens = FUSED_HYPHEN_NUM_RE.findall(val_s)
    if hyphens:
      findings.append({
          "row": rnum,
          "code": "AMBIGUOUS_HYPHEN_NUMBER",
          "detail": f"hyphenated token may parse as negative number: {hyphens[:4]}",
      })

    # 7. Collapsed count-only row
    if COUNT_ONLY_RE.match(val_s):
      findings.append({
          "row": rnum,
          "code": "COLLAPSED_COUNT_ROW",
          "detail": f"value records only a bare count without physical parameter: {val_s!r}",
      })

    # 8. Placeholders / generic labels
    ph = PLACEHOLDER_RE.findall(all_text)
    if ph:
      findings.append({
          "row": rnum,
          "code": "PLACEHOLDER_OR_GENERIC",
          "detail": f"placeholder text: {ph[:4]}",
      })

    # 9-10. Boundary-safe clause lookup & signed-Decimal value check (H25)
    if matched_active and clause_s:
      doc_txt = active_docs[matched_active]
      if doc_txt:
        c_tokens = re.findall(
            r"(?:Pset_[A-Za-z0-9_]+|"
            r"(?:Section|Clause|Article|Table|Note|Part)\s+[A-Za-z0-9.\-]+|"
            r"\b\d+(?:\.\d+){1,3}\b|"
            r"§\s*\d+(?:\.\d+)*)",
            clause_s,
            re.I,
        )
        found_positions: list[int] = []
        missing_toks: list[str] = []
        for tok in c_tokens[:4]:
          clean_tok = tok.lstrip("§").strip().lower()
          rx = re.compile(
              r"(?<![A-Za-z0-9.])" + re.escape(clean_tok) + r"(?![A-Za-z0-9.])",
              re.I,
          )
          m_pos = rx.search(doc_txt)
          if m_pos:
            found_positions.append(m_pos.start())
          else:
            missing_toks.append(tok)
        if c_tokens and not found_positions:
          findings.append({
              "row": rnum,
              "code": "CLAUSE_NOT_FOUND",
              "detail": f"clause tokens {missing_toks[:3]} not found in {matched_active}",
          })
        elif found_positions and val_nums:
          fpos = found_positions[0]
          window = doc_txt[max(0, fpos - 600) : fpos + 1800]
          win_decs = _extract_signed_decimals(window)
          missing_vals: list[str] = []
          checked = 0
          for num_str in val_nums[:4]:
            raw_clean = num_str.replace("\u2212", "-")
            try:
              dv = Decimal(raw_clean).normalize()
            except InvalidOperation:
              continue
            if dv in (Decimal("0"), Decimal("1"), Decimal("2")):
              continue
            checked += 1
            if dv not in win_decs:
              missing_vals.append(num_str)
          if checked > 0 and len(missing_vals) == checked:
            findings.append({
                "row": rnum,
                "code": "CROSS_CLAUSE_VALUE_MISMATCH",
                "detail": (
                    f"signed values {missing_vals[:3]} not near clause"
                    f" {clause_s[:40]!r} in {matched_active}"
                ),
            })

  if non_empty_rows > row_cap_warn:
    findings.append({
        "row": 0,
        "code": "ROW_CAP_RISK",
        "detail": f"{non_empty_rows} rows exceeds configured cap warning ({row_cap_warn})",
    })

  zero_citation = sorted(set(active_docs.keys()) - cited_active)
  total_active = len(active_docs)
  cov_pct = (
      round(100.0 * len(cited_active) / total_active, 1)
      if total_active > 0
      else None
  )
  counts_by_code: dict[str, int] = {}
  for f in findings:
    counts_by_code[f["code"]] = counts_by_code.get(f["code"], 0) + 1

  return {
      "rows_read": len(rows),
      "rows_audited": non_empty_rows,
      "active_files_total": total_active,
      "active_files_cited": len(cited_active),
      "active_file_coverage_pct": cov_pct,
      "zero_citation_active_files": zero_citation[:40],
      "zero_citation_omitted_count": max(0, len(zero_citation) - 40),
      "precision_issue_count": len(findings),
      "precision_counts_by_code": counts_by_code,
      "precision_findings": findings[:40],
      "precision_findings_omitted": max(0, len(findings) - 40),
  }


def audit_csi_spec_paragraphs(
    paragraphs: list[str],
    *,
    filename: str = "",
    project_toc: dict[str, str] | None = None,
    prohibited_patterns: list[str] | None = None,
    expected_submittal_codes: set[str] | None = None,
) -> dict[str, Any]:
  """Pure-Python CSI MasterFormat specification hygiene audit."""
  full = "\n".join(paragraphs)
  articles: list[tuple[str, str]] = []
  cur, buf = "_HEADER", []
  for p in paragraphs:
    if re.match(r"^(?:PART\s+[123]\b|\d+\.\d+(?:\.\d+)*\s+[A-Z])", p):
      articles.append((cur, "\n".join(buf)))
      cur, buf = p, [p]
    else:
      buf.append(p)
  articles.append((cur, "\n".join(buf)))

  ref_chunks = [
      txt for hdr, txt in articles if re.match(r"^1\.\d+\s+REFERENCES\b", hdr, re.I)
  ]
  body_chunks = [
      txt for hdr, txt in articles if not re.match(r"^1\.\d+\s+REFERENCES\b", hdr, re.I)
  ]
  has_refs_article = bool(ref_chunks)
  listed = {_norm_std_ref(m.group(0)) for m in STD_REF_RE.finditer("\n".join(ref_chunks))}
  cited = {_norm_std_ref(m.group(0)) for m in STD_REF_RE.finditer("\n".join(body_chunks))}

  # Always merge mandatory defaults with any caller-supplied patterns (M37).
  pats = list(DEFAULT_PROHIBITED_SPEC_PATTERNS)
  if prohibited_patterns:
    for p in prohibited_patterns:
      if p not in pats:
        pats.append(p)
  prohibited_hits: dict[str, list[str]] = {}
  invalid_patterns: list[str] = []
  for pat in pats:
    try:
      rx = re.compile(pat, re.I)
    except re.error as exc:
      invalid_patterns.append(f"{pat!r}: {exc}")
      continue
    hits = sorted({m.group(0) for m in rx.finditer(full)})
    if hits:
      prohibited_hits[pat] = hits[:15]

  def _norm_sec_num(s: str) -> str:
    digits = re.sub(r"\s+", "", s.strip())
    if len(digits) == 6 and digits.isdigit():
      return f"{digits[:2]} {digits[2:4]} {digits[4:6]}"
    return re.sub(r"\s+", " ", s.strip())

  norm_toc = {_norm_sec_num(k): str(v).strip().upper() for k, v in (project_toc or {}).items()}
  xref_issues: list[str] = []
  div_prefix = ""
  m_div = re.search(r"(?:^|[^0-9])(\d{2})[\s_-]?\d{2}[\s_-]?\d{2}(?:[^0-9]|$)", posixpath.basename(filename))
  if m_div:
    div_prefix = m_div.group(1)
  for m in CSI_XREF_RE.finditer(full):
    sec_num = _norm_sec_num(m.group(1))
    cited_title = (m.group(2) or "").strip()
    if sec_num in norm_toc:
      req_title = norm_toc[sec_num]
      if cited_title and cited_title.upper() != req_title:
        xref_issues.append(
            f"Section {sec_num}: got {cited_title!r}, expected {req_title!r}"
        )
    elif norm_toc and div_prefix and sec_num.startswith(div_prefix):
      xref_issues.append(
          f"Dangling same-division reference to excluded Section {sec_num}"
      )

  sub_chunks = [
      txt for hdr, txt in articles if re.match(r"^1\.\d+\s+SUBMITTALS\b", hdr, re.I)
  ]
  sub_text = "\n".join(sub_chunks)
  bad_sub_codes: list[str] = []
  if expected_submittal_codes:
    for ln in sub_text.splitlines():
      s_ln = ln.strip()
      if ";" in s_ln and not re.match(r"^SD-\d+\b", s_ln):
        code = s_ln.split(";", 1)[1].strip()
        if code and code not in expected_submittal_codes:
          bad_sub_codes.append(f"{s_ln[:80]} (code={code!r})")

  return {
      "file": filename,
      "has_references_article": has_refs_article,
      "listed_count": len(listed),
      "cited_count": len(cited),
      "listed_not_cited": sorted(listed - cited),
      "cited_not_listed": sorted(cited - listed),
      "prohibited_hits": prohibited_hits,
      "invalid_patterns": invalid_patterns,
      "unresolved_brackets": BRACKET_RE.findall(full)[:20],
      "xref_issues": sorted(set(xref_issues))[:20],
      "bad_submittal_codes": bad_sub_codes[:20],
      "fused_word_glitches": FUSED_WORD_RE.findall(full)[:15],
      "dangling_colons": [p[:100] for p in paragraphs if p.endswith(":.")][:10],
      "article_headings": [h for h, _ in articles if h != "_HEADER"][:40],
  }


# ---------------------------------------------------------------------------
# Container-side Python payloads (executed from /tmp, 80 KiB bounded JSON)
# ---------------------------------------------------------------------------

_XLSX_LIVE_SCRIPT = r"""
import json, math, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

cfg = json.loads(sys.argv[1])
allowed_root = os.path.realpath(cfg.get("allowed_root") or "/")
src_raw = cfg["path"]
src = Path(os.path.realpath(src_raw))
req_live = bool(cfg.get("require_live_formulas", True))
budget_sec = float(cfg.get("budget_sec", 150.0))
deadline = time.monotonic() + max(20.0, budget_sec)

def emit(obj, max_bytes=80000):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(s.encode("utf-8")) <= max_bytes:
        print(s)
        return
    obj = dict(obj)
    obj["output_truncated_samples"] = True
    for k in ("excel_errors", "hardcoded_total_suspects", "lost_formulas_after_recalc"):
        if isinstance(obj.get(k), list) and len(obj[k]) > 8:
            obj[k] = obj[k][:8]
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(s.encode("utf-8")) > max_bytes and isinstance(obj.get("sheet_propagation"), dict):
        obj["sheet_propagation"] = {k: {"propagates": v.get("propagates")} for k, v in obj["sheet_propagation"].items()}
        s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(s[:max_bytes])

def in_root(p_real: str) -> bool:
    if cfg.get("allowed_root") in (None, "", "/"):
        return True
    for base in (allowed_root, os.path.realpath("/tmp")):
        try:
            if os.path.commonpath([base, p_real]) == base:
                return True
        except ValueError:
            continue
    return False

if not in_root(str(src)):
    emit({"status": "error", "error": f"path outside allowed workspace root: {src_raw}"})
    sys.exit(0)
if not src.exists() or not src.is_file():
    emit({"status": "error", "error": f"file not found: {src_raw}"})
    sys.exit(0)

try:
    import openpyxl
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
except ImportError as exc:
    emit({"status": "error", "error": f"openpyxl unavailable: {exc}"})
    sys.exit(0)

EXCEL_ERRORS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}
CALC_COL_RE = re.compile(
    r"\b(?:total|subtotal|grand|amount|extended|direct_cost|contract_cost|"
    r"project_cost|labor_usd|equip(?:ment)?_usd|material_usd|subcontract_usd|"
    r"cost_per_)\b",
    re.I,
)
SKIP_INPUT_RE = re.compile(
    r"\b(?:id|no|num|row|year|code|zip|clause|req|step|seg|set|phase|voltage)\b",
    re.I,
)
RATE_QTY_RE = re.compile(
    r"(?:rate|price|markup|takeoff|boq|bom|unit|cost|input|param|labor|equip|qty|quant)",
    re.I,
)
SUMMARY_SHEET_RE = re.compile(r"(?:summary|total|estimate|cost|boq|takeoff|result|output)", re.I)

def is_formula_cell(cell) -> bool:
    v = cell.value
    if isinstance(v, (ArrayFormula, DataTableFormula)):
        return True
    return cell.data_type == "f" or (isinstance(v, str) and v.startswith("=") and cell.data_type != "s")

def formula_text(cell) -> str:
    v = cell.value
    if isinstance(v, ArrayFormula):
        return str(getattr(v, "text", v))
    if isinstance(v, DataTableFormula):
        return f"DataTable({getattr(v, 'ref', '')})"
    return str(v)

def is_error_cell(cell) -> bool:
    if cell.data_type == "e":
        return True
    v = cell.value
    return isinstance(v, str) and (v.strip() in EXCEL_ERRORS or v.strip().startswith("Err:"))

def recalc_lo(file_path: Path, out_dir: Path) -> tuple[Path | None, str]:
    rem = deadline - time.monotonic()
    if rem < 8.0:
        return None, "timed_out"
    prof = (out_dir / "lo_prof").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    to_s = int(min(60.0, max(8.0, rem - 2.0)))
    try:
        r = subprocess.run(
            [
                "libreoffice", "--headless", "--norestore", "--nolockcheck",
                f"-env:UserInstallation={prof.as_uri()}",
                "--convert-to", "xlsx", "--outdir", str(out_dir), str(file_path),
            ],
            capture_output=True, text=True, timeout=to_s,
        )
    except subprocess.TimeoutExpired:
        return None, "timed_out"
    except FileNotFoundError:
        return None, "missing"
    out_file = out_dir / file_path.name
    if r.returncode != 0 or not out_file.exists() or out_file.stat().st_size == 0:
        return None, f"crashed(rc={r.returncode})"
    return out_file, "ok"

def snap_workbook(wb_f, wb_v, orig_formula_coords=None):
    vals, errs = {}, []
    for s in wb_f.sheetnames:
        ws_f, ws_v = wb_f[s], wb_v[s]
        if not hasattr(ws_f, "iter_rows"):
            continue
        for row_f, row_v in zip(ws_f.iter_rows(), ws_v.iter_rows()):
            for cf, cv in zip(row_f, row_v):
                if is_error_cell(cv):
                    errs.append(f"{s}!{cf.coordinate}: {cv.value} (formula={formula_text(cf)[:60]})")
                if is_formula_cell(cf) or (orig_formula_coords and (s, cf.coordinate) in orig_formula_coords):
                    vals[(s, cf.coordinate)] = cv.value
    return vals, errs

# 1. Inventory formulas from ORIGINAL workbook on disk BEFORE LibreOffice (H13).
try:
    wb_of = openpyxl.load_workbook(src, data_only=False)
    wb_ov = openpyxl.load_workbook(src, data_only=True)
except Exception as exc:
    emit({"status": "error", "error": f"openpyxl load failed: {exc}"})
    sys.exit(0)

orig_formulas = {}
disk_uncached = 0
chartsheets = []
for s in wb_of.sheetnames:
    ws_f, ws_v = wb_of[s], wb_ov[s]
    if not hasattr(ws_f, "iter_rows"):
        chartsheets.append(s)
        continue
    for row_f, row_v in zip(ws_f.iter_rows(), ws_v.iter_rows()):
        for cf, cv in zip(row_f, row_v):
            if is_formula_cell(cf):
                orig_formulas[(s, cf.coordinate)] = formula_text(cf)
                if cv.value is None:
                    disk_uncached += 1

lo_avail = shutil.which("libreoffice") is not None
lo_status = "ok" if lo_avail else "missing"
errors, hardcoded, lost_formulas = [], [], []
sheet_prop = {}
untested_sheets = []
any_prop = False
dead_sheets = []
timed_out = False

with tempfile.TemporaryDirectory(dir="/tmp", prefix="hl_xlsx_") as tmp:
    tmp_p = Path(tmp)
    wb_f, wb_v = wb_of, wb_ov
    if lo_avail:
        bdir = tmp_p / "base"
        bdir.mkdir()
        bcopy = bdir / src.name
        try:
            # Save baseline through openpyxl too so round-trip matches perturb path (M27).
            wb_of.save(bcopy)
            rec_base, st = recalc_lo(bcopy, bdir / "out")
            lo_status = st
            if rec_base is not None:
                wb_f = openpyxl.load_workbook(rec_base, data_only=False)
                wb_v = openpyxl.load_workbook(rec_base, data_only=True)
            else:
                errors.append(f"LibreOffice baseline recalc {st}")
                lo_avail = False
        except OSError as exc:
            errors.append(f"Temp I/O error: {exc}")
            lo_avail = False

    # Detect any original formula lost during LibreOffice recalculation (H13).
    if lo_avail:
        for (s, coord), ftxt in orig_formulas.items():
            if s in wb_f.sheetnames and hasattr(wb_f[s], "iter_rows"):
                if not is_formula_cell(wb_f[s][coord]):
                    lost_formulas.append(f"{s}!{coord} ({ftxt[:60]})")

    base_snap, base_errs = snap_workbook(wb_f, wb_v, set(orig_formulas.keys()))
    errors.extend(base_errs)

    inputs_by_sheet = {}
    for s in wb_of.sheetnames:
        ws_of = wb_of[s]
        if not hasattr(ws_of, "iter_rows"):
            continue
        ws_v = wb_v[s] if s in wb_v.sheetnames else wb_ov[s]
        # Scan up to first 3 rows for column headers
        hdrs = {}
        for hr in range(1, min(4, ws_of.max_row + 1)):
            for c in range(1, min(ws_of.max_column + 1, 200)):
                val = ws_of.cell(hr, c).value
                if isinstance(val, str) and val.strip():
                    hdrs[c] = (hdrs.get(c, "") + " " + val.strip()).strip()
        s_inputs = []
        for row_f in ws_of.iter_rows(max_col=min(ws_of.max_column or 1, 200)):
            r_idx = row_f[0].row if row_f else 0
            rlabel = " ".join(str(c.value or "") for c in row_f[:3])
            is_tot = bool(re.search(r"\b(?:total|subtotal|grand\s+total)\b", rlabel, re.I))
            for cf in row_f:
                coord = cf.coordinate
                cv = ws_v[coord]
                if is_formula_cell(cf):
                    if cv.value is None and lo_avail:
                        errors.append(f"{s}!{coord}: None after recalc")
                    continue
                fv = cf.value
                if r_idx >= 2 and isinstance(fv, (int, float)) and not isinstance(fv, bool) and math.isfinite(float(fv)):
                    hdr = hdrs.get(cf.column, "")
                    if is_tot or CALC_COL_RE.search(hdr):
                        hardcoded.append(f"{s}!{coord} (hdr={hdr[:30]!r}, val={fv})")
                    elif not SKIP_INPUT_RE.search(hdr) and fv != 0:
                        s_inputs.append((cf.row, cf.column, fv))
        if s_inputs:
            inputs_by_sheet[s] = s_inputs[:12]

    ordered_sheets = sorted(
        inputs_by_sheet.keys(),
        key=lambda name: (0 if RATE_QTY_RE.search(name) else 1, name),
    )
    max_sheets = 6
    if len(ordered_sheets) > max_sheets:
        untested_sheets.extend(ordered_sheets[max_sheets:])
        ordered_sheets = ordered_sheets[:max_sheets]

    if orig_formulas and req_live and lo_avail:
        for idx, s in enumerate(ordered_sheets):
            if deadline - time.monotonic() < 12.0:
                timed_out = True
                untested_sheets.extend(ordered_sheets[idx:])
                break
            cells = inputs_by_sheet[s]
            pdir = tmp_p / "p_iter"
            shutil.rmtree(pdir, ignore_errors=True)
            pdir.mkdir()
            try:
                pfile = pdir / src.name
                wb_p = openpyxl.load_workbook(src, data_only=False)
                ws_p = wb_p[s]
                for r, c, orig in cells:
                    if isinstance(orig, int) and not isinstance(orig, bool):
                        step = max(1, int(round(abs(orig) * 0.1)))
                        ws_p.cell(r, c).value = orig + (step if orig >= 0 else -step)
                    else:
                        fval = float(orig)
                        ws_p.cell(r, c).value = round(fval * 1.10 + (1.0 if fval >= 0 else -1.0), 6)
                wb_p.save(pfile)
                wb_p.close()
                rec_p, pst = recalc_lo(pfile, pdir / "out")
                if rec_p is None:
                    sheet_prop[s] = {"status": pst, "propagates": False}
                    if pst == "timed_out":
                        timed_out = True
                        untested_sheets.extend(ordered_sheets[idx + 1:])
                        break
                    continue
                wb_pf = openpyxl.load_workbook(rec_p, data_only=False)
                wb_pv = openpyxl.load_workbook(rec_p, data_only=True)
                psnap, perrs = snap_workbook(wb_pf, wb_pv, set(orig_formulas.keys()))
                wb_pf.close()
                wb_pv.close()
                new_errs = [e for e in perrs if e not in base_errs]
                changed_same, changed_cross = 0, 0
                for (sh, co), bv in base_snap.items():
                    pv = psnap.get((sh, co))
                    diff = False
                    if isinstance(bv, (int, float)) and isinstance(pv, (int, float)):
                        if math.isfinite(bv) and math.isfinite(pv):
                            diff = abs(pv - bv) > max(1e-6, 1e-6 * abs(bv))
                    elif bv != pv and not (bv is None and pv is None):
                        diff = True
                    if diff:
                        if sh == s:
                            changed_same += 1
                        else:
                            changed_cross += 1
                total_changed = changed_same + changed_cross
                ok_prop = total_changed > 0 and len(new_errs) == 0
                sheet_prop[s] = {
                    "perturbed_inputs": len(cells),
                    "changed_same_sheet": changed_same,
                    "changed_cross_sheet": changed_cross,
                    "new_errors_on_perturb": len(new_errs),
                    "propagates": ok_prop,
                }
                if ok_prop:
                    any_prop = True
            except OSError as exc:
                sheet_prop[s] = {"error": f"IO: {str(exc)[:120]}", "propagates": False}
            except Exception as exc:
                sheet_prop[s] = {"error": str(exc)[:150], "propagates": False}
            finally:
                shutil.rmtree(pdir, ignore_errors=True)
        dead_sheets = [
            s for s, info in sheet_prop.items()
            if not info.get("propagates") and (RATE_QTY_RE.search(s) or SUMMARY_SHEET_RE.search(s))
        ]

wb_of.close()
wb_ov.close()

out = {
    "status": "timed_out" if timed_out else ("ok" if not errors else "issues_found"),
    "file": str(src),
    "sheets": wb_of.sheetnames,
    "chartsheets": chartsheets,
    "libreoffice_status": lo_status,
    "libreoffice_recalculated": lo_avail,
    "has_formulas": len(orig_formulas) > 0,
    "formula_count": len(orig_formulas),
    "lost_formulas_after_recalc_count": len(lost_formulas),
    "lost_formulas_after_recalc": lost_formulas[:15],
    "disk_uncached_formulas": disk_uncached,
    "excel_error_count": len(errors),
    "excel_errors": errors[:25],
    "hardcoded_total_count": len(hardcoded),
    "hardcoded_total_suspects": hardcoded[:25],
    "propagates": (any_prop and len(dead_sheets) == 0 and len(lost_formulas) == 0) if (req_live and lo_avail and orig_formulas) else None,
    "dead_input_sheets": dead_sheets,
    "untested_sheets": sorted(set(untested_sheets)),
    "sheet_propagation": sheet_prop,
}
emit(out)
"""

_IFC_3D_SCRIPT = r"""
import hashlib, json, math, os, shutil, subprocess, sys, tempfile, time
from collections import defaultdict
from pathlib import Path

cfg = json.loads(sys.argv[1])
allowed_root = os.path.realpath(cfg.get("allowed_root") or "/")
read_only = bool(cfg.get("read_only", False))
ifc_raw = cfg["ifc_path"]
ifc_path = Path(os.path.realpath(ifc_raw))
gen_script = cfg.get("generator_script")
check_det = bool(cfg.get("check_determinism", False))
tol_mm = float(cfg.get("clash_tolerance_mm", 2.0))
clear_h = float(cfg.get("clear_height_min_mm", 2600.0))
ffl_cfg = cfg.get("ffl_mm")
stack_h = float(cfg.get("stack_headroom_min_mm", 300.0))
upper_z = cfg.get("upper_boundary_z_mm")
plenum = cfg.get("underfloor_bounds_mm")
script_to = int(cfg.get("script_timeout_sec", 120))
budget_sec = float(cfg.get("budget_sec", 240.0))
deadline = time.monotonic() + max(30.0, budget_sec)

def emit(obj, max_bytes=80000):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(s.encode("utf-8")) <= max_bytes:
        print(s)
        return
    obj = dict(obj)
    obj["output_truncated_samples"] = True
    for k in (
        "bvh_penetration_clashes", "bvh_touching_examples",
        "stacked_headroom_violations", "clear_height_band_elements",
        "upper_boundary_violations", "underfloor_plenum_violations",
        "sprinkler_zone_violations",
    ):
        if isinstance(obj.get(k), list) and len(obj[k]) > 8:
            obj[k] = obj[k][:8]
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(s.encode("utf-8")) > max_bytes and isinstance(obj.get("z_envelope_by_group"), dict):
        items = list(obj["z_envelope_by_group"].items())[:25]
        obj["z_envelope_by_group"] = dict(items)
        s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(s[:max_bytes])

def in_root(p_real: str) -> bool:
    if cfg.get("allowed_root") in (None, "", "/"):
        return True
    for base in (allowed_root, os.path.realpath("/tmp")):
        try:
            if os.path.commonpath([base, p_real]) == base:
                return True
        except ValueError:
            continue
    return False

if read_only and gen_script:
    emit({"status": "error", "error": "generator_script is disabled in read-only Auditor mode; audit ifc_path directly."})
    sys.exit(0)
if not in_root(str(ifc_path)):
    emit({"status": "error", "error": f"ifc_path outside allowed workspace root: {ifc_raw}"})
    sys.exit(0)
if not ifc_path.exists() or not ifc_path.is_file():
    emit({"status": "error", "error": f"IFC file not found: {ifc_raw}"})
    sys.exit(0)

try:
    import numpy as np
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.unit
except ImportError as exc:
    emit({"status": "error", "error": f"IFC stack unavailable: {exc}"})
    sys.exit(0)

MEP_DIST = {
    "IfcCableCarrierSegment", "IfcCableSegment", "IfcPipeSegment", "IfcDuctSegment",
    "IfcCableCarrierFitting", "IfcPipeFitting", "IfcDuctFitting",
}
STRUCT_OBS = {"IfcBeam", "IfcSlab", "IfcColumn", "IfcMember", "IfcWall", "IfcWallStandardCase"}
ALLOWLIST_SCHEMAS = {"IFC4", "IFC4X3", "IFC4X3_ADD2", "IFC2X3"}

def stream_sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def stream_header_norm_sha256(p: Path) -> str:
    h = hashlib.sha256()
    in_header = True
    with open(p, "rb") as fh:
        for raw_ln in fh:
            if in_header and raw_ln.startswith(b"DATA;"):
                in_header = False
            if in_header and raw_ln.lstrip().startswith(b"FILE_NAME("):
                continue
            h.update(raw_ln)
    return h.hexdigest()

report = {
    "ifc_file": str(ifc_path),
    "ifc_sha256": stream_sha256(ifc_path),
}

# Engineer-only optional determinism comparison (NEVER skips auditing ifc_path! H12).
if gen_script and not read_only:
    gpath = Path(os.path.realpath(gen_script))
    if not in_root(str(gpath)) or not gpath.exists():
        report["generator"] = {"error": f"generator_script not accessible: {gen_script}"}
    else:
        with tempfile.TemporaryDirectory(dir="/tmp", prefix="hl_ifcgen_") as gtmp:
            gtmp_p = Path(gtmp)
            out1 = gtmp_p / "gen_run1.ifc"
            rem1 = max(10, int(min(script_to, max(10.0, deadline - time.monotonic() - 40.0))))
            t0 = time.monotonic()
            try:
                r1 = subprocess.run(
                    [sys.executable, str(gpath), str(out1)],
                    capture_output=True, text=True, timeout=rem1,
                    env={**os.environ, "PYTHONHASHSEED": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                )
                dt1 = round(time.monotonic() - t0, 2)
                g_ok = r1.returncode == 0 and out1.exists() and out1.stat().st_size > 0
                report["generator"] = {
                    "script": str(gpath),
                    "exit_code": r1.returncode,
                    "seconds": dt1,
                    "matches_delivered_sha256": (g_ok and stream_sha256(out1) == report["ifc_sha256"]),
                    "matches_delivered_excl_filename": (g_ok and stream_header_norm_sha256(out1) == stream_header_norm_sha256(ifc_path)),
                    "stderr_tail": (r1.stderr or "")[-400:],
                }
                if g_ok and check_det and (deadline - time.monotonic() > 35.0):
                    out2 = gtmp_p / "gen_run2.ifc"
                    rem2 = max(10, int(min(script_to, deadline - time.monotonic() - 25.0)))
                    r2 = subprocess.run(
                        [sys.executable, str(gpath), str(out2)],
                        capture_output=True, text=True, timeout=rem2,
                        env={**os.environ, "PYTHONHASHSEED": "42", "PYTHONDONTWRITEBYTECODE": "1"},
                    )
                    g2_ok = r2.returncode == 0 and out2.exists() and out2.stat().st_size > 0
                    report["determinism"] = {
                        "run2_exit_code": r2.returncode,
                        "sha256_exact_match": (g2_ok and stream_sha256(out1) == stream_sha256(out2)),
                        "sha256_excl_filename_match": (g2_ok and stream_header_norm_sha256(out1) == stream_header_norm_sha256(out2)),
                    }
            except subprocess.TimeoutExpired:
                report["generator"] = {"script": str(gpath), "status": "timed_out"}

model = ifcopenshell.open(str(ifc_path))
schema_id = str(getattr(model, "schema_identifier", None) or model.schema or "").upper()
scale = ifcopenshell.util.unit.calculate_unit_scale(model)

# Length unit declaration check (M29)
has_length_unit = False
for ua in model.by_type("IfcUnitAssignment"):
    for u in (ua.Units or []):
        if getattr(u, "UnitType", None) == "LENGTHUNIT":
            has_length_unit = True
            break

# Safe EXPRESS validation from /tmp cwd on allowlisted schemas only (C3, M29).
schema_errors, express_errors = [], []
validation_status = "unsupported"
if schema_id in ALLOWLIST_SCHEMAS:
    try:
        import ifcopenshell.validate as ifc_val
        class _CapLog:
            def debug(self, msg, *a): pass
            def info(self, msg, *a): pass
            def warning(self, msg, *a): pass
            def log(self, lvl, msg, *a): pass
            def critical(self, msg, *a):
                if len(schema_errors) < 50:
                    schema_errors.append(str(msg) % a if a else str(msg))
            def error(self, msg, *a):
                txt = str(msg) % a if a else str(msg)
                if "rule" in txt.lower() or "where" in txt.lower():
                    if len(express_errors) < 50:
                        express_errors.append(txt)
                elif len(schema_errors) < 50:
                    schema_errors.append(txt)
        old_cwd = os.getcwd()
        try:
            os.chdir("/tmp")
            ifc_val.validate(model, _CapLog(), express_rules=True)
            validation_status = "errors" if (schema_errors or express_errors) else "ok"
        finally:
            os.chdir(old_cwd)
    except Exception as exc:
        validation_status = f"unsupported:{type(exc).__name__}:{str(exc)[:100]}"

# Full 2D profile point check (Position, OuterCurve, InnerCurves, IndexedPolyCurve) (M29).
bad_profiles = []
def _check_curve_2d(prof_id, label, curve):
    if curve is None:
        return
    pts = getattr(curve, "Points", None)
    if pts is not None:
        coord_list = getattr(pts, "CoordList", None)
        if coord_list is not None:
            for pt in coord_list:
                if len(pt) != 2:
                    bad_profiles.append(f"#{prof_id} {label} CoordList dim={len(pt)}")
                    return
        else:
            for pt in pts:
                if len(getattr(pt, "Coordinates", ())) != 2:
                    bad_profiles.append(f"#{prof_id} {label} point dim!=2")
                    return

for prof in model.by_type("IfcProfileDef"):
    pos = getattr(prof, "Position", None)
    if pos and getattr(pos, "Location", None):
        coords = getattr(pos.Location, "Coordinates", ())
        if len(coords) != 2:
            bad_profiles.append(f"#{prof.id()} Position.Location dim={len(coords)}")
    _check_curve_2d(prof.id(), "OuterCurve", getattr(prof, "OuterCurve", None))
    for ic in (getattr(prof, "InnerCurves", None) or []):
        _check_curve_2d(prof.id(), "InnerCurve", ic)

# Build intentional IFC connection set so pipe-to-fitting / opening-to-host
# interfaces are reported separately rather than as design clashes (H6).
connected_pairs = set()
def _mark_conn(e1, e2):
    if e1 is not None and e2 is not None and e1.id() != e2.id():
        connected_pairs.add((min(e1.id(), e2.id()), max(e1.id(), e2.id())))

port_owner = {}
for rel in model.by_type("IfcRelNests"):
    own = getattr(rel, "RelatingObject", None)
    for sub in (getattr(rel, "RelatedObjects", None) or []):
        if sub.is_a("IfcDistributionPort"):
            port_owner[sub.id()] = own
        else:
            _mark_conn(own, sub)
for rel in model.by_type("IfcRelConnectsPortToElement"):
    p = getattr(rel, "RelatingPort", None)
    el = getattr(rel, "RelatedElement", None)
    if p is not None and el is not None:
        port_owner[p.id()] = el
for rel in model.by_type("IfcRelConnectsPorts"):
    p1 = getattr(rel, "RelatingPort", None)
    p2 = getattr(rel, "RelatedPort", None)
    if p1 is not None and p2 is not None:
        _mark_conn(port_owner.get(p1.id()), port_owner.get(p2.id()))
for rel in model.by_type("IfcRelConnectsElements"):
    _mark_conn(getattr(rel, "RelatingElement", None), getattr(rel, "RelatedElement", None))
for rel in model.by_type("IfcRelAggregates"):
    own = getattr(rel, "RelatingObject", None)
    for sub in (getattr(rel, "RelatedObjects", None) or []):
        _mark_conn(own, sub)
opening_host = {}
for rel in model.by_type("IfcRelVoidsElement"):
    host = getattr(rel, "RelatingBuildingElement", None)
    op = getattr(rel, "RelatedOpeningElement", None)
    if host is not None and op is not None:
        opening_host[op.id()] = host
for rel in model.by_type("IfcRelFillsElement"):
    op = getattr(rel, "RelatingOpeningElement", None)
    fill = getattr(rel, "RelatedBuildingElement", None)
    if op is not None and fill is not None:
        _mark_conn(opening_host.get(op.id()), fill)

# Track expected products with Body representations to detect silent mesh misses (H7).
expected_body_ids = set()
for prod in model.by_type("IfcProduct"):
    if prod.is_a("IfcOpeningElement") or prod.is_a("IfcSpace") or prod.is_a("IfcSpatialStructureElement"):
        continue
    rep = getattr(prod, "Representation", None)
    if rep and getattr(rep, "Representations", None):
        if any(getattr(r, "RepresentationIdentifier", "") in ("Body", "Facetation", "Surface") for r in rep.Representations):
            expected_body_ids.add(prod.id())

settings = ifcopenshell.geom.settings()
settings.set(settings.USE_WORLD_COORDS, True)
try:
    settings.set(settings.CONVERT_BACK_UNITS, False)
except Exception:
    try:
        settings.set("convert-back-units", False)
    except Exception:
        pass

n_threads = min(2, os.cpu_count() or 1)
it = ifcopenshell.geom.iterator(settings, model, n_threads)
tree = ifcopenshell.geom.tree()

meta, prods = {}, []
failed_shapes = 0
init_ok = bool(it.initialize())
if init_ok:
    while True:
        try:
            sh = it.get()
            e = model.by_id(sh.id)
            if not (e.is_a("IfcOpeningElement") or e.is_a("IfcSpace")):
                tree.add_element(sh)
                verts_mm = np.asarray(sh.geometry.verts, dtype=float).reshape(-1, 3) * 1000.0
                if len(verts_mm):
                    meta[e.id()] = {
                        "id": e.id(),
                        "guid": str(getattr(e, "GlobalId", "") or ""),
                        "cls": e.is_a(),
                        "otype": str(getattr(e, "ObjectType", None) or ""),
                        "name": e.Name or f"#{e.id()}",
                        "lo": verts_mm.min(0),
                        "hi": verts_mm.max(0),
                    }
                    prods.append(e)
        except Exception:
            failed_shapes += 1
        if not it.next():
            break

missing_geom_ids = sorted(expected_body_ids - set(meta.keys()))
geometry_status = "complete" if (init_ok and failed_shapes == 0 and len(missing_geom_ids) == 0) else "incomplete"

# STEP-ID safe clash extraction (fixes broken c.a.get_guid() on IfcOpenShell 0.8.0! H4).
def _node_step_id(node):
    if hasattr(node, "id"):
        v = node.id() if callable(node.id) else node.id
        if isinstance(v, int):
            return v
    if hasattr(node, "get_guid"):
        el = model.by_guid(node.get_guid())
        if el is not None:
            return el.id()
    return None

def _extract_clash_pairs(raw_list):
    pairs = {}
    unresolved = 0
    for c in raw_list:
        try:
            ia = _node_step_id(c.a)
            ib = _node_step_id(c.b)
            if ia is None or ib is None or ia == ib or ia not in meta or ib not in meta:
                unresolved += 1
                continue
            key = (min(ia, ib), max(ia, ib))
            ctype = str(getattr(c, "clash_type", "") or "")
            dist = getattr(c, "distance", None)
            dist_mm = round(float(dist) * 1000.0, 2) if isinstance(dist, (int, float)) and math.isfinite(float(dist)) else None
            if key not in pairs:
                pairs[key] = {"clash_type": ctype, "distance_mm": dist_mm}
        except Exception:
            unresolved += 1
    return pairs, unresolved

def fmt_pair(i, j, extra=None):
    a, b = meta[i], meta[j]
    gap = np.maximum(0.0, np.maximum(a["lo"] - b["hi"], b["lo"] - a["hi"]))
    d = {
        "a": f"#{a['id']}:{a['cls']}:{a['name']}",
        "a_guid": a["guid"],
        "b": f"#{b['id']}:{b['cls']}:{b['name']}",
        "b_guid": b["guid"],
        "aabb_gap_xyz_mm": [round(float(x), 2) for x in gap],
    }
    if extra:
        if extra.get("clash_type"):
            d["clash_type"] = extra["clash_type"]
        if extra.get("distance_mm") is not None:
            d["distance_mm"] = extra["distance_mm"]
    return d

pen_pairs, pen_unres, pen_status = {}, 0, "ok"
col_pairs, col_unres, col_status = {}, 0, "ok"
bvh_note = ""

if not prods:
    pen_status = col_status = "empty_geometry"
else:
    try:
        raw_pen = tree.clash_intersection_many(prods, prods, tolerance=tol_mm / 1000.0, check_all=True)
        pen_pairs, pen_unres = _extract_clash_pairs(raw_pen)
    except Exception as exc:
        pen_status = f"error:{type(exc).__name__}"
        bvh_note += f"intersection_err:{exc}; "

    try:
        # Use allow_touching=True so surface contacts ARE reported by IfcOpenShell (H5),
        # then separate intentional connected_pairs from unexpected touching contacts.
        raw_col = tree.clash_collision_many(prods, prods, allow_touching=True)
        col_pairs, col_unres = _extract_clash_pairs(raw_col)
    except Exception as exc:
        col_status = f"error:{type(exc).__name__}"
        bvh_note += f"collision_err:{exc}; "

pen_design = {k: v for k, v in pen_pairs.items() if k not in connected_pairs}
touch_design = {k: v for k, v in col_pairs.items() if k not in pen_pairs and k not in connected_pairs}
conn_excluded = len((set(pen_pairs.keys()) | set(col_pairs.keys())) & connected_pairs)

touch_by_cls = defaultdict(int)
for i, j in touch_design:
    c1, c2 = sorted((meta[i]["cls"], meta[j]["cls"]))
    touch_by_cls[f"{c1} x {c2}"] += 1

# Spatial-indexed stacked-run vertical clearance check (avoids O(N^2) blowup & 0..1mm blindspot! H9, H11).
runs = [m for m in meta.values() if m["cls"] in MEP_DIST]
cell_sz = 2000.0
grid = defaultdict(list)
for idx, r in enumerate(runs):
    gx0, gx1 = int(math.floor(r["lo"][0] / cell_sz)), int(math.floor(r["hi"][0] / cell_sz))
    gy0, gy1 = int(math.floor(r["lo"][1] / cell_sz)), int(math.floor(r["hi"][1] / cell_sz))
    # Cap huge elements to at most 400 grid cells
    if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 400:
        grid[("_GLOBAL_", 0)].append(idx)
    else:
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                grid[(gx, gy)].append(idx)

seen_run_pairs = set()
stack_viols = []
headroom_complete = True
max_pair_checks = 200_000
pair_checks = 0
global_idxs = grid.get(("_GLOBAL_", 0), [])
for cell_key, idxs in grid.items():
    if cell_key == ("_GLOBAL_", 0):
        continue
    cand = idxs + global_idxs
    for p1 in range(len(cand)):
        ia = cand[p1]
        for p2 in range(p1 + 1, len(cand)):
            ib = cand[p2]
            if ia == ib:
                continue
            pk = (min(ia, ib), max(ia, ib))
            if pk in seen_run_pairs:
                continue
            seen_run_pairs.add(pk)
            pair_checks += 1
            if pair_checks > max_pair_checks:
                headroom_complete = False
                break
            a, b = runs[ia], runs[ib]
            if (min(a["id"], b["id"]), max(a["id"], b["id"])) in connected_pairs:
                continue
            ox = min(a["hi"][0], b["hi"][0]) - max(a["lo"][0], b["lo"][0])
            oy = min(a["hi"][1], b["hi"][1]) - max(a["lo"][1], b["lo"][1])
            if ox > 1.0 and oy > 1.0:
                dz = max(b["lo"][2] - a["hi"][2], a["lo"][2] - b["hi"][2])
                if 0.0 <= dz < stack_h:
                    low, high = (a, b) if a["hi"][2] <= b["lo"][2] else (b, a)
                    stack_viols.append({
                        "lower": f"#{low['id']}:{low['name']}",
                        "upper": f"#{high['id']}:{high['name']}",
                        "dz_gap_mm": round(float(dz), 2),
                        "required_mm": stack_h,
                        "xy_overlap_mm": [round(float(ox), 1), round(float(oy), 1)],
                    })
        if not headroom_complete:
            break
    if not headroom_complete:
        break

# FFL datum resolution (explicit ffl_mm or lowest IfcBuildingStorey elevation, default 0.0) (H8).
if ffl_cfg is not None:
    ffl_mm = float(ffl_cfg)
else:
    storey_elevs = [
        float(st.Elevation) * scale * 1000.0
        for st in model.by_type("IfcBuildingStorey")
        if getattr(st, "Elevation", None) is not None
    ]
    ffl_mm = min(storey_elevs) if storey_elevs else 0.0

env_raw = {}
low_elems, upper_viols, plenum_viols = [], [], []
for m in meta.values():
    gk = f"{m['cls']}|{m['otype']}" if m["otype"] else m["cls"]
    zmin, zmax = float(m["lo"][2]), float(m["hi"][2])
    if gk not in env_raw:
        env_raw[gk] = [0, zmin, zmax]
    env_raw[gk][0] += 1
    env_raw[gk][1] = min(env_raw[gk][1], zmin)
    env_raw[gk][2] = max(env_raw[gk][2], zmax)

    rel_zmin = zmin - ffl_mm
    rel_zmax = zmax - ffl_mm
    if m["cls"] in MEP_DIST or m["cls"] == "IfcBuildingElementProxy":
        if 0.0 <= rel_zmin < clear_h:
            low_elems.append({
                "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                "otype": m["otype"],
                "z_min_mm": round(zmin, 1),
                "height_above_ffl_mm": round(rel_zmin, 1),
                "deficit_mm": round(clear_h - rel_zmin, 1),
            })
        if upper_z is not None and rel_zmax > 0.0 and zmax > float(upper_z) + 0.5:
            upper_viols.append({
                "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                "z_max_mm": round(zmax, 1),
                "limit_mm": float(upper_z),
            })
        if plenum and len(plenum) == 2:
            z_slab, z_floor = float(plenum[0]), float(plenum[1])
            # Catch any distribution run occupying or piercing the underfloor plenum band
            if zmin < z_floor and zmax > z_slab - 500.0 and zmin < ffl_mm + 50.0:
                if zmin < z_slab - 0.5 or zmax > z_floor + 0.5:
                    plenum_viols.append({
                        "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                        "z_range_mm": [round(zmin, 1), round(zmax, 1)],
                        "plenum_mm": [z_slab, z_floor],
                    })

env_grp = {
    gk: {"count": v[0], "min_z_mm": round(v[1], 1), "max_z_mm": round(v[2], 1)}
    for gk, v in sorted(env_raw.items())
}

# Sprinkler obstruction check (includes overhead MEP + structural beams/slabs/columns! H10).
sprinklers = [m for m in meta.values() if m["cls"] == "IfcFireSuppressionTerminal"]
sprinkler_viols = []
if sprinklers:
    obstructions = [
        m for m in meta.values()
        if m["lo"][2] > ffl_mm and (
            m["cls"] in MEP_DIST or m["cls"] in STRUCT_OBS or m["cls"] == "IfcBuildingElementProxy"
        )
    ]
    for sp in sprinklers:
        cx = 0.5 * (sp["lo"][0] + sp["hi"][0])
        cy = 0.5 * (sp["lo"][1] + sp["hi"][1])
        z_def = float(sp["lo"][2])
        for ob in obstructions:
            if ob["id"] == sp["id"] or (min(sp["id"], ob["id"]), max(sp["id"], ob["id"])) in connected_pairs:
                continue
            dx = max(ob["lo"][0] - cx, 0.0, cx - ob["hi"][0])
            dy = max(ob["lo"][1] - cy, 0.0, cy - ob["hi"][1])
            hdist = (dx * dx + dy * dy) ** 0.5
            if hdist < 610.0 and ob["hi"][2] > z_def - 450.0 and ob["lo"][2] < z_def + 50.0:
                sprinkler_viols.append({
                    "sprinkler": f"#{sp['id']}:{sp['name']}",
                    "z_deflector_mm": round(z_def, 1),
                    "obstruction": f"#{ob['id']}:{ob['cls']}:{ob['name']}",
                    "obs_z_mm": [round(float(ob["lo"][2]), 1), round(float(ob["hi"][2]), 1)],
                    "horiz_dist_mm": round(float(hdist), 1),
                })

pen_sorted = sorted(pen_design.keys())
touch_sorted = sorted(touch_design.keys())

report.update({
    "status": "ok" if (geometry_status == "complete" and pen_status == "ok" and col_status == "ok") else "incomplete",
    "schema": schema_id,
    "unit_scale": scale,
    "has_length_unit_declaration": has_length_unit,
    "ffl_mm": round(ffl_mm, 1),
    "geometry_status": geometry_status,
    "expected_body_elements": len(expected_body_ids),
    "geom_elements": len(meta),
    "missing_geometry_count": len(missing_geom_ids),
    "failed_shapes": failed_shapes,
    "validation_status": validation_status,
    "schema_error_count": len(schema_errors),
    "schema_errors": schema_errors[:10],
    "express_validation_error_count": len(express_errors),
    "express_validation_errors": express_errors[:10],
    "bad_2d_profile_count": len(bad_profiles),
    "bad_2d_profiles": bad_profiles[:10],
    "bvh_penetration_status": pen_status,
    "bvh_penetration_unresolved_pairs": pen_unres,
    "bvh_penetration_clash_count": len(pen_sorted) if pen_status == "ok" else None,
    "bvh_penetration_clashes": [fmt_pair(i, j, pen_design[(i, j)]) for i, j in pen_sorted[:25]],
    "bvh_penetration_omitted_count": max(0, len(pen_sorted) - 25),
    "bvh_touching_status": col_status,
    "bvh_touching_unresolved_pairs": col_unres,
    "bvh_touching_collision_count": len(touch_sorted) if col_status == "ok" else None,
    "bvh_touching_by_class_pair": dict(sorted(touch_by_cls.items())),
    "bvh_touching_examples": [fmt_pair(i, j, touch_design[(i, j)]) for i, j in touch_sorted[:25]],
    "bvh_touching_omitted_count": max(0, len(touch_sorted) - 25),
    "connected_pairs_excluded_count": conn_excluded,
    "headroom_complete": headroom_complete,
    "stacked_headroom_violation_count": len(stack_viols),
    "stacked_headroom_violations": stack_viols[:25],
    "clear_height_band_count": len(low_elems),
    "clear_height_band_elements": low_elems[:25],
    "upper_boundary_violation_count": len(upper_viols),
    "upper_boundary_violations": upper_viols[:20],
    "underfloor_plenum_violation_count": len(plenum_viols),
    "underfloor_plenum_violations": plenum_viols[:20],
    "sprinkler_zone_violation_count": len(sprinkler_viols),
    "sprinkler_zone_violations": sprinkler_viols[:20],
    "z_envelope_by_group": env_grp,
})
if bvh_note:
    report["bvh_note"] = bvh_note.strip()

emit(report)
"""

_CORPUS_SCAN_SCRIPT = r"""
import csv, email, html, json, os, posixpath, re, sys, zipfile
from decimal import Decimal, InvalidOperation
import xml.etree.ElementTree as ET
from pathlib import Path

cfg = json.loads(sys.argv[1])
allowed_root = os.path.realpath(cfg.get("allowed_root") or "/")
root = Path(os.path.realpath(cfg.get("root_dir") or "."))
reg_path = cfg.get("register_path")
spec_path = cfg.get("spec_docx_path")
project_toc = cfg.get("project_toc") or {}
prohib_pats = cfg.get("prohibited_patterns")
max_nums_row = int(cfg.get("max_numbers_per_row", 8))

def emit(obj, max_bytes=80000):
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(s.encode("utf-8")) <= max_bytes:
        print(s)
        return
    obj = dict(obj)
    obj["output_truncated_samples"] = True
    if isinstance(obj.get("inventory"), list) and len(obj["inventory"]) > 30:
        obj["inventory"] = obj["inventory"][:30]
    if isinstance(obj.get("register_audit"), dict):
        ra = dict(obj["register_audit"])
        if isinstance(ra.get("precision_findings"), list):
            ra["precision_findings"] = ra["precision_findings"][:15]
        obj["register_audit"] = ra
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    print(s[:max_bytes])

def in_root(p_real: str) -> bool:
    if cfg.get("allowed_root") in (None, "", "/"):
        return True
    for base in (allowed_root, os.path.realpath("/tmp")):
        try:
            if os.path.commonpath([base, p_real]) == base:
                return True
        except ValueError:
            continue
    return False

if not in_root(str(root)):
    emit({"status": "error", "error": f"root_dir outside allowed workspace root: {cfg.get('root_dir')}"})
    sys.exit(0)

SKIP_DIRS = {"output", "artifacts", ".git", "__pycache__", "node_modules", ".venv", "venv"}
ARCHIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:archive|superseded|cancelled|withdrawn|preliminary|other_agencies|record_fy|old|obsolete)(?:/|$)",
    re.I,
)
# Only mark a document SUPERSEDED from body text when it states ITSELF is superseded
# (NOT when an active addendum says "This addendum supersedes prior edition"! H21).
SELF_SUPERSEDED_RE = re.compile(
    r"\b(?:this\s+(?:document|drawing|spec(?:ification)?|report|edition)\s+is\s+(?:superseded|obsolete|withdrawn|cancelled)"
    r"|status\s*:\s*(?:superseded|obsolete|withdrawn|cancelled)"
    r"|superseded\s+by\b"
    r"|do\s+not\s+use\s+for\s+construction"
    r"|for\s+record\s+only)\b",
    re.I,
)
TEMPLATE_RE = re.compile(r"(?:^|/)templates?(?:/|$)|template|\.schema\.json$", re.I)
LIBRARY_RE = re.compile(r"(?:^|/)(?:library|standards?|criteria|codes?|reference)(?:/|$)", re.I)
DATE_RE = re.compile(r"\b(20\d{2}[-/]\d{2}[-/]\d{2}|\d{2}/\d{2}/20\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+20\d{2})\b", re.I)
REV_RE = re.compile(r"\b(?:Rev(?:ision)?\.?\s*[A-Z0-9]{1,4}\b|Amd\.?\s*\d+|Change\s+\d+|Mod\.?\s*\d+|Addendum\s+\d+)\b", re.I)
CLAUSE_HDR_RE = re.compile(r"(?:^|\n)\s*((?:Section|Clause|Article|Table|Note|Part)\s+[A-Z0-9][A-Z0-9.\-]{0,12}|Pset_[A-Za-z0-9_]+|§\s*\d+(?:\.\d+)*)", re.I)

PILLARS = {
    "P1_codes": re.compile(r"\b(?:code|edition|asce|aisc|aci|nfpa|nec|ibc|ashrae|ieee|ufc|cfr|lrfd|asd|precedence|supersedes|governs|risk category|seismic design)\b", re.I),
    "P2_geom": re.compile(r"(?:\b(?:as-built|elevation|el\.|datum|opening|parapet|clearance|setback|headroom|survey|boring|groundwater|water table|invert|dimension|footprint)\b|Pset_[A-Za-z0-9_]+)", re.I),
    "P3_limits": re.compile(r"\b(?:shall|must|minimum|maximum|not exceed|at least|no more than|factor of safety|deflection|drift|ampacity|voltage drop|capacity|spacing|catalog|erection)\b", re.I),
    "P4_cost": re.compile(r"(?:\b(?:budget|capital cap|cost|usd|rate|wage|markup|bond|tax|lead time|procurement|schedule|deadline|estimate|bid)\b|\$\s*\d)", re.I),
    "P5_prohib": re.compile(r"\b(?:not permitted|prohibited|excluded|do not|forbidden|no credit|not combined|void|non-concur|banned|never)\b", re.I),
    "P6_format": re.compile(r"\b(?:deliverable|format|pdf|dxf|xlsx|docx|ifc|portrait|landscape|8\.5|8-1/2|layer|live formula|sheet|register|submittal|seal|stamp)\b", re.I),
}

def read_docx_body_paras(p: Path) -> tuple[list[str], str]:
    # Extracts body paragraphs from word/document.xml reconstructing tabs & breaks.
    paras = []
    try:
        with zipfile.ZipFile(p) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return [], "corrupt:missing_document_xml"
            raw_xml = zf.read("word/document.xml")
            rt = ET.fromstring(raw_xml)
            # Support both Transitional and Strict OOXML namespaces (H26)
            for pel in rt.iter():
                if not pel.tag.endswith("}p"):
                    continue
                chunks = []
                for el in pel.iter():
                    if el.tag.endswith("}t") and el.text:
                        chunks.append(el.text)
                    elif el.tag.endswith("}tab"):
                        chunks.append("\t")
                    elif el.tag.endswith("}br") or el.tag.endswith("}cr"):
                        chunks.append("\n")
                txt = "".join(chunks).strip()
                if txt:
                    paras.append(txt)
        return paras, ("ok" if paras else "empty")
    except Exception as exc:
        return [], f"corrupt:{type(exc).__name__}"

def extract_text(p: Path) -> tuple[str, dict]:
    ext = p.suffix.lower()
    meta = {"extract_status": "ok"}
    try:
        if ext in (".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".xml", ".sec", ".py", ".log"):
            raw = p.read_text(encoding="utf-8", errors="replace")
            if len(raw) > 120000:
                meta["extract_status"] = "truncated"
            return raw[:120000], meta
        if ext == ".eml":
            raw_b = p.read_bytes()
            msg = email.message_from_bytes(raw_b)
            hdrs = {k: str(msg.get(k, "") or "")[:160] for k in ("Date", "From", "To", "Cc", "Subject")}
            meta["email_headers"] = hdrs
            plain_parts, html_parts = [], []
            for part in (msg.walk() if msg.is_multipart() else [msg]):
                ctype = part.get_content_type()
                pl = part.get_payload(decode=True)
                if not pl:
                    continue
                cs = part.get_content_charset() or "utf-8"
                dec = pl.decode(cs, errors="replace")
                if ctype == "text/plain":
                    plain_parts.append(dec)
                elif ctype == "text/html":
                    txt_h = html.unescape(re.sub(r"<[^>]+>", " ", dec))
                    html_parts.append(re.sub(r"\s+", " ", txt_h))
            body = plain_parts if plain_parts else html_parts
            return ("\n".join(f"{k}: {v}" for k, v in hdrs.items()) + "\n" + "\n".join(body))[:80000], meta
        if ext == ".docx":
            paras, st = read_docx_body_paras(p)
            meta["extract_status"] = st
            return "\n".join(paras)[:120000], meta
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
            meta["sheets"] = wb.sheetnames
            chunks = []
            truncated = False
            for s in wb.sheetnames:
                ws = wb[s]
                if not hasattr(ws, "iter_rows"):
                    continue
                chunks.append(f"=== SHEET: {s} ===")
                for ri, row in enumerate(ws.iter_rows(values_only=True)):
                    if ri >= 250:
                        truncated = True
                        break
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        chunks.append(" | ".join(vals)[:300])
            wb.close()
            if truncated:
                meta["extract_status"] = "truncated"
            return "\n".join(chunks)[:120000], meta
        if ext == ".pdf":
            try:
                import fitz
                doc = fitz.open(str(p))
                meta["pages"] = len(doc)
                chunks = []
                total_chars = 0
                limit = min(len(doc), 40)
                for i in range(limit):
                    t = doc[i].get_text("text") or ""
                    total_chars += len(t.strip())
                    chunks.append(f"[p.{i+1}] " + t)
                if len(doc) > 40:
                    meta["extract_status"] = "truncated"
                    for i in range(40, min(len(doc), 150)):
                        t = doc[i].get_text("text") or ""
                        if re.search(r"\b(?:shall|table\s+\d|note\s+\d|prohibited|minimum|maximum)\b", t, re.I):
                            chunks.append(f"[p.{i+1}] " + t[:1500])
                doc.close()
                if total_chars < 30 and meta["pages"] > 0:
                    meta["extract_status"] = "needs_ocr"
                return "\n".join(chunks)[:140000], meta
            except Exception:
                try:
                    import pypdf
                    rd = pypdf.PdfReader(str(p))
                    meta["pages"] = len(rd.pages)
                    txt = "\n".join((rd.pages[i].extract_text() or "") for i in range(min(len(rd.pages), 35)))
                    if len(txt.strip()) < 30 and meta["pages"] > 0:
                        meta["extract_status"] = "needs_ocr"
                    elif len(rd.pages) > 35:
                        meta["extract_status"] = "truncated"
                    return txt[:100000], meta
                except Exception as exc:
                    meta["extract_status"] = f"error:{type(exc).__name__}"
                    return "", meta
        if ext == ".ifc":
            import ifcopenshell
            import ifcopenshell.util.unit
            m = ifcopenshell.open(str(p))
            meta["schema"] = m.schema
            meta["unit_scale"] = ifcopenshell.util.unit.calculate_unit_scale(m)
            lines = [f"IFC schema={m.schema} unit_scale={meta['unit_scale']}"]
            for st in m.by_type("IfcBuildingStorey")[:20]:
                lines.append(f"Storey {st.Name}: Elevation={st.Elevation}")
            psets = {}
            for ps in m.by_type("IfcPropertySet"):
                pname = ps.Name or ""
                if not pname:
                    continue
                props = psets.setdefault(pname, {})
                for pr in (ps.HasProperties or []):
                    nm = getattr(pr, "Name", "")
                    nv = getattr(getattr(pr, "NominalValue", None), "wrappedValue", None)
                    if nm and nv is not None:
                        props.setdefault(nm, set()).add(str(nv)[:40])
            for pname, props in sorted(psets.items())[:40]:
                pstr = ", ".join(f"{k}={sorted(v)[:4]}" for k, v in sorted(props.items())[:12])
                lines.append(f"{pname}: {pstr}")
            return "\n".join(lines)[:80000], meta
        if ext == ".dxf":
            import ezdxf
            doc = ezdxf.readfile(str(p))
            layers = sorted({e.dxf.layer for e in doc.modelspace()})
            meta["layers"] = layers[:60]
            notes = []
            for layout in doc.layouts:
                for e in layout:
                    if e.dxftype() == "TEXT":
                        notes.append(f"[{layout.name}:{e.dxf.layer}] {e.dxf.text}")
                    elif e.dxftype() == "MTEXT":
                        notes.append(f"[{layout.name}:{e.dxf.layer}] {e.plain_text()}")
                    elif e.dxftype() == "INSERT":
                        for att in getattr(e, "attribs", []):
                            notes.append(f"[{layout.name}:ATTR:{att.dxf.tag}] {att.dxf.text}")
            return ("Layers: " + ", ".join(layers) + "\n" + "\n".join(notes[:400]))[:80000], meta
        meta["extract_status"] = "unsupported"
        return "", meta
    except Exception as exc:
        meta["extract_status"] = f"error:{type(exc).__name__}"
        meta["extract_error"] = str(exc)[:120]
    return "", meta

# Resolve register_path BEFORE scanning so it can never self-cite as corpus evidence (H24).
reg_real = None
if reg_path:
    rp_cand = Path(reg_path)
    if not rp_cand.is_absolute():
        rp_cand = root / rp_cand
    reg_real = os.path.realpath(str(rp_cand))

inventory = []
active_texts = {}
superseded_texts = {}
excluded_dirs = []
skipped_oversize = 0
skipped_cap = 0
unreadable_files = 0
seen_count = 0
cap_hit = False

for dirpath, dirnames, filenames in os.walk(root):
    if cap_hit:
        break
    kept_dirs = []
    for d in sorted(dirnames):
        if d.lower() in SKIP_DIRS or d.startswith("."):
            excluded_dirs.append(Path(dirpath, d).relative_to(root).as_posix())
        else:
            kept_dirs.append(d)
    dirnames[:] = kept_dirs
    for fn in sorted(filenames):
        if fn.startswith("."):
            continue
        fp = Path(dirpath) / fn
        try:
            fp_real = os.path.realpath(str(fp))
            if not in_root(fp_real):
                unreadable_files += 1
                continue
            if fp.is_symlink():
                try:
                    if os.path.commonpath([str(root), fp_real]) != str(root):
                        unreadable_files += 1
                        continue
                except ValueError:
                    unreadable_files += 1
                    continue
            st_info = fp.stat()
        except OSError:
            unreadable_files += 1
            continue
        rel = fp.relative_to(root).as_posix()
        ext = fp.suffix.lower()
        if ext in (".zip", ".tar", ".gz", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pyc", ".so", ".bin", ".exe"):
            continue
        if st_info.st_size > 25_000_000:
            skipped_oversize += 1
            inventory.append({"rel": rel, "status": "LARGE_BINARY", "bytes": st_info.st_size})
            continue
        seen_count += 1
        if seen_count > 180:
            skipped_cap += 1
            cap_hit = True
            break
        if reg_real and fp_real == reg_real:
            continue
        txt, meta = extract_text(fp)
        head = txt[:2500]
        if TEMPLATE_RE.search(rel):
            status = "TEMPLATE"
        elif ARCHIVE_PATH_RE.search(rel) or SELF_SUPERSEDED_RE.search(head[:800]):
            status = "ARCHIVE_SUPERSEDED"
        elif LIBRARY_RE.search(rel):
            status = "LIBRARY_STD"
        else:
            status = "ACTIVE"

        if status in ("ACTIVE", "LIBRARY_STD"):
            active_texts[rel] = txt.lower()
        elif status == "ARCHIVE_SUPERSEDED":
            superseded_texts[rel] = txt.lower()

        dates = sorted(set(DATE_RE.findall(head)))[:3]
        revs = sorted(set(REV_RE.findall(head)))[:3]
        hdrs = []
        for m in CLAUSE_HDR_RE.finditer(txt[:40000]):
            tok = re.sub(r"\s+", " ", m.group(1)).strip()
            if tok not in hdrs:
                hdrs.append(tok)
            if len(hdrs) >= 12:
                break
        p_counts = {k: len(rx.findall(txt[:40000])) for k, rx in PILLARS.items()}
        entry = {
            "rel": rel,
            "status": status,
            "extract_status": meta.get("extract_status", "ok"),
            "dates": dates,
            "revs": revs,
            "pillars": {k: v for k, v in p_counts.items() if v > 0},
            "headers": hdrs[:10],
        }
        if meta.get("email_headers"):
            entry["email"] = meta["email_headers"]
        if meta.get("sheets"):
            entry["sheets"] = meta["sheets"]
        if meta.get("pages"):
            entry["pages"] = meta["pages"]
        inventory.append(entry)

result = {
    "root": str(root),
    "inventory_complete": (not cap_hit and skipped_oversize == 0 and unreadable_files == 0),
    "files_scanned": len(inventory),
    "skipped_oversize": skipped_oversize,
    "skipped_cap": skipped_cap,
    "unreadable_files": unreadable_files,
    "excluded_dirs": excluded_dirs[:20],
    "status_counts": {
        st: sum(1 for x in inventory if x.get("status") == st)
        for st in sorted({x.get("status", "") for x in inventory})
    },
    "inventory": inventory[:80],
}

# Mode 2: Bidirectional Register Audit
if reg_path:
    rp = Path(reg_real) if reg_real else Path(reg_path)
    if not in_root(str(rp)):
        result["register_audit"] = {"error": f"register_path outside allowed root: {reg_path}"}
    elif not rp.exists():
        result["register_audit"] = {"error": f"register_path not found: {reg_path}"}
    else:
        rows = []
        col_warnings = []
        def _map_header(v: str):
            vl = v.strip().lower()
            if any(x in vl for x in ("doc", "source")): return "document"
            if any(x in vl for x in ("clause", "section", "ref")): return "clause"
            if any(x in vl for x in ("req", "rule", "desc", "obligation")): return "requirement"
            if any(x in vl for x in ("val", "limit", "threshold")): return "value"
            if any(x in vl for x in ("appl", "scope", "target")): return "applies_to"
            return None

        if rp.suffix.lower() == ".csv":
            with open(rp, encoding="utf-8-sig", errors="replace", newline="") as fh:
                reader = csv.DictReader(fh)
                for i, r in enumerate(reader, 2):
                    rd = {"row_num": i}
                    extras = []
                    for k, v in r.items():
                        if not k:
                            continue
                        mapped = _map_header(k)
                        if mapped and mapped not in rd:
                            rd[mapped] = v
                        else:
                            extras.append("" if v is None else str(v))
                    if extras:
                        rd["_extra"] = " ".join(extras)
                    rows.append(rd)
        else:
            import openpyxl
            wb = openpyxl.load_workbook(rp, data_only=True, read_only=True)
            skip_sh = ("instruction", "readme", "guide", "cover")
            ws_name = next(
                (s for s in wb.sheetnames if any(k in s.lower() for k in ("reg", "const", "req")) and not any(x in s.lower() for x in skip_sh)),
                next((s for s in wb.sheetnames if not any(x in s.lower() for x in skip_sh)), wb.sheetnames[0]),
            )
            ws = wb[ws_name]
            hdr_row, col_map = 1, {}
            all_rows_iter = list(ws.iter_rows(max_row=20, max_col=40, values_only=True))
            for ri, rvals in enumerate(all_rows_iter, 1):
                vals = [("" if v is None else str(v)).strip().lower() for v in rvals]
                if any(k in " ".join(vals) for k in ("document", "source", "clause", "requirement")):
                    hdr_row = ri
                    for ci, v in enumerate(vals):
                        m = _map_header(v)
                        if m:
                            col_map.setdefault(m, ci)
                    break
            if not col_map:
                col_warnings.append(f"No recognized header columns found in first 20 rows of sheet {ws_name!r}")
            for ri, rvals in enumerate(ws.iter_rows(min_row=hdr_row + 1, max_col=40, values_only=True), hdr_row + 1):
                if not any(v is not None and str(v).strip() for v in rvals):
                    continue
                rd = {"row_num": ri}
                for key, ci in col_map.items():
                    rd[key] = rvals[ci] if ci < len(rvals) else None
                rd["_extra"] = " ".join(
                    "" if rvals[ci] is None else str(rvals[ci])
                    for ci in range(len(rvals))
                    if ci not in col_map.values()
                )
                rows.append(rd)
            wb.close()

        THOUSANDS_RE = re.compile(r"(?<!\w)\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\w)")
        NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-−]?\d+(?:\.\d+)?")
        HYPHEN_RE = re.compile(r"(?:[A-Za-z]-\d+(?:\.\d+)?|\b\d+\s*ft-\d+\s*in\b|(?<=\s)-\s+\d+(?:\.\d+)?)")
        GUID_RE = re.compile(r"(?:^|[\s(])#\d+\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|(?<![A-Za-z0-9_$])[0-3][0-9A-Za-z_$]{21}(?![A-Za-z0-9_$])", re.I)
        COUNT_RE = re.compile(r"^\s*\d+\s+(?:panels?|frames?|openings?|units?|rows?|sheets?|items?|elements?|objects?|instances?|doors?|columns?|beams?|piers?|walls?)\s*$", re.I)
        PH_RE = re.compile(r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER)\b", re.I)

        def sstr(v): return "" if v is None else str(v).strip()
        def nk(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
        def decs(t):
            out = set()
            for m in re.finditer(r"(?<![A-Za-z0-9_])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?", t.replace("\u2212", "-")):
                try: out.add(Decimal(m.group(0).replace(",", "")).normalize())
                except InvalidOperation: pass
            return out

        akeys = {rel: (nk(posixpath.basename(rel)), nk(rel)) for rel in active_texts}
        skeys = {rel: (nk(posixpath.basename(rel)), nk(rel)) for rel in superseded_texts}
        def mdoc(df, mp):
            dn = nk(df)
            if not dn: return None, 0.0
            dt = [t for t in dn.split() if len(t) >= 2]
            best, bs = None, 0.0
            for rel, (bk, fk) in mp.items():
                sk = re.sub(r"\s+(pdf|docx|xlsx|csv|txt|md|eml|ifc|dxf|json|xml|sec)$", "", bk)
                if dn == bk or dn == sk or dn == fk:
                    sc = 2.0 + len(sk) / 1000.0
                elif len(dn) >= 4 and (dn in fk or sk in dn):
                    sc = 1.0 + len(sk) / 1000.0
                else:
                    ft = set(fk.split())
                    if not dt: continue
                    sc = sum(1 for t in dt if t in ft) / max(len(dt), 1)
                    if sc < 0.6: continue
                if sc > bs:
                    best, bs = rel, sc
            return best, bs

        cited_set, pfind = set(), []
        non_empty = 0
        for idx, row in enumerate(rows, 1):
            rn = row.get("row_num", idx)
            ds, cs, vs = sstr(row.get("document")), sstr(row.get("clause")), sstr(row.get("value"))
            rs = sstr(row.get("requirement"))
            if not (ds or cs or rs or vs):
                continue
            non_empty += 1
            atxt = " ".join(sstr(v) for k, v in row.items() if k != "row_num")
            ma, sa = mdoc(ds, akeys)
            ms, ss = mdoc(ds, skeys)
            m_act, m_sup = None, None
            if ms and ss > sa: m_sup = ms
            elif ma: m_act = ma
            elif ms: m_sup = ms
            if m_sup:
                pfind.append({"row": rn, "code": "SUPERSEDED_OR_NON_GOVERNING_DOC", "detail": f"{ds!r} -> {m_sup}"})
            elif m_act:
                cited_set.add(m_act)
            elif ds:
                pfind.append({"row": rn, "code": "UNRESOLVED_DOC", "detail": f"{ds!r}"})
            cparts = [p.strip() for p in re.split(r"[;,]|(?:\band\b)", cs, flags=re.I) if p.strip()]
            if ";" in ds or len(cparts) > 2:
                pfind.append({"row": rn, "code": "MULTI_DOC_OR_CLAUSE_OVERLOAD", "detail": f"doc={ds[:40]!r} clause={cs[:50]!r}"})
            if GUID_RE.search(cs):
                pfind.append({"row": rn, "code": "INSTANCE_ID_OR_GUID_AS_CLAUSE", "detail": cs[:60]})
            cm = THOUSANDS_RE.findall(atxt)
            if cm:
                pfind.append({"row": rn, "code": "THOUSANDS_COMMA", "detail": str(cm[:4])})
            vnums = NUM_RE.findall(vs)
            rnums = NUM_RE.findall(atxt)
            if len(vnums) > 6 or len(rnums) > max_nums_row:
                pfind.append({"row": rn, "code": "NUMBER_COUNT_EXCEEDED", "detail": f"val={len(vnums)}/6, row={len(rnums)}/{max_nums_row}"})
            hy = HYPHEN_RE.findall(vs)
            if hy:
                pfind.append({"row": rn, "code": "AMBIGUOUS_HYPHEN_NUMBER", "detail": str(hy[:4])})
            if COUNT_RE.match(vs):
                pfind.append({"row": rn, "code": "COLLAPSED_COUNT_ROW", "detail": vs})
            ph = PH_RE.findall(atxt)
            if ph:
                pfind.append({"row": rn, "code": "PLACEHOLDER_OR_GENERIC", "detail": str(ph[:4])})
            if m_act and cs:
                dtxt = active_texts[m_act]
                ctoks = re.findall(r"(?:Pset_[A-Za-z0-9_]+|(?:Section|Clause|Article|Table|Note|Part)\s+[A-Za-z0-9.\-]+|\b\d+(?:\.\d+){1,3}\b|§\s*\d+(?:\.\d+)*)", cs, re.I)
                fpos = -1
                for t in ctoks[:4]:
                    ct = t.lstrip("§").strip().lower()
                    mp = re.search(r"(?<![A-Za-z0-9.])" + re.escape(ct) + r"(?![A-Za-z0-9.])", dtxt, re.I)
                    if mp:
                        fpos = mp.start()
                        break
                if ctoks and fpos < 0:
                    pfind.append({"row": rn, "code": "CLAUSE_NOT_FOUND", "detail": f"{ctoks[:3]} not in {m_act}"})
                elif fpos >= 0 and vnums:
                    win = dtxt[max(0, fpos - 600) : fpos + 1800]
                    wdecs = decs(win)
                    miss, checked = [], 0
                    for ns in vnums[:4]:
                        try:
                            dv = Decimal(ns.replace("\u2212", "-")).normalize()
                        except InvalidOperation:
                            continue
                        if dv in (Decimal("0"), Decimal("1"), Decimal("2")):
                            continue
                        checked += 1
                        if dv not in wdecs:
                            miss.append(ns)
                    if checked > 0 and len(miss) == checked:
                        pfind.append({"row": rn, "code": "CROSS_CLAUSE_VALUE_MISMATCH", "detail": f"{miss[:3]} not near {cs[:40]!r} in {m_act}"})
        if non_empty > 380:
            pfind.append({"row": 0, "code": "ROW_CAP_RISK", "detail": f"{non_empty} rows exceeds 380"})

        active_only = sorted(x["rel"] for x in inventory if x.get("status") == "ACTIVE")
        zero_cit = [r for r in active_only if r not in cited_set]
        by_code = {}
        for f in pfind:
            by_code[f["code"]] = by_code.get(f["code"], 0) + 1
        result["register_audit"] = {
            "register_file": str(rp),
            "rows_read": len(rows),
            "rows_audited": non_empty,
            "schema_warnings": col_warnings,
            "active_project_files_total": len(active_only),
            "active_project_files_cited": len(active_only) - len(zero_cit),
            "active_file_coverage_pct": round(100.0 * (len(active_only) - len(zero_cit)) / len(active_only), 1) if active_only else None,
            "zero_citation_active_files": zero_cit[:40],
            "precision_issue_count": len(pfind),
            "precision_counts_by_code": by_code,
            "precision_findings": pfind[:40],
        }

# Mode 3: CSI MasterFormat Spec Hygiene Audit
if spec_path:
    sp_cand = Path(spec_path)
    if not sp_cand.is_absolute():
        sp_cand = root / sp_cand
    sp = Path(os.path.realpath(str(sp_cand)))
    if not in_root(str(sp)):
        result["spec_audit"] = {"error": f"spec_docx_path outside allowed root: {spec_path}"}
    elif not sp.exists():
        result["spec_audit"] = {"error": f"spec_docx_path not found: {spec_path}"}
    else:
        paras, dstat = read_docx_body_paras(sp)
        if dstat != "ok":
            result["spec_audit"] = {"file": str(sp), "docx_status": dstat, "error": f"DOCX unreadable or empty ({dstat})"}
        else:
            full = "\n".join(paras)
            STD_RE = re.compile(r"\b(?:ANSI/(?:IES|IEEE|NEMA|NFPA|UL|ASME|ASHRAE|TIA)|AEIC|ANSI|ASHRAE|ASME|ASTM|AWS|CSA|EIA|FCC|ICEA|IEC|IEEE|IES|ISO|MSS|NEMA|NETA|NFPA|SSPC|TIA|UFM|UFC|UL)\s+(?=[A-Z0-9.\-–—/\s]*\d)[A-Z0-9]+(?:[.\-–—/][A-Z0-9]+)*(?:\s+\d+(?:[.\-–—/][A-Z0-9]+)*)?\b")
            XREF_RE = re.compile(r"\bSection\s+(\d{2}\s+\d{2}\s+\d{2}(?:\.\d{2})?)(?:\s+([A-Z0-9][A-Z0-9\s/\-,&()]+?))?(?=[.;,\n]|(?:\s+(?:and|or|for|in|to|as|is|are|applies|apply|paragraph|part|regarding)\b)|$)", re.I)
            BRK_RE = re.compile(r"\[[^\]]{1,120}\]")
            FUSED_RE = re.compile(r"(?:\b(?:for|to|of|at|in|by|is|as|and)\d+\b|[a-z],[A-Za-z])")
            def nstd(s): return re.sub(r"\s+", " ", re.sub(r"[\u2010-\u2015\u2212]", "-", s.strip())).upper()
            def nsec(s):
                d = re.sub(r"\s+", "", s.strip())
                return f"{d[:2]} {d[2:4]} {d[4:6]}" if len(d) == 6 and d.isdigit() else re.sub(r"\s+", " ", s.strip())
            arts, cur, buf = [], "_HEADER", []
            for p in paras:
                if re.match(r"^(?:PART\s+[123]\b|\d+\.\d+(?:\.\d+)*\s+[A-Z])", p):
                    arts.append((cur, "\n".join(buf)))
                    cur, buf = p, [p]
                else:
                    buf.append(p)
            arts.append((cur, "\n".join(buf)))
            rchunks = [t for h, t in arts if re.match(r"^1\.\d+\s+REFERENCES\b", h, re.I)]
            bchunks = [t for h, t in arts if not re.match(r"^1\.\d+\s+REFERENCES\b", h, re.I)]
            listed = {nstd(m.group(0)) for m in STD_RE.finditer("\n".join(rchunks))}
            cited = {nstd(m.group(0)) for m in STD_RE.finditer("\n".join(bchunks))}
            pats = [r"\bUFC\s+\d+[\-–—]\d+[\-–—]\d+\b", r"\bSPECIFIER\s+NOTE\b", r"\*{3,}"]
            for extra_p in (prohib_pats or []):
                if extra_p not in pats:
                    pats.append(extra_p)
            phits, inv_pats = {}, []
            for pat in pats:
                try:
                    rx = re.compile(pat, re.I)
                    hs = sorted({m.group(0) for m in rx.finditer(full)})
                    if hs:
                        phits[pat] = hs[:15]
                except re.error as exc:
                    inv_pats.append(f"{pat!r}: {exc}")
            ntoc = {nsec(k): str(v).strip().upper() for k, v in project_toc.items()}
            xissues = []
            mdiv = re.search(r"(?:^|[^0-9])(\d{2})[\s_-]?\d{2}[\s_-]?\d{2}(?:[^0-9]|$)", sp.name)
            dpfx = mdiv.group(1) if mdiv else ""
            for m in XREF_RE.finditer(full):
                snum, stitle = nsec(m.group(1)), (m.group(2) or "").strip()
                if snum in ntoc:
                    if stitle and stitle.upper() != ntoc[snum]:
                        xissues.append(f"Section {snum}: got {stitle!r}, expected {ntoc[snum]!r}")
                elif ntoc and dpfx and snum.startswith(dpfx):
                    xissues.append(f"Dangling same-division ref to excluded Section {snum}")
            result["spec_audit"] = {
                "file": str(sp),
                "docx_status": dstat,
                "has_references_article": bool(rchunks),
                "listed_count": len(listed),
                "cited_count": len(cited),
                "listed_not_cited": sorted(listed - cited),
                "cited_not_listed": sorted(cited - listed),
                "prohibited_hits": phits,
                "invalid_patterns": inv_pats,
                "unresolved_brackets": BRK_RE.findall(full)[:20],
                "xref_issues": sorted(set(xissues))[:20],
                "fused_word_glitches": FUSED_RE.findall(full)[:15],
                "dangling_colons": [p[:100] for p in paras if p.endswith(":.")][:10],
                "article_headings": [h for h, _ in arts if h != "_HEADER"][:40],
            }

emit(result)
"""


def _build_exec_cmd(script_src: str, cfg: dict[str, Any]) -> str:
  """Passes `script_src` and JSON `cfg` via base64 heredoc stdin (avoids argv E2BIG)."""
  payload = json.dumps(
      {"script": script_src, "cfg": cfg}, ensure_ascii=False, allow_nan=False
  )
  payload_b64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
  return (
      "cd /tmp && PYTHONDONTWRITEBYTECODE=1 python3 -c \""
      "import base64,json,sys;"
      "sys.path=[p for p in sys.path if p not in ('','.')];"
      "d=json.loads(base64.b64decode(sys.stdin.read().strip()).decode());"
      "sys.argv=['hl_audit',json.dumps(d['cfg'],ensure_ascii=False,allow_nan=False)];"
      "exec(d['script'],{'__name__':'__main__'})"
      f"\" << 'HL_AUDIT_EOF'\n{payload_b64}\nHL_AUDIT_EOF"
  )


def _agent_workdir(agent: Any) -> str | None:
  sess = getattr(agent, "session", None)
  wd = getattr(sess, "workdir", None)
  return str(wd) if isinstance(wd, str) and wd else None


async def run_audit_tool(
    agent: Any, name: str, args: dict[str, Any]
) -> str:
  """Dispatches one read-only deterministic audit tool inside the container."""
  workdir = _agent_workdir(agent)
  is_read_only = bool(getattr(agent, "read_only", False))
  try:
    if name == "inspect_xlsx_live":
      raw_path = args.get("path")
      if not isinstance(raw_path, str) or not raw_path.strip():
        return "error: inspect_xlsx_live requires a non-empty 'path' string."
      resolved = agent.path(raw_path.strip())
      if _is_forbidden_path(resolved, workdir=workdir):
        return f"error: access to restricted path {raw_path!r} is not permitted."
      req_live = args.get("require_live_formulas", True)
      if not isinstance(req_live, bool):
        return "error: require_live_formulas must be a boolean."
      cmd = _build_exec_cmd(
          _XLSX_LIVE_SCRIPT,
          {
              "path": resolved,
              "allowed_root": workdir or "/",
              "require_live_formulas": req_live,
              "budget_sec": 155.0,
          },
      )
      return await agent.bash(cmd, timeout_sec=180)

    if name == "inspect_ifc_3d":
      raw_ifc = args.get("ifc_path")
      if not isinstance(raw_ifc, str) or not raw_ifc.strip():
        return "error: inspect_ifc_3d requires a non-empty 'ifc_path' string."
      resolved_ifc = agent.path(raw_ifc.strip())
      if _is_forbidden_path(resolved_ifc, workdir=workdir):
        return f"error: access to restricted path {raw_ifc!r} is not permitted."
      gen_script = args.get("generator_script")
      resolved_gen = None
      if gen_script is not None:
        if is_read_only:
          return (
              "error: generator_script execution is blocked in read-only"
              " Auditor mode; audit the delivered ifc_path directly."
          )
        if not isinstance(gen_script, str) or not gen_script.strip():
          return "error: generator_script must be a non-empty string."
        resolved_gen = agent.path(gen_script.strip())
        if _is_forbidden_path(resolved_gen, workdir=workdir):
          return (
              f"error: access to restricted path {gen_script!r} is not"
              " permitted."
          )
      check_det = args.get("check_determinism", False)
      if not isinstance(check_det, bool):
        return "error: check_determinism must be a boolean."
      tol_mm = _reject_bool_number(
          args["clash_tolerance_mm"] if "clash_tolerance_mm" in args else 2.0,
          "clash_tolerance_mm",
          min_val=0.0,
          max_val=500.0,
      )
      clear_h = _reject_bool_number(
          args["clear_height_min_mm"] if "clear_height_min_mm" in args else 2600.0,
          "clear_height_min_mm",
          min_val=0.0,
          max_val=50000.0,
      )
      ffl_mm = _reject_bool_number(
          args.get("ffl_mm"),
          "ffl_mm",
          allow_none=True,
          min_val=-100000.0,
          max_val=500000.0,
      )
      stack_h = _reject_bool_number(
          args["stack_headroom_min_mm"] if "stack_headroom_min_mm" in args else 300.0,
          "stack_headroom_min_mm",
          min_val=0.0,
          max_val=20000.0,
      )
      upper_z = _reject_bool_number(
          args.get("upper_boundary_z_mm"),
          "upper_boundary_z_mm",
          allow_none=True,
          min_val=-100000.0,
          max_val=500000.0,
      )
      plenum = args.get("underfloor_bounds_mm")
      if plenum is not None:
        if (
            not isinstance(plenum, list)
            or len(plenum) != 2
            or any(
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not math.isfinite(float(v))
                for v in plenum
            )
        ):
          return (
              "error: underfloor_bounds_mm must be a 2-number finite array"
              " [z_slab_top_mm, z_access_floor_bot_mm]."
          )
        if float(plenum[0]) >= float(plenum[1]):
          return (
              "error: underfloor_bounds_mm requires z_slab_top_mm <"
              " z_access_floor_bot_mm."
          )
      raw_to = args["script_timeout_sec"] if "script_timeout_sec" in args else 120
      if isinstance(raw_to, bool) or not isinstance(raw_to, int):
        return "error: script_timeout_sec must be an integer."
      script_to_int = max(10, min(240, raw_to))
      total_to = min(360, (script_to_int * (2 if check_det and resolved_gen else 1) if resolved_gen else 0) + 150)
      cfg = {
          "ifc_path": resolved_ifc,
          "allowed_root": workdir or "/",
          "read_only": is_read_only,
          "generator_script": resolved_gen,
          "check_determinism": check_det,
          "clash_tolerance_mm": tol_mm,
          "clear_height_min_mm": clear_h,
          "ffl_mm": ffl_mm,
          "stack_headroom_min_mm": stack_h,
          "upper_boundary_z_mm": upper_z,
          "underfloor_bounds_mm": plenum,
          "script_timeout_sec": script_to_int,
          "budget_sec": float(max(30, total_to - 15)),
      }
      cmd = _build_exec_cmd(_IFC_3D_SCRIPT, cfg)
      return await agent.bash(cmd, timeout_sec=total_to)

    if name == "scan_corpus_obligations":
      raw_root = args.get("root_dir", ".")
      if not isinstance(raw_root, str) or not raw_root.strip():
        raw_root = "."
      resolved_root = agent.path(raw_root.strip())
      if _is_forbidden_path(resolved_root, workdir=workdir):
        return f"error: access to restricted path {raw_root!r} is not permitted."
      reg_path = args.get("register_path")
      resolved_reg = None
      if reg_path is not None:
        if not isinstance(reg_path, str) or not reg_path.strip():
          return "error: register_path must be a non-empty string."
        resolved_reg = agent.path(reg_path.strip())
        if _is_forbidden_path(resolved_reg, workdir=workdir):
          return f"error: access to restricted path {reg_path!r} is not permitted."
      spec_path = args.get("spec_docx_path")
      resolved_spec = None
      if spec_path is not None:
        if not isinstance(spec_path, str) or not spec_path.strip():
          return "error: spec_docx_path must be a non-empty string."
        resolved_spec = agent.path(spec_path.strip())
        if _is_forbidden_path(resolved_spec, workdir=workdir):
          return f"error: access to restricted path {spec_path!r} is not permitted."
      toc = args.get("project_toc")
      if toc is not None and not isinstance(toc, dict):
        return "error: project_toc must be an object mapping section -> title."
      prohib = args.get("prohibited_patterns")
      if prohib is not None and (
          not isinstance(prohib, list)
          or not all(isinstance(x, str) for x in prohib)
      ):
        return "error: prohibited_patterns must be a list of regex strings."
      max_n = args.get("max_numbers_per_row", 8)
      if isinstance(max_n, bool) or not isinstance(max_n, int) or max_n < 1:
        return "error: max_numbers_per_row must be a positive integer."
      cfg = {
          "root_dir": resolved_root,
          "allowed_root": workdir or "/",
          "register_path": resolved_reg,
          "spec_docx_path": resolved_spec,
          "project_toc": toc,
          "prohibited_patterns": prohib,
          "max_numbers_per_row": max_n,
      }
      cmd = _build_exec_cmd(_CORPUS_SCAN_SCRIPT, cfg)
      return await agent.bash(cmd, timeout_sec=120)

    return f"error: unknown audit tool {name!r}"
  except (TypeError, ValueError, OSError) as exc:
    return f"error: {type(exc).__name__}: {exc}"
