"""Atomic manifest persistence and per-asset workspace isolation repository."""
from __future__ import annotations

import logging
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from .configs import Stage1Config, Stage2Config, Stage3Config, Stage4BConfig
from .enums import AssetCategory
from .manifest import AssetManifest, AssetSummary

logger = logging.getLogger(__name__)


class ManifestRepository:
    """管理 workspaces/{asset_id}/ 目錄結構與 asset_manifest.json 原子讀寫。"""

    MANIFEST_FILENAME = "asset_manifest.json"
    WORKSPACE_SUBDIRS: tuple[str, ...] = (
        "logs",
        "01_raw",
        "02_baked",
        "03_rigged",
        "04_godot_verify",
    )

    def __init__(self, workspaces_root: Path) -> None:
        self.workspaces_root = Path(workspaces_root)

    @staticmethod
    def sanitize_slug(name: str) -> str:
        """轉小寫並將非 [a-z0-9] 正規化為單一底線；全中文或符號時回退為 'asset'。"""
        normalized = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        return normalized if normalized else "asset"

    @classmethod
    def generate_asset_id(
        cls,
        category: AssetCategory,
        name: str,
        now: Optional[datetime] = None,
    ) -> tuple[str, str]:
        """產生符合 {category}_{slug}_{yyyymmdd}_{4hex} 規範的 (asset_id, slug)。"""
        slug = cls.sanitize_slug(name)
        dt = now if now is not None else datetime.now(timezone.utc)
        date_str = dt.strftime("%Y%m%d")
        hex4 = secrets.token_hex(2)
        asset_id = f"{category.value}_{slug}_{date_str}_{hex4}"
        return asset_id, slug

    def workspace_dir(self, asset_id: str) -> Path:
        if not asset_id or "/" in asset_id or "\\" in asset_id or ".." in asset_id:
            raise ValueError(f"無效的 asset_id: {asset_id!r}")
        return self.workspaces_root / asset_id

    def manifest_path(self, asset_id: str) -> Path:
        return self.workspace_dir(asset_id) / self.MANIFEST_FILENAME

    def create_workspace(
        self,
        asset_name: str,
        category: AssetCategory,
        *,
        stage1_config: Optional[Stage1Config] = None,
        stage2_config: Optional[Stage2Config] = None,
        stage3_config: Optional[Stage3Config] = None,
        stage4b_config: Optional[Stage4BConfig] = None,
        now: Optional[datetime] = None,
    ) -> AssetManifest:
        """建立隔離工作區目錄與五個標準子目錄，並原子寫入初始 Manifest。"""
        asset_id, slug = self.generate_asset_id(category=category, name=asset_name, now=now)
        ws_dir = self.workspace_dir(asset_id)
        ws_dir.mkdir(parents=True, exist_ok=True)
        for subdir in self.WORKSPACE_SUBDIRS:
            (ws_dir / subdir).mkdir(parents=True, exist_ok=True)

        ts = now if now is not None else datetime.now(timezone.utc)
        manifest = AssetManifest(
            asset_id=asset_id,
            asset_name=asset_name,
            slug=slug,
            category=category,
            stage1_config=stage1_config or Stage1Config(),
            stage2_config=stage2_config or Stage2Config(),
            stage3_config=stage3_config or Stage3Config(),
            stage4b_config=stage4b_config or Stage4BConfig(),
            created_at=ts,
            updated_at=ts,
        )
        self.save_atomic(manifest)
        return manifest

    def save_atomic(self, manifest: AssetManifest) -> Path:
        """更新 updated_at 並透過 .tmp + flush + fsync + os.replace 原子落盤。"""
        ws_dir = self.workspace_dir(manifest.asset_id)
        ws_dir.mkdir(parents=True, exist_ok=True)

        manifest.updated_at = datetime.now(timezone.utc)
        target_path = ws_dir / self.MANIFEST_FILENAME
        tmp_path = ws_dir / f"{self.MANIFEST_FILENAME}.tmp"

        payload = manifest.model_dump_json(indent=2)
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())

        os.replace(tmp_path, target_path)
        return target_path

    def load(self, asset_id: str) -> AssetManifest:
        """讀取並驗證指定資產的 asset_manifest.json；不存在時拋出 FileNotFoundError。"""
        path = self.manifest_path(asset_id)
        if not path.is_file():
            raise FileNotFoundError(f"找不到資產清單檔案: {path}")
        raw = path.read_text(encoding="utf-8")
        return AssetManifest.model_validate_json(raw)

    def list_summaries(self) -> list[AssetSummary]:
        """掃描 workspaces_root 下所有有效資產，依 updated_at 由新到舊排序回傳。"""
        if not self.workspaces_root.is_dir():
            return []

        summaries: list[AssetSummary] = []
        for entry in self.workspaces_root.iterdir():
            if not entry.is_dir():
                continue
            mf_path = entry / self.MANIFEST_FILENAME
            if not mf_path.is_file():
                continue
            try:
                manifest = AssetManifest.model_validate_json(mf_path.read_text(encoding="utf-8"))
                summaries.append(AssetSummary.from_manifest(manifest))
            except (OSError, ValidationError, ValueError) as exc:
                logger.warning("略過損毀或無法解析的工作區清單 %s: %s", mf_path, exc)

        summaries.sort(key=lambda item: item.updated_at, reverse=True)
        return summaries
