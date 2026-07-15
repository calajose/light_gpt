"""
LightGPT v1.9 — Stable + Markdown + MotorIA
============================================
Arquitectura MVC preparada para expansión multiplataforma.

Capas:
  - MotorIA        : Lógica pura (API, cifrado, historial, capacidades de modelo)
  - MarkdownTk     : Renderizador Markdown para Tkinter (sin dependencias externas)
  - LightGPT       : Interfaz Tkinter (usa MotorIA + MarkdownTk)

Hoja de ruta futura:
  - Fase 2: CustomTkinter para 64-bit (misma MotorIA)
  - Fase 3: Kivy/WebView para Android (misma MotorIA)
  - Fase 3b: Detección completa de capacidades multimodal por modelo
"""

import tkinter as tk
from tkinter import scrolledtext, ttk, filedialog, messagebox
import json
import os
import http.client
import re


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 1: MOTOR IA — Toda la lógica, sin UI
# ══════════════════════════════════════════════════════════════════════════════

class MotorIA:
    """
    Núcleo del sistema. Gestiona conexiones, cifrado, historial y capacidades.
    Independiente de cualquier interfaz gráfica.
    """

    CONFIG_FILE = "light_gpt.json"
    CIPHER_KEY  = "L@_Piedad"

    # ── Catálogo de capacidades conocidas por modelo ──────────────────────────
    # Estructura: "id_modelo": {"vision": bool, "tools": bool, "long_ctx": bool}
    # Se amplía automáticamente al sincronizar modelos del proveedor.
    CAPACIDADES_CONOCIDAS = {
        "gemini-2.0-flash"       : {"vision": True,  "tools": True,  "long_ctx": True },
        "gemini-1.5-flash"       : {"vision": True,  "tools": True,  "long_ctx": True },
        "gemini-1.5-pro"         : {"vision": True,  "tools": True,  "long_ctx": True },
        "llama-3.3-70b-versatile": {"vision": False, "tools": True,  "long_ctx": False},
        "llama-3.1-8b-instant"   : {"vision": False, "tools": False, "long_ctx": False},
        "command-r"              : {"vision": False, "tools": True,  "long_ctx": True },
        "command-light"          : {"vision": False, "tools": False, "long_ctx": False},
        "mistral-small-latest"   : {"vision": False, "tools": True,  "long_ctx": False},
        "open-mistral-7b"        : {"vision": False, "tools": False, "long_ctx": False},
    }

    MODELOS_SUGERIDOS_DEFAULT = {
        "Google"    : ["gemini-2.0-flash", "gemini-1.5-flash"],
        "Groq"      : ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
        "Cohere"    : ["command-r", "command-light"],
        "Mistral"   : ["mistral-small-latest", "open-mistral-7b"],
        "OpenRouter": ["openrouter/free"],
    }

    def __init__(self):
        self.historial: list[dict] = []
        self.modelos_sugeridos = {k: list(v) for k, v in self.MODELOS_SUGERIDOS_DEFAULT.items()}
        self.config = self._cargar_config()

    # ── Cifrado ───────────────────────────────────────────────────────────────

    def _cipher(self, text: str) -> str:
        k = self.CIPHER_KEY
        return "".join(chr(ord(c) ^ ord(k[i % len(k)])) for i, c in enumerate(text))

    def _to_hex(self, text: str) -> str:
        return text.encode().hex()

    def _from_hex(self, hex_str: str) -> str:
        try:
            return bytes.fromhex(hex_str).decode()
        except Exception:
            return ""

    # ── Configuración ─────────────────────────────────────────────────────────

    def _cargar_config(self) -> dict:
        if os.path.exists(self.CONFIG_FILE):
            try:
                with open(self.CONFIG_FILE, "r") as f:
                    data = json.load(f)
                if data.get("api_key"):
                    data["api_key"] = self._cipher(self._from_hex(data["api_key"]))
                return data
            except Exception:
                pass
        return {"api_key": "", "model": "gemini-2.0-flash", "provider": "Google"}

    def guardar_config(self, provider: str, model: str, api_key: str):
        self.config = {"provider": provider, "model": model, "api_key": api_key}
        disco = {**self.config, "api_key": self._to_hex(self._cipher(api_key))}
        with open(self.CONFIG_FILE, "w") as f:
            json.dump(disco, f)

    # ── Capacidades del modelo ─────────────────────────────────────────────────

    def capacidades_modelo_actual(self) -> dict:
        """
        Devuelve dict con capacidades del modelo configurado.
        Combina catálogo local con metadatos obtenidos al sincronizar.
        """
        modelo = self.config.get("model", "")
        defaults = {"vision": False, "tools": False, "long_ctx": False}
        return {**defaults, **self.CAPACIDADES_CONOCIDAS.get(modelo, {})}

    def modelo_soporta(self, capacidad: str) -> bool:
        return self.capacidades_modelo_actual().get(capacidad, False)

    # ── Historial ─────────────────────────────────────────────────────────────

    def agregar_mensaje(self, role: str, content: str):
        self.historial.append({"role": role, "content": content})

    def limpiar_historial(self):
        self.historial.clear()

    # ── Petición API ──────────────────────────────────────────────────────────

    def peticion_api(self, busqueda_web: bool = False) -> str:
        p   = self.config["provider"].lower()
        m   = self.config["model"]
        key = self.config["api_key"]

        if not key:
            return "⚠️ No hay API Key configurada. Pulsa ⚙ para añadirla."

        try:
            headers = {"Content-Type": "application/json"}
            if p != "google":
                headers["Authorization"] = f"Bearer {key}"

            if p == "google":
                history = [
                    {"role": "model" if msg["role"] == "assistant" else "user",
                     "parts": [{"text": msg["content"]}]}
                    for msg in self.historial
                ]
                host    = "generativelanguage.googleapis.com"
                url     = f"/v1beta/models/{m}:generateContent?key={key}"
                payload = {"contents": history}
                if busqueda_web and self.modelo_soporta("tools"):
                    payload["tools"] = [{"google_search": {}}]

            elif p == "groq":
                history = [{"role": msg["role"], "content": msg["content"]} for msg in self.historial]
                host, url = "api.groq.com", "/openai/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            elif p == "cohere":
                host, url  = "api.cohere.ai", "/v1/chat"
                chat_hist  = [
                    {"role": "USER" if msg["role"] == "user" else "CHATBOT",
                     "message": msg["content"]}
                    for msg in self.historial[:-1]
                ]
                payload = {"model": m, "message": self.historial[-1]["content"],
                           "chat_history": chat_hist}

            elif p == "mistral":
                history = [{"role": msg["role"], "content": msg["content"]} for msg in self.historial]
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            else:  # OpenRouter
                history = [{"role": msg["role"], "content": msg["content"]} for msg in self.historial]
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            conn = http.client.HTTPSConnection(host, timeout=60)
            conn.request("POST", url, body=json.dumps(payload), headers=headers)

            try:
                res = conn.getresponse()
            except (http.client.HTTPException, TimeoutError):
                return "⚠️ Timeout. Reintenta con un texto más corto o espera un momento."

            raw = res.read().decode()
            if not raw.strip().startswith(('{', '[')):
                return f"Error de respuesta (No JSON): {raw[:200]}"

            data = json.loads(raw)

            if p == "google":
                return data['candidates'][0]['content']['parts'][0]['text']
            if p == "cohere":
                return data.get('text', 'Sin respuesta de Cohere.')
            if 'choices' in data and data['choices']:
                choice = data['choices'][0]
                return choice.get('message', {}).get('content', '') or choice.get('text', '')
            if 'error' in data:
                return f"Error API: {data['error'].get('message', 'Desconocido')}"
            return "Error: Estructura de respuesta no reconocida."

        except Exception as e:
            return f"Error de conexión: {str(e)}"

    # ── Sincronización de modelos ──────────────────────────────────────────────

    def sincronizar_modelos(self, proveedor: str) -> bool:
        """
        Descarga lista de modelos del proveedor y actualiza capacidades conocidas.
        Devuelve True si tuvo éxito.
        """
        key = self.config.get("api_key", "")
        if not key:
            return False
        try:
            if proveedor == "Google":
                conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=8)
                conn.request("GET", f"/v1beta/models?key={key}")
                data   = json.loads(conn.getresponse().read().decode())
                models = [m for m in data.get('models', [])
                          if 'generateContent' in m.get('supportedGenerationMethods', [])]
                self.modelos_sugeridos["Google"] = sorted(
                    [m['name'].replace('models/', '') for m in models])
                # Detectar capacidades por nombre
                for m in models:
                    mid = m['name'].replace('models/', '')
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        # Heurística: modelos gemini con "vision" o >=1.5 son multimodales
                        es_vision = any(x in mid for x in ["vision", "1.5", "2.0", "pro"])
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": es_vision, "tools": True, "long_ctx": es_vision}

            elif proveedor == "Groq":
                conn = http.client.HTTPSConnection("api.groq.com", timeout=8)
                conn.request("GET", "/openai/v1/models",
                             headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['id'] for m in data.get('data', [])
                               if "whisper" not in m['id']])
                self.modelos_sugeridos["Groq"] = ids
                # Groq: ninguno soporta vision actualmente
                for mid in ids:
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": False, "tools": True, "long_ctx": False}

            elif proveedor == "Cohere":
                conn = http.client.HTTPSConnection("api.cohere.ai", timeout=8)
                conn.request("GET", "/v1/models",
                             headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['name'] for m in data.get('models', [])
                               if 'chat' in m.get('endpoints', [])])
                self.modelos_sugeridos["Cohere"] = ids

            elif proveedor == "Mistral":
                conn = http.client.HTTPSConnection("api.mistral.ai", timeout=8)
                conn.request("GET", "/v1/models",
                             headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['id'] for m in data.get('data', [])])
                self.modelos_sugeridos["Mistral"] = ids
                for mid in ids:
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        es_vision = "pixtral" in mid
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": es_vision, "tools": True, "long_ctx": False}

            elif proveedor == "OpenRouter":
                conn = http.client.HTTPSConnection("openrouter.ai", timeout=8)
                conn.request("GET", "/api/v1/models")
                data   = json.loads(conn.getresponse().read().decode())
                libres = sorted([m['id'] for m in data.get('data', [])
                                 if ":free" in m['id'].lower()])
                self.modelos_sugeridos["OpenRouter"] = libres or ["openrouter/free"]

            return True
        except Exception:
            return False


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 2: RENDERIZADOR MARKDOWN PARA TKINTER
# Sin dependencias externas. Funciona en Atom 32-bit.
# ══════════════════════════════════════════════════════════════════════════════

