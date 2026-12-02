"""Accounts, sessions and saved projects in the study database. Only salted scrypt hashes and token digests are stored."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import sqlite3
import threading
from uuid import uuid4

SESSION_DAYS = 14
FAIL_LIMIT, FAIL_WINDOW = 5, timedelta(minutes=10)
MAX_PROJECTS = 50
SCRYPT = {'n': 2 ** 14, 'r': 8, 'p': 1, 'dklen': 32}
# Each scrypt run takes 16 MiB; at most two run at once, whatever the thread pool size.
_HASH_SLOTS = threading.BoundedSemaphore(2)
# Counting a user's recent failures and recording the next attempt happen as one step.
_FAILURES = threading.Lock()


def _now():
    return datetime.now(timezone.utc)


def _hash_password(password, salt):
    with _HASH_SLOTS:
        return hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)


class Throttled(Exception):
    """Too many failed sign-ins for this username in the window."""


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class AccountStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS login_failures (username TEXT NOT NULL, at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS login_failures_user ON login_failures(username, at);
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, network_id TEXT, request_count INTEGER NOT NULL, state_json TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS projects_user ON projects(user_id, updated_at);
                CREATE TABLE IF NOT EXISTS grid_projects (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, network_id TEXT NOT NULL, assumption TEXT NOT NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS grid_projects_user ON grid_projects(user_id, updated_at);
                CREATE TABLE IF NOT EXISTS grid_project_versions (
                    project_id TEXT NOT NULL REFERENCES grid_projects(id) ON DELETE CASCADE,
                    n INTEGER NOT NULL, note TEXT NOT NULL, state_json TEXT NOT NULL, created_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, n));''')

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA foreign_keys=ON')
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def register(self, username, password):
        user_id, salt = str(uuid4()), secrets.token_bytes(16)
        try:
            with self._connect() as db:
                db.execute('INSERT INTO users VALUES (?,?,?,?,?)', (user_id, username, salt, _hash_password(password, salt), _now().isoformat()))
        except sqlite3.IntegrityError:
            return None
        return user_id

    def login(self, username, password):
        """Return the user id, or None; raise Throttled after FAIL_LIMIT failures in FAIL_WINDOW.

        Every attempt is recorded as a failure before the password is checked, in the same locked step
        as the count, so parallel attempts cannot all pass the check. A success clears the failures.
        Unknown users cost the same scrypt work as wrong passwords."""
        with _FAILURES, self._connect() as db:
            db.execute('DELETE FROM login_failures WHERE at <= ?', ((_now() - FAIL_WINDOW).isoformat(),))
            if db.execute('SELECT COUNT(*) FROM login_failures WHERE username=?', (username,)).fetchone()[0] >= FAIL_LIMIT:
                raise Throttled
            db.execute('INSERT INTO login_failures VALUES (?,?)', (username, _now().isoformat()))
            row = db.execute('SELECT id, salt, password_hash FROM users WHERE username=?', (username,)).fetchone()
        digest = _hash_password(password, row['salt'] if row else b'\0' * 16)
        if row and hmac.compare_digest(digest, row['password_hash']):
            with self._connect() as db:
                db.execute('DELETE FROM login_failures WHERE username=?', (username,))
            return row['id']
        return None

    def open_session(self, user_id):
        token = secrets.token_urlsafe(32)
        with self._connect() as db:
            db.execute('DELETE FROM sessions WHERE expires_at <= ?', (_now().isoformat(),))
            db.execute('INSERT INTO sessions VALUES (?,?,?)',
                       (_digest(token), user_id, (_now() + timedelta(days=SESSION_DAYS)).isoformat()))
        return token

    def session_user(self, token):
        with self._connect() as db:
            row = db.execute('''SELECT users.id, users.username FROM sessions JOIN users ON users.id = sessions.user_id
                WHERE sessions.token_hash=? AND sessions.expires_at > ?''', (_digest(token), _now().isoformat())).fetchone()
        return {'id': row['id'], 'username': row['username']} if row else None

    def close_session(self, token):
        with self._connect() as db:
            db.execute('DELETE FROM sessions WHERE token_hash=?', (_digest(token),))

    @staticmethod
    def _summary(state):
        network_id = state.get('network_id')
        requests = state.get('requests')
        return (network_id if isinstance(network_id, str) and len(network_id) <= 64 else None,
                len(requests) if isinstance(requests, list) else 0)

    @staticmethod
    def _record(row, with_state=True):
        record = {key: row[key] for key in ('id', 'name', 'network_id', 'request_count', 'created_at', 'updated_at')}
        if with_state:
            record['state'] = json.loads(row['state_json'])
        return record

    def list_projects(self, user_id):
        with self._connect() as db:
            rows = db.execute('SELECT * FROM projects WHERE user_id=? ORDER BY updated_at DESC, id DESC', (user_id,)).fetchall()
        return [self._record(row, with_state=False) for row in rows]

    def create_project(self, user_id, name, state_json, state):
        now = _now().isoformat()
        project_id = str(uuid4())
        with self._connect() as db:
            if db.execute('SELECT COUNT(*) FROM projects WHERE user_id=?', (user_id,)).fetchone()[0] >= MAX_PROJECTS:
                return None
            db.execute('INSERT INTO projects VALUES (?,?,?,?,?,?,?,?)',
                       (project_id, user_id, name, *self._summary(state), state_json, now, now))
        return self.get_project(user_id, project_id)

    def get_project(self, user_id, project_id):
        with self._connect() as db:
            row = db.execute('SELECT * FROM projects WHERE id=? AND user_id=?', (project_id, user_id)).fetchone()
        return self._record(row) if row else None

    def update_project(self, user_id, project_id, name=None, state_json=None, state=None):
        changes = {'updated_at': _now().isoformat()}
        if name is not None:
            changes['name'] = name
        if state is not None:
            changes['network_id'], changes['request_count'] = self._summary(state)
            changes['state_json'] = state_json
        with self._connect() as db:
            cursor = db.execute(f'UPDATE projects SET {", ".join(f"{key}=?" for key in changes)} WHERE id=? AND user_id=?',
                                (*changes.values(), project_id, user_id))
        return self.get_project(user_id, project_id) if cursor.rowcount else None

    def delete_project(self, user_id, project_id):
        with self._connect() as db:
            return db.execute('DELETE FROM projects WHERE id=? AND user_id=?', (project_id, user_id)).rowcount > 0
