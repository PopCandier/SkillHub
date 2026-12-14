"""Adapter SDK 导出。

用户只需要：from skillhub_sdk import skill, health, startup, shutdown, ImagePath, ctx
每次保存 adapter.py 后，在平台里点一次「刷新」即可生效。
"""
from .base import BaseAdapter
from .context import Cancelled, SkillContext
from .decorators import (
    FilePath,
    FunctionAdapter,
    ImagePath,
    collect,
    health,
    on_cancel,
    on_complete,
    on_error,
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

__version__ = "0.5.0"

__all__ = [
    "BaseAdapter",
    "Cancelled",
    "Codes",
    "FilePath",
    "FunctionAdapter",
    "ImagePath",
    "SkillContext",
    "SkillError",
    "Workspace",
    "apply_defaults",
    "check_params",
    "collect",
    "fail",
    "health",
    "now_iso",
    "ok",
    "on_cancel",
    "on_complete",
    "on_error",
    "profile",
    "script",
    "shutdown",
    "skill",
    "skill_by_id",
    "startup",
    "workspace",
]
