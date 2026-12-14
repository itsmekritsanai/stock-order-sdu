"""
Unified Web & REST API Server (backend/server.py)
Project: ระบบจัดการวัสดุสำนักงานออนไลน์ มหาวิทยาลัยสวนดุสิต
Version: 3.8.8

Features:
- Serves Frontend Static Portals (index.html, staff.html, portal.html, assets/)
- Provides JSON REST API at /api connected to PostgreSQL 17 (Docker Compose) or MySQL
- Implements ACID Transactions & Row-Level Locking (SELECT ... FOR UPDATE)
  to prevent inventory concurrency race conditions.
"""

import hashlib
import hmac
import json
import os
import random
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

try:
    from excel_export import build_monthly_analytics_xlsx  # type: ignore[import-not-found]
except ImportError:
    from backend.excel_export import build_monthly_analytics_xlsx

SYSTEM_VERSION = "3.8.8"
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_SQL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema_postgres.sql")

THAI_MONTHS = [
    "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."
]
BANGKOK_TZ = timezone(timedelta(hours=7))


def bangkok_now() -> datetime:
    """Return current Thailand local time (Asia/Bangkok, UTC+7) as naive datetime."""
    return datetime.now(BANGKOK_TZ).replace(tzinfo=None)


def load_env_config():
    """Load database, server settings, passwords, and secrets from .env file and environment variables."""
    config = {
        "DB_TYPE": os.environ.get("DB_TYPE", "postgres"),
        "DB_HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "DB_PORT": int(os.environ.get("DB_PORT", "5433")),
        "DB_USER": os.environ.get("DB_USER", "postgres"),
        "DB_PASSWORD": os.environ.get("DB_PASSWORD", "postgrespassword"),
        "DB_NAME": os.environ.get("DB_NAME", "sdu_inventory"),
        "PORT": int(os.environ.get("PORT", "8080")),
        "HOST": os.environ.get("HOST", "127.0.0.1"),
        "BASE_URL": os.environ.get("BASE_URL", "http://localhost:8080"),
        "API_BASE_URL": os.environ.get("API_BASE_URL", "/api"),
        "ALLOWED_ORIGINS": os.environ.get("ALLOWED_ORIGINS", "http://localhost:8080,http://127.0.0.1:8080"),
        "STAFF_USERNAME": os.environ.get("STAFF_USERNAME", "admin_staff"),
        "STAFF_PASSWORD": os.environ.get("STAFF_PASSWORD", "sdu1234"),
        "HEAD_PASSWORD": os.environ.get("HEAD_PASSWORD", ""),
        "STAFF_AUTH_SECRET": os.environ.get("STAFF_AUTH_SECRET", "sdu_inventory_staff_secret_token_change_in_production"),
        "DEFAULT_USER_PASSWORD": os.environ.get("DEFAULT_USER_PASSWORD", "sdu1234"),
        "REQUESTER_AUTH_SECRET": os.environ.get("REQUESTER_AUTH_SECRET", "sdu_inventory_requester_secret_token_change_in_production"),
        "AUTH_BYPASS": os.environ.get("AUTH_BYPASS", "false"),
    }
    env_file = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_file):
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in ("DB_PORT", "PORT"):
                    try:
                        config[k] = int(v)
                    except ValueError:
                        pass
                else:
                    config[k] = v

    # Real process/container environment variables override .env file defaults
    for k in list(config.keys()):
        if k in os.environ and os.environ[k] != "":
            val = os.environ[k]
            if k in ("DB_PORT", "PORT"):
                try:
                    config[k] = int(val)
                except ValueError:
                    pass
            else:
                config[k] = val
    return config


CONFIG = load_env_config()
IS_POSTGRES = CONFIG.get("DB_TYPE", "postgres").lower() in ("postgres", "postgresql")
SCHEMA_SQL_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "schema_postgres.sql" if IS_POSTGRES else "schema.sql"
)


_SCHEMA_CHECKED = False


def ensure_database_schema(conn=None):
    """Idempotently ensure required columns and default data exist in PostgreSQL or MySQL."""
    global _SCHEMA_CHECKED
    if _SCHEMA_CHECKED:
        return
    close_after = False
    if conn is None:
        try:
            conn = get_db_connection(include_db=True)
            close_after = True
        except Exception as e:
            print(f"[WARN] Database connection failed during schema check: {e}")
            return

    try:
        seed_demo_data = CONFIG.get("SEED_DEMO_DATA", "false").strip().lower() in {"1", "true", "yes"}
        with conn.cursor() as cur:
            if IS_POSTGRES:
                cur.execute("SELECT 1 FROM information_schema.columns WHERE table_name = 'users' AND column_name = 'role' LIMIT 1;")
                had_role_col = bool(cur.fetchone())
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS username VARCHAR(100) UNIQUE;")
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS password VARCHAR(255) DEFAULT '';")
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT 'REQUESTER';")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users (username);")
                cur.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS monthly_limit INT NOT NULL DEFAULT 0;")
                cur.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS last_unit_price DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                cur.execute("ALTER TABLE inventory_items ADD COLUMN IF NOT EXISTS last_restocked_at TIMESTAMP DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS verified_by VARCHAR(150) DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS verified_at TIMESTAMP DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS verified_date VARCHAR(100) DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS approved_by VARCHAR(150) DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS approved_at TIMESTAMP DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS approved_date VARCHAR(100) DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS completed_at TIMESTAMP DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS completed_date VARCHAR(100) DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS rejected_at TIMESTAMP DEFAULT NULL;")
                cur.execute("ALTER TABLE requisitions ADD COLUMN IF NOT EXISTS rejected_date VARCHAR(100) DEFAULT NULL;")
                cur.execute("ALTER TABLE stock_transactions ADD COLUMN IF NOT EXISTS recorded_by VARCHAR(150) DEFAULT NULL;")
                cur.execute("ALTER TABLE stock_transactions ADD COLUMN IF NOT EXISTS unit_price DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                cur.execute("ALTER TABLE stock_transactions ADD COLUMN IF NOT EXISTS total_cost DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                cur.execute("ALTER TABLE requisitions DROP CONSTRAINT IF EXISTS requisitions_status_check;")
                cur.execute("ALTER TABLE requisitions ADD CONSTRAINT requisitions_status_check CHECK (status IN ('PENDING', 'VERIFIED', 'APPROVED', 'COMPLETED', 'REJECTED'));")
                if seed_demo_data:
                    cur.execute("SELECT 1 FROM departments WHERE full_label = 'กลุ่มงานเคาน์เตอร์บริการ' LIMIT 1;")
                    if not cur.fetchone():
                        cur.execute("""
                            INSERT INTO departments (category, name, parent_name, full_label)
                            VALUES ('สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานเคาน์เตอร์บริการ', 'สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)', 'กลุ่มงานเคาน์เตอร์บริการ');
                        """)
                cur.execute("SELECT id, password FROM users WHERE password IS NOT NULL AND password <> '' AND password NOT LIKE 'pbkdf2_sha256$%';")
                plain_rows = cur.fetchall()
                if isinstance(plain_rows, list):
                    for prow in plain_rows:
                        uid = prow["id"] if isinstance(prow, dict) else prow[0]
                        raw_pw = prow["password"] if isinstance(prow, dict) else prow[1]
                        if raw_pw and not str(raw_pw).startswith("pbkdf2_sha256$"):
                            cur.execute("UPDATE users SET password = %s WHERE id = %s;", (hash_password(str(raw_pw)), uid))
                if seed_demo_data:
                    cur.execute("""
                        INSERT INTO requisitions (id, date, requester, dept, phone, purpose, status, signature, reject_reason, completed_at, completed_date, rejected_at, rejected_date, created_at, updated_at)
                        VALUES ('REQ-256910-0001', '1 ต.ค. 2569 09:30 น.', 'อาจารย์ผู้แทน โรงเรียนการเรือน', 'โรงเรียนการเรือน', '', 'ใช้สำหรับการจัดการเรียนการสอนและการสอบปฏิบัติการ ประจำภาคการศึกษา 1/2569', 'COMPLETED', 'ผู้รับพัสดุ: อ.ผู้แทน โรงเรียนการเรือน', '', '2026-10-01 03:00:00', '1 ต.ค. 2569 10:00 น.', NULL, '', '2026-10-01 02:30:00', '2026-10-01 03:00:00')
                        ON CONFLICT (id) DO NOTHING;
                    """)
                    cur.execute("SELECT 1 FROM requisition_items WHERE requisition_id = 'REQ-256910-0001' LIMIT 1;")
                    if not cur.fetchone():
                        cur.execute("""
                            INSERT INTO requisition_items (requisition_id, item_id, name, qty_boxes, qty_pieces, total_pieces, unit_box, unit_piece, approved_pieces, pieces_per_box_snapshot)
                            VALUES
                              ('REQ-256910-0001', 3, 'กระดาษคำตอบ (กล่องละ 2000 ใบ 1 กล่องมี 4 ห่อ ห่อละ 500 ใบ)', 0, 500, 500, 'กล่อง', 'ใบ', 500, 2000),
                              ('REQ-256910-0001', 7, 'กระดาษลายเส้น (ห่อละ 500 แผ่น)', 1, 0, 500, 'ห่อ', 'แผ่น', 500, 500);
                        """)
                    else:
                        cur.execute("""
                            DELETE FROM requisition_items
                            WHERE requisition_id = 'REQ-256910-0001'
                              AND id NOT IN (
                                SELECT MIN(id) FROM requisition_items WHERE requisition_id = 'REQ-256910-0001' GROUP BY item_id
                              );
                        """)
                cur.execute("SELECT setval(pg_get_serial_sequence('users', 'id'), COALESCE(MAX(id), 1)) FROM users;")
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS quota_rules (
                      id SERIAL PRIMARY KEY,
                      target_type VARCHAR(20) NOT NULL CHECK (target_type IN ('USER', 'DEPT')),
                      target_key VARCHAR(255) NOT NULL,
                      item_id INT NOT NULL DEFAULT 0,
                      monthly_limit INT NOT NULL DEFAULT 0,
                      note VARCHAR(255) DEFAULT '',
                      updated_by VARCHAR(150) DEFAULT '',
                      created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                      updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                      UNIQUE (target_type, target_key, item_id)
                    );
                """)
                cur.execute("CREATE INDEX IF NOT EXISTS idx_quota_target ON quota_rules (target_type, target_key);")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_req_dept ON requisitions (dept);")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_tx_created_at ON stock_transactions (created_at);")
                cur.execute("CREATE INDEX IF NOT EXISTS idx_tx_type_created_at ON stock_transactions (transaction_type, created_at);")
                cur.execute("""
                    CREATE OR REPLACE FUNCTION update_updated_at_column()
                    RETURNS TRIGGER AS $$
                    BEGIN
                        NEW.updated_at = CURRENT_TIMESTAMP;
                        RETURN NEW;
                    END;
                    $$ LANGUAGE plpgsql;
                """)
                cur.execute("DROP TRIGGER IF EXISTS trg_quota_rules_updated_at ON quota_rules;")
                cur.execute("CREATE TRIGGER trg_quota_rules_updated_at BEFORE UPDATE ON quota_rules FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();")
            else:
                default_user_pass = CONFIG.get("DEFAULT_USER_PASSWORD", "sdu1234")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'username';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `users` ADD COLUMN `username` VARCHAR(100) UNIQUE AFTER `name`;")
                    cur.execute("ALTER TABLE `users` ADD COLUMN `password` VARCHAR(255) DEFAULT '' AFTER `username`;")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'role';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `users` ADD COLUMN `role` VARCHAR(50) NOT NULL DEFAULT 'REQUESTER' AFTER `password`;")
                cur.execute("SELECT id, password FROM users WHERE password IS NOT NULL AND password <> '' AND password NOT LIKE 'pbkdf2_sha256$%';")
                plain_rows_my = cur.fetchall()
                if isinstance(plain_rows_my, list):
                    for prow in plain_rows_my:
                        uid = prow["id"] if isinstance(prow, dict) else prow[0]
                        raw_pw = prow["password"] if isinstance(prow, dict) else prow[1]
                        if raw_pw and not str(raw_pw).startswith("pbkdf2_sha256$"):
                            cur.execute("UPDATE users SET password = %s WHERE id = %s;", (hash_password(str(raw_pw)), uid))
                cur.execute("""
                    SELECT COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'requisitions' AND COLUMN_NAME = 'status';
                """)
                status_col = cur.fetchone()
                if status_col and "VERIFIED" not in str(status_col.get("COLUMN_TYPE", "")):
                    cur.execute("ALTER TABLE `requisitions` MODIFY COLUMN `status` ENUM('PENDING', 'VERIFIED', 'APPROVED', 'COMPLETED', 'REJECTED') NOT NULL DEFAULT 'PENDING';")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'requisitions' AND COLUMN_NAME = 'completed_at';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `completed_at` DATETIME DEFAULT NULL AFTER `reject_reason`;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `completed_date` VARCHAR(100) DEFAULT NULL AFTER `completed_at`;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `rejected_at` DATETIME DEFAULT NULL AFTER `completed_date`;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `rejected_date` VARCHAR(100) DEFAULT NULL AFTER `rejected_at`;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `verified_by` VARCHAR(150) DEFAULT NULL;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `verified_at` DATETIME DEFAULT NULL;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `verified_date` VARCHAR(100) DEFAULT NULL;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `approved_by` VARCHAR(150) DEFAULT NULL;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `approved_at` DATETIME DEFAULT NULL;")
                    cur.execute("ALTER TABLE `requisitions` ADD COLUMN `approved_date` VARCHAR(100) DEFAULT NULL;")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'inventory_items' AND COLUMN_NAME = 'monthly_limit';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `inventory_items` ADD COLUMN `monthly_limit` INT NOT NULL DEFAULT 0;")
                    cur.execute("ALTER TABLE `inventory_items` ADD COLUMN `last_restocked_at` DATETIME DEFAULT NULL;")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'stock_transactions' AND COLUMN_NAME = 'recorded_by';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `stock_transactions` ADD COLUMN `recorded_by` VARCHAR(150) DEFAULT NULL;")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'inventory_items' AND COLUMN_NAME = 'last_unit_price';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `inventory_items` ADD COLUMN `last_unit_price` DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                cur.execute("""
                    SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'stock_transactions' AND COLUMN_NAME = 'unit_price';
                """)
                if not cur.fetchone():
                    cur.execute("ALTER TABLE `stock_transactions` ADD COLUMN `unit_price` DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                    cur.execute("ALTER TABLE `stock_transactions` ADD COLUMN `total_cost` DECIMAL(12, 2) NOT NULL DEFAULT 0.00;")
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS `quota_rules` (
                      `id` INT AUTO_INCREMENT PRIMARY KEY,
                      `target_type` ENUM('USER', 'DEPT') NOT NULL,
                      `target_key` VARCHAR(255) NOT NULL,
                      `item_id` INT NOT NULL DEFAULT 0,
                      `monthly_limit` INT NOT NULL DEFAULT 0,
                      `note` VARCHAR(255) DEFAULT '',
                      `updated_by` VARCHAR(150) DEFAULT '',
                      `created_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                      `updated_at` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                      UNIQUE KEY `uq_quota_target_item` (`target_type`, `target_key`, `item_id`),
                      INDEX `idx_quota_target` (`target_type`, `target_key`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                """)
        conn.commit()
        _SCHEMA_CHECKED = True
    except Exception as err:
        try:
            conn.rollback()
        except Exception:
            pass
        print(f"[WARN] Schema auto-migration skipped or non-fatal error: {err}")
    finally:
        if close_after:
            conn.close()


_PG_POOL = None
_PG_POOL_KEY = None
_PG_POOL_LOCK = threading.Lock()


class _PooledPgConnection:
    """Wrapper around a psycopg2 pooled connection so conn.close() safely returns it to the pool."""

    def __init__(self, pool, raw_conn):
        self._pool = pool
        self._conn = raw_conn
        self._returned = False

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def cursor(self, *args, **kwargs):
        return self._conn.cursor(*args, **kwargs)

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        if self._returned:
            return
        self._returned = True
        try:
            if not self._conn.closed:
                try:
                    self._conn.rollback()
                except Exception:
                    pass
                self._pool.putconn(self._conn)
            else:
                self._pool.putconn(self._conn, close=True)
        except Exception:
            try:
                self._conn.close()
            except Exception:
                pass


def _get_pg_pool():
    """Return or lazily initialize a ThreadedConnectionPool for PostgreSQL."""
    global _PG_POOL, _PG_POOL_KEY
    from psycopg2.extras import RealDictCursor
    from psycopg2.pool import ThreadedConnectionPool

    pool_key = (
        CONFIG["DB_HOST"],
        CONFIG["DB_PORT"],
        CONFIG["DB_USER"],
        CONFIG["DB_PASSWORD"],
        CONFIG["DB_NAME"],
    )
    with _PG_POOL_LOCK:
        if _PG_POOL is None or _PG_POOL_KEY != pool_key:
            if _PG_POOL is not None:
                try:
                    _PG_POOL.closeall()
                except Exception:
                    pass
            _PG_POOL = ThreadedConnectionPool(
                minconn=1,
                maxconn=20,
                host=CONFIG["DB_HOST"],
                port=CONFIG["DB_PORT"],
                user=CONFIG["DB_USER"],
                password=CONFIG["DB_PASSWORD"],
                dbname=CONFIG["DB_NAME"],
                cursor_factory=RealDictCursor,
            )
            _PG_POOL_KEY = pool_key
        return _PG_POOL


