"""
LightGPT v2.0.0
=================================================
Cambios respecto a v1.96:

  [NEW] Proveedor Ollama
    - Se conecta a Ollama local/remoto mediante su API nativa (/api/chat).
    - Sin necesidad de API Key.
    - Sincronización de modelos locales vía /api/tags.
    - Host y puerto configurables (localhost:11434 por defecto).
    - Búsqueda web mediante DuckDuckGo injection (como Groq/Mistral).
    - Verificación de conexión al seleccionar el proveedor.

  [NEW] Búsqueda web para todos los proveedores
    - Google: Se mantiene sin cambios (Grounding).
    - Cohere: Usa su conector nativo de web-search.
    - Groq, Mistral, OpenRouter: Se inyecta contexto de DuckDuckGo Lite.
    - El checkbox de búsqueda web ahora está siempre habilitado.

  [FIX-1] UI no bloqueante
    - peticion_api() corre en hilo secundario (threading.Thread).
    - La UI permanece responsiva durante la espera.
    - El botón ➤ se convierte en ⏹ durante la petición.
    - Un threading.Event permite cancelar: cierra la conexión HTTP
      y descarta la respuesta si el usuario pulsa Stop.

  [FIX-2] Almacenamiento seguro de API Keys
    - Nuevo módulo GestorClaves con dos niveles:
        Nivel A — keyring del SO (gnome-keyring / KWallet / Credential Store).
                  Si está disponible, la clave NO se escribe en disco.
        Nivel B — fallback: clave derivada con PBKDF2-HMAC-SHA256 (stdlib)
                  desde una contraseña maestra; cifrado con XOR de 256-bit
                  (clave derivada de 32 bytes). Mucho más fuerte que el XOR
                  de 9 bytes anterior.
    - Al primer arranque sin keyring se pide la contraseña maestra una vez.
    - Si la contraseña maestra está vacía se usa el fallback v1.9 (sin romper
      configuraciones existentes).
    - Master password NO se guarda en ningún sitio; se re-pide al iniciar
      la app si se usa Nivel B con contraseña no vacía.

Arquitectura:
  GestorClaves  → Cifrado y almacenamiento (independiente de UI)
  MotorIA       → Lógica API, historial, capacidades (usa GestorClaves)
  MarkdownTk    → Renderizador Markdown para Tkinter (sin deps)
  LightGPT      → Interfaz Tkinter
"""

import tkinter as tk
from tkinter import scrolledtext, ttk, filedialog, messagebox, simpledialog
import json
import os
import http.client
import re
import threading
import hashlib
import secrets


# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 0: GESTOR DE CLAVES
# ══════════════════════════════════════════════════════════════════════════════

class GestorClaves:
    """
    Almacenamiento seguro de API Keys con dos niveles:

    Nivel A — keyring del sistema operativo (preferido, sin escritura en disco).
    Nivel B — PBKDF2 + XOR-256 guardado en JSON (fallback sin dependencias).

    Uso:
        gc = GestorClaves(master_password="mi_pass")  # "" → modo sin master
        gc.guardar("mi_api_key")
        key = gc.cargar()
    """

    SERVICIO   = "LightGPT"
    USUARIO    = "api_key"
    SALT_FILE  = "light_gpt_salt.bin"   # Solo para Nivel B
    # Iteraciones PBKDF2: 200 000 es el mínimo recomendado NIST 2023.
    # En un Atom puede tardar ~1s la primera vez; se acepta.
    PBKDF2_ITER = 200_000

    def __init__(self, master_password: str = ""):
        self._master = master_password
        self._keyring_ok = self._probar_keyring()

    # ── Detección de keyring ──────────────────────────────────────────────────

    def _probar_keyring(self) -> bool:
        try:
            import keyring
            # Test de escritura/lectura
            keyring.set_password(self.SERVICIO, "__test__", "ok")
            val = keyring.get_password(self.SERVICIO, "__test__")
            keyring.delete_password(self.SERVICIO, "__test__")
            return val == "ok"
        except Exception:
            return False

    @property
    def usa_keyring(self) -> bool:
        return self._keyring_ok

    # ── API pública ───────────────────────────────────────────────────────────

    def guardar(self, api_key: str) -> str:
        """Guarda la clave. Devuelve 'keyring' o 'pbkdf2' según el nivel usado."""
        if self._keyring_ok:
            import keyring
            keyring.set_password(self.SERVICIO, self.USUARIO, api_key)
            return "keyring"
        else:
            self._guardar_pbkdf2(api_key)
            return "pbkdf2"

    def cargar(self) -> str:
        """Carga la clave. Devuelve cadena vacía si no hay ninguna guardada."""
        if self._keyring_ok:
            try:
                import keyring
                return keyring.get_password(self.SERVICIO, self.USUARIO) or ""
            except Exception:
                return ""
        return self._cargar_pbkdf2()

    def borrar(self):
        if self._keyring_ok:
            try:
                import keyring
                keyring.delete_password(self.SERVICIO, self.USUARIO)
            except Exception:
                pass
        # Borra también el fichero de fallback si existe
        for f in ("light_gpt.json",):
            if os.path.exists(f):
                try:
                    data = json.load(open(f))
                    data.pop("api_key", None)
                    json.dump(data, open(f, "w"))
                except Exception:
                    pass

    # ── Nivel B: PBKDF2 + XOR-256 ────────────────────────────────────────────

    def _obtener_o_crear_salt(self) -> bytes:
        if os.path.exists(self.SALT_FILE):
            with open(self.SALT_FILE, "rb") as f:
                salt = f.read()
            if len(salt) == 32:
                return salt
        salt = secrets.token_bytes(32)
        with open(self.SALT_FILE, "wb") as f:
            f.write(salt)
        return salt

    def _derivar_clave(self) -> bytes:
        """Deriva 32 bytes de clave desde master_password + salt con PBKDF2."""
        salt = self._obtener_o_crear_salt()
        password = self._master.encode() if self._master else b"__sin_master__"
        return hashlib.pbkdf2_hmac("sha256", password, salt, self.PBKDF2_ITER, dklen=32)

    def _xor_bytes(self, data: bytes, key: bytes) -> bytes:
        """XOR de longitud arbitraria con clave repetida."""
        return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))

    def _guardar_pbkdf2(self, api_key: str):
        clave_derivada = self._derivar_clave()
        cifrado        = self._xor_bytes(api_key.encode("utf-8"), clave_derivada)
        return cifrado.hex()  # Se almacena externamente vía MotorIA.guardar_config

    def cifrar_para_json(self, api_key: str) -> str:
        """Cifra la API key para guardar en JSON. Devuelve hex."""
        clave_derivada = self._derivar_clave()
        cifrado        = self._xor_bytes(api_key.encode("utf-8"), clave_derivada)
        return cifrado.hex()

    def descifrar_de_json(self, hex_cifrado: str) -> str:
        """Descifra una API key desde hex almacenado en JSON."""
        try:
            cifrado        = bytes.fromhex(hex_cifrado)
            clave_derivada = self._derivar_clave()
            return self._xor_bytes(cifrado, clave_derivada).decode("utf-8")
        except Exception:
            return ""

    def _cargar_pbkdf2(self) -> str:
        """Carga y descifra la API key desde light_gpt.json."""
        if not os.path.exists("light_gpt.json"):
            return ""
        try:
            with open("light_gpt.json") as f:
                data = json.load(f)
            hex_key = data.get("api_key", "")
            if not hex_key:
                return ""
            return self.descifrar_de_json(hex_key)
        except Exception:
            return ""

    # ── Compatibilidad con v1.9 (XOR simple) ─────────────────────────────────

    @staticmethod
    def migrar_v19(hex_viejo: str, cipher_key: str = "L@_Piedad") -> str:
        """
        Intenta descifrar una clave guardada con el método XOR simple de v1.9.
        Devuelve la clave en claro o cadena vacía si falla.
        """
        try:
            raw = bytes.fromhex(hex_viejo).decode()
            return "".join(chr(ord(c) ^ ord(cipher_key[i % len(cipher_key)]))
                           for i, c in enumerate(raw))
        except Exception:
            return ""


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 1: MOTOR IA
# ══════════════════════════════════════════════════════════════════════════════

