import { useCallback, useEffect, useRef, useState } from "react";
import { api, buildWsUrl } from "../services/api";
import type { CameraDevice, CameraStatus, LiveFrameTelemetry } from "../types";

export type CameraSourceMode = "browser_webcam" | "opencv_webcam" | "synthetic_test";
export type PermissionStateKind = "prompt" | "granted" | "denied" | "unavailable" | "unsupported";
export type WsConnectionState =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "error";

export interface CameraStreamError {
  code: "permission_denied" | "camera_unavailable" | "browser_unsupported" | "stream_error";
  message: string;
}

const MAX_RECONNECT_ATTEMPTS = 5;
const TARGET_UPLOAD_INTERVAL_MS = 100; // ~10 FPS efficient upload cadence

function classifyMediaError(err: unknown): CameraStreamError {
  const errObj = err as { name?: unknown; message?: unknown } | null;
  const name = typeof errObj?.name === "string" ? errObj.name : "";
  const message =
    typeof errObj?.message === "string" && errObj.message
      ? errObj.message
      : "Unexpected camera initialization failure.";

  if (name === "NotAllowedError" || name === "PermissionDeniedError" || name === "SecurityError") {
    return {
      code: "permission_denied",
      message:
        "Camera permission was denied. Allow webcam access in your browser address bar, or switch to Diagnostic Test Mode.",
    };
  }
  if (
    name === "NotFoundError" ||
    name === "DevicesNotFoundError" ||
    name === "OverconstrainedError" ||
    name === "NotReadableError" ||
    name === "TrackStartError"
  ) {
    return {
      code: "camera_unavailable",
      message:
        "No usable webcam device was found or the camera is occupied by another application. Connect a camera or use Diagnostic Test Mode.",
    };
  }
  return {
    code: "stream_error",
    message,
  };
}

