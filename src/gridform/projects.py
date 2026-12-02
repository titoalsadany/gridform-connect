"""Saved grid projects: a project is an ordered list of immutable versions of its state.

Every change appends a version; restoring copies an old version as the newest one, so history is never rewritten.
The tables live in the accounts database (see accounts.AccountStore)."""
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AfterValidator, AwareDatetime, Field, StringConstraints, field_validator, model_validator

from . import engine, health, network
from .models import ConnectionRequest, Measure, Model

MAX_PROJECTS = 50          # per user
MAX_VERSIONS = 500         # per project
MAX_STATE_BYTES = 1_000_000  # one state as stored (compact UTF-8 JSON)
BODY_BYTES = 1_100_000       # a version body: one state plus its base and note
# A project file to import: MAX_VERSIONS versions of a full project (120 requests, half of them decided, 8 repairs and
# 30 steps) take about 7.2 MB as compact JSON, as the export writes it.
FILE_BYTES = 8_000_000
FILE_FORMAT, FILE_VERSION = 'gridform-project', 1


DEMO_DIR = Path(__file__).parent / 'data' / 'demo_projects'


def demo_files():
    """{demo id: project file} of the demo projects that ship with the app."""
    return {path.name.removesuffix('.gridform.json'): json.loads(path.read_text(encoding='utf-8'))
            for path in sorted(DEMO_DIR.glob('*.gridform.json'))}


def _encodable(text):
    text.encode()  # a lone surrogate such as "\ud800" has no UTF-8 form; UnicodeEncodeError is a ValueError
    return text


def _plain(allowed):
    """Refuse control characters (a bell, an escape, a tab ...) other than allowed: they have no place in a name or a
    title, and the Excel results cannot hold most of them."""
    def check(text):
        if any(unicodedata.category(c) == 'Cc' and c not in allowed for c in text):
            raise ValueError('Text must not contain control characters' + (' other than line breaks' if allowed else ''))
        return text
    return AfterValidator(check)


def _text(most, least=1, one_line=True):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=least, max_length=most),
                     AfterValidator(_encodable), _plain('' if one_line else '\n')]


Name = _text(80)
Note = _text(200)
RequestId = _text(40)


class Repair(Model):
    measure: Measure
    reason: Literal['grid', 'requests']
    cost_eur: float | None = Field(default=None, ge=0, le=1e10)
    for_request: RequestId | None = None   # the request whose decision added it; changing that decision removes it


class ProjectRequest(ConnectionRequest):
    id: RequestId


class Decision(Model):
    key: Literal['as_is', 'limit_power', 'dim_14a', 'reject']
    kw: float | None = Field(default=None, ge=0, le=250)


class Step(Model):
    n: int = Field(ge=0, strict=True)
    kind: Literal['original', 'repair', 'requests', 'decision', 'plan', 'final']
    title: _text(120)
    note: _text(300, least=0, one_line=False) = ''


class NetworkChoice(Model):
    network_id: str
    assumption: Literal['default', 'stress']

    @field_validator('network_id')
    @classmethod
    def listed(cls, value):
        if value not in network.NETWORK_IDS and not network.is_upload(value):
            raise ValueError(f'Unknown network; choose one of {", ".join(network.NETWORK_IDS)}')
        return value


@lru_cache(maxsize=256)
def _grid_refuses(network_id, measures):
    """Why the network cannot take these measures (as engine.apply_measures says), or None. Cached: an import checks
    up to MAX_VERSIONS states, most of them with the same repairs."""
    try:
        engine.apply_measures(network.build_network(network_id), measures)
    except ValueError as exc:
        return str(exc)
    return None


