"""SQLite 持久层：统一 WAL 模式、busy_timeout、synchronous=NORMAL、IMMEDIATE 事务与外键级联。"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_BUSY_TIMEOUT_MS = 10000
MIN_BUSY_TIMEOUT_MS = 1000
MAX_BUSY_TIMEOUT_MS = 120000

_LAST_JOURNAL_MODE: dict[str, str] = {}
_INIT_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id TEXT NOT NULL,
  nickname TEXT NOT NULL,
  theme TEXT NOT NULL DEFAULT 'default',
  stars INTEGER NOT NULL DEFAULT 0,
  unlocked_outfits TEXT NOT NULL DEFAULT '[]',
  daily_limit_minutes INTEGER NOT NULL,
  eyecare_enabled INTEGER NOT NULL DEFAULT 1,
  difficulty TEXT NOT NULL DEFAULT 'normal',
  parent_note TEXT NOT NULL DEFAULT '',
  parent_note_week TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_profiles_owner ON profiles(owner_id);

CREATE TABLE IF NOT EXISTS results (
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
CREATE INDEX IF NOT EXISTS idx_results_profile ON results(profile_id, day);
CREATE INDEX IF NOT EXISTS idx_results_profile_lesson ON results(profile_id, lesson_id, id DESC);

CREATE TABLE IF NOT EXISTS wrong_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  result_id INTEGER NOT NULL REFERENCES results(id) ON DELETE CASCADE,
  lesson_id TEXT NOT NULL,
  domain TEXT NOT NULL,
  detail TEXT NOT NULL,
  resolved INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_wrong_profile ON wrong_items(profile_id, resolved);

CREATE TABLE IF NOT EXISTS known_hanzi (
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  hanzi TEXT NOT NULL,
  lesson_id TEXT NOT NULL,
  first_seen TEXT NOT NULL,
  PRIMARY KEY (profile_id, hanzi)
);

CREATE TABLE IF NOT EXISTS daily_usage (
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  seconds INTEGER NOT NULL DEFAULT 0,
  extra_limit_seconds INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (profile_id, day)
);

CREATE TABLE IF NOT EXISTS dynamic_lessons (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner_id TEXT NOT NULL,
  pack_id TEXT NOT NULL DEFAULT 'island',
  week INTEGER NOT NULL DEFAULT 99,
  lesson_id TEXT NOT NULL,
  title TEXT NOT NULL,
  domain TEXT NOT NULL,
  kind TEXT NOT NULL,
  template TEXT,
  args_json TEXT NOT NULL DEFAULT '{}',
  html TEXT,
  subtitle TEXT,
  hanzi_json TEXT NOT NULL DEFAULT '[]',
  meta_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  UNIQUE(owner_id, lesson_id)
);
CREATE INDEX IF NOT EXISTS idx_dynamic_lessons_owner ON dynamic_lessons(owner_id, pack_id);

CREATE TABLE IF NOT EXISTS site_agent_bindings (
  site_id TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  task_no INTEGER,
  status TEXT NOT NULL DEFAULT 'active',
  last_error TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (site_id, owner_id)
);

CREATE TABLE IF NOT EXISTS profile_star_settings (
  profile_id INTEGER PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
  daily_total_limit INTEGER NOT NULL DEFAULT 15,
  daily_ai_limit INTEGER NOT NULL DEFAULT 8,
  repeat_decay_enabled INTEGER NOT NULL DEFAULT 1,
  ai_award_paused INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS game_sessions (
  session_id TEXT PRIMARY KEY,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  source_type TEXT NOT NULL DEFAULT 'builtin',
  lesson_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  domain TEXT NOT NULL DEFAULT '',
  template TEXT NOT NULL DEFAULT '',
  play_mode TEXT NOT NULL DEFAULT 'normal',
  tainted_by_ai INTEGER NOT NULL DEFAULT 0,
  taint_reason TEXT NOT NULL DEFAULT '',
  js_injected INTEGER NOT NULL DEFAULT 0,
  js_inject_count INTEGER NOT NULL DEFAULT 0,
  keep_score_applied INTEGER NOT NULL DEFAULT 0,
  keep_score_stars INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  started_ts REAL NOT NULL,
  ended_at TEXT,
  ended_ts REAL,
  host_duration_sec INTEGER NOT NULL DEFAULT 0,
  valid_questions INTEGER NOT NULL DEFAULT 0,
  correct_count INTEGER NOT NULL DEFAULT 0,
  wrong_count INTEGER NOT NULL DEFAULT 0,
  score INTEGER,
  cleared INTEGER NOT NULL DEFAULT 0,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_game_sessions_profile ON game_sessions(profile_id, started_ts DESC);
CREATE INDEX IF NOT EXISTS idx_game_sessions_profile_lesson ON game_sessions(profile_id, lesson_id, started_ts DESC);

CREATE TABLE IF NOT EXISTS star_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  created_at TEXT NOT NULL,
  created_ts REAL NOT NULL,
  source_type TEXT NOT NULL,
  play_mode TEXT NOT NULL DEFAULT 'normal',
  tainted_by_ai INTEGER NOT NULL DEFAULT 0,
  taint_reason TEXT NOT NULL DEFAULT '',
  js_injected INTEGER NOT NULL DEFAULT 0,
  game_or_lesson_id TEXT NOT NULL DEFAULT '',
  game_session_id TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  domain TEXT NOT NULL DEFAULT '',
  skill_tag TEXT NOT NULL DEFAULT '',
  difficulty_tier TEXT NOT NULL DEFAULT '',
  canonical_skill_key TEXT NOT NULL DEFAULT '',
  requested_stars INTEGER NOT NULL DEFAULT 0,
  decay_factor REAL NOT NULL DEFAULT 1.0,
  awarded_stars INTEGER NOT NULL DEFAULT 0,
  balance_after INTEGER NOT NULL DEFAULT 0,
  ack_verified INTEGER NOT NULL DEFAULT 0,
  decision_status TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  evidence_json TEXT NOT NULL DEFAULT '{}',
  idempotency_key TEXT UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_star_ledger_profile_day ON star_ledger(profile_id, day, id DESC);
CREATE INDEX IF NOT EXISTS idx_star_ledger_skill_key ON star_ledger(profile_id, canonical_skill_key, day);

CREATE TABLE IF NOT EXISTS learning_skills (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  domain TEXT NOT NULL,
  skill_tag TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'learning',
  boundary_note TEXT NOT NULL DEFAULT '',
  stuck_point TEXT NOT NULL DEFAULT '',
  practice_count INTEGER NOT NULL DEFAULT 0,
  recent_accuracy REAL,
  updated_at TEXT NOT NULL,
  UNIQUE(profile_id, domain, skill_tag)
);
CREATE INDEX IF NOT EXISTS idx_learning_skills_profile ON learning_skills(profile_id, domain);

CREATE TABLE IF NOT EXISTS learning_memory_meta (
  profile_id INTEGER PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
  version INTEGER NOT NULL DEFAULT 1,
  age_pace TEXT NOT NULL DEFAULT '',
  interests_json TEXT NOT NULL DEFAULT '[]',
  learning_hanzi_json TEXT NOT NULL DEFAULT '[]',
  mistake_pairs_json TEXT NOT NULL DEFAULT '[]',
  oral_note TEXT NOT NULL DEFAULT '',
  milestones_json TEXT NOT NULL DEFAULT '[]',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_memory_revisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  actor TEXT NOT NULL DEFAULT 'agent',
  summary TEXT NOT NULL DEFAULT '',
  snapshot_json TEXT NOT NULL,
  markdown TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_learning_memory_rev_profile ON learning_memory_revisions(profile_id, version DESC);

CREATE TABLE IF NOT EXISTS sunday_task_logs (
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  week INTEGER NOT NULL,
  completed INTEGER NOT NULL DEFAULT 1,
  note TEXT NOT NULL DEFAULT '',
  completed_at TEXT NOT NULL,
  PRIMARY KEY (profile_id, week)
);

CREATE TABLE IF NOT EXISTS daily_quests (
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  slots_json TEXT NOT NULL DEFAULT '[]',
  completed_slots TEXT NOT NULL DEFAULT '[]',
  chest_opened INTEGER NOT NULL DEFAULT 0,
  chest_reward_json TEXT NOT NULL DEFAULT '{}',
  generated_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (profile_id, day)
);

CREATE TABLE IF NOT EXISTS wrong_review_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  wrong_item_id INTEGER REFERENCES wrong_items(id) ON DELETE CASCADE,
  pack_id TEXT NOT NULL DEFAULT '',
  lesson_id TEXT NOT NULL,
  domain TEXT NOT NULL,
  template TEXT NOT NULL DEFAULT '',
  skill_tag TEXT NOT NULL DEFAULT '',
  box_level INTEGER NOT NULL DEFAULT 1,
  clean_streak INTEGER NOT NULL DEFAULT 0,
  next_review_day TEXT NOT NULL,
  variant_seed INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'pending',
  last_reviewed_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(profile_id, lesson_id)
);
CREATE INDEX IF NOT EXISTS idx_wrong_review_due ON wrong_review_queue(profile_id, status, next_review_day);

CREATE TABLE IF NOT EXISTS profile_category_prefs (
  profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
  category_id TEXT NOT NULL,
  mode TEXT NOT NULL DEFAULT 'normal',
  updated_at TEXT NOT NULL,
  PRIMARY KEY (profile_id, category_id)
);
CREATE INDEX IF NOT EXISTS idx_profile_category_prefs_profile ON profile_category_prefs(profile_id);
"""

