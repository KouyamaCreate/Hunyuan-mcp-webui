"""Native Codex app-server Image Gen client.

The client intentionally owns only the app-server transport and image-result
materialization. Job orchestration lives in :mod:`worker` so it can be tested
without starting Codex.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .models import GeneratedImage


BACKGROUND_INSTRUCTION = (
    "Prefer a transparent background. If alpha is unavailable, use a pure white background. "
    "Do not include a floor, table, platform, horizon line, environment, or cast shadow. "
    "Show exactly one complete object with clean edges and no extra props."
)


class CodexAppServerError(RuntimeError):
    """Raised when app-server startup, transport, or a turn fails."""


class CodexImageGenerationError(CodexAppServerError):
    """Raised when a completed turn has no usable image."""


def _json_rpc_error(message: str, response: dict[str, Any]) -> CodexAppServerError:
    error = response.get("error") or {}
    detail = error.get("message") or error.get("data") or message
    return CodexAppServerError(str(detail))


def _image_mime_type(payload: bytes) -> str | None:
    if payload.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if payload.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if payload.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return "image/webp"
    if payload.startswith(b"BM"):
        return "image/bmp"
    return None


def _path_from_value(value: str, *, cwd: Path | None) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute() and cwd is not None:
        path = cwd / path
    return path.resolve()


def _decode_base64_result(value: str) -> tuple[bytes, str] | None:
    result = value.strip()
    mime_type = "image/png"
    payload = result
    if result.startswith("data:image/") and "," in result:
        header, payload = result.split(",", 1)
        mime_type = header.split(";", 1)[0][5:] or mime_type
    payload = "".join(payload.split())
    try:
        decoded = base64.b64decode(payload, validate=True)
    except (ValueError, binascii.Error):
        return None
    detected_mime = _image_mime_type(decoded)
    if detected_mime is None:
        return None
    return decoded, detected_mime or mime_type


def materialize_image_result(
    saved_path: str | None,
    result: Any,
    output_path: str | Path,
    *,
    cwd: str | Path | None = None,
) -> GeneratedImage:
    """Save an app-server image from ``savedPath`` or base64 ``result``.

    ``savedPath`` is preferred when it points to a readable file. If it is
    unavailable, ``result`` may be a data URI, raw base64 image, or a path
    string supplied by an app-server version. The two paths mirror the native
    Image Gen item variants observed in the reference client.
    """

    target = Path(output_path).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    cwd_path = Path(cwd).expanduser().resolve() if cwd is not None else None

    if saved_path:
        source = _path_from_value(saved_path, cwd=cwd_path)
        if source.is_file():
            shutil.copy2(source, target)
            mime_type = _image_mime_type(target.read_bytes())
            if mime_type:
                return GeneratedImage.from_file(target, source="savedPath", mime_type=mime_type)

    if isinstance(result, dict):
        nested = result.get("result") or result.get("data") or result.get("base64")
        if isinstance(nested, str):
            result = nested

    if isinstance(result, str) and result.strip():
        try:
            result_path = _path_from_value(result, cwd=cwd_path)
            is_file = result_path.is_file()
        except (OSError, ValueError):
            result_path = None
            is_file = False
        if is_file and result_path is not None:
            shutil.copy2(result_path, target)
            mime_type = _image_mime_type(target.read_bytes())
            if mime_type:
                return GeneratedImage.from_file(target, source="resultPath", mime_type=mime_type)

        decoded = _decode_base64_result(result)
        if decoded is not None:
            payload, mime_type = decoded
            target.write_bytes(payload)
            return GeneratedImage.from_file(target, source="base64_result", mime_type=mime_type)

    raise CodexImageGenerationError(
        "Codex app-server completed image generation without a readable image result or savedPath"
    )


class CodexAppServerClient:
    """Small JSON-RPC client for one native Image Gen turn."""

    def __init__(
        self,
        *,
        codex_bin: str | None = None,
        cwd: str | Path | None = None,
        client_name: str = "hunyuan3d-image-worker",
    ) -> None:
        self.codex_bin = codex_bin or os.environ.get("HY3D_CODEX_BIN") or shutil.which("codex")
        self.cwd = Path(cwd or Path.cwd()).expanduser().resolve()
        self.client_name = client_name

    def health_check(self) -> dict[str, Any]:
        """Check local executable availability without generating an image."""

        response: dict[str, Any] = {
            "worker": self.client_name,
            "provider": "codex_app_server_native_image_gen",
            "codexAvailable": bool(self.codex_bin),
            "codexPath": self.codex_bin,
            "status": "ok" if self.codex_bin else "unhealthy",
        }
        if not self.codex_bin:
            response["message"] = "codex executable was not found; set HY3D_CODEX_BIN"
            return response
        try:
            completed = subprocess.run(
                [self.codex_bin, "--version"],
                cwd=str(self.cwd),
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            response["status"] = "unhealthy"
            response["message"] = f"unable to execute codex: {exc}"
            return response
        version = (completed.stdout or completed.stderr).strip().splitlines()
        if version:
            response["codexVersion"] = version[0]
        if completed.returncode != 0:
            response["status"] = "unhealthy"
            response["message"] = (completed.stderr or completed.stdout).strip() or "codex --version failed"
        return response

    def generate_image(
        self,
        prompt: str,
        output_path: str | Path,
        *,
        model: str | None = None,
        reference_image: str | Path | None = None,
        timeout: float = 300.0,
    ) -> GeneratedImage:
        """Generate one image via the app-server's native Image Gen item."""

        prompt = prompt.strip()
        if not prompt:
            raise ValueError("prompt must not be empty")
        if not self.codex_bin:
            raise CodexImageGenerationError("codex executable was not found; set HY3D_CODEX_BIN")
        if not self.cwd.is_dir():
            raise CodexAppServerError(f"app-server cwd does not exist: {self.cwd}")

        reference = Path(reference_image).expanduser().resolve() if reference_image else None
        if reference is not None and not reference.is_file():
            raise FileNotFoundError(f"reference image was not found: {reference}")

        image_request = (
            "Use the native Codex Image Gen capability. Generate exactly one image; "
            "do not merely describe it. Return the generated image.\n"
            f"{BACKGROUND_INSTRUCTION}\n"
            f"Image brief: {prompt}"
        )
        input_items: list[dict[str, str]] = [{"type": "text", "text": image_request}]
        if reference is not None:
            image_request += (
                "\nUse the attached reference image as the exact same object and change only the requested camera view."
            )
            input_items[0]["text"] = image_request
            input_items.append({"type": "localImage", "path": str(reference)})

        process = subprocess.Popen(
            [self.codex_bin, "app-server", "--listen", "stdio://"],
            cwd=str(self.cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        next_id = 0
        initialize_id: int | None = None
        thread_request_id: int | None = None
        turn_request_id: int | None = None
        turn_id: str | None = None
        saved_path: str | None = None
        result: Any = None
        stderr_tail: list[str] = []
        stream_events: queue.Queue[tuple[str, str | None]] = queue.Queue()

        def pump_stream(label: str, stream: Any) -> None:
            if stream is None:
                return
            try:
                for line in stream:
                    stream_events.put((label, line))
            finally:
                stream_events.put((label, None))

        threading.Thread(target=pump_stream, args=("stdout", process.stdout), daemon=True).start()
        threading.Thread(target=pump_stream, args=("stderr", process.stderr), daemon=True).start()

        def send(method: str, params: dict[str, Any]) -> int:
            nonlocal next_id
            next_id += 1
            if process.stdin is None:
                raise CodexAppServerError("app-server stdin is unavailable")
            payload = {"jsonrpc": "2.0", "id": next_id, "method": method, "params": params}
            process.stdin.write(json.dumps(payload) + "\n")
            process.stdin.flush()
            return next_id

        def materialize() -> GeneratedImage:
            return materialize_image_result(
                saved_path,
                result,
                output_path,
                cwd=self.cwd,
            )

        try:
            initialize_id = send(
                "initialize",
                {"clientInfo": {"name": self.client_name, "version": "0.1.0"}},
            )
            end_at = time.monotonic() + timeout
            while time.monotonic() < end_at:
                try:
                    stream_name, line = stream_events.get(timeout=0.5)
                except queue.Empty:
                    if process.poll() is not None and stream_events.empty():
                        break
                    continue
                if line is None:
                    if process.poll() is not None and stream_events.empty():
                        break
                    continue
                if stream_name == "stderr":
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
                        raise _json_rpc_error("initialize failed", message)
                    thread_params: dict[str, Any] = {
                        "cwd": str(self.cwd),
                        "approvalPolicy": "never",
                        "sandbox": "read-only",
                        "ephemeral": True,
                    }
                    if model:
                        thread_params["model"] = model
                    thread_request_id = send("thread/start", thread_params)
                elif thread_request_id is not None and response_id == thread_request_id:
                    if "error" in message:
                        raise _json_rpc_error("thread/start failed", message)
                    thread_id = message.get("result", {}).get("thread", {}).get("id")
                    if not thread_id:
                        raise CodexAppServerError("thread/start returned no thread id")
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
                        raise _json_rpc_error("turn/start failed", message)
                    turn_id = message.get("result", {}).get("turn", {}).get("id")
                elif message.get("method") == "item/completed":
                    item = message.get("params", {}).get("item", {})
                    if item.get("type") in {"imageGeneration", "image_generation_call"}:
                        saved_path = item.get("savedPath") or item.get("saved_path")
                        result = item.get("result")
                        if saved_path or result:
                            return materialize()
                elif message.get("method") == "turn/completed":
                    turn = message.get("params", {}).get("turn", {})
                    if turn.get("status") != "completed":
                        raise CodexImageGenerationError(turn.get("error") or "Codex image turn failed")
                    if turn_id is None or turn.get("id") == turn_id:
                        return materialize()

            detail = "; ".join(stderr_tail)
            if time.monotonic() >= end_at:
                raise CodexImageGenerationError("Codex app-server timed out")
            raise CodexImageGenerationError(detail or "Codex app-server exited without an image")
        finally:
            if process.stdin is not None:
                process.stdin.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