class ProjectState(NetworkChoice):
    repairs: tuple[Repair, ...] = Field(default=(), max_length=health.MAX_REPAIRS)
    requests: tuple[ProjectRequest, ...] = ()
    decisions: dict[RequestId, Decision] = {}
    steps: tuple[Step, ...] = ()
    finalized: bool = False

    @model_validator(mode='after')
    def consistent(self):
        ids = [request.id for request in self.requests]
        if len(set(ids)) != len(ids):
            raise ValueError('Request ids must be unique')
        unknown = sorted(set(self.decisions) - set(ids))
        if unknown:
            raise ValueError(f'Decisions refer to unknown requests: {", ".join(unknown)}')
        # The rules health.py applies when it checks a state, so a saved or imported state is one it can calculate.
        measures = tuple(health._repairs([repair.measure for repair in self.repairs]))
        refused = _grid_refuses(self.network_id, measures)
        if refused:
            raise ValueError(f'A repair does not fit the network: {refused}')
        allowed = set(network.connection_buses(self.network_id))
        outside = sorted({request.bus_id for request in self.requests} - allowed)
        if outside:
            raise ValueError(f'Requests at homes outside the network: {", ".join(outside)}')
        by_id = {request.id: request for request in self.requests}
        for rid, decision in self.decisions.items():
            try:
                health._device(by_id[rid], decision.model_dump(mode='json'))
            except ValueError as exc:
                raise ValueError(f'Decision for {rid}: {exc}') from None
        return self


class NewProject(NetworkChoice):
    name: Name


class Rename(Model):
    name: Name


class NewVersion(Model):
    base: int = Field(ge=0, strict=True)
    note: Note
    state: ProjectState


class FileProject(NetworkChoice):
    name: Name


class FileVersion(Model):
    n: int = Field(ge=0, strict=True)
    note: Note
    created_at: AwareDatetime
    state: ProjectState


class ProjectFile(Model):
    format: Literal['gridform-project']
    version: Literal[1]
    app_version: str = Field(max_length=40)
    project: FileProject
    versions: tuple[FileVersion, ...] = Field(min_length=1, max_length=MAX_VERSIONS)

    @model_validator(mode='after')
    def consistent(self):
        if [version.n for version in self.versions] != list(range(len(self.versions))):
            raise ValueError('Versions must be numbered 0, 1, 2 ... in order')
        # A project keeps its network and load assumption (as GridProjectStore._append), so every version has them.
        if any((v.state.network_id, v.state.assumption) != (self.project.network_id, self.project.assumption)
               for v in self.versions):
            raise ValueError("Every version must have the project's network and assumption")
        return self


class ProjectError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.detail = status, {'code': code, 'message': message, **extra}


def not_found():
    return ProjectError(404, 'project_not_found', 'Project not found.')


def _now():
    return datetime.now(timezone.utc).isoformat()


def initial_state(network_id, assumption):
    return ProjectState(network_id=network_id, assumption=assumption,
                        steps=(Step(n=0, kind='original', title='Original grid'),))


def encode(state):
    data = json.dumps(state.model_dump(mode='json'), allow_nan=False, separators=(',', ':'), ensure_ascii=False).encode()
    if len(data) > MAX_STATE_BYTES:
        raise ProjectError(422, 'state_too_large', f'A project state can be at most {MAX_STATE_BYTES // 1_000_000} MB.')
    return data.decode()


def reopens(finalized, state):
    """Whether state reopens the finalized state: the same state, not finalized, without its trailing Final step (as
    gf-project.js reopen saves it)."""
    steps = finalized['steps'][:-1] if finalized['steps'] and finalized['steps'][-1]['kind'] == 'final' else finalized['steps']
    rest = lambda s: {k: v for k, v in s.items() if k not in ('finalized', 'steps')}
    return not state['finalized'] and state['steps'] == steps and rest(state) == rest(finalized)


def slug(name):
    ascii_name = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', ascii_name.lower()).strip('-')[:60] or 'project'


