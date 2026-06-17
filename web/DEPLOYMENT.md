# Deploying OMRChecker Web on a server (nginx, no Docker)

This installs the stack directly on a Linux server:

```
            ┌────────────── nginx (:80/:443) ──────────────┐
Browser ──► │  /         -> static React build (dist/)      │
            │  /api/...   -> proxy to 127.0.0.1:8000         │
            └───────────────────────┬───────────────────────┘
                                     ▼
                  gunicorn + uvicorn workers (FastAPI)
                                     │  enqueue
                                     ▼
                       Redis  ◄──►  Celery worker ──► OMRChecker (main.py)
                                     │
                                  MongoDB (users, batches)
```

Two systemd services run the app: **`omrchecker-api`** (FastAPI) and
**`omrchecker-worker`** (Celery). nginx serves the prebuilt frontend and proxies
the API. MongoDB and Redis run as their own system services.

Example paths used below — adjust to taste:

- Install dir: `/opt/OMRChecker`
- Service user: `omrchecker`
- Domain: `omr.example.com`

## 1. System packages

```bash
# Debian/Ubuntu example
sudo apt update
sudo apt install -y python3 python3-venv python3-pip nginx \
    libgl1 libglib2.0-0            # OpenCV runtime libs
# MongoDB and Redis: install from your distro or the official MongoDB repo.
sudo apt install -y redis-server
# (Install mongodb-org per https://www.mongodb.com/docs/manual/installation/)
sudo systemctl enable --now redis-server mongod
```

Node.js is only needed to **build** the frontend. Build on the server or on your
laptop and copy the `dist/` folder over.

## 2. Create the service user and code

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin omrchecker
sudo git clone https://github.com/Udayraj123/OMRChecker /opt/OMRChecker
sudo chown -R omrchecker:omrchecker /opt/OMRChecker
```

## 3. Backend Python environment

```bash
cd /opt/OMRChecker/web/backend
sudo -u omrchecker python3 -m venv .venv
sudo -u omrchecker .venv/bin/pip install --upgrade pip
# Web backend deps + OMRChecker's own deps (the worker runs main.py):
sudo -u omrchecker .venv/bin/pip install -r requirements.txt -r ../../requirements.txt
```

Requires **Python 3.10+** (the backend uses modern type-hint syntax).

## 4. Configure `.env`

```bash
cd /opt/OMRChecker/web/backend
sudo -u omrchecker cp .env.example .env
sudo -u omrchecker nano .env
```

Set at least:

```ini
JWT_SECRET=<output of: openssl rand -hex 32>
MONGODB_URI=mongodb://localhost:27017
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/1
STORAGE_DIR=/opt/OMRChecker/web/storage
# OMRCHECKER_ROOT defaults to the repo root and is correct for this layout.
# CORS isn't needed (nginx serves API and app on the same origin).
```

Create the storage directory owned by the service user:

```bash
sudo -u omrchecker mkdir -p /opt/OMRChecker/web/storage
```

> The services use `WorkingDirectory=/opt/OMRChecker/web/backend`, so pydantic
> loads this `.env` automatically.

## 5. Build the frontend

```bash
cd /opt/OMRChecker/web/frontend
npm install
npm run build      # outputs to web/frontend/dist
```

`VITE_API_BASE_URL` defaults to `/api`, which is what nginx proxies — no
frontend `.env` needed for this same-origin setup. (If the API lives on a
different host, set `VITE_API_BASE_URL` before building.)

## 6. Install the systemd services

```bash
sudo cp /opt/OMRChecker/web/deploy/omrchecker-api.service /etc/systemd/system/
sudo cp /opt/OMRChecker/web/deploy/omrchecker-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now omrchecker-api omrchecker-worker

# Check status / logs
systemctl status omrchecker-api omrchecker-worker
journalctl -u omrchecker-api -f
journalctl -u omrchecker-worker -f
```

Tune `--workers` (API) and `--concurrency` (worker) to your CPU in the unit
files. The worker concurrency is how many batches process in parallel.

## 7. Configure nginx

```bash
sudo cp /opt/OMRChecker/web/deploy/nginx-omrchecker.conf \
        /etc/nginx/sites-available/omrchecker
# Edit server_name and root if your paths/domain differ:
sudo nano /etc/nginx/sites-available/omrchecker
sudo ln -s /etc/nginx/sites-available/omrchecker /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Open `http://omr.example.com`, register an account, and upload a batch.

## 8. HTTPS (recommended)

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d omr.example.com
```

## 9. Verify the deployment

Run the smoke test against the live server:

```bash
cd /opt/OMRChecker/web/backend
SMOKE_API_URL=https://omr.example.com/api .venv/bin/python smoke_test.py
```

## Updating to a new version

```bash
cd /opt/OMRChecker
sudo -u omrchecker git pull
sudo -u omrchecker web/backend/.venv/bin/pip install \
    -r web/backend/requirements.txt -r requirements.txt
cd web/frontend && npm install && npm run build
sudo systemctl restart omrchecker-api omrchecker-worker
```

## Notes & tuning

- **Backups:** the MongoDB database (`omrchecker`) holds users and batch
  metadata; `STORAGE_DIR` holds uploaded images and generated CSVs. Back up both.
- **Disk:** batches accumulate under `STORAGE_DIR`. Users can delete their own
  batches in the UI; add a cron job to prune old ones if needed.
- **Security:** bind MongoDB/Redis to `localhost` (default) so they aren't
  exposed; only nginx should face the internet. Always set a strong `JWT_SECRET`.
- **Upload size:** keep `client_max_body_size` (nginx) ≥ `MAX_UPLOAD_SIZE_MB`
  (`.env`).
