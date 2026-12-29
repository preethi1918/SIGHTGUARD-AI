import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LiveMonitoring } from "../pages/LiveMonitoring";
import { WorkplaceSafety } from "../pages/WorkplaceSafety";

class BehaviourMockWebSocket {
  static instances: BehaviourMockWebSocket[] = [];
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;

  readyState = BehaviourMockWebSocket.CONNECTING;
  binaryType = "blob";
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(_url: string) {
    BehaviourMockWebSocket.instances.push(this);
  }
  send() {}
  close() {
    this.readyState = BehaviourMockWebSocket.CLOSED;
    this.onclose?.(new CloseEvent("close"));
  }
  triggerOpen() {
    this.readyState = BehaviourMockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }
  triggerMessage(payload: Record<string, unknown>) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }
}

describe("Commit 4 Behaviour & Incident Frontend Integration", () => {
  const sampleConfig = {
    fall_detection_enabled: true,
    loitering_detection_enabled: true,
    restricted_zone_enabled: true,
    unusual_movement_enabled: true,
    restricted_zone_polygon: [
      [0.62, 0.15],
      [0.96, 0.15],
      [0.96, 0.92],
      [0.62, 0.92],
    ],
    loitering_duration_seconds: 8.0,
    min_consecutive_frames: 3,
    event_confidence_threshold: 0.55,
    fall_confidence_threshold: 0.65,
    cooldown_seconds: 10.0,
    unusual_speed_threshold: 0.42,
  };

  const sampleIncident = {
    id: 11,
    session_id: 4,
    event_id: 21,
    profile_slug: "workplace_safety",
    incident_type: "fall_like_candidate",
    risk_level: "HIGH",
    status: "open",
    summary: "Subject #1 exhibited fall-like downward hip motion (candidate requiring verification).",
    requires_verification: true,
    is_candidate: true,
    confidence: 0.88,
    camera_id: "browser_webcam:0",
    track_id: 1,
    consecutive_frames: 3,
    acknowledged_by: null,
    resolved_at: null,
    created_at: "2026-12-29T06:10:00Z",
  };

  beforeEach(() => {
    BehaviourMockWebSocket.instances = [];
    Object.defineProperty(HTMLMediaElement.prototype, "play", {
      configurable: true,
      writable: true,
      value: vi.fn().mockResolvedValue(undefined),
    });
    vi.stubGlobal("WebSocket", BehaviourMockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("WorkplaceSafety renders incidents, saves behaviour config, and resolves incident", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/api/behaviour/config") && init?.method === "POST") {
        return new Response(JSON.stringify({ ...sampleConfig, loitering_duration_seconds: 12 }), {
          status: 200,
        });
      }
      if (url.includes("/api/behaviour/config")) {
        return new Response(JSON.stringify(sampleConfig), { status: 200 });
      }
      if (url.includes("/api/behaviour/incidents/11/acknowledge")) {
        return new Response(
          JSON.stringify({ ...sampleIncident, status: "acknowledged", acknowledged_by: "local_operator" }),
          { status: 200 }
        );
      }
      if (url.includes("/api/behaviour/incidents/11/resolve")) {
        return new Response(
          JSON.stringify({ ...sampleIncident, status: "resolved", resolved_at: "2026-12-29T06:12:00Z" }),
          { status: 200 }
        );
      }
      if (url.includes("/api/behaviour/incidents")) {
        return new Response(JSON.stringify([sampleIncident]), { status: 200 });
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <WorkplaceSafety />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/fall like candidate/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Candidate · Verify/i)).toBeInTheDocument();
    expect(screen.getAllByText("HIGH").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: /Save Behaviour Rules/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/behaviour/config",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Acknowledge/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/behaviour/incidents/11/acknowledge",
        expect.objectContaining({ method: "POST" })
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Resolve/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/behaviour/incidents/11/resolve",
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("LiveMonitoring renders live risk badge and incident notifications from WebSocket", async () => {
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
        if (url.includes("/api/camera/devices")) return new Response("[]", { status: 200 });
        if (url.includes("/api/camera/start")) {
          return new Response(
            JSON.stringify({
              running: true,
              source: "browser_webcam",
              device_index: 0,
              device_label: "Mock Webcam",
              session_id: 4,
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
      expect(BehaviourMockWebSocket.instances.length).toBe(1);
    });

    act(() => {
      const ws = BehaviourMockWebSocket.instances[0];
      ws.triggerOpen();
      ws.triggerMessage({
        type: "frame",
        timestamp: "2026-12-29T06:15:00Z",
        session_id: 4,
        profile_slug: "workplace_safety",
        is_test_mode: false,
        camera_source: "browser_webcam",
        fps: 12.0,
        frames_processed: 5,
        frame_width: 640,
        frame_height: 480,
        person_count: 1,
        detections: [],
        tracks: [],
        ocr_items: [],
        ocr_text: "",
        activities: { standing: 1 },
        profile_insights: {
          highest_risk_level: "HIGH",
          restricted_zone_enabled: true,
          restricted_zone_polygon: sampleConfig.restricted_zone_polygon,
          zone_breach_count: 1,
          recent_incidents: [
            {
              event_type: "restricted_zone_breach",
              risk_level: "HIGH",
              confidence: 0.89,
              timestamp: "2026-12-29T06:15:00Z",
              camera_id: "browser_webcam:0",
              track_id: 1,
              summary: "Subject #1 entered configured restricted polygon zone over 3 consecutive frames.",
              is_candidate: false,
              requires_verification: true,
              consecutive_frames: 3,
            },
          ],
        },
      });
    });

    expect(screen.getByTestId("risk-level-badge")).toHaveTextContent("HIGH RISK");
    expect(screen.getByText(/restricted zone breach/i)).toBeInTheDocument();
  });
});
