# SIGHTGUARD AI — Local Development & Deployment Guide

> Note: SIGHTGUARD AI includes containerized deployment configurations (`Dockerfile`, `docker-compose.yml`, `nginx.conf`) verified by production frontend build and backend integration suites; live remote cloud hosting is not pre-provisioned in this repository and must be supplied by the operator.

## 1. Local Development Setup

### Prerequisites
- Python 3.11+
- Node.js 20+ and npm
- Optional: MediaPipe PoseLandmarker `.task` file at `backend/models/pose_landmarker_lite.task`

### Backend Setup
```powershell
python -m venv backend\venv
backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy .env.example .env
# Edit .env and optionally set a strong JWT_SECRET_KEY (ephemeral CSPRNG secret auto-generated in development)
backend\venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

Download optional Apache-2.0 MediaPipe PoseLandmarker Lite asset if live pose inference is desired:
```powershell
backend\venv\Scripts\python.exe -c "from app.detection.pose_estimator import download_pose_landmarker_model; download_pose_landmarker_model()"
```

### Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api` and `/ws` directly to `http://127.0.0.1:8000`.

## 2. Production Deployment (Docker Compose)

1. Export a strong random JWT secret (>=16 chars, recommended >=32 chars) in your shell or `.env`:
   ```bash
   export JWT_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
   export CORS_ORIGINS="https://safety.yourdomain.example,http://localhost:8080"
   ```
2. Build and launch the stack:
   ```bash
   docker compose up --build -d
   ```
3. Verify container health and readiness:
   ```bash
   curl -fsS http://localhost:8000/api/health/ready
   ```
4. Open the application at `http://localhost:8080` (or place behind a TLS-terminating reverse proxy/load balancer for HTTPS + `wss://`).

## 3. Production Environment Checklist
- `APP_ENV="production"` enforces mandatory non-trivial `JWT_SECRET_KEY` at startup; startup fails fast if omitted or shorter than 16 characters.
- `LOG_FORMAT="json"` outputs single-line JSON logs to `stdout` for container log collectors.
- **Browser Webcam HTTPS Requirement**: Browsers block `navigator.mediaDevices.getUserMedia` on non-localhost insecure HTTP origins. Terminate TLS at Nginx/Caddy/ALB in production and ensure WebSocket traffic upgrades cleanly (`wss://`).
- Persist `/app/backend/data` across container restarts so `sightguard.db` and consented snapshots survive deployments, and follow [DATABASE_BACKUP.md](DATABASE_BACKUP.md) for online `.backup()` snapshots.
