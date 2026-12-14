# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Deterministic read-only engineering audit primitives for the task container.

All three tools (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`)
are domain-general, offline, workspace-confined, and read-only on deliverable
paths: temporary snapshots and recalculation happen exclusively inside private
`0700` per-step subdirectories under `/tmp/`, and every embedded script uses a
shared structured JSON emitter that guarantees valid UTF-8 JSON within 80 KiB
(never slicing raw JSON strings).

Pure-Python core functions (`read_docx_body_paras`, `audit_register_rows`,
`audit_csi_spec_paragraphs`) are defined once at module level and shared into
the container payload so local tests and container runs never drift.
"""

from __future__ import annotations

import base64
from decimal import Decimal, InvalidOperation
import inspect
import json
import math
from pathlib import Path
import posixpath
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

import engine

AUDIT_TOOLS = [
    engine.tool(
        "inspect_xlsx_live",
        "Deterministically audit an Excel (.xlsx) workbook using headless"
        " LibreOffice recalculation on an isolated /tmp snapshot: inventories"
        " original formulas (including ArrayFormula/DataTableFormula) before"
        " conversion, checks uncached disk formulas, lost formulas (including"
        " disappeared sheets), cell error types (#REF!, #DIV/0!, #VALUE!,"
        " #NAME?, #N/A, #NUM!, #SPILL!, Err:*), hardcoded values in"
        " total/calculated rows/columns, runs an unperturbed stability control"
        " to filter volatile formulas, and runs bounded per-input-sheet"
        " perturbation to verify live propagation. Strictly read-only on"
        " target file.",
        ["path"],
        path={
            "type": "string",
            "description": "Path to the .xlsx workbook inside the workspace.",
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
        "Deterministically audit an IFC 3D model from a private /tmp snapshot"
        " hashed from the exact copied bytes: verifies bundled EXPRESS rules"
        " inside installed ifcopenshell before running EXPRESS validation from"
        " a private empty temp dir, checks project length units, full 2D"
        " profile curves (including IfcCompositeCurve and IfcTrimmedCurve),"
        " complete finite triangle mesh coverage, dual BVH mesh clashes"
        " (deep penetrations > tol plus surface/touching contacts via"
        " allow_touching=True with verified interfaces and gravity-supported"
        " contacts separated) with bounding-box checks for missed coincident runs,"
        " global-and-local stacked-run vertical clearance,"
        " per-storey world FFL clear-height & plenum checks, and IFC4/IFC2X3"
        " sprinkler obstruction clearance. Note: generator_script re-execution"
        " is permitted only in Engineer mode (blocked in read-only Auditor).",
        ["ifc_path"],
        ifc_path={
            "type": "string",
            "description": "Path to the delivered .ifc file inside the workspace.",
        },
        checks={
            "type": "array",
            "items": {"type": "string", "enum": ["clash", "validation", "mep"]},
            "description": (
                "Use the default full audit for MEP models. For models with no"
                " MEP requirements, select [clash, validation]; inapplicable"
                " MEP clearance flags are reported as not_applicable."
            ),
        },
        include_proxies={
            "type": "boolean",
            "description": "Treat untyped building proxies as MEP runs (default false).",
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
                " (default 1.0)."
            ),
        },
        clear_height_min_mm={
            "type": "number",
            "description": (
                "Optional minimum overhead clear height above storey FFL in mm"
                " (supply from governing project criteria to check clearance)."
            ),
        },
        ffl_mm={
            "type": "number",
            "description": (
                "Optional uniform Finished Floor Level elevation in mm"
                " (when omitted, resolves per-storey world Z datum)."
            ),
        },
        stack_headroom_min_mm={
            "type": "number",
            "description": (
                "Optional minimum vertical clear gap in mm between"
                " XY-overlapping distribution runs (supply from governing"
                " project criteria)."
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
        " (default): inventories project files (PDF with per-page OCR check,"
        " DOCX, XLSX, CSV, EML, TXT, MD, SEC, JSON, XML, IFC PropertySets,"
        " DXF notes/paperspace), reports inventory & extraction completeness"
        " per file, classifies ACTIVE vs ARCHIVE_SUPERSEDED/TEMPLATE/LIBRARY,"
        " and indexes obligations. Mode 2 (register_path given): audits"
        " constraint register verified coverage and precision against active"
        " corpus documents (excluding the register itself). Mode 3"
        " (spec_docx_path given): audits CSI MasterFormat .docx reference"
        " parity (incl. ISO/IEC), prohibited patterns, TOC cross-references,"
        " submittal approval codes, and OOXML body structure.",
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
        expected_submittal_codes={
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Optional list of permitted submittal approval codes (e.g."
                " ['G, AE', 'G, RO', 'FIO']) for Mode 3 SUBMITTALS audit."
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

# Pure-Python regexes shared identically by module tests and container Mode 2/3.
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
# Require >=1 digit in standard designation within the same token (or short 1-3 letter series
# followed by a digit token, e.g. 'NEMA PB 1', 'ASTM A 36'); allow hyphen after org (TIA-568.1);
# do NOT cross '/' into another known standards org (NEMA WC 74/ICEA S-93-639 splits cleanly).
_STD_ORGS_PAT = (
    r"ANSI/(?:IES|IEEE|NEMA|NFPA|UL|ASME|ASHRAE|TIA|AISC|AWWA)|"
    r"ISO/IEC|BS/EN|EN/ISO|IEEE/ANSI|ACI/ASME|"
    r"AEIC|ANSI|ASHRAE|ASME|ASTM|AWS|CSA|EIA|FCC|ICEA|IEC|IEEE|IES|ISO|"
    r"MSS|NEMA|NETA|NFPA|SSPC|TIA|UFM|UFC|UL"
)
STD_REF_RE = re.compile(
    rf"\b(?:{_STD_ORGS_PAT})"
    r"(?:[\s\-]+)"
    r"(?:"
    r"(?=[A-Z0-9.\-–—/:]*\d)[A-Z0-9]+(?:(?:[.\-–—:]|/(?!(?:ANSI|ISO|IEC|IEEE|NEMA|ICEA|NFPA|UL|ASTM|ASME|ASHRAE|TIA|EIA|CSA|AWS|AWWA|AISC|ACI|NETA|AEIC|MSS|SSPC|BS|EN)\b))[A-Z0-9]+)*"
    r"|[A-Z]{1,3}\s+\d+(?:(?:[.\-–—:]|/(?!(?:ANSI|ISO|IEC|IEEE|NEMA|ICEA|NFPA|UL|ASTM|ASME|ASHRAE|TIA|EIA|CSA|AWS|AWWA|AISC|ACI|NETA|AEIC|MSS|SSPC|BS|EN)\b))[A-Z0-9]+)*"
    r")\b"
)
_NEMA_NON_STD_RE = re.compile(
    r"^NEMA\s+(?:(?:1[0-3]K?|[1-9](?:RX|SX|[RSXP])?)|L?\d+-\d+[RP])$",
    re.I,
)
CSI_XREF_RE = re.compile(
    r"\bSection\s+(\d{2}\s+\d{2}\s+\d{2}(?:\.\d{2}(?:\s+\d{2})?)?)",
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

_OOXML_W_NAMESPACES = (
    "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "http://purl.oclc.org/ooxml/wordprocessingml/main",
)

_FORBIDDEN_ROOT_PREFIXES = (
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/root",
    "/opt/harness",
)


def _is_forbidden_path(
    path: str,
    workdir: str | None = None,
    *,
    allow_tmp_work: bool = False,
) -> bool:
  """Rejects sensitive system paths, artifacts dirs, and escapes outside workdir."""
  if not path or not isinstance(path, str):
    return True
  norm = posixpath.normpath(path.replace("\\", "/"))
  for pref in _FORBIDDEN_ROOT_PREFIXES:
    if norm == pref or norm.startswith(pref + "/"):
      return True
  # Reject ANY path containing an 'artifacts' segment unconditionally.
  parts = [p.lower() for p in norm.split("/") if p]
  if "artifacts" in parts:
    return True
  # Fail closed unless a valid non-root absolute workdir is supplied.
  if not workdir or not isinstance(workdir, str):
    return True
  w_norm = posixpath.normpath(workdir.replace("\\", "/"))
  is_abs_w = bool(re.match(r"^(?:/|[A-Za-z]:/)", w_norm))
  is_fs_root = w_norm == "/" or bool(re.match(r"^[A-Za-z]:/?$", w_norm))
  if not is_abs_w or is_fs_root:
    return True
  if norm == w_norm or norm.startswith(w_norm + "/"):
    return False
  # Only Engineer generator_script may live under /tmp/work; target inputs never may.
  if allow_tmp_work and (norm == "/tmp/work" or norm.startswith("/tmp/work/")):
    return False
  return True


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
  """Normalizes dashes, org-number hyphen, whitespace, and trailing edition year."""
  s = re.sub(r"[\u2010-\u2015\u2212]", "-", raw.strip())
  s = re.sub(r"\s+", " ", s).upper()
  # Normalize 'TIA-568.1' -> 'TIA 568.1' for parity with spaced citations
  s = re.sub(r"^([A-Z]+(?:/[A-Z]+)?)-(\d)", r"\1 \2", s)
  # Strip trailing edition year suffix (:2022, :2009, -2020) for edition-agnostic parity
  s = re.sub(r"(?:[:\-](?:19|20)\d{2})$", "", s)
  return s


def _extract_std_refs(text: str) -> set[str]:
  """Extracts normalized standard references while excluding NEMA enclosure/receptacle ratings."""
  out: set[str] = set()
  for m in STD_REF_RE.finditer(text):
    raw = re.sub(r"[\u2010-\u2015\u2212]", "-", m.group(0).strip())
    raw = re.sub(r"\s+", " ", raw)
    if _NEMA_NON_STD_RE.match(raw):
      continue
    out.add(_norm_std_ref(raw))
  return out


def _extract_signed_decimals(text: str) -> set[Decimal]:
  """Extracts exact signed Decimal numbers from text (handling commas/unicode minus)."""
  out: set[Decimal] = set()
  cleaned = text.replace("\u2212", "-")
  for m in re.finditer(
      r"(?<![A-Za-z0-9_])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?",
      cleaned,
  ):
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


def read_docx_body_paras(p: Path) -> tuple[list[str], str]:
  """Extracts paragraphs strictly from OOXML w:document/w:body with OPC _rels/.rels resolution."""
  paras: list[str] = []
  try:
    with zipfile.ZipFile(p) as zf:
      names = set(zf.namelist())
      if "[Content_Types].xml" not in names:
        return [], "corrupt:missing_content_types"
      doc_part: str | None = None
      if "_rels/.rels" in names:
        try:
          rels_rt = ET.fromstring(zf.read("_rels/.rels"))
          for rel_el in rels_rt.iter():
            if rel_el.tag.endswith("Relationship"):
              rtype = rel_el.attrib.get("Type", "")
              target = rel_el.attrib.get("Target", "")
              if rtype.endswith("/officeDocument") and target:
                cand = posixpath.normpath(target.replace("\\", "/").lstrip("/"))
                if cand in names:
                  doc_part = cand
                  break
        except Exception:
          pass
      if doc_part is None and "word/document.xml" in names:
        doc_part = "word/document.xml"
      if doc_part is None:
        return [], "corrupt:missing_document_xml"
      raw_xml = zf.read(doc_part)
      rt = ET.fromstring(raw_xml)
      m_ns = re.match(r"^\{([^}]+)\}document$", rt.tag)
      if not m_ns or m_ns.group(1) not in _OOXML_W_NAMESPACES:
        return [], "corrupt:invalid_ooxml_root"
      ns = m_ns.group(1)
      body = rt.find(f"{{{ns}}}body")
      if body is None:
        return [], "corrupt:missing_w_body"
      p_tag = f"{{{ns}}}p"
      t_tag = f"{{{ns}}}t"
      tab_tag = f"{{{ns}}}tab"
      br_tag = f"{{{ns}}}br"
      cr_tag = f"{{{ns}}}cr"
      nbh_tag = f"{{{ns}}}noBreakHyphen"
      sh_tag = f"{{{ns}}}softHyphen"
      for pel in body.iter(p_tag):
        chunks: list[str] = []
        for el in pel.iter():
          if el.tag == t_tag and el.text:
            chunks.append(el.text)
          elif el.tag == tab_tag:
            chunks.append("\t")
          elif el.tag == br_tag or el.tag == cr_tag:
            chunks.append("\n")
          elif el.tag == nbh_tag:
            chunks.append("-")
          elif el.tag == sh_tag:
            continue
        txt = "".join(chunks).strip()
        if txt:
          paras.append(txt)
    return paras, ("ok" if paras else "empty")
  except Exception as exc:
    return [], f"corrupt:{type(exc).__name__}"


def audit_register_rows(
    rows: list[dict[str, Any]],
    active_docs: dict[str, str],
    superseded_docs: dict[str, str] | None = None,
    row_cap_warn: int = 380,
    max_numbers_per_row: int = 8,
    max_numbers_in_value: int = 6,
    incomplete_active_docs: set[str] | None = None,
    coverage_denominator_docs: set[str] | None = None,
) -> dict[str, Any]:
  """Pure-Python bidirectional precision & verified-recall audit on register rows."""
  superseded_docs = superseded_docs or {}
  incomplete_set = set(incomplete_active_docs or ())
  denom_set = (
      set(coverage_denominator_docs) & set(active_docs.keys())
      if coverage_denominator_docs is not None
      else set(active_docs.keys())
  )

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

  def _best_doc_matches(
      doc_field: str, mapping: dict[str, tuple[str, str]]
  ) -> tuple[list[str], float]:
    dn = _norm_key(doc_field)
    if not dn:
      return [], 0.0
    d_tokens = [t for t in dn.split() if len(t) >= 2]
    best_rels: list[str] = []
    best_score = 0.0
    for rel, (base_k, full_k) in mapping.items():
      stem_k = re.sub(
          r"\s+(pdf|docx|xlsx|csv|txt|md|eml|ifc|dxf|json|xml|sec)$",
          "",
          base_k,
      )
      if dn == full_k:
        score = 3.0
      elif dn == base_k or dn == stem_k:
        score = 2.0
      elif len(dn) >= 4 and dn in full_k:
        score = 1.0
      elif (
          len(dn) >= 4
          and len(stem_k) >= 4
          and re.search(r"(?:^| )" + re.escape(stem_k) + r"(?: |$)", dn)
      ):
        score = 1.0
      else:
        f_tokens = set(full_k.split())
        if not d_tokens:
          continue
        overlap = sum(1 for t in d_tokens if t in f_tokens)
        score = overlap / max(len(d_tokens), 1)
        if score < 0.6:
          continue
      if score > best_score + 1e-9:
        best_rels = [rel]
        best_score = score
      elif abs(score - best_score) <= 1e-9:
        best_rels.append(rel)
    return sorted(best_rels), best_score

  raw_cited_active: set[str] = set()
  verified_cited_active: set[str] = set()
  findings: list[dict[str, Any]] = []
  non_empty_rows = 0
  rows_verified = 0
  unverified_rows: list[Any] = []

  bare_num_re = re.compile(r"^\d+(?:\.\d+)+$")
  clause_kw_before_re = re.compile(
      r"(?:\b(?:section|clause|article|table|note|part|para(?:graph)?|item|"
      r"comply[ \t]+with)\s+|§\s*)$",
      re.I,
  )
  unit_symbol = (
      r"(?:m|mm|cm|km|ft|in|yd|psi|psf|ksi|kip|kips|kn|mpa|gpa|pa|mph|"
      r"v|kv|a|ma|w|kw|mw|kva|hz|gpm|cfm|lb|lbs|kg|ton|tons|s|sec|min|hr|deg|"
      r"kpa|kgf|gal|gph|l|m2|m3|cm2|m\u00b2|m\u00b3|cm\u00b2|ft2|sf|\u00bac|\u00baf)\b"
  )
  unit_after_re = re.compile(rf"^[ \t]*(?:[%°]|{unit_symbol}(?:/{unit_symbol})?\.?)", re.I)
  comma_decimal_re = re.compile(r"\d+,\d+")
  letter_heading_re = re.compile(r"[ \t]+(?:and|or)[ \t]+[A-Z]\b", re.I)
  minimum_heading_re = re.compile(rf"[ \t]+(?:and[ \t]+max\.|\d+(?:\.\d+)?[ \t]+{unit_symbol})", re.I)
  # The suffix distinguishes a unit in a measurement from a word in a heading.
  measurement_suffix_re = re.compile(
      r"^[ \t]*(?:$|[\d.,;:()\]!?+\u00b1\u2212]|[-/][ \t]*\d|"
      r"-?(?:min(?:imum)?|max(?:imum)?|clear|thick|wide|high|deep|long|nominal|typical|"
      r"width|height|length|depth|diameter|thickness|o\.c|shall|must|at|of|and|or|to|"
      r"per|from|with|without|between|above|below|under|over|before|after)\b)"
  )
  page_marker_re = re.compile(r"\[p\.\d+\]", re.I)
  clause_line_prefix = r"^[ \t]*(?:\[p\.\d+\][ \t]*)?"
  integer_heading_suffix = (
      rf"(?:[ \t]+|:[ \t]*)(?=(?-i:[A-Z]))"
      rf"(?:(?=In[ \t]+situ\b)|(?!{unit_symbol}(?:/{unit_symbol})?\.?(?:[^A-Za-z]|$)))"
  )
  next_clause_re = re.compile(
      clause_line_prefix
      + r"(?:(?:(?:Section|Clause|Article|Chapter|Appendix|Part|(?P<embedded>Table|Note))\s+|§\s*)"
      r"(?P<keyword>[A-Z0-9]+(?:\.\d+)*)(?!\w|[.,/-]\w)"
      r"|(?P<decimal>\d+(?:\.\d+)+)(?:(?:[.):][ \t]*|[ \t]+)(?=[A-Z])|[.):]?[ \t]*(?=\r?$))"
      rf"|(?P<integer>\d+){integer_heading_suffix})",
      re.I | re.M,
  )
  unnumbered_heading_re = re.compile(
      r"(?:(?<=\n\n)|(?<=\n\r\n))[ \t]*[A-Z][A-Z &/-]{3,}[A-Z][ \t]*\r?$",
      re.M,
  )

  def _is_measurement(text: str, position: int) -> bool:
    after = text[position : position + 64].partition("\n")[0].rstrip("\r")
    unit = unit_after_re.match(after)
    if not unit:
      return False
    rest = after[unit.end():]
    unit_text = unit.group().strip()
    has_quantity = bool(re.search(r"\d|;", rest))
    letter_heading = len(unit_text) == 1 and unit_text.isupper() and (
        re.match(r",[ \t]*[A-Z](?=[ \t]*,)", rest) or letter_heading_re.match(rest)
    )
    word_heading = (
        (unit_text in ("In", "IN") and re.match(r"[ \t]+situ\b", rest, re.I))
        or (unit_text in ("Min.", "MIN.") and minimum_heading_re.match(rest))
    )
    return not word_heading and (has_quantity or (not letter_heading and (
        unit_text in ("%", "°")
        or unit_text[0].islower()
        or bool(measurement_suffix_re.match(rest))
        or bool(re.match(r"[ \t]+[a-z]", rest))
        or bool(re.match(r"[ \t]+(?:clearance|headroom|spacing)\b", rest, re.I))
        or (after.isupper() and bool(measurement_suffix_re.match(rest.lower())))
    )))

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

    if not doc_s or not clause_s:
      findings.append({
          "row": rnum,
          "code": "MISSING_DOCUMENT_OR_CLAUSE",
          "detail": f"missing required citation field (doc={doc_s!r}, clause={clause_s!r})",
      })

    # 1. Path-first resolution across active AND archive with ambiguity detection.
    ma_list, sa = _best_doc_matches(doc_s, active_keys)
    ms_list, ss = _best_doc_matches(doc_s, sup_keys)
    matched_active: str | None = None
    matched_sup: str | None = None
    ambiguous_cands: list[str] = []

    if ms_list and ss > sa + 1e-9:
      matched_sup = ms_list[0]
    elif ms_list and ma_list and abs(ss - sa) <= 1e-9:
      ambiguous_cands = ma_list + ms_list
    elif len(ma_list) > 1:
      ambiguous_cands = ma_list
    elif len(ma_list) == 1:
      matched_active = ma_list[0]
    elif ms_list:
      matched_sup = ms_list[0]

    is_exact_doc = bool(matched_active and sa >= 2.0)
    if ambiguous_cands:
      findings.append({
          "row": rnum,
          "code": "AMBIGUOUS_DOC_MATCH",
          "detail": f"document={doc_s!r} tied across {ambiguous_cands[:4]}; use relative path",
      })
    elif matched_sup:
      findings.append({
          "row": rnum,
          "code": "SUPERSEDED_OR_NON_GOVERNING_DOC",
          "detail": f"document={doc_s!r} matches archived/superseded {matched_sup}",
      })
    elif matched_active:
      raw_cited_active.add(matched_active)
      if not is_exact_doc:
        findings.append({
            "row": rnum,
            "code": "FUZZY_DOC_MATCH",
            "detail": f"document={doc_s!r} only fuzzy-matched {matched_active}; cite exact filename/path",
        })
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
    is_guid_clause = bool(GUID_OR_ID_RE.search(clause_s))
    if is_guid_clause:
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

    # 9-10. Clause-bounded lookup & ALL signed-Decimal value verification
    row_clause_ok = False
    row_value_ok = True
    if matched_active and clause_s and not is_guid_clause:
      doc_txt = active_docs[matched_active]
      if not doc_txt:
        findings.append({
            "row": rnum,
            "code": "DOC_TEXT_EMPTY_UNVERIFIED",
            "detail": f"extracted text for {matched_active} is empty; cannot verify clause {clause_s[:40]!r}",
        })
      else:
        def _containing_heading(position: int) -> re.Match[str] | None:
          line_start = doc_txt.rfind("\n", 0, position) + 1
          heading = next_clause_re.match(doc_txt, line_start)
          if heading and heading["decimal"] and _is_measurement(doc_txt, heading.end("decimal")):
            return None
          return heading if heading and position <= heading.end() else None

        c_tokens = re.findall(
            r"(?:Pset_[A-Za-z0-9_]+|"
            r"(?:Section|Clause|Article|Table|Note|Part)\s+[A-Za-z0-9.\-]+|"
            r"\b\d+(?:\.\d+){1,3}\b|"
            r"§\s*\d+(?:\.\d+)*)",
            clause_s,
            re.I,
        )
        if not c_tokens and comma_decimal_re.fullmatch(clause_s):
          c_tokens = [clause_s]
        all_found_positions: list[tuple[int, int, int, str]] = []
        missing_toks: list[str] = []
        weak_toks: list[str] = []
        for tok in c_tokens:
          clean_tok = tok.lstrip("§").strip().lower()
          tok_pat = r"\s+".join(re.escape(part) for part in clean_tok.split())
          rx = re.compile(
              r"(?<![A-Za-z0-9.])" + tok_pat + r"(?![A-Za-z0-9])(?!\.\d)",
              re.I,
          )
          matches = list(rx.finditer(doc_txt))
          if not matches:
            missing_toks.append(tok)
            continue
          if bare_num_re.fullmatch(clean_tok) or comma_decimal_re.fullmatch(clean_tok):
            strong_pos: list[tuple[int, int, int, str]] = []
            for m_pos in matches:
              st_i, en_i = m_pos.start(), m_pos.end()
              line_prefix = doc_txt[doc_txt.rfind("\n", 0, st_i) + 1 : st_i].strip()
              line_start = not line_prefix or bool(page_marker_re.fullmatch(line_prefix))
              before_snip = doc_txt[max(0, st_i - 24) : st_i]
              has_kw = bool(clause_kw_before_re.search(before_snip))
              if (line_start or has_kw) and not _is_measurement(doc_txt, en_i):
                priority = 0 if line_start or _containing_heading(st_i) else 1
                strong_pos.append((priority, st_i, en_i, clean_tok))
            if strong_pos:
              all_found_positions.extend([p for p in strong_pos if p[0] == 0] or strong_pos)
            else:
              weak_toks.append(tok)
          else:
            code = re.search(r"\d+(?:\.\d+)*", clean_tok) if " " in clean_tok else None
            positions = []
            for m_pos in matches:
              st_i = m_pos.start()
              priority = 0 if _containing_heading(st_i) else 1
              positions.append((priority, st_i, m_pos.end(), code.group() if code else ""))
            all_found_positions.extend([p for p in positions if p[0] == 0] or positions)

        def _check_vals_in_windows(
            positions: list[tuple[int, int, str]],
            is_freeform: bool,
            item_label_re: re.Pattern[str] | None = None,
        ) -> list[str]:
          req_decs: list[tuple[str, Decimal]] = []
          for num_str in val_nums[:12]:
            raw_clean = num_str.replace("\u2212", "-")
            try:
              dv = Decimal(raw_clean).normalize()
            except InvalidOperation:
              continue
            if not is_freeform:
              is_isolated_small_int = (
                  len(val_nums) == 1
                  and raw_clean in ("1", "2")
                  and "." not in raw_clean
                  and not raw_clean.startswith("-")
                  and not re.search(r"\b[12]\s*[a-z%°]", val_s, re.I)
              )
              if is_isolated_small_int:
                continue
            req_decs.append((num_str, dv))
          if not req_decs:
            return []
          best_missing: list[str] | None = None
          for fpos, label_end, code in positions:
            item_label = item_label_re.match(doc_txt, fpos) if item_label_re else None
            win_start = label_end if is_freeform else fpos
            win_end = len(doc_txt)
            next_newline = doc_txt.find("\n", label_end)
            line_end = next_newline if next_newline >= 0 else win_end
            heading = _containing_heading(fpos)
            if item_label:
              for next_item in item_label_re.finditer(doc_txt, pos=line_end):
                if len(next_item[1]) <= len(item_label[1]):
                  win_end = next_item.start()
                  break
            elif is_freeform and item_label_re is None:
              win_end = min(win_end, fpos + 1500)
              win_start = max(0, fpos - 100)
            elif not heading:
              # A reference within a sentence can support values on that line.
              win_end = line_end
            if item_label or heading:
              tail_heading = unnumbered_heading_re.search(doc_txt, pos=line_end, endpos=win_end)
              if tail_heading:
                win_end = tail_heading.start()
              for next_clause in next_clause_re.finditer(doc_txt, pos=line_end, endpos=win_end):
                embedded_heading = heading and heading["embedded"]
                if next_clause["embedded"] and not embedded_heading:
                  continue
                next_code = next_clause["decimal"] or next_clause["keyword"] or next_clause["integer"] or ""
                if code and (next_code.startswith(code + ".") or (
                    heading and not embedded_heading and next_clause["keyword"] and next_code.count(".") > code.count(".")
                )):
                  continue
                # Bare list items inside a decimal clause restart from low integers.
                parent = code.partition(".")[0]
                if next_clause["integer"] and "." in code and parent.isdecimal() and int(next_code) <= int(parent):
                  continue
                if next_clause["decimal"] and _is_measurement(doc_txt, next_clause.end("decimal")):
                  continue
                win_end = next_clause.start()
                break
            window = page_marker_re.sub(" ", doc_txt[win_start:win_end])
            win_decs = _extract_signed_decimals(window)
            miss = [ns for ns, dv in req_decs if dv not in win_decs]
            if not miss:
              return []
            if best_missing is None or len(miss) < len(best_missing):
              best_missing = miss
          return best_missing or []

        if c_tokens and missing_toks:
          findings.append({
              "row": rnum,
              "code": "CLAUSE_NOT_FOUND",
              "detail": f"clause tokens {missing_toks[:3]} not found in {matched_active}",
          })
        elif c_tokens and weak_toks:
          findings.append({
              "row": rnum,
              "code": "WEAK_CLAUSE_MATCH",
              "detail": f"bare numeric clause {weak_toks[:3]} matched only as text or a measurement in {matched_active}",
          })
        elif all_found_positions:
          row_clause_ok = True
          if val_nums:
            ordered_pos = [(start, end, code) for _, start, end, code in sorted(all_found_positions)]
            missing_vals = _check_vals_in_windows(ordered_pos, is_freeform=False)
            if missing_vals:
              row_value_ok = False
              findings.append({
                  "row": rnum,
                  "code": "CROSS_CLAUSE_VALUE_MISMATCH",
                  "detail": (
                      f"signed values {missing_vals[:4]} not near clause"
                      f" {clause_s[:40]!r} in {matched_active}"
                  ),
              })
        else:
          # Freeform references need whole words. A bare item code also needs
          # a line label or a clause keyword to distinguish it from a quantity.
          free_pattern = r"\s+".join(re.escape(word) for word in clause_s.split())
          item_label_re = None
          if re.fullmatch(r"[0-9]+|[A-Za-z]", clause_s):
            label_code = r"[0-9]+" if clause_s.isdecimal() else r"[A-Za-z]"
            plain = integer_heading_suffix if clause_s.isdecimal() else r"(?!)"
            item_label_re = re.compile(
                r"^([ \t]*)(?:\[p\.\d+\][ \t]*)?"
                rf"(?:\(({label_code})\)|({label_code})(?:\)|\.(?=[ \t\r\n]|$)|{plain}))",
                re.I | re.M,
            )
            free_positions = [
                (label.start(), label.end(), clause_s) for label in item_label_re.finditer(doc_txt)
                if (label[2] or label[3]).casefold() == clause_s.casefold()
            ]
            free_rx = re.compile(
                r"(?<!\w)(?:(?:item|clause|section|article|chapter|appendix|para(?:graph)?\.?)[ \t]+"
                rf"|no\.[ \t]*){free_pattern}(?!\w|[.,/-]\w)",
                re.I,
            )
            keyword_positions = [
                (m.start(), m.end(), clause_s) for m in free_rx.finditer(doc_txt)
            ]
            heading_positions = [p for p in keyword_positions if _containing_heading(p[0])]
            free_positions.extend(heading_positions or ([] if free_positions else keyword_positions))
          else:
            free_rx = re.compile(rf"(?<!\w){free_pattern}(?!\w)", re.I)
            free_positions = [(m.start(), m.end(), "") for m in free_rx.finditer(doc_txt)]
          if free_positions:
            row_clause_ok = True
            if val_nums:
              miss_free = _check_vals_in_windows(
                  free_positions, is_freeform=True, item_label_re=item_label_re
              )
              if miss_free:
                row_value_ok = False
                findings.append({
                    "row": rnum,
                    "code": "CROSS_CLAUSE_VALUE_MISMATCH",
                    "detail": (
                        f"signed values {miss_free[:4]} not near freeform clause"
                        f" {clause_s[:40]!r} in {matched_active}"
                    ),
                })
          else:
            findings.append({
                "row": rnum,
                "code": "CLAUSE_NOT_FOUND",
                "detail": f"freeform clause {clause_s[:60]!r} not found in {matched_active}",
            })

    row_verified = bool(
        matched_active
        and is_exact_doc
        and row_clause_ok
        and row_value_ok
        and matched_active not in incomplete_set
    )
    if row_verified:
      verified_cited_active.add(matched_active)
      rows_verified += 1
    else:
      unverified_rows.append(rnum)

  if non_empty_rows > row_cap_warn:
    findings.append({
        "row": 0,
        "code": "ROW_CAP_RISK",
        "detail": f"{non_empty_rows} rows exceeds configured cap warning ({row_cap_warn})",
    })

  verified_in_denom = verified_cited_active & denom_set
  zero_citation = sorted(denom_set - verified_in_denom)
  total_active = len(denom_set)
  cov_pct = (
      round(100.0 * len(verified_in_denom) / total_active, 1)
      if total_active > 0
      else None
  )
  counts_by_code: dict[str, int] = {}
  for f in findings:
    counts_by_code[f["code"]] = counts_by_code.get(f["code"], 0) + 1

  return {
      "rows_read": len(rows),
      "rows_audited": non_empty_rows,
      "rows_verified": rows_verified,
      "rows_unverified": len(unverified_rows),
      "unverified_rows": unverified_rows[:40],
      "active_files_total": total_active,
      "active_files_cited": len(verified_in_denom),
      "raw_cited_active_files": len(raw_cited_active & denom_set),
      "active_file_coverage_pct": cov_pct,
      "zero_citation_active_files": zero_citation[:40],
      "zero_citation_omitted_count": max(0, len(zero_citation) - 40),
      "unverified_incomplete_active_files": sorted(incomplete_set & denom_set)[:40],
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
  norm_paras = [re.sub(r"[\u2010-\u2015\u2212]", "-", p) for p in paragraphs]
  full = "\n".join(norm_paras)
  numbered_hdr_re = re.compile(r"^(?:PART\s+[123]\b|\d+\.\d+(?:\.\d+)*\s+[A-Z])")
  known_unnum_hdr_re = re.compile(
      r"^(?:REFERENCES?(?:\s+STANDARDS)?|(?:(?:ACTION|INFORMATIONAL|CLOSEOUT)\s+)?SUBMITTALS|"
      r"SUMMARY|RELATED\s+REQUIREMENTS|DEFINITIONS|QUALITY\s+ASSURANCE|"
      r"DELIVERY,\s*STORAGE,\s*AND\s*HANDLING|WARRANTY|GENERAL|PRODUCTS|EXECUTION|"
      r"PANELBOARDS|MATERIALS|EQUIPMENT|INSTALLATION|FIELD\s+QUALITY\s+CONTROL|"
      r"TESTING|CLEANING|PROTECTION)$"
  )
  has_numbered = any(re.match(r"^\d+\.\d+(?:\.\d+)*\s+[A-Z]", p) for p in norm_paras)
  ref_hdr_re = re.compile(r"^(?:\d+\.\d+\s+)?REFERENCES?(?:\s+STANDARDS)?\b", re.I)
  org_hdr_re = re.compile(r"\([A-Z][A-Z0-9&/.-]{1,14}\)$")

  def _is_article_heading(p: str, in_refs: bool) -> bool:
    ps = p.strip()
    if numbered_hdr_re.match(ps):
      return True
    if known_unnum_hdr_re.match(ps):
      return True
    if (
        not has_numbered
        and 4 <= len(ps) <= 60
        and ps == ps.upper()
        and any(ch.isalpha() for ch in ps)
        and ";" not in ps
        and "." not in ps
        and not re.match(r"^(?:SD-\d+|SECTION\s+\d{2}|END\s+OF\s+SECTION)\b", ps)
        and not STD_REF_RE.search(ps)
        and not (in_refs and org_hdr_re.search(ps))
    ):
      return True
    return False

  articles: list[tuple[str, str]] = []
  cur, buf = "_HEADER", []
  for p in norm_paras:
    if _is_article_heading(p, bool(ref_hdr_re.match(cur))):
      articles.append((cur, "\n".join(buf)))
      cur, buf = p.strip(), [p]
    else:
      buf.append(p)
  articles.append((cur, "\n".join(buf)))

  sub_hdr_re = re.compile(
      r"^(?:\d+\.\d+\s+)?(?:(?:ACTION|INFORMATIONAL|CLOSEOUT)\s+)?SUBMITTALS\b",
      re.I,
  )
  ref_chunks = [txt for hdr, txt in articles if ref_hdr_re.match(hdr)]
  body_chunks = [txt for hdr, txt in articles if not ref_hdr_re.match(hdr)]
  has_refs_article = bool(ref_chunks)
  article_headings = [h for h, _ in articles if h != "_HEADER"]
  structure_status = (
      "ok" if (article_headings or has_refs_article) else "no_numbered_articles"
  )
  listed = _extract_std_refs("\n".join(ref_chunks))
  cited = _extract_std_refs("\n".join(body_chunks))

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
    s_clean = re.sub(r"\s+", " ", s.strip())
    m6 = re.fullmatch(r"(\d{2})(\d{2})(\d{2})(\.\d{2}(?:\s+\d{2})?)?", s_clean)
    if m6:
      return f"{m6.group(1)} {m6.group(2)} {m6.group(3)}{m6.group(4) or ''}"
    return s_clean

  norm_toc = {_norm_sec_num(k): str(v).strip().upper() for k, v in (project_toc or {}).items()}
  titles = set(norm_toc.values())
  longer_titles: dict[str, list[str]] = {}
  for title in titles:
    for boundary in re.finditer(" ", title):
      prefix = title[:boundary.start()]
      if prefix in titles:
        longer_titles.setdefault(prefix, []).append(title)

  def _starts_with_title(text: str, title: str) -> bool:
    return bool(title) and text.startswith(title) and (
        len(text) == len(title) or text[len(title)] in " ,.;:!?()"
    )

  xref_issues: list[str] = []
  div_prefix = ""
  own_sec_num = ""
  m_div = re.search(
      r"(?:^|[^0-9])(\d{2})[\s_-]?(\d{2})[\s_-]?(\d{2})(?:\.(\d{2})(?:[\s_-]?(\d{2}))?)?(?:[^0-9]|$)",
      posixpath.basename(filename),
  )
  if m_div:
    div_prefix = m_div.group(1)
    own_sec_num = f"{m_div.group(1)} {m_div.group(2)} {m_div.group(3)}"
    if m_div.group(4):
      own_sec_num += f".{m_div.group(4)}"
      if m_div.group(5):
        own_sec_num += f" {m_div.group(5)}"

  self_hdr_re = re.compile(r"^\s*(?:SECTION\s+\d{2}\s+\d{2}\s+\d{2}|END\s+OF\s+SECTION\b)", re.I)
  upper_title_re = re.compile(
      r"^([A-Z0-9][A-Z0-9/\-,&()]*(?:\s+[A-Z0-9][A-Z0-9/\-,&()]*)*)"
  )
  for p in norm_paras:
    if self_hdr_re.match(p):
      continue
    refs = list(CSI_XREF_RE.finditer(p))
    for i, m in enumerate(refs):
      sec_num = _norm_sec_num(m.group(1))
      if own_sec_num and sec_num == own_sec_num and sec_num not in norm_toc:
        continue
      tail_end = refs[i + 1].start() if i + 1 < len(refs) else len(p)
      tail = re.sub(r"\s+", " ", p[m.end(1):tail_end]).strip()
      if sec_num in norm_toc:
        req_title = norm_toc[sec_num]
        tail_up = tail.upper()
        if _starts_with_title(tail_up, req_title):
          if not any(_starts_with_title(tail_up, other) for other in longer_titles.get(req_title, ())):
            continue
        m_up = upper_title_re.match(tail)
        if m_up:
          cited_title = m_up.group(1).strip(" ,.-")
          if cited_title and cited_title.upper() != req_title:
            xref_issues.append(
                f"Section {sec_num}: got {cited_title!r}, expected {req_title!r}"
            )
      elif norm_toc and div_prefix and sec_num.startswith(div_prefix):
        xref_issues.append(
            f"Dangling same-division reference to excluded Section {sec_num}"
        )

  sub_chunks = [txt for hdr, txt in articles if sub_hdr_re.match(hdr)]
  sub_text = "\n".join(sub_chunks)
  bad_sub_codes: list[str] = []
  submittal_lines_unparsed: list[str] = []
  submittal_items_checked = 0
  submittal_status = "not_configured"
  sub_code_shape_re = re.compile(r"^[A-Z][A-Za-z0-9,\s/\-]{0,18}$")
  if expected_submittal_codes:
    if not sub_chunks:
      submittal_status = "missing_submittals_article"
    else:
      for ln in sub_text.splitlines():
        s_ln = ln.strip()
        if not s_ln or re.match(r"^SD-\d+\b", s_ln, re.I):
          continue
        if ";" in s_ln:
          _, code_raw = s_ln.rsplit(";", 1)
          code = code_raw.strip()
          if (
              code
              and sub_code_shape_re.fullmatch(code)
              and len(code.split()) <= 3
              and '"' not in code
              and not code.endswith(".")
          ):
            submittal_items_checked += 1
            if code not in expected_submittal_codes:
              bad_sub_codes.append(f"{s_ln[:80]} (code={code!r})")
          else:
            submittal_lines_unparsed.append(s_ln[:120])
      submittal_status = (
          "checked" if submittal_items_checked > 0 else "no_submittal_items_parsed"
      )

  return {
      "file": filename,
      "structure_status": structure_status,
      "has_references_article": has_refs_article,
      "listed_count": len(listed),
      "cited_count": len(cited),
      "listed_not_cited": sorted(listed - cited),
      "cited_not_listed": ([] if structure_status == "no_numbered_articles" else sorted(cited - listed)),
      "prohibited_hits": prohibited_hits,
      "invalid_patterns": invalid_patterns,
      "unresolved_brackets": BRACKET_RE.findall(full)[:20],
      "xref_check_status": "checked" if norm_toc else "not_configured",
      "xref_issues": sorted(set(xref_issues))[:20],
      "submittal_check_status": submittal_status,
      "submittal_items_checked": submittal_items_checked,
      "bad_submittal_codes": bad_sub_codes[:20],
      "submittal_lines_unparsed": submittal_lines_unparsed[:20],
      "fused_word_glitches": FUSED_WORD_RE.findall(full)[:15],
      "dangling_colons": [p[:100] for p in norm_paras if p.endswith(":.")][:10],
      "article_headings": article_headings[:40],
  }


# ---------------------------------------------------------------------------
# Shared container-side confinement, snapshot & bulletproof JSON emitter
# ---------------------------------------------------------------------------

_COMMON_PAYLOAD_HELPERS = r"""from __future__ import annotations
import hashlib, json, math as _cm_math, os, posixpath, re, stat, sys
from pathlib import Path

_FORBIDDEN_PREFS = ("/etc", "/proc", "/sys", "/dev", "/root", "/opt/harness")

def _sanitize_json(x, flag: list[bool]):
    if isinstance(x, float):
        if not _cm_math.isfinite(x):
            flag[0] = True
            return str(x)
        return x
    if isinstance(x, dict):
        return {str(k): _sanitize_json(v, flag) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_sanitize_json(v, flag) for v in x]
    return x

def _json_bytes(obj) -> bytes:
    nf = [False]
    clean = _sanitize_json(obj, nf)
    if nf[0] and isinstance(clean, dict):
        clean["non_finite_values_sanitized"] = True
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

def emit(obj, max_bytes: int = 80000) -> None:
    enc = _json_bytes(obj)
    if len(enc) + 1 <= max_bytes:
        print(enc.decode("utf-8"))
        return
    cur = dict(obj)
    cur["output_truncated_samples"] = True
    omitted = {}
    for cap in (20, 10, 5, 2, 0):
        for k, v in list(cur.items()):
            if isinstance(v, list) and len(v) > cap:
                omitted[k] = max(omitted.get(k, 0), len(v) - cap)
                cur[k] = v[:cap]
            elif isinstance(v, dict):
                if k in ("z_envelope_by_group", "sheet_propagation", "bvh_touching_by_class_pair") and len(v) > cap:
                    omitted[k] = max(omitted.get(k, 0), len(v) - cap)
                    cur[k] = dict(list(v.items())[:cap])
                elif k in ("register_audit", "spec_audit"):
                    sub = dict(v)
                    for sk, sv in list(sub.items()):
                        if isinstance(sv, list) and len(sv) > cap:
                            omitted[f"{k}.{sk}"] = max(omitted.get(f"{k}.{sk}", 0), len(sv) - cap)
                            sub[sk] = sv[:cap]
                    cur[k] = sub
        cur["truncated_sample_omissions"] = omitted
        enc = _json_bytes(cur)
        if len(enc) + 1 <= max_bytes:
            print(enc.decode("utf-8"))
            return
    # Guaranteed-valid compact summary fallback preserving key nested audit counts.
    summary = {
        "status": cur.get("status", "error"),
        "output_truncated_to_summary": True,
        "truncated_sample_omissions": {k: v for k, v in list(omitted.items())[:25]},
    }
    for sub_k in ("register_audit", "spec_audit"):
        if isinstance(cur.get(sub_k), dict):
            summary[sub_k] = {
                sk: (sv[:120] if isinstance(sv, str) else sv)
                for sk, sv in cur[sub_k].items()
                if isinstance(sv, (bool, int, float, str)) or sv is None
            }
    for k, v in cur.items():
        if k in summary:
            continue
        if isinstance(v, (bool, int, float)) or v is None:
            cand = dict(summary)
            cand[k] = v
            if len(_json_bytes(cand)) + 1 <= max_bytes - 256:
                summary = cand
        elif isinstance(v, str):
            cand = dict(summary)
            cand[k] = v[:120]
            if len(_json_bytes(cand)) + 1 <= max_bytes - 256:
                summary = cand
    print(_json_bytes(summary).decode("utf-8"))

def _has_artifacts_part(p: str) -> bool:
    norm = posixpath.normpath(p.replace("\\", "/"))
    return "artifacts" in [seg.lower() for seg in norm.split("/") if seg]

def _is_forbidden_sys(p: str) -> bool:
    norm = posixpath.normpath(p.replace("\\", "/"))
    return any(norm == pr or norm.startswith(pr + "/") for pr in _FORBIDDEN_PREFS)

def resolve_confined(raw_path: str, allowed_root_raw, *, expect: str = "file", allow_tmp_work: bool = False):
    if not isinstance(allowed_root_raw, str) or not allowed_root_raw.strip():
        return None, None, "allowed_root is required for workspace confinement"
    if not os.path.isabs(allowed_root_raw):
        return None, None, f"allowed_root must be absolute: {allowed_root_raw!r}"
    root_real = os.path.realpath(allowed_root_raw)
    if os.path.dirname(root_real) == root_real:
        return None, None, f"allowed_root cannot be filesystem root: {allowed_root_raw!r}"
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, None, "empty target path"
    if _has_artifacts_part(raw_path) or _is_forbidden_sys(raw_path):
        return None, None, f"restricted path rejected: {raw_path!r}"
    cand = raw_path if os.path.isabs(raw_path) else os.path.join(root_real, raw_path)
    real_p = os.path.realpath(cand)
    if _has_artifacts_part(real_p) or _is_forbidden_sys(real_p):
        return None, None, f"resolved path enters restricted area: {raw_path!r}"
    bases = [root_real]
    if allow_tmp_work:
        bases.append(os.path.realpath("/tmp/work"))
    matched_base = None
    for b in bases:
        try:
            if os.path.commonpath([b, real_p]) == b:
                matched_base = b
                break
        except ValueError:
            continue
    if matched_base is None:
        return None, None, f"path outside allowed workspace root: {raw_path!r}"
    try:
        st = os.stat(real_p)
    except OSError:
        return None, None, f"path not found: {raw_path!r}"
    if expect == "file" and not stat.S_ISREG(st.st_mode):
        return None, None, f"expected regular file: {raw_path!r}"
    if expect == "dir" and not stat.S_ISDIR(st.st_mode):
        return None, None, f"expected directory: {raw_path!r}"
    return real_p, matched_base, None

def open_confined_rb(real_p: str, base_real: str):
    # On POSIX walk components from base_real using O_NOFOLLOW + O_NONBLOCK to close
    # BOTH symlink TOCTOU and FIFO-open blocking races before fstat(S_ISREG).
    if hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"):
        clo = getattr(os, "O_CLOEXEC", 0)
        nonblk = getattr(os, "O_NONBLOCK", 0)
        rel = os.path.relpath(real_p, base_real)
        parts = [pt for pt in rel.split(os.sep) if pt and pt != "."]
        if not parts or any(pt == ".." or pt.lower() == "artifacts" for pt in parts):
            raise OSError(f"invalid relative path inside root: {rel!r}")
        cur_fd = os.open(base_real, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | clo)
        try:
            for part in parts[:-1]:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | clo, dir_fd=cur_fd)
                os.close(cur_fd)
                cur_fd = nxt
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | nonblk | clo, dir_fd=cur_fd)
        finally:
            os.close(cur_fd)
        st = os.fstat(file_fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(file_fd)
            raise OSError("target is not a regular file")
        return os.fdopen(file_fd, "rb")
    return open(real_p, "rb")

def snapshot_confined_file(raw_path: str, allowed_root_raw, dst_path: Path, *, hash_ifc_header_norm: bool = False):
    real_p, base_real, err = resolve_confined(raw_path, allowed_root_raw, expect="file")
    if err:
        return None, None, None, None, err
    h_raw = hashlib.sha256()
    h_norm = hashlib.sha256() if hash_ifc_header_norm else None
    total = 0
    in_hdr = True
    try:
        with open_confined_rb(real_p, base_real) as src_fh, open(dst_path, "wb") as dst_fh:
            if hash_ifc_header_norm:
                for line in src_fh:
                    dst_fh.write(line)
                    h_raw.update(line)
                    total += len(line)
                    if in_hdr and line.startswith(b"DATA;"):
                        in_hdr = False
                    if in_hdr and line.lstrip().startswith(b"FILE_NAME("):
                        continue
                    h_norm.update(line)
            else:
                while True:
                    chunk = src_fh.read(1 << 20)
                    if not chunk:
                        break
                    dst_fh.write(chunk)
                    h_raw.update(chunk)
                    total += len(chunk)
    except OSError as exc:
        return None, None, None, None, f"safe snapshot failed: {exc}"
    return real_p, h_raw.hexdigest(), (h_norm.hexdigest() if h_norm else None), total, None
"""

# ---------------------------------------------------------------------------
# Container-side Python payloads (executed from private /tmp dir, <= 80 KiB JSON)
# ---------------------------------------------------------------------------

_XLSX_LIVE_SCRIPT = _COMMON_PAYLOAD_HELPERS + r"""
import math, shutil, signal, subprocess, tempfile, time, xml.etree.ElementTree as _ET, zipfile as _zf
from bisect import bisect_right
from collections import defaultdict

cfg = json.loads(sys.argv[1])
allowed_root_raw = cfg.get("allowed_root")
src_raw = cfg["path"]
req_live = bool(cfg.get("require_live_formulas", True))
budget_sec = min(150.0, max(20.0, float(cfg.get("budget_sec", 145.0))))
deadline = time.monotonic() + budget_sec
has_alarm = hasattr(signal, "setitimer")
xlsx_result_emitted = False
active_lo_process = None
xlsx_temp_dir = None


def finish_xlsx(result):
  global xlsx_result_emitted
  if has_alarm:
    signal.setitimer(signal.ITIMER_REAL, 0)
  if not xlsx_result_emitted:
    xlsx_result_emitted = True
    emit(result)
    sys.stdout.flush()


def xlsx_time_expired(_signum, _frame):
  try:
    finish_xlsx({
        "status": "timed_out",
        "issues": [],
        "propagates": None,
        "tool_errors": ["Workbook inspection exceeded its time budget"],
    })
  finally:
    try:
      if active_lo_process is not None:
        active_lo_process.kill()
    finally:
      try:
        if xlsx_temp_dir is not None:
          shutil.rmtree(xlsx_temp_dir.name, ignore_errors=True)
      finally:
        # SystemExit can be swallowed by a workbook finalizer.
        os._exit(0)

# Bound workbook loading, saving and scanning as well as LibreOffice calls in the container.
if has_alarm:
  signal.signal(signal.SIGALRM, xlsx_time_expired)
  signal.setitimer(signal.ITIMER_REAL, budget_sec)

try:
    import openpyxl
    from openpyxl.utils import column_index_from_string as _col_idx
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
except ImportError as exc:
    finish_xlsx({"status": "error", "error": f"openpyxl unavailable: {exc}"})
    sys.exit(0)

try:
    from openpyxl.formula import Tokenizer as _FormulaTokenizer
except Exception:
    _FormulaTokenizer = None

EXCEL_ERRORS = {"#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "#SPILL!", "#CALC!"}
CALC_COL_RE = re.compile(
    r"\b(?:total|sub[\s-]*total|grand|amount|extended|cost|"
    r"(?:labor|equip(?:ment)?|material|subcontract)\s+usd)\b",
    re.I,
)
QTY_COL_RE = re.compile(r"\b(?:qty|quantit(?:y|ies)|quant)\b|^nos?\.?$", re.I)
RATE_COL_RE = re.compile(
    r"\b(?:rate|unit\s+(?:price|cost)|(?:price|cost)\s+per)\b"
    r"|^(?:[A-Z]{3}|\$)\s*/\s*(?:unit|ea(?:ch)?)\.?$", re.I,
)
DETAIL_RATE_RE = re.compile(r"(?:price|each)(?:\s*\([^)]*\))?", re.I)
INPUT_MEASURE_RE = re.compile(
    r"\b(?:area|length|width|height|volume|weight|count|param(?:eter)?s?)\b", re.I,
)
RESULT_WORD_RE = re.compile(r"\b(?:amount|total|cost|value)\b", re.I)
RESULT_OPERATOR_RE = re.compile(r"\bx\b|[*\u00d7=]", re.I)
TABLE_HEADER_RE = re.compile(r"\b(?:item|description|unit|value|price|name)\b", re.I)
PARAMETER_LABEL_COL_RE = re.compile(r"(?:param(?:eter)?s?|inputs?)", re.I)
SKIP_INPUT_RE = re.compile(
    r"\b(?:id|no|num|row|year|code|zip|clause|req|step|seg|set|phase|voltage)\b",
    re.I,
)
RATE_QTY_RE = re.compile(
    r"(?:rate|price|markup|takeoff|boq|bom|unit|cost|input|param|labor|equip|qty|quant)",
    re.I,
)
SUMMARY_SHEET_RE = re.compile(r"(?:summary|total|estimate|cost|boq|takeoff|result|output)", re.I)
TOTAL_LABEL_RE = re.compile(r"(?:grand\s+total|sub[\s-]*total|total)\b", re.I)
SUBTOTAL_PREFIX_RE = re.compile(r"(?:grand\s+total|sub[\s-]*total)\b", re.I)
PLAIN_TOTAL_LABEL_RE = re.compile(
    TOTAL_LABEL_RE.pattern + r"(?:\s+(?:cost|amount|price|value))?(?:\s*\([A-Z]{3}\))?\s*[:=-]?",
    re.I,
)
_TOTAL_SHEET = r"'(?:[^']|'')+'|[\w.]+"
_TOTAL_COORD = r"\$?[A-Z]{1,3}\$?[1-9]\d*"
_TOTAL_CELL = rf"(?:(?:{_TOTAL_SHEET})!)?{_TOTAL_COORD}"
_TOTAL_RANGE = rf"{_TOTAL_CELL}(?:\s*:\s*{_TOTAL_COORD})?"
TOTAL_SUM_RE = re.compile(
    r"=\s*(?:(?P<round>ROUND)\s*\(\s*)?(?:SUM\s*\(|SUBTOTAL\s*\(\s*(?:9|109)\s*,)\s*"
    rf"(?P<refs>{_TOTAL_RANGE}(?:\s*,\s*{_TOTAL_RANGE})*)\s*\)"
    r"(?(round)\s*,\s*[+-]?\d+\s*\))", re.I,
)
TOTAL_ADD_RE = re.compile(rf"=\s*(?P<refs>{_TOTAL_CELL}(?:\s*\+\s*{_TOTAL_CELL})+)", re.I)
TOTAL_REF_RE = re.compile(
    rf"(?:(?P<sheet>{_TOTAL_SHEET})!)?"
    r"\$?(?P<column>[A-Z]{1,3})\$?(?P<first>[1-9]\d*)"
    r"(?:\s*:\s*\$?(?P<last_column>[A-Z]{1,3})\$?(?P<last>[1-9]\d*))?", re.I,
)
# TODAY() is deterministic within a run and is handled by the unperturbed control pass.
NONDET_VOLATILE_RE = re.compile(r"\b(?:RAND|RANDBETWEEN|NOW)\s*\(", re.I)
_CELL_COORD_RE = re.compile(r"^\$?([A-Z]{1,3})\$?(\d+)$", re.I)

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

def cached_empty_str_coords(xlsx_path: Path) -> set[tuple[str, str]]:
    # Returns (sheet, coord) for formula cells explicitly cached as empty string (t='str'/'inlineStr' with <v>).
    cached: set[tuple[str, str]] = set()
    try:
        with _zf.ZipFile(xlsx_path, "r") as z:
            names = set(z.namelist())
            if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
                return cached
            rels = {}
            for el in _ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).iter():
                if el.tag.endswith("Relationship"):
                    rid = el.attrib.get("Id")
                    tgt = el.attrib.get("Target", "")
                    if rid and tgt:
                        norm_t = posixpath.normpath(("xl/" + tgt.lstrip("/")) if not tgt.startswith("xl/") and not tgt.startswith("/") else tgt.lstrip("/"))
                        rels[rid] = norm_t
            sheet_targets = {}
            for el in _ET.fromstring(z.read("xl/workbook.xml")).iter():
                if el.tag.endswith("sheet"):
                    sname = el.attrib.get("name")
                    rid = None
                    for ak, av in el.attrib.items():
                        if ak.endswith("}id") or ak == "r:id":
                            rid = av
                            break
                    if sname and rid and rid in rels:
                        sheet_targets[sname] = rels[rid]
            for sname, spath in sheet_targets.items():
                if spath not in names:
                    continue
                rt = _ET.fromstring(z.read(spath))
                for c_el in rt.iter():
                    if not c_el.tag.endswith("}c") and c_el.tag != "c":
                        continue
                    t_attr = c_el.attrib.get("t", "")
                    coord = c_el.attrib.get("r", "")
                    if not coord or t_attr not in ("str", "inlineStr", "s"):
                        continue
                    has_f = any(ch.tag.endswith("}f") or ch.tag == "f" for ch in c_el)
                    has_v = any(ch.tag.endswith("}v") or ch.tag == "v" for ch in c_el)
                    if has_f and has_v:
                        cached.add((sname, coord))
    except Exception:
        pass
    return cached

def is_formula_uncached(cv, s: str, coord: str, empty_str_set: set[tuple[str, str]]) -> bool:
    if cv.value is not None:
        return False
    if cv.data_type in ("s", "str") or (s, coord) in empty_str_set:
        return False
    return True

def _parse_coord_rc(coord: str):
    m = _CELL_COORD_RE.match(coord)
    if not m:
        return None
    try:
        col, row = _col_idx(m.group(1).upper()), int(m.group(2))
        return (col, row) if 1 <= col <= 16384 and 1 <= row <= 1048576 else None
    except Exception:
        return None

def _formula_dependencies(text, cur_sheet, sheet_keys):
  refs = []
  unknown = False
  conditional = False
  if _FormulaTokenizer is None or not text.startswith("="):
    return refs, True, conditional
  try:
    tokens = _FormulaTokenizer(text).items
  except Exception:
    return refs, True, conditional
  for token in tokens:
    if token.type == "FUNC" and token.subtype == "OPEN":
      name = token.value[:-1].rsplit(".", 1)[-1].upper()
      unknown |= name in ("INDIRECT", "OFFSET")
      conditional |= name in ("INDEX", "VLOOKUP", "HLOOKUP", "XLOOKUP")
    if (token.type, token.subtype) != ("OPERAND", "RANGE"):
      continue
    name, sep, ref = token.value.rpartition("!")
    if sep:
      sheet = name[1:-1].replace("''", "'") if name.startswith("'") and name.endswith("'") else name
      sheet = sheet.casefold()
    else:
      sheet = cur_sheet
    ref = ref.replace("$", "").upper()
    first, delim, last = ref.partition(":")
    start, end = _parse_coord_rc(first), _parse_coord_rc(last) if delim else None
    if delim and start is None and end is None:
      if re.fullmatch(r"[A-Z]{1,3}:[A-Z]{1,3}", ref):
        start, end = _parse_coord_rc(first + "1"), _parse_coord_rc(last + "1048576")
      elif first.isdecimal() and last.isdecimal():
        start, end = _parse_coord_rc("A" + first), _parse_coord_rc("XFD" + last)
    if sheet not in sheet_keys or start is None or (delim and end is None):
      # Defined names, table references and external links may hide dependencies.
      unknown = True
      continue
    refs.append((sheet, first, start, end))
  return refs, unknown, conditional

def _range_blocks(start, end):
  # Split an inclusive interval into aligned power-of-two blocks.
  first, last = sorted((start - 1, end - 1))
  while first <= last:
    fit = 1 << ((last - first + 1).bit_length() - 1)
    size = min(first & -first, fit) if first else fit
    yield first, size
    first += size

def compute_transitive_volatile(orig_formulas, seed_coords, sheet_names, stop_at):
  # Index each rectangular reference by compact blocks, then consume touched blocks once.
  if not seed_coords:
    return set(), set(), True
  sheet_keys = {s.casefold() for s in sheet_names}
  direct = defaultdict(list)
  ranges = defaultdict(dict)
  opaque = set()
  conditional_refs = set()
  indexed = 0
  edge_limit = 750000
  for dst, text in orig_formulas.items():
    if time.monotonic() >= stop_at:
      return set(seed_coords), set(), False
    refs, unknown, conditional = _formula_dependencies(text, dst[0].casefold(), sheet_keys)
    if unknown:
      opaque.add(dst)
      continue
    if conditional:
      conditional_refs.add(dst)
    for sheet, coord, start, end in refs:
      if end is None:
        direct[(sheet, coord)].append(dst)
        indexed += 1
      else:
        col_blocks = list(_range_blocks(start[0], end[0]))
        row_blocks = list(_range_blocks(start[1], end[1]))
        indexed += len(col_blocks) * len(row_blocks)
      if indexed > edge_limit:
        return set(seed_coords), set(), False
      if end is not None:
        for row, height in row_blocks:
          for col, width in col_blocks:
            blocks = ranges[sheet].setdefault((width, height), {})
            blocks.setdefault((col, row), []).append(dst)

  def walk(seeds, seen, *, include_conditional):
    queue = list(seeds - seen)
    seen.update(queue)
    while queue:
      if time.monotonic() >= stop_at:
        return False
      sheet, coord = queue.pop()
      sheet_key = sheet.casefold()
      buckets = [direct.pop((sheet_key, coord), ())]
      rc = _parse_coord_rc(coord)
      if rc:
        col, row = rc[0] - 1, rc[1] - 1
        for (width, height), blocks in ranges.get(sheet_key, {}).items():
          buckets.append(blocks.pop((col // width * width, row // height * height), ()))
      for bucket in buckets:
        for dst in bucket:
          if dst not in seen:
            if not include_conditional and dst in conditional_refs:
              opaque.add(dst)
              continue
            seen.add(dst)
            queue.append(dst)
    return True

  known = set()
  if not walk(seed_coords, known, include_conditional=False):
    return known, set(), False
  affected = set(known)
  complete = walk(opaque, affected, include_conditional=True)
  return affected, affected - known, complete

def is_number(value):
  return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))

def is_static_total(above, left, total_hint, total_label, total_context):
  adjacent = tuple(c for c in (above, left) if c is not None)
  has_formula = any(is_formula_cell(c) for c in adjacent)
  if total_label and (total_context or has_formula):
    return has_formula or any(is_number(c.value) for c in adjacent)
  return has_formula and total_hint

def aggregate_spans(refs, source_sheet, source_column, source_row, sheet_names):
  for ref in TOTAL_REF_RE.finditer(refs):
    sheet = ref["sheet"]
    if sheet and sheet.startswith("'"):
      sheet = sheet[1:-1].replace("''", "'")
    target = sheet_names.get(sheet.casefold()) if sheet else source_sheet
    col_name = ref["column"].upper()
    if target is None or (ref["last_column"] and ref["last_column"].upper() != col_name):
      continue
    column = _col_idx(col_name)
    first, last = sorted((int(ref["first"]), int(ref["last"] or ref["first"])))
    if target != source_sheet or (column == source_column and not first <= source_row <= last):
      yield target, column, first, last

def covers_total_range(ranges, row):
  index = bisect_right(ranges, row, key=lambda span: span[0]) - 1
  return index >= 0 and row <= ranges[index][1]

def table_header_rows(ws, max_col):
  header_patterns = (TABLE_HEADER_RE, CALC_COL_RE, QTY_COL_RE, RATE_COL_RE, INPUT_MEASURE_RE, SKIP_INPUT_RE)
  band = []
  recognized = False
  after_blank = False
  for index, row in enumerate(ws.iter_rows(max_col=max_col), start=1):
    numeric_cells = sum(is_number(cell.value) or is_formula_cell(cell) for cell in row)
    labels = {}
    matches = 0
    if numeric_cells < 2:
      labels = {
          cell.column: cell.value.strip()
          for cell in row if isinstance(cell.value, str) and cell.value.strip() and not is_formula_cell(cell)
      }
      matches = sum(any(pattern.search(label.replace("_", " ")) for pattern in header_patterns)
                    for label in labels.values())
    if numeric_cells >= 2 or numeric_cells and matches < 2:
      if recognized:
        yield index, band
      band = []
      recognized = False
      after_blank = False
    elif labels:
      if after_blank:
        if matches < 2:
          continue
        band = []
        after_blank = False
      band.append(labels)
      recognized |= matches >= 2
    elif recognized:
      after_blank = True
    else:
      band = []

def has_majority_row_amounts(ws_values, column, spans, last_row, qty_cols, rate_cols):
  matched = compared = 0
  for first, last in spans:
    for row in range(first, min(last, last_row) + 1):
      value = ws_values.cell(row, column).value
      if not is_number(value):
        continue
      quantities = [ws_values.cell(row, col).value for col in qty_cols]
      rates = [ws_values.cell(row, col).value for col in rate_cols]
      quantities = [qty for qty in quantities if is_number(qty)]
      rates = [rate for rate in rates if is_number(rate)]
      if not quantities or not rates:
        continue
      compared += 1
      if any(math.isclose(qty * rate, value, rel_tol=1e-9, abs_tol=1e-6)
             for qty in quantities for rate in rates):
        matched += 1
  return 2 * matched > compared

def recalc_lo(lo_bin: str | None, file_path: Path, out_dir: Path) -> tuple[Path | None, str]:
    global active_lo_process
    if not lo_bin:
        return None, "missing"
    rem = deadline - time.monotonic()
    if rem < 8.0:
        return None, "timed_out"
    prof = (out_dir / "lo_prof").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    to_s = int(min(60.0, max(8.0, rem - 2.0)))
    try:
        active_lo_process = subprocess.Popen(
            [
                lo_bin, "--headless", "--norestore", "--nolockcheck",
                f"-env:UserInstallation={prof.as_uri()}",
                "--convert-to", "xlsx", "--outdir", str(out_dir), str(file_path),
            ],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        with active_lo_process as process:
            try:
                process.communicate(timeout=to_s)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                return None, "timed_out"
    except FileNotFoundError:
        return None, "missing"
    finally:
        active_lo_process = None
    out_file = out_dir / file_path.name
    if process.returncode != 0 or not out_file.exists() or out_file.stat().st_size == 0:
        return None, f"crashed(rc={process.returncode})"
    return out_file, "ok"

def snap_workbook(wb_f, wb_v):
    # Only snapshot cells that ARE STILL active formulas so static overwrites cannot fake propagation.
    vals, errs = {}, []
    for s in wb_f.sheetnames:
        ws_f, ws_v = wb_f[s], wb_v[s]
        if not hasattr(ws_f, "iter_rows"):
            continue
        for row_f, row_v in zip(ws_f.iter_rows(), ws_v.iter_rows()):
            for cf, cv in zip(row_f, row_v):
                if is_error_cell(cv):
                    errs.append(f"{s}!{cf.coordinate}: {cv.value} (formula={formula_text(cf)[:60]})")
                if is_formula_cell(cf):
                    vals[(s, cf.coordinate)] = cv.value
    return vals, errs

def vals_differ(bv, pv) -> bool:
    if isinstance(bv, (int, float)) and isinstance(pv, (int, float)) and not isinstance(bv, bool) and not isinstance(pv, bool):
        if math.isfinite(float(bv)) and math.isfinite(float(pv)):
            return abs(float(pv) - float(bv)) > max(1e-6, 1e-6 * abs(float(bv)))
        return bv != pv
    return bv != pv and not (bv is None and pv is None)

_tmp_base = "/tmp" if os.path.isdir("/tmp") else None
xlsx_temp_dir = tempfile.TemporaryDirectory(dir=_tmp_base, prefix="hl_xlsx_")
with xlsx_temp_dir as tmp:
    os.chmod(tmp, 0o700)
    tmp_p = Path(tmp)
    snap_xlsx = tmp_p / "delivered.xlsx"
    real_src, src_sha, _, _, snap_err = snapshot_confined_file(src_raw, allowed_root_raw, snap_xlsx)
    if snap_err:
        finish_xlsx({"status": "error", "error": snap_err})
        sys.exit(0)

    try:
        wb_of = openpyxl.load_workbook(snap_xlsx, data_only=False)
        wb_ov = openpyxl.load_workbook(snap_xlsx, data_only=True)
    except Exception as exc:
        finish_xlsx({"status": "error", "error": f"openpyxl load failed: {exc}"})
        sys.exit(0)

    orig_empty_str_cached = cached_empty_str_coords(snap_xlsx)
    orig_formulas = {}
    total_ranges = defaultdict(lambda: defaultdict(list))
    aggregate_total_rows = set()
    formula_rows = defaultdict(list)
    last_value_rows = {}
    sheet_names = {name.casefold(): name for name in wb_of.sheetnames}
    nondet_volatile_coords = set()
    disk_uncached = 0
    chartsheets = []
    for s in wb_of.sheetnames:
        ws_f, ws_v = wb_of[s], wb_ov[s]
        if not hasattr(ws_f, "iter_rows"):
            chartsheets.append(s)
            continue
        for row_f, row_v in zip(ws_f.iter_rows(), ws_v.iter_rows()):
            row_has_total_label = None
            for cf, cv in zip(row_f, row_v):
                if is_formula_cell(cf):
                    ftxt = formula_text(cf)
                    orig_formulas[(s, cf.coordinate)] = ftxt
                    formula_rows[s, cf.column].append(cf.row)
                    last_value_rows[s, cf.column] = cf.row
                    aggregate = TOTAL_SUM_RE.fullmatch(ftxt.strip()) or TOTAL_ADD_RE.fullmatch(ftxt.strip())
                    if aggregate:
                        if row_has_total_label is None:
                            row_has_total_label = any(
                                not is_formula_cell(cell) and isinstance(cell.value, str)
                                and TOTAL_LABEL_RE.match(cell.value.strip().replace("_", " "))
                                for cell in row_f
                            )
                        if row_has_total_label:
                            aggregate_total_rows.add((s, cf.row))
                            for target, column, first, last in aggregate_spans(
                                aggregate["refs"], s, cf.column, cf.row, sheet_names,
                            ):
                                total_ranges[target][column].append((first, last))
                    if NONDET_VOLATILE_RE.search(ftxt):
                        nondet_volatile_coords.add((s, cf.coordinate))
                    if is_formula_uncached(cv, s, cf.coordinate, orig_empty_str_cached):
                        disk_uncached += 1
                elif is_number(cf.value):
                    last_value_rows[s, cf.column] = cf.row
    formula_total_ranges = defaultdict(dict)
    for s, columns in total_ranges.items():
        for column, ranges in columns.items():
            rows = formula_rows[s, column]
            formula_ranges = []
            for first, last in ranges:
                index = bisect_right(rows, first - 1)
                if index < len(rows) and rows[index] <= last:
                    formula_ranges.append((first, last))
            for spans, target in ((ranges, columns), (formula_ranges, formula_total_ranges[s])):
                merged = []
                for first, last in sorted(spans):
                    if merged and first <= merged[-1][1] + 1:
                        first, last = merged[-1][0], max(last, merged.pop()[1])
                    merged.append((first, last))
                target[column] = merged

    lo_bin = shutil.which("libreoffice") or shutil.which("soffice")
    lo_avail = lo_bin is not None
    lo_status = "ok" if lo_avail else "missing"
    errors, tool_errors, hardcoded, lost_formulas = [], [], [], []
    sheet_prop = {}
    untested_sheets = []
    truncated_col_sheets = []
    skipped_input_counts = {"header_skipped": 0, "capped_per_sheet": 0}
    unstable_coords = set()
    any_prop = False
    dead_sheets = []
    non_prop_sheets = []
    timed_out = False

    wb_f, wb_v = wb_of, wb_ov
    recalc_empty_str_cached = orig_empty_str_cached
    clean_xlsx = tmp_p / "clean.xlsx"
    if lo_avail:
        bdir = tmp_p / "base"
        bdir.mkdir()
        bcopy = bdir / "delivered.xlsx"
        try:
            wb_of.save(clean_xlsx)
            shutil.copyfile(clean_xlsx, bcopy)
            rec_base, st = recalc_lo(lo_bin, bcopy, bdir / "out")
            lo_status = st
            if rec_base is not None:
                recalc_empty_str_cached = cached_empty_str_coords(rec_base)
                wb_f = openpyxl.load_workbook(rec_base, data_only=False)
                wb_v = openpyxl.load_workbook(rec_base, data_only=True)
            else:
                tool_errors.append(f"LibreOffice baseline recalc {st}")
                if st == "timed_out":
                    timed_out = True
                lo_avail = False
        except OSError as exc:
            tool_errors.append(f"Temp I/O error: {exc}")
            lo_avail = False

    # Detect ANY original formula lost during LibreOffice recalculation — INCLUDING disappeared sheets!
    if lo_avail:
        for (s, coord), ftxt in orig_formulas.items():
            if s not in wb_f.sheetnames or not hasattr(wb_f[s], "iter_rows"):
                lost_formulas.append(f"{s}!{coord} (sheet_missing; was {ftxt[:50]})")
            elif not is_formula_cell(wb_f[s][coord]):
                lost_formulas.append(f"{s}!{coord} ({ftxt[:60]})")

    base_snap, base_errs = snap_workbook(wb_f, wb_v)
    errors.extend(base_errs)
    base_err_set = set(base_errs)

    # Unperturbed control recalc to identify unstable/volatile cells that shift with zero input changes.
    ctrl_ran = False
    if orig_formulas and req_live and lo_avail and (deadline - time.monotonic() > 28.0):
        cdir = tmp_p / "ctrl"
        cdir.mkdir()
        ccopy = cdir / "delivered.xlsx"
        try:
            shutil.copyfile(clean_xlsx, ccopy)
            rec_ctrl, cst = recalc_lo(lo_bin, ccopy, cdir / "out")
            if rec_ctrl is not None:
                wb_cf = openpyxl.load_workbook(rec_ctrl, data_only=False)
                wb_cv = openpyxl.load_workbook(rec_ctrl, data_only=True)
                csnap, _ = snap_workbook(wb_cf, wb_cv)
                wb_cf.close()
                wb_cv.close()
                for k, bv in base_snap.items():
                    if k in csnap and vals_differ(bv, csnap[k]):
                        unstable_coords.add(k)
                ctrl_ran = True
        except Exception:
            pass
        finally:
            shutil.rmtree(cdir, ignore_errors=True)

    inputs_by_sheet = {}
    for s in wb_of.sheetnames:
        ws_of = wb_of[s]
        if not hasattr(ws_of, "iter_rows"):
            continue
        if (ws_of.max_column or 0) > 200:
            truncated_col_sheets.append(s)
        ws_v = wb_v[s] if s in wb_v.sheetnames else wb_ov[s]
        max_col = min(ws_of.max_column or 1, 200)
        input_sheet = PARAMETER_LABEL_COL_RE.fullmatch(s.strip())
        header_bands = dict(table_header_rows(ws_of, max_col))
        hdrs = {}
        parameter_label_cols = qty_cols = detail_rate_cols = input_cols = calculated_cols = amount_cols = set()
        s_inputs = []
        sheet_total_ranges = total_ranges.get(s, {})
        sheet_formula_ranges = formula_total_ranges.get(s, {})
        sheet_last_row = ws_of.max_row
        for row_f in ws_of.iter_rows(max_col=max_col):
            row_number = row_f[0].row
            if row_number in header_bands:
              hdrs = {}
              parameter_label_cols = set()
              for labels in header_bands[row_number]:
                for c, label in labels.items():
                  hdrs[c] = (hdrs.get(c, "") + " " + label).strip()
                  if PARAMETER_LABEL_COL_RE.fullmatch(label) or (input_sheet and label.casefold() == "description"):
                    parameter_label_cols.add(c)
              normalized_hdrs = {col: hdr.replace("_", " ") for col, hdr in hdrs.items()}
              expression_cols = {
                  col for col, hdr in normalized_hdrs.items()
                  if RESULT_WORD_RE.search(hdr) and RESULT_OPERATOR_RE.search(hdr)
              }
              qty_cols = {col for col, hdr in normalized_hdrs.items() if QTY_COL_RE.search(hdr)} - expression_cols
              rate_cols = {col for col, hdr in normalized_hdrs.items() if RATE_COL_RE.search(hdr)} - expression_cols
              detail_rate_cols = rate_cols | {
                  col for col, hdr in normalized_hdrs.items() if DETAIL_RATE_RE.fullmatch(hdr)
              }
              measure_cols = {col for col, hdr in normalized_hdrs.items() if INPUT_MEASURE_RE.search(hdr)} - expression_cols
              input_cols = qty_cols | rate_cols | measure_cols
              calculated_cols = expression_cols | (
                  {col for col, hdr in normalized_hdrs.items() if CALC_COL_RE.search(hdr)} - input_cols
              )
              amount_cols = {
                  col for col, ranges in sheet_total_ranges.items()
                  if qty_cols and rate_cols and col <= max_col and col not in input_cols and col not in calculated_cols
                  and has_majority_row_amounts(ws_v, col, ranges, last_value_rows.get((s, col), 0), qty_cols, rate_cols)
              }
            label_cells = [c for c in row_f[:3] if isinstance(c.value, str) and not is_formula_cell(c)]
            labels = [c.value.strip().replace("_", " ") for c in label_cells]
            parameter_row = any(c.column in parameter_label_cols for c in label_cells)
            total_label = any(TOTAL_LABEL_RE.match(label) for label in labels)
            aggregate_row = total_label and (s, row_number) in aggregate_total_rows
            plain_total = total_label and any(PLAIN_TOTAL_LABEL_RE.fullmatch(label) for label in labels)
            detail_row = total_label and all(
                any(is_number(row_f[col - 1].value) or is_formula_cell(row_f[col - 1]) for col in columns)
                for columns in (qty_cols, detail_rate_cols)
            )
            total_hint = any(CALC_COL_RE.search(label) and not (INPUT_MEASURE_RE.search(label)
                             or QTY_COL_RE.search(label) or RATE_COL_RE.search(label)) for label in labels)
            for cf in row_f:
                coord = cf.coordinate
                cv = ws_v[coord]
                if is_formula_cell(cf):
                    if lo_avail and is_formula_uncached(cv, s, coord, recalc_empty_str_cached):
                        errors.append(f"{s}!{coord}: None after recalc")
                    continue
                fv = cf.value
                if is_number(fv):
                    hdr = hdrs.get(cf.column, "")
                    above = ws_of.cell(cf.row - 1, cf.column) if cf.row > 1 else None
                    left = row_f[cf.column - 2] if cf.column > 1 else None
                    calculated = cf.column in calculated_cols
                    input_like = cf.column in input_cols or parameter_row
                    in_total_range = not input_like and (
                        covers_total_range(sheet_formula_ranges.get(cf.column, ()), cf.row)
                        or (covers_total_range(sheet_total_ranges.get(cf.column, ()), cf.row)
                            and (calculated or cf.column in amount_cols))
                    )
                    typed_total = False
                    if (total_label and not detail_row and not parameter_row and not input_like and above is not None
                        and (calculated or plain_total)
                        and (is_number(above.value) or is_formula_cell(above))):
                      below = ws_of.cell(cf.row + 1, cf.column) if cf.row < sheet_last_row else None
                      typed_total = (
                          plain_total or any(SUBTOTAL_PREFIX_RE.match(label) for label in labels)
                          or below is None or not (is_number(below.value) or is_formula_cell(below))
                      )
                    if in_total_range or (
                        cf.row > 1
                        and not parameter_row
                        and (typed_total or is_static_total(
                            above, left, not total_label and (total_hint or calculated) and not input_like,
                            aggregate_row and not detail_row, total_context=aggregate_row,
                        ))
                    ):
                        hardcoded.append(f"{s}!{coord} (hdr={hdr[:30]!r}, val={fv})")
                    elif SKIP_INPUT_RE.search(hdr):
                        skipped_input_counts["header_skipped"] += 1
                    else:
                        # Include numeric 0 and row-1 numeric parameter cells!
                        s_inputs.append((cf.row, cf.column, fv))
        if s_inputs:
            if len(s_inputs) > 12:
                skipped_input_counts["capped_per_sheet"] += len(s_inputs) - 12
            inputs_by_sheet[s] = s_inputs[:12]

    ordered_sheets = sorted(
        inputs_by_sheet.keys(),
        key=lambda name: (0 if RATE_QTY_RE.search(name) else 1, name),
    )
    max_sheets = 6
    if len(ordered_sheets) > max_sheets:
        untested_sheets.extend(ordered_sheets[max_sheets:])
        ordered_sheets = ordered_sheets[:max_sheets]

    volatile_excl, volatile_unknown, closure_ok = compute_transitive_volatile(
        orig_formulas, unstable_coords | nondet_volatile_coords, wb_of.sheetnames, deadline,
    )
    if not closure_ok:
        tool_errors.append("Volatile dependency analysis exceeded its time or index budget")
        untested_sheets.extend(ordered_sheets)

    if orig_formulas and req_live and lo_avail and closure_ok:
        # Saving consumes the streams of embedded images. Reload these workbooks for each save.
        has_images = any(getattr(ws, "_images", ()) for ws in wb_of.worksheets)
        for idx, s in enumerate(ordered_sheets):
            if deadline - time.monotonic() < 12.0:
                timed_out = True
                untested_sheets.extend(ordered_sheets[idx:])
                break
            cells = inputs_by_sheet[s]
            pdir = tmp_p / "p_iter"
            shutil.rmtree(pdir, ignore_errors=True)
            try:
                pdir.mkdir()
                pfile = pdir / "delivered.xlsx"
                wb_p = openpyxl.load_workbook(snap_xlsx, data_only=False) if has_images else wb_of
                ws_p = wb_p[s]
                try:
                    for r, c, orig in cells:
                        if isinstance(orig, int) and not isinstance(orig, bool):
                            step = max(1, int(round(abs(orig) * 0.1))) if orig != 0 else 1
                            ws_p.cell(r, c).value = orig + (step if orig >= 0 else -step)
                        else:
                            fval = float(orig)
                            ws_p.cell(r, c).value = round(fval * 1.10 + (1.0 if fval >= 0 else -1.0), 6)
                    wb_p.save(pfile)
                finally:
                    if has_images:
                        wb_p.close()
                    else:
                        for r, c, orig in cells:
                            ws_p.cell(r, c).value = orig
                rec_p, pst = recalc_lo(lo_bin, pfile, pdir / "out")
                if rec_p is None:
                    sheet_prop[s] = {"status": pst, "propagates": None}
                    tool_errors.append(f"LibreOffice perturbation recalc for {s}: {pst}")
                    untested_sheets.append(s)
                    if pst == "timed_out":
                        timed_out = True
                        untested_sheets.extend(ordered_sheets[idx + 1:])
                        break
                    continue
                wb_pf = openpyxl.load_workbook(rec_p, data_only=False)
                wb_pv = openpyxl.load_workbook(rec_p, data_only=True)
                psnap, perrs = snap_workbook(wb_pf, wb_pv)
                wb_pf.close()
                wb_pv.close()
                new_errs = [e for e in perrs if e not in base_err_set]
                changed_same, changed_cross = 0, 0
                missing_coords, skipped_vol = 0, 0
                for (sh, co), bv in base_snap.items():
                    if (sh, co) in volatile_excl:
                        skipped_vol += 1
                        continue
                    if (sh, co) not in psnap:
                        missing_coords += 1
                        continue
                    pv = psnap[(sh, co)]
                    if vals_differ(bv, pv):
                        if sh == s:
                            changed_same += 1
                        else:
                            changed_cross += 1
                total_changed = changed_same + changed_cross
                ok_prop = (total_changed > 0 and len(new_errs) == 0 and missing_coords == 0)
                if total_changed == 0 and not new_errs and not missing_coords and volatile_unknown:
                    ok_prop = None
                    untested_sheets.append(s)
                sheet_prop[s] = {
                    "perturbed_inputs": len(cells),
                    "changed_same_sheet": changed_same,
                    "changed_cross_sheet": changed_cross,
                    "skipped_volatile_or_unstable": skipped_vol,
                    "missing_coords_on_perturb": missing_coords,
                    "new_errors_on_perturb": len(new_errs),
                    "propagates": ok_prop,
                }
                if ok_prop is None:
                    sheet_prop[s]["reason"] = "opaque_volatile_dependency"
                if ok_prop:
                    any_prop = True
            except Exception as exc:
                error = f"{type(exc).__name__}: {str(exc)[:120]}"
                sheet_prop[s] = {"error": error, "propagates": None}
                tool_errors.append(f"LibreOffice perturbation recalc for {s}: {error}")
                untested_sheets.append(s)
            finally:
                shutil.rmtree(pdir, ignore_errors=True)
        if any(info.get("reason") == "opaque_volatile_dependency" for info in sheet_prop.values()):
            tool_errors.append("opaque_volatile_dependency")
        non_prop_sheets = sorted(s for s, info in sheet_prop.items() if info["propagates"] is False)
        dead_sheets = [
            s for s in non_prop_sheets
            if RATE_QTY_RE.search(s) or SUMMARY_SHEET_RE.search(s)
        ]

    sheets_list = list(wb_of.sheetnames)
    wb_of.close()
    wb_ov.close()

    is_complete = (
        not timed_out
        and closure_ok
        and (len(orig_formulas) == 0 or lo_avail)
        and (
            not req_live
            or (
                lo_avail
                and (not orig_formulas or ctrl_ran)
                and len(untested_sheets) == 0
                and len(truncated_col_sheets) == 0
            )
        )
    )
    issues: list[str] = []
    if len(errors) > 0:
        issues.append("excel_errors_present")
    if len(lost_formulas) > 0:
        issues.append("lost_formulas_after_recalc")
    if len(hardcoded) > 0:
        issues.append("hardcoded_totals_found")
    if lo_avail and disk_uncached > 0:
        issues.append("disk_uncached_formulas")
    if req_live and len(orig_formulas) == 0:
        issues.append("no_formulas_but_live_required")
    if (
        req_live
        and lo_avail
        and len(orig_formulas) > 0
        and (non_prop_sheets or (not any_prop and not untested_sheets and closure_ok))
    ):
        issues.append("non_propagating_sheets")
    has_issues = len(issues) > 0
    if timed_out:
        final_status = "timed_out"
    elif not closure_ok:
        final_status = "incomplete"
    elif has_issues:
        final_status = "issues_found"
    elif not is_complete:
        final_status = "incomplete"
    else:
        final_status = "ok"

    # Never report propagates=True when check timed out, was incomplete, or skipped control recalc.
    prop_verdict = (
        (any_prop and len(non_prop_sheets) == 0 and len(lost_formulas) == 0)
        if (req_live and lo_avail and orig_formulas and is_complete)
        else None
    )

    out = {
        "status": final_status,
        "issues": issues,
        "tool_errors": tool_errors[:10],
        "file": real_src,
        "sha256": src_sha,
        "sheets": sheets_list,
        "chartsheets": chartsheets,
        "libreoffice_status": lo_status,
        "libreoffice_recalculated": lo_avail,
        "control_stability_ran": ctrl_ran,
        "has_formulas": len(orig_formulas) > 0,
        "formula_count": len(orig_formulas),
        "volatile_closure": "complete" if closure_ok else "truncated",
        "volatile_or_unstable_formula_count": len(volatile_excl),
        "lost_formulas_after_recalc_count": len(lost_formulas),
        "lost_formulas_after_recalc": lost_formulas[:15],
        "disk_uncached_formulas": disk_uncached,
        "excel_error_count": len(errors),
        "excel_errors": errors[:25],
        "hardcoded_total_count": len(hardcoded),
        "hardcoded_total_suspects": hardcoded[:25],
        "propagates": prop_verdict,
        "dead_input_sheets": dead_sheets,
        "non_propagating_sheets": non_prop_sheets,
        "untested_sheets": sorted(set(untested_sheets)),
        "truncated_column_sheets": truncated_col_sheets,
        "skipped_input_counts": skipped_input_counts,
        "sheet_propagation": sheet_prop,
    }
    finish_xlsx(out)
"""

_IFC_3D_WORKER = _COMMON_PAYLOAD_HELPERS + r"""
import math, re, tempfile
from collections import defaultdict

worker_input = json.loads(sys.argv[1])
cfg = worker_input["cfg"]
snap_path = Path(worker_input["snapshot"])
report = worker_input["report"]
tol_mm = float(cfg.get("clash_tolerance_mm", 1.0))
check_mep = "mep" in (cfg.get("checks") or ("clash", "validation", "mep"))
include_proxies = cfg.get("include_proxies", False)
clear_h = cfg.get("clear_height_min_mm")
clear_h = float(clear_h) if clear_h is not None else None
ffl_cfg = cfg.get("ffl_mm")
stack_h = cfg.get("stack_headroom_min_mm")
stack_h = float(stack_h) if stack_h is not None else None
upper_z = cfg.get("upper_boundary_z_mm")
plenum = cfg.get("underfloor_bounds_mm")

try:
    import numpy as np
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.unit
except ImportError as exc:
    emit({**report, "status": "error", "error": f"IFC stack unavailable: {exc}"})
    sys.exit(0)

try:
    import ifcopenshell.util.placement as _ifc_placement
except Exception:
    _ifc_placement = None
try:
    import ifcopenshell.util.element as _ifc_element
except Exception:
    _ifc_element = None

MEP_DIST = {
    "IfcCableCarrierSegment", "IfcCableSegment", "IfcPipeSegment", "IfcDuctSegment",
    "IfcCableCarrierFitting", "IfcPipeFitting", "IfcDuctFitting", "IfcValve", "IfcDamper",
}
MEP_DIST_TYPES = {f"{cls}Type" for cls in MEP_DIST}
PROXY_MEP_RE = re.compile(r"\b(?:duct|pipe|cable\s+tra(?:y|ys)|conduit)\b", re.I)
SPRINKLER_RE = re.compile(r"(?<![A-Z])SPRINKLER(?:DEFLECTOR|HEAD)?(?![A-Z])")
STRUCT_OBS = ("IfcBeam", "IfcSlab", "IfcColumn", "IfcMember", "IfcWall", "IfcFooting", "IfcPile")
ALLOWLIST_SCHEMAS = {"IFC4", "IFC4X3", "IFC4X3_ADD2", "IFC2X3"}

def _has_bundled_express_rules(schema_name: str) -> bool:
    # Verify exact rules/<schema_identifier>.py exists inside trusted ifcopenshell install dir
    # matching IfcOpenShell 0.8.x rule_executor lookup so it never falls back to CWD.
    pkg_dir = Path(ifcopenshell.__file__).resolve().parent
    rules_dir = pkg_dir / "express" / "rules"
    if not rules_dir.is_dir():
        return False
    target = rules_dir / f"{schema_name}.py"
    try:
        if target.is_file():
            real_e = target.resolve()
            if os.path.commonpath([str(pkg_dir), str(real_e)]) == str(pkg_dir):
                return True
    except OSError:
        return False
    return False

_tmp_base = "/tmp" if os.path.isdir("/tmp") else None

if __name__ == "__main__":
    report["ifcopenshell_version"] = str(getattr(ifcopenshell, "__version__", "unknown"))
    try:
        model = ifcopenshell.open(str(snap_path))
    except Exception as exc:
        emit({**report, "status": "error", "error": f"ifcopenshell.open failed: {exc}"})
        sys.exit(0)
    schema_id = str(getattr(model, "schema_identifier", None) or model.schema or "").upper()
    scale = float(ifcopenshell.util.unit.calculate_unit_scale(model))

    has_length_unit = False
    for ua in model.by_type("IfcUnitAssignment"):
        for u in (ua.Units or []):
            if getattr(u, "UnitType", None) == "LENGTHUNIT":
                has_length_unit = True
                break

    # Safe schema + EXPRESS validation from a private empty 0700 directory using snap_path!
    # Uses mutable dict (never module-scope `nonlocal`!) so script compiles cleanly.
    schema_errors, express_errors, aborted_rule_notes = [], [], []
    val_counts = {"schema": 0, "express": 0, "aborted": 0}
    validation_status = "unsupported"
    if schema_id in ALLOWLIST_SCHEMAS:
        try:
            import ifcopenshell.validate as ifc_val
            bundled_ok = _has_bundled_express_rules(schema_id)

            missing_express = None
            if bundled_ok:
                try:
                    from _pytest import assertion
                except ImportError:
                    missing_express = "express_unavailable(_pytest)"
            else:
                missing_express = "missing_bundled_express_rules"

            class _CapLog:
                def _fmt(self, msg, a):
                    try:
                        return str(msg) % a if a else str(msg)
                    except Exception:
                        return str(msg)
                def debug(self, msg, *a): pass
                def info(self, msg, *a):
                    txt = self._fmt(msg, a)
                    low = txt.lower()
                    if any(k in low for k in (
                        "recursionerror", "maximum recursion depth",
                        "aborted", "failed to evaluate", "skipped rule",
                    )):
                        val_counts["aborted"] += 1
                        if len(aborted_rule_notes) < 15:
                            aborted_rule_notes.append(txt[:200])
                def warning(self, msg, *a):
                    self.info(msg, *a)
                def log(self, lvl, msg, *a):
                    if isinstance(lvl, int) and lvl >= 40:
                        self.error(msg, *a)
                    else:
                        self.info(msg, *a)
                def critical(self, msg, *a):
                    val_counts["schema"] += 1
                    if len(schema_errors) < 15:
                        schema_errors.append(self._fmt(msg, a)[:240])
                def error(self, msg, *a):
                    txt = self._fmt(msg, a)
                    low = txt.lower()
                    if any(k in low for k in ("rule ", "where ", "express rule", "formal proposition")):
                        val_counts["express"] += 1
                        if len(express_errors) < 15:
                            express_errors.append(txt[:240])
                    else:
                        val_counts["schema"] += 1
                        if len(schema_errors) < 15:
                            schema_errors.append(txt[:240])

            old_cwd = os.getcwd()
            old_sys_path = list(sys.path)
            with tempfile.TemporaryDirectory(dir=_tmp_base, prefix="hl_ifc_val_") as vtmp:
                os.chmod(vtmp, 0o700)
                try:
                    os.chdir(vtmp)
                    vtmp_real = os.path.realpath(vtmp)
                    sys.path[:] = [
                        p for p in sys.path
                        if p not in ("", ".") and os.path.realpath(p) != vtmp_real
                    ]
                    ifc_val.validate(str(snap_path), _CapLog(), express_rules=missing_express is None)
                finally:
                    sys.path[:] = old_sys_path
                    os.chdir(old_cwd)
            if missing_express:
                validation_status = f"schema_only:{missing_express}"
            elif val_counts["aborted"] > 0:
                validation_status = "incomplete:rule_aborted"
            elif val_counts["schema"] > 0 or val_counts["express"] > 0:
                validation_status = "errors"
            else:
                validation_status = "ok"
        except Exception as exc:
            validation_status = f"incomplete:{type(exc).__name__}:{str(exc)[:100]}"
    schema_error_total = val_counts["schema"]
    express_error_total = val_counts["express"]
    aborted_rule_total = val_counts["aborted"]

    # Full 2D profile curve validation including CompositeCurve, TrimmedCurve, Conic, Line, BSpline.
    bad_profiles = []
    unchecked_profile_curves = []

    def _check_pt_2d(prof_id, label, pt):
        if pt is None:
            return
        coords = getattr(pt, "Coordinates", None)
        if coords is not None and len(coords) != 2:
            bad_profiles.append(f"#{prof_id} {label} point dim={len(coords)}")

    def _check_curve_2d(prof_id, label, curve, visited=None):
        if curve is None:
            return
        if visited is None:
            visited = set()
        cid = curve.id() if hasattr(curve, "id") else id(curve)
        if cid in visited:
            return
        visited.add(cid)
        if curve.is_a("IfcCompositeCurve"):
            for seg in (getattr(curve, "Segments", None) or []):
                _check_curve_2d(prof_id, f"{label}.Seg", getattr(seg, "ParentCurve", None), visited)
            return
        if curve.is_a("IfcTrimmedCurve"):
            _check_curve_2d(prof_id, f"{label}.Basis", getattr(curve, "BasisCurve", None), visited)
            for trim_attr in ("Trim1", "Trim2"):
                for item in (getattr(curve, trim_attr, None) or []):
                    if hasattr(item, "is_a") and item.is_a("IfcCartesianPoint"):
                        _check_pt_2d(prof_id, f"{label}.{trim_attr}", item)
            return
        if curve.is_a("IfcIndexedPolyCurve"):
            pts = getattr(curve, "Points", None)
            coord_list = getattr(pts, "CoordList", None) if pts is not None else None
            if coord_list is not None:
                for pt in coord_list:
                    if len(pt) != 2:
                        bad_profiles.append(f"#{prof_id} {label} CoordList dim={len(pt)}")
                        return
            return
        if curve.is_a("IfcPolyline"):
            for pt in (getattr(curve, "Points", None) or []):
                if len(getattr(pt, "Coordinates", ())) != 2:
                    bad_profiles.append(f"#{prof_id} {label} Polyline point dim!=2")
                    return
            return
        if curve.is_a("IfcConic"):
            pos = getattr(curve, "Position", None)
            if pos is not None:
                _check_pt_2d(prof_id, f"{label}.Position", getattr(pos, "Location", None))
            return
        if curve.is_a("IfcLine"):
            _check_pt_2d(prof_id, f"{label}.Pnt", getattr(curve, "Pnt", None))
            vec = getattr(curve, "Dir", None)
            ori = getattr(vec, "Orientation", None) if vec is not None else None
            if ori is not None and len(getattr(ori, "DirectionRatios", ())) != 2:
                bad_profiles.append(f"#{prof_id} {label} Line dir dim!=2")
            return
        if curve.is_a("IfcBSplineCurve"):
            for pt in (getattr(curve, "ControlPointsList", None) or []):
                if len(getattr(pt, "Coordinates", ())) != 2:
                    bad_profiles.append(f"#{prof_id} {label} BSpline point dim!=2")
                    return
            return
        unchecked_profile_curves.append(f"#{prof_id} {label} unsupported:{curve.is_a()}")

    for prof in model.by_type("IfcProfileDef"):
        pos = getattr(prof, "Position", None)
        if pos and getattr(pos, "Location", None):
            coords = getattr(pos.Location, "Coordinates", ())
            if len(coords) != 2:
                bad_profiles.append(f"#{prof.id()} Position.Location dim={len(coords)}")
        _check_curve_2d(prof.id(), "OuterCurve", getattr(prof, "OuterCurve", None))
        _check_curve_2d(prof.id(), "Curve", getattr(prof, "Curve", None))
        for ic in (getattr(prof, "InnerCurves", None) or []):
            _check_curve_2d(prof.id(), "InnerCurve", ic)

    # Build verified interface touching pairs ONLY from port-connection & opening-fill relations.
    # NEVER exempt broad IfcRelConnectsElements, IfcRelAggregates, or deep penetrations!
    interface_touch_pairs = set()
    def _mark_iface(e1, e2):
        if e1 is not None and e2 is not None and e1.id() != e2.id():
            interface_touch_pairs.add((min(e1.id(), e2.id()), max(e1.id(), e2.id())))

    port_owner = {}
    for rel in model.by_type("IfcRelNests"):
        own = getattr(rel, "RelatingObject", None)
        for sub in (getattr(rel, "RelatedObjects", None) or []):
            if sub.is_a("IfcDistributionPort"):
                port_owner[sub.id()] = own
    for rel in model.by_type("IfcRelConnectsPortToElement"):
        p = getattr(rel, "RelatingPort", None)
        el = getattr(rel, "RelatedElement", None)
        if p is not None and el is not None:
            port_owner[p.id()] = el
    for rel in model.by_type("IfcRelConnectsPorts"):
        p1 = getattr(rel, "RelatingPort", None)
        p2 = getattr(rel, "RelatedPort", None)
        if p1 is not None and p2 is not None:
            _mark_iface(port_owner.get(p1.id()), port_owner.get(p2.id()))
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
            _mark_iface(opening_host.get(op.id()), fill)

    # Resolve per-storey world Z elevations (mm) and multi-level element -> storey containment.
    all_storeys = list(model.by_type("IfcBuildingStorey"))
    storey_z_mm = {}
    for st in all_storeys:
        z_m = None
        if _ifc_placement is not None and getattr(st, "ObjectPlacement", None) is not None:
            try:
                mat = _ifc_placement.get_local_placement(st.ObjectPlacement)
                z_val = float(mat[2][3]) * scale
                if math.isfinite(z_val):
                    z_m = z_val
            except Exception:
                z_m = None
        if z_m is None and getattr(st, "Elevation", None) is not None:
            try:
                z_m = float(st.Elevation) * scale
            except Exception:
                z_m = None
        if z_m is not None and math.isfinite(z_m):
            storey_z_mm[st.id()] = z_m * 1000.0

    elem_storey = {}
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        st = getattr(rel, "RelatingStructure", None)
        if st is not None and st.id() in storey_z_mm:
            for el in (getattr(rel, "RelatedElements", None) or []):
                elem_storey[el.id()] = st.id()
    # Propagate storey ownership through multi-level IfcRelAggregates to fixed point.
    agg_edges = [
        (getattr(rel, "RelatingObject", None), getattr(rel, "RelatedObjects", None) or [])
        for rel in model.by_type("IfcRelAggregates")
    ]
    for _ in range(8):
        changed = False
        for own, subs in agg_edges:
            if own is not None and own.id() in elem_storey:
                sid = elem_storey[own.id()]
                for sub in subs:
                    if sub.id() not in elem_storey:
                        elem_storey[sub.id()] = sid
                        changed = True
        if not changed:
            break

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

    def _effective_type_obj(el):
        if _ifc_element is not None:
            try:
                t = _ifc_element.get_type(el)
                if t is not None:
                    return t
            except Exception:
                pass
        for rel in (getattr(el, "IsTypedBy", None) or []):
            t = getattr(rel, "RelatingType", None)
            if t is not None:
                return t
        for rel in (getattr(el, "IsDefinedBy", None) or []):
            if rel.is_a("IfcRelDefinesByType"):
                t = getattr(rel, "RelatingType", None)
                if t is not None:
                    return t
        return None

    def _classify_sprinkler(el, etype) -> tuple[bool, bool, bool]:
        # Returns (is_sprinkler, is_ambiguous_fire_terminal, deflector_assumed_from_bbox)
        # across BOTH IFC4 and IFC2X3 without guessing NOTDEFINED terminals as sprinklers!
        pt_occ = str(getattr(el, "PredefinedType", None) or "").strip().upper()
        pt_typ = str(getattr(etype, "PredefinedType", None) or "").strip().upper()
        eff_pt = pt_occ if pt_occ not in ("", "NOTDEFINED") else pt_typ
        is_fire_term = el.is_a("IfcFireSuppressionTerminal") or (
            el.is_a("IfcFlowTerminal") and etype is not None and etype.is_a("IfcFireSuppressionTerminalType")
        )
        if not is_fire_term:
            return False, False, False
        sprinkler_types = {"SPRINKLER", "SPRINKLERDEFLECTOR"}
        if eff_pt == "USERDEFINED":
            label = getattr(el, "ObjectType", None) if pt_occ == "USERDEFINED" else getattr(etype, "ElementType", None)
            if not label:
                label = getattr(etype, "ElementType", None)
            is_sprinkler = bool(SPRINKLER_RE.search(str(label or "").upper()))
            return is_sprinkler, not is_sprinkler, is_sprinkler
        if eff_pt in sprinkler_types:
            return True, False, True
        if eff_pt in ("", "NOTDEFINED"):
            return False, True, False
        return False, False, False

    def _distribution_kind(el, etype):
        typed = etype is not None and etype.is_a() in MEP_DIST_TYPES
        if el.is_a() in MEP_DIST or typed:
            return True, False
        if el.is_a() in ("IfcFlowSegment", "IfcFlowFitting"):
            return True, True
        if el.is_a("IfcBuildingElementProxy"):
            object_kind = str(getattr(el, "ObjectType", None) or "")
            return bool(include_proxies or PROXY_MEP_RE.search(object_kind)), False
        return False, False

    def _mesh_key(verts_mm, faces):
        rounded = np.round(verts_mm, decimals=4)
        rounded[rounded == 0] = 0
        coords, ids = np.unique(rounded, axis=0, return_inverse=True)
        triangles = np.unique(np.sort(ids.ravel()[faces], axis=1), axis=0)
        digest = hashlib.sha256(coords.tobytes())
        digest.update(triangles.tobytes())
        return digest.digest()

    def _vertical_face_normals(cross, area2):
        vertical = (area2 > 1e-12) & (np.abs(cross[:, 2]) <= area2 * 1e-8)
        normals = cross[vertical, :2] / area2[vertical, None]
        # Opposite faces share a projection axis.
        leading = normals[np.arange(len(normals)), np.argmax(np.abs(normals), axis=1)]
        return np.unique(np.round(normals * np.sign(leading[:, None]), 10), axis=0)

    meta, prods = {}, []
    failed_shapes = 0
    degenerate_meshes = 0
    ambiguous_fire_terminals = []
    ambiguous_dist_elements = []
    init_ok = bool(it.initialize())
    if init_ok:
        while True:
            try:
                sh = it.get()
                e = model.by_id(sh.id)
                if not (e.is_a("IfcOpeningElement") or e.is_a("IfcSpace")):
                    verts = np.asarray(sh.geometry.verts, dtype=float).reshape(-1, 3)
                    faces = np.asarray(sh.geometry.faces, dtype=int).reshape(-1, 3)
                    valid_mesh = (
                        len(verts) >= 3
                        and len(faces) >= 1
                        and bool(np.all(np.isfinite(verts)))
                        and int(faces.min()) >= 0
                        and int(faces.max()) < len(verts)
                    )
                    if valid_mesh:
                        tri = verts[faces]
                        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
                        area2 = np.linalg.norm(cross, axis=1)
                        # Require >50% of triangles to have positive area (reject mostly degenerate meshes).
                        non_degen = int(np.sum(area2 > 1e-12))
                        valid_mesh = non_degen > 0 and (non_degen / len(faces)) > 0.5
                    if not valid_mesh:
                        degenerate_meshes += 1
                        failed_shapes += 1
                    else:
                        tree.add_element(sh)
                        verts_mm = verts * 1000.0
                        etype = _effective_type_obj(e)
                        is_dist, is_amb_dist = _distribution_kind(e, etype)
                        is_sp, is_amb_ft, defl_assumed = _classify_sprinkler(e, etype)
                        can_mount = any(e.is_a(cls) for cls in (
                            "IfcFlowTerminal", "IfcFlowController", "IfcEnergyConversionDevice",
                            "IfcFlowStorageDevice", "IfcDistributionControlElement",
                        ))
                        can_host_mount = any(e.is_a(cls) for cls in ("IfcWall", "IfcColumn", "IfcCurtainWall"))
                        if check_mep and is_amb_dist:
                            ambiguous_dist_elements.append(f"#{e.id()}:{e.is_a()}:{e.Name or ''}")
                        if is_amb_ft:
                            ambiguous_fire_terminals.append(f"#{e.id()}:{e.is_a()}:{e.Name or ''}")
                        meta[e.id()] = {
                            "id": e.id(),
                            "guid": str(getattr(e, "GlobalId", "") or ""),
                            "cls": e.is_a(),
                            "otype": str(getattr(e, "ObjectType", None) or ""),
                            "name": e.Name or f"#{e.id()}",
                            "lo": verts_mm.min(0),
                            "hi": verts_mm.max(0),
                            "mesh_key": _mesh_key(verts_mm, faces),
                            "storey_id": elem_storey.get(e.id()),
                            "is_dist": is_dist,
                            "is_building": not is_dist and (e.is_a("IfcBuildingElement") or e.is_a("IfcBuiltElement")),
                            "is_structural": any(e.is_a(cls) for cls in STRUCT_OBS),
                            "can_support": any(e.is_a(cls) for cls in ("IfcSlab", "IfcBeam", "IfcMember", "IfcFooting"))
                            or (
                                e.is_a("IfcCovering")
                                and (
                                    e.PredefinedType == "FLOORING"
                                    or (
                                        e.PredefinedType in (None, "NOTDEFINED")
                                        and getattr(etype, "PredefinedType", None) == "FLOORING"
                                    )
                                )
                            ),
                            "can_rest": e.is_a("IfcFurnishingElement")
                            or (e.is_a("IfcDistributionElement") and not e.is_a("IfcFlowSegment")),
                            "can_mount": can_mount,
                            "can_host_mount": can_host_mount,
                            "mount_vertices": verts_mm if can_mount or can_host_mount else None,
                            "mount_normals": _vertical_face_normals(cross, area2) if can_host_mount else None,
                            "is_segment": e.is_a("IfcFlowSegment") and not is_amb_dist,
                            "is_sprinkler": is_sp,
                            "defl_assumed": defl_assumed,
                        }
                        prods.append(e)
            except Exception:
                failed_shapes += 1
            if not it.next():
                break

    missing_geom_ids = sorted(expected_body_ids - set(meta.keys()))
    geometry_status = (
        "complete"
        if (init_ok and failed_shapes == 0 and len(missing_geom_ids) == 0 and len(expected_body_ids) > 0)
        else ("empty" if len(expected_body_ids) == 0 and len(meta) == 0 else "incomplete")
    )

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
                raw_type = getattr(c, "clash_type", "")
                ctype = {0: "protrusion", 1: "pierce", 2: "collision"}.get(raw_type, str(raw_type))
                dist = getattr(c, "distance", None)
                metric_mm = round(float(dist) * 1000.0, 2) if isinstance(dist, (int, float)) and math.isfinite(float(dist)) else None
                if key not in pairs:
                    pairs[key] = {"clash_type": ctype, "clash_metric_mm": metric_mm}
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
            d.update({k: v for k, v in extra.items() if v is not None})
        return d

    def _bbox_overlap(a, b):
        return np.minimum(a["hi"], b["hi"]) - np.maximum(a["lo"], b["lo"])

    def _crosses_thin_element(a, b, axis):
        # A solid crossing both faces spans the full thickness. An overlap
        # limited to one face can still be treated as shallow.
        eps = 1e-6
        return (
            a["lo"][axis] < b["lo"][axis] - eps and a["hi"][axis] > b["hi"][axis] + eps
        ) or (
            b["lo"][axis] < a["lo"][axis] - eps and b["hi"][axis] > a["hi"][axis] + eps
        )

    def _coincident_candidates():
        # Sweep on the least congested axis. Compare equal bounds on all products,
        # and coplanar/contained runs, without treating all overlapping envelopes as clashes.
        if len(meta) < 2:
            return
        lows = np.array([m["lo"] for m in meta.values()])
        spans = np.array([m["hi"] - m["lo"] for m in meta.values()])
        axis = int(np.argmax(np.ptp(lows, axis=0) / np.maximum(spans.mean(axis=0), 1)))
        active = []
        for b in sorted(meta.values(), key=lambda m: (m["lo"][axis], m["id"])):
            active = [a for a in active if a["hi"][axis] - b["lo"][axis] > tol_mm]
            for a in active:
                key = tuple(sorted((a["id"], b["id"])))
                if key in pen_pairs or key in col_pairs:
                    continue
                depth = float(min(_bbox_overlap(a, b)))
                if depth <= tol_mm:
                    continue
                same_bounds = (np.abs(a["lo"] - b["lo"]) <= 1e-6) & (np.abs(a["hi"] - b["hi"]) <= 1e-6)
                if bool(same_bounds.all()) and a["mesh_key"] == b["mesh_key"]:
                    yield key, {"clash_type": "duplicate_geometry", "overlap_depth_mm": round(depth, 2)}
                elif a["is_dist"] and b["is_dist"]:
                    a_contains_b = bool(((a["lo"] <= b["lo"]) & (a["hi"] >= b["hi"])).all())
                    b_contains_a = bool(((b["lo"] <= a["lo"]) & (b["hi"] >= a["hi"])).all())
                    if int(same_bounds.sum()) >= 2 or a_contains_b or b_contains_a:
                        yield key, {"clash_type": "aabb_overlap_unconfirmed", "overlap_depth_mm": round(depth, 2)}
            active.append(b)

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
            raw_col = tree.clash_collision_many(prods, prods, allow_touching=True)
            col_pairs, col_unres = _extract_clash_pairs(raw_col)
        except Exception as exc:
            col_status = f"error:{type(exc).__name__}"
            bvh_note += f"collision_err:{exc}; "

    def _mounts_on(a, b):
        if not a["can_mount"] or not b["can_host_mount"]:
            return False
        eps = 1e-6
        a_xyz = a["mount_vertices"] - b["lo"]
        b_xyz = b["mount_vertices"] - b["lo"]
        if min(a["hi"][2], b["hi"][2]) - max(a["lo"][2], b["lo"][2]) <= eps:
            return False
        for normal in b["mount_normals"]:
            tangent = np.array([-normal[1], normal[0]])
            a_depth = a_xyz[:, :2] @ normal
            b_depth = b_xyz[:, :2] @ normal
            for side in (-1, 1):
                a_signed = side * a_depth
                b_signed = side * b_depth
                a_near = a_signed.min()
                b_plane = b_signed.max()
                if not (
                    -tol_mm <= a_near - b_plane <= eps
                    and b_signed.min() < a_near - eps
                    and b_plane < a_signed.max() - eps
                ):
                    continue
                # Check face overlap along the wall and vertically. Edge-only
                # contact is not sufficient, even when world bounds overlap.
                a_face = a_xyz[np.abs(a_signed - a_near) <= eps]
                b_face = b_xyz[np.abs(b_signed - b_plane) <= eps]
                if len(a_face) < 3 or len(b_face) < 3:
                    continue
                a_span = np.column_stack((a_face[:, :2] @ tangent, a_face[:, 2]))
                b_span = np.column_stack((b_face[:, :2] @ tangent, b_face[:, 2]))
                overlap = np.minimum(a_span.max(0), b_span.max(0)) - np.maximum(a_span.min(0), b_span.min(0))
                if min(overlap) > eps:
                    return True
        return False

    supported_contacts = {}
    # IfcOpenShell's pierce metric is the pierced line length. The smallest
    # bounding-box overlap is a separate depth estimate for the tolerance gate.
    # For a thin pierced element this depth is its thickness, even if the
    # crossing element spans far beyond both faces.
    for key, info in list(pen_pairs.items()):
        a, b = (meta[i] for i in key)
        if key not in interface_touch_pairs and (_mounts_on(a, b) or _mounts_on(b, a)):
            supported_contacts[key] = pen_pairs.pop(key)
            continue
        overlap = _bbox_overlap(a, b)
        axis = int(np.argmin(overlap))
        depth = float(overlap[axis])
        if depth <= 1e-6:
            del pen_pairs[key]
            continue
        if depth <= tol_mm:
            if not _crosses_thin_element(a, b, axis):
                del pen_pairs[key]
                continue
            info["clash_type"] = "pierce"
        info["overlap_depth_mm"] = round(depth, 2)
    pen_pairs.update(_coincident_candidates())
    def _rests_on(upper, lower):
        gap = upper["lo"][2] - lower["hi"][2]
        return (
            upper["can_rest"] and lower["can_support"]
            and -tol_mm <= gap <= 1e-6
            and lower["lo"][2] < upper["lo"][2]
            and lower["hi"][2] < upper["hi"][2]
        )

    touch_design, structural_contacts = {}, {}
    iface_touch_excluded = 0
    for key, info in col_pairs.items():
        if key in pen_pairs or key in supported_contacts:
            continue
        a, b = (meta[i] for i in key)
        overlap = _bbox_overlap(a, b)
        axis = int(np.argmin(overlap))
        depth = float(overlap[axis])
        if key not in interface_touch_pairs and (_mounts_on(a, b) or _mounts_on(b, a)):
            supported_contacts[key] = info
        elif 1e-6 < depth <= tol_mm and _crosses_thin_element(a, b, axis):
            pen_pairs[key] = {"clash_type": "pierce", "overlap_depth_mm": round(depth, 2)}
        elif depth <= tol_mm and key in interface_touch_pairs:
            iface_touch_excluded += 1
        elif axis == 2 and min(overlap[:2]) > 1e-6 and (_rests_on(a, b) or _rests_on(b, a)):
            supported_contacts[key] = info
        elif 1e-6 < depth <= tol_mm:
            continue
        elif depth <= 1e-6 and a["is_building"] and b["is_building"]:
            structural_contacts[key] = info
        else:
            touch_design[key] = info

    pen_design = {k: v for k, v in pen_pairs.items() if k not in interface_touch_pairs}
    pen_on_interfaces = {k: v for k, v in pen_pairs.items() if k in interface_touch_pairs}
    touch_by_cls = defaultdict(int)
    for i, j in touch_design:
        c1, c2 = sorted((meta[i]["cls"], meta[j]["cls"]))
        touch_by_cls[f"{c1} x {c2}"] += 1

    # Per-storey datum. An unassigned member can use the model datum only if
    # the model has a single storey.
    single_storey_z = (
        next(iter(storey_z_mm.values()))
        if (len(all_storeys) == 1 and len(storey_z_mm) == 1)
        else None
    )

    def _elem_ffl_mm(m):
        if ffl_cfg is not None:
            return float(ffl_cfg)
        return storey_z_mm.get(m["storey_id"], single_storey_z)

    # Only a segment spanning the clear-height band from floor level qualifies
    # as a riser. Dangling drops and fittings still occupy the band.
    dist_elems = [m for m in meta.values() if check_mep and m["is_dist"]]
    vertical_aligned_ids = {
        m["id"] for m in dist_elems
        if m["hi"][2] - m["lo"][2] >= max(m["hi"][:2] - m["lo"][:2])
    }
    vertical_ids = set()
    if clear_h is not None:
        for m in dist_elems:
            if m["id"] not in vertical_aligned_ids or not m["is_segment"]:
                continue
            efl = _elem_ffl_mm(m)
            if efl is not None and m["lo"][2] <= efl + 50.0 and m["hi"][2] >= efl + clear_h:
                vertical_ids.add(m["id"])

    # Check the gaps between horizontal runs. Vertical drops still occupy
    # the clear-height band, but do not create stacked-run violations.
    runs = [m for m in dist_elems if stack_h is not None and m["id"] not in vertical_aligned_ids]
    cell_sz = 2000.0
    grid = defaultdict(list)
    global_idxs = []
    for idx, r in enumerate(runs):
        gx0, gx1 = int(math.floor(r["lo"][0] / cell_sz)), int(math.floor(r["hi"][0] / cell_sz))
        gy0, gy1 = int(math.floor(r["lo"][1] / cell_sz)), int(math.floor(r["hi"][1] / cell_sz))
        if (gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 400:
            global_idxs.append(idx)
        else:
            for gx in range(gx0, gx1 + 1):
                for gy in range(gy0, gy1 + 1):
                    grid[(gx, gy)].append(idx)

    seen_run_pairs = set()
    stack_viols = []
    max_pair_checks = 200_000
    hr_state = {"pair_checks": 0, "complete": True}

    def _check_run_pair(ia: int, ib: int) -> bool:
        if ia == ib:
            return True
        pk = (min(ia, ib), max(ia, ib))
        if pk in seen_run_pairs:
            return True
        seen_run_pairs.add(pk)
        hr_state["pair_checks"] += 1
        if hr_state["pair_checks"] > max_pair_checks:
            hr_state["complete"] = False
            return False
        a, b = runs[ia], runs[ib]
        ox = min(a["hi"][0], b["hi"][0]) - max(a["lo"][0], b["lo"][0])
        oy = min(a["hi"][1], b["hi"][1]) - max(a["lo"][1], b["lo"][1])
        if ox > 1.0 and oy > 1.0:
            dz = max(b["lo"][2] - a["hi"][2], a["lo"][2] - b["hi"][2])
            # Exempt port-connected pairs ONLY when directly touching (dz <= 1 mm); never skip stacked runs!
            if dz <= 1.0 and (min(a["id"], b["id"]), max(a["id"], b["id"])) in interface_touch_pairs:
                return True
            if stack_h is not None and 0.0 <= dz < stack_h:
                low, high = (a, b) if a["hi"][2] <= b["lo"][2] else (b, a)
                stack_viols.append({
                    "lower": f"#{low['id']}:{low['name']}",
                    "upper": f"#{high['id']}:{high['name']}",
                    "dz_gap_mm": round(float(dz), 2),
                    "required_mm": stack_h,
                    "xy_overlap_mm": [round(float(ox), 1), round(float(oy), 1)],
                })
        return True

    # 1. Global x Global pass (fixes blindspot when all runs are long/global!)
    for p1 in range(len(global_idxs)):
        if not hr_state["complete"]:
            break
        for p2 in range(p1 + 1, len(global_idxs)):
            if not _check_run_pair(global_idxs[p1], global_idxs[p2]):
                break

    # 2. Local x Local and Local x Global pass
    for idxs in grid.values():
        if not hr_state["complete"]:
            break
        for p1 in range(len(idxs)):
            if not hr_state["complete"]:
                break
            ia = idxs[p1]
            for p2 in range(p1 + 1, len(idxs)):
                if not _check_run_pair(ia, idxs[p2]):
                    break
            if not hr_state["complete"]:
                break
            for ib in global_idxs:
                if not _check_run_pair(ia, ib):
                    break
    headroom_complete = hr_state["complete"] if runs else "not_applicable"

    datum_missing_elements = 0
    env_raw = {}
    low_elems, upper_viols, plenum_viols = [], [], []
    datum_needed = False
    for m in meta.values():
        gk = f"{m['cls']}|{m['otype']}" if m["otype"] else m["cls"]
        zmin, zmax = float(m["lo"][2]), float(m["hi"][2])
        if gk not in env_raw:
            env_raw[gk] = [0, zmin, zmax]
        env_raw[gk][0] += 1
        env_raw[gk][1] = min(env_raw[gk][1], zmin)
        env_raw[gk][2] = max(env_raw[gk][2], zmax)

        if check_mep and m["is_dist"]:
            if upper_z is not None and zmax > float(upper_z) + 0.5:
                upper_viols.append({
                    "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                    "z_max_mm": round(zmax, 1),
                    "limit_mm": float(upper_z),
                })
            check_clear_height = clear_h is not None and m["id"] not in vertical_ids
            if not (check_clear_height or plenum):
                continue
            datum_needed = True
            efl = _elem_ffl_mm(m)
            if efl is None:
                datum_missing_elements += 1
            else:
                if check_clear_height and zmax > efl + 1.0 and zmin < efl + clear_h - 1.0:
                    low_elems.append({
                        "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                        "otype": m["otype"],
                        "storey_ffl_mm": round(efl, 1),
                        "z_range_mm": [round(zmin, 1), round(zmax, 1)],
                        "height_above_ffl_mm": round(zmin - efl, 1),
                        "deficit_mm": round((efl + clear_h) - zmin, 1),
                        "vertical_drop": m["id"] in vertical_aligned_ids,
                    })
                if plenum and len(plenum) == 2:
                    z_slab, z_floor = float(plenum[0]), float(plenum[1])
                    if zmin < z_floor and zmax > z_slab - 500.0 and zmin < efl + 50.0:
                        if zmin < z_slab - 0.5 or zmax > z_floor + 0.5:
                            plenum_viols.append({
                                "elem": f"#{m['id']}:{m['cls']}:{m['name']}",
                                "z_range_mm": [round(zmin, 1), round(zmax, 1)],
                                "plenum_mm": [z_slab, z_floor],
                            })

    datum_complete = (datum_missing_elements == 0) if datum_needed else "not_applicable"

    env_grp = {
        gk: {"count": v[0], "min_z_mm": round(v[1], 1), "max_z_mm": round(v[2], 1)}
        for gk, v in sorted(env_raw.items())
    }

    # IFC4 + IFC2X3 sprinkler obstruction check (includes columns/risers extending from below FFL!).
    sprinklers = [m for m in meta.values() if check_mep and m["is_sprinkler"]]
    sprinkler_viols = []
    if sprinklers:
        obstructions = [
            m for m in meta.values()
            if m["is_dist"] or m["is_structural"] or m["cls"] == "IfcBuildingElementProxy"
        ]
        for sp in sprinklers:
            cx = 0.5 * (sp["lo"][0] + sp["hi"][0])
            cy = 0.5 * (sp["lo"][1] + sp["hi"][1])
            z_def = float(sp["lo"][2])
            for ob in obstructions:
                if ob["id"] == sp["id"]:
                    continue
                if ob["hi"][2] <= z_def - 450.0 or ob["lo"][2] >= z_def + 50.0:
                    continue
                # Only skip direct port-connected drop pipe above deflector (ob["lo"][2] >= z_def - 5 mm)
                if (min(sp["id"], ob["id"]), max(sp["id"], ob["id"])) in interface_touch_pairs and ob["lo"][2] >= z_def - 5.0:
                    continue
                dx = max(ob["lo"][0] - cx, 0.0, cx - ob["hi"][0])
                dy = max(ob["lo"][1] - cy, 0.0, cy - ob["hi"][1])
                hdist = (dx * dx + dy * dy) ** 0.5
                if hdist < 610.0:
                    sprinkler_viols.append({
                        "sprinkler": f"#{sp['id']}:{sp['name']}",
                        "z_deflector_mm": round(z_def, 1),
                        "obstruction": f"#{ob['id']}:{ob['cls']}:{ob['name']}",
                        "obs_z_mm": [round(float(ob["lo"][2]), 1), round(float(ob["hi"][2]), 1)],
                        "horiz_dist_mm": round(float(hdist), 1),
                    })

    pen_sorted = sorted(pen_design.keys())
    pen_iface_sorted = sorted(pen_on_interfaces.keys())
    touch_sorted = sorted(touch_design.keys())

    is_complete = (
        geometry_status == "complete"
        and (validation_status in ("ok", "errors") or validation_status.startswith("schema_only:"))
        and pen_status == "ok"
        and col_status == "ok"
        and pen_unres == 0
        and col_unres == 0
        and headroom_complete
        and datum_complete
        and len(unchecked_profile_curves) == 0
        and (not check_mep or len(ambiguous_fire_terminals) == 0)
        and len(ambiguous_dist_elements) == 0
    )
    has_issues = (
        schema_error_total > 0
        or express_error_total > 0
        or not has_length_unit
        or len(bad_profiles) > 0
        or len(pen_sorted) > 0
        or len(pen_iface_sorted) > 0
        or len(touch_sorted) > 0
        or len(stack_viols) > 0
        or len(low_elems) > 0
        or len(upper_viols) > 0
        or len(plenum_viols) > 0
        or len(sprinkler_viols) > 0
    )
    final_status = "incomplete" if not is_complete else ("issues_found" if has_issues else "ok")

    report.update({
        "status": final_status,
        "schema": schema_id,
        "unit_scale": scale,
        "has_length_unit_declaration": has_length_unit,
        "storey_ffl_elevations_mm": {str(k): round(v, 1) for k, v in sorted(storey_z_mm.items())},
        "datum_complete": datum_complete,
        "datum_missing_elements": datum_missing_elements,
        "geometry_status": geometry_status,
        "expected_body_elements": len(expected_body_ids),
        "geom_elements": len(meta),
        "missing_geometry_count": len(missing_geom_ids),
        "failed_shapes": failed_shapes,
        "degenerate_meshes": degenerate_meshes,
        "validation_status": validation_status,
        "express_status": "unverified" if validation_status.startswith("schema_only:") else validation_status,
        "validation_aborted_rules_count": aborted_rule_total,
        "validation_aborted_rules": aborted_rule_notes[:10],
        "schema_error_count": schema_error_total,
        "schema_errors": schema_errors[:10],
        "express_validation_error_count": express_error_total,
        "express_validation_errors": express_errors[:10],
        "bad_2d_profile_count": len(bad_profiles),
        "bad_2d_profiles": bad_profiles[:10],
        "unchecked_profile_curve_count": len(unchecked_profile_curves),
        "unchecked_profile_curves": unchecked_profile_curves[:10],
        "bvh_penetration_status": pen_status,
        "bvh_penetration_unresolved_pairs": pen_unres,
        "bvh_penetration_clash_count": len(pen_sorted) if pen_status == "ok" else None,
        "bvh_penetration_clashes": [fmt_pair(i, j, pen_design[(i, j)]) for i, j in pen_sorted[:25]],
        "bvh_penetration_omitted_count": max(0, len(pen_sorted) - 25),
        "bvh_penetration_on_interfaces_count": len(pen_iface_sorted) if pen_status == "ok" else None,
        "bvh_penetration_on_interfaces": [fmt_pair(i, j, pen_on_interfaces[(i, j)]) for i, j in pen_iface_sorted[:15]],
        "bvh_touching_status": col_status,
        "bvh_touching_unresolved_pairs": col_unres,
        "bvh_touching_collision_count": len(touch_sorted) if col_status == "ok" else None,
        "bvh_touching_by_class_pair": dict(sorted(touch_by_cls.items())),
        "bvh_touching_examples": [fmt_pair(i, j, touch_design[(i, j)]) for i, j in touch_sorted[:25]],
        "bvh_touching_omitted_count": max(0, len(touch_sorted) - 25),
        "interface_touch_excluded_count": iface_touch_excluded,
        "supported_contacts_count": len(supported_contacts),
        "supported_contacts": [fmt_pair(i, j, supported_contacts[(i, j)]) for i, j in sorted(supported_contacts)[:20]],
        "structural_contacts_count": len(structural_contacts),
        "structural_contacts": [fmt_pair(i, j, structural_contacts[(i, j)]) for i, j in sorted(structural_contacts)[:20]],
        "headroom_complete": headroom_complete,
        "vertical_runs_count": len(vertical_ids),
        "vertical_runs": [f"#{m['id']}:{m['name']}" for m in dist_elems if m["id"] in vertical_ids][:25],
        "ambiguous_dist_elements_count": len(ambiguous_dist_elements),
        "ambiguous_dist_elements": sorted(ambiguous_dist_elements)[:15],
        "stacked_headroom_violation_count": len(stack_viols),
        "stacked_headroom_violations": stack_viols[:25],
        "clear_height_band_count": len(low_elems),
        "clear_height_band_elements": low_elems[:25],
        "upper_boundary_violation_count": len(upper_viols),
        "upper_boundary_violations": upper_viols[:20],
        "underfloor_plenum_violation_count": len(plenum_viols),
        "underfloor_plenum_violations": plenum_viols[:20],
        "sprinklers_detected": len(sprinklers),
        "ambiguous_fire_terminals_count": len(ambiguous_fire_terminals) if check_mep else 0,
        "ambiguous_fire_terminals": ambiguous_fire_terminals[:15] if check_mep else [],
        "sprinkler_deflector_assumed_bbox_count": sum(1 for sp in sprinklers if sp.get("defl_assumed")),
        "sprinkler_zone_violation_count": len(sprinkler_viols),
        "sprinkler_zone_violations": sprinkler_viols[:20],
        "z_envelope_by_group": env_grp,
    })
    if bvh_note:
        report["bvh_note"] = bvh_note.strip()

    emit(report)
"""


_IFC_3D_SCRIPT = _COMMON_PAYLOAD_HELPERS + "\nworker_src = " + repr(_IFC_3D_WORKER) + r"""
import subprocess, tempfile, time

cfg = json.loads(sys.argv[1])
allowed_root_raw = cfg.get("allowed_root")
read_only = bool(cfg.get("read_only", False))
ifc_raw = cfg["ifc_path"]
gen_script = cfg.get("generator_script")
check_det = bool(cfg.get("check_determinism", False))
script_to = int(cfg.get("script_timeout_sec", 120))
budget_sec = float(cfg.get("budget_sec", 240.0))
deadline = time.monotonic() + max(1.0, budget_sec)

if read_only and gen_script:
    emit({"status": "error", "error": "generator_script is disabled in read-only Auditor mode; audit ifc_path directly."})
    sys.exit(0)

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

_tmp_base = "/tmp" if os.path.isdir("/tmp") else None
with tempfile.TemporaryDirectory(dir=_tmp_base, prefix="hl_ifc_snap_") as snap_tmp:
    os.chmod(snap_tmp, 0o700)
    snap_path = Path(snap_tmp) / "delivered.ifc"
    real_ifc, ifc_sha, ifc_hdr_sha, _, snap_err = snapshot_confined_file(
        ifc_raw, allowed_root_raw, snap_path, hash_ifc_header_norm=True
    )
    if snap_err:
        emit({"status": "error", "error": snap_err})
        sys.exit(0)
    try:
        os.chmod(snap_path, 0o444)
    except OSError:
        pass

    report = {
        "ifc_file": real_ifc,
        "ifc_sha256": ifc_sha,
    }

    # Engineer-only optional determinism comparison (compares against exact snapshotted hash!).
    if gen_script and not read_only:
        g_real, _, g_err = resolve_confined(
            gen_script, allowed_root_raw, expect="file", allow_tmp_work=True
        )
        if g_err:
            report["generator"] = {"error": f"generator_script rejected: {g_err}"}
        else:
            with tempfile.TemporaryDirectory(dir=_tmp_base, prefix="hl_ifcgen_") as gtmp:
                os.chmod(gtmp, 0o700)
                gtmp_p = Path(gtmp)
                out1 = gtmp_p / "gen_run1.ifc"
                rem1 = max(10, int(min(script_to, max(10.0, deadline - time.monotonic() - 40.0))))
                t0 = time.monotonic()
                try:
                    r1 = subprocess.run(
                        [sys.executable, g_real, str(out1)],
                        capture_output=True, text=True, timeout=rem1,
                        env={**os.environ, "PYTHONHASHSEED": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                    )
                    dt1 = round(time.monotonic() - t0, 2)
                    g_ok = r1.returncode == 0 and out1.exists() and out1.stat().st_size > 0
                    report["generator"] = {
                        "script": g_real,
                        "exit_code": r1.returncode,
                        "seconds": dt1,
                        "matches_delivered_sha256": (g_ok and stream_sha256(out1) == ifc_sha),
                        "matches_delivered_excl_filename": (g_ok and stream_header_norm_sha256(out1) == ifc_hdr_sha),
                        "stderr_tail": (r1.stderr or "")[-400:],
                    }
                    if g_ok and check_det and (deadline - time.monotonic() > 35.0):
                        out2 = gtmp_p / "gen_run2.ifc"
                        rem2 = max(10, int(min(script_to, deadline - time.monotonic() - 25.0)))
                        r2 = subprocess.run(
                            [sys.executable, g_real, str(out2)],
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
                    report["generator"] = {"script": g_real, "status": "timed_out"}
            # Confirm generator did not tamper with our read-only snapshot before opening.
            if stream_sha256(snap_path) != ifc_sha:
                emit({"status": "error", "error": "IFC snapshot hash mutated during generator_script execution"})
                sys.exit(0)


    # Native geometry and validation can hang inside ifcopenshell for some
    # models. The parent owns the snapshot and can still publish a report.
    loader = (
        "import sys;"
        "sys.path=[p for p in sys.path if p not in ('','.')];"
        "import json;"
        "d=json.load(sys.stdin);"
        "sys.argv=['ifc_worker',json.dumps(d['input'])];"
        "exec(d['script'],{'__name__':'__main__'})"
    )
    job = {
        "script": worker_src,
        "input": {"cfg": cfg, "snapshot": str(snap_path), "report": report},
    }
    try:
        result = subprocess.run(
            [sys.executable, "-c", loader],
            input=json.dumps(job), capture_output=True,
            encoding="utf-8", errors="replace", cwd=snap_tmp,
            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONSAFEPATH": "1"},
            timeout=max(0.0, deadline - time.monotonic()),
        )
        result.check_returncode()
        worker_report = json.loads(result.stdout.strip().splitlines()[-1])
        if not isinstance(worker_report, dict) or "status" not in worker_report:
            raise ValueError("invalid IFC worker report")
    except subprocess.TimeoutExpired:
        worker_report = {**report, "status": "incomplete", "geometry_status": "timeout"}
    except (OSError, subprocess.CalledProcessError, IndexError, ValueError) as exc:
        worker_report = {
            **report, "status": "incomplete", "geometry_status": "worker_error",
            "error": f"{type(exc).__name__}: {str(exc)[:200]}",
        }
    emit(worker_report)
"""


def _build_corpus_shared_src() -> str:
  """Exports the exact module-level register/CSI/DOCX functions into container script."""
  const_lines = [
      "import xml.etree.ElementTree as ET, zipfile",
      "from decimal import Decimal, InvalidOperation",
      "from typing import Any",
      f"THOUSANDS_COMMA_RE = re.compile({THOUSANDS_COMMA_RE.pattern!r})",
      f"NUMERIC_TOKEN_RE = re.compile({NUMERIC_TOKEN_RE.pattern!r})",
      f"FUSED_HYPHEN_NUM_RE = re.compile({FUSED_HYPHEN_NUM_RE.pattern!r})",
      f"GUID_OR_ID_RE = re.compile({GUID_OR_ID_RE.pattern!r}, re.I)",
      f"COUNT_ONLY_RE = re.compile({COUNT_ONLY_RE.pattern!r}, re.I)",
      f"PLACEHOLDER_RE = re.compile({PLACEHOLDER_RE.pattern!r}, re.I)",
      f"STD_REF_RE = re.compile({STD_REF_RE.pattern!r})",
      f"_NEMA_NON_STD_RE = re.compile({_NEMA_NON_STD_RE.pattern!r}, re.I)",
      f"CSI_XREF_RE = re.compile({CSI_XREF_RE.pattern!r}, re.I)",
      f"BRACKET_RE = re.compile({BRACKET_RE.pattern!r})",
      f"FUSED_WORD_RE = re.compile({FUSED_WORD_RE.pattern!r})",
      f"DEFAULT_PROHIBITED_SPEC_PATTERNS = {DEFAULT_PROHIBITED_SPEC_PATTERNS!r}",
      f"_OOXML_W_NAMESPACES = {_OOXML_W_NAMESPACES!r}",
  ]
  fn_srcs = [
      inspect.getsource(fn)
      for fn in (
          _norm_std_ref,
          _extract_std_refs,
          _extract_signed_decimals,
          _safe_str,
          read_docx_body_paras,
          audit_register_rows,
          audit_csi_spec_paragraphs,
      )
  ]
  return "\n".join(const_lines) + "\n\n" + "\n\n".join(fn_srcs) + "\n"


_CORPUS_SCAN_BODY = r"""
import csv, email, html, time

cfg = json.loads(sys.argv[1])
allowed_root_raw = cfg.get("allowed_root")
root_raw = cfg.get("root_dir") or "."
reg_path = cfg.get("register_path")
spec_path = cfg.get("spec_docx_path")
project_toc = cfg.get("project_toc") or {}
prohib_pats = cfg.get("prohibited_patterns")
expected_sub_codes = cfg.get("expected_submittal_codes")
max_nums_row = int(cfg.get("max_numbers_per_row", 8))
budget_sec = float(cfg.get("budget_sec", 95.0))
deadline = time.monotonic() + max(20.0, budget_sec)

root_real, _, root_err = resolve_confined(root_raw, allowed_root_raw, expect="dir")
if root_err:
    emit({"status": "error", "error": root_err})
    sys.exit(0)
root = Path(root_real)

SKIP_DIRS = {
    "output", "artifacts", ".git", "__pycache__", ".pytest_cache", ".vscode",
    ".idea", ".ipynb_checkpoints", ".cache", ".mypy_cache", ".ruff_cache",
    ".tox", "node_modules", ".venv", "venv",
}
METADATA_FILES = {".gitkeep", ".gitignore", ".gitattributes", ".ds_store", ".keep"}
ARCHIVE_PATH_RE = re.compile(
    r"(?:^|/)(?:archive|superseded|cancelled|withdrawn|preliminary|old|obsolete)(?:/|$)",
    re.I,
)
# Only mark a document SUPERSEDED from body text on explicit self-referential declarations
# or standalone header/stamp lines (never mid-sentence references to another document).
SELF_SUPERSEDED_RE = re.compile(
    r"(?:\bthis\s+(?:document|drawing|spec(?:ification)?|report|edition|file|addendum|memorandum)\s+(?:is|has\s+been)\s+(?:superseded|obsolete|withdrawn|cancelled)\b"
    r"|(?:^|\n)\s*(?:document\s+)?status\s*:\s*(?:superseded|obsolete|withdrawn|cancelled)\b"
    r"|(?:^|\n)\s*superseded\s+by\b"
    r"|(?:^|\n)\s*(?:do\s+not\s+use\s+for\s+construction|for\s+record\s+only)\s*(?:$|\n))",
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

def extract_text(p: Path) -> tuple[str, dict]:
    ext = p.suffix.lower()
    meta = {"extract_status": "ok"}
    try:
        if ext in (".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".xml", ".sec", ".py", ".log"):
            raw = p.read_text(encoding="utf-8", errors="replace")
            if len(raw) > 120000:
                meta["extract_status"] = "partial"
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
            full_eml = "\n".join(f"{k}: {v}" for k, v in hdrs.items()) + "\n" + "\n".join(body)
            if len(full_eml) > 80000:
                meta["extract_status"] = "partial"
            return full_eml[:80000], meta
        if ext == ".docx":
            paras, st = read_docx_body_paras(p)
            joined = "\n".join(paras)
            if st == "ok" and len(joined) > 120000:
                st = "partial"
            meta["extract_status"] = st
            return joined[:120000], meta
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
            meta["sheets"] = wb.sheetnames
            chunks = []
            partial = False
            for s in wb.sheetnames:
                ws = wb[s]
                if not hasattr(ws, "iter_rows"):
                    continue
                chunks.append(f"=== SHEET: {s} ===")
                for ri, row in enumerate(ws.iter_rows(values_only=True)):
                    if ri >= 250:
                        partial = True
                        break
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        line = " | ".join(vals)
                        if len(line) > 300:
                            partial = True
                        chunks.append(line[:300])
            wb.close()
            joined = "\n".join(chunks)
            if partial or len(joined) > 120000:
                meta["extract_status"] = "partial"
            return joined[:120000], meta
        if ext == ".pdf":
            pdf_extracted = False
            pdf_last_exc = None
            # 1. Try permissive pypdfium2 first (V-27 + V-06 image-coverage OCR detection)
            try:
                import pypdfium2 as _pdfium
                doc = _pdfium.PdfDocument(str(p))
                try:
                    meta["pages"] = len(doc)
                    chunks = []
                    ocr_pages = []
                    partial = False
                    limit = min(len(doc), 40)
                    image_type = _pdfium.raw.FPDF_PAGEOBJ_IMAGE
                    form_type = _pdfium.raw.FPDF_PAGEOBJ_FORM
                    def _pdfium_page_needs_ocr(pg_obj, txt_s: str) -> bool:
                        s_len = len(txt_s.strip())
                        if s_len < 20:
                            return True
                        if s_len < 200:
                            try:
                                pw, ph = pg_obj.get_size()
                                p_area = abs(pw * ph)
                                if p_area > 0:
                                    img_area = 0.0
                                    forms = {}
                                    for obj in pg_obj.get_objects(
                                        filter=[image_type, form_type], max_depth=16
                                    ):
                                        parent = forms.get(obj.level - 1)
                                        if obj.type == form_type:
                                            matrix = obj.get_matrix()
                                            forms[obj.level] = matrix if parent is None else matrix.multiply(parent)
                                            continue
                                        get_bounds = getattr(obj, "get_bounds", None) or obj.get_pos
                                        bounds = get_bounds()
                                        l, b, r, top = bounds if parent is None else parent.on_rect(*bounds)
                                        img_area += max(0, min(r, pw) - max(l, 0)) * max(0, min(top, ph) - max(b, 0))
                                    if img_area / p_area > 0.50:
                                        return True
                            except Exception:
                                pass
                        return False
                    for i in range(limit):
                        pg = doc[i]
                        try:
                            tp = pg.get_textpage()
                            try:
                                t = tp.get_text_range() or ""
                            finally:
                                tp.close()
                            if _pdfium_page_needs_ocr(pg, t):
                                ocr_pages.append(i + 1)
                            chunks.append(f"[p.{i+1}] " + t)
                        finally:
                            pg.close()
                    if len(doc) > 40:
                        partial = True
                        for i in range(40, min(len(doc), 150)):
                            pg = doc[i]
                            try:
                                tp = pg.get_textpage()
                                try:
                                    t = tp.get_text_range() or ""
                                finally:
                                    tp.close()
                                if _pdfium_page_needs_ocr(pg, t):
                                    ocr_pages.append(i + 1)
                                if re.search(r"\b(?:shall|table\s+\d|note\s+\d|prohibited|minimum|maximum)\b", t, re.I):
                                    chunks.append(f"[p.{i+1}] " + t[:1500])
                            finally:
                                pg.close()
                    joined = "\n".join(chunks)
                    if len(joined) > 140000:
                        partial = True
                    if ocr_pages:
                        meta["needs_ocr_pages"] = ocr_pages[:30]
                    if meta["pages"] > 0 and len(ocr_pages) == min(meta["pages"], 150):
                        meta["extract_status"] = "needs_ocr"
                    elif ocr_pages:
                        meta["extract_status"] = "partial_needs_ocr"
                    elif partial:
                        meta["extract_status"] = "partial"
                    return joined[:140000], meta
                finally:
                    doc.close()
            except Exception as exc:
                pdf_last_exc = exc
            # 2. Try permissive pypdf next
            if not pdf_extracted:
                try:
                    import pypdf
                    rd = pypdf.PdfReader(str(p))
                    meta["pages"] = len(rd.pages)
                    chunks = []
                    ocr_pages = []
                    limit = min(len(rd.pages), 35)
                    for i in range(limit):
                        pg = rd.pages[i]
                        t = pg.extract_text() or ""
                        s_len = len(t.strip())
                        has_img = False
                        if s_len < 200:
                            try:
                                has_img = len(pg.images) > 0
                            except Exception:
                                has_img = False
                        if s_len < 20 or (has_img and s_len < 200):
                            ocr_pages.append(i + 1)
                        chunks.append(f"[p.{i+1}] " + t)
                    joined = "\n".join(chunks)
                    partial = len(rd.pages) > 35 or len(joined) > 100000
                    if ocr_pages:
                        meta["needs_ocr_pages"] = ocr_pages[:30]
                    if meta["pages"] > 0 and len(ocr_pages) == limit and not partial:
                        meta["extract_status"] = "needs_ocr"
                    elif ocr_pages:
                        meta["extract_status"] = "partial_needs_ocr"
                    elif partial:
                        meta["extract_status"] = "partial"
                    return joined[:100000], meta
                except Exception as exc:
                    pdf_last_exc = exc
            # 3. Last-resort optional container-provided pymupdf/fitz
            try:
                try:
                    import pymupdf as _fitz
                except ImportError:
                    import fitz as _fitz
                doc = _fitz.open(str(p))
                meta["pages"] = len(doc)
                chunks = []
                ocr_pages = []
                partial = False
                limit = min(len(doc), 40)
                def _fitz_page_needs_ocr(pg_obj, txt_s: str) -> bool:
                    s_len = len(txt_s.strip())
                    if s_len < 20:
                        return True
                    if s_len < 200:
                        try:
                            p_area = abs(pg_obj.rect.width * pg_obj.rect.height)
                            if p_area > 0:
                                img_area = 0.0
                                for info in pg_obj.get_image_info():
                                    bb = info.get("bbox")
                                    if bb and len(bb) == 4:
                                        img_area += abs((bb[2] - bb[0]) * (bb[3] - bb[1]))
                                if img_area / p_area > 0.50:
                                    return True
                        except Exception:
                            pass
                    return False
                for i in range(limit):
                    t = doc[i].get_text("text") or ""
                    if _fitz_page_needs_ocr(doc[i], t):
                        ocr_pages.append(i + 1)
                    chunks.append(f"[p.{i+1}] " + t)
                if len(doc) > 40:
                    partial = True
                    for i in range(40, min(len(doc), 150)):
                        t = doc[i].get_text("text") or ""
                        if _fitz_page_needs_ocr(doc[i], t):
                            ocr_pages.append(i + 1)
                        if re.search(r"\b(?:shall|table\s+\d|note\s+\d|prohibited|minimum|maximum)\b", t, re.I):
                            chunks.append(f"[p.{i+1}] " + t[:1500])
                doc.close()
                joined = "\n".join(chunks)
                if len(joined) > 140000:
                    partial = True
                if ocr_pages:
                    meta["needs_ocr_pages"] = ocr_pages[:30]
                if meta["pages"] > 0 and len(ocr_pages) == min(meta["pages"], 150):
                    meta["extract_status"] = "needs_ocr"
                elif ocr_pages:
                    meta["extract_status"] = "partial_needs_ocr"
                elif partial:
                    meta["extract_status"] = "partial"
                return joined[:140000], meta
            except Exception as exc:
                err_exc = exc if pdf_last_exc is None else pdf_last_exc
                meta["extract_status"] = f"error:{type(err_exc).__name__}"
                return "", meta
        if ext == ".ifc":
            import ifcopenshell
            import ifcopenshell.util.unit
            m = ifcopenshell.open(str(p))
            meta["schema"] = m.schema
            meta["unit_scale"] = ifcopenshell.util.unit.calculate_unit_scale(m)
            lines = [f"IFC schema={m.schema} unit_scale={meta['unit_scale']}"]
            storeys = m.by_type("IfcBuildingStorey")
            partial = len(storeys) > 20
            for st in storeys[:20]:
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
                        s_nv = str(nv)
                        if len(s_nv) > 40:
                            partial = True
                        props.setdefault(nm, set()).add(s_nv[:40])
            if len(psets) > 40:
                partial = True
            for pname, props in sorted(psets.items())[:40]:
                if len(props) > 12 or any(len(v) > 4 for v in props.values()):
                    partial = True
                pstr = ", ".join(f"{k}={sorted(v)[:4]}" for k, v in sorted(props.items())[:12])
                lines.append(f"{pname}: {pstr}")
            joined = "\n".join(lines)
            if partial or len(joined) > 80000:
                meta["extract_status"] = "partial"
            return joined[:80000], meta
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
            partial = len(notes) > 400
            joined = "Layers: " + ", ".join(layers) + "\n" + "\n".join(notes[:400])
            if partial or len(joined) > 80000:
                meta["extract_status"] = "partial"
            return joined[:80000], meta
        meta["extract_status"] = "unsupported"
        return "", meta
    except Exception as exc:
        meta["extract_status"] = f"error:{type(exc).__name__}"
        meta["extract_error"] = str(exc)[:120]
    return "", meta

# Resolve register_path BEFORE scanning so it can never self-cite as corpus evidence.
reg_real, reg_err = None, None
if reg_path:
    reg_real, _, reg_err = resolve_confined(reg_path, allowed_root_raw, expect="file")

inventory = []
active_texts = {}
superseded_texts = {}
incomplete_active_docs = set()
excluded_dirs = []
linked_dirs = []
visited_dirs = set()
skipped_hidden_files = 0
skipped_hidden_samples = []
skipped_metadata_files = 0
skipped_binary_files = 0
skipped_binary_samples = []
walk_errors = []
skipped_oversize = 0
skipped_cap = 0
unreadable_files = 0
seen_files = 0
total_entries_seen = 0
cap_hit = False
timed_out = False

RASTER_IMG_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
ARCHIVE_EXTS = {".zip", ".tar", ".gz", ".tgz", ".7z", ".rar"}
COMPILED_BIN_EXTS = {".pyc", ".pyo", ".so", ".dll", ".dylib", ".bin", ".exe", ".o", ".obj", ".class"}

def _classify_rel_only(rel_s: str) -> str:
    if TEMPLATE_RE.search(rel_s):
        return "TEMPLATE"
    if ARCHIVE_PATH_RE.search(rel_s):
        return "ARCHIVE_SUPERSEDED"
    if LIBRARY_RE.search(rel_s):
        return "LIBRARY_STD"
    return "ACTIVE"

def _on_walk_err(exc):
    walk_errors.append(str(exc)[:140])

import tempfile as _c_tempfile

_tmp_base = "/tmp" if os.path.isdir("/tmp") else None
with _c_tempfile.TemporaryDirectory(dir=_tmp_base, prefix="hl_corpus_") as _ctmp:
    os.chmod(_ctmp, 0o700)
    _ctmp_p = Path(_ctmp)

    for dirpath, dirnames, filenames in os.walk(root, onerror=_on_walk_err):
        if cap_hit or timed_out:
            break
        if time.monotonic() > deadline:
            timed_out = True
            break
        visited_dirs.add(os.path.normcase(dirpath))
        kept_dirs = []
        for d in sorted(dirnames, key=lambda name: (name.startswith("."), name)):
            total_entries_seen += 1
            if total_entries_seen > 5000:
                cap_hit = True
                skipped_cap += 1
                break
            d_full = Path(dirpath, d)
            d_rel = d_full.relative_to(root).as_posix()
            if os.path.islink(d_full) or getattr(os.path, "isjunction", lambda path: False)(d_full):
                linked_dirs.append((d_rel, os.path.normcase(os.path.realpath(d_full))))
            elif d.lower() in SKIP_DIRS:
                excluded_dirs.append(d_rel)
            else:
                kept_dirs.append(d)
        dirnames[:] = kept_dirs
        if cap_hit:
            break
        for fn in sorted(filenames):
            total_entries_seen += 1
            if total_entries_seen > 5000:
                cap_hit = True
                skipped_cap += 1
                break
            if time.monotonic() > deadline:
                timed_out = True
                break
            if fn.lower() in METADATA_FILES or fn.startswith("._"):
                skipped_metadata_files += 1
                continue
            if fn.startswith("."):
                skipped_hidden_files += 1
                if len(skipped_hidden_samples) < 20:
                    skipped_hidden_samples.append((Path(dirpath) / fn).relative_to(root).as_posix())
                continue
            fp = Path(dirpath) / fn
            try:
                fp_real = os.path.realpath(str(fp))
                if _has_artifacts_part(fp_real) or _is_forbidden_sys(fp_real):
                    unreadable_files += 1
                    continue
                if os.path.commonpath([str(root), fp_real]) != str(root):
                    unreadable_files += 1
                    continue
                st_info = fp.stat()
                if not stat.S_ISREG(st_info.st_mode):
                    unreadable_files += 1
                    continue
            except (OSError, ValueError):
                unreadable_files += 1
                continue
            rel = fp.relative_to(root).as_posix()
            ext = fp.suffix.lower()
            if ext in COMPILED_BIN_EXTS:
                skipped_binary_files += 1
                if len(skipped_binary_samples) < 20:
                    skipped_binary_samples.append(rel)
                continue
            if ext in RASTER_IMG_EXTS or ext in ARCHIVE_EXTS:
                seen_files += 1
                if seen_files > 180:
                    skipped_cap += 1
                    cap_hit = True
                    break
                st_cls = _classify_rel_only(rel)
                est_non_text = "needs_visual_review" if ext in RASTER_IMG_EXTS else "archive_not_expanded"
                if st_cls in ("ACTIVE", "LIBRARY_STD"):
                    incomplete_active_docs.add(rel)
                inventory.append({
                    "rel": rel,
                    "status": st_cls,
                    "extract_status": est_non_text,
                    "bytes": st_info.st_size,
                })
                continue
            if st_info.st_size > 25_000_000:
                skipped_oversize += 1
                inventory.append({"rel": rel, "status": "LARGE_BINARY", "extract_status": "oversize", "bytes": st_info.st_size})
                continue
            seen_files += 1
            if seen_files > 180:
                skipped_cap += 1
                cap_hit = True
                break
            if reg_real and fp_real == reg_real:
                continue
            # Snapshot via O_NOFOLLOW-verified descriptor so parsers never race on workspace symlinks/FIFOs.
            snap_fp = _ctmp_p / f"doc_{seen_files}{ext}"
            _, _, _, _, snap_e = snapshot_confined_file(fp_real, allowed_root_raw, snap_fp)
            if snap_e:
                unreadable_files += 1
                continue
            try:
                txt, meta = extract_text(snap_fp)
            finally:
                try:
                    snap_fp.unlink()
                except OSError:
                    pass
            est = meta.get("extract_status", "ok")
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
                active_texts[rel] = txt
                if est != "ok":
                    incomplete_active_docs.add(rel)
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
                "extract_status": est,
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
            if meta.get("needs_ocr_pages"):
                entry["needs_ocr_pages"] = meta["needs_ocr_pages"]
            inventory.append(entry)

    skipped_symlink_dirs = [rel for rel, target in linked_dirs if target not in visited_dirs]
    internal_symlink_dirs = [rel for rel, target in linked_dirs if target in visited_dirs]
    inv_complete = (
        not cap_hit
        and not timed_out
        and skipped_oversize == 0
        and skipped_hidden_files == 0
        and unreadable_files == 0
        and len(walk_errors) == 0
        and len(skipped_symlink_dirs) == 0
    )
    ext_complete = inv_complete and len(incomplete_active_docs) == 0

    result = {
        "status": "ok",
        "root": str(root),
        "inventory_complete": inv_complete,
        "extraction_complete": ext_complete,
        "files_scanned": len(inventory),
        "inventory_truncated": len(inventory) > 80,
        "inventory_omitted_count": max(0, len(inventory) - 80),
        "all_scanned_files": [x["rel"] for x in inventory],
        "total_entries_seen": total_entries_seen,
        "skipped_oversize": skipped_oversize,
        "skipped_cap": skipped_cap,
        "skipped_hidden_files": skipped_hidden_files,
        "skipped_hidden_samples": skipped_hidden_samples,
        "skipped_metadata_files": skipped_metadata_files,
        "skipped_binary_files": skipped_binary_files,
        "skipped_binary_samples": skipped_binary_samples,
        "skipped_symlink_dir_count": len(skipped_symlink_dirs),
        "skipped_symlink_dirs": skipped_symlink_dirs[:40],
        "internal_symlink_dirs": internal_symlink_dirs[:40],
        "unreadable_files": unreadable_files,
        "walk_error_count": len(walk_errors),
        "walk_errors": walk_errors[:10],
        "incomplete_active_files": sorted(incomplete_active_docs)[:40],
        "incomplete_active_omitted_count": max(0, len(incomplete_active_docs) - 40),
        "excluded_dirs": excluded_dirs[:20],
        "status_counts": {
            st: sum(1 for x in inventory if x.get("status") == st)
            for st in sorted({x.get("status", "") for x in inventory})
        },
        "inventory": inventory[:80],
    }

    mode_error = False
    mode_issues = False

    # Mode 2: Bidirectional Register Audit (safe O_NOFOLLOW snapshot + shared audit_register_rows)
    if reg_path:
        if reg_err or not reg_real:
            result["register_audit"] = {"error": reg_err or f"register_path invalid: {reg_path}"}
            mode_error = True
        else:
            reg_ext = Path(reg_real).suffix.lower() or ".csv"
            snap_reg = _ctmp_p / f"register_input{reg_ext}"
            _, _, _, _, rs_err = snapshot_confined_file(reg_real, allowed_root_raw, snap_reg)
            if rs_err:
                result["register_audit"] = {"error": rs_err}
                mode_error = True
            else:
                try:
                    rows = []
                    col_warnings = []
                    def _map_header(v: str):
                        vl = re.sub(r"[\s_\-]+", " ", v.strip().lower())
                        if not vl:
                            return None, 0
                        # Number labels can name a clause, but are not document IDs or row numbers.
                        number_suffix = re.search(r"(?:^| )(?:id|no\.?|num\.?|number|#)$|(?<=[a-z])#$", vl)
                        if number_suffix:
                            base = vl[:number_suffix.start()].strip()
                            if base in {"clause", "section", "ref", "reference", "article", "paragraph"}:
                                return "clause", 2
                            return None, 0
                        if vl in ("document", "source", "source document", "source file", "file", "filename", "document name"):
                            return "document", 2
                        if vl in ("clause", "section", "reference", "clause ref", "section ref", "ref"):
                            return "clause", 2
                        if vl in ("requirement", "obligation", "rule", "description"):
                            return "requirement", 2
                        if vl in ("value", "limit", "threshold", "parameter"):
                            return "value", 2
                        if vl in ("applies to", "scope", "target"):
                            return "applies_to", 2
                        if any(x in vl for x in ("doc", "source")):
                            return "document", 1
                        if any(x in vl for x in ("clause", "section", "ref")):
                            return "clause", 1
                        if any(x in vl for x in ("req", "rule", "desc", "obligation")):
                            return "requirement", 1
                        if any(x in vl for x in ("val", "limit", "threshold")):
                            return "value", 1
                        if any(x in vl for x in ("appl", "scope", "target")):
                            return "applies_to", 1
                        return None, 0

                    def _build_col_map(hdr_names: list[str]) -> tuple[dict[str, int], list[str]]:
                        best: dict[str, tuple[int, int]] = {}
                        warns: list[str] = []
                        for ci, raw_h in enumerate(hdr_names):
                            role, prio = _map_header(raw_h)
                            if not role:
                                continue
                            if role not in best or prio > best[role][1]:
                                best[role] = (ci, prio)
                            elif prio == best[role][1]:
                                warns.append(f"Multiple columns map to register role '{role}' (kept col {best[role][0]+1}, saw col {ci+1}={raw_h!r})")
                        return {role: ci for role, (ci, _) in best.items()}, warns

                    if reg_ext == ".csv":
                        with open(snap_reg, encoding="utf-8-sig", errors="replace", newline="") as fh:
                            reader = csv.reader(fh)
                            raw_hdr = next(reader, None) or []
                            col_map, m_warns = _build_col_map(raw_hdr)
                            col_warnings.extend(m_warns)
                            for req_c in ("document", "clause"):
                                if req_c not in col_map:
                                    col_warnings.append(f"Required CSV header '{req_c}' not detected")
                            used_cis = set(col_map.values())
                            for i, rvals in enumerate(reader, 2):
                                if not any(v and str(v).strip() for v in rvals):
                                    continue
                                rd = {"row_num": i}
                                for role, ci in col_map.items():
                                    rd[role] = rvals[ci] if ci < len(rvals) else ""
                                extras = [str(rvals[ci]) for ci in range(len(rvals)) if ci not in used_cis and rvals[ci]]
                                if extras:
                                    rd["_extra"] = " ".join(extras)
                                rows.append(rd)
                    else:
                        import openpyxl
                        wb = openpyxl.load_workbook(snap_reg, data_only=True, read_only=True)
                        skip_sh = ("instruction", "readme", "guide", "cover")
                        cand_sheets = (
                            [s for s in wb.sheetnames if any(k in s.lower() for k in ("reg", "const", "req")) and not any(x in s.lower() for x in skip_sh)]
                            + [s for s in wb.sheetnames if not any(x in s.lower() for x in skip_sh) and not any(k in s.lower() for k in ("reg", "const", "req"))]
                            + [s for s in wb.sheetnames if any(x in s.lower() for x in skip_sh)]
                        )
                        ws_name = cand_sheets[0] if cand_sheets else wb.sheetnames[0]
                        hdr_row, col_map = 1, {}
                        found_valid = False
                        for s_cand in cand_sheets:
                            ws_c = wb[s_cand]
                            if not hasattr(ws_c, "iter_rows"):
                                continue
                            preview = list(ws_c.iter_rows(max_row=20, max_col=40, values_only=True))
                            for ri, rvals in enumerate(preview, 1):
                                vals = [("" if v is None else str(v)).strip() for v in rvals]
                                cmap, cwarns = _build_col_map(vals)
                                if "document" in cmap and "clause" in cmap:
                                    ws_name = s_cand
                                    hdr_row = ri
                                    col_map = cmap
                                    col_warnings.extend(cwarns)
                                    found_valid = True
                                    break
                            if found_valid:
                                break
                        ws = wb[ws_name]
                        for req_c in ("document", "clause"):
                            if req_c not in col_map:
                                col_warnings.append(f"Required XLSX header '{req_c}' not found in sheet {ws_name!r}")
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

                    active_project_set = {
                        x["rel"]
                        for x in inventory
                        if x.get("status") == "ACTIVE" and x["rel"] in active_texts
                    }
                    reg_res = audit_register_rows(
                        rows,
                        active_texts,
                        superseded_texts,
                        max_numbers_per_row=max_nums_row,
                        incomplete_active_docs=incomplete_active_docs,
                        coverage_denominator_docs=active_project_set,
                    )
                    reg_res["register_file"] = reg_real
                    reg_res["schema_warnings"] = col_warnings
                    reg_res["corpus_extraction_complete"] = ext_complete
                    result["register_audit"] = reg_res
                    if (
                        reg_res.get("precision_issue_count", 0) > 0
                        or reg_res.get("rows_unverified", 0) > 0
                        or col_warnings
                        or reg_res.get("zero_citation_active_files")
                    ):
                        mode_issues = True
                except Exception as exc:
                    result["register_audit"] = {"register_file": reg_real, "error": f"register parse failed: {type(exc).__name__}: {str(exc)[:140]}"}
                    mode_error = True

    # Mode 3: CSI MasterFormat Spec Hygiene Audit (safe O_NOFOLLOW snapshot + shared audit_csi_spec_paragraphs)
    if spec_path:
        sp_real, _, sp_err = resolve_confined(spec_path, allowed_root_raw, expect="file")
        if sp_err or not sp_real:
            result["spec_audit"] = {"error": sp_err or f"spec_docx_path invalid: {spec_path}"}
            mode_error = True
        else:
            snap_sp = _ctmp_p / "spec_input.docx"
            _, _, _, _, ss_err = snapshot_confined_file(sp_real, allowed_root_raw, snap_sp)
            if ss_err:
                result["spec_audit"] = {"error": ss_err}
                mode_error = True
            else:
                try:
                    paras, dstat = read_docx_body_paras(snap_sp)
                    if dstat != "ok":
                        result["spec_audit"] = {"file": sp_real, "docx_status": dstat, "error": f"DOCX unreadable or empty ({dstat})"}
                        mode_error = True
                    else:
                        exp_subs = set(expected_sub_codes) if expected_sub_codes else None
                        sa = audit_csi_spec_paragraphs(
                            paras,
                            filename=sp_real,
                            project_toc=project_toc or None,
                            prohibited_patterns=prohib_pats,
                            expected_submittal_codes=exp_subs,
                        )
                        sa["docx_status"] = dstat
                        result["spec_audit"] = sa
                        if (
                            sa.get("listed_not_cited")
                            or sa.get("cited_not_listed")
                            or sa.get("prohibited_hits")
                            or sa.get("invalid_patterns")
                            or sa.get("unresolved_brackets")
                            or sa.get("xref_issues")
                            or sa.get("bad_submittal_codes")
                            or sa.get("fused_word_glitches")
                            or sa.get("dangling_colons")
                            or sa.get("submittal_check_status") in ("missing_submittals_article", "no_submittal_items_parsed")
                        ):
                            mode_issues = True
                except Exception as exc:
                    result["spec_audit"] = {"file": sp_real, "error": f"spec audit failed: {type(exc).__name__}: {str(exc)[:140]}"}
                    mode_error = True

    if mode_error:
        result["status"] = "error"
    elif timed_out:
        result["status"] = "timed_out"
    elif not ext_complete:
        result["status"] = "incomplete"
    elif mode_issues:
        result["status"] = "issues_found"
    else:
        result["status"] = "ok"

    emit(result)
"""

_CORPUS_SCAN_SCRIPT = _COMMON_PAYLOAD_HELPERS + "\n" + _build_corpus_shared_src() + "\n" + _CORPUS_SCAN_BODY


def _build_exec_cmd(script_src: str, cfg: dict[str, Any]) -> str:
  """Passes `script_src` and JSON `cfg` via base64 heredoc stdin (avoids argv E2BIG)."""
  payload = json.dumps(
      {"script": script_src, "cfg": cfg}, ensure_ascii=False, allow_nan=False
  )
  payload_b64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
  return (
      "cd /tmp && PYTHONSAFEPATH=1 PYTHONDONTWRITEBYTECODE=1 python3 -c \""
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
  if not workdir or workdir.strip() in ("", "/"):
    return "error: session workdir is not configured; workspace confinement required."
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
              "allowed_root": workdir,
              "require_live_formulas": req_live,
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
        if _is_forbidden_path(resolved_gen, workdir=workdir, allow_tmp_work=True):
          return (
              f"error: access to restricted path {gen_script!r} is not"
              " permitted."
          )
      check_det = args.get("check_determinism", False)
      if not isinstance(check_det, bool):
        return "error: check_determinism must be a boolean."
      checks = args.get("checks", ["clash", "validation", "mep"])
      if (
          not isinstance(checks, list)
          or any(not isinstance(check, str) or check not in ("clash", "validation", "mep") for check in checks)
          or not {"clash", "validation"}.issubset(checks)
      ):
        return "error: checks must include 'clash' and 'validation', and may include 'mep'."
      include_proxies = args.get("include_proxies", False)
      if not isinstance(include_proxies, bool):
        return "error: include_proxies must be a boolean."
      tol_mm = _reject_bool_number(
          args["clash_tolerance_mm"] if "clash_tolerance_mm" in args else 1.0,
          "clash_tolerance_mm",
          min_val=0.0,
          max_val=500.0,
      )
      clear_h = _reject_bool_number(
          args.get("clear_height_min_mm"),
          "clear_height_min_mm",
          allow_none=True,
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
          args.get("stack_headroom_min_mm"),
          "stack_headroom_min_mm",
          allow_none=True,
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
      total_to = min(
          360,
          (script_to_int * (2 if check_det and resolved_gen else 1) if resolved_gen else 0) + 150,
      )
      cfg = {
          "ifc_path": resolved_ifc,
          "allowed_root": workdir,
          "read_only": is_read_only,
          "checks": checks,
          "include_proxies": include_proxies,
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
      exp_subs = args.get("expected_submittal_codes")
      if exp_subs is not None and (
          not isinstance(exp_subs, list)
          or not all(isinstance(x, str) and x.strip() for x in exp_subs)
      ):
        return "error: expected_submittal_codes must be a list of non-empty strings."
      max_n = args.get("max_numbers_per_row", 8)
      if isinstance(max_n, bool) or not isinstance(max_n, int) or max_n < 1:
        return "error: max_numbers_per_row must be a positive integer."
      cfg = {
          "root_dir": resolved_root,
          "allowed_root": workdir,
          "register_path": resolved_reg,
          "spec_docx_path": resolved_spec,
          "project_toc": toc,
          "prohibited_patterns": prohib,
          "expected_submittal_codes": exp_subs,
          "max_numbers_per_row": max_n,
          "budget_sec": 95.0,
      }
      cmd = _build_exec_cmd(_CORPUS_SCAN_SCRIPT, cfg)
      return await agent.bash(cmd, timeout_sec=120)

    return f"error: unknown audit tool {name!r}"
  except (TypeError, ValueError, OSError) as exc:
    return f"error: {type(exc).__name__}: {exc}"
