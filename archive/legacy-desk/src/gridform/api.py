"""Local single-process engineering service with browser and account workspaces."""
import json
import os
import re
from secrets import token_hex
from starlette.concurrency import run_in_threadpool
from typing import Annotated, Literal
from pathlib import Path
from threading import Lock

from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import accounts, batch, battery, engine, fixes, growth, hosting, imports, planner, reference, reinforce, report, report_pdf, rules4105, shortcircuit, timeseries, validation, year
from pydantic import Field, StringConstraints, TypeAdapter, ValidationError

from . import projects as gridprojects  # 'projects' is also the name of the /api/projects route below
from .models import NETWORK_PATTERN, ConnectionRequest, Measure, Model, ShortCircuitSettings, StudyInput, StudyLimits

Mode = Literal['independent', 'queue', 'auto']
VersionN = Annotated[int, PathParam(ge=0, le=gridprojects.MAX_VERSIONS)]   # a version number; SQLite takes no larger int
from . import network, __version__
from . import health as grid_health_engine  # the name health is the /api/health route
from . import project_report, project_solve
from .store import StudyStore
from .case_jobs import CaseJobs
from .planning_case import CaseDecision, CaseReview, ChargingCase


Assumption = Literal['default', 'stress']   # a grid project's load assumption: the network's own range or the stress test
# The grid measures a request is checked on: a project's repairs, so every request route takes as many as a project holds.
MAX_REPAIRS = grid_health_engine.MAX_REPAIRS


class SolveStart(Model):
    version: int = Field(ge=0, strict=True)
    # Decided requests to solve again with the undecided ones; an unknown id is refused as cannot_solve.
    reopen: list[gridprojects.RequestId] = Field(default=[], max_length=planner.MAX_REQUESTS)


class ApplyPlan(Model):
    job: str = Field(min_length=1, max_length=64)
    plan: int = Field(ge=0, le=100, strict=True)
    group: Literal['full_service', 'flexible']
    base: int = Field(ge=0, strict=True)


class FixInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='five_house_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    applied: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)
    assumption: Assumption = 'default'


class CostInput(Model):
    """Planning cost overrides; anything left out keeps the default in reinforce.COSTS."""
    cable_eur_per_m: float | None = Field(default=None, ge=0, le=10_000)
    tap_site_visit_eur: float | None = Field(default=None, ge=0, le=10_000_000)
    transformer_250_kva_eur: float | None = Field(default=None, ge=0, le=10_000_000)
    transformer_400_kva_eur: float | None = Field(default=None, ge=0, le=10_000_000)
    transformer_630_kva_eur: float | None = Field(default=None, ge=0, le=10_000_000)
    transformer_800_kva_eur: float | None = Field(default=None, ge=0, le=10_000_000)
    transformer_1000_kva_eur: float | None = Field(default=None, ge=0, le=10_000_000)


class ReinforceInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    applied: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)
    costs: CostInput | None = None
    assumption: Assumption = 'default'


class PlanItem(Model):
    id: str = Field(min_length=1, max_length=planner.MAX_ID_LENGTH)
    request: ConnectionRequest


AdoptionLevel = Annotated[float, Field(gt=0, le=1)]


class GrowthInput(Model):
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    levels: tuple[AdoptionLevel, ...] = Field(default=growth.LEVELS, min_length=1, max_length=6)
    seeds: int = Field(default=5, ge=1, le=10)
    charger_kw: float = Field(default=growth.CHARGER_KW, ge=3.7, le=22)
    costs: CostInput | None = None


class ReferenceCircuitInput(Model):
    p_kw: float = Field(default=11.0, ge=0.1, le=250)
    length_m: float = Field(default=100, ge=1, le=2000)
    r_ohm_per_km: float = Field(default=0.206, ge=0.01, le=5)
    x_ohm_per_km: float = Field(default=0.08, ge=0, le=2)
    cos_phi: float = Field(default=1.0, ge=0.8, le=1)


class FutureProofInput(Model):
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    requests: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=growth.MAX_ROUNDS)
    level: AdoptionLevel = 0.3
    seeds: int = Field(default=5, ge=1, le=10)
    costs: CostInput | None = None



class PlanInput(Model):
    """All connection requests of one area, in arrival order."""
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    requests: tuple[PlanItem, ...] = Field(min_length=1, max_length=planner.MAX_REQUESTS)
    policy: Literal['full_power', 'allow_dimming', 'allow_limits'] = 'full_power'
    costs: CostInput | None = None


class PlanAreaInput(PlanInput):
    """All connection requests of an area, planned feeder by feeder and then checked together."""
    requests: tuple[PlanItem, ...] = Field(min_length=1, max_length=planner.MAX_AREA_REQUESTS)


class PlanDecision(Model):
    id: str = Field(min_length=1, max_length=planner.MAX_ID_LENGTH)
    key: Literal['as_requested', 'dim_14a', 'limit_power', 'reject', 'unresolved']
    delivered_kw: float | None = Field(default=None, ge=0, le=250)


class PlanOneByOne(Model):
    """The solve's one-by-one walk, as planner.compare takes it."""
    total_eur: float = Field(ge=0)
    unresolved: tuple[str, ...] = Field(default=(), max_length=planner.MAX_AREA_REQUESTS)
    joint_fix: bool = False
    # id -> kW one by one delivers; without it the plan's powers cannot be compared and there is no saving.
    delivered_kw: dict[Annotated[str, Field(min_length=1, max_length=planner.MAX_ID_LENGTH)], Annotated[float, Field(ge=0, le=250)]] | None = Field(
        default=None, max_length=planner.MAX_AREA_REQUESTS)


class PlanCheckInput(Model):
    """A plan as the planner edited it, up to a whole area: checked in one joint run, and compared with one by one
    when the solve's one-by-one walk is given."""
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    requests: tuple[PlanItem, ...] = Field(min_length=1, max_length=planner.MAX_AREA_REQUESTS)
    decisions: tuple[PlanDecision, ...] = Field(min_length=1, max_length=planner.MAX_AREA_REQUESTS)
    measures: tuple[Measure, ...] = Field(default=(), max_length=planner.MAX_AREA_MEASURES)
    costs: CostInput | None = None
    one_by_one: PlanOneByOne | None = None


class Repair(Measure):
    """A grid measure of a project's repairs; reason (why it was added) does not change the calculation."""
    reason: Literal['grid', 'requests'] | None = None

    def measure(self):
        return Measure.model_validate(self.model_dump(mode='json', exclude={'reason'}))


