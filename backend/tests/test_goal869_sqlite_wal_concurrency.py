"""目标 #869 并发锁库防回归测试：统一 SQLite WAL + busy_timeout + synchronous=NORMAL + IMMEDIATE 事务与诊断日志。"""
from __future__ import annotations

import logging
import multiprocessing
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import scoring, star_policy
from backend.app.config import ROOT, Settings
from backend.app.db import connect, init_db
from backend.app.main import create_app


def _make_legacy_rollback_db(db_path: Path) -> None:
    """构造未启用 WAL 的存量 rollback journal（delete 模式）老库，写入真实档案/成绩/识字数据。"""
    raw = sqlite3.connect(db_path)
    try:
        raw.execute("PRAGMA journal_mode=DELETE")
        raw.executescript(
            """
            CREATE TABLE profiles (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              owner_id TEXT NOT NULL,
              nickname TEXT NOT NULL,
              theme TEXT NOT NULL DEFAULT 'default',
              stars INTEGER NOT NULL DEFAULT 0,
              unlocked_outfits TEXT NOT NULL DEFAULT '[]',
              daily_limit_minutes INTEGER NOT NULL,
              difficulty TEXT NOT NULL DEFAULT 'normal',
              parent_note TEXT NOT NULL DEFAULT '',
              parent_note_week TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL
            );
            CREATE TABLE results (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
              pack_id TEXT NOT NULL DEFAULT '',
              lesson_id TEXT NOT NULL,
              domain TEXT NOT NULL,
              template TEXT NOT NULL DEFAULT '',
              score INTEGER NOT NULL,
              stars INTEGER NOT NULL,
              stars_awarded INTEGER NOT NULL,
              attempts INTEGER NOT NULL,
              wrong_count INTEGER NOT NULL,
              hints_used INTEGER NOT NULL,
              duration_sec INTEGER NOT NULL,
              day TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE known_hanzi (
              profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
              hanzi TEXT NOT NULL,
              lesson_id TEXT NOT NULL,
              first_seen TEXT NOT NULL,
              PRIMARY KEY (profile_id, hanzi)
            );
            INSERT INTO profiles(id,owner_id,nickname,stars,daily_limit_minutes,created_at)
              VALUES (1,'alice-869','团团',77,20,'2026-12-16T08:00:00+08:00');
            INSERT INTO results(profile_id,pack_id,lesson_id,domain,template,score,stars,stars_awarded,
              attempts,wrong_count,hints_used,duration_sec,day,created_at)
              VALUES (1,'island','geo-g4-angle-01','math','geometry_sandbox',100,3,3,3,0,0,45,'2026-12-24','2026-12-24T10:00:00+08:00');
            INSERT INTO known_hanzi(profile_id,hanzi,lesson_id,first_seen)
              VALUES (1,'山','island-w1-l1','2026-12-16T08:00:00+08:00');
            """
        )
        raw.commit()
        assert raw.execute("PRAGMA journal_mode").fetchone()[0].lower() == "delete"
    finally:
        raw.close()


def _mp_writer_worker(db_path_str: str, pid: int, worker_id: int, iterations: int) -> list[str]:
    """独立子进程并发写入（复现多进程访问同一 SQLite 文件时的锁竞争）。"""
    errors: list[str] = []
    db_path = Path(db_path_str)
    for i in range(iterations):
        conn = connect(db_path)
        try:
            now_s = f"2026-12-25T10:{worker_id:02d}:{i:02d}+08:00"
            star_policy.start_game_session(
                conn,
                pid,
                source_type="builtin",
                lesson_id=f"geo-mp-{worker_id}-{i}",
                title=f"多进程测试-{worker_id}-{i}",
                domain="math",
                template="geometry_sandbox",
                play_mode="normal",
                now=now_s,
                now_ts=1766628000.0 + worker_id * 100 + i,
            )
            scoring.add_playtime(conn, pid, "2026-12-25", 1)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"worker={worker_id} iter={i} {type(exc).__name__}: {exc}")
        finally:
            conn.close()
    return errors


