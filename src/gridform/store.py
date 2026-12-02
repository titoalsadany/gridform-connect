"""Append-only study snapshots. Paths are server configuration, never request data."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4


class StudyStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS studies (
                id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                parent_id TEXT REFERENCES studies(id), input_json TEXT NOT NULL,
                result_json TEXT NOT NULL)''')

            if "owner" not in {col["name"] for col in db.execute("PRAGMA table_info(studies)")}:
                db.execute("ALTER TABLE studies ADD COLUMN owner TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS studies_owner ON studies(owner, created_at)")
            db.execute("""CREATE INDEX IF NOT EXISTS studies_project_research
                          ON studies(owner, json_extract(input_json, '$.project_id'), created_at)""")
            db.execute("""CREATE TABLE IF NOT EXISTS uploaded_models (
                owner TEXT NOT NULL, id TEXT NOT NULL, normalized TEXT NOT NULL,
                metadata TEXT NOT NULL, original BLOB NOT NULL, PRIMARY KEY (owner, id))""")
            if "accepted" not in {col["name"] for col in db.execute("PRAGMA table_info(uploaded_models)")}:
                db.execute("ALTER TABLE uploaded_models ADD COLUMN accepted INTEGER NOT NULL DEFAULT 1")

    def save_model(self, owner, model_id, normalized, meta, original, accepted):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM uploaded_models WHERE owner=? AND id=?", (owner, model_id)).fetchone():
                return
            count = db.execute("SELECT count(*) FROM uploaded_models WHERE owner=?", (owner,)).fetchone()[0]
            if count >= 20:
                raise ValueError("This workspace has reached its 20-model storage limit.")
            db.execute("INSERT INTO uploaded_models VALUES (?,?,?,?,?,?)",
                       (owner, model_id, normalized, json.dumps(meta, allow_nan=False), original, int(accepted)))

    def accept_model(self, owner, model_id):
        with self._connect() as db:
            return db.execute("UPDATE uploaded_models SET accepted=1 WHERE owner=? AND id=?",
                              (owner, model_id)).rowcount > 0

    def get_model(self, owner, model_id):
        with self._connect() as db:
            row = db.execute("SELECT normalized, metadata FROM uploaded_models WHERE owner=? AND id=? AND accepted=1",
                             (owner, model_id)).fetchone()
        return (row["normalized"], json.loads(row["metadata"])) if row else None

    def list_models(self, owner):
        with self._connect() as db:
            rows = db.execute("SELECT id, metadata FROM uploaded_models WHERE owner=? AND accepted=1 ORDER BY rowid DESC", (owner,)).fetchall()
        return [{"id": row["id"], "name": json.loads(row["metadata"])["name"]} for row in rows]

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

    @staticmethod
    def _record(row):
        return {'id': row['id'], 'created_at': row['created_at'],
                'parent_id': row['parent_id'], 'input': json.loads(row['input_json']),
                'result': json.loads(row['result_json'])}

    def insert(self, study_input, result, parent_id=None, *, owner=None):
        record = {'id': str(uuid4()), 'created_at': datetime.now(timezone.utc).isoformat(),
                  'parent_id': parent_id, 'input': study_input, 'result': result}
        # Serialize before starting transaction; nonfinite results cannot be saved.
        input_json = json.dumps(study_input, allow_nan=False, sort_keys=True)
        result_json = json.dumps(result, allow_nan=False, sort_keys=True)
        with self._connect() as db:
            db.execute('INSERT INTO studies (id,created_at,parent_id,input_json,result_json,owner) VALUES (?,?,?,?,?,?)',
                (record['id'], record['created_at'], parent_id, input_json, result_json, owner))
        return record

    def get(self, study_id, *, owner=None):
        with self._connect() as db:
            row = db.execute('SELECT * FROM studies WHERE id=? AND owner IS ?', (study_id, owner)).fetchone()
        return self._record(row) if row else None

    def list(self, limit=20, *, owner=None):
        with self._connect() as db:
            rows = db.execute("SELECT * FROM studies WHERE owner IS ? AND json_extract(input_json, '$.study_type') IS NULL ORDER BY created_at DESC, id DESC LIMIT ?", (owner, limit)).fetchall()
        summaries = []
        for row in rows:
            record = self._record(row)
            request = record['input']['request']
            summaries.append({'id': record['id'], 'created_at': record['created_at'],
                'parent_id': record['parent_id'], 'network_id': record['input']['network_id'],
                **{key: request[key] for key in ('kind', 'p_kw', 'bus_id')},
                'status': record['result']['status'],
                'robustness': record['result']['summary']['robustness']})
        return summaries

    def research_runs(self, project_id, *, owner, limit=20, offset=0):
        """Owned research records for a project, newest first; inputs remain in the full record."""
        with self._connect() as db:
            rows = db.execute("""SELECT * FROM studies WHERE owner=?
                AND json_extract(input_json, '$.project_id')=?
                AND json_extract(input_json, '$.study_type') IN ('capacity', 'research', 'profiles')
                ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""", (owner, project_id, limit, offset)).fetchall()
        return [{'id': row['id'], 'created_at': row['created_at'],
                 **{key: json.loads(row['input_json'])[key] for key in ('study_type', 'version', 'step')},
                 'parameters': json.loads(row['input_json'])['parameters']} for row in rows]
