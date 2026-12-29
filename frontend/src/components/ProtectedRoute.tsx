import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { LoadingState } from "./StatusStates";
import { useAuth } from "../context/AuthContext";
import type { UserRole } from "../types";

export function ProtectedRoute({
  children,
  allowedRoles,
}: {
  children: React.ReactNode;
  allowedRoles?: UserRole[];
}) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-obsidian-950 p-6">
        <LoadingState label="Verifying authenticated session..." />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <div className="glass-panel mx-auto mt-10 max-w-lg p-6 text-center">
        <ShieldAlert className="mx-auto h-10 w-10 text-amber-400" />
        <h2 className="mt-3 text-lg font-semibold text-white">Access Restricted</h2>
        <p className="mt-2 text-sm text-slate-400">
          Your role (<span className="font-semibold text-blue-300">{user.role}</span>) does
          not have permission to operate this module.
        </p>
      </div>
    );
  }

  return <>{children}</>;
}