class MarkdownTk:
    """
    Renderiza un subconjunto de Markdown en un widget tk.Text.

    Elementos soportados:
      - Encabezados  # ## ###
      - **negrita**  *cursiva*  `código inline`
      - Bloques de código  ```...```
      - Listas  - item  / * item  /  1. item
      - Líneas horizontales  ---  ***
      - Texto plano con saltos de línea
    """

    FONT_NORMAL = ("DejaVu Sans", 10)
    FONT_BOLD   = ("DejaVu Sans", 10, "bold")
    FONT_ITALIC = ("DejaVu Sans", 10, "italic")
    FONT_CODE   = ("DejaVu Sans Mono", 9)
    FONT_H1     = ("DejaVu Sans", 16, "bold")
    FONT_H2     = ("DejaVu Sans", 13, "bold")
    FONT_H3     = ("DejaVu Sans", 11, "bold")

    COLOR_CODE_BG   = "#1e1e1e"
    COLOR_CODE_FG   = "#d4d4d4"
    COLOR_INLINE_BG = "#f0f0f0"
    COLOR_H1        = "#1a1a2e"
    COLOR_H2        = "#16213e"
    COLOR_HR        = "#cccccc"

    def __init__(self, widget: tk.Text):
        self.w = widget
        self._configurar_tags()

    def _configurar_tags(self):
        w = self.w
        w.tag_config("normal",     font=self.FONT_NORMAL)
        w.tag_config("bold",       font=self.FONT_BOLD)
        w.tag_config("italic",     font=self.FONT_ITALIC)
        w.tag_config("bold_italic",font=("DejaVu Sans", 10, "bold italic"))
        w.tag_config("code_inline",font=self.FONT_CODE,
                     background=self.COLOR_INLINE_BG, relief="flat")
        w.tag_config("code_block", font=self.FONT_CODE,
                     background=self.COLOR_CODE_BG, foreground=self.COLOR_CODE_FG,
                     lmargin1=10, lmargin2=10, rmargin=10, spacing1=4, spacing3=4)
        w.tag_config("h1",         font=self.FONT_H1,  foreground=self.COLOR_H1,
                     spacing1=8, spacing3=4)
        w.tag_config("h2",         font=self.FONT_H2,  foreground=self.COLOR_H2,
                     spacing1=6, spacing3=3)
        w.tag_config("h3",         font=self.FONT_H3,  spacing1=4, spacing3=2)
        w.tag_config("li",         font=self.FONT_NORMAL,
                     lmargin1=18, lmargin2=30)
        w.tag_config("hr",         font=("DejaVu Sans", 3),
                     background=self.COLOR_HR, relief="sunken", spacing1=6, spacing3=6)
        w.tag_config("user_label", font=("DejaVu Sans", 10, "bold"),
                     foreground="#1a73e8")
        w.tag_config("ia_label",   font=("DejaVu Sans", 10, "bold"),
                     foreground="#2e7d32")

    def insertar(self, texto: str, prefijo_tag: str = "ia_label", prefijo_texto: str = "IA"):
        """
        Parsea `texto` como Markdown e inserta en el widget con tags de estilo.
        `prefijo_tag` y `prefijo_texto` controlan la etiqueta de quién habla.
        """
        w = self.w
        w.config(state='normal')

        # Etiqueta de remitente
        w.insert(tk.END, f"{prefijo_texto}: ", prefijo_tag)

        lineas  = texto.split('\n')
        i       = 0
        n       = len(lineas)

        while i < n:
            linea = lineas[i]

            # ── Bloque de código  ```...``` ───────────────────────────────────
            if linea.strip().startswith("```"):
                i += 1
                bloque = []
                while i < n and not lineas[i].strip().startswith("```"):
                    bloque.append(lineas[i])
                    i += 1
                w.insert(tk.END, "\n" + "\n".join(bloque) + "\n", "code_block")
                i += 1
                continue

            # ── Línea horizontal  --- o *** ───────────────────────────────────
            if re.match(r'^(\-{3,}|\*{3,}|_{3,})\s*$', linea):
                w.insert(tk.END, "\n" + "─" * 55 + "\n", "hr")
                i += 1
                continue

            # ── Encabezados ───────────────────────────────────────────────────
            h = re.match(r'^(#{1,3})\s+(.*)', linea)
            if h:
                nivel  = len(h.group(1))
                texto_h = h.group(2)
                tag    = f"h{nivel}"
                w.insert(tk.END, "\n")
                self._insertar_inline(texto_h, tag)
                w.insert(tk.END, "\n")
                i += 1
                continue

            # ── Listas  - / * / número. ───────────────────────────────────────
            li = re.match(r'^(\s*[-\*\+]|\s*\d+\.)\s+(.*)', linea)
            if li:
                w.insert(tk.END, "\n  • ", "li")
                self._insertar_inline(li.group(2), "li")
                i += 1
                continue

            # ── Línea vacía ───────────────────────────────────────────────────
            if linea.strip() == "":
                w.insert(tk.END, "\n")
                i += 1
                continue

            # ── Texto normal con formato inline ───────────────────────────────
            self._insertar_inline(linea, "normal")
            w.insert(tk.END, "\n")
            i += 1

        w.insert(tk.END, "\n")
        w.config(state='disabled')
        w.see(tk.END)

    def _insertar_inline(self, texto: str, tag_base: str):
        """
        Procesa **negrita**, *cursiva*, ***ambas*** y `código inline`
        dentro de una línea de texto y los inserta con sus tags.
        """
        w       = self.w
        patron  = re.compile(
            r'(\*\*\*(.+?)\*\*\*'    # ***bold_italic***
            r'|\*\*(.+?)\*\*'         # **bold**
            r'|\*(.+?)\*'             # *italic*
            r'|`(.+?)`'               # `code`
            r'|__(.+?)__'             # __bold__
            r'|_(.+?)_'              # _italic_
            r')'
        )

        pos_actual = 0
        for m in patron.finditer(texto):
            inicio, fin = m.start(), m.end()

            # Texto plano antes del match
            if inicio > pos_actual:
                w.insert(tk.END, texto[pos_actual:inicio], tag_base)

            # Determinar qué grupo coincidió
            if m.group(2):   # ***bold_italic***
                w.insert(tk.END, m.group(2), "bold_italic")
            elif m.group(3): # **bold**
                w.insert(tk.END, m.group(3), "bold")
            elif m.group(4): # *italic*
                w.insert(tk.END, m.group(4), "italic")
            elif m.group(5): # `code`
                w.insert(tk.END, m.group(5), "code_inline")
            elif m.group(6): # __bold__
                w.insert(tk.END, m.group(6), "bold")
            elif m.group(7): # _italic_
                w.insert(tk.END, m.group(7), "italic")

            pos_actual = fin

        # Resto del texto tras el último match
        if pos_actual < len(texto):
            w.insert(tk.END, texto[pos_actual:], tag_base)


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 3: INTERFAZ TKINTER
# ══════════════════════════════════════════════════════════════════════════════