_RESULTS_EXTRA_COLS: tuple[tuple[str, str], ...] = (
    ("play_mode", "TEXT NOT NULL DEFAULT 'normal'"),
    ("tainted_by_ai", "INTEGER NOT NULL DEFAULT 0"),
    ("taint_reason", "TEXT NOT NULL DEFAULT ''"),
    ("js_injected", "INTEGER NOT NULL DEFAULT 0"),
    ("game_session_id", "TEXT NOT NULL DEFAULT ''"),
)


def resolve_busy_timeout_ms(override_ms: int | None = None) -> int:
    """解析 SQLite busy_timeout（毫秒），优先显式参数，其次 KIDS_DB_BUSY_TIMEOUT_MS，默认 10000ms。"""
    raw: Any = override_ms if override_ms is not None else os.environ.get("KIDS_DB_BUSY_TIMEOUT_MS")
    if raw is None or str(raw).strip() == "":
        return DEFAULT_BUSY_TIMEOUT_MS
    try:
        val = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_BUSY_TIMEOUT_MS
    return max(MIN_BUSY_TIMEOUT_MS, min(MAX_BUSY_TIMEOUT_MS, val))


def configure_connection(
    conn: sqlite3.Connection,
    *,
    busy_timeout_ms: int | None = None,
    ensure_wal: bool = True,
    db_key: str | None = None,
) -> sqlite3.Connection:
    """统一配置 SQLite 连接 PRAGMA：先设 busy_timeout，再按需切 WAL、NORMAL 同步与外键级联。"""
    timeout_ms = resolve_busy_timeout_ms(busy_timeout_ms)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={timeout_ms}")
    if ensure_wal:
        mode_row = conn.execute("PRAGMA journal_mode").fetchone()
        cur_mode = str(mode_row[0]).lower() if mode_row else ""
        if cur_mode not in ("wal", "memory"):
            for attempt in range(8):
                try:
                    new_row = conn.execute("PRAGMA journal_mode=WAL").fetchone()
                    cur_mode = str(new_row[0]).lower() if new_row else cur_mode
                    break
                except sqlite3.OperationalError as exc:
                    if "locked" not in str(exc).lower() or attempt == 7:
                        raise
                    time.sleep(0.02 * (attempt + 1))
        if db_key is not None and cur_mode:
            _LAST_JOURNAL_MODE[db_key] = cur_mode
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def connection_pragmas(conn: sqlite3.Connection, path: Path | str | None = None) -> dict[str, Any]:
    """只读采集当前连接关键 PRAGMA 状态（纯内存查询 + 缓存 journal_mode，锁冲突时不二次阻塞）。"""
    info: dict[str, Any] = {
        "in_transaction": bool(conn.in_transaction),
        "isolation_level": conn.isolation_level,
        "journal_mode": _LAST_JOURNAL_MODE.get(str(path)) if path is not None else None,
    }
    for key in ("busy_timeout", "synchronous", "foreign_keys"):
        try:
            row = conn.execute(f"PRAGMA {key}").fetchone()
            info[key] = row[0] if row else None
        except Exception:
            info[key] = None
    return info


