import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CamerasPage } from "../pages/CamerasPage";

class GridMockWebSocket {
  static instances: GridMockWebSocket[] = [];
  static OPEN = 1;
  url: string;
  readyState = 1;
  binaryType = "blob";
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  constructor(url: string) {
    this.url = url;
    GridMockWebSocket.instances.push(this);
  }
  send() {}
  close() {
    this.onclose?.(new CloseEvent("close"));
  }
}

describe("Commit 7 Multi-Camera Grid & Management", () => {
  beforeEach(() => {
    GridMockWebSocket.instances = [];
    vi.stubGlobal("WebSocket", GridMockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders fleet health, registers a new camera, and toggles disable/start", async () => {
    const camPrimary = {
      id: 1,
      camera_id: "cam-primary",
      name: "Primary Camera",
      location: "Lobby",
      source_type: "synthetic_test",
      device_index: 0,
      browser_device_id: null,
      enabled: true,
      status: "idle",
      running: false,
      session_id: null,
      frames_processed: 0,
      fps: 0,
      uptime_seconds: 0,
      is_test_mode: false,
      last_error: null,
      open_incidents: 2,
      total_incidents: 2,
      created_at: "2026-12-29T06:30:00Z",
      updated_at: "2026-12-29T06:30:00Z",
    };

    const camEast = {
      ...camPrimary,
      id: 2,
      camera_id: "cam-east",
      name: "East Gate",
      location: "East Wing",
      open_incidents: 0,
      total_incidents: 0,
    };

    let registered = false;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/cameras") && init?.method === "POST") {
        registered = true;
        return new Response(JSON.stringify(camEast), { status: 201 });
      }
      if (url.includes("/api/cameras/cam-primary/start")) {
        return new Response(JSON.stringify({ ...camPrimary, running: true, status: "active" }), {
          status: 200,
        });
      }
      if (url.includes("/api/cameras/cam-primary/disable")) {
        return new Response(JSON.stringify({ ...camPrimary, enabled: false, status: "disabled" }), {
          status: 200,
        });
      }
      if (url.includes("/api/cameras/health")) {
        const cams = registered ? [camPrimary, camEast] : [camPrimary];
        return new Response(
          JSON.stringify({
            total_cameras: cams.length,
            active_cameras: 0,
            degraded_cameras: 0,
            disabled_cameras: 0,
            cameras: cams,
            platform_notes: ["Browser webcams use getUserMedia."],
          }),
          { status: 200 }
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<CamerasPage />);
    await waitFor(() => {
      expect(screen.getByTestId("camera-tile-cam-primary")).toBeInTheDocument();
    });
    expect(screen.getByText(/2 open/i)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Camera ID/i), { target: { value: "cam-east" } });
    fireEvent.change(screen.getByPlaceholderText(/Camera Name/i), { target: { value: "East Gate" } });
    fireEvent.click(screen.getByRole("button", { name: /Register Camera/i }));

    await waitFor(() => {
      expect(screen.getByTestId("camera-tile-cam-east")).toBeInTheDocument();
    });

    const startButtons = screen.getAllByRole("button", { name: /^Start$/i });
    fireEvent.click(startButtons[0]);
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/cameras/cam-primary/start",
        expect.objectContaining({ method: "POST" })
      );
    });
    expect(GridMockWebSocket.instances[0].url).toContain("/ws/stream/cam-primary");
  });
});
