"""REST API 层（FastAPI）。

内存任务仓库 + SQLite 持久化。端点覆盖 PRD 第 8 节的接口概要。
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import cloud, jobs, metrics, obs
from .analysis import ANALYSIS_SCOPE, analysis_scope
from .assistant import AssistantChatRequest, forward_chat, open_chat_stream
from .audit import audit
from .cad import (
    analyze_step_model,
    cadquery_available,
    export_step_stl,
    geometry_summary,
)
from .demo import plate_blueprint
from .drawing import parse_drawing
from .evidence import build_evidence, verify_evidence
from .feature_ops import apply_feature_to_spec, parameter_id
from .llm import explain_run, llm_available
from .models import AutoMode, Evidence, EvidenceStatus, Feature, Param, Spec
from .parse import parse_blueprint
from .propagate import set_param
from .state import run_repair_loop
from .store import list_tasks, load_task, save_task

# 路径以 backend/ 为基准，避免随进程 CWD 漂移
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DB = os.path.join(_BASE_DIR, "agent.db")
_UPLOADS = os.path.join(_BASE_DIR, "uploads")
_OUTPUTS = os.path.join(_BASE_DIR, "outputs")
_EVIDENCE = os.path.join(_OUTPUTS, "evidence")
_EDITOR_MODELS = os.path.join(_OUTPUTS, "editor-models")
_TASKS: dict[str, dict[str, Any]] = {}

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp"}
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_MODEL_BYTES = 96 * 1024 * 1024


class CreateTaskReq(BaseModel):
    with_defect: bool = False
    preference: Literal["auto", "assisted", "manual"] = "auto"
    budget: int = Field(default=5, ge=1, le=10)
    auto_threshold: float = Field(default=0.55, ge=0.0, le=1.0)
    task_id: str | None = None
    preset_id: str | None = None


class BlankTaskReq(BaseModel):
    task_id: str | None = None
    budget: int = Field(default=5, ge=1, le=10)


class LlmRuntimeReq(BaseModel):
    base_url: str = Field(min_length=1, max_length=500)
    api_key: str = Field(default="", max_length=500)
    model: str = Field(min_length=1, max_length=200)
    vision_model: str | None = Field(default=None, max_length=200)


class FixReq(BaseModel):
    budget: int | None = Field(default=None, ge=1, le=10)
    mode: AutoMode = AutoMode.A1
    auto_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    approved_issue_ids: list[str] = Field(default_factory=list)
    llm_config: LlmRuntimeReq | None = None


class ParamUpdateReq(BaseModel):
    params: dict[str, float]


class CoaxialHoleReq(BaseModel):
    diameter_mm: float = Field(gt=0.0, le=1000.0)


class FeatureApplyReq(BaseModel):
    operation: str = Field(min_length=1, max_length=64)
    parameters: dict[str, float] = Field(default_factory=dict)
    feature_id: str | None = Field(default=None, max_length=80)


class AssemblyCheckReq(BaseModel):
    task_ids: list[str] = Field(min_length=1, max_length=20)
    position_tolerance: float = Field(default=0.05, ge=0.0, le=10.0)
    thickness_tolerance: float = Field(default=0.01, ge=0.0, le=10.0)


class RegisterTaskReq(BaseModel):
    spec: dict[str, Any] | None = None
    params: dict[str, float] = Field(default_factory=dict)
    preset_id: str | None = None
    parse: dict[str, Any] | None = None
    source_file: str | None = None
    budget: int = Field(default=5, ge=1, le=10)


def _next_task_id() -> str:
    nums = [int(k[2:]) for k in _TASKS if k.startswith("T-") and k[2:].isdigit()]
    return f"T-{max(nums, default=0) + 1:03d}"


def restore_tasks() -> int:
    """启动时从 SQLite 回灌（含 Spec），使重启后任务可继续使用。"""
    restored = 0
    for row in list_tasks(_DB):
        tid = row.get("task_id") or row.get("id")
        if not tid or tid in _TASKS:
            continue
        payload = load_task(tid, _DB)
        if not payload:
            continue
        spec_data = payload.get("spec")
        try:
            spec = Spec.from_dict(spec_data) if spec_data else None
        except Exception:
            spec = None
        if spec is None:
            continue
        _TASKS[tid] = {
            "task_id": tid,
            "spec": spec,
            "parse": None,
            "budget": (payload.get("budget") or {}).get("total", 5),
            "auto_threshold": 0.55,
            "state": payload.get("state", row.get("state", "RESTORED")),
            "result": {
                k: v
                for k, v in payload.items()
                if k not in {"spec", "before_values", "before_issues", "editor_model"}
            },
            "editor_model": payload.get("editor_model"),
            "restored": True,
        }
        if payload.get("before_values") is not None:
            _TASKS[tid]["before_values"] = payload["before_values"]
        if payload.get("before_issues") is not None:
            _TASKS[tid]["before_issues"] = payload["before_issues"]
        restored += 1
    return restored


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    restore_tasks()
    yield


app = FastAPI(title="工程图纸建模与自纠错 Agent", version="0.1.0", lifespan=_lifespan)


def _issues_payload(spec: Spec, *, include_model: bool = True) -> list[dict[str, Any]]:
    return [
        {
            "id": i.id,
            "code": i.code,
            "layer": i.layer.value,
            "severity": i.severity.value,
            "confidence": i.confidence,
            "location": i.location,
            "evidence": i.evidence,
            "fixable": i.fixable,
            "constraint_id": i.constraint_id,
            "fix_hint": i.fix_hint,
        }
        for i in audit(
            spec,
            include_model=include_model,
            use_kernel=cadquery_available() if include_model else False,
        )
    ]


def _get(tid: str) -> dict[str, Any]:
    if tid not in _TASKS:
        raise HTTPException(status_code=404, detail=f"任务不存在: {tid}")
    return _TASKS[tid]


def _editor_model_dir(tid: str) -> Path:
    safe_tid = "".join(
        character if character.isalnum() or character in {"-", "_"} else "_"
        for character in tid
    )
    return Path(_EDITOR_MODELS) / safe_tid


def _editor_model_payload(task: dict[str, Any]) -> dict[str, Any] | None:
    record = task.get("editor_model")
    if not isinstance(record, dict):
        return None
    folder = _editor_model_dir(str(task["task_id"]))
    step_path = folder / "model.step"
    glb_path = folder / "model.glb"
    if not step_path.is_file() or not glb_path.is_file():
        return None
    revision = int(record.get("revision", 1))
    return {
        "revision": revision,
        "updated_at": record.get("updated_at"),
        "source": "chili3d",
        "hole_count": int(record.get("hole_count", 0)),
        "step_url": f"/api/tasks/{task['task_id']}/model.step?v={revision}",
        "glb_url": f"/api/tasks/{task['task_id']}/model.glb?v={revision}",
    }


def _apply_editor_model_metrics(
    task: dict[str, Any],
    model: dict[str, Any],
) -> dict[str, Any]:
    record = task.get("editor_model")
    if not isinstance(record, dict):
        return model
    if "hole_count" not in record:
        analysis = analyze_step_model(
            str(_editor_model_dir(str(task["task_id"])) / "model.step")
        )
        if analysis:
            record = {**record, **analysis}
            task["editor_model"] = record
    if isinstance(record.get("bbox"), dict):
        model["bbox"] = record["bbox"]
    if isinstance(record.get("volume"), (int, float)):
        model["volume"] = round(float(record["volume"]), 4)
        model["volume_source"] = "editor-step"
    if isinstance(record.get("hole_count"), int):
        model["hole_count"] = record["hole_count"]
        model["holes"] = []
    if record.get("hole_diameters"):
        model["hole_diameters"] = record["hole_diameters"]
    model["kernel"] = "cadquery-step"
    return model


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True}


@app.post("/api/assistant/chat")
async def assistant_chat(req: AssistantChatRequest) -> dict[str, Any]:
    """Proxy one MCP tool-enabled chat turn; keys are never persisted."""
    return await forward_chat(req)


@app.post("/api/assistant/chat/stream")
async def assistant_chat_stream(req: AssistantChatRequest) -> StreamingResponse:
    """Stream an OpenAI-compatible SSE response through the local proxy."""
    client, upstream = await open_chat_stream(req)

    async def event_stream():
        try:
            async for chunk in upstream.aiter_bytes():
                if chunk:
                    yield chunk
        except Exception as exc:
            payload = json.dumps(
                {"error": {"message": f"模型流中断: {type(exc).__name__}"}},
                ensure_ascii=False,
            )
            yield f"data: {payload}\n\n".encode()
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/tasks")
def create_task(req: CreateTaskReq) -> dict[str, Any]:
    tid = req.task_id or _next_task_id()
    if tid in _TASKS:
        raise HTTPException(status_code=409, detail=f"任务已存在: {tid}")
    with metrics.Timer("parse.duration", dimensions={"source": "blueprint"}):
        blueprint = plate_blueprint(with_defect=req.with_defect)
        preset = None
        if req.preset_id:
            from .presets import build_preset_blueprint, get_preset

            preset = get_preset(req.preset_id)
            blueprint = build_preset_blueprint(req.preset_id)
            if blueprint is None or preset is None:
                raise HTTPException(status_code=404, detail=f"预设图纸不存在: {req.preset_id}")
        res = parse_blueprint(blueprint, preference=req.preference)
    metrics.emit("task.created", dimensions={"source": "blueprint"})
    _TASKS[tid] = {
        "task_id": tid,
        "spec": res.spec,
        "parse": res.to_dict(),
        "budget": req.budget,
        "auto_threshold": req.auto_threshold,
        "state": "PARSED",
        "result": None,
        "analysis": analysis_scope(res.spec.kind),
    }
    return {
        "task_id": tid,
        "state": "PARSED",
        "parse": res.to_dict(),
        "issues": _issues_payload(res.spec),
        "spec": res.spec.to_dict(),
        "preset": preset,
        "analysis": analysis_scope(res.spec.kind),
    }


@app.post("/api/tasks/blank")
def create_blank_task(req: BlankTaskReq) -> dict[str, Any]:
    """Create an empty construction document for from-scratch modeling."""
    tid = req.task_id or _next_task_id()
    if tid in _TASKS:
        raise HTTPException(status_code=409, detail=f"任务已存在: {tid}")
    spec = Spec(kind="construction")
    parse = {
        "overall_mode": "A0",
        "pending": [],
        "notes": ["请选择基础体开始建模"],
        "drawing": None,
        "fields": [],
    }
    _TASKS[tid] = {
        "task_id": tid,
        "spec": spec,
        "parse": parse,
        "budget": req.budget,
        "auto_threshold": 0.55,
        "state": "PARSED",
        "result": None,
        "analysis": analysis_scope("construction"),
    }
    save_task(
        tid,
        {"task_id": tid, "state": "PARSED", "issues": []},
        spec=spec,
        state="PARSED",
        db=_DB,
    )
    return {
        "task_id": tid,
        "state": "PARSED",
        "parse": parse,
        "issues": [],
        "spec": spec.to_dict(),
        "preset": None,
        "analysis": analysis_scope("construction"),
    }


@app.get("/api/presets")
def get_presets() -> dict[str, Any]:
    from .presets import list_presets

    return {"presets": list_presets()}


@app.get("/api/presets/{preset_id}/preview")
def get_preset_preview(preset_id: str) -> Response:
    from .presets import preset_pdf

    pdf = preset_pdf(preset_id)
    if pdf is None:
        raise HTTPException(status_code=404, detail=f"预设预览不可用: {preset_id}")
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{preset_id}.pdf"'},
    )


@app.post("/api/tasks/{tid}/register")
def register_task(tid: str, req: RegisterTaskReq) -> dict[str, Any]:
    """把前端持久化/ZIP 恢复的任务重新注册到后端。"""
    if tid in _TASKS:
        if req.spec:
            try:
                spec = Spec.from_dict(req.spec)
                _TASKS[tid]["spec"] = spec
                _TASKS[tid]["parse"] = req.parse
                _TASKS[tid]["source_file"] = req.source_file
                _TASKS[tid]["analysis"] = analysis_scope(spec.kind)
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Spec 无法恢复: {exc}") from exc
        return {
            "task_id": tid,
            "registered": False,
            "state": _TASKS[tid].get("state", "PARSED"),
        }

    if req.spec:
        try:
            spec = Spec.from_dict(req.spec)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Spec 无法恢复: {exc}") from exc
    elif req.preset_id:
        from .presets import build_preset_blueprint

        blueprint = build_preset_blueprint(req.preset_id)
        if blueprint is None:
            raise HTTPException(status_code=404, detail=f"预设图纸不存在: {req.preset_id}")
        spec = parse_blueprint(blueprint).spec
        for pid, value in req.params.items():
            if pid in spec.params:
                set_param(spec, pid, value)
    elif req.params:
        parsed = parse_blueprint(plate_blueprint(with_defect=False))
        spec = parsed.spec
        for pid, value in req.params.items():
            if pid in spec.params:
                set_param(spec, pid, value)
    else:
        raise HTTPException(status_code=422, detail="注册任务需要 spec 或 params")

    _TASKS[tid] = {
        "task_id": tid,
        "spec": spec,
        "parse": req.parse,
        "budget": req.budget,
        "auto_threshold": 0.55,
        "state": "PARSED",
        "result": None,
        "source_file": req.source_file,
        "restored": True,
        "analysis": analysis_scope(spec.kind),
    }
    save_task(
        tid,
        {"task_id": tid, "state": "PARSED", "issues": _issues_payload(spec)},
        spec=spec,
        state="PARSED",
        db=_DB,
    )
    return {
        "task_id": tid,
        "registered": True,
        "state": "PARSED",
        "issues": _issues_payload(spec),
    }


def _create_task_from_drawing_file(
    path: str,
    *,
    preference: str = "auto",
    budget: int = 5,
    auto_threshold: float = 0.55,
    task_id: str | None = None,
    use_vision: bool | None = None,
    llm_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """由真实图纸文件（PDF/PNG）创建任务。

    use_vision=None 表示自动：配置了 MaaS 多模态即启用，否则走纯确定性路径。
    """
    with metrics.Timer("parse.duration", dimensions={"source": "drawing"}):
        res = parse_drawing(
            path,
            preference=preference,
            use_vision=use_vision,
            llm_config=llm_config,
        )
    vision_used = bool((res.drawing or {}).get("vision"))
    metrics.emit("task.created", dimensions={
        "source": "drawing",
        "vision": "on" if vision_used else "off",
    })
    tid = task_id or _next_task_id()
    if tid in _TASKS:
        raise HTTPException(status_code=409, detail=f"任务已存在: {tid}")
    _TASKS[tid] = {
        "task_id": tid,
        "spec": res.spec,
        "parse": res.to_dict(),
        "budget": budget,
        "auto_threshold": auto_threshold,
        "state": "PARSED",
        "result": None,
        "source_file": os.path.basename(path),
        "analysis": analysis_scope(res.spec.kind),
    }
    return {
        "task_id": tid,
        "state": "PARSED",
        "source_file": os.path.basename(path),
        "parse": res.to_dict(),
        "issues": _issues_payload(res.spec),
        "spec": res.spec.to_dict(),
        "analysis": analysis_scope(res.spec.kind),
    }


@app.post("/api/tasks/from-drawing")
async def create_task_from_drawing(
    file: UploadFile = File(...),
    preference: Literal["auto", "assisted", "manual"] = Form("auto"),
    budget: int = Form(5, ge=1, le=10),
    auto_threshold: float = Form(0.55, ge=0.0, le=1.0),
    use_vision: bool | None = Form(None),
    llm_config: str | None = Form(None),
) -> dict[str, Any]:
    """上传图纸（PDF/PNG）→ 解析 → 创建任务。

    - 先校验扩展名（422）与大小（413），非法输入不再裸 500
    - 重活（OCR / 子进程）交由线程池执行，不阻塞事件循环
    """
    raw_name = os.path.basename(file.filename or "drawing.pdf")
    ext = os.path.splitext(raw_name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=422,
            detail=f"不支持的文件类型 {ext or '(无扩展名)'}；支持 {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"文件过大：>{MAX_UPLOAD_BYTES // (1024 * 1024)}MB")

    os.makedirs(_UPLOADS, exist_ok=True)
    dest = os.path.join(_UPLOADS, f"{uuid.uuid4().hex[:8]}_{raw_name}")
    with open(dest, "wb") as fh:
        fh.write(data)

    runtime_llm: dict[str, Any] | None = None
    if llm_config:
        try:
            runtime_llm = LlmRuntimeReq.model_validate(
                json.loads(llm_config)
            ).model_dump(exclude_none=True)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=f"大模型运行参数无效：{exc}") from exc

    try:
        return await asyncio.to_thread(
            _create_task_from_drawing_file,
            dest, preference=preference, budget=budget, auto_threshold=auto_threshold,
            use_vision=use_vision, llm_config=runtime_llm,
        )
    except HTTPException:
        raise
    except (RuntimeError, ValueError, OSError) as e:
        raise HTTPException(status_code=422, detail=f"图纸解析失败：{e}")


@app.get("/api/tasks")
def get_tasks() -> dict[str, Any]:
    if _TASKS:
        return {"tasks": [{"task_id": t["task_id"], "state": t["state"]} for t in _TASKS.values()]}
    # 内存为空（刚重启且尚未回灌）：返回磁盘档案并标注 stale
    return {"tasks": [
        {**r, "task_id": r.get("task_id") or r.get("id"), "stale": True}
        for r in list_tasks(_DB)
    ]}


@app.get("/api/tasks/{tid}")
def get_task(tid: str) -> dict[str, Any]:
    t = _get(tid)
    return {
        "task_id": tid,
        "state": t["state"],
        "parse": t["parse"],
        "analysis": t.get("analysis", ANALYSIS_SCOPE),
    }


@app.get("/api/tasks/{tid}/issues")
def get_issues(tid: str) -> dict[str, Any]:
    return {"issues": _issues_payload(_get(tid)["spec"])}


@app.get("/api/tasks/{tid}/understanding")
def get_understanding(tid: str) -> dict[str, Any]:
    """Return the generic engineering drawing IR for an uploaded drawing."""
    task = _get(tid)
    parsed = task.get("parse") or {}
    drawing = parsed.get("drawing") or {}
    understanding = drawing.get("understanding")
    if not isinstance(understanding, dict):
        raise HTTPException(status_code=404, detail="该任务没有通用工程图理解结果")
    return {"task_id": tid, "understanding": understanding}


@app.get("/api/tasks/{tid}/model")
def get_model(tid: str) -> dict[str, Any]:
    task = _get(tid)
    model = geometry_summary(task["spec"])
    _apply_editor_model_metrics(task, model)
    editor_model = _editor_model_payload(task)
    if editor_model:
        model["editor_model"] = editor_model
    return model


@app.get("/api/tasks/{tid}/model.step")
def export_model_step(tid: str) -> FileResponse:
    """Export the current task as STEP for the freeform CAD workspace."""
    task = _get(tid)
    editor_model = _editor_model_payload(task)
    if editor_model:
        edited_step = _editor_model_dir(tid) / "model.step"
        return FileResponse(
            edited_step,
            media_type="application/step",
            filename=f"{tid}-edited.step",
        )
    outdir = os.path.join(_OUTPUTS, f"{tid}-freeform")
    exported = export_step_stl(task["spec"], outdir)
    step_path = exported.get("step")
    if not step_path or not os.path.isfile(step_path):
        raise HTTPException(status_code=409, detail="当前模型无法导出 STEP")
    return FileResponse(
        step_path,
        media_type="application/step",
        filename=f"{tid}.step",
    )


@app.get("/api/tasks/{tid}/model.glb")
def get_editor_model_glb(tid: str) -> FileResponse:
    task = _get(tid)
    if not _editor_model_payload(task):
        raise HTTPException(status_code=404, detail="当前任务还没有同步的自由建模结果")
    return FileResponse(
        _editor_model_dir(tid) / "model.glb",
        media_type="model/gltf-binary",
        filename=f"{tid}.glb",
    )


@app.post("/api/tasks/{tid}/model-sync")
async def sync_editor_model(
    tid: str,
    step: UploadFile = File(...),
    glb: UploadFile = File(...),
) -> dict[str, Any]:
    """Persist the STEP/GLB exported from Chili3D and make it the preview source."""
    task = _get(tid)
    step_suffix = Path(step.filename or "").suffix.lower()
    glb_suffix = Path(glb.filename or "").suffix.lower()
    if step_suffix not in {".step", ".stp"}:
        raise HTTPException(status_code=422, detail="同步文件必须是 STEP")
    if glb_suffix != ".glb":
        raise HTTPException(status_code=422, detail="同步预览文件必须是 GLB")

    step_data = await step.read(MAX_MODEL_BYTES + 1)
    glb_data = await glb.read(MAX_MODEL_BYTES + 1)
    if not step_data or not glb_data:
        raise HTTPException(status_code=422, detail="STEP 或 GLB 文件为空")
    if len(step_data) > MAX_MODEL_BYTES or len(glb_data) > MAX_MODEL_BYTES:
        raise HTTPException(status_code=413, detail="同步模型文件超过 96MB")

    folder = _editor_model_dir(tid)
    folder.mkdir(parents=True, exist_ok=True)
    step_target = folder / "model.step"
    glb_target = folder / "model.glb"
    step_temp = folder / "model.step.tmp"
    glb_temp = folder / "model.glb.tmp"
    step_temp.write_bytes(step_data)
    glb_temp.write_bytes(glb_data)
    os.replace(step_temp, step_target)
    os.replace(glb_temp, glb_target)

    previous = task.get("editor_model") or {}
    analysis = analyze_step_model(str(step_target)) or {}
    record = {
        "revision": int(previous.get("revision", 0)) + 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "step_filename": step_target.name,
        "glb_filename": glb_target.name,
    }
    if analysis:
        record.update(
            {
                "hole_count": int(analysis["hole_count"]),
                "hole_diameters": analysis.get("hole_diameters", []),
                "bbox": analysis.get("bbox"),
                "volume": analysis.get("volume"),
            }
        )
    task["editor_model"] = record
    save_task(
        tid,
        {
            "task_id": tid,
            "state": task.get("state", "PARSED"),
            "issues": _issues_payload(task["spec"], include_model=False),
        },
        spec=task["spec"],
        state=task.get("state", "PARSED"),
        db=_DB,
        extra={"editor_model": record},
    )
    model = geometry_summary(task["spec"])
    _apply_editor_model_metrics(task, model)
    model["editor_model"] = _editor_model_payload(task)
    return {
        "task_id": tid,
        "state": task.get("state", "PARSED"),
        "model": model,
        "editor_model": model["editor_model"],
    }


@app.post("/api/tasks/{tid}/params")
def update_task_params(tid: str, req: ParamUpdateReq) -> dict[str, Any]:
    """事务式更新参数、传播派生值并重建验证模型。"""
    t = _get(tid)
    candidate = t["spec"].clone()
    try:
        for pid, value in req.params.items():
            set_param(candidate, pid, value)
            candidate.params[pid].evidence.append(
                Evidence(
                    source="user:param-edit",
                    status=EvidenceStatus.USER_CONFIRMED,
                    confidence=1.0,
                    note="用户在工作台手动修改",
                )
            )
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    from .validation import validate_model

    validation = validate_model(candidate, use_kernel=True)
    if not validation["valid"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "参数修改未通过模型重建与几何合法性检查",
                "validation": validation,
            },
        )

    t["spec"] = candidate
    t["state"] = "PARSED"
    t["result"] = None
    for field in (t.get("parse") or {}).get("fields", []):
        pid = field.get("id")
        if pid in candidate.params:
            field["value"] = candidate.params[pid].value
            field["status"] = "user-confirmed"
            field["confidence"] = 1.0
    issues = _issues_payload(candidate, include_model=False)
    save_task(
        tid,
        {"task_id": tid, "state": "PARSED", "issues": issues},
        spec=candidate,
        state="PARSED",
        db=_DB,
    )
    return {
        "task_id": tid,
        "state": "PARSED",
        "issues": issues,
        "model": validation["summary"],
        "validation": validation,
        "params": {pid: param.value for pid, param in candidate.params.items()},
        "spec": candidate.to_dict(),
    }


@app.post("/api/tasks/{tid}/features/coaxial-hole")
def add_coaxial_hole(tid: str, req: CoaxialHoleReq) -> dict[str, Any]:
    """Add or update a through-hole on the shaft centerline."""
    t = _get(tid)
    candidate = t["spec"].clone()
    if candidate.kind != "shaft":
        raise HTTPException(status_code=422, detail="当前特征只适用于阶梯轴")

    evidence = Evidence(
        source="user:coaxial-hole",
        status=EvidenceStatus.USER_CONFIRMED,
        confidence=1.0,
        note="用户要求创建同心贯穿孔",
    )
    if "shaft.hole_d" in candidate.params:
        candidate.params["shaft.hole_d"].value = req.diameter_mm
        candidate.params["shaft.hole_d"].evidence.append(evidence)
    else:
        candidate.add_param(
            Param(
                id="shaft.hole_d",
                value=req.diameter_mm,
                kind="geometry",
                evidence=[evidence],
            )
        )
    candidate.add_feature(
        Feature(
            id="shaft_coaxial_hole",
            kind="through_hole",
            params=["shaft.hole_d"],
            depends_on=["shaft_body"],
        )
    )

    from .validation import validate_model

    validation = validate_model(candidate, use_kernel=True)
    if not validation["valid"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "同轴孔未通过几何检查",
                "validation": validation,
            },
        )

    t["spec"] = candidate
    t["state"] = "PARSED"
    t["result"] = None
    parse = t.get("parse") or {}
    fields = parse.setdefault("fields", [])
    field = next((item for item in fields if item.get("id") == "shaft.hole_d"), None)
    field_payload = {
        "id": "shaft.hole_d",
        "value": req.diameter_mm,
        "confidence": 1.0,
        "status": "user-confirmed",
        "source": "user:coaxial-hole",
        "mode": "A0",
        "needs_confirm": False,
    }
    if field is None:
        fields.append(field_payload)
    else:
        field.update(field_payload)

    issues = _issues_payload(candidate, include_model=False)
    save_task(
        tid,
        {"task_id": tid, "state": "PARSED", "issues": issues},
        spec=candidate,
        state="PARSED",
        db=_DB,
    )
    return {
        "task_id": tid,
        "state": "PARSED",
        "feature": {
            "id": "shaft_coaxial_hole",
            "kind": "through_hole",
            "diameter_mm": req.diameter_mm,
        },
        "issues": issues,
        "model": validation["summary"],
        "validation": validation,
        "params": {pid: param.value for pid, param in candidate.params.items()},
        "spec": candidate.to_dict(),
        "parse": parse,
    }


@app.post("/api/tasks/{tid}/features/apply")
def apply_parametric_feature(tid: str, req: FeatureApplyReq) -> dict[str, Any]:
    """Apply a declarative modeling feature and validate the rebuilt body."""
    t = _get(tid)
    candidate = t["spec"].clone()
    try:
        applied = apply_feature_to_spec(
            candidate,
            req.operation,
            req.parameters,
            req.feature_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    from .validation import validate_model

    validation = validate_model(candidate, use_kernel=True)
    if not validation["valid"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": f"{applied['label']}未通过几何校验",
                "validation": validation,
            },
        )

    t["spec"] = candidate
    t["state"] = "PARSED"
    t["result"] = None
    parse = t.get("parse") or {}
    fields = parse.setdefault("fields", [])
    for name, value in applied["parameters"].items():
        pid = parameter_id(req.operation, name, applied["id"])
        field = next((item for item in fields if item.get("id") == pid), None)
        field_payload = {
            "id": pid,
            "value": value,
            "confidence": 1.0,
            "status": "user-confirmed",
            "source": f"user:feature:{req.operation}",
            "mode": "A0",
            "needs_confirm": False,
        }
        if field is None:
            fields.append(field_payload)
        else:
            field.update(field_payload)

    issues = _issues_payload(candidate, include_model=False)
    save_task(
        tid,
        {"task_id": tid, "state": "PARSED", "issues": issues},
        spec=candidate,
        state="PARSED",
        db=_DB,
    )
    return {
        "task_id": tid,
        "state": "PARSED",
        "feature": applied,
        "issues": issues,
        "model": validation["summary"],
        "validation": validation,
        "params": {pid: param.value for pid, param in candidate.params.items()},
        "spec": candidate.to_dict(),
        "parse": parse,
    }


@app.post("/api/projects/assembly/check")
def check_project_assembly(req: AssemblyCheckReq) -> dict[str, Any]:
    """检查项目内多个板类零件的安装接口一致性。"""
    from .assembly import check_assembly

    parts = []
    for tid in req.task_ids:
        task = _get(tid)
        drawing = (task.get("parse") or {}).get("drawing") or {}
        parts.append(
            {
                "task_id": tid,
                "name": drawing.get("source")
                or task.get("source_file")
                or tid,
                "spec": task["spec"],
            }
        )
    return check_assembly(
        parts,
        position_tolerance=req.position_tolerance,
        thickness_tolerance=req.thickness_tolerance,
    )


def _do_fix(tid: str, req: FixReq) -> dict[str, Any]:
    """执行修复闭环（同步与异步端点共用）。"""
    t = _get(tid)
    if t["spec"].kind == "generic":
        raise HTTPException(
            status_code=409,
            detail="通用图纸理解已完成，但零件族或关键尺寸尚未确认，不能执行参数修复",
        )
    budget = req.budget if req.budget is not None else t["budget"]
    thr = req.auto_threshold if req.auto_threshold is not None else t["auto_threshold"]
    # 修复前快照，用于"修复前后对比"
    t["before_values"] = {pid: p.value for pid, p in t["spec"].params.items()}
    t["before_issues"] = _issues_payload(t["spec"])

    with metrics.Timer("fix.duration", dimensions={"mode": req.mode.value}):
        result = run_repair_loop(
            t["spec"], budget=budget, auto_threshold=thr,
            mode=req.mode, task_id=tid,
            approved_issue_ids=set(req.approved_issue_ids),
            llm_config=(
                req.llm_config.model_dump(exclude_none=True)
                if req.llm_config
                else None
            ),
        )
    t["result"] = result
    result["spec"] = t["spec"].to_dict()
    t["state"] = result["state"]
    save_task(
        tid,
        result,
        spec=t["spec"],
        state=result["state"],
        db=_DB,
        extra={
            "before_values": t["before_values"],
            "before_issues": t["before_issues"],
        },
    )

    metrics.emit("fix.completed", dimensions={"state": str(result.get("state"))})
    metrics.emit("issue.detected", len(result.get("issues") or []))
    metrics.emit("fix.rounds", (result.get("budget") or {}).get("used", 0))
    metrics.emit("fix.remaining", len(result.get("remaining") or []))
    return result


@app.post("/api/tasks/{tid}/fix")
def fix_task(tid: str, req: FixReq) -> dict[str, Any]:
    return _do_fix(tid, req)


@app.post("/api/tasks/{tid}/fix/async")
def fix_task_async(tid: str, req: FixReq) -> dict[str, Any]:
    """异步修复：立即返回 job_id，前端轮询 GET /api/jobs/{job_id}。

    配置了 FN_ENDPOINT 时把任务交给函数工作流执行（Serverless 异步化）。
    """
    t = _get(tid)  # 任务不存在则尽早 404

    remote_payload: dict[str, Any] | None = None
    if cloud.fn_available():
        remote_payload = {
            "task_id": tid,
            "spec": t["spec"].to_dict(),
            "budget": req.budget if req.budget is not None else t["budget"],
            "auto_threshold": req.auto_threshold if req.auto_threshold is not None else t["auto_threshold"],
            "mode": req.mode.value,
        }

    job_id = jobs.submit("fix", _do_fix, tid, req, remote_payload=remote_payload)
    return {
        "job_id": job_id,
        "task_id": tid,
        "mode": "functiongraph" if remote_payload else "local",
        "poll": f"/api/jobs/{job_id}",
    }


@app.get("/api/tasks/{tid}/report")
def get_report(tid: str) -> dict[str, Any]:
    t = _get(tid)
    if t["result"] is None:
        if t["spec"].kind == "generic":
            drawing = (t.get("parse") or {}).get("drawing") or {}
            return {
                "task_id": tid,
                "state": "AWAIT_CONFIRM",
                "understanding": drawing.get("understanding"),
                "model": geometry_summary(t["spec"]),
            }
        raise HTTPException(status_code=409, detail="尚未执行修复")
    return {"task_id": tid, "result": t["result"], "model": geometry_summary(t["spec"])}


@app.post("/api/tasks/{tid}/export")
def export_task(tid: str, upload: bool | None = None) -> dict[str, Any]:
    """导出 STEP/STL。upload=true 或已配置 OBS 时，同时上传产物并返回预签名链接。"""
    t = _get(tid)
    with metrics.Timer("export.duration"):
        paths = export_step_stl(t["spec"], f"outputs/{tid}")

    files = [p for p in paths.values() if os.path.isfile(p)]
    payload: dict[str, Any] = {"paths": paths}

    do_upload = cloud.obs_available() if upload is None else upload
    if do_upload and files:
        payload["storage"] = obs.upload_files(files, prefix=f"{tid}/export")
    return payload

@app.get("/api/meta")
def get_meta() -> dict[str, Any]:
    """能力探测：前端据此决定是否展示增强功能。"""
    from .parse import THRESH_HIGH, THRESH_LOW

    return {
        "llm_available": llm_available(),
        "cadquery_available": cadquery_available(),
        "thresholds": {"high": THRESH_HIGH, "low": THRESH_LOW},
        # 华为云服务接入状态（未配置时为 available=False，不影响主闭环）
        "cloud": cloud.status(),
        "metrics": metrics.status(),
        "jobs": jobs.stats(),
    }


@app.get("/api/cloud/status")
def cloud_status(probe: bool = False) -> dict[str, Any]:
    """华为云服务状态。probe=true 时额外做一次 OBS 连通性检查（会发起网络请求）。"""
    payload: dict[str, Any] = {"status": cloud.status()}
    if probe:
        payload["obs_probe"] = obs.probe()
    return payload


@app.get("/api/metrics/summary")
def metrics_summary(limit: int = 5000) -> dict[str, Any]:
    """指标看板数据：调用量、时延分位、错误率（本地缓冲聚合，无需云环境）。"""
    return metrics.summary(limit=max(1, min(limit, 5000)))


@app.post("/api/metrics/push")
def metrics_push() -> dict[str, Any]:
    """把本地缓冲的指标批量推送到 CES（需配置 CES_AK/CES_SK 与 SDK）。"""
    return metrics.push_ces()


@app.get("/api/jobs")
def list_jobs(limit: int = 20) -> dict[str, Any]:
    return {"jobs": jobs.list_jobs(limit=max(1, min(limit, 100)))}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    rec = jobs.get(job_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"任务不存在: {job_id}")
    return rec


@app.get("/api/tasks/{tid}/compare")
def compare_task(tid: str) -> dict[str, Any]:
    """修复前后对比：参数差异 + 问题集差异。"""
    t = _get(tid)
    if t["result"] is None:
        raise HTTPException(status_code=409, detail="尚未执行修复")

    before_values = dict(t.get("before_values") or {})
    if not before_values:
        # 兼容旧任务/重启回灌：从修复记录里的 changes 重建“修复前”参数快照。
        for fix in (t["result"].get("fixes") or []):
            for change in fix.get("changes") or []:
                if isinstance(change, dict) and change.get("param") is not None:
                    before_values.setdefault(change["param"], change.get("old"))
    after_values = t["result"].get("final_values", {})
    changed = [
        {"param": pid, "before": before_values[pid], "after": val,
         "delta": round(val - before_values[pid], 4)}
        for pid, val in after_values.items()
        if pid in before_values and isinstance(before_values[pid], (int, float))
        and abs(before_values[pid] - val) > 1e-9
    ]
    before_issues = t.get("before_issues") or (t["result"].get("issues") or [])
    before_ids = {i["constraint_id"] for i in before_issues if i.get("constraint_id")}
    after_ids = {i["constraint_id"] for i in _issues_payload(t["spec"]) if i.get("constraint_id")}

    return {
        "task_id": tid,
        "changed_params": changed,
        "resolved": sorted(before_ids - after_ids),
        "remaining": sorted(after_ids),
        "before_issue_count": len(before_ids),
        "after_issue_count": len(after_ids),
    }


@app.post("/api/tasks/{tid}/explain")
def explain_task(tid: str, use_llm: bool = True) -> dict[str, Any]:
    """审查—修复说明（有模型用模型，无模型退化为确定性摘要）。"""
    t = _get(tid)
    if t["result"] is None:
        raise HTTPException(status_code=409, detail="尚未执行修复")
    return explain_run(t["result"], use_llm=use_llm)


@app.post("/api/tasks/{tid}/evidence")
def evidence_task(tid: str, upload: bool | None = None) -> dict[str, Any]:
    """生成并校验证据包（含文件 SHA-256 清单）。

    upload=None 表示自动：配置了 OBS 就同步上传，manifest 会记录对象 key 与 ETag。
    """
    t = _get(tid)
    if t["result"] is None:
        raise HTTPException(status_code=409, detail="尚未执行修复")

    outdir = f"{_OUTPUTS}/{tid}"
    os.makedirs(outdir, exist_ok=True)
    with metrics.Timer("export.duration", dimensions={"kind": "evidence"}):
        extra = [p for p in export_step_stl(t["spec"], outdir).values() if os.path.isfile(p)]

    with metrics.Timer("evidence.duration"):
        manifest = build_evidence(
            tid, t["result"], outdir=_EVIDENCE,
            extra_files=extra, spec_snapshot=t["spec"].to_dict(),
            upload=upload,
        )
    verification = verify_evidence(manifest["manifest_path"])
    metrics.emit("evidence.generated", dimensions={"ok": str(verification.get("all_ok"))})

    return {
        "manifest": {k: v for k, v in manifest.items() if k != "manifest_path"},
        "verification": verification,
    }
