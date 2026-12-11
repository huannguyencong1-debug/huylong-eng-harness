# Copyright 2026 Google LLC
# Modified 2026 by Contributors: added jittered Retry-After exponential backoff,
# mid-stream transport-error retry, native multimodal view_image tool with
# list-content safety across caching/compaction/Responses API, and EndpointCaps.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tool-calling harness for any OpenAI-compatible model endpoint.

Connects to `MODEL_BASE_URL` using `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through five built-in tools (`bash`, `read_file`,
`write_file`, `edit_file`, `view_image`) plus the task's own MCP tools, and
finishes when it provides a complete answer without calling a tool. That answer
becomes the final message. Calls go to the Chat Completions API, or to the
Responses API for OpenAI's GPT-6 models (`RESPONSES_MODELS`).

Optional environment variables: `MAX_OUTPUT_TOKENS` (default `32000`),
`COMPACT_AT_TOKENS` (default `150000`), and `REASONING_EFFORT` (default `max`
for Claude, GLM, GPT-6 and DeepSeek-V4, `high` for other models; note that
`serve.py` overrides per-phase effort via `RECON_EFFORT`, `ENGINEER_EFFORT`,
and `AUDIT_EFFORT`).
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
import email.utils
import io
import json
import math
import os
import posixpath
import random
import re
import sys
import time
import types
from typing import Any

import openai
import taskbridge

_transport_err_list: list[type[BaseException]] = [ConnectionError]
for _mod_name in ("httpx2", "httpx"):
  try:
    _mod = __import__(_mod_name)
    for _cls_name in ("HTTPError", "TransportError", "TimeoutException"):
      _cls = getattr(_mod, _cls_name, None)
      if isinstance(_cls, type) and issubclass(_cls, BaseException):
        if _cls not in _transport_err_list:
          _transport_err_list.append(_cls)
  except ImportError:
    pass
_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = tuple(_transport_err_list)

try:
  from PIL import Image as _PILImage  # type: ignore
  from PIL import ImageOps as _PILImageOps  # type: ignore
  _PILImage.MAX_IMAGE_PIXELS = 40_000_000
except ImportError:
  _PILImage = None
  _PILImageOps = None

try:
  import pypdfium2 as _pdfium  # type: ignore
except ImportError:
  _pdfium = None

MODEL_API = os.environ.get("MODEL_API", "")
MODEL = os.environ.get("MODEL_NAME", "")
# The model's highest reasoning level: max for Claude, GLM, GPT-6 and
# DeepSeek-V4, high for the others (Gemini refuses max). REASONING_EFFORT
# overrides it.
MAX_EFFORT_MODELS = ("claude", "glm", "gpt-6", "deepseek-v4")
EFFORT = os.environ.get("REASONING_EFFORT") or (
    "max" if any(m in MODEL.lower() for m in MAX_EFFORT_MODELS) else "high"
)
# OpenAI's GPT-6 models only support function tools combined with
# reasoning_effort on the Responses API. Google-sponsored models in PLE
# (`google-cloud/<id>`) use Chat Completions and must never flip to
# /v1/responses on unrelated error text.
RESPONSES_MODELS = ("gpt-6",)
CHAT_ONLY_PROVIDERS = ("google-cloud/",)
RESPONSES_ONLY = re.compile(
    r"/v1/responses|not supported.{0,80} in /v1/chat/completions"
)
# Claude reuses a cached prompt prefix only where a request marks one
# (marked()); other models cache on their own.
CACHE_MARK = "claude" in MODEL.lower()
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = 30_000
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
MCP_SERVER_START_TIMEOUT_SEC = 30.0
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = 12
FINISH_MARGIN_SEC = 180
RETRY_WAITS = (5, 15, 30, 60, 120)
RETRY_BASE_SEC = float(os.environ.get("RETRY_BASE_SEC", "5"))
RETRY_MAX_WAIT_SEC = float(os.environ.get("RETRY_MAX_WAIT_SEC", "180"))
RETRY_MAX_ATTEMPTS = int(os.environ.get("RETRY_MAX_ATTEMPTS", "12"))
MAX_REMEDY_ATTEMPTS = 8
IMAGE_TOKEN_ESTIMATE = 1600
MAX_VIEW_IMAGE_BYTES = 1_200_000
PNG_PREFERRED_MAX_BYTES = 750_000
MAX_IMAGE_PIXELS_CAP = 40_000_000
MAX_ACTIVE_IMAGES = 6
MAX_ACTIVE_IMAGE_B64_CHARS = 10_000_000
MAX_COMPACT_SUMMARY_CHARS = 4_000_000
COMPACT_SUMMARY_MAX_OUTPUT = 4096
KEEP_RECENT_IMAGES = 4
COMPACT_KEEP_RECENT_IMAGES = 2
IMAGE_DETAIL_UNSUPPORTED = re.compile(
    r"(?:image_url\.detail|['\"]detail['\"].{0,40}(?:unsupported|invalid|unknown|not allowed|extra))",
    re.I,
)
IMAGE_UNSUPPORTED = re.compile(
    r"multimodal.{0,30}not supported|does not support images?"
    r"|images? (?:are |is )?not supported|vision is not supported"
    r"|content must be a string|invalid content type.*image"
    r"|(?:image[_\s-]?url|input[_\s-]?image).{0,40}(?:not supported|unsupported|not allowed|invalid type)",
    re.I,
)
PAYLOAD_TOO_LARGE = re.compile(
    r"payload too large|request entity too large|request size.*exceed"
    r"|body too large|413\b",
    re.I,
)
# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# The context window and the prompt's share of it, as vLLM, OpenAI, Anthropic,
# Gemini and xAI word them in such an error.
WINDOW_RE = re.compile(
    r"maximum context length (?:is |of )?(\d+)"
    r"|context (?:window|length|size)(?: limit)?(?: is| of)? (\d+)"
    r"|tokens? > (\d+) maximum|maximum number of tokens allowed \((\d+)\)"
    r"|maximum prompt length is (\d+)",
    re.I,
)
PROMPT_RE = re.compile(
    r"(\d+) input tokens|(\d+) in the messages|prompt is too long: (\d+)"
    r"|input token count \((\d+)\)|request contains (\d+) tokens",
    re.I,
)
MIN_OUTPUT = 1024  # the fewest output tokens to ask for
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# tokens left free in the window, since tokenizers count a little differently
CONTEXT_MARGIN = 1024
# How endpoints word an error refusing a parameter or value outright, unlike one
# that names a smaller maximum.
UNSUPPORTED = re.compile(
    r"unsupported|unrecogni[sz]ed|unknown|not supported|does not support|not"
    r" (allowed|permitted)"
    r"|extra (inputs|fields)|unexpected",
    re.I,
)
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=1800,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file and edit_file. The container has no internet access.{mcp}

How to work:
- Read the whole task, then look at the files you were given before choosing an approach.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write it early, then \
improve it.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- Before you finish, open every deliverable again and check that it is complete and readable.
- You have about {minutes} minutes in total; the time left is shown after the results of your tools.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file) \
and the key results. That answer is graded together with your files."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it.
{catalog}"""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires, what you found in the files, every file you created or changed (with \
its path and state), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary.

  Args:
    name: Tool function name.
    description: Human-readable tool description.
    required: List of required parameter names.
    **properties: Parameter JSON Schema definitions keyed by parameter name.

  Returns:
    An OpenAI function-tool specification dictionary.
  """
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
    tool(
        "view_image",
        "Visually inspect an image file (PNG/JPEG/WEBP/GIF/TIFF/BMP) or render"
        " a PDF page from the task container as a native multimodal image."
        " Supports optional `crop` ([x0, y0, x1, y1] as 0..1 normalized"
        " fractions or pixel coords) to zoom into drawing title blocks,"
        " revision tables, section details, or legends. Read-only.",
        ["path"],
        path={
            "type": "string",
            "description": "Path to image or PDF file in the container.",
        },
        page={
            "type": "integer",
            "description": "1-based PDF page number (default 1 for PDFs).",
        },
        crop={
            "type": "array",
            "items": {"type": "number"},
            "description": (
                "Optional [x0, y0, x1, y1] crop region in normalized [0..1]"
                " fractions or pixel coordinates."
            ),
        },
        max_dim={
            "type": "integer",
            "description": (
                "Max output width/height in pixels (256..3072, default 1600)."
            ),
        },
        dpi={
            "type": "integer",
            "description": "PDF render DPI (72..350, default 150).",
        },
    ),
]
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters.

  Args:
    text: String to clip.
    limit: Maximum character length before truncation.

  Returns:
    The original string if within `limit`, or a middle-truncated string.
  """
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


def _assert_finite_json(obj: Any, _depth: int = 0) -> None:
  """Raises ValueError if any nested float is NaN/Inf or nesting is excessive."""
  if _depth > 64:
    raise ValueError("JSON arguments exceed maximum nesting depth")
  if isinstance(obj, float):
    if not math.isfinite(obj):
      raise ValueError(f"{obj} is not a finite JSON number")
  elif isinstance(obj, dict):
    for v in obj.values():
      _assert_finite_json(v, _depth + 1)
  elif isinstance(obj, list):
    for v in obj:
      _assert_finite_json(v, _depth + 1)


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string.

  Rewrites `call["arguments"]` as canonical strict JSON (`"{}"` when invalid)
  and returns the sanitized canonical object so history and dispatch match.
  """

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    _assert_finite_json(args)
    canon = (
        json.dumps(args, ensure_ascii=False, allow_nan=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    sanitized = json.loads(canon, parse_constant=reject)
    call["arguments"] = canon
    return sanitized
  except (ValueError, OverflowError, RecursionError) as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`.

  Args:
    name: Desired function name.
    taken: Collection or mapping of already-used function names.

  Returns:
    A unique function name of at most 64 characters.
  """
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def mcp_registration(
    qualified_name: str, taken: Any, tool: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
  """Keep the original name with the alias used for dispatch."""
  alias = unique_name(qualified_name, taken)
  return alias, {**tool, "_original_mcp_qualified_name": qualified_name}


def visible(text: str) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`.

  Args:
    text: Assistant response content string.

  Returns:
    The trimmed response text with inline `<think>` blocks removed.
  """
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`.

  The OpenAI SDK stores undeclared provider fields in `part.model_extra`.

  Args:
    part: Streamed Pydantic model object (delta, tool call, or function).
    known: Set of standard field names to exclude.

  Returns:
    Dictionary of extra fields not in `known` whose values are not `None`.
  """
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`.

  Merges dictionaries key-by-key, concatenates lists, and replaces scalars.
  Delegates `thinking_blocks` lists to `thinking_blocks()`.

  Args:
    old: Accumulated field value so far.
    new: Incoming delta field value.
    key: Field name being merged.

  Returns:
    The merged field value.
  """
  if key == "thinking_blocks" and isinstance(new, list):
    return thinking_blocks(old if isinstance(old, list) else [], new)
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new


def thinking_blocks(
    blocks: list[dict[str, Any]], new: list[Any]
) -> list[dict[str, Any]]:
  """Accumulates streamed Claude `thinking_blocks` deltas.

  Joins consecutive deltas into the current block until a `signature` closes it;
  redacted blocks (containing `data`) arrive whole and are kept separate.

  Args:
    blocks: Existing list of accumulated thinking blocks.
    new: New list of thinking block deltas from the stream chunk.

  Returns:
    Updated list of thinking block dictionaries.
  """
  out = [dict(b) for b in blocks]
  for b in new:
    if not isinstance(b, dict):
      continue
    last = out[-1] if out else None
    if (
        last is None
        or last.get("signature")
        or last.get("data")
        or b.get("data")
        or last.get("type") != b.get("type")
    ):
      out.append(dict(b))
      continue
    last["thinking"] = (last.get("thinking") or "") + (b.get("thinking") or "")
    if b.get("signature"):
      last["signature"] = b["signature"]
  return out


def signed(block: Any) -> bool:
  """Returns whether `block` has a `signature` or redacted `data` field.

  Args:
    block: Candidate thinking block dictionary.

  Returns:
    `True` if Claude will accept `block` in a subsequent turn, else `False`.
  """
  return isinstance(block, dict) and bool(
      block.get("signature") or block.get("data")
  )


def drop_thinking(
    message: dict[str, Any], unless: Any = lambda block: False
) -> dict[str, Any]:
  """Filters `thinking_blocks` in `message`, keeping blocks matching `unless`.

  Args:
    message: Assistant message dictionary to modify in place.
    unless: Predicate `unless(block)` returning `True` for blocks to keep.

  Returns:
    The modified `message` dictionary.
  """
  if isinstance(message.get("thinking_blocks"), list):
    message["thinking_blocks"] = [
        b for b in message["thinking_blocks"] if unless(b)
    ]
  fields = message.get("provider_specific_fields")
  if isinstance(fields, dict) and isinstance(
      fields.get("thinking_blocks"), list
  ):
    message["provider_specific_fields"] = {
        **fields,
        "thinking_blocks": [b for b in fields["thinking_blocks"] if unless(b)],
    }
  return message


def _content_as_text(content: Any) -> str:
  """Extracts plain text from either a string or multipart content list."""
  if content is None:
    return ""
  if isinstance(content, str):
    return content
  if isinstance(content, list):
    parts = []
    for item in content:
      if isinstance(item, dict):
        if item.get("type") in ("text", "input_text", "output_text"):
          parts.append(str(item.get("text", "")))
        elif item.get("type") in ("image_url", "input_image"):
          parts.append("[image]")
      elif isinstance(item, str):
        parts.append(item)
    return "\n".join(p for p in parts if p)
  return str(content)


def _append_text(message: dict[str, Any], suffix: str) -> None:
  """Appends `suffix` safely to a message whose `content` is `str` or `list`."""
  content = message.get("content")
  if isinstance(content, list):
    message["content"] = list(content) + [{"type": "text", "text": suffix}]
  else:
    message["content"] = (content or "") + suffix


def _estimate_message_tokens(message: dict[str, Any]) -> int:
  """Estimates tokens for one message without counting image base64 as text."""
  rest = {
      k: v for k, v in message.items() if k not in ("output_items", "content")
  }
  tokens = len(json.dumps(rest, ensure_ascii=False)) // 4
  content = message.get("content")
  if isinstance(content, str):
    tokens += len(content) // 4
  elif isinstance(content, list):
    for part in content:
      if isinstance(part, dict):
        ptype = part.get("type")
        if ptype in ("image_url", "input_image"):
          tokens += IMAGE_TOKEN_ESTIMATE
        elif ptype in ("text", "input_text", "output_text"):
          tokens += len(str(part.get("text", ""))) // 4
        else:
          tokens += len(json.dumps(part, ensure_ascii=False)) // 4
      elif isinstance(part, str):
        tokens += len(part) // 4
  elif content is not None:
    tokens += len(str(content)) // 4
  return tokens


def _parse_retry_after(exc: BaseException) -> float | None:
  """Parses `retry-after-ms` or `Retry-After` (seconds or HTTP-date) header."""
  resp = getattr(exc, "response", None)
  headers = getattr(resp, "headers", None)
  if not headers:
    return None
  # Support case-insensitive or plain dict headers
  low = {str(k).lower(): str(v).strip() for k, v in dict(headers).items()}
  if "retry-after-ms" in low:
    try:
      ms = float(low["retry-after-ms"])
      if ms > 0:
        return ms / 1000.0
    except ValueError:
      pass
  raw = low.get("retry-after")
  if not raw:
    return None
  try:
    sec = float(raw)
    return sec if sec > 0 else None
  except ValueError:
    pass
  try:
    dt = email.utils.parsedate_to_datetime(raw)
    if dt is not None:
      delta = dt.timestamp() - time.time()
      return delta if delta > 0 else None
  except (TypeError, ValueError, OverflowError):
    pass
  return None


def _retry_wait_sec(attempt: int, exc: BaseException) -> float:
  """Computes bounded equal-jittered exponential backoff honoring Retry-After."""
  base = min(RETRY_MAX_WAIT_SEC, RETRY_BASE_SEC * (2**attempt))
  wait = min(RETRY_MAX_WAIT_SEC, base * (0.5 + 0.5 * random.random()))
  ra = _parse_retry_after(exc)
  if ra is not None and math.isfinite(ra) and ra > 0:
    # Honor explicit Retry-After as a strict floor (never send early), capped
    # at RETRY_MAX_WAIT_SEC only when Retry-After itself is within cap.
    wait = max(wait, ra + random.uniform(0.5, 2.0))
  return round(wait, 2)


def is_transient_error(exc: BaseException) -> bool:
  """Returns True iff `exc` is a retryable/transient API or transport failure."""
  if isinstance(
      exc,
      (
          StreamCut,
          OutOfTime,
          openai.APIConnectionError,
          openai.APITimeoutError,
          openai.InternalServerError,
          openai.RateLimitError,
      )
      + _TRANSPORT_ERRORS,
  ):
    return True
  if isinstance(exc, openai.APIStatusError):
    return exc.status_code in (408, 409, 429) or exc.status_code >= 500
  return False


@dataclass
class EndpointCaps:
  """Learned endpoint capabilities shared across all harness phases."""

  effort_dropped: bool = False
  vision_supported: bool = True
  image_detail_supported: bool = True
  responses: bool | None = None
  token_limit: str = "max_completion_tokens"
  output_ceiling: int | None = None
  context_window: int | None = None
  retry_not_before: float = 0.0


def marked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Returns the messages a Chat Completions call sends.

  For Claude, this is a copy whose system prompt and newest message carry
  `cache_control` (2 of Claude's 4 cache breakpoints), so every turn reads the
  conversation so far from the cache instead of paying for all of it again.
  The stored conversation stays as it is.

  Args:
    messages: The conversation so far.

  Returns:
    `messages` itself for other models, or the marked copy for Claude.
  """
  if not CACHE_MARK or not messages:
    return messages
  out = list(messages)
  for i in {0, len(out) - 1}:
    m, content = out[i], out[i].get("content")
    if isinstance(content, str) and content:
      out[i] = {
          **m,
          "content": [{
              "type": "text",
              "text": content,
              "cache_control": {"type": "ephemeral"},
          }],
      }
    elif isinstance(content, list) and content:
      parts = [dict(p) if isinstance(p, dict) else p for p in content]
      if isinstance(parts[-1], dict):
        parts[-1] = {**parts[-1], "cache_control": {"type": "ephemeral"}}
      out[i] = {**m, "content": parts}
    else:
      out[i] = {**m, "cache_control": {"type": "ephemeral"}}
  return out