def get_db_connection(include_db=True):
    """Create or borrow a database connection (PostgreSQL 17 with ThreadedConnectionPool or MySQL)."""
    db_type = CONFIG.get("DB_TYPE", "postgres").lower()
    if db_type in ("postgres", "postgresql"):
        import psycopg2
        from psycopg2.extras import RealDictCursor

        if include_db:
            pool = _get_pg_pool()
            raw_conn = pool.getconn()
            if raw_conn.closed:
                pool.putconn(raw_conn, close=True)
                raw_conn = pool.getconn()
            raw_conn.autocommit = False
            conn = _PooledPgConnection(pool, raw_conn)
            if not _SCHEMA_CHECKED:
                ensure_database_schema(conn)
            return conn

        conn = psycopg2.connect(
            host=CONFIG["DB_HOST"],
            port=CONFIG["DB_PORT"],
            user=CONFIG["DB_USER"],
            password=CONFIG["DB_PASSWORD"],
            dbname="postgres",
            cursor_factory=RealDictCursor,
        )
        conn.autocommit = False
        return conn

    db_name = CONFIG["DB_NAME"] if include_db else None
    try:
        import pymysql
        import pymysql.cursors

        conn = pymysql.connect(
            host=CONFIG["DB_HOST"],
            port=CONFIG["DB_PORT"],
            user=CONFIG["DB_USER"],
            password=CONFIG["DB_PASSWORD"],
            database=db_name,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=False,
        )
        if not _SCHEMA_CHECKED and include_db:
            ensure_database_schema(conn)
        return conn
    except ImportError:
        import mysql.connector  # type: ignore[import-not-found]

        conn = mysql.connector.connect(
            host=CONFIG["DB_HOST"],
            port=CONFIG["DB_PORT"],
            user=CONFIG["DB_USER"],
            password=CONFIG["DB_PASSWORD"],
            database=db_name,
            charset="utf8mb4",
            autocommit=False,
        )
        if not _SCHEMA_CHECKED and include_db:
            ensure_database_schema(conn)
        return conn


def dict_cursor(conn):
    """Return a dictionary cursor compatible with psycopg2, PyMySQL, and mysql-connector."""
    try:
        return conn.cursor(dictionary=True)
    except TypeError:
        return conn.cursor()


def format_thai_datetime(dt=None):
    """Format datetime as Thai Buddhist Era string (e.g. '29 ต.ค. 2569 14:30 น.')."""
    if dt is None:
        dt = bangkok_now()
    thai_year = dt.year + 543
    month_str = THAI_MONTHS[dt.month - 1]
    return f"{dt.day} {month_str} {thai_year} {dt.strftime('%H:%M')} น."


def generate_doc_no():
    """Generate official requisition document number REQ-YYYYMM-XXXX in Buddhist Era."""
    now = bangkok_now()
    thai_year = now.year + 543
    month = f"{now.month:02d}"
    rand_digits = random.randint(1000, 9999)
    return f"REQ-{thai_year}{month}-{rand_digits}"


# ==============================================================================
# GET HANDLERS (MySQL Queries)
# ==============================================================================

def handle_get_items(params):
    category = params.get("category", ["ALL"])[0]
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if category and category != "ALL":
                cur.execute(
                    "SELECT * FROM inventory_items WHERE is_active = 1 AND category = %s ORDER BY id ASC",
                    (category,),
                )
            else:
                cur.execute("SELECT * FROM inventory_items WHERE is_active = 1 ORDER BY id ASC")
            rows = cur.fetchall()

        items = []
        for r in rows:
            on_hand = int(r["on_hand_pieces"] or 0)
            reserved = int(r["reserved_pieces"] or 0)
            available = max(0, on_hand - reserved)
            items.append({
                "id": int(r["id"]),
                "name": r["name"],
                "category": r["category"],
                "is_multi_unit": bool(r["is_multi_unit"]),
                "unit_box_name": r["unit_box_name"],
                "unit_piece_name": r["unit_piece_name"] or "ชิ้น",
                "pieces_per_box": int(r["pieces_per_box"] or 1),
                "on_hand_pieces": on_hand,
                "reserved_pieces": reserved,
                "available_pieces": available,
                "min_alert": int(r["min_alert"] or 500),
                "monthly_limit": int(r.get("monthly_limit") or 0),
                "last_unit_price": round(float(r.get("last_unit_price") or 0), 2),
                "last_restocked_at": str(r["last_restocked_at"]) if r.get("last_restocked_at") else "",
                "image_piece": r["image_piece"] or "",
                "image_box": r["image_box"] or "",
            })
        return {"status": "success", "data": items, "total": len(items)}
    finally:
        conn.close()


def parse_month_date_range(month_filter: str):
    """Parse YYYY-MM (CE or BE) into SARGable (start_dt, end_dt, doc_prefix) bounds for index-friendly queries."""
    try:
        parts = str(month_filter).strip().split("-")
        y = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 1
        if not (1 <= m <= 12):
            return None, None, None
        y_be = y + 543 if y < 2400 else y
        y_ce = y if y < 2400 else y - 543
        start_dt = datetime(y_ce, m, 1, 0, 0, 0)
        end_dt = datetime(y_ce + 1, 1, 1, 0, 0, 0) if m == 12 else datetime(y_ce, m + 1, 1, 0, 0, 0)
        doc_pfx = f"REQ-{y_be}{m:02d}-"
        return start_dt, end_dt, doc_pfx
    except Exception:
        return None, None, None


def handle_get_requisitions(params):
    status_filter = params.get("status", ["ALL"])[0]
    month_filter = params.get("month", ["ALL"])[0].strip()
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            query = "SELECT * FROM requisitions WHERE 1=1"
            q_params = []
            if status_filter and status_filter != "ALL":
                query += " AND status = %s"
                q_params.append(status_filter)
            if month_filter and month_filter != "ALL":
                start_dt, end_dt, doc_pfx = parse_month_date_range(month_filter)
                if start_dt and end_dt:
                    query += " AND ((created_at IS NOT NULL AND created_at >= %s AND created_at < %s) OR id LIKE %s)"
                    q_params.extend([start_dt, end_dt, f"{doc_pfx}%"])
                else:
                    query += " AND id LIKE %s"
                    q_params.append(f"REQ-%{month_filter}%")

            query += " ORDER BY created_at DESC"
            cur.execute(query, tuple(q_params))
            req_rows = cur.fetchall()

            req_ids = [r["id"] for r in req_rows if r.get("id")]
            item_rows = []
            if req_ids:
                if IS_POSTGRES:
                    cur.execute(
                        "SELECT * FROM requisition_items WHERE requisition_id = ANY(%s) ORDER BY id ASC",
                        (req_ids,),
                    )
                else:
                    placeholders = ", ".join(["%s"] * len(req_ids))
                    cur.execute(
                        f"SELECT * FROM requisition_items WHERE requisition_id IN ({placeholders}) ORDER BY id ASC",
                        tuple(req_ids),
                    )
                item_rows = cur.fetchall()

        items_map = {}
        for it in item_rows:
            req_id = it["requisition_id"]
            items_map.setdefault(req_id, []).append({
                "itemId": int(it["item_id"]),
                "name": it["name"],
                "qtyBoxes": int(it["qty_boxes"] or 0),
                "qtyPieces": int(it["qty_pieces"] or 0),
                "totalPieces": int(it["total_pieces"] or 0),
                "unitBox": it["unit_box"] or "",
                "unitPiece": it["unit_piece"] or "ชิ้น",
                "approvedPieces": int(it["approved_pieces"] if it["approved_pieces"] is not None else it["total_pieces"]),
                "piecesPerBoxSnapshot": int(it.get("pieces_per_box_snapshot") or 1),
            })

        data = []
        for r in req_rows:
            rid = r["id"]
            data.append({
                "id": rid,
                "date": r["date"],
                "requester": r["requester"],
                "dept": r["dept"],
                "phone": r["phone"] or "",
                "purpose": r["purpose"] or "",
                "status": r["status"],
                "signature": r["signature"],
                "reject_reason": r["reject_reason"] or "",
                "rejectReason": r["reject_reason"] or "",
                "verified_by": r.get("verified_by") or "",
                "verified_at": str(r["verified_at"]) if r.get("verified_at") else "",
                "verified_date": r.get("verified_date") or "",
                "approved_by": r.get("approved_by") or "",
                "approved_at": str(r["approved_at"]) if r.get("approved_at") else "",
                "approved_date": r.get("approved_date") or "",
                "completed_at": str(r["completed_at"]) if r.get("completed_at") else "",
                "completed_date": r.get("completed_date") or "",
                "completedDate": r.get("completed_date") or "",
                "rejected_at": str(r["rejected_at"]) if r.get("rejected_at") else "",
                "rejected_date": r.get("rejected_date") or "",
                "rejectedDate": r.get("rejected_date") or "",
                "created_at": str(r["created_at"]) if r.get("created_at") else "",
                "updated_at": str(r["updated_at"]) if r.get("updated_at") else "",
                "items": items_map.get(rid, []),
            })
        return {"status": "success", "data": data, "total": len(data)}
    finally:
        conn.close()


