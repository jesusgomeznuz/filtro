# Filtro

Herramienta CLI que descarga un video (o usa uno local), extrae frames clave y transcribe el audio, entregándole todo a Claude para que evalúe si el contenido tiene valor real o es ruido.

## Contexto del desarrollador

Al terminar una sesión de análisis, actualizar `~/Documents/Obsidian Vault/_Estado actual.md` con un resumen de lo que se analizó (cuántos videos, qué temas, qué se agregó a Ideas-tracker o Apologética) — ese archivo es el puente entre sesiones de Claude Code.

## Idioma y tono

Jesús es mexicano, del norte de México. Hablarle siempre con **tú/eres**, nunca vos/sos. Acoplarse a su estilo de hablar, no al del creador del video analizado.

## Comando exacto

```bash
/Users/jesus/miniconda3/envs/filtro/bin/python /Users/jesus/filtro/filtro.py "URL_O_PATH" --keep
```

- Usar **siempre ruta absoluta** del Python del entorno conda `filtro`.
- `--keep` para conservar frames y poder leerlos con la herramienta Read.
- Para pegar desde portapapeles (típico desde iPhone): agregar `--paste` en lugar de la URL.

## Flujo automático por duración y plataforma

El script detecta la duración y la plataforma:

| Duración | Tipo | Transcripción | Flujo de análisis |
|----------|------|---------------|-------------------|
| < 5 min  | corto (reel/short) | faster-whisper large-v3-turbo | Ruido vs valor |
| ≥ 5 min  | largo (educativo) | faster-whisper large-v3-turbo | Resumen + ¿vale la pena verlo? |

**YouTube**: intenta captions manuales primero (gratis, instantáneo). Nunca usa auto-generadas. Si no hay manuales, cae a faster-whisper.
**Instagram/otros**: faster-whisper directamente.

Se puede forzar el modelo Whisper con `--model <modelo>`.
Se puede desactivar detección de escenas con `--no-scenes` (usa frames cada 10s como antes).

## Fuentes soportadas

- URL de Instagram, YouTube, u otro sitio (vía yt-dlp)
- Path local en disco: `filtro.py /ruta/al/video.mp4`

## Output esperado (stdout)

```
TIPO: corto (<5min)
DURACIÓN: 62s
USUARIO: @nombre_del_creador
PLATAFORMA: Instagram
TRANSCRIPCIÓN_FUENTE: captions | faster-whisper (large-v3-turbo)

TRANSCRIPCIÓN:
<texto del audio>

FRAMES:
/tmp/filtro_xxx/frame_0001.jpg
/tmp/filtro_xxx/frame_0002.jpg
...
```

El output también se guarda automáticamente en `/Users/jesus/filtro/outputs/YYYY-MM-DD_HH-MM-SS.txt` para sobrevivir reconexiones del webterm-tunnel.

## Cómo analizar — flujo completo (autónomo)

