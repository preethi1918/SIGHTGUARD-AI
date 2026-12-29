import { useCallback, useEffect, useState } from "react";
import { Bell, Check, CheckCheck, Volume2, VolumeX } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../services/api";
import type { AlertNotificationItem, NotificationSetting } from "../types";

function playAlertChime(severity: string) {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.value = severity === "HIGH" ? 880 : severity === "MEDIUM" ? 660 : 520;
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.25);
  } catch {
    // Ignore audio context autoplay restrictions cleanly
  }
}

export function NotificationCenter() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AlertNotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [settings, setSettings] = useState<NotificationSetting | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [list, countRes, cfg] = await Promise.all([
        api.getNotifications({ limit: 15 }),
        api.getUnreadNotificationCount(),
        api.getNotificationSettings(),
      ]);
      if (Array.isArray(list)) setItems(list);
      if (typeof countRes?.unread_count === "number") setUnreadCount(countRes.unread_count);
      if (cfg && typeof cfg.enabled === "boolean") setSettings(cfg);
    } catch {
      // Keep header clean when backend is booting or mocked minimally
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const handleIncomingAlerts = (ev: Event) => {
      const detail = (ev as CustomEvent<Array<Record<string, unknown>>>).detail;
      if (!Array.isArray(detail) || detail.length === 0) return;

      void refresh();

      for (const alert of detail) {
        const severity = String(alert.severity ?? "MEDIUM");
        const title = String(alert.title ?? "Safety Alert");
        const message = String(alert.message ?? "");

        if (settings?.sound_enabled) {
          playAlertChime(severity);
        }
        if (
          settings?.browser_notifications_enabled &&
          typeof Notification !== "undefined" &&
          Notification.permission === "granted"
        ) {
          try {
            new Notification(`SIGHTGUARD AI · ${severity}`, {
              body: `${title}: ${message}`,
            });
          } catch {
            // Browser notification creation failed; continue safely
          }
        }
      }
    };

    window.addEventListener("sightguard:alerts", handleIncomingAlerts);
    return () => window.removeEventListener("sightguard:alerts", handleIncomingAlerts);
  }, [refresh, settings]);

  const toggleSound = async () => {
    if (!settings) return;
    try {
      const updated = await api.updateNotificationSettings({
        sound_enabled: !settings.sound_enabled,
      });
      setSettings(updated);
    } catch {
      // ignore transient API errors
    }
  };

  const toggleBrowserPush = async () => {
    if (!settings) return;
    let perm: NotificationPermission =
      typeof Notification !== "undefined" ? Notification.permission : "denied";
    if (!settings.browser_notifications_enabled && typeof Notification !== "undefined" && perm === "default") {
      perm = await Notification.requestPermission();
    }
    const enable = !settings.browser_notifications_enabled && perm === "granted";
    try {
      const updated = await api.updateNotificationSettings({
        browser_notifications_enabled: enable,
      });
      setSettings(updated);
    } catch {
      // ignore transient API errors
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await api.markAllNotificationsRead();
      await refresh();
    } catch {
      // ignore
    }
  };

  const handleAcknowledge = async (id: number) => {
    try {
      await api.acknowledgeNotification(id);
      await refresh();
    } catch {
      // ignore
    }
  };

  return (
    <div className="relative">
      <button
        type="button"
        data-testid="notification-bell"
        onClick={() => setOpen((v) => !v)}
        aria-label="Toggle notification center"
        className="relative inline-flex items-center justify-center rounded-lg border border-slate-800 bg-obsidian-900 p-2 text-slate-300 transition-colors hover:border-blue-500/40 hover:text-white"
      >
        <Bell className="h-4 w-4" />
        {unreadCount > 0 && (
          <span
            data-testid="notification-unread-badge"
            className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-bold text-white"
          >
            {unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div
          data-testid="notification-drawer"
          className="glass-panel absolute right-0 z-50 mt-2 w-80 sm:w-96 p-4 shadow-2xl"
        >
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div>
              <h3 className="text-sm font-semibold text-white">Alert Center</h3>
              <p className="text-[11px] text-slate-400">Verified safety notifications</p>
            </div>
            <div className="flex items-center gap-1.5">
              {settings && (
                <button
                  type="button"
                  onClick={() => void toggleSound()}
                  aria-label="Toggle alert sound"
                  className="rounded-md border border-slate-800 bg-obsidian-950 p-1.5 text-slate-300 hover:text-white"
                  title={settings.sound_enabled ? "Mute alert sound" : "Enable alert sound"}
                >
                  {settings.sound_enabled ? (
                    <Volume2 className="h-3.5 w-3.5 text-blue-400" />
                  ) : (
                    <VolumeX className="h-3.5 w-3.5 text-slate-500" />
                  )}
                </button>
              )}
              <button
                type="button"
                onClick={() => void handleMarkAllRead()}
                className="rounded-md border border-slate-800 bg-obsidian-950 px-2 py-1 text-[11px] text-slate-300 hover:text-white"
              >
                <CheckCheck className="inline h-3 w-3 mr-1" />
                Read all
              </button>
            </div>
          </div>

          {settings && (
            <div className="my-2 flex items-center justify-between rounded-lg border border-slate-800/80 bg-obsidian-950/60 px-2.5 py-2 text-[11px]">
              <span className="text-slate-300">Browser Push Alerts</span>
              <button
                type="button"
                onClick={() => void toggleBrowserPush()}
                className={`rounded px-2 py-0.5 font-medium ${
                  settings.browser_notifications_enabled
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-slate-800 text-slate-300 hover:bg-slate-700"
                }`}
              >
                {settings.browser_notifications_enabled ? "Enabled" : "Enable"}
              </button>
            </div>
          )}

          <div className="max-h-64 space-y-2 overflow-y-auto py-1">
            {items.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-400">
                No notifications yet. Alerts trigger only from verified events.
              </p>
            ) : (
              items.map((item) => (
                <div
                  key={item.id}
                  className="rounded-lg border border-slate-800/90 bg-obsidian-950/75 p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                        item.severity === "HIGH"
                          ? "bg-rose-500/20 text-rose-300"
                          : item.severity === "MEDIUM"
                            ? "bg-amber-500/20 text-amber-300"
                            : "bg-sky-500/20 text-sky-300"
                      }`}
                    >
                      {item.severity}
                    </span>
                    <span className="font-mono text-[10px] text-slate-400">{item.camera_id}</span>
                  </div>
                  <div className="mt-1 font-medium text-white">{item.title}</div>
                  <p className="mt-0.5 text-[11px] text-slate-400 line-clamp-2">{item.message}</p>
                  <div className="mt-2 flex items-center justify-between text-[10px] text-slate-500">
                    <span>{item.status}</span>
                    {item.status === "unread" || item.status === "read" ? (
                      <button
                        type="button"
                        onClick={() => void handleAcknowledge(item.id)}
                        className="inline-flex items-center gap-1 text-blue-300 hover:text-blue-200"
                      >
                        <Check className="h-3 w-3" />
                        Acknowledge
                      </button>
                    ) : null}
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="mt-2 border-t border-slate-800 pt-2 text-right">
            <Link
              to="/events"
              onClick={() => setOpen(false)}
              className="text-xs font-medium text-blue-400 hover:text-blue-300"
            >
              Open Event & Notification History →
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
