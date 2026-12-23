import { useEffect, useState } from "react";
import {
  Activity,
  Archive,
  Bot,
  Brain,
  FolderKanban,
  LayoutDashboard,
  MessageSquare,
  Moon,
  Network,
  Settings,
  Sun,
} from "lucide-react";
import { api, getStoredToken, setStoredToken, setUnauthorizedHandler } from "./api";
import { AgentsPage } from "./pages/AgentsPage";
import { AssistantPage } from "./pages/AssistantPage";
import { ChatArchivePage } from "./pages/ChatArchivePage";
import { GraphPage } from "./pages/GraphPage";
import { HealthPage } from "./pages/HealthPage";
import { MemoryPage } from "./pages/MemoryPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { SettingsPage } from "./pages/SettingsPage";
import type { User, Vault } from "./types";

type PageKey =
  | "overview"
  | "assistant"
  | "archive"
  | "memory"
  | "graph"
  | "agents"
  | "health"
  | "projects"
  | "settings";

const NAV_ITEMS: { key: PageKey; label: string; icon: typeof LayoutDashboard }[] = [
  { key: "overview", label: "Overview", icon: LayoutDashboard },
  { key: "assistant", label: "Knowledge Assistant", icon: MessageSquare },
  { key: "archive", label: "Chat Archive", icon: Archive },
  { key: "memory", label: "Memory Explorer", icon: Brain },
  { key: "graph", label: "Knowledge Graph", icon: Network },
  { key: "agents", label: "Agent Center", icon: Bot },
  { key: "health", label: "Knowledge Health", icon: Activity },
  { key: "projects", label: "Projects", icon: FolderKanban },
  { key: "settings", label: "Settings", icon: Settings },
];

