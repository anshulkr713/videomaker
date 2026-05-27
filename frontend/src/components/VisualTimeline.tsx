import React, { useEffect, useRef, useState, useMemo } from "react";
import WaveSurfer from "wavesurfer.js";
import { uploadAsset, assembleProject, updateProjectState, getOptions } from "../api_timeline";

interface VisualTimelineProps {
  project: string;
  state: any;
  setState: React.Dispatch<React.SetStateAction<any>>;
  options: any;
  setOptions: React.Dispatch<React.SetStateAction<any>>;
}

class VisualTimelineErrorBoundary extends React.Component<any, any> {
  constructor(props: any) { super(props); this.state = { hasError: false, error: null }; }
  static getDerivedStateFromError(error: any) { return { hasError: true, error }; }
  render() { 
    if (this.state.hasError) { 
      return <div className="p-10 text-white bg-red-900 min-h-screen z-50 absolute inset-0"><h1 className="text-3xl font-bold">React Crash</h1><pre className="mt-4 whitespace-pre-wrap">{this.state.error?.toString()}</pre><pre className="mt-4 text-xs whitespace-pre-wrap">{this.state.error?.stack}</pre></div>; 
    } 
    return this.props.children; 
  }
}

export function VisualTimeline(props: VisualTimelineProps) {
  return <VisualTimelineErrorBoundary><VisualTimelineInner {...props} /></VisualTimelineErrorBoundary>;
}

