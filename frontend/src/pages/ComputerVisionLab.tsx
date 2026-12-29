import { useEffect, useState } from "react";
import { Activity, Cpu, RefreshCw, SlidersHorizontal, Upload } from "lucide-react";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { LiveFrameTelemetry, VisionPerformanceMetrics, VisionStatus } from "../types";

export function ComputerVisionLab() {
  const [status, setStatus] = useState<VisionStatus | null>(null);
  const [perf, setPerf] = useState<VisionPerformanceMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confidence, setConfidence] = useState(0.4);
  const [analysis, setAnalysis] = useState<LiveFrameTelemetry | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const loadStatus = async () => {
    setLoading(true);
    setError(null);
    try {
      const [vs, pf] = await Promise.all([
        api.getVisionStatus(),
        api.getVisionPerformance().catch(() => null),
      ]);
      setStatus(vs);
      setConfidence(vs.confidence_threshold);
      if (pf && typeof pf.sample_every_n_frames === "number") {
        setPerf(pf);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load vision engine status.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadStatus();
  }, []);

  const applyThreshold = async (val: number) => {
    setConfidence(val);
    try {
      const updated = await api.updateVisionConfig({
        confidence_threshold: val,
        presence_threshold: val,
      });
      setStatus(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update vision threshold.");
    }
  };

  const handleImageUpload = async (file: File | undefined) => {
    if (!file) return;
    setAnalyzing(true);
    setError(null);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => reject(new Error("Failed to read uploaded image."));
        reader.readAsDataURL(file);
      });
      const result = await api.analyzeFrame(dataUrl, true);
      setAnalysis(result);
      await loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Frame analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const applyPerfUpdate = async (patch: {
    sample_every_n_frames?: number;
    max_processing_width?: number;
    max_processing_height?: number;
    min_inference_interval_ms?: number;
    max_inflight_frames?: number;
  }) => {
    try {
      const updated = await api.updateVisionPerformance(patch);
      setPerf(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update performance settings.");
    }
  };

  if (loading && !status) {
    return <LoadingState label="Loading Shared Computer Vision Lab..." />;
  }

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Computer Vision Lab"
        subtitle="Inspect MediaPipe PoseLandmarker readiness, tune confidence thresholds, and test single-frame inference in memory."
        actions={
          <button
            type="button"
            onClick={() => void api.reloadVisionModel().then(setStatus)}
            className="btn-secondary"
          >
            <RefreshCw className="h-4 w-4" />
            Reload Model Asset
          </button>
        }
      />

      {error && <ErrorBanner message={error} onRetry={loadStatus} />}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="metric-card">
          <div className="text-xs text-slate-400">CV Backend</div>
          <div className="mt-1 truncate text-sm font-semibold text-white">
            {status?.backend ?? "mediapipe_tasks_pose_landmarker"}
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Model Asset Status</div>
          <div
            className={`mt-1 text-sm font-semibold ${
              status?.model_loaded ? "text-emerald-400" : "text-amber-300"
            }`}
          >
            {status?.model_loaded ? "Ready" : status?.status ?? "Unavailable"}
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Avg Inference Latency</div>
          <div className="mt-1 font-mono text-lg font-semibold text-sky-300">
            {(status?.avg_inference_ms ?? 0).toFixed(1)} ms
          </div>
        </div>
        <div className="metric-card">
          <div className="text-xs text-slate-400">Frames Analyzed</div>
          <div className="mt-1 font-mono text-lg font-semibold text-white">
            {status?.frames_analyzed ?? 0}
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="glass-panel space-y-4 p-5 lg:col-span-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
            <SlidersHorizontal className="h-4 w-4 text-blue-400" />
            Threshold & Asset Configuration
          </h2>
          <div>
            <div className="flex justify-between text-xs text-slate-300">
              <span>Min Pose Detection Confidence</span>
              <span className="font-mono text-blue-300">{confidence.toFixed(2)}</span>
            </div>
            <input
              type="range"
              min={0.15}
              max={0.9}
              step={0.05}
              value={confidence}
              onChange={(e) => void applyThreshold(Number(e.target.value))}
              className="mt-2 w-full accent-blue-500"
            />
          </div>

          <div className="rounded-lg border border-slate-800 bg-obsidian-950/70 p-3 text-xs text-slate-300">
            <div className="flex items-center gap-2 font-medium text-white">
              <Cpu className="h-4 w-4 text-blue-400" />
              Configured Pose Asset
            </div>
            <p className="mt-1 break-all font-mono text-[11px] text-slate-400">
              {status?.model_path}
            </p>
            {status?.last_error && (
              <p className="mt-2 text-amber-300">{status.last_error}</p>
            )}
          </div>

          <label className="btn-primary w-full cursor-pointer">
            <Upload className="h-4 w-4" />
            {analyzing ? "Analyzing Frame..." : "Test Image Inference (In-Memory)"}
            <input
              type="file"
              accept="image/*"
              className="hidden"
              onChange={(e) => void handleImageUpload(e.target.files?.[0])}
            />
          </label>
        </div>

        <div className="glass-panel p-5 lg:col-span-7">
          <h2 className="text-sm font-semibold text-white">Single-Frame Inspection Output</h2>
          {!analysis ? (
            <p className="mt-4 text-xs text-slate-400">
              Upload a still image to inspect live MediaPipe pose landmarks, joint angles,
              and kinematic activity estimates without storing media to disk.
            </p>
          ) : (
            <div className="mt-4 space-y-4">
              {analysis.frame_jpeg && (
                <img
                  src={`data:image/jpeg;base64,${analysis.frame_jpeg}`}
                  alt="Annotated CV lab frame"
                  className="max-h-72 w-full rounded-lg border border-slate-800 object-contain bg-obsidian-950"
                />
              )}
              <pre className="max-h-64 overflow-auto rounded-lg border border-slate-800 bg-obsidian-950 p-3 font-mono text-[11px] text-sky-200">
                {JSON.stringify(
                  {
                    person_count: analysis.person_count,
                    activities: analysis.activities,
                    detections: analysis.detections,
                    model_info: analysis.model_info,
                  },
                  null,
                  2
                )}
              </pre>
            </div>
          )}
        </div>
      </div>

      {/* Commit 12: Inference Scheduling, Sampling, Resolution & Resource Telemetry */}
      {perf && (
        <div className="glass-panel p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Activity className="h-4 w-4 text-emerald-400" />
              Inference Optimization & Resource Telemetry
            </h2>
            <div className="flex flex-wrap gap-3 font-mono text-xs text-slate-300">
              <span>CPU: {perf.cpu_percent.toFixed(1)}%</span>
              <span>RAM: {perf.memory_rss_mb.toFixed(1)} MiB</span>
              <span>P95: {perf.p95_inference_ms.toFixed(1)} ms</span>
              <span>Sample Skips: {perf.frames_skipped_sampling}</span>
              <span>Backpressure Drops: {perf.frames_skipped_backpressure}</span>
              <span>Recoveries: {perf.recovery_attempts}</span>
            </div>
          </div>

          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="block rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-300">
              <span className="block font-medium text-white">Frame Sampling (1 / N)</span>
              <input
                aria-label="Frame Sampling Interval"
                type="number"
                min={1}
                max={30}
                value={perf.sample_every_n_frames}
                onChange={(e) =>
                  void applyPerfUpdate({ sample_every_n_frames: Number(e.target.value) || 1 })
                }
                className="mt-1.5 w-full rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-white"
              />
            </label>

            <label className="block rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-300">
              <span className="block font-medium text-white">Processing Resolution</span>
              <select
                aria-label="Processing Resolution"
                value={`${perf.max_processing_width}x${perf.max_processing_height}`}
                onChange={(e) => {
                  const [w, h] = e.target.value.split("x").map(Number);
                  void applyPerfUpdate({ max_processing_width: w, max_processing_height: h });
                }}
                className="mt-1.5 w-full rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-white"
              >
                <option value="320x240">320 x 240 (Ultra Fast)</option>
                <option value="480x360">480 x 360 (Balanced)</option>
                <option value="640x480">640 x 480 (Standard)</option>
                <option value="960x540">960 x 540 (High Detail)</option>
              </select>
            </label>

            <label className="block rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-300">
              <span className="block font-medium text-white">Max Inflight Frames</span>
              <input
                aria-label="Max Inflight Frames"
                type="number"
                min={1}
                max={32}
                value={perf.max_inflight_frames}
                onChange={(e) =>
                  void applyPerfUpdate({ max_inflight_frames: Number(e.target.value) || 4 })
                }
                className="mt-1.5 w-full rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-white"
              />
            </label>

            <label className="block rounded-lg border border-slate-800 bg-obsidian-950/60 p-3 text-xs text-slate-300">
              <span className="block font-medium text-white">Min Inference Interval (ms)</span>
              <input
                aria-label="Minimum Inference Interval ms"
                type="number"
                min={0}
                max={5000}
                step={10}
                value={perf.min_inference_interval_ms}
                onChange={(e) =>
                  void applyPerfUpdate({
                    min_inference_interval_ms: Math.max(0, Number(e.target.value) || 0),
                  })
                }
                className="mt-1.5 w-full rounded border border-slate-700 bg-obsidian-900 px-2 py-1 text-white"
              />
            </label>
          </div>
        </div>
      )}
    </div>
  );
}
