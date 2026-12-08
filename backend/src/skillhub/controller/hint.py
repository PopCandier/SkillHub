"""生成 skillhub_sdk 的 IDE 提示副本（纯声明，无实现）。

产物：<adapter 目录>/skillhub_sdk/
    __init__.py / base.py / decorators.py / protocol.py / script.py / workspace.py
    README.md / HINT_VERSION

这个副本只给 IDE 补全和查阅用；运行时 runner 把 adapter 目录 append 到
sys.path 末尾，平台真实 SDK 永远优先，副本不参与执行。
"""
from __future__ import annotations

import inspect
import shutil
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SDK_DIR = ROOT / "backend" / "src" / "skillhub_sdk"

MODULES = ["base", "decorators", "protocol", "script", "workspace"]

SKIP_NAMES = {
    "annotations", "Any", "Callable", "Iterable", "Mapping", "Sequence",
    "Path", "Optional", "Union", "List", "Dict", "Tuple",
    "ABC", "abstractmethod", "asyncio", "inspect", "json", "re", "typing",
    "os", "shutil", "subprocess", "time", "locale", "contextlib", "dataclasses",
}

HEADER = '''"""SkillHub SDK 提示副本（自动生成，请勿修改）。

仅供 IDE 补全与查阅；运行时由平台提供真实实现。
生成自 skillhub_sdk {version}。
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

'''

README = """# skillhub_sdk（IDE 提示副本）

这个目录由 SkillHub **自动生成**，只用于：

- 编辑器里不爆红（`from skillhub_sdk import skill` 可解析）
- 悬停查看参数、类型、文档说明
- 跳转查阅 API

## 注意

- **不要修改**：下次「更新 Adapter」会被覆盖。
- **不参与运行**：平台把 Adapter 目录追加到 `sys.path` 末尾，运行时会优先加载真实的 SDK。
- 想看完整实现，请查看平台安装目录下的 `backend/src/skillhub_sdk`。
"""


def _sdk():
    if str(ROOT / "backend" / "src") not in sys.path:
        sys.path.insert(0, str(ROOT / "backend" / "src"))
    import skillhub_sdk

    return skillhub_sdk


def _sig(obj) -> str:
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return "(...)"


def _doc(obj, indent: str = "") -> list[str]:
    doc = inspect.getdoc(obj) or ""
    if not doc:
        return []
    lines = [f'{indent}"""{doc.splitlines()[0]}']
    rest = doc.splitlines()[1:]
    if rest:
        lines.extend(f"{indent}{line}".rstrip() for line in rest)
    lines.append(f'{indent}"""')
    return lines


def _literal(value):
    if isinstance(value, (str, int, float, bool, type(None))):
        return repr(value)
    return None


def _is_own(value, module_name: str | None = None) -> bool:
    """只保留 skillhub_sdk 自己定义在当前模块里的对象。"""
    if isinstance(value, types.ModuleType):
        return False
    owner = getattr(value, "__module__", None)
    if owner is not None and not str(owner).startswith("skillhub_sdk"):
        return False
    if module_name and owner is not None and str(owner) != f"skillhub_sdk.{module_name}":
        return False
    return True


def _render_function(name: str, fn) -> list[str]:
    lines = [f"def {name}{_sig(fn)}:"]
    lines.extend(_doc(fn, "    ") or ['    """（无说明）"""'])
    lines.append("    ...")
    lines.append("")
    return lines


