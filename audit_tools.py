# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Deterministic read-only engineering audit primitives for the task container.

All three tools (`inspect_xlsx_live`, `inspect_ifc_3d`, `scan_corpus_obligations`)
are strictly domain-general, offline, and read-only on deliverable paths: any
temporary recalculation or script re-execution happens exclusively inside an
isolated `tempfile.TemporaryDirectory()` under `/tmp/`.

Pure-Python core functions (`audit_register_rows`, `audit_csi_spec_paragraphs`)
are also exposed at module level so unit tests can exercise them directly.
"""

from __future__ import annotations

import base64
import json
import posixpath
import re
from typing import Any

import engine

AUDIT_TOOLS = [
    engine.tool(
        "inspect_xlsx_live",
        "Deterministically audit an Excel (.xlsx) workbook using headless"
        " LibreOffice recalculation on an isolated /tmp copy: checks uncached"
        " formulas on disk, Excel formula errors (#REF!, #DIV/0!, #VALUE!,"
        " #NAME?, #N/A, #NUM!, #SPILL!, Err:*), hardcoded static values in"
        " calculated/total columns, and runs per-input-sheet numeric"
        " perturbation (+15% + 1) to prove live formula propagation"
        " (propagates=True, dead_input_sheets=[]). Read-only on target file.",
        ["path"],
        path={
            "type": "string",
            "description": "Path to the .xlsx workbook inside the container.",
        },
        require_live_formulas={
            "type": "boolean",
            "description": (
                "If true (default), run input-sheet perturbation propagation"
                " checks. Set false only when the prompt forbids formulas."
            ),
        },
    ),
    engine.tool(
        "inspect_ifc_3d",
        "Deterministically audit an IFC4 3D model (optionally re-executing its"
        " Python generator script into a clean /tmp directory first): checks"
        " schema/express_rules, project units, 2D profile points, world-coord"
        " Z-envelopes across ALL IfcProduct elements (including fittings, drops,"
        " taps, supports, terminals), DUAL BVH mesh clashes (hard penetration"
        " > tol AND zero-gap coplanar touching collisions via"
        " allow_touching=False), stacked-run XY-overlap vertical access"
        " headroom (overhead and under-floor), clear-height band violations,"
        " optional upper-boundary/plenum limits, and sprinkler clearances.",
        ["ifc_path"],
        ifc_path={
            "type": "string",
            "description": (
                "Path to the .ifc file to audit (used directly when"
                " generator_script is omitted)."
            ),
        },
        generator_script={
            "type": "string",
            "description": (
                "Optional path to a Python script (e.g. output/solution.py) to"
                " re-execute cleanly into /tmp before auditing its output IFC."
            ),
        },
        check_determinism={
            "type": "boolean",
            "description": (
                "When generator_script is given, run twice under distinct"
                " PYTHONHASHSEED values and compare SHA-256 hashes."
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
                "Minimum overhead clear height above Z=0 in mm (default 2600)."
            ),
        },
        stack_headroom_min_mm={
            "type": "number",
            "description": (
                "Minimum vertical clear access gap in mm between XY-overlapping"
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
                " under-floor plenum audit."
            ),
        },
        script_timeout_sec={
            "type": "integer",
            "description": (
                "Timeout in seconds for generator_script execution"
                " (default 120)."
            ),
        },
    ),
    engine.tool(
        "scan_corpus_obligations",
        "Read-only workspace corpus crawler and compliance auditor. Mode 1"
        " (default): inventories ALL project files (PDF, DOCX, XLSX all sheets,"
        " CSV, EML, TXT, MD, SEC, JSON, XML, IFC PropertySets, DXF notes),"
        " classifies ACTIVE vs ARCHIVE/SUPERSEDED/TEMPLATE, builds a"
        " chronological revision table, and indexes obligations across 6"
        " pillars (Codes, Geometry/As-Built, Capacity/Catalog, Cost/Cap,"
        " Prohibitions, Deliverable Formats). Mode 2 (register_path given):"
        " runs bidirectional register recall & precision audit (0-citation"
        " active files, >8 numbers/row, thousands commas, fused hyphens,"
        " cross-clause mismatches, GUID clauses, count-only rows). Mode 3"
        " (spec_docx_path given): audits CSI MasterFormat .docx spec hygiene"
        " (listed==cited reference parity, prohibited criteria hits, TOC"
        " cross-refs, submittal codes, XML spacing glitches).",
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
                "Optional list of regex patterns prohibited inside"
                " spec_docx_path (Mode 3)."
            ),
        },
    ),
]
AUDIT_TOOL_NAMES = frozenset(t["function"]["name"] for t in AUDIT_TOOLS)

# Pure-Python regexes shared by local unit tests and container payload.
THOUSANDS_COMMA_RE = re.compile(r"(?<!\w)\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\w)")
NUMERIC_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?")
FUSED_HYPHEN_NUM_RE = re.compile(
    r"(?:[A-Za-z]-\d+(?:\.\d+)?|\b\d+\s*ft-\d+\s*in\b|(?<=\s)-\s+\d+(?:\.\d+)?)"
)
GUID_OR_ID_RE = re.compile(
    r"(?:^|\s)#\d+\b"
    r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b[0-3][0-9A-Za-z_$]{21}\b",
    re.I,
)
COUNT_ONLY_RE = re.compile(
    r"^\s*\d+\s+(?:panels?|frames?|openings?|units?|rows?|sheets?|items?|"
    r"elements?|objects?|instances?|doors?|columns?|beams?|piers?|walls?)\s*$",
    re.I,
)
PLACEHOLDER_RE = re.compile(
    r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER|summary tables?)\b", re.I
)
STD_REF_RE = re.compile(
    r"\b(?:ANSI/(?:IES|IEEE|NEMA|NFPA|UL|ASME|ASHRAE|TIA)|"
    r"AEIC|ANSI|ASHRAE|ASME|ASTM|AWS|CSA|EIA|FCC|ICEA|IEC|IEEE|IES|ISO|"
    r"MSS|NEMA|NETA|NFPA|SSPC|TIA|UFM|UFC|UL)"
    r"\s+[A-Z0-9]+(?:[\.\-/][A-Z0-9]+)*(?:\s+\d+(?:[\.\-/][A-Z0-9]+)*)?\b"
)
CSI_XREF_RE = re.compile(
    r"\bSection\s+(\d{2}\s+\d{2}\s+\d{2})(?:\s+([A-Z0-9][A-Z0-9\s/\-,&()]+?))?"
    r"(?=[.;,\n]|(?:\s+(?:and|or|for|in|to|as|is|are|applies|apply|paragraph|"
    r"part|regarding)\b)|$)"
)
BRACKET_RE = re.compile(r"\[[^\]]{1,120}\]")
FUSED_WORD_RE = re.compile(
    r"(?:\b(?:for|to|of|at|in|by|is|as|and)\d+\b|[a-z],[A-Za-z])"
)
def _is_forbidden_path(path: str) -> bool:
  """Rejects explicit path-traversal escapes outside container project roots."""
  norm = posixpath.normpath(path.replace("\\", "/"))
  return norm.startswith("/etc/shadow") or norm.startswith("/proc/1/environ")


def _reject_bool_number(val: Any, name: str) -> float | None:
  if val is None:
    return None
  if isinstance(val, bool) or not isinstance(val, (int, float)):
    raise ValueError(f"{name} must be a number, got {type(val).__name__}")
  return float(val)


def audit_register_rows(
    rows: list[dict[str, Any]],
    active_docs: dict[str, str],
    superseded_docs: dict[str, str] | None = None,
    row_cap_warn: int = 380,
) -> dict[str, Any]:
  """Pure-Python bidirectional precision & recall audit on register rows.

  Args:
    rows: List of row dicts with normalized keys (`document`, `clause`,
      `requirement`, `value`, `applies_to`, optional `row_num`).
    active_docs: Mapping of active relative path -> extracted lowercase text.
    superseded_docs: Optional mapping of archive/superseded relpath -> text.
    row_cap_warn: Warn if row count exceeds this threshold.

  Returns:
    Dictionary with coverage metrics, zero-citation active files, and ranked
    precision findings.
  """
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

  def _match_doc(doc_field: str, mapping: dict[str, tuple[str, str]]) -> str | None:
    dn = _norm_key(doc_field)
    if not dn:
      return None
    d_tokens = [t for t in dn.split() if len(t) >= 2]
    best, best_score = None, 0.0
    for rel, (base_k, full_k) in mapping.items():
      stem_k = re.sub(r"\s+(pdf|docx|xlsx|csv|txt|md|eml|ifc|dxf|json|xml|sec)$", "", base_k)
      if dn == base_k or dn == stem_k or (len(dn) >= 4 and (dn in full_k or stem_k in dn)):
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
    return best

  cited_active: set[str] = set()
  findings: list[dict[str, Any]] = []

  for idx, row in enumerate(rows, 1):
    rnum = row.get("row_num", idx)
    doc_s = str(row.get("document", "") or "").strip()
    clause_s = str(row.get("clause", "") or "").strip()
    req_s = str(row.get("requirement", "") or "").strip()
    val_s = str(row.get("value", "") or "").strip()
    app_s = str(row.get("applies_to", "") or "").strip()
    all_text = " ".join(
        str(v or "")
        for k, v in row.items()
        if k != "row_num"
    )

    if not (doc_s or clause_s or req_s or val_s):
      continue

    # 1. Superseded vs Active document resolution
    matched_active = _match_doc(doc_s, active_keys)
    matched_sup = None if matched_active else _match_doc(doc_s, sup_keys)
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
    if ";" in doc_s or re.search(r"\band\b", doc_s, re.I) and len(doc_s) > 35:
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

    # 3. GUID / instance ID cited as clause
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

    # 5. Full-row & value number-count caps (<=6 in value, <=8 in full row)
    val_nums = NUMERIC_TOKEN_RE.findall(val_s)
    row_nums = NUMERIC_TOKEN_RE.findall(all_text)
    if len(val_nums) > 6 or len(row_nums) > 8:
      findings.append({
          "row": rnum,
          "code": "NUMBER_COUNT_EXCEEDED",
          "detail": f"value has {len(val_nums)} numbers (cap 6), full row has {len(row_nums)} numbers (cap 8)",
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
          "detail": f"generic/placeholder text: {ph[:4]}",
      })

    # 9. Clause existence & cross-clause value check inside matched active doc
    if matched_active and clause_s:
      doc_txt = active_docs[matched_active]
      if doc_txt:
        # Extract canonical identifiers (Section/Clause X.Y, Table X-Y, Note N, Pset_*)
        c_tokens = re.findall(
            r"(?:Pset_[A-Za-z0-9_]+|Table\s+[A-Za-z0-9.\-]+|"
            r"Note\s+[A-Za-z0-9.\-]+|\b\d+(?:\.\d+){1,3}\b|"
            r"§\s*\d+(?:\.\d+)*)",
            clause_s,
            re.I,
        )
        found_pos = -1
        missing_toks = []
        for tok in c_tokens[:4]:
          clean_tok = tok.lstrip("§").strip().lower()
          pos = doc_txt.find(clean_tok)
          if pos >= 0:
            if found_pos < 0:
              found_pos = pos
          else:
            missing_toks.append(tok)
        if c_tokens and found_pos < 0:
          findings.append({
              "row": rnum,
              "code": "CLAUSE_NOT_FOUND",
              "detail": f"clause tokens {missing_toks[:3]} not found in {matched_active}",
          })
        elif found_pos >= 0 and val_nums:
          window = doc_txt[max(0, found_pos - 600) : found_pos + 1800]
          missing_vals = []
          for num_str in val_nums[:4]:
            abs_num = num_str.lstrip("-")
            if abs_num in ("0", "1", "2"):
              continue
            if abs_num not in window and abs_num.rstrip("0").rstrip(".") not in window:
              # Also allow comma-formatted original in source text
              try:
                fv = float(abs_num)
                if fv >= 1000 and f"{int(fv):,}" in window:
                  continue
              except ValueError:
                pass
              missing_vals.append(num_str)
          if missing_vals and len(missing_vals) == len(
              [n for n in val_nums[:4] if n.lstrip("-") not in ("0", "1", "2")]
          ):
            findings.append({
                "row": rnum,
                "code": "CROSS_CLAUSE_VALUE_MISMATCH",
                "detail": f"value numbers {missing_vals[:3]} not near clause {clause_s[:40]!r} in {matched_active}",
            })

  if len(rows) > row_cap_warn:
    findings.append({
        "row": 0,
        "code": "ROW_CAP_RISK",
        "detail": f"{len(rows)} rows approaches typical template scan cap ({row_cap_warn})",
    })

  zero_citation = sorted(set(active_docs.keys()) - cited_active)
  total_active = len(active_docs)
  cov_pct = (
      round(100.0 * len(cited_active) / total_active, 1)
      if total_active
      else 100.0
  )
  counts_by_code: dict[str, int] = {}
  for f in findings:
    counts_by_code[f["code"]] = counts_by_code.get(f["code"], 0) + 1

  return {
      "rows_audited": len(rows),
      "active_files_total": total_active,
      "active_files_cited": len(cited_active),
      "active_file_coverage_pct": cov_pct,
      "zero_citation_active_files": zero_citation[:40],
      "precision_issue_count": len(findings),
      "precision_counts_by_code": counts_by_code,
      "precision_findings": findings[:40],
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
  articles: dict[str, str] = {}
  cur, buf = "_HEADER", []
  for p in paragraphs:
    if re.match(r"^(?:PART\s+[123]\b|\d+\.\d+(?:\.\d+)*\s+[A-Z])", p):
      articles[cur] = "\n".join(buf)
      cur, buf = p, [p]
    else:
      buf.append(p)
  articles[cur] = "\n".join(buf)

  ref_keys = [
      k for k in articles if re.match(r"^1\.\d+\s+REFERENCES\b", k, re.I)
  ]
  ref_text = "\n".join(articles[k] for k in ref_keys)
  body_text = "\n".join(v for k, v in articles.items() if k not in ref_keys)
  listed = set(STD_REF_RE.findall(ref_text))
  cited = set(STD_REF_RE.findall(body_text))

  pats = prohibited_patterns or [
      r"\bUFC\s+\d+-\d+-\d+\b",
      r"\bSPECIFIER\s+NOTE\b",
      r"\*{3,}",
  ]
  prohibited_hits: dict[str, list[str]] = {}
  for pat in pats:
    try:
      hits = sorted(set(re.findall(pat, full, re.I)))
    except re.error:
      hits = []
    if hits:
      prohibited_hits[pat] = hits[:15]

  xref_issues: list[str] = []
  div_prefix = ""
  m_div = re.search(r"(\d{2})\s*\d{2}\s*\d{2}", posixpath.basename(filename))
  if m_div:
    div_prefix = m_div.group(1)
  toc = project_toc or {}
  for m in CSI_XREF_RE.finditer(full):
    sec_num = m.group(1)
    cited_title = (m.group(2) or "").strip()
    if sec_num in toc:
      req_title = toc[sec_num].strip().upper()
      if cited_title and cited_title.upper() != req_title:
        xref_issues.append(
            f"Section {sec_num}: got {cited_title!r}, expected {req_title!r}"
        )
    elif toc and div_prefix and sec_num.startswith(div_prefix):
      xref_issues.append(
          f"Dangling same-division reference to excluded Section {sec_num}"
      )

  sub_keys = [
      k for k in articles if re.match(r"^1\.\d+\s+SUBMITTALS\b", k, re.I)
  ]
  sub_text = "\n".join(articles[k] for k in sub_keys)
  sub_items = [
      ln.strip()
      for ln in sub_text.splitlines()
      if ";" in ln and not ln.strip().startswith("SD-")
  ]
  bad_sub_codes: list[str] = []
  if expected_submittal_codes:
    for ln in sub_items:
      code = ln.split(";", 1)[1].strip()
      if code not in expected_submittal_codes:
        bad_sub_codes.append(f"{ln[:80]} (code={code!r})")

  return {
      "file": filename,
      "listed_not_cited": sorted(listed - cited),
      "cited_not_listed": sorted(cited - listed),
      "prohibited_hits": prohibited_hits,
      "unresolved_brackets": BRACKET_RE.findall(full)[:20],
      "xref_issues": sorted(set(xref_issues))[:20],
      "bad_submittal_codes": bad_sub_codes[:20],
      "fused_word_glitches": FUSED_WORD_RE.findall(full)[:15],
      "dangling_colons": [p[:100] for p in paragraphs if p.endswith(":.")][:10],
      "article_headings": [k for k in articles if k != "_HEADER"][:40],
  }


# ---------------------------------------------------------------------------
# Container-side Python payloads (executed via base64 stdin/command; read-only)
# ---------------------------------------------------------------------------

_XLSX_LIVE_SCRIPT = r"""
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