function VisualTimelineInner({ project, state, setState, options, setOptions }: VisualTimelineProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const waveformRef = useRef<HTMLDivElement>(null);
  const wavesurfer = useRef<WaveSurfer | null>(null);
  
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [zoom, setZoom] = useState(50);
  
  const [uploading, setUploading] = useState(false);
  const [assembling, setAssembling] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploadType, setUploadType] = useState<"sfx" | "music">("music");
  const [selectedItem, setSelectedItem] = useState<{ type: 'sfx' | 'bgm', sceneId: number, index?: number } | null>(null);

  const audioPlan = Array.isArray(state.audio_plan) ? state.audio_plan : [];
  const voVolume = audioPlan.find((a: any) => a.voiceover_volume_db !== undefined)?.voiceover_volume_db ?? 0;

  useEffect(() => {
    if (!waveformRef.current) return;

    const ws = WaveSurfer.create({
      container: waveformRef.current,
      waveColor: 'rgba(99, 102, 241, 0.5)',
      progressColor: 'rgba(99, 102, 241, 0.9)',
      cursorColor: '#f87171',
      barWidth: 2,
      barGap: 1,
      barRadius: 2,
      height: 60,
      normalize: true,
      minPxPerSec: zoom,
    });

    const voUrl = `http://localhost:8000/api/projects/${project}/voiceover`;
    ws.load(voUrl);

    ws.on('ready', () => setDuration(ws.getDuration()));
    ws.on('timeupdate', () => setCurrentTime(ws.getCurrentTime()));
    ws.on('interaction', () => setCurrentTime(ws.getCurrentTime()));
    ws.on('play', () => setIsPlaying(true));
    ws.on('pause', () => setIsPlaying(false));

    wavesurfer.current = ws;

    return () => {
      ws.destroy();
    };
  }, [project]);

  useEffect(() => {
    if (wavesurfer.current && duration > 0) {
      if (typeof wavesurfer.current.zoom === 'function') {
        try { wavesurfer.current.zoom(zoom); } catch (e) {}
      } else {
        wavesurfer.current.setOptions({ minPxPerSec: zoom });
      }
    }
  }, [zoom, duration]);

  const setGlobalVoVolume = (db: number) => {
    setState((prev: any) => {
      let newPlan = [...(prev.audio_plan || [])];
      const settingsIdx = newPlan.findIndex((a: any) => a.voiceover_volume_db !== undefined);
      if (settingsIdx >= 0) {
        newPlan[settingsIdx] = { ...newPlan[settingsIdx], voiceover_volume_db: db };
      } else {
        newPlan.push({ voiceover_volume_db: db });
      }
      return { ...prev, audio_plan: newPlan };
    });
  };

  const updateSceneAudio = (sceneId: number, key: string, value: any) => {
    setState((prev: any) => {
      let newPlan = [...(prev.audio_plan || [])];
      const idx = newPlan.findIndex((a: any) => a.scene_id === sceneId);
      if (idx >= 0) {
        newPlan[idx] = { ...newPlan[idx], [key]: value };
      } else {
        newPlan.push({ scene_id: sceneId, [key]: value });
      }
      return { ...prev, audio_plan: newPlan };
    });
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    try {
      await uploadAsset(file, uploadType);
      alert(`${file.name} uploaded successfully!`);
      const opt = await getOptions();
      if (opt) setOptions((prev: any) => ({ ...prev, ...opt }));
    } catch (error) {
      alert("Error uploading asset: " + error);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleAssemble = async () => {
    setAssembling(true);
    try {
      await updateProjectState(project, state.aligned_scenes, state.scene_configs, state.audio_plan);
      await assembleProject(project);
      alert("Assembly queued successfully! The final video is being mixed in the background.");
    } catch (e) {
      alert("Error assembling video: " + e);
    } finally {
      setAssembling(false);
    }
  };

  const togglePlay = () => {
    if (wavesurfer.current) {
      wavesurfer.current.playPause();
    }
  };

  // Build a map of scene start/end times
  const sceneTimes = useMemo(() => {
    if (!state.aligned_scenes) return [];
    return state.aligned_scenes.map((s: any) => ({
      sceneId: s.scene_id,
      start: s.aligned_start || 0,
      end: s.aligned_end || 0,
      duration: (s.aligned_end || 0) - (s.aligned_start || 0)
    }));
  }, [state.aligned_scenes]);

  const rawTotalDuration = sceneTimes.length > 0 ? sceneTimes[sceneTimes.length - 1].end : duration;
  // Prevent RangeError: Invalid array length if duration is Infinity or NaN
  const totalDuration = Number.isFinite(rawTotalDuration) && !Number.isNaN(rawTotalDuration) ? rawTotalDuration : 0;
  const containerWidth = Math.max(totalDuration * zoom, 800); // minimum width

  // Handle Dragging of SFX
  const handleSfxDragEnd = (sceneId: number, sfxIndex: number, e: React.DragEvent) => {
    const containerRect = containerRef.current?.getBoundingClientRect();
    if (!containerRect) return;

    const scrollLeft = containerRef.current?.scrollLeft || 0;
    const dropX = e.clientX - containerRect.left + scrollLeft;
    
    let targetTime = dropX / zoom;
    if (targetTime < 0) targetTime = 0;

    let targetScene = sceneTimes.find((s: any) => targetTime >= s.start && targetTime <= s.end);
    if (!targetScene) {
      if (targetTime < (sceneTimes[0]?.start || 0)) targetScene = sceneTimes[0];
      else targetScene = sceneTimes[sceneTimes.length - 1];
    }
    
    if (!targetScene) return; 

    const localAt = targetTime - targetScene.start;

    setState((prev: any) => {
      let newPlan = [...(prev.audio_plan || [])];
      
      const sourcePlanIdx = newPlan.findIndex((a: any) => a.scene_id === sceneId);
      if (sourcePlanIdx === -1) return prev;
      
      const sourceSfxList = [...(newPlan[sourcePlanIdx].sfx || [])];
      const draggedSfx = sourceSfxList.splice(sfxIndex, 1)[0];
      
      if (targetScene.sceneId === sceneId) {
        draggedSfx.at = localAt;
        sourceSfxList.push(draggedSfx);
        newPlan[sourcePlanIdx] = { ...newPlan[sourcePlanIdx], sfx: sourceSfxList };
      } else {
        newPlan[sourcePlanIdx] = { ...newPlan[sourcePlanIdx], sfx: sourceSfxList };
        
        const targetPlanIdx = newPlan.findIndex((a: any) => a.scene_id === targetScene.sceneId);
        draggedSfx.at = localAt;
        if (targetPlanIdx >= 0) {
          const targetSfxList = [...(newPlan[targetPlanIdx].sfx || [])];
          targetSfxList.push(draggedSfx);
          newPlan[targetPlanIdx] = { ...newPlan[targetPlanIdx], sfx: targetSfxList };
        } else {
          newPlan.push({ scene_id: targetScene.sceneId, sfx: [draggedSfx] });
        }
      }
      return { ...prev, audio_plan: newPlan };
    });

    setSelectedItem({ type: 'sfx', sceneId: targetScene.sceneId, index: undefined }); 
  };

  const handleAddSfx = (time: number) => {
    let targetScene = sceneTimes.find((s: any) => time >= s.start && time <= s.end);
    if (!targetScene) return;

    const localAt = time - targetScene.start;
    const defaultSfx = options.sfx?.[0] || "";

    setState((prev: any) => {
      let newPlan = [...(prev.audio_plan || [])];
      const idx = newPlan.findIndex((a: any) => a.scene_id === targetScene.sceneId);
      const newSfx = { name: defaultSfx, at: localAt, volume: 0.7 };
      if (idx >= 0) {
        const sfxList = [...(newPlan[idx].sfx || []), newSfx];
        newPlan[idx] = { ...newPlan[idx], sfx: sfxList };
      } else {
        newPlan.push({ scene_id: targetScene.sceneId, sfx: [newSfx] });
      }
      return { ...prev, audio_plan: newPlan };
    });
  };

  return (
    <div className="flex flex-col h-[800px] bg-gray-900 text-white rounded-lg border border-gray-700 overflow-hidden">
      
      {/* Top Bar: Playback & Global Settings */}
      <div className="flex justify-between items-center bg-gray-800 p-4 border-b border-gray-700 shrink-0">
        <div className="flex items-center gap-4">
          <button 
            onClick={togglePlay}
            className="w-12 h-12 flex items-center justify-center bg-indigo-600 hover:bg-indigo-500 rounded-full text-white shadow-lg transition-transform active:scale-95"
          >
            {isPlaying ? '⏸' : '▶'}
          </button>
          <div className="text-2xl font-mono tabular-nums tracking-wider text-indigo-300">
            {currentTime.toFixed(2)}s <span className="text-gray-500 text-sm">/ {duration.toFixed(2)}s</span>
          </div>
        </div>

        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2 bg-gray-900 px-4 py-2 rounded-lg border border-gray-700">
            <span className="text-xs uppercase font-bold text-gray-400">Zoom</span>
            <input 
              type="range" 
              min="10" max="200" step="5" 
              value={zoom} 
              onChange={e => setZoom(parseInt(e.target.value))} 
              className="w-24 accent-indigo-500"
            />
          </div>

          <div className="flex items-center gap-2 bg-gray-900 px-4 py-2 rounded-lg border border-gray-700">
            <span className="text-xs uppercase font-bold text-gray-400">VO Vol (dB)</span>
            <input 
              type="range" 
              min="-20" max="20" step="1" 
              value={voVolume} 
              onChange={e => setGlobalVoVolume(parseInt(e.target.value))} 
              className="w-24 accent-indigo-500"
            />
            <span className="text-sm font-mono text-indigo-300 w-8 text-right">{voVolume}</span>
          </div>

          <button 
            onClick={handleAssemble}
            disabled={assembling}
            className="bg-green-600 hover:bg-green-500 disabled:bg-green-900 px-6 py-2.5 rounded-lg text-sm font-bold shadow-lg shadow-green-900/20 transition-all active:scale-95"
          >
            {assembling ? "Assembling..." : "Save & Mix Video"}
          </button>
        </div>
      </div>

      {/* Main Layout: Timeline (Left) + Properties Panel (Right) */}
      <div className="flex flex-1 overflow-hidden">
        
        {/* Timeline Container */}
        <div className="flex-1 flex flex-col overflow-hidden bg-gray-950 relative">
          
          {/* Scrollable Tracks Area */}
          <div 
            ref={containerRef}
            className="flex-1 overflow-x-auto overflow-y-auto relative"
            style={{ width: '100%', paddingBottom: '40px' }}
          >
            <div style={{ width: `${containerWidth}px`, position: 'relative' }}>
              
              {/* Playhead Cursor */}
              <div 
                className="absolute top-0 bottom-0 w-px bg-red-500 z-50 pointer-events-none"
                style={{ left: `${currentTime * zoom}px` }}
              >
                <div className="w-3 h-3 bg-red-500 rounded-full -ml-1.5 -mt-1 shadow-[0_0_8px_rgba(239,68,68,0.8)]"></div>
              </div>

              {/* Time Ruler */}
              <div className="h-6 bg-gray-900 border-b border-gray-800 flex relative text-[10px] text-gray-500 select-none">
                {Array.from({ length: Math.max(1, Math.ceil(totalDuration)) }).map((_, i) => (
                  <div key={i} className="absolute border-l border-gray-700 h-2 bottom-0" style={{ left: `${i * zoom}px` }}>
                    {i % 5 === 0 && <span className="absolute -top-4 -left-1">{i}s</span>}
                  </div>
                ))}
              </div>

              {/* Row 1: Voiceover Waveform */}
              <div className="flex bg-gray-900 border-b border-gray-800">
                <div className="w-24 shrink-0 bg-gray-800 border-r border-gray-700 p-2 text-xs font-bold text-gray-400 sticky left-0 z-10 shadow-[2px_0_5px_rgba(0,0,0,0.5)]">
                  Voiceover
                </div>
                <div className="flex-1 relative cursor-text" onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  const x = e.clientX - rect.left;
                  const time = x / zoom;
                  if (wavesurfer.current && duration > 0) wavesurfer.current.seekTo(time / duration);
                }}>
                  <div ref={waveformRef} className="w-full h-[60px]" />
                </div>
              </div>

              {/* Row 2: Scene Boundaries Overlay (Background guides) */}
              <div className="absolute top-0 bottom-0 left-24 pointer-events-none z-0">
                {sceneTimes.map((scene: any) => (
                  <div 
                    key={scene.sceneId} 
                    className="absolute top-0 bottom-0 border-r border-gray-700/30 flex items-end pb-2 px-1"
                    style={{ left: `${scene.start * zoom}px`, width: `${scene.duration * zoom}px` }}
                  >
                    <span className="text-[10px] font-bold text-gray-600 uppercase tracking-widest opacity-50">Scene {scene.sceneId}</span>
                  </div>
                ))}
              </div>

              {/* Row 3: BGM Track */}
              <div className="flex bg-gray-900/50 border-b border-gray-800 h-16 relative z-10">
                <div className="w-24 shrink-0 bg-gray-800 border-r border-gray-700 p-2 text-xs font-bold text-emerald-400 sticky left-0 z-20 shadow-[2px_0_5px_rgba(0,0,0,0.5)] flex flex-col justify-center">
                  BGM
                </div>
                <div className="flex-1 relative">
                  {sceneTimes.map((scene: any) => {
                    const audio = audioPlan.find((a: any) => a.scene_id === scene.sceneId) || {};
                    if (!audio.bgm) return null;
                    const isSelected = selectedItem?.type === 'bgm' && selectedItem?.sceneId === scene.sceneId;

                    return (
                      <div 
                        key={scene.sceneId}
                        onClick={() => setSelectedItem({ type: 'bgm', sceneId: scene.sceneId })}
                        className={`absolute top-2 bottom-2 rounded-md bg-emerald-900/60 border ${isSelected ? 'border-emerald-400 shadow-[0_0_10px_rgba(52,211,153,0.5)]' : 'border-emerald-700/50'} flex items-center px-2 text-xs font-semibold text-emerald-200 cursor-pointer hover:bg-emerald-800/60 transition-colors overflow-hidden truncate`}
                        style={{ left: `${scene.start * zoom}px`, width: `${scene.duration * zoom - 2}px` }}
                      >
                        🎵 {audio.bgm}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Row 4: SFX Track */}
              <div 
                className="flex bg-gray-900/30 min-h-[80px] relative z-10 cursor-pointer"
                onDoubleClick={(e) => {
                  if (e.target === e.currentTarget.lastElementChild) {
                    const rect = (e.target as HTMLDivElement).getBoundingClientRect();
                    const x = e.clientX - rect.left;
                    handleAddSfx(x / zoom);
                  }
                }}
              >
                <div className="w-24 shrink-0 bg-gray-800 border-r border-gray-700 p-2 text-xs font-bold text-amber-400 sticky left-0 z-20 shadow-[2px_0_5px_rgba(0,0,0,0.5)] flex flex-col justify-between">
                  <span>SFX</span>
                  <span className="text-[9px] font-normal text-gray-500 leading-tight">Double-click track to add</span>
                </div>
                <div className="flex-1 relative h-full min-h-[80px]">
                  {audioPlan.map((plan: any) => {
                    if (!Array.isArray(plan.sfx) || !plan.sfx.length) return null;
                    const scene = sceneTimes.find((s: any) => s.sceneId === plan.scene_id);
                    if (!scene) return null;

                    return plan.sfx.map((sfx: any, sfxIndex: number) => {
                      const globalStart = scene.start + sfx.at;
                      // Fixed width for SFX visual block
                      const blockWidth = 60; 
                      
                      const isSelected = selectedItem?.type === 'sfx' && selectedItem?.sceneId === plan.scene_id && selectedItem?.index === sfxIndex;

                      return (
                        <div
                          key={`${plan.scene_id}-${sfxIndex}`}
                          draggable
                          onDragEnd={(e) => handleSfxDragEnd(plan.scene_id, sfxIndex, e)}
                          onClick={(e) => { e.stopPropagation(); setSelectedItem({ type: 'sfx', sceneId: plan.scene_id, index: sfxIndex }); }}
                          className={`absolute top-3 h-10 rounded-md bg-amber-600 flex flex-col justify-center px-1.5 cursor-grab active:cursor-grabbing border ${isSelected ? 'border-white shadow-[0_0_12px_rgba(251,191,36,0.8)] z-30 ring-2 ring-white/50' : 'border-amber-400 shadow-md z-20 hover:bg-amber-500'} transition-colors overflow-hidden group`}
                          style={{ left: `${globalStart * zoom}px`, width: `${blockWidth}px` }}
                          title={`${sfx.name} @ ${sfx.at.toFixed(2)}s`}
                        >
                           <span className="text-[10px] font-black text-amber-950 uppercase truncate leading-none mb-0.5">{sfx.name || "SFX"}</span>
                           <span className="text-[8px] font-mono text-amber-900 bg-amber-400/30 rounded px-0.5 truncate leading-none">v:{sfx.volume}</span>
                        </div>
                      );
                    });
                  })}
                </div>
              </div>

            </div>
          </div>
        </div>

        {/* Properties Panel (Right) */}
        <div className="w-80 bg-gray-800 border-l border-gray-700 flex flex-col shrink-0">
          <div className="p-4 border-b border-gray-700 bg-gray-900/50">
            <h3 className="font-bold text-gray-200">Properties Panel</h3>
          </div>
          
          <div className="flex-1 p-4 overflow-y-auto">
            {!selectedItem ? (
              <div className="text-sm text-gray-500 italic text-center mt-10">
                Click a BGM block or SFX marker to edit its properties.
              </div>
            ) : (
              <div className="space-y-6">
                
                {/* Editing BGM */}
                {selectedItem.type === 'bgm' && (() => {
                  const scene = sceneTimes.find((s: any) => s.sceneId === selectedItem.sceneId);
                  const audio = audioPlan.find((a: any) => a.scene_id === selectedItem.sceneId) || {};
                  return (
                    <>
                      <div className="flex items-center gap-2 mb-4">
                        <span className="w-3 h-3 rounded-full bg-emerald-500"></span>
                        <h4 className="font-bold text-emerald-400">BGM: Scene {scene?.sceneId}</h4>
                      </div>

                      <div className="space-y-4">
                        <div>
                          <label className="block text-xs uppercase font-bold text-gray-500 mb-2">Track Selection</label>
                          <select 
                            className="w-full bg-gray-900 border border-gray-700 rounded p-2 text-sm text-gray-200 focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 outline-none"
                            value={audio.bgm || ''}
                            onChange={(e) => updateSceneAudio(selectedItem.sceneId, 'bgm', e.target.value)}
                          >
                            <option value="">None</option>
                            {options.music?.map((m: string) => <option key={m} value={m}>{m}</option>)}
                          </select>
                        </div>
                        
                        {audio.bgm && (
                          <div className="bg-gray-900/50 p-3 rounded-lg border border-gray-700/50">
                            <div className="flex justify-between items-center mb-2">
                              <label className="text-xs uppercase font-bold text-gray-500">Volume (dB)</label>
                              <span className="text-xs font-mono text-emerald-400 bg-emerald-900/30 px-1.5 py-0.5 rounded">{audio.bgm_volume_db ?? -22}</span>
                            </div>
                            <input 
                              type="range" min="-40" max="0" step="1" 
                              value={audio.bgm_volume_db ?? -22} 
                              onChange={e => updateSceneAudio(selectedItem.sceneId, 'bgm_volume_db', parseInt(e.target.value))} 
                              className="w-full accent-emerald-500"
                            />
                          </div>
                        )}
                        
                        <button 
                          onClick={() => {
                            updateSceneAudio(selectedItem.sceneId, 'bgm', null);
                            setSelectedItem(null);
                          }}
                          className="w-full py-2 text-xs font-bold text-red-400 border border-red-900/50 hover:bg-red-900/20 rounded transition-colors"
                        >
                          Remove BGM from Scene
                        </button>
                      </div>
                    </>
                  );
                })()}

                {/* Editing SFX */}
                {selectedItem.type === 'sfx' && (() => {
                  const audio = audioPlan.find((a: any) => a.scene_id === selectedItem.sceneId);
                  const sfx = Array.isArray(audio?.sfx) ? audio.sfx[selectedItem.index!] : null;
                  if (!sfx) return <div className="text-red-400 text-sm">SFX not found</div>;

                  return (
                    <>
                      <div className="flex items-center gap-2 mb-4">
                        <span className="w-3 h-3 rounded-sm bg-amber-500"></span>
                        <h4 className="font-bold text-amber-400">SFX: Scene {selectedItem.sceneId}</h4>
                      </div>

                      <div className="space-y-4">
                        <div>
                          <label className="block text-xs uppercase font-bold text-gray-500 mb-2">Sound Effect</label>
                          <select 
                            className="w-full bg-gray-900 border border-gray-700 rounded p-2 text-sm text-gray-200 focus:border-amber-500 focus:ring-1 focus:ring-amber-500 outline-none"
                            value={sfx.name || ''}
                            onChange={(e) => {
                              const newSfxList = [...audio.sfx];
                              newSfxList[selectedItem.index!].name = e.target.value;
                              updateSceneAudio(selectedItem.sceneId, 'sfx', newSfxList);
                            }}
                          >
                            <option value="">Select SFX...</option>
                            {options.sfx?.map((s: string) => <option key={s} value={s}>{s}</option>)}
                          </select>
                        </div>

                        <div className="bg-gray-900/50 p-3 rounded-lg border border-gray-700/50">
                            <div className="flex justify-between items-center mb-2">
                              <label className="text-xs uppercase font-bold text-gray-500">Volume (0-2)</label>
                              <span className="text-xs font-mono text-amber-400 bg-amber-900/30 px-1.5 py-0.5 rounded">{sfx.volume}</span>
                            </div>
                            <input 
                              type="range" min="0" max="2" step="0.1" 
                              value={sfx.volume} 
                              onChange={e => {
                                const newSfxList = [...audio.sfx];
                                newSfxList[selectedItem.index!].volume = parseFloat(e.target.value);
                                updateSceneAudio(selectedItem.sceneId, 'sfx', newSfxList);
                              }} 
                              className="w-full accent-amber-500"
                            />
                        </div>

                        <div className="bg-gray-900/50 p-3 rounded-lg border border-gray-700/50">
                            <div className="flex justify-between items-center mb-2">
                              <label className="text-xs uppercase font-bold text-gray-500">Offset (s) from cut</label>
                              <input 
                                type="number" step="0.1"
                                value={sfx.at}
                                onChange={e => {
                                  const newSfxList = [...audio.sfx];
                                  newSfxList[selectedItem.index!].at = parseFloat(e.target.value);
                                  updateSceneAudio(selectedItem.sceneId, 'sfx', newSfxList);
                                }}
                                className="w-16 bg-gray-900 border border-gray-700 rounded px-1 py-0.5 text-xs text-right font-mono"
                              />
                            </div>
                            <p className="text-[10px] text-gray-500 mt-1 leading-tight">Pro-tip: Drag the block directly on the timeline to adjust timing visually.</p>
                        </div>

                        <button 
                          onClick={() => {
                            const newSfxList = audio.sfx.filter((_: any, i: number) => i !== selectedItem.index);
                            updateSceneAudio(selectedItem.sceneId, 'sfx', newSfxList);
                            setSelectedItem(null);
                          }}
                          className="w-full py-2 text-xs font-bold text-red-400 border border-red-900/50 hover:bg-red-900/20 rounded transition-colors"
                        >
                          Delete SFX
                        </button>
                      </div>
                    </>
                  );
                })()}

              </div>
            )}
          </div>
          
          {/* Asset Upload Section (Bottom of properties panel) */}
          <div className="p-4 border-t border-gray-700 bg-gray-900/80">
            <h4 className="text-xs font-bold text-gray-400 uppercase tracking-wider mb-3">Upload New Asset</h4>
            <div className="space-y-3">
              <select 
                value={uploadType} 
                onChange={e => setUploadType(e.target.value as "sfx" | "music")}
                className="w-full bg-gray-800 border border-gray-700 p-2 text-xs rounded text-gray-300 outline-none"
              >
                <option value="music">Background Music (BGM)</option>
                <option value="sfx">Sound Effect (SFX)</option>
              </select>
              
              <div className="relative">
                <input 
                  type="file" 
                  ref={fileInputRef} 
                  accept="audio/*" 
                  onChange={handleFileUpload} 
                  disabled={uploading}
                  className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-not-allowed"
                />
                <div className={`w-full py-3 px-4 border-2 border-dashed rounded-lg text-center transition-colors ${uploading ? 'border-indigo-500/50 bg-indigo-900/20 text-indigo-400' : 'border-gray-600 bg-gray-800 hover:border-gray-500 hover:bg-gray-700 text-gray-400'}`}>
                  <span className="text-sm font-medium">{uploading ? 'Uploading...' : 'Click or drop .mp3/.wav here'}</span>
                </div>
              </div>
            </div>
          </div>

        </div>
      </div>
    </div>
  );
}
