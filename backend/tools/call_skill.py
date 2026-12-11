"""给 Agent 用的一行调用（免上传、免工作区拷贝）：

    python backend/tools/call_skill.py image_ocr --image D:/shots/a.png
    python backend/tools/call_skill.py image_ocr --image a.png --json

只依赖标准库；输出默认只打印识别文本（便于 Agent 直接转述）。
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8300"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))


def resolve_token(explicit: str | None = None) -> str:
    """令牌来源：--token > SKILLHUB_TOKEN > 本机 data/secret.key 派生。"""
    if explicit:
        return explicit
    env = __import__("os").environ.get("SKILLHUB_TOKEN")
    if env:
        return env
    try:
        from skillhub.controller import identity

        return identity.agent_token(identity.load_or_create_secret(ROOT))
    except Exception:  # noqa: BLE001
        return ""


def post_json(url: str, payload: dict, timeout: float, token: str = "") -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-SkillHub-Token"] = token
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc


def main() -> int:
    try:  # 输出统一 UTF-8，方便 Agent 直接转述
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="调用 SkillHub Skill")
    parser.add_argument("skill", help="skill id，例如 image_ocr")
    parser.add_argument("--image", help="图片路径（会以 base64 上传）")
    parser.add_argument("--file", help="其他文件路径")
    parser.add_argument("--param", action="append", default=[], help="额外参数 key=value")
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    parser.add_argument("--controller", default=BASE, help="Controller 地址")
    parser.add_argument("--token", help="Agent 令牌（默认自动读取本机密钥）")
    args = parser.parse_args()

    params: dict = {}
    for item in args.param:
        if "=" in item:
            key, _, value = item.partition("=")
            params[key] = value

    attachments = []
    for kind, path_str in (("image_path", args.image), ("file_path", args.file)):
        if not path_str:
            continue
        path = Path(path_str)
        if not path.is_file():
            print(f"文件不存在：{path}", file=sys.stderr)
            return 2
        attachments.append({
            "param": kind,
            "filename": path.name,
            "data_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
        })

    payload: dict = {"params": params}
    if attachments:
        payload["attachments"] = attachments

    url = f"{args.controller}/api/agent/v1/skills/{args.skill}/invoke"
    try:
        result = post_json(url, payload, args.timeout, resolve_token(args.token))
    except Exception as exc:  # noqa: BLE001
        print(f"调用失败：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result.get("ok"):
        print((result.get("data") or {}).get("text", ""))
    else:
        print(f"调用失败：{(result.get('error') or {}).get('message')}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())