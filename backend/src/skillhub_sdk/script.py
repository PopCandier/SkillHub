"""运行本地命令行脚本（Local Script 接入）。

Adapter 里直接用：

    from skillhub_sdk import script, skill

    @skill(name="本地 OCR", params={"image": "image"})
    def run_ocr(image: ImagePath) -> dict:
        result = script.run(
            ["python", "ocr.py", "--image", "{image}"],
            params={"image": image},
            timeout=60,
        )
        return {"text": (result["parsed"] or {}).get("text", "")}

约定：
- 默认 cwd 是 adapter 的 workspace 根目录，绝对路径为
  ``plugin/<adapter_id>/workspace``（可用 ``cwd=`` 覆盖）
- 命令、脚本、输出里的**相对路径**都基于 cwd 解析
- 默认 parse="json"：解析成功放 parsed，失败为 None（不抛错）
- 非零退出码默认抛 EXECUTION_FAILED，超时抛 EXECUTION_TIMEOUT

例：

    script.run(["python", "tools/ocr.py", "{image}"], params={"image": image})
    # 实际执行：plugin/<id>/workspace/tools/ocr.py
"""
from __future__ import annotations

import json
import locale
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .protocol import Codes, SkillError
from .workspace import workspace

DEFAULT_TIMEOUT = 60


def which(name: str) -> str | None:
    """查找可执行文件（同 shutil.which），找不到返回 None。"""
    return shutil.which(name)


def _default_cwd() -> Path:
    """默认工作目录：workspace 根目录（不存在则创建）。"""
    root = workspace.root
    root.mkdir(parents=True, exist_ok=True)
    return root


def _fill_placeholders(cmd: list[str], params: dict[str, Any]) -> list[str]:
    """替换每个参数里的 {name} 占位符（单层，直接替换）。"""
    out: list[str] = []
    for item in cmd:
        text = str(item)
        for name, value in params.items():
            text = text.replace(f"{{{name}}}", str(value))
        out.append(text)
    return out


def _decode(raw: bytes) -> str:
    """优先 UTF-8，出现解码失败时回退系统编码（Windows 常见 GBK）。"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        fallback = locale.getpreferredencoding(False) or "utf-8"
        try:
            return raw.decode(fallback, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


def _parse(stdout: str, parse: str) -> Any:
    if parse == "json":
        try:
            return json.loads(stdout)
        except ValueError:
            return None
    if parse == "lines":
        return [line for line in stdout.splitlines() if line.strip()]
    return stdout


def run(
    cmd: list[str],
    *,
    params: dict[str, Any] | None = None,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    stdin: str | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    parse: str = "json",
    check: bool = True,
) -> dict[str, Any]:
    """执行命令并返回 {code, stdout, stderr, parsed, duration_ms}。

    :param cmd: 命令列表，例如 ["python", "ocr.py", "--image", "{image}"]
    :param params: 替换命令里的 {name} 占位符
    :param cwd: 工作目录，默认 workspace 根目录
    :param env: 追加的环境变量（与 os.environ 合并，同名覆盖）
    :param stdin: 传给子进程的标准输入
    :param timeout: 超时秒数
    :param parse: json（默认）/ text / lines
    :param check: 非零退出码是否抛错
    """
    if not isinstance(cmd, (list, tuple)):
        raise SkillError(
            Codes.INVALID_INPUT,
            "cmd 必须是列表，例如 [\"python\", \"ocr.py\"]（不支持字符串命令）",
        )
    command = [str(part) for part in cmd]
    if params:
        command = _fill_placeholders(command, params)

    work_dir = Path(cwd) if cwd else _default_cwd()
    work_dir.mkdir(parents=True, exist_ok=True)

    child_env = dict(os.environ)
    if env:
        child_env.update({str(k): str(v) for k, v in env.items()})

    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=str(work_dir),
            env=child_env,
            input=stdin,
            capture_output=True,
            text=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise SkillError(
            Codes.EXECUTION_TIMEOUT,
            f"脚本执行超时（{timeout}s）：{' '.join(command)}",
        ) from exc
    except FileNotFoundError as exc:
        raise SkillError(
            Codes.INVALID_INPUT, f"找不到可执行文件：{command[0]}"
        ) from exc
    except OSError as exc:
        raise SkillError(Codes.EXECUTION_FAILED, f"启动脚本失败：{exc}") from exc

    duration_ms = int((time.perf_counter() - started) * 1000)
    stdout = _decode(completed.stdout or b"")
    stderr = _decode(completed.stderr or b"")

    if completed.returncode != 0 and check:
        tail = stderr.strip()[-300:] or stdout.strip()[-300:]
        raise SkillError(
            Codes.EXECUTION_FAILED,
            f"脚本退出码 {completed.returncode}：{tail or '（无输出）'}",
        )

    return {
        "code": completed.returncode,
        "stdout": stdout,
        "stderr": stderr,
        "parsed": _parse(stdout, parse),
        "duration_ms": duration_ms,
    }