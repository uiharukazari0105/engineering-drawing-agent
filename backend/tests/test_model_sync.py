from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import api
from app.cad import analyze_step_model
from app.store import load_task


def test_chili3d_model_sync_persists_step_and_glb(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_DB", str(tmp_path / "tasks.db"))
    monkeypatch.setattr(api, "_EDITOR_MODELS", str(tmp_path / "editor-models"))
    api._TASKS.clear()

    with TestClient(api.app) as client:
        created = client.post(
            "/api/tasks",
            json={"with_defect": False, "task_id": "T-SYNC"},
        )
        assert created.status_code == 200

        step_bytes = b"ISO-10303-21;\nEND-ISO-10303-21;\n"
        glb_bytes = b"glTF\x02\x00\x00\x00fixture"
        synced = client.post(
            "/api/tasks/T-SYNC/model-sync",
            files={
                "step": ("model.step", step_bytes, "application/step"),
                "glb": ("model.glb", glb_bytes, "model/gltf-binary"),
            },
        )
        assert synced.status_code == 200
        model = synced.json()["model"]
        assert model["editor_model"]["revision"] == 1
        assert model["editor_model"]["source"] == "chili3d"

        assert client.get("/api/tasks/T-SYNC/model.step").content == step_bytes
        assert client.get("/api/tasks/T-SYNC/model.glb").content == glb_bytes
        assert client.get("/api/tasks/T-SYNC/model").json()["editor_model"]["revision"] == 1

        persisted = load_task("T-SYNC", api._DB)
        assert persisted is not None
        assert persisted["editor_model"]["revision"] == 1

    api._TASKS.clear()


@pytest.mark.parametrize("hole_count", [4, 7])
def test_step_hole_analysis_ignores_outer_fillets(tmp_path, hole_count):
    cq = pytest.importorskip("cadquery")
    step_path = tmp_path / f"{hole_count}-hole.step"
    points = [
        (-45, -25),
        (45, -25),
        (-45, 25),
        (45, 25),
        (0, -25),
        (0, 0),
        (0, 25),
    ][:hole_count]
    shape = (
        cq.Workplane("XY")
        .box(120, 80, 6)
        .edges("|Z")
        .fillet(5)
        .faces(">Z")
        .workplane()
        .pushPoints(points)
        .hole(6.5)
    )
    cq.exporters.export(shape, str(step_path))

    summary = analyze_step_model(str(step_path))

    assert summary is not None
    assert summary["hole_count"] == hole_count
    assert summary["hole_diameters"] == [6.5]
