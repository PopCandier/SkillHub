"""Adapter SDK 导出。

用户只需要：from skillhub_sdk import skill, health, startup, shutdown, ImagePath
每次保存 adapter.py 后，在平台里点一次「刷新」即可生效。
"""
from .base import BaseAdapter
from .decorators import (
    FilePath,
    FunctionAdapter,
    ImagePath,
    collect,
    health,
    profile,
    shutdown,
    skill,
    startup,
)
from .protocol import (
    Codes,
    SkillError,
    apply_defaults,
    check_params,
    fail,
    now_iso,
    ok,
    skill_by_id,
)
from .workspace import Workspace, workspace
from . import script

__version__ = "0.4.0"

__all__ = [
    "BaseAdapter",
    "Codes",
    "FilePath",
    "FunctionAdapter",
    "ImagePath",
    "SkillError",
    "Workspace",
    "apply_defaults",
    "check_params",
    "collect",
    "fail",
    "health",
    "now_iso",
    "ok",
    "profile",
    "script",
    "shutdown",
    "skill",
    "skill_by_id",
    "startup",
    "workspace",
]