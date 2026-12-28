"""Construct row-oriented SQLite connections without sharing database ownership."""

import sqlite3
from contextlib import closing, contextmanager


def connect_rows(path, *, timeout=5.0, check_same_thread=True, busy_timeout_ms=None, foreign_keys=False):
    """Keep the caller's path, threading, timeout and transaction policy."""
    db = sqlite3.connect(path, timeout=timeout, check_same_thread=check_same_thread)
    try:
        db.row_factory = sqlite3.Row
        if foreign_keys:
            db.execute("PRAGMA foreign_keys=ON")
        if busy_timeout_ms is not None:
            db.execute(f"PRAGMA busy_timeout={busy_timeout_ms:d}")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def immediate_transaction(connect):
    """Own one connection and commit or roll back one immediate transaction."""
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield db