def handle_track_requisition(params):
    doc_no = params.get("docNo", [""])[0].strip()
    if not doc_no:
        return {"status": "error", "found": False, "message": "กรุณาระบุเลขที่เอกสาร (docNo)"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute(
                "SELECT * FROM requisitions WHERE LOWER(id) = LOWER(%s) LIMIT 1",
                (doc_no,),
            )
            req = cur.fetchone()
            if not req:
                return {"status": "error", "found": False, "message": "ไม่พบข้อมูลเอกสารคำขอเลขที่ดังกล่าว"}

            cur.execute(
                "SELECT * FROM requisition_items WHERE requisition_id = %s ORDER BY id ASC",
                (req["id"],),
            )
            items = cur.fetchall()

        return {
            "status": "success",
            "found": True,
            "data": {
                "id": req["id"],
                "date": req["date"],
                "requester": req["requester"],
                "dept": req["dept"],
                "phone": req["phone"] or "",
                "purpose": req["purpose"] or "",
                "status": req["status"],
                "signature": req["signature"],
                "reject_reason": req["reject_reason"] or "",
                "rejectReason": req["reject_reason"] or "",
                "completed_at": str(req["completed_at"]) if req.get("completed_at") else "",
                "completed_date": req.get("completed_date") or "",
                "completedDate": req.get("completed_date") or "",
                "rejected_at": str(req["rejected_at"]) if req.get("rejected_at") else "",
                "rejected_date": req.get("rejected_date") or "",
                "rejectedDate": req.get("rejected_date") or "",
                "items": [
                    {
                        "itemId": int(it["item_id"]),
                        "name": it["name"],
                        "qtyBoxes": int(it["qty_boxes"] or 0),
                        "qtyPieces": int(it["qty_pieces"] or 0),
                        "totalPieces": int(it["total_pieces"] or 0),
                        "unitBox": it["unit_box"] or "",
                        "unitPiece": it["unit_piece"] or "ชิ้น",
                        "approvedPieces": int(it["approved_pieces"] or 0),
                    }
                    for it in items
                ],
            },
        }
    finally:
        conn.close()


def handle_get_departments():
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("""
                SELECT d.id, d.category, d.name, d.parent_name, d.full_label, d.is_active,
                       COALESCE(SUM(CASE WHEN u.is_active = 1 THEN 1 ELSE 0 END), 0) AS user_count
                FROM departments d
                LEFT JOIN users u ON (u.dept = d.name OR u.dept = d.full_label)
                WHERE d.is_active = 1
                GROUP BY d.id
                ORDER BY d.id ASC
            """)
            rows = cur.fetchall()
        return {"status": "success", "data": rows, "total": len(rows)}
    finally:
        conn.close()


def handle_get_users():
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM users WHERE is_active = 1 ORDER BY id ASC")
            rows = cur.fetchall()
        users = [
            {
                "id": int(r["id"]),
                "name": r["name"],
                "username": r.get("username") or "",
                "role": r.get("role") or "REQUESTER",
                "position": r.get("position") or "",
                "dept": r.get("dept") or "",
                "phone": r.get("phone") or "",
            }
            for r in rows
        ]
        return {"status": "success", "data": users, "total": len(users)}
    finally:
        conn.close()


def handle_get_quotas():
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("""
                SELECT q.id, q.target_type, q.target_key, q.item_id, q.monthly_limit,
                       q.note, q.updated_by, q.updated_at,
                       i.name AS item_name, i.unit_piece_name
                FROM quota_rules q
                LEFT JOIN inventory_items i ON q.item_id = i.id AND q.item_id > 0
                ORDER BY q.target_type ASC, q.target_key ASC, q.item_id ASC
            """)
            rows = cur.fetchall()
        data = [
            {
                "id": int(r["id"]),
                "targetType": r["target_type"],
                "target_type": r["target_type"],
                "targetKey": r["target_key"],
                "target_key": r["target_key"],
                "itemId": int(r["item_id"] or 0),
                "item_id": int(r["item_id"] or 0),
                "itemName": r.get("item_name") or ("ทุกพัสดุในคลัง (ค่าเริ่มต้น)" if int(r["item_id"] or 0) == 0 else f"พัสดุ #{r['item_id']}"),
                "unitPiece": r.get("unit_piece_name") or "ชิ้น",
                "monthlyLimit": int(r["monthly_limit"] or 0),
                "monthly_limit": int(r["monthly_limit"] or 0),
                "note": r.get("note") or "",
                "updatedBy": r.get("updated_by") or "",
                "updatedAt": str(r["updated_at"]) if r.get("updated_at") else "",
            }
            for r in rows
        ]
        return {"status": "success", "data": data, "total": len(data)}
    finally:
        conn.close()


def resolve_effective_monthly_limits(cur, item_id: int, item_default_limit: int, requester: str, dept: str):
    """Resolve effective monthly quota limits (personal_limit, dept_limit, user_src, dept_src).
    Precedence for personal quota: USER+item_id > USER+all_items(0) > inventory_items.monthly_limit.
    Precedence for department quota: DEPT+item_id > DEPT+all_items(0).
    Returns None when no limit applies at that tier.
    """
    user_item_rule = None
    user_all_rule = None
    dept_item_rule = None
    dept_all_rule = None

    try:
        cur.execute(
            """
            SELECT target_type, target_key, item_id, monthly_limit
            FROM quota_rules
            WHERE (target_type = 'USER' AND target_key = %s AND item_id IN (%s, 0))
               OR (target_type = 'DEPT' AND target_key = %s AND item_id IN (%s, 0))
            """,
            (requester, int(item_id), dept, int(item_id)),
        )
        rows = cur.fetchall()
        if isinstance(rows, list):
            for r in rows:
                t_type = str(r.get("target_type") or "").upper()
                r_item_id = int(r.get("item_id") or 0)
                if t_type == "USER":
                    if r_item_id == int(item_id):
                        user_item_rule = r
                    elif r_item_id == 0:
                        user_all_rule = r
                elif t_type == "DEPT":
                    if r_item_id == int(item_id):
                        dept_item_rule = r
                    elif r_item_id == 0:
                        dept_all_rule = r
    except Exception:
        pass

    if user_item_rule is not None:
        lim = int(user_item_rule.get("monthly_limit") or 0)
        eff_user_limit = lim if lim > 0 else None
        user_src = "USER_ITEM"
    elif user_all_rule is not None:
        lim = int(user_all_rule.get("monthly_limit") or 0)
        eff_user_limit = lim if lim > 0 else None
        user_src = "USER_ALL"
    elif int(item_default_limit or 0) > 0:
        eff_user_limit = int(item_default_limit)
        user_src = "ITEM_DEFAULT"
    else:
        eff_user_limit = None
        user_src = "NONE"

    if dept_item_rule is not None:
        d_lim = int(dept_item_rule.get("monthly_limit") or 0)
        eff_dept_limit = d_lim if d_lim > 0 else None
        dept_src = "DEPT_ITEM"
    elif dept_all_rule is not None:
        d_lim = int(dept_all_rule.get("monthly_limit") or 0)
        eff_dept_limit = d_lim if d_lim > 0 else None
        dept_src = "DEPT_ALL"
    else:
        eff_dept_limit = None
        dept_src = "NONE"

    return eff_user_limit, eff_dept_limit, user_src, dept_src


def handle_get_item_transactions(params):
    raw_id = params.get("itemId", [""])[0] if isinstance(params.get("itemId"), list) else str(params.get("itemId") or "")
    raw_id = raw_id.strip()
    item_id = int(raw_id) if raw_id.isdigit() else 0

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if item_id > 0:
                cur.execute(
                    """
                    SELECT st.*, i.name AS item_name, i.unit_piece_name
                    FROM stock_transactions st
                    LEFT JOIN inventory_items i ON st.item_id = i.id
                    WHERE st.item_id = %s
                    ORDER BY st.created_at DESC, st.id DESC
                    LIMIT 200
                    """,
                    (item_id,),
                )
            else:
                cur.execute(
                    """
                    SELECT st.*, i.name AS item_name, i.unit_piece_name
                    FROM stock_transactions st
                    LEFT JOIN inventory_items i ON st.item_id = i.id
                    ORDER BY st.created_at DESC, st.id DESC
                    LIMIT 200
                    """
                )
            rows = cur.fetchall()

        tx_list = []
        for r in rows:
            dt_val = r.get("created_at")
            if isinstance(dt_val, datetime):
                fmt_date = format_thai_datetime(dt_val)
                iso_str = dt_val.strftime("%Y-%m-%d %H:%M:%S")
            else:
                iso_str = str(dt_val or "")
                fmt_date = iso_str
            tx_list.append({
                "id": int(r["id"]),
                "itemId": int(r["item_id"]),
                "itemName": r.get("item_name") or f"พัสดุ #{r['item_id']}",
                "unitPiece": r.get("unit_piece_name") or "ชิ้น",
                "transactionType": r["transaction_type"],
                "changePieces": int(r["change_pieces"] or 0),
                "balanceAfter": int(r["balance_after"] or 0),
                "unitPrice": round(float(r.get("unit_price") or 0), 2),
                "totalCost": round(float(r.get("total_cost") or 0), 2),
                "referenceType": r.get("reference_type") or "",
                "referenceId": r.get("reference_id") or "",
                "reason": r.get("reason") or "",
                "recordedBy": r.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.",
                "createdAt": iso_str,
                "formattedDate": fmt_date,
            })
        return {"status": "success", "data": tx_list, "total": len(tx_list)}
    finally:
        conn.close()


def handle_get_monthly_analytics(params, include_all_requisitions=False):
    month_filter = params.get("month", [""])[0].strip() if isinstance(params.get("month"), list) else str(params.get("month") or "").strip()
    cur_now = bangkok_now()
    if not month_filter:
        month_filter = cur_now.strftime("%Y-%m")

    is_all = (month_filter.lower() == "all")

    thai_month_label = "ข้อมูลย้อนหลังทั้งหมด"
    if not is_all:
        try:
            parts = month_filter.split("-")
            year = int(parts[0])
            m = int(parts[1])
            thai_year = year + 543
            thai_m_name = THAI_MONTHS[m - 1]
            thai_month_label = f"{thai_m_name} {thai_year}"
        except Exception:
            thai_month_label = month_filter

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            where_req_clause = ""
            query_args = []
            be_doc_pattern = "REQ-%"
            start_dt, end_dt, parsed_doc_pfx = (None, None, None)
            if not is_all:
                start_dt, end_dt, parsed_doc_pfx = parse_month_date_range(month_filter)
                if start_dt and end_dt:
                    be_doc_pattern = f"{parsed_doc_pfx}%"
                    where_req_clause = """
                    WHERE (
                        (r.created_at IS NOT NULL AND r.created_at >= %s AND r.created_at < %s)
                        OR (r.created_at IS NULL AND r.id LIKE %s)
                    )
                    """
                    query_args = [start_dt, end_dt, be_doc_pattern]
                else:
                    where_req_clause = "WHERE r.id LIKE %s"
                    query_args = [f"REQ-%{month_filter}%"]

            status_query = f"""
                SELECT r.status, COUNT(*) as count
                FROM requisitions r
                {where_req_clause}
                GROUP BY r.status
            """
            cur.execute(status_query, tuple(query_args))
            status_rows = cur.fetchall()
            status_map = {row["status"]: int(row["count"]) for row in status_rows}

            total_reqs = sum(status_map.values())
            total_pending = status_map.get("PENDING", 0)
            total_verified = status_map.get("VERIFIED", 0)
            total_approved = status_map.get("APPROVED", 0)
            total_completed = status_map.get("COMPLETED", 0)
            total_rejected = status_map.get("REJECTED", 0)

            pieces_query = f"""
                SELECT 
                    COALESCE(SUM(ri.total_pieces), 0) as total_requested,
                    COALESCE(SUM(CASE WHEN r.status IN ('APPROVED', 'COMPLETED') THEN COALESCE(ri.approved_pieces, ri.total_pieces) ELSE 0 END), 0) as total_approved
                FROM requisitions r
                JOIN requisition_items ri ON r.id = ri.requisition_id
                {where_req_clause}
            """
            cur.execute(pieces_query, tuple(query_args))
            p_row = cur.fetchone()
            total_pieces_requested = int(p_row["total_requested"] or 0) if p_row else 0
            total_pieces_approved = int(p_row["total_approved"] or 0) if p_row else 0

            # Item usage query
            if is_all:
                item_join_cond = ""
                item_args = []
            elif start_dt and end_dt:
                item_join_cond = "AND ((r.created_at IS NOT NULL AND r.created_at >= %s AND r.created_at < %s) OR (r.created_at IS NULL AND r.id LIKE %s))"
                item_args = [start_dt, end_dt, be_doc_pattern]
            else:
                item_join_cond = "AND r.id LIKE %s"
                item_args = [f"REQ-%{month_filter}%"]

            items_query = f"""
                SELECT 
                    i.id as item_id,
                    i.name,
                    i.category,
                    i.unit_piece_name,
                    COALESCE(SUM(CASE WHEN r.id IS NOT NULL THEN ri.total_pieces ELSE 0 END), 0) as total_pieces,
                    COUNT(DISTINCT r.id) as req_count
                FROM inventory_items i
                LEFT JOIN requisition_items ri ON i.id = ri.item_id
                LEFT JOIN requisitions r ON ri.requisition_id = r.id AND r.status != 'REJECTED' {item_join_cond}
                WHERE i.is_active = 1
                GROUP BY i.id, i.name, i.category, i.unit_piece_name
                ORDER BY total_pieces DESC, i.id ASC
            """
            cur.execute(items_query, tuple(item_args))
            item_rows = cur.fetchall()

            all_items = [
                {
                    "itemId": int(row["item_id"]),
                    "name": row["name"],
                    "category": row["category"],
                    "unit": row["unit_piece_name"] or "ชิ้น",
                    "totalPieces": int(row["total_pieces"] or 0),
                    "requisitionCount": int(row["req_count"] or 0),
                }
                for row in item_rows
            ]

            top_items = all_items[:5] if all_items else []
            least_items = list(reversed(all_items[-5:])) if len(all_items) >= 5 else list(reversed(all_items))

            person_usage = []
            try:
                person_where_and = ""
                if not is_all:
                    if start_dt and end_dt:
                        person_where_and = "AND ((r.created_at IS NOT NULL AND r.created_at >= %s AND r.created_at < %s) OR (r.created_at IS NULL AND r.id LIKE %s))"
                    else:
                        person_where_and = "AND r.id LIKE %s"

                person_summary_query = f"""
                    SELECT
                        r.requester,
                        MAX(r.dept) AS dept,
                        COUNT(DISTINCT r.id) AS req_count,
                        COUNT(DISTINCT CASE WHEN r.status = 'COMPLETED' THEN r.id END) AS completed_count,
                        COALESCE(SUM(ri.total_pieces), 0) AS total_requested_pieces,
                        COALESCE(SUM(CASE WHEN r.status IN ('APPROVED', 'COMPLETED') THEN COALESCE(ri.approved_pieces, ri.total_pieces) ELSE 0 END), 0) AS total_approved_pieces
                    FROM requisitions r
                    JOIN requisition_items ri ON r.id = ri.requisition_id
                    WHERE r.status != 'REJECTED' {person_where_and}
                    GROUP BY r.requester
                    ORDER BY total_requested_pieces DESC, req_count DESC, r.requester ASC
                """
                cur.execute(person_summary_query, tuple(query_args))
                person_rows = cur.fetchall()

                person_items_map = {}
                if isinstance(person_rows, list) and len(person_rows) > 0:
                    person_items_query = f"""
                        SELECT
                            r.requester,
                            ri.item_id,
                            COALESCE(MAX(i.name), MAX(ri.name)) AS item_name,
                            COALESCE(MAX(i.unit_piece_name), MAX(ri.unit_piece), 'ชิ้น') AS unit_name,
                            COALESCE(SUM(ri.total_pieces), 0) AS total_pieces,
                            COALESCE(SUM(CASE WHEN r.status IN ('APPROVED', 'COMPLETED') THEN COALESCE(ri.approved_pieces, ri.total_pieces) ELSE 0 END), 0) AS approved_pieces
                        FROM requisitions r
                        JOIN requisition_items ri ON r.id = ri.requisition_id
                        LEFT JOIN inventory_items i ON ri.item_id = i.id
                        WHERE r.status != 'REJECTED' {person_where_and}
                        GROUP BY r.requester, ri.item_id
                        ORDER BY total_pieces DESC, ri.item_id ASC
                    """
                    cur.execute(person_items_query, tuple(query_args))
                    p_item_rows = cur.fetchall()
                    if isinstance(p_item_rows, list):
                        for pi in p_item_rows:
                            req_name = pi["requester"]
                            person_items_map.setdefault(req_name, []).append({
                                "itemId": int(pi["item_id"]),
                                "name": pi.get("item_name") or "",
                                "unit": pi.get("unit_name") or "ชิ้น",
                                "totalPieces": int(pi.get("total_pieces") or 0),
                                "approvedPieces": int(pi.get("approved_pieces") or 0),
                            })

                if isinstance(person_rows, list):
                    for pr in person_rows:
                        r_name = pr["requester"]
                        person_usage.append({
                            "requester": r_name,
                            "dept": pr.get("dept") or "",
                            "requisitionCount": int(pr.get("req_count") or 0),
                            "completedCount": int(pr.get("completed_count") or 0),
                            "totalRequestedPieces": int(pr.get("total_requested_pieces") or 0),
                            "totalApprovedPieces": int(pr.get("total_approved_pieces") or 0),
                            "items": person_items_map.get(r_name, []),
                        })
            except StopIteration:
                person_usage = []

            total_purchase_cost = 0.0
            total_restock_count = 0
            total_restocked_pieces = 0
            purchase_summary = []
            purchase_transactions = []
            try:
                purchase_where_and = ""
                purchase_args = []
                if not is_all and start_dt and end_dt:
                    purchase_where_and = "AND st.created_at IS NOT NULL AND st.created_at >= %s AND st.created_at < %s"
                    purchase_args = [start_dt, end_dt]

                purchase_summary_query = f"""
                    SELECT
                        st.item_id,
                        COALESCE(MAX(i.name), 'พัสดุ #' || CAST(st.item_id AS VARCHAR)) AS item_name,
                        COALESCE(MAX(i.category), '-') AS category,
                        COALESCE(MAX(i.unit_piece_name), 'ชิ้น') AS unit_name,
                        COUNT(*) AS restock_count,
                        COALESCE(SUM(st.change_pieces), 0) AS restocked_pieces,
                        COALESCE(SUM(COALESCE(st.total_cost, 0)), 0) AS total_cost
                    FROM stock_transactions st
                    LEFT JOIN inventory_items i ON st.item_id = i.id
                    WHERE st.transaction_type = 'IN' {purchase_where_and}
                    GROUP BY st.item_id
                    ORDER BY total_cost DESC, restocked_pieces DESC, st.item_id ASC
                """ if IS_POSTGRES else f"""
                    SELECT
                        st.item_id,
                        COALESCE(MAX(i.name), CONCAT('พัสดุ #', st.item_id)) AS item_name,
                        COALESCE(MAX(i.category), '-') AS category,
                        COALESCE(MAX(i.unit_piece_name), 'ชิ้น') AS unit_name,
                        COUNT(*) AS restock_count,
                        COALESCE(SUM(st.change_pieces), 0) AS restocked_pieces,
                        COALESCE(SUM(COALESCE(st.total_cost, 0)), 0) AS total_cost
                    FROM stock_transactions st
                    LEFT JOIN inventory_items i ON st.item_id = i.id
                    WHERE st.transaction_type = 'IN' {purchase_where_and}
                    GROUP BY st.item_id
                    ORDER BY total_cost DESC, restocked_pieces DESC, st.item_id ASC
                """
                cur.execute(purchase_summary_query, tuple(purchase_args))
                p_sum_rows = cur.fetchall()
                if isinstance(p_sum_rows, list):
                    for ps in p_sum_rows:
                        r_cnt = int(ps.get("restock_count") or 0)
                        r_pcs = int(ps.get("restocked_pieces") or 0)
                        t_cost = round(float(ps.get("total_cost") or 0), 2)
                        avg_up = round(t_cost / r_pcs, 2) if r_pcs > 0 else 0.0
                        total_restock_count += r_cnt
                        total_restocked_pieces += r_pcs
                        total_purchase_cost = round(total_purchase_cost + t_cost, 2)
                        purchase_summary.append({
                            "itemId": int(ps["item_id"]),
                            "name": ps.get("item_name") or "",
                            "category": ps.get("category") or "-",
                            "unit": ps.get("unit_name") or "ชิ้น",
                            "restockCount": r_cnt,
                            "restockedPieces": r_pcs,
                            "avgUnitPrice": avg_up,
                            "totalCost": t_cost,
                        })

                purchase_tx_query = f"""
                    SELECT
                        st.id,
                        st.item_id,
                        i.name AS item_name,
                        i.unit_piece_name AS unit_name,
                        st.change_pieces,
                        COALESCE(st.unit_price, 0) AS unit_price,
                        COALESCE(st.total_cost, 0) AS total_cost,
                        st.reason,
                        st.recorded_by,
                        st.created_at
                    FROM stock_transactions st
                    LEFT JOIN inventory_items i ON st.item_id = i.id
                    WHERE st.transaction_type = 'IN' {purchase_where_and}
                    ORDER BY st.created_at DESC, st.id DESC
                    LIMIT 200
                """
                cur.execute(purchase_tx_query, tuple(purchase_args))
                p_tx_rows = cur.fetchall()
                if isinstance(p_tx_rows, list):
                    for pt in p_tx_rows:
                        dt_val = pt.get("created_at")
                        if isinstance(dt_val, datetime):
                            fmt_dt = format_thai_datetime(dt_val)
                            iso_dt = dt_val.strftime("%Y-%m-%d %H:%M:%S")
                        else:
                            iso_dt = str(dt_val or "")
                            fmt_dt = iso_dt
                        purchase_transactions.append({
                            "id": int(pt["id"]),
                            "itemId": int(pt["item_id"]),
                            "itemName": pt.get("item_name") or f"พัสดุ #{pt['item_id']}",
                            "unit": pt.get("unit_name") or "ชิ้น",
                            "quantityPieces": int(pt.get("change_pieces") or 0),
                            "unitPrice": round(float(pt.get("unit_price") or 0), 2),
                            "totalCost": round(float(pt.get("total_cost") or 0), 2),
                            "reason": pt.get("reason") or "",
                            "recordedBy": pt.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.",
                            "formattedDate": fmt_dt,
                            "createdAt": iso_dt,
                        })
            except StopIteration:
                total_purchase_cost = 0.0
                total_restock_count = 0
                total_restocked_pieces = 0
                purchase_summary = []
                purchase_transactions = []

            month_requisitions = []
            try:
                limit_clause = "" if include_all_requisitions else "LIMIT 500"
                req_list_query = f"""
                    SELECT
                        r.id, r.date, r.requester, r.dept, r.phone, r.purpose, r.status,
                        r.signature, r.reject_reason, r.verified_by, r.verified_date,
                        r.approved_by, r.approved_date, r.completed_date, r.rejected_date,
                        r.created_at
                    FROM requisitions r
                    {where_req_clause}
                    ORDER BY r.created_at DESC, r.id DESC
                    {limit_clause}
                """
                cur.execute(req_list_query, tuple(query_args))
                m_req_rows = cur.fetchall()
                if isinstance(m_req_rows, list) and len(m_req_rows) > 0:
                    req_ids = [r["id"] for r in m_req_rows if r.get("id")]
                    items_by_req = {}
                    if req_ids:
                        placeholders = ", ".join(["%s"] * len(req_ids))
                        cur.execute(
                            f"""
                            SELECT requisition_id, item_id, name, qty_boxes, qty_pieces,
                                   total_pieces, unit_box, unit_piece, approved_pieces
                            FROM requisition_items
                            WHERE requisition_id IN ({placeholders})
                            ORDER BY id ASC
                            """,
                            tuple(req_ids),
                        )
                        ri_rows = cur.fetchall()
                        if isinstance(ri_rows, list):
                            for ri in ri_rows:
                                items_by_req.setdefault(ri["requisition_id"], []).append({
                                    "itemId": int(ri.get("item_id") or 0),
                                    "name": ri.get("name") or "",
                                    "qtyBoxes": int(ri.get("qty_boxes") or 0),
                                    "qtyPieces": int(ri.get("qty_pieces") or 0),
                                    "totalPieces": int(ri.get("total_pieces") or 0),
                                    "unitBox": ri.get("unit_box") or "",
                                    "unitPiece": ri.get("unit_piece") or "ชิ้น",
                                    "approvedPieces": int(ri.get("approved_pieces") or 0),
                                })
                    for r in m_req_rows:
                        dt_val = r.get("created_at")
                        iso_dt = dt_val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(dt_val, datetime) else str(dt_val or "")
                        r_items = items_by_req.get(r["id"], [])
                        month_requisitions.append({
                            "id": r["id"],
                            "date": r.get("date") or "",
                            "requester": r.get("requester") or "",
                            "dept": r.get("dept") or "",
                            "phone": r.get("phone") or "",
                            "purpose": r.get("purpose") or "",
                            "status": r.get("status") or "PENDING",
                            "signature": r.get("signature") or "",
                            "reject_reason": r.get("reject_reason") or "",
                            "verified_by": r.get("verified_by") or "",
                            "verified_date": r.get("verified_date") or "",
                            "approved_by": r.get("approved_by") or "",
                            "approved_date": r.get("approved_date") or "",
                            "completed_date": r.get("completed_date") or "",
                            "rejected_date": r.get("rejected_date") or "",
                            "created_at": iso_dt,
                            "items": r_items,
                            "totalPieces": sum(int(i["totalPieces"]) for i in r_items),
                            "approvedPieces": sum(int(i["approvedPieces"]) for i in r_items),
                        })
            except StopIteration:
                month_requisitions = []

            return {
                "status": "success",
                "data": {
                    "month": month_filter,
                    "thaiMonth": thai_month_label,
                    "totalRequisitions": total_reqs,
                    "totalPending": total_pending,
                    "totalVerified": total_verified,
                    "totalApproved": total_approved,
                    "totalCompleted": total_completed,
                    "totalRejected": total_rejected,
                    "totalPiecesRequested": total_pieces_requested,
                    "totalPiecesApproved": total_pieces_approved,
                    "totalPurchaseCost": round(total_purchase_cost, 2),
                    "totalRestockCount": total_restock_count,
                    "totalRestockedPieces": total_restocked_pieces,
                    "topItems": top_items,
                    "leastItems": least_items,
                    "allItemUsage": all_items,
                    "personUsage": person_usage,
                    "purchaseSummary": purchase_summary,
                    "purchaseTransactions": purchase_transactions,
                    "monthRequisitions": month_requisitions,
                }
            }
    finally:
        conn.close()


STATUS_THAI_LABELS = {
    "PENDING": "รอคัดกรอง",
    "VERIFIED": "รอหัวหน้าอนุมัติ",
    "APPROVED": "อนุมัติแล้ว รอรับของ",
    "COMPLETED": "จ่ายสำเร็จแล้ว",
    "REJECTED": "ไม่อนุมัติ / ยกเลิก",
}


def handle_export_monthly_analytics_excel(params):
    """Build styled multi-sheet native Excel (.xlsx) workbook for monthly analytics."""
    analytics_res = handle_get_monthly_analytics(params, include_all_requisitions=True)
    analytics_data = analytics_res.get("data", {})
    resolved_month = analytics_data.get("month") or "ALL"

    if "monthRequisitions" in analytics_data and isinstance(analytics_data["monthRequisitions"], list):
        req_list = analytics_data["monthRequisitions"]
    else:
        reqs_res = handle_get_requisitions({"month": [resolved_month]})
        req_list = reqs_res.get("data", []) if isinstance(reqs_res, dict) else []

    detail_rows = []
    for req in req_list:
        status_code = req.get("status") or ""
        status_thai = STATUS_THAI_LABELS.get(status_code, status_code)
        is_approved = status_code in ("APPROVED", "COMPLETED")
        for it in (req.get("items") or []):
            detail_rows.append({
                "docNo": req.get("id") or "",
                "date": req.get("date") or "",
                "statusThai": status_thai,
                "requester": req.get("requester") or "",
                "dept": req.get("dept") or "",
                "itemName": it.get("name") or "",
                "totalPieces": int(it.get("totalPieces") or 0),
                "approvedPieces": int(it.get("approvedPieces") or 0) if is_approved else 0,
                "unit": it.get("unitPiece") or "ชิ้น",
            })

    xlsx_bytes = build_monthly_analytics_xlsx(analytics_data, format_thai_datetime(), detail_rows=detail_rows)
    safe_month = "".join(ch for ch in str(resolved_month) if ch.isalnum() or ch in ("-", "_")) or "ALL"
    filename = f"SDU_Monthly_Analytics_{safe_month}.xlsx"
    return xlsx_bytes, filename


# ==============================================================================
# POST HANDLERS (MySQL ACID Transactions & Row-Level Locking)
# ==============================================================================

def handle_create_requisition(payload):
    requester = str(payload.get("requester", "")).strip()
    dept = str(payload.get("dept", "")).strip()
    phone = str(payload.get("phone", "")).strip()
    purpose = str(payload.get("purpose", "")).strip()
    items = payload.get("items", [])
    auth_requester_username = str(payload.get("_auth_requester_username") or "").strip()

    if (not auth_requester_username and (not requester or not dept)) or not purpose or not items or not isinstance(items, list):
        return {"status": "error", "message": "ข้อมูลคำขอเบิกไม่ครบถ้วน (ผู้เบิก, หน่วยงาน, วัตถุประสงค์, รายการพัสดุ)"}

    raw_doc_no = str(payload.get("id") or "").strip()
    if raw_doc_no and re.fullmatch(r"REQ-\d{6}-\d{4}", raw_doc_no):
        doc_no = raw_doc_no
    else:
        doc_no = generate_doc_no()
    thai_date = str(payload.get("date") or format_thai_datetime()).strip()

    # Pre-validate input shapes and aggregate duplicate itemId entries so duplicates cannot bypass stock/quota
    parsed_items = []
    agg_totals_by_item = {}
    for req_item in items:
        try:
            item_id = int(req_item.get("itemId") or 0)
            qty_boxes = int(req_item.get("qtyBoxes") or 0)
            qty_pieces = int(req_item.get("qtyPieces") or 0)
            total_pieces = int(req_item.get("totalPieces") or 0)
        except (ValueError, TypeError):
            return {"status": "error", "message": "จำนวนพัสดุต้องเป็นตัวเลขจำนวนเต็มที่ถูกต้อง"}

        if item_id <= 0:
            return {"status": "error", "message": "รหัสพัสดุ (itemId) ไม่ถูกต้อง"}

        if qty_boxes < 0 or qty_pieces < 0 or total_pieces <= 0 or (qty_boxes == 0 and qty_pieces == 0):
            return {"status": "error", "message": "จำนวนพัสดุที่ขอเบิกต้องมากกว่า 0 และไม่สามารถเป็นค่าลบได้"}

        parsed_items.append({
            "itemId": item_id,
            "qtyBoxes": qty_boxes,
            "qtyPieces": qty_pieces,
            "totalPieces": total_pieces,
            "name": req_item.get("name", ""),
            "unitBox": req_item.get("unitBox", ""),
            "unitPiece": req_item.get("unitPiece", "ชิ้น"),
            "piecesPerBoxSnapshot": int(req_item.get("piecesPerBoxSnapshot") or 1),
        })
        agg_totals_by_item[item_id] = agg_totals_by_item.get(item_id, 0) + total_pieces

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            # Bind requester & dept to the authenticated requester account so a token cannot impersonate another user
            if auth_requester_username:
                cur.execute(
                    "SELECT name, dept FROM users WHERE LOWER(username) = LOWER(%s) AND is_active = 1 LIMIT 1",
                    (auth_requester_username,),
                )
                auth_user = cur.fetchone()
                if auth_user:
                    requester = str(auth_user.get("name") or "").strip()
                    dept = str(auth_user.get("dept") or "").strip()
                else:
                    staff_alias = str(CONFIG.get("STAFF_USERNAME", "admin_staff")).strip().lower()
                    builtin_aliases = {
                        staff_alias, "admin_staff", "admin",
                        "staff", "warehouse_staff", "screener", "officer",
                        "head", "head_approver", "approver", "director",
                    }
                    if auth_requester_username.lower() in builtin_aliases:
                        requester = get_role_label(get_staff_role(auth_requester_username))
                        dept = "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน"
                    else:
                        conn.rollback()
                        return {"status": "error", "code": "UNAUTHORIZED", "message": "ไม่พบบัญชีผู้ใช้งานที่ยืนยันตัวตนในระบบ"}
                if not requester or not dept:
                    conn.rollback()
                    return {"status": "error", "message": "ข้อมูลผู้เบิกหรือหน่วยงานของบัญชีนี้ไม่ครบถ้วน"}

            # Acquire inventory_items row locks in ascending item_id order to prevent deadlocks
            db_items_map = {}
            for item_id in sorted(agg_totals_by_item.keys()):
                cur.execute(
                    "SELECT id, name, is_multi_unit, on_hand_pieces, reserved_pieces, pieces_per_box, monthly_limit, unit_piece_name FROM inventory_items WHERE id = %s FOR UPDATE",
                    (item_id,),
                )
                db_item = cur.fetchone()
                if not db_item:
                    conn.rollback()
                    return {"status": "error", "message": f"ไม่พบพัสดุรหัส {item_id} ในฐานข้อมูล"}
                db_items_map[item_id] = db_item

            # Verify arithmetic consistency for every submitted row
            for p_item in parsed_items:
                db_item = db_items_map[p_item["itemId"]]
                ratio = max(1, int(db_item.get("pieces_per_box") or 1))
                expected_total = (p_item["qtyBoxes"] * ratio) + p_item["qtyPieces"] if db_item.get("is_multi_unit") else p_item["qtyPieces"]
                if p_item["totalPieces"] != expected_total or expected_total <= 0:
                    conn.rollback()
                    return {
                        "status": "error",
                        "message": f"จำนวนรวมของพัสดุ ({p_item['totalPieces']}) ไม่ตรงกับสูตรคำนวณจริง ({expected_total})",
                    }

            # Verify aggregated stock availability and monthly quotas per unique item_id
            cur_now = bangkok_now()
            cur_iso_month = cur_now.strftime("%Y-%m")
            month_start, month_end, doc_pfx = parse_month_date_range(cur_iso_month)
            cur_be_doc = f"{doc_pfx}%" if doc_pfx else f"REQ-{(cur_now.year + 543)}{cur_now.month:02d}-%"

            for item_id in sorted(agg_totals_by_item.keys()):
                db_item = db_items_map[item_id]
                agg_requested = agg_totals_by_item[item_id]
                available = max(0, int(db_item["on_hand_pieces"]) - int(db_item["reserved_pieces"]))
                if agg_requested > available:
                    conn.rollback()
                    return {
                        "status": "error",
                        "code": "INSUFFICIENT_STOCK",
                        "message": "ยอดพัสดุคงเหลือพร้อมเบิกไม่เพียงพอ",
                        "details": {"itemId": item_id, "requested": agg_requested, "available": available},
                    }

                eff_user_limit, eff_dept_limit, _, _ = resolve_effective_monthly_limits(
                    cur, item_id, int(db_item.get("monthly_limit") or 0), requester, dept
                )
                unit_p = db_item.get("unit_piece_name") or "ชิ้น"

                if eff_user_limit is not None and eff_user_limit > 0:
                    cur.execute(
                        """
                        SELECT COALESCE(SUM(ri.total_pieces), 0) AS month_total
                        FROM requisitions r
                        JOIN requisition_items ri ON r.id = ri.requisition_id
                        WHERE ri.item_id = %s
                          AND r.requester = %s
                          AND r.status != 'REJECTED'
                          AND (
                            (r.created_at IS NOT NULL AND r.created_at >= %s AND r.created_at < %s)
                            OR (r.created_at IS NULL AND r.id LIKE %s)
                          )
                        """,
                        (item_id, requester, month_start, month_end, cur_be_doc),
                    )
                    month_row = cur.fetchone()
                    current_month_total = int(month_row["month_total"] or 0) if month_row else 0
                    if current_month_total + agg_requested > eff_user_limit:
                        conn.rollback()
                        rem = max(0, eff_user_limit - current_month_total)
                        return {
                            "status": "error",
                            "code": "QUOTA_EXCEEDED",
                            "message": f"บุคลากร '{requester}' ขอเบิก '{db_item['name']}' เกินโควตาสูงสุดประจำเดือนต่อท่าน (จำกัด {eff_user_limit} {unit_p}/ท่าน/เดือน, ในเดือนนี้ท่านเบิกไปแล้ว {current_month_total} {unit_p}, คงเหลือโควตา {rem} {unit_p})",
                            "details": {
                                "itemId": item_id,
                                "requester": requester,
                                "monthlyLimit": eff_user_limit,
                                "currentMonthTotal": current_month_total,
                                "remainingQuota": rem,
                                "requested": agg_requested,
                            },
                        }

                if eff_dept_limit is not None and eff_dept_limit > 0:
                    cur.execute(
                        """
                        SELECT COALESCE(SUM(ri.total_pieces), 0) AS month_total
                        FROM requisitions r
                        JOIN requisition_items ri ON r.id = ri.requisition_id
                        WHERE ri.item_id = %s
                          AND r.dept = %s
                          AND r.status != 'REJECTED'
                          AND (
                            (r.created_at IS NOT NULL AND r.created_at >= %s AND r.created_at < %s)
                            OR (r.created_at IS NULL AND r.id LIKE %s)
                          )
                        """,
                        (item_id, dept, month_start, month_end, cur_be_doc),
                    )
                    dept_row = cur.fetchone()
                    dept_month_total = int(dept_row["month_total"] or 0) if dept_row else 0
                    if dept_month_total + agg_requested > eff_dept_limit:
                        conn.rollback()
                        dept_rem = max(0, eff_dept_limit - dept_month_total)
                        return {
                            "status": "error",
                            "code": "DEPT_QUOTA_EXCEEDED",
                            "message": f"กลุ่มงาน '{dept}' ขอเบิก '{db_item['name']}' เกินโควตาสูงสุดประจำเดือนของกลุ่มงาน (จำกัด {eff_dept_limit} {unit_p}/กลุ่มงาน/เดือน, ในเดือนนี้กลุ่มงานเบิกไปแล้ว {dept_month_total} {unit_p}, คงเหลือโควตา {dept_rem} {unit_p})",
                            "details": {
                                "itemId": item_id,
                                "dept": dept,
                                "monthlyLimit": eff_dept_limit,
                                "currentMonthTotal": dept_month_total,
                                "remainingQuota": dept_rem,
                                "requested": agg_requested,
                            },
                        }

            inserted_req = False
            for _attempt in range(5):
                try:
                    cur.execute("SAVEPOINT sp_req_insert")
                    cur.execute(
                        """
                        INSERT INTO requisitions (id, date, requester, dept, phone, purpose, status, signature, reject_reason, created_at, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, 'PENDING', NULL, '', %s, %s)
                        """,
                        (doc_no, thai_date, requester, dept, phone, purpose, cur_now, cur_now),
                    )
                    cur.execute("RELEASE SAVEPOINT sp_req_insert")
                    inserted_req = True
                    break
                except Exception as ins_err:
                    err_txt = str(ins_err).lower()
                    if "unique" in err_txt or "duplicate" in err_txt:
                        try:
                            cur.execute("ROLLBACK TO SAVEPOINT sp_req_insert")
                        except Exception:
                            pass
                        doc_no = generate_doc_no()
                        continue
                    raise
            if not inserted_req:
                conn.rollback()
                return {"status": "error", "message": "ไม่สามารถสร้างเลขที่เอกสารคำขอที่ไม่ซ้ำได้ กรุณาลองใหม่อีกครั้ง"}

            for p_item in parsed_items:
                db_item = db_items_map[p_item["itemId"]]
                # Always initialize approved_pieces to total_pieces server-side (ignore client-spoofed approvedPieces)
                approved_pieces = p_item["totalPieces"]
                ratio_snap = max(1, int(db_item.get("pieces_per_box") or p_item["piecesPerBoxSnapshot"] or 1))
                cur.execute(
                    """
                    INSERT INTO requisition_items
                      (requisition_id, item_id, name, qty_boxes, qty_pieces, total_pieces, unit_box, unit_piece, approved_pieces, pieces_per_box_snapshot)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        doc_no,
                        p_item["itemId"],
                        p_item["name"] or db_item.get("name", ""),
                        p_item["qtyBoxes"],
                        p_item["qtyPieces"],
                        p_item["totalPieces"],
                        p_item["unitBox"],
                        p_item["unitPiece"],
                        approved_pieces,
                        ratio_snap,
                    ),
                )

        conn.commit()
        return {
            "status": "success",
            "message": "สร้างคำขอเบิกพัสดุในฐานข้อมูลสำเร็จ",
            "docNo": doc_no,
            "createdAt": bangkok_now().isoformat(),
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_verify_requisition(payload):
    doc_no = str(payload.get("docNo") or payload.get("id") or "").strip()
    verified_by = str(payload.get("verifiedBy") or payload.get("verified_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()
    caller_role = str(payload.get("caller_role") or payload.get("role") or "").strip().upper()
    if caller_role == "HEAD":
        return {
            "status": "error",
            "code": "FORBIDDEN_ROLE",
            "message": "สิทธิ์หัวหน้าหน่วยงาน (HEAD) ไม่สามารถทำการคัดกรองขั้นต้นได้ (เฉพาะเจ้าหน้าที่พัสดุ STAFF หรือ ADMIN)",
        }

    approved_overrides = {
        int(i["itemId"]): int(i["approvedPieces"])
        for i in payload.get("items", [])
        if "itemId" in i and "approvedPieces" in i
    }

    if not doc_no:
        return {"status": "error", "message": "กรุณาระบุเลขที่เอกสารคำขอ (docNo)"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM requisitions WHERE id = %s FOR UPDATE", (doc_no,))
            req = cur.fetchone()
            if not req:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบเอกสารคำขอเลขที่ {doc_no}"}

            current_status = req.get("status", "")
            if current_status != "PENDING":
                conn.rollback()
                return {
                    "status": "error",
                    "code": "INVALID_STATE",
                    "message": f"ไม่สามารถคัดกรองได้เนื่องจากคำขอเลขที่ {doc_no} อยู่ในสถานะ {current_status} (ต้องอยู่ในสถานะ PENDING)",
                }

            cur.execute("SELECT * FROM requisition_items WHERE requisition_id = %s ORDER BY item_id ASC, id ASC FOR UPDATE", (doc_no,))
            req_items = cur.fetchall()

            for ri in req_items:
                item_id = int(ri["item_id"])
                approved_qty = approved_overrides.get(item_id, int(ri["approved_pieces"] if ri["approved_pieces"] is not None else ri["total_pieces"]))
                if approved_qty < 0:
                    conn.rollback()
                    return {"status": "error", "message": "จำนวนพัสดุที่เสนออนุมัติต้องไม่น้อยกว่า 0"}

                cur.execute(
                    "UPDATE requisition_items SET approved_pieces = %s WHERE id = %s",
                    (approved_qty, ri["id"]),
                )

            now = bangkok_now()
            verified_date = str(payload.get("verified_date") or payload.get("verifiedDate") or format_thai_datetime(now)).strip()

            cur.execute(
                """
                UPDATE requisitions 
                SET status = 'VERIFIED', verified_by = %s, verified_at = %s, verified_date = %s
                WHERE id = %s
                """,
                (verified_by, now, verified_date, doc_no),
            )

        conn.commit()
        return {
            "status": "success",
            "docNo": doc_no,
            "statusNow": "VERIFIED",
            "verified_by": verified_by,
            "verified_at": str(now),
            "verified_date": verified_date,
            "message": "ผ่านการคัดกรองเบื้องต้นและส่งต่อให้หัวหน้าอนุมัติเรียบร้อยแล้ว",
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_approve_requisition(payload):
    caller_role = str(payload.get("caller_role") or payload.get("role") or "").strip().upper()
    if caller_role == "STAFF":
        return {
            "status": "error",
            "code": "FORBIDDEN_ROLE",
            "message": "สิทธิ์เจ้าหน้าที่พัสดุ (STAFF) ไม่สามารถกดอนุมัติคำขอขั้นสุดท้ายได้ กรุณาส่งต่อให้หัวหน้าหน่วยงาน (HEAD) เป็นผู้อนุมัติ",
        }

    for i in payload.get("items", []):
        try:
            if "approvedPieces" in i and int(i["approvedPieces"]) < 0:
                return {"status": "error", "message": "จำนวนพัสดุที่อนุมัติต้องไม่น้อยกว่า 0"}
        except (ValueError, TypeError):
            return {"status": "error", "message": "จำนวนพัสดุที่อนุมัติต้องเป็นตัวเลขที่ถูกต้อง"}

    doc_no = str(payload.get("docNo") or payload.get("id") or "").strip()
    approved_by = str(payload.get("approvedBy") or payload.get("approved_by") or "หัวหน้าฝ่าย/ผู้อำนวยการ สวท.").strip()
    approved_overrides = {
        int(i["itemId"]): int(i["approvedPieces"])
        for i in payload.get("items", [])
        if "itemId" in i and "approvedPieces" in i
    }

    if not doc_no:
        return {"status": "error", "message": "กรุณาระบุเลขที่เอกสารคำขอ (docNo)"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM requisitions WHERE id = %s FOR UPDATE", (doc_no,))
            req = cur.fetchone()
            if not req:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบเอกสารคำขอเลขที่ {doc_no}"}

            current_status = req.get("status", "")
            # Accepts both VERIFIED (2-tier workflow) and PENDING (direct approval backward compatibility)
            if current_status not in ("VERIFIED", "PENDING"):
                conn.rollback()
                return {
                    "status": "error",
                    "code": "INVALID_STATE",
                    "message": f"ไม่สามารถอนุมัติได้เนื่องจากคำขอเลขที่ {doc_no} อยู่ในสถานะ {current_status}",
                }

            cur.execute("SELECT * FROM requisition_items WHERE requisition_id = %s ORDER BY item_id ASC, id ASC FOR UPDATE", (doc_no,))
            req_items = cur.fetchall()

            for ri in req_items:
                item_id = int(ri["item_id"])
                approved_qty = approved_overrides.get(item_id, int(ri["approved_pieces"] if ri["approved_pieces"] is not None else ri["total_pieces"]))

                cur.execute("SELECT * FROM inventory_items WHERE id = %s FOR UPDATE", (item_id,))
                inv = cur.fetchone()
                if not inv:
                    continue

                if approved_qty < 0:
                    conn.rollback()
                    return {"status": "error", "message": "จำนวนพัสดุที่อนุมัติต้องไม่น้อยกว่า 0"}

                avail = max(0, int(inv["on_hand_pieces"]) - int(inv["reserved_pieces"]))
                if approved_qty > avail:
                    conn.rollback()
                    return {
                        "status": "error",
                        "code": "INSUFFICIENT_STOCK",
                        "message": f"สต๊อกพร้อมเบิกของ {inv['name']} ไม่เพียงพอ (เหลือ {avail})",
                    }

                cur.execute(
                    "UPDATE inventory_items SET reserved_pieces = reserved_pieces + %s WHERE id = %s",
                    (approved_qty, item_id),
                )
                cur.execute(
                    "UPDATE requisition_items SET approved_pieces = %s WHERE id = %s",
                    (approved_qty, ri["id"]),
                )

            now = bangkok_now()
            approved_date = str(payload.get("approved_date") or payload.get("approvedDate") or format_thai_datetime(now)).strip()

            cur.execute(
                """
                UPDATE requisitions 
                SET status = 'APPROVED', approved_by = %s, approved_at = %s, approved_date = %s
                WHERE id = %s
                """,
                (approved_by, now, approved_date, doc_no),
            )

        conn.commit()
        return {
            "status": "success",
            "docNo": doc_no,
            "statusNow": "APPROVED",
            "approved_by": approved_by,
            "approved_at": str(now),
            "approved_date": approved_date,
            "message": "อนุมัติคำขอขั้นสุดท้ายและล็อกยอดพัสดุสำเร็จ",
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_complete_requisition(payload):
    doc_no = str(payload.get("docNo") or payload.get("id") or "").strip()
    signature = str(payload.get("signature") or "").strip()
    recorded_by = str(payload.get("recordedBy") or payload.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()

    if not doc_no:
        return {"status": "error", "message": "กรุณาระบุเลขที่เอกสารคำขอ (docNo)"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM requisitions WHERE id = %s FOR UPDATE", (doc_no,))
            req = cur.fetchone()
            if not req:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบเอกสารคำขอเลขที่ {doc_no}"}

            current_status = req.get("status", "")
            if current_status == "COMPLETED":
                conn.rollback()
                return {
                    "status": "error",
                    "code": "ALREADY_COMPLETED",
                    "message": f"คำขอเลขที่ {doc_no} ได้รับการบันทึกจ่ายพัสดุเรียบร้อยแล้ว (ไม่สามารถตัดสต๊อกซ้ำได้)",
                }
            if current_status != "APPROVED":
                conn.rollback()
                return {
                    "status": "error",
                    "code": "NOT_APPROVED",
                    "message": f"คำขอเลขที่ {doc_no} ต้องได้รับการอนุมัติ (APPROVED) ก่อนดำเนินการจ่ายพัสดุ (สถานะปัจจุบัน: {current_status})",
                }

            cur.execute("SELECT * FROM requisition_items WHERE requisition_id = %s ORDER BY item_id ASC, id ASC FOR UPDATE", (doc_no,))
            req_items = cur.fetchall()

            now = bangkok_now()
            for ri in req_items:
                item_id = int(ri["item_id"])
                approved_qty = int(ri["approved_pieces"]) if ri["approved_pieces"] is not None else int(ri["total_pieces"] or 0)

                cur.execute("SELECT * FROM inventory_items WHERE id = %s FOR UPDATE", (item_id,))
                inv = cur.fetchone()
                if not inv:
                    continue

                new_on_hand = max(0, int(inv["on_hand_pieces"]) - approved_qty)
                new_reserved = max(0, int(inv["reserved_pieces"]) - approved_qty)

                cur.execute(
                    "UPDATE inventory_items SET on_hand_pieces = %s, reserved_pieces = %s WHERE id = %s",
                    (new_on_hand, new_reserved, item_id),
                )
                cur.execute(
                    """
                    INSERT INTO stock_transactions (item_id, transaction_type, change_pieces, balance_after, reference_type, reference_id, reason, recorded_by, created_at)
                    VALUES (%s, 'OUT', %s, %s, 'REQUISITION', %s, %s, %s, %s)
                    """,
                    (item_id, -approved_qty, new_on_hand, doc_no, f"จ่ายพัสดุตามใบเบิก {doc_no}", recorded_by, now),
                )

            completed_date = str(payload.get("completed_date") or payload.get("completedDate") or format_thai_datetime(now)).strip()

            cur.execute(
                "UPDATE requisitions SET status = 'COMPLETED', signature = %s, completed_at = %s, completed_date = %s WHERE id = %s",
                (signature, now, completed_date, doc_no),
            )

        conn.commit()
        return {
            "status": "success",
            "docNo": doc_no,
            "statusNow": "COMPLETED",
            "completed_at": str(now),
            "completed_date": completed_date,
            "completedDate": completed_date,
            "message": "บันทึกจ่ายพัสดุสำเร็จและตัดยอดคงคลังจริงเรียบร้อยแล้ว",
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_reject_requisition(payload):
    doc_no = str(payload.get("docNo") or payload.get("id") or "").strip()
    reason = str(payload.get("reason") or "").strip()

    if not doc_no:
        return {"status": "error", "message": "กรุณาระบุเลขที่เอกสารคำขอ (docNo)"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM requisitions WHERE id = %s FOR UPDATE", (doc_no,))
            req = cur.fetchone()
            if not req:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบเอกสารคำขอเลขที่ {doc_no}"}

            current_status = req.get("status", "")
            if current_status == "COMPLETED":
                conn.rollback()
                return {
                    "status": "error",
                    "code": "ALREADY_COMPLETED",
                    "message": f"ไม่สามารถปฏิเสธคำขอเลขที่ {doc_no} ได้ เนื่องจากได้รับการจ่ายพัสดุเรียบร้อยแล้ว",
                }
            if current_status == "REJECTED":
                conn.rollback()
                return {
                    "status": "error",
                    "code": "ALREADY_REJECTED",
                    "message": f"คำขอเลขที่ {doc_no} ถูกปฏิเสธไปแล้ว",
                }

            if current_status == "APPROVED":
                cur.execute("SELECT * FROM requisition_items WHERE requisition_id = %s ORDER BY item_id ASC, id ASC FOR UPDATE", (doc_no,))
                req_items = cur.fetchall()
                for ri in req_items:
                    item_id = int(ri["item_id"])
                    approved_qty = int(ri["approved_pieces"]) if ri["approved_pieces"] is not None else int(ri["total_pieces"] or 0)
                    cur.execute("SELECT * FROM inventory_items WHERE id = %s FOR UPDATE", (item_id,))
                    inv = cur.fetchone()
                    if inv:
                        new_reserved = max(0, int(inv["reserved_pieces"]) - approved_qty)
                        cur.execute(
                            "UPDATE inventory_items SET reserved_pieces = %s WHERE id = %s",
                            (new_reserved, item_id),
                        )

            now = bangkok_now()
            rejected_date = str(payload.get("rejected_date") or payload.get("rejectedDate") or format_thai_datetime(now)).strip()

            cur.execute(
                "UPDATE requisitions SET status = 'REJECTED', reject_reason = %s, rejected_at = %s, rejected_date = %s WHERE id = %s",
                (reason, now, rejected_date, doc_no),
            )

        conn.commit()
        return {
            "status": "success",
            "docNo": doc_no,
            "statusNow": "REJECTED",
            "rejected_at": str(now),
            "rejected_date": rejected_date,
            "rejectedDate": rejected_date,
            "message": "ปฏิเสธคำขอและคืนยอดพัสดุเรียบร้อยแล้ว",
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_restock_item(payload):
    item_id = int(payload.get("itemId") or 0)
    qty = int(payload.get("quantityPieces") or payload.get("quantity") or payload.get("qty") or 0)
    note = str(payload.get("note") or "รับพัสดุเข้าคลัง").strip()
    recorded_by = str(payload.get("recordedBy") or payload.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()

    try:
        raw_unit_price = payload.get("unitPrice", payload.get("unit_price", 0))
        raw_total_cost = payload.get("totalCost", payload.get("total_cost", 0))
        unit_price = float(raw_unit_price if raw_unit_price not in (None, "") else 0)
        total_cost = float(raw_total_cost if raw_total_cost not in (None, "") else 0)
    except (TypeError, ValueError):
        return {"status": "error", "message": "กรุณาระบุราคาหรือยอดเงินซื้อเข้าเป็นตัวเลขที่ถูกต้อง"}

    if unit_price < 0 or total_cost < 0:
        return {"status": "error", "message": "ราคาต่อหน่วยและยอดเงินรวมต้องไม่ติดลบ"}

    if total_cost > 0 and unit_price <= 0 and qty > 0:
        unit_price = round(total_cost / qty, 2)
    elif unit_price > 0 and total_cost <= 0 and qty > 0:
        total_cost = round(unit_price * qty, 2)
    else:
        unit_price = round(unit_price, 2)
        total_cost = round(total_cost, 2)

    if not item_id or qty <= 0:
        return {"status": "error", "message": "กรุณาระบุรหัสพัสดุ (itemId) และจำนวนที่รับเข้ามากกว่า 0"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM inventory_items WHERE id = %s FOR UPDATE", (item_id,))
            inv = cur.fetchone()
            if not inv:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบพัสดุ ID {item_id}"}

            new_on_hand = int(inv["on_hand_pieces"] or 0) + qty
            now = bangkok_now()
            if unit_price > 0:
                cur.execute(
                    "UPDATE inventory_items SET on_hand_pieces = %s, last_restocked_at = %s, last_unit_price = %s WHERE id = %s",
                    (new_on_hand, now, unit_price, item_id),
                )
            else:
                cur.execute(
                    "UPDATE inventory_items SET on_hand_pieces = %s, last_restocked_at = %s WHERE id = %s",
                    (new_on_hand, now, item_id),
                )
            cur.execute(
                """
                INSERT INTO stock_transactions (item_id, transaction_type, change_pieces, balance_after, unit_price, total_cost, reference_type, reference_id, reason, recorded_by, created_at)
                VALUES (%s, 'IN', %s, %s, %s, %s, 'STOCK_IN', NULL, %s, %s, %s)
                """,
                (item_id, qty, new_on_hand, unit_price, total_cost, note, recorded_by, now),
            )

        conn.commit()
        return {
            "status": "success",
            "message": "รับพัสดุเข้าคลังสำเร็จ",
            "itemId": item_id,
            "on_hand_pieces": new_on_hand,
            "unit_price": unit_price,
            "total_cost": total_cost,
            "last_restocked_at": str(now),
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_adjust_stock(payload):
    item_id = int(payload.get("itemId") or 0)
    new_qty = payload.get("newQty") if "newQty" in payload else payload.get("on_hand_pieces")
    reason = str(payload.get("reason") or "ตรวจนับสต๊อกประจำงวดบัญชี").strip()
    recorded_by = str(payload.get("recordedBy") or payload.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()

    if not item_id or new_qty is None or int(new_qty) < 0:
        return {"status": "error", "message": "กรุณาระบุรหัสพัสดุ (itemId) และยอดคงคลังจริงตั้งแต่ 0 ขึ้นไป"}

    new_qty = int(new_qty)
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT * FROM inventory_items WHERE id = %s FOR UPDATE", (item_id,))
            inv = cur.fetchone()
            if not inv:
                conn.rollback()
                return {"status": "error", "message": f"ไม่พบพัสดุ ID {item_id}"}

            old_qty = int(inv["on_hand_pieces"] or 0)
            diff = new_qty - old_qty

            cur.execute(
                "UPDATE inventory_items SET on_hand_pieces = %s WHERE id = %s",
                (new_qty, item_id),
            )
            cur.execute(
                """
                INSERT INTO stock_transactions (item_id, transaction_type, change_pieces, balance_after, reference_type, reference_id, reason, recorded_by, created_at)
                VALUES (%s, 'ADJUST', %s, %s, 'ADJUSTMENT', NULL, %s, %s, %s)
                """,
                (item_id, diff, new_qty, reason, recorded_by, bangkok_now()),
            )

        conn.commit()
        return {
            "status": "success",
            "message": "ปรับยอดสต๊อกจริงในฐานข้อมูลสำเร็จ",
            "itemId": item_id,
            "on_hand_pieces": new_qty,
            "reason": reason,
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_save_user(payload):
    user_id = payload.get("id")
    name = str(payload.get("name", "")).strip()
    position = str(payload.get("position", "")).strip()
    dept = str(payload.get("dept", "")).strip()
    phone = str(payload.get("phone", "")).strip()
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()
    caller_role = str(payload.get("caller_role") or "").strip().upper()
    role = str(payload.get("role", "REQUESTER")).strip().upper()
    if role not in ("REQUESTER", "STAFF", "HEAD", "ADMIN"):
        role = "REQUESTER"

    if caller_role and caller_role != "ADMIN" and role in ("STAFF", "HEAD", "ADMIN"):
        return {
            "status": "error",
            "code": "FORBIDDEN_ROLE",
            "message": "เฉพาะผู้ดูแลระบบ (ADMIN) เท่านั้นที่สามารถกำหนดสิทธิ์เจ้าหน้าที่/หัวหน้า/ผู้ดูแลระบบได้",
        }

    if not name or not dept:
        return {"status": "error", "message": "กรุณาระบุชื่อ-นามสกุล และกลุ่มงาน/หน่วยงาน"}

    if not username:
        clean_name = name.replace("นางสาว", "").replace("นาย", "").replace("นาง", "").replace("ดร.", "").strip()
        parts = clean_name.split()
        username = parts[0].lower() if parts else f"user_{random.randint(100, 999)}"

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if user_id:
                cur.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, int(user_id)))
            else:
                cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            if cur.fetchone():
                return {"status": "error", "message": f'ชื่อผู้ใช้งาน "{username}" มีผู้ใช้งานแล้ว กรุณาระบุชื่อผู้ใช้อื่น'}

            cur.execute("SELECT id FROM departments WHERE full_label = %s OR name = %s LIMIT 1", (dept, dept))
            if not cur.fetchone():
                cat = "สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)"
                cur.execute(
                    "INSERT INTO departments (category, name, parent_name, full_label, is_active) VALUES (%s, %s, %s, %s, 1)",
                    (cat, dept, cat, dept),
                )
            raw_pass = str(password or "").strip()
            default_user_pass = CONFIG.get("DEFAULT_USER_PASSWORD", "sdu1234")
            if user_id:
                cur.execute("SELECT id, name, password, role FROM users WHERE id = %s", (int(user_id),))
                existing_row = cur.fetchone()
                if existing_row:
                    existing_role = str(existing_row.get("role") or "REQUESTER").strip().upper()
                    if caller_role and caller_role != "ADMIN" and existing_role in ("STAFF", "HEAD", "ADMIN"):
                        conn.rollback()
                        return {
                            "status": "error",
                            "code": "FORBIDDEN_ROLE",
                            "message": "เฉพาะผู้ดูแลระบบ (ADMIN) เท่านั้นที่สามารถแก้ไขบัญชีเจ้าหน้าที่/หัวหน้า/ผู้ดูแลระบบได้",
                        }
                    old_user_name = existing_row.get("name") or ""
                    final_pass = hash_password(raw_pass) if raw_pass else (existing_row.get("password") or hash_password(default_user_pass))
                    final_role = role if "role" in payload else (existing_row.get("role") or "REQUESTER")
                    cur.execute(
                        "UPDATE users SET name = %s, username = %s, password = %s, role = %s, position = %s, dept = %s, phone = %s, is_active = 1 WHERE id = %s",
                        (name, username, final_pass, final_role, position, dept, phone, int(user_id)),
                    )
                    if old_user_name and old_user_name != name:
                        cur.execute(
                            "UPDATE quota_rules SET target_key = %s WHERE target_type = 'USER' AND target_key = %s",
                            (name, old_user_name),
                        )
                        cur.execute(
                            "UPDATE requisitions SET requester = %s WHERE requester = %s",
                            (name, old_user_name),
                        )
                else:
                    final_pass = hash_password(raw_pass) if raw_pass else hash_password(default_user_pass)
                    cur.execute(
                        "INSERT INTO users (id, name, username, password, role, position, dept, phone, is_active) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)",
                        (int(user_id), name, username, final_pass, role, position, dept, phone),
                    )
                    if IS_POSTGRES:
                        cur.execute("SELECT setval(pg_get_serial_sequence('users', 'id'), COALESCE(MAX(id), 1)) FROM users;")
            else:
                final_pass = hash_password(raw_pass) if raw_pass else hash_password(default_user_pass)
                if IS_POSTGRES:
                    cur.execute(
                        "INSERT INTO users (name, username, password, role, position, dept, phone, is_active) VALUES (%s, %s, %s, %s, %s, %s, %s, 1) RETURNING id",
                        (name, username, final_pass, role, position, dept, phone),
                    )
                    row = cur.fetchone()
                    user_id = row["id"] if row else None
                else:
                    cur.execute(
                        "INSERT INTO users (name, username, password, role, position, dept, phone, is_active) VALUES (%s, %s, %s, %s, %s, %s, %s, 1)",
                        (name, username, final_pass, role, position, dept, phone),
                    )
                    user_id = cur.lastrowid
        conn.commit()
        return {
            "status": "success",
            "message": "บันทึกข้อมูลบุคลากรสำเร็จ",
            "id": int(user_id) if user_id else 0,
            "data": {
                "id": int(user_id) if user_id else 0,
                "name": name,
                "username": username,
                "role": role,
                "position": position,
                "dept": dept,
                "phone": phone
            }
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_login_requester(payload):
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()
    if not username or not password:
        return {"status": "error", "message": "กรุณากรอกชื่อผู้ใช้งานและรหัสผ่าน"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute(
                "SELECT id, name, username, password, role, position, dept, phone FROM users WHERE (LOWER(username) = LOWER(%s) OR name = %s) AND is_active = 1 LIMIT 1",
                (username, username),
            )
            row = cur.fetchone()
            if not row:
                return {
                    "status": "error",
                    "message": f'ไม่พบบัญชีผู้ใช้งาน "{username}" ในระบบ กรุณาติดต่อเจ้าหน้าที่พัสดุเพื่อสร้างบัญชี'
                }
            stored_pass = str(row.get("password") or "").strip()
            if stored_pass:
                is_valid = verify_password(stored_pass, password)
            else:
                default_user_pass = CONFIG.get("DEFAULT_USER_PASSWORD", "sdu1234")
                is_valid = hmac.compare_digest(password.encode("utf-8"), str(default_user_pass).encode("utf-8"))
            if not is_valid:
                return {
                    "status": "error",
                    "message": "รหัสผ่านไม่ถูกต้อง กรุณาตรวจสอบหรือติดต่อเจ้าหน้าที่พัสดุ"
                }

            uname_final = row.get("username") or username
            db_role = str(row.get("role") or "").strip().upper()
            if db_role not in ("REQUESTER", "STAFF", "HEAD", "ADMIN"):
                db_role = "HEAD" if uname_final.lower() == "jittraporn_cha" else ("STAFF" if uname_final.lower() == "chuthathip_pan" else "REQUESTER")

            req_token = generate_requester_token(uname_final, row["name"])
            resp = {
                "status": "success",
                "message": "เข้าสู่ระบบสำเร็จ",
                "token": req_token,
                "user": {
                    "id": int(row["id"]),
                    "name": row["name"],
                    "username": uname_final,
                    "role": db_role,
                    "position": row.get("position") or "",
                    "dept": row.get("dept") or "",
                    "phone": row.get("phone") or "",
                }
            }
            if db_role in ("STAFF", "HEAD", "ADMIN"):
                resp["staff_token"] = generate_staff_token(uname_final)
                resp["staff_role"] = db_role
            return resp
    finally:
        conn.close()


def handle_delete_user(payload):
    user_id = int(payload.get("id") or 0)
    if not user_id:
        return {"status": "error", "message": "ไม่พบรหัสบุคลากร"}
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("UPDATE users SET is_active = 0 WHERE id = %s", (user_id,))
        conn.commit()
        return {"status": "success", "message": "ลบรายชื่อบุคลากรสำเร็จ", "id": user_id}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_add_department(payload):
    name = str(payload.get("name", "")).strip()
    cat = str(payload.get("category") or "สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)").strip()
    if not name:
        return {"status": "error", "message": "กรุณาระบุชื่อกลุ่มงาน/หน่วยงาน"}
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("SELECT id, is_active FROM departments WHERE full_label = %s OR name = %s LIMIT 1", (name, name))
            existing = cur.fetchone()
            if existing:
                if existing.get("is_active") == 0:
                    cur.execute(
                        "UPDATE departments SET is_active = 1, category = %s, full_label = %s WHERE id = %s",
                        (cat, name, existing["id"])
                    )
                    conn.commit()
                    return {"status": "success", "message": f"เปิดใช้งานกลุ่มงาน/หน่วยงาน '{name}' สำเร็จ", "id": existing["id"], "name": name}
                return {"status": "error", "code": "DUPLICATE_DEPT", "message": f"มีกลุ่มงาน/หน่วยงานชื่อ '{name}' อยู่แล้ว"}

            if IS_POSTGRES:
                cur.execute(
                    "INSERT INTO departments (category, name, parent_name, full_label, is_active) VALUES (%s, %s, %s, %s, 1) RETURNING id",
                    (cat, name, cat, name),
                )
                inserted = cur.fetchone()
                dept_id = inserted["id"] if inserted else None
            else:
                cur.execute(
                    "INSERT INTO departments (category, name, parent_name, full_label, is_active) VALUES (%s, %s, %s, %s, 1)",
                    (cat, name, cat, name),
                )
                dept_id = cur.lastrowid
        conn.commit()
        return {"status": "success", "message": "เพิ่มกลุ่มงาน/หน่วยงานสำเร็จ", "id": dept_id, "name": name}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_update_department(payload):
    dept_id = payload.get("id")
    old_name = str(payload.get("old_name", "")).strip()
    new_name = str(payload.get("name", "")).strip()
    category = str(payload.get("category") or "สำนักส่งเสริมวิชาการและงานทะเบียน (สวท.)").strip()

    if not new_name:
        return {"status": "error", "message": "กรุณาระบุชื่อกลุ่มงาน/หน่วยงาน"}
    if not dept_id and not old_name:
        return {"status": "error", "message": "กรุณาระบุ ID หรือชื่อเดิมของกลุ่มงาน"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if dept_id:
                cur.execute("SELECT * FROM departments WHERE id = %s AND is_active = 1", (int(dept_id),))
            elif old_name:
                cur.execute("SELECT * FROM departments WHERE (name = %s OR full_label = %s) AND is_active = 1 LIMIT 1", (old_name, old_name))
            else:
                return {"status": "error", "message": "กรุณาระบุ ID หรือชื่อหน่วยงานเดิมที่ต้องการแก้ไข"}

            dept = cur.fetchone()
            if not dept:
                return {"status": "error", "message": "ไม่พบกลุ่มงาน/หน่วยงานที่ต้องการแก้ไข"}

            target_id = dept["id"]
            current_name = dept["name"]

            cur.execute(
                "SELECT id FROM departments WHERE (name = %s OR full_label = %s) AND id != %s AND is_active = 1 LIMIT 1",
                (new_name, new_name, target_id)
            )
            if cur.fetchone():
                return {"status": "error", "code": "DUPLICATE_DEPT", "message": f"มีกลุ่มงาน/หน่วยงานชื่อ '{new_name}' อยู่แล้ว"}

            cur.execute(
                "UPDATE departments SET name = %s, full_label = %s, category = %s WHERE id = %s",
                (new_name, new_name, category, target_id)
            )

            cur.execute(
                "UPDATE users SET dept = %s, updated_at = CURRENT_TIMESTAMP WHERE dept = %s OR dept = %s",
                (new_name, current_name, dept.get("full_label", current_name))
            )
            cur.execute(
                "UPDATE quota_rules SET target_key = %s WHERE target_type = 'DEPT' AND (target_key = %s OR target_key = %s)",
                (new_name, current_name, dept.get("full_label", current_name))
            )
            cur.execute(
                "UPDATE requisitions SET dept = %s WHERE dept = %s OR dept = %s",
                (new_name, current_name, dept.get("full_label", current_name))
            )

        conn.commit()
        return {
            "status": "success",
            "message": f"แก้ไขชื่อกลุ่มงาน/หน่วยงานเป็น '{new_name}' สำเร็จ",
            "id": target_id,
            "name": new_name,
            "old_name": current_name
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_delete_department(payload):
    dept_id = payload.get("id")
    name = str(payload.get("name", "")).strip()

    if not dept_id and not name:
        return {"status": "error", "message": "กรุณาระบุ ID หรือชื่อหน่วยงานที่ต้องการลบ"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if dept_id:
                cur.execute("SELECT * FROM departments WHERE id = %s AND is_active = 1", (int(dept_id),))
            else:
                cur.execute("SELECT * FROM departments WHERE (name = %s OR full_label = %s) AND is_active = 1 LIMIT 1", (name, name))

            dept = cur.fetchone()
            if not dept:
                return {"status": "error", "message": "ไม่พบกลุ่มงาน/หน่วยงานที่ต้องการลบ"}

            target_id = dept["id"]
            target_name = dept["name"]

            cur.execute(
                "SELECT COUNT(*) AS active_users FROM users WHERE (dept = %s OR dept = %s) AND is_active = 1",
                (target_name, dept.get("full_label", target_name))
            )
            user_count = int(cur.fetchone()["active_users"])
            if user_count > 0:
                return {
                    "status": "error",
                    "code": "DEPT_IN_USE",
                    "message": f"ไม่สามารถลบกลุ่มงาน '{target_name}' ได้ เนื่องจากมีบุคลากรสังกัดอยู่ {user_count} ท่าน (กรุณาย้ายสังกัดหรือลบบุคลากรก่อนลบหน่วยงาน)"
                }

            cur.execute("UPDATE departments SET is_active = 0 WHERE id = %s", (target_id,))

        conn.commit()
        return {
            "status": "success",
            "message": f"ลบกลุ่มงาน/หน่วยงาน '{target_name}' เรียบร้อยแล้ว",
            "id": target_id,
            "name": target_name
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_save_item(payload):
    item_id = payload.get("id")
    name = str(payload.get("name", "")).strip()
    category = str(payload.get("category") or "เครื่องเขียนและแฟ้ม").strip()
    is_multi_unit = 1 if payload.get("is_multi_unit", True) else 0
    unit_piece_name = str(payload.get("unit_piece_name") or "ชิ้น").strip()
    unit_box_name = str(payload.get("unit_box_name") or ("กล่อง" if is_multi_unit else unit_piece_name)).strip()
    pieces_per_box = max(1, int(payload.get("pieces_per_box") or 1)) if is_multi_unit else 1
    on_hand_pieces = max(0, int(payload.get("on_hand_pieces") or 0))
    min_alert = max(0, int(payload.get("min_alert") or 0))
    monthly_limit = max(0, int(payload.get("monthly_limit") or payload.get("monthlyLimit") or 0))
    image_piece = str(payload.get("image_piece") or "assets/images/แฟ้มเสนอ เล่ม.jpeg").strip()
    raw_image_box = str(payload.get("image_box") or "").strip()
    if not raw_image_box:
        image_box = "" if image_piece.startswith("data:image/") else image_piece
    elif raw_image_box == image_piece and image_piece.startswith("data:image/"):
        image_box = ""
    else:
        image_box = raw_image_box
    recorded_by = str(payload.get("recordedBy") or payload.get("recorded_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()

    if not item_id and not name:
        return {"status": "error", "message": "กรุณาระบุชื่อรายการพัสดุ"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            is_new_insert = False
            if item_id:
                cur.execute("SELECT * FROM inventory_items WHERE id = %s", (int(item_id),))
                existing = cur.fetchone()
                if existing:
                    # Support partial updates (e.g. updating min_alert only)
                    if not name:
                        name = existing["name"]
                    if "category" not in payload:
                        category = existing["category"]
                    if "is_multi_unit" not in payload:
                        is_multi_unit = existing["is_multi_unit"]
                    if "unit_piece_name" not in payload:
                        unit_piece_name = existing["unit_piece_name"]
                    if "unit_box_name" not in payload:
                        unit_box_name = existing["unit_box_name"]
                    if "pieces_per_box" not in payload:
                        pieces_per_box = existing["pieces_per_box"]
                    if "on_hand_pieces" not in payload:
                        on_hand_pieces = existing["on_hand_pieces"]
                    if "min_alert" not in payload:
                        min_alert = existing["min_alert"]
                    if "monthly_limit" not in payload and "monthlyLimit" not in payload:
                        monthly_limit = existing.get("monthly_limit") or 0
                    existing_piece = str(existing.get("image_piece") or "")
                    existing_box = str(existing.get("image_box") or "")
                    if "image_piece" not in payload:
                        image_piece = existing_piece
                    elif (
                        existing_piece.startswith("data:image/")
                        and image_piece == "assets/images/แฟ้มเสนอ เล่ม.jpeg"
                        and existing.get("name") != "แฟ้มเสนอ"
                    ):
                        image_piece = existing_piece
                    if "image_box" not in payload:
                        image_box = existing_box
                    elif not raw_image_box:
                        if existing_box.startswith("data:image/") and existing_box != existing_piece:
                            image_box = existing_box
                        elif image_piece.startswith("data:image/"):
                            image_box = existing_box if (existing_box and existing_box != existing_piece) else ""
                    if image_box == image_piece and image_piece.startswith("data:image/"):
                        image_box = ""

                    cur.execute(
                        """
                        UPDATE inventory_items
                        SET name = %s, category = %s, is_multi_unit = %s,
                            unit_box_name = %s, unit_piece_name = %s, pieces_per_box = %s,
                            on_hand_pieces = %s, min_alert = %s, monthly_limit = %s,
                            image_piece = %s, image_box = %s, is_active = 1
                        WHERE id = %s
                        """,
                        (
                            name, category, is_multi_unit, unit_box_name, unit_piece_name,
                            pieces_per_box, on_hand_pieces, min_alert, monthly_limit,
                            image_piece, image_box, int(item_id),
                        ),
                    )
                else:
                    is_new_insert = True
                    cur.execute(
                        """
                        INSERT INTO inventory_items
                          (id, name, category, is_multi_unit, unit_box_name, unit_piece_name,
                           pieces_per_box, on_hand_pieces, reserved_pieces, min_alert, monthly_limit,
                           image_piece, image_box, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, 1)
                        """,
                        (
                            int(item_id), name, category, is_multi_unit, unit_box_name, unit_piece_name,
                            pieces_per_box, on_hand_pieces, min_alert, monthly_limit, image_piece, image_box,
                        ),
                    )
                    if IS_POSTGRES:
                        cur.execute("SELECT setval(pg_get_serial_sequence('inventory_items', 'id'), COALESCE(MAX(id), 1)) FROM inventory_items;")
            else:
                is_new_insert = True
                if IS_POSTGRES:
                    cur.execute(
                        """
                        INSERT INTO inventory_items
                          (name, category, is_multi_unit, unit_box_name, unit_piece_name,
                           pieces_per_box, on_hand_pieces, reserved_pieces, min_alert, monthly_limit,
                           image_piece, image_box, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, 1)
                        RETURNING id
                        """,
                        (
                            name, category, is_multi_unit, unit_box_name, unit_piece_name,
                            pieces_per_box, on_hand_pieces, min_alert, monthly_limit, image_piece, image_box,
                        ),
                    )
                    row = cur.fetchone()
                    item_id = row["id"] if row else None
                else:
                    cur.execute(
                        """
                        INSERT INTO inventory_items
                          (name, category, is_multi_unit, unit_box_name, unit_piece_name,
                           pieces_per_box, on_hand_pieces, reserved_pieces, min_alert, monthly_limit,
                           image_piece, image_box, is_active)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, 1)
                        """,
                        (
                            name, category, is_multi_unit, unit_box_name, unit_piece_name,
                            pieces_per_box, on_hand_pieces, min_alert, monthly_limit, image_piece, image_box,
                        ),
                    )
                    item_id = cur.lastrowid

            if is_new_insert and item_id and on_hand_pieces > 0:
                cur.execute(
                    """
                    INSERT INTO stock_transactions
                      (item_id, transaction_type, change_pieces, balance_after, unit_price, total_cost, reference_type, reference_id, reason, recorded_by)
                    VALUES (%s, 'IN', %s, %s, 0.00, 0.00, 'INITIAL_STOCK', NULL, %s, %s)
                    """,
                    (int(item_id), on_hand_pieces, on_hand_pieces, "ยอดคงคลังตั้งต้นเมื่อเพิ่มรายการพัสดุใหม่", recorded_by),
                )
        conn.commit()
        return {"status": "success", "message": "บันทึกรายการพัสดุสำเร็จ", "id": item_id}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_delete_item(payload):
    item_id = int(payload.get("id") or 0)
    if not item_id:
        return {"status": "error", "message": "ไม่พบรหัสพัสดุ"}
    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute("UPDATE inventory_items SET is_active = 0 WHERE id = %s", (item_id,))
        conn.commit()
        return {"status": "success", "message": "ลบรายการพัสดุสำเร็จ", "id": item_id}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_save_quota(payload):
    quota_id = payload.get("id")
    target_type = str(payload.get("targetType") or payload.get("target_type") or "").strip().upper()
    target_key = str(payload.get("targetKey") or payload.get("target_key") or "").strip()
    try:
        item_id = max(0, int(payload.get("itemId") if "itemId" in payload else (payload.get("item_id") or 0)))
        monthly_limit = max(0, int(payload.get("monthlyLimit") if "monthlyLimit" in payload else (payload.get("monthly_limit") or 0)))
    except (ValueError, TypeError):
        return {"status": "error", "message": "ค่าจำนวนโควตาหรือรหัสพัสดุต้องเป็นตัวเลขจำนวนเต็ม"}
    note = str(payload.get("note") or "").strip()
    updated_by = str(payload.get("updatedBy") or payload.get("updated_by") or "เจ้าหน้าที่พัสดุ สวท.").strip()

    if target_type not in ("USER", "DEPT"):
        return {"status": "error", "message": "ประเภทเป้าหมายโควตาต้องเป็น USER (บุคลากร) หรือ DEPT (กลุ่มงาน)"}
    if not target_key:
        return {"status": "error", "message": "กรุณาระบุชื่อบุคลากรหรือชื่อกลุ่มงาน/หน่วยงาน"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            cur.execute(
                "SELECT id FROM quota_rules WHERE target_type = %s AND target_key = %s AND item_id = %s LIMIT 1",
                (target_type, target_key, item_id),
            )
            conflict_row = cur.fetchone()
            target_id = None
            if quota_id:
                cur.execute("SELECT id FROM quota_rules WHERE id = %s LIMIT 1", (int(quota_id),))
                existing_by_id = cur.fetchone()
                if existing_by_id:
                    target_id = existing_by_id["id"]
            if target_id and conflict_row and int(conflict_row["id"]) != int(target_id):
                cur.execute("DELETE FROM quota_rules WHERE id = %s", (int(target_id),))
                target_id = int(conflict_row["id"])
            elif not target_id and conflict_row:
                target_id = int(conflict_row["id"])

            if target_id:
                cur.execute(
                    """
                    UPDATE quota_rules
                    SET target_type = %s, target_key = %s, item_id = %s, monthly_limit = %s,
                        note = %s, updated_by = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (target_type, target_key, item_id, monthly_limit, note, updated_by, target_id),
                )
            else:
                if IS_POSTGRES:
                    cur.execute(
                        """
                        INSERT INTO quota_rules (target_type, target_key, item_id, monthly_limit, note, updated_by)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (target_type, target_key, item_id, monthly_limit, note, updated_by),
                    )
                    ins = cur.fetchone()
                    target_id = int(ins["id"]) if ins else 0
                else:
                    cur.execute(
                        """
                        INSERT INTO quota_rules (target_type, target_key, item_id, monthly_limit, note, updated_by)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (target_type, target_key, item_id, monthly_limit, note, updated_by),
                    )
                    target_id = int(cur.lastrowid or 0)
        conn.commit()
        return {
            "status": "success",
            "message": f"บันทึกกฎโควตาสำหรับ '{target_key}' สำเร็จ",
            "id": target_id,
            "data": {
                "id": target_id,
                "targetType": target_type,
                "targetKey": target_key,
                "itemId": item_id,
                "monthlyLimit": monthly_limit,
                "note": note,
                "updatedBy": updated_by,
            },
        }
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