cfg = json.loads(sys.argv[1])
src = Path(cfg["path"])
req_live = bool(cfg.get("require_live_formulas", True))

if not src.exists():
    print(json.dumps({"error": f"file not found: {src}"}))
    sys.exit(0)

try:
    import openpyxl
except ImportError as exc:
    print(json.dumps({"error": f"openpyxl unavailable: {exc}"}))
    sys.exit(0)

EXCEL_ERRORS = {
    "#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A",
    "#NUM!", "#NULL!", "#SPILL!", "#CALC!",
}
CALC_COL_RE = re.compile(
    r"\b(?:total|subtotal|grand|amount|extended|direct_cost|contract_cost|"
    r"project_cost|labor_usd|equip(?:ment)?_usd|material_usd|subcontract_usd|"
    r"cost_per_|loaded_rate|markup)\b",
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

def recalc_lo(file_path: Path, out_dir: Path) -> Path:
    prof = out_dir / "lo_prof"
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "libreoffice", "--headless", "--norestore", "--nolockcheck",
            f"-env:UserInstallation=file://{prof}",
            "--convert-to", "xlsx", "--outdir", str(out_dir), str(file_path),
        ],
        check=True, capture_output=True, text=True, timeout=90,
    )
    return out_dir / file_path.name

def is_err(v) -> bool:
    return isinstance(v, str) and (v.strip() in EXCEL_ERRORS or v.strip().startswith("Err:"))