class GridHealthInput(Model):
    """The grid with these repairs and zero requests."""
    network_id: str = Field(pattern=NETWORK_PATTERN)
    assumption: Assumption = 'default'
    repairs: tuple[Repair, ...] = Field(default=(), max_length=grid_health_engine.MAX_REPAIRS)


class GridRequest(ConnectionRequest):
    id: str = Field(min_length=1, max_length=planner.MAX_ID_LENGTH)


class GridDecision(Model):
    key: Literal['as_is', 'limit_power', 'dim_14a', 'reject']
    kw: float | None = Field(default=None, ge=0, le=250)


class GridCheckInput(GridHealthInput):
    """Every request at its decided power with the repairs, compared with the grid with the repairs alone."""
    requests: tuple[GridRequest, ...] = Field(min_length=1, max_length=grid_health_engine.MAX_REQUESTS)
    decisions: dict[Annotated[str, Field(min_length=1, max_length=planner.MAX_ID_LENGTH)], GridDecision] = Field(
        default_factory=dict, max_length=grid_health_engine.MAX_REQUESTS)


class DayInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)
    day: Literal['auto', 'winter', 'summer'] = 'auto'
    battery_kwh: float = Field(default=0, ge=0, le=100)
    battery_kw: float = Field(default=0, ge=0, le=50)
    ev_energy_kwh: float = Field(default=30, ge=1, le=150)
    ev_start_hour: float | None = Field(default=None, ge=0, le=23)
    demand_scale: float = Field(default=1, ge=0.5, le=3)
    assumption: Assumption = 'default'   # checked and echoed: a day runs on measured profiles, not on a load range


class BatteryInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)
    day: Literal['auto', 'winter', 'summer'] = 'auto'
    ev_energy_kwh: float = Field(default=30, ge=1, le=150)
    ev_start_hour: float | None = Field(default=None, ge=0, le=23)
    demand_scale: float = Field(default=1, ge=0.5, le=3)
    max_kwh: float = Field(default=40, gt=0, le=100)
    max_kw: float = Field(default=22, gt=0, le=50)


class RuleInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)


class PhaseInput(RuleInput):
    phases: Literal[1, 3] = 1


class ReportInput(RuleInput):
    phases: Literal[1, 3] = 3
    lang: Literal['en', 'de'] = 'en'
    reference: str = Field(default='', max_length=40)
    applicant: str = Field(default='', max_length=80)


class PlanReportInput(Model):
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    plan: dict
    decisions: dict | None = None
    history: list[dict] | None = Field(default=None, max_length=200)
    lang: Literal['en', 'de'] = 'en'
    reference: str | None = Field(default=None, max_length=60)
    edited: bool = False


class ShortCircuitInput(RuleInput):
    settings: ShortCircuitSettings = Field(default_factory=ShortCircuitSettings)


class Registration(Model):
    username: str = Field(min_length=3, max_length=32, pattern=r'^[A-Za-z0-9_.-]+$')
    password: str = Field(min_length=10, max_length=128)


class Credentials(Model):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class ProjectInput(Model):
    name: ProjectName
    state: dict


class ProjectUpdate(Model):
    name: ProjectName | None = None
    state: dict | None = None


SESSION_COOKIE = 'gridform_session'
MAX_STATE_BYTES = 300_000
REPRODUCE_NOTE = 'Studies saved before the six-case update have a different study hash; compare the verdict.'  # engine.assess hashes all six study cases
HOSTING_WAIT_S = 2.0  # a map done within this comes in the first answer; otherwise the route answers 202 at once


# /api/batch takes the grid measures every request is checked on (a project's repairs) as a JSON list in the query.
APPLIED = TypeAdapter(Annotated[tuple[Measure, ...], Field(max_length=MAX_REPAIRS)])


def applied_measures(text):
    if not text:
        return ()
    try:
        # A project's repairs, by the rules health.py checks them by: one tap step and one transformer size at most.
        return tuple(grid_health_engine._repairs(APPLIED.validate_json(text)))
    except ValidationError as exc:
        message = exc.errors()[0]['msg']
    except ValueError as exc:
        message = str(exc)
    raise HTTPException(422, {'code': 'invalid_input', 'message': f'applied must be a JSON list of at most {MAX_REPAIRS} grid measures.',
                              'details': [{'field': 'applied', 'message': message}]})


MAX_JSON_DEPTH = 64  # saved projects nest about five levels; far deeper JSON overruns the response encoder


def no_constants(name):
    raise ValueError(f'{name} is not valid JSON.')


def too_deep(data, limit=MAX_JSON_DEPTH):
    """Whether lists and objects nest deeper than limit, checked without recursion."""
    stack = [(data, 1)]
    while stack:
        value, depth = stack.pop()
        if isinstance(value, (dict, list)):
            if depth > limit:
                return True
            stack.extend((item, depth + 1) for item in (value.values() if isinstance(value, dict) else value))
    return False


class YearInput(Model):
    request: ConnectionRequest
    network_id: str = Field(default='simbench_rural3_v1', pattern=NETWORK_PATTERN)
    existing: tuple[ConnectionRequest, ...] = Field(default=(), max_length=50)
    measures: tuple[Measure, ...] = Field(default=(), max_length=MAX_REPAIRS)
    control: bool = True
    ev_energy_kwh: float = Field(default=30, ge=1, le=150)
    ev_start_hour: float | None = Field(default=None, ge=0, le=23)
    demand_scale: float = Field(default=1, ge=0.5, le=3)


