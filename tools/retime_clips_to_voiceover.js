const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

function arg(name, fallback = null) {
  const idx = process.argv.indexOf(`--${name}`);
  return idx >= 0 && idx + 1 < process.argv.length ? process.argv[idx + 1] : fallback;
}

function ffprobeDuration(file) {
  const result = spawnSync("ffprobe", [
    "-v", "error",
    "-show_entries", "format=duration",
    "-of", "default=noprint_wrappers=1:nokey=1",
    file,
  ], { encoding: "utf8" });
  if (result.status !== 0) {
    throw new Error(`ffprobe failed for ${file}: ${result.stderr}`);
  }
  const duration = Number.parseFloat(result.stdout.trim());
  if (!Number.isFinite(duration)) {
    throw new Error(`Could not parse duration for ${file}: ${result.stdout}`);
  }
  return duration;
}

function parseScenes(scriptPath) {
  const text = fs.readFileSync(scriptPath, "utf8");
  const headings = [...text.matchAll(/^###\s+(?:Scene\s+)?(\d+).*$/gim)];
  const scenes = [];

  for (let i = 0; i < headings.length; i += 1) {
    const id = Number.parseInt(headings[i][1], 10);
    const start = headings[i].index + headings[i][0].length;
    const end = i + 1 < headings.length ? headings[i + 1].index : text.length;
    const block = text.slice(start, end);
    const match = block.match(/\*\*NARRATION\*\*\s*:\s*([\s\S]*)/i);
    const narration = match ? match[1].trim() : "";
    const words = narration.split(/\s+/).filter(Boolean).length;
    scenes.push({ id, words: Math.max(1, words) });
  }

  if (!scenes.length) {
    throw new Error(`No scenes found in ${scriptPath}`);
  }
  return scenes;
}

function targetDurations(scenes, totalDuration) {
  const minDuration = Math.min(2.0, totalDuration / scenes.length);
  const remaining = Math.max(0, totalDuration - minDuration * scenes.length);
  const weightSum = scenes.reduce((sum, scene) => sum + scene.words, 0) || scenes.length;
  const durations = scenes.map((scene) => (
    minDuration + remaining * (scene.words / weightSum)
  ));
  const drift = totalDuration - durations.reduce((sum, duration) => sum + duration, 0);
  durations[durations.length - 1] += drift;
  return durations;
}

function listClips(clipsDir) {
  return fs.readdirSync(clipsDir)
    .filter((name) => name.toLowerCase().endsWith(".mp4"))
    .filter((name) => !name.toLowerCase().includes("test"))
    .filter((name) => !name.startsWith("."))
    .sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
}

function runFfmpeg(input, output, targetDuration) {
  const actualDuration = ffprobeDuration(input);
  const ratio = targetDuration / actualDuration;
  const filter = `setpts=${ratio.toFixed(9)}*PTS,fps=30,format=yuv420p`;
  const result = spawnSync("ffmpeg", [
    "-y",
    "-i", input,
    "-an",
    "-vf", filter,
    "-t", targetDuration.toFixed(3),
    "-c:v", "libx264",
    "-preset", "veryfast",
    "-crf", "18",
    "-movflags", "+faststart",
    output,
  ], { encoding: "utf8" });

  if (result.status !== 0) {
    throw new Error(`ffmpeg failed for ${input}:\n${result.stderr.slice(-2000)}`);
  }
}

function main() {
  const projectDir = arg("project", "output/ranasanga_v4");
  const clipsDir = arg("clips-dir", path.join(projectDir, "clips"));
  const outDir = arg("out-dir", path.join(projectDir, "clips_retimed"));
  const scriptPath = arg("script", "input/ranasanga/script.md");
  const voiceoverPath = arg("voiceover", "script/cleaned_Rana Sanga.mp3");
  const start = Number.parseInt(arg("start", "1"), 10);
  const end = Number.parseInt(arg("end", "999999"), 10);

  fs.mkdirSync(outDir, { recursive: true });

  const scenes = parseScenes(scriptPath);
  const clips = listClips(clipsDir);
  if (clips.length !== scenes.length) {
    throw new Error(`Clip count (${clips.length}) does not match scene count (${scenes.length})`);
  }

  const voiceoverDuration = ffprobeDuration(voiceoverPath);
  const durations = targetDurations(scenes, voiceoverDuration);
  const targets = clips.map((clip, index) => ({
    scene_id: scenes[index].id,
    clip,
    words: scenes[index].words,
    target_duration: durations[index],
  }));

  fs.writeFileSync(
    path.join(projectDir, "duration_targets.json"),
    JSON.stringify({
      voiceover_duration: voiceoverDuration,
      total_target_duration: durations.reduce((sum, duration) => sum + duration, 0),
      targets,
    }, null, 2),
    "utf8",
  );

  for (let i = 0; i < clips.length; i += 1) {
    const sceneNumber = i + 1;
    if (sceneNumber < start || sceneNumber > end) {
      continue;
    }

    const input = path.join(clipsDir, clips[i]);
    const output = path.join(outDir, clips[i]);
    const target = durations[i];

    if (fs.existsSync(output)) {
      const existing = ffprobeDuration(output);
      if (Math.abs(existing - target) <= 0.08) {
        console.log(`skip ${sceneNumber}/${clips.length} ${clips[i]} ${existing.toFixed(2)}s`);
        continue;
      }
    }

    console.log(`retime ${sceneNumber}/${clips.length} ${clips[i]} -> ${target.toFixed(2)}s`);
    runFfmpeg(input, output, target);
  }

  const retimed = listClips(outDir);
  const total = retimed.reduce((sum, clip) => sum + ffprobeDuration(path.join(outDir, clip)), 0);
  console.log(`retimed clips: ${retimed.length}, total=${total.toFixed(3)}s`);
}

main();