1. Ejecutar el script con `--keep`
2. Leer los frames con la herramienta Read
3. Leer la transcripción del stdout (incluye USUARIO y PLATAFORMA)
4. **Evaluar con los criterios de abajo**
5. **Guardar siempre** el análisis en `/Users/jesus/filtro/outputs/YYYY-MM-DD_HH-MM-SS_analisis.md` (mismo timestamp que el .txt del script) con: nombre del video, URL, usuario, análisis completo, síntesis de valor
6. **Actualizar siempre** el creator_tracker (ver sección abajo), sin preguntar
7. **Decidir destino según contenido:**
   - Contenido **tech** con valor (🟢) → agregar al Ideas-tracker del vault automáticamente, sin preguntar
   - Contenido **teológico/apologético** con valor (🟢) → dos pasos:
     1. Guardar captura en subcarpeta por canal: `/Users/jesus/Documents/Obsidian Vault/Apologética/Capturas/@NombreDelCanal/Tema principal - YYYY-MM-DD.md`. Crear la carpeta `@NombreDelCanal/` si no existe. El nombre del archivo debe ser el tema central, no el título literal del video.
     2. **Actualizar el Cerebro del creador** en `Apologética/Cerebros/@NombreDelCanal/`:
        - Añadir línea `**Cerebro:** [[Doctrina Nuclear]]` al inicio de la captura (las doctrinas que cubre el video)
        - Si la doctrina nuclear ya existe en `Doctrinas/` → incrementar `capturas:` en el frontmatter y agregar la captura a "Capturas relacionadas"
        - Si la doctrina nuclear NO existe aún → crear el nodo en `Doctrinas/` con la plantilla estándar (ver estructura en `Cerebros/@Santiago/Doctrinas/`)
        - Si el video introduce argumentos nuevos no documentados → crear el argumento en `Argumentos/` con `← [[Doctrina Nuclear]]` y enlazarlo desde el nodo nuclear
        - Si hay versículos nuevos clave → crear en `Versículos/`
        - Si el creador NO tiene carpeta en `Cerebros/` aún → crearla con `_índice.md` antes de continuar
   - **Ruido (🔴)** → solo guardar el archivo de análisis, no agregar a ningún tracker
9. **Presentar el resultado a Jesús** — un resumen breve de qué se encontró y qué se hizo; si el creador acaba de llegar a 5 🔴, mencionarlo explícitamente

Ideas-tracker path: `/Users/jesus/Documents/Obsidian Vault/Ideas-tracker.md`

## Memoria y conversación

Comentarios que Jesús haga en conversación sobre un creador (ej. "es buen canal", "me gusta") **no se guardan en memoria** y no influyen en análisis futuros. El único registro de reputación de un creador es el creator_tracker, que se alimenta exclusivamente del resultado de cada análisis. Evaluar siempre el contenido por sus propios méritos.

## Creator Tracker

Path: `/Users/jesus/filtro/creator_tracker.md`

Después de cada análisis, actualizar la tabla con el resultado del creador del video:

- Si el usuario es `local` o `desconocido`, no actualizar el tracker.
- Buscar si el usuario ya existe en la tabla. Si existe, incrementar el contador correspondiente (🔴, 🟢 o ⚠️) y recalcular Total.
- Si no existe, agregar una fila nueva.
- Calcular Estado:
  - Si 🔴 Ruido ≥ 5 → `🚫 BLOQUEAR`
  - Si no → `OK`
- Si el creador llega exactamente a 5 🔴 con este video → mencionarlo a Jesús para que lo bloquee en la app.

## Criterios de evaluación

### Contexto de Jesús

- Stack: Rust, Python, Claude API, Axum, SQLite, Fly.io, RPi4, ESP32
- Ubicación: Nuevo Laredo, México — presupuesto real, no el de un dev de SF
- Proyectos activos: Máquina expendedora, Fini App, Kaelus, Filtro
- Ya usa y le funcionan: Claude Code, Obsidian, conda, yt-dlp, whisper

**Detalle de proyectos activos** (evaluar relevancia por proyecto, no solo por stack global):
- **Máquina expendedora**: tiene frontend web — herramientas de diseño/UI web son relevantes aquí
- **Fini App**: app móvil en exploración; hay boom de lanzamientos de apps por IA, así que el mercado está saturándose. Videos relevantes: validación de idea, diferenciación en mercado saturado, estrategias de lanzamiento, UI/UX para apps móviles, monetización con presupuesto bajo
- **Kaelus**: proyecto en desarrollo (contexto limitado — evaluar con criterios generales)
- **Filtro**: esta misma herramienta

### Señales de ruido 🔴

- Especulación sin demo real ni caso de uso concreto
- Hype desproporcionado a la utilidad actual ("va a cambiar todo")
- Herramienta irrelevante para el stack (ej. solo para JS devs)
- Repite cosas que Jesús ya sabe o ya usa

