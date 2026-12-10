"""Video capability (plugin 'video'): videos from scenes for a teaching video, a journal club or a group-meeting talk.

A video is a list of scenes. A scene has a heading, bullets (or a text), an optional picture (a figure from paper_figures or make_chart,
or any PNG or JPG in the task folder), a caption, a narration (what the voice reads), an optional translation (a second subtitle line),
and a length. The kinds are 'scene' (the default), 'title' (a title card) and 'end' (an end card).

What the video does, with the settings of the plugin (Settings -> Connections -> Video):
- bullets appear one after another (animate), scenes fade in and out, and every scene is a still picture for its length, so the file
  stays small and quick to make;
- the narration is read aloud by the voice that comes with Windows (offline: the text does not leave the computer), or, when the user
  chooses the Doubao engine in Settings, by Doubao (豆包语音, online: the Chinese text is sent to Volcengine, with the key the user saved).
  Chinese text uses a Chinese voice, English an English voice (always the Windows one). The voice can be turned off (voice='none');
- style: 'classic' (the flat look) or 'lineart' (paper grain, a hatched bar and pencil-like strokes, still drawn by code);
- subtitles are burned into the picture and written as an .srt file; with bilingual on, a scene's translation is the second line;
- chapters are written into the MP4 from the scene headings, so a player shows them as a list;
- music: 'none', 'ambient' (a soft pad made here, under the narration) or the name of a WAV or MP3 file in the task folder;
- formats: 720p, 1080p or 2160p; 16:9 (slides), 9:16 (phone) or 1:1 (square); themes are JSON files in themes/ (colours), and a
  user can add one there.

ffmpeg comes from the imageio-ffmpeg package in the project environment. Without ffmpeg the video is written silent with OpenCV, the
narration is kept as a .wav file, and the reply says so. Limits: 60 scenes, 8 bullets a scene.
"""

from __future__ import annotations

import base64
import functools
import json
import math
import random
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
import uuid
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
THEMES_DIR = HERE / "themes"
MAX_SCENES = 60
MAX_BULLETS = 8
MIN_SCENE_SECONDS = 3.0
RESOLUTIONS = {"720p": 720, "1080p": 1080, "2160p": 2160}
ASPECTS = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
# Chinese-capable fonts in the order tried (Noto Sans SC ships with Windows 10 and 11 in China; Microsoft YaHei is the next choice)
CJK_FONTS = [r"C:\Windows\Fonts\NotoSansSC-VF.ttf", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\simsun.ttc"]
VOICES = {"zh": "Microsoft Huihui Desktop", "en": "Microsoft Zira Desktop"}
IMAGE_EXTS = (".png", ".jpg", ".jpeg")
MUSIC_EXTS = (".wav", ".mp3", ".m4a")
MUSIC_LEVEL = 0.22  # the music under the narration, as a share of full volume
REVEAL_SECONDS = 1.2  # how long the heading shows alone before the first bullet
STYLES = ("classic", "lineart")  # classic: the app's flat look; lineart: paper grain and hand-drawn, slightly wobbly strokes
VOICE_ENGINES = ("windows", "doubao")  # windows: offline, the Windows voices; doubao: online (Volcengine 豆包语音), Chinese text only
PLUGIN_ID = "video"  # the id under which the settings and the secret of this plugin are kept
DOUBAO_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
DOUBAO_RESOURCE = "seed-tts-2.0"  # the narration model: it reads the text as it is written
DOUBAO_TIMEOUT = 120  # seconds for one line
DEFAULT_DOUBAO_VOICE = "zh_female_vv_uranus_bigtts"


def _p(name: str, type_: str, description: str, default: Any = None) -> dict[str, Any]:
    return {"name": name, "type": type_, "description": description, "default": default}


# ---- themes ---------------------------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=16)
def load_theme(name: str) -> dict[str, str]:
    """The colours of a theme (themes/<name>.json). An unknown or broken theme falls back to 'lab', the app's own palette."""
    fallback = {"paper": "#f4f2ec", "ink": "#1e1c17", "soft": "#6a6555", "accent": "#2b6b5a", "line": "#e6e2d8", "card": "#ffffff",
                "warn": "#b4552b"}
    try:
        data = json.loads((THEMES_DIR / f"{name}.json").read_text(encoding="utf-8"))
        return {k: str(data.get(k, fallback[k])) for k in fallback}
    except (OSError, ValueError, KeyError):
        return fallback


def _hex(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


# ---- fonts and text -------------------------------------------------------------------------------------------------------

def _first_font(paths: list[str], size: int) -> ImageFont.FreeTypeFont | None:
    for p in paths:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return None


@functools.lru_cache(maxsize=64)
def _font(size: int, bold: bool = False) -> Any:
    """Noto Sans SC (Regular for the text, Bold for headings; the variable font starts at Thin). DejaVu Sans, which has no Chinese,
    is used only when no Chinese font is installed."""
    font = _first_font(CJK_FONTS, size)
    if font is not None:
        try:
            font.set_variation_by_axes([700 if bold else 400])
        except (OSError, ValueError, AttributeError):
            pass  # a static font has no weight to set
        return font
    try:
        import matplotlib

        return ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"), size)
    except Exception:
        return ImageFont.load_default()


def _tokens(text: str) -> list[str]:
    """Words for Latin text, single characters for Chinese, spaces kept, so lines break in the right places."""
    return re.findall(r"[A-Za-z0-9_'\-.,%()]+|\s|.", text)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, width: int) -> list[str]:
    lines: list[str] = []
    for para in str(text).split("\n"):
        line = ""
        for tok in _tokens(para):
            trial = line + tok
            if draw.textlength(trial.rstrip(), font=font) <= width or not line:
                line = trial
            else:
                lines.append(line.rstrip())
                line = tok.lstrip()
        if line.strip() or not lines:
            lines.append(line.rstrip())
    return lines


def _fit(draw: ImageDraw.ImageDraw, lines: list[str], sizes: list[int], width: int, max_height: int, bold: bool = False) -> tuple[Any, list[str], int]:
    """The largest size at which the wrapped lines fit the height (sizes are tried from the largest)."""
    for size in sizes:
        font = _font(size, bold)
        wrapped: list[str] = []
        for line in lines:
            wrapped.extend(_wrap(draw, line, font, width) or [""])
        if len(wrapped) * size * 1.45 <= max_height:
            return font, wrapped, size
    font = _font(sizes[-1], bold)
    wrapped = []
    for line in lines:
        wrapped.extend(_wrap(draw, line, font, width) or [""])
    return font, wrapped, sizes[-1]


# ---- frame size and drawing -----------------------------------------------------------------------------------------------

def frame_size(resolution: str, aspect: str) -> tuple[int, int]:
    short = RESOLUTIONS.get(resolution, 1080)
    a, b = ASPECTS.get(aspect, (16, 9))
    if a > b:
        w, h = short * a / b, short
    elif a < b:
        w, h = short, short * b / a
    else:
        w = h = short
    return int(round(w / 2) * 2), int(round(h / 2) * 2)


def _picture_fit(path: Path, box: tuple[int, int, int, int]) -> Image.Image | None:
    try:
        img = Image.open(path).convert("RGB")
    except OSError:
        return None
    x0, y0, x1, y1 = box
    scale = min((x1 - x0) / img.width, (y1 - y0) / img.height)
    return img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)


