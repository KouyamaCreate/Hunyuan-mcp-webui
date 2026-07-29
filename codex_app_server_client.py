"""JSON-RPC client for the local Codex app-server.

The client supports both structured prompt expansion and the app-server's
native image-generation items. The native Image Gen item returns the image as
base64 in ``result``; some app-server versions may instead provide a local
``savedPath``.
"""

from __future__ import annotations

import base64
import binascii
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


class CodexImageGenerationError(CodexAppServerError):
    """Raised when Codex does not return a usable generated image."""


_PROMPT_SCHEMA = {
    "type": "object",
    "required": ["front", "left", "back", "right"],
    "properties": {
        view: {"type": "string", "minLength": 1}
        for view in ("front", "left", "back", "right")
    },
    "additionalProperties": False,
}

_SHAPE_IMAGE_BACKGROUND_INSTRUCTION = (
    "Isolate the object on a transparent background if alpha is supported; otherwise use a pure white background. "
    "Do not include a floor, table, platform, horizon line, environment, or cast shadow. "
    "Show one complete object only, with clean edges and no extra props."
)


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


def _materialize_generated_image(
    saved_path: str | None,
    result: str | None,
    output_path: Path,
) -> Path:
    """Copy an app-server generated image into the current Web UI job."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if saved_path:
        source = Path(saved_path).expanduser()
        if source.is_file():
            shutil.copy2(source, output_path)
            return output_path

    if result:
        payload = result.split(",", 1)[1] if result.startswith("data:image/") and "," in result else result
        try:
            decoded = base64.b64decode(payload, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise CodexImageGenerationError("Codex returned invalid image data") from exc
        if decoded.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF")):
            output_path.write_bytes(decoded)
            return output_path

    if result and not result.startswith("data:image/"):
        result_path = Path(result).expanduser()
        if result_path.is_file():
            shutil.copy2(result_path, output_path)
            return output_path

    raise CodexImageGenerationError(
        "Codex app-server completed image generation without a readable image result or savedPath"
    )


def generate_codex_image(
    prompt: str,
    output_path: str | Path,
    *,
    model: str | None = None,
    reference_image: str | Path | None = None,
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> Path:
    """Generate one image with Codex app-server's native Image Gen capability.

    ``reference_image`` is used for the three non-front multiview renders so
    The app-server selects its available native image generator. The reference
    image is used for the three non-front multiview renders.
    """

    prompt = prompt.strip()
    if not prompt:
        raise ValueError("prompt must not be empty")
    target = Path(output_path).expanduser().resolve()
    reference = Path(reference_image).expanduser().resolve() if reference_image else None
    if reference is not None and not reference.is_file():
        raise FileNotFoundError(f"reference image was not found: {reference}")

    codex_bin = os.environ.get("HY3D_CODEX_BIN") or shutil.which("codex")
    if not codex_bin:
        raise CodexImageGenerationError("codex executable was not found; set HY3D_CODEX_BIN")
    workdir = str((cwd or Path.cwd()).resolve())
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
    thread_request_id: int | None = None
    turn_request_id: int | None = None
    turn_id: str | None = None
    saved_path: str | None = None
    result_text: str | None = None
    stderr_tail: list[str] = []

    def send(method: str, params: dict[str, Any]) -> int:
        nonlocal next_id
        next_id += 1
        if process.stdin is None:
            raise CodexImageGenerationError("Codex app-server stdin is unavailable")
        process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": next_id, "method": method, "params": params}) + "\n")
        process.stdin.flush()
        return next_id

    image_request = (
        "Use the native Codex Image Gen capability. Generate exactly one image; "
        "do not merely describe it. Return the generated image.\n"
        f"{_SHAPE_IMAGE_BACKGROUND_INSTRUCTION}\n"
        f"Image brief: {prompt}"
    )
    if reference is not None:
        image_request += "\nUse the attached reference image as the same object and change only the requested camera view. Keep the isolated background treatment identical."
    input_items: list[dict[str, str]] = [{"type": "text", "text": image_request}]
    if reference is not None:
        input_items.append({"type": "localImage", "path": str(reference)})

    try:
        initialize_id = send(
            "initialize",
            {"clientInfo": {"name": "hunyuan3d-web", "version": "0.2.0"}},
        )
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
                    thread_params: dict[str, Any] = {
                        "cwd": workdir,
                        "approvalPolicy": "never",
                        "sandbox": "read-only",
                        "ephemeral": True,
                    }
                    if model:
                        thread_params["model"] = model
                    thread_request_id = send("thread/start", thread_params)
                elif thread_request_id is not None and response_id == thread_request_id:
                    if "error" in message:
                        raise _json_error("thread/start failed", message)
                    thread_id = message.get("result", {}).get("thread", {}).get("id")
                    if not thread_id:
                        raise CodexImageGenerationError("thread/start returned no thread id")
                    turn_params: dict[str, Any] = {
                        "threadId": thread_id,
                        "input": input_items,
                        "effort": "low",
                    }
                    if model:
                        turn_params["model"] = model
                    turn_request_id = send("turn/start", turn_params)
                elif turn_request_id is not None and response_id == turn_request_id:
                    if "error" in message:
                        raise _json_error("turn/start failed", message)
                    turn_id = message.get("result", {}).get("turn", {}).get("id")
                elif message.get("method") == "item/completed":
                    item = message.get("params", {}).get("item", {})
                    if item.get("type") in {"imageGeneration", "image_generation_call"}:
                        saved_path = item.get("savedPath") or item.get("saved_path")
                        result_text = item.get("result")
                        if saved_path or result_text:
                            return _materialize_generated_image(saved_path, result_text, target)
                elif message.get("method") == "turn/completed":
                    turn = message.get("params", {}).get("turn", {})
                    if turn.get("status") != "completed":
                        raise CodexImageGenerationError(turn.get("error") or "Codex image turn failed")
                    if turn_id is None or turn.get("id") == turn_id:
                        return _materialize_generated_image(saved_path, result_text, target)

        detail = "; ".join(stderr_tail)
        raise CodexImageGenerationError(
            "Codex image generation timed out" if time.monotonic() >= end_at else (detail or "Codex app-server exited")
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


def generate_codex_multiview_images(
    prompt: str,
    output_dir: str | Path,
    *,
    model: str | None = None,
    cwd: Path | None = None,
    timeout: float = 300.0,
) -> dict[str, Path]:
    """Generate consistent front/left/back/right images with native Image Gen."""

    base = prompt.strip()
    if not base:
        raise ValueError("prompt must not be empty")
    job_dir = Path(output_dir).expanduser().resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    prompts = {
        "front": f"{base}. {_SHAPE_IMAGE_BACKGROUND_INSTRUCTION} Camera: front view, centered orthographic studio product render.",
        "left": f"{base}. {_SHAPE_IMAGE_BACKGROUND_INSTRUCTION} Use the reference image as the exact same object. Camera: left side view, 90 degrees, centered orthographic studio product render.",
        "back": f"{base}. {_SHAPE_IMAGE_BACKGROUND_INSTRUCTION} Use the reference image as the exact same object. Camera: back view, 180 degrees, centered orthographic studio product render.",
        "right": f"{base}. {_SHAPE_IMAGE_BACKGROUND_INSTRUCTION} Use the reference image as the exact same object. Camera: right side view, 270 degrees, centered orthographic studio product render.",
    }
    paths: dict[str, Path] = {}
    front = generate_codex_image(
        prompts["front"],
        job_dir / "front.png",
        model=model,
        cwd=cwd,
        timeout=timeout,
    )
    paths["front"] = front
    for view in ("left", "back", "right"):
        paths[view] = generate_codex_image(
            prompts[view],
            job_dir / f"{view}.png",
            model=model,
            reference_image=front,
            cwd=cwd,
            timeout=timeout,
        )
    return paths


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
        "Prefer a transparent background; otherwise use pure white with no floor, table, platform, horizon, or cast shadow. "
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