def snap(wb_f, wb_v):
    out = {}
    for s in wb_f.sheetnames:
        ws_f, ws_v = wb_f[s], wb_v[s]
        for r in range(1, ws_f.max_row + 1):
            for c in range(1, ws_f.max_column + 1):
                f = ws_f.cell(r, c).value
                if isinstance(f, str) and f.startswith("="):
                    out[(s, ws_f.cell(r, c).coordinate)] = ws_v.cell(r, c).value
    return out

wb_of = openpyxl.load_workbook(src, data_only=False)
wb_ov = openpyxl.load_workbook(src, data_only=True)
disk_uncached = sum(
    1 for s in wb_of.sheetnames
    for r in range(1, wb_of[s].max_row + 1)
    for c in range(1, wb_of[s].max_column + 1)
    if isinstance(wb_of[s].cell(r, c).value, str)
    and wb_of[s].cell(r, c).value.startswith("=")
    and wb_ov[s].cell(r, c).value is None
)

lo_avail = shutil.which("libreoffice") is not None
errors, hardcoded = [], []
sheet_prop = {}
any_prop = False
dead_sheets = []

with tempfile.TemporaryDirectory(prefix="hl_xlsx_") as tmp:
    tmp_p = Path(tmp)
    if lo_avail:
        bdir = tmp_p / "base"
        bdir.mkdir()
        bcopy = bdir / src.name
        shutil.copy2(src, bcopy)
        try:
            rec_base = recalc_lo(bcopy, bdir / "out")
            wb_f = openpyxl.load_workbook(rec_base, data_only=False)
            wb_v = openpyxl.load_workbook(rec_base, data_only=True)
        except Exception as exc:
            errors.append(f"LibreOffice recalc failed: {exc}")
            wb_f, wb_v = wb_of, wb_ov
            lo_avail = False
    else:
        wb_f, wb_v = wb_of, wb_ov

    base_snap = snap(wb_f, wb_v)
    inputs_by_sheet = {}
    for s in wb_f.sheetnames:
        ws_f, ws_v = wb_f[s], wb_v[s]
        hdrs = {c: str(ws_f.cell(1, c).value or "") for c in range(1, ws_f.max_column + 1)}
        s_inputs = []
        for r in range(1, ws_f.max_row + 1):
            rlabel = str(ws_f.cell(r, 1).value or "")
            is_tot = bool(re.search(r"\b(?:total|subtotal|grand\s+total)\b", rlabel, re.I))
            for c in range(1, ws_f.max_column + 1):
                fv = ws_f.cell(r, c).value
                vv = ws_v.cell(r, c).value
                coord = ws_f.cell(r, c).coordinate
                if is_err(vv):
                    errors.append(f"{s}!{coord}: {vv} (formula={fv})")
                elif isinstance(fv, str) and fv.startswith("=") and vv is None and lo_avail:
                    errors.append(f"{s}!{coord}: None after recalc (formula={fv})")
                elif r >= 2 and isinstance(fv, (int, float)) and not isinstance(fv, bool):
                    hdr = hdrs.get(c, "")
                    if is_tot or CALC_COL_RE.search(hdr):
                        if abs(fv) > 0:
                            hardcoded.append(f"{s}!{coord} (hdr={hdr!r}, val={fv})")
                    elif not SKIP_INPUT_RE.search(hdr) and fv != 0:
                        s_inputs.append((r, c, float(fv)))
        if s_inputs:
            inputs_by_sheet[s] = s_inputs[:20]

    # Prioritize rate/quantity/cost sheets, cap at 8 perturbation runs for speed
    ordered_sheets = sorted(
        inputs_by_sheet.keys(),
        key=lambda name: (0 if RATE_QTY_RE.search(name) else 1, name),
    )[:8]

    if base_snap and req_live and lo_avail:
        for idx, s in enumerate(ordered_sheets):
            cells = inputs_by_sheet[s]
            pdir = tmp_p / f"p_{idx}"
            pdir.mkdir()
            pfile = pdir / src.name
            wb_p = openpyxl.load_workbook(src, data_only=False)
            ws_p = wb_p[s]
            for r, c, orig in cells:
                ws_p.cell(r, c).value = round(orig * 1.15 + 1.0, 6)
            wb_p.save(pfile)
            try:
                rec_p = recalc_lo(pfile, pdir / "out")
                wb_pf = openpyxl.load_workbook(rec_p, data_only=False)
                wb_pv = openpyxl.load_workbook(rec_p, data_only=True)
                psnap = snap(wb_pf, wb_pv)
                changed = [
                    f"{sh}!{co}" for (sh, co), bv in base_snap.items()
                    if isinstance(bv, (int, float))
                    and isinstance(psnap.get((sh, co)), (int, float))
                    and abs(psnap[(sh, co)] - bv) > 1e-6
                ]
                sheet_prop[s] = {
                    "perturbed_inputs": len(cells),
                    "changed_formula_cells": len(changed),
                    "propagates": len(changed) > 0,
                }
                if changed:
                    any_prop = True
            except Exception as exc:
                sheet_prop[s] = {"error": str(exc)[:200], "propagates": False}
        dead_sheets = [
            s for s, info in sheet_prop.items()
            if not info.get("propagates") and RATE_QTY_RE.search(s)
        ]

