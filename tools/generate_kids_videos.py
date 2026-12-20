#!/usr/bin/env python3
"""原创绘本风轻量儿歌/科普短片生成器（零第三方版权风险，离线自包含）。

通过无头 Chromium Canvas 2D + WebAudio API 合成两部 5 秒轻量绘本短片（H.264 MP4 + VP8/Opus WebM），
用于替换 curriculum/age-4-5.yaml 中的两处短视频占位：
1. brush-teeth-song.{mp4,webm} — 巴氏刷牙儿歌
2. rocket-launch.{mp4,webm}    — 小小火箭升空记
"""
from __future__ import annotations

import base64
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MEDIA_DIR = ROOT / "courses" / "age-4-5" / "media"

RECORDER_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>Kids Video Synth</title></head>
<body style="margin:0;background:#111">
<canvas id="cv" width="640" height="360"></canvas>
<script>
function renderBrushTeeth(ctx, t, dur) {
  const p = Math.min(1, t / dur);
  const g = ctx.createLinearGradient(0, 0, 0, 360);
  g.addColorStop(0, "#d7f3ff");
  g.addColorStop(0.65, "#fff8e1");
  g.addColorStop(1, "#dcf7d2");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 640, 360);

  // Title banner
  ctx.fillStyle = "#ff9b45";
  ctx.beginPath(); ctx.roundRect(170, 18, 300, 38, 19); ctx.fill();
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 20px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("巴氏刷牙儿歌 · 保护亮晶晶牙齿", 320, 44);

  // Smiling mouth card (compact so lyric pill sits cleanly above player bar)
  ctx.fillStyle = "#fffaf0";
  ctx.strokeStyle = "#e4bc7b";
  ctx.lineWidth = 5;
  ctx.beginPath(); ctx.roundRect(124, 66, 392, 162, 32); ctx.fill(); ctx.stroke();

  ctx.fillStyle = "#ffe1e8";
  ctx.beginPath(); ctx.roundRect(158, 84, 324, 82, 24); ctx.fill();

  // 5 bright teeth with shine pulse
  for (let i = 0; i < 5; i++) {
    const x = 180 + i * 58;
    const sparkle = Math.max(0, Math.sin(t * 5 - i * 0.8));
    ctx.fillStyle = sparkle > 0.6 ? "#ffffff" : "#f7fcff";
    ctx.strokeStyle = "#9cd2f0";
    ctx.lineWidth = 3;
    ctx.beginPath(); ctx.roundRect(x, 96, 46, 52, 14); ctx.fill(); ctx.stroke();
    if (sparkle > 0.65) {
      ctx.fillStyle = "#ffd75e";
      ctx.beginPath(); ctx.arc(x + 36, 106, 5, 0, Math.PI * 2); ctx.fill();
    }
  }

  // Animated toothbrush sweeping in small circles (Bass technique)
  const bx = 220 + Math.sin(t * 2.6) * 110 + Math.cos(t * 10) * 10;
  const by = 172 + Math.sin(t * 10) * 10;
  ctx.fillStyle = "#52b4ea";
  ctx.strokeStyle = "#2c759e";
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.roundRect(bx - 90, by, 180, 18, 9); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#fff1a8";
  ctx.strokeStyle = "#d99d24";
  ctx.beginPath(); ctx.roundRect(bx + 36, by - 20, 48, 20, 6); ctx.fill(); ctx.stroke();

  // Floating bubbles
  for (let b = 0; b < 8; b++) {
    const bp = (p * 1.6 + b * 0.17) % 1;
    const cx = 175 + ((b * 47) % 290);
    const cy = 200 - bp * 105;
    ctx.fillStyle = `rgba(170, 232, 255, ${(1 - bp) * 0.85})`;
    ctx.strokeStyle = `rgba(92, 184, 230, ${(1 - bp) * 0.9})`;
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(cx, cy, 7 + (b % 3) * 3, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  }

  // Rhythmic lyric bar positioned safely above video control bar
  const lyrics = [
    "上排牙齿画小圈，刷呀刷呀真干净！",
    "下排牙齿也画圈，赶走甜甜小蛀虫！",
    "早晚刷牙两分钟，笑起来呀亮晶晶！"
  ];
  const lidx = Math.min(lyrics.length - 1, Math.floor(p * lyrics.length));
  ctx.fillStyle = "#fffdf6";
  ctx.strokeStyle = "#e4bc7b";
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.roundRect(96, 240, 448, 42, 21); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#5e3d21";
  ctx.font = "bold 20px sans-serif";
  ctx.fillText(lyrics[lidx], 320, 268);
}

