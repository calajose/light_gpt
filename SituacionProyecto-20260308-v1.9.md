# 📔 Fichero de Situación: Proyecto LightGPT v1.9

*Última actualización: 2026-03-08*

Este documento es la memoria técnica activa del proyecto. Úsalo para iniciar nuevas sesiones de desarrollo.

---

## 🏗️ Arquitectura Actual (MVC implementado)

El código está dividido en tres capas independientes dentro de un único archivo:

### `MotorIA` (Capa de lógica — sin UI)
- Gestiona conexiones HTTP a todos los proveedores.
- Cifrado/descifrado XOR+Hex de API Keys.
- Historial de conversación (`agregar_mensaje`, `limpiar_historial`).
- Catálogo de capacidades por modelo (`CAPACIDADES_CONOCIDAS`).
- `capacidades_modelo_actual()` → dict `{vision, tools, long_ctx}`.
- `modelo_soporta(capacidad)` → bool.
- `sincronizar_modelos(proveedor)` → actualiza lista Y capacidades.
- `guardar_config` / `_cargar_config` con cifrado.

### `MarkdownTk` (Capa de renderizado — solo Tkinter)
- Sin dependencias externas. Funciona en Atom 32-bit.
- Soporta: `# ## ###`, `**negrita**`, `*cursiva*`, `***ambas***`, `` `código` ``, bloques ```` ``` ````, listas `- *`, líneas `---`.
- API de uso: `md.insertar(texto, prefijo_tag, prefijo_texto)`.
- Tags configurados: `normal, bold, italic, bold_italic, code_inline, code_block, h1, h2, h3, li, hr, user_label, ia_label`.
- Para ampliar: añadir más patrones en `_insertar_inline()`.

### `LightGPT` (Capa UI — Tkinter)
- Delega TODA la lógica en `MotorIA`.
- Muestra capacidades del modelo en tiempo real (en status bar y en panel config).
- `_adjuntar_archivo()` preparado para condicionar tipos según `modelo_soporta("vision")`.
- Botón copiar por respuesta.

---

## 🛠️ Estado Funcional por Proveedor

| Proveedor  | Chat | Búsqueda Web | Sincronizar modelos | Capacidades auto |
|------------|------|--------------|---------------------|-----------------|
| Google     | ✅   | ✅ (Gemini)   | ✅                   | ✅ heurística    |
| Groq       | ✅   | ❌            | ✅                   | ✅               |
| Cohere     | ✅   | ❌            | ✅                   | Parcial         |
| Mistral    | ✅   | ❌            | ✅                   | ✅ (Pixtral)     |
| OpenRouter | ✅   | ❌            | ✅ (solo free)       | ❌ pendiente     |

---

## 🚀 Hoja de Ruta (actualizada)

### ✅ Completado
- Clase `MotorIA` independiente de la UI.
- `MarkdownTk`: renderizador Markdown en Tkinter sin dependencias.
- Detección y visualización de capacidades por modelo.
- Arquitectura lista para añadir nuevas interfaces gráficas sin tocar la lógica.

---

### Fase 2: Mejoras en 32-bit + persistencia

1. **Tablas Markdown básicas** en `MarkdownTk` (parsear `|col|col|` con tabs en el widget Text).
2. **Links clicables** (`[texto](url)`) usando `tag_bind` + `webbrowser.open`.
3. **SQLite para historial**: guardar conversaciones localmente (`sqlite3` es stdlib).
4. **System Prompts**: campo en config para añadir prompt de sistema persistente.
5. **Modo oscuro**: toggle que cambie los colores de los tags de `MarkdownTk` y el fondo del chat.

---

### Fase 3: CustomTkinter para 64-bit Linux/Windows

- CustomTkinter es un wrapper sobre Tkinter: **mismos `MotorIA` y `MarkdownTk` sin cambios**.
- Solo se reescribe `LightGPT` como `LightGPTModern(LightGPT)` sobreescribiendo `_construir_ui`.
- El selector de interfaz en `__main__` usa `platform.machine()`:
  ```python
  import platform
  bits = platform.architecture()[0]  # '32bit' o '64bit'
  try:
      import customtkinter as ctk
      if bits == "64bit":
          # Lanzar LightGPTModern
      else:
          raise ImportError
  except ImportError:
      # Lanzar LightGPT (Tkinter clásico)
  ```

---

### Fase 3b: Capacidades multimodal completas

1. **Vision (imágenes)**: en `_adjuntar_archivo`, si `modelo_soporta("vision")`, habilitar tipos `.png .jpg .webp`. Convertir a base64 y añadir al payload como bloque `image` (Google ya lo soporta, OpenRouter también en algunos modelos).
2. **Excel**: convertir con `openpyxl` a texto/markdown antes de enviar. No requiere vision.
3. **Word (.docx)**: convertir con `python-docx` a texto plano. No requiere vision.
4. **PDF**: convertir a texto con `pypdf` o enviar como imagen si el modelo es multimodal.
5. **Actualizar `sincronizar_modelos` para OpenRouter**: el endpoint `/api/v1/models` devuelve `architecture.modality` con valor `"text+image"` para modelos multimodales.

---

### Fase 4: Android

**Decisión de stack**: No usar Flet (Flutter abandonó x86-32; inconsistencia de stack entre plataformas).

**Opción recomendada — WebView local:**
- Backend: `MotorIA` (sin cambios) servido por FastAPI/Flask en localhost.
- Frontend: HTML/CSS responsive, llamadas al backend local vía `fetch()`.
- Compilación APK: Buildozer + `android.permissions = INTERNET`.
- Ventaja: la UI web es mantenible de forma independiente; el `MotorIA` no se toca.

**Alternativa — Kivy:**
- UI nativa Python, compila bien a APK.
- Requiere reescribir la UI completa (no reutiliza `LightGPT` Tkinter).
- El `MotorIA` se reutiliza intacto.

---

## 📋 Notas para la próxima sesión

> "Hola. Retomamos LightGPT v1.9. La arquitectura MVC está implementada:
> `MotorIA` (lógica pura), `MarkdownTk` (renderizador Tkinter), `LightGPT` (UI).
>
> Queremos trabajar en **Fase 2**: tablas Markdown, links clicables, SQLite para historial
> y modo oscuro. El código base está en `light_gpt-1_9.py`.
> Mantener compatibilidad con Atom 32-bit (sin dependencias externas nuevas para el core)."

---

## 🔑 Decisiones de diseño tomadas

| Decisión | Motivo |
|----------|--------|
| No usar Flet | Flutter sin soporte oficial x86-32 desde 2023 |
| CustomTkinter para 64-bit | Misma base Tkinter, cero riesgo de incompatibilidad |
| WebView+FastAPI para Android | Reutiliza MotorIA; UI web independiente y mantenible |
| DejaVu Sans como fuente | Disponible en la mayoría de distribuciones Linux ligeras |
| SQLite para persistencia (futura) | stdlib Python, sin pip, funciona en 32-bit |
| `openpyxl`/`python-docx` para Office | Ligeros, solo necesarios si el usuario adjunta esos formatos |
