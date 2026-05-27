import { useEffect, useRef, useState } from "react";
import {
  artifactUrl,
  deleteImage,
  getArtifactText,
  getCharacterReferencePrompts,
  getCharacterSessions,
  getProjectLogs,
  getProjectStatus,
  launchClaimRenamer,
  listProjectImages,
  rerunStage,
  setCharacterSessions,
  setEditRequest,
  uploadImageNamed,
  uploadImages,
  uploadVoiceover,
  type CharacterReferencePrompts,
  type CharacterSessions,
  type ProjectStatus,
} from "../api_pipeline";
import { getProjectState, resumeProject, updateProjectState } from "../api_timeline";

type StepState = "done" | "waiting" | "running" | "pending" | "failed";

type Step = {
  key: string;
  label: string;
  state: StepState;
  topicOnly?: boolean;
  rerunStage?: string;            // backend stage id, e.g. "image_prompts"
  rerunOffersArchive?: boolean;   // true if this rerun may orphan placed images
  rerunBlurb?: string;            // one-line "what will happen" for the confirm modal
};

export function ProjectDetail({
  name,
  onBack,
  onOpenInTimeline,
}: {
  name: string;
  onBack: () => void;
  onOpenInTimeline?: (name: string) => void;
}) {
  const [status, setStatus] = useState<ProjectStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [pendingRerun, setPendingRerun] = useState<{ step: Step; archive: boolean } | null>(null);

  const refresh = async () => {
    try {
      const s = await getProjectStatus(name);
      setStatus(s);
    } catch (e: any) {
      setErrorMsg(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, [name]);

  // Poll status while waiting / running
  useEffect(() => {
    const intervalMs = status?.waiting_for ? 3000 : 5000;
    const id = setInterval(refresh, intervalMs);
    return () => clearInterval(id);
  }, [name, status?.waiting_for]);

  const handleResume = async () => {
    setBusy(true);
    try {
      await resumeProject(name);
      setTimeout(refresh, 1500);
    } catch (e: any) {
      setErrorMsg(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRerunConfirm = async () => {
    if (!pendingRerun?.step.rerunStage) return;
    setBusy(true);
    try {
      const r = await rerunStage(name, pendingRerun.step.rerunStage, {
        archive_images: pendingRerun.archive,
      });
      setPendingRerun(null);
      if (r.archived_images > 0) {
        setErrorMsg(null);
      }
      setTimeout(refresh, 1500);
    } catch (e: any) {
      setErrorMsg(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (loading && !status) {
    return (
      <div className="p-6 bg-gray-900 min-h-screen text-white">
        <BackBar onBack={onBack} name={name} />
        <div className="text-gray-400">Loading project status…</div>
      </div>
    );
  }

  if (!status) {
    return (
      <div className="p-6 bg-gray-900 min-h-screen text-white">
        <BackBar onBack={onBack} name={name} />
        <div className="text-red-400">Could not load status: {errorMsg}</div>
      </div>
    );
  }

  const steps = buildSteps(status);

  return (
    <div className="p-6 bg-gray-900 min-h-screen text-white">
      <BackBar
        onBack={onBack}
        name={name}
        status={status}
        onResume={handleResume}
        busy={busy}
        onOpenInTimeline={onOpenInTimeline}
      />

      {status.errors?.length ? (
        <div className="bg-red-900/40 border border-red-700 text-red-200 text-sm p-4 rounded mb-4">
          <div className="font-bold mb-1">Errors ({status.errors.length})</div>
          <ul className="list-disc pl-5 space-y-1">
            {status.errors.map((e, i) => (
              <li key={i}>{e}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Stepper */}
        <div className="lg:col-span-1 space-y-6">
          <div>
            <h2 className="text-lg font-bold mb-3">Pipeline stages</h2>
            <div className="space-y-1 bg-gray-800 border border-gray-700 rounded p-3">
              {steps.map((s) => (
                <StepRow
                  key={s.key}
                  step={s}
                  onRerun={
                    s.rerunStage
                      ? () => setPendingRerun({ step: s, archive: false })
                      : undefined
                  }
                />
              ))}
            </div>
          </div>
          <LogTail name={name} />
        </div>

        {/* Action panel */}
        <div className="lg:col-span-2">
          <h2 className="text-lg font-bold mb-3">
            {status.waiting_for ? "Action required" : "Status"}
          </h2>
          <ActionPanel
            name={name}
            status={status}
            onAfterAction={refresh}
            onResume={handleResume}
            busy={busy}
            onOpenInTimeline={onOpenInTimeline}
          />
        </div>
      </div>

      {pendingRerun && (
        <RerunModal
          pending={pendingRerun}
          onChange={setPendingRerun}
          onConfirm={handleRerunConfirm}
          onCancel={() => setPendingRerun(null)}
          busy={busy}
          imagesOnDisk={status.artifacts.images_count}
        />
      )}
    </div>
  );
}

function BackBar({
  onBack,
  name,
  status,
  onResume,
  busy,
  onOpenInTimeline,
}: {
  onBack: () => void;
  name: string;
  status?: ProjectStatus | null;
  onResume?: () => void;
  busy?: boolean;
  onOpenInTimeline?: (name: string) => void;
}) {
  return (
    <div className="flex justify-between items-center mb-6">
      <div>
        <button onClick={onBack} className="text-sm text-blue-400 underline mb-2">
          ← Back to dashboard
        </button>
        <h1 className="text-2xl font-bold">{name}</h1>
        {status && (
          <p className="text-sm text-gray-400">
            {status.mode && <>Mode: {status.mode} · </>}
            {status.current_node && <>Last node: {status.current_node} · </>}
            Scenes: {status.scenes_count}
          </p>
        )}
      </div>
      <div className="flex gap-2">
        {onOpenInTimeline && status?.has_state && (
          <button
            onClick={() => onOpenInTimeline(name)}
            className="bg-indigo-600 hover:bg-indigo-500 px-4 py-2 rounded text-sm font-semibold"
            title="Open this project in the Timeline Editor"
          >
            Open in Timeline Editor →
          </button>
        )}
        {status?.has_state && !status.progress.final_video && (
          <button
            onClick={onResume}
            disabled={busy}
            className="bg-blue-600 hover:bg-blue-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
          >
            {busy ? "…" : "Resume Pipeline"}
          </button>
        )}
      </div>
    </div>
  );
}

function StepRow({ step, onRerun }: { step: Step; onRerun?: () => void }) {
  const icon = {
    done: "✅",
    waiting: "⏸",
    running: "⏳",
    pending: "○",
    failed: "❌",
  }[step.state];
  const color = {
    done: "text-emerald-400",
    waiting: "text-amber-400",
    running: "text-blue-400",
    pending: "text-gray-500",
    failed: "text-red-400",
  }[step.state];
  // Show rerun for any stage that supports it, regardless of its current state.
  const showRerun = !!onRerun;
  return (
    <div className="flex items-center gap-2 py-1 group">
      <span className={`w-5 text-center ${color}`}>{icon}</span>
      <div className="w-5 text-center">
        {showRerun && (
          <button
            onClick={onRerun}
            className="text-sm text-gray-500 hover:text-blue-400 transition-colors"
            title={`Rerun ${step.label}`}
          >
            ↻
          </button>
        )}
      </div>
      <span className={step.state === "pending" ? "text-gray-500" : "text-gray-100"}>
        {step.label}
      </span>
    </div>
  );
}

function RerunModal({
  pending,
  onChange,
  onConfirm,
  onCancel,
  busy,
  imagesOnDisk,
}: {
  pending: { step: Step; archive: boolean };
  onChange: (p: { step: Step; archive: boolean }) => void;
  onConfirm: () => void;
  onCancel: () => void;
  busy: boolean;
  imagesOnDisk: number;
}) {
  const { step, archive } = pending;
  return (
    <div
      className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel();
      }}
    >
      <div className="bg-gray-800 border border-gray-700 rounded-lg max-w-md w-full p-5 space-y-4">
        <div>
          <h3 className="text-lg font-bold">Rerun: {step.label}</h3>
          <p className="text-sm text-gray-400 mt-1">{step.rerunBlurb}</p>
        </div>

        {step.rerunOffersArchive && imagesOnDisk > 0 && (
          <div className="bg-amber-900/30 border border-amber-700/50 rounded p-3 text-sm">
            <p className="text-amber-200 font-semibold mb-2">
              ⚠️ You have {imagesOnDisk} image{imagesOnDisk === 1 ? "" : "s"} on disk
            </p>
            <p className="text-amber-100/80 mb-2">
              Regenerating may produce new filenames that no longer match what
              you've uploaded. Choose what to do with the existing images:
            </p>
            <label className="flex items-start gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={archive}
                onChange={(e) => onChange({ step, archive: e.target.checked })}
                className="mt-1"
              />
              <span className="text-gray-100">
                Archive existing images to <code className="text-amber-300">images/.archive/</code> first
                <span className="block text-xs text-gray-400 mt-0.5">
                  Recommended. The files are kept (not deleted) and you can copy them back if the new prompts use the same names.
                </span>
              </span>
            </label>
          </div>
        )}

        <div className="flex justify-end gap-2">
          <button
            onClick={onCancel}
            disabled={busy}
            className="px-4 py-2 text-sm bg-gray-700 hover:bg-gray-600 rounded disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            disabled={busy}
            className="px-4 py-2 text-sm bg-blue-600 hover:bg-blue-500 rounded font-semibold disabled:opacity-50"
          >
            {busy ? "…" : "Rerun"}
          </button>
        </div>
      </div>
    </div>
  );
}

function buildSteps(status: ProjectStatus): Step[] {
  const p = status.progress;
  const isTopic = status.mode === "topic";
  const waiting = status.waiting_for;

  const mark = (
    done: boolean | undefined,
    waitAction: string | null
  ): StepState => {
    if (done) return "done";
    if (waiting && waiting === waitAction) return "waiting";
    return "pending";
  };

  const steps: Step[] = [];

  if (isTopic) {
    steps.push({
      key: "research",
      label: "Research",
      state: status.current_node === "research" && !p.script_approved ? "running" : (p.script_approved ? "done" : "pending"),
    });
    steps.push({
      key: "fact_check",
      label: "Fact-check",
      state: status.current_node === "fact_check" ? "running" : (p.script_approved ? "done" : "pending"),
    });
    steps.push({
      key: "narrative",
      label: "Narrative outline",
      state: status.current_node === "narrative" ? "running" : (p.script_approved ? "done" : "pending"),
    });
    steps.push({
      key: "script_written",
      label: "Script written",
      state: status.current_node === "scriptwriter" || status.current_node === "creative_director"
        ? "running"
        : (p.script_approved ? "done" : "pending"),
      rerunStage: "script",
      rerunOffersArchive: true,
      rerunBlurb: "Regenerates research → fact-check → narrative → script → creative-director. Clears the existing draft and asks you to approve again.",
    });
    steps.push({
      key: "script_approved",
      label: "Script approved",
      state: mark(p.script_approved, "approve_script"),
    });
  } else {
    steps.push({
      key: "script_provided",
      label: "Script provided",
      state: status.artifacts.script ? "done" : "pending",
    });
  }

  steps.push({
    key: "scenes_parsed",
    label: "Scenes parsed",
    state: p.scenes_parsed ? "done" : "pending",
    // Mode B only — Mode A scenes_parsed has no upstream node to rewind to.
    ...(isTopic
      ? {
          rerunStage: "scenes_parsed",
          rerunOffersArchive: true,
          rerunBlurb: "Re-parses the approved script and re-runs prompt generation. New scene boundaries may change image filenames.",
        }
      : {}),
  });
  steps.push({
    key: "prompts",
    label: "Image prompts",
    state: p.prompts_generated ? "done" : "pending",
    rerunStage: "image_prompts",
    rerunOffersArchive: true,
    rerunBlurb: "Re-runs prompt_generator. Clears prompt_guide.md, prompt_guide.csv, and scene_configs.json — the pipeline will pause at \"Images uploaded\" again with the new prompts.",
  });
  steps.push({
    key: "social",
    label: "Social drafts",
    state: p.social_drafts ? "done" : "pending",
  });
  steps.push({
    key: "images",
    label: `Images uploaded (${status.artifacts.images_count})`,
    state: mark(p.images_ready, "generate_images"),
  });
  steps.push({
    key: "audio_plan",
    label: "Audio plan",
    state: p.audio_planned ? "done" : "pending",
  });
  steps.push({
    key: "voiceover",
    label: "Voiceover uploaded",
    state: mark(p.voiceover_ready, "record_voiceover"),
  });
  steps.push({
    key: "alignment",
    label: "Alignment",
    state: p.alignment_done ? "done" : "pending",
    rerunStage: "alignment",
    rerunBlurb: "Re-runs WhisperX on the current voiceover. Clears alignment.txt and transcript.json.",
  });
  steps.push({
    key: "alignment_approved",
    label: "Alignment approved",
    state: mark(p.alignment_approved, "approve_alignment"),
  });
  steps.push({
    key: "clips",
    label: `Clips rendered (${status.artifacts.clips_count})`,
    state: p.render_complete ? "done" : "pending",
    rerunStage: "clips_rendered",
    rerunBlurb: "Forces re-render of every scene clip by deleting clips/*.hash sidecars. Existing .mp4 files are overwritten as each scene re-renders.",
  });
  steps.push({
    key: "final",
    label: "Final video",
    state: p.final_video ? "done" : "pending",
    rerunStage: "final_video",
    rerunBlurb: "Re-runs ffmpeg assembly (clips + voiceover + BGM + SFX → MP4). Doesn't re-render clips, just re-stitches them.",
  });
  steps.push({
    key: "review",
    label: "Reviewed",
    state: status.waiting_for === "review_final_video" ? "waiting" : (p.final_video && !status.waiting_for ? "done" : "pending"),
  });

  return steps;
}

function ActionPanel({
  name,
  status,
  onAfterAction,
  onResume,
  busy,
  onOpenInTimeline,
}: {
  name: string;
  status: ProjectStatus;
  onAfterAction: () => void;
  onResume: () => void;
  busy: boolean;
  onOpenInTimeline?: (name: string) => void;
}) {
  if (!status.has_state) {
    return (
      <Card>
        <p className="text-gray-300">
          Pipeline is starting up. The backend process is running <code className="text-amber-400">run.py</code> for this project.
        </p>
        <p className="text-xs text-gray-500 mt-2">
          This panel auto-refreshes. Live logs are also shown below the stepper.
        </p>
      </Card>
    );
  }

  const action = status.waiting_for;
  if (!action) {
    if (status.progress.final_video) {
      return <FinalVideoPanel name={name} onOpenInTimeline={onOpenInTimeline} />;
    }
    return (
      <Card>
        <p className="text-gray-300">
          {status.current_node ? (
            <>
              Pipeline is running. Last completed node: <span className="font-bold">{status.current_node}</span>.
            </>
          ) : (
            "Pipeline has not started yet."
          )}
        </p>
        <p className="text-xs text-gray-500 mt-2">
          Status auto-refreshes every few seconds. Watch the log panel for details.
        </p>
      </Card>
    );
  }

  if (action === "approve_script") {
    return <ApproveScriptPanel name={name} onResume={onResume} busy={busy} />;
  }
  if (action === "generate_images") {
    return <ImagesPanel name={name} status={status} onUploaded={onAfterAction} onResume={onResume} busy={busy} />;
  }
  if (action === "record_voiceover") {
    return <VoiceoverPanel name={name} status={status} onUploaded={onAfterAction} onResume={onResume} busy={busy} />;
  }
  if (action === "approve_alignment") {
    return <AlignmentPanel name={name} onResume={onResume} busy={busy} onOpenInTimeline={onOpenInTimeline} />;
  }
  if (action === "review_final_video") {
    return <ReviewPanel name={name} onAfterAction={onAfterAction} onResume={onResume} busy={busy} onOpenInTimeline={onOpenInTimeline} />;
  }
  return (
    <Card>
      <p>Waiting at: <code>{action}</code></p>
      <p className="text-xs text-gray-500 mt-2">{status.interrupt_message}</p>
      <button
        onClick={onResume}
        disabled={busy}
        className="mt-3 bg-blue-600 hover:bg-blue-500 px-4 py-2 rounded text-sm font-semibold"
      >
        Resume
      </button>
    </Card>
  );
}

function Card({ children }: { children: React.ReactNode }) {
  return (
    <div className="bg-gray-800 border border-gray-700 rounded p-4">
      {children}
    </div>
  );
}

function ApproveScriptPanel({ name, onResume, busy }: { name: string; onResume: () => void; busy: boolean }) {
  const [text, setText] = useState<string | null>(null);
  useEffect(() => {
    // Try generated_script.md, fall back to script.md
    getArtifactText(name, "generated_script.md")
      .catch(() => getArtifactText(name, "script.md"))
      .then(setText)
      .catch(() => setText(null));
  }, [name]);
  return (
    <Card>
      <h3 className="font-bold mb-2">Approve the generated script</h3>
      <p className="text-sm text-gray-400 mb-3">
        Edit the file on disk if you need changes, then click Approve to continue to scene parsing.
      </p>
      <div className="bg-gray-900 border border-gray-700 rounded p-3 max-h-96 overflow-y-auto whitespace-pre-wrap text-sm font-mono">
        {text || "(script not yet on disk)"}
      </div>
      <button
        onClick={onResume}
        disabled={busy}
        className="mt-3 bg-emerald-600 hover:bg-emerald-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
      >
        {busy ? "…" : "Approve & Continue"}
      </button>
    </Card>
  );
}

function ImagesPanel({
  name,
  status,
  onUploaded,
  onResume,
  busy,
}: {
  name: string;
  status: ProjectStatus;
  onUploaded: () => void;
  onResume: () => void;
  busy: boolean;
}) {
  const [sceneConfigs, setSceneConfigs] = useState<any[] | null>(null);
  const [present, setPresent] = useState<Set<string>>(new Set());
  const [uploading, setUploading] = useState<Record<string, boolean>>({});
  const [err, setErr] = useState<string | null>(null);
  const [batchFiles, setBatchFiles] = useState<File[]>([]);
  const [batchUploading, setBatchUploading] = useState(false);
  const batchInputRef = useRef<HTMLInputElement>(null);
  const [sessions, setSessions] = useState<CharacterSessions>({});
  const [refPrompts, setRefPrompts] = useState<CharacterReferencePrompts>({});
  const [cacheBust, setCacheBust] = useState<Record<string, number>>({});
  const bumpCache = (filename: string) =>
    setCacheBust((m) => ({ ...m, [filename]: Date.now() }));

  const refreshPresent = async () => {
    try {
      const list = await listProjectImages(name);
      setPresent(new Set(list));
    } catch {
      setPresent(new Set());
    }
  };

  const refreshSessions = async () => {
    try {
      setSessions(await getCharacterSessions(name));
    } catch {
      setSessions({});
    }
  };

  useEffect(() => {
    getProjectState(name)
      .then((s) => setSceneConfigs(s?.scene_configs || []))
      .catch(() => setSceneConfigs([]));
    refreshPresent();
    refreshSessions();
    getCharacterReferencePrompts(name)
      .then(setRefPrompts)
      .catch(() => setRefPrompts({}));

    // Auto-poll for images and sessions (since claim_renamer modifies them in the background)
    const interval = setInterval(() => {
      refreshPresent();
      refreshSessions();
    }, 3000);
    return () => clearInterval(interval);
  }, [name]);

  const uploadOne = async (filename: string, file: File) => {
    setUploading((u) => ({ ...u, [filename]: true }));
    setErr(null);
    try {
      await uploadImageNamed(name, filename, file);
      await refreshPresent();
      bumpCache(filename);
      onUploaded();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setUploading((u) => ({ ...u, [filename]: false }));
    }
  };

  const removeOne = async (filename: string) => {
    if (!confirm(`Soft-delete ${filename}?\n\nFile moves to images/.archive/ and the cached clip is invalidated so the renderer re-runs.`)) {
      return;
    }
    setUploading((u) => ({ ...u, [filename]: true }));
    setErr(null);
    try {
      await deleteImage(name, filename);
      await refreshPresent();
      bumpCache(filename);
      onUploaded();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setUploading((u) => ({ ...u, [filename]: false }));
    }
  };

  const uploadBatch = async () => {
    if (batchFiles.length === 0) return;
    setBatchUploading(true);
    setErr(null);
    try {
      const res = await uploadImages(name, batchFiles);
      setBatchFiles([]);
      if (batchInputRef.current) batchInputRef.current.value = "";
      await refreshPresent();
      batchFiles.forEach((f) => bumpCache(f.name));
      onUploaded();
      if (res.skipped.length) {
        alert(`Uploaded ${res.count}, skipped: ${res.skipped.join(", ")}`);
      }
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBatchUploading(false);
    }
  };

  const sceneCount = sceneConfigs?.length || status.scenes_count || 0;
  const presentCount = present.size;
  const expectedFilenames = new Set(
    (sceneConfigs || []).map((c) => c.image_filename).filter(Boolean)
  );
  const extraPresent = [...present].filter((f) => !expectedFilenames.has(f));

  // Unique characters across all scenes (cfg.characters may be string or array).
  const charactersByScene: Record<number, string[]> = {};
  const uniqueCharacters = new Set<string>();
  for (const cfg of sceneConfigs || []) {
    const raw = cfg.characters;
    const arr: string[] = Array.isArray(raw)
      ? raw.map((c: any) => String(c).trim()).filter(Boolean)
      : typeof raw === "string"
      ? raw.split(",").map((c) => c.trim()).filter(Boolean)
      : [];
    charactersByScene[cfg.scene_id] = arr;
    arr.forEach((c) => uniqueCharacters.add(c));
  }

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex justify-between items-start mb-2">
          <div>
            <h3 className="font-bold">Upload images</h3>
            <p className="text-sm text-gray-400">
              One image per scene. Use the prompt next to each row to generate it (Claude / Midjourney / etc.),
              then drop it in. Files are saved with the exact filename expected by the renderer.
            </p>
            <div className="mt-3">
              <button
                onClick={async () => {
                  try {
                    await launchClaimRenamer(name);
                  } catch (e: any) {
                    alert(e.message);
                  }
                }}
                className="bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 rounded text-sm font-semibold flex items-center gap-2"
              >
                Launch Claim Renamer App ↗
              </button>
            </div>
          </div>
          <span className="text-sm whitespace-nowrap bg-gray-900 border border-gray-700 px-2 py-1 rounded">
            <span className="font-bold text-emerald-400">{presentCount}</span> / {sceneCount} ready
          </span>
        </div>
        {err && <p className="text-red-400 text-sm mt-2">{err}</p>}
      </Card>

      {uniqueCharacters.size > 0 && (
        <CharacterSessionsCard
          projectName={name}
          characters={[...uniqueCharacters].sort()}
          sessions={sessions}
          referencePrompts={refPrompts}
          onChange={async (next) => {
            setSessions(next);
            try {
              await setCharacterSessions(name, next);
            } catch (e: any) {
              setErr(`Couldn't save sessions: ${e.message}`);
              await refreshSessions();
            }
          }}
        />
      )}

      {sceneConfigs === null ? (
        <Card><p className="text-gray-400 text-sm">Loading scene list…</p></Card>
      ) : sceneConfigs.length === 0 ? (
        <Card>
          <p className="text-gray-400 text-sm">
            Scene configs not generated yet. The prompt_generator node hasn't completed.
          </p>
        </Card>
      ) : (
        <div className="space-y-2">
          {sceneConfigs.map((cfg) => (
            <SceneImageRow
              key={cfg.scene_id}
              projectName={name}
              cfg={cfg}
              characters={charactersByScene[cfg.scene_id] || []}
              sessions={sessions}
              present={present.has(cfg.image_filename)}
              uploading={!!uploading[cfg.image_filename]}
              cacheBust={cacheBust[cfg.image_filename]}
              onUpload={(file) => uploadOne(cfg.image_filename, file)}
              onDelete={() => removeOne(cfg.image_filename)}
            />
          ))}
        </div>
      )}

      <Card>
        <details>
          <summary className="cursor-pointer text-sm text-gray-300">
            ⋯ Or upload many files at once (keeps original filenames)
          </summary>
          <div className="mt-3 space-y-2">
            <input
              ref={batchInputRef}
              type="file"
              multiple
              accept="image/*"
              onChange={(e) => setBatchFiles(Array.from(e.target.files || []))}
              className="text-sm"
            />
            {batchFiles.length > 0 && (
              <p className="text-xs text-gray-400">{batchFiles.length} file(s) selected</p>
            )}
            <button
              onClick={uploadBatch}
              disabled={batchFiles.length === 0 || batchUploading}
              className="bg-blue-600 hover:bg-blue-500 px-3 py-1.5 rounded text-sm font-semibold disabled:opacity-50"
            >
              {batchUploading ? "Uploading…" : `Upload batch (${batchFiles.length})`}
            </button>
            {extraPresent.length > 0 && (
              <p className="text-xs text-amber-400 mt-2">
                On disk but not expected by any scene: {extraPresent.join(", ")}
              </p>
            )}
          </div>
        </details>
      </Card>

      <Card>
        <h3 className="font-bold mb-2">Done uploading?</h3>
        <p className="text-sm text-gray-400 mb-3">
          {presentCount >= sceneCount
            ? "All scenes have an image. Click Continue to move on to audio planning."
            : `${sceneCount - presentCount} scene(s) still missing an image. You can continue anyway, but the render step will fail for those scenes.`}
        </p>
        <button
          onClick={onResume}
          disabled={busy || presentCount === 0}
          className="bg-emerald-600 hover:bg-emerald-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
        >
          {busy ? "…" : "Continue Pipeline →"}
        </button>
      </Card>
    </div>
  );
}

function SceneImageRow({
  projectName,
  cfg,
  characters,
  sessions,
  present,
  uploading,
  cacheBust,
  onUpload,
  onDelete,
}: {
  projectName: string;
  cfg: any;
  characters: string[];
  sessions: CharacterSessions;
  present: boolean;
  uploading: boolean;
  cacheBust?: number;
  onUpload: (file: File) => void;
  onDelete: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const filename = cfg.image_filename;
  const thumbBase = `http://localhost:8000/static/${projectName}/images/${filename}`;
  const thumbUrl = present ? (cacheBust ? `${thumbBase}?v=${cacheBust}` : thumbBase) : null;

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(cfg.image_prompt || "");
    } catch {
      // Clipboard may be blocked outside HTTPS — silent fallback.
    }
  };

  return (
    <div
      className={`border rounded p-3 flex gap-3 items-start ${
        present ? "bg-gray-800/60 border-emerald-700/50" : "bg-gray-800 border-gray-700"
      }`}
    >
      <div className="w-24 h-16 bg-black rounded overflow-hidden flex items-center justify-center text-gray-600 text-xs flex-shrink-0">
        {thumbUrl ? (
          <img src={thumbUrl} alt={filename} className="w-full h-full object-cover" />
        ) : (
          "no img"
        )}
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-bold text-sm">Scene {cfg.scene_id}</span>
          <span className={`text-xs px-1.5 py-0.5 rounded ${
            present ? "bg-emerald-700 text-white" : "bg-amber-700 text-white"
          }`}>
            {present ? "✓ uploaded" : "missing"}
          </span>
          <code className="text-xs text-gray-400 truncate">{filename}</code>
        </div>
        {characters.length > 0 && (
          <div className="mt-1.5 flex items-center gap-1.5 flex-wrap">
            {characters.map((c) => {
              const url = (sessions[c] || "").trim();
              return (
                <span
                  key={c}
                  className="inline-flex items-center gap-1 text-xs bg-gray-900 border border-gray-700 rounded px-1.5 py-0.5"
                >
                  <span className="text-gray-300">{c}</span>
                  {url ? (
                    <a
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      title={`Open ${c}'s ChatGPT session`}
                      className="text-blue-400 hover:text-blue-300 underline"
                    >
                      open ↗
                    </a>
                  ) : (
                    <span
                      className="text-amber-400/80"
                      title="No session URL set for this character — see Character sessions above"
                    >
                      no session
                    </span>
                  )}
                </span>
              );
            })}
          </div>
        )}
        <div className="mt-1.5 flex items-center gap-3 text-xs">
          <button
            onClick={() => setExpanded((e) => !e)}
            className="text-blue-400 underline"
          >
            {expanded ? "Hide prompt" : "Show prompt"}
          </button>
          <button onClick={copyPrompt} className="text-blue-400 underline">
            Copy prompt
          </button>
        </div>
        {expanded && (
          <div className="mt-2 p-2 bg-gray-900 border border-gray-700 rounded text-xs text-gray-200 whitespace-pre-wrap max-h-48 overflow-y-auto">
            {cfg.image_prompt || "(no prompt)"}
          </div>
        )}
      </div>
      <div className="flex flex-col gap-1 flex-shrink-0">
        <input
          ref={inputRef}
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) onUpload(f);
            if (inputRef.current) inputRef.current.value = "";
          }}
        />
        <button
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
          className="bg-blue-600 hover:bg-blue-500 px-2 py-1 rounded text-xs font-semibold disabled:opacity-50"
        >
          {uploading ? "Uploading…" : present ? "Replace" : "Upload"}
        </button>
        {present && (
          <button
            onClick={onDelete}
            disabled={uploading}
            className="bg-red-700 hover:bg-red-600 px-2 py-1 rounded text-xs font-semibold disabled:opacity-50"
            title="Soft-delete: file moves to images/.archive/ and the cached clip is invalidated"
          >
            Delete
          </button>
        )}
      </div>
    </div>
  );
}


function CharacterSessionsCard({
  projectName: _projectName,
  characters,
  sessions,
  referencePrompts,
  onChange,
}: {
  projectName: string;
  characters: string[];
  sessions: CharacterSessions;
  referencePrompts?: CharacterReferencePrompts;
  onChange: (next: CharacterSessions) => void | Promise<void>;
}) {
  // Local draft buffer so typing doesn't fire a PUT on every keystroke.
  const [draft, setDraft] = useState<CharacterSessions>({});
  const [expandedPrompt, setExpandedPrompt] = useState<string | null>(null);
  const [copiedChar, setCopiedChar] = useState<string | null>(null);

  useEffect(() => {
    const init: CharacterSessions = {};
    for (const c of characters) init[c] = sessions[c] || "";
    setDraft(init);
  }, [characters.join("|"), JSON.stringify(sessions)]);

  const filledCount = characters.filter((c) => (draft[c] || "").trim()).length;
  const dirty = characters.some((c) => (draft[c] || "") !== (sessions[c] || ""));

  const save = async () => {
    const cleaned: CharacterSessions = {};
    for (const c of characters) {
      const v = (draft[c] || "").trim();
      if (v) cleaned[c] = v;
    }
    await onChange(cleaned);
  };

  // Find the best matching reference prompt for a character name.
  // The prompts may have keys like "राणा सांगा (Battle-Scarred)" while
  // the character list just has "राणा सांगा".
  const getRefPromptsForCharacter = (charName: string): { key: string; prompt: string }[] => {
    if (!referencePrompts) return [];
    const matches: { key: string; prompt: string }[] = [];
    for (const [key, prompt] of Object.entries(referencePrompts)) {
      if (key === charName || key.startsWith(charName + " (") || key.startsWith(charName + "(")) {
        matches.push({ key, prompt });
      }
    }
    return matches;
  };

  const copyPrompt = async (text: string, charKey: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedChar(charKey);
      setTimeout(() => setCopiedChar(null), 2000);
    } catch {
      // Clipboard blocked outside HTTPS
    }
  };

  const hasAnyPrompts = referencePrompts && Object.keys(referencePrompts).length > 0;

  return (
    <Card>
      <details open={filledCount < characters.length}>
        <summary className="cursor-pointer flex items-center justify-between">
          <div>
            <h3 className="font-bold inline">Character sessions</h3>
            <span className="ml-2 text-xs text-gray-400">
              Paste each character's ChatGPT thread URL — clicking <em>open ↗</em>
              on a scene row jumps straight there, so the same thread keeps the
              same visual identity across scenes.
            </span>
          </div>
          <span className="text-xs whitespace-nowrap bg-gray-900 border border-gray-700 px-2 py-1 rounded ml-3">
            <span className="font-bold text-emerald-400">{filledCount}</span> / {characters.length}
          </span>
        </summary>
        <div className="mt-3 space-y-3">
          {characters.map((c) => {
            const refMatches = getRefPromptsForCharacter(c);

            return (
              <div key={c} className="border border-gray-700 rounded p-2 bg-gray-900/50">
                <div className="flex items-center gap-2">
                  <label className="w-32 text-sm text-gray-200 truncate font-medium" title={c}>
                    {c}
                  </label>
                  <input
                    type="url"
                    placeholder="https://chatgpt.com/c/…"
                    value={draft[c] || ""}
                    onChange={(e) => setDraft((d) => ({ ...d, [c]: e.target.value }))}
                    className="flex-1 bg-gray-900 border border-gray-700 rounded px-2 py-1 text-xs font-mono"
                  />
                  {(draft[c] || sessions[c]) && (
                    <a
                      href={(draft[c] || sessions[c] || "").trim() || "#"}
                      target="_blank"
                      rel="noreferrer"
                      className="text-xs text-blue-400 underline whitespace-nowrap"
                      onClick={(e) => {
                        const u = (draft[c] || sessions[c] || "").trim();
                        if (!u) e.preventDefault();
                      }}
                    >
                      open ↗
                    </a>
                  )}
                </div>

                {/* Reference prompt(s) for this character */}
                {refMatches.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {refMatches.map(({ key, prompt }) => (
                      <div key={key}>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => copyPrompt(prompt, key)}
                            className="text-xs bg-indigo-700 hover:bg-indigo-600 px-2 py-0.5 rounded font-semibold whitespace-nowrap"
                            title="Copy this prompt to paste at the start of a new ChatGPT session"
                          >
                            {copiedChar === key ? "✓ Copied!" : "📋 Copy starter prompt"}
                          </button>
                          {refMatches.length > 1 && (
                            <span className="text-xs text-gray-400 italic">
                              {key.includes("(") ? key.slice(key.indexOf("(")) : ""}
                            </span>
                          )}
                          <button
                            onClick={() =>
                              setExpandedPrompt(expandedPrompt === key ? null : key)
                            }
                            className="text-xs text-blue-400 underline"
                          >
                            {expandedPrompt === key ? "hide" : "preview"}
                          </button>
                        </div>
                        {expandedPrompt === key && (
                          <div className="mt-1 p-2 bg-gray-900 border border-gray-700 rounded text-xs text-gray-200 whitespace-pre-wrap max-h-40 overflow-y-auto">
                            {prompt}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
                {refMatches.length === 0 && hasAnyPrompts && (
                  <div className="mt-1 text-xs text-gray-500 italic">
                    No starter prompt available for this character
                  </div>
                )}
              </div>
            );
          })}
          <div className="flex items-center gap-2 pt-2">
            <button
              onClick={save}
              disabled={!dirty}
              className="bg-emerald-600 hover:bg-emerald-500 px-3 py-1 rounded text-xs font-semibold disabled:opacity-50"
            >
              Save sessions
            </button>
            {dirty && <span className="text-xs text-amber-400">unsaved changes</span>}
          </div>
        </div>
      </details>
    </Card>
  );
}

function VoiceoverPanel({
  name,
  status,
  onUploaded,
  onResume,
  busy,
}: {
  name: string;
  status: ProjectStatus;
  onUploaded: () => void;
  onResume: () => void;
  busy: boolean;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null);

  const doUpload = async () => {
    if (!file) return;
    setUploading(true);
    setErr(null);
    try {
      const res = await uploadVoiceover(name, file);
      setUploadedFilename(res.filename);
      setFile(null);
      onUploaded();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <h3 className="font-bold mb-2">Upload voiceover</h3>
        <p className="text-sm text-gray-400 mb-3">
          Drop an mp3/wav/m4a/flac/ogg file. It will be saved as <code>voiceover.&lt;ext&gt;</code>
          and Sarvam will transcribe it (or WhisperX as fallback).
        </p>
        <input
          type="file"
          accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg"
          onChange={(e) => setFile(e.target.files?.[0] || null)}
          className="text-sm mb-2"
        />
        {file && <p className="text-xs text-gray-400 mb-2">{file.name} ({(file.size / 1024 / 1024).toFixed(1)} MB)</p>}
        <button
          onClick={doUpload}
          disabled={!file || uploading}
          className="bg-blue-600 hover:bg-blue-500 px-3 py-1.5 rounded text-sm font-semibold disabled:opacity-50"
        >
          {uploading ? "Uploading…" : "Upload"}
        </button>
        {err && <p className="text-red-400 text-sm mt-2">{err}</p>}
        {(uploadedFilename || status.artifacts.voiceover) && (
          <div className="mt-3 text-sm text-emerald-400">
            ✓ Voiceover on disk{uploadedFilename ? `: ${uploadedFilename}` : ""}
          </div>
        )}
      </Card>

      <Card>
        <h3 className="font-bold mb-2">Done?</h3>
        <p className="text-sm text-gray-400 mb-3">
          Click Continue to run Sarvam STT + scene alignment.
        </p>
        <button
          onClick={onResume}
          disabled={busy || !status.artifacts.voiceover}
          className="bg-emerald-600 hover:bg-emerald-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
        >
          {busy ? "…" : "Continue Pipeline →"}
        </button>
      </Card>
    </div>
  );
}

function AlignmentPanel({
  name,
  onResume,
  busy,
  onOpenInTimeline,
}: {
  name: string;
  onResume: () => void;
  busy: boolean;
  onOpenInTimeline?: (name: string) => void;
}) {
  const [state, setState] = useState<any | null>(null);
  const [draft, setDraft] = useState<any[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getProjectState(name)
      .then((s) => {
        setState(s);
        setDraft(s?.aligned_scenes ? recomputeCumulative(s.aligned_scenes) : []);
      })
      .catch(() => setDraft([]));
  }, [name]);

  const setDuration = (sceneId: number, duration: number) => {
    if (!draft) return;
    const d = Math.max(0.5, duration);
    const next = draft.map((s) =>
      s.scene_id === sceneId ? { ...s, aligned_duration: d } : s
    );
    setDraft(recomputeCumulative(next));
    setSaved(false);
  };

  const save = async () => {
    if (!draft || !state) return;
    setSaving(true);
    try {
      await updateProjectState(name, draft, state.scene_configs || [], state.audio_plan || []);
      setSaved(true);
    } catch (e: any) {
      alert("Save failed: " + e.message);
    } finally {
      setSaving(false);
    }
  };

  const saveAndResume = async () => {
    if (!draft || !state) {
      onResume();
      return;
    }
    setSaving(true);
    try {
      await updateProjectState(name, draft, state.scene_configs || [], state.audio_plan || []);
      onResume();
    } catch (e: any) {
      alert("Save failed: " + e.message);
    } finally {
      setSaving(false);
    }
  };

  const total = draft?.length ? draft[draft.length - 1].aligned_end : 0;
  const lowConfCount = draft?.filter((s) => s.confidence != null && s.confidence < 0.5 && s.confidence > 0).length || 0;

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex justify-between items-start">
          <div>
            <h3 className="font-bold">Review alignment</h3>
            <p className="text-sm text-gray-400">
              Sarvam transcribed your voiceover and matched each scene to a time range.
              Edit any scene's duration below — start/end of following scenes auto-shifts.
            </p>
          </div>
          <div className="text-xs text-right text-gray-300 whitespace-nowrap">
            <div>Total: <span className="font-bold">{total.toFixed(1)}s</span> ({(total / 60).toFixed(1)} min)</div>
            {lowConfCount > 0 && (
              <div className="text-amber-400">⚠ {lowConfCount} low-confidence</div>
            )}
          </div>
        </div>
      </Card>

      {draft === null ? (
        <Card><p className="text-gray-400 text-sm">Loading alignment…</p></Card>
      ) : draft.length === 0 ? (
        <Card><p className="text-gray-400 text-sm">No aligned scenes yet.</p></Card>
      ) : (
        <Card>
          <div className="max-h-[28rem] overflow-y-auto">
            <table className="w-full text-sm">
              <thead className="text-xs uppercase text-gray-400 sticky top-0 bg-gray-800">
                <tr>
                  <th className="text-left p-2 w-12">#</th>
                  <th className="text-right p-2 w-20">Start</th>
                  <th className="text-right p-2 w-24">Duration</th>
                  <th className="text-right p-2 w-20">End</th>
                  <th className="text-right p-2 w-16">Conf</th>
                  <th className="text-left p-2">Matched text</th>
                </tr>
              </thead>
              <tbody>
                {draft.map((s) => (
                  <tr key={s.scene_id} className="border-t border-gray-700">
                    <td className="p-2 font-bold">{s.scene_id}</td>
                    <td className="p-2 text-right tabular-nums text-gray-300">{(s.aligned_start || 0).toFixed(2)}</td>
                    <td className="p-2 text-right">
                      <input
                        type="number"
                        step="0.1"
                        min="0.5"
                        value={(s.aligned_duration ?? 0).toFixed(2)}
                        onChange={(e) => setDuration(s.scene_id, parseFloat(e.target.value || "0"))}
                        className="bg-gray-900 border border-gray-700 rounded px-1 py-0.5 w-20 text-right tabular-nums"
                      />
                    </td>
                    <td className="p-2 text-right tabular-nums text-gray-300">{(s.aligned_end || 0).toFixed(2)}</td>
                    <td className={`p-2 text-right tabular-nums ${
                      s.confidence > 0.7 ? "text-emerald-400" : s.confidence > 0.4 ? "text-amber-400" : "text-red-400"
                    }`}>
                      {s.confidence != null ? s.confidence.toFixed(2) : "—"}
                    </td>
                    <td className="p-2 text-gray-300 italic truncate max-w-md" title={s.matched_text}>
                      {s.matched_text || ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card>
        <div className="flex gap-2 flex-wrap items-center">
          <button
            onClick={save}
            disabled={saving || !draft}
            className="bg-blue-600 hover:bg-blue-500 px-3 py-1.5 rounded text-sm font-semibold disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save changes"}
          </button>
          <button
            onClick={saveAndResume}
            disabled={busy || saving || !draft}
            className="bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 rounded text-sm font-semibold disabled:opacity-50"
          >
            {busy ? "…" : "Save, Approve & Render Clips"}
          </button>
          {onOpenInTimeline && (
            <button
              onClick={() => onOpenInTimeline(name)}
              className="bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 rounded text-sm font-semibold"
              title="Word-level alignment via transcript selection"
            >
              Fine-tune in Timeline Editor →
            </button>
          )}
          {saved && <span className="text-xs text-emerald-400">✓ saved</span>}
        </div>
      </Card>
    </div>
  );
}

function recomputeCumulative(scenes: any[]): any[] {
  let cursor = 0;
  return scenes.map((s) => {
    const dur = Math.max(0.5, s.aligned_duration ?? (s.aligned_end - s.aligned_start) ?? 8);
    const start = cursor;
    const end = start + dur;
    cursor = end;
    return {
      ...s,
      aligned_start: parseFloat(start.toFixed(2)),
      aligned_end: parseFloat(end.toFixed(2)),
      aligned_duration: parseFloat(dur.toFixed(2)),
    };
  });
}

function ReviewPanel({
  name,
  onAfterAction,
  onResume,
  busy,
  onOpenInTimeline,
}: {
  name: string;
  onAfterAction: () => void;
  onResume: () => void;
  busy: boolean;
  onOpenInTimeline?: (name: string) => void;
}) {
  const [editText, setEditText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleApprove = async () => {
    setSubmitting(true);
    try {
      await setEditRequest(name, "approved");
      await new Promise((r) => setTimeout(r, 250));
      onResume();
      onAfterAction();
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendEdit = async () => {
    if (!editText.trim()) return;
    setSubmitting(true);
    try {
      await setEditRequest(name, editText);
      await new Promise((r) => setTimeout(r, 250));
      onResume();
      onAfterAction();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <h3 className="font-bold mb-2">Final video</h3>
        <video
          controls
          className="w-full aspect-video rounded bg-black"
          src={`http://localhost:8000/static/${name}/final_video.mp4`}
        />
      </Card>
      <Card>
        <h3 className="font-bold mb-2">Approve or request edits</h3>
        <div className="flex gap-2 mb-3">
          <button
            onClick={handleApprove}
            disabled={busy || submitting}
            className="bg-emerald-600 hover:bg-emerald-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
          >
            ✓ Approve final
          </button>
        </div>
        <p className="text-sm text-gray-400 mb-2">
          Or describe edits in natural language (e.g. "lower BGM in scene 3", "change transition for scene 5 to fade").
        </p>
        <textarea
          value={editText}
          onChange={(e) => setEditText(e.target.value)}
          rows={4}
          className="bg-gray-800 border border-gray-700 rounded p-2 w-full text-sm mb-2"
          placeholder="Describe what to change…"
        />
        <button
          onClick={handleSendEdit}
          disabled={!editText.trim() || busy || submitting}
          className="bg-amber-600 hover:bg-amber-500 px-4 py-2 rounded text-sm font-semibold disabled:opacity-50"
        >
          Send edit request
        </button>
      </Card>
      <FinalVideoPanel name={name} compact onOpenInTimeline={onOpenInTimeline} />
    </div>
  );
}

function FinalVideoPanel({
  name,
  compact,
  onOpenInTimeline,
}: {
  name: string;
  compact?: boolean;
  onOpenInTimeline?: (name: string) => void;
}) {
  return (
    <Card>
      {!compact && <h3 className="font-bold mb-2">🎉 Final video ready</h3>}
      {!compact && (
        <video
          controls
          className="w-full aspect-video rounded bg-black mb-3"
          src={`http://localhost:8000/static/${name}/final_video.mp4`}
        />
      )}
      <div className="flex gap-2 flex-wrap text-sm">
        <a
          href={`http://localhost:8000/static/${name}/final_video.mp4`}
          download
          className="bg-blue-600 hover:bg-blue-500 px-3 py-1.5 rounded font-semibold"
        >
          ⬇ Download MP4
        </a>
        <a
          href={artifactUrl(name, "social_drafts.md")}
          target="_blank"
          rel="noreferrer"
          className="bg-gray-700 hover:bg-gray-600 px-3 py-1.5 rounded"
        >
          Social drafts
        </a>
        <a
          href={artifactUrl(name, "alignment.txt")}
          target="_blank"
          rel="noreferrer"
          className="bg-gray-700 hover:bg-gray-600 px-3 py-1.5 rounded"
        >
          Alignment report
        </a>
        {onOpenInTimeline && (
          <button
            onClick={() => onOpenInTimeline(name)}
            className="bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 rounded font-semibold"
          >
            Open in Timeline Editor →
          </button>
        )}
      </div>
    </Card>
  );
}

function LogTail({ name }: { name: string }) {
  const [lines, setLines] = useState<string[]>([]);
  const [open, setOpen] = useState(true);
  const [mtime, setMtime] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [paused, setPaused] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [autoScroll, setAutoScroll] = useState(true);

  useEffect(() => {
    if (!open || paused) return;
    let cancelled = false;
    const tick = async () => {
      try {
        const data = await getProjectLogs(name, 300);
        if (cancelled) return;
        setLines(data.lines);
        setMtime(data.mtime);
        setError(null);
      } catch (e: any) {
        if (!cancelled) setError(e.message);
      }
    };
    tick();
    const id = setInterval(tick, 2500);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [name, open, paused]);

  useEffect(() => {
    if (autoScroll && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [lines, autoScroll]);

  return (
    <div className="bg-gray-800 border border-gray-700 rounded">
      <div className="flex justify-between items-center p-2 border-b border-gray-700">
        <button
          onClick={() => setOpen((o) => !o)}
          className="text-sm font-bold flex items-center gap-1"
        >
          <span>{open ? "▼" : "▶"}</span>
          Live log
          <span className="text-xs text-gray-500">
            ({lines.length} {lines.length === 1 ? "line" : "lines"})
          </span>
        </button>
        {open && (
          <div className="flex items-center gap-2 text-xs">
            {mtime && (
              <span className="text-gray-500">
                updated {Math.max(0, Math.floor(Date.now() / 1000 - mtime))}s ago
              </span>
            )}
            <label className="flex items-center gap-1 text-gray-400">
              <input
                type="checkbox"
                checked={autoScroll}
                onChange={(e) => setAutoScroll(e.target.checked)}
              />
              auto-scroll
            </label>
            <button
              onClick={() => setPaused((p) => !p)}
              className={`px-2 py-0.5 rounded ${paused ? "bg-amber-700" : "bg-gray-700"}`}
            >
              {paused ? "▶ resume" : "⏸ pause"}
            </button>
          </div>
        )}
      </div>
      {open && (
        <div
          ref={scrollRef}
          className="bg-black/60 text-gray-300 text-[11px] font-mono p-2 h-72 overflow-y-auto whitespace-pre-wrap"
        >
          {error ? (
            <span className="text-red-400">{error}</span>
          ) : lines.length === 0 ? (
            <span className="text-gray-600 italic">No log yet. Output streams here once a subprocess starts.</span>
          ) : (
            lines.map((l, i) => <div key={i}>{l}</div>)
          )}
        </div>
      )}
    </div>
  );
}
