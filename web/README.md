# OMRChecker Web

A web frontend for [OMRChecker](../README.md). Users log in, upload scanned OMR
images together with a template, the batch is queued and processed by OMRChecker
in the background, and the generated CSVs can be downloaded.

- **Frontend:** React + Vite SPA (`frontend/`)
- **Backend:** FastAPI JSON API (`backend/`)
- **Auth:** Multi-user, JWT tokens, passwords hashed with bcrypt
- **Database:** MongoDB (users + batch metadata)
- **Queue:** Celery + Redis (one batch = one task; the worker shells out to
  OMRChecker's `main.py`)
- **Config:** everything via `.env` files — nothing is hard-coded

This folder is self-contained; it does not modify the OMRChecker source. The
worker invokes `python main.py -i <input> -o <output>` against the repo root
(configurable via `OMRCHECKER_ROOT`).

## How it works

```
Browser (React SPA)
   │  login / upload images + template.json
   ▼
FastAPI backend ──► MongoDB (users, batches)
   │  enqueue task
   ▼
Redis ──► Celery worker ──► OMRChecker (main.py) ──► CSV files
                                                        │
Browser ◄──────────── download CSV / zip ◄─────────────┘
```

Each batch gets its own directory under `STORAGE_DIR`:

```
storage/<user_id>/<batch_id>/
  input/   uploaded images + template.json (+ config.json / evaluation.json)
  output/  CSVs produced by OMRChecker
```

## Deploying on a server (nginx, no Docker)

For a production install directly on a Linux server — nginx serving the built
frontend and reverse-proxying the API, with `omrchecker-api` and
`omrchecker-worker` running under systemd — see **[DEPLOYMENT.md](DEPLOYMENT.md)**.
Ready-to-edit unit files and an nginx site live in [`deploy/`](deploy/).

## Quick start (Docker, optional)

For a quick local trial, Docker Compose runs the entire stack (Mongo, Redis,
backend, worker, frontend) in one command. This is optional — skip it if you're
deploying with nginx per the guide above.

```bash
cd web
cp backend/.env.example backend/.env   # then edit JWT_SECRET
docker compose up --build
```

Open **http://localhost:5173**, register an account, and upload a batch.

> The backend image is built from the **repo root** so it contains both the web
> backend and the OMRChecker source. The `worker` and `backend` services share
> the same image and a `storage` volume.

## Local development (without Docker)

You need MongoDB and Redis running locally (or point the `.env` at remote ones).

**1. Backend**

```bash
cd web/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Also install OMRChecker's own deps so the worker can run it:
pip install -r ../../requirements.txt
cp .env.example .env        # edit as needed

uvicorn app.main:app --reload --port 8000
```

**2. Celery worker** (separate terminal, same venv, from `web/backend`)

```bash
celery -A app.celery_app worker --loglevel=info
```

**3. Frontend** (separate terminal)

```bash
cd web/frontend
cp .env.example .env
npm install
npm run dev
```

Open the URL Vite prints (default **http://localhost:5173**). The dev server
proxies `/api` to the backend at `VITE_API_PROXY`.

## Configuration

All settings live in `.env` files (see the `.env.example` in each folder).

### `backend/.env`

| Variable | Default | Description |
| --- | --- | --- |
| `API_PREFIX` | `/api` | URL prefix for all API routes |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed frontend origins |
| `JWT_SECRET` | `change-me-in-production` | **Change this.** Signs auth tokens |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Token lifetime |
| `MONGODB_URI` | `mongodb://localhost:27017` | MongoDB connection string |
| `MONGODB_DB` | `omrchecker` | Database name |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | Redis broker |
| `CELERY_RESULT_BACKEND` | `redis://localhost:6379/1` | Celery results store |
| `OMRCHECKER_ROOT` | auto (repo root) | Folder containing OMRChecker's `main.py` |
| `STORAGE_DIR` | `<root>/web/storage` | Where uploads + outputs are stored |
| `PROCESS_TIMEOUT_SECONDS` | `1800` | Max runtime per batch |
| `MAX_UPLOAD_SIZE_MB` | `50` | Per-file upload limit |
| `ALLOWED_IMAGE_EXTENSIONS` | `png,jpg,jpeg` | Accepted image types |

### `frontend/.env`

| Variable | Default | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `/api` | Base URL for API calls |
| `VITE_PORT` | `5173` | Dev server port |
| `VITE_API_PROXY` | `http://localhost:8000` | Dev proxy target for `/api` |

## API reference

All routes are prefixed with `API_PREFIX` (default `/api`). Authenticated routes
need an `Authorization: Bearer <token>` header.

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/auth/register` | Create account, returns a token |
| `POST` | `/auth/login` | Log in (form-encoded `username`/`password`), returns a token |
| `GET` | `/auth/me` | Current user |
| `POST` | `/batches` | Create a batch (multipart: `name`, `images[]`, `template`, optional `config`, `evaluation`, `assets[]`) |
| `GET` | `/batches` | List the current user's batches |
| `GET` | `/batches/{id}` | Batch detail + status + result file list |
| `GET` | `/batches/{id}/download` | Download all CSVs as a zip |
| `GET` | `/batches/{id}/files/{path}` | Download a single CSV |
| `DELETE` | `/batches/{id}` | Delete a batch and its files |

Interactive API docs are available at `http://localhost:8000/docs`.

## Smoke test

`backend/smoke_test.py` drives a real batch end-to-end against a **running**
stack: it reads its config from `backend/.env` (same as the backend), then
registers a user, logs in, uploads `samples/sample2` (images + template +
config), polls until processing finishes, downloads a CSV and the zip bundle,
and deletes the batch. Stdlib-only — no extra dependencies.

With the stack up (Docker or local dev):

```bash
# From the host (stack reachable on localhost):
python3 web/backend/smoke_test.py

# Or inside the backend container:
docker compose exec backend python smoke_test.py
```

It exits `0` on success, `1` on the first failed step. Useful overrides:

| Variable | Default | Purpose |
| --- | --- | --- |
| `SMOKE_API_URL` | from `.env` (`http://localhost:8000/api`) | Full API base incl. prefix |
| `SMOKE_HOST` / `SMOKE_PORT` | `localhost` / `8000` | Used if `SMOKE_API_URL` is unset |
| `SMOKE_SAMPLE_DIR` | `samples/sample2` | Which sample folder to upload |
| `SMOKE_TIMEOUT` | `180` | Seconds to wait for processing |
| `SMOKE_KEEP` | unset | If set, keep the batch instead of deleting it |

> Uses `sample2` because it only needs `CropPage` (no external marker image), so
> its `template.json` + `config.json` + images map cleanly onto a single upload.

## Notes

- A batch requires a `template.json`; `config.json` and `evaluation.json` are
  optional (provide `evaluation.json` to get graded scores in the CSV). See the
  OMRChecker [samples](../samples) for examples of these files.
- **Asset files** (`assets[]`) are optional extra files saved into the batch
  alongside the images — e.g. a `CropOnMarkers` marker image (`relativePath`) or
  a `FeatureBasedAlignment` reference image. The template's preprocessor must
  reference them by filename; OMRChecker then excludes them from the OMR image
  set. Only upload an asset when a preprocessor uses it (an unreferenced image
  asset would otherwise be processed as an answer sheet).
- Batch status flows: `queued → processing → completed` (or `failed`, with the
  error captured from OMRChecker). The UI polls every 3s while a batch is active.
- Files are isolated per user; one user cannot access another's batches.