def _render_class(name: str, cls: type) -> list[str]:
    bases = [b.__name__ for b in cls.__bases__ if b is not object]
    lines = [f"class {name}({', '.join(bases)}):" if bases else f"class {name}:"]
    lines.extend(_doc(cls, "    "))
    body: list[str] = []

    for attr_name, value in vars(cls).items():
        if attr_name.startswith("_"):
            continue
        if inspect.isfunction(value):
            body.append(f"    def {attr_name}{_sig(value)}:")
            doc = _doc(value, "        ")
            body.extend(doc or ["        ..."])
            if doc:
                body.append("        ...")
            body.append("")
        elif isinstance(value, (classmethod, staticmethod)):
            inner = value.__func__
            kind = "classmethod" if isinstance(value, classmethod) else "staticmethod"
            body.append(f"    @{kind}")
            body.append(f"    def {attr_name}{_sig(inner)}:")
            body.append("        ...")
            body.append("")
        else:
            literal = _literal(value)
            if literal is not None:
                body.append(f"    {attr_name}: {type(value).__name__} = {literal}")
            else:
                body.append(f"    {attr_name}: Any")

    lines.extend(body or ["    ..."])
    lines.append("")
    return lines


def _render_module(module_name: str, version: str) -> str:
    import importlib

    module = importlib.import_module(f"skillhub_sdk.{module_name}")
    lines = [HEADER.format(version=version), f"# ── skillhub_sdk.{module_name} ──", ""]

    exported = getattr(module, "__all__", None) or [
        n
        for n, v in vars(module).items()
        if not n.startswith("_") and n not in SKIP_NAMES and _is_own(v, module_name)
    ]

    for name in exported:
        value = getattr(module, name, None)
        if value is None or name in SKIP_NAMES or not _is_own(value, module_name):
            continue
        if inspect.isfunction(value):
            lines.extend(_render_function(name, value))
        elif inspect.isclass(value):
            lines.extend(_render_class(name, value))
        else:
            literal = _literal(value)
            if literal is not None:
                lines.append(f"{name} = {literal}")
            elif isinstance(value, type):
                continue
            else:
                lines.append(f"{name}: {type(value).__name__}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _render_init(sdk, version: str) -> str:
    import importlib

    lines = [HEADER.format(version=version), f"__version__ = {version!r}", "", "__all__ = ["]
    for name in sdk.__all__:
        lines.append(f"    {name!r},")
    lines.append("]")
    lines.append("")

    for module_name in MODULES:
        module = importlib.import_module(f"skillhub_sdk.{module_name}")
        names = [
            n
            for n in sdk.__all__
            if getattr(module, n, None) is not None
            and _is_own(getattr(module, n), module_name)
        ]
        if not names:
            continue
        lines.append(f"from .{module_name} import (  # noqa: F401")
        lines.extend(f"    {n}," for n in names)
        lines.append(")")
        lines.append("")

    for name in sdk.__all__:
        if isinstance(getattr(sdk, name, None), types.ModuleType):
            lines.append(f"from . import {name}  # noqa: F401")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def generate(target: Path | str) -> list[str]:
    """生成提示副本到 <target>/skillhub_sdk/，返回写入的文件名列表。"""
    sdk = _sdk()
    version = sdk.__version__
    target = Path(target)
    out_dir = target / "skillhub_sdk"

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    written: list[str] = []
    for module_name in MODULES:
        path = out_dir / f"{module_name}.py"
        path.write_text(_render_module(module_name, version), encoding="utf-8")
        written.append(path.name)

    (out_dir / "__init__.py").write_text(_render_init(sdk, version), encoding="utf-8")
    written.append("__init__.py")

    (out_dir / "README.md").write_text(README, encoding="utf-8")
    (out_dir / "HINT_VERSION").write_text(version, encoding="utf-8")
    written.extend(["README.md", "HINT_VERSION"])
    return written


def sync_gitignore(adapter_dir: Path | str) -> None:
    """在 adapter 的 .gitignore 里忽略提示副本（不覆盖已有内容）。"""
    path = Path(adapter_dir) / ".gitignore"
    entry = "skillhub_sdk/"
    if path.is_file():
        content = path.read_text("utf-8", errors="replace")
        if any(line.strip() == entry for line in content.splitlines()):
            return
        path.write_text(content.rstrip() + f"\n{entry}\n", encoding="utf-8")
    else:
        path.write_text(f"{entry}\n", encoding="utf-8")