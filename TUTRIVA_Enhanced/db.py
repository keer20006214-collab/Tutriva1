"""Tiny MySQL helper layer (PyMySQL). Every function opens/uses one connection per request."""
from contextlib import contextmanager
import pymysql
from pymysql.cursors import DictCursor
from flask import g, current_app


def _connect():
    c = current_app.config
    return pymysql.connect(
        host=c["DB_HOST"], port=c["DB_PORT"], user=c["DB_USER"], password=c["DB_PASSWORD"],
        database=c["DB_NAME"], charset="utf8mb4", cursorclass=DictCursor, autocommit=True,
    )


def get_db():
    if "db" not in g:
        g.db = _connect()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, args=None, one=False):
    """Run a SELECT and return a list of dict rows (or one row if one=True)."""
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=None):
    """Run INSERT/UPDATE/DELETE (autocommit). Returns the new row id."""
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        return cur.lastrowid


@contextmanager
def transaction():
    """Use for multi-step changes that must succeed or fail together:

        with transaction() as cur:
            cur.execute("SELECT ... FOR UPDATE")
            cur.execute("INSERT ...")

    Commits on success, rolls back on any exception.
    """
    conn = get_db()
    conn.autocommit(False)
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.autocommit(True)


def get_setting(name, default=None):
    row = query("SELECT value FROM settings WHERE name=%s", (name,), one=True)
    return row["value"] if row else default
