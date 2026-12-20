import { useEffect, useState } from "react";
import { api, getStoredApiUrl, setStoredApiUrl } from "../api";
import { Badge } from "../components/ui";
import type { SystemStatus } from "../types";

export function SettingsPage({
  dark,
  onToggleTheme,
  onLogout,
}: {
  dark: boolean;
  onToggleTheme: () => void;
  onLogout: () => void;
}) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [apiUrl, setApiUrl] = useState(getStoredApiUrl());
  const [saved, setSaved] = useState(false);
  const [urlError, setUrlError] = useState("");

  useEffect(() => {
    void api.systemStatus().then(setStatus).catch(() => setStatus(null));
  }, []);

  const saveUrl = () => {
    try {
      setUrlError("");
      setStoredApiUrl(apiUrl);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setUrlError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Settings</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Model providers, privacy mode, storage runtime, and appearance.
        </p>
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Backend Connection</h2>
        <div className="flex gap-2">
          <input
            className="nexus-input"
            placeholder="Default: same-origin proxy (leave blank for Vite dev proxy)"
            value={apiUrl}
            onChange={(e) => setApiUrl(e.target.value)}
          />
          <button className="nexus-btn" onClick={saveUrl}>Save</button>
        </div>
        {saved && <div className="text-xs text-emerald-400">Saved API URL.</div>}
        {urlError && <div className="text-xs text-rose-400">{urlError}</div>}
      </div>

      {status && (
        <div className="nexus-card grid gap-4 md:grid-cols-2">
          <div>
            <div className="text-xs text-slate-500">Privacy Mode</div>
            <div className="mt-1"><Badge tone={status.privacy_mode === "local_only" ? "green" : "amber"}>{status.privacy_mode}</Badge></div>
          </div>
          <div>
            <div className="text-xs text-slate-500">Environment</div>
            <div className="mt-1 text-sm font-medium">{status.environment} (v{status.version})</div>
          </div>
          <div>
            <div className="text-xs text-slate-500">LLM Provider</div>
            <div className="mt-1 text-sm font-medium">{status.llm_provider} / {status.llm_model}</div>
          </div>
          <div>
            <div className="text-xs text-slate-500">Embedding Provider</div>
            <div className="mt-1 text-sm font-medium">{status.embedding_provider} ({status.embedding_dimension}d)</div>
          </div>
          <div>
            <div className="text-xs text-slate-500">Vector Store Mode</div>
            <div className="mt-1 text-sm font-medium">{status.qdrant_mode}</div>
          </div>
          <div>
            <div className="text-xs text-slate-500">Memory Review Period</div>
            <div className="mt-1 text-sm font-medium">{status.memory_review_days} days</div>
          </div>
        </div>
      )}

      <div className="nexus-card flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Appearance & Session</h2>
          <p className="text-xs text-slate-500">Toggle dark/light mode or sign out of this browser.</p>
        </div>
        <div className="flex gap-2">
          <button className="nexus-btn-secondary" onClick={onToggleTheme}>
            Switch to {dark ? "Light" : "Dark"} Mode
          </button>
          <button className="nexus-btn-secondary text-rose-400" onClick={onLogout}>
            Sign Out
          </button>
        </div>
      </div>
    </div>
  );
}
