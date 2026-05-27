const API_BASE = "http://localhost:8000/api";

export type ProjectStatus = {
  name: string;
  has_state: boolean;
  current_node: string | null;
  next_nodes: string[];
  waiting_for: string | null;
  interrupt_message: string | null;
  mode: "script" | "topic" | null;
  topic: string | null;
  scenes_count: number;
  progress: {
    script_approved?: boolean;
    scenes_parsed?: boolean;
    prompts_generated?: boolean;
    social_drafts?: boolean;
    images_ready?: boolean;
    audio_planned?: boolean;
    audio_resolved?: boolean;
    voiceover_ready?: boolean;
    alignment_done?: boolean;
    alignment_approved?: boolean;
    render_complete?: boolean;
    final_video?: boolean;
  };
  artifacts: {
    script: boolean;
    prompt_guide: boolean;
    social_drafts: boolean;
    alignment_report: boolean;
    voiceover: boolean;
    final_video: boolean;
    images_count: number;
    clips_count: number;
  };
  errors: string[];
};

export type CreateProjectPayload = {
  name: string;
  mode: "script" | "topic";
  script_text?: string;
  topic?: string;
  duration?: number;
  aspect?: "16:9" | "9:16";
  quality?: "draft" | "final";
  whisper_model?: string;
};

export async function listAllProjects(): Promise<string[]> {
  const res = await fetch(`${API_BASE}/projects?include_all=true`);
  if (!res.ok) throw new Error("Failed to fetch projects");
  const data = await res.json();
  return data.projects;
}

export async function createProject(payload: CreateProjectPayload): Promise<{ status: string; name: string; mode: string }> {
  const res = await fetch(`${API_BASE}/projects`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Create failed: ${txt}`);
  }
  return await res.json();
}

export async function deleteProject(name: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${name}`, { method: "DELETE" });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Delete failed: ${txt}`);
  }
}

export async function getProjectStatus(name: string): Promise<ProjectStatus> {
  const res = await fetch(`${API_BASE}/projects/${name}/status`);
  if (!res.ok) throw new Error("Failed to fetch status");
  return await res.json();
}

export async function uploadImages(name: string, files: File[]): Promise<{ written: string[]; skipped: string[]; count: number }> {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  const res = await fetch(`${API_BASE}/projects/${name}/upload-images`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Upload failed: ${txt}`);
  }
  return await res.json();
}

export async function uploadVoiceover(name: string, file: File): Promise<{ path: string; filename: string; state_updated: boolean }> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API_BASE}/projects/${name}/upload-voiceover`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Voiceover upload failed: ${txt}`);
  }
  return await res.json();
}

export async function getArtifactText(name: string, path: string): Promise<string> {
  const res = await fetch(`${API_BASE}/projects/${name}/artifact/${path}`);
  if (!res.ok) throw new Error(`Artifact not found: ${path}`);
  return await res.text();
}

export function artifactUrl(name: string, path: string): string {
  return `${API_BASE}/projects/${name}/artifact/${path}`;
}

export async function setEditRequest(name: string, edit_request: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${name}/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ edit_request }),
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`approve failed: ${txt}`);
  }
}

export async function uploadImageNamed(name: string, targetFilename: string, file: File): Promise<{ filename: string; overwritten: boolean }> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`${API_BASE}/projects/${name}/images/${encodeURIComponent(targetFilename)}`, {
    method: "POST",
    body: fd,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Upload failed: ${txt}`);
  }
  return await res.json();
}

export async function listProjectImages(name: string): Promise<string[]> {
  const res = await fetch(`${API_BASE}/projects/${name}/images`);
  if (!res.ok) throw new Error("Failed to list images");
  const data = await res.json();
  return data.images || [];
}

export async function deleteImage(name: string, filename: string): Promise<{ archived_to: string }> {
  const res = await fetch(
    `${API_BASE}/projects/${name}/images/${encodeURIComponent(filename)}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Delete failed: ${txt}`);
  }
  return await res.json();
}

export type CharacterSessions = Record<string, string>;

export async function getCharacterSessions(name: string): Promise<CharacterSessions> {
  const res = await fetch(`${API_BASE}/projects/${name}/character-sessions`);
  if (!res.ok) throw new Error("Failed to load character sessions");
  const data = await res.json();
  return data.sessions || {};
}

export async function setCharacterSessions(name: string, sessions: CharacterSessions): Promise<{ count: number }> {
  const res = await fetch(`${API_BASE}/projects/${name}/character-sessions`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sessions }),
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Save sessions failed: ${txt}`);
  }
  return await res.json();
}

export type CharacterReferencePrompts = Record<string, string>;

export async function getCharacterReferencePrompts(name: string): Promise<CharacterReferencePrompts> {
  const res = await fetch(`${API_BASE}/projects/${name}/character-reference-prompts`);
  if (!res.ok) throw new Error("Failed to load character reference prompts");
  const data = await res.json();
  return data.prompts || {};
}

export type RerunStageInfo = {
  id: string;
  as_node: string;
  requires_mode: string | null;
  allow_archive_images: boolean;
  cleanup_files: string[];
  clears_clip_hashes: boolean;
};

export async function listRerunStages(): Promise<RerunStageInfo[]> {
  const res = await fetch(`${API_BASE}/rerun-stages`);
  if (!res.ok) throw new Error("Failed to load rerun stages");
  const data = await res.json();
  return data.stages || [];
}

export type RerunResult = {
  status: string;
  stage: string;
  archived_images: number;
  cleaned_files: string[];
};

export async function rerunStage(
  name: string,
  stage: string,
  opts?: { archive_images?: boolean },
): Promise<RerunResult> {
  const res = await fetch(`${API_BASE}/projects/${name}/rerun`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ stage, archive_images: opts?.archive_images ?? false }),
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Rerun failed: ${txt}`);
  }
  return await res.json();
}

export type ProjectLogs = {
  lines: string[];
  size_bytes: number;
  mtime: number | null;
  truncated?: boolean;
};

export async function getProjectLogs(name: string, lines = 200): Promise<ProjectLogs> {
  const res = await fetch(`${API_BASE}/projects/${name}/logs?lines=${lines}`);
  if (!res.ok) throw new Error("Failed to fetch logs");
  return await res.json();
}

export async function launchClaimRenamer(name?: string): Promise<{ status: string; project?: string }> {
  const url = name 
    ? `${API_BASE}/projects/${name}/launch-claim-renamer`
    : `${API_BASE}/tools/launch-claim-renamer`;
  const res = await fetch(url, {
    method: "POST",
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`Failed to launch Claim Renamer: ${txt}`);
  }
  return await res.json();
}