class MotorIA:
    """
    Núcleo del sistema. Gestiona conexiones, historial y capacidades.
    Threading: peticion_api_async() lanza un hilo y llama a callback al terminar.
    """

    CONFIG_FILE = "light_gpt.json"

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
        "meta/llama-3.1-70b-instruct": {"vision": False, "tools": True,  "long_ctx": False},
        "meta/llama-3.1-8b-instruct": {"vision": False, "tools": False, "long_ctx": False},
        "nvidia/nemotron-4-340b-instruct": {"vision": False, "tools": True,  "long_ctx": False},
    }

    MODELOS_SUGERIDOS_DEFAULT = {
        "Google"    : ["gemini-2.0-flash", "gemini-1.5-flash"],
        "Groq"      : ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
        "Cohere"    : ["command-r", "command-light"],
        "Mistral"   : ["mistral-small-latest", "open-mistral-7b"],
        "OpenRouter": ["openrouter/free"],
        "NVIDIA"    : ["meta/llama-3.1-70b-instruct", "meta/llama-3.1-8b-instruct", "nvidia/nemotron-4-340b-instruct"],
        "Ollama"    : [],
    }

    def __init__(self, gestor_claves: GestorClaves):
        self.gc               = gestor_claves
        self.historial        = []
        self.modelos_sugeridos = {k: list(v) for k, v in self.MODELOS_SUGERIDOS_DEFAULT.items()}
        self._conn_activa     = None          # http.client.HTTPSConnection en curso
        self._evento_stop     = threading.Event()
        self.config           = self._cargar_config()

    # ── Configuración ─────────────────────────────────────────────────────────

    def _cargar_config(self) -> dict:
        defaults = {"api_key": "", "model": "gemini-2.0-flash", "provider": "Google",
                    "key_storage": "pbkdf2", "ollama_host": "localhost:11434"}
        if not os.path.exists(self.CONFIG_FILE):
            return defaults
        try:
            with open(self.CONFIG_FILE) as f:
                data = json.load(f)
            # Cargar clave según método de almacenamiento
            storage = data.get("key_storage", "v19")
            if storage == "keyring":
                data["api_key"] = self.gc.cargar()
            elif storage == "pbkdf2":
                hex_key = data.get("api_key", "")
                data["api_key"] = self.gc.descifrar_de_json(hex_key) if hex_key else ""
            elif storage == "v19":
                # Migración automática desde v1.9
                hex_key = data.get("api_key", "")
                data["api_key"] = GestorClaves.migrar_v19(hex_key) if hex_key else ""
            return {**defaults, **data}
        except Exception:
            return defaults

    def guardar_config(self, provider: str, model: str, api_key: str, busqueda_web: bool):
        self.config["provider"] = provider
        self.config["model"]    = model
        self.config["api_key"]  = api_key
        self.config["busqueda_web"] = busqueda_web

        # Crear copia para el JSON protegiendo la clave
        datos_json = self.config.copy()
        
        # Guardar la clave usando el Gestor de Claves y obtener el método usado
        metodo = self.gc.guardar(api_key)
        datos_json["key_storage"] = metodo
        
        if metodo == "keyring":
            datos_json["api_key"] = ""  # En keyring no se escribe la clave en disco
        else:
            datos_json["api_key"] = self.gc.cifrar_para_json(api_key)

        with open("light_gpt.json", "w") as f:
            json.dump(datos_json, f)

    # ── Capacidades ───────────────────────────────────────────────────────────

    def capacidades_modelo_actual(self) -> dict:
        modelo   = self.config.get("model", "")
        defaults = {"vision": False, "tools": False, "long_ctx": False}
        return {**defaults, **self.CAPACIDADES_CONOCIDAS.get(modelo, {})}

    def modelo_soporta(self, cap: str) -> bool:
        return self.capacidades_modelo_actual().get(cap, False)

    # ── Historial ─────────────────────────────────────────────────────────────

    def agregar_mensaje(self, role: str, content: str):
        self.historial.append({"role": role, "content": content})

    def limpiar_historial(self):
        self.historial.clear()

    def _buscar_duckduckgo(self, query: str) -> str:
        try:
            from ddgs import DDGS
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=4))
                if not results:
                    return ""
                
                clean_snippets = []
                for r in results:
                    s = r.get("body", "")
                    clean_snippets.append(s.strip()[:500])
                
                return "\n\n".join(clean_snippets)
        except Exception:
            return ""

    # ── Petición API (síncrona, para uso en hilo) ─────────────────────────────

    def peticion_api(self, busqueda_web: bool = False) -> str:
        """
        Ejecuta la llamada HTTP. Diseñado para correr en un hilo secundario.
        Consulta self._evento_stop para cancelar antes de leer la respuesta.
        """
        p   = self.config["provider"].lower()
        m   = self.config["model"]
        key = self.config["api_key"]

        if not key and p != "ollama":
            return "⚠️ No hay API Key configurada. Pulsa ⚙ para añadirla."

        self._evento_stop.clear()
        self._ultima_respuesta_con_web = False  # Flag para indicar si se usó búsqueda web

        try:
            headers = {"Content-Type": "application/json"}
            if p != "google":
                headers["Authorization"] = f"Bearer {key}"

            port = None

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
                history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
                host, url = "api.groq.com", "/openai/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            elif p == "cohere":
                host, url = "api.cohere.ai", "/v2/chat"
                
                # Convertir historial al formato v2 (mismo que OpenAI)
                history = [{"role": r["role"], "content": [{"type": "text", "text": r["content"]}]} for r in self.historial]
                
                payload = {
                    "model": m,
                    "messages": history
                }

            elif p == "mistral":
                history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            elif p == "nvidia":
                history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
                host, url = "integrate.api.nvidia.com", "/v1/chat/completions"
                payload   = {"model": m, "messages": history}

            elif p == "ollama":
                history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
                host_parts = self.config.get("ollama_host", "localhost:11434").split(":")
                host = host_parts[0]
                port = int(host_parts[1]) if len(host_parts) > 1 else 11434
                url = "/api/chat"
                payload = {"model": m, "messages": history, "stream": False}

            else:
                history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload   = {"model": m, "messages": history}
                headers["HTTP-Referer"] = "https://github.com/jmcala/light_gpt"
                headers["X-Title"] = "LightGPT"

            if busqueda_web and p in ("groq", "mistral", "openrouter", "cohere", "nvidia", "ollama"):
                query = self.historial[-1]["content"]
                ddg_context = self._buscar_duckduckgo(query)
                if ddg_context:
                    nuevo_texto = f"Contexto de búsqueda web:\n{ddg_context}\n\nResponde a la siguiente instrucción usando la información anterior de manera concisa:\n{query}"
                    if p == "cohere":
                        payload["messages"][-1]["content"][0]["text"] = nuevo_texto
                    else:
                        payload["messages"][-1]["content"] = nuevo_texto
                    self._ultima_respuesta_con_web = True

            # Guardar referencia a la conexión para poder cerrarla desde stop()
            timeout = 300 if p == "ollama" else 60
            conn = http.client.HTTPSConnection(host, timeout=timeout) if not port else http.client.HTTPConnection(host, port=port, timeout=timeout)
            self._conn_activa = conn
            conn.request("POST", url, body=json.dumps(payload), headers=headers)

            # ── Punto de cancelación ─────────────────────────────────────────
            if self._evento_stop.is_set():
                conn.close()
                return "⏹ Petición cancelada por el usuario."

            try:
                res = conn.getresponse()
            except (http.client.HTTPException, TimeoutError, OSError):
                if self._evento_stop.is_set():
                    return "⏹ Petición cancelada por el usuario."
                return "⚠️ Timeout o error de red. Reintenta."

            if self._evento_stop.is_set():
                conn.close()
                return "⏹ Petición cancelada por el usuario."

            raw = res.read().decode()

        except OSError:
            if self._evento_stop.is_set():
                return "⏹ Petición cancelada por el usuario."
            return "Error de conexión: socket cerrado inesperadamente."
        except Exception as e:
            return f"Error de conexión: {e}"
        finally:
            self._conn_activa = None

        if not raw.strip().startswith(('{', '[')):
            return f"Error de respuesta (No JSON): {raw[:200]}"

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return f"Error: respuesta no es JSON válido. Primeros 200 chars: {raw[:200]}"

        if p == "google":
            try:
                candidate = data['candidates'][0]
                # Detectar si la respuesta usó Google Search (grounding)
                grounding_meta = candidate.get('groundingMetadata', {})
                used_web = bool(
                    grounding_meta.get('webSearchQueries') or
                    grounding_meta.get('groundingChunks') or
                    grounding_meta.get('searchEntryPoint')
                )
                self._ultima_respuesta_con_web = used_web
                return candidate['content']['parts'][0]['text']
            except (KeyError, IndexError):
                return f"Error procesando respuesta Google: {data}"
        if p == "cohere":
            if 'message' in data and 'content' in data['message']:
                ans = data['message']['content']
                if isinstance(ans, list) and len(ans) > 0 and 'text' in ans[0]:
                    return ans[0]['text']
            if 'text' in data: # Fallback para v1 o viejos endpoints
                return data['text']
            elif 'message' in data and isinstance(data['message'], str):
                return f"Error Cohere: {data['message']}"
            elif 'error' in data:
                return f"Error Cohere: {data['error']}"
            elif 'message' in data and 'content' in data['message']:
                 return "Sin respuesta válida de Cohere v2."
            else:
                pass # Si no entra en los if de arriba, que caiga al parseo estandar de error
        if p == "ollama":
            if 'message' in data and 'content' in data['message']:
                return data['message']['content']
            if 'error' in data:
                return f"Error Ollama: {data['error']}"
            return f"Error: respuesta Ollama inesperada: {str(data)[:200]}"
        if 'choices' in data and data['choices']:
            choice = data['choices'][0]
            ans = choice.get('message', {}).get('content', '') or choice.get('text', '')
            if isinstance(ans, list):
                # Extraer texto de la lista de bloques (p.ej. Claude 3, LLaVA)
                texto_partes = []
                for part in ans:
                    if isinstance(part, dict) and 'text' in part:
                        texto_partes.append(part['text'])
                    elif isinstance(part, str):
                        texto_partes.append(part)
                return "\n".join(texto_partes)
            elif not isinstance(ans, str):
                return str(ans)
            return ans
        if 'error' in data:
            err = data['error']
            if isinstance(err, dict):
                # Extraer mensaje de error o volcar el diccionario completo si no tiene 'message'
                msg = err.get('message', str(err))
                return f"Error API: {msg}"
            else:
                return f"Error API: {err}"
        return f"Error: Estructura de respuesta no reconocida.\nRaw JSON: {str(data)[:200]}"

    def parar_peticion(self):
        """Señala el stop y cierra la conexión activa si existe."""
        self._evento_stop.set()
        conn = self._conn_activa
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    def _peticion_api_streaming(self, streaming_callback, busqueda_web: bool = False) -> str:
        """
        Versión streaming para Ollama. Lee NDJSON línea por línea y llama
        a streaming_callback(token) por cada token recibido.
        Retorna el texto completo al finalizar.
        """
        m = self.config["model"]

        self._evento_stop.clear()
        self._ultima_respuesta_con_web = False

        try:
            headers = {"Content-Type": "application/json"}

            history = [{"role": r["role"], "content": r["content"]} for r in self.historial]
            host_parts = self.config.get("ollama_host", "localhost:11434").split(":")
            host = host_parts[0]
            port = int(host_parts[1]) if len(host_parts) > 1 else 11434
            url = "/api/chat"
            payload = {"model": m, "messages": history, "stream": True}

            if busqueda_web:
                query = self.historial[-1]["content"]
                ddg_context = self._buscar_duckduckgo(query)
                if ddg_context:
                    nuevo_texto = f"Contexto de búsqueda web:\n{ddg_context}\n\nResponde a la siguiente instrucción usando la información anterior de manera concisa:\n{query}"
                    payload["messages"][-1]["content"] = nuevo_texto
                    self._ultima_respuesta_con_web = True

            conn = http.client.HTTPConnection(host, port=port, timeout=300)
            self._conn_activa = conn
            conn.request("POST", url, body=json.dumps(payload), headers=headers)

            if self._evento_stop.is_set():
                conn.close()
                return "⏹ Petición cancelada por el usuario."

            res = conn.getresponse()

            texto_completo = ""
            buffer = ""
            done = False

            while not done:
                chunk = res.read(1024)
                if not chunk:
                    break
                buffer += chunk.decode('utf-8', errors='replace')

                while "\n" in buffer:
                    linea, buffer = buffer.split("\n", 1)
                    linea = linea.strip()
                    if not linea:
                        continue
                    try:
                        data = json.loads(linea)
                    except json.JSONDecodeError:
                        continue
                    if data.get("done"):
                        done = True
                        break
                    token = data.get("message", {}).get("content", "")
                    if token:
                        texto_completo += token
                        streaming_callback(token)

            return texto_completo

        except OSError:
            if self._evento_stop.is_set():
                return "⏹ Petición cancelada por el usuario."
            return "Error de conexión: socket cerrado inesperadamente."
        except Exception as e:
            return f"Error de conexión: {e}"
        finally:
            self._conn_activa = None

    # ── Petición asíncrona (llamada desde la UI) ──────────────────────────────

    def peticion_api_async(self, callback, busqueda_web: bool = False, streaming_callback=None):
        """
        Lanza peticion_api() en un hilo daemon.
        Cuando termina llama a callback(respuesta: str) desde el hilo secundario.
        La UI debe usar root.after(0, ...) para actualizar widgets desde callback.
        Si streaming_callback se proporciona y el proveedor es Ollama, usa streaming.
        """
        def _worker():
            if streaming_callback and self.config["provider"].lower() == "ollama":
                resultado = self._peticion_api_streaming(streaming_callback, busqueda_web=busqueda_web)
            else:
                resultado = self.peticion_api(busqueda_web=busqueda_web)
            usó_web   = self._ultima_respuesta_con_web
            callback(resultado, usó_web)

        hilo = threading.Thread(target=_worker, daemon=True)
        hilo.start()

    # ── Sincronización de modelos ──────────────────────────────────────────────

    def sincronizar_modelos(self, proveedor: str) -> bool:
        key = self.config.get("api_key", "")
        if not key and proveedor != "Ollama":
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
                for m in models:
                    mid = m['name'].replace('models/', '')
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        es_v = any(x in mid for x in ["vision", "1.5", "2.0", "pro"])
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": es_v, "tools": True, "long_ctx": es_v}

            elif proveedor == "Groq":
                conn = http.client.HTTPSConnection("api.groq.com", timeout=8)
                conn.request("GET", "/openai/v1/models",
                             headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['id'] for m in data.get('data', [])
                               if "whisper" not in m['id']])
                self.modelos_sugeridos["Groq"] = ids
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
                        es_v = "pixtral" in mid
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": es_v, "tools": True, "long_ctx": False}

            elif proveedor == "NVIDIA":
                conn = http.client.HTTPSConnection("integrate.api.nvidia.com", timeout=8)
                conn.request("GET", "/v1/models",
                             headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['id'] for m in data.get('data', [])])
                self.modelos_sugeridos["NVIDIA"] = ids
                for mid in ids:
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": False, "tools": True, "long_ctx": False}

            elif proveedor == "OpenRouter":
                conn = http.client.HTTPSConnection("openrouter.ai", timeout=8)
                conn.request("GET", "/api/v1/models")
                data   = json.loads(conn.getresponse().read().decode())
                libres = sorted([m['id'] for m in data.get('data', [])
                                 if ":free" in m['id'].lower()])
                self.modelos_sugeridos["OpenRouter"] = libres or ["openrouter/free"]

            elif proveedor == "Ollama":
                host_parts = self.config.get("ollama_host", "localhost:11434").split(":")
                host = host_parts[0]
                port = int(host_parts[1]) if len(host_parts) > 1 else 11434
                conn = http.client.HTTPConnection(host, port=port, timeout=5)
                conn.request("GET", "/api/tags")
                data = json.loads(conn.getresponse().read().decode())
                ids  = sorted([m['name'] for m in data.get('models', [])])
                self.modelos_sugeridos["Ollama"] = ids
                for mid in ids:
                    if mid not in self.CAPACIDADES_CONOCIDAS:
                        self.CAPACIDADES_CONOCIDAS[mid] = {
                            "vision": False, "tools": False, "long_ctx": False}

            return True
        except Exception:
            return False


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 2: RENDERIZADOR MARKDOWN (sin cambios respecto a v1.9)
# ══════════════════════════════════════════════════════════════════════════════

