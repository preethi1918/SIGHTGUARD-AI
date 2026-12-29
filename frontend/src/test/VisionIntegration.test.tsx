import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ComputerVisionLab } from "../pages/ComputerVisionLab";
import { LiveMonitoring } from "../pages/LiveMonitoring";

class VisionMockWebSocket {
  static instances: VisionMockWebSocket[] = [];
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;

  readyState = VisionMockWebSocket.CONNECTING;
  binaryType = "blob";
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(_url: string) {
    VisionMockWebSocket.instances.push(this);
  }
  send() {}
  close() {
    this.readyState = VisionMockWebSocket.CLOSED;
    this.onclose?.(new CloseEvent("close"));
  }
  triggerOpen() {
    this.readyState = VisionMockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }
  triggerMessage(payload: Record<string, unknown>) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }
}

describe("Commit 3 Vision Engine Frontend Compatibility", () => {
  const visionStatusMissing = {
    backend: "mediapipe_tasks_pose_landmarker",
    model_loaded: false,
    status: "model_asset_missing",
    model_path: "backend/models/pose_landmarker_lite.task",
    confidence_threshold: 0.4,
    presence_threshold: 0.4,
    tracking_threshold: 0.4,
    num_poses: 4,
    inference_ms: 0,
    avg_inference_ms: 0,
    inference_fps: 0,
    frames_analyzed: 0,
    activity_model_source: "pose_kinematic_rules",
    last_error: "PoseLandmarker model asset not found.",
  };

  beforeEach(() => {
    VisionMockWebSocket.instances = [];
    Object.defineProperty(HTMLMediaElement.prototype, "play", {
      configurable: true,
      writable: true,
      value: vi.fn().mockResolvedValue(undefined),
    });
    vi.stubGlobal("WebSocket", VisionMockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("ComputerVisionLab surfaces honest missing-model status and updates thresholds", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/vision/config") && init?.method === "POST") {
        return new Response(
          JSON.stringify({ ...visionStatusMissing, confidence_threshold: 0.6 }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify(visionStatusMissing), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ComputerVisionLab />);
    await waitFor(() => {
      expect(screen.getByText(/model_asset_missing/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/PoseLandmarker model asset not found/i)).toBeInTheDocument();

    const slider = screen.getByRole("slider");
    fireEvent.change(slider, { target: { value: "0.6" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/vision/config",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("LiveMonitoring renders pose telemetry and activity counts from WebSocket frames", async () => {
    const mockStream = {
      getTracks: () => [{ stop: vi.fn() }],
      getVideoTracks: () => [{ label: "Mock Webcam", stop: vi.fn() }],
    } as unknown as MediaStream;

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        enumerateDevices: vi.fn().mockResolvedValue([]),
        getUserMedia: vi.fn().mockResolvedValue(mockStream),
      },
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/vision/status")) {
          return new Response(JSON.stringify({ ...visionStatusMissing, model_loaded: true, status: "ready", last_error: null }), { status: 200 });
        }
        if (url.includes("/api/camera/devices")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/camera/start")) {
          return new Response(
            JSON.stringify({
              running: true,
              source: "browser_webcam",
              device_index: 0,
              device_label: "Mock Webcam",
              session_id: 9,
              frames_processed: 0,
              fps: 0,
              is_test_mode: false,
              last_error: null,
              active_profile_slug: "workplace_safety",
            }),
            { status: 200 }
          );
        }
        return new Response(
          JSON.stringify({
            running: false,
            source: "idle",
            device_index: 0,
            device_label: "No Active Camera",
            session_id: null,
            frames_processed: 0,
            fps: 0,
            is_test_mode: false,
            last_error: null,
            active_profile_slug: "workplace_safety",
          }),
          { status: 200 }
        );
      })
    );

    render(<LiveMonitoring />);
    fireEvent.click(screen.getByRole("button", { name: /Start Monitoring/i }));

    await waitFor(() => {
      expect(VisionMockWebSocket.instances.length).toBe(1);
    });

    act(() => {
      const ws = VisionMockWebSocket.instances[0];
      ws.triggerOpen();
      ws.triggerMessage({
        type: "frame",
        timestamp: "2026-12-29T06:00:00Z",
        session_id: 9,
        profile_slug: "workplace_safety",
        is_test_mode: false,
        camera_source: "browser_webcam",
        fps: 14.5,
        frames_processed: 3,
        frame_width: 640,
        frame_height: 480,
        person_count: 1,
        detections: [
          {
            label: "person",
            confidence: 0.91,
            bbox: [120, 40, 320, 420],
            track_id: 1,
            activity: "waving",
          },
        ],
        tracks: [
          {
            track_id: 1,
            bbox: [120, 40, 320, 420],
            confidence: 0.91,
            velocity: [0, 0],
            speed: 0.02,
            dwell_seconds: 0,
            activity: "waving",
            activity_confidence: 0.78,
            is_fall_candidate: false,
            landmarks: Array.from({ length: 33 }, (_, index) => ({
              index,
              x: 0.5,
              y: 0.5,
              z: 0,
              visibility: 0.9,
              presence: 0.9,
            })),
          },
        ],
        ocr_items: [],
        ocr_text: "",
        activities: { waving: 1 },
        profile_insights: { fall_candidates: 0, hands_raised: 1 },
        model_info: { model_loaded: true, inference_ms: 18.4 },
      });
    });

    expect(screen.getByText("18.4 ms")).toBeInTheDocument();
    expect(screen.getByText("waving (1)")).toBeInTheDocument();
  });

  it("ComputerVisionLab displays CPU, memory, P95 latency and updates performance config", async () => {
    const basePerf = {
      sample_every_n_frames: 1,
      max_processing_width: 640,
      max_processing_height: 480,
      min_inference_interval_ms: 0,
      max_inflight_frames: 4,
      consecutive_error_recovery_threshold: 3,
      inflight_frames: 0,
      frames_total: 12,
      frames_analyzed: 10,
      frames_skipped_sampling: 2,
      frames_skipped_backpressure: 0,
      inference_errors: 0,
      recovery_attempts: 0,
      last_inference_ms: 11.2,
      avg_inference_ms: 12.4,
      p95_inference_ms: 19.5,
      cpu_percent: 14.3,
      memory_rss_mb: 142.5,
      per_camera: {},
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/vision/performance") && init?.method === "PUT") {
        return new Response(
          JSON.stringify({ ...basePerf, max_processing_width: 480, max_processing_height: 360 }),
          { status: 200 }
        );
      }
      if (url.includes("/api/vision/performance")) {
        return new Response(JSON.stringify(basePerf), { status: 200 });
      }
      return new Response(JSON.stringify(visionStatusMissing), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<ComputerVisionLab />);

    await waitFor(() => {
      expect(screen.getByText(/Inference Optimization & Resource Telemetry/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/CPU: 14.3%/i)).toBeInTheDocument();
    expect(screen.getByText(/RAM: 142.5 MiB/i)).toBeInTheDocument();
    expect(screen.getByText(/P95: 19.5 ms/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Processing Resolution"), {
      target: { value: "480x360" },
    });

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/vision/performance",
        expect.objectContaining({ method: "PUT" })
      );
    });
  });
});