function renderRocketLaunch(ctx, t, dur) {
  const p = Math.min(1, t / dur);
  const g = ctx.createLinearGradient(0, 0, 0, 360);
  g.addColorStop(0, p > 0.35 ? "#1b2a59" : "#2f5396");
  g.addColorStop(0.6, p > 0.35 ? "#3b4c8a" : "#77c5f2");
  g.addColorStop(1, p > 0.35 ? "#5a72b5" : "#d9f3ff");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 640, 360);

  // Twinkling stars
  for (let s = 0; s < 24; s++) {
    const sx = (s * 83 + 29) % 620 + 10;
    const sy = ((s * 53 + 17) % 260) + 12;
    const alpha = 0.35 + 0.65 * Math.abs(Math.sin(t * 3 + s));
    ctx.fillStyle = `rgba(255, 240, 170, ${alpha})`;
    ctx.beginPath(); ctx.arc(sx, sy, (s % 3) + 1.5, 0, Math.PI * 2); ctx.fill();
  }

  // Earth planet appearing at bottom as rocket rises
  const earthY = 395 + Math.max(0, (p - 0.28) * 140);
  ctx.fillStyle = "#59bce8";
  ctx.beginPath(); ctx.arc(320, earthY, 190, Math.PI, Math.PI * 2); ctx.fill();
  ctx.fillStyle = "#7fd47a";
  ctx.beginPath(); ctx.ellipse(270, earthY - 125, 68, 28, -0.2, 0, Math.PI * 2); ctx.fill();
  ctx.beginPath(); ctx.ellipse(385, earthY - 115, 52, 22, 0.2, 0, Math.PI * 2); ctx.fill();

  // Rocket position & countdown
  const launchP = Math.max(0, (p - 0.32) / 0.68);
  const rx = 320 + (launchP < 0.05 ? Math.sin(t * 40) * 2.5 : 0);
  const ry = 228 - launchP * 118;

  // Flame
  if (p > 0.25) {
    const fl = 28 + Math.sin(t * 30) * 10 + launchP * 26;
    ctx.fillStyle = "#ff7a45";
    ctx.beginPath(); ctx.moveTo(rx - 18, ry + 48); ctx.lineTo(rx, ry + 48 + fl); ctx.lineTo(rx + 18, ry + 48); ctx.closePath(); ctx.fill();
    ctx.fillStyle = "#ffd75e";
    ctx.beginPath(); ctx.moveTo(rx - 10, ry + 48); ctx.lineTo(rx, ry + 42 + fl * 0.72); ctx.lineTo(rx + 10, ry + 48); ctx.closePath(); ctx.fill();
  }

  // Rocket body
  ctx.fillStyle = "#ffffff";
  ctx.strokeStyle = "#3f93c4";
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(rx, ry - 54);
  ctx.quadraticCurveTo(rx + 32, ry - 18, rx + 26, ry + 48);
  ctx.lineTo(rx - 26, ry + 48);
  ctx.quadraticCurveTo(rx - 32, ry - 18, rx, ry - 54);
  ctx.closePath(); ctx.fill(); ctx.stroke();

  // Nose cone & fins
  ctx.fillStyle = "#ff6b6b";
  ctx.beginPath(); ctx.moveTo(rx, ry - 54); ctx.quadraticCurveTo(rx + 18, ry - 32, rx + 20, ry - 16); ctx.lineTo(rx - 20, ry - 16); ctx.quadraticCurveTo(rx - 18, ry - 32, rx, ry - 54); ctx.closePath(); ctx.fill();
  ctx.beginPath(); ctx.moveTo(rx - 26, ry + 18); ctx.lineTo(rx - 46, ry + 54); ctx.lineTo(rx - 22, ry + 44); ctx.closePath(); ctx.fill();
  ctx.beginPath(); ctx.moveTo(rx + 26, ry + 18); ctx.lineTo(rx + 46, ry + 54); ctx.lineTo(rx + 22, ry + 44); ctx.closePath(); ctx.fill();

  // Window
  ctx.fillStyle = "#8fd8ff";
  ctx.strokeStyle = "#3f93c4";
  ctx.lineWidth = 4;
  ctx.beginPath(); ctx.arc(rx, ry + 6, 14, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

  // Title banner
  ctx.fillStyle = "rgba(255, 155, 69, 0.95)";
  ctx.beginPath(); ctx.roundRect(175, 16, 290, 36, 18); ctx.fill();
  ctx.fillStyle = "#ffffff";
  ctx.font = "bold 20px sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("小小火箭升空记 · 爱护地球家园", 320, 41);

  // Subtitle caption safely above video control bar
  let caption = "3、2、1！小小火箭准备点火啦！";
  if (p > 0.34 && p <= 0.68) caption = "轰隆隆～火箭冲破云层飞向蓝天！";
  else if (p > 0.68) caption = "哇！宇宙里的蓝色地球真美，我们要爱护它！";
  ctx.fillStyle = "rgba(255, 253, 246, 0.94)";
  ctx.strokeStyle = "#ffd36e";
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.roundRect(86, 240, 468, 42, 21); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#4a3423";
  ctx.font = "bold 19px sans-serif";
  ctx.fillText(caption, 320, 268);
}

window.recordScene = async function(scene, mimeType, durationSec) {
  const canvas = document.getElementById("cv");
  const ctx = canvas.getContext("2d");
  const vStream = canvas.captureStream(18);
  const tracks = [...vStream.getVideoTracks()];

  let audioCtx = null;
  if (mimeType.includes("webm")) {
    audioCtx = new AudioContext();
    const dest = audioCtx.createMediaStreamDestination();
    const notes = scene === "brush"
      ? [523.25, 587.33, 659.25, 523.25, 659.25, 783.99, 783.99, 659.25, 587.33, 523.25]
      : [392.00, 440.00, 523.25, 659.25, 783.99, 880.00, 1046.50, 783.99, 659.25, 523.25];
    const now = audioCtx.currentTime + 0.05;
    notes.forEach((freq, i) => {
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, now + i * 0.45);
      gain.gain.setValueAtTime(0.001, now + i * 0.45);
      gain.gain.exponentialRampToValueAtTime(0.16, now + i * 0.45 + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.45 + 0.38);
      osc.connect(gain);
      gain.connect(dest);
      osc.start(now + i * 0.45);
      osc.stop(now + i * 0.45 + 0.42);
    });
    tracks.push(...dest.stream.getAudioTracks());
  }

  const combined = new MediaStream(tracks);
  const rec = new MediaRecorder(combined, { mimeType, videoBitsPerSecond: 600000 });
  const chunks = [];
  rec.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) chunks.push(ev.data); };
  const stopped = new Promise((resolve) => { rec.onstop = resolve; });
  rec.start(250);

  const t0 = performance.now();
  const totalMs = durationSec * 1000;
  await new Promise((resolve) => {
    function step(now) {
      const elapsed = (now - t0) / 1000;
      if (scene === "brush") renderBrushTeeth(ctx, elapsed, durationSec);
      else renderRocketLaunch(ctx, elapsed, durationSec);
      if (now - t0 < totalMs) requestAnimationFrame(step);
      else resolve();
    }
    requestAnimationFrame(step);
  });

  rec.stop();
  await stopped;
  if (audioCtx) { try { await audioCtx.close(); } catch (e) {} }
  const blob = new Blob(chunks, { type: mimeType });
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 8192) {
    bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
  }
  return btoa(bin);
};
</script>
</body>
</html>
"""


def main() -> None:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    jobs = [
        ("brush", "brush-teeth-song.mp4", "video/mp4;codecs=avc1", 4.6),
        ("brush", "brush-teeth-song.webm", "video/webm;codecs=vp8,opus", 4.6),
        ("rocket", "rocket-launch.mp4", "video/mp4;codecs=avc1", 4.6),
        ("rocket", "rocket-launch.webm", "video/webm;codecs=vp8,opus", 4.6),
    ]
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page()
        page.set_content(RECORDER_HTML)
        for scene, filename, mime, dur in jobs:
            b64 = page.evaluate("([s, m, d]) => window.recordScene(s, m, d)", [scene, mime, dur])
            out = MEDIA_DIR / filename
            out.write_bytes(base64.b64decode(b64))
            print(f"generated {out.relative_to(ROOT)} ({out.stat().st_size:,} bytes, {mime})")
        browser.close()


if __name__ == "__main__":
    main()