class MarkdownTk:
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
        w.tag_config("normal",      font=self.FONT_NORMAL)
        w.tag_config("bold",        font=self.FONT_BOLD)
        w.tag_config("italic",      font=self.FONT_ITALIC)
        w.tag_config("bold_italic", font=("DejaVu Sans", 10, "bold italic"))
        w.tag_config("code_inline", font=self.FONT_CODE,
                     background=self.COLOR_INLINE_BG, relief="flat")
        w.tag_config("code_block",  font=self.FONT_CODE,
                     background=self.COLOR_CODE_BG, foreground=self.COLOR_CODE_FG,
                     lmargin1=10, lmargin2=10, rmargin=10, spacing1=4, spacing3=4)
        w.tag_config("h1",          font=self.FONT_H1, foreground=self.COLOR_H1,
                     spacing1=8, spacing3=4)
        w.tag_config("h2",          font=self.FONT_H2, foreground=self.COLOR_H2,
                     spacing1=6, spacing3=3)
        w.tag_config("h3",          font=self.FONT_H3, spacing1=4, spacing3=2)
        w.tag_config("li",          font=self.FONT_NORMAL, lmargin1=18, lmargin2=30)
        w.tag_config("hr",          font=("DejaVu Sans", 3),
                     background=self.COLOR_HR, relief="sunken", spacing1=6, spacing3=6)
        w.tag_config("table",       font=("DejaVu Sans Mono", 9),
                     background="#f5f5f5", lmargin1=10, lmargin2=10, rmargin=10,
                     spacing1=2, spacing3=2)
        w.tag_config("user_label",    font=("DejaVu Sans", 10, "bold"), foreground="#1a73e8")
        w.tag_config("ia_label",      font=("DejaVu Sans", 10, "bold"), foreground="#2e7d32")
        w.tag_config("sys_label",     font=("DejaVu Sans", 9),          foreground="#999999")
        w.tag_config("thinking_anim", font=("DejaVu Sans", 9),          foreground="#aaaaaa")

    def insertar(self, texto: str, prefijo_tag: str = "ia_label", prefijo_texto: str = "IA"):
        w = self.w
        w.config(state='normal')
        w.insert(tk.END, f"{prefijo_texto}: ", prefijo_tag)
        lineas = texto.split('\n')
        i, n   = 0, len(lineas)
        while i < n:
            linea = lineas[i]
            if linea.strip().startswith("```"):
                i += 1
                bloque = []
                while i < n and not lineas[i].strip().startswith("```"):
                    bloque.append(lineas[i])
                    i += 1
                w.insert(tk.END, "\n" + "\n".join(bloque) + "\n", "code_block")
                i += 1
                continue
            if re.match(r'^(\-{3,}|\*{3,}|_{3,})\s*$', linea):
                w.insert(tk.END, "\n" + "─" * 55 + "\n", "hr")
                i += 1
                continue
            h = re.match(r'^(#{1,3})\s+(.*)', linea)
            if h:
                nivel = len(h.group(1))
                w.insert(tk.END, "\n")
                self._insertar_inline(h.group(2), f"h{nivel}")
                w.insert(tk.END, "\n")
                i += 1
                continue
            li = re.match(r'^(\s*[-\*\+]|\s*\d+\.)\s+(.*)', linea)
            if li:
                w.insert(tk.END, "\n  • ", "li")
                self._insertar_inline(li.group(2), "li")
                i += 1
                continue
            if self._es_linea_tabla(linea) and not self._es_separador_tabla(linea):
                tabla = []
                while i < n and self._es_linea_tabla(lineas[i]):
                    tabla.append(lineas[i])
                    i += 1
                if len(tabla) >= 2:
                    self._insertar_tabla(tabla)
                else:
                    self._insertar_inline(linea, "normal")
                    w.insert(tk.END, "\n")
                continue
            if linea.strip() == "":
                w.insert(tk.END, "\n")
                i += 1
                continue
            self._insertar_inline(linea, "normal")
            w.insert(tk.END, "\n")
            i += 1
        w.insert(tk.END, "\n")
        w.config(state='disabled')
        w.see(tk.END)

    def _insertar_inline(self, texto: str, tag_base: str):
        w      = self.w
        patron = re.compile(
            r'(\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`|__(.+?)__|_(.+?)_)'
        )
        pos = 0
        for m in patron.finditer(texto):
            if m.start() > pos:
                w.insert(tk.END, texto[pos:m.start()], tag_base)
            if m.group(2):   w.insert(tk.END, m.group(2), "bold_italic")
            elif m.group(3): w.insert(tk.END, m.group(3), "bold")
            elif m.group(4): w.insert(tk.END, m.group(4), "italic")
            elif m.group(5): w.insert(tk.END, m.group(5), "code_inline")
            elif m.group(6): w.insert(tk.END, m.group(6), "bold")
            elif m.group(7): w.insert(tk.END, m.group(7), "italic")
            pos = m.end()
        if pos < len(texto):
            w.insert(tk.END, texto[pos:], tag_base)

    # ──────────────────────────────────────────────────────────────────────────
    # Métodos para manejo de tablas markdown
    # ──────────────────────────────────────────────────────────────────────────

    def _es_linea_tabla(self, linea: str) -> bool:
        t = linea.strip()
        return t.startswith('|') and t.count('|') >= 2

    def _es_separador_tabla(self, linea: str) -> bool:
        t = linea.strip()
        if not t.startswith('|') or t.count('|') < 2:
            return False
        interior = t.strip('|')
        celdas = [c.strip() for c in interior.split('|')]
        for c in celdas:
            if c and not re.match(r'^:?-{3,}:?$', c):
                return False
        return len([c for c in celdas if c]) > 0

    def _parsear_alineacion(self, linea: str) -> list:
        t = linea.strip()
        celdas = [c.strip() for c in t.strip('|').split('|')]
        alineaciones = []
        for c in celdas:
            if c.startswith(':') and c.endswith(':'):
                alineaciones.append('center')
            elif c.endswith(':'):
                alineaciones.append('right')
            else:
                alineaciones.append('left')
        return alineaciones

    def _parsear_celdas(self, linea: str) -> list:
        return [c.strip() for c in linea.strip().strip('|').split('|')]

    def _formatear_celda(self, texto: str, ancho: int, alineacion: str) -> str:
        if alineacion == 'right':
            return texto.rjust(ancho)
        elif alineacion == 'center':
            return texto.center(ancho)
        return texto.ljust(ancho)

    def _insertar_tabla(self, lineas_tabla: list):
        w = self.w
        idx_sep = None
        for idx, l in enumerate(lineas_tabla):
            if self._es_separador_tabla(l):
                idx_sep = idx
                break
        if idx_sep is not None:
            encabezados = self._parsear_celdas(lineas_tabla[0])
            alineaciones = self._parsear_alineacion(lineas_tabla[idx_sep])
            filas = [self._parsear_celdas(l) for l in lineas_tabla[idx_sep+1:]]
        else:
            filas = [self._parsear_celdas(l) for l in lineas_tabla]
            alineaciones = ['left'] * len(filas[0]) if filas else []
            encabezados = []
        num_cols = len(encabezados) if idx_sep is not None else (len(filas[0]) if filas else 0)
        if num_cols == 0:
            return
        anchos = [4] * num_cols
        for j, h in enumerate(encabezados[:num_cols]):
            anchos[j] = max(anchos[j], len(h))
        for fila in filas:
            for j, c in enumerate(fila[:num_cols]):
                anchos[j] = max(anchos[j], len(c))
        while len(alineaciones) < num_cols:
            alineaciones.append('left')
        lineas_render = []
        if idx_sep is not None:
            cols = [self._formatear_celda(encabezados[j], anchos[j], 'left')
                    for j in range(len(encabezados[:num_cols]))]
            lineas_render.append("  " + "  ".join(cols))
        sep = ["-" * anchos[j] for j in range(num_cols)]
        lineas_render.append("  " + "  ".join(sep))
        for fila in filas:
            cols = []
            for j in range(num_cols):
                texto = fila[j] if j < len(fila) else ""
                cols.append(self._formatear_celda(texto, anchos[j], alineaciones[j]))
            lineas_render.append("  " + "  ".join(cols))
        w.insert(tk.END, "\n" + "\n".join(lineas_render) + "\n", "table")


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 3: INTERFAZ TKINTER
# ══════════════════════════════════════════════════════════════════════════════