def response_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
  """Converts Chat Completions messages into Responses API input items.

  Assistant turns produced by the Responses API are replayed using their saved
  output items (including encrypted reasoning). Each function call takes its id
  and name from the turn's stored tool call, and its arguments as
  `parse_arguments` rewrote them.

  Args:
    messages: Conversation messages in Chat Completions format.

  Returns:
    The `input` list for a Responses API call.
  """

  def _convert_parts(content: Any, *, as_output: bool = False) -> Any:
    if not isinstance(content, list):
      return content
    converted = []
    for part in content:
      if not isinstance(part, dict):
        converted.append(
            {"type": "output_text" if as_output else "input_text", "text": str(part)}
        )
        continue
      ptype = part.get("type")
      if ptype in ("text", "input_text", "output_text"):
        converted.append({
            "type": "output_text" if as_output else "input_text",
            "text": str(part.get("text", "")),
        })
      elif ptype == "image_url" and not as_output:
        img = part.get("image_url")
        url = img.get("url", "") if isinstance(img, dict) else str(img or "")
        item: dict[str, Any] = {"type": "input_image", "image_url": url}
        if isinstance(img, dict) and img.get("detail"):
          item["detail"] = img["detail"]
        converted.append(item)
      elif ptype == "input_image" and not as_output:
        converted.append(dict(part))
      else:
        converted.append(dict(part))
    return converted

  items = []
  for m in messages:
    if m["role"] == "tool":
      items.append({
          "type": "function_call_output",
          "call_id": m["tool_call_id"],
          "output": _content_as_text(m["content"]),
      })
    elif m["role"] != "assistant":
      items.append({
          "role": m["role"],
          "content": _convert_parts(m["content"], as_output=False),
      })
    elif "output_items" in m:
      calls = iter(m.get("tool_calls") or [])
      for item in m["output_items"]:
        call = None
        if item.get("type") == "function_call":
          call = next(calls, None)
        if call:
          item = {
              **item,
              "call_id": call["id"],
              "name": call["function"]["name"],
              "arguments": call["function"]["arguments"],
          }
        items.append(item)
    else:
      if m.get("content"):
        items.append({
            "role": "assistant",
            "content": _convert_parts(m["content"], as_output=True),
        })
      items += [
          {
              "type": "function_call",
              "call_id": c["id"],
              "name": c["function"]["name"],
              "arguments": c["function"]["arguments"],
          }
          for c in m.get("tool_calls") or []
      ]
  return items


