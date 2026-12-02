# Deployment

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
python -m pip install -e '.[test]'
python -m uvicorn gridform.api:create_app --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Health check: `curl localhost:8000/api/health`.

## Run with Docker

```bash
docker build -t gridform-connect .
docker run --rm -p 8000:8000 -v gridform-data:/data gridform-connect
```

The image runs as a non-root user and keeps the database in `/data` (`GRIDFORM_DB=/data/studies.sqlite3`). If `$PORT` is set, the server listens on it. **Docker build not verified:** the Docker daemon was not available where this file was written, so the Dockerfile has not been built or run yet.

## Put the public demo on a host

`render.yaml` describes one web service built from the `Dockerfile`, with `GRIDFORM_DEMO=1` and `GRIDFORM_SECURE_COOKIES=1`. On Render: New, Blueprint, pick the repository. Any host that builds a Dockerfile and sets `$PORT` works the same way. The 3D view loads three.js from a CDN, so visitors need internet access.

## What demo mode switches off

`GRIDFORM_DEMO=1` switches off accounts and network import. On a public site, anyone could otherwise create accounts and upload network files to your server. Everything else works.

`GRIDFORM_SECURE_COOKIES=1` marks session cookies as secure. Set it when the site is served over HTTPS.

## One worker only

Run exactly one worker. The service does one calculation at a time (a second request gets "calculation busy"), and the study history is one SQLite file. More workers would not share that lock. Solve jobs queue in this process and persist their status and results in SQLite. Other calculations respond with “calculation busy” when the solver is occupied.

## Push to GitHub

Create a new empty repository on GitHub (no README, no licence), then:

```bash
git remote add origin https://github.com/<your-username>/gridform-connect.git
git branch -M main
git push -u origin main
```

## Licence

No licence file is included yet. The author must choose one before publishing. Without a licence, others have no right to reuse the code. Network data from SimBench has its own terms; see `THIRD_PARTY_NOTICES.md`.
