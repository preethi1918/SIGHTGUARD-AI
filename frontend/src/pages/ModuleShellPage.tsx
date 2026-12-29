import { SectionHeader } from "../components/StatusStates";
import type { SystemCapabilities } from "../types";

export function ModuleShellPage({
  title,
  subtitle,
  capabilities,
}: {
  title: string;
  subtitle: string;
  capabilities: SystemCapabilities | null;
}) {
  return (
    <div>
      <SectionHeader title={title} subtitle={subtitle} />
      <div className="glass-panel p-6">
        <p className="text-sm text-slate-300">
          Connected to <span className="font-semibold text-blue-300">SIGHTGUARD AI</span>{" "}
          backend v{capabilities?.version ?? "1.0.0"}.
        </p>
        <p className="mt-2 text-xs text-slate-400">
          Local processing only:{" "}
          <span className="text-emerald-400">
            {capabilities?.local_processing_only ? "Enabled" : "Disabled"}
          </span>{" "}
          · Biometric ID:{" "}
          <span className="text-emerald-400">
            {capabilities?.biometric_identification_enabled ? "Enabled" : "Strictly Disabled"}
          </span>
        </p>
      </div>
    </div>
  );
}
