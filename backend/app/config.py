"""运行配置：全部来自环境变量，不含任何密钥默认值。"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("KIDS_DB", ROOT / "data" / "kids.db")))
    learning_memory_dir: Path | None = field(
        default_factory=lambda: Path(os.environ["KIDS_LEARNING_MEMORY_DIR"])
        if os.environ.get("KIDS_LEARNING_MEMORY_DIR", "").strip()
        else None
    )
    courses_dir: Path = field(default_factory=lambda: Path(os.environ.get("KIDS_COURSES_DIR", ROOT / "courses")))
    templates_dir: Path = field(default_factory=lambda: Path(os.environ.get("KIDS_TEMPLATES_DIR", ROOT / "templates")))
    media_dir: Path = field(default_factory=lambda: Path(os.environ.get("KIDS_MEDIA_DIR", ROOT / "media")))
    frontend_dir: Path = field(default_factory=lambda: Path(os.environ.get("KIDS_FRONTEND_DIR", ROOT / "frontend")))
    # 平台代理注入的访客身份头（按顺序取第一个非空）。仅在站点位于可信代理之后时才可信。
    whoami_headers: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            h.strip().lower()
            for h in os.environ.get("KIDS_WHOAMI_HEADERS", "x-supai-user,x-supai-user-id,x-supai-uid").split(",")
            if h.strip()
        )
    )
    # 本地开发：没有身份头时降级为 local_owner；线上应设 KIDS_ALLOW_LOCAL_OWNER=0
    allow_local_owner: bool = field(default_factory=lambda: _flag("KIDS_ALLOW_LOCAL_OWNER", True))
    timezone: str = field(default_factory=lambda: os.environ.get("KIDS_TZ", "Asia/Shanghai"))
    ai_provider: str = field(default_factory=lambda: os.environ.get("KIDS_AI_PROVIDER", "mock"))
    # 同路平台未部署/断网/未授权时的自动降级引擎：director（本地 AI 导演）或 none（纯人工模式）
    ai_fallback: str = field(default_factory=lambda: os.environ.get("KIDS_AI_FALLBACK", "director"))
    # 同路动态站点后端调平台接口的基地址与站点 ID（留空时自动降级，#699 就绪后零改造切换实连）
    tonglu_api_base: str = field(default_factory=lambda: os.environ.get("KIDS_TONGLU_API_BASE", "").strip().rstrip("/"))
    tonglu_site_id: str = field(default_factory=lambda: os.environ.get("KIDS_TONGLU_SITE_ID", "").strip())
    tonglu_timeout_sec: float = field(default_factory=lambda: float(os.environ.get("KIDS_TONGLU_TIMEOUT_SEC", "4.0")))
    # 同路平台托管站点容器自动注入的平台内网地址（用于服务端代调 /_platform/site/voice/tts 等能力，严禁由客户端覆盖）
    supai_platform_url: str = field(default_factory=lambda: os.environ.get("SUPAI_PLATFORM_URL", "").strip().rstrip("/"))
    tts_timeout_sec: float = field(default_factory=lambda: float(os.environ.get("KIDS_TTS_TIMEOUT_SEC", "10.0")))
    tts_cache_max_entries: int = 256
    tts_cache_max_bytes: int = 24 * 1024 * 1024
    tts_cache_max_item_bytes: int = 2 * 1024 * 1024
    tts_disk_cache_max_bytes: int = 64 * 1024 * 1024
    tts_disk_cache_max_files: int = 2000
    tts_mp3_bitrate_kbps: int = 32
    # 家长算术锁令牌签名密钥；未配置则每次启动随机生成（重启后令牌失效）
    secret: str = field(default_factory=lambda: os.environ.get("KIDS_SECRET") or secrets.token_hex(32))
    default_daily_limit_minutes: int = 20
    parent_token_ttl_sec: int = 600
    challenge_ttl_sec: int = 120
    event_buffer_size: int = 200
    max_html_bytes: int = 64 * 1024
    # 状态注入桥限制（对齐 #699 与 architecture §4.2）
    bridge_max_snapshot_bytes: int = 8 * 1024
    bridge_sync_interval_sec: int = 120
    bridge_idle_threshold_sec: int = 20
    bridge_screenshot_cooldown_sec: int = 10
    bridge_screenshot_max_bytes: int = 200 * 1024

    def resolved_learning_memory_dir(self) -> Path:
        """返回孩子学习程度记忆档案独立落盘目录，严格禁止指向属主个人 /data/memory。"""
        base = self.learning_memory_dir if self.learning_memory_dir is not None else (self.db_path.parent / "learning_memory")
        resolved = base.resolve()
        if str(resolved) == "/data/memory" or str(resolved).startswith("/data/memory/"):
            raise ValueError("学习记忆档案严禁写入或读取 /data/memory 目录")
        return resolved
