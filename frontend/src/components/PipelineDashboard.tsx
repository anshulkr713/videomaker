import { useEffect, useState } from "react";
import {
  createProject,
  deleteProject,
  getProjectStatus,
  launchClaimRenamer,
  listAllProjects,
  type ProjectStatus,
} from "../api_pipeline";
import { ProjectDetail } from "./ProjectDetail";

type Mode = "topic" | "script";

export function PipelineDashboard({
  onOpenInTimeline,
}: {
  onOpenInTimeline?: (name: string) => void;
} = {}) {
  const [projects, setProjects] = useState<string[]>([]);
  const [statuses, setStatuses] = useState<Record<string, ProjectStatus | null>>({});
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);

  // Fetch project names
  useEffect(() => {
    if (selectedName) return;
    setLoading(true);
    listAllProjects()
      .then((names) => {
        setProjects(names);
        setLoading(false);
      })
      .catch((e) => {
        console.error(e);
        setLoading(false);
      });
  }, [selectedName, refreshTick]);

  // Fetch status for each project
  useEffect(() => {
    if (selectedName) return;
    let cancelled = false;
    Promise.all(
      projects.map((name) =>
        getProjectStatus(name)
          .then((s) => [name, s] as [string, ProjectStatus])
          .catch(() => [name, null] as [string, null])
      )
    ).then((entries) => {
      if (!cancelled) {
        const map: Record<string, ProjectStatus | null> = {};
        for (const [n, s] of entries) map[n] = s;
        setStatuses(map);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [projects, selectedName]);

  // Auto-refresh list view every 8s
  useEffect(() => {
    if (selectedName) return;
    const id = setInterval(() => setRefreshTick((t) => t + 1), 8000);
    return () => clearInterval(id);
  }, [selectedName]);

  const handleCreated = (name: string) => {
    setShowNew(false);
    setProjects((p) => (p.includes(name) ? p : [...p, name].sort()));
    setSelectedName(name);
  };

  const handleDelete = async (name: string) => {
    if (!confirm(`Delete project '${name}' and all its files? This cannot be undone.`)) return;
    try {
      await deleteProject(name);
      setProjects((p) => p.filter((n) => n !== name));
      setStatuses((s) => {
        const copy = { ...s };
        delete copy[name];
        return copy;
      });
    } catch (e: any) {
      alert("Delete failed: " + e.message);
    }
  };

  if (selectedName) {
    return (
      <ProjectDetail
        name={selectedName}
        onBack={() => {
          setSelectedName(null);
          setRefreshTick((t) => t + 1);
        }}
        onOpenInTimeline={onOpenInTimeline}
      />
    );
  }

  return (
    <div className="p-6 bg-gray-900 min-h-screen text-white">
      <div className="flex justify-between items-center mb-6">
        <div>
          <h1 className="text-3xl font-bold">Pipeline Dashboard</h1>
          <p className="text-sm text-gray-400 mt-1">
            Start a new video from a topic or pasted script. Track every stage from research to final cut.
          </p>
        </div>
        <div className="flex gap-3">
          <button
            onClick={async () => {
              try {
                await launchClaimRenamer();
              } catch (e: any) {
                alert(e.message);
              }
            }}
            className="bg-indigo-600 hover:bg-indigo-500 px-5 py-2.5 rounded font-semibold flex items-center gap-2"
          >
            Launch Claim Renamer App ↗
          </button>
          <button
            onClick={() => setShowNew(true)}
            className="bg-emerald-600 hover:bg-emerald-500 px-5 py-2.5 rounded font-semibold"
          >
            + New Project
          </button>
        </div>
      </div>

      {loading ? (
        <div className="text-gray-400">Loading projects…</div>
      ) : projects.length === 0 ? (
        <EmptyState onCreate={() => setShowNew(true)} />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {projects.map((name) => (
            <ProjectCard
              key={name}
              name={name}
              status={statuses[name]}
              onOpen={() => setSelectedName(name)}
              onDelete={() => handleDelete(name)}
            />
          ))}
        </div>
      )}

      {showNew && (
        <NewProjectModal
          onClose={() => setShowNew(false)}
          onCreated={handleCreated}
        />
      )}
    </div>
  );
}

function EmptyState({ onCreate }: { onCreate: () => void }) {
  return (
    <div className="border border-dashed border-gray-700 rounded-lg p-12 text-center bg-gray-800/40">
      <div className="text-5xl mb-3">🎬</div>
      <h2 className="text-xl font-semibold mb-2">No projects yet</h2>
      <p className="text-gray-400 mb-4 text-sm">
        Start one with a topic (auto-generated script) or paste a script you already have.
      </p>
      <button
        onClick={onCreate}
        className="bg-emerald-600 hover:bg-emerald-500 px-5 py-2 rounded font-semibold"
      >
        + Create your first project
      </button>
    </div>
  );
}

function ProjectCard({
  name,
  status,
  onOpen,
  onDelete,
}: {
  name: string;
  status: ProjectStatus | null | undefined;
  onOpen: () => void;
  onDelete: () => void;
}) {
  const label = labelForStatus(status);
  const accent = accentForStatus(status);
  const thumb = status?.artifacts.final_video
    ? `http://localhost:8000/static/${name}/final_video.mp4`
    : null;

  return (
    <div className="bg-gray-800 border border-gray-700 rounded-lg overflow-hidden flex flex-col hover:border-gray-500 transition-colors">
      <div className="relative aspect-video bg-black flex items-center justify-center">
        {thumb ? (
          <video src={thumb} className="w-full h-full object-cover" muted />
        ) : (
          <div className="text-gray-600 text-sm">
            {status?.artifacts.images_count
              ? `${status.artifacts.images_count} images`
              : "No clip yet"}
          </div>
        )}
        <span
          className={`absolute top-2 right-2 px-2 py-0.5 text-xs font-bold rounded ${accent}`}
        >
          {label}
        </span>
      </div>
      <div className="p-4 flex-1 flex flex-col">
        <h3 className="font-semibold text-lg truncate" title={name}>{name}</h3>
        <div className="text-xs text-gray-400 mt-1 space-y-0.5">
          {status?.mode && (
            <div>
              Mode: <span className="text-gray-200">{status.mode}</span>
            </div>
          )}
          {status?.scenes_count ? (
            <div>
              Scenes: <span className="text-gray-200">{status.scenes_count}</span>
            </div>
          ) : null}
          {status?.current_node && (
            <div className="truncate">
              Last: <span className="text-gray-200">{status.current_node}</span>
            </div>
          )}
          {status?.errors?.length ? (
            <div className="text-red-400">⚠ {status.errors.length} error(s)</div>
          ) : null}
        </div>
        <div className="flex justify-between gap-2 mt-3">
          <button
            onClick={onOpen}
            className="flex-1 bg-blue-600 hover:bg-blue-500 px-3 py-1.5 rounded text-sm font-semibold"
          >
            Open
          </button>
          <button
            onClick={onDelete}
            title="Delete project"
            className="px-3 py-1.5 rounded text-sm bg-gray-700 hover:bg-red-700 text-gray-300 hover:text-white"
          >
            🗑
          </button>
        </div>
      </div>
    </div>
  );
}

function labelForStatus(s: ProjectStatus | null | undefined): string {
  if (!s) return "Loading";
  if (!s.has_state) return "Initializing";
  if (s.errors?.length) return "Has errors";
  if (s.progress.final_video) return "Done";
  if (s.waiting_for) return `Waiting: ${prettyAction(s.waiting_for)}`;
  if (s.current_node) return "Running";
  return "Idle";
}

function accentForStatus(s: ProjectStatus | null | undefined): string {
  if (!s) return "bg-gray-700 text-gray-300";
  if (s.errors?.length) return "bg-red-600 text-white";
  if (s.progress.final_video) return "bg-emerald-600 text-white";
  if (s.waiting_for) return "bg-amber-600 text-white";
  return "bg-blue-600 text-white";
}

function prettyAction(action: string): string {
  const map: Record<string, string> = {
    approve_script: "approve script",
    generate_images: "images",
    record_voiceover: "voiceover",
    approve_alignment: "alignment",
    review_final_video: "review",
  };
  return map[action] || action;
}

function NewProjectModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (name: string) => void;
}) {
  const [mode, setMode] = useState<Mode>("topic");
  const [name, setName] = useState("");
  const [topic, setTopic] = useState("");
  const [duration, setDuration] = useState(15);
  const [scriptText, setScriptText] = useState("");
  const [aspect, setAspect] = useState<"16:9" | "9:16">("16:9");
  const [quality, setQuality] = useState<"draft" | "final">("final");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onPickFile = async (f: File) => {
    const txt = await f.text();
    setScriptText(txt);
    if (!name) setName(f.name.replace(/\.md$/i, "").replace(/[^A-Za-z0-9_-]/g, "_"));
  };

  const submit = async () => {
    setError(null);
    if (!name.trim()) {
      setError("Project name is required.");
      return;
    }
    if (!/^[A-Za-z0-9_-]+$/.test(name)) {
      setError("Name can only contain letters, digits, _ or -.");
      return;
    }
    if (mode === "topic" && !topic.trim()) {
      setError("Topic is required for topic mode.");
      return;
    }
    if (mode === "script" && !scriptText.trim()) {
      setError("Script text is required for script mode.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await createProject({
        name,
        mode,
        topic: mode === "topic" ? topic : undefined,
        duration: mode === "topic" ? duration : undefined,
        script_text: mode === "script" ? scriptText : undefined,
        aspect,
        quality,
      });
      onCreated(res.name);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center p-4 z-50">
      <div className="bg-gray-900 border border-gray-700 rounded-lg w-full max-w-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex justify-between items-center p-4 border-b border-gray-700 sticky top-0 bg-gray-900">
          <h2 className="text-xl font-bold">New Pipeline Project</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-white">✕</button>
        </div>

        <div className="p-5 space-y-4">
          {/* Mode toggle */}
          <div className="flex gap-2">
            <ModeButton active={mode === "topic"} onClick={() => setMode("topic")}>
              From Topic
              <div className="text-[10px] font-normal opacity-75">
                Agents research + write the script
              </div>
            </ModeButton>
            <ModeButton active={mode === "script"} onClick={() => setMode("script")}>
              From Script
              <div className="text-[10px] font-normal opacity-75">
                Paste or upload your script.md
              </div>
            </ModeButton>
          </div>

          {/* Common: project name */}
          <Field label="Project name">
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. ranasanga_v5"
              className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm"
            />
            <p className="text-xs text-gray-500 mt-1">
              Only letters, digits, _ and -. Used as the output folder name.
            </p>
          </Field>

          {/* Mode-specific */}
          {mode === "topic" ? (
            <>
              <Field label="Topic">
                <textarea
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  placeholder="e.g. महाराणा प्रताप - हल्दीघाटी की लड़ाई"
                  rows={3}
                  className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm"
                />
              </Field>
              <Field label={`Target duration: ${duration} min`}>
                <input
                  type="range"
                  min={3}
                  max={30}
                  value={duration}
                  onChange={(e) => setDuration(parseInt(e.target.value))}
                  className="w-full"
                />
              </Field>
            </>
          ) : (
            <>
              <Field label="Upload script.md (or paste below)">
                <input
                  type="file"
                  accept=".md,.txt"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) onPickFile(f);
                  }}
                  className="text-sm"
                />
              </Field>
              <Field label="Script content">
                <textarea
                  value={scriptText}
                  onChange={(e) => setScriptText(e.target.value)}
                  placeholder="## META&#10;title: ...&#10;language: hi&#10;&#10;## SCENES&#10;### Scene 1 (0:00–0:08)&#10;..."
                  rows={12}
                  className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm font-mono"
                />
              </Field>
            </>
          )}

          {/* Render settings */}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Aspect">
              <select
                value={aspect}
                onChange={(e) => setAspect(e.target.value as any)}
                className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm"
              >
                <option value="16:9">16:9 (landscape)</option>
                <option value="9:16">9:16 (vertical)</option>
              </select>
            </Field>
            <Field label="Quality">
              <select
                value={quality}
                onChange={(e) => setQuality(e.target.value as any)}
                className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm"
              >
                <option value="final">final</option>
                <option value="draft">draft</option>
              </select>
            </Field>
          </div>

          {error && (
            <div className="bg-red-900/40 border border-red-700 text-red-200 text-sm p-3 rounded">
              {error}
            </div>
          )}
        </div>

        <div className="p-4 border-t border-gray-700 flex justify-end gap-2 sticky bottom-0 bg-gray-900">
          <button
            onClick={onClose}
            disabled={submitting}
            className="px-4 py-2 rounded bg-gray-700 hover:bg-gray-600 text-sm"
          >
            Cancel
          </button>
          <button
            onClick={submit}
            disabled={submitting}
            className="px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-sm font-semibold disabled:opacity-50"
          >
            {submitting ? "Starting…" : "Create & Start"}
          </button>
        </div>
      </div>
    </div>
  );
}

function ModeButton({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={`flex-1 p-3 rounded border text-sm font-bold text-left ${
        active
          ? "bg-emerald-600 border-emerald-500 text-white"
          : "bg-gray-800 border-gray-700 text-gray-300 hover:border-gray-500"
      }`}
    >
      {children}
    </button>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="block text-xs font-bold uppercase tracking-wider text-gray-400 mb-1">
        {label}
      </label>
      {children}
    </div>
  );
}