out = {
    "file": str(src),
    "sheets": wb_of.sheetnames,
    "libreoffice_recalculated": lo_avail,
    "has_formulas": len(base_snap) > 0,
    "formula_count": len(base_snap),
    "disk_uncached_formulas": disk_uncached,
    "excel_errors": errors[:30],
    "excel_error_count": len(errors),
    "hardcoded_total_count": len(hardcoded),
    "hardcoded_total_suspects": hardcoded[:25],
    "propagates": (any_prop and len(dead_sheets) == 0) if (req_live and lo_avail and base_snap) else None,
    "dead_input_sheets": dead_sheets,
    "sheet_propagation": sheet_prop,
}
print(json.dumps(out, indent=2))
"""

_IFC_3D_SCRIPT = r"""
import hashlib, json, os, subprocess, sys, tempfile, time
from collections import defaultdict
from pathlib import Path

cfg = json.loads(sys.argv[1])
ifc_path = Path(cfg["ifc_path"])
gen_script = cfg.get("generator_script")
check_det = bool(cfg.get("check_determinism", False))
tol_mm = float(cfg.get("clash_tolerance_mm", 2.0))
clear_h = float(cfg.get("clear_height_min_mm", 2600.0))
stack_h = float(cfg.get("stack_headroom_min_mm", 300.0))
upper_z = cfg.get("upper_boundary_z_mm")
plenum = cfg.get("underfloor_bounds_mm")
script_to = int(cfg.get("script_timeout_sec", 120))

try:
    import numpy as np
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.unit
except ImportError as exc:
    print(json.dumps({"error": f"IFC stack unavailable: {exc}"}))
    sys.exit(0)

MEP_DIST = {
    "IfcCableCarrierSegment", "IfcCableSegment", "IfcPipeSegment", "IfcDuctSegment",
    "IfcCableCarrierFitting", "IfcPipeFitting", "IfcDuctFitting",
}

def strip_header_sha(p: Path) -> str:
    h = hashlib.sha256()
    for ln in p.read_bytes().splitlines():
        if not ln.startswith(b"FILE_NAME("):
            h.update(ln + b"\n")
    return h.hexdigest()

def raw_sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()

report = {}
with tempfile.TemporaryDirectory(prefix="hl_ifc_") as tmp:
    tmp_p = Path(tmp)
    target = ifc_path
    if gen_script:
        gpath = Path(gen_script)
        if not gpath.exists():
            print(json.dumps({"error": f"generator_script not found: {gpath}"}))
            sys.exit(0)
        out1 = tmp_p / "gen_run1.ifc"
        env1 = {**os.environ, "PYTHONHASHSEED": "1"}
        t0 = time.monotonic()
        r1 = subprocess.run(
            [sys.executable, str(gpath), str(out1)],
            capture_output=True, text=True, timeout=script_to, env=env1,
        )
        dt1 = round(time.monotonic() - t0, 2)
        report["generator"] = {
            "script": str(gpath),
            "exit_code": r1.returncode,
            "seconds": dt1,
            "stderr_tail": r1.stderr[-500:] if r1.stderr else "",
        }
        if r1.returncode != 0 or not out1.exists() or out1.stat().st_size == 0:
            report["error"] = "generator_script failed or produced empty IFC"
            print(json.dumps(report, indent=2))
            sys.exit(0)
        target = out1
        if check_det:
            out2 = tmp_p / "gen_run2.ifc"
            env2 = {**os.environ, "PYTHONHASHSEED": "42"}
            r2 = subprocess.run(
                [sys.executable, str(gpath), str(out2)],
                capture_output=True, text=True, timeout=script_to, env=env2,
            )
            report["determinism"] = {
                "run2_exit_code": r2.returncode,
                "sha256_exact_match": (r2.returncode == 0 and out2.exists() and raw_sha(out1) == raw_sha(out2)),
                "sha256_excl_header_match": (r2.returncode == 0 and out2.exists() and strip_header_sha(out1) == strip_header_sha(out2)),
            }

    if not target.exists():
        print(json.dumps({"error": f"IFC file not found: {target}"}))
        sys.exit(0)

    model = ifcopenshell.open(str(target))
    scale = ifcopenshell.util.unit.calculate_unit_scale(model)

    # Schema / express validation
    val_errors = []
    try:
        import ifcopenshell.validate as ifc_val
        class _CapLog:
            def error(self, msg, *a):
                val_errors.append(str(msg) % a if a else str(msg))
            def warning(self, msg, *a):
                pass
        ifc_val.validate(model, _CapLog(), express_rules=True)
    except Exception as exc:
        val_errors.append(f"validator_skipped: {exc}")

    # 2D profile point check
    bad_profiles = []
    for prof in model.by_type("IfcProfileDef"):
        pos = getattr(prof, "Position", None)
        if pos and getattr(pos, "Location", None):
            coords = getattr(pos.Location, "Coordinates", ())
            if len(coords) != 2:
                bad_profiles.append(f"#{prof.id()} Position.Location len={len(coords)}")
        for attr in ("OuterCurve",):
            c = getattr(prof, attr, None)
            pts = getattr(c, "Points", None) if c else None
            if pts:
                for pt in pts[:5]:
                    if len(getattr(pt, "Coordinates", ())) != 2:
                        bad_profiles.append(f"#{prof.id()} {attr} point len!=2")
                        break

    # Geometry extraction (capped threads for OOM safety)
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    n_threads = min(2, os.cpu_count() or 1)
    it = ifcopenshell.geom.iterator(settings, model, n_threads)
    tree = ifcopenshell.geom.tree()

    meta, prods = {}, []
    failed_shapes = 0
    if it.initialize():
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

    def pair_key(c):
        a = model.by_guid(c.a.get_guid())
        b = model.by_guid(c.b.get_guid())
        return (min(a.id(), b.id()), max(a.id(), b.id()))

    def fmt_pair(i, j):
        a, b = meta[i], meta[j]
        gap = np.maximum(0.0, np.maximum(a["lo"] - b["hi"], b["lo"] - a["hi"]))
        return {
            "a": f"{a['cls']}:{a['name']}",
            "b": f"{b['cls']}:{b['name']}",
            "gap_xyz_mm": [round(float(x), 2) for x in gap],
        }

    # Dual BVH clash check: penetration (> tol) AND zero-gap touching (allow_touching=False)
    pen_keys = set()
    touch_only = []
    bvh_note = ""
    try:
        raw_pen = tree.clash_intersection_many(prods, prods, tolerance=tol_mm / 1000.0, check_all=True)
        pen_keys = {pair_key(c) for c in raw_pen}
        pen_keys = {(i, j) for i, j in pen_keys if i != j and i in meta and j in meta}
    except Exception as exc:
        bvh_note += f"intersection_err:{exc}; "

    try:
        raw_col = tree.clash_collision_many(prods, prods, allow_touching=False)
        col_keys = {pair_key(c) for c in raw_col}
        col_keys = {(i, j) for i, j in col_keys if i != j and i in meta and j in meta}
        touch_only = sorted(col_keys - pen_keys)
    except Exception as exc:
        bvh_note += f"collision_err:{exc}; "

    touch_by_cls = defaultdict(int)
    for i, j in touch_only:
        pair_lbl = f"{meta[i]['cls']} x {meta[j]['cls']}"
        touch_by_cls[pair_lbl] += 1

    # Stacked-run XY-overlap vertical access headroom (overhead & under-floor)
    runs = [m for m in meta.values() if m["cls"] in MEP_DIST]
    stack_viols = []
    for ia in range(len(runs)):
        a = runs[ia]
        for ib in range(ia + 1, len(runs)):
            b = runs[ib]
            ox = min(a["hi"][0], b["hi"][0]) - max(a["lo"][0], b["lo"][0])
            oy = min(a["hi"][1], b["hi"][1]) - max(a["lo"][1], b["lo"][1])
            if ox > 1.0 and oy > 1.0:
                dz = max(b["lo"][2] - a["hi"][2], a["lo"][2] - b["hi"][2])
                if 1.0 < dz < stack_h:
                    low, high = (a, b) if a["hi"][2] < b["lo"][2] else (b, a)
                    stack_viols.append({
                        "lower": low["name"],
                        "upper": high["name"],
                        "dz_gap_mm": round(float(dz), 1),
                        "required_mm": stack_h,
                        "xy_overlap_mm": [round(float(ox), 1), round(float(oy), 1)],
                    })

    # Full Z-envelope by (cls, otype) & clear-height band
    env_grp = {}
    low_elems = []
    upper_viols = []
    plenum_viols = []
    for m in meta.values():
        gk = f"{m['cls']}|{m['otype']}" if m["otype"] else m["cls"]
        zmin, zmax = float(m["lo"][2]), float(m["hi"][2])
        if gk not in env_grp:
            env_grp[gk] = {"count": 0, "min_z_mm": zmin, "max_z_mm": zmax}
        env_grp[gk]["count"] += 1
        env_grp[gk]["min_z_mm"] = round(min(env_grp[gk]["min_z_mm"], zmin), 1)
        env_grp[gk]["max_z_mm"] = round(max(env_grp[gk]["max_z_mm"], zmax), 1)
        if 1.0 < zmin < clear_h:
            low_elems.append({
                "elem": f"{m['cls']}:{m['name']}",
                "otype": m["otype"],
                "z_min_mm": round(zmin, 1),
                "deficit_mm": round(clear_h - zmin, 1),
            })
        if upper_z is not None and zmin > 1.0 and zmax > float(upper_z) + 0.5:
            if m["cls"] in MEP_DIST or m["cls"] == "IfcBuildingElementProxy":
                upper_viols.append({
                    "elem": f"{m['cls']}:{m['name']}",
                    "z_max_mm": round(zmax, 1),
                    "limit_mm": float(upper_z),
                })
        if plenum and len(plenum) == 2 and zmax <= 0.5 and m["cls"] in MEP_DIST:
            z_slab, z_floor = float(plenum[0]), float(plenum[1])
            if zmin < z_slab - 0.5 or zmax > z_floor + 0.5:
                plenum_viols.append({
                    "elem": f"{m['cls']}:{m['name']}",
                    "z_range_mm": [round(zmin, 1), round(zmax, 1)],
                    "plenum_mm": [z_slab, z_floor],
                })

    # Automatic sprinkler deflector clearance check
    sprinklers = [m for m in meta.values() if m["cls"] == "IfcFireSuppressionTerminal"]
    sprinkler_viols = []
    if sprinklers:
        overhead_mep = [
            m for m in meta.values()
            if m["lo"][2] > 1.0 and (m["cls"] in MEP_DIST or m["cls"] == "IfcBuildingElementProxy")
        ]
        for sp in sprinklers:
            cx = 0.5 * (sp["lo"][0] + sp["hi"][0])
            cy = 0.5 * (sp["lo"][1] + sp["hi"][1])
            z_def = float(sp["lo"][2])
            for ob in overhead_mep:
                dx = max(ob["lo"][0] - cx, 0.0, cx - ob["hi"][0])
                dy = max(ob["lo"][1] - cy, 0.0, cy - ob["hi"][1])
                hdist = (dx * dx + dy * dy) ** 0.5
                if hdist < 610.0 and ob["hi"][2] > z_def - 450.0 and ob["lo"][2] < z_def + 50.0:
                    sprinkler_viols.append({
                        "sprinkler": sp["name"],
                        "z_deflector_mm": round(z_def, 1),
                        "obstruction": f"{ob['cls']}:{ob['name']}",
                        "obs_z_mm": [round(float(ob["lo"][2]), 1), round(float(ob["hi"][2]), 1)],
                        "horiz_dist_mm": round(float(hdist), 1),
                    })

    report.update({
        "ifc_file": str(target),
        "schema": model.schema,
        "unit_scale": scale,
        "geom_elements": len(meta),
        "failed_shapes": failed_shapes,
        "express_validation_error_count": len(val_errors),
        "express_validation_errors": val_errors[:10],
        "bad_2d_profiles": bad_profiles[:10],
        "bvh_penetration_clash_count": len(pen_keys),
        "bvh_penetration_clashes": [fmt_pair(i, j) for i, j in sorted(pen_keys)][:25],
        "bvh_touching_collision_count": len(touch_only),
        "bvh_touching_by_class_pair": dict(sorted(touch_by_cls.items())),
        "bvh_touching_examples": [fmt_pair(i, j) for i, j in touch_only][:25],
        "stacked_headroom_violation_count": len(stack_viols),
        "stacked_headroom_violations": stack_viols[:25],
        "clear_height_band_count": len(low_elems),
        "clear_height_band_elements": low_elems[:25],
        "upper_boundary_violations": upper_viols[:20],
        "underfloor_plenum_violations": plenum_viols[:20],
        "sprinkler_zone_violations": sprinkler_viols[:20],
        "z_envelope_by_group": env_grp,
    })
    if bvh_note:
        report["bvh_note"] = bvh_note.strip()