def handle_delete_quota(payload):
    quota_id = payload.get("id")
    target_type = str(payload.get("targetType") or payload.get("target_type") or "").strip().upper()
    target_key = str(payload.get("targetKey") or payload.get("target_key") or "").strip()
    item_id = payload.get("itemId") if "itemId" in payload else payload.get("item_id")

    if not quota_id and not (target_type and target_key):
        return {"status": "error", "message": "กรุณาระบุ ID หรือข้อมูลกฎโควตาที่ต้องการลบ"}

    conn = get_db_connection()
    try:
        with dict_cursor(conn) as cur:
            if quota_id:
                cur.execute("DELETE FROM quota_rules WHERE id = %s", (int(quota_id),))
            elif item_id is not None:
                cur.execute(
                    "DELETE FROM quota_rules WHERE target_type = %s AND target_key = %s AND item_id = %s",
                    (target_type, target_key, int(item_id)),
                )
            else:
                cur.execute(
                    "DELETE FROM quota_rules WHERE target_type = %s AND target_key = %s",
                    (target_type, target_key),
                )
        conn.commit()
        return {"status": "success", "message": "ลบกฎโควตาเรียบร้อยแล้ว", "id": quota_id}
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()


# ==============================================================================
# SECURITY HELPERS: PASSWORDS & STAFF AUTHENTICATION TOKENS
# ==============================================================================

