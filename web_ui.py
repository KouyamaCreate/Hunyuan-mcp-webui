"""Local browser UI and job API for Hunyuan-mcp-webui on Apple Silicon."""

from __future__ import annotations

import os
import json
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from PIL import Image

from codex_app_server_client import (
    CodexAppServerError,
    generate_codex_image,
    generate_codex_multiview_images,
)
from mcp_server import generate_shape, generate_shape_from_views, prepare_shape_image


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
JOBS_ROOT = Path(os.environ.get("HY3D_WEB_JOBS", str(ROOT / "web_jobs"))).expanduser().resolve()
JOBS_ROOT.mkdir(parents=True, exist_ok=True)

SHAPE_MODEL = os.environ.get("HY3D_SHAPE_MODEL", "tencent/Hunyuan3D-2.1")
SHAPE_SUBFOLDER = os.environ.get("HY3D_SHAPE_SUBFOLDER", "hunyuan3d-dit-v2-1")
MV_MODEL = os.environ.get("HY3D_MV_MODEL", "tencent/Hunyuan3D-2mv")
MV_SUBFOLDER = os.environ.get("HY3D_MV_SUBFOLDER", "hunyuan3d-dit-v2-mv")
CODEX_IMAGE_MODEL = os.environ.get("HY3D_CODEX_IMAGE_MODEL") or None
T2I_MODEL = os.environ.get(
    "HY3D_T2I_MODEL", "Tencent-Hunyuan/HunyuanDiT-v1.1-Diffusers-Distilled"
)
DEVICE = os.environ.get("HY3D_DEVICE", "auto")

SHAPE_PROFILES = {
    "balanced": {"steps": 30, "octree_resolution": 256, "num_chunks": 20000},
    "quality": {"steps": 50, "octree_resolution": 384, "num_chunks": 20000},
    "preview": {"steps": 15, "octree_resolution": 192, "num_chunks": 20000},
}
DEFAULT_SHAPE_PROFILE = "balanced"

app = FastAPI(title="Hunyuan-mcp-webui", version="0.1.0")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hunyuan3d-web")
_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.RLock()
_t2i_lock = threading.RLock()
_t2i_worker: Any = None

VIEW_NAMES = ("front", "left", "back", "right")


def _set_job(job_id: str, **changes: Any) -> None:
    with _jobs_lock:
        if job_id in _jobs:
            _jobs[job_id].update(changes)
            _persist_job(_jobs[job_id])