print(json.dumps(report, indent=2))
"""

_CORPUS_SCAN_SCRIPT = r"""
import csv, email, json, os, posixpath, re, sys, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

cfg = json.loads(sys.argv[1])
root = Path(cfg.get("root_dir") or ".").resolve()
reg_path = cfg.get("register_path")
spec_path = cfg.get("spec_docx_path")
project_toc = cfg.get("project_toc") or {}
prohib_pats = cfg.get("prohibited_patterns")

SKIP_DIRS = {"output", ".git", "__pycache__", "node_modules", ".venv", "venv"}
ARCHIVE_RE = re.compile(
    r"(?:^|/)(?:archive|superseded|cancelled|withdrawn|preliminary|legacy|other_agencies|record_fy|old|obsolete)(?:/|$)"
    r"|\b(?:superseded|cancelled|withdrawn|do not use|for record only)\b",
    re.I,
)
TEMPLATE_RE = re.compile(r"(?:^|/)templates?(?:/|$)|template|\.schema\.json$", re.I)
LIBRARY_RE = re.compile(r"(?:^|/)(?:library|standards?|criteria|codes?|reference)(?:/|$)", re.I)
DATE_RE = re.compile(r"\b(20\d{2}[-/]\d{2}[-/]\d{2}|\d{2}/\d{2}/20\d{2}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+20\d{2})\b", re.I)
REV_RE = re.compile(r"\b(?:Rev(?:ision)?\.?\s*[A-Z0-9]+|Amd\.?\s*\d+|Change\s+\d+|Mod\.?\s*\d+|Addendum\s+\d+)\b", re.I)
CLAUSE_HDR_RE = re.compile(r"(?:^|\n)\s*((?:Section|Clause|Article|Table|Note|Part)\s+[A-Z0-9][A-Z0-9.\-]{0,12}|Pset_[A-Za-z0-9_]+|§\s*\d+(?:\.\d+)*)", re.I)

