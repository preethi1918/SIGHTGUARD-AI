import { useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Camera,
  CameraOff,
  Cpu,
  FlaskConical,
  Play,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  Wifi,
  WifiOff,
} from "lucide-react";
import { SectionHeader } from "../components/StatusStates";
import { type CameraSourceMode, useCameraStream } from "../hooks/useCameraStream";
import { api } from "../services/api";
import type { BehaviourEventNotification, VisionStatus } from "../types";

const POSE_EDGES: Array<[number, number]> = [
  [11, 12],
  [11, 13],
  [13, 15],
  [12, 14],
  [14, 16],
  [11, 23],
  [12, 24],
  [23, 24],
  [23, 25],
  [25, 27],
  [24, 26],
  [26, 28],
];

export function LiveMonitoring() {
  const {
    sourceMode,
    setSourceMode,
    permissionState,
    browserDevices,
    backendDevices,
    selectedBrowserDeviceId,
    setSelectedBrowserDeviceId,
    selectedBackendIndex,
    setSelectedBackendIndex,
    streaming,
    starting,
    connectionState,
    reconnectAttempt,
    cameraError,
    telemetry,
    cameraStatus,
    videoRef,
    startMonitoring,
    stopMonitoring,
    refreshDevices,
  } = useCameraStream();

  const overlayCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const [visionStatus, setVisionStatus] = useState<VisionStatus | null>(null);
  const [thresholdDraft, setThresholdDraft] = useState<number>(0.4);
  const [updatingConfig, setUpdatingConfig] = useState(false);

  useEffect(() => {
    void api
      .getVisionStatus()
      .then((vs) => {
        if (vs && typeof vs.model_loaded === "boolean") {
          setVisionStatus(vs);
          if (typeof vs.confidence_threshold === "number") {
            setThresholdDraft(vs.confidence_threshold);
          }
        }
      })
      .catch(() => {
        // Vision status banner degrades gracefully if unavailable
      });
  }, []);

  // Draw live pose skeletons and bounding boxes on browser webcam overlay canvas
  useEffect(() => {
    const canvas = overlayCanvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const w = telemetry?.frame_width ?? 640;
    const h = telemetry?.frame_height ?? 480;
    canvas.width = w;
    canvas.height = h;
    ctx.clearRect(0, 0, w, h);

    if (!streaming || sourceMode !== "browser_webcam") {
      return;
    }

    // Draw restricted-zone polygon if enabled
    const insights = telemetry?.profile_insights ?? {};
    const zoneEnabled = Boolean(insights.restricted_zone_enabled);
    const polygon = Array.isArray(insights.restricted_zone_polygon)
      ? (insights.restricted_zone_polygon as number[][])
      : [];
    if (zoneEnabled && polygon.length >= 3) {
      const breach = Number(insights.zone_breach_count ?? 0) > 0;
      ctx.beginPath();
      polygon.forEach((pt, idx) => {
        const px = (pt[0] ?? 0) * w;
        const py = (pt[1] ?? 0) * h;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      ctx.strokeStyle = breach ? "#f43f5e" : "#fbbf24";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fillStyle = breach ? "rgba(244, 63, 94, 0.14)" : "rgba(251, 191, 36, 0.08)";
      ctx.fill();
    }

    if (!telemetry?.tracks?.length) {
      return;
    }

    for (const track of telemetry.tracks) {
      const [x1, y1, x2, y2] = track.bbox;
      const stroke = track.is_fall_candidate ? "#f43f5e" : "#38bdf8";
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 2;
      ctx.strokeRect(x1, y1, Math.max(1, x2 - x1), Math.max(1, y2 - y1));

      const label = `#${track.track_id} ${track.activity} (${(track.confidence * 100).toFixed(0)}%)`;
      ctx.font = "12px Inter, sans-serif";
      const textW = ctx.measureText(label).width;
      ctx.fillStyle = stroke;
      ctx.fillRect(x1, Math.max(0, y1 - 20), textW + 10, 20);
      ctx.fillStyle = "#050914";
      ctx.fillText(label, x1 + 5, Math.max(14, y1 - 6));

      if (track.landmarks?.length) {
        ctx.strokeStyle = "#60a5fa";
        ctx.lineWidth = 2;
        for (const [a, b] of POSE_EDGES) {
          const pa = track.landmarks[a];
          const pb = track.landmarks[b];
          if (
            pa &&
            pb &&
            Math.max(pa.visibility, pa.presence) >= 0.25 &&
            Math.max(pb.visibility, pb.presence) >= 0.25
          ) {
            ctx.beginPath();
            ctx.moveTo(pa.x * w, pa.y * h);
            ctx.lineTo(pb.x * w, pb.y * h);
            ctx.stroke();
          }
        }
        ctx.fillStyle = "#bae6fd";
        for (const lm of track.landmarks) {
          if (Math.max(lm.visibility, lm.presence) >= 0.25) {
            ctx.beginPath();
            ctx.arc(lm.x * w, lm.y * h, 3, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
    }
  }, [streaming, sourceMode, telemetry]);

  const handleThresholdCommit = async (nextVal: number) => {
    setThresholdDraft(nextVal);
    setUpdatingConfig(true);
    try {
      const updated = await api.updateVisionConfig({
        confidence_threshold: nextVal,
        presence_threshold: nextVal,
      });
      if (updated && typeof updated.model_loaded === "boolean") {
        setVisionStatus(updated);
      }
    } catch {
      // Keep UI responsive even if backend is unreachable in unit tests
    } finally {
      setUpdatingConfig(false);
    }
  };

  const sourceTabs: Array<{ id: CameraSourceMode; label: string; hint: string }> = [
    { id: "browser_webcam", label: "Browser Webcam", hint: "Uses getUserMedia permission" },
    { id: "opencv_webcam", label: "OpenCV Camera", hint: "Direct backend VideoCapture" },
    { id: "synthetic_test", label: "Diagnostic Test Mode", hint: "Synthetic frames (no camera)" },
  ];

  const isTestMode = telemetry?.is_test_mode || (streaming && sourceMode === "synthetic_test");
  const modelLoaded =
    typeof telemetry?.model_info?.model_loaded === "boolean"
      ? telemetry.model_info.model_loaded
      : visionStatus?.model_loaded;
  const inferenceMs =
    typeof telemetry?.model_info?.inference_ms === "number"
      ? telemetry.model_info.inference_ms
      : visionStatus?.inference_ms ?? 0;
  const activeActivities = Object.entries(telemetry?.activities ?? {});
  const highestRisk = String(telemetry?.profile_insights?.highest_risk_level ?? "NONE");
  const liveNotifications = Array.isArray(telemetry?.profile_insights?.recent_incidents)
    ? (telemetry.profile_insights.recent_incidents as BehaviourEventNotification[])
    : [];

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Live Camera Monitoring"
        subtitle="Real-time local webcam capture, MediaPipe pose inference, and WebSocket frame streaming."
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void refreshDevices()}
              disabled={streaming || starting}
              className="btn-secondary"
            >
              <RefreshCw className="h-4 w-4" />
              Refresh Devices
            </button>
            {!streaming ? (
              <button
                type="button"
                onClick={() => void startMonitoring()}
                disabled={starting}
                className="btn-primary"
              >
                <Play className="h-4 w-4" />
                {starting ? "Starting..." : "Start Monitoring"}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void stopMonitoring()}
                className="btn-danger"
              >
                <Square className="h-4 w-4" />
                Stop Monitoring
              </button>
            )}
          </div>
        }
      />

      {/* Controls Bar */}
      <div className="glass-panel grid gap-4 p-4 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <div className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">
            Video Source
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            {sourceTabs.map((tab) => (
              <button
                key={tab.id}
                type="button"
                disabled={streaming || starting}
                onClick={() => setSourceMode(tab.id)}
                className={`rounded-lg border px-3 py-2 text-left transition-colors ${
                  sourceMode === tab.id
                    ? "border-blue-500/60 bg-blue-600/20 text-white"
                    : "border-slate-800 bg-obsidian-950/60 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                } disabled:cursor-not-allowed disabled:opacity-60`}
              >
                <div className="text-xs font-semibold">{tab.label}</div>
                <div className="mt-0.5 text-[11px] text-slate-400">{tab.hint}</div>
              </button>
            ))}
          </div>
        </div>

        <div className="lg:col-span-5">
          <label
            htmlFor="camera-device-select"
            className="mb-2 block text-xs font-medium uppercase tracking-wider text-slate-400"
          >
            Camera Device Selection
          </label>
          {sourceMode === "browser_webcam" && (
            <select
              id="camera-device-select"
              value={selectedBrowserDeviceId}
              disabled={streaming || starting}
              onChange={(e) => setSelectedBrowserDeviceId(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            >
              {browserDevices.length === 0 ? (
                <option value="">Default Browser Camera (request on start)</option>
              ) : (
                browserDevices.map((dev, idx) => (
                  <option key={dev.deviceId || idx} value={dev.deviceId}>
                    {dev.label || `Browser Camera ${idx + 1}`}
                  </option>
                ))
              )}
            </select>
          )}
          {sourceMode === "opencv_webcam" && (
            <select
              id="camera-device-select"
              value={selectedBackendIndex}
              disabled={streaming || starting}
              onChange={(e) => setSelectedBackendIndex(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-slate-100 focus:border-blue-500 focus:outline-none"
            >
              {backendDevices.length === 0 ? (
                <option value={0}>No OpenCV camera detected (Index 0)</option>
              ) : (
                backendDevices.map((dev) => (
                  <option key={dev.index} value={dev.index}>
                    {dev.name} (Index {dev.index})
                  </option>
                ))
              )}
            </select>
          )}
          {sourceMode === "synthetic_test" && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-950/20 px-3 py-2 text-xs text-amber-200">
              Diagnostic generator active on start. Marked clearly as Test Mode.
            </div>
          )}
        </div>
      </div>

      {/* Explicit Test Mode Warning */}
      {isTestMode && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-500/40 bg-amber-950/30 px-4 py-3 text-sm text-amber-200">
          <FlaskConical className="h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <span className="font-semibold">TEST MODE ACTIVE:</span> Displaying synthetic
            diagnostic frames for pipeline verification. This is not live webcam footage.
          </div>
        </div>
      )}

      {/* Missing Model Asset Honest Notice */}
      {modelLoaded === false && (
        <div className="flex items-center gap-3 rounded-xl border border-sky-500/30 bg-sky-950/25 px-4 py-3 text-xs text-sky-200">
          <Cpu className="h-4 w-4 shrink-0 text-sky-400" />
          <span>
            MediaPipe PoseLandmarker asset is not present at{" "}
            <code className="text-sky-100">{visionStatus?.model_path ?? "backend/models/pose_landmarker_lite.task"}</code>.
            Streaming continues safely with zero fabricated detections.
          </span>
        </div>
      )}

      {/* Camera Permission Denied / Unavailable / Stream Error UI */}
      {cameraError && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/30 p-4 text-sm text-rose-100">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              <CameraOff className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
              <div>
                <div className="font-semibold text-white">
                  {cameraError.code === "permission_denied"
                    ? "Camera Permission Denied"
                    : cameraError.code === "camera_unavailable"
                      ? "Camera Hardware Unavailable"
                      : cameraError.code === "browser_unsupported"
                        ? "Camera API Unavailable"
                        : "Stream Connection Issue"}
                </div>
                <p className="mt-1 text-rose-200/90">{cameraError.message}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => void startMonitoring("synthetic_test")}
              className="btn-secondary shrink-0 border-amber-500/40 text-amber-200 hover:border-amber-400"
            >
              <FlaskConical className="h-4 w-4" />
              Use Diagnostic Test Mode
            </button>
          </div>
        </div>
      )}

      {/* Main Viewport + Telemetry */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Video Preview */}
        <div className="glass-panel overflow-hidden lg:col-span-8">
          <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-3 text-xs">
            <div className="flex items-center gap-2 font-medium text-slate-200">
              <Camera className="h-4 w-4 text-blue-400" />
              <span>
                {streaming
                  ? isTestMode
                    ? "Diagnostic Test Viewport"
                    : "Live Camera Feed"
                  : "Camera Standby"}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 ${
                  connectionState === "connected"
                    ? "bg-emerald-500/15 text-emerald-300"
                    : connectionState === "reconnecting"
                      ? "bg-amber-500/15 text-amber-300"
                      : connectionState === "error"
                        ? "bg-rose-500/15 text-rose-300"
                        : "bg-slate-800 text-slate-400"
                }`}
              >
                {connectionState === "connected" ? (
                  <Wifi className="h-3.5 w-3.5" />
                ) : (
                  <WifiOff className="h-3.5 w-3.5" />
                )}
                {connectionState === "reconnecting"
                  ? `Reconnecting (${reconnectAttempt}/5)...`
                  : connectionState}
              </span>
              {streaming && (
                <span className="font-mono text-blue-300">
                  {telemetry?.fps?.toFixed(1) ?? "0.0"} FPS
                </span>
              )}
            </div>
          </div>

          <div className="relative flex aspect-video items-center justify-center bg-obsidian-950">
            {!streaming && (
              <div className="flex flex-col items-center px-6 text-center">
                <div className="mb-3 rounded-full border border-slate-800 bg-obsidian-900 p-4 text-blue-400">
                  <Camera className="h-8 w-8" />
                </div>
                <p className="text-sm font-medium text-slate-200">
                  Camera stream is stopped
                </p>
                <p className="mt-1 max-w-md text-xs text-slate-400">
                  Click <span className="text-blue-300">Start Monitoring</span> to request
                  camera access and stream live frames over WebSocket, or select{" "}
                  <span className="text-amber-300">Diagnostic Test Mode</span> if no webcam
                  is attached.
                </p>
              </div>
            )}

            {streaming && sourceMode === "browser_webcam" && (
              <>
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  data-testid="live-webcam-video"
                  className="h-full w-full object-contain"
                />
                <canvas
                  ref={overlayCanvasRef}
                  className="pointer-events-none absolute inset-0 h-full w-full object-contain"
                />
              </>
            )}

            {streaming && sourceMode !== "browser_webcam" && telemetry?.frame_jpeg && (
              <img
                src={`data:image/jpeg;base64,${telemetry.frame_jpeg}`}
                alt={isTestMode ? "Synthetic test frame" : "Live OpenCV camera stream"}
                data-testid="live-stream-image"
                className="h-full w-full object-contain"
              />
            )}

            {streaming && sourceMode !== "browser_webcam" && !telemetry?.frame_jpeg && (
              <div className="flex items-center gap-2 text-sm text-slate-400">
                <Activity className="h-4 w-4 animate-pulse text-blue-400" />
                <span>Waiting for incoming WebSocket frames...</span>
              </div>
            )}
          </div>
        </div>

        {/* Telemetry, Vision Metrics & Privacy Panel */}
        <div className="space-y-4 lg:col-span-4">
          <div className="glass-panel p-4">
            <h2 className="text-sm font-semibold text-white">Stream & AI Telemetry</h2>
            <dl className="mt-3 space-y-2 text-xs">
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Session ID</dt>
                <dd className="font-mono text-slate-100">
                  {telemetry?.session_id ?? cameraStatus?.session_id ?? "—"}
                </dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Permission</dt>
                <dd className="capitalize text-slate-100">{permissionState}</dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Active Source</dt>
                <dd className="font-mono text-blue-300">
                  {telemetry?.camera_source ?? cameraStatus?.source ?? "idle"}
                </dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Frames Processed</dt>
                <dd className="font-mono text-slate-100">
                  {telemetry?.frames_processed ?? cameraStatus?.frames_processed ?? 0}
                </dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Stream Rate</dt>
                <dd className="font-mono text-emerald-300">
                  {(telemetry?.fps ?? cameraStatus?.fps ?? 0).toFixed(1)} FPS
                </dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Inference Latency</dt>
                <dd className="font-mono text-sky-300">{inferenceMs.toFixed(1)} ms</dd>
              </div>
              <div className="flex justify-between border-b border-slate-800/60 pb-2">
                <dt className="text-slate-400">Detected People</dt>
                <dd className="font-mono text-white">{telemetry?.person_count ?? 0}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-slate-400">Active Activity</dt>
                <dd className="font-mono text-blue-200">
                  {activeActivities.length > 0
                    ? activeActivities.map(([k, v]) => `${k} (${v})`).join(", ")
                    : "None"}
                </dd>
              </div>
            </dl>
          </div>

          <div className="glass-panel p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="inline-flex items-center gap-1.5 font-semibold text-white">
                <SlidersHorizontal className="h-3.5 w-3.5 text-blue-400" />
                Confidence Threshold
              </span>
              <span className="font-mono text-blue-300">
                {thresholdDraft.toFixed(2)} {updatingConfig ? "…" : ""}
              </span>
            </div>
            <input
              type="range"
              aria-label="Detection confidence threshold"
              min={0.15}
              max={0.9}
              step={0.05}
              value={thresholdDraft}
              onChange={(e) => void handleThresholdCommit(Number(e.target.value))}
              className="mt-2 w-full accent-blue-500"
            />
          </div>

          <div className="glass-panel p-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-white">Live Behaviour & Risk Alerts</span>
              <span
                data-testid="risk-level-badge"
                className={`rounded-full px-2 py-0.5 font-mono text-[11px] font-semibold ${
                  highestRisk === "HIGH"
                    ? "bg-rose-500/20 text-rose-300"
                    : highestRisk === "MEDIUM"
                      ? "bg-amber-500/20 text-amber-300"
                      : highestRisk === "LOW"
                        ? "bg-sky-500/20 text-sky-300"
                        : "bg-slate-800 text-slate-400"
                }`}
              >
                {highestRisk} RISK
              </span>
            </div>
            {liveNotifications.length === 0 ? (
              <p className="mt-2 text-xs text-slate-400">
                No verified behaviour incidents in this session.
              </p>
            ) : (
              <ul className="mt-2 max-h-40 space-y-2 overflow-y-auto text-xs">
                {liveNotifications.slice(0, 4).map((ev, idx) => (
                  <li
                    key={`${ev.event_type}-${ev.track_id}-${idx}`}
                    className="rounded-lg border border-slate-800 bg-obsidian-950/70 p-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-white">
                        {ev.event_type.replace(/_/g, " ")}
                      </span>
                      <span className="font-mono text-[10px] text-amber-300">
                        {ev.risk_level} · {(ev.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">{ev.summary}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="glass-panel p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-emerald-300">
              <ShieldCheck className="h-4 w-4" />
              <span>Privacy-First Capture</span>
            </div>
            <ul className="mt-2 space-y-1.5 text-xs text-slate-400">
              <li>• Frames are processed strictly in local memory.</li>
              <li>• Continuous video recording is disabled by default.</li>
              <li>• Stopping monitoring immediately releases webcam hardware tracks.</li>
            </ul>
            {permissionState === "denied" && (
              <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-950/20 p-2.5 text-[11px] text-amber-200">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                <span>
                  Browser denied camera access. Reset site camera permissions to re-enable.
                </span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