def _persist_job(job: dict[str, Any]) -> None:
    """Persist job metadata so completed files survive a Web UI restart."""

    job_dir = Path(job["job_dir"])
    metadata_path = job_dir / "job.json"
    temporary_path = job_dir / "job.json.tmp"
    try:
        temporary_path.write_text(
            json.dumps(job, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        temporary_path.replace(metadata_path)
    except OSError:
        # Generation and download should continue even if metadata persistence
        # is unavailable (for example, on a read-only custom job directory).
        temporary_path.unlink(missing_ok=True)


def _infer_view_paths(job_dir: Path) -> dict[str, str]:
    paths: dict[str, str] = {}
    if (job_dir / "generated.png").is_file():
        paths["input"] = str(job_dir / "generated.png")
    elif (job_dir / "input.png").is_file():
        paths["input"] = str(job_dir / "input.png")
    for view_name in VIEW_NAMES:
        view_path = job_dir / f"{view_name}.png"
        if view_path.is_file():
            paths[view_name] = str(view_path)
    shape_input = job_dir / "shape_input.png"
    if shape_input.is_file():
        paths["shape_input"] = str(shape_input)
    return paths


def _restore_completed_jobs() -> None:
    """Recover completed jobs after a process restart."""

    for job_dir in JOBS_ROOT.iterdir():
        if not job_dir.is_dir():
            continue
        output_path = job_dir / "model.glb"
        if not output_path.is_file():
            continue

        job: dict[str, Any] = {}
        metadata_path = job_dir / "job.json"
        if metadata_path.is_file():
            try:
                loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    job = loaded
            except (OSError, json.JSONDecodeError):
                job = {}

        view_paths = job.get("view_paths") if isinstance(job.get("view_paths"), dict) else {}
        view_paths = {
            name: str(path)
            for name, path in view_paths.items()
            if isinstance(path, str) and Path(path).is_file()
        }
        if not view_paths:
            view_paths = _infer_view_paths(job_dir)

        mode = job.get("mode")
        if mode not in {"image", "text_single", "text_multiview"}:
            mode = "text_single" if (job_dir / "generated.png").is_file() else "image"
        job.update(
            {
                "job_id": job_dir.name,
                "status": "completed",
                "stage": "completed",
                "progress": 100,
                "message": "完了しました",
                "mode": mode,
                "job_dir": str(job_dir),
                "input_path": job.get("input_path"),
                "view_paths": view_paths,
                "output_path": str(output_path),
                "created_at": job.get("created_at", output_path.stat().st_mtime),
            }
        )
        with _jobs_lock:
            _jobs[job_dir.name] = job
        _persist_job(job)


_restore_completed_jobs()


def _public_job(job: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in job.items() if key not in {"job_dir", "input_path", "view_paths", "output_path"}}
    if job.get("view_paths"):
        result["view_urls"] = {
            name: f"/api/jobs/{job['job_id']}/views/{name}" for name in job["view_paths"]
        }
    if job.get("output_path") and job.get("status") == "completed":
        result["output_url"] = f"/api/jobs/{job['job_id']}/file"
    return result


def _get_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        job = _jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        return job


def _local_view_prompts(prompt: str) -> dict[str, str]:
    base = prompt.strip()
    return {
        "front": f"{base}, front view, centered orthographic product render",
        "left": f"{base}, left side view, centered orthographic product render",
        "back": f"{base}, back view, centered orthographic product render",
        "right": f"{base}, right side view, centered orthographic product render",
    }


def _codex_failure_message(exc: CodexAppServerError) -> str:
    detail = str(exc)
    if "gpt-image-2" in detail and "ChatGPT account" in detail:
        return (
            "明示指定したgpt-image-2はChatGPTアカウント認証のCodexでは利用できません。"
            "HY3D_CODEX_IMAGE_MODELを未設定にしてCodex native Image Genを使うか、ローカルHunyuanDiTを選択してください。"
        )
    return "Codex app-serverの画像生成に失敗しました"


def _get_t2i_worker() -> Any:
    global _t2i_worker
    with _t2i_lock:
        if _t2i_worker is None:
            from hy3dgen.text2image import HunyuanDiTPipeline

            _t2i_worker = HunyuanDiTPipeline(T2I_MODEL, device=DEVICE)
        return _t2i_worker


def _save_uploaded_image(upload: UploadFile, path: Path) -> None:
    raw = upload.file.read()
    if not raw:
        raise ValueError("uploaded image is empty")
    try:
        from io import BytesIO

        image = Image.open(BytesIO(raw)).convert("RGBA")
    except Exception as exc:
        raise ValueError("uploaded file is not a readable image") from exc
    image.save(path, format="PNG")


def _run_job(job_id: str) -> None:
    with _jobs_lock:
        job = _jobs[job_id]
    try:
        _set_job(job_id, status="running")
        job_dir = Path(job["job_dir"])
        if job["mode"] == "image":
            shape_input_path = job_dir / "shape_input.png"
            prepare_shape_image(job["input_path"], shape_input_path)
            _set_job(
                job_id,
                stage="3d_generation",
                progress=15,
                message="背景を除去して3Dモデルを生成しています",
                view_paths={"input": str(job["input_path"]), "shape_input": str(shape_input_path)},
            )
            result = generate_shape(
                image_path=str(shape_input_path),
                output_path=str(job_dir / "model.glb"),
                model_path=SHAPE_MODEL,
                subfolder=SHAPE_SUBFOLDER,
                device=DEVICE,
                steps=job["steps"],
                guidance_scale=job["guidance_scale"],
                seed=job["seed"],
                octree_resolution=job["octree_resolution"],
                num_chunks=job["num_chunks"],
            )
            _set_job(job_id, output_path=result["output_path"], result=result)
        elif job["mode"] == "text_single":
            _set_job(job_id, stage="image_generation", progress=10, message="Codex native Image Genで画像を生成しています")
            image_path = job_dir / "generated.png"
            if job["provider"] == "codex_image_gen":
                generate_codex_image(
                    job["prompt"],
                    image_path,
                    model=CODEX_IMAGE_MODEL,
                    cwd=ROOT,
                )
            else:
                worker = _get_t2i_worker()
                image = worker(
                    job["prompt"],
                    seed=job["seed"],
                    num_inference_steps=job["t2i_steps"],
                    width=job["image_size"],
                    height=job["image_size"],
                )
                image.save(image_path)
            shape_input_path = job_dir / "shape_input.png"
            prepare_shape_image(image_path, shape_input_path)
            view_paths = {"input": str(image_path), "shape_input": str(shape_input_path)}
            _set_job(
                job_id,
                stage="3d_generation",
                progress=50,
                view_paths=view_paths,
                message="背景を除去して3Dモデルを生成しています",
            )
            result = generate_shape(
                image_path=str(shape_input_path),
                output_path=str(job_dir / "model.glb"),
                model_path=SHAPE_MODEL,
                subfolder=SHAPE_SUBFOLDER,
                device=DEVICE,
                steps=job["steps"],
                guidance_scale=job["guidance_scale"],
                seed=job["seed"],
                octree_resolution=job["octree_resolution"],
                num_chunks=job["num_chunks"],
            )
            _set_job(job_id, view_paths=view_paths, output_path=result["output_path"], result=result)
        else:
            _set_job(job_id, stage="image_generation", progress=5, message="多方向画像を生成しています")
            view_paths: dict[str, str]
            if job["provider"] == "codex_image_gen":
                generated = generate_codex_multiview_images(
                    job["prompt"],
                    job_dir,
                    model=CODEX_IMAGE_MODEL,
                    cwd=ROOT,
                )
                view_paths = {name: str(path) for name, path in generated.items()}
                for index, view_name in enumerate(VIEW_NAMES):
                    _set_job(
                        job_id,
                        progress=10 + int((index + 1) * 50 / len(VIEW_NAMES)),
                        view_paths=view_paths,
                        message=f"{view_name}ビューを生成しました（Codex native Image Gen）",
                    )
            else:
                view_prompts = _local_view_prompts(job["prompt"])
                worker = _get_t2i_worker()
                view_paths = {}
                for index, view_name in enumerate(VIEW_NAMES):
                    image = worker(
                        view_prompts[view_name],
                        seed=job["seed"] + index,
                        num_inference_steps=job["t2i_steps"],
                        width=job["image_size"],
                        height=job["image_size"],
                    )
                    view_path = job_dir / f"{view_name}.png"
                    image.save(view_path)
                    view_paths[view_name] = str(view_path)
                    _set_job(
                        job_id,
                        progress=10 + int((index + 1) * 50 / len(VIEW_NAMES)),
                        view_paths=view_paths,
                        message=f"{view_name}ビューを生成しました（ローカルHunyuanDiT）",
                    )

            prepared_view_paths = {}
            for view_name, view_path in view_paths.items():
                prepared_path = job_dir / f"{view_name}_shape_input.png"
                prepare_shape_image(view_path, prepared_path)
                prepared_view_paths[view_name] = str(prepared_path)

            _set_job(job_id, stage="3d_generation", progress=65, message="背景を除去して多方向画像から3Dモデルを生成しています")
            result = generate_shape_from_views(
                views=prepared_view_paths,
                output_path=str(job_dir / "model.glb"),
                model_path=MV_MODEL,
                subfolder=MV_SUBFOLDER,
                device=DEVICE,
                steps=job["steps"],
                guidance_scale=job["guidance_scale"],
                seed=job["seed"],
                octree_resolution=job["octree_resolution"],
                num_chunks=job["num_chunks"],
            )
            _set_job(job_id, view_paths=view_paths, output_path=result["output_path"], result=result)

        _set_job(job_id, status="completed", stage="completed", progress=100, message="完了しました")
    except CodexAppServerError as exc:
        _set_job(
            job_id,
            status="failed",
            stage="error",
            progress=0,
            message=_codex_failure_message(exc),
            error=str(exc),
        )
    except Exception as exc:  # Surface the original exception to the local UI.
        _set_job(job_id, status="failed", stage="error", progress=0, message="生成に失敗しました", error=str(exc))


@app.get("/", response_class=HTMLResponse)
def index() -> FileResponse:
    return FileResponse(WEB_ROOT / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    import shutil

    return {
        "status": "healthy",
        "device": DEVICE,
        "codex_app_server": bool(os.environ.get("HY3D_CODEX_BIN") or shutil.which("codex")),
        "shape_model": SHAPE_MODEL,
        "multiview_model": MV_MODEL,
        "codex_image_model": CODEX_IMAGE_MODEL or "codex-native-image-gen",
        "t2i_model": T2I_MODEL,
        "remove_background": os.environ.get("HY3D_REMOVE_BACKGROUND", "1").strip().lower()
        not in {"0", "false", "no", "off"},
    }


@app.post("/api/jobs")
async def create_job(
    mode: str = Form("text_multiview"),
    provider: str = Form("codex_image_gpt2"),
    prompt: str = Form(""),
    image: UploadFile | None = File(None),
    steps: int = Form(SHAPE_PROFILES[DEFAULT_SHAPE_PROFILE]["steps"]),
    t2i_steps: int = Form(15),
    image_size: int = Form(768),
    octree_resolution: int = Form(SHAPE_PROFILES[DEFAULT_SHAPE_PROFILE]["octree_resolution"]),
    num_chunks: int = Form(SHAPE_PROFILES[DEFAULT_SHAPE_PROFILE]["num_chunks"]),
    guidance_scale: float = Form(7.5),
    seed: int = Form(1234),
) -> dict[str, Any]:
    if mode == "prompt":
        mode = "text_multiview"
    if mode not in {"image", "text_single", "text_multiview"}:
        raise HTTPException(status_code=400, detail="mode must be image, text_single, or text_multiview")
    if provider in {"codex_app_server", "codex_image_gpt2"}:
        provider = "codex_image_gen"
    if provider not in {"codex_image_gen", "local_hunyuan_dit"}:
        raise HTTPException(status_code=400, detail="unknown prompt provider")
    if mode != "image" and not prompt.strip():
        raise HTTPException(status_code=400, detail="prompt is required")
    if mode == "image" and image is None:
        raise HTTPException(status_code=400, detail="image is required")
    if not 1 <= steps <= 100 or not 1 <= t2i_steps <= 50:
        raise HTTPException(status_code=400, detail="invalid inference steps")
    if image_size not in {512, 768, 1024}:
        raise HTTPException(status_code=400, detail="image_size must be 512, 768, or 1024")
    if not 64 <= octree_resolution <= 512 or num_chunks < 1 or seed < 0:
        raise HTTPException(status_code=400, detail="invalid shape generation parameters")

    job_id = uuid.uuid4().hex[:12]
    job_dir = JOBS_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    input_path: Path | None = None
    if image is not None:
        input_path = job_dir / "input.png"
        try:
            _save_uploaded_image(image, input_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    job: dict[str, Any] = {
        "job_id": job_id,
        "status": "queued",
        "stage": "queued",
        "progress": 0,
        "message": "キューに追加しました",
        "created_at": time.time(),
        "mode": mode,
        "provider": provider if mode != "image" else None,
        "prompt": prompt.strip() if mode != "image" else None,
        "steps": steps,
        "t2i_steps": t2i_steps,
        "image_size": image_size,
        "octree_resolution": octree_resolution,
        "num_chunks": num_chunks,
        "guidance_scale": guidance_scale,
        "seed": seed,
        "job_dir": str(job_dir),
        "input_path": str(input_path) if input_path else None,
        "view_paths": {"input": str(input_path)} if input_path else {},
        "output_path": None,
    }
    with _jobs_lock:
        _jobs[job_id] = job
        _persist_job(job)
    _executor.submit(_run_job, job_id)
    return _public_job(job)


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    return _public_job(_get_job(job_id))


@app.get("/api/jobs/{job_id}/views/{view_name}")
def job_view(job_id: str, view_name: str) -> FileResponse:
    job = _get_job(job_id)
    path = job.get("view_paths", {}).get(view_name)
    if not path or not Path(path).is_file():
        raise HTTPException(status_code=404, detail="view image is not ready")
    return FileResponse(path, media_type="image/png")


@app.get("/api/jobs/{job_id}/file")
def job_file(job_id: str) -> FileResponse:
    job = _get_job(job_id)
    if job.get("status") != "completed" or not job.get("output_path"):
        raise HTTPException(status_code=404, detail="model is not ready")
    return FileResponse(job["output_path"], filename=f"hunyuan3d-{job_id}.glb", media_type="model/gltf-binary")
