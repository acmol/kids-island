"""TTS 音频压缩编码与有界磁盘缓存（目标 #1122）：
- 将平台内网返回的 24kHz PCM16 WAV 无外部进程依赖地实时转码为 32kbps 单声道 MP3（约 12× 压缩比）；
- 提供位于 db_path 同级目录（线上为 /data/tts_cache）的原子写入、有界 LRU 磁盘缓存，容器只读/无权限时安全 fail-open；
- 缓存文件名仅使用 (版本, 格式, 比特率, 语言, 文本) 的 SHA-256，严禁落盘任何用户身份或代理令牌。
"""
from __future__ import annotations

import hashlib
import io
import logging
import os
import threading
import wave
from pathlib import Path

log = logging.getLogger("kids.tts")

try:
    import lameenc as _lameenc
except Exception:  # pragma: no cover - 缺编码器时优雅回退 WAV
    _lameenc = None

_SUPPORTED_SAMPLE_RATES = {8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000}


def mp3_encoder_available() -> bool:
    return _lameenc is not None


def encode_wav_to_mp3(
    wav_bytes: bytes,
    *,
    bitrate_kbps: int = 32,
    quality: int = 5,
) -> tuple[bytes, str, bool]:
    """将标准 16-bit PCM WAV 实时编码为 MP3；不支持或失败时安全回退原 WAV。"""
    if not wav_bytes or _lameenc is None:
        return wav_bytes, "audio/wav", False
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            nchannels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            pcm_frames = wf.readframes(wf.getnframes())
        if (
            sampwidth != 2
            or nchannels not in (1, 2)
            or framerate not in _SUPPORTED_SAMPLE_RATES
            or not pcm_frames
        ):
            return wav_bytes, "audio/wav", False

        enc = _lameenc.Encoder()
        enc.set_bit_rate(max(16, min(128, int(bitrate_kbps))))
        enc.set_in_sample_rate(framerate)
        enc.set_channels(nchannels)
        enc.set_quality(max(2, min(7, int(quality))))
        mp3_bytes = bytes(enc.encode(pcm_frames)) + bytes(enc.flush())
        if mp3_bytes and len(mp3_bytes) < len(wav_bytes):
            return mp3_bytes, "audio/mpeg", True
        return wav_bytes, "audio/wav", False
    except Exception as exc:
        log.warning("tts.mp3_encode_fallback err=%s raw_bytes=%d", type(exc).__name__, len(wav_bytes))
        return wav_bytes, "audio/wav", False


class DiskTtsCache:
    """有界 LRU 持久化磁盘缓存（仅按文本/语言/格式哈希索引，严禁存令牌；只读环境安全降级）。"""

    def __init__(
        self,
        cache_dir: Path,
        *,
        max_bytes: int = 64 * 1024 * 1024,
        max_files: int = 2000,
        max_item_bytes: int = 2 * 1024 * 1024,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.max_bytes = max(256 * 1024, int(max_bytes))
        self.max_files = max(16, int(max_files))
        self.max_item_bytes = max(64 * 1024, int(max_item_bytes))
        self._lock = threading.Lock()
        self._disabled = False

    def _entry_path(self, key: tuple[str, str, str], bitrate_kbps: int) -> tuple[Path, str]:
        text, lang, fmt = key
        is_mp3 = fmt == "mp3"
        ext = "mp3" if is_mp3 else "wav"
        media_type = "audio/mpeg" if is_mp3 else "audio/wav"
        tag = f"v1|{fmt}|{bitrate_kbps if is_mp3 else 0}|{lang}|{text}"
        digest = hashlib.sha256(tag.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.{ext}", media_type

    def get(self, key: tuple[str, str, str], *, bitrate_kbps: int = 32) -> tuple[bytes, str] | None:
        if self._disabled:
            return None
        path, media_type = self._entry_path(key, bitrate_kbps)
        try:
            st = path.stat()
            if st.st_size <= 0 or st.st_size > self.max_item_bytes:
                return None
            data = path.read_bytes()
            if not data:
                return None
            try:
                os.utime(path, None)
            except OSError:
                pass
            return data, media_type
        except FileNotFoundError:
            return None
        except OSError:
            return None

    def put(
        self,
        key: tuple[str, str, str],
        audio: bytes,
        media_type: str,
        *,
        bitrate_kbps: int = 32,
    ) -> bool:
        if self._disabled or not audio or len(audio) > self.max_item_bytes:
            return False
        _, _, fmt = key
        expected_media = "audio/mpeg" if fmt == "mp3" else "audio/wav"
        if media_type != expected_media:
            return False
        path, _ = self._entry_path(key, bitrate_kbps)
        tmp_path = self.cache_dir / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
        with self._lock:
            if self._disabled:
                return False
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                tmp_path.write_bytes(audio)
                os.replace(tmp_path, path)
                self._prune_locked()
                return True
            except OSError as exc:
                try:
                    if tmp_path.exists():
                        tmp_path.unlink()
                except OSError:
                    pass
                log.warning("tts.disk_cache_write_skipped err=%s", type(exc).__name__)
                if exc.errno in (13, 30):  # EACCES / EROFS
                    self._disabled = True
                return False

    def _prune_locked(self) -> None:
        entries: list[tuple[float, int, Path]] = []
        total_bytes = 0
        try:
            for item in self.cache_dir.iterdir():
                if not item.is_file() or item.name.startswith("."):
                    continue
                if item.suffix not in (".mp3", ".wav"):
                    continue
                try:
                    st = item.stat()
                except OSError:
                    continue
                entries.append((st.st_mtime, st.st_size, item))
                total_bytes += st.st_size
        except OSError:
            return
        if len(entries) <= self.max_files and total_bytes <= self.max_bytes:
            return
        entries.sort(key=lambda row: row[0])  # oldest first
        count = len(entries)
        for _, size, item in entries:
            if count <= self.max_files and total_bytes <= self.max_bytes:
                break
            try:
                item.unlink()
                count -= 1
                total_bytes -= size
            except OSError:
                continue