export function useCameraStream() {
  const [sourceMode, setSourceMode] = useState<CameraSourceMode>("browser_webcam");
  const [permissionState, setPermissionState] = useState<PermissionStateKind>("prompt");
  const [browserDevices, setBrowserDevices] = useState<MediaDeviceInfo[]>([]);
  const [backendDevices, setBackendDevices] = useState<CameraDevice[]>([]);
  const [selectedBrowserDeviceId, setSelectedBrowserDeviceId] = useState<string>("");
  const [selectedBackendIndex, setSelectedBackendIndex] = useState<number>(0);

  const [streaming, setStreaming] = useState(false);
  const [starting, setStarting] = useState(false);
  const [connectionState, setConnectionState] = useState<WsConnectionState>("disconnected");
  const [reconnectAttempt, setReconnectAttempt] = useState(0);
  const [cameraError, setCameraError] = useState<CameraStreamError | null>(null);
  const [telemetry, setTelemetry] = useState<LiveFrameTelemetry | null>(null);
  const [cameraStatus, setCameraStatus] = useState<CameraStatus | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const pumpTimerRef = useRef<number | null>(null);
  const heartbeatTimerRef = useRef<number | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const manualStopRef = useRef<boolean>(false);
  const activeModeRef = useRef<CameraSourceMode>("browser_webcam");
  const streamingIntentRef = useRef<boolean>(false);
  const awaitingAckRef = useRef<boolean>(false);

  const stopMediaTracks = useCallback(() => {
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
  }, []);

  const clearTimers = useCallback(() => {
    if (pumpTimerRef.current !== null) {
      window.clearInterval(pumpTimerRef.current);
      pumpTimerRef.current = null;
    }
    if (heartbeatTimerRef.current !== null) {
      window.clearInterval(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
  }, []);

  const closeSocket = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.onopen = null;
      wsRef.current.onmessage = null;
      wsRef.current.onerror = null;
      wsRef.current.onclose = null;
      if (
        wsRef.current.readyState === WebSocket.OPEN ||
        wsRef.current.readyState === WebSocket.CONNECTING
      ) {
        wsRef.current.close();
      }
      wsRef.current = null;
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    try {
      const [devicesFromApi, status] = await Promise.all([
        api.getCameraDevices(),
        api.getCameraStatus(),
      ]);
      setBackendDevices(devicesFromApi);
      setCameraStatus(status);
    } catch {
      // Backend reachability errors are surfaced by top-level API banners or stream start
    }

    if (typeof navigator !== "undefined" && navigator.mediaDevices?.enumerateDevices) {
      try {
        const list = await navigator.mediaDevices.enumerateDevices();
        const videoInputs = list.filter((d) => d.kind === "videoinput");
        setBrowserDevices(videoInputs);
        if (videoInputs.length > 0 && !selectedBrowserDeviceId) {
          setSelectedBrowserDeviceId(videoInputs[0].deviceId);
        }
      } catch {
        // Ignore enumerateDevices restrictions before permission grant
      }
    }
  }, [selectedBrowserDeviceId]);

  useEffect(() => {
    void refreshDevices();
  }, [refreshDevices]);

  // Attach MediaStream to <video> whenever video element mounts or stream changes
  useEffect(() => {
    if (videoRef.current && mediaStreamRef.current) {
      videoRef.current.srcObject = mediaStreamRef.current;
      const playPromise = videoRef.current.play?.();
      if (playPromise && typeof playPromise.catch === "function") {
        void playPromise.catch(() => {
          // Autoplay promise may reject in headless browsers; ignore safely
        });
      }
    }
  }, [streaming, sourceMode]);

  const sendBrowserFrame = useCallback(() => {
    const ws = wsRef.current;
    const video = videoRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN || !video || awaitingAckRef.current) {
      return;
    }
    if (video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
      return;
    }

    let canvas = canvasRef.current;
    if (!canvas) {
      canvas = document.createElement("canvas");
      canvasRef.current = canvas;
    }

    const maxWidth = 640;
    const scale = video.videoWidth > maxWidth ? maxWidth / video.videoWidth : 1;
    canvas.width = Math.max(1, Math.round(video.videoWidth * scale));
    canvas.height = Math.max(1, Math.round(video.videoHeight * scale));

    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    awaitingAckRef.current = true;
    const safetyReset = window.setTimeout(() => {
      awaitingAckRef.current = false;
    }, 2000);

    const transmitBlob = (blob: Blob | null) => {
      if (!blob || !wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        window.clearTimeout(safetyReset);
        awaitingAckRef.current = false;
        return;
      }
      void blob
        .arrayBuffer()
        .then((buffer) => {
          if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
            wsRef.current.send(buffer);
          } else {
            awaitingAckRef.current = false;
          }
        })
        .catch(() => {
          window.clearTimeout(safetyReset);
          awaitingAckRef.current = false;
        });
    };

    if (typeof canvas.toBlob === "function") {
      canvas.toBlob(transmitBlob, "image/jpeg", 0.72);
    } else {
      try {
        const dataUrl = canvas.toDataURL("image/jpeg", 0.72);
        ws.send(JSON.stringify({ type: "frame", frame_jpeg: dataUrl, return_frame: false }));
      } catch {
        window.clearTimeout(safetyReset);
        awaitingAckRef.current = false;
      }
    }
  }, []);

  const connectWebSocket = useCallback(
    (attempt = 0) => {
      closeSocket();
      setConnectionState(attempt > 0 ? "reconnecting" : "connecting");
      setReconnectAttempt(attempt);

      const ws = new WebSocket(buildWsUrl("/ws/stream"));
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setConnectionState("connected");
        setReconnectAttempt(0);
        awaitingAckRef.current = false;

        heartbeatTimerRef.current = window.setInterval(() => {
          if (wsRef.current?.readyState === WebSocket.OPEN) {
            wsRef.current.send(JSON.stringify({ type: "ping" }));
          }
        }, 10000);

        if (activeModeRef.current === "browser_webcam") {
          pumpTimerRef.current = window.setInterval(sendBrowserFrame, TARGET_UPLOAD_INTERVAL_MS);
        }
      };

      ws.onmessage = (event: MessageEvent) => {
        try {
          const parsed = JSON.parse(String(event.data)) as Record<string, unknown>;
          const msgType = parsed.type;
          if (msgType === "frame") {
            awaitingAckRef.current = false;
            const frameTelemetry = parsed as unknown as LiveFrameTelemetry;
            setTelemetry(frameTelemetry);
            const alerts = frameTelemetry.profile_insights?.alerts;
            if (Array.isArray(alerts) && alerts.length > 0) {
              window.dispatchEvent(new CustomEvent("sightguard:alerts", { detail: alerts }));
            }
          } else if (msgType === "status") {
            setCameraStatus(parsed as unknown as CameraStatus);
          } else if (msgType === "error") {
            awaitingAckRef.current = false;
            setCameraError({
              code: "stream_error",
              message: String(parsed.detail ?? "WebSocket stream error."),
            });
          }
        } catch {
          awaitingAckRef.current = false;
        }
      };

      ws.onerror = () => {
        awaitingAckRef.current = false;
      };

      ws.onclose = () => {
        if (pumpTimerRef.current !== null) {
          window.clearInterval(pumpTimerRef.current);
          pumpTimerRef.current = null;
        }
        if (heartbeatTimerRef.current !== null) {
          window.clearInterval(heartbeatTimerRef.current);
          heartbeatTimerRef.current = null;
        }
        awaitingAckRef.current = false;

        if (manualStopRef.current || !streamingIntentRef.current) {
          setConnectionState("disconnected");
          return;
        }

        const nextAttempt = attempt + 1;
        if (nextAttempt <= MAX_RECONNECT_ATTEMPTS) {
          const delayMs = Math.min(8000, 1000 * Math.pow(2, attempt));
          setConnectionState("reconnecting");
          setReconnectAttempt(nextAttempt);
          reconnectTimerRef.current = window.setTimeout(() => {
            if (!manualStopRef.current && streamingIntentRef.current) {
              connectWebSocket(nextAttempt);
            }
          }, delayMs);
        } else {
          setConnectionState("error");
          setCameraError({
            code: "stream_error",
            message: "WebSocket stream disconnected after maximum reconnection attempts.",
          });
        }
      };
    },
    [closeSocket, sendBrowserFrame]
  );

  const stopMonitoring = useCallback(async () => {
    manualStopRef.current = true;
    streamingIntentRef.current = false;
    awaitingAckRef.current = false;
    clearTimers();
    closeSocket();
    stopMediaTracks();
    setStreaming(false);
    setConnectionState("disconnected");
    setReconnectAttempt(0);

    try {
      const updated = await api.stopCamera();
      setCameraStatus(updated);
    } catch {
      // Best-effort backend session stop
    }
  }, [clearTimers, closeSocket, stopMediaTracks]);

  const startMonitoring = useCallback(
    async (overrideMode?: CameraSourceMode) => {
      const mode = overrideMode ?? sourceMode;
      if (overrideMode) {
        setSourceMode(overrideMode);
      }
      setStarting(true);
      setCameraError(null);
      manualStopRef.current = false;
      activeModeRef.current = mode;

      clearTimers();
      closeSocket();
      stopMediaTracks();

      try {
        let label = "Browser Webcam";
        if (mode === "browser_webcam") {
          if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
            setPermissionState("unsupported");
            setCameraError({
              code: "browser_unsupported",
              message:
                "Browser camera capture is unsupported or requires HTTPS/localhost. Try Diagnostic Test Mode instead.",
            });
            return;
          }

          try {
            const videoConstraint: MediaTrackConstraints = selectedBrowserDeviceId
              ? {
                  deviceId: { exact: selectedBrowserDeviceId },
                  width: { ideal: 640 },
                  height: { ideal: 480 },
                  frameRate: { ideal: 15 },
                }
              : {
                  width: { ideal: 640 },
                  height: { ideal: 480 },
                  frameRate: { ideal: 15 },
                };

            const stream = await navigator.mediaDevices.getUserMedia({
              video: videoConstraint,
              audio: false,
            });
            mediaStreamRef.current = stream;
            setPermissionState("granted");

            const activeTrack = stream.getVideoTracks()[0];
            if (activeTrack?.label) {
              label = activeTrack.label;
            }
            if (navigator.mediaDevices.enumerateDevices) {
              const devs = await navigator.mediaDevices.enumerateDevices();
              setBrowserDevices(devs.filter((d) => d.kind === "videoinput"));
            }
          } catch (mediaErr) {
            const classified = classifyMediaError(mediaErr);
            setPermissionState(classified.code === "permission_denied" ? "denied" : "unavailable");
            setCameraError(classified);
            return;
          }
        } else if (mode === "synthetic_test") {
          label = "Diagnostic Test Stream (Not Live Webcam)";
        } else {
          label =
            backendDevices.find((d) => d.index === selectedBackendIndex)?.name ??
            `Local Camera ${selectedBackendIndex}`;
        }

        const status = await api.startCamera({
          source: mode,
          device_index: mode === "opencv_webcam" ? selectedBackendIndex : 0,
          device_label: label,
        });
        setCameraStatus(status);
        setTelemetry(null);
        streamingIntentRef.current = true;
        setStreaming(true);
        connectWebSocket(0);
      } catch (err) {
        stopMediaTracks();
        streamingIntentRef.current = false;
        setStreaming(false);
        setCameraError({
          code: "camera_unavailable",
          message: err instanceof Error ? err.message : "Failed to start camera monitoring.",
        });
      } finally {
        setStarting(false);
      }
    },
    [
      backendDevices,
      clearTimers,
      closeSocket,
      connectWebSocket,
      selectedBackendIndex,
      selectedBrowserDeviceId,
      sourceMode,
      stopMediaTracks,
    ]
  );

  // Clean up camera tracks, timers, and WebSocket on page unmount
  useEffect(() => {
    return () => {
      manualStopRef.current = true;
      streamingIntentRef.current = false;
      clearTimers();
      closeSocket();
      stopMediaTracks();
    };
  }, [clearTimers, closeSocket, stopMediaTracks]);

  return {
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
  };
}