class GridProjectStore:
    """Grid projects of signed-in users. Every query is scoped to the owner, so another user's project is not found."""

    def __init__(self, accounts):
        self.connect = accounts._connect

    def list(self, user_id):
        with self.connect() as db:
            rows = db.execute('''
                SELECT p.id, p.name, p.network_id, p.assumption, v.n AS version, p.updated_at,
                       json_array_length(v.state_json, '$.requests') AS request_count,
                       -- the sum of the repair costs, or NULL when any repair has no cost
                       (SELECT CASE WHEN COUNT(*) = COUNT(json_extract(r.value, '$.cost_eur'))
                                    THEN TOTAL(json_extract(r.value, '$.cost_eur')) END
                          FROM json_each(v.state_json, '$.repairs') AS r) AS total_cost_eur
                FROM grid_projects p JOIN grid_project_versions v ON v.project_id = p.id
                 AND v.n = (SELECT MAX(n) FROM grid_project_versions WHERE project_id = p.id)
                WHERE p.user_id = ? ORDER BY p.updated_at DESC, p.id DESC''', (user_id,)).fetchall()
        return [dict(row) for row in rows]

    def _insert_project(self, db, user_id, name, versions):
        """versions: [(note, state_json, created_at)], oldest first. Runs inside the caller's transaction."""
        if db.execute('SELECT COUNT(*) FROM grid_projects WHERE user_id=?', (user_id,)).fetchone()[0] >= MAX_PROJECTS:
            raise ProjectError(422, 'too_many_projects', f'You can keep up to {MAX_PROJECTS} projects. Delete one to make a new one.')
        if len(versions) > MAX_VERSIONS:
            raise ProjectError(422, 'too_many_versions', f'A project can have up to {MAX_VERSIONS} versions.')
        project_id, now = str(uuid4()), _now()
        current = json.loads(versions[-1][1])
        db.execute('INSERT INTO grid_projects VALUES (?,?,?,?,?,?,?)',
                   (project_id, user_id, name, current['network_id'], current['assumption'], now, now))
        db.executemany('INSERT INTO grid_project_versions VALUES (?,?,?,?,?)',
                       [(project_id, n, note, state_json, created_at) for n, (note, state_json, created_at) in enumerate(versions)])
        return project_id

    def create(self, user_id, body):
        state = encode(initial_state(body.network_id, body.assumption))
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            project_id = self._insert_project(db, user_id, body.name, [('Project created', state, _now())])
        return self.get(user_id, project_id)

    def import_file(self, user_id, file):
        versions = [(version.note, encode(version.state), version.created_at.isoformat()) for version in file.versions]
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            project_id = self._insert_project(db, user_id, file.project.name, versions)
        return self.get(user_id, project_id)

    def _append(self, user_id, project_id, note, state_json=None, base=None, source=None):
        """Append a version: state_json, or a copy of version `source`. With `base`, refuse unless base is current.

        A project keeps its network and load assumption. A save on top of a finalized version must reopen it; a restore
        copies a version that was valid when it was saved, so it may follow a finalized one (Undo, "Continue from here").
        The checks and the insert run in one IMMEDIATE transaction, so two saves from the same base cannot both pass."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            project = db.execute('SELECT network_id, assumption FROM grid_projects WHERE id=? AND user_id=?',
                                 (project_id, user_id)).fetchone()
            if project is None:
                raise not_found()
            current = db.execute('SELECT MAX(n) FROM grid_project_versions WHERE project_id=?', (project_id,)).fetchone()[0]
            if base is not None and base != current:
                raise ProjectError(409, 'stale_version', f'Version {current} was saved after version {base}. Reload the project.',
                                   current=current)
            if source is not None:
                row = db.execute('SELECT state_json FROM grid_project_versions WHERE project_id=? AND n=?',
                                 (project_id, source)).fetchone()
                if row is None:
                    raise ProjectError(404, 'version_not_found', 'Version not found.')
                state_json = row['state_json']
            state, now = json.loads(state_json), _now()
            if (state['network_id'], state['assumption']) != (project['network_id'], project['assumption']):
                raise ProjectError(422, 'network_fixed', "A project keeps its network and load assumption. "
                                   "Make a new project for another network or assumption.")
            if source is None:
                newest = json.loads(db.execute('SELECT state_json FROM grid_project_versions WHERE project_id=? AND n=?',
                                               (project_id, current)).fetchone()['state_json'])
                if newest['finalized'] and not reopens(newest, state):
                    raise ProjectError(409, 'finalized', 'The project is finalized. Reopen it to change it.')
            if current + 1 >= MAX_VERSIONS:
                raise ProjectError(422, 'too_many_versions', f'A project can have up to {MAX_VERSIONS} versions.')
            db.execute('INSERT INTO grid_project_versions VALUES (?,?,?,?,?)', (project_id, current + 1, note, state_json, now))
            db.execute('UPDATE grid_projects SET network_id=?, assumption=?, updated_at=? WHERE id=?',
                       (state['network_id'], state['assumption'], now, project_id))
        return self.get(user_id, project_id)

    def add_version(self, user_id, project_id, body):
        return self._append(user_id, project_id, body.note, encode(body.state), base=body.base)

    def restore(self, user_id, project_id, n, base=None):
        return self._append(user_id, project_id, f'Restored version {n}', source=n, base=base)

    def _project(self, db, user_id, project_id):
        row = db.execute('SELECT * FROM grid_projects WHERE id=? AND user_id=?', (project_id, user_id)).fetchone()
        if row is None:
            raise not_found()
        return row

    def get(self, user_id, project_id):
        with self.connect() as db:
            row = self._project(db, user_id, project_id)
            versions = db.execute('SELECT n, note, created_at FROM grid_project_versions WHERE project_id=? ORDER BY n',
                                  (project_id,)).fetchall()
            current = db.execute('SELECT state_json FROM grid_project_versions WHERE project_id=? AND n=?',
                                 (project_id, versions[-1]['n'])).fetchone()
        project = {key: row[key] for key in ('id', 'name', 'network_id', 'assumption', 'created_at', 'updated_at')}
        return {'project': {**project, 'version': versions[-1]['n']}, 'state': json.loads(current['state_json']),
                'versions': [dict(version) for version in versions]}

    def version(self, user_id, project_id, n):
        with self.connect() as db:
            self._project(db, user_id, project_id)
            row = db.execute('SELECT n, note, created_at, state_json FROM grid_project_versions WHERE project_id=? AND n=?',
                             (project_id, n)).fetchone()
        if row is None:
            raise ProjectError(404, 'version_not_found', 'Version not found.')
        return {'n': row['n'], 'note': row['note'], 'created_at': row['created_at'], 'state': json.loads(row['state_json'])}

    def rename(self, user_id, project_id, name):
        with self.connect() as db:
            if not db.execute('UPDATE grid_projects SET name=?, updated_at=? WHERE id=? AND user_id=?',
                              (name, _now(), project_id, user_id)).rowcount:
                raise not_found()
        return self.get(user_id, project_id)

    def delete(self, user_id, project_id):
        with self.connect() as db:
            if not db.execute('DELETE FROM grid_projects WHERE id=? AND user_id=?', (project_id, user_id)).rowcount:
                raise not_found()

    def export(self, user_id, project_id, app_version):
        """(file name, project file)."""
        with self.connect() as db:
            row = self._project(db, user_id, project_id)
            versions = db.execute('SELECT n, note, created_at, state_json FROM grid_project_versions WHERE project_id=? ORDER BY n',
                                  (project_id,)).fetchall()
        return f'{slug(row["name"])}.gridform.json', {
            'format': FILE_FORMAT, 'version': FILE_VERSION, 'app_version': app_version,
            'project': {'name': row['name'], 'network_id': row['network_id'], 'assumption': row['assumption']},
            'versions': [{'n': v['n'], 'note': v['note'], 'created_at': v['created_at'], 'state': json.loads(v['state_json'])}
                         for v in versions]}
