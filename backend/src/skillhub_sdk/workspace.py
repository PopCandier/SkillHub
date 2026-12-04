"""工作区工具：给 Adapter 开发者提供约定好的输入/输出目录与读写方法。

约定（平台侧统一执行）：
    plugin/<adapter_id>/workspace/
    ├── input/<request_id>/   ← Agent/用户传入的资源（只读语义）
    ├── output/<request_id>/  ← Adapter 产出的资源（平台/Agent 在这里取）
    └── logs/                 ← 运行日志

Adapter 里直接用：

    from skillhub_sdk import workspace

    @skill(name="...")
    def my_skill(request_id: str) -> dict:
        # 读输入
        path = workspace.input_path(request_id, "photo.png")
        # 写输出
        out = workspace.output_path(request_id, "result.json")
        out.write_text(...)
        return {"result_path": str(out)}
"""
from __future__ import annotations

import os
import re
from pathlib import Path

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]+$")


def _workspace_root() -> Path:
    """解析 adapter 工作区根目录。

    优先 SKILLHUB_WORKSPACE 环境变量（Controller 注入）；
    其次 adapter 目录下的 workspace/（plugin/<id>/workspace）；
    最后当前目录下的 workspace/。
    """
    override = os.environ.get("SKILLHUB_WORKSPACE")
    if override:
        return Path(override).resolve()

    adapter_id = os.environ.get("SKILLHUB_ADAPTER_ID", "")
    if adapter_id and _SAFE_ID.match(adapter_id):
        here = Path(__file__).resolve()
        # backend/src/skillhub_sdk/workspace.py → 向上找工作区根
        for parent in here.parents:
            candidate = parent / "plugin" / adapter_id / "workspace"
            if (parent / "plugin").is_dir():
                return candidate
            if (parent / "workspace").is_dir():
                return parent / "workspace"
    return Path.cwd() / "workspace"


def _writable(path: Path) -> bool:
    """目录可写探针（已存在时 mkdir(exist_ok=True) 不报错，需实测）。"""
    probe = path / "input" / ".write_probe"
    try:
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except (OSError, PermissionError):
        return False


class Workspace:
    """adapter 工作区：input/<request_id>/ 读、output/<request_id>/ 写。"""

    def __init__(self, root: Path | str | None = None) -> None:
        if root is not None:
            self.root = Path(root).resolve()
            return
        # 首选 plugin/<id>/workspace；ACL 受限时降级到 data/workspace/<id>/
        primary = _workspace_root()
        if _writable(primary):
            self.root = primary
        else:
            adapter_id = os.environ.get("SKILLHUB_ADAPTER_ID", "adapter")
            here = Path(__file__).resolve()
            for parent in here.parents:
                if (parent / "data").is_dir():
                    self.root = parent / "data" / "workspace" / adapter_id
                    return
            self.root = Path.cwd() / "data" / "workspace" / adapter_id

    # ───────────────────── 路径 ─────────────────────

    def input_path(self, request_id: str, filename: str = "") -> Path:
        """输入资源路径：workspace/input/<request_id>/[filename]"""
        safe = _safe_request_id(request_id)
        path = self.root / "input" / safe
        if filename:
            path = path / _safe_name(filename)
        return path

    def output_path(self, request_id: str, filename: str = "") -> Path:
        """输出资源路径：workspace/output/<request_id>/[filename]"""
        safe = _safe_request_id(request_id)
        path = self.root / "output" / safe
        if filename:
            path = path / _safe_name(filename)
        return path

    def ensure(self) -> None:
        """确保目录存在（input / output / logs）。"""
        for d in (self.root / "input", self.root / "output", self.root / "logs"):
            d.mkdir(parents=True, exist_ok=True)

    # ───────────────────── 便捷读写 ─────────────────────

    def read_input(self, request_id: str, filename: str) -> bytes:
        """读取输入文件（不存在抛 FileNotFoundError）。"""
        path = self.input_path(request_id, filename)
        if not path.is_file():
            raise FileNotFoundError(f"输入文件不存在：{path}")
        return path.read_bytes()

    def write_output(self, request_id: str, filename: str, data: bytes | str) -> Path:
        """写入输出文件，自动建目录，返回绝对路径。"""
        self.ensure()
        path = self.output_path(request_id, filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("utf-8")
        path.write_bytes(data)
        return path

    def new_output(self, request_id: str, filename: str | None = None, prefix: str = "card") -> Path:
        """生成一个不冲突的输出文件名（带时间戳/序号），返回路径。"""
        self.ensure()
        if filename:
            path = self.output_path(request_id, filename)
        else:
            import time

            stem = f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}"
            path = self.output_path(request_id, f"{stem}.png")
            n = 1
            while path.exists():
                path = self.output_path(request_id, f"{stem}-{n}.png")
                n += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


def _safe_request_id(request_id: str) -> str:
    """request_id 只允许安全字符，防止路径穿越。"""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(request_id))
    return safe or "default"


def _safe_name(filename: str) -> str:
    """只取文件名，去掉目录部分。"""
    name = os.path.basename(str(filename))
    return name or "file"


# 模块级单例：from skillhub_sdk import workspace 后直接 workspace.input_path(...)
workspace = Workspace()