def hash_password(password: str) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    if not password:
        password = CONFIG.get("DEFAULT_USER_PASSWORD", "sdu1234")
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600000)
    return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def verify_password(stored: str, password: str) -> bool:
    """Verify password against PBKDF2-HMAC-SHA256 hash or legacy plaintext."""
    if not stored:
        return False
    if stored.startswith("pbkdf2_sha256$"):
        parts = stored.split("$")
        if len(parts) == 3:
            try:
                salt = bytes.fromhex(parts[1])
                expected_hash = parts[2]
                dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600000)
                return hmac.compare_digest(dk.hex(), expected_hash)
            except Exception:
                return False
    return hmac.compare_digest(stored.encode("utf-8"), password.encode("utf-8"))


def generate_requester_token(username: str, name: str = "") -> str:
    """Generate HMAC-SHA256 signed session token for authenticated requesters."""
    ts = str(int(time.time()))
    secret = CONFIG.get("REQUESTER_AUTH_SECRET") or CONFIG.get("STAFF_AUTH_SECRET", "sdu_inventory_staff_secret_token_change_in_production")
    payload = f"requester:{username}:{ts}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"{username}.{ts}.{sig}"


def verify_requester_token(token: str, username: str = "") -> bool:
    """Verify HMAC-SHA256 requester token validity and expiration (30 days)."""
    if not token or not isinstance(token, str):
        return False
    parts = token.rsplit(".", 2)
    if len(parts) != 3:
        return False
    u, ts_str, sig = parts
    if username and u != username:
        return False
    try:
        ts = int(ts_str)
        if abs(time.time() - ts) > 30 * 86400:
            return False
        secret = CONFIG.get("REQUESTER_AUTH_SECRET") or CONFIG.get("STAFF_AUTH_SECRET", "sdu_inventory_staff_secret_token_change_in_production")
        payload = f"requester:{u}:{ts_str}".encode("utf-8")
        expected_sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected_sig)
    except Exception:
        return False


