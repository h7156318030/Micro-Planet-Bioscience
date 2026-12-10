"""What the proactive agent can see, hear and do on this computer (PLAN.md, proactive abilities).

- look_screen: a picture of the screen, described by the picture model. The picture is kept only for the description, then deleted.
- describe_media: a picture, a video (a few frames, each described) or a sound file (transcribed through the audio API), taken only from the
  app's own folders (ui_data and workspace).
- desktop: one step at a time: open a file or a web address, type plain text, press one of a few keys, or click a point on the screen.

None of this runs by itself. Each step is a card in the chat and runs only when the researcher says yes, once. Screen capture and the
desktop steps are never automatic (see assistant.ALWAYS_ASK). Nothing is sent outside this computer except the picture or the sound
to the model the researcher chose in Settings.
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
_TASK = __import__("threading").local()  # the folder of the task whose step is running (see task_folder)


class task_folder:
    """`with task_folder(cwd):` for the length of a step: a relative file name in it means a file of the task's own folder."""

    def __init__(self, folder: Path | str | None) -> None:
        self.folder = Path(folder) if folder else None

    def __enter__(self) -> "task_folder":
        self.prev = getattr(_TASK, "folder", None)
        _TASK.folder = self.folder
        return self

    def __exit__(self, *exc: Any) -> None:
        _TASK.folder = self.prev
SCREEN_DIR = ROOT / "ui_data" / "assistant_images"
def _work_dir() -> Path:
    """Where task results live (the workspace next to the program under the default setup): a file a task made, such as a cover picture, is attached from there."""
    try:
        from biomni_ui.core import paths

        return paths.work_dir()
    except Exception:  # noqa: BLE001 - fall back to the folder inside the project
        return ROOT / "workspace"


ALLOWED_ROOTS = (ROOT / "ui_data", ROOT / "workspace", _work_dir())  # the only folders a file may be read from or opened in
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".flac", ".webm"}
BLOCKED_EXT = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".msi", ".com", ".scr", ".lnk", ".reg", ".dll", ".sh"}
KEYS = ("enter", "tab", "esc", "space", "pagedown", "pageup", "home", "end")  # the keys a step may press
MAX_TYPED = 300  # characters typed in one step
MAX_TRANSCRIPT = 4000  # characters of a transcript given back
VIDEO_FRAMES = 6  # frames described from a video, spread over its length


def _inside_allowed(path: Path) -> bool:
    resolved = path.resolve()
    return any(resolved == root.resolve() or root.resolve() in resolved.parents for root in ALLOWED_ROOTS)


def resolve_file(text: str) -> Path:
    """The file named in a step, as a path inside the app's folders. Refuses anything outside them, and any missing file."""
    raw = (text or "").strip().strip('"')
    if not raw:
        raise ValueError("Name the file to read.")
    path = Path(raw)
    if not path.is_absolute():
        # A name the agent wrote in its shell (article.html, cv.pdf) is in the task folder it works in, not in the project folder.
        folder = getattr(_TASK, "folder", None)
        path = folder / raw if folder is not None and (folder / raw).is_file() else ROOT / raw
    if not _inside_allowed(path):
        raise ValueError("Only files in the app's own folders (ui_data or workspace) can be read or opened.")
    if not path.is_file():
        raise ValueError("No such file.")
    return path


def describe_image(path: Path, question: str) -> str:
    """What the picture model says about one picture. The image model set in Settings is used; else the ChatGPT picture model when it is
    logged in. Raises RuntimeError with a readable reason when neither is available."""
    from biomni_ui import server
    from biomni_ui.agent import chat_images
    from biomni_ui.models import chatgpt_api, vision, vision_chatgpt

    target = server._image_target()
    if target is not None:
        return chat_images.describe(path, question, target, vision.describe)
    if chatgpt_api.is_logged_in():
        from biomni_ui.models.codex_llm import resolve_model

        return vision_chatgpt.describe(path, question or "Describe the picture.", resolve_model(None))
    raise RuntimeError("No picture model is set. Choose one in Settings → Models.")


def look_screen(question: str) -> str:
    """A picture of the whole screen, described for the question. The picture is deleted after the description."""
    from PIL import ImageGrab

    SCREEN_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREEN_DIR / f"screen_{int(time.time() * 1000)}.png"
    ImageGrab.grab(all_screens=True).save(path)
    try:
        return describe_image(path, question)
    finally:
        path.unlink(missing_ok=True)


def sample_frames(path: Path, count: int = VIDEO_FRAMES) -> list[tuple[float, Path]]:
    """Up to `count` frames spread over the video, each saved as a PNG in a temporary folder: [(seconds, png path)]."""
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError("The video cannot be opened.")
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 25.0
        if total <= 0:
            raise ValueError("The video has no frames.")
        out_dir = Path(tempfile.mkdtemp(prefix="frames_"))
        frames: list[tuple[float, Path]] = []
        for i in range(count):
            index = int(total * (i + 0.5) / count)
            cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = cap.read()
            if not ok:
                continue
            target = out_dir / f"frame_{i}.png"
            cv2.imwrite(str(target), frame)
            frames.append((round(index / fps, 1), target))
        return frames
    finally:
        cap.release()


