"""SQLite-backed jobs for the local planning workspace and append-only review notes and decisions."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4
from time import monotonic

from . import network, planning_case


def now():
    return datetime.now(timezone.utc).isoformat()


class CaseJobs:
    def __init__(self, store, calculation_lock):
        self.store = store
        self.lock = calculation_lock
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gridform-case")
        with store._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS case_jobs (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, state TEXT NOT NULL, started TEXT NOT NULL,
                input TEXT NOT NULL, result TEXT, error TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS case_reviews (
                id INTEGER PRIMARY KEY, job TEXT NOT NULL REFERENCES case_jobs(id),
                created TEXT NOT NULL, actor TEXT NOT NULL, decision TEXT NOT NULL, note TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS case_decisions (
                id INTEGER PRIMARY KEY, job TEXT NOT NULL REFERENCES case_jobs(id), created TEXT NOT NULL,
                actor TEXT NOT NULL, stage TEXT NOT NULL, option TEXT NOT NULL, note TEXT)""")
            db.execute("""UPDATE case_jobs SET state='failed', error='Server restarted. Run the study again.'
                          WHERE state IN ('queued','running')""")

    def submit(self, owner, spec):
        job = uuid4().hex
        with self.store._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            pending = db.execute("SELECT owner FROM case_jobs WHERE state IN ('queued','running')").fetchall()
            if len(pending) >= 8 or sum(row["owner"] == owner for row in pending) >= 2:
                raise ValueError("The planning queue is full. Wait for one of the current studies to finish.")
            db.execute("INSERT INTO case_jobs VALUES (?,?, 'queued', ?, ?, NULL, NULL)",
                       (job, owner, now(), spec.model_dump_json()))
        self.worker.submit(self._run, owner, job, spec)
        return job

    def recent(self, owner):
        with self.store._connect() as db:
            runs = [dict(row) for row in db.execute(
                """SELECT id, state, started, json_extract(input, '$.label') AS label FROM case_jobs
                   WHERE owner=? ORDER BY started DESC LIMIT 15""", (owner,))]
            for run in runs:
                run["decision"] = self._decisions(db, run["id"])["latest"]
        return runs

    @staticmethod
    def _decisions(db, job):
        history = [dict(row) for row in db.execute(
            "SELECT created, actor, stage, option, note FROM case_decisions WHERE job=? ORDER BY id", (job,))]
        latest = {"today": None, "future": None}
        for entry in history:
            latest[entry["stage"]] = entry
        return {"latest": latest, "history": history}

    def get(self, owner, job):
        with self.store._connect() as db:
            row = db.execute("SELECT id,state,started,input,result,error FROM case_jobs WHERE owner=? AND id=?",
                             (owner, job)).fetchone()
            if row is None:
                return None
            out = dict(row)
            for key in ("input", "result"):
                if out[key] is not None:
                    out[key] = json.loads(out[key])
            out["reviews"] = [dict(note) for note in db.execute(
                "SELECT created, actor, decision, note FROM case_reviews WHERE job=? ORDER BY id", (job,))]
            out["decisions"] = self._decisions(db, job)
        return out

    def cancel(self, owner, job):
        with self.store._connect() as db:
            db.execute("""UPDATE case_jobs SET state='cancelled' WHERE owner=? AND id=?
                          AND state IN ('queued','running')""", (owner, job))
        return self.get(owner, job)

    def review(self, owner, job, actor, note):
        with self.store._connect() as db:
            db.execute("""INSERT INTO case_reviews (job, created, actor, decision, note)
                SELECT id, ?, ?, ?, ? FROM case_jobs WHERE owner=? AND id=? AND state='completed'""",
                (now(), actor, note.decision, note.note.strip(), owner, job))
        return self.get(owner, job)

    def decide(self, owner, job, actor, choice):
        """Append a decision. Returns None for an unknown run; raises ValueError for one that cannot take it."""
        record = self.get(owner, job)
        if record is None:
            return None
        if record["state"] != "completed":
            raise ValueError("A decision requires a completed study.")
        stages = {stage["stage"]: stage for stage in record["result"].get("stages", [])}
        if choice.option not in {option["option"] for option in stages.get(choice.stage, {}).get("options", [])}:
            raise ValueError("Choose an option that this study evaluated for that stage.")
        note = (choice.note or "").strip() or None
        with self.store._connect() as db:
            db.execute("INSERT INTO case_decisions (job, created, actor, stage, option, note) VALUES (?,?,?,?,?,?)",
                       (job, now(), actor, choice.stage, choice.option, note))
        return self.get(owner, job)

    @staticmethod
    def summary(record):
        """A side-by-side projection of a stored run; fields that older runs lack are null."""
        result = record["result"]
        return {"id": record["id"], "started": record["started"], "label": record["input"].get("label"),
                "input": record["input"], "input_provenance": result.get("input_provenance"),
                "baseline_binding": result.get("baseline", {}).get("binding"),
                "stages": [{"stage": stage["stage"], "vehicles": stage.get("vehicles"),
                            "binding": stage.get("binding"), "recommendation": stage.get("recommendation"),
                            "options": [{"option": option["option"], "status": option.get("grid", {}).get("status"),
                                         "binding": option.get("binding"), "power_kw": option.get("power_kw"),
                                         "delivered_kwh_per_car": option.get("delivered_kwh_per_car"),
                                         "service_met": option.get("service_met"),
                                         "investment_eur": option.get("investment_eur")}
                                        for option in stage.get("options", [])]}
                           for stage in result.get("stages", [])],
                "decision": record["decisions"]["latest"]}

    def _run(self, owner, job, spec):
        with self.lock:
            with self.store._connect() as db:
                changed = db.execute("UPDATE case_jobs SET state='running' WHERE id=? AND state='queued'", (job,))
                if changed.rowcount == 0:
                    return
            scope = network.upload_scope.set((self.store, owner, {}))
            try:
                started = monotonic()

                def cancelled():
                    if monotonic() - started > 120:
                        raise TimeoutError("Study timed out between scenario groups.")
                    with self.store._connect() as db:
                        return db.execute("SELECT state FROM case_jobs WHERE id=?", (job,)).fetchone()[0] != "running"

                result = json.dumps(planning_case.compare(spec, cancelled), allow_nan=False)
                with self.store._connect() as db:
                    db.execute("UPDATE case_jobs SET state='completed', result=? WHERE id=? AND state='running'", (result, job))
            except InterruptedError:
                return
            except TimeoutError as exc:
                with self.store._connect() as db:
                    db.execute("UPDATE case_jobs SET state='failed', error=? WHERE id=? AND state='running'",
                               (str(exc), job))
            except Exception:
                logging.getLogger(__name__).exception("Charging case %s failed", job)
                with self.store._connect() as db:
                    db.execute("""UPDATE case_jobs SET state='failed', error='Calculation failed. Review the selected grid and inputs.'
                                  WHERE id=? AND state='running'""", (job,))
            finally:
                network.upload_scope.reset(scope)