class _BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Refuse request bodies above a per-path cap before any handler reads them, without buffering.

    A declared Content-Length above the cap is refused at once; otherwise the bytes are counted as they
    arrive and the request is cut off at the cap, whatever Content-Length said."""
    TOO_LARGE = json.dumps({'error': {'code': 'too_large', 'message': 'The request is too large.'}}).encode()

    def __init__(self, app, default, caps, prefixes=()):
        # caps: exact paths; prefixes: (path prefix, cap) pairs, used when no exact path matches.
        self.app, self.default, self.caps, self.prefixes = app, default, caps, prefixes

    async def refuse(self, send):
        await send({'type': 'http.response.start', 'status': 413,
                    'headers': [(b'content-type', b'application/json'), (b'content-length', str(len(self.TOO_LARGE)).encode())]})
        await send({'type': 'http.response.body', 'body': self.TOO_LARGE})

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope['path']
        cap = self.caps.get(path) or next((cap for prefix, cap in self.prefixes if path.startswith(prefix)), self.default)
        declared = dict(scope['headers']).get(b'content-length', b'')
        if declared.isdigit() and int(declared) > cap:
            return await self.refuse(send)
        received, exceeded, started = 0, False, False

        async def counted_receive():
            nonlocal received, exceeded
            message = await receive()
            if message['type'] == 'http.request':
                received += len(message.get('body', b''))
                if received > cap:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def guarded_send(message):
            nonlocal started
            if exceeded:
                return  # the handler's answer to the cut-off body is replaced by the 413 below
            started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, guarded_send)
        except _BodyTooLarge:
            pass
        if exceeded and not started:
            await self.refuse(send)


def create_app(db_path=None):
    app = FastAPI(title='GRIDFORM Connect', version=__version__)
    app.state.store = StudyStore(db_path or os.environ.get('GRIDFORM_DB', 'data/studies.sqlite3'))
    app.state.accounts = accounts.AccountStore(app.state.store.path)
    app.state.calculation_lock = Lock()
    app.state.case_jobs = CaseJobs(app.state.store, app.state.calculation_lock)
    app.state.solve_jobs = project_solve.SolveJobs(app.state.calculation_lock)
    # One calculation at a time. A second one waits for its turn instead of being refused at once; it is refused
    # (409 calculation_busy) only if the running one takes longer than calculation_wait_s.
    # At most calculation_max_waiting requests wait at a time, each holding a worker thread; more are refused at once,
    # so waiting calculations can never use up the threads the other routes need.
    try:
        app.state.calculation_wait_s = max(0.0, float(os.environ.get('GRIDFORM_CALC_WAIT_S', '120')))
    except ValueError:
        app.state.calculation_wait_s = 120.0
    app.state.calculation_max_waiting = 8
    app.state.calculation_waiting = 0
    waiting_guard = Lock()

    def take():
        """Sync: blocks the calling thread. From async code call it with run_in_threadpool."""
        lock, wait = app.state.calculation_lock, app.state.calculation_wait_s
        if lock.acquire(blocking=False):
            return True
        if wait <= 0:
            return False
        with waiting_guard:
            if app.state.calculation_waiting >= app.state.calculation_max_waiting:
                return False
            app.state.calculation_waiting += 1
        try:
            return lock.acquire(timeout=wait)
        finally:
            with waiting_guard:
                app.state.calculation_waiting -= 1
    demo = os.environ.get('GRIDFORM_DEMO') == '1'
    secure_cookies = os.environ.get('GRIDFORM_SECURE_COOKIES') == '1'
    # Upload and export routes keep caps above their own limits, so their clearer errors answer first.
    app.add_middleware(BodyLimit, default=1_000_000,
                       caps={'/api/batch': 6_000_000, '/api/networks/import': 6_000_000, '/api/export/xlsx': 9_000_000,
                             '/api/grid-projects/import': gridprojects.FILE_BYTES},
                       prefixes=(('/api/grid-projects/', gridprojects.BODY_BYTES),))

    @app.middleware("http")
    async def scope_workspace(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/") and path not in {"/", "/index.html", "/studio.html", "/classic.html"}:
            return await call_next(request)
        session = request.cookies.get(SESSION_COOKIE)
        user = await run_in_threadpool(app.state.accounts.session_user, session) if session and not demo else None
        visitor = request.cookies.get("gridform_workspace", "")
        new_cookie = user is None and not re.fullmatch(r"[0-9a-f]{64}", visitor)
        if new_cookie:
            visitor = token_hex(32)
        request.state.owner = f"user:{user['id']}" if user else f"browser:{visitor}"
        scope = network.upload_scope.set((app.state.store, request.state.owner, {}))
        try:
            response = await call_next(request)
        finally:
            network.upload_scope.reset(scope)
        response.headers["Cache-Control"] = "private, no-store"
        if new_cookie:
            response.set_cookie("gridform_workspace", visitor, max_age=365 * 86400,
                                httponly=True, samesite="lax", secure=secure_cookies)
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        detail = exc.detail if isinstance(exc.detail, dict) else {'code': 'http_error', 'message': str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={'error': detail})

    @app.exception_handler(gridprojects.ProjectError)
    async def project_error(request, exc):
        return JSONResponse(status_code=exc.status, content={'error': exc.detail})

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        return JSONResponse(status_code=500, content={'error': {'code': 'internal_error', 'message': 'The assessment could not be completed. Check the server and stored data before retrying.'}})

    @app.exception_handler(RequestValidationError)
    async def input_error(request, exc):
        # Never echo arbitrary request bodies, credentials, or NaN values.
        details = [{'field': '.'.join(map(str, e['loc'])), 'message': e['msg'], 'type': e['type']} for e in exc.errors()]
        return JSONResponse(status_code=422, content={'error': {'code': 'invalid_input', 'message': 'Review the indicated input fields.', 'details': details}})

    def find(study_id, owner):
        saved = app.state.store.get(study_id, owner=owner)
        if saved is None:
            raise HTTPException(404, {'code': 'study_not_found', 'message': 'Assessment not found.'})
        return saved

    def run(study, owner, parent_id=None):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            result = engine.assess(study)
            return app.state.store.insert(study.model_dump(mode='json'), result, parent_id, owner=owner)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.get('/api/health')
    def health():
        return {'status': 'ok', 'mode': 'local-single-worker'}

    @app.get('/api/networks')
    def networks():
        return {'networks': network.network_catalog()}

    @app.get('/api/networks/{network_id}')
    def network_info(network_id: str):
        try:
            return network.network_detail(network_id)
        except (ValueError, KeyError) as exc:
            raise HTTPException(404, {'code': 'network_not_found', 'message': 'Supported network not found.'}) from exc

    @app.post('/api/studies', status_code=201)
    def create_study(study: StudyInput, request: Request):
        return run(study, request.state.owner)

    @app.get('/api/studies')
    def studies(request: Request, limit: int = Query(default=20, ge=1, le=100)):
        return {'studies': app.state.store.list(limit, owner=request.state.owner)}

    @app.get('/api/studies/{study_id}/export')
    def export(study_id: str, request: Request):
        record = find(study_id, request.state.owner)
        return Response(json.dumps(record, indent=2, allow_nan=False), media_type='application/json',
            headers={'Content-Disposition': f'attachment; filename="gridform-{record["id"]}.json"'})

    @app.post('/api/studies/{study_id}/reproduce', status_code=201)
    def reproduce(study_id: str, request: Request):
        original = find(study_id, request.state.owner)
        fresh = run(StudyInput.model_validate(original['input']), request.state.owner, original['id'])
        return {'original_id': original['id'], 'study': fresh, 'comparison': {
            'same_study_hash': original['result']['provenance']['study_hash'] == fresh['result']['provenance']['study_hash'],
            'identical_result': original['result'] == fresh['result']},
            'note': REPRODUCE_NOTE}

    @app.get('/api/studies/{study_id}')
    def study(study_id: str, request: Request):
        return find(study_id, request.state.owner)

    def known(network_id):
        if network_id != 'five_house_v1' and not network.is_simbench(network_id) and not network.is_upload(network_id):
            raise HTTPException(404, {'code': 'network_not_found', 'message': 'This network is unavailable in the current workspace.'})
        return network_id
    SAMPLES = {'five_house_v1': 'sample_requests.csv', 'simbench_rural3_v1': 'sample_requests_village.csv',
               'simbench_urban6_v1': 'sample_requests_urban.csv',
               # the 2024 / 2034 scenarios keep the grid and its bus names, so the same samples apply
               **{f'simbench_{grid}_{year}_v1': file for grid, file in (('rural3', 'sample_requests_village.csv'),
                  ('urban6', 'sample_requests_urban.csv')) for year in (2024, 2034)}}

    def run_batch(data, filename, network_id, mode='independent', applied=(), assumption='default'):
        try:
            rows, errors = batch.parse_requests(data, filename, network_id)
        except batch.BatchError as exc:
            raise HTTPException(422, {'code': 'invalid_file', 'message': str(exc)}) from exc
        if not rows:
            raise HTTPException(422, {'code': 'no_valid_requests', 'message': 'No valid request rows were found.', 'details': errors})
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            return batch.run_batch(rows, errors, network_id=network_id, mode=mode, applied=applied,
                                   sweep=grid_health_engine.load_sweep(network_id, assumption))
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/batch')
    async def batch_upload(request: Request, filename: str = Query(max_length=200), network: str = Query('five_house_v1', pattern=NETWORK_PATTERN),
                           mode: Mode = 'independent', applied: str = Query('', max_length=2000), assumption: Assumption = 'default'):
        known(network)
        measures = applied_measures(applied)
        if int(request.headers.get('content-length') or 0) > batch.MAX_BYTES:
            raise HTTPException(422, {'code': 'invalid_file', 'message': 'File is larger than 1 MB.'})
        return await run_in_threadpool(run_batch, await request.body(), filename, network, mode, measures, assumption)

    @app.post('/api/fixes')
    def fix_options(body: FixInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return fixes.fixes_for(body.request, network_id=body.network_id, existing=body.existing, applied=body.applied,
                                   sweep=grid_health_engine.load_sweep(body.network_id, body.assumption))
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/reinforce')
    def reinforce_options(body: ReinforceInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return reinforce.options(body.network_id, body.request, existing=body.existing, applied=body.applied,
                                     costs=body.costs.model_dump(exclude_none=True) if body.costs else None,
                                     sweep=grid_health_engine.load_sweep(body.network_id, body.assumption))
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/growth/scenarios')
    def growth_scenarios(body: GrowthInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return growth.scenarios(body.network_id, levels=body.levels, seeds=body.seeds, charger_kw=body.charger_kw,
                                    costs=body.costs.model_dump(exclude_none=True) if body.costs else None)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/reference-circuit')
    def reference_circuit(body: ReferenceCircuitInput):
        try:
            return reference.circuit(**body.model_dump())
        except reference.Unsupplyable as exc:
            raise HTTPException(422, {'code': 'load_not_supplyable', 'message': str(exc)}) from exc

    @app.post('/api/growth/future-proof')
    def growth_future_proof(body: FutureProofInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return growth.future_proof(body.network_id, requests=body.requests, measures=body.measures, level=body.level,
                                       seeds=body.seeds, costs=body.costs.model_dump(exclude_none=True) if body.costs else None)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    def planned(body, run):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return run([item.model_dump(mode='json') for item in body.requests],
                       body.costs.model_dump(exclude_none=True) if body.costs else None)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/plan/solve')
    def plan_solve(body: PlanInput):
        return planned(body, lambda requests, costs: planner.solve(body.network_id, requests, costs=costs, policy=body.policy))

    @app.post('/api/plan/solve-area')
    def plan_solve_area(body: PlanAreaInput):
        return planned(body, lambda requests, costs: planner.solve_area(body.network_id, requests, costs=costs, policy=body.policy))

    @app.post('/api/plan/check')
    def plan_check(body: PlanCheckInput):
        return planned(body, lambda requests, costs: planner.check(
            body.network_id, requests, [d.model_dump(mode='json') for d in body.decisions],
            [m.model_dump(mode='json') for m in body.measures], costs=costs,
            one_by_one=body.one_by_one.model_dump(mode='json') if body.one_by_one else None))

    def grid_run(body, run):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return run([r.measure() for r in body.repairs])
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/grid-health')
    def grid_health(body: GridHealthInput):
        return grid_run(body, lambda repairs: grid_health_engine.grid_health(body.network_id, body.assumption, repairs))

    @app.post('/api/grid-check')
    def grid_check(body: GridCheckInput):
        return grid_run(body, lambda repairs: grid_health_engine.grid_check(
            body.network_id, body.assumption, repairs, [r.model_dump(mode='json') for r in body.requests],
            {rid: d.model_dump(mode='json') for rid, d in body.decisions.items()}))

    @app.post('/api/plan/sensitivity')
    def plan_sensitivity(body: PlanInput):
        return planned(body, lambda requests, costs: planner.sensitivity(
            {'network_id': body.network_id, 'requests': requests, 'costs': costs, 'policy': body.policy}))

    @app.post('/api/timeseries')
    def day_simulation(body: DayInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return {**timeseries.simulate(body.network_id, body.request, day=body.day, battery_kwh=body.battery_kwh,
                                          battery_kw=body.battery_kw, ev_energy_kwh=body.ev_energy_kwh,
                                          ev_start_hour=body.ev_start_hour, demand_scale=body.demand_scale, existing=body.existing,
                                          measures=body.measures), 'assumption': body.assumption}
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/battery/optimise')
    def battery_optimise(body: BatteryInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return battery.optimise(body.network_id, body.request, day=body.day, demand_scale=body.demand_scale,
                                    ev_energy_kwh=body.ev_energy_kwh, ev_start_hour=body.ev_start_hour, existing=body.existing,
                                    measures=body.measures, max_kwh=body.max_kwh, max_kw=body.max_kw)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/shortcircuit')
    def short_circuit(body: ShortCircuitInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return shortcircuit.check(body.network_id, body.request, existing=body.existing, measures=body.measures, settings=body.settings)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/rules/voltage-change')
    def voltage_change(body: RuleInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return rules4105.voltage_change(body.network_id, body.request, existing=body.existing, measures=body.measures)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/phase')
    def phase(body: PhaseInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return rules4105.phase_check(body.network_id, body.request, phases=body.phases, existing=body.existing, measures=body.measures)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/year')
    def year_simulation(body: YearInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            return year.simulate_year(body.network_id, body.request, control=body.control, demand_scale=body.demand_scale,
                                      ev_energy_kwh=body.ev_energy_kwh, ev_start_hour=body.ev_start_hour,
                                      existing=body.existing, measures=body.measures)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    @app.post('/api/report/pdf')
    def report_pdf_file(body: ReportInput):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            known(body.network_id)
            data = report_pdf.build(body.network_id, body.request, existing=body.existing, measures=body.measures, phases=body.phases,
                                    lang=body.lang, reference=body.reference, applicant=body.applicant)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()
        r = body.request
        return Response(data, media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="gridform-{r.bus_id}-{r.kind}-{r.p_kw:g}kW-{body.lang}.pdf"'})

    @app.post('/api/plan/report/pdf')
    def plan_report_pdf(body: PlanReportInput):
        known(body.network_id)
        try:
            data = report_pdf.build_area(body.plan, decisions=body.decisions, history=body.history, lang=body.lang, reference=body.reference,
                                         edited=body.edited)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'invalid_plan', 'message': str(exc)}) from exc
        return Response(data, media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="gridform-area-plan-{body.network_id}-{body.lang}.pdf"'})

    @app.get('/api/validation')
    def validation_table(recompute: bool = False):
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            return validation.validation(recompute)
        finally:
            app.state.calculation_lock.release()

    app.state.sample_results = {}

    @app.get('/api/batch/sample')
    def batch_sample(network: str = Query('five_house_v1', pattern=NETWORK_PATTERN), mode: Mode = 'independent'):
        # The sample file and the models are fixed, so the result is calculated once per process.
        if network not in SAMPLES:
            raise HTTPException(404, {'code': 'no_sample', 'message': 'There is no sample request list for this network.'})
        if (network, mode) not in app.state.sample_results:
            app.state.sample_results[(network, mode)] = run_batch(
                (Path(__file__).parent / 'web' / SAMPLES[network]).read_bytes(), SAMPLES[network], network, mode)
        return app.state.sample_results[(network, mode)]

    @app.get('/api/networks/{network_id}/topology')
    def network_topology(network_id: str):
        return network.topology(known(network_id))

    @app.get('/api/networks/{network_id}/hosting')
    def network_hosting(network_id: str):
        # Calculated in the background, outside the calculation lock: other calculations go on meanwhile.
        known(network_id)
        try:
            result = hosting.hosting_capacity(network_id, wait=HOSTING_WAIT_S)
        except RuntimeError as exc:
            raise HTTPException(500, {'code': 'hosting_failed', 'message': f'The capacity map could not be calculated: {exc}'}) from exc
        if result is None:
            return JSONResponse(status_code=202, content={'status': 'computing', 'network_id': network_id, 'message': hosting.COMPUTING})
        return result

    @app.post('/api/networks/import')
    async def network_import(request: Request, filename: str = Query(max_length=200), preview: bool = False):
        same_origin(request)
        if demo:
            raise HTTPException(403, {'code': 'import_off', 'message': 'Network import is switched off in this demo.'})
        if int(request.headers.get('content-length') or 0) > imports.MAX_BYTES:
            raise HTTPException(422, {'code': 'invalid_file', 'message': 'Files up to 5 MB are accepted.'})
        data = await request.body()
        if not await run_in_threadpool(take):      # take() blocks; never on the event loop
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            network_id, rows = await run_in_threadpool(imports.import_network, data, filename, preview=preview)
        except imports.ImportRejected as exc:
            return JSONResponse(status_code=422, content={'error': {'code': 'import_rejected', 'message': str(exc), 'report': exc.report}})
        except ValueError as exc:
            raise HTTPException(422, {'code': 'import_unavailable', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()
        return {'id': network_id, 'name': filename if preview else network.topology(network_id)['name'], 'report': rows}

    @app.post('/api/networks/imported/{model_id}/accept')
    def accept_import(request: Request, model_id: str):
        same_origin(request)
        if demo or not app.state.store.accept_model(request.state.owner, model_id):
            raise HTTPException(404, "Imported model unavailable.")
        return network.network_detail(model_id)

    @app.get('/api/networks/imported/{model_id}/exchange')
    def exchange_import(request: Request, model_id: str, format: Literal['json', 'receipt'] = 'json'):
        model = app.state.store.get_model(request.state.owner, model_id)
        if demo or model is None:
            raise HTTPException(404, "Imported model unavailable.")
        body = model[0] if format == 'json' else json.dumps(model[1], indent=2)
        return Response(body, media_type='application/json', headers={
            'Content-Disposition': f'attachment; filename="{model_id}-{format}.json"'})

    @app.get('/api/networks/imported/list')
    def imported_list():
        return {'networks': network.uploaded_networks()}

    @app.post('/api/export/xlsx')
    async def export_xlsx(request: Request):
        if int(request.headers.get('content-length') or 0) > 8_000_000:
            raise HTTPException(422, {'code': 'too_large', 'message': 'The result is too large to export.'})
        try:
            body = json.loads(await request.body())
            known(body['meta']['network'])
            data = report.build_xlsx(body)
        except HTTPException:
            raise
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise HTTPException(422, {'code': 'invalid_result', 'message': 'This is not a result from this server.'}) from exc
        return Response(data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': 'attachment; filename="gridform-connection-check.xlsx"'})


    def same_origin(request: Request):
        origin = request.headers.get('origin')
        if origin is not None and urlsplit(origin).netloc != request.headers.get('host'):
            raise HTTPException(403, {'code': 'cross_site', 'message': 'This request came from another site. It was blocked.'})

    def accounts_on():
        if demo:
            raise HTTPException(403, {'code': 'accounts_off', 'message': 'Accounts are switched off in this demo.'})

    def signed_in(request: Request):
        token = request.cookies.get(SESSION_COOKIE)
        return app.state.accounts.session_user(token) if token and not demo else None

    def require_user(user=Depends(signed_in)):
        if user is None:
            raise HTTPException(401, {'code': 'sign_in_required', 'message': 'Sign in to save and open projects.'})
        return user

    def start_session(response, user_id):
        response.set_cookie(SESSION_COOKIE, app.state.accounts.open_session(user_id), max_age=accounts.SESSION_DAYS * 86400,
                            path='/', httponly=True, samesite='lax', secure=secure_cookies)

    async def read_json(request, model, limit=2 * MAX_STATE_BYTES):
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise HTTPException(422, {'code': 'too_large', 'message': 'The project is larger than 300 kB.'})
            chunks.append(chunk)
        # Parsing and validating a project file of several MB takes a while: never on the event loop.
        return await run_in_threadpool(parse_json, b''.join(chunks), model)

    def parse_json(body, model):
        try:
            data = json.loads(body, parse_constant=no_constants)
            if too_deep(data):
                raise ValueError('The project nests too deeply.')
        except (ValueError, RecursionError) as exc:
            raise HTTPException(422, {'code': 'invalid_input', 'message': 'Send the project as JSON.'}) from exc
        try:
            return model.model_validate(data)
        except ValidationError as exc:
            raise RequestValidationError([{**e, 'loc': ('body', *e['loc'])} for e in exc.errors()]) from exc

    def encode_state(state):
        try:
            data = json.dumps(state, allow_nan=False, separators=(',', ':'), ensure_ascii=False).encode()
        except UnicodeEncodeError as exc:  # a lone surrogate such as "\ud800" has no UTF-8 form
            raise HTTPException(422, {'code': 'invalid_input', 'message': 'Send the project as JSON.'}) from exc
        if len(data) > MAX_STATE_BYTES:
            raise HTTPException(422, {'code': 'too_large', 'message': 'The project is larger than 300 kB.'})
        return data.decode()

    def project_not_found():
        return HTTPException(404, {'code': 'project_not_found', 'message': 'Project not found.'})

    @app.get('/api/auth/me')
    def me(user=Depends(signed_in)):
        return {'user': {'username': user['username']} if user else None, 'accounts': not demo}

    @app.post('/api/auth/register', status_code=201, dependencies=[Depends(accounts_on), Depends(same_origin)])
    def register(body: Registration, response: Response):
        username = body.username.lower()
        user_id = app.state.accounts.register(username, body.password)
        if user_id is None:
            raise HTTPException(409, {'code': 'username_taken', 'message': 'This username is taken. Choose another one.'})
        start_session(response, user_id)
        return {'user': {'username': username}}

    @app.post('/api/auth/login', dependencies=[Depends(accounts_on), Depends(same_origin)])
    def login(body: Credentials, request: Request, response: Response):
        username = body.username.lower()
        try:
            user_id = app.state.accounts.login(username, body.password)
        except accounts.Throttled:
            raise HTTPException(429, {'code': 'too_many_attempts', 'message': 'Too many failed sign-ins. Try again in 10 minutes.'}) from None
        if user_id is None:
            raise HTTPException(401, {'code': 'sign_in_failed', 'message': 'Wrong username or password.'})
        if request.cookies.get(SESSION_COOKIE):
            app.state.accounts.close_session(request.cookies[SESSION_COOKIE])
        start_session(response, user_id)
        return {'user': {'username': username}}

    @app.post('/api/auth/logout', dependencies=[Depends(same_origin)])
    def logout(request: Request, response: Response):
        if request.cookies.get(SESSION_COOKIE):
            app.state.accounts.close_session(request.cookies[SESSION_COOKIE])
        response.delete_cookie(SESSION_COOKIE, path='/', httponly=True, samesite='lax', secure=secure_cookies)
        return {'user': None}

    @app.get('/api/projects', dependencies=[Depends(accounts_on)])
    def projects(user=Depends(require_user)):
        return {'projects': app.state.accounts.list_projects(user['id'])}

    @app.post('/api/projects', status_code=201, dependencies=[Depends(accounts_on), Depends(same_origin)])
    async def create_project(request: Request, user=Depends(require_user)):
        body = await read_json(request, ProjectInput)
        saved = app.state.accounts.create_project(user['id'], body.name, encode_state(body.state), body.state)
        if saved is None:
            raise HTTPException(422, {'code': 'too_many_projects', 'message': f'You can keep up to {accounts.MAX_PROJECTS} projects. Delete one to save a new one.'})
        return saved

    @app.get('/api/projects/{project_id}', dependencies=[Depends(accounts_on)])
    def project(project_id: str, user=Depends(require_user)):
        saved = app.state.accounts.get_project(user['id'], project_id)
        if saved is None:
            raise project_not_found()
        return saved

    @app.put('/api/projects/{project_id}', dependencies=[Depends(accounts_on), Depends(same_origin)])
    async def update_project(project_id: str, request: Request, user=Depends(require_user)):
        body = await read_json(request, ProjectUpdate)
        if body.name is None and body.state is None:
            raise HTTPException(422, {'code': 'nothing_to_update', 'message': 'Send a new name or a new state.'})
        saved = app.state.accounts.update_project(user['id'], project_id, body.name,
                                                  None if body.state is None else encode_state(body.state), body.state)
        if saved is None:
            raise project_not_found()
        return saved

    @app.delete('/api/projects/{project_id}', status_code=204, dependencies=[Depends(accounts_on), Depends(same_origin)])
    def delete_project(project_id: str, user=Depends(require_user)):
        if not app.state.accounts.delete_project(user['id'], project_id):
            raise project_not_found()
        return Response(status_code=204)

    grid_projects = gridprojects.GridProjectStore(app.state.accounts)
    # The body caps of these routes are set in BodyLimit above; read_json does not cut them shorter.
    async def read_project_json(request, model):
        return await read_json(request, model, limit=gridprojects.FILE_BYTES)

    writes = [Depends(accounts_on), Depends(same_origin)]

    @app.get('/api/grid-projects', dependencies=[Depends(accounts_on)])
    def grid_project_list(user=Depends(require_user)):
        return {'projects': grid_projects.list(user['id'])}

    @app.post('/api/grid-projects', status_code=201, dependencies=writes)
    async def grid_project_create(request: Request, user=Depends(require_user)):
        body = await read_project_json(request, gridprojects.NewProject)
        return await run_in_threadpool(grid_projects.create, user['id'], body)

    @app.post('/api/grid-projects/import', status_code=201, dependencies=writes)
    async def grid_project_import(request: Request, user=Depends(require_user)):
        body = await read_project_json(request, gridprojects.ProjectFile)
        return await run_in_threadpool(grid_projects.import_file, user['id'], body)

    @app.get('/api/grid-projects/demos', dependencies=[Depends(accounts_on)])
    def grid_project_demos():
        return {'demos': [{'id': key, 'name': file['project']['name'], 'network_id': file['project']['network_id'],
                           'assumption': file['project']['assumption'], 'steps': len(file['versions'][-1]['state']['steps']),
                           'request_count': len(file['versions'][-1]['state']['requests']),
                           'finalized': file['versions'][-1]['state']['finalized'],
                           'total_cost_eur': project_report._cost(file['versions'][-1]['state']['repairs'])}
                          for key, file in gridprojects.demo_files().items()]}

    @app.post('/api/grid-projects/demos/{demo_id}', status_code=201, dependencies=writes)
    def grid_project_demo_copy(demo_id: str, user=Depends(require_user)):
        file = gridprojects.demo_files().get(demo_id)
        if file is None:
            raise gridprojects.ProjectError(404, 'demo_not_found', 'Demo project not found.')
        return grid_projects.import_file(user['id'], gridprojects.ProjectFile.model_validate(file))

    @app.get('/api/grid-projects/{project_id}', dependencies=[Depends(accounts_on)])
    def grid_project(project_id: str, user=Depends(require_user)):
        return grid_projects.get(user['id'], project_id)

    @app.get('/api/grid-projects/{project_id}/versions/{n}', dependencies=[Depends(accounts_on)])
    def grid_project_version(project_id: str, n: VersionN, user=Depends(require_user)):
        return grid_projects.version(user['id'], project_id, n)

    def finalize_check(user_id, project_id, body):
        """A save that finalizes the project (a finalized state on the current version, which is not finalized) is
        refused with 409 not_solved unless the state's final check finished and adds no new or worse problem. The
        browser offers Finalize at any time, so this is the gate."""
        if not body.state.finalized:
            return
        current = grid_projects.get(user_id, project_id)
        if body.base != current['project']['version'] or current['state']['finalized']:
            return  # add_version refuses it: stale_version or finalized
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            final = project_report._outcome(body.state.model_dump(mode='json'), {})
        except ValueError as exc:
            final = {'unresolved': True, 'reason': f'The final check could not be calculated: {exc}', 'problems': []}
        finally:
            app.state.calculation_lock.release()
        if final['unresolved']:
            raise gridprojects.ProjectError(409, 'not_solved', 'The project cannot be finalized: its final check did not '
                                            f'finish. {final["reason"]}', unresolved=True, reason=final['reason'])
        open_problems = sum(p['status'] in ('new', 'worse') for p in final['problems'])
        if open_problems:
            raise gridprojects.ProjectError(409, 'not_solved', 'The project cannot be finalized: with all requests together '
                                            f'the final check has {open_problems} new or worse '
                                            f'problem{"s" if open_problems > 1 else ""}. Solve them first.',
                                            unresolved=False, reason=None)

    @app.post('/api/grid-projects/{project_id}/versions', status_code=201, dependencies=writes)
    async def grid_project_save(project_id: str, request: Request, user=Depends(require_user)):
        body = await read_project_json(request, gridprojects.NewVersion)
        await run_in_threadpool(finalize_check, user['id'], project_id, body)
        return await run_in_threadpool(grid_projects.add_version, user['id'], project_id, body)

    @app.post('/api/grid-projects/{project_id}/restore/{n}', status_code=201, dependencies=writes)
    def grid_project_restore(project_id: str, n: VersionN, base: int | None = Query(None, ge=0), user=Depends(require_user)):
        return grid_projects.restore(user['id'], project_id, n, base)

    @app.delete('/api/grid-projects/{project_id}', status_code=204, dependencies=writes)
    def grid_project_delete(project_id: str, user=Depends(require_user)):
        grid_projects.delete(user['id'], project_id)
        return Response(status_code=204)

    @app.patch('/api/grid-projects/{project_id}', dependencies=writes)
    async def grid_project_rename(project_id: str, request: Request, user=Depends(require_user)):
        body = await read_project_json(request, gridprojects.Rename)
        return await run_in_threadpool(grid_projects.rename, user['id'], project_id, body.name)

    # "Solve these problems": a background job solves the project's undecided requests together; apply-plan saves one
    # of its plans as one new version. A result is out of date once the project's inputs differ from the job's.
    def solve_state_of(user, project_id):
        detail = grid_projects.get(user['id'], project_id)
        state = gridprojects.ProjectState.model_validate(detail['state'])
        if state.finalized:
            raise gridprojects.ProjectError(409, 'finalized', 'The project is finalized. Reopen it to change it.')
        return detail['project']['version'], state

    @app.post('/api/grid-projects/{project_id}/solve', status_code=202, dependencies=writes)
    async def grid_project_solve(project_id: str, request: Request, user=Depends(require_user)):
        body = await read_project_json(request, SolveStart)

        def start():
            current, state = solve_state_of(user, project_id)
            if body.version != current:
                raise gridprojects.ProjectError(409, 'stale_version', f'Version {current} was saved after version '
                                                f'{body.version}. Reload the project.', current=current)
            try:
                job = app.state.solve_jobs.submit(user['id'], project_id, current, state, network.upload_scope.get(),
                                                    body.reopen)
            except ValueError as exc:
                raise gridprojects.ProjectError(422, 'cannot_solve', str(exc)) from exc
            except OverflowError as exc:
                raise gridprojects.ProjectError(429, 'solve_queue_full', str(exc)) from exc
            return {'job': job}
        return await run_in_threadpool(start)

    @app.get('/api/grid-projects/{project_id}/solve/{job}', dependencies=[Depends(accounts_on)])
    def grid_project_solve_job(project_id: str, job: str, user=Depends(require_user)):
        grid_projects.get(user['id'], project_id)
        return app.state.solve_jobs.get(user['id'], project_id, job)

    @app.delete('/api/grid-projects/{project_id}/solve/{job}', dependencies=writes)
    def grid_project_solve_cancel(project_id: str, job: str, user=Depends(require_user)):
        grid_projects.get(user['id'], project_id)
        return app.state.solve_jobs.cancel(user['id'], project_id, job)

    @app.post('/api/grid-projects/{project_id}/apply-plan', status_code=201, dependencies=writes)
    async def grid_project_apply_plan(project_id: str, request: Request, user=Depends(require_user)):
        body = await read_project_json(request, ApplyPlan)

        def apply():
            _, state = solve_state_of(user, project_id)
            job = app.state.solve_jobs.get(user['id'], project_id, body.job)
            if job['state'] != 'done':
                raise gridprojects.ProjectError(409, 'job_not_done', job.get('error') or f'The solve is {job["state"]}.')
            if project_solve.input_hash(state) != job['input_hash']:
                raise gridprojects.ProjectError(409, 'stale_result', 'The project changed after this solve. Solve again.')
            plans = job['result'].get(body.group) or []
            if body.plan >= len(plans):
                raise gridprojects.ProjectError(422, 'plan_not_found', 'That plan is not in this solve result.')
            try:
                new = project_solve.apply_plan(state, plans[body.plan])
            except ValueError as exc:
                raise gridprojects.ProjectError(422, 'cannot_apply', str(exc)) from exc
            return grid_projects.add_version(user['id'], project_id, gridprojects.NewVersion(
                base=body.base, note=new.steps[-1].title, state=new))
        return await run_in_threadpool(apply)

    def project_results(user, project_id, version):
        """The results of a version of the project (default: the newest), recomputed on the server."""
        _, file = grid_projects.export(user['id'], project_id, __version__)
        if version is not None and not 0 <= version < len(file['versions']):
            raise gridprojects.ProjectError(404, 'version_not_found', 'Version not found.')
        if not take():
            raise HTTPException(409, {'code': 'calculation_busy', 'message': 'A calculation is running. Try again when it completes.'})
        try:
            return project_report.results(file, version)
        except ValueError as exc:
            raise HTTPException(422, {'code': 'unsupported_study', 'message': str(exc)}) from exc
        finally:
            app.state.calculation_lock.release()

    def project_file_name(res, suffix):
        return f'{gridprojects.slug(res["project"]["name"])}-v{res["version"]}{suffix}'

    @app.get('/api/grid-projects/{project_id}/results', dependencies=[Depends(accounts_on)])
    def grid_project_results(project_id: str, version: int | None = None, user=Depends(require_user)):
        return project_report.summary_json(project_results(user, project_id, version))

    @app.get('/api/grid-projects/{project_id}/report.pdf', dependencies=[Depends(accounts_on)])
    def grid_project_report(project_id: str, lang: Literal['en', 'de'] = 'en', version: int | None = None, user=Depends(require_user)):
        res = project_results(user, project_id, version)
        return Response(project_report.build_pdf(res, lang), media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="{project_file_name(res, f"-report-{lang}.pdf")}"'})

    @app.get('/api/grid-projects/{project_id}/results.xlsx', dependencies=[Depends(accounts_on)])
    def grid_project_xlsx(project_id: str, version: int | None = None, user=Depends(require_user)):
        res = project_results(user, project_id, version)
        return Response(project_report.build_xlsx(res), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="{project_file_name(res, "-results.xlsx")}"'})

    @app.get('/api/grid-projects/{project_id}/export', dependencies=[Depends(accounts_on)])
    def grid_project_export(project_id: str, user=Depends(require_user)):
        filename, file = grid_projects.export(user['id'], project_id, __version__)
        return JSONResponse(file, headers={'Content-Disposition': f'attachment; filename="{filename}"'})

    @app.get('/api/planning-cases')
    def planning_cases(request: Request):
        return app.state.case_jobs.recent(request.state.owner)

    @app.post('/api/planning-cases', status_code=202, dependencies=[Depends(same_origin)])
    def start_case(body: ChargingCase, request: Request):
        known(body.network_id)
        if body.bus_id not in network.connection_buses(body.network_id):
            raise HTTPException(422, "Choose a connection point on the selected network.")
        try:
            job = app.state.case_jobs.submit(request.state.owner, body)
        except ValueError as exc:
            raise HTTPException(429, str(exc)) from exc
        return {"id": job}

    def check_job(record):
        if record is None:
            raise HTTPException(404, "Study run unavailable.")
        return record

    @app.get('/api/planning-cases/compare')
    def compare_cases(request: Request, ids: str = Query(max_length=200)):
        chosen = list(dict.fromkeys(part.strip() for part in ids.split(',') if part.strip()))
        if not 2 <= len(chosen) <= 3:
            raise HTTPException(422, "Choose two or three different study runs to compare.")
        records = [check_job(app.state.case_jobs.get(request.state.owner, job)) for job in chosen]
        if any(record['state'] != 'completed' for record in records):
            raise HTTPException(422, "Only completed study runs can be compared.")
        return {'cases': [app.state.case_jobs.summary(record) for record in records]}

    @app.get('/api/planning-cases/{job}')
    def case_details(job: str, request: Request):
        return check_job(app.state.case_jobs.get(request.state.owner, job))

    @app.get('/api/planning-cases/{job}/report.pdf')
    def case_report_pdf(job: str, request: Request, lang: Literal['de', 'en'] = 'de', reference: str | None = Query(default=None, max_length=120)):
        record = check_job(app.state.case_jobs.get(request.state.owner, job))
        if record['state'] != 'completed':
            raise HTTPException(409, "The report needs a completed study.")
        data = report_pdf.build_case(record, lang=lang, reference=reference or None)
        return Response(data, media_type='application/pdf', headers={
            'Content-Disposition': f'attachment; filename="gridform-netzanschlussstudie-{record["id"][:8]}-{lang}.pdf"'})

    @app.post('/api/planning-cases/{job}/cancel', dependencies=[Depends(same_origin)])
    def cancel_case(job: str, request: Request):
        return check_job(app.state.case_jobs.cancel(request.state.owner, job))

    @app.post('/api/planning-cases/{job}/review', dependencies=[Depends(same_origin)])
    def review_case(job: str, body: CaseReview, request: Request, user=Depends(signed_in)):
        if len(body.note.strip()) < 3:
            raise HTTPException(422, "Enter a review note.")
        record = check_job(app.state.case_jobs.review(request.state.owner, job, user['username'] if user else 'Local reviewer', body))
        if record['state'] != 'completed':
            raise HTTPException(409, "Review requires a completed study.")
        return record

    @app.post('/api/planning-cases/{job}/decision', dependencies=[Depends(same_origin)])
    def decide_case(job: str, body: CaseDecision, request: Request, user=Depends(signed_in)):
        try:
            record = app.state.case_jobs.decide(request.state.owner, job, user['username'] if user else 'Local reviewer', body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return check_job(record)

    web = Path(__file__).parent / 'web'
    web.mkdir(exist_ok=True)
    app.mount('/', StaticFiles(directory=web, html=True), name='workspace')
    return app