def extract_requester_username(token: str) -> str:
    """Extract username from HMAC-SHA256 requester token."""
    if not token or not isinstance(token, str):
        return ""
    parts = token.rsplit(".", 2)
    return parts[0] if len(parts) == 3 else ""


def generate_staff_token(username: Optional[str] = None) -> str:
    """Generate HMAC-SHA256 signed session token for staff."""
    username = username or CONFIG.get("STAFF_USERNAME", "admin_staff")
    ts = str(int(time.time()))
    secret = CONFIG.get("STAFF_AUTH_SECRET", "sdu_inventory_staff_secret_token_change_in_production")
    payload = f"staff:{username}:{ts}".encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"{username}.{ts}.{sig}"


def is_auth_bypass_enabled() -> bool:
    """Return True when AUTH_BYPASS testing mode is enabled via env or .env config."""
    raw = os.environ.get("AUTH_BYPASS")
    if raw is None:
        raw = CONFIG.get("AUTH_BYPASS", "false")
    return str(raw).strip().lower() in ("true", "1", "yes", "on")


def verify_staff_token(token: str) -> bool:
    """Verify HMAC-SHA256 staff token validity and expiration (7 days)."""
    if not token or not isinstance(token, str):
        return False
    parts = token.rsplit(".", 2)
    if len(parts) != 3:
        return False
    username, ts_str, sig = parts
    try:
        ts = int(ts_str)
        if abs(time.time() - ts) > 7 * 86400:
            return False
        secret = CONFIG.get("STAFF_AUTH_SECRET", "sdu_inventory_staff_secret_token_change_in_production")
        payload = f"staff:{username}:{ts_str}".encode("utf-8")
        expected_sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected_sig)
    except Exception:
        return False


