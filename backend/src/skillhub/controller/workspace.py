"""workspace 目录管理：每个 adapter 独立 workspace，自动创建、清理、路径解析。"""
from __future__ import annotations

import os
import shutil
from pathlib import Path


def _workspace_root() -> Path:
    """解析 workspace 根目录（兼容 SKILLHUB_ROOT 环境变量）。"""
    override = os.environ.get("SKILLHUB_ROOT")
    if override:
        return Path(override).resolve()
    # 默认：backend/src/skillhub/controller/../../../../ = workspace root
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config").is_dir() and (parent / "plugin").is_dir():
            return parent
    return here.parents[4]


class WorkspaceManager:
    """管理 adapter 的独立 workspace。"""

    def __init__(self, adapter_id: str, adapter_dir: Path | None = None) -> None:
        self.adapter_id = adapter_id
        if adapter_dir is not None:
            # workspace 放在 adapter 自己的目录下（plugin/<id>/workspace/）
            self.root = adapter_dir / "workspace"
        else:
            self.root = _workspace_root() / "plugin" / adapter_id / "workspace"

    # ───────────────────── 路径解析 ─────────────────────

    def input_path(self, request_id: str) -> Path:
        """输入资源目录：workspace/input/<request_id>/"""
        return self.root / "input" / request_id

    def output_path(self, request_id: str) -> Path:
        """输出资源目录：workspace/output/<request_id>/"""
        return self.root / "output" / request_id

    def log_path(self) -> Path:
        """日志目录：workspace/logs/"""
        return self.root / "logs"

    # ───────────────────── 生命周期 ─────────────────────

    def ensure(self) -> None:
        """确保目录存在；目录不可写时降级到 data/workspace/<id>/。

        注意：目录已存在时 mkdir(exist_ok=True) 不会报错，所以这里额外做一次写探针。
        """
        try:
            self._ensure_at(self.root)
            self._probe(self.root)
        except (PermissionError, OSError):
            fallback = _workspace_root() / "data" / "workspace" / self.adapter_id
            self._ensure_at(fallback)
            self.root = fallback

    @staticmethod
    def _ensure_at(root: Path) -> None:
        for d in (root / "input", root / "output", root / "logs"):
            d.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _probe(root: Path) -> None:
        probe = root / "input" / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)

    def clean_request(self, request_id: str) -> None:
        """清理某次请求的临时目录（可选，定期清理用）。"""
        for d in (self.input_path(""), self.output_path("")):
            target = d / request_id
            if target.exists():
                shutil.rmtree(target, ignore_errors=True)

    def purge(self) -> None:
        """彻底清空整个 workspace（adapter 卸载/彻底删除时）。"""
        if self.root.exists():
            shutil.rmtree(self.root, ignore_errors=True)

    def get_workspace_root(self) -> Path:
        return self.root

    # ───────────────────── 类型分类（可选） ─────────────────────

    def classify_output(self, filename: str) -> str:
        """根据扩展名把输出文件归类到 output/<type>/。"""
        ext = Path(filename).suffix.lower()
        if ext in {".wav", ".mp3", ".flac", ".ogg", ".m4a"}:
            return "audio"
        if ext in {".mp4", ".mov", ".avi", ".mkv", ".webm"}:
            return "video"
        if ext in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff"}:
            return "image"
        return "file"

    def output_type_dir(self, request_id: str, filename: str) -> Path:
        """输出文件的最终落盘目录：output/<request_id>/<type>/"""
        typ = self.classify_output(filename)
        return self.output_path("") / request_id / typ