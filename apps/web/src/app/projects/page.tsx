"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { api } from "@/lib/api";

type Workspace = { id: string; name: string; role: string };
type Project = { id: string; name: string; status: string };

export default function ProjectsPage() {
  const router = useRouter();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      const ws = await api<Workspace[]>("/api/v1/workspaces");
      if (!active) return;
      if (!ws.ok) {
        if (ws.status === 401) router.push("/login");
        else setError(ws.error.message);
        return;
      }
      const first = ws.data[0] ?? null;
      setWorkspace(first);
      if (!first) return;
      const list = await api<{ items: Project[] }>(`/api/v1/projects?workspace_id=${first.id}`);
      if (!active) return;
      if (list.ok) setProjects(list.data.items);
      else setError(list.error.message);
    })();
    return () => {
      active = false;
    };
  }, [router]);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!workspace) return;
    const r = await api<Project>("/api/v1/projects", { method: "POST", body: { workspace_id: workspace.id, name } });
    if (r.ok) router.push(`/projects/${r.data.id}`);
    else setError(r.error.message);
  }

  return (
    <main>
      <h1>Projects</h1>
      {workspace && <p>Workspace: {workspace.name}</p>}
      {error && <p role="alert">{error}</p>}
      <ul>
        {projects.map((p) => (
          <li key={p.id}>
            <Link href={`/projects/${p.id}`}>{p.name}</Link>
          </li>
        ))}
      </ul>
      <form onSubmit={create}>
        <label>
          New project <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>{" "}
        <button type="submit">Create</button>
      </form>
    </main>
  );
}