def connect(path: Path | str, *, busy_timeout_ms: int | None = None) -> sqlite3.Connection:
    """创建统一配置的 SQLite 连接（WAL + busy_timeout + synchronous=NORMAL + IMMEDIATE 事务）。"""
    timeout_ms = resolve_busy_timeout_ms(busy_timeout_ms)
    timeout_sec = max(timeout_ms / 1000.0, 1.0)
    conn = sqlite3.connect(
        path,
        timeout=timeout_sec,
        check_same_thread=False,
        isolation_level="IMMEDIATE",
    )
    try:
        return configure_connection(
            conn,
            busy_timeout_ms=timeout_ms,
            ensure_wal=True,
            db_key=str(path),
        )
    except Exception:
        conn.close()
        raise


def init_db(path: Path, *, busy_timeout_ms: int | None = None) -> None:
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    with _INIT_LOCK:
        conn = connect(path, busy_timeout_ms=busy_timeout_ms)
        try:
            # 全部建表与幂等列迁移置于单一 IMMEDIATE 事务内，消除多进程/多线程并发初始化竞态
            conn.execute("BEGIN IMMEDIATE")
            for stmt in SCHEMA.split(";"):
                sql = stmt.strip()
                if sql:
                    conn.execute(sql)
            # 幂等迁移：老库 dynamic_lessons 补齐 meta_json 列、profiles 补齐 equipped_outfit 列，完整保留既有数据与星星
            dyn_cols = {r[1] for r in conn.execute("PRAGMA table_info(dynamic_lessons)").fetchall()}
            if "meta_json" not in dyn_cols:
                conn.execute("ALTER TABLE dynamic_lessons ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'")
            existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(results)").fetchall()}
            for col_name, col_def in _RESULTS_EXTRA_COLS:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE results ADD COLUMN {col_name} {col_def}")
            cols = {row[1] for row in conn.execute("PRAGMA table_info(profiles)").fetchall()}
            if "equipped_outfit" not in cols:
                conn.execute("ALTER TABLE profiles ADD COLUMN equipped_outfit TEXT NOT NULL DEFAULT ''")
            if "eyecare_enabled" not in cols:
                conn.execute("ALTER TABLE profiles ADD COLUMN eyecare_enabled INTEGER NOT NULL DEFAULT 1")
            usage_cols = {row[1] for row in conn.execute("PRAGMA table_info(daily_usage)").fetchall()}
            if "extra_limit_seconds" not in usage_cols:
                conn.execute("ALTER TABLE daily_usage ADD COLUMN extra_limit_seconds INTEGER NOT NULL DEFAULT 0")
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()
