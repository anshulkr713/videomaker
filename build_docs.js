// Generates Documentation.docx for the parallax video pipeline.
// Run:  node build_docs.js   (set NODE_PATH if docx is installed globally)
const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  Header, Footer, AlignmentType, PageOrientation, LevelFormat,
  HeadingLevel, BorderStyle, WidthType, ShadingType, PageNumber, PageBreak,
} = require('docx');

const FONT = "Arial";
const MONO = "Consolas";

// helpers --------------------------------------------------------------------

const p = (text, opts = {}) =>
  new Paragraph({ children: [new TextRun({ text, font: FONT, ...opts })], ...opts.paraOpts });

const h1 = (text) =>
  new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun({ text, font: FONT, bold: true })] });

const h2 = (text) =>
  new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun({ text, font: FONT, bold: true })] });

const h3 = (text) =>
  new Paragraph({ heading: HeadingLevel.HEADING_3, children: [new TextRun({ text, font: FONT, bold: true })] });

const bullet = (text) =>
  new Paragraph({
    numbering: { reference: "bullets", level: 0 },
    children: [new TextRun({ text, font: FONT })],
  });

const code = (text) => {
  const lines = text.split('\n');
  return lines.map((line, i) => new Paragraph({
    children: [new TextRun({ text: line || ' ', font: MONO, size: 20 })],
    shading: { type: ShadingType.CLEAR, color: "auto", fill: "F2F2F2" },
    spacing: { before: i === 0 ? 120 : 0, after: i === lines.length - 1 ? 120 : 0, line: 240 },
  }));
};

const cell = (text, opts = {}) => new TableCell({
  borders: {
    top:    { style: BorderStyle.SINGLE, size: 4, color: "AAAAAA" },
    bottom: { style: BorderStyle.SINGLE, size: 4, color: "AAAAAA" },
    left:   { style: BorderStyle.SINGLE, size: 4, color: "AAAAAA" },
    right:  { style: BorderStyle.SINGLE, size: 4, color: "AAAAAA" },
  },
  width: { size: opts.width, type: WidthType.DXA },
  shading: opts.header
    ? { type: ShadingType.CLEAR, color: "auto", fill: "D9E2F3" }
    : undefined,
  margins: { top: 80, bottom: 80, left: 120, right: 120 },
  children: [new Paragraph({
    children: [new TextRun({ text, font: opts.mono ? MONO : FONT, bold: !!opts.header, size: 22 })]
  })],
});

const makeTable = (headers, rows, columnWidths, monoCols = []) => {
  const totalWidth = columnWidths.reduce((a, b) => a + b, 0);
  return new Table({
    width: { size: totalWidth, type: WidthType.DXA },
    columnWidths,
    rows: [
      new TableRow({
        children: headers.map((h, i) => cell(h, { width: columnWidths[i], header: true })),
        tableHeader: true,
      }),
      ...rows.map(r => new TableRow({
        children: r.map((c, i) => cell(c, {
          width: columnWidths[i],
          mono: monoCols.includes(i),
        })),
      })),
    ],
  });
};

const spacer = () => new Paragraph({ children: [new TextRun({ text: "", font: FONT })] });

// content --------------------------------------------------------------------

