import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState } from "../components/ui";
import type { ProjectItem, TaskItem } from "../types";

export function ProjectsPage({ vaultId }: { vaultId: string }) {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [taskTitle, setTaskTitle] = useState("");
  const [taskProject, setTaskProject] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      setError("");
      const [p, t] = await Promise.all([api.listProjects(vaultId), api.listTasks(vaultId)]);
      setProjects(p);
      setTasks(t);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    void load();
  }, [vaultId]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      setError("");
      await api.createProject({
        vault_id: vaultId,
        name: name.trim(),
        description: description.trim(),
        objectives_json: [],
      });
      setName("");
      setDescription("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCreateTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!taskTitle.trim()) return;
    try {
      setError("");
      await api.createTask({
        vault_id: vaultId,
        project_id: taskProject || undefined,
        title: taskTitle.trim(),
        priority: "medium",
      });
      setTaskTitle("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const toggleDone = async (task: TaskItem) => {
    try {
      setError("");
      await api.updateTaskStatus(task.id, task.status === "done" ? "todo" : "done");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Projects</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Manage project context, decisions, blockers, and linked tasks.
        </p>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-400">{error}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">New Project</h2>
          <form onSubmit={handleCreateProject} className="space-y-2">
            <input
              className="nexus-input"
              placeholder="Project name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <input
              className="nexus-input"
              placeholder="Short description / technical scope"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <button type="submit" className="nexus-btn">Create Project</button>
          </form>
        </div>

        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">New Task</h2>
          <form onSubmit={handleCreateTask} className="space-y-2">
            <input
              className="nexus-input"
              placeholder="Task title"
              value={taskTitle}
              onChange={(e) => setTaskTitle(e.target.value)}
            />
            <select
              className="nexus-input"
              value={taskProject}
              onChange={(e) => setTaskProject(e.target.value)}
            >
              <option value="">No project</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
            <button type="submit" className="nexus-btn">Add Task</button>
          </form>
        </div>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {projects.length === 0 ? (
          <EmptyState text="No projects created yet." />
        ) : (
          projects.map((p) => (
            <div key={p.id} className="nexus-card space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold">{p.name}</h3>
                <Badge tone="indigo">{p.status}</Badge>
              </div>
              {p.description && <p className="text-xs text-slate-500">{p.description}</p>}
              <div className="flex gap-2 text-xs text-slate-400">
                <span>Decisions: {p.decisions_json.length}</span>
                <span>Blockers: {p.blockers_json.length}</span>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Tasks ({tasks.length})</h2>
        {tasks.length === 0 ? (
          <EmptyState text="No tasks tracked yet." />
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {tasks.map((t) => (
              <div key={t.id} className="flex items-center justify-between py-2 text-sm">
                <button
                  onClick={() => void toggleDone(t)}
                  className={`text-left ${t.status === "done" ? "line-through text-slate-400" : ""}`}
                >
                  {t.title}
                </button>
                <div className="flex gap-2">
                  <Badge tone={t.status === "blocked" ? "red" : t.status === "done" ? "green" : "slate"}>
                    {t.status}
                  </Badge>
                  <Badge tone="amber">{t.priority}</Badge>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
