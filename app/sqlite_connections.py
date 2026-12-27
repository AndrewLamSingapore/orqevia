"""Construct row-oriented SQLite connections without sharing database ownership."""

import sqlite3


def connect_rows(path, *, timeout=5.0, check_same_thread=True, busy_timeout_ms=None):
    """Keep the caller's path, threading, timeout and transaction policy."""
    db = sqlite3.connect(path, timeout=timeout, check_same_thread=check_same_thread)
    try:
        db.row_factory = sqlite3.Row
        if busy_timeout_ms is not None:
            db.execute(f"PRAGMA busy_timeout={busy_timeout_ms:d}")
        return db
    except BaseException:
        db.close()
        raise
