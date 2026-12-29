# SIGHTGUARD AI — REST & WebSocket API Reference

All protected REST endpoints expect `Authorization: Bearer <token>` (download links also support `?token=<token>`). Unauthenticated WebSocket connections close cleanly with code `1008`.

## 1. System & Health (Public)
| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Public | Basic health status, DB check, active profile slug |
| `GET` | `/api/health/ready` | Public | Container readiness probe (`200` healthy / `503` degraded), vision readiness, privacy defaults |
| `GET` | `/api/system/capabilities` | Public | Installed CV packages, privacy guarantees, model limitations, intelligence profiles |

## 2. Authentication & RBAC (`/api/auth`)
| Method | Path | Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/auth/bootstrap-status` | Public | Reports `{ "has_registered_users": bool }` for first-time admin setup |
| `POST` | `/api/auth/register` | Public | Registers user; first account may choose role (defaults `administrator`), later signups forced to `viewer` |
| `POST` | `/api/auth/login` | Public | Authenticates username/password and issues HS256 JWT (`TokenResponse`) |
| `POST` | `/api/auth/logout` | Any Authenticated | Revokes current JWT `jti` in `revoked_tokens` |
| `GET` | `/api/auth/me` | Any Authenticated | Returns current authenticated user profile (`UserOut`) |
| `GET` | `/api/auth/users` | Administrator | Lists registered users |
| `PATCH` | `/api/auth/users/{user_id}/role` | Administrator | Updates user role (`administrator`, `security_manager`, `monitoring_operator`, `viewer`) |
| `PATCH` | `/api/auth/users/{user_id}/status` | Administrator | Activates or disables user accounts (blocks self-disable) |

## 3. Single & Multi-Camera Streaming (`/api/camera`, `/api/cameras`, `/ws`)
| Method | Path | Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/camera/devices` | Authenticated | Enumerates OpenCV + synthetic diagnostic devices |
| `GET` | `/api/camera/status` | Authenticated | Current primary stream state and session counters |
| `POST` | `/api/camera/start` | Operator+ | Starts single camera monitoring session |
| `POST` | `/api/camera/stop` | Operator+ | Stops primary monitoring session cleanly |
| `POST` | `/api/camera/analyze-frame` | Operator+ | Runs single-frame base64 image inference strictly in memory |
| `GET` | `/api/cameras` | Authenticated | Lists registered cameras |
| `GET` | `/api/cameras/health` | Authenticated | Fleet health counts (`total`, `active`, `degraded`, `disabled`) and platform notes |
| `POST` | `/api/cameras` | Administrator | Registers new camera (`browser_webcam`, `opencv_webcam`, `synthetic_test`) |
| `PATCH` | `/api/cameras/{camera_id}` | Administrator | Updates camera metadata/enabled flag |
| `DELETE` | `/api/cameras/{camera_id}` | Administrator | Stops stream and removes registered camera |
| `POST` | `/api/cameras/{camera_id}/enable` / `disable` | Administrator | Enables or disables registered camera |
| `POST` | `/api/cameras/{camera_id}/start` / `stop` | Operator+ | Starts or stops isolated per-camera monitoring session |
| `GET` | `/api/cameras/{camera_id}/incidents` | Authenticated | Lists incidents originating from specific `camera_id` |
| `WS` | `/ws/stream?token=...` | Operator+ | Primary real-time frame ingestion & telemetry broadcast |
| `WS` | `/ws/stream/{camera_id}?token=...` | Operator+ | Camera-isolated real-time stream & telemetry broadcast |

## 4. Shared Vision & Performance (`/api/vision`)
| Method | Path | Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/vision/status` | Authenticated | PoseLandmarker status, thresholds, EMA latency, frames analyzed |
| `POST` | `/api/vision/config` | Manager+ | Updates detection/presence/tracking thresholds and `num_poses` |
| `POST` | `/api/vision/reload` | Manager+ | Reloads PoseLandmarker `.task` asset |
| `GET` | `/api/vision/performance` | Authenticated | CPU %, memory RSS MiB, P95 latency, skips, backpressure, per-camera metrics |
| `PUT` | `/api/vision/performance` | Manager+ | Tunes `sample_every_n_frames`, max processing resolution, interval, inflight limit |

## 5. Behaviour, Incidents, Evidence & Safety Profiles
| Method | Path | Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` / `POST` | `/api/behaviour/config` | Auth / Manager+ | Reads or updates temporal behaviour thresholds and `[x, y]` zone polygon |
| `GET` | `/api/behaviour/incidents` | Authenticated | Filters incidents by `risk_level`, `status`, `incident_type`, `limit` |
| `POST` | `/api/behaviour/incidents/{id}/acknowledge` | Operator+ | Marks incident acknowledged + appends timeline & audit log |
| `POST` | `/api/behaviour/incidents/{id}/resolve` | Manager+ | Resolves incident + appends timeline & audit log |
| `GET` | `/api/incidents/{id}` | Authenticated | Full incident detail, timeline entries, and evidence metadata |
| `POST` | `/api/incidents/{id}/notes` | Operator+ | Persists investigation notes |
| `POST` | `/api/incidents/{id}/resolve` | Manager+ | Resolves incident with final notes |
| `GET` | `/api/incidents/{id}/report.pdf` | Operator+ | Generates PDF 1.4 incident report |
| `GET` | `/api/incidents/export.csv` | Operator+ | Exports formula-safe CSV of incidents |
| `GET` / `PUT` | `/api/evidence/policy` | Auth / Manager+ | Reads/updates opt-in snapshot capture & retention days |
| `GET` / `POST` | `/api/evidence/consents` / `/{purpose}` | Auth / Manager+ | Lists/toggles explicit purpose-specific consent records |
| `GET` / `DELETE` | `/api/evidence/{id}/file` / `/{id}` | Operator+ / Manager+ | Streams verified local snapshot or deletes file & metadata |
| `POST` | `/api/evidence/purge-expired` | Manager+ | Deletes snapshots older than retention window |
| `GET` / `POST` / `PUT` | `/api/profiles`, `/{slug}/select`, `/{slug}` | Auth / Manager+ | Lists, activates, and configures observable-only safety profiles |

## 6. Alerts, Analytics & Audit (`/api/notifications`, `/api/analytics`, `/api/audit`)
| Method | Path | Role | Description |
| :--- | :--- | :--- | :--- |
| `GET` / `POST` | `/api/notifications`, `/unread-count`, `/mark-read`, `/{id}/acknowledge`, `/{id}/resolve` | Auth / Operator+ / Manager+ | Alert notification center operations |
| `GET` / `PUT` | `/api/notifications/settings` | Auth / Manager+ | Global severity threshold, sound toggle, muted cameras, per-camera routes |
| `GET` | `/api/analytics/overview` | Authenticated | Genuine DB KPIs, risk/type breakdowns, camera metrics, inference latency |
| `GET` | `/api/analytics/report.csv` / `.json` | Operator+ | Date-ranged CSV & JSON analytics exports |
| `GET` | `/api/audit/logs`, `/incidents/{id}` | Manager+ / Auth | Immutable security, incident, config, and camera audit trails |
| `GET` | `/api/audit/stats` | Administrator | SQLite WAL mode, active indexes, table row counts |
| `GET` / `PUT` | `/api/audit/retention` | Manager+ / Admin | Data retention window settings |
| `POST` | `/api/audit/maintenance` | Administrator | Safely archives old resolved incidents and purges expired tokens/logs |
| `GET` | `/api/audit/archives` | Manager+ | Lists safely archived resolved incidents |
