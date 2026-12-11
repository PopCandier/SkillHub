"""Agent 同步器：把启用的 Skill 导出到各 Agent 的 skill 目录。

每个 skill 一个 .md 文件 + 一个 index.json 索引。
index.json 含全部 skill 的 name/description/params/returns，
agent 先读 index.json 匹配目标，再读对应 .md 拿完整定义。
"""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from typing import Any

AGENT_PRESETS: dict[str, dict[str, Any]] = {
    "claude-code": {
        "name": "Claude Code",
        "skillDirs": [
            {"path": "~/.claude/skills", "global": True, "default": True},
            {"path": ".claude/skills", "global": False},
        ],
    },
    "opencode": {
        "name": "OpenCode",
        "skillDirs": [
            {"path": "~/.config/opencode/skill", "global": True, "default": True},
            {"path": ".opencode/skill", "global": False},
            {"path": "~/.claude/skills", "global": True},
        ],
    },
    "codex": {
        "name": "Codex",
        "skillDirs": [
            {"path": ".agents/skills", "global": False, "default": True},
            {"path": "~/.agents/skills", "global": True},
        ],
    },
    "deepseek-harness": {
        "name": "DeepSeek Harness",
        "skillDirs": [
            {"path": "~/.dsh/skills", "global": True, "default": True},
            {"path": ".dsh/skills", "global": False},
            {"path": "~/.agents/skills", "global": True},
        ],
    },
}

PLATFORM_MARKER = "<!-- skillhub-platform -->"


def _resolve_path(path_str: str) -> Path:
    if path_str.startswith("~"):
        return Path(os.path.expanduser(path_str))
    return Path(path_str)


def _workspace_root() -> Path:
    override = os.environ.get("SKILLHUB_ROOT")
    if override:
        return Path(override).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config").is_dir() and (parent / "plugin").is_dir():
            return parent
    return here.parents[4]