class LightGPT:
    """
    Interfaz gráfica Tkinter. Delega TODA la lógica en MotorIA.
    """

    def __init__(self, root: tk.Tk):
        self.root  = root
        self.motor = MotorIA()

        self.root.title("Light GPT v1.9")
        self.root.geometry("680x820")
        self._establecer_icono()

        self.siempre_encima = tk.BooleanVar(value=False)
        self.busqueda_web   = tk.BooleanVar(value=False)
        self.var_proveedor  = tk.StringVar(value=self.motor.config["provider"])
        self.var_proveedor.trace_add("write", lambda *_: self._actualizar_controles())

        self._construir_ui()
        self._actualizar_controles()

    # ── Icono pixel art ───────────────────────────────────────────────────────

    def _establecer_icono(self):
        try:
            img = tk.PhotoImage(width=32, height=32)
            img.put("#f0f0f0", (0, 0, 31, 31))
            img.put("#444444", (6, 8, 26, 24))
            img.put("#444444", (15, 4, 17, 8))
            img.put("#ff0000", (14, 2, 18, 5))
            img.put("#00ffff", (9, 12, 13, 16))
            img.put("#00ffff", (19, 12, 23, 16))
            img.put("#ffffff", (11, 20, 21, 22))
            self.icon_img = img
            self.root.iconphoto(True, img)
            self.root.wm_class("LightGPT", "LightGPT")
        except Exception:
            pass

    # ── Construcción de la UI ─────────────────────────────────────────────────

    def _construir_ui(self):
        root = self.root

        # ── Área de chat ──────────────────────────────────────────────────────
        self.chat_log = scrolledtext.ScrolledText(
            root, state='disabled', wrap='word',
            bg="#fafafa", font=("DejaVu Sans", 10), padx=8, pady=6)
        self.chat_log.pack(pady=(10, 0), padx=10, fill=tk.BOTH, expand=True)

        # Instanciar renderizador Markdown ligado al widget
        self.md = MarkdownTk(self.chat_log)

        # ── Barra de estado ───────────────────────────────────────────────────
        frame_mid = tk.Frame(root, bg="#f0f0f0", pady=4)
        frame_mid.pack(fill=tk.X, padx=10)

        status_frame = tk.Frame(frame_mid, bg="#f0f0f0")
        status_frame.pack(side=tk.LEFT, padx=4)

        self.lbl_status = tk.Label(
            status_frame, bg="#f0f0f0",
            text=f"MODO: {self.motor.config['provider'].upper()}",
            font=("DejaVu Sans", 8, "bold"), fg="#444")
        self.lbl_status.pack(anchor="w")

        self.lbl_model = tk.Label(
            status_frame, bg="#f0f0f0",
            text=f"MODELO: {self.motor.config['model']}",
            font=("DejaVu Sans", 7), fg="#888")
        self.lbl_model.pack(anchor="w")

        # Indicador de capacidades del modelo actual
        self.lbl_caps = tk.Label(
            status_frame, bg="#f0f0f0", text="",
            font=("DejaVu Sans", 7), fg="#2e7d32")
        self.lbl_caps.pack(anchor="w")

        # ── Checkboxes y botones de acción ────────────────────────────────────
        self.chk_web = tk.Checkbutton(
            frame_mid, text="🌐 Web", variable=self.busqueda_web,
            font=("DejaVu Sans", 8), bg="#f0f0f0")
        self.chk_web.pack(side=tk.LEFT, padx=4)

        tk.Checkbutton(
            frame_mid, text="📌 Top", variable=self.siempre_encima,
            command=self._toggle_top, font=("DejaVu Sans", 8), bg="#f0f0f0"
        ).pack(side=tk.LEFT, padx=4)

        tk.Button(frame_mid, text="⚙", command=self._abrir_config,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=4)
        tk.Button(frame_mid, text="🗑", command=self._reset_chat,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=4)

        # ── Entrada de usuario ────────────────────────────────────────────────
        frame_bot = tk.Frame(root, pady=8)
        frame_bot.pack(fill=tk.X, padx=10, side=tk.BOTTOM)

        tk.Button(frame_bot, text="📎", font=("DejaVu Sans", 12),
                  command=self._adjuntar_archivo).pack(side=tk.LEFT, padx=4)

        self.entrada = tk.Text(
            frame_bot, font=("DejaVu Sans", 11), height=3, width=50, undo=True,
            relief="solid", bd=1)
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda _: self._enviar())

        self.btn_enviar = tk.Button(
            frame_bot, text=" ➤ ", command=self._enviar,
            bg="#1a73e8", fg="white", font=("DejaVu Sans", 14, "bold"), width=4)
        self.btn_enviar.pack(side=tk.RIGHT, padx=8)

        # Mensaje de bienvenida
        self._insertar_info("Sesión iniciada. Escribe tu primer mensaje.")

    # ── Controles dinámicos ───────────────────────────────────────────────────

    def _actualizar_controles(self):
        """Activa/desactiva controles según el proveedor y las capacidades del modelo."""
        proveedor  = self.var_proveedor.get().lower()
        is_google  = proveedor == "google"
        self.chk_web.config(state=tk.NORMAL if is_google else tk.DISABLED)
        if not is_google:
            self.busqueda_web.set(False)
        self._actualizar_caps_label()

    def _actualizar_caps_label(self):
        """Muestra iconos de capacidades del modelo seleccionado."""
        caps = self.motor.capacidades_modelo_actual()
        partes = []
        if caps.get("vision"):  partes.append("📷 Vision")
        if caps.get("tools"):   partes.append("🔧 Tools")
        if caps.get("long_ctx"):partes.append("📄 Ctx largo")
        self.lbl_caps.config(text="  ".join(partes) if partes else "")

    def _toggle_top(self):
        self.root.attributes("-topmost", self.siempre_encima.get())

    # ── Insertar mensajes en el chat ──────────────────────────────────────────

    def _insertar_info(self, texto: str):
        """Inserta un mensaje de sistema (gris, sin Markdown)."""
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, f"  {texto}\n\n", "normal")
        self.chat_log.config(state='disabled')
        self.chat_log.see(tk.END)

    def _insertar_usuario(self, texto: str):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, "Tú: ", "user_label")
        self.chat_log.insert(tk.END, texto + "\n\n", "normal")
        self.chat_log.config(state='disabled')
        self.chat_log.see(tk.END)

    def _insertar_respuesta_ia(self, texto: str):
        """Inserta la respuesta de la IA renderizando Markdown."""
        self.md.insertar(texto, prefijo_tag="ia_label", prefijo_texto="IA")
        # Botón copiar al portapapeles
        self.chat_log.config(state='normal')
        btn = tk.Button(
            self.chat_log, text=" ❐ ", font=("DejaVu Sans", 8),
            bg="#e8f5e9", relief="flat",
            command=lambda t=texto: (
                self.root.clipboard_clear(),
                self.root.clipboard_append(t)
            )
        )
        self.chat_log.window_create(tk.END, window=btn)
        self.chat_log.insert(tk.END, "\n\n")
        self.chat_log.config(state='disabled')
        self.chat_log.see(tk.END)

    # ── Envío de mensajes ─────────────────────────────────────────────────────

    def _enviar(self):
        texto = self.entrada.get("1.0", tk.END).strip()
        if not texto:
            return
        if not self.motor.config.get("api_key"):
            messagebox.showwarning("Sin API Key", "Configura tu API Key en ⚙ antes de enviar.")
            return

        self.entrada.delete("1.0", tk.END)
        self._insertar_usuario(texto)
        self.motor.agregar_mensaje("user", texto)

        self.btn_enviar.config(state=tk.DISABLED)
        self.root.config(cursor="watch")
        self.root.update_idletasks()

        respuesta = self.motor.peticion_api(busqueda_web=self.busqueda_web.get())

        if respuesta:
            self._insertar_respuesta_ia(respuesta)
            self.motor.agregar_mensaje("assistant", respuesta)

        self.btn_enviar.config(state=tk.NORMAL)
        self.root.config(cursor="")

    # ── Reset del chat ────────────────────────────────────────────────────────

    def _reset_chat(self):
        self.motor.limpiar_historial()
        self.chat_log.config(state='normal')
        self.chat_log.delete("1.0", tk.END)
        self.chat_log.config(state='disabled')
        self._insertar_info(">>> Sesión limpia.")

    # ── Adjuntar archivo ──────────────────────────────────────────────────────

    def _adjuntar_archivo(self):
        """
        Adjunta un archivo de texto al campo de entrada.
        FUTURO (Fase 3): Si el modelo soporta 'vision', habilitar imágenes/PDF.
        """
        tipos = [("Texto / Código", "*.txt *.py *.js *.html *.css *.json *.c *.cpp *.md"),
                 ("Todos", "*.*")]

        # En el futuro: si self.motor.modelo_soporta("vision"), añadir tipos de imagen
        ruta = filedialog.askopenfilename(title="Seleccionar archivo", filetypes=tipos)
        if not ruta:
            return
        try:
            with open(ruta, 'r', encoding='utf-8') as f:
                contenido = f.read()
            nombre = os.path.basename(ruta)
            prompt = f"--- ARCHIVO: {nombre} ---\n\n{contenido}\n\n--- FIN ---\n"
            self.entrada.delete("1.0", tk.END)
            self.entrada.insert(tk.END, prompt)
        except Exception as e:
            messagebox.showerror("Error al leer", str(e))

    # ── Panel de configuración ────────────────────────────────────────────────

    def _abrir_config(self):
        top = tk.Toplevel(self.root)
        top.title("⚙ Configuración")
        top.geometry("420x440")
        top.resizable(False, False)
        if hasattr(self, 'icon_img'):
            top.iconphoto(True, self.icon_img)

        tk.Label(top, text="Proveedor:", font=("DejaVu Sans", 9, "bold")).pack(pady=(12, 2))
        cb_p = ttk.Combobox(top, values=list(self.motor.modelos_sugeridos.keys()),
                            state="readonly", width=30)
        cb_p.set(self.motor.config["provider"])
        cb_p.pack(pady=4)

        tk.Label(top, text="Modelo:", font=("DejaVu Sans", 9, "bold")).pack(pady=(8, 2))
        fm = tk.Frame(top)
        fm.pack(pady=4)
        cb_m = ttk.Combobox(fm, values=self.motor.modelos_sugeridos[self.motor.config["provider"]],
                            width=28)
        cb_m.set(self.motor.config["model"])
        cb_m.pack(side=tk.LEFT)

        lbl_sync = tk.Label(fm, text="", font=("DejaVu Sans", 7), fg="#888")
        lbl_sync.pack(side=tk.LEFT, padx=6)

        def refresh():
            lbl_sync.config(text="…")
            top.update_idletasks()
            self.motor.config["api_key"] = en_k.get()
            ok = self.motor.sincronizar_modelos(cb_p.get())
            cb_m['values'] = self.motor.modelos_sugeridos[cb_p.get()]
            lbl_sync.config(text="✓" if ok else "✗ sin red")

        tk.Button(fm, text="🔄", command=refresh).pack(side=tk.LEFT, padx=2)

        cb_p.bind("<<ComboboxSelected>>", lambda _: (
            cb_m.config(values=self.motor.modelos_sugeridos[cb_p.get()]),
            cb_m.set(""),
            lbl_sync.config(text="")
        ))

        tk.Label(top, text="API KEY:", font=("DejaVu Sans", 9, "bold")).pack(pady=(8, 2))
        en_k = tk.Entry(top, width=42, show="*")
        en_k.insert(0, self.motor.config["api_key"])
        en_k.pack(pady=4)

        # Preview de capacidades del modelo seleccionado
        lbl_prev_caps = tk.Label(top, text="", font=("DejaVu Sans", 7), fg="#2e7d32")
        lbl_prev_caps.pack()

        def on_model_select(_=None):
            mid  = cb_m.get()
            caps = {**{"vision": False, "tools": False, "long_ctx": False},
                    **self.motor.CAPACIDADES_CONOCIDAS.get(mid, {})}
            partes = []
            if caps["vision"]:   partes.append("📷 Vision")
            if caps["tools"]:    partes.append("🔧 Tools")
            if caps["long_ctx"]: partes.append("📄 Ctx largo")
            lbl_prev_caps.config(text="  ".join(partes) if partes else "Sin capacidades mapeadas")

        cb_m.bind("<<ComboboxSelected>>", on_model_select)

        fb = tk.Frame(top)
        fb.pack(pady=20)

        def guardar():
            p   = cb_p.get()
            m   = cb_m.get()
            key = en_k.get()
            if not m:
                messagebox.showwarning("Sin modelo", "Selecciona un modelo.", parent=top)
                return
            self.motor.guardar_config(p, m, key)
            self.var_proveedor.set(p)
            self.lbl_status.config(text=f"MODO: {p.upper()}")
            self.lbl_model.config(text=f"MODELO: {m}")
            self._actualizar_caps_label()
            top.destroy()

        tk.Button(fb, text="GUARDAR", command=guardar,
                  bg="#4CAF50", fg="white", width=12).pack(side=tk.LEFT, padx=6)
        tk.Button(fb, text="LIMPIAR",
                  command=lambda: (en_k.delete(0, tk.END), cb_m.set("")),
                  bg="#f44336", fg="white", width=12).pack(side=tk.LEFT, padx=6)


# ══════════════════════════════════════════════════════════════════════════════
# PUNTO DE ENTRADA
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    root = tk.Tk()
    app  = LightGPT(root)
    root.mainloop()
