# SIGHTGUARD AI — Features & Operational Limitations

## Implemented Capabilities

1. **Real-Time Webcam & Multi-Camera Streaming (`/live`, `/cameras`)**
   - Supports browser `getUserMedia` webcams, host OpenCV USB/integrated cameras, and explicitly labeled synthetic diagnostic frames when no camera hardware exists.
   - Multi-camera fleet health grid with camera enable/disable, per-camera isolated tracking & WebSocket streams (`/ws/stream/{camera_id}`), and exponential reconnection backoff.

2. **MediaPipe Pose & Temporal Behaviour Engine (`/cv-lab`, `/workplace-safety`)**
   - In-memory frame analysis extracting 33 pose landmarks, body posture geometry, and kinematic movement classifications (`sitting`, `standing`, `walking`, `bending`, `lying_down`, `waving`).
   - Temporal behaviour detection requiring multi-frame confirmation + cooldown deduplication for:
     - **Fall-like movement candidates** (sudden hip drop + horizontal posture; strictly flagged as candidates requiring human verification).
     - **Restricted-zone entry** using normalized `[x, y]` polygon coordinates.
     - **Loitering duration** using continuous track dwell time.
     - **Unusual movement spikes** based on sustained speed thresholds.

3. **Configurable Safety Profiles (`/profiles`)**
   - Preset observable-only profiles: **Workplace Safety**, **Campus Safety**, **Healthcare Safety**, and **Public Space Safety**.
   - Validates and rejects prohibited inference properties (identity, biometrics, emotion, criminality, intent).

4. **Incident Management, Alerts & Evidence (`/events`, `/incidents/:id`, Header Bell)**
   - Severity levels (`HIGH`, `MEDIUM`, `LOW`), per-camera alert routing, muting, cooldowns, Web Audio chime option, and browser notification integration.
   - Chronological incident timelines, investigation/resolution notes, pure-Python PDF 1.4 downloads, formula-safe CSV exports, and strictly consent- & policy-gated snapshots with configurable retention & deletion.

5. **Analytics, Audit, Optimization & Security (`/analytics`, `/settings`, `/login`)**
   - SQLite-backed analytics KPIs, Recharts risk/trend/camera visualizations, date-range filtering, CSV/JSON report exports.
   - Performance controls for frame sampling, bounded inflight backpressure, aspect-preserving downscaling, CPU/RAM/P95 latency metrics, and automatic pose-model error recovery.
   - Four-role RBAC (`administrator`, `security_manager`, `monitoring_operator`, `viewer`), JWT token revocation on logout, immutable audit trails, safe incident archival, dark/light themes, keyboard navigation, and destructive confirmation dialogs.

## Honest Scope & Known Limitations
- **Pose Model Weight Asset**: `pose_landmarker_lite.task` is excluded from Git; without downloading it locally, the vision status explicitly reports `model_asset_missing` (`degraded_no_model`) and outputs zero AI detections.
- **No Physical Distance Measurement**: Monocular 2D webcams cannot reliably measure real-world meters or depth.
- **Heuristic Fall Candidates**: Temporal fall-like alerts are unverified candidates and must never replace certified emergency/medical monitoring hardware.
- **Additional Profile Shell Views**: `Visual Assistance`, `Classroom Intelligence`, `Human Activity`, and `AI Assistant` navigation pages currently render connected backend capability shells (`/visual-assistance`, `/classroom`, `/activity`, `/assistant`) using the shared engine foundation rather than standalone specialized EasyOCR/chat loops.