def extract_staff_username(token: str) -> str:
    """Extract username from HMAC-SHA256 staff token."""
    if not token or not isinstance(token, str):
        return ""
    parts = token.rsplit(".", 2)
    return parts[0] if len(parts) == 3 else ""


def get_staff_role(username: str) -> str:
    """Resolve RBAC role ('STAFF', 'HEAD', or 'ADMIN') from built-in aliases or database users.role."""
    u = str(username or "").strip().lower()
    if not u:
        return "STAFF"
    head_user = str(CONFIG.get("HEAD_USERNAME", "head_approver")).strip().lower()
    staff_screener = str(CONFIG.get("STAFF_SCREENER_USERNAME", "staff")).strip().lower()
    admin_user = str(CONFIG.get("STAFF_USERNAME", "admin_staff")).strip().lower()

    if u in (admin_user, "admin_staff", "admin"):
        return "ADMIN"
    if u in (head_user, "head", "head_approver", "approver", "director"):
        return "HEAD"
    if u in (staff_screener, "staff", "warehouse_staff", "screener", "officer"):
        return "STAFF"

    try:
        conn = get_db_connection()
        try:
            with dict_cursor(conn) as cur:
                cur.execute(
                    "SELECT role FROM users WHERE LOWER(username) = %s AND is_active = 1 LIMIT 1",
                    (u,),
                )
                row = cur.fetchone()
                if row:
                    db_role = str(row.get("role") or "").strip().upper()
                    if db_role in ("ADMIN", "HEAD", "STAFF"):
                        return db_role
        finally:
            conn.close()
    except Exception:
        pass

    if u == "jittraporn_cha":
        return "HEAD"
    if u == "chuthathip_pan":
        return "STAFF"
    return "STAFF"


def get_role_label(role: str) -> str:
    r = str(role or "").strip().upper()
    if r == "ADMIN":
        return "ผู้ดูแลระบบสูงสุด (Admin)"
    if r == "HEAD":
        return "หัวหน้าหน่วยงาน (ผู้อนุมัติขั้นสุดท้าย)"
    return "เจ้าหน้าที่พัสดุ (ผู้คัดกรองและดูแลคลัง)"


def check_staff_role_permission(action: str, role: str):
    """Verify if a staff role ('STAFF', 'HEAD', 'ADMIN') is permitted to execute an API action."""
    r = str(role or "ADMIN").strip().upper()
    if r == "ADMIN":
        return True, ""
    if r == "STAFF":
        forbidden_for_staff = {"approveRequisition", "deleteUser", "deleteDepartment"}
        if action in forbidden_for_staff:
            return False, "สิทธิ์เจ้าหน้าที่พัสดุ (STAFF) ไม่สามารถกดอนุมัติคำขอขั้นสุดท้ายได้ กรุณาส่งต่อให้หัวหน้าหน่วยงาน (HEAD) อนุมัติ"
        return True, ""
    if r == "HEAD":
        allowed_for_head = {"approveRequisition", "rejectRequisition"}
        if action in allowed_for_head:
            return True, ""
        return False, "สิทธิ์หัวหน้าหน่วยงาน (HEAD) สำหรับพิจารณาอนุมัติคำขอขั้นสุดท้ายเท่านั้น ไม่สามารถคัดกรองขั้นต้นหรือปรับแก้สต๊อกได้"
    return False, "ไม่มีสิทธิ์ดำเนินการในส่วนนี้"


