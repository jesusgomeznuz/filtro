#!/usr/bin/env python3
"""
filtro.py — Descarga un video (o usa uno local), extrae frames y transcribe el audio.
Uso: python filtro.py <url_o_path> [--keep] [--model MODEL]

v3: youtube-transcript-api, faster-whisper, PySceneDetect
"""

import sys
import os
import subprocess
import tempfile
import shutil
import argparse
import glob
import json
import threading
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, HTTPServer

PROGRESS_FILE = "/tmp/filtro_progress.json"
PROGRESS_HTML = "/tmp/filtro_progress.html"
PROGRESS_PORT = 8765


def _start_progress_server():
    """Inicia un servidor HTTP local en /tmp para servir el HTML de progreso."""
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory="/tmp", **kwargs)
        def log_message(self, format, *args):
            pass  # Suprimir logs del servidor

    try:
        server = HTTPServer(("localhost", PROGRESS_PORT), Handler)
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
    except OSError:
        pass  # Puerto ya en uso (otra instancia corriendo)


def _write_progress(stage: str, overall_pct: int, detail: str = "", step_pct: int = -1, step_label: str = ""):
    """Escribe el estado actual a un JSON + HTML que se auto-refresca en el navegador."""
    data = {
        "stage": stage,
        "overall_pct": overall_pct,
        "detail": detail,
        "step_pct": step_pct,
        "step_label": step_label,
        "ts": datetime.now().strftime("%H:%M:%S"),
    }
    with open(PROGRESS_FILE, "w") as f:
        json.dump(data, f)

    overall_color = "#4ade80" if overall_pct == 100 else "#facc15" if overall_pct > 0 else "#94a3b8"

    if step_pct >= 0:
        step_color = "#4ade80" if step_pct == 100 else "#38bdf8"
        step_html = f"""
    <hr class="divider">
    <div class="section-label">{step_label or "Paso actual"}</div>
    <div class="bar-bg"><div class="bar" style="background:{step_color};width:{step_pct}%"></div></div>
    <div class="step-pct" style="color:{step_color}">{step_pct}%</div>"""
    else:
        step_html = ""

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta http-equiv="refresh" content="2">
  <title>Filtro — {stage}</title>
  <style>
    body {{ font-family: -apple-system, sans-serif; background: #0f172a; color: #e2e8f0;
            display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }}
    .card {{ background: #1e293b; border-radius: 16px; padding: 40px 48px; min-width: 460px; box-shadow: 0 20px 60px #0008; }}
    h1 {{ margin: 0 0 8px; font-size: 22px; color: #f8fafc; }}
    .stage {{ font-size: 15px; color: #94a3b8; margin-bottom: 20px; }}
    .section-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: #64748b; margin-bottom: 8px; }}
    .bar-bg {{ background: #334155; border-radius: 99px; height: 10px; overflow: hidden; margin-bottom: 6px; }}
    .bar {{ height: 10px; border-radius: 99px; transition: width .3s; }}
    .overall-pct {{ font-size: 38px; font-weight: 700; color: {overall_color}; margin: 6px 0 4px; }}
    .step-pct {{ font-size: 24px; font-weight: 600; margin: 6px 0 4px; }}
    .detail {{ font-size: 13px; color: #64748b; margin-top: 12px; }}
    .divider {{ border: none; border-top: 1px solid #334155; margin: 20px 0 16px; }}
    .ts {{ font-size: 11px; color: #475569; margin-top: 16px; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>🎬 Filtro</h1>
    <div class="stage">{stage}</div>
    <div class="section-label">Progreso general</div>
    <div class="bar-bg"><div class="bar" style="background:{overall_color};width:{overall_pct}%"></div></div>
    <div class="overall-pct">{overall_pct}%</div>{step_html}
    <div class="detail">{detail}</div>
    <div class="ts">Actualizado: {data['ts']} · Se refresca cada 2s · localhost:{PROGRESS_PORT}</div>
  </div>
</body>
</html>"""
    with open(PROGRESS_HTML, "w") as f:
        f.write(html)


def _open_progress_monitor():
    """Inicia servidor HTTP local para el monitor de progreso."""
    _start_progress_server()
    _write_progress("Iniciando…", 0)
    print(f"[filtro] Monitor: http://localhost:{PROGRESS_PORT}/filtro_progress.html", file=sys.stderr)


def get_duration(video_path: str) -> float:
    """Retorna la duración del video en segundos usando ffprobe."""
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            video_path,
        ],
        capture_output=True,
        text=True,
    )
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def is_local_path(source: str) -> bool:
    return not source.startswith(("http://", "https://"))


def detect_platform(url: str) -> str:
    if "instagram.com" in url:
        return "Instagram"
    elif "youtube.com" in url or "youtu.be" in url:
        return "YouTube"
    elif "tiktok.com" in url:
        return "TikTok"
    elif "twitter.com" in url or "x.com" in url:
        return "Twitter/X"
    return "Web"


def _yt_dlp_base_cmd() -> list:
    return ["yt-dlp", "--js-runtimes", f"node:/Users/jesus/.nvm/versions/node/v23.3.0/bin/node"]


def _needs_cookies(stderr: str) -> bool:
    """Detecta si yt-dlp falló por falta de autenticación."""
    signals = ["empty media response", "login required", "not logged in",
               "private", "cookies", "authentication"]
    low = stderr.lower()
    return any(s in low for s in signals)


def get_uploader(url: str) -> str:
    """Obtiene el nombre de usuario del creador via yt-dlp (sin descargar el video).
    Usa comandos mínimos sin --js-runtimes para evitar timeouts en metadata queries."""
    # Intento 1: yt-dlp directo sin --js-runtimes (mucho más rápido para metadata)
    try:
        result = subprocess.run(
            ["yt-dlp", "--print", "uploader", "--no-download", url],
            capture_output=True, text=True, timeout=15,
        )
        uploader = result.stdout.strip().split("\n")[0]
        if uploader and uploader.lower() not in ("none", "na", ""):
            return uploader
    except Exception:
        pass

    # Intento 2: con cookies de Chrome (Instagram requiere auth para metadata)
    try:
        result = subprocess.run(
            ["yt-dlp", "--cookies-from-browser", "chrome",
             "--print", "uploader", "--no-download", url],
            capture_output=True, text=True, timeout=30,
        )
        uploader = result.stdout.strip().split("\n")[0]
        if uploader and uploader.lower() not in ("none", "na", ""):
            return uploader
    except Exception:
        pass

    # Intento 3: uploader_id como fallback (con cookies)
    try:
        result = subprocess.run(
            ["yt-dlp", "--cookies-from-browser", "chrome",
             "--print", "uploader_id", "--no-download", url],
            capture_output=True, text=True, timeout=30,
        )
        uploader = result.stdout.strip().split("\n")[0]
        if uploader and uploader.lower() not in ("none", "na", ""):
            return uploader
    except Exception:
        pass

    return "desconocido"


IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}
VIDEO_EXTS = {'.mp4', '.mkv', '.webm', '.avi', '.mov', '.m4v', '.flv'}


def _classify_files(outdir: str) -> tuple[list[str], list[str]]:
    """Separa los archivos descargados en videos e imágenes (busca recursivo)."""
    all_files = glob.glob(os.path.join(outdir, "**", "*.*"), recursive=True)
    videos = sorted(f for f in all_files if os.path.splitext(f)[1].lower() in VIDEO_EXTS)
    images = sorted(f for f in all_files if os.path.splitext(f)[1].lower() in IMAGE_EXTS)
    return videos, images


def _try_gallery_dl(url: str, outdir: str, browser: str = "chrome") -> list[str]:
    """Intenta descargar imágenes con gallery-dl (para posts de solo imágenes de Instagram)."""
    gallery_dl_bin = os.path.join(os.path.dirname(sys.executable), "gallery-dl")
    if not os.path.exists(gallery_dl_bin):
        return []
    try:
        subprocess.run(
            [gallery_dl_bin, "--cookies-from-browser", browser, "-d", outdir, url],
            capture_output=True, text=True, timeout=60,
        )
        _, images = _classify_files(outdir)
        return images
    except Exception as e:
        print(f"[filtro] gallery-dl falló: {e}", file=sys.stderr)
        return []


def download_media(url: str, outdir: str, browser: str | None = None) -> tuple[str | None, list[str]]:
    """Descarga media (video o imágenes) con yt-dlp.
    Si yt-dlp no descarga nada (post de imágenes), cae a gallery-dl.
    Retorna (video_path, image_paths) — uno de los dos estará vacío."""
    out_template = os.path.join(outdir, "media.%(ext)s")
    _browser = browser or "chrome"

    def _run(extra_args: list) -> subprocess.CompletedProcess:
        return subprocess.run(
            _yt_dlp_base_cmd() + ["-o", out_template, "--progress", "--newline"] + extra_args + [url],
            capture_output=False, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, text=True, timeout=60,
        )

    # Intento 1: sin cookies
    _run([])
    videos, images = _classify_files(outdir)

    # Si no bajó nada, reintentar con cookies
    if not videos and not images:
        print(f"[filtro] Sin archivos descargados, reintentando con cookies de {_browser}...", file=sys.stderr)
        _run(["--cookies-from-browser", _browser])
        videos, images = _classify_files(outdir)

    # Si sigue sin bajar nada, intentar gallery-dl (para posts de solo imágenes)
    if not videos and not images:
        print(f"[filtro] Intentando gallery-dl para post de imágenes...", file=sys.stderr)
        images = _try_gallery_dl(url, outdir, browser=_browser)

    if not videos and not images:
        raise RuntimeError("No se pudo descargar el contenido (ni yt-dlp ni gallery-dl).")

    if videos:
        return videos[0], []
    return None, images


def extract_video_id(url: str) -> str | None:
    """Extrae el video ID de una URL de YouTube."""
    import re
    patterns = [
        r"(?:youtube\.com/watch\?v=|youtu\.be/|youtube\.com/shorts/)([a-zA-Z0-9_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def try_youtube_captions(url: str) -> str | None:
    """Intenta obtener captions MANUALES de YouTube.
    Solo usa captions creadas por humanos, nunca auto-generadas.
    Retorna None si no hay captions manuales → cae a Whisper."""
    video_id = extract_video_id(url)
    if not video_id:
        return None

    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        ytt_api = YouTubeTranscriptApi()

        transcript_list = ytt_api.list(video_id)
        # Solo captions manuales, nunca auto-generadas
        transcript = transcript_list.find_manually_created_transcript(["es", "en"])
        fetched = transcript.fetch()
        text = " ".join(snippet.text for snippet in fetched.snippets)
        return text.strip() if text.strip() else None
    except Exception as e:
        print(f"[filtro] Captions manuales no disponibles: {e}", file=sys.stderr)
        return None


def extract_frames_scene_detect(video_path: str, outdir: str) -> list[str]:
    """Extrae frames usando detección de escenas (PySceneDetect).
    Fallback a frames cada 10s si la detección no encuentra suficientes escenas."""
    try:
        from scenedetect import open_video, SceneManager
        from scenedetect.detectors import ContentDetector

        video = open_video(video_path)
        scene_manager = SceneManager()
        scene_manager.add_detector(ContentDetector(threshold=27.0))
        scene_manager.detect_scenes(video, show_progress=True)
        scene_list = scene_manager.get_scene_list()

        if len(scene_list) < 2:
            # Muy pocas escenas detectadas, usar fallback
            print("[filtro] Pocas escenas detectadas, usando frames cada 10s", file=sys.stderr)
            return extract_frames_interval(video_path, outdir)

        # Extraer un frame del medio de cada escena
        frames = []
        for i, (start, end) in enumerate(scene_list):
            mid_time = (start.get_seconds() + end.get_seconds()) / 2
            frame_path = os.path.join(outdir, f"frame_{i+1:04d}.jpg")
            subprocess.run(
                [
                    "ffmpeg", "-ss", f"{mid_time:.2f}",
                    "-i", video_path,
                    "-frames:v", "1",
                    "-q:v", "2",
                    frame_path,
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if os.path.exists(frame_path):
                frames.append(frame_path)

        # Si se generaron demasiados frames (>20), submuestrear
        if len(frames) > 20:
            step = len(frames) / 20
            selected = [frames[int(i * step)] for i in range(20)]
            # Borrar los no seleccionados
            for f in frames:
                if f not in selected:
                    os.remove(f)
            frames = selected

        print(f"[filtro] {len(frames)} frames por detección de escenas", file=sys.stderr)
        return frames

    except Exception as e:
        print(f"[filtro] Error en scene detect ({e}), usando fallback cada 10s", file=sys.stderr)
        return extract_frames_interval(video_path, outdir)


def extract_frames_interval(video_path: str, outdir: str, interval: int = 10) -> list[str]:
    """Extrae un frame cada `interval` segundos con ffmpeg (fallback)."""
    pattern = os.path.join(outdir, "frame_%04d.jpg")
    subprocess.run(
        [
            "ffmpeg", "-i", video_path,
            "-vf", f"fps=1/{interval}",
            "-q:v", "2",
            pattern,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return sorted(glob.glob(os.path.join(outdir, "frame_*.jpg")))


def _progress_bar(pct: int, width: int = 25) -> str:
    filled = int(width * pct / 100)
    return "█" * filled + "░" * (width - filled)


def transcribe_mlx_whisper(video_path: str, model_name: str = "large-v3-turbo", duration: float = 0) -> str:
    """Transcribe con mlx-whisper — optimizado para Apple Silicon (Neural Engine + GPU unificada)."""
    import mlx_whisper
    import re

    model_repo = f"mlx-community/whisper-{model_name}"
    print(f"[filtro] Cargando mlx-whisper ({model_name}) vía {model_repo}...", file=sys.stderr)
    _write_progress(f"Transcribiendo con MLX Whisper ({model_name})…", 25, step_pct=0, step_label=f"MLX Whisper ({model_name})")

    last_pct = [-1]

    class _StdoutCapture:
        """Parsea el verbose output de mlx-whisper para actualizar la barra de progreso."""
        def __init__(self):
            self._buf = ""

        def write(self, text):
            self._buf += text
            for match in re.finditer(r'\[\d+:\d+\.\d+ --> (\d+):(\d+\.\d+)\]', self._buf):
                end_sec = int(match.group(1)) * 60 + float(match.group(2))
                if duration > 0:
                    pct = min(int(end_sec / duration * 100), 99)
                    if pct > last_pct[0]:
                        bar = _progress_bar(pct)
                        print(f"\r[filtro] MLX Whisper [{bar}] {pct:3d}%", end="", file=sys.stderr)
                        html_pct = 25 + int(pct * 0.45)
                        _write_progress(
                            f"Transcribiendo con MLX Whisper ({model_name})…",
                            html_pct,
                            step_pct=pct,
                            step_label=f"MLX Whisper ({model_name})",
                        )
                        last_pct[0] = pct
            # Mantener solo el texto después del último match para no re-procesar
            matches = list(re.finditer(r'\[.*?\]', self._buf))
            if matches:
                self._buf = self._buf[matches[-1].end():]
            return len(text)

        def flush(self):
            pass

    old_stdout = sys.stdout
    sys.stdout = _StdoutCapture()
    try:
        result = mlx_whisper.transcribe(video_path, path_or_hf_repo=model_repo, verbose=True)
    finally:
        sys.stdout = old_stdout

    print(f"\r[filtro] MLX Whisper [{_progress_bar(100)}] 100% ✓", file=sys.stderr)
    return " ".join(seg["text"].strip() for seg in result["segments"])


def transcribe_faster_whisper(video_path: str, model_name: str = "large-v3-turbo") -> str:
    """Transcribe el audio usando faster-whisper con barra de progreso."""
    try:
        from faster_whisper import WhisperModel

        print(f"[filtro] Cargando modelo {model_name}...", file=sys.stderr)
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
        segments, info = model.transcribe(video_path, beam_size=5)
        print(f"[filtro] Idioma: {info.language} ({info.language_probability:.0%}) · duración: {info.duration:.0f}s", file=sys.stderr)
        # Mostrar barra de Whisper desde 0% inmediatamente
        _write_progress(f"Transcribiendo con Whisper ({model_name})…", 25, step_pct=0, step_label=f"Whisper ({model_name})")

        texts = []
        last_pct = -1
        for segment in segments:
            texts.append(segment.text.strip())
            if info.duration > 0:
                pct = min(int(segment.end / info.duration * 100), 100)
                if pct > last_pct:
                    bar = _progress_bar(pct)
                    print(f"\r[filtro] Transcribiendo [{bar}] {pct:3d}%", end="", file=sys.stderr)
                    # Mapear 0-100% de whisper a 25-70% del flujo total
                    html_pct = 25 + int(pct * 0.45)
                    _write_progress(
                        f"Transcribiendo con Whisper ({model_name})…",
                        html_pct,
                        step_pct=pct,
                        step_label=f"Whisper ({model_name})",
                    )
                    last_pct = pct
        print(f"\r[filtro] Transcribiendo [{_progress_bar(100)}] 100% ✓", file=sys.stderr)

        return " ".join(texts).strip()
    except Exception as e:
        print(f"\n[filtro] Error en faster-whisper: {e}", file=sys.stderr)
        return transcribe_openai_whisper(video_path, model_name="base")


def transcribe_openai_whisper(video_path: str, model_name: str = "base") -> str:
    """Fallback: transcribe con openai-whisper."""
    try:
        import whisper
    except ImportError:
        return "[whisper no instalado]"

    model = whisper.load_model(model_name)
    result = model.transcribe(video_path)
    return result["text"].strip()


def save_output(content: str, source: str) -> str:
    """Guarda el output en /filtro/outputs/ para sobrevivir reconexiones del webterm-tunnel."""
    outputs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
    os.makedirs(outputs_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    filepath = os.path.join(outputs_dir, f"{timestamp}.txt")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(f"FUENTE: {source}\n")
        f.write(f"FECHA: {datetime.now().isoformat()}\n\n")
        f.write(content)
    return filepath


def main():
    parser = argparse.ArgumentParser(description="Filtro: analiza un video para Claude.")
    parser.add_argument("source", nargs="?", help="URL del video o path local.")
    parser.add_argument("--paste", action="store_true", help="Leer la URL desde el portapapeles (pbpaste).")
    parser.add_argument("--keep", action="store_true", help="Conservar archivos temporales.")
    parser.add_argument("--model", default=None, help="Modelo Whisper (default: large-v3-turbo)")
    parser.add_argument("--no-scenes", action="store_true", help="Desactivar detección de escenas, usar frames cada 10s")
    parser.add_argument("--interval", type=int, default=10, help="Segundos entre frames si se usa --no-scenes (default: 10)")
    parser.add_argument("--browser", default=None, help="Browser para cookies si el video requiere auth (chrome/safari/firefox)")
    args = parser.parse_args()

    if args.paste:
        result = subprocess.run(["pbpaste"], capture_output=True, text=True)
        args.source = result.stdout.strip()
        if not args.source:
            print("Error: el portapapeles está vacío.", file=sys.stderr)
            sys.exit(1)
        print(f"[filtro] URL desde portapapeles: {args.source}", file=sys.stderr)
    elif not args.source:
        parser.error("Se requiere una URL, un path local, o usar --paste.")

    local = is_local_path(args.source)
    tmpdir = tempfile.mkdtemp(prefix="filtro_")
    _open_progress_monitor()

    try:
        if local:
            if not os.path.exists(args.source):
                print(f"Error: no existe el archivo '{args.source}'", file=sys.stderr)
                sys.exit(1)
            video_path = args.source
            uploader = "local"
            platform = "local"
            print(f"[filtro] Usando archivo local: {video_path}", file=sys.stderr)
            _write_progress("Archivo local cargado", 10)
        else:
            platform = detect_platform(args.source)
            print(f"[filtro] Obteniendo info del creador...", file=sys.stderr)
            _write_progress("Obteniendo info del creador…", 5)
            uploader = get_uploader(args.source)
            print(f"[filtro] Creador: @{uploader} ({platform})", file=sys.stderr)
            print(f"[filtro] Descargando media...", file=sys.stderr)
            _write_progress(f"Descargando media…", 10, f"@{uploader} · {platform}")
            video_path, image_paths = download_media(args.source, tmpdir, browser=args.browser)

        # === RAMA IMAGEN (post de fotos, carrusel) ===
        if not local and video_path is None:
            # Si yt-dlp no pudo obtener el uploader, intentar extraerlo del path de gallery-dl
            # (gallery-dl guarda en .../instagram/<username>/archivo.jpg)
            if uploader == "desconocido" and image_paths:
                parts = image_paths[0].replace("\\", "/").split("/")
                try:
                    ig_idx = parts.index("instagram")
                    uploader = parts[ig_idx + 1]
                    print(f"[filtro] Creador detectado via gallery-dl: @{uploader}", file=sys.stderr)
                except (ValueError, IndexError):
                    pass
            print(f"[filtro] Post de imágenes: {len(image_paths)} foto(s)", file=sys.stderr)
            _write_progress("Post de imágenes ✓", 90, f"{len(image_paths)} imágenes")
            lines = [
                "TIPO: imagen",
                f"IMÁGENES: {len(image_paths)}",
                f"USUARIO: @{uploader}",
                f"PLATAFORMA: {platform}",
                "",
                "IMÁGENES:",
            ]
            lines += image_paths if image_paths else ["[sin imágenes descargadas]"]
            output_text = "\n".join(lines)
            saved_path = save_output(output_text, args.source)
            print(f"[filtro] Output guardado en: {saved_path}", file=sys.stderr)
            _write_progress("Listo ✓ — Claude analiza ahora", 100, f"Guardado en {os.path.basename(saved_path)}")
            print(output_text)
            return

        # === RAMA VIDEO ===
        # Auto-detect duración → modelo y flujo
        duration = get_duration(video_path)
        is_long = duration >= 300  # ≥5 min = educativo/largo
        video_type = "largo (≥5min)" if is_long else "corto (<5min)"
        print(f"[filtro] Duración: {duration:.0f}s → {video_type}", file=sys.stderr)
        _write_progress("Video descargado", 20, f"{duration:.0f}s · {video_type}")

        # === TRANSCRIPCIÓN ===
        transcript = None
        transcript_source = None

        # YouTube: intentar captions primero (gratis, instantáneo)
        if not local and platform == "YouTube":
            print("[filtro] Intentando captions de YouTube...", file=sys.stderr)
            _write_progress("Buscando captions de YouTube…", 25)
            transcript = try_youtube_captions(args.source)
            if transcript:
                transcript_source = "captions"
                print("[filtro] ✓ Captions obtenidas de YouTube", file=sys.stderr)
                _write_progress("Captions obtenidas ✓", 60)

        # Fallback: mlx-whisper (Apple Silicon) → faster-whisper (CPU)
        if not transcript:
            whisper_model = args.model or "large-v3-turbo"
            try:
                print(f"[filtro] Transcribiendo con mlx-whisper ({whisper_model})...", file=sys.stderr)
                transcript = transcribe_mlx_whisper(video_path, model_name=whisper_model, duration=duration)
                transcript_source = f"mlx-whisper ({whisper_model})"
            except Exception as e:
                print(f"\n[filtro] mlx-whisper falló ({e}), usando faster-whisper como fallback...", file=sys.stderr)
                _write_progress(f"Transcribiendo con Whisper ({whisper_model})…", 25, f"Duración: {duration:.0f}s")
                transcript = transcribe_faster_whisper(video_path, model_name=whisper_model)
                transcript_source = f"faster-whisper ({whisper_model})"
            _write_progress("Transcripción completa ✓", 70)

        # === FRAMES ===
        if args.no_scenes:
            print(f"[filtro] Extrayendo frames (1 cada {args.interval}s)...", file=sys.stderr)
            _write_progress("Extrayendo frames…", 75)
            frames = extract_frames_interval(video_path, tmpdir, interval=args.interval)
        else:
            print("[filtro] Detectando escenas para frames...", file=sys.stderr)
            _write_progress("Detectando escenas…", 75)
            frames = extract_frames_scene_detect(video_path, tmpdir)
        _write_progress("Frames extraídos ✓", 90, f"{len(frames)} frames")

        # Construir output
        lines = [
            f"TIPO: {video_type}",
            f"DURACIÓN: {duration:.0f}s",
            f"USUARIO: @{uploader}",
            f"PLATAFORMA: {platform}",
            f"TRANSCRIPCIÓN_FUENTE: {transcript_source}",
            "",
            "TRANSCRIPCIÓN:",
            transcript if transcript else "[sin audio detectado]",
            "",
            "FRAMES:",
        ]
        lines += frames if frames else ["[sin frames extraídos]"]
        output_text = "\n".join(lines)

        # Guardar a disco antes de imprimir (persistencia ante reconexiones)
        saved_path = save_output(output_text, args.source)
        print(f"[filtro] Output guardado en: {saved_path}", file=sys.stderr)
        _write_progress("Listo ✓ — Claude analiza ahora", 100, f"Guardado en {os.path.basename(saved_path)}")

        print(output_text)

    finally:
        if not args.keep:
            shutil.rmtree(tmpdir, ignore_errors=True)
        else:
            print(f"\n[filtro] Archivos temporales en: {tmpdir}", file=sys.stderr)


if __name__ == "__main__":
    main()