const content = [
  // ---------- Title ----------
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "Cinematic AI Parallax Video Pipeline", font: FONT, bold: true, size: 44 })],
    spacing: { before: 240, after: 120 },
  }),
  new Paragraph({
    alignment: AlignmentType.CENTER,
    children: [new TextRun({ text: "Usage and Configuration Guide", font: FONT, italics: true, size: 28, color: "555555" })],
    spacing: { after: 480 },
  }),

  // ---------- 1. What this tool does ----------
  h1("1. What this tool does"),
  p("This tool turns AI-generated still images into ready-to-edit cinematic B-roll clips. " +
    "For each input image it produces a short MP4 with a 2.5D parallax camera move, a color grade, " +
    "optional text overlays, sound effects, and light-leak/dust overlays."),
  spacer(),
  p("Designed for creators who:"),
  bullet("Generate their own AI images at the target aspect ratio."),
  bullet("Record their own voiceover and do final cuts in DaVinci Resolve / Premiere."),
  bullet("Want a consistent, cinematic look across long edits without manual After Effects work."),
  bullet("Are on a free / near-free budget — no paid AI services involved."),
  spacer(),
  p("It does NOT generate audio (music or voice), and it does NOT do narrative cutting. " +
    "It is a B-roll factory, not an editor."),

  // ---------- 2. The minimum command, broken down ----------
  h1("2. The example command, decoded"),
  ...code("python pipeline.py --project first --look rajput --aspect 16:9 --draft"),
  p("Each piece explained:"),
  spacer(),
  makeTable(
    ["Token", "Meaning"],
    [
      ["python pipeline.py", "Runs the main script. All work — parallax, grade, text/sfx/overlays — is orchestrated here."],
      ["--project first", "Looks for images at  input/first/images/  and writes output to  output/first/ ."],
      ["--look rajput", "The color-grade preset applied to every clip. Choices: raw, rajput, divine, cinematic, mythic."],
      ["--aspect 16:9", "Render aspect ratio. 16:9 = horizontal (YouTube). 9:16 = vertical (Reels / Shorts)."],
      ["--draft", "Quick CPU preview mode. Half resolution, 24 fps, smallest depth model. Use for fast iteration before committing to a full render."],
    ],
    [2200, 7160],
  ),

  // ---------- 3. Full CLI reference ----------
  h1("3. All CLI options"),
  p("Run python pipeline.py --help to see this list at any time. The full table:"),
  spacer(),
  makeTable(
    ["Flag", "Default", "What it does"],
    [
      ["--project",      "(required)", "Folder name under input/ containing your images. The same name becomes the output subfolder."],
      ["--look",         "rajput",     "Color grade preset. See the Looks section below for what each one does."],
      ["--aspect",       "16:9",       "16:9 (1920x1080 horizontal) or 9:16 (1080x1920 vertical)."],
      ["--clip-len",     "8.0",        "Seconds per clip. Each input image becomes one clip of this length."],
      ["--fps",          "30",         "Frames per second. 24 feels filmic, 30 feels modern, 60 feels smooth."],
      ["--depth-model",  "base",       "DepthAnythingV2 model size: small (fast/weak), base (CPU sweet spot), large (best, GPU only)."],
      ["--scale",        "1.0",        "Multiplier on render dimensions. 0.5 = half resolution, 4x faster. 1.0 = full target res."],
      ["--draft",        "(off)",      "Shortcut for --scale 0.5 --fps 24 --depth-model small. Fast iteration on CPU."],
    ],
    [2400, 1400, 5560],
    [0, 1],
  ),
  spacer(),
  p("Example commands for common scenarios:"),
  ...code(
    "# Quick CPU preview to test a new look or new images:\n" +
    "python pipeline.py --project rana_pratap --look rajput --aspect 16:9 --draft\n\n" +
    "# Final render on the same project (full resolution, base depth model):\n" +
    "python pipeline.py --project rana_pratap --look rajput --aspect 16:9\n\n" +
    "# Vertical Reels/Shorts version, divine look:\n" +
    "python pipeline.py --project ramayan --look divine --aspect 9:16\n\n" +
    "# GPU laptop, max quality depth:\n" +
    "python pipeline.py --project rana_pratap --look rajput --aspect 16:9 --depth-model large\n\n" +
    "# Longer 12-second clips at 24 fps for filmic feel:\n" +
    "python pipeline.py --project rana_pratap --look mythic --aspect 16:9 --clip-len 12 --fps 24"
  ),

  // ---------- 4. Looks ----------
  h1("4. Looks (color grades)"),
  p("A 'look' is a single ffmpeg filter chain applied after the parallax render. It bakes in the color grade, " +
    "grain, and vignette in one pass. Pick the look that matches the mood of your story."),
  spacer(),
  makeTable(
    ["Look", "Feel", "When to use"],
    [
      ["raw",       "No grading. Just scale + pad.",                         "When you want full control and will grade in DaVinci yourself."],
      ["rajput",    "Warm sepia tint, light grain, soft vignette.",         "Hindi history / Rajput / Maratha warriors. Battlefield drama."],
      ["divine",    "Golden bloom, soft contrast, gentle haze.",            "Ramayan, devotional, temple, divine moments."],
      ["cinematic", "Teal-orange color contrast, cinematic vignette.",       "Modern / hybrid documentary tone. Versatile."],
      ["mythic",    "Black & white with warm gold highlights.",             "Mahabharata, mythic war, somber moments. Use sparingly."],
    ],
    [1500, 4200, 3660],
  ),
  spacer(),
  p("Important: the looks assume your AI-generated images are ALREADY cinematically graded (most are). " +
    "If your output looks too dark, switch to --look raw, then grade in DaVinci. To tune any look, " +
    "edit its filter string in config.py under the LOOKS dict."),
  spacer(),
  p("To add a new look, append a new entry to LOOKS in config.py with a 'description' and an ffmpeg 'filter' string. " +
    "Example: a cool blue moonlit look could be:"),
  ...code(
    '"moonlit": {\n' +
    '    "description": "Cool blue moonlight, low contrast",\n' +
    '    "filter": (\n' +
    '        "eq=contrast=1.0:saturation=0.7:gamma=1.0,"\n' +
    '        "colorbalance=rs=-0.10:gs=0.0:bs=0.15:rh=-0.05:gh=0.0:bh=0.10,"\n' +
    '        "vignette=PI/5,"\n' +
    '        "noise=alls=8:allf=t"\n' +
    '    ),\n' +
    '},'
  ),

  // ---------- 5. Aspect ratios ----------
  h1("5. Aspect ratios"),
  makeTable(
    ["Aspect", "Render size", "Use for"],
    [
      ["16:9", "1920 × 1080 (or scaled)", "YouTube long-form, landscape video, TV-style edits."],
      ["9:16", "1080 × 1920 (or scaled)", "YouTube Shorts, Instagram Reels, vertical-first platforms."],
    ],
    [1500, 3500, 4360],
  ),
  spacer(),
  p("Generate your AI images at the target aspect for best framing. Off-aspect images get center-fitted with black bars. " +
    "If you generated 16:9 images and pass --aspect 9:16, you'll see vertical letterboxing — that's correct behavior, not a bug."),

  // ---------- 6. Depth model ----------
  h1("6. Depth model (--depth-model)"),
  p("Behind the scenes the pipeline uses DepthAnythingV2 to estimate a depth map for each image. " +
    "DepthFlow uses that depth map to warp pixels in 2.5D as the camera moves, creating the parallax effect. " +
    "The model size directly controls how sharp the foreground/background separation looks."),
  spacer(),
  makeTable(
    ["Model", "Quality", "Speed", "When to use"],
    [
      ["small", "Weak. Foreground sometimes bleeds into background.", "Fastest",   "Draft mode only. Quick previews."],
      ["base",  "Good. Sharp depth on most cinematic compositions.",  "Medium",    "Default. Sweet spot on a CPU laptop."],
      ["large", "Best. Crisp depth, even on subtle subjects.",        "Slowest",   "GPU laptop only. Final renders for hero shots."],
    ],
    [1200, 3500, 1500, 3160],
  ),
  spacer(),
  p("Rule of thumb: --draft auto-selects 'small'. For everything else, leave it at 'base' on CPU and switch to 'large' when you move to the GPU laptop."),

  // ---------- 7. Shot recipes ----------
  h1("7. Shot recipes (camera moves)"),
  p("Clips are NOT randomized. They cycle deterministically through an ordered list of 'shot recipes' so a 15–20 minute cut feels uniform — like one director made it. The default cycle:"),
  spacer(),
  ...code(
    "Image 1  ->  slow_push   (gentle dolly forward)\n" +
    "Image 2  ->  slow_pull   (gentle dolly backward)\n" +
    "Image 3  ->  drift       (subtle orbital arc)\n" +
    "Image 4  ->  slow_push\n" +
    "Image 5  ->  slow_pull\n" +
    "Image 6  ->  drift\n" +
    "Image 7  ->  vertigo     (true perspective zoom — every 7th clip)\n" +
    "Image 8  ->  slow_push\n" +
    "..."
  ),
  spacer(),
  makeTable(
    ["Recipe", "Move", "Notes"],
    [
      ["slow_push",  "Camera dollies forward into the scene.",        "Builds tension. Reveals depth gradually."],
      ["slow_pull",  "Camera dollies backward, pulling out.",          "Reveals scale. Often used for big landscapes."],
      ["drift",      "Subtle horizontal arc around a focal point.",    "Adds life without being distracting. Good for portraits."],
      ["vertigo",    "True perspective zoom (Hitchcock-style).",       "Punchy, used sparingly (every 7th clip)."],
    ],
    [1400, 3500, 4460],
  ),
  spacer(),
  p("To tune intensity, focal depth, or pacing, edit SHOT_RECIPES and VERTIGO_EVERY in config.py. " +
    "Each recipe is a list of arguments passed directly to the DepthFlow CLI. Push --intensity higher (max 4.0) for stronger parallax, " +
    "or change --depth (0 to 1) to lock the focal point on near or far subjects."),

  // ---------- 8. Draft mode ----------
  h1("8. Draft mode (--draft)"),
  p("--draft is a one-flag shortcut for fast iteration. It forces:"),
  bullet("--scale 0.5 (half-resolution render — about 4× faster)"),
  bullet("--fps 24 (fewer frames to render)"),
  bullet("--depth-model small (fastest depth estimator)"),
  spacer(),
  p("Use draft mode every time you change something — a new look, new images, new shot recipes — to quickly see the result. " +
    "Once happy, drop --draft and re-run for the final at full resolution and quality."),

  // ---------- 9. Output ----------
  h1("9. Output structure"),
  p("After a successful run, you get:"),
  spacer(),
  ...code(
    "output/<project>/\n" +
    "├── clips/\n" +
    "│   ├── 001_<imagename>.mp4   # final clip with parallax + grade + (text/sfx/overlay)\n" +
    "│   ├── 002_<imagename>.mp4\n" +
    "│   └── ...\n" +
    "├── preview_reel.mp4          # all clips back-to-back for quick review\n" +
    "└── timeline.fcpxml           # drag into DaVinci Resolve to auto-build a sequence"
  ),
  spacer(),
  p("Workflow:"),
  bullet("preview_reel.mp4 is for reviewing the look only — never use it as a final asset."),
  bullet("Drag timeline.fcpxml into DaVinci Resolve. It auto-builds a sequence with all your clips placed end-to-end."),
  bullet("Or drag individual clips from clips/ into your editor of choice."),
  bullet("Add your voice, music, and final cuts in DaVinci. The pipeline only generates the visual B-roll layer."),

  // ---------- 10. Manifest (text / sfx / overlays) ----------
  h1("10. Adding text, SFX, and overlays (manifest.yaml)"),
  p("For text overlays (titles, location names, dates), sound effects (sword clashes, lightning, war drums), or video overlays " +
    "(light leaks, dust, lens flares), drop a manifest.yaml file inside your project folder:"),
  spacer(),
  ...code(
    "input/<project>/manifest.yaml      <- optional, you only create it if you need extras"
  ),
  spacer(),
  p("Reference template lives at  input/_manifest.example.yaml . Copy it next to your images and edit. The full schema:"),
  spacer(),
  ...code(
    "defaults:                       # applied to every clip unless overridden\n" +
    "  text:\n" +
    "    font: NotoSansDevanagari-Bold\n" +
    "    size: 72\n" +
    "    color: \"#F5DEB3\"\n" +
    "    border_color: \"#000000\"\n" +
    "    border_width: 2\n" +
    "    position: bottom-center\n" +
    "  overlay: dust\n" +
    "  overlay_opacity: 0.25\n" +
    "  overlay_blend: screen\n" +
    "\n" +
    "clips:\n" +
    "  01_haldighati:                # matches image filename stem (without .png)\n" +
    "    text:\n" +
    "      - text: \"हल्दीघाटी, १५७६\"\n" +
    "        start: 1.0\n" +
    "        end: 5.0\n" +
    "        position: bottom-left\n" +
    "        size: 80\n" +
    "        color: \"#F5DEB3\"\n" +
    "    sfx:\n" +
    "      - name: horse_charge      # plays assets/sfx/horse_charge.wav\n" +
    "        at: 0.0                 # seconds into the clip\n" +
    "        volume: 0.6\n" +
    "      - name: sword_clash\n" +
    "        at: 3.2\n" +
    "        volume: 0.9\n" +
    "    overlay: dust               # overrides the default overlay\n" +
    "    overlay_opacity: 0.35"
  ),
  spacer(),
  h2("10.1 Text fields"),
  makeTable(
    ["Field", "Required", "Notes"],
    [
      ["text",         "yes", "The string to render. Devanagari + ASCII both work."],
      ["start",        "yes", "Seconds into the clip when the text appears."],
      ["end",          "yes", "Seconds into the clip when the text disappears."],
      ["position",     "no",  "top-left | top-center | top-right | center | bottom-left | bottom-center | bottom-right."],
      ["font",         "no",  "Filename stem in assets/fonts/ (e.g. NotoSansDevanagari-Bold). If only one font exists there, it's used by default."],
      ["size",         "no",  "Font size in points. Default 64."],
      ["color",        "no",  "Hex color (#RRGGBB) or name. Default white."],
      ["opacity",      "no",  "0.0 (invisible) to 1.0 (fully opaque). Default 1.0."],
      ["border_color", "no",  "Outline color. Default black."],
      ["border_width", "no",  "Outline thickness in pixels. Default 2."],
    ],
    [1700, 1100, 6560],
    [0],
  ),

  spacer(),
  h2("10.2 SFX fields"),
  makeTable(
    ["Field", "Required", "Notes"],
    [
      ["name",   "yes", "Filename stem in assets/sfx/ (e.g. sword_clash for assets/sfx/sword_clash.wav)."],
      ["at",     "yes", "Seconds into the clip when the SFX fires."],
      ["volume", "no",  "Multiplier on volume. 1.0 = original, 0.5 = half, 1.5 = boosted. Default 1.0."],
    ],
    [1500, 1200, 6660],
    [0],
  ),

  spacer(),
  h2("10.3 Overlay fields"),
  p("Overlays are short looping videos (light leaks, dust particles, lens flares) blended on top of the clip with screen mode."),
  makeTable(
    ["Field", "Notes"],
    [
      ["overlay",         "Filename stem in assets/overlays/ (e.g. dust for assets/overlays/dust.mp4)."],
      ["overlay_opacity", "0.0 (invisible) to 1.0 (full strength). 0.25–0.4 looks natural."],
      ["overlay_blend",   "Blend mode: screen (default, brightens), add (similar but stronger), overlay, lighten, softlight."],
    ],
    [2400, 6960],
    [0],
  ),
  spacer(),
  p("Both overlay and overlay_opacity can be set under defaults: to apply globally, then per clip to override."),

  // ---------- 11. Asset folders ----------
  h1("11. Asset folders"),
  p("Drop reusable assets here so manifests can reference them by stem. Folders are only required if your manifest references them."),
  spacer(),
  makeTable(
    ["Folder", "What goes here", "Where to find free assets"],
    [
      ["assets/fonts/",    "TTF or OTF font files. NotoSansDevanagari-Bold.ttf is recommended for Hindi.", "fonts.google.com (Noto Sans Devanagari)."],
      ["assets/sfx/",      "WAV / MP3 / OGG / FLAC / M4A audio clips. Sword clashes, lightning, war drums, crowd shouts.", "freesound.org (Creative Commons), zapsplat.com."],
      ["assets/overlays/", "MP4 / MOV / WEBM short looping videos. Light leaks, film dust, lens flares.", "Search 'free 4k film dust mp4', 'free light leak overlay'."],
    ],
    [2400, 4200, 2760],
    [0],
  ),

  // ---------- 12. Configuration tuning ----------
  h1("12. Tuning the pipeline (config.py)"),
  p("config.py exposes the main knobs. Edit and re-run — no need to touch other files for most tweaks."),
  spacer(),
  makeTable(
    ["Setting", "What it controls"],
    [
      ["ASPECTS",            "Width and height for each aspect ratio. Bump to 4K by setting 16:9 to 3840×2160 (slow on CPU)."],
      ["DEFAULT_CLIP_LEN",   "Default seconds per clip when --clip-len is not passed."],
      ["DEFAULT_FPS",        "Default frames per second when --fps is not passed."],
      ["DEFAULT_DEPTH_MODEL","Default depth model when --depth-model is not passed."],
      ["SHOT_RECIPES",       "Ordered list of camera-move recipes. Edit args to change intensity, focal depth, smoothness, direction. Add or remove recipes here."],
      ["VERTIGO_RECIPE",     "The 'punchy' shot inserted every Nth clip. Set to None to disable entirely."],
      ["VERTIGO_EVERY",      "How often the vertigo shot fires (default 7)."],
      ["LOOKS",              "Color grade presets. Each is an ffmpeg filter string. Edit to tune contrast/saturation/grain or add new looks."],
    ],
    [2400, 6960],
    [0],
  ),

  // ---------- 13. Performance ----------
  h1("13. Performance expectations"),
  makeTable(
    ["Setup", "Per clip (8s @ 1080p)", "Notes"],
    [
      ["CPU laptop, --draft",   "~15–30 sec",   "Use this for iteration. Half-res, small depth model."],
      ["CPU laptop, full",       "~1–2 min",     "Acceptable for final on small projects. Base depth model."],
      ["GPU laptop (4 GB), full","~10–25 sec",   "Use --depth-model large for hero shots. Watch VRAM."],
    ],
    [3000, 2400, 3960],
  ),
  spacer(),
  p("Tips:"),
  bullet("Smoke-test with 1–2 images before scaling to a full project."),
  bullet("Resize source images to ≤ 2048 px wide if VRAM is tight."),
  bullet("First run downloads the depth model (~100 MB). Needs internet once."),

  // ---------- 14. Troubleshooting ----------
  h1("14. Troubleshooting"),
  makeTable(
    ["Symptom", "Fix"],
    [
      ["depthflow not found",                                    "Re-activate venv first, then  pip install depthflow ."],
      ["AttributeError: SimpleTorch has no attribute 'CUDA124'", "Install PyTorch manually before first DepthFlow run. CPU:  pip install torch torchvision . GPU:  pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121 ."],
      ["UnicodeEncodeError on │ in DepthFlow logs",              "PowerShell: $env:PYTHONIOENCODING = 'utf-8' . Or  chcp 65001 . The pipeline already sets this for subprocesses."],
      ["Output looks like a flat 2D zoom, no depth",             "You probably ran with --draft (uses small depth model). Try without --draft, or set --depth-model base/large."],
      ["Output is too dark / muddy",                             "Your AI image is already graded. Switch to --look raw and grade in DaVinci, or edit the look filter in config.py to lighten gamma."],
      ["ffmpeg not found",                                       "Install from gyan.dev/ffmpeg/builds, add bin/ to PATH, restart PowerShell."],
      ["DepthFlow CLI flag rejected",                            "Flags vary by DepthFlow version. Run  depthflow main --help  and adjust SHOT_RECIPES in config.py."],
      ["manifest.yaml: pyyaml not installed",                    "pip install pyyaml ."],
      ["font/sfx/overlay 'X' not found",                         "Drop the file into the correct assets/ subfolder. Reference by filename stem (no extension) in the manifest."],
      ["preview_reel.mp4 has audio drops or stutters",           "Some clips have sfx, some don't. The pipeline pads silent audio for consistency, but if it still glitches, re-encode the reel manually with -c:v libx264 -c:a aac instead of -c copy."],
    ],
    [2800, 6560],
  ),

  // ---------- 15. What this does NOT do ----------
  h1("15. What this tool does NOT do"),
  bullet("Generate AI voice or AI music (paid APIs, out of scope)."),
  bullet("Generate AI sound effects (use free libraries — see freesound.org)."),
  bullet("After-Effects-style 2D animation (the whole point is to avoid this manual work)."),
  bullet("Lip-sync or talking-head video."),
  bullet("Cut clips to your voiceover automatically — you do narrative cuts in DaVinci."),

  // ---------- 16. Credits ----------
  h1("16. Credits"),
  p("Built on top of:"),
  bullet("DepthFlow (open-source 2.5D parallax engine) — github.com/BrokenSource/DepthFlow"),
  bullet("DepthAnythingV2 (depth estimation) — github.com/DepthAnything/Depth-Anything-V2"),
  bullet("ffmpeg (color grading, mixing, encoding) — ffmpeg.org"),
  bullet("Reference style: Shivanshu Agrawal (YouTube) — Hindi history / mythology B-roll style."),
];

