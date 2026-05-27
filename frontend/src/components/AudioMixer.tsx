import { useState, useRef } from "react";
import { uploadAsset, assembleProject, updateProjectState, getOptions } from "../api_timeline";

interface AudioMixerProps {
  project: string;
  state: any;
  setState: React.Dispatch<React.SetStateAction<any>>;
  options: any;
  setOptions: React.Dispatch<React.SetStateAction<any>>;
}

export function AudioMixer({ project, state, setState, options, setOptions }: AudioMixerProps) {
  const [uploading, setUploading] = useState(false);
  const [assembling, setAssembling] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [uploadType, setUploadType] = useState<"sfx" | "music">("music");

  const voVolume = state.audio_plan?.find((a: any) => a.voiceover_volume_db !== undefined)?.voiceover_volume_db ?? 0;

  const setGlobalVoVolume = (db: number) => {
    setState((prev: any) => {
      // Find or inject a global settings object into audio_plan
      let newPlan = [...prev.audio_plan];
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
      let newPlan = [...prev.audio_plan];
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
      // Refresh options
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
      // 1. Save state
      await updateProjectState(project, state.aligned_scenes, state.scene_configs, state.audio_plan);
      // 2. Trigger assembly
      await assembleProject(project);
      alert("Assembly queued successfully! The final video is being mixed in the background.");
    } catch (e) {
      alert("Error assembling video: " + e);
    } finally {
      setAssembling(false);
    }
  };

  return (
    <div className="space-y-8 p-4">
      {/* Top Bar: Actions and Global Settings */}
      <div className="flex flex-col md:flex-row justify-between items-start md:items-center bg-gray-800 p-4 rounded border border-gray-700 gap-4">
        <div>
          <h2 className="text-xl font-bold text-blue-400 mb-1">Global Audio Settings</h2>
          <div className="flex items-center gap-4">
            <label className="text-sm font-semibold text-gray-300">Voiceover Volume (dB): {voVolume}</label>
            <input 
              type="range" 
              min="-20" max="20" step="1" 
              value={voVolume} 
              onChange={e => setGlobalVoVolume(parseInt(e.target.value))} 
              className="w-48"
            />
          </div>
        </div>
        <div>
          <button 
            onClick={handleAssemble}
            disabled={assembling}
            className="bg-green-600 hover:bg-green-500 disabled:bg-green-900 px-6 py-3 rounded text-sm font-bold shadow transition-colors"
          >
            {assembling ? "Assembling..." : "Save & Assemble Final Video"}
          </button>
        </div>
      </div>

      {/* Asset Manager */}
      <div className="bg-gray-800 p-4 rounded border border-gray-700">
        <h2 className="text-xl font-bold mb-4">Asset Manager</h2>
        <div className="flex items-center gap-4">
          <select 
            value={uploadType} 
            onChange={e => setUploadType(e.target.value as "sfx" | "music")}
            className="bg-gray-900 border border-gray-700 p-2 text-sm rounded"
          >
            <option value="music">Background Music (BGM)</option>
            <option value="sfx">Sound Effect (SFX)</option>
          </select>
          <input 
            type="file" 
            ref={fileInputRef} 
            accept="audio/*" 
            onChange={handleFileUpload} 
            disabled={uploading}
            className="text-sm file:mr-4 file:py-2 file:px-4 file:rounded file:border-0 file:text-sm file:font-semibold file:bg-gray-700 file:text-gray-200 hover:file:bg-gray-600"
          />
          {uploading && <span className="text-sm text-yellow-400">Uploading...</span>}
        </div>
        <p className="text-xs text-gray-400 mt-2">Uploaded files will be immediately available in the dropdowns below.</p>
      </div>

      {/* Per-Scene Audio Editor */}
      <div>
        <h2 className="text-xl font-bold mb-4">Scene Audio Editor</h2>
        <div className="space-y-4">
          {state.scene_configs?.map((cfg: any) => {
            const audio = state.audio_plan?.find((a: any) => a.scene_id === cfg.scene_id) || {};
            const sfxList = audio.sfx || [];

            return (
              <div key={cfg.scene_id} className="bg-gray-800 p-4 rounded border border-gray-700 flex flex-col md:flex-row gap-6">
                <div className="md:w-1/4 border-b md:border-b-0 md:border-r border-gray-700 pb-4 md:pb-0 md:pr-4">
                  <h3 className="text-lg font-bold mb-2">Scene {cfg.scene_id}</h3>
                  <div className="text-xs text-gray-400 mb-4">Duration: {cfg.duration}s</div>
                </div>

                <div className="flex-1 space-y-4">
                  {/* BGM Controls */}
                  <div className="flex flex-col md:flex-row gap-4 items-start md:items-end">
                    <div className="flex-1 w-full">
                      <label className="block text-xs text-gray-500 uppercase font-bold mb-1">BGM Track</label>
                      <select 
                        className="bg-gray-900 border border-gray-700 p-2 w-full text-sm rounded" 
                        value={audio.bgm || ''} 
                        onChange={e => updateSceneAudio(cfg.scene_id, 'bgm', e.target.value)}
                      >
                        <option value="">None</option>
                        {options.music?.map((m: string) => <option key={m} value={m}>{m}</option>)}
                      </select>
                    </div>
                    {audio.bgm && (
                      <div className="w-full md:w-48">
                        <label className="block text-xs text-gray-500 uppercase font-bold mb-1">BGM Vol (dB): {audio.bgm_volume_db ?? -22}</label>
                        <input 
                          type="range" min="-40" max="0" step="1" 
                          value={audio.bgm_volume_db ?? -22} 
                          onChange={e => updateSceneAudio(cfg.scene_id, 'bgm_volume_db', parseInt(e.target.value))} 
                          className="w-full"
                        />
                      </div>
                    )}
                  </div>

                  {/* SFX List */}
                  <div className="pt-2 border-t border-gray-700 border-opacity-50">
                    <div className="flex justify-between items-center mb-2">
                      <label className="block text-xs text-gray-500 uppercase font-bold">Sound Effects</label>
                      <button 
                        onClick={() => {
                          const newSfx = [...sfxList, { name: "", at: 0.0, volume: 0.7 }];
                          updateSceneAudio(cfg.scene_id, 'sfx', newSfx);
                        }}
                        className="text-xs bg-gray-700 hover:bg-gray-600 px-2 py-1 rounded transition-colors"
                      >
                        + Add SFX
                      </button>
                    </div>
                    {sfxList.length === 0 ? (
                      <div className="text-xs text-gray-500 italic">No SFX assigned.</div>
                    ) : (
                      <div className="space-y-2">
                        {sfxList.map((sfx: any, index: number) => (
                          <div key={index} className="flex flex-wrap items-center gap-2 bg-gray-900/50 p-2 rounded">
                            <select 
                              className="bg-gray-900 border border-gray-700 p-1 text-sm rounded flex-1 min-w-[120px]" 
                              value={sfx.name || ''} 
                              onChange={e => {
                                const newSfx = [...sfxList];
                                newSfx[index].name = e.target.value;
                                updateSceneAudio(cfg.scene_id, 'sfx', newSfx);
                              }}
                            >
                              <option value="">Select SFX...</option>
                              {options.sfx?.map((s: string) => <option key={s} value={s}>{s}</option>)}
                            </select>
                            
                            <div className="flex items-center gap-1">
                              <label className="text-xs text-gray-500">Vol:</label>
                              <input 
                                type="number" min="0" max="2" step="0.1" 
                                value={sfx.volume} 
                                onChange={e => {
                                  const newSfx = [...sfxList];
                                  newSfx[index].volume = parseFloat(e.target.value);
                                  updateSceneAudio(cfg.scene_id, 'sfx', newSfx);
                                }}
                                className="bg-gray-900 border border-gray-700 p-1 text-sm rounded w-16"
                              />
                            </div>

                            <div className="flex items-center gap-1">
                              <label className="text-xs text-gray-500">At (s):</label>
                              <input 
                                type="number" min="-5" max="30" step="0.1" 
                                value={sfx.at} 
                                onChange={e => {
                                  const newSfx = [...sfxList];
                                  newSfx[index].at = parseFloat(e.target.value);
                                  updateSceneAudio(cfg.scene_id, 'sfx', newSfx);
                                }}
                                className="bg-gray-900 border border-gray-700 p-1 text-sm rounded w-16"
                              />
                            </div>

                            <button 
                              onClick={() => {
                                const newSfx = sfxList.filter((_: any, i: number) => i !== index);
                                updateSceneAudio(cfg.scene_id, 'sfx', newSfx);
                              }}
                              className="text-red-400 hover:text-red-300 ml-auto"
                              title="Remove SFX"
                            >
                              ✕
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}