import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bot,
  Camera,
  Eye,
  FlaskConical,
  GraduationCap,
  HardHat,
  History,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  LogOut,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  User as UserIcon,
  X,
} from "lucide-react";
import { useOptionalAuth } from "../context/AuthContext";
import { useOptionalTheme } from "../context/ThemeContext";
import type { HealthStatus } from "../types";
import { NotificationCenter } from "./NotificationCenter";

export const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/live", label: "Live Camera Monitoring", icon: Camera },
  { to: "/cameras", label: "Multi-Camera Grid", icon: LayoutGrid },
  { to: "/profiles", label: "Intelligence Profiles", icon: Layers },
  { to: "/workplace-safety", label: "Workplace Safety", icon: HardHat },
  { to: "/visual-assistance", label: "Visual Assistance", icon: Eye },
  { to: "/classroom", label: "Classroom Intelligence", icon: GraduationCap },
  { to: "/activity", label: "Human Activity", icon: Activity },
  { to: "/cv-lab", label: "Computer Vision Lab", icon: FlaskConical },
  { to: "/events", label: "Event & Incident History", icon: History },
  { to: "/assistant", label: "AI Assistant", icon: Bot },
  { to: "/analytics", label: "Analytics & Reports", icon: BarChart3 },
  { to: "/settings", label: "Privacy & Settings", icon: ShieldCheck },
];

export function Layout({
  health,
  children,
}: {
  health: HealthStatus | null;
  children?: React.ReactNode;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const auth = useOptionalAuth();
  const themeCtx = useOptionalTheme();
  const navigate = useNavigate();

  useEffect(() => {
    if (!mobileOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [mobileOpen]);

  const handleLogout = async () => {
    if (auth) {
      await auth.logout();
      navigate("/login", { replace: true });
    }
  };

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white shadow-sm">
            <Eye className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-wide text-white">SIGHTGUARD AI</div>
            <div className="text-[11px] text-blue-300/80">One Camera. 5 Intelligences.</div>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className="rounded-lg p-1 text-slate-400 hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav aria-label="Main navigation" className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-blue-600/20 text-blue-300 border border-blue-500/30"
                    : "text-slate-400 hover:bg-obsidian-850 hover:text-slate-100 border border-transparent"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-slate-800/80 p-4 text-xs text-slate-400">
        <div className="flex items-center gap-2 text-emerald-400">
          <ShieldCheck className="h-4 w-4" />
          <span>Local-First Privacy Mode</span>
        </div>
        <p className="mt-1 text-[11px] text-slate-500">
          No continuous video storage. Zero facial recognition.
        </p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-obsidian-950 text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-blue-600 focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white"
      >
        Skip to main content
      </a>

      {/* Desktop Sidebar */}
      <aside aria-label="Workspace sidebar" className="hidden w-64 shrink-0 border-r border-slate-800/80 bg-obsidian-900 lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
          className="fixed inset-0 z-50 flex lg:hidden"
        >
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-72 border-r border-slate-800 bg-obsidian-900">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-800/80 bg-obsidian-950/90 px-4 py-3 backdrop-blur-md lg:px-6">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-800 bg-obsidian-900 p-2 text-slate-300 hover:text-white lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="text-xs text-slate-400">
              Active Profile:{" "}
              <span className="font-semibold text-blue-300">
                {health?.active_profile_slug ?? "Loading..."}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 text-xs">
            <NotificationCenter />
            {themeCtx && (
              <button
                type="button"
                onClick={themeCtx.toggleTheme}
                aria-label={
                  themeCtx.theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
                }
                title={
                  themeCtx.theme === "dark" ? "Switch to light theme" : "Switch to dark theme"
                }
                className="inline-flex items-center gap-1 rounded-lg border border-slate-800 bg-obsidian-900 p-1.5 text-slate-300 hover:border-blue-500/40 hover:text-white"
              >
                {themeCtx.theme === "dark" ? (
                  <Sun className="h-3.5 w-3.5 text-amber-300" />
                ) : (
                  <Moon className="h-3.5 w-3.5 text-blue-600" />
                )}
              </button>
            )}
            {auth?.user && (
              <div className="hidden items-center gap-2 rounded-lg border border-slate-800 bg-obsidian-900 px-2.5 py-1 sm:flex">
                <UserIcon className="h-3.5 w-3.5 text-blue-400" />
                <span className="font-medium text-slate-200">{auth.user.username}</span>
                <span className="rounded bg-blue-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-blue-300">
                  {auth.user.role.replace(/_/g, " ")}
                </span>
              </div>
            )}
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
                health?.database_connected
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-amber-500/30 bg-amber-500/10 text-amber-300"
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health?.database_connected ? "bg-emerald-400" : "bg-amber-400"
                }`}
              />
              {health?.database_connected ? "Backend & DB Ready" : "Connecting Backend"}
            </span>
            {auth?.user && (
              <button
                type="button"
                onClick={handleLogout}
                aria-label="Sign out"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-obsidian-900 px-2.5 py-1 text-slate-300 hover:border-slate-700 hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden md:inline">Sign Out</span>
              </button>
            )}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-6">
          {children ?? <Outlet />}
        </main>
      </div>
    </div>
  );
}
