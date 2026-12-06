# Copyright 2026 Contributors
# SPDX-License-Identifier: Apache-2.0

"""Local offline knowledge loader for the Huy Long PLE engineering harness.

Loads Markdown (`.md`) reference guides bundled under the relative `knowledge/`
directory alongside this module (`/opt/harness/src/knowledge` inside the PLE
Docker bundle). Runs purely locally with zero network access, zero external
dependencies, and strict path-traversal protection.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re

KNOWLEDGE_DIR = pathlib.Path(__file__).resolve().parent / "knowledge"
DEFAULT_MAX_CHARS = 20000
DEFAULT_MAX_RESULTS = 6
SNIPPET_CHARS = 320

_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_H1_RE = re.compile(r"^#\s+(.+?)\s*$")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)
_NORM_SEP_RE = re.compile(r"[-_\s]+")


@dataclasses.dataclass(frozen=True)
class _Section:
  """One Markdown section (preamble or level-2 heading block)."""

  heading: str
  content: str
  is_h2: bool


@dataclasses.dataclass(frozen=True)
class _DocMeta:
  """Parsed metadata and sections for a Markdown knowledge guide."""

  path: pathlib.Path
  title: str
  h2_headings: tuple[str, ...]
  sections: tuple[_Section, ...]
  size_bytes: int
  line_count: int
  raw_text: str


def _resolve_base(knowledge_dir: pathlib.Path | None) -> pathlib.Path:
  return KNOWLEDGE_DIR if knowledge_dir is None else pathlib.Path(knowledge_dir)


def _is_within_dir(path: pathlib.Path, base_resolved: pathlib.Path) -> bool:
  """Returns True iff `path` resolves to a regular file inside `base_resolved`."""
  try:
    resolved = path.resolve(strict=True)
  except OSError:
    return False
  return resolved.is_relative_to(base_resolved) and resolved.is_file()


def _is_unsafe_topic(topic: str) -> bool:
  """Returns True if `topic` attempts path traversal or an absolute/drive path."""
  if not topic or "\x00" in topic:
    return True
  if ".." in topic or "/" in topic or "\\" in topic or ":" in topic:
    return True
  if topic.startswith((".", "~")):
    return True
  if pathlib.Path(topic).is_absolute():
    return True
  return False


def _safe_md_files(base: pathlib.Path) -> list[pathlib.Path]:
  """Returns sorted `.md` files safely contained inside `base`."""
  if not base.exists() or not base.is_dir():
    return []
  try:
    base_resolved = base.resolve(strict=True)
    entries = sorted(base.iterdir(), key=lambda p: p.name)
  except OSError:
    return []
  files: list[pathlib.Path] = []
  for entry in entries:
    if entry.suffix.lower() != ".md":
      continue
    if _is_within_dir(entry, base_resolved):
      files.append(entry)
  return files


def _parse_markdown(
    text: str, fallback_title: str
) -> tuple[str, tuple[str, ...], tuple[_Section, ...]]:
  """Parses title, level-2 headings, and sections while ignoring code fences."""
  lines = text.splitlines()
  title = ""
  h2_headings: list[str] = []
  sections: list[_Section] = []

  in_fence = False
  fence_char = ""
  fence_len = 0

  current_heading = ""
  current_is_h2 = False
  current_lines: list[str] = []

  for line in lines:
    fence_match = _FENCE_RE.match(line)
    if fence_match:
      marker = fence_match.group(1)
      if not in_fence:
        in_fence = True
        fence_char = marker[0]
        fence_len = len(marker)
      elif marker[0] == fence_char and len(marker) >= fence_len:
        in_fence = False
        fence_char = ""
        fence_len = 0
      current_lines.append(line)
      continue

    if not in_fence:
      if not title:
        h1_match = _H1_RE.match(line)
        if h1_match:
          title = h1_match.group(1).strip()
      h2_match = _H2_RE.match(line)
      if h2_match:
        body = "\n".join(current_lines).strip()
        if body:
          sections.append(
              _Section(
                  heading=current_heading or title or fallback_title,
                  content=body,
                  is_h2=current_is_h2,
              )
          )
        current_heading = h2_match.group(1).strip()
        current_is_h2 = True
        h2_headings.append(current_heading)
        current_lines = [line]
        continue

    current_lines.append(line)

  tail = "\n".join(current_lines).strip()
  if tail:
    sections.append(
        _Section(
            heading=current_heading or title or fallback_title,
            content=tail,
            is_h2=current_is_h2,
        )
    )

  return title or fallback_title, tuple(h2_headings), tuple(sections)


def _load_doc(path: pathlib.Path) -> _DocMeta:
  """Reads and parses a single Markdown reference file."""
  raw_bytes = path.read_bytes()
  raw_text = raw_bytes.decode("utf-8-sig", errors="replace")
  line_count = len(raw_text.splitlines())
  title, h2_headings, sections = _parse_markdown(raw_text, path.stem)
  return _DocMeta(
      path=path,
      title=title,
      h2_headings=h2_headings,
      sections=sections,
      size_bytes=len(raw_bytes),
      line_count=line_count,
      raw_text=raw_text,
  )


def _tokenize(text: str) -> list[str]:
  """Extracts deduplicated lowercase search tokens preserving order."""
  seen: set[str] = set()
  tokens: list[str] = []
  for tok in _TOKEN_RE.findall(text.lower()):
    if tok not in seen:
      seen.add(tok)
      tokens.append(tok)
  return tokens


def _score_section(
    heading: str, content: str, raw_query: str, tokens: list[str]
) -> float:
  """Scores how well a section matches `raw_query` and its `tokens`."""
  if not tokens:
    return 0.0
  h_low = heading.lower()
  c_low = content.lower()
  q_low = raw_query.strip().lower()

  h_hits = sum(1 for t in tokens if t in h_low)
  c_hits = sum(1 for t in tokens if t in c_low)
  phrase_in_h = len(q_low) >= 3 and q_low in h_low
  phrase_in_c = len(q_low) >= 3 and q_low in c_low

  if h_hits == 0 and c_hits == 0 and not phrase_in_h and not phrase_in_c:
    return 0.0

  combined = f"{h_low}\n{c_low}"
  all_present = len(tokens) > 1 and all(t in combined for t in tokens)
  tf_sum = sum(min(c_low.count(t), 5) for t in tokens)

  score = (
      h_hits * 4.0
      + c_hits * 2.0
      + tf_sum * 0.25
      + (10.0 if phrase_in_h else 0.0)
      + (5.0 if phrase_in_c else 0.0)
      + (4.0 if all_present else 0.0)
  )
  return score


def _make_snippet(
    content: str, tokens: list[str], limit: int = SNIPPET_CHARS
) -> str:
  """Builds a compact snippet centered around the best-matching line."""
  lines = [ln.strip() for ln in content.splitlines() if ln.strip()]
  if not lines:
    return ""

  # Prefer body lines (index >= 1) if the first line is the `## ` heading.
  body_start = 1 if len(lines) > 1 and lines[0].startswith("#") else 0
  best_idx = body_start
  best_hits = -1
  for idx in range(body_start, len(lines)):
    low = lines[idx].lower()
    hits = sum(1 for t in tokens if t in low)
    if hits > best_hits:
      best_hits = hits
      best_idx = idx

  start = max(body_start, best_idx - 1)
  snippet_parts: list[str] = []
  total = 0
  for ln in lines[start:]:
    if snippet_parts and total + len(ln) + 1 > limit:
      break
    snippet_parts.append(ln)
    total += len(ln) + 1
    if total >= limit:
      break

  snippet = " | ".join(snippet_parts)
  if len(snippet) > limit:
    snippet = snippet[: max(1, limit - 3)].rstrip() + "..."
  return snippet


def _truncate(text: str, max_chars: int, note: str) -> str:
  """Truncates `text` cleanly to at most `max_chars` characters."""
  if len(text) <= max_chars:
    return text
  if max_chars <= len(note) + 16:
    return text[:max_chars]
  budget = max_chars - len(note)
  cut = text[:budget]
  nl = cut.rfind("\n")
  if nl >= int(budget * 0.85):
    cut = cut[:nl]
  return cut.rstrip() + note


def _normalize_label(text: str) -> str:
  return _NORM_SEP_RE.sub(" ", text.lower()).strip()


def _resolve_topic(
    topic: str, base: pathlib.Path
) -> tuple[pathlib.Path | None, str | None]:
  """Resolves `topic` to a safe `.md` path inside `base`, or an error string."""
  if not isinstance(topic, str):
    return None, "error: topic must be a non-empty string."
  cleaned = topic.strip()
  if _is_unsafe_topic(cleaned):
    return (
        None,
        f"error: invalid knowledge topic {topic!r} (path traversal, path"
        " separators, and absolute paths are not allowed). Use list_knowledge"
        " to see available reference files.",
    )

  if not base.exists() or not base.is_dir():
    return (
        None,
        "Knowledge base is currently empty (no knowledge/ directory found).",
    )

  base_resolved = base.resolve()
  for candidate_name in (cleaned, f"{cleaned}.md"):
    candidate = base / candidate_name
    if candidate.is_symlink() and not _is_within_dir(candidate, base_resolved):
      return (
          None,
          f"error: knowledge topic {topic!r} points outside the knowledge"
          " directory and is blocked.",
      )

  files = _safe_md_files(base)
  if not files:
    return (
        None,
        "Knowledge base is currently empty (no .md reference files found).",
    )

  needle = cleaned.lower()
  needle_stem = needle[:-3] if needle.endswith(".md") else needle

  # 1. Exact filename match
  for f in files:
    if f.name.lower() == needle:
      return f, None

  # 2. Exact stem match
  for f in files:
    if f.stem.lower() == needle_stem:
      return f, None

  # 3. Unique prefix match on filename or stem
  prefix_matches = [
      f
      for f in files
      if f.name.lower().startswith(needle)
      or f.stem.lower().startswith(needle_stem)
  ]
  if len(prefix_matches) == 1:
    return prefix_matches[0], None
  if len(prefix_matches) > 1:
    names = ", ".join(f.name for f in prefix_matches)
    return (
        None,
        f"error: topic {topic!r} is ambiguous and matches multiple files:"
        f" {names}. Specify a more exact filename.",
    )

  # 4. Unique keyword/substring match on filename, stem, or H1 title
  norm_needle = _normalize_label(needle_stem)
  needle_tokens = _tokenize(norm_needle)
  keyword_matches: list[pathlib.Path] = []
  for f in files:
    doc = _load_doc(f)
    haystack = _normalize_label(f"{f.stem} {doc.title}")
    if norm_needle and norm_needle in haystack:
      keyword_matches.append(f)
    elif needle_tokens and all(tok in haystack for tok in needle_tokens):
      keyword_matches.append(f)

  if len(keyword_matches) == 1:
    return keyword_matches[0], None
  if len(keyword_matches) > 1:
    names = ", ".join(f.name for f in keyword_matches)
    return (
        None,
        f"error: topic {topic!r} is ambiguous and matches multiple files:"
        f" {names}. Specify a more exact filename.",
    )

  available = ", ".join(f.name for f in files)
  return (
      None,
      f"error: no knowledge file matched {topic!r}. Available files:"
      f" {available}",
  )


def list_knowledge(*, knowledge_dir: pathlib.Path | None = None) -> str:
  """Lists bundled `.md` reference guides with titles, sections, and sizes.

  Args:
    knowledge_dir: Optional override directory (defaults to `KNOWLEDGE_DIR`).

  Returns:
    A formatted summary of all `.md` files in `KNOWLEDGE_DIR`, or a clear
    notice when the directory does not exist or contains no `.md` files.
  """
  base = _resolve_base(knowledge_dir)
  files = _safe_md_files(base)
  if not files:
    return (
        "Knowledge base is currently empty (no .md reference files found in"
        " knowledge/). Proceed using workspace specifications and container"
        " tools."
    )

  out_lines = [
      f"Available local engineering reference guides ({len(files)} file(s)):"
  ]
  for idx, path in enumerate(files, start=1):
    doc = _load_doc(path)
    out_lines.append(
        f"\n{idx}. {path.name} — {doc.title}"
        f" ({doc.size_bytes:,} bytes, {doc.line_count} lines)"
    )
    if doc.h2_headings:
      out_lines.append("   Sections:")
      for heading in doc.h2_headings:
        out_lines.append(f"   - {heading}")
    else:
      out_lines.append("   Sections: (no level-2 headings)")
  return "\n".join(out_lines)


def read_knowledge(
    topic: str,
    query: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    *,
    knowledge_dir: pathlib.Path | None = None,
) -> str:
  """Reads a local engineering reference guide, optionally filtered by `query`.

  Blocks all path traversal (`..`, `/`, `\\`, drive letters, absolute paths,
  and symlinks resolving outside `KNOWLEDGE_DIR`). Accepts an exact filename
  (`01_structural_engineering.md`), a stem (`01_structural_engineering`), or a
  unique prefix/keyword (`structural`, `05_units`).

  Args:
    topic: Reference filename, stem, prefix, or unique topic keyword.
    query: Optional keyword query to return only the highest-ranked matching
      `##` sections with concise headers.
    max_chars: Maximum character length of the returned text (default 20000).
    knowledge_dir: Optional override directory (defaults to `KNOWLEDGE_DIR`).

  Returns:
    The requested guide text or ranked matching sections, or a clear error
    string if the topic is invalid, ambiguous, or missing.
  """
  if isinstance(max_chars, bool):
    max_chars = DEFAULT_MAX_CHARS
  elif not isinstance(max_chars, int):
    try:
      max_chars = int(max_chars)
    except (TypeError, ValueError):
      max_chars = DEFAULT_MAX_CHARS
  max_chars = max(120, min(max_chars, 100_000))

  base = _resolve_base(knowledge_dir)
  path, err = _resolve_topic(topic, base)
  if err is not None or path is None:
    return err or "error: unable to resolve knowledge topic."

  doc = _load_doc(path)
  clean_query = query.strip() if isinstance(query, str) else ""

  if not clean_query:
    header = (
        f"[Knowledge: {doc.path.name} — {doc.title} |"
        f" {doc.size_bytes:,} bytes, {doc.line_count} lines]\n\n"
    )
    note = (
        f"\n\n[... truncated to {max_chars} chars; pass query='<keywords>' to"
        " read specific sections ...]"
    )
    return _truncate(header + doc.raw_text, max_chars, note)

  tokens = _tokenize(clean_query)
  scored: list[tuple[float, int, _Section]] = []
  for idx, sec in enumerate(doc.sections):
    score = _score_section(sec.heading, sec.content, clean_query, tokens)
    if score > 0:
      scored.append((score, idx, sec))

  if not scored:
    headings = (
        "\n".join(f"- {h}" for h in doc.h2_headings)
        if doc.h2_headings
        else "(no level-2 headings)"
    )
    return (
        f"[Knowledge: {doc.path.name} — {doc.title}]\n"
        f"No sections matched query {clean_query!r}.\n"
        f"Available sections:\n{headings}"
    )

  scored.sort(key=lambda item: (-item[0], item[1]))

  header = (
      f"[Knowledge: {doc.path.name} — {doc.title} | query={clean_query!r} |"
      f" matched {len(scored)}/{len(doc.sections)} section(s)]\n"
  )
  parts = [header]
  used = len(header)
  omitted = 0

  for rank, (score, _, sec) in enumerate(scored):
    block = f"\n--- [Match #{rank + 1} | score={score:.1f}] ---\n{sec.content}\n"
    if rank == 0:
      if used + len(block) > max_chars:
        note = "\n[... section truncated to max_chars ...]"
        return _truncate(header + block, max_chars, note)
      parts.append(block)
      used += len(block)
    else:
      if used + len(block) + 96 > max_chars:
        omitted = len(scored) - rank
        break
      parts.append(block)
      used += len(block)

  if omitted > 0:
    parts.append(
        f"\n[... {omitted} additional lower-ranked section(s) omitted to fit"
        f" max_chars={max_chars} ...]"
    )
  return "".join(parts)


def search_knowledge(
    query: str,
    max_results: int = DEFAULT_MAX_RESULTS,
    *,
    knowledge_dir: pathlib.Path | None = None,
) -> str:
  """Searches across all `.md` files in `KNOWLEDGE_DIR` for matching sections.

  Args:
    query: One or more search keywords.
    max_results: Maximum number of `(file, heading, snippet)` matches to return.
    knowledge_dir: Optional override directory (defaults to `KNOWLEDGE_DIR`).

  Returns:
    Formatted ranked list of matching files, headings, and snippets, or a clear
    message when the knowledge base is empty or nothing matches.
  """
  if not isinstance(query, str) or not query.strip():
    return "error: query must be a non-empty string."
  if isinstance(max_results, bool):
    max_results = DEFAULT_MAX_RESULTS
  elif not isinstance(max_results, int):
    try:
      max_results = int(max_results)
    except (TypeError, ValueError):
      max_results = DEFAULT_MAX_RESULTS
  max_results = max(1, min(max_results, 50))

  base = _resolve_base(knowledge_dir)
  files = _safe_md_files(base)
  if not files:
    return (
        "Knowledge base is currently empty (no .md reference files found in"
        " knowledge/). Proceed using workspace specifications and container"
        " tools."
    )

  clean_query = query.strip()
  tokens = _tokenize(clean_query)
  hits: list[tuple[float, str, int, _Section]] = []

  for path in files:
    doc = _load_doc(path)
    for idx, sec in enumerate(doc.sections):
      score = _score_section(sec.heading, sec.content, clean_query, tokens)
      if score > 0:
        hits.append((score, doc.path.name, idx, sec))

  if not hits:
    available = ", ".join(f.name for f in files)
    return (
        f"No knowledge sections matched {clean_query!r}. Available files:"
        f" {available}"
    )

  hits.sort(key=lambda item: (-item[0], item[1], item[2]))
  top = hits[:max_results]

  lines = [
      f"Knowledge search results for {clean_query!r}"
      f" (showing {len(top)} of {len(hits)} match(es)):"
  ]
  for rank, (score, filename, _, sec) in enumerate(top, start=1):
    snippet = _make_snippet(sec.content, tokens)
    lines.append(
        f"\n{rank}. {filename} > {sec.heading} (score={score:.1f})\n"
        f"   {snippet}"
    )
  lines.append(
      "\nUse read_knowledge(topic='<filename>', query='<keywords>') to read a"
      " full matching section."
  )
  return "\n".join(lines)