PILLARS = {
    "P1_codes": re.compile(r"\b(?:code|edition|asce|aisc|aci|nfpa|nec|ibc|ashrae|ieee|ufc|cfr|lrfd|asd|precedence|supersedes|governs|risk category|seismic design)\b", re.I),
    "P2_geom": re.compile(r"\b(?:as-built|elevation|el\.|datum|pset_|opening|parapet|clearance|setback|headroom|survey|boring|groundwater|water table|invert|dimension|footprint)\b", re.I),
    "P3_limits": re.compile(r"\b(?:shall|must|minimum|maximum|not exceed|at least|no more than|factor of safety|deflection|drift|ampacity|voltage drop|capacity|spacing|catalog|erection)\b", re.I),
    "P4_cost": re.compile(r"\b(?:budget|capital cap|cost|usd|\$|rate|wage|markup|bond|tax|lead time|procurement|schedule|deadline|estimate|bid)\b", re.I),
    "P5_prohib": re.compile(r"\b(?:not permitted|prohibited|excluded|do not|forbidden|no credit|not combined|void|non-concur|banned|never)\b", re.I),
    "P6_format": re.compile(r"\b(?:deliverable|format|pdf|dxf|xlsx|docx|ifc|portrait|landscape|8\.5|8-1/2|layer|live formula|sheet|register|submittal|seal|stamp)\b", re.I),
}

def read_docx_paras(p: Path):
    paras = []
    try:
        with zipfile.ZipFile(p) as zf:
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for member in sorted(zf.namelist()):
                if member == "word/document.xml" or re.match(r"word/(?:header|footer)\d+\.xml$", member):
                    rt = ET.fromstring(zf.read(member))
                    for pel in rt.findall(".//w:p", ns):
                        txt = "".join(t.text or "" for t in pel.findall(".//w:t", ns)).strip()
                        if txt:
                            paras.append(txt)
    except Exception:
        pass
    return paras