class LightGPT:

    # ── Estados del botón de envío ────────────────────────────────────────────
    ESTADO_LISTO    = "listo"
    ESTADO_ESPERANDO = "esperando"

    def __init__(self, root: tk.Tk):
        self.root   = root
        self._estado = self.ESTADO_LISTO

        self.root.title("Light GPT v2.0.0")
        self.root.geometry("680x820")
        self._establecer_icono()

        # 1. Forzar actualización para que la UI base sea válida
        self.root.update()

        # 2. Seguridad y Motor
        master = self._pedir_master_password()
        self.gc    = GestorClaves(master_password=master)
        self.motor = MotorIA(self.gc)

        # 3. Leer configuración guardada
        conf = self.motor.config
        prov_config = conf.get("provider", "google")
        modelo_config = conf.get("model", "")
        busqueda_config = conf.get("busqueda_web", False)

        # 4. Inicializar variables de control (Antes de _construir_ui)
        self.siempre_encima = tk.BooleanVar(value=False)
        self.busqueda_web   = tk.BooleanVar(value=busqueda_config)
        self.var_proveedor  = tk.StringVar(value=prov_config)
        self._streaming_activo = False
        self._texto_streaming = ""

        # 5. SINCRONIZACIÓN AUTOMÁTICA (La clave que faltaba)
        # Llamamos al método que ya tienes en MotorIA para poblar capacidades
        try:
            # Esto descarga la lista y llena MotorIA.CAPACIDADES_CONOCIDAS
            self.motor.sincronizar_modelos(prov_config)
        except Exception as e:
            print(f"DEBUG: No se pudo sincronizar con la API al inicio: {e}")

        # 6. Vincular traza para cambios de proveedor
        self.var_proveedor.trace_add("write", lambda *_: self._actualizar_controles())

        # 7. Construir la interfaz
        self._construir_ui()

        # 8. Sincronizar etiquetas y botones de la UI
        self.lbl_status.config(text=f"MODO: {prov_config.upper()}")
        self.lbl_model.config(text=f"MODELO: {modelo_config}")

        # 9. Actualizar iconos (Ahora sí sabrá si el modelo tiene Web/Visión)
        self._actualizar_controles()

        self._mostrar_info_seguridad()

    # ── Master password ───────────────────────────────────────────────────────
    def _pedir_master_password(self) -> str:
        """
        Ventana personalizada con estilo para la contraseña maestra.
        """
        # Verificación rápida de si es necesaria
        if not os.path.exists("light_gpt.json") or not os.path.exists(GestorClaves.SALT_FILE):
            return ""

        try:
            with open("light_gpt.json") as f:
                data = json.load(f)
            if data.get("key_storage") != "pbkdf2" or not data.get("api_key"):
                return ""

            # Intento de descifrado automático sin contraseña
            hex_key = data.get("api_key")
            gc_test = GestorClaves(master_password="")
            key_test = gc_test.descifrar_de_json(hex_key)
            if key_test and all(32 <= ord(c) <= 126 for c in key_test):
                return ""
        except:
            pass

        # Interfaz personalizada
        res = {"pass": ""}
        dialog = tk.Toplevel(self.root)
        dialog.title(" Seguridad")
        dialog.geometry("350x180")
        dialog.resizable(False, False)
        dialog.transient(self.root) # Se queda encima de la principal
        dialog.grab_set()         # Bloquea interacción con la de atrás

        # Centrar respecto a la principal
        dialog.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() // 2) - 175
        y = self.root.winfo_y() + (self.root.winfo_height() // 2) - 90
        dialog.geometry(f"+{x}+{y}")

        tk.Label(dialog, text="Contraseña Maestra",
                 font=("DejaVu Sans", 10, "bold"), pady=10).pack()
        tk.Label(dialog, text="Introduce la clave para descifrar tu API Key:",
                 font=("DejaVu Sans", 8), fg="#666").pack()

        ent = tk.Entry(dialog, show="*", width=30, font=("DejaVu Sans", 10),
                       relief="solid", bd=1)
        ent.pack(pady=15)
        ent.focus_set()

        def confirmar(_=None):
            res["pass"] = ent.get()
            dialog.destroy()

        btn = tk.Button(dialog, text="DESBLOQUEAR", command=confirmar,
                        bg="#1a73e8", fg="white", font=("DejaVu Sans", 9, "bold"),
                        padx=20, relief="flat")
        btn.pack(pady=5)

        ent.bind("<Return>", confirmar)

        self.root.wait_window(dialog)
        return res["pass"]

    # ── Icono ─────────────────────────────────────────────────────────────────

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

    # ── UI ────────────────────────────────────────────────────────────────────

    def _construir_ui(self):
        root = self.root

        self.chat_log = scrolledtext.ScrolledText(
            root, state='disabled', wrap='word',
            bg="#fafafa", font=("DejaVu Sans", 10), padx=8, pady=6)
        self.chat_log.pack(pady=(10, 0), padx=10, fill=tk.BOTH, expand=True)
        self.md = MarkdownTk(self.chat_log)

        # ── Barra de estado ───────────────────────────────────────────────────
        frame_mid = tk.Frame(root, bg="#f0f0f0", pady=4)
        frame_mid.pack(fill=tk.X, padx=10)

        sf = tk.Frame(frame_mid, bg="#f0f0f0")
        sf.pack(side=tk.LEFT, padx=4)

        self.lbl_status = tk.Label(sf, bg="#f0f0f0",
            text=f"MODO: {self.motor.config['provider'].upper()}",
            font=("DejaVu Sans", 8, "bold"), fg="#444")
        self.lbl_status.pack(anchor="w")

        self.lbl_model = tk.Label(sf, bg="#f0f0f0",
            text=f"MODELO: {self.motor.config['model']}",
            font=("DejaVu Sans", 7), fg="#888")
        self.lbl_model.pack(anchor="w")

        self.lbl_caps = tk.Label(sf, bg="#f0f0f0", text="",
            font=("DejaVu Sans", 7), fg="#2e7d32")
        self.lbl_caps.pack(anchor="w")

        # Indicador de seguridad de clave
        self.lbl_sec = tk.Label(sf, bg="#f0f0f0", text="",
            font=("DejaVu Sans", 7), fg="#1565c0")
        self.lbl_sec.pack(anchor="w")

        self.chk_web = tk.Checkbutton(
            frame_mid, text="🌐 Web", variable=self.busqueda_web,
            font=("DejaVu Sans", 8), bg="#f0f0f0")
        self.chk_web.pack(side=tk.LEFT, padx=4)

        tk.Checkbutton(frame_mid, text="📌 Top", variable=self.siempre_encima,
            command=self._toggle_top, font=("DejaVu Sans", 8), bg="#f0f0f0"
        ).pack(side=tk.LEFT, padx=4)

        tk.Button(frame_mid, text="⚙", command=self._abrir_config,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=4)
        tk.Button(frame_mid, text="🗑", command=self._reset_chat,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=4)

        # ── Entrada ───────────────────────────────────────────────────────────
        frame_bot = tk.Frame(root, pady=8)
        frame_bot.pack(fill=tk.X, padx=10, side=tk.BOTTOM)

        tk.Button(frame_bot, text="📎", font=("DejaVu Sans", 12),
                  command=self._adjuntar_archivo).pack(side=tk.LEFT, padx=4)

        self.entrada = tk.Text(frame_bot, font=("DejaVu Sans", 11),
                               height=3, width=50, undo=True,
                               relief="solid", bd=1)
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda _: self._on_boton_enviar())

        # ── Botón enviar / stop ───────────────────────────────────────────────
        self.btn_enviar = tk.Button(
            frame_bot, text=" ➤ ", command=self._on_boton_enviar,
            bg="#1a73e8", fg="white", font=("DejaVu Sans", 14, "bold"), width=4)
        self.btn_enviar.pack(side=tk.RIGHT, padx=8)

        self._insertar_info("Sesión iniciada. Ctrl+Enter para enviar.")

    # ── Botón inteligente (enviar / stop) ─────────────────────────────────────

    def _on_boton_enviar(self):
        if self._estado == self.ESTADO_LISTO:
            self._enviar()
        else:
            self._parar()

    def _set_estado_esperando(self):
        self._estado = self.ESTADO_ESPERANDO
        self.btn_enviar.config(text=" ⏹ ", bg="#c62828",
                               font=("DejaVu Sans", 14, "bold"))
        self.root.config(cursor="watch")
        self.entrada.config(state=tk.DISABLED)

    def _set_estado_listo(self):
        self._estado = self.ESTADO_LISTO
        self.btn_enviar.config(text=" ➤ ", bg="#1a73e8",
                               font=("DejaVu Sans", 14, "bold"))
        self.root.config(cursor="")
        self.entrada.config(state=tk.NORMAL)

    def _parar(self):
        self.motor.parar_peticion()
        # La UI se restaurará cuando el callback reciba la respuesta de cancelación

    # ── Indicador "pensando" ──────────────────────────────────────────────────

    # Frames de la animación: puntos que van apareciendo y desapareciendo
    _THINKING_FRAMES = ["⬤○○", "○⬤○", "○○⬤", "○⬤○"]

    def _insertar_thinking(self):
        w = self.chat_log
        w.config(state='normal')

        # Insertamos el prefijo
        w.insert(tk.END, "IA: ", "ia_label")

        # Creamos una marca justo antes del primer frame
        w.mark_set("anim_start", "end-1c")
        w.mark_gravity("anim_start", tk.LEFT)

        # Insertamos el frame inicial y los saltos de línea finales
        w.insert(tk.END, self._THINKING_FRAMES[0], "thinking_anim")

        # Marca justo después del frame
        w.mark_set("anim_end", "end-1c")
        w.mark_gravity("anim_end", tk.RIGHT)

        w.insert(tk.END, "\n\n") # Espacio para la respuesta futura
        w.config(state='disabled')
        w.see(tk.END)

        self._thinking_frame_idx = 0
        self._animar_thinking()

    def _animar_thinking(self):
        if self._estado != self.ESTADO_ESPERANDO:
            return

        w = self.chat_log
        self._thinking_frame_idx = (self._thinking_frame_idx + 1) % len(self._THINKING_FRAMES)
        frame = self._THINKING_FRAMES[self._thinking_frame_idx]

        w.config(state='normal')
        # Borramos exactamente lo que hay entre las dos marcas
        w.delete("anim_start", "anim_end")
        # Insertamos el nuevo frame en esa posición
        w.insert("anim_start", frame, "thinking_anim")
        w.config(state='disabled')

        self._thinking_after_id = self.root.after(420, self._animar_thinking)

    def _borrar_thinking(self):
        after_id = getattr(self, '_thinking_after_id', None)
        if after_id:
            self.root.after_cancel(after_id)

        w = self.chat_log
        w.config(state='normal')
        # Borramos desde el "IA: " hasta el final del bloque de animación
        # Buscamos la línea donde está anim_start para borrar la línea completa
        idx_inicio_linea = w.index("anim_start linestart")
        w.delete(idx_inicio_linea, tk.END)
        w.config(state='disabled')

    # ── Envío asíncrono ───────────────────────────────────────────────────────

    def _enviar(self):
        texto = self.entrada.get("1.0", tk.END).strip()
        if not texto:
            return
        if not self.motor.config.get("api_key") and self.motor.config.get("provider", "").lower() != "ollama":
            messagebox.showwarning("Sin API Key",
                                   "Configura tu API Key en ⚙ antes de enviar.")
            return

        self.entrada.delete("1.0", tk.END)
        self._insertar_usuario(texto)
        self.motor.agregar_mensaje("user", texto)
        self._set_estado_esperando()
        self._insertar_thinking()          # ← indicador animado

        # ── Callback: se ejecuta en el HILO SECUNDARIO ────────────────────────
        # Usamos root.after(0, ...) para pasar la actualización al hilo principal.
        def on_respuesta(respuesta: str, usó_web: bool = False):
            self.root.after(0, lambda: self._procesar_respuesta(respuesta, usó_web))

        self.motor.peticion_api_async(on_respuesta,
                                      busqueda_web=self.busqueda_web.get(),
                                      streaming_callback=self._on_token_streaming)

    def _on_token_streaming(self, token: str):
        """Recibe un token parcial del streaming (hilo secundario)."""
        self.root.after(0, self._insertar_token_ui, token)

    def _insertar_token_ui(self, token: str):
        """Inserta un token en el chat en tiempo real (hilo principal Tkinter)."""
        self.chat_log.config(state='normal')
        if not self._streaming_activo:
            self._borrar_thinking()
            prefijo = "IA 🌐:" if self.motor._ultima_respuesta_con_web else "IA:"
            self._stream_start_index = self.chat_log.index(tk.END)
            self.chat_log.insert(tk.END, f"\n{prefijo} ", "ia_label")
            self._streaming_activo = True
            self._texto_streaming = token
        else:
            self._texto_streaming += token
        self.chat_log.insert(tk.END, token, "normal")
        self.chat_log.see(tk.END)
        self.chat_log.config(state='disabled')

    def _procesar_respuesta(self, respuesta: str, usó_web: bool = False):
        """Siempre ejecutado en el hilo principal de Tkinter."""
        self._borrar_thinking()
        self._set_estado_listo()

        # Limpiar bloque de streaming si estaba activo
        if self._streaming_activo:
            self._streaming_activo = False
            if hasattr(self, '_stream_start_index'):
                self.chat_log.config(state='normal')
                self.chat_log.delete(self._stream_start_index, tk.END)
                self.chat_log.insert(tk.END, "\n")
                self.chat_log.config(state='disabled')

        if not respuesta:
            respuesta = "⚠️ El modelo no devolvió ninguna respuesta (respuesta vacía)."
            usó_web = False

        self._insertar_respuesta_ia(respuesta, web=usó_web)
        if not respuesta.startswith("⏹") and not respuesta.startswith("⚠️"):
            self.motor.agregar_mensaje("assistant", respuesta)

    # ── Inserción en el chat ──────────────────────────────────────────────────

    def _insertar_info(self, texto: str):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, f"  {texto}\n\n", "sys_label")
        self.chat_log.config(state='disabled')
        self.chat_log.see(tk.END)

    def _insertar_usuario(self, texto: str):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, "Tú: ", "user_label")
        self.chat_log.insert(tk.END, texto + "\n\n", "normal")
        self.chat_log.config(state='disabled')
        self.chat_log.see(tk.END)

    def _insertar_respuesta_ia(self, texto: str, web: bool = False):
        prefijo = "IA 🌐:" if web else "IA:"
        self.md.insertar(texto, prefijo_tag="ia_label", prefijo_texto=prefijo)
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

    # ── Controles dinámicos ───────────────────────────────────────────────────

    def _actualizar_controles(self):
        self.chk_web.config(state=tk.NORMAL)
        self._actualizar_caps_label()

    def _actualizar_caps_label(self):
        caps   = self.motor.capacidades_modelo_actual()
        partes = []
        if caps.get("vision"):   partes.append("📷 Vision")
        if caps.get("tools"):    partes.append("🔧 Tools")
        if caps.get("long_ctx"): partes.append("📄 Ctx largo")
        self.lbl_caps.config(text="  ".join(partes) if partes else "")

    def _mostrar_info_seguridad(self):
        if self.gc.usa_keyring:
            self.lbl_sec.config(text="🔐 keyring del SO", fg="#1565c0")
        else:
            self.lbl_sec.config(text="🔒 PBKDF2-SHA256", fg="#6a1b9a")

    def _toggle_top(self):
        self.root.attributes("-topmost", self.siempre_encima.get())

    # ── Reset ─────────────────────────────────────────────────────────────────

    def _reset_chat(self):
        self.motor.limpiar_historial()
        self.chat_log.config(state='normal')
        self.chat_log.delete("1.0", tk.END)
        self.chat_log.config(state='disabled')
        self._insertar_info(">>> Sesión limpia.")

    # ── Adjuntar archivo ──────────────────────────────────────────────────────

    def _adjuntar_archivo(self):
        tipos = [("Texto / Código", "*.txt *.py *.js *.html *.css *.json *.c *.cpp *.md"),
                 ("Todos", "*.*")]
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

    # ── Configuración ─────────────────────────────────────────────────────────

    def _abrir_config(self):
        top = tk.Toplevel(self.root)
        top.title("⚙ Configuración")
        top.geometry("440x500")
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
                            width=26)
        cb_m.set(self.motor.config["model"])
        cb_m.pack(side=tk.LEFT)
        lbl_sync = tk.Label(fm, text="", font=("DejaVu Sans", 7), fg="#888")
        lbl_sync.pack(side=tk.LEFT, padx=5)

        def refresh():
            lbl_sync.config(text="…")
            top.update_idletasks()
            self.motor.config["api_key"] = en_k.get()
            if cb_p.get() == "Ollama":
                self.motor.config["ollama_host"] = en_host.get()
            ok = self.motor.sincronizar_modelos(cb_p.get())
            cb_m['values'] = self.motor.modelos_sugeridos[cb_p.get()]
            lbl_sync.config(text="✓" if ok else "✗ sin red")

        tk.Button(fm, text="🔄", command=refresh).pack(side=tk.LEFT, padx=2)

        # ── Host (Ollama) ──────────────────────────────────────────────────────
        frame_host = tk.Frame(top)
        tk.Label(frame_host, text="Host:puerto:", font=("DejaVu Sans", 9, "bold")).pack(side=tk.LEFT)
        en_host = tk.Entry(frame_host, width=25)
        en_host.insert(0, self.motor.config.get("ollama_host", "localhost:11434"))
        en_host.pack(side=tk.LEFT, padx=4)

        def mostrar_host_ollama():
            if cb_p.get() == "Ollama":
                frame_host.pack(pady=(8, 2), fill=tk.X, padx=20)
            else:
                frame_host.pack_forget()

        mostrar_host_ollama()

        def on_provider_change(_=None):
            cb_m.config(values=self.motor.modelos_sugeridos[cb_p.get()])
            cb_m.set("")
            lbl_sync.config(text="")
            mostrar_host_ollama()
            mostrar_api_key()

        cb_p.bind("<<ComboboxSelected>>", on_provider_change)

        # ── API Key (oculta para Ollama) ─────────────────────────────────────
        frame_api_key = tk.Frame(top)
        tk.Label(frame_api_key, text="API KEY:", font=("DejaVu Sans", 9, "bold")).pack(pady=(8, 2))
        en_k = tk.Entry(frame_api_key, width=42, show="*")
        en_k.insert(0, self.motor.config["api_key"])
        en_k.pack(pady=4)

        def mostrar_api_key():
            if cb_p.get() == "Ollama":
                frame_api_key.pack_forget()
            else:
                frame_api_key.pack(pady=(8, 2))

        mostrar_api_key()

        # ── Sección contraseña maestra ────────────────────────────────────────
        sep = tk.Frame(top, height=1, bg="#cccccc")
        sep.pack(fill=tk.X, padx=20, pady=8)

        tk.Label(top, text="Contraseña maestra (opcional, solo para cifrado local):",
                 font=("DejaVu Sans", 8), fg="#555").pack()
        tk.Label(top, text="Déjala vacía para no usar. Si la cambias, vuelve a guardar la API Key.",
                 font=("DejaVu Sans", 7), fg="#999").pack()

        fm_master = tk.Frame(top)
        fm_master.pack(pady=4)
        en_master = tk.Entry(fm_master, width=30, show="*")
        en_master.pack(side=tk.LEFT)
        # Si ya tiene master configurado mostramos placeholder
        if self.gc._master:
            en_master.insert(0, self.gc._master)

        # Indicador nivel de seguridad activo
        nivel_txt = "🔐 keyring del SO (nivel máximo)" if self.gc.usa_keyring else "🔒 PBKDF2-SHA256 (fichero local)"
        tk.Label(top, text=nivel_txt, font=("DejaVu Sans", 7), fg="#1565c0").pack()

        # Preview capacidades
        lbl_prev = tk.Label(top, text="", font=("DejaVu Sans", 7), fg="#2e7d32")
        lbl_prev.pack()

        def on_model_select(_=None):
            mid  = cb_m.get()
            caps = {**{"vision": False, "tools": False, "long_ctx": False},
                    **self.motor.CAPACIDADES_CONOCIDAS.get(mid, {})}
            partes = []
            if caps["vision"]:   partes.append("📷 Vision")
            if caps["tools"]:    partes.append("🔧 Tools")
            if caps["long_ctx"]: partes.append("📄 Ctx largo")
            lbl_prev.config(text="  ".join(partes) if partes else "Sin capacidades mapeadas")

        cb_m.bind("<<ComboboxSelected>>", on_model_select)

        fb = tk.Frame(top)
        fb.pack(pady=14)

        def guardar():
            p      = cb_p.get()
            m      = cb_m.get()
            key    = en_k.get()
            master = en_master.get()
            if not m:
                messagebox.showwarning("Sin modelo", "Selecciona un modelo.", parent=top)
                return
            # Guardar host de Ollama si aplica
            if p == "Ollama":
                self.motor.config["ollama_host"] = en_host.get()
            # Actualizar master password en el GestorClaves
            self.gc._master = master
            self.motor.guardar_config(p, m, key, self.busqueda_web.get())
            self.var_proveedor.set(p)
            self.lbl_status.config(text=f"MODO: {p.upper()}")
            self.lbl_model.config(text=f"MODELO: {m}")
            self._actualizar_caps_label()
            self._mostrar_info_seguridad()
            top.destroy()

        tk.Button(fb, text="GUARDAR", command=guardar,
                  bg="#4CAF50", fg="white", width=12).pack(side=tk.LEFT, padx=6)
        tk.Button(fb, text="LIMPIAR",
                  command=lambda: (en_k.delete(0, tk.END), cb_m.set(""),
                                   en_master.delete(0, tk.END)),
                  bg="#f44336", fg="white", width=12).pack(side=tk.LEFT, padx=6)


# ══════════════════════════════════════════════════════════════════════════════
# PUNTO DE ENTRADA
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    root = tk.Tk()
    app  = LightGPT(root)
    root.mainloop()
