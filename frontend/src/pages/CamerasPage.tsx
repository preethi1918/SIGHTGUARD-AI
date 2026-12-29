import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  Info,
  Play,
  Plus,
  Power,
  RefreshCw,
  Square,
  Trash2,
  Wifi,
} from "lucide-react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api, buildWsUrl } from "../services/api";
import type { CameraFleetHealth, LiveFrameTelemetry, RegisteredCamera } from "../types";

function CameraTile({
  camera,
  onChanged,
  onError,
}: {
  camera: RegisteredCamera;
  onChanged: () => void;
  onError: (msg: string) => void;
}) {
  const [telemetry, setTelemetry] = useState<LiveFrameTelemetry | null>(null);
  const [wsState, setWsState] = useState<"disconnected" | "connected" | "reconnecting">("disconnected");
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const mediaRef = useRef<MediaStream | null>(null);
  const pumpRef = useRef<number | null>(null);
  const reconnectRef = useRef<number | null>(null);
  const manualStopRef = useRef(false);

  const cleanupStream = useCallback(() => {
    manualStopRef.current = true;
    if (pumpRef.current !== null) {
      window.clearInterval(pumpRef.current);
      pumpRef.current = null;
    }
    if (reconnectRef.current !== null) {
      window.clearTimeout(reconnectRef.current);
      reconnectRef.current = null;
    }
    if (wsRef.current) {
      wsRef.current.onclose = null;
      wsRef.current.close();
      wsRef.current = null;
    }
    if (mediaRef.current) {
      mediaRef.current.getTracks().forEach((t) => t.stop());
      mediaRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setWsState("disconnected");
  }, []);

  const connectTileWs = useCallback(
    (attempt = 0) => {
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
      }
      const ws = new WebSocket(buildWsUrl(`/ws/stream/${camera.camera_id}`));
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setWsState("connected");
        if (camera.source_type === "browser_webcam") {
          const canvas = document.createElement("canvas");
          pumpRef.current = window.setInterval(() => {
            const vid = videoRef.current;
            if (!vid || vid.readyState < 2 || vid.videoWidth === 0 || ws.readyState !== WebSocket.OPEN) {
              return;
            }
            canvas.width = Math.min(480, vid.videoWidth);
            canvas.height = Math.round((vid.videoHeight / vid.videoWidth) * canvas.width);
            const ctx = canvas.getContext("2d");
            if (!ctx) return;
            ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
            canvas.toBlob?.((blob) => {
              if (blob && ws.readyState === WebSocket.OPEN) {
                void blob.arrayBuffer().then((buf) => ws.send(buf));
              }
            }, "image/jpeg", 0.7);
          }, 150);
        }
      };

      ws.onmessage = (ev: MessageEvent) => {
        try {
          const parsed = JSON.parse(String(ev.data)) as LiveFrameTelemetry;
          if (parsed.type === "frame") {
            setTelemetry(parsed);
          } else if (parsed.type === "error" && parsed.detail) {
            onError(`${camera.name}: ${parsed.detail}`);
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        if (pumpRef.current !== null) {
          window.clearInterval(pumpRef.current);
          pumpRef.current = null;
        }
        if (!manualStopRef.current && attempt < 4) {
          setWsState("reconnecting");
          reconnectRef.current = window.setTimeout(() => {
            connectTileWs(attempt + 1);
          }, Math.min(6000, 1000 * Math.pow(2, attempt)));
        } else {
          setWsState("disconnected");
        }
      };
    },
    [camera.camera_id, camera.name, camera.source_type, onError]
  );

  useEffect(() => {
    if (camera.running && wsRef.current === null) {
      manualStopRef.current = false;
      connectTileWs(0);
    }
    if (!camera.running && wsRef.current !== null) {
      cleanupStream();
    }
  }, [camera.running, cleanupStream, connectTileWs]);

  useEffect(() => {
    return () => cleanupStream();
  }, [cleanupStream]);

  const handleStart = async () => {
    try {
      manualStopRef.current = false;
      if (camera.source_type === "browser_webcam") {
        if (!navigator.mediaDevices?.getUserMedia) {
          onError(`${camera.name}: Browser webcam API unavailable.`);
          return;
        }
        const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        mediaRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          const p = videoRef.current.play?.();
          if (p && typeof p.catch === "function") void p.catch(() => {});
        }
      }
      await api.startRegisteredCamera(camera.camera_id);
      connectTileWs(0);
      onChanged();
    } catch (err) {
      cleanupStream();
      onError(err instanceof Error ? err.message : `Failed to start ${camera.name}`);
    }
  };

  const handleStop = async () => {
    cleanupStream();
    try {
      await api.stopRegisteredCamera(camera.camera_id);
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : `Failed to stop ${camera.name}`);
    }
  };

  const handleToggleEnabled = async () => {
    try {
      if (camera.enabled) {
        cleanupStream();
        await api.disableCamera(camera.camera_id);
      } else {
        await api.enableCamera(camera.camera_id);
      }
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to toggle camera state.");
    }
  };

  const handleDelete = async () => {
    cleanupStream();
    try {
      await api.deleteCamera(camera.camera_id);
      onChanged();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed to delete camera.");
    }
  };

  return (
    <div className="glass-panel flex flex-col overflow-hidden" data-testid={`camera-tile-${camera.camera_id}`}>
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3 text-xs">
        <div>
          <div className="font-semibold text-white">{camera.name}</div>
          <div className="text-[11px] text-slate-400">
            {camera.camera_id} · {camera.location}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
              camera.status === "active"
                ? "bg-emerald-500/20 text-emerald-300"
                : camera.status === "degraded"
                  ? "bg-rose-500/20 text-rose-300"
                  : camera.status === "disabled"
                    ? "bg-slate-800 text-slate-400"
                    : "bg-sky-500/20 text-sky-300"
            }`}
          >
            {camera.status}
          </span>
          {wsState !== "disconnected" && (
            <span className="inline-flex items-center gap-1 text-[10px] text-blue-300">
              <Wifi className="h-3 w-3" />
              {wsState}
            </span>
          )}
        </div>
      </div>

      <div className="relative flex aspect-video items-center justify-center bg-obsidian-950">
        {camera.source_type === "browser_webcam" && camera.running ? (
          <video ref={videoRef} autoPlay playsInline muted className="h-full w-full object-contain" />
        ) : camera.running && telemetry?.frame_jpeg ? (
          <img
            src={`data:image/jpeg;base64,${telemetry.frame_jpeg}`}
            alt={camera.name}
            className="h-full w-full object-contain"
          />
        ) : (
          <div className="flex flex-col items-center text-center text-xs text-slate-500 px-4">
            <Camera className="mb-2 h-6 w-6 text-slate-600" />
            <span>{camera.enabled ? `${camera.source_type} ready` : "Camera disabled"}</span>
            {camera.last_error && (
              <span className="mt-1 text-[11px] text-rose-300">{camera.last_error}</span>
            )}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 px-4 py-3 text-xs">
        <div className="flex items-center gap-3 text-[11px] text-slate-300">
          <span>{(telemetry?.fps ?? camera.fps).toFixed(1)} FPS</span>
          <span>{telemetry?.frames_processed ?? camera.frames_processed} frames</span>
          {camera.open_incidents > 0 && (
            <span className="inline-flex items-center gap-1 text-amber-300">
              <AlertTriangle className="h-3 w-3" />
              {camera.open_incidents} open
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {!camera.running ? (
            <button
              type="button"
              disabled={!camera.enabled}
              onClick={() => void handleStart()}
              className="btn-primary px-2.5 py-1 text-[11px]"
            >
              <Play className="h-3 w-3" />
              Start
            </button>
          ) : (
            <button
              type="button"
              onClick={() => void handleStop()}
              className="btn-danger px-2.5 py-1 text-[11px]"
            >
              <Square className="h-3 w-3" />
              Stop
            </button>
          )}
          <button
            type="button"
            onClick={() => void handleToggleEnabled()}
            className="btn-secondary px-2 py-1 text-[11px]"
            title={camera.enabled ? "Disable camera" : "Enable camera"}
          >
            <Power className="h-3 w-3" />
            {camera.enabled ? "Disable" : "Enable"}
          </button>
          {camera.camera_id !== "cam-primary" && (
            <button
              type="button"
              onClick={() => setConfirmDeleteOpen(true)}
              className="btn-secondary px-2 py-1 text-[11px] text-rose-300 hover:border-rose-500/40"
              aria-label={`Delete ${camera.camera_id}`}
            >
              <Trash2 className="h-3 w-3" />
            </button>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmDeleteOpen}
        title={`Delete ${camera.name}?`}
        description={`This removes camera '${camera.camera_id}' and stops its monitoring stream immediately.`}
        confirmLabel="Delete Camera"
        onCancel={() => setConfirmDeleteOpen(false)}
        onConfirm={() => {
          setConfirmDeleteOpen(false);
          void handleDelete();
        }}
      />
    </div>
  );
}

export function CamerasPage() {
  const [fleet, setFleet] = useState<CameraFleetHealth | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newId, setNewId] = useState("");
  const [newName, setNewName] = useState("");
  const [newLocation, setNewLocation] = useState("");
  const [newSource, setNewSource] = useState<"browser_webcam" | "opencv_webcam" | "synthetic_test">(
    "synthetic_test"
  );
  const [creating, setCreating] = useState(false);

  const loadFleet = useCallback(async () => {
    setError(null);
    try {
      const data = await api.getCameraFleetHealth();
      setFleet(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load multi-camera fleet health.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadFleet();
  }, [loadFleet]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newId.trim() || !newName.trim()) return;
    setCreating(true);
    setError(null);
    try {
      await api.registerCamera({
        camera_id: newId.trim(),
        name: newName.trim(),
        location: newLocation.trim() || "General Area",
        source_type: newSource,
      });
      setNewId("");
      setNewName("");
      setNewLocation("");
      await loadFleet();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to register camera.");
    } finally {
      setCreating(false);
    }
  };

  if (loading && !fleet) {
    return <LoadingState label="Loading registered cameras and fleet health..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Multi-Camera Grid & Management"
        subtitle="Register, configure, monitor, and isolate multiple live camera WebSocket streams."
        actions={
          <button type="button" onClick={() => void loadFleet()} className="btn-secondary">
            <RefreshCw className="h-4 w-4" />
            Refresh Health
          </button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadFleet} />}

      {/* Fleet Metrics */}
      {fleet && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="metric-card">
            <div className="text-xs text-slate-400">Registered Cameras</div>
            <div className="mt-1 text-xl font-semibold text-white">{fleet.total_cameras}</div>
          </div>
          <div className="metric-card">
            <div className="text-xs text-slate-400">Active Streams</div>
            <div className="mt-1 text-xl font-semibold text-emerald-400">{fleet.active_cameras}</div>
          </div>
          <div className="metric-card">
            <div className="text-xs text-slate-400">Degraded Cameras</div>
            <div className="mt-1 text-xl font-semibold text-rose-400">{fleet.degraded_cameras}</div>
          </div>
          <div className="metric-card">
            <div className="text-xs text-slate-400">Disabled Cameras</div>
            <div className="mt-1 text-xl font-semibold text-slate-300">{fleet.disabled_cameras}</div>
          </div>
        </div>
      )}

      {/* Register Camera Form */}
      <form onSubmit={(e) => void handleRegister(e)} className="glass-panel grid gap-3 p-4 sm:grid-cols-5">
        <input
          type="text"
          placeholder="Camera ID (e.g. cam-lab-1)"
          value={newId}
          onChange={(e) => setNewId(e.target.value)}
          required
          className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
        />
        <input
          type="text"
          placeholder="Camera Name"
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          required
          className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
        />
        <input
          type="text"
          placeholder="Location (e.g. North Gate)"
          value={newLocation}
          onChange={(e) => setNewLocation(e.target.value)}
          className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
        />
        <select
          aria-label="New camera source type"
          value={newSource}
          onChange={(e) =>
            setNewSource(e.target.value as "browser_webcam" | "opencv_webcam" | "synthetic_test")
          }
          className="rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-xs text-slate-100"
        >
          <option value="browser_webcam">Browser Webcam</option>
          <option value="opencv_webcam">Server OpenCV Camera</option>
          <option value="synthetic_test">Diagnostic Test Mode</option>
        </select>
        <button type="submit" disabled={creating} className="btn-primary text-xs">
          <Plus className="h-4 w-4" />
          {creating ? "Adding..." : "Register Camera"}
        </button>
      </form>

      {/* Camera Grid */}
      <div className="grid gap-5 md:grid-cols-2">
        {fleet?.cameras.map((cam) => (
          <CameraTile
            key={cam.camera_id}
            camera={cam}
            onChanged={() => void loadFleet()}
            onError={(msg) => setError(msg)}
          />
        ))}
      </div>

      {/* Platform Limitation Note */}
      {fleet?.platform_notes && (
        <div className="glass-panel flex items-start gap-3 p-4 text-xs text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-400" />
          <ul className="space-y-1">
            {fleet.platform_notes.map((note, idx) => (
              <li key={idx}>• {note}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
