"""Minimal JSON-RPC client for the local Codex app-server.

The app-server is used as a prompt compositor: it turns one object prompt into
four consistent camera-view prompts. HunyuanDiT remains the local image
renderer, so this adapter does not assume that the Codex model can emit image
files itself.
"""

from __future__ import annotations

import json
import os
import re
import select
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


class CodexAppServerError(RuntimeError):
    """Raised when app-server startup or a turn fails."""


_PROMPT_SCHEMA = {
    "type": "object",
    "required": ["front", "left", "back", "right"],
    "properties": {
        view: {"type": "string", "minLength": 1}
        for view in ("front", "left", "back", "right")
    },
    "additionalProperties": False,
}


def _json_error(message: str, response: dict[str, Any]) -> CodexAppServerError:
    error = response.get("error") or {}
    detail = error.get("message") or error.get("data") or message
    return CodexAppServerError(str(detail))


def _extract_json_object(text: str) -> dict[str, Any]:
    candidates = [text.strip()]
    candidates.extend(re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL))
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise CodexAppServerError("Codex app-server returned invalid JSON") from exc
        if isinstance(value, dict):
            return value
    raise CodexAppServerError("Codex app-server did not return a JSON object")


def _validate_prompt_map(value: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for view in ("front", "left", "back", "right"):
        prompt = value.get(view)
        if not isinstance(prompt, str) or not prompt.strip():
            raise CodexAppServerError(f"Codex app-server response is missing the {view} prompt")
        result[view] = prompt.strip()
    return result


def expand_multiview_prompt(prompt: str, cwd: Path | None = None, timeout: float = 180.0) -> dict[str, str]:
    """Ask Codex app-server to create four consistent HunyuanDiT prompts."""

    prompt = prompt.strip()
    if not prompt:
        raise ValueError("prompt must not be empty")

    codex_bin = os.environ.get("HY3D_CODEX_BIN") or shutil.which("codex")
    if not codex_bin:
        raise CodexAppServerError("codex executable was not found; set HY3D_CODEX_BIN")
    workdir = str((cwd or Path.cwd()).resolve())
    request_text = (
        "Create four image-generation prompts for the same single 3D asset. "
        "The images will be rendered separately and sent to Hunyuan3D-2mv. "
        "Keep the object identity, materials, proportions, lighting, and white background identical. "
        "Only the camera direction changes: front, left (90 degrees), back (180 degrees), right (270 degrees). "
        "Use concise English prompts. Do not add text, labels, people, or extra objects. "
        "Return only a JSON object with exactly these string keys: front, left, back, right.\n\n"
        f"Original object prompt: {prompt}"
    )

    process = subprocess.Popen(
        [codex_bin, "app-server", "--listen", "stdio://"],
        cwd=workdir,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    next_id = 0
    agent_text = ""
    thread_id: str | None = None
    turn_id: str | None = None
    stderr_tail: list[str] = []

    def send(method: str, params: dict[str, Any]) -> int:
        nonlocal next_id
        next_id += 1
        if process.stdin is None:
            raise CodexAppServerError("Codex app-server stdin is unavailable")
        process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": next_id, "method": method, "params": params}) + "\n")
        process.stdin.flush()
        return next_id

    try:
        initialize_id = send(
            "initialize",
            {"clientInfo": {"name": "hunyuan3d-web", "version": "0.1.0"}},
        )
        thread_request_id: int | None = None
        turn_request_id: int | None = None
        end_at = time.monotonic() + timeout
        while time.monotonic() < end_at:
            streams = [stream for stream in (process.stdout, process.stderr) if stream is not None]
            ready, _, _ = select.select(streams, [], [], 0.5)
            if not ready:
                if process.poll() is not None:
                    break
                continue
            for stream in ready:
                line = stream.readline()
                if not line:
                    continue
                if stream is process.stderr:
                    stderr_tail.append(line.strip())
                    del stderr_tail[:-8]
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue

                response_id = message.get("id")
                if response_id == initialize_id:
                    if "error" in message:
                        raise _json_error("initialize failed", message)
                    thread_request_id = send(
                        "thread/start",
                        {
                            "cwd": workdir,
                            "approvalPolicy": "never",
                            "sandbox": "read-only",
                            "ephemeral": True,
                        },
                    )
                elif thread_request_id is not None and response_id == thread_request_id:
                    if "error" in message:
                        raise _json_error("thread/start failed", message)
                    thread_id = message.get("result", {}).get("thread", {}).get("id")
                    if not thread_id:
                        raise CodexAppServerError("thread/start returned no thread id")
                    turn_request_id = send(
                        "turn/start",
                        {
                            "threadId": thread_id,
                            "input": [{"type": "text", "text": request_text}],
                            "effort": "low",
                            "outputSchema": _PROMPT_SCHEMA,
                        },
                    )
                elif turn_request_id is not None and response_id == turn_request_id:
                    if "error" in message:
                        raise _json_error("turn/start failed", message)
                    turn_id = message.get("result", {}).get("turn", {}).get("id")
                elif message.get("method") == "item/agentMessage/delta":
                    agent_text += message.get("params", {}).get("delta", "")
                elif message.get("method") == "item/completed":
                    item = message.get("params", {}).get("item", {})
                    if item.get("type") == "agentMessage":
                        agent_text = item.get("text", agent_text)
                elif message.get("method") == "turn/completed":
                    turn = message.get("params", {}).get("turn", {})
                    if turn.get("status") != "completed":
                        raise CodexAppServerError(turn.get("error") or "Codex app-server turn failed")
                    if turn_id is None or turn.get("id") == turn_id:
                        if not agent_text:
                            raise CodexAppServerError("Codex app-server returned no agent message")
                        return _validate_prompt_map(_extract_json_object(agent_text))

        detail = "; ".join(stderr_tail)
        raise CodexAppServerError(
            "Codex app-server timed out" if time.monotonic() >= end_at else (detail or "Codex app-server exited")
        )
    finally:
        if process.stdin is not None:
            process.stdin.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
