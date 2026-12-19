"""火山引擎童趣 TTS 预生成客户端（构建期可选 --with-tts）。

安全红线：
1. 绝不硬编码任何密钥，全部从环境变量读取（VOLC_TTS_APPID / VOLC_TTS_TOKEN 等）；
2. 任何日志、异常消息、__repr__ 均不得包含真实 token；
3. 默认构建不触发网络请求与任何费用；仅在显式传 --with-tts 且提供完整环境变量凭证时调用；
4. 基于文本+音色+语速的 SHA-256 缓存去重，重复构建 0 次多余调用。
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

log = logging.getLogger("kids.generator.tts")

DEFAULT_ENDPOINT = "https://openspeech.bytedance.com/api/v1/tts"
DEFAULT_CLUSTER = "volcano_tts"
DEFAULT_VOICE_TYPE = "BV700_V2_streaming"


class TTSConfigError(RuntimeError):
    """缺少必要的火山 TTS 环境变量配置。"""


class TTSSynthesisError(RuntimeError):
    """火山 TTS 合成请求失败。"""


@dataclass(frozen=True)
class VolcTTSConfig:
    appid: str
    token: str
    cluster: str = DEFAULT_CLUSTER
    voice_type: str = DEFAULT_VOICE_TYPE
    endpoint: str = DEFAULT_ENDPOINT
    encoding: str = "mp3"
    speed_ratio: float = 0.95
    volume_ratio: float = 1.0
    pitch_ratio: float = 1.08
    timeout_sec: float = 20.0
    max_retries: int = 2

    def __repr__(self) -> str:
        return (
            f"VolcTTSConfig(appid={self.appid!r}, token='***', "
            f"cluster={self.cluster!r}, voice_type={self.voice_type!r}, "
            f"endpoint={self.endpoint!r}, encoding={self.encoding!r})"
        )

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "VolcTTSConfig | None":
        src = os.environ if env is None else env
        appid = (src.get("VOLC_TTS_APPID") or "").strip()
        token = (src.get("VOLC_TTS_TOKEN") or "").strip()
        if not appid or not token:
            return None
        return cls(
            appid=appid,
            token=token,
            cluster=(src.get("VOLC_TTS_CLUSTER") or DEFAULT_CLUSTER).strip(),
            voice_type=(src.get("VOLC_TTS_VOICE_TYPE") or DEFAULT_VOICE_TYPE).strip(),
            endpoint=(src.get("VOLC_TTS_ENDPOINT") or DEFAULT_ENDPOINT).strip(),
            encoding=(src.get("VOLC_TTS_ENCODING") or "mp3").strip().lower() or "mp3",
            speed_ratio=float(src.get("VOLC_TTS_SPEED") or 0.95),
            pitch_ratio=float(src.get("VOLC_TTS_PITCH") or 1.08),
        )


def content_hash(text: str, cfg: VolcTTSConfig) -> str:
    payload = f"{cfg.voice_type}|{cfg.encoding}|{cfg.speed_ratio:.2f}|{cfg.pitch_ratio:.2f}|{text.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class VolcTTSClient:
    """火山引擎 OpenSpeech HTTP TTS v1 预生成客户端（带内容哈希缓存与脱敏日志）。"""

    def __init__(
        self,
        cfg: VolcTTSConfig,
        audio_dir: Path,
        http_post: Callable[..., Any] | None = None,
    ):
        self.cfg = cfg
        self.audio_dir = audio_dir
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self._http_post = http_post or httpx.post
        self.stats = {"synthesized": 0, "cached": 0, "failed": 0}
        self._manifest_path = self.audio_dir / ".tts-manifest.json"
        self._manifest: dict[str, str] = self._load_manifest()

    def _load_manifest(self) -> dict[str, str]:
        if self._manifest_path.is_file():
            try:
                data = json.loads(self._manifest_path.read_text("utf-8"))
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items()}
            except (OSError, ValueError):
                pass
        return {}

    def save_manifest(self) -> None:
        self._manifest_path.write_text(
            json.dumps(self._manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            "utf-8",
        )

    def _build_request(self, text: str) -> tuple[dict[str, str], dict[str, Any]]:
        headers = {
            "Authorization": f"Bearer;{self.cfg.token}",
            "Content-Type": "application/json",
        }
        body = {
            "app": {
                "appid": self.cfg.appid,
                "token": "access_token",
                "cluster": self.cfg.cluster,
            },
            "user": {"uid": "kids-island-builder"},
            "audio": {
                "voice_type": self.cfg.voice_type,
                "encoding": self.cfg.encoding,
                "speed_ratio": self.cfg.speed_ratio,
                "volume_ratio": self.cfg.volume_ratio,
                "pitch_ratio": self.cfg.pitch_ratio,
            },
            "request": {
                "reqid": str(uuid.uuid4()),
                "text": text.strip(),
                "text_type": "plain",
                "operation": "query",
            },
        }
        return headers, body

    def synthesize_to_relpath(self, key: str, text: str) -> str:
        """合成单条文本并返回相对课程包根目录的音频路径（如 audio/w1-math.mp3）。"""
        clean_text = text.strip()
        if not clean_text:
            raise ValueError("TTS text cannot be empty")
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)[:64] or "clip"
        ext = "wav" if self.cfg.encoding == "wav" else "mp3"
        filename = f"{safe_key}.{ext}"
        rel_path = f"audio/{filename}"
        out_path = self.audio_dir / filename
        digest = content_hash(clean_text, self.cfg)

        if self._manifest.get(rel_path) == digest and out_path.is_file() and out_path.stat().st_size > 0:
            self.stats["cached"] += 1
            return rel_path

        headers, body = self._build_request(clean_text)
        last_err: Exception | None = None
        for attempt in range(self.cfg.max_retries + 1):
            try:
                resp = self._http_post(
                    self.cfg.endpoint,
                    headers=headers,
                    json=body,
                    timeout=self.cfg.timeout_sec,
                )
                if resp.status_code != 200:
                    raise TTSSynthesisError(f"HTTP {resp.status_code}")
                data = resp.json()
                code = data.get("code")
                if code not in (3000, 0, None):
                    raise TTSSynthesisError(f"volc code={code} msg={str(data.get('message', ''))[:80]}")
                raw_b64 = data.get("data")
                if not isinstance(raw_b64, str) or not raw_b64:
                    raise TTSSynthesisError("empty audio payload")
                audio_bytes = base64.b64decode(raw_b64)
                if not audio_bytes:
                    raise TTSSynthesisError("decoded audio is empty")
                tmp = out_path.with_suffix(out_path.suffix + ".tmp")
                tmp.write_bytes(audio_bytes)
                tmp.replace(out_path)
                self._manifest[rel_path] = digest
                self.stats["synthesized"] += 1
                return rel_path
            except Exception as e:  # noqa: BLE001
                last_err = e
                if attempt < self.cfg.max_retries:
                    time.sleep(0.2 * (attempt + 1))
        self.stats["failed"] += 1
        # 严禁在日志或异常里泄露任何 token
        msg = str(last_err).replace(self.cfg.token, "***")
        log.warning("TTS synthesis failed key=%s err=%s", safe_key, msg[:160])
        raise TTSSynthesisError(f"TTS failed for {safe_key}: {msg[:160]}")