export default function App() {
  const [dark, setDark] = useState(true);
  const [user, setUser] = useState<User | null>(null);
  const [vaults, setVaults] = useState<Vault[]>([]);
  const [vaultId, setVaultId] = useState("");
  const [page, setPage] = useState<PageKey>("overview");
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [newVaultName, setNewVaultName] = useState("");
  const [error, setError] = useState("");
  const [vaultError, setVaultError] = useState("");
  const [backendWarning, setBackendWarning] = useState("");
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  const loadWorkspace = async () => {
    const me = await api.me();
    setUser(me);
    const list = await api.listVaults();
    setVaults(list);
    setVaultId((prev) => (list.some((v) => v.id === prev) ? prev : list[0]?.id ?? ""));
  };

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      setVaults([]);
      setVaultId("");
      setError("Session expired. Please sign in again.");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  useEffect(() => {
    if (!getStoredToken()) {
      void api.checkHealth().then((h) => {
        if (!h.ok) setBackendWarning(h.message);
        else setBackendWarning("");
      });
      setBooting(false);
      return;
    }
    void loadWorkspace()
      .catch(() => {
        setStoredToken("");
        void api.checkHealth().then((h) => {
          if (!h.ok) setBackendWarning(h.message);
        });
      })
      .finally(() => setBooting(false));
  }, []);

  const handleAuth = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      if (authMode === "register") {
        await api.register(email.trim(), username.trim(), password);
      }
      const res = await api.login(email.trim(), password);
      setStoredToken(res.access_token);
      setBackendWarning("");
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCreateVault = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newVaultName.trim()) return;
    setVaultError("");
    try {
      const v = await api.createVault(newVaultName.trim());
      setVaults([v, ...vaults]);
      setVaultId(v.id);
      setNewVaultName("");
    } catch (err) {
      setVaultError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLogout = () => {
    setStoredToken("");
    setUser(null);
    setVaults([]);
    setVaultId("");
  };

  if (booting) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading NEXUS AI...
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <div className="nexus-card w-full max-w-md space-y-5 p-6">
          <div className="flex items-center gap-2">
            <Brain className="h-7 w-7 text-indigo-500" />
            <div>
              <h1 className="text-xl font-bold">NEXUS AI</h1>
              <p className="text-xs text-slate-500">Adaptive Personal Knowledge Operating System</p>
            </div>
          </div>

          <div className="flex gap-2 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
            <button
              className={`flex-1 rounded py-1.5 text-sm font-medium ${authMode === "login" ? "bg-white text-slate-900 shadow dark:bg-slate-950 dark:text-white" : ""}`}
              onClick={() => {
                setAuthMode("login");
                setError("");
              }}
            >
              Sign In
            </button>
            <button
              className={`flex-1 rounded py-1.5 text-sm font-medium ${authMode === "register" ? "bg-white text-slate-900 shadow dark:bg-slate-950 dark:text-white" : ""}`}
              onClick={() => {
                setAuthMode("register");
                setError("");
              }}
            >
              Register
            </button>
          </div>

          {backendWarning && (
            <div className="rounded-lg bg-amber-500/10 p-2.5 text-xs text-amber-400">
              {backendWarning}
            </div>
          )}
          {error && <div className="rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-400">{error}</div>}

          <form onSubmit={handleAuth} className="space-y-3">
            <input
              className="nexus-input"
              type="email"
              required
              placeholder="Email address"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
            {authMode === "register" && (
              <input
                className="nexus-input"
                required
                placeholder="Username (letters, digits, _ . -)"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            )}
            <input
              className="nexus-input"
              type="password"
              required
              minLength={8}
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button type="submit" className="nexus-btn w-full">
              {authMode === "login" ? "Sign In" : "Create Account"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 shrink-0 flex-col border-r border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between px-2">
          <div className="flex items-center gap-2 font-semibold">
            <Brain className="h-5 w-5 text-indigo-500" />
            <span>NEXUS AI</span>
          </div>
          <button
            className="rounded-lg p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
            onClick={() => setDark(!dark)}
            aria-label="Toggle theme"
          >
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>

        <div className="mb-4 px-1">
          <label className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Active Vault</label>
          <select
            className="nexus-input mt-1 py-1.5 text-xs"
            value={vaultId}
            onChange={(e) => setVaultId(e.target.value)}
          >
            {vaults.map((v) => (
              <option key={v.id} value={v.id}>{v.name}</option>
            ))}
          </select>
        </div>

        <nav className="flex-1 space-y-1">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => (
            <button
              key={key}
              onClick={() => setPage(key)}
              className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                page === key
                  ? "bg-indigo-600 text-white"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </nav>

        <div className="mt-4 border-t border-slate-200 px-2 pt-3 text-xs text-slate-500 dark:border-slate-800">
          {user.username}
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto p-6">
        {page === "settings" ? (
          <SettingsPage
            dark={dark}
            vaultId={vaultId}
            onToggleTheme={() => setDark(!dark)}
            onLogout={handleLogout}
          />
        ) : !vaultId ? (
          <div className="mx-auto mt-16 max-w-md nexus-card space-y-4 p-6">
            <h2 className="text-lg font-semibold">Create Your First Vault</h2>
            <p className="text-sm text-slate-500">
              Register a vault matching your Obsidian workspace to start syncing and indexing.
            </p>
            {vaultError && (
              <div className="rounded-lg bg-rose-500/10 p-2.5 text-xs text-rose-400">{vaultError}</div>
            )}
            <form onSubmit={handleCreateVault} className="space-y-3">
              <input
                className="nexus-input"
                placeholder="e.g. Second Brain"
                value={newVaultName}
                onChange={(e) => setNewVaultName(e.target.value)}
              />
              <button type="submit" className="nexus-btn w-full">Create Vault</button>
            </form>
            <button className="nexus-btn-secondary w-full text-xs text-rose-400" onClick={handleLogout}>
              Sign Out
            </button>
          </div>
        ) : page === "overview" ? (
          <OverviewPage vaultId={vaultId} />
        ) : page === "assistant" ? (
          <AssistantPage key={vaultId} vaultId={vaultId} />
        ) : page === "archive" ? (
          <ChatArchivePage vaultId={vaultId} />
        ) : page === "memory" ? (
          <MemoryPage vaultId={vaultId} />
        ) : page === "graph" ? (
          <GraphPage vaultId={vaultId} />
        ) : page === "agents" ? (
          <AgentsPage vaultId={vaultId} />
        ) : page === "health" ? (
          <HealthPage vaultId={vaultId} />
        ) : (
          <ProjectsPage vaultId={vaultId} />
        )}
      </main>
    </div>
  );
}