def handle_login_staff(payload):
    """Authenticate staff/head/admin and return HMAC signed token with RBAC role."""
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()
    requested_role = str(payload.get("requested_role") or payload.get("role") or "").strip().upper()
    if not username or not password:
        return {"status": "error", "message": "กรุณากรอกชื่อผู้ใช้งานและรหัสผ่าน"}

    staff_user = CONFIG.get("STAFF_USERNAME", "admin_staff")
    staff_pass = CONFIG.get("STAFF_PASSWORD", "sdu1234")
    head_pass = CONFIG.get("HEAD_PASSWORD") or staff_pass
    is_valid = False
    resolved_role = None
    display_name = username
    matched_user_profile = None

    u_lower = username.lower()
    pw_bytes = password.encode("utf-8")
    if u_lower in (staff_user.lower(), "admin_staff", "admin") and hmac.compare_digest(pw_bytes, str(staff_pass).encode("utf-8")):
        is_valid = True
        resolved_role = "ADMIN"
        display_name = "ผู้ดูแลระบบคลังพัสดุ (Admin)"
    elif u_lower in ("staff", "warehouse_staff", "screener") and hmac.compare_digest(pw_bytes, str(staff_pass).encode("utf-8")):
        is_valid = True
        resolved_role = "STAFF"
        display_name = "เจ้าหน้าที่พัสดุ สวท. (ผู้คัดกรอง)"
    elif u_lower in ("head", "head_approver", "approver", "director") and hmac.compare_digest(pw_bytes, str(head_pass).encode("utf-8")):
        is_valid = True
        resolved_role = "HEAD"
        display_name = "หัวหน้าสำนักงานผู้อำนวยการ สวท. (ผู้อนุมัติ)"
    else:
        try:
            conn = get_db_connection()
            with dict_cursor(conn) as cur:
                cur.execute(
                    "SELECT id, name, username, password, role, position, dept, phone FROM users WHERE (LOWER(username) = LOWER(%s) OR name = %s) AND is_active = 1 LIMIT 1",
                    (username, username)
                )
                row = cur.fetchone()
                if row and verify_password(str(row.get("password") or ""), password):
                    db_role = str(row.get("role") or "").strip().upper()
                    uname_db = str(row.get("username") or username).strip().lower()
                    if db_role in ("ADMIN", "HEAD", "STAFF"):
                        is_valid = True
                        resolved_role = db_role
                        display_name = row.get("name") or username
                        matched_user_profile = {
                            "id": int(row["id"]),
                            "name": row.get("name") or username,
                            "username": row.get("username") or username,
                            "role": db_role,
                            "position": row.get("position") or "",
                            "dept": row.get("dept") or "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
                            "phone": row.get("phone") or "",
                        }
                    elif uname_db == "jittraporn_cha":
                        is_valid = True
                        resolved_role = "HEAD"
                        display_name = row.get("name") or username
                        matched_user_profile = {
                            "id": int(row["id"]),
                            "name": row.get("name") or username,
                            "username": row.get("username") or username,
                            "role": "HEAD",
                            "position": row.get("position") or "",
                            "dept": row.get("dept") or "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
                            "phone": row.get("phone") or "",
                        }
                    else:
                        conn.close()
                        return {
                            "status": "error",
                            "code": "ROLE_MISMATCH",
                            "message": f"บัญชี '{username}' เป็นสิทธิ์ผู้ขอเบิกพัสดุ (REQUESTER) กรุณาเลือกแท็บ 'ผู้ขอเบิกพัสดุ' เพื่อเข้าสู่ระบบ",
                        }
            conn.close()
        except Exception:
            pass

    if not is_valid:
        return {"status": "error", "message": "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"}

    final_role = resolved_role or get_staff_role(username)
    if requested_role in ("STAFF", "HEAD", "ADMIN"):
        if final_role != "ADMIN" and final_role != requested_role:
            return {
                "status": "error",
                "code": "ROLE_MISMATCH",
                "message": f"บัญชี '{username}' มีสิทธิ์เป็น '{get_role_label(final_role)}' ไม่สามารถเข้าใช้งานในแท็บ '{get_role_label(requested_role)}' ได้ กรุณาเลือกแท็บให้ตรงกับบทบาทของท่าน",
            }

    active_role = requested_role if (final_role == "ADMIN" and requested_role in ("STAFF", "HEAD", "ADMIN")) else final_role
    token = generate_staff_token(username)
    requester_profile = matched_user_profile or {
        "id": 0,
        "name": display_name,
        "username": username,
        "role": final_role,
        "position": get_role_label(final_role),
        "dept": "สำนักงานผู้อำนวยการสำนักส่งเสริมวิชาการและงานทะเบียน",
        "phone": "",
    }
    req_token = generate_requester_token(requester_profile["username"], requester_profile["name"])
    return {
        "status": "success",
        "message": f"เข้าสู่ระบบสำเร็จ ({get_role_label(active_role)})",
        "token": token,
        "requester_token": req_token,
        "requester_user": requester_profile,
        "username": username,
        "name": display_name,
        "role": final_role,
        "active_role": active_role,
        "role_label": get_role_label(active_role),
    }


# ==============================================================================
# HTTP REQUEST HANDLER (Static Files + /api MySQL Endpoints)
# ==============================================================================

class SDUInventoryRequestHandler(SimpleHTTPRequestHandler):
    directory = PROJECT_ROOT

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=PROJECT_ROOT, **kwargs)

    def is_safe_static_path(self, path: str) -> bool:
        from urllib.parse import unquote
        clean_path = path.split("?", 1)[0].split("#", 1)[0]
        # Recursively unquote to prevent double percent-encoding bypasses (e.g. %252e)
        prev = ""
        while clean_path != prev:
            prev = clean_path
            clean_path = unquote(clean_path)

        parts = [p for p in clean_path.replace("\\", "/").split("/") if p]
        if any(p.startswith(".") or ".." in p for p in parts):
            return False

        forbidden_dirs = {
            "backend", "tests", "scripts", "data", ".venv", "__pycache__",
            "reports", ".agents", ".bugscope", ".git", ".github", ".pytest_cache",
            "postgres-data"
        }
        if any(p.lower() in forbidden_dirs for p in parts):
            return False

        forbidden_files = {
            "docker-compose.yml", "dockerfile", "schema_postgres.sql", "schema.sql",
            "start.bat", ".env", ".env.example",
            "agents.md", ".cursorrules", "requirements.txt", "requirements-dev.txt"
        }
        if parts and parts[-1].lower() in forbidden_files:
            return False

        # Verify resolved canonical realpath remains strictly within PROJECT_ROOT
        try:
            resolved = os.path.realpath(super().translate_path(clean_path))
            real_root = os.path.realpath(PROJECT_ROOT)
            if os.path.commonpath([resolved, real_root]) != real_root:
                return False
            rel = os.path.relpath(resolved, real_root).replace("\\", "/")
            rel_parts = [rp for rp in rel.split("/") if rp]
            if any(rp.startswith(".") for rp in rel_parts):
                return False
            if any(rp.lower() in forbidden_dirs for rp in rel_parts):
                return False
            if rel_parts and rel_parts[-1].lower() in forbidden_files:
                return False
        except Exception:
            return False

        return True

    def translate_path(self, path):
        if not self.is_safe_static_path(path):
            return os.path.join(PROJECT_ROOT, "__blocked_nonexistent_file__")
        return super().translate_path(path)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def send_cors_headers(self):
        origin = self.headers.get("Origin", "")
        allowed = [o.strip() for o in CONFIG.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
        if origin:
            parsed_origin = urlparse(origin)
            if parsed_origin.hostname in ("localhost", "127.0.0.1", "0.0.0.0") or origin in allowed:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Staff-Token, X-Staff-Role, X-Requester-Token")

    def _extract_auth_token(self, body=None, payload=None):
        auth_header = self.headers.get("Authorization", "")
        token = ""
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        if not token:
            token = self.headers.get("X-Staff-Token", "").strip()
        if not token:
            token = self.headers.get("X-Requester-Token", "").strip()
        if not token and isinstance(body, dict):
            token = str(
                body.get("staff_token")
                or body.get("requester_token")
                or body.get("token")
                or (payload.get("staff_token") if isinstance(payload, dict) else "")
                or (payload.get("requester_token") if isinstance(payload, dict) else "")
                or ""
            ).strip()
        return token

    def send_json(self, data, status_code=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, content_type, filename):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.rstrip("/") == "/api":
            params = parse_qs(parsed.query)
            action = params.get("action", [""])[0]

            STAFF_ONLY_GET_ACTIONS = {
                "getMonthlyAnalytics",
                "exportMonthlyAnalyticsExcel",
                "getItemTransactions",
            }
            AUTH_REQUIRED_GET_ACTIONS = {
                "getRequisitions",
                "getUsers",
                "getQuotas",
                "trackRequisition",
            }

            if action in STAFF_ONLY_GET_ACTIONS:
                token = self._extract_auth_token()
                if not verify_staff_token(token) and not is_auth_bypass_enabled():
                    return self.send_json({
                        "status": "error",
                        "code": "UNAUTHORIZED",
                        "message": "ต้องเข้าสู่ระบบในฐานะเจ้าหน้าที่พัสดุเพื่อเข้าถึงข้อมูลนี้",
                    }, status_code=401)
            elif action in AUTH_REQUIRED_GET_ACTIONS:
                token = self._extract_auth_token()
                if not (verify_staff_token(token) or verify_requester_token(token)) and not is_auth_bypass_enabled():
                    return self.send_json({
                        "status": "error",
                        "code": "UNAUTHORIZED",
                        "message": "กรุณาเข้าสู่ระบบก่อนเข้าถึงข้อมูลนี้",
                    }, status_code=401)

            try:
                if action == "getItems":
                    return self.send_json(handle_get_items(params))
                elif action == "getRequisitions":
                    return self.send_json(handle_get_requisitions(params))
                elif action == "trackRequisition":
                    return self.send_json(handle_track_requisition(params))
                elif action == "getDepartments":
                    return self.send_json(handle_get_departments())
                elif action == "getUsers":
                    return self.send_json(handle_get_users())
                elif action == "getQuotas":
                    return self.send_json(handle_get_quotas())
                elif action == "getMonthlyAnalytics":
                    return self.send_json(handle_get_monthly_analytics(params))
                elif action == "exportMonthlyAnalyticsExcel":
                    xlsx_bytes, filename = handle_export_monthly_analytics_excel(params)
                    return self.send_bytes(
                        xlsx_bytes,
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        filename,
                    )
                elif action == "getItemTransactions":
                    return self.send_json(handle_get_item_transactions(params))
                elif action in ("health", "ping"):
                    db_label = "PostgreSQL 17" if IS_POSTGRES else "MySQL"
                    try:
                        conn = get_db_connection()
                        conn.close()
                        db_connected = True
                    except Exception:
                        db_connected = False
                    return self.send_json({
                        "status": "success",
                        "healthy": db_connected,
                        "message": f"ระบบจัดการวัสดุสำนักงานออนไลน์ ({db_label}) REST API is operational.",
                        "version": SYSTEM_VERSION,
                        "database": db_label,
                        "db_name": CONFIG["DB_NAME"],
                        "authBypass": is_auth_bypass_enabled(),
                    })
                else:
                    db_label = "PostgreSQL 17" if IS_POSTGRES else "MySQL"
                    return self.send_json({
                        "status": "success",
                        "message": f"ระบบจัดการวัสดุสำนักงานออนไลน์ ({db_label}) REST API is operational.",
                        "version": SYSTEM_VERSION,
                        "database": db_label,
                        "db_name": CONFIG["DB_NAME"],
                        "authBypass": is_auth_bypass_enabled(),
                    })
            except Exception as err:
                print(f"[ERROR] GET /api action={action}: {err}", flush=True)
                return self.send_json({
                    "status": "error",
                    "code": "DB_CONNECTION_ERROR",
                    "message": "ไม่สามารถเชื่อมต่อฐานข้อมูลได้ในขณะนี้ ระบบสลับใช้โหมด Offline (localStorage) อัตโนมัติ",
                }, status_code=503)

        if not self.is_safe_static_path(self.path):
            self.send_error(404, "File not found")
            return

        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.rstrip("/") != "/api":
            return self.send_json({"status": "error", "message": "Not Found"}, status_code=404)

        MAX_BODY_SIZE = 10 * 1024 * 1024  # 10 MB maximum request body size limit
        try:
            content_length = int(self.headers.get("Content-Length", 0))
        except (ValueError, TypeError):
            return self.send_json({"status": "error", "code": "INVALID_HEADER", "message": "Invalid Content-Length header"}, status_code=400)

        if content_length < 0:
            return self.send_json({"status": "error", "code": "INVALID_HEADER", "message": "Content-Length cannot be negative"}, status_code=400)

        if content_length > MAX_BODY_SIZE:
            return self.send_json({
                "status": "error",
                "code": "PAYLOAD_TOO_LARGE",
                "message": f"ขนาดข้อมูลเกินกำหนดสูงสุด ({MAX_BODY_SIZE // (1024*1024)} MB)"
            }, status_code=413)

        raw_body = self.rfile.read(content_length).decode("utf-8") if content_length > 0 else "{}"
        try:
            body = json.loads(raw_body)
        except json.JSONDecodeError as e:
            return self.send_json({"status": "error", "code": "INVALID_JSON", "message": str(e)}, status_code=400)

        action = body.get("action", "")
        payload = body.get("payload", body)
        if isinstance(payload, dict):
            payload.pop("_auth_requester_username", None)

        STAFF_ACTIONS = {
            "verifyRequisition", "approveRequisition", "completeRequisition", "rejectRequisition",
            "restockItem", "adjustStock", "saveUser", "deleteUser",
            "addDepartment", "updateDepartment", "deleteDepartment",
            "saveItem", "deleteItem", "saveQuota", "deleteQuota"
        }

        if action == "createRequisition":
            token = self._extract_auth_token(body, payload)
            is_staff_tok = verify_staff_token(token)
            is_req_tok = verify_requester_token(token)
            if not (is_req_tok or is_staff_tok) and not is_auth_bypass_enabled():
                return self.send_json({
                    "status": "error",
                    "code": "UNAUTHORIZED",
                    "message": "กรุณาเข้าสู่ระบบก่อนส่งคำขอเบิกพัสดุ",
                }, status_code=401)
            if is_req_tok and not is_staff_tok and isinstance(payload, dict):
                payload["_auth_requester_username"] = extract_requester_username(token)

        if action in STAFF_ACTIONS:
            token = self._extract_auth_token(body, payload)

            if not verify_staff_token(str(token)):
                if is_auth_bypass_enabled():
                    override_role = self.headers.get("X-Staff-Role", "").strip().upper()
                    effective_role = override_role if override_role in ("STAFF", "HEAD", "ADMIN") else "ADMIN"
                else:
                    return self.send_json({
                        "status": "error",
                        "code": "UNAUTHORIZED",
                        "message": "ต้องเข้าสู่ระบบในฐานะเจ้าหน้าที่พัสดุ (Unauthorized: Invalid or missing staff token)"
                    }, status_code=401)
            else:
                token_user = extract_staff_username(str(token))
                token_role = get_staff_role(token_user)
                override_role = self.headers.get("X-Staff-Role", "").strip().upper()
                effective_role = override_role if (token_role == "ADMIN" and override_role in ("STAFF", "HEAD", "ADMIN")) else token_role

            allowed, reason_msg = check_staff_role_permission(action, effective_role)
            if not allowed:
                return self.send_json({
                    "status": "error",
                    "code": "FORBIDDEN_ROLE",
                    "message": reason_msg
                }, status_code=403)
            if isinstance(payload, dict):
                payload["caller_role"] = effective_role

        try:
            if action == "createRequisition":
                return self.send_json(handle_create_requisition(payload))
            elif action == "loginRequester":
                return self.send_json(handle_login_requester(payload))
            elif action == "loginStaff":
                return self.send_json(handle_login_staff(payload))
            elif action == "verifyRequisition":
                return self.send_json(handle_verify_requisition(payload))
            elif action == "approveRequisition":
                return self.send_json(handle_approve_requisition(payload))
            elif action == "completeRequisition":
                return self.send_json(handle_complete_requisition(payload))
            elif action == "rejectRequisition":
                return self.send_json(handle_reject_requisition(payload))
            elif action == "restockItem":
                return self.send_json(handle_restock_item(payload))
            elif action == "adjustStock":
                return self.send_json(handle_adjust_stock(payload))
            elif action == "saveUser":
                return self.send_json(handle_save_user(payload))
            elif action == "deleteUser":
                return self.send_json(handle_delete_user(payload))
            elif action == "addDepartment":
                return self.send_json(handle_add_department(payload))
            elif action == "updateDepartment":
                return self.send_json(handle_update_department(payload))
            elif action == "deleteDepartment":
                return self.send_json(handle_delete_department(payload))
            elif action == "saveItem":
                return self.send_json(handle_save_item(payload))
            elif action == "deleteItem":
                return self.send_json(handle_delete_item(payload))
            elif action == "saveQuota":
                return self.send_json(handle_save_quota(payload))
            elif action == "deleteQuota":
                return self.send_json(handle_delete_quota(payload))
            else:
                return self.send_json({
                    "status": "error",
                    "code": "UNKNOWN_ACTION",
                    "message": f'ไม่พบคำสั่ง action: "{action}" ในระบบ',
                }, status_code=400)
        except (ValueError, TypeError) as val_err:
            print(f"[WARN] POST /api action={action} invalid input: {val_err}", flush=True)
            return self.send_json({
                "status": "error",
                "code": "INVALID_INPUT",
                "message": "รูปแบบข้อมูลหรือตัวเลขไม่ถูกต้อง กรุณาตรวจสอบข้อมูลอีกครั้ง",
            }, status_code=400)
        except Exception as err:
            db_label = "PostgreSQL 17" if IS_POSTGRES else "MySQL"
            print(f"[ERROR] POST /api action={action}: {err}", flush=True)
            return self.send_json({
                "status": "error",
                "code": "DB_ERROR",
                "message": f"เกิดข้อผิดพลาดในการเชื่อมต่อฐานข้อมูล {db_label} กรุณาลองใหม่อีกครั้ง",
            }, status_code=503)


def run_server(port=None):
    port = port or CONFIG["PORT"]
    host = CONFIG.get("HOST", "127.0.0.1")
    ensure_database_schema()
    server = ThreadingHTTPServer((host, port), SDUInventoryRequestHandler)
    print("=" * 70)
    print(f"  ระบบจัดการวัสดุสำนักงานออนไลน์ Server (v{SYSTEM_VERSION}) - PostgreSQL 17 Edition")
    print(f"  Bind Addr  : http://{host}:{port}")
    print(f"  Web Portal : http://localhost:{port}/portal.html")
    print(f"  Requester  : http://localhost:{port}/index.html")
    print(f"  Staff      : http://localhost:{port}/staff.html")
    print(f"  REST API   : http://localhost:{port}/api")
    print(f"  PostgreSQL : {CONFIG['DB_USER']}@{CONFIG['DB_HOST']}:{CONFIG['DB_PORT']}/{CONFIG['DB_NAME']}")
    if CONFIG.get("STAFF_AUTH_SECRET") == "sdu_inventory_staff_secret_token_change_in_production":
        print("  [SECURITY WARNING] Using default STAFF_AUTH_SECRET placeholder! Set a secure secret in .env")
    print("=" * 70)
    server.serve_forever()


if __name__ == "__main__":
    run_server()