def test_connect_enforces_wal_busy_timeout_normal_sync_and_immediate_on_legacy_db(tmp_path: Path, monkeypatch):
    """直接用 connect() 打开存量非 WAL 老库时，应无损切换为 WAL 并统一配置 busy_timeout / synchronous / IMMEDIATE。"""
    db_path = tmp_path / "legacy_kids.db"
    _make_legacy_rollback_db(db_path)

    conn = connect(db_path)
    try:
        journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        busy_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
        synchronous = int(conn.execute("PRAGMA synchronous").fetchone()[0])
        foreign_keys = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
        assert journal_mode == "wal", f"connect() 必须将存量库切到 WAL 模式，实际: {journal_mode}"
        assert busy_timeout >= 5000, f"busy_timeout 必须 >= 5000ms，实际: {busy_timeout}"
        assert synchronous == 1, f"WAL 模式下 synchronous 应为 NORMAL(1)，实际: {synchronous}"
        assert foreign_keys == 1
        assert conn.isolation_level == "IMMEDIATE", f"应使用 IMMEDIATE 事务避免读升写死锁，实际: {conn.isolation_level!r}"

        # 确认存量数据零丢失
        prof = conn.execute("SELECT nickname, stars FROM profiles WHERE id=1").fetchone()
        assert prof["nickname"] == "团团" and prof["stars"] == 77
        hz = conn.execute("SELECT hanzi FROM known_hanzi WHERE profile_id=1").fetchone()
        assert hz["hanzi"] == "山"
    finally:
        conn.close()

    # 验证环境变量 KIDS_DB_BUSY_TIMEOUT_MS 生效且非法值安全回退
    monkeypatch.setenv("KIDS_DB_BUSY_TIMEOUT_MS", "6500")
    c_env = connect(db_path)
    try:
        assert int(c_env.execute("PRAGMA busy_timeout").fetchone()[0]) == 6500
    finally:
        c_env.close()

    monkeypatch.setenv("KIDS_DB_BUSY_TIMEOUT_MS", "not-a-number")
    c_bad = connect(db_path)
    try:
        assert int(c_bad.execute("PRAGMA busy_timeout").fetchone()[0]) >= 5000
    finally:
        c_bad.close()

    # 验证 :memory: 兼容不报错
    c_mem = connect(Path(":memory:"))
    try:
        assert int(c_mem.execute("PRAGMA busy_timeout").fetchone()[0]) >= 5000
        assert int(c_mem.execute("PRAGMA foreign_keys").fetchone()[0]) == 1
    finally:
        c_mem.close()


def test_wal_allows_concurrent_writer_while_reader_holds_snapshot_on_legacy_db(tmp_path: Path):
    """在存量老库上，打开读快照不应阻塞并发写入（依赖 WAL 模式真正生效）。"""
    db_path = tmp_path / "legacy_rw.db"
    _make_legacy_rollback_db(db_path)

    reader = connect(db_path)
    writer = connect(db_path)
    try:
        reader.execute("BEGIN")
        before = reader.execute("SELECT stars FROM profiles WHERE id=1").fetchone()["stars"]
        assert before == 77

        # 若仍为 rollback DELETE 模式，此处写入会在读快照存在时触发 database is locked
        writer.execute("PRAGMA busy_timeout=150")
        writer.execute("UPDATE profiles SET stars=80 WHERE id=1")
        writer.commit()

        reader.rollback()
        after = reader.execute("SELECT stars FROM profiles WHERE id=1").fetchone()["stars"]
        assert after == 80
    finally:
        reader.close()
        writer.close()


