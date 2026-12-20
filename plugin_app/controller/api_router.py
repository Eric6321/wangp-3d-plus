"""FastAPI router implementing SD section 4.1 StudioController HTTP and SSE endpoints."""
from __future__ import annotations

import mimetypes
from pathlib import Path
import queue
from typing import Iterator, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    AssetSummary,
    DeepyAssetPlan,
    PipelineStage,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)
from plugin_app.job_orchestrator import (
    InvalidStateTransitionError,
    PrerequisiteMissingError,
)

from .studio_controller import StudioController

_ALLOWED_STATIC_FILES = frozenset(
    {
        "viewer.html",
        "viewer_state.js",
        "asset_viewer_bridge.js",
        "viewer.css",
    }
)

_MEDIA_TYPE_OVERRIDES = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".glb": "model/gltf-binary",
    ".png": "image/png",
    ".json": "application/json; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
}


class CreateJobRequest(BaseModel):
    name: str
    category: AssetCategory
    stage1_config: Optional[Stage1Config] = None
    stage2_config: Optional[Stage2Config] = None
    stage3_config: Optional[Stage3Config] = None
    stage4b_config: Optional[Stage4BConfig] = None


class RunJobRequest(BaseModel):
    start_stage: PipelineStage = PipelineStage.STAGE1_GENERATE
    stop_after: Optional[PipelineStage] = None


class PublishJobRequest(BaseModel):
    target_project_dir: Optional[str] = None
    relative_subdir: str = "assets/generated"


class PlanPromptRequest(BaseModel):
    prompt: str
    seed: int = 42


def create_studio_router(
    controller: StudioController,
    static_dir: Path,
) -> APIRouter:
    """建立掛載於 /studio 的 FastAPI APIRouter。"""
    router = APIRouter(prefix="/studio", tags=["wangp-3d-studio"])
    static_root = Path(static_dir).resolve()

    @router.post("/plan-prompt", response_model=DeepyAssetPlan)
    def plan_prompt(req: PlanPromptRequest) -> DeepyAssetPlan:
        return controller.plan_prompt_with_deepy(req.prompt, seed=req.seed)

    @router.post("/jobs", response_model=AssetManifest)
    def create_job(req: CreateJobRequest) -> AssetManifest:
        return controller.create_job(
            name=req.name,
            category=req.category,
            s1=req.stage1_config,
            s2=req.stage2_config,
            s3=req.stage3_config,
            s4b=req.stage4b_config,
        )

    @router.get("/jobs", response_model=list[AssetSummary])
    def list_jobs() -> list[AssetSummary]:
        return controller.list_jobs()

    @router.get("/jobs/{asset_id}", response_model=AssetManifest)
    def get_job(asset_id: str) -> AssetManifest:
        try:
            return controller.get_job(asset_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/jobs/{asset_id}/run")
    def run_job(asset_id: str, req: RunJobRequest) -> dict[str, object]:
        try:
            accepted = controller.run_job_async(
                asset_id=asset_id,
                start_stage=req.start_stage,
                stop_after=req.stop_after,
            )
            return {"asset_id": asset_id, "job_accepted": accepted}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/jobs/{asset_id}/cancel")
    def cancel_job(asset_id: str) -> dict[str, object]:
        return {"asset_id": asset_id, "cancelled": controller.cancel_job(asset_id)}

    @router.get("/jobs/{asset_id}/logs/stream")
    def stream_logs(
        asset_id: str,
        once: bool = Query(default=False, description="Flush snapshot + history then close"),
        max_events: int = Query(default=0, ge=0, description="Optional cap on streamed events"),
    ) -> StreamingResponse:
        try:
            manifest = controller.get_job(asset_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        def _event_generator() -> Iterator[str]:
            sent = 0
            yield controller.log_bus.format_sse(
                "snapshot",
                {
                    "asset_id": asset_id,
                    "status": manifest.status.value,
                    "running": controller.is_job_running(asset_id),
                },
            )
            sent += 1

            for ev in controller.log_bus.get_history(asset_id):
                yield controller.log_bus.format_sse(ev.event_type, ev.payload)
                sent += 1
                if max_events and sent >= max_events:
                    return

            if once or (max_events and sent >= max_events):
                return

            sub_q, unsubscribe = controller.log_bus.subscribe(asset_id)
            try:
                while True:
                    try:
                        ev = sub_q.get(timeout=1.0)
                        yield controller.log_bus.format_sse(ev.event_type, ev.payload)
                        sent += 1
                        if max_events and sent >= max_events:
                            return
                    except queue.Empty:
                        yield ": keep-alive\n\n"
            finally:
                unsubscribe()

        return StreamingResponse(
            _event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @router.post("/jobs/{asset_id}/manual-edit/open")
    def open_manual_edit(asset_id: str) -> dict[str, object]:
        try:
            return controller.open_manual_edit(asset_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (InvalidStateTransitionError, PrerequisiteMissingError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/jobs/{asset_id}/manual-edit/sync", response_model=AssetManifest)
    def sync_manual_edit(asset_id: str) -> AssetManifest:
        try:
            return controller.sync_manual_edit(asset_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (InvalidStateTransitionError, PrerequisiteMissingError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/jobs/{asset_id}/publish", response_model=AssetManifest)
    def publish_job(asset_id: str, req: PublishJobRequest) -> AssetManifest:
        try:
            target = Path(req.target_project_dir) if req.target_project_dir else None
            return controller.publish_job(
                asset_id=asset_id,
                target_project_dir=target,
                relative_subdir=req.relative_subdir,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (InvalidStateTransitionError, PrerequisiteMissingError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/assets/{asset_id}/{rel_path:path}")
    def get_sandboxed_asset(asset_id: str, rel_path: str) -> FileResponse:
        try:
            resolved = controller.resolve_asset_file(asset_id, rel_path)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        media_type = _MEDIA_TYPE_OVERRIDES.get(
            resolved.suffix.lower(),
            mimetypes.guess_type(str(resolved))[0] or "application/octet-stream",
        )
        return FileResponse(path=resolved, media_type=media_type)

    @router.get("/static/{filename}")
    def get_static_viewer_file(filename: str) -> FileResponse:
        if filename not in _ALLOWED_STATIC_FILES:
            raise HTTPException(status_code=403, detail=f"Forbidden static file: {filename}")
        target = (static_root / filename).resolve()
        if not target.is_relative_to(static_root) or not target.is_file():
            raise HTTPException(status_code=404, detail=f"Static file not found: {filename}")
        media_type = _MEDIA_TYPE_OVERRIDES.get(target.suffix.lower(), "application/octet-stream")
        return FileResponse(path=target, media_type=media_type)

    return router
