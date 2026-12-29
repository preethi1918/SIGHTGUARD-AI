import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LiveMonitoring } from "../pages/LiveMonitoring";

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;

  url: string;
  readyState = MockWebSocket.CONNECTING;
  binaryType = "blob";
  sent: unknown[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: unknown) {
    this.sent.push(data);
  }

  close() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.(new CloseEvent("close"));
  }

  triggerOpen() {
    this.readyState = MockWebSocket.OPEN;
    this.onopen?.(new Event("open"));
  }

  triggerMessage(payload: Record<string, unknown>) {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(payload) }));
  }

  triggerUnexpectedClose() {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.(new CloseEvent("close"));
  }
}

describe("LiveMonitoring", () => {
  const stopTrackSpy = vi.fn();

  beforeEach(() => {
    MockWebSocket.instances = [];
    stopTrackSpy.mockReset();
    Object.defineProperty(HTMLMediaElement.prototype, "play", {
      configurable: true,
      writable: true,
      value: vi.fn().mockResolvedValue(undefined),
    });
    vi.stubGlobal("WebSocket", MockWebSocket as unknown as typeof WebSocket);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/api/camera/devices")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        if (url.includes("/api/camera/start")) {
          return new Response(
            JSON.stringify({
              running: true,
              source: "browser_webcam",
              device_index: 0,
              device_label: "Mock Laptop Webcam",
              session_id: 42,
              frames_processed: 0,
              fps: 0,
              is_test_mode: false,
              last_error: null,
              active_profile_slug: "workplace_safety",
            }),
            { status: 200 }
          );
        }
        if (url.includes("/api/camera/stop")) {
          return new Response(
            JSON.stringify({
              running: false,
              source: "idle",
              device_index: 0,
              device_label: "No Active Camera",
              session_id: null,
              frames_processed: 12,
              fps: 10.5,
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
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("handles camera permission denied cleanly", async () => {
    const err = new DOMException("Permission denied", "NotAllowedError");
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        enumerateDevices: vi.fn().mockResolvedValue([]),
        getUserMedia: vi.fn().mockRejectedValue(err),
      },
    });

    render(<LiveMonitoring />);
    fireEvent.click(screen.getByRole("button", { name: /Start Monitoring/i }));

    await waitFor(() => {
      expect(screen.getByText(/Camera Permission Denied/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Use Diagnostic Test Mode/i })).toBeInTheDocument();
  });

  it("handles missing camera hardware cleanly", async () => {
    const err = new DOMException("Requested device not found", "NotFoundError");
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        enumerateDevices: vi.fn().mockResolvedValue([]),
        getUserMedia: vi.fn().mockRejectedValue(err),
      },
    });

    render(<LiveMonitoring />);
    fireEvent.click(screen.getByRole("button", { name: /Start Monitoring/i }));

    await waitFor(() => {
      expect(screen.getByText(/Camera Hardware Unavailable/i)).toBeInTheDocument();
    });
  });

  it("streams mocked webcam frames, reconnects on drop, and cleans up on stop", async () => {
    const mockStream = {
      getTracks: () => [{ stop: stopTrackSpy }],
      getVideoTracks: () => [{ label: "Mock Laptop Webcam", stop: stopTrackSpy }],
    } as unknown as MediaStream;

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        enumerateDevices: vi
          .fn()
          .mockResolvedValue([{ kind: "videoinput", deviceId: "cam-1", label: "Mock Laptop Webcam" }]),
        getUserMedia: vi.fn().mockResolvedValue(mockStream),
      },
    });

    render(<LiveMonitoring />);
    fireEvent.click(screen.getByRole("button", { name: /Start Monitoring/i }));

    await waitFor(() => {
      expect(MockWebSocket.instances.length).toBe(1);
    });

    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.triggerOpen();
      ws.triggerMessage({
        type: "frame",
        timestamp: "2026-12-29T05:00:00Z",
        session_id: 42,
        profile_slug: "workplace_safety",
        is_test_mode: false,
        camera_source: "browser_webcam",
        fps: 10.2,
        frames_processed: 5,
        person_count: 0,
        detections: [],
        tracks: [],
        ocr_items: [],
        ocr_text: "",
        activities: {},
        profile_insights: {},
      });
    });

    expect(screen.getAllByText(/10\.2\s*FPS/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("42")).toBeInTheDocument();

    // Unexpected close triggers reconnection indicator
    act(() => {
      ws.triggerUnexpectedClose();
    });
    expect(screen.getByText(/Reconnecting \(1\/5\)/i)).toBeInTheDocument();

    // Stop monitoring cleans up tracks and stops backend session
    fireEvent.click(screen.getByRole("button", { name: /Stop Monitoring/i }));
    await waitFor(() => {
      expect(stopTrackSpy).toHaveBeenCalled();
    });
    expect(screen.getByText(/Camera stream is stopped/i)).toBeInTheDocument();
  });
});
