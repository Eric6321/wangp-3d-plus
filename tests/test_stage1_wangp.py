"""Unit tests for Module 3: WanGPAdapter (Stage 1 import/generate and Gate 0 inspection)."""
from __future__ import annotations

from pathlib import Path
import struct
import threading

from pygltflib import (
    ARRAY_BUFFER,
    ELEMENT_ARRAY_BUFFER,
    FLOAT,
    GLTF2,
    SCALAR,
    UNSIGNED_SHORT,
    VEC3,
    Accessor,
    Attributes,
    Buffer,
    BufferView,
    Mesh,
    Node,
    Primitive,
    Scene,
)

from plugin_app.adapters import WanGPAdapter
from plugin_app.core_schemas import Stage1Config


def _write_valid_triangle_glb(path: Path) -> Path:
    """Create a real, valid GLB containing a 2-triangle quad (4 verts, 6 indices, 2x3x0.5m bbox)."""
    vertices = [
        (0.0, 0.0, 0.0),
        (2.0, 0.0, 0.0),
        (2.0, 3.0, 0.5),
        (0.0, 3.0, 0.5),
    ]
    indices = [0, 1, 2, 0, 2, 3]

    v_bytes = b"".join(struct.pack("<3f", *v) for v in vertices)
    i_bytes = b"".join(struct.pack("<H", idx) for idx in indices)
    blob = v_bytes + i_bytes

    gltf = GLTF2(
        scene=0,
        scenes=[Scene(nodes=[0])],
        nodes=[Node(mesh=0)],
        meshes=[
            Mesh(
                primitives=[
                    Primitive(
                        attributes=Attributes(POSITION=0),
                        indices=1,
                    )
                ]
            )
        ],
        accessors=[
            Accessor(
                bufferView=0,
                componentType=FLOAT,
                count=len(vertices),
                type=VEC3,
                min=[0.0, 0.0, 0.0],
                max=[2.0, 3.0, 0.5],
            ),
            Accessor(
                bufferView=1,
                componentType=UNSIGNED_SHORT,
                count=len(indices),
                type=SCALAR,
            ),
        ],
        bufferViews=[
            BufferView(buffer=0, byteOffset=0, byteLength=len(v_bytes), target=ARRAY_BUFFER),
            BufferView(
                buffer=0,
                byteOffset=len(v_bytes),
                byteLength=len(i_bytes),
                target=ELEMENT_ARRAY_BUFFER,
            ),
        ],
        buffers=[Buffer(byteLength=len(blob))],
    )
    gltf.set_binary_blob(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    gltf.save_binary(str(path))
    return path


class TestWanGPAdapter:
    def test_external_import_valid_glb_passes_gate0(self, tmp_path: Path) -> None:
        src_glb = _write_valid_triangle_glb(tmp_path / "source" / "crate.glb")
        ws_dir = tmp_path / "ws"
        logs: list[str] = []

        adapter = WanGPAdapter()
        res = adapter.acquire_raw_model(
            workspace_dir=ws_dir,
            slug="crate",
            config=Stage1Config(mode="external_import", external_source_path=src_glb),
            cancel_event=threading.Event(),
            on_log=logs.append,
        )

        assert res.success is True
        assert res.exit_code == 0
        assert res.data is not None
        out_path, metrics = res.data
        assert out_path == ws_dir / "01_raw" / "crate_raw.glb"
        assert out_path.is_file()
        assert metrics.gate_passed is True
        assert metrics.mesh_count == 1
        assert metrics.vertex_count == 4
        assert metrics.triangle_count == 2
        assert metrics.bbox_meters == (2.0, 3.0, 0.5)
        assert any("Gate0 PASS" in line for line in logs)

    def test_corrupted_empty_and_missing_files_fail_gate0(self, tmp_path: Path) -> None:
        adapter = WanGPAdapter()

        # Missing file
        res_missing = adapter.acquire_raw_model(
            workspace_dir=tmp_path / "ws_missing",
            slug="missing",
            config=Stage1Config(mode="external_import", external_source_path=tmp_path / "nope.glb"),
            cancel_event=threading.Event(),
        )
        assert res_missing.success is False
        assert res_missing.error_code == "E1002_INVALID_GLB_GATE0"

        # Empty file
        empty_glb = tmp_path / "empty.glb"
        empty_glb.write_bytes(b"")
        res_empty = adapter.acquire_raw_model(
            workspace_dir=tmp_path / "ws_empty",
            slug="empty",
            config=Stage1Config(mode="external_import", external_source_path=empty_glb),
            cancel_event=threading.Event(),
        )
        assert res_empty.success is False
        assert res_empty.error_code == "E1002_INVALID_GLB_GATE0"
        assert res_empty.data is not None and res_empty.data[1].gate_passed is False

        # Corrupted non-glTF bytes
        corrupt_glb = tmp_path / "corrupt.glb"
        corrupt_glb.write_bytes(b"NOT_A_VALID_GLTF_BINARY_PAYLOAD")
        res_corrupt = adapter.acquire_raw_model(
            workspace_dir=tmp_path / "ws_corrupt",
            slug="corrupt",
            config=Stage1Config(mode="external_import", external_source_path=corrupt_glb),
            cancel_event=threading.Event(),
        )
        assert res_corrupt.success is False
        assert res_corrupt.error_code == "E1002_INVALID_GLB_GATE0"
        assert res_corrupt.data is not None
        assert res_corrupt.data[1].triangle_count == 0
        assert res_corrupt.data[1].gate_passed is False

    def test_unwired_wangp_generate_returns_e1001(self, tmp_path: Path) -> None:
        adapter = WanGPAdapter(generate_fn=None)
        res = adapter.acquire_raw_model(
            workspace_dir=tmp_path / "ws_gen",
            slug="hero",
            config=Stage1Config(mode="wangp_generate", prompt="armored knight"),
            cancel_event=threading.Event(),
        )
        assert res.success is False
        assert res.error_code == "E1001_GENERATION_FAILED"
        assert not (tmp_path / "ws_gen" / "01_raw" / "hero_raw.glb").exists()
