"""启动 Controller：

    python backend/main.py            # http://127.0.0.1:8300
    python backend/main.py --doctor   # 只检查 plugin/ 与解释器解析
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from skillhub.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())