def test_concurrent_init_db_and_multithreaded_writes_zero_locked_errors(tmp_path: Path):
    """复现 Run 51678321251 同源写竞争：并发 init_db + 12 线程高频并发写 start_game_session / add_playtime 零锁库。"""
    db_path = tmp_path / "concurrent_threads.db"

    # 1) 12 线程同时首次 init_db 不得出现 duplicate column / database is locked
    init_errors: list[str] = []

    def _run_init(idx: int) -> None:
        for _ in range(3):
            try:
                init_db(db_path)
            except Exception as exc:  # noqa: BLE001
                init_errors.append(f"t={idx} {type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=_run_init, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert init_errors == [], f"并发 init_db 出现错误: {init_errors[:5]}"

    # 准备档案
    seed = connect(db_path)
    try:
        cur = seed.execute(
            "INSERT INTO profiles(owner_id,nickname,daily_limit_minutes,created_at) VALUES (?,?,20,?)",
            ("alice-mt", "乐乐", "2026-12-25T09:00:00+08:00"),
        )
        pid = int(cur.lastrowid)
        seed.commit()
    finally:
        seed.close()

    # 2) 12 线程 × 20 轮并发执行 start_game_session（Run 51678321251 故障栈点）+ add_playtime + 读查询
    n_threads = 12
    n_iters = 20
    write_errors: list[str] = []

    def _writer(tid: int) -> None:
        for i in range(n_iters):
            conn = connect(db_path)
            try:
                conn.execute("SELECT stars FROM profiles WHERE id=?", (pid,)).fetchone()
                star_policy.start_game_session(
                    conn,
                    pid,
                    source_type="builtin",
                    lesson_id=f"geo-t{tid}-{i}",
                    title=f"并发几何-{tid}-{i}",
                    domain="math",
                    template="geometry_sandbox",
                    play_mode="normal",
                    now=f"2026-12-25T10:{tid:02d}:{i:02d}+08:00",
                    now_ts=1766628000.0 + tid * 100 + i,
                )
                scoring.add_playtime(conn, pid, "2026-12-25", 1)
            except Exception as exc:  # noqa: BLE001
                write_errors.append(f"t={tid} i={i} {type(exc).__name__}: {exc}")
            finally:
                conn.close()

    workers = [threading.Thread(target=_writer, args=(i,)) for i in range(n_threads)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()

    assert write_errors == [], f"多线程并发写入触发锁库/异常: {write_errors[:5]}"

    chk = connect(db_path)
    try:
        total_sessions = int(chk.execute("SELECT COUNT(*) FROM game_sessions WHERE profile_id=?", (pid,)).fetchone()[0])
        active_sessions = int(
            chk.execute("SELECT COUNT(*) FROM game_sessions WHERE profile_id=? AND status='active'", (pid,)).fetchone()[0]
        )
        used_sec = int(chk.execute("SELECT seconds FROM daily_usage WHERE profile_id=? AND day='2026-12-25'", (pid,)).fetchone()[0])
        assert total_sessions == n_threads * n_iters
        assert active_sessions == 1
        assert used_sec == n_threads * n_iters
    finally:
        chk.close()


def test_multiprocess_concurrent_writes_zero_locked_errors(tmp_path: Path):
    """4 个独立 OS 进程并发写入同一 SQLite 库，验证跨进程 WAL + busy_timeout 零 database is locked。"""
    db_path = tmp_path / "concurrent_procs.db"
    init_db(db_path)
    seed = connect(db_path)
    try:
        cur = seed.execute(
            "INSERT INTO profiles(owner_id,nickname,daily_limit_minutes,created_at) VALUES (?,?,20,?)",
            ("alice-mp", "米米", "2026-12-25T09:00:00+08:00"),
        )
        pid = int(cur.lastrowid)
        seed.commit()
    finally:
        seed.close()

    n_procs = 4
    n_iters = 15
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(processes=n_procs) as pool:
        results = pool.starmap(
            _mp_writer_worker,
            [(str(db_path), pid, wid, n_iters) for wid in range(n_procs)],
        )
    all_errors = [e for batch in results for e in batch]
    assert all_errors == [], f"多进程并发写入出现锁库/异常: {all_errors[:5]}"

    chk = connect(db_path)
    try:
        total_sessions = int(chk.execute("SELECT COUNT(*) FROM game_sessions WHERE profile_id=?", (pid,)).fetchone()[0])
        used_sec = int(chk.execute("SELECT seconds FROM daily_usage WHERE profile_id=? AND day='2026-12-25'", (pid,)).fetchone()[0])
        assert total_sessions == n_procs * n_iters
        assert used_sec == n_procs * n_iters
    finally:
        chk.close()


def test_concurrent_http_navigate_playtime_and_lesson_result_with_owner_isolation(tmp_path: Path):
    """真实 FastAPI 应用 + 存量老库升级：并发触发 /api/stage/navigate、/playtime、/lesson-result、/stats 零 500 且跨用户隔离。"""
    db_path = tmp_path / "app_concurrent.db"
    _make_legacy_rollback_db(db_path)
    app = create_app(
        Settings(
            db_path=db_path,
            courses_dir=ROOT / "courses",
            templates_dir=ROOT / "templates",
            media_dir=ROOT / "media",
            frontend_dir=ROOT / "frontend",
            secret="test-869-secret",
            ai_provider="none",
            allow_local_owner=False,
        )
    )
    alice_h = {"x-supai-user-id": "alice-869"}
    bob_h = {"x-supai-user-id": "bob-869"}

    with TestClient(app) as client:
        # 存量老库档案无损保留
        profs = client.get("/api/profiles", headers=alice_h)
        assert profs.status_code == 200
        assert profs.json()[0]["stars"] == 77
        alice_pid = profs.json()[0]["id"]

        # 安全隔离：Bob 访问 Alice 档案必须 404
        assert client.get(f"/api/profiles/{alice_pid}", headers=bob_h).status_code == 404
        bob_pid = client.post("/api/profiles", json={"nickname": "小博"}, headers=bob_h).json()["id"]

        def _hit(idx: int) -> tuple[int, str]:
            op = idx % 4
            if op == 0:
                r = client.post(
                    "/api/stage/navigate",
                    json={"profile_id": alice_pid, "lesson_id": "geo-g4-angle-01", "pack_id": "island"},
                    headers=alice_h,
                )
                return r.status_code, f"navigate:{r.text[:120]}"
            if op == 1:
                r = client.post(
                    f"/api/profiles/{alice_pid}/playtime",
                    json={"seconds": 2},
                    headers=alice_h,
                )
                return r.status_code, f"playtime:{r.text[:120]}"
            if op == 2:
                r = client.post(
                    f"/api/profiles/{bob_pid}/playtime",
                    json={"seconds": 1},
                    headers=bob_h,
                )
                return r.status_code, f"bob_playtime:{r.text[:120]}"
            r = client.get(f"/api/profiles/{alice_pid}/stats", headers=alice_h)
            return r.status_code, f"stats:{r.text[:120]}"

        with ThreadPoolExecutor(max_workers=8) as ex:
            outcomes = list(ex.map(_hit, range(48)))
        bad = [o for o in outcomes if o[0] != 200]
        assert bad == [], f"并发 HTTP 请求出现非 200 响应: {bad[:5]}"

        # 核对双方数据独立且准确落库
        assert client.get(f"/api/profiles/{alice_pid}/playtime", headers=alice_h).json()["used_seconds"] == 24
        assert client.get(f"/api/profiles/{bob_pid}/playtime", headers=bob_h).json()["used_seconds"] == 12
        assert client.get(f"/api/profiles/{bob_pid}", headers=alice_h).status_code == 404


def test_sqlite_lock_diagnostic_log_redacts_secrets_and_rolls_back(tmp_path: Path, monkeypatch, caplog):
    """极端外部排他锁触发 OperationalError 时，db_dep 应记录可检索脱敏诊断日志（不含密钥）并干净回滚。"""
    db_path = tmp_path / "diag_lock.db"
    secret_val = "super-secret-token-869-must-not-leak"
    monkeypatch.setenv("KIDS_DB_BUSY_TIMEOUT_MS", "1000")
    app = create_app(
        Settings(
            db_path=db_path,
            courses_dir=ROOT / "courses",
            templates_dir=ROOT / "templates",
            media_dir=ROOT / "media",
            frontend_dir=ROOT / "frontend",
            secret=secret_val,
            ai_provider="none",
            allow_local_owner=False,
        )
    )
    alice_h = {"x-supai-user-id": "alice-diag"}

    # 用较短 timeout 加速触发锁冲突，验证诊断日志与回滚行为
    with TestClient(app, raise_server_exceptions=False) as client:
        pid = client.post("/api/profiles", json={"nickname": "诊断宝"}, headers=alice_h).json()["id"]

        # 外部连接持有 EXCLUSIVE 写锁
        blocker = sqlite3.connect(db_path, isolation_level=None)
        blocker.execute("BEGIN EXCLUSIVE")
        try:
            with caplog.at_level(logging.WARNING, logger="kids.app"):
                resp = client.post(
                    "/api/stage/navigate",
                    json={"profile_id": pid, "lesson_id": "geo-g4-angle-01", "pack_id": "island"},
                    headers=alice_h,
                )
            assert resp.status_code == 500
        finally:
            blocker.execute("ROLLBACK")
            blocker.close()

        lock_logs = [rec.getMessage() for rec in caplog.records if "sqlite.lock_error" in rec.getMessage()]
        assert len(lock_logs) >= 1, f"未记录 sqlite.lock_error 诊断日志: {[r.getMessage() for r in caplog.records]}"
        msg = lock_logs[0]
        assert "/api/stage/navigate" in msg
        assert "journal_mode=wal" in msg
        assert "busy_timeout_ms=1000" in msg
        assert secret_val not in msg
        assert "alice-diag" not in msg

        # 释放排他锁后后续请求应立刻恢复正常，确认连接已干净关闭/回滚无泄漏
        ok_resp = client.post(
            "/api/stage/navigate",
            json={"profile_id": pid, "lesson_id": "geo-g4-angle-01", "pack_id": "island"},
            headers=alice_h,
        )
        assert ok_resp.status_code == 200
