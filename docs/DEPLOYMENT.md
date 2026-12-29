# SIGHTGUARD AI — Local Development & Option A Free-Tier Cloud Deployment

## 1. Free-Tier Cloud Architecture (Vercel + Render Free + Neon PostgreSQL)

- **Frontend:** Vercel Hobby ([frontend/vercel.json](file:///c:/Users/USER/OneDrive/Documents/SIGHTGUARDAI/frontend/vercel.json)) — Vite SPA with `/api/*` and `/ws/*` excluded from SPA fallback rewrites.
- **Backend:** Render Free Python Web Service ([render.yaml](file:///c:/Users/USER/OneDrive/Documents/SIGHTGUARDAI/render.yaml)) — FastAPI + Uvicorn ASGI on `$PORT`, `opencv-python-headless`, `mediapipe`, `scikit-learn`, `psycopg[binary]`, auto-downloading `pose_landmarker_lite.task` when `AUTO_DOWNLOAD_POSE_MODEL=true`.
- **Database:** Neon Free PostgreSQL:
  - `DATABASE_URL` = Neon **pooled** connection URI (`postgresql+psycopg://...`, normalized automatically from `postgres://`/`postgresql://`) with `pool_pre_ping=True` and `pool_recycle=300` for serverless wakeups.
  - `DIRECT_DATABASE_URL` = Neon **direct (non-pooled)** connection URI used by `run_migrations()` during startup DDL.
- **Ephemeral Filesystem Protection:** `EPHEMERAL_FILESYSTEM=true` disables local disk snapshot persistence on Render Free while keeping incident records, timelines, notifications, and audit trails durable in Neon PostgreSQL.

## 2. Local Development Setup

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

## 3. Render + Neon + Vercel Deployment Sequence

1. **Neon Console:** Create a PostgreSQL database and copy both the **Pooled** (`DATABASE_URL`) and **Direct** (`DIRECT_DATABASE_URL`) URIs (ending with `?sslmode=require`).
2. **Render Blueprint (`render.yaml`):**
   - Connect `preethi1918/SIGHTGUARD-AI` (`main` branch).
   - Set secret environment variables (`DATABASE_URL`, `DIRECT_DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`).
   - Verify `/api/health/ready` returns `200 OK` with `"database_dialect": "postgresql"` and `"model_loaded": true`.
3. **Vercel Frontend (`frontend/` root):**
   - Set `VITE_API_BASE_URL=https://<render-service>.onrender.com` and `VITE_WS_BASE_URL=wss://<render-service>.onrender.com`.
   - Deploy `main` and update Render `CORS_ORIGINS` with the exact live `https://<project>.vercel.app` origin.

## 4. Docker Compose Self-Hosted Option

For VPS/Docker deployment with persistent volume storage:
```bash
export JWT_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export CORS_ORIGINS="https://safety.yourdomain.example,http://localhost:8080"
docker compose up --build -d
curl -fsS http://localhost:8000/api/health/ready
```

## 5. Production Environment Checklist
- `APP_ENV="production"` enforces mandatory `>=16`-character `JWT_SECRET_KEY` at startup.
- `LOG_FORMAT="json"` outputs structured logs for container collectors.
- **Browser Webcam HTTPS Requirement:** Browsers require HTTPS (`wss://`) for `navigator.mediaDevices.getUserMedia` outside `localhost`.
- **Cold Starts (Render Free):** Free instances sleep after 15 minutes of inactivity; initial login/health checks may take 30–60s to wake.