def transcribe(path: Path) -> str:
    """The words of a sound file, through the audio API set in Settings → Voice."""
    from biomni_ui.core import voice_settings
    from biomni_ui.models import voice as voice_api

    cfg = voice_settings.load()
    if not cfg.get("api_key"):
        raise RuntimeError("Add the audio API key in Settings → Voice first.")
    data = path.read_bytes()
    if len(data) > 25 * 1024 * 1024:
        raise ValueError("The sound file is larger than 25 MB.")
    return voice_api.transcribe(cfg["api_base"], cfg["api_key"], cfg["stt_model"], data, path.name)[:MAX_TRANSCRIPT]


def _ffmpeg() -> str | None:
    """The ffmpeg program: one on the computer's PATH, or the one that ships with the app's packages."""
    import shutil

    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # not installed: the video is then read by its pictures only
        return None


def video_sound(path: Path, minutes: int = 60) -> str:
    """The words spoken in a video's sound track (its first `minutes`), taken out as a small mono file and transcribed."""
    import shutil
    import subprocess

    exe = _ffmpeg()
    if exe is None:
        raise RuntimeError("no ffmpeg is available to take the sound out of the video")
    out_dir = Path(tempfile.mkdtemp(prefix="sound_"))
    target = out_dir / "sound.mp3"
    try:
        subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k",
                        "-t", str(max(1, minutes) * 60), "-y", str(target)], check=True, capture_output=True, timeout=900)
        if not target.exists() or target.stat().st_size == 0:
            raise RuntimeError("the video has no sound track")
        return transcribe(target)
    except subprocess.CalledProcessError as e:
        raise RuntimeError("the sound track could not be read") from e
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def describe_media(name: str, question: str) -> str:
    """A picture, a video (its frames, each described) or a sound file (its words), read from the app's folders."""
    path = resolve_file(name)
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return describe_image(path, question)
    if ext in VIDEO_EXT:
        lines = []
        for seconds, frame in sample_frames(path):
            try:
                said = describe_image(frame, f"{question or 'Describe what is shown.'} (at {seconds} seconds)")
            finally:
                frame.unlink(missing_ok=True)
            lines.append(f"{seconds} s: {said}")
        if not lines:
            raise ValueError("No frame of the video could be read.")
        try:
            sound = video_sound(path) or "(no words found)"
        except (RuntimeError, ValueError) as e:  # the pictures are still given, with the reason the sound was not read
            sound = f"(the sound was not read: {e})"
        pictures = "\n".join(lines)[: MAX_TRANSCRIPT // 2]
        return f"{pictures}\nSound (what is said): {sound}"[:MAX_TRANSCRIPT]
    if ext in AUDIO_EXT:
        return transcribe(path)
    raise ValueError("This kind of file cannot be read here (pictures, videos and sound files can).")


def _platform_safe_open(target: str) -> None:
    if os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]  # Windows: the file opens in the program that owns its type
    else:  # pragma: no cover - the app runs on Windows; the other systems open with their own tool
        import subprocess

        subprocess.Popen(["xdg-open", target])


def desktop(kind: str, value: str) -> str:
    """One step on this computer: open, type, key or click. Raises ValueError for anything outside the allowed steps."""
    import webbrowser

    kind = (kind or "").strip().lower()
    value = (value or "").strip()
    if kind == "open":
        if value.lower().startswith(("https://", "http://")):
            webbrowser.open(value)
            return f"Opened {value}."
        path = resolve_file(value)
        if path.suffix.lower() in BLOCKED_EXT:
            raise ValueError("Programs and scripts are not opened by this step.")
        _platform_safe_open(str(path))
        return f"Opened {path.name}."
    import pyautogui

    pyautogui.FAILSAFE = True  # moving the mouse into a screen corner stops everything
    if kind == "type":
        if not value or len(value) > MAX_TYPED:
            raise ValueError(f"Type between 1 and {MAX_TYPED} characters.")
        if not value.isascii():
            raise ValueError("Only plain (ASCII) text can be typed by this step.")
        pyautogui.write(value, interval=0.02)
        return f"Typed {len(value)} characters."
    if kind == "key":
        if value.lower() not in KEYS:
            raise ValueError("Only these keys can be pressed: " + ", ".join(KEYS) + ".")
        pyautogui.press(value.lower())
        return f"Pressed {value.lower()}."
    if kind == "click":
        parts = value.replace(" ", "").split(",")
        if len(parts) != 2 or not all(p.lstrip("-").isdigit() for p in parts):
            raise ValueError("A click needs a point written as x,y.")
        x, y = int(parts[0]), int(parts[1])
        width, height = pyautogui.size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"The point is outside the screen ({width} by {height}).")
        pyautogui.click(x, y)
        return f"Clicked at {x},{y}."
    raise ValueError("A step is open, type, key or click.")