# ---- line art (style 'lineart'): paper grain and strokes that wander a little, as a pen does -------------------------------

def _rng(index: int, tag: str) -> random.Random:
    """A random source fixed by the scene and the element: every picture of a scene draws its strokes the same way, so nothing shimmers."""
    return random.Random(f"{index}:{tag}")


def _wobble(p0: tuple[float, float], p1: tuple[float, float], rng: random.Random, amount: float) -> list[tuple[float, float]]:
    """Points along the way from p0 to p1, each pushed sideways by a little (at most `amount` pixels)."""
    (x0, y0), (x1, y1) = p0, p1
    length = math.hypot(x1 - x0, y1 - y0)
    if length == 0:
        return [p0, p1]
    nx, ny = -(y1 - y0) / length, (x1 - x0) / length
    n = max(4, int(length / 14))
    pts = []
    drift = 0.0  # a slow wander, not a zigzag: each point keeps most of the previous offset
    for k in range(n + 1):
        t = k / n
        if k in (0, n):
            off = 0.0  # the ends stay where they were asked to be
        else:
            drift = 0.7 * drift + rng.uniform(-amount, amount) * 0.5
            off = drift
        pts.append((x0 + (x1 - x0) * t + nx * off, y0 + (y1 - y0) * t + ny * off))
    return pts


def _ink_path(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], width: float, fill: tuple[int, int, int]) -> None:
    """A thick stroke along the points, filled as one outline. (PIL's own thick lines leave notches where the path bends slightly.)"""
    half = width / 2.0
    left: list[tuple[float, float]] = []
    right: list[tuple[float, float]] = []
    for k, (x, y) in enumerate(pts):
        a = pts[max(0, k - 1)]
        b = pts[min(len(pts) - 1, k + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * half, dx / length * half
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))
    draw.polygon(left + right[::-1], fill=fill)


def _sketch_line(draw: ImageDraw.ImageDraw, p0: tuple[float, float], p1: tuple[float, float], fill: tuple[int, int, int], width: int,
                 rng: random.Random, amount: float) -> None:
    """A line drawn twice, the second stroke a little apart, as a pencil line is."""
    for _ in range(2):
        _ink_path(draw, _wobble(p0, p1, rng, amount), width, fill)


def _sketch_box(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], fill: tuple[int, int, int], width: int, rng: random.Random,
                amount: float) -> None:
    x0, y0, x1, y1 = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    for a, b in zip(corners, corners[1:]):
        _sketch_line(draw, a, b, fill, width, rng, amount)


