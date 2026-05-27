"""WhisperX alignment node — aligns voiceover audio to script scenes.

Uses WhisperX for:
1. Transcription with word-level timestamps
2. Fuzzy matching scene narration text against transcript
3. Correcting scene timestamps to match actual voiceover

Falls back to segment-level alignment if word-level fails
(e.g., missing HuggingFace token for wav2vec2).
"""
from __future__ import annotations

import os
import json
import subprocess
import time
import shutil
from pathlib import Path

from sarvamai import SarvamAI
from rapidfuzz import fuzz
from tqdm import tqdm


def _transcribe_sarvam(audio_path: str, language: str = "hi-IN") -> list[dict]:
    """Run Sarvam AI Batch STT for word-level timestamps using the official SDK.
    
    Returns a list of word-level dicts: [{word, start, end}, ...]
    """
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        print("    ⚠ SARVAM_API_KEY not found in environment.")
        print("    Falling back to WhisperX...")
        return []

    try:
        # 1. Initialize Client
        client = SarvamAI(api_subscription_key=api_key)

        # 2. Create Batch Job
        print(f"    ⏳ Creating Sarvam Batch Job ({language})...", end="", flush=True)
        job = client.speech_to_text_job.create_job(
            model="saaras:v3",
            mode="verbatim",  # Using verbatim for better word-level timestamps
            language_code=language,
            with_timestamps=True,
            with_diarization=False  # Try disabling diarization for better word granularity
        )
        print(f" done (ID: {job.job_id})")

        # 3. Upload File
        print(f"    ⏳ Uploading to Sarvam...", end="", flush=True)
        job.upload_files(file_paths=[audio_path])
        print(f" done")

        # 4. Start Job
        print(f"    🚀 Starting Sarvam job...")
        job.start()

        # 5. Wait for completion
        print(f"    ⏳ Waiting for Sarvam results (this may take a few minutes)...")
        job.wait_until_complete()
        print(f"    ✅ Sarvam job complete")

        # 6. Download Results
        # Use a temporary directory for the download
        temp_out = Path("temp_sarvam_output")
        if temp_out.exists():
            shutil.rmtree(temp_out)
        temp_out.mkdir()

        job.download_outputs(output_dir=str(temp_out))
        
        # 7. Find and parse the JSON result
        # The output file is usually [filename].json
        filename = Path(audio_path).name
        result_file = temp_out / f"{filename}.json"
        
        if not result_file.exists():
            # Sometimes SDK might name it differently, look for any json
            jsons = list(temp_out.glob("*.json"))
            if jsons:
                result_file = jsons[0]
            else:
                raise FileNotFoundError("Could not find Sarvam output JSON")

        with open(result_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Log structure for debugging
        print(f"    🔍 Sarvam result keys: {list(data.keys())}")
        
        # Clean up temp dir
        shutil.rmtree(temp_out)

        # 8. Format results
        word_level = []
        
        def _parse_item(item, start, end):
            """Parse a word/segment item into word-level timestamps."""
            if isinstance(item, dict):
                w = item.get("word", "").strip()
                s = item.get("start_time_seconds") or item.get("start") or start
                e = item.get("end_time_seconds") or item.get("end") or end
                return [{"word": w, "start": float(s), "end": float(e)}]
            
            text = str(item).strip()
            if " " in text:
                # It's a segment, split it and interpolate
                words = text.split()
                dur = end - start
                w_dur = dur / len(words)
                res = []
                for i, w in enumerate(words):
                    res.append({
                        "word": w.strip(),
                        "start": float(round(start + i * w_dur, 3)),
                        "end": float(round(start + (i + 1) * w_dur, 3))
                    })
                return res
            else:
                return [{"word": text, "start": float(start), "end": float(end)}]

        # Check for the top-level timestamps dictionary
        if "timestamps" in data:
            ts = data["timestamps"]
            words = ts.get("words", [])
            starts = ts.get("start_time_seconds", [])
            ends = ts.get("end_time_seconds", [])
            
            if words and starts and ends:
                for w, s, e in zip(words, starts, ends):
                    word_level.extend(_parse_item(w, s, e))
            elif words:
                # Words might be a list of objects
                for item in words:
                    word_level.extend(_parse_item(item, 0, 0))
        
        # Fallback to segments if word_level is still empty
        if not word_level and "segments" in data:
            for seg in data["segments"]:
                text = seg.get("transcript") or seg.get("text", "")
                s = seg.get("start_time_seconds") or seg.get("start", 0.0)
                e = seg.get("end_time_seconds") or seg.get("end", 0.0)
                
                if "words" in seg and seg["words"]:
                    for w_item in seg["words"]:
                        word_level.extend(_parse_item(w_item, s, e))
                else:
                    word_level.extend(_parse_item(text, s, e))
        
        print(f"    ✅ Sarvam transcription complete: {len(word_level)} items")
        return word_level

    except Exception as e:
        print(f"\n    ⚠ Sarvam SDK error: {e}")
        print("    Falling back to WhisperX...")
        return []


def _transcribe_whisperx(audio_path: str, language: str = "hi",
                          device: str = "auto",
                          model_size: str = "large-v3") -> list[dict]:
    """Run WhisperX transcription + alignment on an audio file.

    Returns a list of word-level dicts: [{word, start, end}, ...]
    Falls back to segment-level if alignment model unavailable.
    """
    import torch
    import whisperx

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"

    compute_type = "float16" if device == "cuda" else "int8"

    print(f"    WhisperX device: {device} ({compute_type})")
    print(f"    Model: {model_size}")

    # Step 1: Load model
    t0 = time.time()
    print(f"    ⏳ Loading WhisperX model ({model_size})...", end="", flush=True)
    model = whisperx.load_model(
        model_size, device, compute_type=compute_type, language=language
    )
    print(f" done ({time.time() - t0:.1f}s)")

    # Step 2: Load audio
    t0 = time.time()
    print(f"    ⏳ Loading audio...", end="", flush=True)
    audio = whisperx.load_audio(audio_path)
    duration_sec = len(audio) / 16000  # whisperx loads at 16kHz
    print(f" done ({duration_sec:.0f}s of audio, loaded in {time.time() - t0:.1f}s)")

    # Step 3: Transcribe
    batch_size = 16 if device == "cuda" else 4
    t0 = time.time()
    print(f"    ⏳ Transcribing (batch_size={batch_size})...")
    result = model.transcribe(audio, batch_size=batch_size)
    segments = result.get("segments", [])
    elapsed = time.time() - t0
    speed = duration_sec / elapsed if elapsed > 0 else 0
    print(f"    ✅ Transcribed: {len(segments)} segments in {elapsed:.1f}s ({speed:.1f}x realtime)")

    # Step 2: Align for word-level timestamps
    hf_token = os.environ.get("HUGGINGFACE_TOKEN", "")
    word_level = []

    try:
        t0 = time.time()
        print(f"    ⏳ Loading alignment model...", end="", flush=True)
        align_model, align_metadata = whisperx.load_align_model(
            language_code=language, device=device,
            model_name=None,  # auto-select
        )
        print(f" done ({time.time() - t0:.1f}s)")

        t0 = time.time()
        print(f"    ⏳ Running word-level alignment...", end="", flush=True)
        aligned = whisperx.align(
            segments, align_model, align_metadata,
            audio, device,
            return_char_alignments=False,
        )
        print(f" done ({time.time() - t0:.1f}s)")

        # Extract word-level data
        for seg in aligned.get("segments", []):
            for word_info in seg.get("words", []):
                w = word_info.get("word", "").strip()
                if w:
                    word_level.append({
                        "word": w,
                        "start": float(round(word_info.get("start", 0.0), 3)),
                        "end": float(round(word_info.get("end", 0.0), 3)),
                    })
        print(f"    ✅ Word-level alignment: {len(word_level)} words")

    except Exception as e:
        print(f"    ⚠ Word-level alignment failed: {e}")
        print(f"    Falling back to segment-level timestamps")
        # Use segment boundaries as approximate word positions
        for seg in segments:
            text = seg.get("text", "").strip()
            if text:
                word_level.append({
                    "word": text,
                    "start": float(round(seg.get("start", 0.0), 3)),
                    "end": float(round(seg.get("end", 0.0), 3)),
                })

    # Cleanup GPU memory
    if device == "cuda":
        import gc
        del model
        gc.collect()
        torch.cuda.empty_cache()

    return word_level


def _get_media_duration(path: str | Path) -> float | None:
    """Return media duration in seconds using ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        return None
    try:
        return float(result.stdout.strip())
    except ValueError:
        return None


def _scene_weight(scene: dict) -> float:
    words = scene.get("narration", "").split()
    return float(max(1, len(words)))


def _weighted_scene_durations(scenes: list[dict], total_duration: float) -> list[float]:
    """Distribute total duration by narration length while keeping a small floor."""
    if not scenes:
        return []

    min_duration = min(2.0, total_duration / len(scenes))
    weights = [_scene_weight(s) for s in scenes]
    weight_sum = sum(weights) or float(len(scenes))
    remainder = max(0.0, total_duration - min_duration * len(scenes))
    durations = [
        min_duration + remainder * (weight / weight_sum)
        for weight in weights
    ]

    # Preserve the exact total after rounding drift.
    drift = total_duration - sum(durations)
    durations[-1] += drift
    return durations


def _timeline_needs_repair(aligned_scenes: list[dict], audio_duration: float | None) -> bool:
    if not aligned_scenes or not audio_duration or audio_duration <= 0:
        return False

    durations = [
        float(a.get("aligned_end", 0)) - float(a.get("aligned_start", 0))
        for a in aligned_scenes
    ]
    short_count = sum(1 for d in durations if d < 1.0)
    backwards = any(
        aligned_scenes[i].get("aligned_start", 0) < aligned_scenes[i - 1].get("aligned_start", 0) - 0.25
        for i in range(1, len(aligned_scenes))
    )
    final_end = float(aligned_scenes[-1].get("aligned_end", 0))
    total_mismatch = abs(final_end - audio_duration) > max(5.0, audio_duration * 0.02)

    return short_count > max(3, len(aligned_scenes) // 10) or backwards or total_mismatch


def _repair_timeline_from_voiceover(
    aligned_scenes: list[dict],
    scenes: list[dict],
    audio_duration: float,
) -> list[dict]:
    """Repair a broken alignment by fitting all scenes exactly to voiceover length."""
    durations = _weighted_scene_durations(scenes, audio_duration)
    repaired: list[dict] = []
    cursor = 0.0

    for i, scene in enumerate(scenes):
        base = dict(aligned_scenes[i]) if i < len(aligned_scenes) else {}
        if i == len(scenes) - 1:
            end = audio_duration
        else:
            end = cursor + durations[i]

        base.update({
            "scene_id": scene.get("id", i + 1),
            "original_start": float(scene.get("time_start_sec", 0.0) or 0.0),
            "original_end": float(scene.get("time_end_sec", 0.0) or 0.0),
            "aligned_start": float(round(cursor, 2)),
            "aligned_end": float(round(end, 2)),
            "aligned_duration": float(round(max(0.0, end - cursor), 2)),
            "alignment_repaired": True,
        })
        if "matched_text" not in base:
            narration = scene.get("narration", "")
            base["matched_text"] = narration[:50] + "..." if len(narration) > 50 else narration
        repaired.append(base)
        cursor = end

    return repaired


def _match_scene_to_transcript(
    narration: str,
    transcript_words: list[dict],
    search_start: float = 0.0,
    max_search_duration: float = 120.0,
) -> tuple[float, float, float]:
    """Find the best matching position for a scene's narration in the transcript.

    Uses the full narration text as an anchor and fuzzy-matches against
    sliding windows of the same word count in the transcript.
    Constrains the search to a maximum duration ahead to prevent false jumps.

    Returns (matched_start_time, confidence, matched_end_index).
    """
    narration_words = narration.split()
    if not narration_words:
        return search_start, 0.0, 0

    anchor = " ".join(narration_words)
    window_words = len(narration_words)

    # Filter transcript to words after search_start, with a hard limit to prevent jumping
    candidates = [
        (i, w) for i, w in enumerate(transcript_words)
        if search_start - 5.0 <= w["start"] <= search_start + max_search_duration
    ]

    if not candidates:
        return search_start, 0.0, 0

    best_score = 0.0
    best_idx = candidates[0][0]
    best_time = search_start

    # Slide a window across transcript
    for j in range(len(candidates)):
        window_end = min(j + window_words, len(candidates))
        window_text = " ".join(candidates[k][1]["word"] for k in range(j, window_end))

        score = fuzz.ratio(anchor, window_text) / 100.0
        if score > best_score:
            best_score = score
            best_idx = candidates[j][0]
            best_time = candidates[j][1]["start"]

    return best_time, best_score, best_idx


def align_scenes_to_transcript(
    scenes: list[dict],
    transcript_words: list[dict],
    audio_duration: float | None = None,
) -> list[dict]:
    """Align each scene's narration to the WhisperX transcript.

    Returns a list of AlignedScene dicts with corrected timestamps.
    """
    aligned = []
    search_start = 0.0

    pbar = tqdm(scenes, desc="    🎯 Matching scenes", unit="scene",
                bar_format="    {desc}: {bar:30} {n_fmt}/{total_fmt} [{elapsed}<{remaining}]")

    for i, scene in enumerate(pbar):
        narration = scene.get("narration", "")
        original_start = scene.get("time_start_sec", 0.0)
        original_end = scene.get("time_end_sec", 0.0)
        original_dur = original_end - original_start
        # If the script has no pre-computed timestamps (both 0), use a
        # sensible default so fallback durations aren't zero.
        if original_dur <= 0:
            original_dur = scene.get("duration", 8.0) or 8.0

        # Update progress bar with current scene info
        scene_id = scene.get("id", i + 1)
        pbar.set_postfix_str(f"scene {scene_id}", refresh=True)

        if not narration.strip():
            # No narration — use proportional position
            aligned_start = search_start
            aligned_end = search_start + original_dur
        else:
            matched_start, confidence, _ = _match_scene_to_transcript(
                narration, transcript_words, search_start, max_search_duration=120.0
            )

            if confidence >= 0.55:
                aligned_start = matched_start

                # For end time: try matching next scene's start, or estimate
                if i + 1 < len(scenes):
                    next_narr = scenes[i + 1].get("narration", "")
                    if next_narr.strip():
                        next_start, next_conf, _ = _match_scene_to_transcript(
                            next_narr, transcript_words, aligned_start + 2.0, max_search_duration=30.0
                        )
                        if next_conf >= 0.55 and next_start > aligned_start + 1.0:
                            aligned_end = next_start
                        else:
                            aligned_end = aligned_start + original_dur
                    else:
                        aligned_end = aligned_start + original_dur
                else:
                    # Last scene — end at transcript end or estimate
                    if transcript_words:
                        aligned_end = transcript_words[-1]["end"] + 1.0
                    else:
                        aligned_end = aligned_start + original_dur

                search_start = aligned_end
            else:
                # Poor match — use original duration as fallback
                aligned_start = search_start
                aligned_end = search_start + original_dur

                # Advance search_start past this scene
                search_start = aligned_end

        # Safety: ensure minimum duration of 2 seconds
        if aligned_end - aligned_start < 2.0:
            aligned_end = aligned_start + original_dur

        narr_preview = narration[:50] + "..." if len(narration) > 50 else narration
        aligned.append({
            "scene_id": scene.get("id", i + 1),
            "original_start": float(original_start),
            "original_end": float(original_end),
            "aligned_start": float(round(aligned_start, 2)),
            "aligned_end": float(round(aligned_end, 2)),
            "aligned_duration": float(round(aligned_end - aligned_start, 2)),
            "confidence": float(round(confidence if narration.strip() else 0.0, 3)),
            "matched_text": narr_preview,
        })

    if audio_duration is None and transcript_words:
        audio_duration = float(transcript_words[-1].get("end", 0.0) or 0.0) + 1.0

    if _timeline_needs_repair(aligned, audio_duration):
        print("    Repairing alignment timeline to match voiceover duration...")
        aligned = _repair_timeline_from_voiceover(aligned, scenes, float(audio_duration))

    return aligned


def _write_alignment_report(aligned_scenes: list[dict], output_path: Path) -> None:
    """Write a human-readable alignment report."""
    lines = [
        "# Voiceover Alignment Report",
        "",
        "Review the timestamp mapping below. If any scene looks misaligned,",
        "you can manually edit this file and the pipeline will use your corrections.",
        "",
        f"{'Scene':>5}  {'Script':>15}  {'Voiceover':>15}  {'Δ':>8}  {'Conf':>5}  Text",
        "─" * 85,
    ]

    for a in aligned_scenes:
        sid = a["scene_id"]
        orig = f"{a['original_start']:.1f}–{a['original_end']:.1f}s"
        aligned = f"{a['aligned_start']:.1f}–{a['aligned_end']:.1f}s"
        delta = a["aligned_start"] - a["original_start"]
        delta_str = f"{delta:+.1f}s"
        conf = f"{a['confidence']:.2f}"
        text = a.get("matched_text", "")[:40]
        lines.append(f"{sid:>5}  {orig:>15}  {aligned:>15}  {delta_str:>8}  {conf:>5}  {text}")

    total_orig = aligned_scenes[-1]["original_end"] if aligned_scenes else 0
    total_aligned = aligned_scenes[-1]["aligned_end"] if aligned_scenes else 0
    lines.append("")
    lines.append(f"Script duration:    {total_orig:.1f}s ({total_orig/60:.1f} min)")
    lines.append(f"Voiceover duration: {total_aligned:.1f}s ({total_aligned/60:.1f} min)")
    lines.append(f"Difference:         {total_aligned - total_orig:+.1f}s")

    output_path.write_text("\n".join(lines), encoding="utf-8")


def whisper_align_node(state: dict) -> dict:
    """LangGraph node: transcribe voiceover and align to script scenes."""
    voiceover_path = state.get("voiceover_path", "")
    if not voiceover_path or not Path(voiceover_path).exists():
        return {
            "errors": state.get("errors", []) + [
                f"Voiceover not found: {voiceover_path}"
            ]
        }

    project_dir = Path(state.get("project_dir", "."))
    scenes = state.get("scenes", [])
    language = state.get("meta", {}).get("language", "hi").lower()
    
    # Map common full language names to 2-letter ISO codes required by WhisperX
    language_map = {
        "hindi": "hi",
        "english": "en",
        "spanish": "es",
        "french": "fr",
        "german": "de",
        "japanese": "ja",
        "chinese": "zh",
        "russian": "ru"
    }
    language_code = language_map.get(language, language)

    pipeline_start = time.time()
    print("  ┌─────────────────────────────────────────────────┐")
    print("  │  🎙  Voiceover Alignment Pipeline               │")
    print("  └─────────────────────────────────────────────────┘")
    whisper_model = state.get("whisper_model", "large-v2")

    print(f"    Audio    : {voiceover_path}")
    print(f"    Language : {language}")
    if language == "hi" or language == "hindi":
        print(f"    Provider : Sarvam AI")
    else:
        print(f"    Provider : WhisperX ({whisper_model})")
    print(f"    Scenes   : {len(scenes)}")
    print()

    # Phase 1: Transcribe
    print("  ── Phase 1/3: Transcription ──────────────────────")
    transcript_path = project_dir / "transcript.json"
    
    if transcript_path.exists():
        print(f"    ✅ Found existing transcript: {transcript_path}")
        with open(transcript_path, "r", encoding="utf-8") as f:
            transcript_words = json.load(f)
        print(f"    ✅ Loaded {len(transcript_words)} words from cache")
    else:
        transcript_words = []
        
        # Use Sarvam for Hindi if API key is present
        if language in ["hi", "hindi", "hi-in"]:
            # Sarvam prefers hi-IN
            sarvam_lang = "hi-IN"
            transcript_words = _transcribe_sarvam(voiceover_path, language=sarvam_lang)
        
        # Fallback to WhisperX if Sarvam failed or was skipped
        if not transcript_words:
            transcript_words = _transcribe_whisperx(
                voiceover_path, language=language_code, model_size=whisper_model
            )
            
        # Save raw transcript
        if transcript_words:
            transcript_path.write_text(
                json.dumps(transcript_words, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            print(f"    ✅ Transcript saved: {transcript_path}")
        else:
            print("    ❌ Failed to generate transcript.")
            return {"errors": state.get("errors", []) + ["Transcription failed"]}

    print()

    # Phase 2: Align scenes
    print("  ── Phase 2/3: Scene Matching ─────────────────────")
    audio_duration = _get_media_duration(voiceover_path)
    aligned_scenes = align_scenes_to_transcript(
        scenes, transcript_words, audio_duration=audio_duration
    )
    print()

    # Phase 3: Write alignment report
    print("  ── Phase 3/3: Report ─────────────────────────────")
    report_path = project_dir / "alignment.txt"
    _write_alignment_report(aligned_scenes, report_path)
    print(f"    ✅ Alignment report: {report_path}")

    # Summary
    elapsed_total = time.time() - pipeline_start
    if aligned_scenes:
        total = aligned_scenes[-1]["aligned_end"]
        avg_conf = sum(a["confidence"] for a in aligned_scenes) / len(aligned_scenes)
        low_conf = sum(1 for a in aligned_scenes if a["confidence"] < 0.5 and a["confidence"] > 0)
        print()
        print("  ┌─────────────────────────────────────────────────┐")
        print(f"  │  ✅ Pipeline Complete ({elapsed_total:.0f}s total)")
        print(f"  │  Voiceover : {total:.1f}s ({total/60:.1f} min)")
        print(f"  │  Avg conf  : {avg_conf:.2f}")
        if low_conf:
            print(f"  │  ⚠ Low-confidence scenes: {low_conf}/{len(aligned_scenes)}")
        print("  └─────────────────────────────────────────────────┘")

    return {
        "whisper_transcript": transcript_words,
        "aligned_scenes": aligned_scenes,
        "current_node": "whisper_align",
    }
