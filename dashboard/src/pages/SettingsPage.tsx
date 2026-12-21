import { useEffect, useState } from "react";
import { api, getStoredApiUrl, setStoredApiUrl, type HealthCheckResult } from "../api";
import { Badge } from "../components/ui";
import type { SystemStatus } from "../types";

export function SettingsPage({
  dark,
  vaultId,
  onToggleTheme,
  onLogout,
}: {
  dark: boolean;
  vaultId?: string;
  onToggleTheme: () => void;
  onLogout: () => void;
}) {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [statusError, setStatusError] = useState("");
  const [apiUrl, setApiUrl] = useState(getStoredApiUrl());
  const [saved, setSaved] = useState(false);
  const [urlError, setUrlError] = useState("");
  const [healthResult, setHealthResult] = useState<HealthCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [copiedVault, setCopiedVault] = useState(false);

  const loadStatus = () => {
    setStatusError("");
    void api
      .systemStatus()
      .then(setStatus)
      .catch((err) => {
        setStatus(null);
        setStatusError(err instanceof Error ? err.message : String(err));
      });
  };

  useEffect(() => {
    loadStatus();
  }, []);

  const saveUrl = () => {
    try {
      setUrlError("");
      setStoredApiUrl(apiUrl);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
      loadStatus();
    } catch (err) {
      setUrlError(err instanceof Error ? err.message : String(err));
    }
  };

  const testConnection = async () => {
    setChecking(true);
    setHealthResult(await api.checkHealth(apiUrl));
    setChecking(false);
  };

  const copyVaultId = async () => {
    if (!vaultId) return;
    try {
      await navigator.clipboard.writeText(vaultId);
      setCopiedVault(true);
      setTimeout(() => setCopiedVault(false), 2000);
    } catch {
      // clipboard API may be unavailable outside secure context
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
        <div className="flex flex-wrap gap-2">
          <input
            className="nexus-input flex-1"
            placeholder="Default: same-origin proxy (leave blank for Vite dev proxy)"
            value={apiUrl}
            onChange={(e) => setApiUrl(e.target.value)}
          />
          <button className="nexus-btn-secondary" onClick={() => void testConnection()} disabled={checking}>
            {checking ? "Checking..." : "Test Connection"}
          </button>
          <button className="nexus-btn" onClick={saveUrl}>Save</button>
        </div>
        {saved && <div className="text-xs text-emerald-400">Saved API URL.</div>}
        {urlError && <div className="text-xs text-rose-400">{urlError}</div>}
        {healthResult && (
          <div className={`text-xs ${healthResult.ok ? "text-emerald-400" : "text-rose-400"}`}>
            {healthResult.message}
          </div>
        )}
        {statusError && (
          <div className="text-xs text-rose-400">Failed to load system status: {statusError}</div>
        )}
      </div>

      {vaultId && (
        <div className="nexus-card space-y-2">
          <h2 className="text-base font-semibold">Obsidian Plugin Pairing</h2>
          <p className="text-xs text-slate-500">
            Copy this Vault ID into the NEXUS AI Obsidian plugin settings along with your backend URL and JWT token.
          </p>
          <div className="flex items-center gap-2">
            <code className="flex-1 rounded bg-slate-100 px-3 py-2 text-xs dark:bg-slate-800">{vaultId}</code>
            <button className="nexus-btn-secondary text-xs" onClick={() => void copyVaultId()}>
              {copiedVault ? "Copied!" : "Copy Vault ID"}
            </button>
          </div>
        </div>
      )}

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
            <div className="text-xs text-slate-500">Answer Engine</div>
            <div className="mt-1 text-sm font-medium">
              {status.answer_mode} ({status.retrieval_fusion.toUpperCase()} retrieval, model-independent)
            </div>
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
