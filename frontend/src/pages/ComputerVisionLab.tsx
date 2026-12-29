import { useEffect, useState } from "react";
import { Cpu, RefreshCw, SlidersHorizontal, Upload } from "lucide-react";
import { ErrorBanner, LoadingState, SectionHeader } from "../components/StatusStates";
import { api } from "../services/api";
import type { LiveFrameTelemetry, VisionStatus } from "../types";

export function ComputerVisionLab() {
  const [status, setStatus] = useState<VisionStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [confidence, setConfidence] = useState(0.4);
  const [analysis, setAnalysis] = useState<LiveFrameTelemetry | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const loadStatus = async () => {
    setLoading(true);
    setError(null);
    try {
      const vs = await api.getVisionStatus();
      setStatus(vs);
      setConfidence(vs.confidence_threshold);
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
    </div>
  );
}
