"""Agent 同步器测试（不依赖特定 agent 安装）。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from skillhub.controller.manager import Manager  # noqa: E402
from skillhub.controller.agent_sync import AgentSync, PLATFORM_MARKER  # noqa: E402

FIXTURES = ROOT / "backend" / "tests" / "fixtures"


@unittest.skipUnless(
    os.environ.get("SKILLHUB_PYTHON"),
    "需要 SKILLHUB_PYTHON 环境变量",
)
class AgentSyncTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manager = Manager(plugin_dir=FIXTURES)
        cls.sync = AgentSync(cls.manager)
        cls.tmp = Path(tempfile.mkdtemp())
        # 临时替换 skill_dirs 到 tmp 目录
        cls._orig_resolve = None

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)
        cls.manager.stop_all()

    def test_list_agents(self) -> None:
        agents = self.sync.list_agents()
        self.assertGreater(len(agents), 0)
        ids = [a["id"] for a in agents]
        self.assertIn("claude-code", ids)
        self.assertIn("deepseek-harness", ids)

    def test_sync_writes_skill_md(self) -> None:
        """同步到临时目录，验证 SKILL.md 被写入且带平台标记。"""
        tmp_skill_dir = self.tmp / "skills"
        tmp_skill_dir.mkdir(parents=True, exist_ok=True)

        result = self.sync.sync("claude-code", [{"path": str(tmp_skill_dir), "global": False}])
        self.assertTrue(result["ok"], f"errors: {result['errors']}")
        self.assertGreater(result["synced"], 0, "至少同步 1 个 skill")

        # 检查 SKILL.md 文件存在且带平台标记
        md_files = list(tmp_skill_dir.rglob("SKILL.md"))
        self.assertGreater(len(md_files), 0, "应该有 SKILL.md 文件")
        for md in md_files:
            content = md.read_text("utf-8")
            self.assertIn(PLATFORM_MARKER, content, f"{md} 缺少平台标记")

    def test_unsync_removes_only_platform_files(self) -> None:
        tmp_skill_dir = self.tmp / "skills2"
        tmp_skill_dir.mkdir(parents=True, exist_ok=True)
        # 写入用户自己的文件（没有平台标记）
        user_file = tmp_skill_dir / "user-skill" / "SKILL.md"
        user_file.parent.mkdir(parents=True, exist_ok=True)
        user_file.write_text("用户自己的 skill", encoding="utf-8")

        # 同步
        self.sync.sync("claude-code", [{"path": str(tmp_skill_dir), "global": False}])
        # 解除接入
        result = self.sync.unsync("claude-code", [{"path": str(tmp_skill_dir), "global": False}])
        self.assertTrue(result["ok"])
        self.assertGreater(result["removed"], 0)

        # 用户自己的文件应该还在
        self.assertTrue(user_file.is_file(), "用户自己的文件不应该被删除")
        # 平台写入的文件应该被删
        platform_files = list(tmp_skill_dir.rglob("SKILL.md"))
        user_only = [f for f in platform_files if PLATFORM_MARKER not in f.read_text("utf-8")]
        self.assertEqual(len(user_only), 1, "只剩用户自己的文件")


if __name__ == "__main__":
    unittest.main()