### CTA ≠ Ruido automáticamente

Un video con call to action ("comenta X para el link") NO es ruido por tener CTA. Evaluar siempre el **recurso o contenido detrás** del CTA de forma independiente:

- Si el recurso es real, verificable y tiene valor → **extraer el valor, ignorar el CTA, agregar a Ideas-tracker**
- Si el video solo tiene CTA sin ningún contenido sustancial → 🔴 Ruido
- El CTA es una táctica del creador, no una señal de calidad del contenido

**Patrón de creador puro CTA / bajo valor:** cuando un creador consistentemente da solo buzzwords, no muestra demos, no enlaza recursos verificables, y todo termina en "comenta para el link" → identificarlo como patrón en el tracker. Maven es el ejemplo: 3 videos, todos superficiales, ningún recurso verificable mostrado.

### Advertencia amarilla ⚠️

- Paywall alto sin prueba de valor previa (no es descarte, pero mencionarlo)
- Herramienta en beta muy temprana o sin comunidad
- Requiere infra cara (ej. GPUs, créditos cloud caros)

### Señales de valor 🟢

- Demo concreto que resuelve algo que Jesús ya enfrenta
- Open source o costo bajo, compatible con el stack
- Concepto que amplía comprensión real aunque no aplique hoy
- Ya funciona en producción para alguien con contexto similar

### Criterios específicos para videos de Fini App

Jesús va a mandar videos sobre apps móviles. Hay dos ejes de valor:

**Eje 1 — Validación de idea / mercado:**
- 🟢 Valor: frameworks concretos para validar demanda antes de construir, métodos para encontrar diferenciación en mercado saturado, casos reales de apps que sobrevivieron el boom de IA
- 🔴 Ruido: "lanza rápido y ve qué pasa" sin metodología, hype sobre el tamaño del mercado sin criterio de nicho, consejos genéricos de startup que no aplican con presupuesto de Nuevo Laredo

**Eje 2 — Cómo lanzar / construir la app:**
- 🟢 Valor: estrategias de ASO (App Store Optimization) accionables, UI/UX para apps móviles con demos reales, monetización con presupuesto bajo, distribución sin publicidad pagada cara, herramientas compatibles con el stack (Python/Rust/Claude API)
- 🔴 Ruido: consejos que asumen presupuesto de marketing alto, herramientas de no-code que no encajan con el stack, "secretos" sin evidencia de que funcionen

## Análisis por tipo de video

### Corto (reel, <5 min)
Incluir en el archivo de análisis:
- ¿Qué propone? (1-2 líneas)
- ¿Ruido o valor? ¿Por qué?
- ¿Hay advertencias amarillas?
- Síntesis de valor (si aplica): qué recordar y por qué importa para el stack de Jesús

### Largo (educativo, ≥5 min)
Incluir en el archivo de análisis:
- ¿De qué trata? (resumen en 3-5 puntos)
- ¿Vale la pena verlo completo? ¿Por qué? (ser explícito: "vale la pena por X" o "no lo veas, porque Y")
- ¿Hay algo nuevo respecto a lo que ya sabe?
- ¿Hay partes específicas que saltar o priorizar?

**Si Jesús menciona que ya vio el video:** agregar una nota al inicio del análisis: "Video ya visto. Este análisis es para referencia y organización."

**Sección Pendientes:** Si en el video aparece un dato, argumento o fuente que merece investigación adicional, agregar una sección `## Pendientes` al final de la captura (si aplica) con bullets accionables. Esto aplica especialmente a capturas teológicas guardadas en Obsidian.

## Timestamps de frames

Con `--no-scenes`: Frame `frame_0001` = ~10s, `frame_0002` = ~20s, `frame_000N` = ~N×10s.
Con detección de escenas (default): los frames corresponden a puntos medios de cada escena detectada, no a intervalos fijos.
Nunca decir "frame 3" — referirse al contenido visual del frame.
