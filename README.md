# Filtro

CLI que descarga un video (o usa uno local), extrae frames clave y transcribe el audio — para que Claude evalúe si el contenido tiene valor real o es ruido.

## Flujo

```
URL / path local
       │
       ▼
  Detectar plataforma + creador (yt-dlp)
       │
       ▼
  Descargar media
  ├── Video → continúa al flujo principal
  └── Solo imágenes (carrusel) → imprime paths y termina
       │
       ▼
  Detectar duración
  ├── < 5 min → "corto" (reel/short)
  └── ≥ 5 min → "largo" (educativo)
       │
       ▼
  Transcripción
  ├── YouTube → captions manuales (gratis, instantáneo)
  │   └── si no hay → mlx-whisper / faster-whisper
  └── Instagram / otros → mlx-whisper / faster-whisper
       │
       ▼
  Extraer frames
  ├── Default: detección de escenas (PySceneDetect)
  └── --no-scenes: 1 frame cada 10s (ffmpeg)
       │
       ▼
  Output a stdout + guardado en outputs/YYYY-MM-DD_HH-MM-SS.txt
```

## Uso

```bash
# URL remota
python filtro.py "https://www.instagram.com/reel/..." --keep

# Archivo local
python filtro.py /ruta/al/video.mp4 --keep

# Desde portapapeles (iPhone)
python filtro.py --paste --keep
```

### Flags

| Flag | Descripción |
|------|-------------|
| `--keep` | Conserva frames y video temporal en `/tmp/filtro_*` |
| `--paste` | Lee la URL desde el portapapeles (`pbpaste`) |
| `--model MODEL` | Fuerza un modelo Whisper (default: `large-v3-turbo`) |
| `--no-scenes` | Frames cada 10s en lugar de detección de escenas |
| `--interval N` | Segundos entre frames con `--no-scenes` (default: 10) |
| `--browser BROWSER` | Browser para cookies si el video requiere auth |

## Output

```
TIPO: corto (<5min)
DURACIÓN: 62s
USUARIO: @nombre_del_creador
PLATAFORMA: Instagram
TRANSCRIPCIÓN_FUENTE: mlx-whisper (large-v3-turbo)

TRANSCRIPCIÓN:
<texto del audio>

FRAMES:
/tmp/filtro_xxx/frame_0001.jpg
/tmp/filtro_xxx/frame_0002.jpg
...
```

El output también se guarda en `outputs/` para sobrevivir reconexiones.

## Monitor de progreso

Al correr, el script levanta un servidor local en `http://localhost:8765/filtro_progress.html` con una barra de progreso visual que se auto-refresca cada 2 segundos.

## Dependencias principales

- `yt-dlp` — descarga de video
- `mlx-whisper` / `faster-whisper` — transcripción de audio
- `youtube-transcript-api` — captions de YouTube
- `PySceneDetect` — detección de escenas
- `ffmpeg` — extracción de frames y duración
- `gallery-dl` — fallback para posts de solo imágenes (Instagram)
