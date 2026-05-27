"""Claim-mode renamer for the ChatGPT-image workflow.

How it works:
    1. Pick a project from the dropdown (any folder under output/ with a
       prompt_guide.csv produced by tools/build_prompt_csv.py or the
       agents/nodes/prompt_generator.py node).
    2. Click a row + Space/Enter to add it to the arm queue. The queue is
       FIFO — each file that lands claims the FRONT entry. You can queue
       as many scenes as you like (e.g. one per character across multiple
       ChatGPT tabs); the right pane always shows the next-to-be-claimed.
    3. Click "Open <Character>'s session" in the right pane to launch the
       ChatGPT thread you keep for that character (configurable per
       project via character_sessions.json). Paste the prompt (Ctrl+C
       copies it), generate, right-click → Save image as… — default
       filename is fine (ChatGPT Image *.png).
    4. The watcher sees the new file in your Downloads folder, waits until
       its size stabilises, then moves+renames it to:
           <project_input_dir>/<scene_filename>
       The CSV row is marked done; its chat_session column is back-filled
       with the character's session URL.
    5. The cursor auto-advances to the next pending scene only when the
       queue empties (so multi-arm runs don't surprise-advance mid-stream).

Hotkeys:
    Space        toggle the selected row in the arm queue
    Enter        same as Space
    Ctrl+C       copy the front scene's prompt to clipboard
    Ctrl+Z       undo the last rename (file goes back, row un-marks,
                 scene returns to front of queue)
    Esc          clear the entire arm queue
    F5           re-read CSV + character_sessions.json from disk

Right-click on a row for more actions:
    - Assign file from disk…   (pick any image, bypass the watcher)
    - Assign unclaimed → …     (assign a file from _unclaimed/)
    - Open <char>'s session ↗
    - Edit session URL for <char>…
    - Show in Explorer

Per-project config:
    output/<project>/.claim_renamer.json
        {
          "input_dir":    "<absolute path>",
          "watch_folder": "<absolute path>",
          "view_mode":    "scene" | "character"
        }
    output/<project>/character_sessions.json
        { "<character name>": "<https://chatgpt.com/c/...>" }

App-level state (last project, window geometry):
    tools/.claim_renamer_state.json
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, QObject, QPoint, QStandardPaths,
    QTimer, Qt, Signal, QMimeData, QUrl
)
from PySide6.QtGui import (
    QAction, QColor, QFont, QGuiApplication, QKeySequence, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QHeaderView,
    QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton,
    QSplitter, QStatusBar, QStyle, QSystemTrayIcon, QTableView, QTextEdit,
    QVBoxLayout, QWidget,
)

# ───────────────────────────────────────────────────────── paths / constants

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"
INPUT_DIR = ROOT / "input"
APP_STATE_PATH = Path(__file__).resolve().parent / ".claim_renamer_state.json"

CSV_NAME = "prompt_guide.csv"
SIDECAR_NAME = ".claim_renamer.json"
CHARACTER_SESSIONS_NAME = "character_sessions.json"
UNCLAIMED_SUBDIR = "_unclaimed"
ARCHIVE_SUBDIR = ".archive"

WATCH_GLOBS = ["ChatGPT Image*.png", "ChatGPT Image*.jpg", "image*.png", "image*.jpg"]

WATCH_POLL_MS = 400
STABLE_POLLS_REQUIRED = 3

CSV_COLUMNS = [
    "scene_id",
    "filename",
    "characters",
    "prompt",
    "shot",
    "look",
    "duration",
    "done",
    "chat_session",
    "notes",
]

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.webp);;All files (*)"

# ───────────────────────────────────────────────────────── data layer


@dataclass
class Scene:
    scene_id: int
    filename: str
    characters: str
    prompt: str
    shot: str
    look: str
    duration: str
    done: str
    chat_session: str
    notes: str

    @property
    def is_done(self) -> bool:
        return bool(self.done.strip())

    def to_csv_row(self) -> dict:
        return {
            "scene_id": self.scene_id,
            "filename": self.filename,
            "characters": self.characters,
            "prompt": self.prompt,
            "shot": self.shot,
            "look": self.look,
            "duration": self.duration,
            "done": self.done,
            "chat_session": self.chat_session,
            "notes": self.notes,
        }


def load_csv(csv_path: Path) -> list[Scene]:
    scenes: list[Scene] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                sid = int((row.get("scene_id") or "").strip())
            except ValueError:
                continue
            scenes.append(Scene(
                scene_id=sid,
                filename=(row.get("filename") or "").strip(),
                characters=(row.get("characters") or "").strip(),
                prompt=(row.get("prompt") or "").strip(),
                shot=(row.get("shot") or "").strip(),
                look=(row.get("look") or "").strip(),
                duration=(row.get("duration") or "").strip(),
                done=(row.get("done") or "").strip(),
                chat_session=(row.get("chat_session") or "").strip(),
                notes=(row.get("notes") or "").strip(),
            ))
    return scenes


def save_csv(csv_path: Path, scenes: list[Scene]) -> None:
    """Atomic write: dump to .tmp, then os.replace."""
    tmp = csv_path.with_suffix(csv_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for s in scenes:
            writer.writerow(s.to_csv_row())
    os.replace(tmp, csv_path)


# ───────────────────────────────────────────────────────── project config


@dataclass
class ProjectConfig:
    input_dir: Path
    watch_folder: Path
    view_mode: str = "scene"  # "scene" or "character"


def default_watch_folder() -> Path:
    p = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(p) if p else Path.home() / "Downloads"


def guess_input_dir(project_name: str) -> Path:
    """Best guess for where renamed images should go."""
    import re
    candidates = [
        OUTPUT_DIR / project_name / "images",
        INPUT_DIR / project_name / "images",
        INPUT_DIR / project_name,
    ]
    stripped = re.sub(r"_v\d+$", "", project_name)
    if stripped != project_name:
        candidates.extend([
            OUTPUT_DIR / stripped / "images",
            INPUT_DIR / stripped / "images",
            INPUT_DIR / stripped,
        ])
    for c in candidates:
        if c.exists() and c.is_dir():
            return c
    return candidates[0]


def load_project_config(project_dir: Path) -> ProjectConfig:
    sidecar = project_dir / SIDECAR_NAME
    if sidecar.exists():
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            return ProjectConfig(
                input_dir=Path(data.get("input_dir", guess_input_dir(project_dir.name))),
                watch_folder=Path(data.get("watch_folder", default_watch_folder())),
                view_mode=data.get("view_mode", "scene"),
            )
        except Exception:
            pass
    return ProjectConfig(
        input_dir=guess_input_dir(project_dir.name),
        watch_folder=default_watch_folder(),
        view_mode="scene",
    )


def save_project_config(project_dir: Path, cfg: ProjectConfig) -> None:
    (project_dir / SIDECAR_NAME).write_text(
        json.dumps({
            "input_dir": str(cfg.input_dir),
            "watch_folder": str(cfg.watch_folder),
            "view_mode": cfg.view_mode,
        }, indent=2),
        encoding="utf-8",
    )


def load_character_sessions(project_dir: Path) -> dict[str, str]:
    p = project_dir / CHARACTER_SESSIONS_NAME
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                str(k): str(v).strip()
                for k, v in data.items()
                if str(v).strip()
            }
    except Exception:
        pass
    return {}


def save_character_sessions(project_dir: Path, sessions: dict[str, str]) -> None:
    p = project_dir / CHARACTER_SESSIONS_NAME
    cleaned = {k: v for k, v in sessions.items() if v.strip()}
    if cleaned:
        p.write_text(
            json.dumps(cleaned, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    elif p.exists():
        p.unlink()


def load_app_state() -> dict:
    if APP_STATE_PATH.exists():
        try:
            return json.loads(APP_STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_app_state(state: dict) -> None:
    try:
        APP_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except Exception:
        pass


def open_path(path: Path) -> None:
    """Cross-platform 'open this file/folder in the system default'."""
    if sys.platform == "win32":
        os.startfile(str(path))  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


# ───────────────────────────────────────────────────────── file watcher


class DownloadWatcher(QObject):
    """Polls a folder for new ChatGPT-style images and emits a signal
    once each file's size has been stable for STABLE_POLLS_REQUIRED ticks.

    Polling beats QFileSystemWatcher here because Chrome writes the .crdownload
    file first and then renames — QFSW fires too early, polling catches the
    finished file.
    """

    file_ready = Signal(Path)

    def __init__(self, watch_folder: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._folder = watch_folder
        self._seen: dict[Path, tuple[int, int]] = {}
        self._known_before_start: set[Path] = set()
        self._timer = QTimer(self)
        self._timer.setInterval(WATCH_POLL_MS)
        self._timer.timeout.connect(self._tick)

    @property
    def folder(self) -> Path:
        return self._folder

    def set_folder(self, folder: Path) -> None:
        self.stop()
        self._folder = folder
        self._seen.clear()
        self._known_before_start.clear()

    def start(self) -> None:
        try:
            self._known_before_start = {p for p in self._iter_matches()}
        except FileNotFoundError:
            self._known_before_start = set()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _iter_matches(self):
        if not self._folder.exists():
            return iter(())
        results: list[Path] = []
        for pattern in WATCH_GLOBS:
            results.extend(self._folder.glob(pattern))
        return iter(results)

    def _tick(self) -> None:
        if not self._folder.exists():
            return
        current: set[Path] = set()
        for p in self._iter_matches():
            if p in self._known_before_start:
                continue
            current.add(p)
            try:
                size = p.stat().st_size
            except FileNotFoundError:
                continue
            prev = self._seen.get(p)
            if prev and prev[0] == size:
                stable = prev[1] + 1
            else:
                stable = 1
            self._seen[p] = (size, stable)
            if stable >= STABLE_POLLS_REQUIRED and size > 0:
                del self._seen[p]
                self._known_before_start.add(p)
                self.file_ready.emit(p)
        for p in list(self._seen.keys()):
            if p not in current:
                del self._seen[p]


# ───────────────────────────────────────────────────────── table model


COL_DONE = 0
COL_ID = 1
COL_FILENAME = 2
COL_CHARACTERS = 3
COL_META = 4
COL_SESSION = 5
COL_PROMPT_PREVIEW = 6
COL_LABELS = ["✓", "#", "Filename", "Characters", "Shot/Look/Dur", "Session", "Prompt"]


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


class SceneTableModel(QAbstractTableModel):
    def __init__(self, scenes: list[Scene], view_mode: str = "scene",
                 parent: QObject | None = None):
        super().__init__(parent)
        self._scenes: list[Scene] = scenes
        self._view_mode = view_mode
        self._armed_queue: list[int] = []
        self._order: list[int] = []
        self._copied_id: int | None = None
        self._rebuild_order()

    def set_copied(self, scene_id: int | None) -> None:
        old = self._copied_id
        self._copied_id = scene_id
        if old is not None:
            self._refresh_row(old)
        if scene_id is not None:
            self._refresh_row(scene_id)

    # ---- read-only access

    def all_scenes(self) -> list[Scene]:
        return self._scenes

    def scene_at_row(self, row: int) -> Scene | None:
        if 0 <= row < len(self._order):
            return self._scenes[self._order[row]]
        return None

    def scene_by_id(self, scene_id: int) -> Scene | None:
        for s in self._scenes:
            if s.scene_id == scene_id:
                return s
        return None

    def row_for_scene_id(self, scene_id: int) -> int | None:
        for row, idx in enumerate(self._order):
            if self._scenes[idx].scene_id == scene_id:
                return row
        return None

    def set_view_mode(self, mode: str) -> None:
        if mode == self._view_mode:
            return
        self.beginResetModel()
        self._view_mode = mode
        self._rebuild_order()
        self.endResetModel()

    def view_mode(self) -> str:
        return self._view_mode

    # ---- queue management

    def arm_append(self, scene_id: int) -> None:
        if scene_id in self._armed_queue:
            return
        self._armed_queue.append(scene_id)
        self._refresh_row(scene_id)

    def arm_remove(self, scene_id: int) -> None:
        if scene_id not in self._armed_queue:
            return
        affected = list(self._armed_queue)
        self._armed_queue = [s for s in self._armed_queue if s != scene_id]
        for sid in affected:
            self._refresh_row(sid)

    def arm_clear(self) -> None:
        prev = list(self._armed_queue)
        self._armed_queue.clear()
        for sid in prev:
            self._refresh_row(sid)

    def is_armed(self, scene_id: int) -> bool:
        return scene_id in self._armed_queue

    def queue_ids(self) -> list[int]:
        return list(self._armed_queue)

    def queue_scenes(self) -> list[Scene]:
        out: list[Scene] = []
        for sid in self._armed_queue:
            s = self.scene_by_id(sid)
            if s is not None:
                out.append(s)
        return out

    def queue_position(self, scene_id: int) -> int | None:
        try:
            return self._armed_queue.index(scene_id) + 1
        except ValueError:
            return None

    def front_id(self) -> int | None:
        return self._armed_queue[0] if self._armed_queue else None

    def front_scene(self) -> Scene | None:
        fid = self.front_id()
        return self.scene_by_id(fid) if fid is not None else None

    def pop_front(self) -> int | None:
        if not self._armed_queue:
            return None
        sid = self._armed_queue.pop(0)
        self._refresh_row(sid)
        for s in self._armed_queue:
            self._refresh_row(s)
        return sid

    def _refresh_row(self, scene_id: int) -> None:
        row = self.row_for_scene_id(scene_id)
        if row is not None:
            self.dataChanged.emit(
                self.index(row, 0),
                self.index(row, self.columnCount() - 1),
            )

    # ---- bulk update

    def replace_scenes(self, scenes: list[Scene]) -> None:
        self.beginResetModel()
        self._scenes = scenes
        valid_ids = {s.scene_id for s in scenes}
        self._armed_queue = [sid for sid in self._armed_queue if sid in valid_ids]
        self._rebuild_order()
        self.endResetModel()

    def update_scene(self, scene_id: int, **fields) -> None:
        for s in self._scenes:
            if s.scene_id == scene_id:
                for k, v in fields.items():
                    setattr(s, k, v)
                self._refresh_row(scene_id)
                return

    def next_pending_after(self, scene_id: int | None) -> Scene | None:
        """First not-done, not-queued scene after the given one in current view order."""
        if not self._order:
            return None
        start_row = 0
        if scene_id is not None:
            r = self.row_for_scene_id(scene_id)
            if r is not None:
                start_row = r + 1
        for row in range(start_row, len(self._order)):
            s = self._scenes[self._order[row]]
            if not s.is_done and s.scene_id not in self._armed_queue:
                return s
        for row in range(0, start_row):
            s = self._scenes[self._order[row]]
            if not s.is_done and s.scene_id not in self._armed_queue:
                return s
        return None

    def _rebuild_order(self) -> None:
        if self._view_mode == "character_refs":
            self._order = [i for i, s in enumerate(self._scenes) if s.scene_id >= 10000]
            self._order.sort(key=lambda i: self._scenes[i].characters)
        elif self._view_mode == "character":
            def key(idx: int):
                s = self._scenes[idx]
                return (s.characters or "~no character~", s.scene_id)
            self._order = [i for i, s in enumerate(self._scenes) if s.scene_id < 10000]
            self._order.sort(key=key)
        else:
            self._order = [i for i, s in enumerate(self._scenes) if s.scene_id < 10000]
            self._order.sort(key=lambda i: self._scenes[i].scene_id)

    # ---- Qt overrides

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._order)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(COL_LABELS)

    def headerData(self, section: int, orientation: Qt.Orientation,
                   role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(COL_LABELS):
            return COL_LABELS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        s = self.scene_at_row(index.row())
        if s is None:
            return None
        col = index.column()
        pos = self.queue_position(s.scene_id)
        is_front = pos == 1
        if role == Qt.ItemDataRole.DisplayRole:
            if col == COL_DONE:
                if s.is_done:
                    return "✓"
                if pos is not None:
                    return str(pos)
                return ""
            if col == COL_ID:
                return str(s.scene_id)
            if col == COL_FILENAME:
                return s.filename
            if col == COL_CHARACTERS:
                return s.characters or ""
            if col == COL_META:
                bits = []
                if s.shot: bits.append(s.shot)
                if s.look: bits.append(s.look)
                if s.duration: bits.append(f"{s.duration}s")
                return " · ".join(bits)
            if col == COL_SESSION:
                return _truncate(s.chat_session, 36) if s.chat_session else ""
            if col == COL_PROMPT_PREVIEW:
                return _truncate(s.prompt, 140)
        elif role == Qt.ItemDataRole.BackgroundRole:
            if s.scene_id == self._copied_id:
                return QColor(40, 110, 50)  # Dark green
            if is_front:
                return QColor(64, 122, 196)
            if pos is not None:
                return QColor(40, 70, 110)
            if s.is_done:
                return QColor(36, 38, 36)
            return None
        elif role == Qt.ItemDataRole.ForegroundRole:
            if s.is_done:
                return QColor(140, 140, 140)
            if pos is not None:
                return QColor(255, 255, 255)
        elif role == Qt.ItemDataRole.FontRole:
            if col == COL_DONE:
                f = QFont()
                f.setBold(True)
                return f
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if col in (COL_DONE, COL_ID):
                return int(Qt.AlignmentFlag.AlignCenter)
        elif role == Qt.ItemDataRole.ToolTipRole:
            if col == COL_SESSION:
                return s.chat_session or None
            return s.prompt
        return None


# ───────────────────────────────────────────────────────── main window


@dataclass
class UndoEntry:
    """Records what to undo for a single completed rename."""
    scene_id: int
    moved_to: Path
    moved_from: Path
    prior_done: str = ""
    prior_chat_session: str = ""
    archived_predecessor: Path | None = None


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Claim Renamer — ChatGPT image workflow")
        self.resize(1320, 780)

        self._scenes: list[Scene] = []
        self._csv_path: Path | None = None
        self._project_dir: Path | None = None
        self._project_cfg: ProjectConfig | None = None
        self._character_sessions: dict[str, str] = {}
        self._unclaimed: list[Path] = []
        self._undo_stack: list[UndoEntry] = []
        self._last_preview_path: Path | None = None

        self._watcher = DownloadWatcher(default_watch_folder(), parent=self)
        self._watcher.file_ready.connect(self._on_file_ready)

        self._reload_on_focus = True

        self._build_ui()
        self._build_shortcuts()
        self._build_tray()

        self._reload_projects()
        self._restore_app_state()

    # ---- UI build

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 4)

        # Top bar
        top = QHBoxLayout()
        top.addWidget(QLabel("Project:"))
        self.project_combo = QComboBox()
        self.project_combo.setMinimumWidth(220)
        self.project_combo.currentIndexChanged.connect(self._on_project_changed)
        top.addWidget(self.project_combo)

        top.addSpacing(16)
        top.addWidget(QLabel("View:"))
        self.view_combo = QComboBox()
        self.view_combo.addItem("by scene #", "scene")
        self.view_combo.addItem("by character", "character")
        self.view_combo.addItem("by character reference", "character_refs")
        self.view_combo.currentIndexChanged.connect(self._on_view_changed)
        top.addWidget(self.view_combo)

        top.addSpacing(16)
        top.addWidget(QLabel("Watching:"))
        self.watch_label = QLabel("—")
        self.watch_label.setStyleSheet("color:#aaa;")
        top.addWidget(self.watch_label, 1)
        self.watch_btn = QPushButton("Change…")
        self.watch_btn.clicked.connect(self._pick_watch_folder)
        top.addWidget(self.watch_btn)

        self.input_btn = QPushButton("Input folder…")
        self.input_btn.clicked.connect(self._pick_input_folder)
        top.addWidget(self.input_btn)

        self.refresh_btn = QPushButton("Reload CSV (F5)")
        self.refresh_btn.clicked.connect(self._reload_scenes)
        top.addWidget(self.refresh_btn)

        outer.addLayout(top)

        # Banner for unclaimed files
        self.banner = QLabel("")
        self.banner.setStyleSheet(
            "background:#5a3a1a; color:#ffd28a; padding:6px 10px;"
            " border:1px solid #8a5a2a; border-radius:4px;"
        )
        self.banner.hide()
        self.banner.linkActivated.connect(self._show_unclaimed)
        self.banner.setOpenExternalLinks(False)
        outer.addWidget(self.banner)

        # Splitter: table | preview
        split = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(split, 1)

        # Left: table
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.doubleClicked.connect(self._on_row_double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_table_context_menu)
        self.model = SceneTableModel([])
        self.table.setModel(self.model)
        split.addWidget(self.table)

        # Right: queue + preview pane
        right = QWidget()
        right_v = QVBoxLayout(right)
        right_v.setContentsMargins(8, 0, 0, 0)

        self.queue_label = QLabel("Queue: empty")
        self.queue_label.setStyleSheet("font-size:13px; color:#aaa;")
        self.queue_label.setWordWrap(True)
        right_v.addWidget(self.queue_label)

        self.armed_label = QLabel("No scene armed")
        self.armed_label.setStyleSheet("font-size:14px; font-weight:600;")
        right_v.addWidget(self.armed_label)

        self.armed_meta = QLabel("")
        self.armed_meta.setStyleSheet("color:#aaa;")
        self.armed_meta.setWordWrap(True)
        right_v.addWidget(self.armed_meta)

        self.session_btn = QPushButton("Open session")
        self.session_btn.clicked.connect(self._open_front_session)
        self.session_btn.setStyleSheet(
            "QPushButton { background:#2c5a96; padding:6px 12px;"
            " font-weight:600; } QPushButton:hover { background:#3a72b8; }"
        )
        self.session_btn.hide()
        right_v.addWidget(self.session_btn)

        self.prompt_view = QTextEdit()
        self.prompt_view.setReadOnly(True)
        self.prompt_view.setStyleSheet("background:#1e1e1e;")
        right_v.addWidget(self.prompt_view, 1)

        prompt_btns = QHBoxLayout()
        self.copy_btn = QPushButton("Copy prompt (Ctrl+C)")
        self.copy_btn.clicked.connect(self._copy_front_prompt)
        prompt_btns.addWidget(self.copy_btn)
        self.clear_queue_btn = QPushButton("Clear queue (Esc)")
        self.clear_queue_btn.clicked.connect(self._clear_queue)
        prompt_btns.addWidget(self.clear_queue_btn)
        prompt_btns.addStretch(1)
        right_v.addLayout(prompt_btns)

        right_v.addWidget(QLabel("Last renamed:"))
        self.preview_label = QLabel()
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(260)
        self.preview_label.setStyleSheet(
            "background:#161616; border:1px solid #333; color:#666;"
        )
        self.preview_label.setText("(no images renamed yet)")
        right_v.addWidget(self.preview_label, 2)

        self.preview_caption = QLabel("")
        self.preview_caption.setStyleSheet("color:#888; font-size:11px;")
        self.preview_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right_v.addWidget(self.preview_caption)

        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([780, 540])

        # Status bar
        self.status = QStatusBar()
        self.setStatusBar(self.status)
        self.status.showMessage("Ready.")

        self._setup_table_columns()
        self._refresh_armed_pane()

    def _setup_table_columns(self) -> None:
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(COL_DONE, QHeaderView.ResizeMode.Fixed)
        h.setSectionResizeMode(COL_ID, QHeaderView.ResizeMode.Fixed)
        h.setSectionResizeMode(COL_FILENAME, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(COL_CHARACTERS, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(COL_META, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(COL_SESSION, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(COL_PROMPT_PREVIEW, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(COL_DONE, 34)
        self.table.setColumnWidth(COL_ID, 48)
        self.table.setColumnWidth(COL_FILENAME, 220)
        self.table.setColumnWidth(COL_CHARACTERS, 140)
        self.table.setColumnWidth(COL_META, 150)
        self.table.setColumnWidth(COL_SESSION, 180)
        self.table.verticalHeader().setDefaultSectionSize(28)

    def _build_shortcuts(self) -> None:
        for keyseq, handler in [
            (QKeySequence(Qt.Key.Key_Space),  self._toggle_arm_selected),
            (QKeySequence(Qt.Key.Key_Return), self._toggle_arm_selected),
            (QKeySequence("Ctrl+C"),          self._copy_front_prompt),
            (QKeySequence("Ctrl+Z"),          self._undo_last),
            (QKeySequence("F5"),              self._reload_scenes),
            (QKeySequence(Qt.Key.Key_Escape), self._clear_queue),
        ]:
            sc = QShortcut(keyseq, self)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc.activated.connect(handler)

    def _build_tray(self) -> None:
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DialogYesButton)
        self.tray = QSystemTrayIcon(icon, self)
        menu = QMenu()
        show_action = QAction("Show window", self)
        show_action.triggered.connect(self._show_normal)
        menu.addAction(show_action)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(QApplication.instance().quit)
        menu.addAction(quit_action)
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Claim Renamer")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_normal()

    def _show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---- project management

    def _reload_projects(self) -> None:
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        if not OUTPUT_DIR.exists():
            self.project_combo.addItem("(no projects found)", None)
            self.project_combo.blockSignals(False)
            return
        projects = sorted(
            p for p in OUTPUT_DIR.iterdir()
            if p.is_dir() and (p / CSV_NAME).exists()
        )
        if not projects:
            self.project_combo.addItem("(no projects with prompt_guide.csv)", None)
        else:
            for p in projects:
                self.project_combo.addItem(p.name, str(p))
        self.project_combo.blockSignals(False)

    def _on_project_changed(self, idx: int) -> None:
        path_str = self.project_combo.itemData(idx)
        if not path_str:
            return
        self._project_dir = Path(path_str)
        self._csv_path = self._project_dir / CSV_NAME
        self._project_cfg = load_project_config(self._project_dir)
        self._character_sessions = load_character_sessions(self._project_dir)

        self.view_combo.blockSignals(True)
        target = 0
        if self._project_cfg.view_mode == "character":
            target = 1
        elif self._project_cfg.view_mode == "character_refs":
            target = 2
        self.view_combo.setCurrentIndex(target)
        self.view_combo.blockSignals(False)

        self._watcher.stop()
        self._watcher.set_folder(self._project_cfg.watch_folder)
        self._watcher.start()
        self._update_watch_label()
        self._update_unclaimed_banner()

        self._undo_stack.clear()
        self.model.arm_clear()

        self._reload_scenes()
        self._save_app_state()

    def _pick_watch_folder(self) -> None:
        if self._project_cfg is None or self._project_dir is None:
            return
        chosen = QFileDialog.getExistingDirectory(
            self, "Pick watch folder (typically Downloads)",
            str(self._project_cfg.watch_folder),
        )
        if not chosen:
            return
        self._project_cfg.watch_folder = Path(chosen)
        save_project_config(self._project_dir, self._project_cfg)
        self._watcher.stop()
        self._watcher.set_folder(self._project_cfg.watch_folder)
        self._watcher.start()
        self._update_watch_label()
        self._update_unclaimed_banner()

    def _pick_input_folder(self) -> None:
        if self._project_cfg is None or self._project_dir is None:
            return
        chosen = QFileDialog.getExistingDirectory(
            self, "Pick folder where renamed images should land",
            str(self._project_cfg.input_dir),
        )
        if not chosen:
            return
        self._project_cfg.input_dir = Path(chosen)
        save_project_config(self._project_dir, self._project_cfg)
        self._update_watch_label()
        self._update_unclaimed_banner()

    def _update_watch_label(self) -> None:
        if not self._project_cfg:
            self.watch_label.setText("—")
            return
        self.watch_label.setText(
            f"watch: {self._project_cfg.watch_folder}   →   "
            f"dest: {self._project_cfg.input_dir}"
        )

    # ---- CSV reload

    def _reload_scenes(self) -> None:
        if self._csv_path is None or not self._csv_path.exists():
            self.model.replace_scenes([])
            return
        try:
            scenes = load_csv(self._csv_path)
            
            # Append character reference dummy scenes
            if self._project_dir is not None:
                try:
                    import urllib.request
                    import json
                    url = f"http://127.0.0.1:8000/api/projects/{self._project_dir.name}/character-reference-prompts"
                    req = urllib.request.Request(url)
                    with urllib.request.urlopen(req, timeout=2) as response:
                        data = json.loads(response.read())
                        ref_prompts = data.get("prompts", {})
                        
                    char_idx = 10001
                    for name, prompt in ref_prompts.items():
                        c_scene = Scene(
                            scene_id=char_idx,
                            filename=f"characters/{name}.png",
                            characters=name,
                            prompt=prompt,
                            shot="character ref",
                            look="",
                            duration="",
                            done="",
                            chat_session="",
                            notes="",
                        )
                        scenes.append(c_scene)
                        char_idx += 1
                except Exception as e:
                    print(f"Failed to load character prompts from API: {e}")
        except Exception as e:
            QMessageBox.critical(self, "CSV error", f"Couldn't read {self._csv_path}:\n{e}")
            return

        # Hybrid-case reconciliation: scenes whose image already exists on disk
        # but whose CSV `done` is blank get marked done from the file's mtime.
        # Lets the tool resume after manually-placed images, in either direction
        # (some files placed before the tool opens, some after).
        detected = 0
        if self._project_cfg is not None and self._project_cfg.input_dir.exists():
            for s in scenes:
                if s.is_done or not s.filename:
                    continue
                target = self._project_cfg.input_dir / s.filename
                if not target.exists() or not target.is_file():
                    continue
                try:
                    ts = datetime.fromtimestamp(
                        target.stat().st_mtime
                    ).isoformat(timespec="seconds")
                except OSError:
                    ts = datetime.now().isoformat(timespec="seconds")
                s.done = ts
                detected += 1

        self._scenes = scenes
        self.model.replace_scenes(scenes)
        if self._project_dir is not None:
            self._character_sessions = load_character_sessions(self._project_dir)

        if detected > 0:
            self._save_csv()
            self.status.showMessage(
                f"Reconciled with disk — {detected} image(s) detected and marked done.",
                5000,
            )

        self._update_status()
        self._refresh_armed_pane()

    def _on_view_changed(self, idx: int) -> None:
        mode = self.view_combo.itemData(idx) or "scene"
        self.model.set_view_mode(mode)
        if self._project_cfg:
            self._project_cfg.view_mode = mode
            if self._project_dir:
                save_project_config(self._project_dir, self._project_cfg)

    # ---- arming / queue

    def _selected_scene(self) -> Scene | None:
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            return None
        return self.model.scene_at_row(sel[0].row())

    def _toggle_arm_selected(self) -> None:
        s = self._selected_scene()
        if not s:
            return
        self._toggle_arm(s.scene_id)

    def _on_row_double_clicked(self, index: QModelIndex) -> None:
        s = self.model.scene_at_row(index.row())
        if s:
            self._toggle_arm(s.scene_id)

    def _toggle_arm(self, scene_id: int) -> None:
        if self.model.is_armed(scene_id):
            self.model.arm_remove(scene_id)
            self._refresh_armed_pane()
            self._update_status()
            return
        scene = self.model.scene_by_id(scene_id)
        if scene is None:
            return
        if scene.is_done:
            r = QMessageBox.question(
                self, "Regenerate?",
                f"Scene {scene.scene_id} is already done ({scene.filename}).\n\n"
                f"Add it to the arm queue? The next download for this slot will "
                f"REPLACE the current image; the old one goes to .archive/.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if r != QMessageBox.StandardButton.Yes:
                return
        self.model.arm_append(scene_id)
        row = self.model.row_for_scene_id(scene_id)
        if row is not None:
            self.table.scrollTo(self.model.index(row, 0))
        self._refresh_armed_pane()
        self._update_status()

    def _clear_queue(self) -> None:
        if not self.model.queue_ids():
            return
        self.model.arm_clear()
        self._refresh_armed_pane()
        self._update_status()

    def _refresh_armed_pane(self) -> None:
        queue = self.model.queue_scenes()
        if not queue:
            self.queue_label.setText("Queue: empty")
            self.armed_label.setText("No scene armed")
            self.armed_meta.setText("")
            self.prompt_view.setPlainText("")
            self.copy_btn.setEnabled(False)
            self.clear_queue_btn.setEnabled(False)
            self.session_btn.hide()
            self._last_front_id = None
            return

        if len(queue) == 1:
            self.queue_label.setText("Queue: 1 scene")
        else:
            visible = [str(s.scene_id) for s in queue[:6]]
            suffix = " → …" if len(queue) > 6 else ""
            self.queue_label.setText(
                f"Queue ({len(queue)}): {' → '.join(visible)}{suffix}"
            )

        front = queue[0]
        
        # Auto-copy if front scene changed
        if front.scene_id != self._last_front_id:
            self._last_front_id = front.scene_id
            self._copy_front_prompt()

        self.armed_label.setText(f"Scene {front.scene_id}: {front.filename}")
        bits = []
        if front.characters: bits.append(f"chars: {front.characters}")
        if front.shot:       bits.append(f"shot: {front.shot}")
        if front.look:       bits.append(f"look: {front.look}")
        if front.duration:   bits.append(f"duration: {front.duration}s")
        self.armed_meta.setText("    ".join(bits))
        self.prompt_view.setPlainText(front.prompt)
        self.copy_btn.setEnabled(True)
        self.clear_queue_btn.setEnabled(True)

        session_url = self._session_for_character(front.characters)
        if session_url:
            chars = self._split_characters(front.characters)
            label_char: str | None = None
            for ch in chars:
                if self._character_sessions.get(ch, "").strip() == session_url:
                    label_char = ch
                    break
            if label_char:
                self.session_btn.setText(f"Open {label_char}'s session ↗")
            else:
                self.session_btn.setText("Open session ↗")
            self.session_btn.show()
        else:
            self.session_btn.hide()

    @staticmethod
    def _split_characters(characters_field: str) -> list[str]:
        return [c.strip() for c in (characters_field or "").split(",") if c.strip()]

    def _session_for_character(self, characters_field: str) -> str | None:
        """Resolve a session URL from the `characters` field.

        Tries the verbatim field first (so 'Anjali, Bhima' can have its own
        joint-session entry), then each comma-separated name in order.
        """
        if not characters_field:
            return None
        direct = self._character_sessions.get(characters_field, "").strip()
        if direct:
            return direct
        for name in self._split_characters(characters_field):
            url = self._character_sessions.get(name, "").strip()
            if url:
                return url
        return None

    def _copy_front_prompt(self) -> None:
        s = self.model.front_scene()
        if not s:
            self.status.showMessage("Queue is empty — nothing to copy.", 3000)
            return

        chars = self._split_characters(s.characters)
        urls = []
        if len(chars) > 1 and self._project_cfg is not None:
            chars_dir = self._project_cfg.input_dir / "characters"
            if chars_dir.exists():
                for c in chars:
                    for ext in [".png", ".jpg", ".jpeg", ".webp"]:
                        p = chars_dir / f"{c}{ext}"
                        if p.exists():
                            urls.append(QUrl.fromLocalFile(str(p)))
                            break

        mime = QMimeData()
        mime.setText(s.prompt)
        if urls:
            mime.setUrls(urls)

        QGuiApplication.clipboard().setMimeData(mime)
        self.model.set_copied(s.scene_id)
        msg = f"Copied prompt for scene {s.scene_id} to clipboard."
        if urls:
            msg = f"Copied prompt and {len(urls)} character reference(s) to clipboard."
        self.status.showMessage(msg, 3000)

    def _open_front_session(self) -> None:
        s = self.model.front_scene()
        if not s:
            return
        url = self._session_for_character(s.characters)
        if not url:
            return
        webbrowser.open(url, new=2)
        self.status.showMessage(f"Opened session for {s.characters or 'scene'}.", 3000)

    # ---- file events

    def _on_file_ready(self, src: Path) -> None:
        if not self._project_cfg or not self._csv_path or not self._project_dir:
            return
        front_id = self.model.front_id()
        if front_id is None:
            unclaimed_dir = self._project_cfg.input_dir / UNCLAIMED_SUBDIR
            unclaimed_dir.mkdir(parents=True, exist_ok=True)
            dest = unclaimed_dir / src.name
            dest = self._next_free_path(dest)
            try:
                shutil.move(str(src), str(dest))
            except Exception as e:
                self.status.showMessage(f"Couldn't move unclaimed file: {e}", 6000)
                return
            self._unclaimed.append(dest)
            self._update_unclaimed_banner()
            self.status.showMessage(
                f"Unclaimed: {dest.name} (no scenes armed). Saved to _unclaimed/.",
                6000,
            )
            return

        scene = self.model.scene_by_id(front_id)
        if scene is None:
            return
        self._claim_file_for_scene(src, scene, popped_from_queue=True)

    def _claim_file_for_scene(self, src: Path, scene: Scene,
                              popped_from_queue: bool) -> None:
        """Single claim path used by the watcher, assign-unclaimed, and assign-from-disk."""
        if not self._project_cfg or not self._project_dir:
            return
        dest_dir = self._project_cfg.input_dir
        dest = dest_dir / scene.filename
        dest.parent.mkdir(parents=True, exist_ok=True)

        archived: Path | None = None
        if dest.exists():
            archive_dir = self._project_cfg.input_dir / ARCHIVE_SUBDIR
            archive_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            stem = Path(scene.filename).stem
            ext = Path(scene.filename).suffix
            archived = archive_dir / f"{stem}__{ts}{ext}"
            try:
                shutil.move(str(dest), str(archived))
            except Exception as e:
                QMessageBox.warning(self, "Archive failed",
                                    f"Couldn't archive existing {dest.name}: {e}")
                return

        try:
            shutil.move(str(src), str(dest))
        except Exception as e:
            QMessageBox.critical(self, "Rename failed",
                                 f"Couldn't move {src.name} to {dest}:\n{e}")
            if archived and archived.exists():
                try:
                    shutil.move(str(archived), str(dest))
                except Exception:
                    pass
            return

        prior_done = scene.done
        prior_session = scene.chat_session
        ts = datetime.now().isoformat(timespec="seconds")

        looked_up = self._session_for_character(scene.characters) or ""
        new_session = looked_up if looked_up else scene.chat_session

        # Prompt for session URL if this is a character ref and we don't have one!
        if scene.scene_id >= 10000 and not new_session:
            url, ok = QInputDialog.getText(
                self, "Character Session",
                f"Image saved for {scene.characters}!\n\nPlease paste the ChatGPT thread URL for this character:",
            )
            if ok and url.strip():
                new_session = url.strip()
                self._character_sessions[scene.characters] = new_session
                if self._project_dir:
                    save_character_sessions(self._project_dir, self._character_sessions)

        self.model.update_scene(scene.scene_id, done=ts, chat_session=new_session)
        for s in self._scenes:
            if s.scene_id == scene.scene_id:
                s.done = ts
                s.chat_session = new_session
                break
        self._save_csv()
        self._invalidate_clip_hash(scene.filename)

        if popped_from_queue:
            self.model.pop_front()
        elif self.model.is_armed(scene.scene_id):
            self.model.arm_remove(scene.scene_id)

        self._undo_stack.append(UndoEntry(
            scene_id=scene.scene_id,
            moved_to=dest,
            moved_from=src,
            prior_done=prior_done,
            prior_chat_session=prior_session,
            archived_predecessor=archived,
        ))

        self._show_preview(dest)
        self.status.showMessage(
            f"Renamed → {scene.filename}  (scene {scene.scene_id} done).", 5000,
        )

        # Only auto-advance once the queue is empty, so multi-arm runs don't
        # mysteriously grow with extra scenes.
        if not self.model.queue_ids():
            nxt = self.model.next_pending_after(scene.scene_id)
            if nxt:
                self.model.arm_append(nxt.scene_id)
                row = self.model.row_for_scene_id(nxt.scene_id)
                if row is not None:
                    self.table.selectRow(row)
                    self.table.scrollTo(self.model.index(row, 0))

        self._refresh_armed_pane()
        self._update_status()

    def _undo_last(self) -> None:
        if not self._undo_stack:
            self.status.showMessage("Nothing to undo.", 3000)
            return
        entry = self._undo_stack.pop()
        try:
            target = entry.moved_from
            if target.exists():
                target = self._next_free_path(target)
            shutil.move(str(entry.moved_to), str(target))
        except Exception as e:
            QMessageBox.warning(self, "Undo failed", f"Couldn't move the file back: {e}")
            return

        if entry.archived_predecessor and entry.archived_predecessor.exists():
            try:
                shutil.move(str(entry.archived_predecessor), str(entry.moved_to))
            except Exception:
                pass

        self.model.update_scene(
            entry.scene_id,
            done=entry.prior_done,
            chat_session=entry.prior_chat_session,
        )
        for s in self._scenes:
            if s.scene_id == entry.scene_id:
                s.done = entry.prior_done
                s.chat_session = entry.prior_chat_session
                break
        self._save_csv()

        # Put the undone scene back at the FRONT of the queue.
        rest = [sid for sid in self.model.queue_ids() if sid != entry.scene_id]
        self.model.arm_clear()
        self.model.arm_append(entry.scene_id)
        for sid in rest:
            self.model.arm_append(sid)

        self._refresh_armed_pane()
        self._update_status()
        self.status.showMessage(
            f"Undone — scene {entry.scene_id} restored to front of queue.", 4000,
        )

    def _show_preview(self, image_path: Path) -> None:
        self._last_preview_path = image_path
        pm = QPixmap(str(image_path))
        if pm.isNull():
            self.preview_label.setText(f"(couldn't load preview for {image_path.name})")
            return
        scaled = pm.scaled(
            self.preview_label.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)
        self.preview_caption.setText(image_path.name)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._last_preview_path and self._last_preview_path.exists():
            self._show_preview(self._last_preview_path)

    # ---- unclaimed

    def _update_unclaimed_banner(self) -> None:
        self._unclaimed.clear()
        if self._project_cfg:
            unclaimed_dir = self._project_cfg.input_dir / UNCLAIMED_SUBDIR
            if unclaimed_dir.exists():
                self._unclaimed = sorted(
                    p for p in unclaimed_dir.iterdir()
                    if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                )
        n = len(self._unclaimed)
        if n == 0:
            self.banner.hide()
        else:
            self.banner.setText(
                f"<b>{n} unclaimed file{'s' if n != 1 else ''}</b> in _unclaimed/.  "
                f"<a href='show' style='color:#ffd28a;'>Assign…</a>"
            )
            self.banner.show()

    def _show_unclaimed(self) -> None:
        if not self._unclaimed or not self._project_cfg:
            return
        open_path(self._project_cfg.input_dir / UNCLAIMED_SUBDIR)

    def _on_table_context_menu(self, pos: QPoint) -> None:
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        scene = self.model.scene_at_row(idx.row())
        if not scene:
            return
        menu = QMenu(self)

        # Toggle arm / un-arm
        if self.model.is_armed(scene.scene_id):
            qpos = self.model.queue_position(scene.scene_id)
            unarm_act = QAction(f"Un-arm (currently #{qpos} in queue)", self)
            unarm_act.triggered.connect(lambda: self._toggle_arm(scene.scene_id))
            menu.addAction(unarm_act)
        else:
            label = ("Add to arm queue" if self.model.queue_ids()
                     else "Arm this scene")
            arm_act = QAction(label, self)
            arm_act.triggered.connect(lambda: self._toggle_arm(scene.scene_id))
            menu.addAction(arm_act)
        menu.addSeparator()

        # Assign from disk (always available)
        assign_disk_act = QAction("Assign file from disk…", self)
        assign_disk_act.triggered.connect(
            lambda _checked=False, s=scene: self._assign_from_disk(s)
        )
        menu.addAction(assign_disk_act)

        # Assign from unclaimed (only if any)
        if self._unclaimed:
            assign_menu = menu.addMenu(
                f"Assign unclaimed → scene {scene.scene_id} ({scene.filename})"
            )
            for path in self._unclaimed:
                act = QAction(path.name, self)
                act.triggered.connect(
                    lambda _checked=False, p=path, s=scene: self._assign_unclaimed(p, s)
                )
                assign_menu.addAction(act)
        menu.addSeparator()

        # Copy prompt
        copy_act = QAction("Copy prompt to clipboard", self)
        copy_act.triggered.connect(lambda: (
            QGuiApplication.clipboard().setText(scene.prompt),
            self.status.showMessage(f"Copied prompt for scene {scene.scene_id}.", 3000),
        ))
        menu.addAction(copy_act)
        menu.addSeparator()

        # Delete image (only when there's something to delete)
        target_path: Path | None = None
        if self._project_cfg and scene.filename:
            target_path = self._project_cfg.input_dir / scene.filename
        has_file = bool(target_path and target_path.exists())
        if has_file or scene.is_done:
            delete_act = QAction(
                f"Delete image (soft delete to {ARCHIVE_SUBDIR}/)", self,
            )
            delete_act.triggered.connect(
                lambda _checked=False, s=scene: self._delete_scene_image(s)
            )
            menu.addAction(delete_act)
            menu.addSeparator()

        # Per-character session items
        chars = self._split_characters(scene.characters)
        if chars:
            for ch in chars:
                url = self._character_sessions.get(ch, "").strip()
                if url:
                    open_act = QAction(f"Open {ch}'s session ↗", self)
                    open_act.triggered.connect(
                        lambda _checked=False, u=url, c=ch: self._open_url(u, c)
                    )
                    menu.addAction(open_act)
            for ch in chars:
                edit_act = QAction(f"Edit session URL for {ch}…", self)
                edit_act.triggered.connect(
                    lambda _checked=False, c=ch: self._edit_character_session(c)
                )
                menu.addAction(edit_act)
            menu.addSeparator()

        open_dest_act = QAction("Show in Explorer (destination)", self)
        open_dest_act.triggered.connect(self._open_input_folder)
        menu.addAction(open_dest_act)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _open_url(self, url: str, character: str) -> None:
        webbrowser.open(url, new=2)
        self.status.showMessage(f"Opened session for {character}.", 3000)

    def _open_input_folder(self) -> None:
        if self._project_cfg and self._project_cfg.input_dir.exists():
            open_path(self._project_cfg.input_dir)

    def _assign_unclaimed(self, src: Path, scene: Scene) -> None:
        self._claim_file_for_scene(src, scene, popped_from_queue=False)
        if src in self._unclaimed:
            self._unclaimed.remove(src)
        self._update_unclaimed_banner()

    def _assign_from_disk(self, scene: Scene) -> None:
        start_dir = ""
        if self._project_cfg and self._project_cfg.watch_folder.exists():
            start_dir = str(self._project_cfg.watch_folder)
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            f"Pick image for scene {scene.scene_id} ({scene.filename})",
            start_dir,
            IMAGE_FILTER,
        )
        if not chosen:
            return
        self._claim_file_for_scene(Path(chosen), scene, popped_from_queue=False)

    # ---- delete image

    def _delete_scene_image(self, scene: Scene) -> None:
        """Soft-delete the scene's image: archive the file, clear done, kill
        the cached render-clip hash. Reversible from .archive/."""
        if not self._project_cfg or not self._project_dir:
            return
        image_path: Path | None = None
        if scene.filename:
            image_path = self._project_cfg.input_dir / scene.filename
        has_file = bool(image_path and image_path.exists())
        if not has_file and not scene.is_done:
            self.status.showMessage(
                f"Scene {scene.scene_id} has no image to delete.", 3000,
            )
            return

        bullets = []
        if has_file:
            bullets.append(f"• Move {scene.filename} to {ARCHIVE_SUBDIR}/")
        if scene.is_done:
            bullets.append("• Clear the done flag in the CSV")
        bullets.append("• Invalidate any cached clip so render_clips re-runs")

        r = QMessageBox.question(
            self,
            "Delete image?",
            f"Scene {scene.scene_id} — {scene.filename}\n\n"
            + "\n".join(bullets)
            + (f"\n\nThe image is recoverable from {ARCHIVE_SUBDIR}/." if has_file else ""),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if r != QMessageBox.StandardButton.Yes:
            return

        if has_file and image_path is not None:
            archive_dir = self._project_cfg.input_dir / ARCHIVE_SUBDIR
            archive_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            stem = Path(scene.filename).stem
            ext = Path(scene.filename).suffix
            archived = archive_dir / f"{stem}__{ts}{ext}"
            try:
                shutil.move(str(image_path), str(archived))
            except OSError as e:
                QMessageBox.critical(
                    self, "Delete failed",
                    f"Couldn't archive {scene.filename}: {e}",
                )
                return

        self.model.update_scene(scene.scene_id, done="")
        for s in self._scenes:
            if s.scene_id == scene.scene_id:
                s.done = ""
                break
        self._save_csv()
        self._invalidate_clip_hash(scene.filename)

        # If we just deleted the last-rendered preview, clear it.
        if (
            self._last_preview_path is not None
            and not self._last_preview_path.exists()
        ):
            self._last_preview_path = None
            self.preview_label.clear()
            self.preview_label.setText("(no images renamed yet)")
            self.preview_caption.setText("")

        self.status.showMessage(
            f"Deleted image for scene {scene.scene_id} ("
            + ("archived" if has_file else "no file on disk")
            + ").",
            5000,
        )
        self._refresh_armed_pane()
        self._update_status()

    def _invalidate_clip_hash(self, image_filename: str) -> None:
        """Remove cached clip hash sidecars in clips/ that reference this image.

        Matches the editor_server helper of the same intent. Keeps the desktop
        renamer's delete/replace actions in sync with the pipeline cache.
        """
        if not self._project_dir or not image_filename:
            return
        clips_dir = self._project_dir / "clips"
        if not clips_dir.exists():
            return
        image_stem = Path(image_filename).stem
        for hash_file in clips_dir.glob(f"*_{image_stem}.hash"):
            try:
                hash_file.unlink()
            except OSError:
                pass

    # ---- character session editing

    def _edit_character_session(self, character: str) -> None:
        if not self._project_dir:
            return
        current = self._character_sessions.get(character, "")
        new_url, ok = QInputDialog.getText(
            self,
            f"Session URL for {character}",
            f"ChatGPT session URL for '{character}'\n"
            f"(leave blank to remove):",
            text=current,
        )
        if not ok:
            return
        new_url = new_url.strip()
        if new_url:
            self._character_sessions[character] = new_url
            self.status.showMessage(f"Saved session URL for {character}.", 3000)
        elif character in self._character_sessions:
            del self._character_sessions[character]
            self.status.showMessage(f"Cleared session URL for {character}.", 3000)
        save_character_sessions(self._project_dir, self._character_sessions)
        self._refresh_armed_pane()

    # ---- helpers

    def _save_csv(self) -> None:
        if not self._csv_path:
            return
        try:
            # Filter out character reference dummy scenes (id >= 10000)
            # so they don't get written to the CSV and duplicated on reload.
            real_scenes = [s for s in self._scenes if s.scene_id < 10000]
            save_csv(self._csv_path, real_scenes)
        except Exception as e:
            QMessageBox.critical(self, "CSV write failed", str(e))

    @staticmethod
    def _next_free_path(path: Path) -> Path:
        if not path.exists():
            return path
        stem, suffix = path.stem, path.suffix
        i = 1
        while True:
            candidate = path.with_name(f"{stem}__{i}{suffix}")
            if not candidate.exists():
                return candidate
            i += 1

    def _update_status(self) -> None:
        n = len(self._scenes)
        done = sum(1 for s in self._scenes if s.is_done)
        q = self.model.queue_ids()
        if q:
            visible = ", ".join(str(i) for i in q[:5])
            ellipsis = "…" if len(q) > 5 else ""
            q_str = f"queue: {len(q)} ({visible}{ellipsis})"
        else:
            q_str = "queue: empty"
        watch = self._project_cfg.watch_folder if self._project_cfg else "—"
        self.status.showMessage(f"{done}/{n} done   |   {q_str}   |   watching: {watch}")

    # ---- focus / state persistence

    def event(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Type.WindowActivate and self._reload_on_focus and self._csv_path:
            self._reload_scenes()
            self._update_unclaimed_banner()
        return super().event(e)

    def _save_app_state(self) -> None:
        state = load_app_state()
        if self._project_dir:
            state["last_project"] = self._project_dir.name
        state["geometry"] = {
            "x": self.x(), "y": self.y(),
            "w": self.width(), "h": self.height(),
        }
        save_app_state(state)

    def _restore_app_state(self) -> None:
        state = load_app_state()
        geom = state.get("geometry") or {}
        if geom:
            try:
                self.move(int(geom.get("x", self.x())), int(geom.get("y", self.y())))
                self.resize(int(geom.get("w", self.width())), int(geom.get("h", self.height())))
            except Exception:
                pass
        last = state.get("last_project")
        target_idx = -1
        if last:
            target_idx = self.project_combo.findText(last)
        if target_idx < 0 and self.project_combo.count() > 0 \
                and self.project_combo.itemData(0):
            target_idx = 0
        if target_idx >= 0:
            if self.project_combo.currentIndex() == target_idx:
                self._on_project_changed(target_idx)
            else:
                self.project_combo.setCurrentIndex(target_idx)

    def closeEvent(self, e) -> None:
        self._save_app_state()
        self._watcher.stop()
        super().closeEvent(e)


# ───────────────────────────────────────────────────────── entry point


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Claim Renamer")
    app.setOrganizationName("Videos")

    app.setStyle("Fusion")
    from PySide6.QtGui import QPalette
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(30, 30, 30))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(220, 220, 220))
    pal.setColor(QPalette.ColorRole.Base, QColor(22, 22, 22))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(28, 28, 28))
    pal.setColor(QPalette.ColorRole.Text, QColor(220, 220, 220))
    pal.setColor(QPalette.ColorRole.Button, QColor(45, 45, 45))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(220, 220, 220))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(64, 122, 196))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(255, 255, 255))
    app.setPalette(pal)

    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
