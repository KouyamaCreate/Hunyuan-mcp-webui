"""Model-free mock backend for worker contract tests and local wiring checks."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any


def _pad(data: bytes, fill: bytes) -> bytes:
    return data + fill * ((4 - len(data) % 4) % 4)


def write_mock_glb(path: Path) -> None:
    """Write a tiny valid glTF 2.0 binary containing one triangle."""

    vertices = struct.pack(
        "<9f",
        -0.5,
        0.0,
        0.0,
        0.5,
        0.0,
        0.0,
        0.0,
        1.0,
        0.0,
    )
    indices = struct.pack("<3H", 0, 1, 2)
    binary = vertices + indices
    document = {
        "asset": {"version": "2.0", "generator": "hunyuan3d-shape-worker/mock"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(vertices), "target": 34962},
            {"buffer": 0, "byteOffset": len(vertices), "byteLength": len(indices), "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [-0.5, 0.0, 0.0],
                "max": [0.5, 1.0, 0.0],
            },
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    json_chunk = _pad(json.dumps(document, separators=(",", ":")).encode("utf-8"), b" ")
    binary_chunk = _pad(binary, b"\x00")
    total_length = 12 + 8 + len(json_chunk) + 8 + len(binary_chunk)
    glb = b"glTF" + struct.pack("<II", 2, total_length)
    glb += struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
    glb += struct.pack("<I4s", len(binary_chunk), b"BIN\x00") + binary_chunk
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(glb)


class MockShapeEngine:
    def generate(self, request: dict[str, Any], output_path: Path, options: Any) -> dict[str, Any]:
        write_mock_glb(output_path)
        views = list(request["input"]["views"]) if request["mode"] == "multiview" else ["image"]
        return {
            "device": "mock",
            "dtype": "float32",
            "model_path": options.model_path,
            "subfolder": options.subfolder,
            "profile": options.profile,
            "steps": options.steps,
            "octree_resolution": options.octree_resolution,
            "num_chunks": options.num_chunks,
            "guidance_scale": options.guidance_scale,
            "seed": options.seed,
            "background_removed": {view: False for view in views},
            "vertices": 3,
            "faces": 1,
            "duration_seconds": 0.0,
            "mock": True,
        }
