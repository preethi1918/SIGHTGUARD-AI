# SIGHTGUARD AI — System Architecture

## 1. High-Level Pipeline

```text
  Browser getUserMedia / OpenCV / Synthetic Diagnostic Source
                         │
                         ▼
          WebSocket (/ws/stream | /ws/stream/{camera_id})
                         │
                         ▼
      FramePipeline (In-Memory Decode, Zero Video Disk Storage)
                         │
                         ▼
   PerformanceMonitor (Sampling, Resolution Scaling, Backpressure)
                         │
                         ▼
   SharedVisionEngine (MediaPipe PoseLandmarker + PostureAnalyzer)
                         │
                         ▼
     MultiPersonTracker (Per-Camera Isolated Track State)
                         │
                         ▼
  BehaviourAnalysisEngine (Multi-Frame Verification & Cooldowns)
      │                        │
      ▼                        ▼
 NotificationService       SQLAlchemy + SQLite (WAL + Composite Indexes)
      │                        │
      └───────────┬────────────┘
                  ▼
     Authenticated React / TypeScript Dashboard (Recharts, RBAC, Light/Dark UI)
```

## 2. Core Architectural Components

### Shared Vision Engine (`backend/app/vision/shared_engine.py`)
- Coordinates `PoseEstimator` (MediaPipe Tasks `PoseLandmarker`), `analyze_posture`, `KinematicActivityClassifier`, per-camera `MultiPersonTracker`, and `BehaviourAnalysisEngine`.
- Uses `PerformanceMonitor` (`backend/app/vision/performance.py`) to cap processing resolution (preserving aspect ratio and rescaling detected bounding boxes cleanly), apply configurable frame sampling, enforce bounded inflight backpressure, monitor process CPU/memory RSS, and run automatic reload recovery after repeated runtime inference errors.
- Strictly refuses to label skipped (`skipped_sampled`, `skipped_backpressure`), degraded (`degraded_no_model`), or failed (`failed`) frames as valid detections.

### Multi-Camera Isolation (`backend/app/vision/multi_camera.py`)
- Each registered camera gets an isolated `CameraSlot` holding its own `RLock`, `MultiPersonTracker`, `FramePipeline`, FPS estimator, and active `MonitoringSession`.
- Failure or disabling of one camera transitions only that slot's state without bringing down sibling camera WebSockets or background workers.
- Temporal behaviour streaks in `BehaviourAnalysisEngine` are keyed by `(camera_id, event_type, track_id)` so tracks on Camera A never bleed into Camera B.

### Database & Optimization (`backend/app/database/`)
- SQLite runs with `PRAGMA foreign_keys=ON`, `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, and `PRAGMA synchronous=NORMAL`.
- Composite indexes cover hot incident, event, session, notification, timeline, and audit queries; incident list/export/analytics paths use eager `joinedload(SafetyIncident.event)` to eliminate N+1 selects.
- Migrations (`migrations.py`) apply additive schema upgrades idempotently while keeping legacy rows valid.

### Authentication, RBAC & Audit Trail (`backend/app/core/security.py`, `backend/app/services/audit_service.py`)
- Passwords hashed using PBKDF2-HMAC-SHA256 (200,000 iterations, random 16-byte salt).
- Stateless HS256 JWT tokens carry unique `jti` claims checked against `revoked_tokens` on logout and enforced on REST and WebSocket handshakes.
- Four-tier RBAC (`administrator`, `security_manager`, `monitoring_operator`, `viewer`) protects every operational and configuration action, with all auth, camera, config, incident, and maintenance actions logged in `audit_logs`.