def _hatch_bar(draw: ImageDraw.ImageDraw, width: int, height: int, colour: tuple[int, int, int], tint: tuple[int, int, int],
               rng: random.Random, S: float) -> None:
    """The accent bar at the left of a scene: a light tint, hatched with vertical pencil strokes in the accent colour."""
    draw.rectangle((0, 0, width, height), fill=tint)
    step = max(2, int(3 * S))
    for x in range(step // 2, width, step):
        _sketch_line(draw, (x + rng.uniform(-0.5 * S, 0.5 * S), 0), (x + rng.uniform(-0.5 * S, 0.5 * S), height),
                     colour, max(1, int(1.6 * S)), rng, 0.6 * S)


def _paper(img: Image.Image, theme: dict[str, str], rng: random.Random) -> None:
    """Paper grain: the theme's paper colour with a fine speckle a shade darker."""
    W, H = img.size
    draw = ImageDraw.Draw(img)
    base = _hex(theme["paper"])
    grain = tuple(max(0, c - 9) for c in base)
    for _ in range(int(W * H / 900)):
        draw.point((rng.randrange(W), rng.randrange(H)), fill=grain)


def draw_frame(scene: dict[str, Any], theme: dict[str, str], size: tuple[int, int], visible: int, subtitle_lines: list[str],
               index: int, total: int, title: str, picture: Path | None, style: str = "classic") -> Image.Image:
    """One picture of a scene: the heading, the first `visible` bullets, the picture, its caption, the subtitle band and the number.
    `subtitle_lines` are the lines of the band: the narration text, and the translation when bilingual. `style` is 'classic' or
    'lineart' (hand-drawn: paper grain, hatched bar, pencil-like lines)."""
    W, H = size
    S = min(W, H) / 1080.0
    landscape = W > H
    lineart = style == "lineart"
    img = Image.new("RGB", (W, H), _hex(theme["paper"]))
    draw = ImageDraw.Draw(img)
    if lineart:
        _paper(img, theme, _rng(index, "paper"))
    ink, soft, accent, line_c, card = (_hex(theme[k]) for k in ("ink", "soft", "accent", "line", "card"))
    kind = str(scene.get("kind") or "scene")
    band = int(H * 0.16) if subtitle_lines else 0
    mx = int(W * 0.047)
    if kind in ("title", "end"):
        head = str(scene.get("heading") or "").strip()
        font, lines, size_px = _fit(draw, [head], [int(120 * S), 104, 88, 72, 60], W - 2 * mx, int(H * 0.5), bold=True)
        y = int(H * 0.34)
        for ln in lines:
            tw = draw.textlength(ln, font=font)
            draw.text(((W - tw) / 2, y), ln, font=font, fill=ink)
            y += int(size_px * 1.3)
        sub = str(scene.get("text") or scene.get("caption") or "").strip()
        if sub:
            sf = _font(int(44 * S))
            for ln in _wrap(draw, sub, sf, int(W * 0.8)):
                tw = draw.textlength(ln, font=sf)
                draw.text(((W - tw) / 2, y + int(20 * S)), ln, font=sf, fill=soft)
                y += int(64 * S)
    else:
        if lineart:
            tint = tuple(round(a * 0.25 + p * 0.75) for a, p in zip(accent, _hex(theme["paper"])))
            _hatch_bar(draw, int(14 * S), H, accent, tint, _rng(index, "bar"), S)
        else:
            draw.rectangle((0, 0, int(14 * S), H), fill=accent)
        draw.text((mx, int(H * 0.043)), title[:90], font=_font(int(26 * S)), fill=soft)
        picture_here = picture is not None
        if landscape:
            text_w = int(W * (0.52 if picture_here else 0.9))
            top = int(H * 0.1)
            text_bottom = H - band - int(H * 0.06)
            pic_box = (int(W * 0.57), int(H * 0.21), int(W * 0.96), int(H * 0.74))
            cap_at = (int(W * 0.57), int(H * 0.77))
        else:
            text_w = W - 2 * mx
            top = int(H * 0.07)
            text_bottom = int(H * 0.6) if picture_here else H - band - int(H * 0.06)
            pic_box = (int(W * 0.1), int(H * 0.62), int(W * 0.9), int(H * 0.84))
            cap_at = (int(W * 0.1), int(H * 0.855))
        y = top
        heading = str(scene.get("heading") or "").strip()
        if heading:
            hfont, hlines, hsize = _fit(draw, [heading], [int(72 * S), int(64 * S), int(56 * S), int(48 * S)], text_w, int(H * 0.2), bold=True)
            for ln in hlines:
                draw.text((mx, y), ln, font=hfont, fill=ink)
                y += int(hsize * 1.3)
            y += int(26 * S)
            if lineart:
                _sketch_line(draw, (mx, y), (mx + min(text_w, int(420 * S)), y), accent, max(2, int(5 * S)), _rng(index, "rule"), 1.2 * S)
            else:
                draw.line((mx, y, mx + min(text_w, int(420 * S)), y), fill=accent, width=max(2, int(5 * S)))
            y += int(40 * S)
        bullets = [str(b).strip() for b in (scene.get("bullets") or []) if str(b).strip()][:MAX_BULLETS]
        if not bullets and scene.get("text"):
            bullets = [str(scene["text"]).strip()]
        shown = bullets[:max(0, visible)]
        if shown:
            bfont, wrapped, bsize = _fit(draw, [f"•  {b}" for b in shown], [int(44 * S), int(40 * S), int(36 * S), int(32 * S), int(28 * S)],
                                         text_w, max(120, text_bottom - y))
            for ln in wrapped:
                draw.text((mx, y), ln, font=bfont, fill=ink)
                y += int(bsize * 1.45)
        if picture_here:
            drawn = _picture_fit(picture, pic_box)
            if drawn is not None:
                px = pic_box[0] + (pic_box[2] - pic_box[0] - drawn.width) // 2
                py = pic_box[1] + (pic_box[3] - pic_box[1] - drawn.height) // 2
                frame = (px - 14, py - 14, px + drawn.width + 14, py + drawn.height + 14)
                if lineart:
                    draw.rectangle(frame, fill=card)
                    _sketch_box(draw, frame, soft, max(2, int(2 * S)), _rng(index, "frame"), 1.5 * S)
                else:
                    draw.rectangle(frame, fill=card, outline=line_c, width=2)
                img.paste(drawn, (px, py))
            caption = str(scene.get("caption") or scene.get("source") or "").strip()
            if caption:
                cf = _font(int(26 * S))
                cy = cap_at[1]
                for ln in _wrap(draw, caption, cf, W - cap_at[0] - mx)[:2]:
                    draw.text((cap_at[0], cy), ln, font=cf, fill=soft)
                    cy += int(36 * S)
    if band:
        draw.rectangle((0, H - band, W, H), fill=card)
        if lineart:
            _sketch_line(draw, (0, H - band), (W, H - band), soft, max(2, int(3 * S)), _rng(index, "band"), 1.2 * S)
        lines: list[tuple[str, Any, tuple[int, int, int]]] = []
        pfont = _font(int(32 * S))
        for ln in _wrap(draw, subtitle_lines[0], pfont, W - int(W * 0.12))[:2]:
            lines.append((ln, pfont, ink))
        if len(subtitle_lines) > 1:
            sfont = _font(int(26 * S))
            for ln in _wrap(draw, subtitle_lines[1], sfont, W - int(W * 0.12))[:1]:
                lines.append((ln, sfont, soft))
        sy = H - band + int(band * 0.14)
        for ln, f, colour in lines:
            tw = draw.textlength(ln, font=f)
            draw.text(((W - tw) / 2, sy), ln, font=f, fill=colour)
            sy += int(f.size * 1.38)
    draw.text((W - int(170 * S), H - int(48 * S)), f"{index + 1} / {total}", font=_font(int(24 * S)), fill=soft)
    return img


# ---- narration ------------------------------------------------------------------------------------------------------------

_SYNTH = r'''param([string]$TextFile, [string]$Voice, [string]$Out)
Add-Type -AssemblyName System.Speech
$text = [System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8)
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try { if ($Voice) { $s.SelectVoice($Voice) } } catch { }
$s.SetOutputToWaveFile($Out)
$s.Speak($text)
$s.Dispose()
'''


def _voice_for(text: str, voice: str) -> str | None:
    if voice == "none":
        return None
    if voice in ("", "auto"):
        return VOICES["zh"] if CJK.search(text or "") else VOICES["en"]
    if voice in VOICES:
        return VOICES[voice]
    return voice  # an installed voice's name


def _speak(text: str, out: Path, voice: str, work: Path) -> float | None:
    """Read `text` aloud into `out` with the Windows voice. Returns the length in seconds, or None when it cannot be done."""
    import sys

    if sys.platform != "win32" or not text.strip():
        return None
    script = work / "synth.ps1"
    if not script.exists():
        script.write_text(_SYNTH, encoding="utf-8")
    textfile = work / f"{out.stem}.txt"
    textfile.write_text(text, encoding="utf-8")
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-TextFile", str(textfile),
           "-Voice", _voice_for(text, voice) or "", "-Out", str(out)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not out.exists() or out.stat().st_size < 100:
        return None
    return wav_seconds(out)


class NarrationError(RuntimeError):
    """The online narration could not be made. The message gives the reason in words; it never contains the key or the service's reply."""


def _doubao_key() -> str | None:
    """The Doubao key the user saved in Settings → Connections → Video (encrypted on this computer). Only this plugin's own code reads it."""
    from biomni_ui.skills.plugins import capability_secret

    return capability_secret(PLUGIN_ID, "doubao_key")


def _saved_choices() -> dict[str, str]:
    """The drawing style, the narration engine and the Doubao voice the user chose in Settings. They are not parameters of make_video:
    the agent cannot choose the online voice, only the user can."""
    from biomni_ui.skills.plugins import plugin_settings

    saved = plugin_settings(PLUGIN_ID)
    style = str(saved.get("style", "classic"))
    engine = str(saved.get("voice_engine", "windows"))
    return {"style": style if style in STYLES else "classic",
            "voice_engine": engine if engine in VOICE_ENGINES else "windows",
            "doubao_voice": str(saved.get("doubao_voice", DEFAULT_DOUBAO_VOICE))}


def _speak_doubao(text: str, out: Path, work: Path, speaker: str, key: str) -> float:
    """Read a Chinese text with Doubao (豆包语音, seed-tts-2.0) into `out` (a 22.05 kHz mono WAV, silence trimmed). Returns its length
    in seconds. The text is sent to Volcengine: this runs only when the user has chosen the Doubao engine."""
    body = {"user": {"uid": "biomni-video"},
            "req_params": {"text": text, "speaker": speaker,
                           "audio_params": {"format": "mp3", "sample_rate": 44100, "speech_rate": 0}}}
    req = urllib.request.Request(DOUBAO_URL, data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "X-Api-Key": key, "X-Api-Resource-Id": DOUBAO_RESOURCE, "X-Api-Request-Id": str(uuid.uuid4()),
        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=DOUBAO_TIMEOUT) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        reply = e.read().decode("utf-8", "replace")
        if "45000030" in reply:
            raise NarrationError("this key has no access to the Doubao speech model yet; activate it in the Volcengine console") from None
        raise NarrationError(f"Doubao answered with HTTP {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        raise NarrationError(f"Doubao could not be reached ({type(e).__name__})") from None
    chunks: list[bytes] = []  # the answer is one JSON object per line; the audio comes in base64 pieces
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            raise NarrationError("Doubao sent an answer that could not be read") from None
        code = msg.get("code", (msg.get("header") or {}).get("code"))
        if msg.get("data"):
            chunks.append(base64.b64decode(msg["data"]))
        elif code not in (None, 0, 20000000):
            raise NarrationError(f"Doubao error {code}")
    if not chunks:
        raise NarrationError("Doubao returned no audio")
    ff = _ffmpeg()
    if not ff:
        raise NarrationError("ffmpeg is not available to convert the audio")
    mp3 = work / f"{out.stem}.mp3"
    mp3.write_bytes(b"".join(chunks))
    trim = ("silenceremove=start_periods=1:start_threshold=-50dB,"
            "areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse")
    try:
        _run([ff, "-y", "-loglevel", "error", "-i", str(mp3), "-af", trim, "-ac", "1", "-ar", "22050", str(out)])
    except (RuntimeError, subprocess.SubprocessError):
        raise NarrationError("the Doubao audio could not be converted") from None
    return wav_seconds(out)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _pad_wav(src: Path | None, dst: Path, seconds: float, rate: int = 22050) -> None:
    """A WAV of exactly `seconds`: the narration, then silence (or only silence when there is no narration)."""
    if src is not None:
        with wave.open(str(src), "rb") as r:
            params = r.getparams()
            data = r.readframes(r.getnframes())
    else:
        params = None
        data = b""
    rate = params.framerate if params else rate
    width = params.sampwidth if params else 2
    channels = params.nchannels if params else 1
    want = int(round(seconds * rate)) * width * channels
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes((data + b"\x00" * max(0, want - len(data)))[:want])


def ambient_wav(path: Path, seconds: float, rate: int = 22050) -> None:
    """A soft pad under the narration: a major chord with a slow swell, faded in and out. Made here, nothing downloaded."""
    import numpy as np

    n = max(1, int(seconds * rate))
    t = np.arange(n) / rate
    chord = sum(np.sin(2 * np.pi * f * t) for f in (130.81, 164.81, 196.0, 261.63)) / 4.0
    swell = 0.6 + 0.4 * np.sin(2 * np.pi * 0.07 * t)
    env = np.minimum(1.0, t / 2.0) * np.minimum(1.0, np.maximum(0.0, (seconds - t) / 2.0))
    sig = (0.18 * chord * swell * env * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(sig.tobytes())


# ---- encoding -------------------------------------------------------------------------------------------------------------

def _ffmpeg() -> str | None:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg")


def _run(args: list[str]) -> None:
    proc = subprocess.run(args, capture_output=True, text=True, timeout=1800, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + proc.stderr.strip()[-600:])


def _segment(ff: str, png: Path, audio: Path | None, start: float, seconds: float, fps: int, out: Path,
             fade_in: bool, fade_out: bool) -> None:
    """One still picture for `seconds`, with the narration from `start` (or silence), and fades at the ends of a scene."""
    vf = []
    if fade_in:
        vf.append("fade=t=in:st=0:d=0.4")
    if fade_out and seconds > 0.9:
        vf.append(f"fade=t=out:st={max(0.0, seconds - 0.4):.3f}:d=0.4")
    args = [ff, "-y", "-loop", "1", "-framerate", str(fps), "-i", str(png)]
    if audio is not None:
        args += ["-ss", f"{start:.3f}", "-i", str(audio)]
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono"]
    args += ["-t", f"{seconds:.3f}", "-map", "0:v", "-map", "1:a"]
    if vf:
        args += ["-vf", ",".join(vf)]
    args += ["-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps),
             "-c:a", "aac", "-b:a", "128k", "-ar", "22050", "-ac", "1", "-movflags", "+faststart", str(out)]
    _run(args)


def _join(ff: str, segments: list[Path], out: Path, work: Path) -> None:
    listing = work / "segments.txt"
    listing.write_text("".join(f"file '{s.as_posix()}'\n" for s in segments), encoding="utf-8")
    _run([ff, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out)])


def _mix_music(ff: str, video: Path, music: Path, seconds: float, out: Path) -> None:
    """The music under the narration: looped to the length of the video, at a low level, the picture copied as it is."""
    _run([ff, "-y", "-i", str(video), "-stream_loop", "-1", "-i", str(music), "-filter_complex",
          f"[1:a]volume={MUSIC_LEVEL},atrim=0:{seconds:.3f},asetpts=PTS-STARTPTS[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
          "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)])


def _chapters(ff: str, video: Path, chapters: list[tuple[float, float, str]], out: Path, work: Path) -> None:
    meta = work / "chapters.txt"
    lines = [";FFMETADATA1"]
    for start, end, title in chapters:
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}", f"END={int(end * 1000)}",
                  "title=" + title.replace("\n", " ").replace("=", " ").replace(";", " ").replace("#", " ")]
    meta.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _run([ff, "-y", "-i", str(video), "-i", str(meta), "-map_metadata", "1", "-map", "0", "-c", "copy", "-movflags", "+faststart", str(out)])


def _silent_mp4(frames: list[tuple[Image.Image, int]], size: tuple[int, int], fps: int, out: Path) -> None:
    """Without ffmpeg: the same pictures as a silent MP4 (OpenCV's MPEG-4 writer)."""
    import cv2
    import numpy as np

    writer = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    try:
        for img, count in frames:
            bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
            for _ in range(count):
                writer.write(bgr)
    finally:
        writer.release()


def _timecode(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _srt(entries: list[tuple[float, float, list[str]]]) -> str:
    return "".join(f"{i}\n{_timecode(a)} --> {_timecode(b)}\n" + "\n".join(lines) + "\n\n" for i, (a, b, lines) in enumerate(entries, 1))


# ---- the scenes -----------------------------------------------------------------------------------------------------------

def _scene_text(scene: dict[str, Any]) -> str:
    """What a scene says: its narration, or else its heading and bullets, read as they are."""
    if str(scene.get("narration") or "").strip():
        return str(scene["narration"]).strip()
    parts = [str(scene.get("heading") or "").strip()] + [str(b).strip() for b in (scene.get("bullets") or [])]
    if not any(parts) and scene.get("text"):
        parts = [str(scene["text"]).strip()]
    parts = [p.rstrip(".。") for p in parts if p]
    return ("。" if any(CJK.search(p) for p in parts) else ". ").join(parts)


def _timeline(scene: dict[str, Any], length: float, animate: bool) -> list[tuple[int, float, float]]:
    """(bullets visible, start inside the scene, duration): the bullets appear one by one when animate is on."""
    bullets = [str(b).strip() for b in (scene.get("bullets") or []) if str(b).strip()][:MAX_BULLETS]
    n = len(bullets) if bullets else 0
    if not animate or n == 0 or str(scene.get("kind") or "scene") != "scene":
        return [(n, 0.0, length)]
    first = min(REVEAL_SECONDS, length / (n + 2))
    rest = (length - first) / n
    out = [(0, 0.0, first)]
    t = first
    for k in range(1, n + 1):
        out.append((k, t, rest))
        t += rest
    return out


def _picture(folder: Path, image: str, notes: list[str], index: int) -> Path | None:
    if not image:
        return None
    cand = (folder / image) if not Path(image).is_absolute() else Path(image)
    if cand.is_file() and cand.suffix.lower() in IMAGE_EXTS:
        return cand
    notes.append(f"picture not found, scene {index + 1}: {image}")
    return None


def make_video(title: str, scenes: list[dict[str, Any]], filename: str = "", voice: str = "auto", subtitles: bool = True, fps: int = 25,
               resolution: str = "1080p", aspect: str = "16:9", theme: str = "lab", music: str = "none", bilingual: bool = False,
               chapters: bool = True, animate: bool = True) -> str:
    """Make an MP4 video from scenes: narration by the Windows voice (or Doubao, when the user has chosen it in Settings), subtitles,
    animated bullets, chapters and optional music. Returns the file names and what was done."""
    from biomni_ui.office import _default_name, _target

    if not isinstance(scenes, list) or not scenes:
        return "No scenes given: pass a list of {'heading', 'bullets', 'image', 'narration', 'seconds'} dicts."
    if len(scenes) > MAX_SCENES:
        return f"At most {MAX_SCENES} scenes per video; split a long talk into parts."
    fps = max(5, min(int(fps or 25), 30))
    voice = (voice or "auto").strip()
    choices = _saved_choices()
    style, voice_engine, doubao_voice = choices["style"], choices["voice_engine"], choices["doubao_voice"]
    size = frame_size(resolution, aspect)
    colours = load_theme(theme or "lab")
    out_mp4 = _target(filename, _default_name(title, "video"), ".mp4")
    srt_path = out_mp4.with_suffix(".srt")
    folder = Path(".").resolve()
    ff = _ffmpeg()
    notes: list[str] = []
    speaks = voice != "none"
    doubao_on = voice_engine == "doubao" and speaks
    key = _doubao_key() if doubao_on else None
    if doubao_on and not key:
        notes.append("Doubao narration is chosen but no key is saved (Settings → Connections → Video); the Windows voice was used.")
        doubao_on = False
    doubao_scenes = 0
    narration_missing = False
    had_voice = False
    with tempfile.TemporaryDirectory(prefix="biomni_video_") as tmp:
        work = Path(tmp)
        segments: list[tuple[Path, Path | None, float, float, bool, bool]] = []  # picture, audio, start, seconds, fade in, fade out
        frames: list[tuple[Image.Image, int]] = []  # the silent path, without ffmpeg
        entries: list[tuple[float, float, list[str]]] = []
        marks: list[tuple[float, float, str]] = []
        clock = 0.0
        for i, scene in enumerate(scenes):
            if not isinstance(scene, dict):
                return f"Scene {i + 1} is not a dict with heading, bullets or narration."
            text = _scene_text(scene)
            kind = str(scene.get("kind") or "scene")
            picture = _picture(folder, str(scene.get("image") or "").strip(), notes, i)
            spoken = None
            audio = None
            if speaks and text:
                wav_path = work / f"scene_{i + 1:03d}.wav"
                spoken = None
                if doubao_on and CJK.search(text):
                    try:
                        spoken = _speak_doubao(text, wav_path, work, doubao_voice, key)
                        doubao_scenes += 1
                    except NarrationError as e:
                        doubao_on = False  # from this scene on the Windows voice is used
                        notes.append(f"Doubao narration stopped at scene {i + 1} ({e}); the Windows voice was used from there on.")
                if spoken is None:
                    spoken = _speak(text, wav_path, voice, work)
                if spoken is not None:
                    audio = wav_path
                elif not narration_missing:
                    narration_missing = True
                    notes.append("the Windows voice is not available here, so the scenes without narration are silent")
            seconds = float(scene.get("seconds") or 0) or 0.0
            floor = 4.0 if kind in ("title", "end") else MIN_SCENE_SECONDS
            # with no voice, a scene stays long enough to read its text (about 8 characters a second)
            length = round(max(floor, seconds, (spoken or 0) + 0.6, len(text) / 8.0 if spoken is None else 0), 3)
            # a title or end card shows subtitles only when it has its own narration (its heading is already on the picture)
            has_words = bool(text) and (kind == "scene" or bool(str(scene.get("narration") or "").strip()))
            subtitle_lines = [text] if subtitles and has_words else []
            translation = str(scene.get("translation") or "").strip()
            if bilingual and translation and subtitle_lines:
                subtitle_lines.append(translation)
            if spoken is not None:
                had_voice = True
            # every scene gets a padded narration file (silence where there is no voice), so the silent fallback keeps the timing
            padded = work / f"scene_{i + 1:03d}_pad.wav"
            _pad_wav(audio, padded, length)
            audio = padded if spoken is not None else None
            steps = _timeline(scene, length, animate)
            for s, (visible, start, dur) in enumerate(steps):
                img = draw_frame(scene, colours, size, visible, subtitle_lines, i, len(scenes), title, picture, style)
                png = work / f"scene_{i + 1:03d}_{s:02d}.png"
                img.save(png)
                if ff:
                    segments.append((png, audio, start, dur, s == 0, s == len(steps) - 1))
                else:
                    frames.append((img, max(1, round(dur * fps))))
            if subtitle_lines:
                entries.append((clock, clock + length, subtitle_lines))
            if kind == "scene" and str(scene.get("heading") or "").strip():
                marks.append((clock, clock + length, str(scene["heading"]).strip()))
            clock += length
        total = clock
        narrated = had_voice
        music_note = ""
        if ff:
            parts = []
            for j, (png, audio, start, dur, fade_in, fade_out) in enumerate(segments):
                seg = work / f"seg_{j + 1:04d}.mp4"
                _segment(ff, png, audio, start, dur, fps, seg, fade_in, fade_out)
                parts.append(seg)
            current = work / "joined.mp4"
            _join(ff, parts, current, work)
            if music and music != "none":
                bed = None
                if music == "ambient":
                    bed = work / "ambient.wav"
                    ambient_wav(bed, total)
                else:
                    candidate = folder / music
                    if candidate.is_file() and candidate.suffix.lower() in MUSIC_EXTS:
                        bed = candidate
                    else:
                        notes.append(f"music file not found: {music}")
                if bed is not None:
                    mixed = work / "mixed.mp4"
                    _mix_music(ff, current, bed, total, mixed)
                    current = mixed
                    music_note = ", with music"
            if chapters and marks:
                marked = work / "chaptered.mp4"
                _chapters(ff, current, marks, marked, work)
                current = marked
                notes.append(f"chapters: {len(marks)}")
            shutil.copyfile(current, out_mp4)
            audio_note = ("narrated" + (f" (Doubao: {doubao_scenes} scenes)" if doubao_scenes else "") if narrated
                          else "silent (no narration)") + music_note
        else:
            _silent_mp4(frames, size, fps, out_mp4)
            audio_note = "silent (ffmpeg is not installed: install the imageio-ffmpeg package to add narration and music)"
            if had_voice:
                narration = out_mp4.with_suffix(".wav")
                pads = _scene_audio_list(work)
                with wave.open(str(pads[0]), "rb") as probe:
                    params = probe.getparams()
                with wave.open(str(narration), "wb") as w:
                    w.setparams(params)
                    for path in pads:
                        with wave.open(str(path), "rb") as src:
                            w.writeframes(src.readframes(src.getnframes()))
                notes.append(f"narration kept as {narration.name}")
        if subtitles and entries:
            srt_path.write_text(_srt(entries), encoding="utf-8")
    minutes, seconds_left = int(total // 60), int(total % 60)
    lines = [f"Video saved: {out_mp4.name} ({len(scenes)} scenes, {size[0]}x{size[1]}, {fps} fps, {minutes} min {seconds_left} s, "
             f"{audio_note}, theme {theme}, {style} style, animation {'on' if animate else 'off'})."]
    if subtitles and entries:
        lines.append(f"Subtitles: {srt_path.name}" + (" (two languages)." if bilingual else "."))
    lines += notes[:8]
    return " ".join(lines)


def _scene_audio_list(work: Path) -> list[Path | None]:
    """The padded narration of each scene in the work folder, in order (None where a scene has no narration)."""
    out: list[Path | None] = []
    for path in sorted(work.glob("scene_???_pad.wav")):
        out.append(path)
    return out


SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "make_video",
        "module": "biomni_plugin_video",
        "description": (
            "Make an MP4 video (H.264 with sound) from scenes: a heading, bullets that appear one by one, a picture (a figure PNG from make_chart or "
            "paper_figures, or any image in the task folder), a caption, a narration read aloud (the Windows voice, offline; or the Doubao voice, online, "
            "only when the user has chosen it in Settings; Chinese text uses a Chinese voice), subtitles on the picture and in an .srt file, chapters "
            "from the headings, optional background music, and a drawing style of 'classic' or 'lineart' (hand-drawn), both set in Settings. Scene kinds: 'scene' (default), "
            "'title' (title card) and 'end' (end card). Use it for a teaching video, a journal club or a group-meeting talk. Long talks take a few minutes."
        ),
        "required_parameters": [
            _p("title", "str", "Video title, shown small at the top of each scene"),
            _p("scenes", "list[dict]", "Scenes in order: {'kind', 'heading', 'bullets': [...], 'image': 'fig1.png', 'caption', 'narration', 'translation', 'seconds'}; "
                                        "all keys but one of heading or narration optional"),
        ],
        "optional_parameters": [
            _p("filename", "str", "File name without extension", ""),
            _p("voice", "str", "'auto' (Chinese or English voice by the text), 'zh', 'en', 'none' (silent), or an installed voice name", "auto"),
            _p("subtitles", "bool", "Burn the text into the picture and write an .srt file", True),
            _p("fps", "int", "Frames per second, 5 to 30", 25),
            _p("resolution", "str", "'720p', '1080p' or '2160p'", "1080p"),
            _p("aspect", "str", "'16:9' (slides), '9:16' (phone) or '1:1' (square)", "16:9"),
            _p("theme", "str", "A colour theme from the plugin's themes folder: 'lab', 'dark' or 'mono'", "lab"),
            _p("music", "str", "'none', 'ambient' (a soft pad made here) or the name of a WAV or MP3 file in the task folder", "none"),
            _p("bilingual", "bool", "Show each scene's 'translation' as a second subtitle line", False),
            _p("chapters", "bool", "Write chapters from the scene headings into the MP4", True),
            _p("animate", "bool", "Bullets appear one after another; scenes fade in and out", True),
        ],
    },
]