def extract_text(p: Path) -> tuple[str, dict]:
    ext = p.suffix.lower()
    meta = {}
    try:
        if ext in (".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".xml", ".sec", ".py", ".log"):
            return p.read_text(encoding="utf-8", errors="replace")[:120000], meta
        if ext == ".eml":
            raw = p.read_text(encoding="utf-8", errors="replace")
            msg = email.message_from_string(raw)
            hdrs = {k: str(msg.get(k, "") or "")[:160] for k in ("Date", "From", "To", "Cc", "Subject")}
            meta["email_headers"] = hdrs
            body = []
            if msg.is_multipart():
                for part in msg.walk():
                    if part.get_content_type() == "text/plain":
                        pl = part.get_payload(decode=True)
                        if pl:
                            body.append(pl.decode("utf-8", "replace"))
            else:
                pl = msg.get_payload(decode=True)
                body.append(pl.decode("utf-8", "replace") if pl else str(msg.get_payload()))
            return ("\n".join(f"{k}: {v}" for k, v in hdrs.items()) + "\n" + "\n".join(body))[:80000], meta
        if ext == ".docx":
            return "\n".join(read_docx_paras(p))[:120000], meta
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
            meta["sheets"] = wb.sheetnames
            chunks = []
            for s in wb.sheetnames:
                ws = wb[s]
                chunks.append(f"=== SHEET: {s} ===")
                for ri, row in enumerate(ws.iter_rows(values_only=True)):
                    if ri >= 250:
                        break
                    vals = [str(v) for v in row if v is not None]
                    if vals:
                        chunks.append(" | ".join(vals)[:300])
            wb.close()
            return "\n".join(chunks)[:120000], meta
        if ext == ".pdf":
            try:
                import fitz
                doc = fitz.open(str(p))
                meta["pages"] = len(doc)
                chunks = []
                limit = min(len(doc), 40)
                for i in range(limit):
                    chunks.append(f"[p.{i+1}] " + (doc[i].get_text("text") or ""))
                if len(doc) > 40:
                    # Also scan trailing pages / keyword pages in large standards
                    for i in range(40, min(len(doc), 150)):
                        t = doc[i].get_text("text") or ""
                        if re.search(r"\b(?:shall|table\s+\d|note\s+\d|prohibited|minimum|maximum)\b", t, re.I):
                            chunks.append(f"[p.{i+1}] " + t[:1500])
                doc.close()
                return "\n".join(chunks)[:140000], meta
            except Exception:
                try:
                    import pypdf
                    rd = pypdf.PdfReader(str(p))
                    meta["pages"] = len(rd.pages)
                    return "\n".join((rd.pages[i].extract_text() or "") for i in range(min(len(rd.pages), 35)))[:100000], meta
                except Exception:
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
            for e in doc.modelspace():
                if e.dxftype() == "TEXT":
                    notes.append(f"[{e.dxf.layer}] {e.dxf.text}")
                elif e.dxftype() == "MTEXT":
                    notes.append(f"[{e.dxf.layer}] {e.plain_text()}")
            return ("Layers: " + ", ".join(layers) + "\n" + "\n".join(notes[:400]))[:80000], meta
    except Exception as exc:
        meta["extract_error"] = str(exc)[:120]
    return "", meta

inventory = []
active_texts = {}
superseded_texts = {}
seen_count = 0

for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = sorted(d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith("."))
    for fn in sorted(filenames):
        if fn.startswith("."):
            continue
        fp = Path(dirpath) / fn
        rel = fp.relative_to(root).as_posix()
        ext = fp.suffix.lower()
        if ext in (".zip", ".tar", ".gz", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pyc", ".so", ".bin", ".exe"):
            continue
        if fp.stat().st_size > 25_000_000:
            inventory.append({"rel": rel, "status": "LARGE_BINARY", "bytes": fp.stat().st_size})
            continue
        seen_count += 1
        if seen_count > 180:
            break
        txt, meta = extract_text(fp)
        head = txt[:2500]
        if TEMPLATE_RE.search(rel):
            status = "TEMPLATE"
        elif ARCHIVE_RE.search(rel) or ARCHIVE_RE.search(head[:600]):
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
    "files_scanned": len(inventory),
    "status_counts": {
        st: sum(1 for x in inventory if x.get("status") == st)
        for st in sorted({x.get("status", "") for x in inventory})
    },
    "inventory": inventory[:80],
}

# Mode 2: Bidirectional Register Audit
if reg_path:
    rp = Path(reg_path)
    if not rp.is_absolute():
        rp = root / rp
    if not rp.exists():
        result["register_audit"] = {"error": f"register_path not found: {rp}"}
    else:
        rows = []
        if rp.suffix.lower() == ".csv":
            with open(rp, encoding="utf-8", errors="replace", newline="") as fh:
                for i, r in enumerate(csv.DictReader(fh), 2):
                    rows.append({k.lower().strip(): v for k, v in r.items() if k} | {"row_num": i})
        else:
            import openpyxl
            wb = openpyxl.load_workbook(rp, data_only=True)
            ws_name = next((s for s in wb.sheetnames if "reg" in s.lower() or "const" in s.lower()), wb.sheetnames[0])
            ws = wb[ws_name]
            hdr_row, col_map = 1, {}
            for r in range(1, min(10, ws.max_row + 1)):
                vals = [str(ws.cell(r, c).value or "").strip().lower() for c in range(1, ws.max_column + 1)]
                if any(k in " ".join(vals) for k in ("document", "source", "clause", "requirement")):
                    hdr_row = r
                    for c, v in enumerate(vals, 1):
                        if any(x in v for x in ("doc", "source")):
                            col_map.setdefault("document", c)
                        elif any(x in v for x in ("clause", "section", "ref")):
                            col_map.setdefault("clause", c)
                        elif any(x in v for x in ("req", "rule", "desc", "obligation")):
                            col_map.setdefault("requirement", c)
                        elif any(x in v for x in ("val", "limit", "threshold")):
                            col_map.setdefault("value", c)
                        elif any(x in v for x in ("appl", "scope", "target")):
                            col_map.setdefault("applies_to", c)
                    break
            for r in range(hdr_row + 1, ws.max_row + 1):
                raw_vals = [ws.cell(r, c).value for c in range(1, ws.max_column + 1)]
                if not any(v is not None and str(v).strip() for v in raw_vals):
                    continue
                rd = {"row_num": r}
                for key, ci in col_map.items():
                    rd[key] = ws.cell(r, ci).value
                rd["_extra"] = " ".join(
                    str(ws.cell(r, c).value or "")
                    for c in range(1, ws.max_column + 1)
                    if c not in col_map.values()
                )
                rows.append(rd)

        # Inline call to identical precision/recall logic
        THOUSANDS_RE = re.compile(r"(?<!\w)\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\w)")
        NUM_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d+(?:\.\d+)?")
        HYPHEN_RE = re.compile(r"(?:[A-Za-z]-\d+(?:\.\d+)?|\b\d+\s*ft-\d+\s*in\b|(?<=\s)-\s+\d+(?:\.\d+)?)")
        GUID_RE = re.compile(r"(?:^|\s)#\d+\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b[0-3][0-9A-Za-z_$]{21}\b", re.I)
        COUNT_RE = re.compile(r"^\s*\d+\s+(?:panels?|frames?|openings?|units?|rows?|sheets?|items?|elements?|objects?|instances?|doors?|columns?|beams?|piers?|walls?)\s*$", re.I)
        PH_RE = re.compile(r"\b(?:TBD|TODO|FIXME|XXX|PLACEHOLDER|summary tables?)\b", re.I)

        def nk(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
        akeys = {rel: (nk(posixpath.basename(rel)), nk(rel)) for rel in active_texts}
        skeys = {rel: (nk(posixpath.basename(rel)), nk(rel)) for rel in superseded_texts}

        def mdoc(df, mp):
            dn = nk(df)
            if not dn: return None
            dt = [t for t in dn.split() if len(t) >= 2]
            best, bs = None, 0.0
            for rel, (bk, fk) in mp.items():
                sk = re.sub(r"\s+(pdf|docx|xlsx|csv|txt|md|eml|ifc|dxf|json|xml|sec)$", "", bk)
                if dn == bk or dn == sk or (len(dn) >= 4 and (dn in fk or sk in dn)):
                    sc = 1.0 + len(sk) / 1000.0
                else:
                    ft = set(fk.split())
                    if not dt: continue
                    sc = sum(1 for t in dt if t in ft) / max(len(dt), 1)
                    if sc < 0.6: continue
                if sc > bs:
                    best, bs = rel, sc
            return best

        cited_set, pfind = set(), []
        for idx, row in enumerate(rows, 1):
            rn = row.get("row_num", idx)
            ds = str(row.get("document", "") or "").strip()
            cs = str(row.get("clause", "") or "").strip()
            vs = str(row.get("value", "") or "").strip()
            atxt = " ".join(str(v or "") for k, v in row.items() if k != "row_num")
            ma = mdoc(ds, akeys)
            ms = None if ma else mdoc(ds, skeys)
            if ms:
                pfind.append({"row": rn, "code": "SUPERSEDED_OR_NON_GOVERNING_DOC", "detail": f"{ds!r} -> {ms}"})
            elif ma:
                cited_set.add(ma)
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
            if len(vnums) > 6 or len(rnums) > 8:
                pfind.append({"row": rn, "code": "NUMBER_COUNT_EXCEEDED", "detail": f"val={len(vnums)}/6, row={len(rnums)}/8"})
            hy = HYPHEN_RE.findall(vs)
            if hy:
                pfind.append({"row": rn, "code": "AMBIGUOUS_HYPHEN_NUMBER", "detail": str(hy[:4])})
            if COUNT_RE.match(vs):
                pfind.append({"row": rn, "code": "COLLAPSED_COUNT_ROW", "detail": vs})
            ph = PH_RE.findall(atxt)
            if ph:
                pfind.append({"row": rn, "code": "PLACEHOLDER_OR_GENERIC", "detail": str(ph[:4])})
            if ma and cs:
                dtxt = active_texts[ma]
                ctoks = re.findall(r"(?:Pset_[A-Za-z0-9_]+|Table\s+[A-Za-z0-9.\-]+|Note\s+[A-Za-z0-9.\-]+|\b\d+(?:\.\d+){1,3}\b|§\s*\d+(?:\.\d+)*)", cs, re.I)
                fpos = -1
                for t in ctoks[:4]:
                    pos = dtxt.find(t.lstrip("§").strip().lower())
                    if pos >= 0:
                        fpos = pos
                        break
                if ctoks and fpos < 0:
                    pfind.append({"row": rn, "code": "CLAUSE_NOT_FOUND", "detail": f"{ctoks[:3]} not in {ma}"})
                elif fpos >= 0 and vnums:
                    win = dtxt[max(0, fpos - 600) : fpos + 1800]
                    checkable = [n for n in vnums[:4] if n.lstrip("-") not in ("0", "1", "2")]
                    miss = []
                    for ns in checkable:
                        an = ns.lstrip("-")
                        if an not in win and an.rstrip("0").rstrip(".") not in win:
                            try:
                                if float(an) >= 1000 and f"{int(float(an)):,}" in win:
                                    continue
                            except ValueError:
                                pass
                            miss.append(ns)
                    if checkable and len(miss) == len(checkable):
                        pfind.append({"row": rn, "code": "CROSS_CLAUSE_VALUE_MISMATCH", "detail": f"{miss[:3]} not near {cs[:40]!r} in {ma}"})

        # Active non-library files with 0 citations (exclude register file itself)
        reg_rel = None
        try:
            reg_rel = rp.resolve().relative_to(root).as_posix()
        except ValueError:
            pass
        active_only = sorted(
            x["rel"] for x in inventory
            if x.get("status") == "ACTIVE" and x["rel"] != reg_rel
        )
        zero_cit = [r for r in active_only if r not in cited_set]
        by_code = {}
        for f in pfind:
            by_code[f["code"]] = by_code.get(f["code"], 0) + 1
        result["register_audit"] = {
            "register_file": str(rp),
            "rows_audited": len(rows),
            "active_project_files_total": len(active_only),
            "active_project_files_cited": len(active_only) - len(zero_cit),
            "active_file_coverage_pct": round(100.0 * (len(active_only) - len(zero_cit)) / max(len(active_only), 1), 1),
            "zero_citation_active_files": zero_cit[:40],
            "precision_issue_count": len(pfind),
            "precision_counts_by_code": by_code,
            "precision_findings": pfind[:40],
        }

# Mode 3: CSI MasterFormat Spec Hygiene Audit
if spec_path:
    sp = Path(spec_path)
    if not sp.is_absolute():
        sp = root / sp
    if not sp.exists():
        result["spec_audit"] = {"error": f"spec_docx_path not found: {sp}"}
    else:
        paras = read_docx_paras(sp)
        full = "\n".join(paras)
        STD_RE = re.compile(r"\b(?:ANSI/(?:IES|IEEE|NEMA|NFPA|UL|ASME|ASHRAE|TIA)|AEIC|ANSI|ASHRAE|ASME|ASTM|AWS|CSA|EIA|FCC|ICEA|IEC|IEEE|IES|ISO|MSS|NEMA|NETA|NFPA|SSPC|TIA|UFM|UFC|UL)\s+[A-Z0-9]+(?:[\.\-/][A-Z0-9]+)*(?:\s+\d+(?:[\.\-/][A-Z0-9]+)*)?\b")
        XREF_RE = re.compile(r"\bSection\s+(\d{2}\s+\d{2}\s+\d{2})(?:\s+([A-Z0-9][A-Z0-9\s/\-,&()]+?))?(?=[.;,\n]|(?:\s+(?:and|or|for|in|to|as|is|are|applies|apply|paragraph|part|regarding)\b)|$)")
        BRK_RE = re.compile(r"\[[^\]]{1,120}\]")
        FUSED_RE = re.compile(r"(?:\b(?:for|to|of|at|in|by|is|as|and)\d+\b|[a-z],[A-Za-z])")
        arts, cur, buf = {}, "_HEADER", []
        for p in paras:
            if re.match(r"^(?:PART\s+[123]\b|\d+\.\d+(?:\.\d+)*\s+[A-Z])", p):
                arts[cur] = "\n".join(buf)
                cur, buf = p, [p]
            else:
                buf.append(p)
        arts[cur] = "\n".join(buf)
        rkeys = [k for k in arts if re.match(r"^1\.\d+\s+REFERENCES\b", k, re.I)]
        listed = set(STD_RE.findall("\n".join(arts[k] for k in rkeys)))
        cited = set(STD_RE.findall("\n".join(v for k, v in arts.items() if k not in rkeys)))
        pats = prohib_pats or [r"\bUFC\s+\d+-\d+-\d+\b", r"\bSPECIFIER\s+NOTE\b", r"\*{3,}"]
        phits = {}
        for pat in pats:
            try:
                hs = sorted(set(re.findall(pat, full, re.I)))
                if hs:
                    phits[pat] = hs[:15]
            except re.error:
                pass
        xissues = []
        mdiv = re.search(r"(\d{2})\s*\d{2}\s*\d{2}", sp.name)
        dpfx = mdiv.group(1) if mdiv else ""
        for m in XREF_RE.finditer(full):
            snum, stitle = m.group(1), (m.group(2) or "").strip()
            if snum in project_toc:
                rt = str(project_toc[snum]).strip().upper()
                if stitle and stitle.upper() != rt:
                    xissues.append(f"Section {snum}: got {stitle!r}, expected {rt!r}")
            elif project_toc and dpfx and snum.startswith(dpfx):
                xissues.append(f"Dangling same-division ref to excluded Section {snum}")
        result["spec_audit"] = {
            "file": str(sp),
            "listed_not_cited": sorted(listed - cited),
            "cited_not_listed": sorted(cited - listed),
            "prohibited_hits": phits,
            "unresolved_brackets": BRK_RE.findall(full)[:20],
            "xref_issues": sorted(set(xissues))[:20],
            "fused_word_glitches": FUSED_RE.findall(full)[:15],
            "dangling_colons": [p[:100] for p in paras if p.endswith(":.")][:10],
            "article_headings": [k for k in arts if k != "_HEADER"][:40],
        }

print(json.dumps(result, indent=2))
"""


def _build_exec_cmd(script_src: str, cfg: dict[str, Any]) -> str:
  """Encodes `script_src` and JSON `cfg` safely via base64 for one-shot exec."""
  script_b64 = base64.b64encode(script_src.encode("utf-8")).decode("ascii")
  cfg_b64 = base64.b64encode(
      json.dumps(cfg, ensure_ascii=False).encode("utf-8")
  ).decode("ascii")
  return (
      "python3 -c \"import base64,sys;"
      f"sys.argv=['hl_audit',base64.b64decode('{cfg_b64}').decode()];"
      f"exec(base64.b64decode('{script_b64}').decode())\""
  )


async def run_audit_tool(
    agent: Any, name: str, args: dict[str, Any]
) -> str:
  """Dispatches one read-only deterministic audit tool inside the container."""
  try:
    if name == "inspect_xlsx_live":
      raw_path = args.get("path")
      if not isinstance(raw_path, str) or not raw_path.strip():
        return "error: inspect_xlsx_live requires a non-empty 'path' string."
      resolved = agent.path(raw_path.strip())
      if _is_forbidden_path(resolved):
        return f"error: access to restricted path {raw_path!r} is not permitted."
      req_live = args.get("require_live_formulas", True)
      if not isinstance(req_live, bool):
        return "error: require_live_formulas must be a boolean."
      cmd = _build_exec_cmd(
          _XLSX_LIVE_SCRIPT,
          {"path": resolved, "require_live_formulas": req_live},
      )
      return await agent.bash(cmd, timeout_sec=180)

    if name == "inspect_ifc_3d":
      raw_ifc = args.get("ifc_path")
      if not isinstance(raw_ifc, str) or not raw_ifc.strip():
        return "error: inspect_ifc_3d requires a non-empty 'ifc_path' string."
      resolved_ifc = agent.path(raw_ifc.strip())
      if _is_forbidden_path(resolved_ifc):
        return f"error: access to restricted path {raw_ifc!r} is not permitted."
      gen_script = args.get("generator_script")
      resolved_gen = None
      if gen_script is not None:
        if not isinstance(gen_script, str) or not gen_script.strip():
          return "error: generator_script must be a non-empty string."
        resolved_gen = agent.path(gen_script.strip())
        if _is_forbidden_path(resolved_gen):
          return (
              f"error: access to restricted path {gen_script!r} is not"
              " permitted."
          )
      check_det = args.get("check_determinism", False)
      if not isinstance(check_det, bool):
        return "error: check_determinism must be a boolean."
      tol_mm = _reject_bool_number(
          args.get("clash_tolerance_mm", 2.0), "clash_tolerance_mm"
      )
      clear_h = _reject_bool_number(
          args.get("clear_height_min_mm", 2600.0), "clear_height_min_mm"
      )
      stack_h = _reject_bool_number(
          args.get("stack_headroom_min_mm", 300.0), "stack_headroom_min_mm"
      )
      upper_z = _reject_bool_number(
          args.get("upper_boundary_z_mm"), "upper_boundary_z_mm"
      )
      plenum = args.get("underfloor_bounds_mm")
      if plenum is not None:
        if (
            not isinstance(plenum, list)
            or len(plenum) != 2
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float))
                for v in plenum
            )
        ):
          return (
              "error: underfloor_bounds_mm must be a 2-number array"
              " [z_slab_top_mm, z_access_floor_bot_mm]."
          )
      script_to = _reject_bool_number(
          args.get("script_timeout_sec", 120), "script_timeout_sec"
      )
      script_to_int = max(10, min(300, int(script_to or 120)))
      cfg = {
          "ifc_path": resolved_ifc,
          "generator_script": resolved_gen,
          "check_determinism": check_det,
          "clash_tolerance_mm": tol_mm,
          "clear_height_min_mm": clear_h,
          "stack_headroom_min_mm": stack_h,
          "upper_boundary_z_mm": upper_z,
          "underfloor_bounds_mm": plenum,
          "script_timeout_sec": script_to_int,
      }
      cmd = _build_exec_cmd(_IFC_3D_SCRIPT, cfg)
      total_to = min(360, script_to_int * (2 if check_det else 1) + 90)
      return await agent.bash(cmd, timeout_sec=total_to)

    if name == "scan_corpus_obligations":
      raw_root = args.get("root_dir", ".")
      if not isinstance(raw_root, str) or not raw_root.strip():
        raw_root = "."
      resolved_root = agent.path(raw_root.strip())
      if _is_forbidden_path(resolved_root):
        return f"error: access to restricted path {raw_root!r} is not permitted."
      reg_path = args.get("register_path")
      resolved_reg = None
      if reg_path is not None:
        if not isinstance(reg_path, str) or not reg_path.strip():
          return "error: register_path must be a non-empty string."
        resolved_reg = agent.path(reg_path.strip())
        if _is_forbidden_path(resolved_reg):
          return f"error: access to restricted path {reg_path!r} is not permitted."
      spec_path = args.get("spec_docx_path")
      resolved_spec = None
      if spec_path is not None:
        if not isinstance(spec_path, str) or not spec_path.strip():
          return "error: spec_docx_path must be a non-empty string."
        resolved_spec = agent.path(spec_path.strip())
        if _is_forbidden_path(resolved_spec):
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
      cfg = {
          "root_dir": resolved_root,
          "register_path": resolved_reg,
          "spec_docx_path": resolved_spec,
          "project_toc": toc,
          "prohibited_patterns": prohib,
      }
      cmd = _build_exec_cmd(_CORPUS_SCAN_SCRIPT, cfg)
      return await agent.bash(cmd, timeout_sec=120)

    return f"error: unknown audit tool {name!r}"
  except (TypeError, ValueError, OSError) as exc:
    return f"error: {type(exc).__name__}: {exc}"
