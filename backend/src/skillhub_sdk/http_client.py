"""HTTP Skill 执行器：按 @skill(http=...) 声明自动发请求。

- 不依赖 requests，只用标准库
- 参数放置：query / json / form / path
- 附件：base64 / multipart
- 上游响应交给声明了 `response` 参数的函数处理；
  未声明时按 `result` 映射产出（代码优先，result 不生效）
"""
from __future__ import annotations

import base64
import inspect
import json
import mimetypes
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .protocol import Codes, SkillError

ENV_PATTERN = re.compile(r"\$\{env:([A-Za-z_][A-Za-z0-9_]*)\}")
RESPONSE_PARAM = "response"


def has_response_param(fn: Callable) -> bool:
    """被注解函数是否声明了 response 参数。"""
    try:
        return RESPONSE_PARAM in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def expand_env(value: Any) -> Any:
    """递归展开 ${env:NAME}；变量缺失直接报错，避免发出空凭据。"""
    if isinstance(value, str):

        def repl(match: re.Match) -> str:
            name = match.group(1)
            found = os.environ.get(name)
            if found is None:
                raise SkillError(
                    Codes.INVALID_INPUT,
                    f"环境变量 {name} 未配置（http 配置里引用了 ${{env:{name}}}）",
                )
            return found

        return ENV_PATTERN.sub(repl, value)
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    return value


def dot_get(data: Any, path: str) -> Any:
    """按 a.b.0.c 取值；取不到返回 None。"""
    if path in ("", "$"):
        return data
    node = data
    for part in str(path).split("."):
        if isinstance(node, list):
            try:
                node = node[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(node, dict):
            if part not in node:
                return None
            node = node[part]
        else:
            return None
    return node


def map_result(spec: dict, response: Any) -> dict:
    """按 result 映射产出 dict；未配置映射时原样返回（非 dict 包一层）。"""
    mapping = spec.get("result")
    if not mapping:
        return response if isinstance(response, dict) else {"result": response}
    return {str(name): dot_get(response, str(path)) for name, path in mapping.items()}


def _read_file(path_value: Any) -> tuple[bytes, str, str]:
    path = Path(str(path_value))
    if not path.is_file():
        raise SkillError(Codes.INVALID_INPUT, f"附件不存在：{path}")
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return path.read_bytes(), path.name, ctype


def _build_multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    """拼 multipart/form-data：files = {字段名: 文件路径}。"""
    boundary = f"----SkillHubBoundary{os.urandom(8).hex()}"
    chunks: list[bytes] = []

    def add(text: str) -> None:
        chunks.append(text.encode("utf-8"))

    for name, value in fields.items():
        add(f"--{boundary}\r\n")
        add(f'Content-Disposition: form-data; name="{name}"\r\n\r\n')
        add(f"{value}\r\n")

    for name, path_value in files.items():
        data, filename, ctype = _read_file(path_value)
        add(f"--{boundary}\r\n")
        add(f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n')
        add(f"Content-Type: {ctype}\r\n\r\n")
        chunks.append(data)
        add("\r\n")

    add(f"--{boundary}--\r\n")
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def perform_http(spec: dict, params: dict, timeout: float | None = None) -> Any:
    """按 http 配置发请求，返回解析后的响应（JSON 优先）。"""
    method = str(spec.get("method") or "GET").upper()
    url = str(expand_env(spec.get("url") or ""))
    if not url:
        raise SkillError(Codes.INVALID_INPUT, "http.url 未配置")

    mode = str(spec.get("in") or ("query" if method == "GET" else "json"))
    files_spec = spec.get("files") or {}

    query = dict(expand_env(spec.get("query") or {}))
    body = dict(expand_env(spec.get("body") or {}))
    form: dict[str, Any] = {}
    headers = dict(expand_env(spec.get("headers") or {}))
    multipart_files: dict[str, Any] = {}

    for name, value in params.items():
        encoding = files_spec.get(name)
        if encoding == "base64":
            data, _, _ = _read_file(value)
            body[name] = base64.b64encode(data).decode("ascii")
        elif encoding == "multipart":
            multipart_files[name] = value
        elif mode == "path":
            url = url.replace(f"{{{name}}}", urllib.parse.quote(str(value)))
        elif mode == "query":
            query[name] = value
        elif mode == "form":
            form[name] = value
        else:  # json
            body[name] = value

    leftover = re.search(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", url)
    if leftover:
        raise SkillError(Codes.INVALID_INPUT, f"缺少路径参数：{leftover.group(1)}")

    if query:
        url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(query, doseq=True)}"

    data: bytes | None = None
    if multipart_files:
        data, ctype = _build_multipart({**body, **form}, multipart_files)
        headers.setdefault("Content-Type", ctype)
    elif mode == "form":
        data = urllib.parse.urlencode(form or body, doseq=True).encode("utf-8")
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    wait = float(timeout or spec.get("timeout") or 30)

    try:
        with urllib.request.urlopen(req, timeout=wait) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type") or ""
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        code = Codes.INVALID_INPUT if 400 <= exc.code < 500 else Codes.EXECUTION_FAILED
        raise SkillError(code, f"上游 HTTP {exc.code}：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise SkillError(Codes.EXECUTION_FAILED, f"请求上游失败：{reason}") from exc

    text = raw.decode("utf-8", "replace")
    if "json" in ctype.lower() or text.strip().startswith(("{", "[")):
        try:
            return json.loads(text)
        except ValueError:
            pass
    return {"text": text}