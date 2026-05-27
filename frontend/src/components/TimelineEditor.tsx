import { useEffect, useState } from "react";
import { getProjectState, listProjects, updateProjectState, resumeProject, reloadScript, getOptions, renderScene } from "../api_timeline";
import { VisualTimeline } from "./VisualTimeline";

export function TimelineEditor({ initialProject }: { initialProject?: string | null } = {}) {
  const [projects, setProjects] = useState<string[]>([]);
  const [selectedProject, setSelectedProject] = useState<string | null>(initialProject || null);

  useEffect(() => {
    if (initialProject) setSelectedProject(initialProject);
  }, [initialProject]);
  const [activeTab, setActiveTab] = useState<"visual" | "audio">("visual");
  
  const [state, setState] = useState<any | null>(null);
  const [options, setOptions] = useState<any>({
    shots: ['push', 'pull', 'drift', 'orbital', 'vertigo'],
    looks: ['rajput', 'divine', 'cinematic', 'mythic', 'bw', 'raw'],
    overlays: [],
    music: []
  });
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [renderingScenes, setRenderingScenes] = useState<Record<number, boolean>>({});

  // Whisper Alignment State
  const [targetSceneId, setTargetSceneId] = useState<number | null>(null);
  const [selectionStartIndex, setSelectionStartIndex] = useState<number | null>(null);
  const [selectionEndIndex, setSelectionEndIndex] = useState<number | null>(null);
  const [keyboardNavEnabled, setKeyboardNavEnabled] = useState(true);
  
  // Scene Inspector Pagination
  const [inspectorPage, setInspectorPage] = useState(1);
  const INSPECTOR_PAGE_SIZE = 3;

  useEffect(() => {
    listProjects().then(setProjects).catch(console.error);
    getOptions()
      .then(opt => {
        if (opt) setOptions((prev: any) => ({ ...prev, ...opt }));
      })
      .catch(err => {
        console.error("Failed to load options from server, using defaults:", err);
      });
  }, []);

  const handleNextScene = () => {
    if (!state?.scene_configs || targetSceneId === null) return;
    const idx = state.scene_configs.findIndex((c: any) => c.scene_id === targetSceneId);
    if (idx < state.scene_configs.length - 1) {
      setTargetSceneId(state.scene_configs[idx + 1].scene_id);
    }
  };

  const handlePrevScene = () => {
    if (!state?.scene_configs || targetSceneId === null) return;
    const idx = state.scene_configs.findIndex((c: any) => c.scene_id === targetSceneId);
    if (idx > 0) {
      setTargetSceneId(state.scene_configs[idx - 1].scene_id);
    }
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!keyboardNavEnabled) return;
      if (e.key === "ArrowRight") {
        handleNextScene();
      } else if (e.key === "ArrowLeft") {
        handlePrevScene();
      } else if (e.key === "Enter") {
        applyWhisperSelection();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [keyboardNavEnabled, targetSceneId, state?.scene_configs, selectionStartIndex, selectionEndIndex]);

  useEffect(() => {
    if (!selectedProject) return;
    setLoading(true);
    getProjectState(selectedProject)
      .then(s => {
        setState(s);
        if (s.scene_configs?.length > 0) {
          setTargetSceneId(s.scene_configs[0].scene_id);
        }
      })
      .catch(console.error)
      .finally(() => setLoading(false));
  }, [selectedProject]);

  const handleReloadScript = async () => {
    if (!selectedProject) return;
    try {
      const res = await reloadScript(selectedProject);
      setState((prev: any) => ({ ...prev, scenes: res.scenes }));
      alert("Script reloaded successfully!");
    } catch (e) {
      alert("Error reloading script: " + e);
    }
  };

  const handleWordClick = (clickedIndex: number) => {
    if (targetSceneId === null || !state?.aligned_scenes) return;

    // Find the end time of the previous scene
    let prevEndTime = 0;
    const sceneIdx = state.aligned_scenes.findIndex((s: any) => s.scene_id === targetSceneId);
    if (sceneIdx > 0) {
      prevEndTime = state.aligned_scenes[sceneIdx - 1].aligned_end || 0;
    }

    // Find the first word that starts after the previous scene ends
    let startIdx = 0;
    for (let i = 0; i < state.whisper_transcript.length; i++) {
      if (state.whisper_transcript[i].end > prevEndTime + 0.1) {
        startIdx = i;
        break;
      }
    }

    // Fallback if they clicked before the calculated start
    if (clickedIndex < startIdx) {
      startIdx = clickedIndex;
    }

    setSelectionStartIndex(startIdx);
    setSelectionEndIndex(clickedIndex);
  };

  const applyWhisperSelection = () => {
    if (targetSceneId === null || selectionStartIndex === null || selectionEndIndex === null) return;
    
    const words = state.whisper_transcript;
    if (!words || words.length === 0) return;
    
    const endTime = words[selectionEndIndex].end;
    
    let prevEndTime = 0;
    if (state.aligned_scenes) {
      const sceneIdx = state.aligned_scenes.findIndex((s: any) => s.scene_id === targetSceneId);
      if (sceneIdx > 0) {
        prevEndTime = state.aligned_scenes[sceneIdx - 1].aligned_end || 0;
      }
    }
    
    const duration = endTime - prevEndTime;
    
    setState((prev: any) => {
      let cumulativeStart = 0;
      const newAligned = prev.aligned_scenes.map((s: any) => {
        if (s.scene_id === targetSceneId) {
          s.aligned_duration = Math.max(0.5, duration); // Safety min duration
        }
        const sDur = s.aligned_duration || 8;
        s.aligned_start = cumulativeStart;
        s.aligned_end = cumulativeStart + sDur;
        cumulativeStart += sDur;
        return s;
      });
      return { ...prev, aligned_scenes: newAligned };
    });
    
    setSelectionStartIndex(null);
    setSelectionEndIndex(null);

    // Auto-advance target scene
    if (state.scene_configs) {
      const sceneIdx = state.scene_configs.findIndex((c: any) => c.scene_id === targetSceneId);
      if (sceneIdx !== -1 && sceneIdx < state.scene_configs.length - 1) {
        setTargetSceneId(state.scene_configs[sceneIdx + 1].scene_id);
      }
    }
  };

  const handleSave = async () => {
    if (!selectedProject || !state) return;
    setSaving(true);
    try {
      await updateProjectState(selectedProject, state.aligned_scenes, state.scene_configs, state.audio_plan);
      alert("State saved successfully!");
    } catch (e) {
      alert("Error saving state: " + e);
    } finally {
      setSaving(false);
    }
  };

  const handleRenderScene = async (sceneId: number) => {
    if (!selectedProject) return;
    setRenderingScenes(prev => ({ ...prev, [sceneId]: true }));
    try {
      // First save current state to ensure the backend uses latest configs
      await updateProjectState(selectedProject, state.aligned_scenes, state.scene_configs, state.audio_plan);
      await renderScene(selectedProject, sceneId);
      alert(`Render queued for Scene ${sceneId}. It will take a minute or two.`);
    } catch (e) {
      alert("Error rendering scene: " + e);
    } finally {
      setRenderingScenes(prev => ({ ...prev, [sceneId]: false }));
    }
  };

  const handleResume = async () => {
    if (!selectedProject) return;
    try {
      await resumeProject(selectedProject);
      alert("Pipeline resumed. Check backend logs for progress.");
    } catch (e) {
      alert("Error resuming: " + e);
    }
  };

  const updateSceneConfig = (sceneId: number, key: string, value: any) => {
    setState((prev: any) => {
      const newConfigs = prev.scene_configs.map((c: any) => 
        c.scene_id === sceneId ? { ...c, [key]: value } : c
      );
      return { ...prev, scene_configs: newConfigs };
    });
  };

  const updateSceneAudio = (sceneId: number, key: string, value: any) => {
    setState((prev: any) => {
      const newPlan = prev.audio_plan.map((a: any) => 
        a.scene_id === sceneId ? { ...a, [key]: value } : a
      );
      return { ...prev, audio_plan: newPlan };
    });
  };

  const updateSceneDuration = (sceneId: number, duration: number) => {
    setState((prev: any) => {
      let cumulativeStart = 0;
      const newAligned = prev.aligned_scenes.map((s: any) => {
        if (s.scene_id === sceneId) {
          s.aligned_duration = duration;
        }
        const sDur = s.aligned_duration || 8;
        s.aligned_start = cumulativeStart;
        s.aligned_end = cumulativeStart + sDur;
        cumulativeStart += sDur;
        return s;
      });
      return { ...prev, aligned_scenes: newAligned };
    });
  };

  if (!selectedProject) {
    return (
      <div className="p-4 bg-gray-900 min-h-screen text-white">
        <h1 className="text-2xl font-bold mb-4">Select Project to Edit</h1>
        <ul>
          {projects.map(p => (
            <li key={p}>
              <button className="text-blue-400 underline" onClick={() => setSelectedProject(p)}>{p}</button>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  if (loading) return <div className="p-4 text-white">Loading state...</div>;
  if (!state) return <div className="p-4 text-white">No state found for {selectedProject}.</div>;

  return (
    <div className="p-4 bg-gray-900 min-h-screen text-white">
      <div className="flex justify-between items-center mb-6">
        <h1 className="text-2xl font-bold">Timeline: {selectedProject}</h1>
        <div className="space-x-4">
          <button className="bg-yellow-600 px-4 py-2 rounded" onClick={handleReloadScript}>
            Reload Script
          </button>
          <button className="bg-blue-600 px-4 py-2 rounded" onClick={handleSave} disabled={saving}>
            {saving ? "Saving..." : "Save State"}
          </button>
          <button className="bg-green-600 px-4 py-2 rounded" onClick={handleResume}>
            Resume Pipeline
          </button>
          <button className="text-sm underline" onClick={() => setSelectedProject(null)}>Back to list</button>
        </div>
      </div>

      <div className="flex flex-col md:flex-row gap-4 mb-6">
        <div className="flex-1 bg-gray-800 p-4 rounded border border-gray-700">
          <h2 className="text-xl font-semibold mb-2 text-blue-400">Full Preview</h2>
          <video 
            key={`full-${selectedProject}`}
            controls 
            className="w-full aspect-video rounded bg-black" 
            src={`http://localhost:8000/static/${selectedProject}/final_video.mp4`} 
          />
          <p className="text-sm text-gray-400 mt-2 italic">Combined final output (after render completes).</p>
        </div>
        <div className="flex-1 bg-gray-800 p-4 rounded border border-gray-700">
          <h2 className="text-xl font-semibold mb-2 text-green-400">Voiceover</h2>
          <audio 
            controls 
            className="w-full mt-2" 
            src={`http://localhost:8000/api/projects/${selectedProject}/voiceover`} 
          />
          <p className="text-sm text-gray-400 mt-2 italic">Use this to time your scene alignments.</p>
        </div>
      </div>

      <div className="mb-6 border-b border-gray-700 flex space-x-4">
        <button 
          className={`py-2 px-4 font-bold ${activeTab === 'visual' ? 'border-b-2 border-blue-500 text-blue-400' : 'text-gray-400 hover:text-gray-200'}`}
          onClick={() => setActiveTab('visual')}
        >
          Visual Inspector
        </button>
        <button 
          className={`py-2 px-4 font-bold ${activeTab === 'audio' ? 'border-b-2 border-green-500 text-green-400' : 'text-gray-400 hover:text-gray-200'}`}
          onClick={() => setActiveTab('audio')}
        >
          Audio Mixer
        </button>
      </div>

      {activeTab === "audio" ? (
        <VisualTimeline 
          project={selectedProject} 
          state={state} 
          setState={setState} 
          options={options} 
          setOptions={setOptions} 
        />
      ) : (
      <div className="space-y-8">
        {/* Whisper Text Selection */}
        {state.whisper_transcript && state.whisper_transcript.length > 0 && (
          <div className="bg-gray-800 p-4 rounded border border-gray-700">
            <div className="flex justify-between items-center mb-2">
              <h2 className="text-xl font-semibold">Whisper Transcript Alignment</h2>
              <div className="flex items-center space-x-4">
                <div className="flex items-center space-x-2 bg-gray-700 p-1 rounded">
                  <button 
                    className="px-2 py-1 hover:bg-gray-600 rounded disabled:opacity-30"
                    onClick={handlePrevScene}
                    title="Previous Scene (Left Arrow)"
                  >
                    ◀
                  </button>
                  <label className="text-sm font-medium">Scene:</label>
                  <select className="bg-gray-800 p-1 rounded border-none outline-none cursor-pointer" value={targetSceneId || ''} onChange={e => setTargetSceneId(parseInt(e.target.value))}>
                    {state.scene_configs?.map((c: any) => (
                      <option key={c.scene_id} value={c.scene_id}>{c.scene_id}</option>
                    ))}
                  </select>
                  <button 
                    className="px-2 py-1 hover:bg-gray-600 rounded disabled:opacity-30"
                    onClick={handleNextScene}
                    title="Next Scene (Right Arrow)"
                  >
                    ▶
                  </button>
                </div>

                <div className="flex items-center space-x-2 border-l border-gray-700 pl-4">
                  <label className="text-xs text-gray-400 uppercase tracking-tighter">Keys:</label>
                  <button 
                    onClick={() => setKeyboardNavEnabled(!keyboardNavEnabled)}
                    className={`px-3 py-1 rounded text-xs font-bold transition-colors ${keyboardNavEnabled ? 'bg-green-600 text-white' : 'bg-gray-700 text-gray-400'}`}
                  >
                    {keyboardNavEnabled ? 'ON' : 'OFF'}
                  </button>
                </div>

                <button 
                  className="bg-indigo-600 px-3 py-1 rounded text-sm font-bold disabled:opacity-50 hover:bg-indigo-500 transition-colors"
                  disabled={selectionStartIndex === null || selectionEndIndex === null}
                  onClick={applyWhisperSelection}
                >
                  Apply Selection
                </button>
              </div>
            </div>
            
            {/* Display the original script for the target scene */}
            {state.scenes && targetSceneId !== null && (() => {
              const targetScene = state.scenes.find((s: any) => s.id === targetSceneId);
              if (!targetScene) return null;

              const prevScene = state.scenes.find((s: any) => s.id === targetSceneId - 1);
              const nextScene = state.scenes.find((s: any) => s.id === targetSceneId + 1);

              const colors = ['bg-gray-800', 'bg-red-900', 'bg-green-900', 'bg-yellow-900', 'bg-purple-900', 'bg-pink-900', 'bg-teal-900', 'bg-orange-900', 'bg-blue-900'];
              const sceneColor = colors[targetScene.id % colors.length];

              // Get last few words of prev scene
              const prevWords = prevScene?.narration?.split(' ').slice(-15).join(' ') || '';
              // Get first few words of next scene
              const nextWords = nextScene?.narration?.split(' ').slice(0, 15).join(' ') || '';

              return (
                <div className={`mb-4 p-3 rounded text-sm text-gray-200 border-l-8 ${sceneColor} border-opacity-50 bg-gray-800`}>
                  {prevWords && (
                    <div className="mb-3 text-gray-500 italic text-xs border-b border-gray-700 pb-2">
                      <span className="font-bold uppercase mr-2 text-gray-600">Prev Scene:</span>
                      ... {prevWords}
                    </div>
                  )}
                  
                  <div className="font-bold text-white mb-1 text-base flex items-center gap-2">
                    <div className={`w-3 h-3 rounded-full ${sceneColor}`}></div>
                    ### Scene {targetScene.id}
                  </div>
                  <div className="italic text-gray-100 mt-1 whitespace-pre-wrap text-base leading-relaxed bg-gray-900/50 p-2 rounded">{targetScene.narration}</div>
                  
                  {nextWords && (
                    <div className="mt-4 text-gray-400 italic text-sm border-t border-gray-700 pt-3">
                      <span className="font-bold uppercase mr-2 text-indigo-400">Upcoming Scene {targetSceneId + 1}:</span>
                      {nextWords} ...
                    </div>
                  )}
                </div>
              );
            })()}

            <div className="bg-gray-900 p-4 rounded max-h-96 overflow-y-auto leading-relaxed select-none">
              {(() => {
                let lastSceneId: number | null = null;
                const colors = ['bg-gray-800', 'bg-red-900', 'bg-green-900', 'bg-yellow-900', 'bg-purple-900', 'bg-pink-900', 'bg-teal-900', 'bg-orange-900', 'bg-blue-900'];
                
                return state.whisper_transcript.map((w: any, index: number) => {
                  const isSelected = selectionStartIndex !== null && selectionEndIndex !== null && 
                    index >= Math.min(selectionStartIndex, selectionEndIndex) && 
                    index <= Math.max(selectionStartIndex, selectionEndIndex);
                  
                  const time = w.start + (w.end - w.start)/2;
                  let currentSceneId = null;
                  if (state.aligned_scenes) {
                    for (const s of state.aligned_scenes) {
                      if (time >= (s.aligned_start || 0) && time <= (s.aligned_end || 0)) {
                        currentSceneId = s.scene_id;
                        break;
                      }
                    }
                  }

                  const sceneChanged = lastSceneId !== null && currentSceneId !== lastSceneId;
                  const isFirstWord = index === 0;
                  lastSceneId = currentSceneId;
                  
                  const bgColorClass = currentSceneId !== null ? colors[currentSceneId % colors.length] : 'bg-gray-800 text-gray-400';
                  const baseClass = isSelected ? 'bg-indigo-500 text-white' : bgColorClass + ' hover:opacity-80 text-gray-200';
                  
                  return (
                    <span key={index}>
                      {(sceneChanged || isFirstWord) && (
                        <div className={`flex items-center gap-2 mt-6 mb-2 text-xs font-bold uppercase tracking-wider ${currentSceneId !== null ? 'text-gray-400' : 'text-gray-600'}`}>
                          <div className={`w-2 h-2 rounded-full ${currentSceneId !== null ? colors[currentSceneId % colors.length] : 'bg-gray-700'}`}></div>
                          {currentSceneId !== null ? `Scene ${currentSceneId}` : 'Unassigned / Silence'}
                          <div className="flex-1 h-px bg-gray-800 ml-2"></div>
                        </div>
                      )}
                      <span
                        title={`Scene ${currentSceneId || '?'} | ${w.start.toFixed(2)}s - ${w.end.toFixed(2)}s`}
                        className={`inline-block mr-1 mb-1 px-1 rounded cursor-pointer border border-transparent hover:border-gray-400 ${baseClass}`}
                        onClick={() => handleWordClick(index)}
                      >
                        {w.word}
                      </span>
                    </span>
                  );
                });
              })()}
            </div>
            {selectionStartIndex !== null && selectionEndIndex !== null && (
              <div className="mt-2 text-sm text-indigo-400">
                Selected Time: {state.whisper_transcript[Math.min(selectionStartIndex, selectionEndIndex)].start.toFixed(2)}s to {state.whisper_transcript[Math.max(selectionStartIndex, selectionEndIndex)].end.toFixed(2)}s 
                (Duration: {(state.whisper_transcript[Math.max(selectionStartIndex, selectionEndIndex)].end - state.whisper_transcript[Math.min(selectionStartIndex, selectionEndIndex)].start).toFixed(2)}s)
              </div>
            )}
          </div>
        )}

        <div>
          <div className="flex justify-between items-center mb-4">
            <h2 className="text-xl font-semibold">Scene Inspector</h2>
            <div className="flex items-center space-x-2">
              <button 
                className="px-3 py-1 bg-gray-700 hover:bg-gray-600 rounded disabled:opacity-50"
                disabled={inspectorPage === 1}
                onClick={() => setInspectorPage(p => Math.max(1, p - 1))}
              >
                Prev
              </button>
              <select 
                className="bg-gray-800 border border-gray-700 p-1 rounded outline-none text-sm"
                value={inspectorPage}
                onChange={e => setInspectorPage(parseInt(e.target.value))}
              >
                {Array.from({ length: Math.ceil((state.scene_configs?.length || 0) / INSPECTOR_PAGE_SIZE) }).map((_, i) => (
                  <option key={i + 1} value={i + 1}>Page {i + 1}</option>
                ))}
              </select>
              <button 
                className="px-3 py-1 bg-gray-700 hover:bg-gray-600 rounded disabled:opacity-50"
                disabled={!state.scene_configs || inspectorPage >= Math.ceil(state.scene_configs.length / INSPECTOR_PAGE_SIZE)}
                onClick={() => setInspectorPage(p => p + 1)}
              >
                Next
              </button>
            </div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {state.scene_configs?.slice((inspectorPage - 1) * INSPECTOR_PAGE_SIZE, inspectorPage * INSPECTOR_PAGE_SIZE).map((cfg: any) => {
              const audio = state.audio_plan?.find((a: any) => a.scene_id === cfg.scene_id) || {};
              const aligned = state.aligned_scenes?.find((s: any) => s.scene_id === cfg.scene_id) || {};
              const dur = aligned.aligned_duration || 8;

              // Correctly resolve the clip filename from state.clip_paths
              const clipPath = state.clip_paths?.find((p: string) => {
                const filename = p.split(/[\\/]/).pop() || "";
                return filename.startsWith(`${cfg.scene_id.toString().padStart(3, '0')}_`);
              });
              const clipFilename = clipPath ? clipPath.split(/[\\/]/).pop() : null;
              const videoSrc = clipFilename 
                ? `http://localhost:8000/static/${selectedProject}/clips/${clipFilename}`
                : null;
              
              const imageFilename = cfg.image_filename || `scene_${cfg.scene_id}.png`;

              return (
                <div key={cfg.scene_id} className="bg-gray-800 rounded border border-gray-700 flex flex-col overflow-hidden">
                  <div className="relative aspect-video bg-black">
                     {videoSrc ? (
                       <video 
                          key={videoSrc}
                          controls
                          className="w-full h-full"
                          src={videoSrc}
                          poster={`http://localhost:8000/static/${selectedProject}/images/${imageFilename}`}
                       />
                     ) : (
                       <div className="w-full h-full flex items-center justify-center text-gray-500 text-xs italic">
                          No clip rendered yet
                       </div>
                     )}
                     <div className="absolute top-2 left-2 bg-black/70 px-2 py-1 rounded text-xs font-bold border border-white/20">
                        Scene {cfg.scene_id}
                     </div>
                  </div>

                  <div className="p-4 flex-1 space-y-3">
                    <div className="grid grid-cols-2 gap-2">
                       <div>
                          <label className="block text-xs text-gray-500 uppercase font-bold mb-1">Duration</label>
                          <input type="number" step="0.5" className="bg-gray-900 border border-gray-700 p-1 w-full text-sm" value={dur} onChange={e => updateSceneDuration(cfg.scene_id, parseFloat(e.target.value))} />
                       </div>
                       <div>
                          <label className="block text-xs text-gray-500 uppercase font-bold mb-1">Shot</label>
                          <select className="bg-gray-900 border border-gray-700 p-1 w-full text-sm" value={cfg.shot || 'push'} onChange={e => updateSceneConfig(cfg.scene_id, 'shot', e.target.value)}>
                            {options.shots.map((s: string) => <option key={s} value={s}>{s}</option>)}
                          </select>
                       </div>
                    </div>

                    <div>
                      <label className="block text-xs text-gray-500 uppercase font-bold mb-1">Look</label>
                      <select className="bg-gray-900 border border-gray-700 p-1 w-full text-sm" value={cfg.look || 'rajput'} onChange={e => updateSceneConfig(cfg.scene_id, 'look', e.target.value)}>
                        {options.looks.map((l: string) => <option key={l} value={l}>{l}</option>)}
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs text-gray-500 uppercase font-bold mb-1">Overlay</label>
                      <select className="bg-gray-900 border border-gray-700 p-1 w-full text-sm" value={cfg.overlay || ''} onChange={e => updateSceneConfig(cfg.scene_id, 'overlay', e.target.value)}>
                        <option value="">None</option>
                        {options.overlays?.map((o: string) => <option key={o} value={o}>{o}</option>)}
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs text-gray-500 uppercase font-bold mb-1">BGM Track</label>
                      <select className="bg-gray-900 border border-gray-700 p-1 w-full text-sm" value={audio.bgm || ''} onChange={e => updateSceneAudio(cfg.scene_id, 'bgm', e.target.value)}>
                        <option value="">None</option>
                        {options.music?.map((m: string) => <option key={m} value={m}>{m}</option>)}
                      </select>
                    </div>

                    <button 
                      onClick={() => handleRenderScene(cfg.scene_id)}
                      disabled={renderingScenes[cfg.scene_id]}
                      className="w-full mt-2 bg-blue-600 hover:bg-blue-500 disabled:bg-blue-900 py-2 rounded text-xs font-bold uppercase tracking-widest transition-colors"
                    >
                      {renderingScenes[cfg.scene_id] ? 'Rendering...' : 'Update Clip'}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
      )}
    </div>
  );
}
