"""Small GLB reader/writer used by the contract and mock backend.

The worker deliberately keeps this module independent from trimesh and Blender.
It only rewrites the JSON and BIN chunks of a glTF 2.0 binary and appends
embedded PNG images, so the original mesh accessors remain byte-for-byte intact.
"""

from __future__ import annotations

import hashlib
import json
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class GlbError(ValueError):
    """Raised for malformed or unsupported GLB files."""


JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


@dataclass
class GlbDocument:
    json: dict[str, Any]
    binary: bytes


def _align(value: int, alignment: int = 4) -> int:
    return (value + alignment - 1) // alignment * alignment


def read_glb(path: str | Path) -> GlbDocument:
    data = Path(path).read_bytes()
    if len(data) < 12 or data[:4] != b"glTF":
        raise GlbError(f"not a GLB file: {path}")
    version, declared_length = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise GlbError(f"unsupported GLB version {version}: {path}")
    if declared_length != len(data):
        raise GlbError(f"GLB length header does not match file: {path}")

    offset = 12
    json_chunk: bytes | None = None
    binary = b""
    while offset < len(data):
        if offset + 8 > len(data):
            raise GlbError(f"truncated GLB chunk header: {path}")
        chunk_length, chunk_type = struct.unpack_from("<II", data, offset)
        start = offset + 8
        end = start + chunk_length
        if end > len(data):
            raise GlbError(f"truncated GLB chunk: {path}")
        chunk = data[start:end]
        if chunk_type == JSON_CHUNK:
            json_chunk = chunk
        elif chunk_type == BIN_CHUNK:
            binary = chunk
        offset = end

    if json_chunk is None:
        raise GlbError(f"GLB has no JSON chunk: {path}")
    try:
        document = json.loads(json_chunk.rstrip(b" \t\r\n\x00").decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GlbError(f"invalid GLB JSON chunk: {path}") from exc
    if not isinstance(document, dict):
        raise GlbError("GLB JSON root must be an object")
    if not document.get("meshes"):
        raise GlbError("GLB must contain at least one mesh")
    return GlbDocument(document, binary)


def write_glb(path: str | Path, document: GlbDocument) -> None:
    json_bytes = json.dumps(document.json, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * (_align(len(json_bytes)) - len(json_bytes))
    binary = document.binary + b"\x00" * (_align(len(document.binary)) - len(document.binary))
    root = bytearray()
    root.extend(b"glTF")
    root.extend(struct.pack("<II", 2, 12 + 8 + len(json_bytes) + (8 + len(binary) if binary else 0)))
    root.extend(struct.pack("<II", len(json_bytes), JSON_CHUNK))
    root.extend(json_bytes)
    if binary:
        root.extend(struct.pack("<II", len(binary), BIN_CHUNK))
        root.extend(binary)
    Path(path).write_bytes(root)


def _append_binary(document: GlbDocument, payload: bytes) -> tuple[int, int]:
    offset = _align(len(document.binary))
    document.binary += b"\x00" * (offset - len(document.binary))
    document.binary += payload
    return offset, len(payload)


def _append_embedded_image(document: GlbDocument, payload: bytes) -> int:
    root = document.json
    root.setdefault("buffers", [{"byteLength": len(document.binary)}])
    buffer_views = root.setdefault("bufferViews", [])
    offset, length = _append_binary(document, payload)
    buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": length})
    view_index = len(buffer_views) - 1
    images = root.setdefault("images", [])
    images.append({"bufferView": view_index, "mimeType": "image/png"})
    return len(images) - 1


def inject_pbr_textures(
    input_path: str | Path,
    output_path: str | Path,
    *,
    albedo_png: bytes,
    metallic_roughness_png: bytes,
    normal_png: bytes,
) -> dict[str, Any]:
    """Embed albedo/MR/normal PNGs into a copy of ``input_path``.

    No mesh accessor or primitive geometry is regenerated. Existing materials
    are updated in place, and primitives without a material receive material 0.
    """

    document = read_glb(input_path)
    root = document.json
    root.setdefault("buffers", [{"byteLength": len(document.binary)}])
    images = root.setdefault("images", [])
    textures = root.setdefault("textures", [])
    materials = root.setdefault("materials", [])
    if not materials:
        materials.append({"name": "texture_worker_pbr", "pbrMetallicRoughness": {}})

    image_indices = [
        _append_embedded_image(document, albedo_png),
        _append_embedded_image(document, metallic_roughness_png),
        _append_embedded_image(document, normal_png),
    ]
    texture_indices = []
    for image_index in image_indices:
        textures.append({"source": image_index})
        texture_indices.append(len(textures) - 1)

    for material in materials:
        pbr = material.setdefault("pbrMetallicRoughness", {})
        pbr["baseColorTexture"] = {"index": texture_indices[0], "texCoord": 0}
        pbr["metallicRoughnessTexture"] = {"index": texture_indices[1], "texCoord": 0}
        pbr.setdefault("metallicFactor", 0.0)
        pbr.setdefault("roughnessFactor", 1.0)
        material["normalTexture"] = {"index": texture_indices[2], "texCoord": 0}

    for mesh in root.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            primitive.setdefault("material", 0)

    root["buffers"][0]["byteLength"] = len(document.binary)
    write_glb(output_path, document)
    return {
        "embedded": True,
        "image_count_added": 3,
        "texture_count_added": 3,
        "pbr_material_count": len(materials),
    }


def geometry_signature(document_or_path: GlbDocument | str | Path) -> str:
    """Hash POSITION and index buffer views for a shape-preservation check."""

    document = document_or_path if isinstance(document_or_path, GlbDocument) else read_glb(document_or_path)
    root = document.json
    accessors = root.get("accessors", [])
    views = root.get("bufferViews", [])
    digest = hashlib.sha256()
    found = 0
    for mesh_index, mesh in enumerate(root.get("meshes", [])):
        for primitive_index, primitive in enumerate(mesh.get("primitives", [])):
            references = [("POSITION", primitive.get("attributes", {}).get("POSITION")), ("indices", primitive.get("indices"))]
            for semantic, accessor_index in references:
                if accessor_index is None:
                    continue
                if not isinstance(accessor_index, int) or accessor_index >= len(accessors):
                    raise GlbError(f"invalid {semantic} accessor in mesh {mesh_index} primitive {primitive_index}")
                accessor = accessors[accessor_index]
                view_index = accessor.get("bufferView")
                if view_index is None or view_index >= len(views):
                    raise GlbError(f"{semantic} accessor has no valid bufferView")
                view = views[view_index]
                start = int(view.get("byteOffset", 0))
                length = int(view["byteLength"])
                end = start + length
                if end > len(document.binary):
                    raise GlbError(f"{semantic} bufferView exceeds GLB BIN chunk")
                digest.update(f"{mesh_index}:{primitive_index}:{semantic}:".encode("ascii"))
                digest.update(document.binary[start:end])
                found += 1
    if not found:
        raise GlbError("GLB has no POSITION/index accessors to hash")
    return digest.hexdigest()


def pbr_summary(document_or_path: GlbDocument | str | Path) -> dict[str, Any]:
    document = document_or_path if isinstance(document_or_path, GlbDocument) else read_glb(document_or_path)
    root = document.json
    materials = root.get("materials", [])
    texture_count = len(root.get("textures", []))
    required = {"baseColorTexture": False, "metallicRoughnessTexture": False, "normalTexture": False}
    for material in materials:
        pbr = material.get("pbrMetallicRoughness", {})
        required["baseColorTexture"] |= isinstance(pbr.get("baseColorTexture"), dict)
        required["metallicRoughnessTexture"] |= isinstance(pbr.get("metallicRoughnessTexture"), dict)
        required["normalTexture"] |= isinstance(material.get("normalTexture"), dict)
    return {
        "material_count": len(materials),
        "texture_count": texture_count,
        "has_albedo": required["baseColorTexture"],
        "has_metallic_roughness": required["metallicRoughnessTexture"],
        "has_normal": required["normalTexture"],
        "is_pbr": required["baseColorTexture"] and required["metallicRoughnessTexture"],
    }


def make_texture_png(width: int, height: int, kind: str, seed: str) -> bytes:
    """Create a deterministic small PNG for mock jobs using only stdlib."""

    if width < 1 or height < 1:
        raise ValueError("PNG dimensions must be positive")
    seed_bytes = hashlib.sha256(f"{kind}:{seed}".encode("utf-8")).digest()
    if kind == "albedo":
        base = (seed_bytes[0], seed_bytes[1], seed_bytes[2])
        pixels = []
        for y in range(height):
            row = bytearray()
            for x in range(width):
                delta = ((x + y) % 3) * 4
                row.extend(max(0, min(255, channel + delta)) for channel in base)
            pixels.append(bytes(row))
        color_type = 2
    elif kind == "metallic_roughness":
        pixels = [bytes((0, 190, 0)) * width for _ in range(height)]
        color_type = 2
    elif kind == "normal":
        pixels = [bytes((128, 128, 255)) * width for _ in range(height)]
        color_type = 2
    else:
        raise ValueError(f"unknown texture kind: {kind}")

    raw = b"".join(b"\x00" + row for row in pixels)

    def chunk(name: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + name + payload + struct.pack(">I", zlib.crc32(name + payload) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def make_minimal_triangle_glb() -> bytes:
    """Build a tiny valid GLB for tests without committing a binary fixture."""

    positions = struct.pack("<9f", -0.5, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 0.8, 0.0)
    indices = struct.pack("<3H", 0, 1, 2)
    binary = positions + b"\x00\x00" + indices
    root = {
        "asset": {"version": "2.0", "generator": "texture-worker-test"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 4}]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [-0.5, 0.0, 0.0], "max": [0.5, 0.8, 0.0]},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}, {"buffer": 0, "byteOffset": len(positions) + 2, "byteLength": len(indices)}],
        "buffers": [{"byteLength": len(binary)}],
    }
    document = GlbDocument(root, binary)
    # Use the same in-memory encoding as write_glb without a temporary file.
    json_bytes = json.dumps(root, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * (_align(len(json_bytes)) - len(json_bytes))
    binary_padded = binary + b"\x00" * (_align(len(binary)) - len(binary))
    total = 12 + 8 + len(json_bytes) + 8 + len(binary_padded)
    return b"glTF" + struct.pack("<II", 2, total) + struct.pack("<II", len(json_bytes), JSON_CHUNK) + json_bytes + struct.pack("<II", len(binary_padded), BIN_CHUNK) + binary_padded
