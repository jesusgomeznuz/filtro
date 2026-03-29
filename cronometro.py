#!/usr/bin/env python3
"""
cronometro.py — Transcribe un audio con timestamps para análisis de distribución de tiempo.
Herramienta auxiliar de Filtro, no la modifica.

Uso:
  python cronometro.py <audio_path> [--title "Sábado Santo"] [--model large-v3-turbo]

El output (transcripción con timestamps) va a stdout para que Claude Code lo analice,
igual que filtro.py. No requiere API key.
"""

import sys
import os
import argparse
from datetime import datetime


def fmt_time(seconds: float) -> str:
    m = int(seconds) // 60
    s = int(seconds) % 60
    return f"{m:02d}:{s:02d}"


def transcribe_with_timestamps(audio_path: str, model_name: str = "large-v3-turbo") -> list[dict]:
    """
    Transcribe el audio y retorna lista de segmentos con timestamps.
    Intenta mlx-whisper (Apple Silicon) primero; cae a faster-whisper si falla.
    Retorna lista de dicts: [{"start": float, "end": float, "text": str}, ...]
    """
    # --- mlx-whisper (Neural Engine, más rápido en Apple Silicon) ---
    try:
        import mlx_whisper
        model_repo = f"mlx-community/whisper-{model_name}"
        print(f"[cronometro] mlx-whisper ({model_name})...", file=sys.stderr)
        result = mlx_whisper.transcribe(audio_path, path_or_hf_repo=model_repo, verbose=False)
        segments = []
        for seg in result.get("segments", []):
            segments.append({
                "start": float(seg.get("start", 0)),
                "end": float(seg.get("end", 0)),
                "text": seg.get("text", "").strip(),
            })
        if segments:
            print(f"[cronometro] ✓ {len(segments)} segmentos", file=sys.stderr)
            return segments
    except Exception as e:
        print(f"[cronometro] mlx-whisper falló ({e}), usando faster-whisper...", file=sys.stderr)

    # --- faster-whisper (CPU fallback) ---
    from faster_whisper import WhisperModel
    print(f"[cronometro] faster-whisper ({model_name})...", file=sys.stderr)
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    fw_segments, info = model.transcribe(audio_path, beam_size=5)
    print(f"[cronometro] Idioma: {info.language} · duración: {info.duration:.0f}s", file=sys.stderr)

    segments = []
    for seg in fw_segments:
        segments.append({
            "start": float(seg.start),
            "end": float(seg.end),
            "text": seg.text.strip(),
        })
        print(f"\r[cronometro] Procesando... {fmt_time(seg.end)}", end="", file=sys.stderr)
    print("", file=sys.stderr)
    print(f"[cronometro] ✓ {len(segments)} segmentos", file=sys.stderr)
    return segments


def build_timestamped_transcript(segments: list[dict]) -> str:
    lines = []
    for seg in segments:
        start = fmt_time(seg["start"])
        end = fmt_time(seg["end"])
        lines.append(f"[{start} – {end}] {seg['text']}")
    return "\n".join(lines)


def save_output(content: str, title: str) -> str:
    outputs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
    os.makedirs(outputs_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    slug = title.replace(" ", "_")[:40] if title else "cronometro"
    slug = "".join(c for c in slug if c.isalnum() or c in "_-")
    filepath = os.path.join(outputs_dir, f"{timestamp}_{slug}.txt")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return filepath


def main():
    parser = argparse.ArgumentParser(
        description="Cronómetro: transcribe audio con timestamps para análisis de tiempo por sección."
    )
    parser.add_argument("audio", help="Path al archivo de audio (mp3, wav, m4a, ogg, etc.)")
    parser.add_argument(
        "--title", default="", help="Título o tema de la grabación (ej. 'Sábado Santo')"
    )
    parser.add_argument(
        "--model",
        default="large-v3-turbo",
        help="Modelo Whisper a usar (default: large-v3-turbo)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="No guardar el output en filtro/outputs/",
    )
    args = parser.parse_args()

    if not os.path.exists(args.audio):
        print(f"Error: no existe el archivo '{args.audio}'", file=sys.stderr)
        sys.exit(1)

    segments = transcribe_with_timestamps(args.audio, model_name=args.model)
    if not segments:
        print("Error: la transcripción no produjo segmentos.", file=sys.stderr)
        sys.exit(1)

    total_duration = segments[-1]["end"]
    transcript = build_timestamped_transcript(segments)

    label = args.title or os.path.basename(args.audio)
    output_lines = [
        f"TÍTULO: {label}",
        f"DURACIÓN: {fmt_time(total_duration)} ({total_duration:.0f}s)",
        f"SEGMENTOS: {len(segments)}",
        "",
        "TRANSCRIPCIÓN CON TIMESTAMPS:",
        transcript,
    ]
    output = "\n".join(output_lines)

    print(output)

    if not args.no_save:
        path = save_output(output, args.title or label)
        print(f"\n[cronometro] Guardado en: {path}", file=sys.stderr)


if __name__ == "__main__":
    main()
