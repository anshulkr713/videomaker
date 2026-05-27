const API_BASE = "http://localhost:8000/api";

export async function listProjects(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/projects`);
  if (!res.ok) throw new Error("Failed to fetch projects");
  const data = await res.json();
  return data.projects;
}

export async function getProjectState(name: string): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${name}/state`);
  if (!res.ok) throw new Error("Failed to fetch project state");
  const data = await res.json();
  return data.state;
}

export async function getOptions(): Promise<any> {
  const res = await fetch(`${API_BASE}/options`);
  if (!res.ok) throw new Error("Failed to fetch options");
  return await res.json();
}

export async function renderScene(projectName: string, sceneId: number): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${projectName}/scenes/${sceneId}/render`, {
    method: "POST"
  });
  if (!res.ok) throw new Error("Failed to render scene");
  return await res.json();
}

export async function updateProjectState(name: string, alignedScenes: any[], sceneConfigs: any[], audioPlan: any[]): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${name}/state`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      aligned_scenes: alignedScenes,
      scene_configs: sceneConfigs,
      audio_plan: audioPlan
    })
  });
  if (!res.ok) throw new Error("Failed to update project state");
  return await res.json();
}

export async function reloadScript(name: string): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${name}/reload-script`, {
    method: "POST"
  });
  if (!res.ok) throw new Error("Failed to reload script");
  return await res.json();
}

export async function resumeProject(name: string): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${name}/resume`, {
    method: "POST"
  });
  if (!res.ok) throw new Error("Failed to resume project");
  return await res.json();
}

export async function uploadAsset(file: File, type: "sfx" | "music"): Promise<any> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("type", type);

  const res = await fetch(`${API_BASE}/assets/upload`, {
    method: "POST",
    body: formData
  });
  if (!res.ok) throw new Error("Failed to upload asset");
  return await res.json();
}

export async function assembleProject(name: string): Promise<any> {
  const res = await fetch(`${API_BASE}/projects/${name}/assemble`, {
    method: "POST"
  });
  if (!res.ok) throw new Error("Failed to assemble project");
  return await res.json();
}
