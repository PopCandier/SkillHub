"""设备身份与令牌派生。

- 机器指纹：主机名 + 系统机器 ID + 网卡 MAC，跨平台尽力而为
- 主密钥：data/secret.key（首次使用时生成，永不出现在 plugin/ 或 config/）
- 令牌：由主密钥 HMAC 派生，换机器或轮换密钥后全部失效

令牌只是「授权凭据」，不是沙箱：本机进程本来就能读 data/。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import platform
import secrets
import sys
import time
import uuid
from pathlib import Path

SECRET_FILE = "secret.key"
IDENTITY_FILE = "identity.json"

TOKEN_PREFIX = "sk-"


# ───────────────────────── 机器指纹 ─────────────────────────


def _machine_id() -> str:
    """系统级唯一 ID：Windows 用 MachineGuid，Linux 用 machine-id。"""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography"
            ) as key:
                return str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except OSError:
            return ""
    for candidate in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            return Path(candidate).read_text("utf-8").strip()
        except OSError:
            continue
    return ""


def machine_fingerprint() -> str:
    """稳定的机器指纹（不含用户名等易变信息）。"""
    parts = [
        platform.node() or "",
        _machine_id(),
        f"{uuid.getnode():012x}",
    ]
    return "|".join(p for p in parts if p)


def device_id(fingerprint: str | None = None) -> str:
    """设备授权码：指纹的 sha256 前 16 位（可展示、可复述）。"""
    base = fingerprint if fingerprint is not None else machine_fingerprint()
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


def fingerprint_hash(fingerprint: str | None = None) -> str:
    """写入 identity.json 的指纹摘要（不保存原始指纹）。"""
    base = fingerprint if fingerprint is not None else machine_fingerprint()
    return "sha256:" + hashlib.sha256(base.encode("utf-8")).hexdigest()


# ───────────────────────── 密钥与令牌 ─────────────────────────


def secret_path(root: Path) -> Path:
    return Path(root) / "data" / SECRET_FILE


def identity_path(root: Path) -> Path:
    return Path(root) / "data" / IDENTITY_FILE


def load_or_create_secret(root: Path) -> str:
    """读取主密钥；不存在时生成（64 位 hex）。"""
    path = secret_path(root)
    if path.is_file():
        text = path.read_text("utf-8").strip()
        if text:
            return text

    secret = secrets.token_hex(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return secret


def derive(secret: str, purpose: str) -> str:
    """由主密钥派生一个令牌：sk- + HMAC-SHA256 前 32 位。"""
    digest = hmac.new(
        bytes.fromhex(secret), purpose.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return TOKEN_PREFIX + digest[:32]


def agent_token(secret: str) -> str:
    """Agent 调用 /api/agent/v1 用的令牌。"""
    return derive(secret, "agent")


def adapter_token(secret: str, adapter_id: str) -> str:
    """Controller 与某个 Adapter 之间的令牌。"""
    return derive(secret, f"adapter:{adapter_id}")


def mask(token: str) -> str:
    """只保留前后几位，用于界面展示。"""
    if len(token) <= 10:
        return token[:3] + "…"
    return f"{token[:6]}…{token[-4:]}"


# ───────────────────────── 设备身份 ─────────────────────────


def ensure_identity(root: Path) -> dict:
    """读取或创建 data/identity.json，并确保主密钥存在。"""
    secret = load_or_create_secret(root)
    path = identity_path(root)
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    if path.is_file():
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and data.get("deviceId"):
            data.setdefault("licensed", True)
            data.setdefault("createdAt", now)
            data["fingerprint"] = fingerprint_hash()
            data["deviceId"] = device_id()
            path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return {**data, "token": agent_token(secret)}

    data = {
        "deviceId": device_id(),
        "fingerprint": fingerprint_hash(),
        "licensed": True,
        "createdAt": now,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**data, "token": agent_token(secret)}


def rotate(root: Path) -> dict:
    """轮换主密钥：所有已签发的令牌立即失效。"""
    path = secret_path(root)
    secret = secrets.token_hex(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass

    info = ensure_identity(root)
    return {
        "deviceId": info["deviceId"],
        "token": agent_token(secret),
        "tokenMasked": mask(agent_token(secret)),
        "rotatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def verify(secret: str, token: str, purpose: str = "agent") -> bool:
    """常量时间比较。"""
    expected = derive(secret, purpose)
    return hmac.compare_digest(str(token or ""), expected)