// document --------------------------------------------------------------------

const doc = new Document({
  styles: {
    default: { document: { run: { font: FONT, size: 22 } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 32, bold: true, font: FONT, color: "1F3864" },
        paragraph: { spacing: { before: 360, after: 180 }, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 26, bold: true, font: FONT, color: "2E75B6" },
        paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 1 } },
      { id: "Heading3", name: "Heading 3", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { size: 24, bold: true, font: FONT },
        paragraph: { spacing: { before: 180, after: 100 }, outlineLevel: 2 } },
    ],
  },
  numbering: {
    config: [{
      reference: "bullets",
      levels: [{
        level: 0,
        format: LevelFormat.BULLET,
        text: "•",
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 720, hanging: 360 } } },
      }],
    }],
  },
  sections: [{
    properties: {
      page: {
        size: { width: 12240, height: 15840 }, // US Letter
        margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
      },
    },
    headers: {
      default: new Header({
        children: [new Paragraph({
          alignment: AlignmentType.RIGHT,
          children: [new TextRun({ text: "Cinematic AI Parallax Pipeline", font: FONT, size: 18, color: "888888" })],
        })],
      }),
    },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [
            new TextRun({ text: "Page ", font: FONT, size: 18, color: "888888" }),
            new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 18, color: "888888" }),
          ],
        })],
      }),
    },
    children: content,
  }],
});

Packer.toBuffer(doc).then(buffer => {
  fs.writeFileSync("Documentation.docx", buffer);
  console.log("Documentation.docx written (" + buffer.length + " bytes)");
});