def chat_usage(usage: Any) -> Any:
  """Returns Responses API `usage` in the shape `record` and `report` read.

  Args:
    usage: A Responses API usage object, or None.

  Returns:
    An object with `prompt_tokens`, `completion_tokens` and
    `prompt_tokens_details.cached_tokens`, as Chat Completions reports them, or
    None.
  """
  if usage is None:
    return None
  details = getattr(usage, "input_tokens_details", None)
  return types.SimpleNamespace(
      prompt_tokens=usage.input_tokens or 0,
      completion_tokens=usage.output_tokens or 0,
      prompt_tokens_details=types.SimpleNamespace(
          cached_tokens=getattr(details, "cached_tokens", 0) or 0
      ),
  )


class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text.

    Args:
      name: Unprefixed MCP tool name on this server.
      arguments: Tool input arguments dictionary.

    Returns:
      Formatted text output (prefixed with `error: ` if `isError` is set).
    """
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls.

    Groups deltas by `index`, or by `id` when an endpoint omits or reuses
    `index`. Deltas with neither continue the most recent call unless
    `_another_call` detects a new call boundary. Preserves provider-specific
    extra fields on both the call and its `function`.

    Args:
      part: Streamed tool-call delta object from a completion chunk.
    """
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id and index is None:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call.

    Returns `True` when `call` already has a function name and either `name`
    differs or `call["arguments"]` is already a complete JSON object.

    Args:
      call: Currently accumulating tool-call dictionary.
      name: Function name on the incoming delta.

    Returns:
      `True` if the delta begins a separate tool call, else `False`.
    """
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history.

    Preserves provider-specific fields while stripping unsigned thinking blocks
    that Claude would reject.

    Returns:
      The formatted assistant message dictionary.
    """
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return drop_thinking(message, unless=signed)


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error.

  OpenAI streams report errors via `type` and `code` strings (such as
  `invalid_request_error` or `context_length_exceeded`) instead of an HTTP 400
  status. Treating them as 400-equivalent allows `remedy()` to adjust the
  request rather than retrying it unchanged.
  """


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated stream.

  Args:
    error: Error object or dict reported inside an SSE stream.

  Returns:
    `StreamBadRequest` if the error type, code, or message indicates an invalid
    request or context overflow; otherwise `StreamCut` so the call is retried.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason.

  Indicates a dropped connection, proxy timeout, or transient in-stream error.
  The partial response is discarded and the call is retried.
  """


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(
      self, session: taskbridge.Session, *, caps: EndpointCaps | None = None
  ):
    self.session = session
    self.caps = caps if caps is not None else EndpointCaps()
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    default_out = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    if self.caps.output_ceiling is None:
      self.caps.output_ceiling = default_out
    if self.caps.responses is None:
      self.caps.responses = MODEL.lower().startswith(RESPONSES_MODELS)
    self.max_output = self.output_ceiling  # the limit the last call asked for
    # empty once an endpoint refuses it
    self.effort = {} if self.caps.effort_dropped else {"reasoning_effort": EFFORT}
    self.finish_margin = FINISH_MARGIN_SEC
    self._pending_images: list[dict[str, Any]] = []
    self._sent_msg_ids: set[int] = set()

  @property
  def output_ceiling(self) -> int:
    return int(self.caps.output_ceiling or 32000)

  @output_ceiling.setter
  def output_ceiling(self, value: int) -> None:
    self.caps.output_ceiling = int(value)

  @property
  def context_window(self) -> int | None:
    return self.caps.context_window

  @context_window.setter
  def context_window(self, value: int | None) -> None:
    self.caps.context_window = value

  @property
  def token_limit(self) -> str:
    return self.caps.token_limit

  @token_limit.setter
  def token_limit(self, value: str) -> None:
    self.caps.token_limit = value

  @property
  def responses(self) -> bool:
    return bool(self.caps.responses)

  @responses.setter
  def responses(self, value: bool) -> None:
    self.caps.responses = bool(value)

  @property
  def vision_supported(self) -> bool:
    return self.caps.vision_supported

  @vision_supported.setter
  def vision_supported(self, value: bool) -> None:
    self.caps.vision_supported = bool(value)

  def _append_user_message(self, content: Any) -> None:
    """Appends a `user` turn while enforcing strict role alternation."""
    if self.messages and self.messages[-1].get("role") == "user":
      self.messages.append({
          "role": "assistant",
          "content": "(acknowledged; continuing)",
      })
    self.messages.append({"role": "user", "content": content})

  def _flush_pending_images(self) -> None:
    """Flushes queued `view_image` payloads as one trailing `user` message."""
    if not self._pending_images:
      return
    imgs = list(self._pending_images)
    self._pending_images.clear()
    parts: list[dict[str, Any]] = [{
        "type": "text",
        "text": (
            "Attached image(s) from view_image:\n"
            + "\n".join(f"- {img['label']}" for img in imgs)
        ),
    }]
    for img in imgs:
      url_obj: dict[str, Any] = {"url": img["url"]}
      if self.caps.image_detail_supported:
        url_obj["detail"] = "high"
      parts.append({
          "type": "image_url",
          "image_url": url_obj,
      })
    self._append_user_message(parts)
    self._enforce_image_budget()

  def _is_message_sent(self, idx: int, msg: dict[str, Any]) -> bool:
    """Returns True iff `msg` was already delivered in a completed model call."""
    if id(msg) in self._sent_msg_ids:
      return True
    # Fallback for synthetic unit tests that populate messages directly:
    # any message strictly before a real (non-synthetic) assistant turn was seen.
    last_real_asst = max(
        (
            n
            for n, m in enumerate(self.messages)
            if m.get("role") == "assistant"
            and m.get("content") != "(acknowledged; continuing)"
        ),
        default=-1,
    )
    return idx <= last_real_asst

  def _active_image_positions(
      self, *, include_unread: bool = True
  ) -> list[tuple[int, int, int]]:
    """Returns `(msg_idx, part_idx, b64_len)` for every active image block."""
    out: list[tuple[int, int, int]] = []
    for n, m in enumerate(self.messages):
      if not include_unread and not self._is_message_sent(n, m):
        continue
      content = m.get("content")
      if not isinstance(content, list):
        continue
      for p_idx, part in enumerate(content):
        if isinstance(part, dict) and part.get("type") in (
            "image_url",
            "input_image",
        ):
          img = part.get("image_url")
          url = img.get("url", "") if isinstance(img, dict) else str(img or "")
          out.append((n, p_idx, len(url)))
    return out

  def _has_active_images(self) -> bool:
    return bool(self._active_image_positions(include_unread=True))

  def _strip_image_detail(self) -> int:
    """Strips `image_url.detail` fields from active image parts."""
    stripped = 0
    for m in self.messages:
      content = m.get("content")
      if not isinstance(content, list):
        continue
      for part in content:
        if isinstance(part, dict) and part.get("type") == "image_url":
          img = part.get("image_url")
          if isinstance(img, dict) and "detail" in img:
            img.pop("detail", None)
            stripped += 1
    return stripped

  def evict_images(
      self, *, keep_recent: int = 0, include_unread: bool = False, flatten: bool = False
  ) -> int:
    """Replaces oldest image blocks with text stubs; returns count evicted."""
    positions = self._active_image_positions(include_unread=include_unread)
    evict = positions[:-keep_recent] if keep_recent > 0 else positions
    if not evict and not flatten:
      return 0
    evict_set = {(m_i, p_i) for m_i, p_i, _ in evict}
    count = 0
    for m_i, m in enumerate(self.messages):
      content = m.get("content")
      if not isinstance(content, list):
        continue
      new_parts = []
      changed = False
      for p_i, part in enumerate(content):
        if (m_i, p_i) in evict_set:
          new_parts.append({
              "type": "text",
              "text": (
                  "[image omitted to save context; call view_image again if"
                  " needed]"
              ),
          })
          changed = True
          count += 1
        else:
          new_parts.append(part)
      if changed:
        m["content"] = new_parts
      if flatten and m.get("role") == "user":
        m["content"] = _content_as_text(m["content"])
    if count:
      self.prompt_tokens = self.estimate_prompt_tokens()
    return count

  def evict_one_unread_image(self) -> bool:
    """Evicts only the single oldest active image block (preserves newer ones)."""
    positions = self._active_image_positions(include_unread=True)
    if not positions:
      return False
    target = (positions[0][0], positions[0][1])
    m = self.messages[target[0]]
    content = m.get("content")
    if not isinstance(content, list):
      return False
    new_parts = list(content)
    new_parts[target[1]] = {
        "type": "text",
        "text": "[image omitted due to payload size limit; call view_image with smaller crop/max_dim if needed]",
    }
    m["content"] = new_parts
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def _enforce_image_budget(self) -> None:
    """Enforces active image count and byte ceilings (evicting read images first)."""
    active = self._active_image_positions(include_unread=True)
    total_b64 = sum(sz for _, _, sz in active)
    if (
        len(active) > MAX_ACTIVE_IMAGES
        or total_b64 > MAX_ACTIVE_IMAGE_B64_CHARS
    ):
      self.evict_images(keep_recent=KEEP_RECENT_IMAGES, include_unread=False)
      active = self._active_image_positions(include_unread=True)
      total_b64 = sum(sz for _, _, sz in active)
      while (
          len(active) > MAX_ACTIVE_IMAGES
          or total_b64 > MAX_ACTIVE_IMAGE_B64_CHARS
      ):
        if not self.evict_one_unread_image():
          break
        active = self._active_image_positions(include_unread=True)
        total_b64 = sum(sz for _, _, sz in active)

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete.

    Returns:
      The final summary message produced by the agent.
    """
    mcp = await self.connect_mcp()
    left = self.session.time_left()
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    self.messages = [
        {
            "role": "system",
            "content": SYSTEM.format(
                workdir=self.session.workdir,
                mcp=mcp,
                minutes=int(left / 60) if left else "unlimited",
            ),
        },
        {"role": "user", "content": self.session.instruction},
    ]
    # head: the text of an answer cut off at the output limit
    nudges, head, continuations = 0, "", 0
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time is almost up.")
      try:
        reply = await self.complete(head=head)
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      # Reject truncated or content-filtered tool-call batches rather than
      # dispatching partially-emitted mutating calls (H9).
      if reply.calls and reply.finish in ("length", "content_filter"):
        truncated_msg = reply.text
        if truncated_msg:
          self.messages.append({"role": "assistant", "content": truncated_msg})
        self._append_user_message(
            f"Your previous tool-call turn was stopped early (finish={reply.finish})"
            " and was NOT executed. Re-emit smaller, complete tool calls (write"
            " large files in parts)."
        )
        if max(self.prompt_tokens, self.estimate_prompt_tokens()) > self.compact_at():
          await self.compact()
        continue
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        self.messages.append(reply.message())
      text = visible(head + reply.text)
      if text:
        self.session.final_message = text
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length" and continuations < 6:
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head, continuations = 0, head + reply.text, continuations + 1
          self._append_user_message(
              f"Your reply was cut off at the {self.max_output}-token"
              " output limit. Continue where it stopped, and put long"
              " content in files with write_file rather than in a reply."
          )
          if max(self.prompt_tokens, self.estimate_prompt_tokens()) > self.compact_at():
            await self.compact()
          continue
        if visible(reply.text) or nudges >= 2:
          return text or self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        self._append_user_message(
            "Continue the task; when it is done, answer with "
            "your summary of the deliverables."
        )
        continue
      nudges, head, continuations = 0, "", 0
      for call, args in zip(reply.calls.values(), arguments):
        left_now = self.session.time_left()
        if left_now is not None and left_now < self.finish_margin:
          result = "skipped: task time limit reached before executing this tool call."
        elif isinstance(args, dict):
          tool_budget = None if left_now is None else max(5.0, left_now - self.finish_margin)
          try:
            result = await asyncio.wait_for(
                self.run_tool(call["name"], args), timeout=tool_budget
            )
          except (taskbridge.Cancelled, asyncio.CancelledError):
            raise
          except asyncio.TimeoutError:
            result = f"error: tool {call['name']!r} timed out against remaining time budget."
          except Exception as exc:  # pylint: disable=broad-exception-caught
            result = f"error: unexpected tool failure ({type(exc).__name__}: {exc})"
        else:
          result = args
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      left = self.session.time_left()
      if left is not None:
        _append_text(self.messages[-1], f"\n[{int(left // 60)} minutes left]")
      self._flush_pending_images()
      if max(self.prompt_tokens, self.estimate_prompt_tokens()) > self.compact_at():
        await self.compact()

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up.

    Args:
      why: Reason string prepended to the wrap-up prompt.

    Returns:
      The final summary text, falling back to `self.session.final_message`.
    """
    self._append_user_message(
        f"{why} Stop working now and answer with your final "
        "summary: what you delivered, where, and the key results."
    )
    left = self.session.time_left()
    # Respect shared Retry-After floor before wrap-up so we never hammer 429s.
    floor_wait = self.caps.retry_not_before - time.monotonic()
    if floor_wait > 0.0:
      if left is not None and left - floor_wait < 10.0:
        return self.session.final_message
      await asyncio.sleep(floor_wait)
      left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    return text or self.session.final_message

  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools.

    Exposes a small set of MCP tools directly as OpenAI functions; for larger
    tool sets, lists their names in the system prompt and exposes `mcp_find`
    and `mcp_call`.

    Returns:
      The system-prompt section describing the available MCP tools.
    """
    async def connect(spec: dict[str, Any]) -> MCPServer | None:
      try:
        server = MCPServer(self.session, spec)
        await asyncio.wait_for(server.start(), timeout=MCP_SERVER_START_TIMEOUT_SEC)
      except asyncio.TimeoutError:
        await self.session.log(f"MCP server {spec.get('name', '?')} timed out")
        return None
      except (taskbridge.TaskError, RuntimeError, ValueError, KeyError) as exc:
        await self.session.log(f"MCP server {spec.get('name', '?')} unavailable: {exc}")
        return None
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
      return server

    pending = [asyncio.create_task(connect(spec)) for spec in self.session.mcp_servers]
    try:
      await asyncio.gather(*pending)
    finally:
      # Preserve configuration order for aliases, even after a bootstrap timeout.
      for task in pending:
        if not task.done() or task.cancelled() or task.exception() is not None:
          continue
        server = task.result()
        if server is None:
          continue
        for t in server.tools:
          name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
          alias, registered = mcp_registration(name, self.mcp, t)
          self.mcp[alias] = (server, registered)
    return self.finalize_mcp_registration()

  def finalize_mcp_registration(self) -> str:
    """Registers currently connected `self.mcp` tools into `self.tools` and returns prompt note."""
    if not self.mcp:
      return ""
    existing = {t["function"]["name"] for t in self.tools}
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
        if name not in existing
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    for mt in MCP_TOOLS:
      if mt["function"]["name"] not in existing:
        self.tools.append(mt)
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(
      self, query: str, *, registry: dict[str, tuple[Any, dict[str, Any]]] | None = None
  ) -> str:
    """Finds MCP tools matching `query` and formats their schemas.

    Returns as many matching tool schemas as fit within `TOOL_RESULT_CHARS`
    (always at least one, without truncating any individual schema).

    Args:
      query: Tool name or search keywords.
      registry: Optional phase-specific view of the registered tools.

    Returns:
      Formatted descriptions and JSON parameter schemas of matching tools.
    """
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    tools = self.mcp if registry is None else registry
    best = [
        item
        for item in sorted(tools.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  def _payload_fingerprint(self) -> tuple[Any, ...]:
    """Snapshot of request dimensions used to ensure remedy() actually changes it."""
    img_pos = self._active_image_positions(include_unread=True)
    total_chars = sum(
        len(m["content"]) if isinstance(m.get("content"), str) else len(_content_as_text(m.get("content")))
        for m in self.messages
    )
    return (
        len(self.messages),
        total_chars,
        len(img_pos),
        sum(sz for _, _, sz in img_pos),
        self.output_limit(),
        self.responses,
        self.token_limit,
        bool(self.effort),
        self.vision_supported,
        self.caps.image_detail_supported,
    )

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery.

    Stops streaming `reserve` seconds before the task deadline. Automatically
    adapts token limit parameters, shrinks output ceilings, or compacts the
    conversation when the endpoint reports a context-length error.
    """
    reserve = self.finish_margin if reserve is None else reserve
    attempt = 0
    remedy_attempts = 0
    max_remedies = min(
        16,
        MAX_REMEDY_ATTEMPTS
        + len(self._active_image_positions(include_unread=True)),
    )
    while True:
      # Respect shared Retry-After floor across retries and phases (C1 #7).
      not_before_wait = self.caps.retry_not_before - time.monotonic()
      if not_before_wait > 0.0:
        left_pre = self.session.time_left()
        if left_pre is not None and left_pre - not_before_wait < reserve + 10:
          raise OutOfTime(
              f"shared Retry-After floor ({not_before_wait:.1f}s) exceeds"
              " remaining budget"
          )
        await asyncio.sleep(not_before_wait)
      fp_before = self._payload_fingerprint()
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        self._sent_msg_ids.update(id(m) for m in self.messages)
      except openai.APIStatusError as exc:
        if (
            exc.status_code in (400, 413, 422)
            and remedy_attempts < max_remedies
            and await self.remedy(str(exc), status_code=exc.status_code)
            and self._payload_fingerprint() != fp_before
        ):
          remedy_attempts += 1
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if (
            remedy_attempts < max_remedies
            and await self.remedy(str(exc), status_code=400)
            and self._payload_fingerprint() != fp_before
        ):
          remedy_attempts += 1
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) + _TRANSPORT_ERRORS as exc:
        failure = exc
      else:
        # Telemetry is isolated and bounded by remaining deadline so reporting
        # glitches/hangs never replay an already-completed inference turn (H1, #6).
        try:
          left_rec = self.session.time_left()
          rec_to = 15.0 if left_rec is None else max(1.0, min(15.0, left_rec - reserve))
          await asyncio.wait_for(self.record(reply), timeout=rec_to)
        except (taskbridge.Cancelled, asyncio.CancelledError):
          raise
        except Exception as rec_exc:  # pylint: disable=broad-exception-caught
          print(f"usage record warning: {rec_exc}", file=sys.stderr)
        return reply
      ra = _parse_retry_after(failure)
      if ra is not None and math.isfinite(ra) and ra > 0:
        self.caps.retry_not_before = max(
            self.caps.retry_not_before, time.monotonic() + ra + 0.5
        )
      if attempt >= RETRY_MAX_ATTEMPTS:
        raise failure
      wait = _retry_wait_sec(attempt, failure)
      attempt += 1
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        room = left - reserve
        # Never send earlier than an explicit Retry-After floor (M3).
        if ra is not None and math.isfinite(ra) and ra > 0 and room < ra + 15:
          await self.session.log(
              f"model call failed ({str(failure)[:300]}); Retry-After {ra:.1f}s"
              f" exceeds remaining phase room {max(0.0, room):.1f}s"
          )
          raise OutOfTime(str(failure)[:300]) from failure
        if room >= 30:
          min_wait = max(5.0, (ra + 0.5) if (ra and math.isfinite(ra) and ra > 0) else 5.0)
          wait = round(max(min_wait, min(wait, room * 0.4)), 2)
          if left - wait < reserve + 10:
            raise OutOfTime(str(failure)[:300]) from failure
        else:
          await self.session.log(
              f"model call failed ({str(failure)[:300]}); no time left to wait"
              f" {wait}s"
          )
          raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); retry"
          f" {attempt}/{RETRY_MAX_ATTEMPTS} in {wait}s"
      )
      await asyncio.sleep(wait)

  def _recompress_last_unread_image(self) -> bool:
    """Downscales/JPEG-compresses the last remaining unread image before dropping it."""
    if _PILImage is None:
      return False
    pos = self._active_image_positions(include_unread=True)
    if len(pos) != 1:
      return False
    mi, pi = pos[0][0], pos[0][1]
    part = self.messages[mi]["content"][pi]
    url = (part.get("image_url") or {}).get("url") or ""
    if not url.startswith("data:image/") or ";base64," not in url:
      return False
    try:
      raw_b = base64.b64decode(url.split(";base64,", 1)[1], validate=True)
      with _PILImage.open(io.BytesIO(raw_b)) as im:
        rgb = im.convert("RGB")
        if max(rgb.size) > 768:
          rgb.thumbnail((768, 768), _PILImage.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=65, optimize=True)
        new_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
      if len(new_url) < len(url) * 0.85:
        part["image_url"]["url"] = new_url
        return True
    except Exception:  # pylint: disable=broad-exception-caught
      return False
    return False

  async def remedy(self, error: str, *, status_code: int = 400) -> bool:
    """Adjusts request parameters for the next call after a bad request."""
    if status_code == 413 or PAYLOAD_TOO_LARGE.search(error):
      if self.evict_images(include_unread=False) > 0:
        return True
      # Try shrinking/compressing the final remaining unread image before dropping it.
      if self._recompress_last_unread_image():
        return True
      # Evict one oldest unread image at a time rather than wiping all fresh evidence (H3).
      if self.evict_one_unread_image():
        return True
      return bool(await self.compact(force=True) or self.cut_unread())
    if CONTEXT_FULL.search(error):
      sent, measured = self.max_output, self.learn_context(error)
      if (
          measured
          and self.room() >= MIN_OUTPUT
          and self.output_limit() < sent
      ):
        return True
      if await self.compact(force=True):
        return True
      if not measured and self.max_output > MIN_OUTPUT:
        new_ceil = max(MIN_OUTPUT, self.max_output // 2)
        if new_ceil < self.output_ceiling:
          self.output_ceiling = new_ceil
          return True
      if not measured and self.output_limit() < sent:
        return True
      return bool(self.cut_unread())
    return (
        self.drop_vision(error)
        or self.use_responses(error)
        or self.use_max_tokens(error)
        or self.drop_effort(error)
        or self.shrink_output(error)
    )

  def drop_vision(self, error: str) -> bool:
    """Handles image-field or vision-unsupported 400s without over-disabling."""
    if not self._has_active_images():
      return False
    # Granular fix first: if only image_url.detail is rejected, strip detail
    # and keep vision enabled across all phases (H7).
    if self.caps.image_detail_supported and IMAGE_DETAIL_UNSUPPORTED.search(error):
      self.caps.image_detail_supported = False
      if self._strip_image_detail() > 0:
        return True
    if not IMAGE_UNSUPPORTED.search(error):
      return False
    self.vision_supported = False
    self.evict_images(keep_recent=0, include_unread=True, flatten=True)
    return True

  def use_responses(self, error: str) -> bool:
    """Switches to the Responses API only for Responses-capable endpoints."""
    if self.responses or not RESPONSES_ONLY.search(error):
      return False
    # Google-sponsored PLE endpoints (`google-cloud/<id>`) serve Chat Completions
    # and must never flip to /v1/responses on incidental error wording (H13).
    if any(MODEL_API.lower().startswith(p) for p in CHAT_ONLY_PROVIDERS):
      return False
    self.responses = True
    return True

  def use_max_tokens(self, error: str) -> bool:
    """Switches to `max_tokens` if `error` rejects `max_completion_tokens`.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if the token limit parameter was switched to `max_tokens`.
    """
    if (
        self.token_limit != "max_completion_tokens"
        or "max_completion_tokens" not in error
        or not UNSUPPORTED.search(error)
    ):
      return False
    self.token_limit = "max_tokens"
    return True

  def drop_effort(self, error: str) -> bool:
    """Stops sending `reasoning_effort` once an endpoint refuses it.

    A model without reasoning, or a server that does not know the parameter,
    answers `400` naming it (`reasoning.effort` on the Responses API).

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `reasoning_effort` was being sent and is now dropped.
    """
    if not self.effort or not re.search(r"reasoning[._]effort", error):
      return False
    self.effort = {}
    self.caps.effort_dropped = True
    return True

  def shrink_output(self, error: str) -> bool:
    """Lowers `output_ceiling` when `error` indicates a smaller output limit.

    Args:
      error: Error message string from a 400 `APIStatusError`.

    Returns:
      `True` if `output_ceiling` was reduced, else `False`.
    """
    if UNSUPPORTED.search(error):
      return False
    limit = re.search(r"(\d+)\s*\(exclusive\)", error)
    stated = re.search(
        r"at most (\d+)|(\d+), which is the maximum|maximum (?:allowed"
        r" )?(?:number of )?(?:output|"
        r"completion) tokens (?:is |of )?(\d+)",
        error,
        re.I,
    )
    if limit:
      new = int(limit.group(1)) - 1
    elif stated:
      new = int(next(g for g in stated.groups() if g))
    elif re.search(
        r"max_?(completion_)?tokens|maxOutputTokens|output tokens", error, re.I
    ):
      new = self.max_output // 2
    else:
      return False
    if new >= self.max_output or new < MIN_OUTPUT:
      return False
    self.output_ceiling = new
    return True

  def learn_context(self, error: str) -> bool:
    """Extracts context window and prompt token counts from `error`.

    Args:
      error: Error message string from a context-length `APIStatusError`.

    Returns:
      `True` if both `context_window` and `prompt_tokens` are now known.
    """
    window, prompt = WINDOW_RE.search(error), PROMPT_RE.search(error)
    if window:
      self.context_window = int(next(g for g in window.groups() if g))
    if prompt:
      self.prompt_tokens = int(next(g for g in prompt.groups() if g))
    return bool(prompt and self.context_window)

  def room(self) -> int | None:
    """Returns remaining output token capacity in the known context window.

    Returns:
      Available tokens beside the prompt, or `None` if the window size is
      unknown.
    """
    return (
        self.context_window - self.prompt_tokens - CONTEXT_MARGIN
        if self.context_window
        else None
    )

  def output_limit(self) -> int:
    """Computes the max output tokens to request on the next completion call.

    Returns:
      `output_ceiling`, clamped down to `room()` when known (never below
      `MIN_OUTPUT`).
    """
    room = self.room()
    return (
        self.output_ceiling
        if room is None
        else max(MIN_OUTPUT, min(self.output_ceiling, room))
    )

  def compact_at(self) -> int:
    """Returns the prompt token threshold at which to trigger compaction.

    Returns:
      `COMPACT_AT_TOKENS`, or a lower threshold when the known context window
      requires more room for output.
    """
    if not self.context_window:
      return COMPACT_AT_TOKENS
    room = min(self.output_ceiling, self.context_window // 2)
    return max(
        self.context_window // 4,
        min(COMPACT_AT_TOKENS, self.context_window - room - CONTEXT_MARGIN),
    )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count including tool schema overhead."""
    msg_toks = sum(_estimate_message_tokens(m) for m in self.messages)
    tool_toks = len(json.dumps(self.tools, ensure_ascii=False)) // 4 if self.tools else 0
    return msg_toks + tool_toks

  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
      *,
      max_output_override: int | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before end."""
    left = self.session.time_left()
    if left is not None and left - reserve <= 0:
      raise CutOff()
    self.max_output = (
        min(self.output_limit(), max_output_override)
        if max_output_override is not None
        else self.output_limit()
    )
    reply = Reply()

    async def _consume_chat(stream_obj: Any) -> None:
      async for chunk in stream_obj:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    async def read():
      if self.responses:
        await self.respond(reply, messages, tool_choice)
        return
      stream_obj = await client.chat.completions.create(
          model=MODEL,
          messages=marked(messages),
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          **{self.token_limit: self.max_output},
      )
      if hasattr(stream_obj, "__aenter__"):
        async with stream_obj as s:
          await _consume_chat(s)
      else:
        await _consume_chat(stream_obj)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if isinstance(exc, asyncio.CancelledError):
        if head is not None:
          self.session.final_message = (
              visible(head + reply.text) or self.session.final_message
          )
        raise
      # If Chat already received a valid finish_reason and timed out only on
      # trailing usage/EOF, preserve the completed turn (#6).
      if reply.finish in ("stop", "tool_calls") and (reply.text or reply.calls):
        pass
      else:
        if head is not None:
          self.session.final_message = (
              visible(head + reply.text) or self.session.final_message
          )
        raise CutOff() from None
    except _TRANSPORT_ERRORS + (openai.APIConnectionError,) as exc:
      # If the model already delivered a valid finish_reason (stop/tool_calls)
      # and transport dropped only while awaiting trailing usage/EOF, accept
      # the completed turn instead of replaying inference (H1).
      if reply.finish in ("stop", "tool_calls") and (reply.text or reply.calls):
        pass
      else:
        raise StreamCut(
            f"stream transport error: {type(exc).__name__}: {exc}"
        ) from exc
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    seen_ids: set[str] = set()
    cleaned_calls: dict[int, dict[str, Any]] = {}
    for n, call in reply.calls.items():
      # some open models leak chat-template tokens into tool names
      cname = call["name"].split("<|")[0].strip()
      if not cname:
        continue
      cid = call["id"] or f"call_{n}_{len(self.messages)}"
      suffix = 0
      while cid in seen_ids:
        suffix += 1
        cid = f"{call['id'] or 'call'}_{n}_{suffix}"
      seen_ids.add(cid)
      call["id"] = cid
      call["name"] = cname
      cleaned_calls[len(cleaned_calls)] = call
    reply.calls = cleaned_calls
    return reply

  async def respond(
      self, reply: Reply, messages: list[dict[str, Any]], tool_choice: str
  ) -> None:
    """Streams a single Responses API call into `reply`."""
    effort = self.effort.get("reasoning_effort")
    stream_obj = await client.responses.create(
        model=MODEL,
        input=response_input(messages),
        tools=[
            {"type": "function", **t["function"], "strict": False}
            for t in self.tools
        ],
        tool_choice=tool_choice,
        stream=True,
        store=False,
        include=["reasoning.encrypted_content"],
        max_output_tokens=self.max_output,
        **({"reasoning": {"effort": effort}} if effort else {}),
    )

    async def _consume_resp(s: Any) -> None:
      async for event in s:
        kind = getattr(event, "type", "")
        if kind == "response.output_text.delta":
          reply.text += event.delta or ""
        elif kind in ("error", "response.failed"):
          raise stream_error(
              getattr(getattr(event, "response", None), "error", None) or event
          )
        elif kind in ("response.completed", "response.incomplete"):
          done = event.response
          items = [i.model_dump(exclude_none=True) for i in done.output or []]
          reply.extra = {"output_items": items}
          reply.text = "".join(
              part.get("text", "")
              for item in items
              if item.get("type") == "message"
              for part in item.get("content") or []
              if part.get("type") == "output_text"
          )
          for item in items:
            if item.get("type") == "function_call":
              reply.calls[len(reply.calls)] = {
                  "id": item.get("call_id") or "",
                  "name": item.get("name") or "",
                  "arguments": item.get("arguments") or "",
                  "extra": {},
                  "function_extra": {},
              }
          reply.usage = chat_usage(done.usage)
          reason = getattr(done.incomplete_details, "reason", None)
          if kind == "response.completed":
            reply.finish = "tool_calls" if reply.calls else "stop"
          else:
            reply.finish = reason if reason == "content_filter" else "length"
          break

    if hasattr(stream_obj, "__aenter__"):
      async with stream_obj as s:
        await _consume_resp(s)
    else:
      await _consume_resp(stream_obj)

  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage.

    Args:
      reply: Completed `Reply` from `stream()`.
    """
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present.

    Args:
      reply: Completed `Reply` whose `usage` should be reported.
    """
    usage = reply.usage
    if usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  def _registered_mcp_permitted(
      self, name: str, entry: tuple[Any, dict[str, Any]]
  ) -> bool:
    """Allow a registered tool unless the active phase restricts its use."""
    return True

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output.

    Args:
      name: Tool function name (`bash`, `read_file`, `write_file`, `edit_file`,
        `mcp_find`, `mcp_call`, or a direct MCP tool name).
      args: Parsed tool arguments dictionary.

    Returns:
      The tool output or error string.
    """
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      entry = self.mcp.get(name)
      if entry is not None:
        if not self._registered_mcp_permitted(name, entry):
          return f"error: MCP tool {name!r} is blocked in this phase"
        server, t = entry
        return clip(await server.call(t["name"], args))
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
          "view_image": self.view_image,
      }.get(name)
      return (
          clip(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
        OSError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute.

    Args:
      path: Absolute or workdir-relative file path.

    Returns:
      The resolved container path string.
    """
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )

  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container.

    Args:
      command: Shell command string to run.
      timeout_sec: Timeout in seconds, cut to end before the time kept for the
        final summary.

    Returns:
      Formatted exit code and command output string.
    """
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        "exit code"
        f" {result['exit_code']}{note}\n{result['output'] or '(no output)'}"
    )

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container.

    Args:
      path: File path inside the task container.

    Returns:
      Decoded file contents, or a notice if the file is binary or empty.
    """
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container.

    Args:
      path: Destination file path inside the task container.
      content: Text content to write.
      append: Whether to append to the file instead of overwriting.

    Returns:
      Confirmation string with the resulting file size in bytes.
    """
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container.

    Args:
      path: Target file path inside the task container.
      old_text: Substring to search for.
      new_text: Replacement string.
      replace_all: Whether to replace all occurrences instead of requiring one.

    Returns:
      Confirmation string or an error message if `old_text` is missing or
      ambiguous.
    """
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return f"error: old_text was not found in {path}"
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  @staticmethod
  def _detect_image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
      return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
      return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
      return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
      return "image/webp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
      return "image/tiff"
    if data.startswith(b"BM"):
      return "image/bmp"
    return None

  @staticmethod
  def _clamp_crop_box(
      crop: list[float], orig_w: int, orig_h: int
  ) -> tuple[int, int, int, int]:
    """Converts normalized [0..1] or pixel crop to clamped pixel box (>= 4x4)."""
    x0, y0, x1, y1 = crop
    if all(0.0 <= v <= 1.0 for v in crop):
      px0 = int(round(x0 * orig_w))
      py0 = int(round(y0 * orig_h))
      px1 = int(round(x1 * orig_w))
      py1 = int(round(y1 * orig_h))
    else:
      px0 = max(0, min(orig_w, int(round(x0))))
      py0 = max(0, min(orig_h, int(round(y0))))
      px1 = max(0, min(orig_w, int(round(x1))))
      py1 = max(0, min(orig_h, int(round(y1))))
    if px1 - px0 < 4 or py1 - py0 < 4:
      raise ValueError(
          f"crop box ({px0},{py0},{px1},{py1}) is smaller than 4x4 px"
      )
    return px0, py0, px1, py1

  @staticmethod
  def _render_pdf_bytes_locally(
      pdf_bytes: bytes,
      *,
      page: int,
      crop: list[float] | None,
      max_dim: int,
      dpi: int,
  ) -> tuple[bytes, dict[str, Any]]:
    """Renders a PDF page locally in-process via pypdfium2 without task exec."""
    if _pdfium is None:
      raise RuntimeError("local pypdfium2 unavailable")
    doc = _pdfium.PdfDocument(pdf_bytes)
    try:
      pages = len(doc)
      if page < 1 or page > pages:
        raise ValueError(f"page {page} out of range 1..{pages}")
      pg = doc[page - 1]
      try:
        w_pt, h_pt = pg.get_size()
        zoom = dpi / 72.0
        full_w = max(1, int(round(w_pt * zoom)))
        full_h = max(1, int(round(h_pt * zoom)))
        crop_tuple = (0.0, 0.0, 0.0, 0.0)
        target_w_pt, target_h_pt = w_pt, h_pt
        already_cropped = False
        if crop is not None:
          px0, py0, px1, py1 = Agent._clamp_crop_box(crop, full_w, full_h)
          left_pt = (px0 / full_w) * w_pt
          right_pt = ((full_w - px1) / full_w) * w_pt
          top_pt = (py0 / full_h) * h_pt
          bottom_pt = ((full_h - py1) / full_h) * h_pt
          target_w_pt = max(1e-3, w_pt - left_pt - right_pt)
          target_h_pt = max(1e-3, h_pt - top_pt - bottom_pt)
          crop_tuple = (left_pt, bottom_pt, right_pt, top_pt)
          already_cropped = True
        max_side = max(target_w_pt, target_h_pt) * zoom
        cap_px = max(max_dim * 2, 3200)
        if max_side > cap_px and max_side > 0:
          zoom *= cap_px / max_side
        est_pixels = (target_w_pt * zoom) * (target_h_pt * zoom)
        if est_pixels > MAX_IMAGE_PIXELS_CAP and est_pixels > 0:
          zoom *= math.sqrt(MAX_IMAGE_PIXELS_CAP / est_pixels)
        bitmap = pg.render(scale=zoom, crop=crop_tuple)
        try:
          pil_img = bitmap.to_pil()
          out_w, out_h = pil_img.size
          buf = io.BytesIO()
          pil_img.save(buf, format="PNG")
          png_bytes = buf.getvalue()
        finally:
          bitmap.close()
        return png_bytes, {
            "ok": True,
            "kind": "pdf",
            "page": page,
            "pages": pages,
            "orig_w": out_w,
            "orig_h": out_h,
            "already_cropped": already_cropped,
        }
      finally:
        pg.close()
    finally:
      doc.close()

  @staticmethod
  def _encode_image_bytes(
      data: bytes,
      *,
      crop: list[float] | None,
      max_dim: int,
      already_cropped: bool = False,
  ) -> tuple[bytes, str, int, int, tuple[int, int]]:
    """Crops, resizes, and compresses image bytes safely below size caps."""
    if _PILImage is None:
      mime = Agent._detect_image_mime(data)
      if mime not in ("image/png", "image/jpeg", "image/gif", "image/webp"):
        raise ValueError("Pillow not installed and image format requires conversion")
      if crop is not None and not already_cropped:
        raise ValueError("Pillow not installed; crop requires PIL")
      if len(data) > MAX_VIEW_IMAGE_BYTES + 300_000:
        raise ValueError(f"Image too large ({len(data)} bytes) without Pillow")
      return data, mime, 0, 0, (0, 0)

    with _PILImage.open(io.BytesIO(data)) as raw_im:
      hdr_w, hdr_h = raw_im.size
      if hdr_w * hdr_h > MAX_IMAGE_PIXELS_CAP:
        raise ValueError(
            f"image pixel count {hdr_w}x{hdr_h} exceeds safe limit"
            f" ({MAX_IMAGE_PIXELS_CAP} px)"
        )
      src_fmt = (raw_im.format or "").upper()
      im = _PILImageOps.exif_transpose(raw_im)
      orig_w, orig_h = im.size
      if crop is not None and not already_cropped:
        px0, py0, px1, py1 = Agent._clamp_crop_box(crop, orig_w, orig_h)
        im = im.crop((px0, py0, px1, py1))

      w, h = im.size
      if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        im = im.resize(
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            _PILImage.Resampling.LANCZOS,
        )
        w, h = im.size

      # Prefer lossless PNG for CAD/drawing clarity when compact
      if src_fmt != "JPEG":
        buf = io.BytesIO()
        im.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()
        if len(png_bytes) <= PNG_PREFERRED_MAX_BYTES:
          return png_bytes, "image/png", w, h, (orig_w, orig_h)

      # Composite onto white RGB and encode JPEG, stepping quality/size if needed
      rgb = im
      if rgb.mode in ("RGBA", "LA") or (
          rgb.mode == "P" and "transparency" in rgb.info
      ):
        rgba = rgb.convert("RGBA")
        bg = _PILImage.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        rgb = bg
      elif rgb.mode != "RGB":
        rgb = rgb.convert("RGB")

      cur = rgb
      out = b""
      for dim_cap in (max_dim, min(max_dim, 1200)):
        if max(cur.size) > dim_cap:
          sc = dim_cap / float(max(cur.size))
          cur = cur.resize(
              (
                  max(1, int(round(cur.size[0] * sc))),
                  max(1, int(round(cur.size[1] * sc))),
              ),
              _PILImage.Resampling.LANCZOS,
          )
        for q in (85, 75, 65):
          buf = io.BytesIO()
          cur.save(buf, format="JPEG", quality=q, optimize=True)
          out = buf.getvalue()
          if len(out) <= MAX_VIEW_IMAGE_BYTES:
            return out, "image/jpeg", cur.size[0], cur.size[1], (orig_w, orig_h)
      return out, "image/jpeg", cur.size[0], cur.size[1], (orig_w, orig_h)

  async def _render_in_container(
      self,
      resolved: str,
      *,
      page: int,
      crop: list[float] | None,
      max_dim: int,
      dpi: int,
      is_pdf: bool,
  ) -> tuple[bytes, dict[str, Any]]:
    """Renders an oversized PDF/raster inside task container with isolated /tmp cleanup."""
    payload = r"""
import json, math, os, re, shutil, subprocess, sys, tempfile
cfg = json.loads(sys.argv[1])
src = cfg["path"]
if not os.path.exists(src):
    print(json.dumps({"ok": False, "error": f"file not found: {src}"}))
    sys.exit(0)
page = cfg["page"]
dpi = cfg["dpi"]
max_dim = cfg["max_dim"]
crop = cfg["crop"]
is_pdf = cfg["is_pdf"]
if not is_pdf:
    with open(src, "rb") as fh:
        is_pdf = fh.read(5) == b"%PDF-"
tmp_dir = tempfile.mkdtemp(dir="/tmp", prefix="hl_view_")
out_path = os.path.join(tmp_dir, "render.png")
def _clamp(c, ow, oh):
    x0, y0, x1, y1 = c
    if all(0.0 <= v <= 1.0 for v in c):
        px0, py0, px1, py1 = int(round(x0*ow)), int(round(y0*oh)), int(round(x1*ow)), int(round(y1*oh))
    else:
        px0, py0, px1, py1 = max(0, min(ow, int(round(x0)))), max(0, min(oh, int(round(y0)))), max(0, min(ow, int(round(x1)))), max(0, min(oh, int(round(y1))))
    if px1 - px0 < 4 or py1 - py0 < 4:
        raise ValueError(f"crop box ({px0},{py0},{px1},{py1}) smaller than 4x4 px")
    return px0, py0, px1, py1
try:
    if is_pdf:
        try:
            import pypdfium2
            doc = pypdfium2.PdfDocument(src)
            try:
                pages = len(doc)
                if page < 1 or page > pages:
                    print(json.dumps({"ok": False, "error": f"page {page} out of range 1..{pages}"}))
                    sys.exit(0)
                pg = doc[page - 1]
                try:
                    w_pt, h_pt = pg.get_size()
                    zoom = dpi / 72.0
                    fw, fh = max(1, int(round(w_pt * zoom))), max(1, int(round(h_pt * zoom)))
                    already_cropped = False
                    crop_t = (0.0, 0.0, 0.0, 0.0)
                    tw_pt, th_pt = w_pt, h_pt
                    if crop:
                        px0, py0, px1, py1 = _clamp(crop, fw, fh)
                        lp, rp = (px0 / fw) * w_pt, ((fw - px1) / fw) * w_pt
                        tp, bp = (py0 / fh) * h_pt, ((fh - py1) / fh) * h_pt
                        tw_pt, th_pt = max(1e-3, w_pt - lp - rp), max(1e-3, h_pt - tp - bp)
                        crop_t = (lp, bp, rp, tp)
                        already_cropped = True
                    max_side = max(tw_pt, th_pt) * zoom
                    cap_px = max(max_dim * 2, 3200)
                    if max_side > cap_px and max_side > 0:
                        zoom *= cap_px / max_side
                    est_px = (tw_pt * zoom) * (th_pt * zoom)
                    if est_px > 25_000_000 and est_px > 0:
                        zoom *= math.sqrt(25_000_000 / est_px)
                    bm = pg.render(scale=zoom, crop=crop_t)
                    try:
                        im = bm.to_pil()
                        ow, oh = im.size
                        im.save(out_path, format="PNG")
                        if os.path.getsize(out_path) > 8_500_000:
                            out_jpg = os.path.join(tmp_dir, "render.jpg")
                            im.convert("RGB").save(out_jpg, format="JPEG", quality=80)
                            out_path = out_jpg
                    finally:
                        bm.close()
                    print(json.dumps({"ok": True, "kind": "pdf", "tmp": out_path, "tmp_dir": tmp_dir,
                                      "page": page, "pages": pages, "orig_w": ow, "orig_h": oh,
                                      "already_cropped": already_cropped}))
                    sys.exit(0)
                finally:
                    pg.close()
            finally:
                doc.close()
        except ImportError:
            pass
        if shutil.which("pdftoppm"):
            eff_dpi = dpi
            pages = None
            if shutil.which("pdfinfo"):
                pi = subprocess.run(["pdfinfo", src], capture_output=True, text=True, timeout=15)
                mp = re.search(r"Pages:\s+(\d+)", pi.stdout or "")
                if mp: pages = int(mp.group(1))
                ms = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", pi.stdout or "")
                if ms:
                    pw_pt, ph_pt = float(ms.group(1)), float(ms.group(2))
                    max_pt = max(pw_pt, ph_pt)
                    if max_pt > 0 and (max_pt * eff_dpi / 72.0) > 4000:
                        eff_dpi = max(72, int(4000 * 72.0 / max_pt))
            stem = os.path.join(tmp_dir, "render")
            r = subprocess.run(["pdftoppm", "-png", "-r", str(eff_dpi), "-f", str(page), "-l", str(page),
                                "-singlefile", src, stem], capture_output=True, text=True, timeout=45)
            if r.returncode == 0 and os.path.exists(out_path):
                print(json.dumps({"ok": True, "kind": "pdf", "tmp": out_path, "tmp_dir": tmp_dir,
                                  "page": page, "pages": pages, "already_cropped": False}))
                sys.exit(0)
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print(json.dumps({"ok": False, "error": "neither pypdfium2 nor pdftoppm available to render PDF"}))
        sys.exit(0)
    else:
        try:
            from PIL import Image, ImageOps
            Image.MAX_IMAGE_PIXELS = 40_000_000
            with Image.open(src) as raw:
                if raw.size[0] * raw.size[1] > 40_000_000:
                    raise ValueError(f"raster {raw.size} exceeds 40MP pixel cap")
                im = ImageOps.exif_transpose(raw)
                ow, oh = im.size
                already_cropped = False
                if crop:
                    box = _clamp(crop, ow, oh)
                    im = im.crop(box)
                    already_cropped = True
                if max(im.size) > max_dim:
                    sc = max_dim / float(max(im.size))
                    im = im.resize((max(1, int(im.size[0]*sc)), max(1, int(im.size[1]*sc))), Image.Resampling.LANCZOS)
                im.save(out_path, format="PNG", optimize=True)
                if os.path.getsize(out_path) > 8_500_000:
                    out_jpg = os.path.join(tmp_dir, "render.jpg")
                    im.convert("RGB").save(out_jpg, format="JPEG", quality=80, optimize=True)
                    out_path = out_jpg
                print(json.dumps({"ok": True, "kind": "raster", "tmp": out_path, "tmp_dir": tmp_dir,
                                  "page": None, "pages": None, "orig_w": ow, "orig_h": oh,
                                  "already_cropped": already_cropped}))
        except Exception as exc:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            print(json.dumps({"ok": False, "error": f"oversized raster render failed: {exc}"}))
except Exception as exc:
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(json.dumps({"ok": False, "error": f"render failed: {exc}"}))
"""
    cfg = {
        "path": resolved,
        "page": page,
        "crop": crop,
        "max_dim": max_dim,
        "dpi": dpi,
        "is_pdf": is_pdf,
    }
    sb64 = base64.b64encode(payload.encode("utf-8")).decode("ascii")
    cb64 = base64.b64encode(json.dumps(cfg, allow_nan=False).encode("utf-8")).decode("ascii")
    cmd = (
        "PYTHONDONTWRITEBYTECODE=1 python3 -c \"import base64,sys;"
        f"sys.argv=['hl_view',base64.b64decode('{cb64}').decode()];"
        f"exec(base64.b64decode('{sb64}').decode())\""
    )
    left = self.session.time_left()
    if left is not None and left - self.finish_margin <= 5:
      raise ValueError("insufficient phase time remaining for image render")
    to_sec = 60 if left is None else min(60, max(5, int(left - self.finish_margin)))
    res = await self.session.exec(cmd, to_sec)
    raw_out = (res.get("output") or "").strip()
    meta: dict[str, Any] = {}
    for line in reversed(raw_out.splitlines()):
      line = line.strip()
      if line.startswith("{") and line.endswith("}"):
        try:
          meta = json.loads(line)
          break
        except ValueError:
          pass
    if not meta.get("ok"):
      raise ValueError(meta.get("error") or f"render failed: {raw_out[:240]}")
    tmp_dir = meta.get("tmp_dir")
    try:
      data = await self.session.read_file(meta["tmp"])
    finally:
      if isinstance(tmp_dir, str) and tmp_dir.startswith("/tmp/hl_view_"):
        try:
          await self.session.exec(f"rm -rf -- {json.dumps(tmp_dir)}", 5)
        except Exception:  # pylint: disable=broad-exception-caught
          pass
    return data, meta

  async def view_image(
      self,
      path: str,
      page: int | None = None,
      crop: list[float] | None = None,
      max_dim: int = 1600,
      dpi: int = 150,
  ) -> str:
    """Reads an image or renders a PDF page and queues it for multimodal input."""
    if not self.vision_supported:
      return (
          "error: the model endpoint does not support image inputs; inspect"
          " files via bash/python3 instead."
      )
    if not isinstance(path, str) or not path.strip():
      return "error: view_image requires a non-empty 'path' string."
    if page is not None:
      if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        return "error: page must be a positive integer (>= 1)."
    if isinstance(max_dim, bool) or not isinstance(max_dim, int):
      return "error: max_dim must be an integer."
    max_dim = max(256, min(3072, max_dim))
    if isinstance(dpi, bool) or not isinstance(dpi, int):
      return "error: dpi must be an integer."
    dpi = max(72, min(350, dpi))
    crop_vals: list[float] | None = None
    if crop is not None:
      if (
          not isinstance(crop, list)
          or len(crop) != 4
          or any(
              isinstance(v, bool)
              or not isinstance(v, (int, float))
              or not math.isfinite(float(v))
              for v in crop
          )
      ):
        return "error: crop must be a 4-number finite array [x0, y0, x1, y1]."
      crop_vals = [float(v) for v in crop]
      if crop_vals[2] <= crop_vals[0] or crop_vals[3] <= crop_vals[1]:
        return "error: crop must satisfy x1 > x0 and y1 > y0."

    # Enforce per-batch and total image cap before doing expensive I/O (H2).
    if len(self._pending_images) >= MAX_ACTIVE_IMAGES:
      return (
          f"error: image batch limit ({MAX_ACTIVE_IMAGES}) reached in one turn;"
          " inspect the queued images first, then call view_image for more."
      )

    resolved = self.path(path.strip())
    is_pdf = resolved.lower().endswith(".pdf") or page is not None
    page_num = page if page is not None else 1
    meta: dict[str, Any] = {"already_cropped": False}
    raw_bytes: bytes | None = None

    # Use structured read_result() when available to distinguish oversize
    # (>10 MB) cleanly from missing/unreadable files (L3).
    read_res: dict[str, Any] | None = None
    if hasattr(self.session, "read_result"):
      read_res = await self.session.read_result(resolved)
      if not read_res.get("ok"):
        return f"error: {read_res.get('error') or f'cannot read {path}'}"
      if read_res.get("truncated"):
        raw_bytes, meta = await self._render_in_container(
            resolved,
            page=page_num,
            crop=crop_vals,
            max_dim=max_dim,
            dpi=dpi,
            is_pdf=is_pdf,
        )
      else:
        candidate = base64.b64decode(read_res.get("content_b64") or "")
        if candidate.startswith(b"%PDF-"):
          is_pdf = True
          if _pdfium is not None:
            raw_bytes, meta = await asyncio.to_thread(
                self._render_pdf_bytes_locally,
                candidate,
                page=page_num,
                crop=crop_vals,
                max_dim=max_dim,
                dpi=dpi,
            )
          else:
            raw_bytes, meta = await self._render_in_container(
                resolved,
                page=page_num,
                crop=crop_vals,
                max_dim=max_dim,
                dpi=dpi,
                is_pdf=True,
            )
        elif page is not None:
          return (
              f"error: page={page} was requested, but {path} is not a PDF"
              " (missing %PDF- header)."
          )
        elif self._detect_image_mime(candidate) is None:
          return (
              f"error: {path} is not a supported raster image or PDF"
              f" ({len(candidate)} bytes). Convert office/CAD files to PDF/PNG"
              " in /tmp first."
          )
        else:
          is_pdf = False
          raw_bytes = candidate
    else:
      # Fallback for mock sessions that implement read_file() only
      if not is_pdf:
        try:
          candidate = await self.session.read_file(resolved)
          if candidate.startswith(b"%PDF-"):
            is_pdf = True
            if _pdfium is not None:
              raw_bytes, meta = await asyncio.to_thread(
                  self._render_pdf_bytes_locally,
                  candidate,
                  page=page_num,
                  crop=crop_vals,
                  max_dim=max_dim,
                  dpi=dpi,
              )
          elif self._detect_image_mime(candidate) is None:
            return (
                f"error: {path} is not a supported raster image or PDF"
                f" ({len(candidate)} bytes). Convert office/CAD files to"
                " PDF/PNG in /tmp first."
            )
          else:
            raw_bytes = candidate
        except taskbridge.TaskError as exc:
          msg_l = str(exc).lower()
          if "over the 10 mb" in msg_l or "too large" in msg_l:
            raw_bytes, meta = await self._render_in_container(
                resolved,
                page=page_num,
                crop=crop_vals,
                max_dim=max_dim,
                dpi=dpi,
                is_pdf=False,
            )
          else:
            raise
      if is_pdf and raw_bytes is None:
        raw_bytes, meta = await self._render_in_container(
            resolved,
            page=page_num,
            crop=crop_vals,
            max_dim=max_dim,
            dpi=dpi,
            is_pdf=True,
        )

    if raw_bytes is None:
      return f"error: failed to load image bytes from {path}"

    out_bytes, mime, w, h, orig_sz = await asyncio.to_thread(
        self._encode_image_bytes,
        raw_bytes,
        crop=crop_vals,
        max_dim=max_dim,
        already_cropped=bool(meta.get("already_cropped")),
    )
    is_pdf_actual = meta.get("kind") == "pdf" or is_pdf
    page_tag = ""
    if is_pdf_actual:
      tot_p = meta.get("pages")
      eff_p = meta.get("page") or page_num
      page_tag = f" page {eff_p}/{tot_p}" if tot_p else f" page {eff_p}"
    crop_tag = f" crop={crop_vals}" if crop_vals else ""
    dims_tag = f"{w}x{h}" if w and h else "raw"
    label = (
        f"{path}{page_tag}{crop_tag} ({dims_tag}, {mime},"
        f" {max(1, len(out_bytes) // 1024)} KB)"
    )

    b64 = base64.b64encode(out_bytes).decode("ascii")
    # Enforce active + pending byte cap at enqueue time (H2).
    pending_b64 = sum(img["b64_len"] for img in self._pending_images)
    if pending_b64 + len(b64) > MAX_ACTIVE_IMAGE_B64_CHARS:
      return (
          f"error: image byte budget ({MAX_ACTIVE_IMAGE_B64_CHARS // 1_000_000}"
          " MB b64) exceeded for this batch; inspect queued images or retry"
          " with smaller max_dim/crop."
      )

    self._pending_images.append({
        "label": label,
        "url": f"data:{mime};base64,{b64}",
        "b64_len": len(b64),
    })
    return f"Image queued for visual inspection: {label}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn.

    Returns:
      List of unread `"tool"` role message dictionaries.
    """
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results.

    First truncates older read tool outputs and strips older read images
    (keeping `KEEP_RECENT_RESULTS` / `COMPACT_KEEP_RECENT_IMAGES` unless
    `force` is `True`). If that is insufficient, summarizes older turns via a
    model call while preserving strict user/assistant role alternation.

    Args:
      force: Whether compaction was triggered by a context-full error.

    Returns:
      `True` if any tool results/images were stripped or turns were summarized.
    """
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    cuts, size = [], max(
        self.estimate_prompt_tokens(), self.prompt_tokens if force else 0
    )
    # 1. Strip older read images first
    evicted_imgs = self.evict_images(
        keep_recent=0 if force else COMPACT_KEEP_RECENT_IMAGES,
        include_unread=False,
    )
    if evicted_imgs:
      size -= evicted_imgs * IMAGE_TOKEN_ESTIMATE

    # 2. Truncate older read tool text outputs
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if force and self.context_window and size <= self.compact_at():
        break
      content = m.get("content")
      if isinstance(content, str) and len(content) > 600 and id(m) not in unread:
        size -= (len(content) - 400) // 4
        m["content"] = (
            content[:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    if cuts or evicted_imgs:
      await self.session.log(
          f"context: cut {len(cuts)} old tool results, evicted {evicted_imgs}"
          " old images"
      )
      self.prompt_tokens = self.estimate_prompt_tokens()
      if (
          not force
          or not self.context_window
          or self.prompt_tokens <= self.compact_at()
      ):
        return True

    cut = len(self.messages) - 6
    # Kept suffix must start on an assistant turn (never orphan tool or user
    # image turns from the preceding assistant call).
    while cut > 3 and self.messages[cut]["role"] in ("tool", "user"):
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts or evicted_imgs)

    # Strip images in the temporary summary prefix, enforce byte cap, and NEVER
    # drop unsummarized turns between an early cap break and `cut`!
    prefix = []
    prefix_chars = 0
    summarized_end = 0
    for idx_m, m in enumerate(self.messages[:cut]):
      item = (
          {**m, "content": _content_as_text(m["content"])}
          if isinstance(m.get("content"), list)
          else dict(m)
      )
      c = item.get("content")
      if isinstance(c, str) and len(c) > 20_000 and prefix_chars > MAX_COMPACT_SUMMARY_CHARS // 2:
        item["content"] = clip(c, 4000)
      add_chars = len(str(item.get("content") or ""))
      if prefix_chars + add_chars > MAX_COMPACT_SUMMARY_CHARS and len(prefix) > 4:
        break
      prefix_chars += add_chars
      prefix.append(item)
      summarized_end = idx_m + 1
    actual_cut = summarized_end
    while actual_cut > 3 and self.messages[actual_cut]["role"] in ("tool", "user"):
      actual_cut -= 1
    if actual_cut < 6:
      return bool(cuts or evicted_imgs)
    prefix = prefix[:actual_cut]
    if prefix and prefix[-1].get("role") == "user":
      prefix.append({"role": "assistant", "content": "(acknowledged)"})
    # Respect shared Retry-After floor before sending compaction summary request.
    nb_wait = self.caps.retry_not_before - time.monotonic()
    if nb_wait > 0.0:
      left_c = self.session.time_left()
      if left_c is not None and left_c - nb_wait < self.finish_margin + 15:
        return bool(cuts or evicted_imgs)
      await asyncio.sleep(nb_wait)
    before_tokens = self.estimate_prompt_tokens()
    try:
      notes = await self.stream(
          prefix + [{"role": "user", "content": SUMMARY_PROMPT}],
          "none",
          self.finish_margin,
          max_output_override=COMPACT_SUMMARY_MAX_OUTPUT,
      )
    except (
        openai.APIError,
        StreamBadRequest,
        StreamCut,
        asyncio.TimeoutError,
    ) as exc:
      ra_c = _parse_retry_after(exc)
      if ra_c is not None and math.isfinite(ra_c) and ra_c > 0:
        self.caps.retry_not_before = max(
            self.caps.retry_not_before, time.monotonic() + ra_c + 0.5
        )
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts or evicted_imgs)
    try:
      left_r = self.session.time_left()
      rep_to = 15.0 if left_r is None else max(1.0, min(15.0, left_r - self.finish_margin))
      await asyncio.wait_for(self.report(notes), timeout=rep_to)
    except (taskbridge.Cancelled, asyncio.CancelledError):
      raise
    except Exception:  # pylint: disable=broad-exception-caught
      pass
    if notes.finish in (None, "content_filter"):
      await self.session.log(
          f"context: notes unusable (finish={notes.finish!r}), keeping original turns"
      )
      return bool(cuts or evicted_imgs)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts or evicted_imgs)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    bridge: list[dict[str, Any]] = []
    if self.messages[:2] and self.messages[1].get("role") == "user":
      bridge.append({
          "role": "assistant",
          "content": "(acknowledged; summarizing progress)",
      })
    bridge.append({
        "role": "user",
        "content": (
            "Your notes on the work so far (earlier "
            "turns were removed to save context):\n"
            + text
        ),
    })
    candidate_messages = self.messages[:2] + bridge + self.messages[actual_cut:]
    cand_tokens = sum(_estimate_message_tokens(m) for m in candidate_messages) + (
        len(json.dumps(self.tools, ensure_ascii=False)) // 4 if self.tools else 0
    )
    if cand_tokens >= before_tokens:
      await self.session.log(
          "context: summary did not shrink prompt; keeping original turns"
      )
      return bool(cuts or evicted_imgs)
    self.messages = candidate_messages
    # Prune _sent_msg_ids to live messages so Python object ID reuse can never misclassify unread turns.
    self._sent_msg_ids &= {id(m) for m in self.messages}
    await self.session.log(f"context: replaced {actual_cut - 2} messages with notes")
    self.prompt_tokens = cand_tokens
    return True

  def cut_unread(self) -> bool:
    """Truncates unread images/tool results as a last resort when context is full."""
    if self.evict_images(keep_recent=0, include_unread=True) > 0:
      return True
    unread = [
        m
        for m in self.unread()
        if isinstance(m.get("content"), str)
        and len(m["content"]) > 2 * UNREAD_KEEP
    ]
    if not unread:
      return False
    share = None
    if self.context_window:
      rest = (
          self.estimate_prompt_tokens()
          - sum(len(m["content"]) for m in unread) // 4
      )
      share = (self.compact_at() - rest) * 4 // len(unread)
    for m in unread:
      size = len(m["content"])
      keep = size // 2 if share is None or share >= size - 100 else share
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer.

  Args:
    session: Active task session.

  Returns:
    The final summary string returned by the agent.
  """
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Agent(session).run()


if __name__ == "__main__":
  taskbridge.run(solve)
