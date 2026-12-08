"""生成 skillhub_sdk 的 IDE 提示副本。

用法：
    python backend/tools/gen_sdk_hint.py --target plugin/image-ocr

产物写在 <目标目录>/skillhub_sdk/：只含签名与文档说明的桩代码，
供 IDE 补全与查阅；运行时不参与执行。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.hint import generate, sync_gitignore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 skillhub_sdk 的 IDE 提示副本")
    parser.add_argument("--target", required=True, help="Adapter 目录，如 plugin/image-ocr")
    parser.add_argument("--no-gitignore", action="store_true", help="不写入 .gitignore")
    args = parser.parse_args()

    target = Path(args.target)
    if not target.is_absolute():
        target = (ROOT / target).resolve()
    if not target.is_dir():
        print(f"目标目录不存在：{target}", file=sys.stderr)
        return 2

    written = generate(target)
    if not args.no_gitignore:
        sync_gitignore(target)
    print(f"已生成 {len(written)} 个文件到 {target / 'skillhub_sdk'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())