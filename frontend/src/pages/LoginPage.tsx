import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, Lock, ShieldCheck, UserPlus } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { api } from "../services/api";
import type { UserRole } from "../types";

export function LoginPage() {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [hasRegisteredUsers, setHasRegisteredUsers] = useState<boolean>(true);
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [bootstrapRole, setBootstrapRole] = useState<UserRole>("administrator");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      navigate("/", { replace: true });
    }
  }, [user, navigate]);

  useEffect(() => {
    let active = true;
    api
      .getBootstrapStatus()
      .then((res) => {
        if (!active) return;
        setHasRegisteredUsers(res.has_registered_users);
        if (!res.has_registered_users) {
          setMode("register");
        }
      })
      .catch(() => {
        // Keep login default if health/bootstrap query fails
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(username.trim(), password);
      } else {
        await register({
          username: username.trim(),
          display_name: displayName.trim() || username.trim(),
          password,
          ...(hasRegisteredUsers ? {} : { role: bootstrapRole }),
        });
      }
      navigate("/", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-obsidian-950 px-4 py-10 text-slate-100">
      <div className="glass-panel w-full max-w-md p-6 sm:p-8">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-cyan-500 text-white shadow-md shadow-blue-600/30">
            <Eye className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">SIGHTGUARD AI</h1>
            <p className="text-xs text-slate-400">
              One Camera. Multiple Intelligence Systems.
            </p>
          </div>
        </div>

        <div className="mt-6 flex rounded-lg border border-slate-800 bg-obsidian-950 p-1">
          <button
            type="button"
            onClick={() => {
              setMode("login");
              setError(null);
            }}
            className={`flex-1 rounded-md py-2 text-xs font-semibold transition-colors ${
              mode === "login" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            <Lock className="mr-1.5 inline h-3.5 w-3.5" />
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("register");
              setError(null);
            }}
            className={`flex-1 rounded-md py-2 text-xs font-semibold transition-colors ${
              mode === "register" ? "bg-blue-600 text-white" : "text-slate-400 hover:text-white"
            }`}
          >
            <UserPlus className="mr-1.5 inline h-3.5 w-3.5" />
            Create Account
          </button>
        </div>

        {!hasRegisteredUsers && (
          <div className="mt-4 rounded-lg border border-blue-500/30 bg-blue-500/10 p-3 text-xs text-blue-200">
            First-time setup detected. The initial registered account can initialize the workspace
            administrator role.
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200"
          >
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="auth-username" className="block text-xs font-medium text-slate-300">
              Username
            </label>
            <input
              id="auth-username"
              type="text"
              required
              minLength={3}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="operator_username"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-white focus:border-blue-500 focus:outline-none"
            />
          </div>

          {mode === "register" && (
            <div>
              <label
                htmlFor="auth-display-name"
                className="block text-xs font-medium text-slate-300"
              >
                Display Name
              </label>
              <input
                id="auth-display-name"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Safety Operator"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-white focus:border-blue-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label htmlFor="auth-password" className="block text-xs font-medium text-slate-300">
              Password
            </label>
            <input
              id="auth-password"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-white focus:border-blue-500 focus:outline-none"
            />
          </div>

          {mode === "register" && !hasRegisteredUsers && (
            <div>
              <label htmlFor="auth-role" className="block text-xs font-medium text-slate-300">
                Initial Workspace Role
              </label>
              <select
                id="auth-role"
                value={bootstrapRole}
                onChange={(e) => setBootstrapRole(e.target.value as UserRole)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-obsidian-950 px-3 py-2 text-sm text-white focus:border-blue-500 focus:outline-none"
              >
                <option value="administrator">Administrator</option>
                <option value="security_manager">Security Manager</option>
                <option value="monitoring_operator">Monitoring Operator</option>
                <option value="viewer">Viewer</option>
              </select>
            </div>
          )}

          {mode === "register" && hasRegisteredUsers && (
            <p className="text-[11px] text-slate-400">
              Self-registered accounts start as <span className="text-slate-200">viewer</span>. An
              Administrator can elevate permissions from Privacy & Settings.
            </p>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-blue-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-blue-500 disabled:opacity-50"
          >
            {submitting
              ? "Authenticating..."
              : mode === "login"
                ? "Sign In to Workspace"
                : "Create Account & Continue"}
          </button>
        </form>

        <div className="mt-6 flex items-center gap-2 border-t border-slate-800 pt-4 text-[11px] text-slate-400">
          <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0" />
          <span>PBKDF2 password hashing, JWT session security, zero biometric storage.</span>
        </div>
      </div>
    </div>
  );
}
