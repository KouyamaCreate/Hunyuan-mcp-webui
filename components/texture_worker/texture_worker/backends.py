"""Texture backend implementations.

The real backend is a subprocess-level adapter around an externally configured
Paint 2.1 source tree. The worker repository does not vendor model code or
weights and the mock backend is intentionally deterministic for contract tests.
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import os
import shutil
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import DevicePlan
from .glb import GlbError, geometry_signature, inject_pbr_textures, make_texture_png, pbr_summary, read_glb


class BackendError(RuntimeError):
    """Raised when a backend cannot produce an artifact."""


class PreflightError(BackendError):
    """Raised before model initialization when prerequisites are missing."""


@dataclass
class BackendOutput:
    glb_path: Path
    texture_paths: list[Path] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _module_missing(names: list[str]) -> list[str]:
    return [name for name in names if importlib.util.find_spec(name) is None]


def _hf_snapshot_cached(repo_id: str, allow_patterns: list[str]) -> tuple[bool, str | None]:
    """Check a Hugging Face snapshot without network access or model loading."""

    if Path(repo_id).expanduser().is_dir():
        return True, str(Path(repo_id).expanduser().resolve())
    if importlib.util.find_spec("huggingface_hub") is None:
        return False, "huggingface_hub is not installed"
    try:
        import huggingface_hub

        path = huggingface_hub.snapshot_download(
            repo_id=repo_id,
            allow_patterns=allow_patterns,
            local_files_only=True,
        )
        return True, str(path)
    except Exception as exc:
        return False, str(exc)


class MockTextureBackend:
    name = "mock"

    def preflight(self, options: dict[str, Any], device_plan: DevicePlan | None = None) -> dict[str, Any]:
        return {"ready": True, "loads_model": False, "reason": "deterministic procedural PBR output"}

    def generate(self, mesh_path: Path, image_path: Path, output_path: Path, options: dict[str, Any], device_plan: DevicePlan) -> BackendOutput:
        source = read_glb(mesh_path)
        source_signature = geometry_signature(source)
        seed = f"{source_signature}:{image_path.read_bytes()[:4096].hex()}"
        size = int(options.get("mock_texture_resolution", 4))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        texture_specs = [
            ("albedo", "albedo.png", "sRGB"),
            ("metallic_roughness", "metallic_roughness.png", "linear"),
            ("normal", "normal.png", "linear"),
        ]
        texture_paths: list[Path] = []
        texture_bytes: dict[str, bytes] = {}
        for kind, filename, _color_space in texture_specs:
            payload = make_texture_png(size, size, kind, seed)
            path = output_path.parent / filename
            path.write_bytes(payload)
            texture_paths.append(path)
            texture_bytes[kind] = payload

        inject_pbr_textures(
            mesh_path,
            output_path,
            albedo_png=texture_bytes["albedo"],
            metallic_roughness_png=texture_bytes["metallic_roughness"],
            normal_png=texture_bytes["normal"],
        )
        result_summary = pbr_summary(output_path)
        if not result_summary["is_pbr"]:
            raise BackendError("mock output did not contain required PBR material textures")
        return BackendOutput(
            glb_path=output_path,
            texture_paths=texture_paths,
            metadata={
                "model_id": "mock/procedural-pbr-v1",
                "model_loaded": False,
                "texture_resolution": {"width": size, "height": size},
                "pbr": result_summary,
                "color_spaces": {"albedo": "sRGB", "metallic_roughness": "linear", "normal": "linear"},
                "geometry_source_sha256": source_signature,
            },
        )


class Paint21Backend:
    name = "paint21"

    def _source_root(self, options: dict[str, Any]) -> Path:
        configured = options.get("paint_source") or os.environ.get("HY3DPAINT_SOURCE")
        if not configured:
            raise PreflightError("Paint backend requires options.paint_source or HY3DPAINT_SOURCE")
        return Path(configured).expanduser().resolve()

    def _source_paths(self, options: dict[str, Any]) -> tuple[Path, Path]:
        """Return (project root, hy3dpaint code root).

        Both the source repository root and its ``hy3dpaint`` subdirectory are
        accepted so the adapter matches the inspected legacy launch commands.
        """

        configured = self._source_root(options)
        if (configured / "textureGenPipeline.py").is_file():
            return configured.parent, configured
        return configured, configured / "hy3dpaint"

    def preflight(self, options: dict[str, Any], device_plan: DevicePlan | None = None) -> dict[str, Any]:
        project_root, code_root = self._source_paths(options)
        checks: dict[str, Any] = {
            "source_directory": project_root.is_dir(),
            "texture_pipeline": (code_root / "textureGenPipeline.py").is_file(),
            "paint_config": (code_root / "cfgs" / "hunyuan-paint-pbr.yaml").is_file(),
        }
        ckpt_value = options.get("realesrgan_ckpt") or os.environ.get("HY3D_TEXTURE_REALESRGAN_CKPT")
        ckpt = Path(ckpt_value).expanduser() if ckpt_value else project_root / "ckpt" / "RealESRGAN_x4plus.pth"
        if not ckpt.is_absolute():
            ckpt = project_root / ckpt
        checks["realesrgan_checkpoint"] = str(ckpt)
        checks["realesrgan_checkpoint_present"] = ckpt.is_file()
        required_modules = ["PIL", "numpy", "torch", "diffusers", "transformers", "huggingface_hub", "trimesh", "realesrgan", "basicsr"]
        missing = _module_missing(required_modules)
        checks["missing_python_modules"] = missing
        checks["python_dependencies"] = not missing
        if device_plan is not None:
            checks["device_plan"] = device_plan.as_dict()

        errors: list[str] = []
        for key in ("source_directory", "texture_pipeline", "paint_config", "realesrgan_checkpoint_present", "python_dependencies"):
            if not checks[key]:
                errors.append(f"{key} is not satisfied")
        if options.get("allow_model_download", False):
            checks["model_download_policy"] = "allowed during generate"
        else:
            checks["model_download_policy"] = "blocked during generate; model caches must already exist"
            model_id = options.get("model_id") or os.environ.get("HY3D_TEXTURE_MODEL_ID", "tencent/Hunyuan3D-2.1")
            dino_id = options.get("dino_model_id") or os.environ.get("HY3D_TEXTURE_DINO_MODEL_ID", "facebook/dinov2-giant")
            model_cached, model_location = _hf_snapshot_cached(model_id, ["hunyuan3d-paintpbr-v2-1/*"])
            dino_cached, dino_location = _hf_snapshot_cached(dino_id, ["*.json", "*.safetensors", "*.bin"])
            checks["paint_model_cached"] = model_cached
            checks["paint_model_location_or_error"] = model_location
            checks["dino_model_cached"] = dino_cached
            checks["dino_model_location_or_error"] = dino_location
            if not model_cached:
                errors.append("Paint model cache is unavailable (use --allow-model-download only after approval)")
            if not dino_cached:
                errors.append("DINO model cache is unavailable (use --allow-model-download only after approval)")
        return {
            "ready": not errors,
            "loads_model": True,
            "source": str(self._source_root(options)),
            "checks": checks,
            "errors": errors,
            "low_memory": bool(options.get("low_memory", True)),
        }

    def _import_pipeline(self, root: Path):
        source_textures = str(root)
        if source_textures not in sys.path:
            sys.path.insert(0, source_textures)

        # Apply the source tree's torchvision compatibility patch before Paint
        # imports its custom pipeline modules.
        try:
            fix_module = importlib.import_module("utils.torchvision_fix")
            fix_module.apply_fix()
        except ImportError:
            pass

        texture_module = importlib.import_module("textureGenPipeline")

        # The inspected source imageSuperNet uses self.config in __init__ before
        # assigning it. Patch only the imported class at runtime; the reference
        # project remains untouched.
        super_module = importlib.import_module("utils.image_super_utils")
        source_class = super_module.imageSuperNet

        class PatchedImageSuperNet(source_class):
            def __init__(self, config):
                self.config = config
                super().__init__(config)

        texture_module.imageSuperNet = PatchedImageSuperNet
        return texture_module

    def _macos_model_overlay(self, model_id: str, code_root: Path) -> Path:
        """Link cached weights and replace only the CUDA-fixed dynamic module."""

        import huggingface_hub

        snapshot = Path(
            huggingface_hub.snapshot_download(
                repo_id=model_id,
                allow_patterns=["hunyuan3d-paintpbr-v2-1/*"],
                local_files_only=True,
            )
        )
        source = snapshot / "hunyuan3d-paintpbr-v2-1"
        overlay = Path(
            os.environ.get(
                "HY3D_TEXTURE_MODEL_OVERLAY",
                str(Path.home() / ".cache" / "hy3dgen" / "paint21-macos-v1" / "hunyuan3d-paintpbr-v2-1"),
            )
        ).expanduser()
        patched_attention = code_root / "hunyuanpaintpbr" / "unet" / "attn_processor.py"
        if not source.is_dir() or not patched_attention.is_file():
            raise PreflightError("Paint model overlay source or Mac attention patch is missing")
        for source_path in source.rglob("*"):
            relative = source_path.relative_to(source)
            target = overlay / relative
            if source_path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if relative.as_posix() == "unet/attn_processor.py":
                shutil.copy2(patched_attention, target)
                continue
            resolved = source_path.resolve()
            if target.is_symlink() and target.resolve() == resolved:
                continue
            if target.exists() or target.is_symlink():
                target.unlink()
            target.symlink_to(resolved)
        return overlay

    @contextlib.contextmanager
    def _source_context(self, root: Path):
        previous = Path.cwd()
        os.chdir(root)
        try:
            yield
        finally:
            os.chdir(previous)

    def generate(self, mesh_path: Path, image_path: Path, output_path: Path, options: dict[str, Any], device_plan: DevicePlan) -> BackendOutput:
        preflight = self.preflight(options, device_plan)
        if not preflight["ready"]:
            errors = "; ".join(preflight["errors"])
            raise PreflightError(f"Paint preflight failed: {errors}")

        project_root, code_root = self._source_paths(options)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        obj_path = output_path.with_suffix(".obj")
        model_id = options.get("model_id") or os.environ.get("HY3D_TEXTURE_MODEL_ID", "tencent/Hunyuan3D-2.1")
        resolution = int(options.get("resolution", 512))
        multiview_resolution = int(
            options.get(
                "multiview_resolution",
                320 if device_plan.model_device == "mps" else resolution,
            )
        )
        max_num_view = int(options.get("max_num_view", 6))

        previous_offline = os.environ.get("HF_HUB_OFFLINE")
        if not options.get("allow_model_download", False):
            os.environ["HF_HUB_OFFLINE"] = "1"
        with self._source_context(project_root):
            try:
                texture_module = self._import_pipeline(code_root)
                config = texture_module.Hunyuan3DPaintConfig(
                    max_num_view=max_num_view,
                    resolution=multiview_resolution,
                    device=device_plan.model_device,
                    render_device=device_plan.render_device,
                )
                if device_plan.model_device in {"mps", "cpu"}:
                    config.multiview_pretrained_path = str(
                        self._macos_model_overlay(model_id, code_root)
                    )
                else:
                    config.multiview_pretrained_path = model_id
                ckpt_value = options.get("realesrgan_ckpt") or os.environ.get("HY3D_TEXTURE_REALESRGAN_CKPT")
                if ckpt_value:
                    config.realesrgan_ckpt_path = str(Path(ckpt_value).expanduser())
                if options.get("low_memory", True):
                    # Keep the diffusion model on MPS/CPU but reduce CPU-side
                    # raster/bake buffers used by the inspected implementation.
                    config.render_size = 1024
                    config.texture_size = 2048
                    config.merge_method = "fast"
                pipeline = texture_module.Hunyuan3DPaintPipeline(config)
                # The upstream pipeline writes temp.glb and combined maps to
                # the current directory. Keep every side effect inside the job.
                with self._source_context(output_path.parent):
                    returned_path = pipeline(
                        mesh_path=str(mesh_path),
                        image_path=str(image_path),
                        output_mesh_path=str(obj_path),
                        use_remesh=bool(options.get("remesh", True)),
                        save_glb=True,
                    )
            except Exception as exc:
                traceback.print_exc(file=sys.stderr)
                raise BackendError(f"Paint 2.1 inference failed: {exc}") from exc
            finally:
                if previous_offline is None:
                    os.environ.pop("HF_HUB_OFFLINE", None)
                else:
                    os.environ["HF_HUB_OFFLINE"] = previous_offline

        generated_glb = obj_path.with_suffix(".glb")
        if not generated_glb.is_file():
            returned = Path(str(returned_path)) if returned_path else Path()
            candidates = [returned, returned.with_suffix(".glb") if returned.name else Path()]
            generated_glb = next((candidate for candidate in candidates if candidate.is_file() and candidate.suffix == ".glb"), Path())
        if not generated_glb.is_file():
            raise BackendError("Paint pipeline returned without creating a GLB; inspect the source conversion logs")
        if generated_glb.resolve() != output_path.resolve():
            shutil.copyfile(generated_glb, output_path)

        summary = pbr_summary(output_path)
        if not summary["is_pbr"]:
            raise BackendError(f"Paint output is not a PBR GLB: {summary}")
        texture_paths = []
        for path in sorted(output_path.parent.iterdir()):
            if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"} and path.name != image_path.name:
                texture_paths.append(path)
        return BackendOutput(
            glb_path=output_path,
            texture_paths=texture_paths,
            metadata={
                "model_id": model_id,
                "model_loaded": True,
                "texture_resolution": {"width": resolution, "height": resolution},
                "multiview_resolution": multiview_resolution,
                "pbr": summary,
                "color_spaces": {"albedo": "sRGB", "metallic_roughness": "linear", "normal": "linear"},
                "device_plan": device_plan.as_dict(),
                "low_memory": bool(options.get("low_memory", True)),
                "source_pipeline_return": str(returned_path),
            },
        )


def backend_for(name: str) -> MockTextureBackend | Paint21Backend:
    if name == "mock":
        return MockTextureBackend()
    if name == "paint21":
        return Paint21Backend()
    raise BackendError(f"unknown backend: {name}")
