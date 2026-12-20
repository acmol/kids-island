"""SQLite 持久层：每次请求一个连接，WAL 模式，外键级联。"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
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
"""


def init_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        # 幂等迁移：老库 dynamic_lessons 补齐 meta_json 列，完整保留既有数据与星星
        dyn_cols = {r[1] for r in conn.execute("PRAGMA table_info(dynamic_lessons)").fetchall()}
        if "meta_json" not in dyn_cols:
            conn.execute("ALTER TABLE dynamic_lessons ADD COLUMN meta_json TEXT NOT NULL DEFAULT '{}'")
        conn.commit()
    finally:
        conn.close()


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn
