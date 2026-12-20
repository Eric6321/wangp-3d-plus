"""Strict static asset file sandbox confined to workspaces/{asset_id}/."""
from __future__ import annotations

from pathlib import Path, PurePosixPath
import re

_DRIVE_PREFIX_RE = re.compile(r"^[a-zA-Z]:")


class StaticAssetSandbox:
    """將前端靜態檔存取嚴格限縮於 workspaces/{asset_id}/ 內並強制副檔名白名單。"""

    def __init__(
        self,
        workspaces_root: Path,
        allowed_exts: tuple[str, ...] = (".glb", ".png", ".json", ".log"),
    ) -> None:
        self._workspaces_root = Path(workspaces_root).resolve()
        self._allowed_exts = frozenset(ext.lower() for ext in allowed_exts)

    def resolve_asset_file(self, asset_id: str, rel_path: str) -> Path:
        if (
            not asset_id
            or "/" in asset_id
            or "\\" in asset_id
            or "\x00" in asset_id
            or ".." in asset_id
        ):
            raise PermissionError(f"非法的 asset_id: {asset_id!r}")

        if not rel_path or "\x00" in rel_path:
            raise PermissionError(f"非法的相對路徑: {rel_path!r}")

        normalized_raw = rel_path.replace("\\", "/")
        if normalized_raw.startswith("/") or _DRIVE_PREFIX_RE.match(normalized_raw):
            raise PermissionError(f"禁止絕對路徑或磁碟機代號: {rel_path!r}")

        parts = PurePosixPath(normalized_raw).parts
        if not parts or any(part in ("..", "") for part in parts):
            raise PermissionError(f"偵測到路徑穿越企圖: {rel_path!r}")

        ws_root = (self._workspaces_root / asset_id).resolve()
        if not ws_root.is_relative_to(self._workspaces_root) or ws_root == self._workspaces_root:
            raise PermissionError(f"工作區路徑越權: {asset_id!r}")

        candidate = (ws_root / Path(*parts)).resolve()
        if not candidate.is_relative_to(ws_root):
            raise PermissionError(f"目標檔案超出工作區沙盒範圍: {rel_path!r}")

        if candidate.suffix.lower() not in self._allowed_exts:
            raise PermissionError(f"不允許存取的副檔名: {candidate.suffix!r}")

        if not candidate.is_file():
            raise FileNotFoundError(f"找不到受控資產檔案: {rel_path}")

        return candidate
