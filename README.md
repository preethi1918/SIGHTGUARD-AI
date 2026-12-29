# SIGHTGUARD AI

### One Camera. Multiple Intelligence Systems.

SIGHTGUARD AI is a privacy-first, real-time computer vision platform for workplace and public-space safety monitoring, combining browser webcam and server OpenCV capture, MediaPipe Tasks pose estimation, temporal behaviour anomaly detection, multi-camera fault isolation, real-time alerting, audit logging, and role-based access control.

**Repository:** [https://github.com/preethi1918/SIGHTGUARD-AI](https://github.com/preethi1918/SIGHTGUARD-AI) (`main` branch)

---

## Table of Contents
1. [Overview & Objectives](#1-overview--objectives)
2. [Problem Statement](#2-problem-statement)
3. [Safety & Intelligence Profiles](#3-safety--intelligence-profiles)
4. [Key Features](#4-key-features)
5. [System Architecture](#5-system-architecture)
6. [Technology Stack](#6-technology-stack)
7. [Project Structure](#7-project-structure)
8. [Local Development Setup](#8-local-development-setup)
9. [Environment Variables & AI Model Setup](#9-environment-variables--ai-model-setup)
10. [Database Configuration & Backups](#10-database-configuration--backups)
11. [API & Production Deployment](#11-api--production-deployment)
12. [Testing Instructions](#12-testing-instructions)
13. [Privacy & Responsible AI](#13-privacy--responsible-ai)
14. [Limitations & Future Enhancements](#14-limitations--future-enhancements)

---

## 1. Overview & Objectives

- **Unified Shared Vision Architecture:** Process live video frames in memory through a single configurable vision pipeline rather than disconnected single-purpose scripts.
- **Temporal Evidence Over Single-Frame Guesses:** Verify fall-like posture changes, loitering dwell duration, restricted-zone crossings, and movement speed anomalies over consecutive tracked frames with cooldown deduplication.
- **Operational Accountability:** Pair automated candidate detection with incident timelines, PDF/CSV exports, consent-gated snapshots, immutable security audit trails, and 4-role RBAC.
- **Performance Under Load:** Control frame sampling, bounded inflight backpressure, aspect-preserving downscaling, CPU/RAM RSS telemetry, and automatic error recovery without mislabeling skipped or failed frames as detections.

---

## 2. Problem Statement

Conventional CCTV setups passively record gigabytes of private video without structured real-time triage, while naive computer vision prototypes suffer from high false-positive rates on single frames, unsafe data retention, absent authentication, and fragile coupling between camera I/O and inference. SIGHTGUARD AI addresses these gaps using local in-memory frame processing, temporal multi-frame verification, isolated multi-camera slots, and strict privacy guardrails.

---

## 3. Safety & Intelligence Profiles

The platform maintains configurable observable-only safety monitoring profiles (`SafetyProfile`) synchronized with the temporal behaviour and alert routing engines:
1. **Workplace Safety** (`workplace_safety`) — Restricted-zone monitoring, fall-like movement candidates, unusual movement bursts, and safety zone alerts.
2. **Campus Safety** (`campus_safety`) — Shared corridor/perimeter loitering thresholds and rapid movement monitoring.
3. **Healthcare Safety** (`healthcare_safety`) — Heightened fall-candidate sensitivity and fast alert escalation requiring staff verification.
4. **Public Space Safety** (`public_space_safety`) — Extended dwell/loitering thresholds and perimeter crossing awareness.

*(Legacy `IntelligenceProfile` definitions for multi-profile metadata remain seeded for schema backward compatibility across all routes.)*

---

## 4. Key Features

- **Webcam & WebSocket Streaming (`/live`):** Browser `getUserMedia` capture, OpenCV capture, binary/JSON WebSocket streaming (`/ws/stream`), reconnection handling, and explicit Synthetic Test Mode fallback when hardware is absent.
- **Multi-Camera Grid (`/cameras`):** Camera registration, enable/disable/start/stop lifecycle, isolated `CameraSlot` tracking (`(camera_id, event_type, track_id)`), and per-camera incident filtering (`/ws/stream/{camera_id}`).
- **Computer Vision Lab & Performance (`/cv-lab`):** MediaPipe Tasks `PoseLandmarker` readiness checks, threshold sliders, in-memory still image testing, CPU/memory RSS/P95 latency metrics, frame sampling (`1/N`), resolution scaling, and inflight backpressure controls.
- **Behaviour Monitoring & Incidents (`/workplace-safety`, `/events`, `/incidents/:id`):** Interactive polygon/threshold configuration, severity routing & Web Audio/browser alerts, chronological timeline notes, PDF 1.4 downloads, CSV exports, and consent-gated snapshot management.
- **Analytics Dashboard (`/analytics`, `/`):** Genuine SQLite-calculated incident metrics, risk/event distributions, camera breakdowns, uptime/inference latency charts (`Recharts`), date filtering, and CSV/JSON exports.
- **Security, RBAC & Audit (`/login`, `/settings`):** PBKDF2 password hashing, HS256 JWT + logout revocation, four RBAC roles (`administrator`, `security_manager`, `monitoring_operator`, `viewer`), dark/light accessible UI, confirmation dialogs, immutable audit trails, and safe incident archival.

---

## 5. System Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full component and trust-boundary diagrams:
`Webcam / Synthetic Frame -> WebSocket -> FramePipeline (RAM-only) -> PerformanceMonitor -> SharedVisionEngine (PoseLandmarker + Tracker) -> BehaviourAnalysisEngine -> NotificationService & SQLite (WAL) -> React Dashboard`.

---

## 6. Technology Stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS 3, Recharts 2, Lucide Icons, Vitest + Testing Library (`jsdom`).
- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, WebSockets, SQLAlchemy 2, SQLite (`WAL`).
- **Computer Vision & ML:** OpenCV (`opencv-python`), MediaPipe Tasks (`PoseLandmarker`), NumPy, Scikit-learn.
- **Container & Proxy:** Docker, Docker Compose, Nginx (`frontend/nginx.conf`).

---

## 7. Project Structure

```text
SIGHTGUARDAI/
├── backend/
│   ├── app/
│   │   ├── activity/         # Temporal behaviour engine & kinematic classifier
│   │   ├── api/              # FastAPI REST routers & WebSocket handlers
│   │   ├── core/             # Typed settings, logging (text/json), JWT/PBKDF2 RBAC
│   │   ├── database/         # SQLAlchemy models, idempotent migrations, SQLite WAL session
│   │   ├── detection/        # MediaPipe Tasks PoseLandmarker, posture & tracker
│   │   ├── services/         # Analytics, audit/archival, evidence, notifications, PDF/CSV, profiles
│   │   ├── vision/           # Camera capture, FramePipeline, MultiCameraManager, PerformanceMonitor
│   │   └── main.py           # FastAPI lifespan, exception handler, router registration
│   ├── Dockerfile
│   └── requirements.txt
├── docs/                     # API, Architecture, Deployment, Backup, Features, Privacy & Security
├── frontend/
│   ├── src/
│   │   ├── components/       # Layout, NotificationCenter, ProtectedRoute, ConfirmDialog, StatusStates
│   │   ├── context/          # AuthContext, ThemeContext
│   │   ├── hooks/            # useCameraStream
│   │   ├── pages/            # Dashboard, LiveMonitoring, CamerasPage, Analytics, Incidents, Settings, Login
│   │   ├── services/api.ts   # Token-aware REST & WS URL client
│   │   └── test/             # Vitest component & integration test suites
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── .env.example
│   └── package.json
├── tests/                    # Backend pytest unit, integration, RBAC & security suites
├── docker-compose.yml
├── .env.example
└── pytest.ini
```

---

## 8. Local Development Setup

```powershell
# 1. Backend
python -m venv backend\venv
backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
copy .env.example .env
backend\venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

# 2. Frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

Visit `http://localhost:5173`. On first startup when zero registered users exist, `/login` opens bootstrap setup so you can initialize your Administrator account.

---

## 9. Environment Variables & AI Model Setup

- Root template: [.env.example](.env.example) (`APP_ENV`, `LOG_FORMAT`, `DATABASE_URL`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `POSE_MODEL_PATH`, `EVIDENCE_DIR`, privacy toggles).
- Frontend template: [frontend/.env.example](frontend/.env.example) (`VITE_API_BASE_URL`, `VITE_WS_BASE_URL`).
- Optional MediaPipe PoseLandmarker model download (`Apache-2.0`, stored locally in gitignored `backend/models/`):
  ```powershell
  backend\venv\Scripts\python.exe -c "from app.detection.pose_estimator import download_pose_landmarker_model; download_pose_landmarker_model()"
  ```

---

## 10. Database Configuration, Migration & Backups

- **Local Development:** SQLite (`WAL` mode, `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`).
- **Cloud Production (Neon Free PostgreSQL):** Synchronous SQLAlchemy + `psycopg[binary]` (`postgresql+psycopg://`) using `DATABASE_URL` (Neon pooled URL with `pool_pre_ping=True`) and `DIRECT_DATABASE_URL` (Neon direct URL for idempotent DDL migrations).
- See [docs/DATABASE_MIGRATION.md](docs/DATABASE_MIGRATION.md) for SQLite-to-PostgreSQL migration + rollback procedures and [docs/DATABASE_BACKUP.md](docs/DATABASE_BACKUP.md) for zero-downtime SQLite backups.

---

## 11. API & Production Deployment

- **API Documentation:** [docs/API.md](docs/API.md) (or interactive Swagger UI at `/docs` during development).
- **Deployment Guide:** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (`docker compose up --build -d`, Nginx reverse proxy with `wss://` WebSocket upgrade, `GET /api/health/ready`, mandatory `JWT_SECRET_KEY` in production).

---

## 12. Testing Instructions

```powershell
# Backend unit, integration & security suite
backend\venv\Scripts\python.exe -m pytest -vv

# Frontend TypeScript check, production build & Vitest suite
cd frontend
npm run build
npm test
```

*(Note: Automated tests use mocked/synthetic frames and do not require a physical webcam. On locked Windows sandboxes where upward `package.json` inspection triggers `EPERM`, set `VITEST_SKIP_INSTALL_CHECKS=1` before running `npm test`.)*

---

## 13. Privacy & Responsible AI

- Zero continuous webcam recording; frames are analyzed strictly in RAM.
- Optional single incident snapshots require BOTH granted `ConsentRecord` and `EvidencePolicy.snapshot_capture_enabled=true`.
- Facial recognition, biometric identification, emotion scoring, personality traits, and criminality predictions are explicitly forbidden and validated out.
- Full policy matrix: [docs/PRIVACY_AND_SECURITY.md](docs/PRIVACY_AND_SECURITY.md).

---

## 14. Limitations & Future Enhancements

### Current Limitations
- Standard 2D webcams cannot reliably measure real-world physical distance or height.
- Fall-like alerts represent kinematic temporal candidates requiring operator verification rather than confirmed medical emergencies.
- When `pose_landmarker_lite.task` is absent, pose telemetry honestly reports `model_asset_missing` (`degraded_no_model`) without outputting simulated detections.
- Full feature scope & module statuses: [docs/FEATURES.md](docs/FEATURES.md).

### Future Enhancements
- Trained multi-class temporal GRU/LSTM weights evaluated against labeled activity datasets.
- Specialized fine-tuned PPE ONNX detector models paired with live WebSocket bounding boxes.
- Dedicated interactive Visual Assistance OCR/voice and Classroom analytics dashboards backed by persisted inference sessions.