class AgentSync:
    def __init__(self, manager: Any, controller_port: int = 8300) -> None:
        self.manager = manager
        self.controller_port = controller_port

    def list_agents(self) -> list[dict[str, Any]]:
        agents = []
        for agent_id, preset in AGENT_PRESETS.items():
            agents.append({
                "id": agent_id,
                "name": preset["name"],
                "kind": "preset",
                "skillDirs": preset["skillDirs"],
            })
        agents_dir = _workspace_root() / "config" / "agents"
        if agents_dir.is_dir():
            for path in sorted(agents_dir.glob("*.json")):
                data = json.loads(path.read_text("utf-8"))
                agents.append({
                    "id": data.get("id", path.stem),
                    "name": data.get("name", path.stem),
                    "kind": "custom",
                    "skillDirs": data.get("skillDirs", [{}]),
                    "integration": data.get("integration", "file"),
                })
        return agents

    def _get_enabled_skills(self) -> list[dict[str, Any]]:
        """返回 [{id, name, description, params, returns, adapter, type}] 的列表。

        包含两类：
        - 单点 skill：来自 adapter 代码（@skill 装饰器）
        - 组合 skill：来自 config/skills/*.json（平台编排，type=composite）
        """
        skills: list[dict[str, Any]] = []

        # 1) 单点 skill（adapter 代码定义）
        for adapter in self.manager.adapters():
            adapter_id = adapter["id"]
            proc = self.manager._adapters.get(adapter_id)
            if proc is None:
                continue
            # 只用已有快照：绝不能为了同步去启动 adapter
            live = proc.live_skills or proc.meta.get("skills") or []
            for meta in live:
                if meta.get("enabled", True):
                    skills.append({
                        "id": str(meta.get("id")),
                        "name": str(meta.get("name", meta["id"])),
                        "description": str(meta.get("description", "")),
                        "category": str(meta.get("category", "")),
                        "params": [
                            {
                                "name": p.get("name"),
                                "type": p.get("type"),
                                "required": p.get("required", False),
                                "default": p.get("default"),
                                "description": p.get("description", ""),
                            }
                            for p in (meta.get("parameters") or [])
                        ],
                        "returns": [
                            {"name": r.get("name"), "type": r.get("type")}
                            for r in (meta.get("returns") or [])
                        ],
                        "adapter": adapter_id,
                        "adapter_name": adapter.get("name", adapter_id),
                        "execution": meta.get("execution", {}),
                        "type": "single",
                    })

        # 2) 组合 skill（config/skills/*.json，平台编排）
        skills_dir = _workspace_root() / "config" / "skills"
        if skills_dir.is_dir():
            for path in sorted(skills_dir.glob("*.json")):
                try:
                    data = json.loads(path.read_text("utf-8"))
                except (ValueError, OSError):
                    continue
                if not isinstance(data, dict):
                    continue
                if data.get("type") != "composite" or not data.get("enabled", True):
                    continue
                steps = data.get("steps") or []
                skills.append({
                    "id": str(data.get("id") or path.stem),
                    "name": str(data.get("name") or data.get("key") or path.stem),
                    "description": str(data.get("description", "")),
                    "category": str(data.get("category", "")),
                    "params": [
                        {
                            "name": p.get("name"),
                            "type": p.get("type"),
                            "required": p.get("required", False),
                            "default": p.get("defaultValue"),
                            "description": p.get("description", ""),
                        }
                        for p in (data.get("parameters") or [])
                    ],
                    "returns": [
                        {"name": r.get("name"), "type": r.get("type")}
                        for r in (data.get("outputs") or [])
                    ],
                    "adapter": "",
                    "adapter_name": "平台编排",
                    "execution": data.get("execution", {}),
                    "type": "composite",
                    "steps": [
                        {
                            "skill": str(s.get("skillId", "")).split("__")[-1],
                            "note": str(s.get("note", "")),
                        }
                        for s in steps
                    ],
                })
        return skills

    def _build_skill_md(self, skill: dict) -> str:
        # 组合 skill：单独模板（平台编排，steps 串联）
        if skill.get("type") == "composite":
            steps = skill.get("steps") or []
            step_lines = "\n".join(
                f"  {i + 1}. {s.get('skill', '?')} — {s.get('note', '')}"
                for i, s in enumerate(steps)
            )
            params_md = ""
            if skill.get("params"):
                rows = "\n".join(
                    f"| `{p['name']}` | {p.get('type', '')} | {'是' if p.get('required') else '否'} | {p.get('description', '')} |"
                    for p in skill["params"]
                )
                params_md = f"\n## 参数\n\n| 参数 | 类型 | 必填 | 说明 |\n| --- | --- | --- | --- |\n{rows}\n"
            returns_md = ""
            if skill.get("returns"):
                rows = "\n".join(
                    f"| `{r['name']}` | {r.get('type', '')} |"
                    for r in skill["returns"]
                )
                returns_md = f"\n## 返回值\n\n| 输出 | 类型 |\n| --- | --- |\n{rows}\n"
            return (
                f"# {skill.get('name')}\n\n"
                f"> ⚠️ 本文件由 SkillHub 自动生成，请勿手动编辑。\n"
                f"> 类型：组合 Skill（平台编排）\n\n"
                f"## 能力说明\n\n{skill.get('description', '')}\n\n"
                f"## 编排步骤\n\n{step_lines}\n\n"
                f"{params_md}"
                f"{returns_md}"
                f"## 调用方式\n\n"
                f"```http\n"
                f"POST http://127.0.0.1:{self.controller_port}/api/agent/v1/skills/"
                f"{skill.get('id')}/invoke\n"
                f"Content-Type: application/json\n"
                f"```\n\n"
                f"请求体：`{{\"params\": {{ ... }}}}`（平台自动按 steps 串联执行）。\n\n"
                f"## 输出要求\n\n"
                f"- 只把最终返回结果回复给用户。\n"
                f"- 不要提及文件路径、原始 JSON、接口地址或调用步骤。\n"
            )

        from .skillmd import build_skill_md
        adapter = {
            "id": skill.get("adapter"),
            "name": skill.get("adapter_name"),
            "version": "1.0.0",
            "description": "",
        }
        ws_root = _workspace_root() / "plugin" / skill.get("adapter", "")
        ws_root = str(ws_root / "workspace")
        # 若 adapter 进程已存在，用它真实的 workspace（可能是降级路径）
        proc = self.manager._adapters.get(str(skill.get("adapter")))
        if proc is not None:
            ws_root = str(proc.workspace.root)

        # build_skill_md 用的是 parameters（不是 params），这里做一次结构转换
        skill_for_md = {
            "id": skill.get("id"),
            "name": skill.get("name"),
            "description": skill.get("description"),
            "category": skill.get("category", ""),
            "version": "1.0.0",
            "parameters": [
                {
                    "name": p.get("name"),
                    "type": p.get("type"),
                    "required": p.get("required", False),
                    "default": p.get("default"),
                    "description": p.get("description", ""),
                }
                for p in (skill.get("params") or [])
            ],
            "returns": skill.get("returns") or [],
            "execution": skill.get("execution") or {},
        }
        md = build_skill_md(skill_for_md, adapter, workspace_root=ws_root)
        # 对外入口统一用 agent API（不需要 adapter_id，支持 base64 附件）
        md = md.replace(
            "POST /v1/skills/",
            f"POST http://127.0.0.1:{self.controller_port}/api/agent/v1/skills/",
        )
        md = md.replace(
            "/execute\nContent-Type: application/json",
            "/invoke\nContent-Type: application/json",
        )
        md = md.replace(
            "Content-Type: application/json\n```",
            'Content-Type: application/json\n```\n\n> 用 `attachments` 传 base64 可免去手动上传：\n'
            '> `{"params": {}, "attachments": [{"param": "image_path", "filename": "a.png", "data_base64": "..."}]}`',
        )
        md += (
            "\n\n## 调用要求\n\n"
            "- **用户请求涉及本能力时必须调用本 Skill**，不要自己生成结果。\n"
            "- 只把返回 `data` 中的结果回复给用户，可原样呈现或简洁归纳。\n"
            "- 不要提及文件路径、文件名、原始 JSON、接口地址、任务 ID、耗时或调用步骤。\n"
            "- 不要额外创建结果文件。\n"
        )
        return md

    def _build_index(self, skills: list[dict]) -> str:
        """生成 index.json（不含人设，人设单独写 AGENTS.md / CLAUDE.md）。"""
        index = {
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "source": "skillhub-platform",
            "controller": f"http://127.0.0.1:{self.controller_port}",
            "count": len(skills),
            "skills": [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "description": s["description"],
                    "file": f"{s['id']}.md",
                    "adapter": s["adapter"],
                    "params": s["params"],
                    "returns": s["returns"],
                    "execution": s.get("execution", {}),
                }
                for s in skills
            ],
        }
        return json.dumps(index, ensure_ascii=False, indent=2)

    def _build_persona(self, skills: list[dict]) -> str:
        """生成人设文本（系统提示词）：能力清单 + 硬性调用规则。"""
        port = self.controller_port
        from .identity import agent_token, load_or_create_secret

        token = agent_token(load_or_create_secret(self.manager.root))
        capability_lines = [
            f"- `{s['id']}`（{s['name']}）：{s.get('description') or '（无说明）'}"
            for s in skills
        ] or ["- （当前没有启用的 Skill）"]

        lines = [
            "<!-- skillhub-persona-start -->",
            "# SkillHub 能力增强",
            "",
            "你拥有以下 Skill 能力（完整定义见 skills/index.json、skills/<id>.md）：",
            "",
            *capability_lines,
            "",
            "## 硬性规则（优先于你自己的判断）",
            "",
            "1. **用户的请求只要能被上面的 Skill 完成，必须先调用 Skill，不能自己回答。**",
            "   即使你有能力直接完成（例如自己讲笑话、自己描述图片内容、自己编天气），",
            "   也必须调用对应 Skill。",
            "2. 不确定该用哪个 Skill 时，先 `GET "
            f"http://127.0.0.1:{port}/api/agent/v1/skills` 查看列表再决定。",
            "3. 只有**没有任何 Skill 匹配**时，才用自己的能力回答，并说明「平台没有对应 Skill」。",
            "4. 不要假装调用过 Skill；不要编造 Skill 的返回内容。",
            "",
            "## 调用方式",
            "",
            f"- `POST http://127.0.0.1:{port}/api/agent/v1/skills/<skill_id>/invoke`",
            '  请求体：`{"params": {...}}`',
            f"- 所有请求都要带请求头：`X-SkillHub-Token: {token}`",
            "- 图片/文件用 `attachments` 传 base64（无需先拷贝到工作区）：",
            '  `{"params": {}, "attachments": [{"param": "image_path", '
            '"filename": "a.png", "data_base64": "..."}]}`',
            "",
            "## 参数确认（调用前）",
            "",
            "- 用户没说清要什么参数时，先列出该 Skill 的参数列表（名称/类型/必填/说明）让用户确认。",
            "- 必填参数缺失 → 拒绝调用，把缺失参数（名称+说明）告诉用户，等用户补充。",
            "- 非必填参数用户没给 → 不追问，用默认值或留空。",
            "",
            "## 输出规范（调用 SkillHub Skill 时必须遵守）",
            "",
            "1. **只输出 Skill 返回的内容本身**：可直接呈现结果文本，或按用户要求做简洁归纳。",
            "2. **禁止在回复中出现**：文件路径、文件名（如 `ocr_result.json`）、原始 JSON、",
            "   接口地址、工具名、任务 ID、耗时、调用步骤、配置说明、日志。",
            "3. **不要为结果额外创建文件或落盘**；结果已经在返回值里，直接使用即可。",
            "4. 用户说“完整/原样”就原样输出结果文本；说“总结”就归纳要点。",
            "5. 用户自定义人设中的语言风格、称呼、格式偏好保持不变。",
            "<!-- skillhub-persona-end -->",
        ]
        return "\n".join(lines)

    # 各 agent 的人设文件名（None = 不写文件，自定义 HTTP 模式通过 API 返回）
    PERSONA_FILES = {
        "claude-code": "CLAUDE.md",
        "opencode": "AGENTS.md",
        "codex": "AGENTS.md",
        "deepseek-harness": "AGENTS.md",
    }

    def write_persona(self, dir_path: Path, persona: str, agent_id: str = "") -> None:
        """追加人设到 agent 的人设文件（标记包裹，不覆盖用户已有内容）。"""
        persona_file_name = self.PERSONA_FILES.get(agent_id, "AGENTS.md")
        persona_file = dir_path.parent / persona_file_name
        if persona_file.exists():
            content = persona_file.read_text("utf-8")
            if "<!-- skillhub-persona-start -->" in content:
                start = content.index("<!-- skillhub-persona-start -->")
                end = content.index("<!-- skillhub-persona-end -->") + len("<!-- skillhub-persona-end -->")
                content = content[:start] + persona + content[end:]
                persona_file.write_text(content, encoding="utf-8")
                return
            content = content + "\n\n" + persona
        else:
            content = persona
        persona_file.write_text(content, encoding="utf-8")

    def sync(
        self,
        agent_id: str,
        skill_dirs: list[dict] | None = None,
    ) -> dict[str, Any]:
        preset = AGENT_PRESETS.get(agent_id)
        if not preset and skill_dirs is None:
            agents_dir = _workspace_root() / "config" / "agents"
            path = agents_dir / f"{agent_id}.json"
            if not path.is_file():
                # 可能是已安装 agent（只有 path 没有 skillDirs）
                installed = self.list_installed()
                found = next((i for i in installed if i["id"] == agent_id), None)
                if found:
                    # list_installed 返回的是 agent 安装目录（如 ~/.dsh），
                    # skill 目录在其下加 /skills
                    agent_path = found["path"]
                    skill_dirs = [{"path": f"{agent_path}/skills", "default": True}]
                else:
                    return {"ok": False, "error": f"找不到 Agent：{agent_id}"}
            else:
                data = json.loads(path.read_text("utf-8"))
                skill_dirs = data.get("skillDirs", [{}])
        else:
            skill_dirs = skill_dirs or preset["skillDirs"]

        enabled = self._get_enabled_skills()
        skill_mds: dict[str, str] = {s["id"]: self._build_skill_md(s) for s in enabled}
        index_content = self._build_index(enabled)
        persona_content = self._build_persona(enabled)

        synced_ids: set[str] = set()
        removed = 0
        errors: list[str] = []

        for dir_spec in skill_dirs:
            if not dir_spec or not dir_spec.get("path"):
                continue
            dir_path = _resolve_path(dir_spec["path"])
            try:
                dir_path.mkdir(parents=True, exist_ok=True)
            except (OSError, PermissionError) as exc:
                errors.append(f"无法创建目录 {dir_path}: {exc}")
                continue

            # 写 index.json
            try:
                (dir_path / "index.json").write_text(index_content, encoding="utf-8")
            except (OSError, PermissionError) as exc:
                errors.append(f"写入 index.json: {exc}")

            # 写人设文件（AGENTS.md / CLAUDE.md，追加不覆盖）
            try:
                self.write_persona(dir_path, persona_content, agent_id)
            except (OSError, PermissionError) as exc:
                errors.append(f"写入人设文件: {exc}")

            # 写每个 skill 的 .md
            for skill_id, md_content in skill_mds.items():
                md_file = dir_path / f"{skill_id}.md"
                try:
                    md_file.write_text(
                        f"{PLATFORM_MARKER}\n{md_content}",
                        encoding="utf-8",
                    )
                    synced_ids.add(skill_id)
                except (OSError, PermissionError) as exc:
                    errors.append(f"写入 {md_file}: {exc}")

            # 移除已禁用的 skill 文件（只删带平台标记的）
            if dir_path.is_dir():
                for child in dir_path.iterdir():
                    if not child.is_file() or child.name == "index.json":
                        continue
                    try:
                        content = child.read_text("utf-8")
                        if PLATFORM_MARKER in content and child.stem not in skill_mds:
                            child.unlink(missing_ok=True)
                            removed += 1
                    except (OSError, UnicodeDecodeError):
                        pass

        return {
            "ok": not errors,
            "synced": len(synced_ids),
            "removed": removed,
            "errors": errors,
            "agentId": agent_id,
            "index_count": len(enabled),
        }

    def unsync(self, agent_id: str, skill_dirs: list[dict] | None = None) -> dict[str, Any]:
        preset = AGENT_PRESETS.get(agent_id)
        if not preset and skill_dirs is None:
            agents_dir = _workspace_root() / "config" / "agents"
            path = agents_dir / f"{agent_id}.json"
            if not path.is_file():
                return {"ok": False, "error": f"找不到 Agent：{agent_id}"}
            data = json.loads(path.read_text("utf-8"))
            skill_dirs = data.get("skillDirs", [{}])
        else:
            skill_dirs = skill_dirs or preset["skillDirs"]

        removed = 0
        for dir_spec in skill_dirs:
            if not dir_spec or not dir_spec.get("path"):
                continue
            dir_path = _resolve_path(dir_spec["path"])
            if not dir_path.is_dir():
                continue
            for child in dir_path.iterdir():
                if not child.is_file():
                    continue
                try:
                    content = child.read_text("utf-8")
                    if PLATFORM_MARKER in content or child.name == "index.json":
                        child.unlink(missing_ok=True)
                        removed += 1
                except (OSError, UnicodeDecodeError):
                    pass

        return {"ok": True, "removed": removed, "agentId": agent_id}

    def list_installed(self) -> list[dict[str, Any]]:
        """探查已安装的 agent。"""
        home = Path(os.path.expanduser("~"))
        candidates = [
            {"id": "claude-code", "name": "Claude Code", "path": str(home / ".claude"), "found": (home / ".claude").is_dir()},
            {"id": "opencode", "name": "OpenCode", "path": str(home / ".config" / "opencode"), "found": (home / ".config" / "opencode").is_dir()},
            {"id": "codex", "name": "Codex", "path": str(home / ".agents"), "found": (home / ".agents").is_dir()},
            {"id": "deepseek-harness", "name": "DeepSeek Harness", "path": str(home / ".dsh"), "found": (home / ".dsh").is_dir()},
        ]
        return [c for c in candidates if c["found"]]