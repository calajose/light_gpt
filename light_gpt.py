"""
LightGPT v2.1.0
=================================================
Cambios y mejoras respecto a v2.0.0:

  [NEW] Nuevos proveedores de IA (10 en total)
    - Kilo.ai (Kilo AI Gateway): https://ai-gateway.kilo.ai/api/v1
    - TokenRouter: https://api.tokenrouter.com/v1
      (soporte opcional de api.tokenrouter.io si se introduce clave tr_...)
    - Custom OpenAI: cualquier endpoint compatible OpenAI
      (LM Studio, llama.cpp, vLLM, DeepSeek, etc.) con Base URL editable.

  [NEW] Nuevas opciones de uso
    - Multiclave por proveedor (keyring y cifrado local por proveedor,
      con migración transparente desde light_gpt.json v1.9/v2.0).
    - Checkbox "Solo gratuitos" en Configuración para Kilo.ai y OpenRouter.
    - Streaming universal en tiempo real (SSE + NDJSON) para todos los
      proveedores compatibles.
    - System Prompts (Asistente conciso, Programador, Traductor, Personalizado)
      y control de Temperatura (0.0 - 1.5).
    - Guardar / cargar conversaciones en Markdown (.md) y JSON (.json).
    - Selector rápido de proveedor y modelo en la barra principal.
    - Modo CLI ligero opcional (ej. `python3 light_gpt.py -p "hola"` o stdin)
      sin necesidad de levantar Tkinter.

  [FIX] Correcciones de auditoría
    - Rutas de light_gpt.json y light_gpt_salt.bin ancladas al directorio
      del script (evita fallos al lanzar desde .desktop).
    - UI 100% no bloqueante (sincronización de modelos en hilo secundario).
    - Manejo correcto de errores HTTP (401/403/404/429/5xx) y saneado del
      historial cuando una petición falla o se cancela.
    - Cifrado local mejorado (nonce aleatorio + flujo SHA-256 + HMAC-SHA256,
      compatibilidad transparente con cifrados v1.9/v2.0).
    - Cierre garantizado de conexiones HTTP y soporte http:// / https:// en
      host de Ollama y URLs personalizadas.
    - Adjuntar archivo conservando el texto previo y limitando tamaño.
    - Mejoras en MarkdownTk (H4-H6, listas numeradas, feedback al copiar)
      y destrucción de botones al limpiar chat (sin fugas de memoria).

Arquitectura:
  GestorClaves  → Cifrado y almacenamiento seguro (independiente de UI)
  MotorIA       → Conexiones, streaming, historial, exportación y CLI
  MarkdownTk    → Renderizador Markdown para Tkinter (sin deps)
  LightGPT      → Interfaz Tkinter ultraligera
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import sys
import threading
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
from urllib.parse import urlparse
from datetime import datetime


# ══════════════════════════════════════════════════════════════════════════════
# CONSTANTES GLOBALES Y PERFILES
# ══════════════════════════════════════════════════════════════════════════════

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_ADJUNTAR_BYTES = 256 * 1024  # 256 KB para no saturar RAM/Tkinter en Atom
MAX_STREAM_SIN_GUARDAR = 512 * 1024  # 512 KB de seguridad en streaming

PROVEEDORES_DEFAULT = [
    "Google",
    "Groq",
    "Cohere",
    "Mistral",
    "NVIDIA",
    "OpenRouter",
    "Kilo.ai",
    "TokenRouter",
    "Ollama",
    "Custom OpenAI",
]

PROVEEDORES_SIN_CLAVE = {"ollama", "custom openai"}

SYSTEM_PROMPTS_PREDEFINIDOS = {
    "Ninguno": "",
    "Asistente conciso": "Responde de forma clara, directa y concisa en español, sin rodeos innecesarios.",
    "Programador": "Eres un asistente experto en programación. Proporciona código limpio, eficiente y bien estructurado, indicando lenguaje y posibles errores.",
    "Traductor": "Eres un traductor profesional. Traduce el texto del usuario al idioma solicitado (por defecto inglés si no se especifica), conservando formato y significado.",
    "Personalizado": "",
}

CLAVES_SUGERIDAS_DEFAULT = {
    "Google": ["gemini-2.0-flash", "gemini-1.5-flash"],
    "Groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    "Cohere": ["command-r", "command-light"],
    "Mistral": ["mistral-small-latest", "open-mistral-7b"],
    "NVIDIA": [
        "meta/llama-3.1-70b-instruct",
        "meta/llama-3.1-8b-instruct",
        "nvidia/nemotron-4-340b-instruct",
    ],
    "OpenRouter": ["openrouter/free"],
    "Kilo.ai": ["kilo-auto/free", "kilo-auto/efficient"],
    "TokenRouter": [],
    "Ollama": [],
    "Custom OpenAI": [],
}


def normalizar_proveedor(nombre: str) -> str:
    """Devuelve el nombre canónico del proveedor sin importar mayúsculas/espacios."""
    if not nombre:
        return "Google"
    limpio = nombre.strip().lower()
    mapa = {p.lower(): p for p in PROVEEDORES_DEFAULT}
    alias = {
        "kilo": "Kilo.ai",
        "kilo.ai": "Kilo.ai",
        "kilocode": "Kilo.ai",
        "tokenrouter": "TokenRouter",
        "tokenrouter.com": "TokenRouter",
        "tokenrouter.io": "TokenRouter",
        "custom": "Custom OpenAI",
        "openai": "Custom OpenAI",
        "openai-compatible": "Custom OpenAI",
        "openai compatible": "Custom OpenAI",
        "ollama": "Ollama",
        "openrouter": "OpenRouter",
        "google": "Google",
        "gemini": "Google",
        "groq": "Groq",
        "cohere": "Cohere",
        "mistral": "Mistral",
        "nvidia": "NVIDIA",
    }
    if limpio in alias:
        return alias[limpio]
    return mapa.get(limpio, nombre.strip())


def _parsear_url_host(url_o_host: str, esquema_default: str = "https", puerto_default: int = 443):
    """
    Parsea un host o URL completa (ej. 'localhost:11434', 'http://127.0.0.1:1234/v1',
    'https://api.tokenrouter.com/v1') y devuelve (usar_https, host, port, base_path).
    """
    texto = (url_o_host or "").strip()
    if not texto:
        return esquema_default == "https", "", puerto_default, ""

    if "://" not in texto:
        texto = f"{esquema_default}://{texto}"

    parsed = urlparse(texto)
    usar_https = (parsed.scheme or esquema_default).lower() == "https"
    host = parsed.hostname or "localhost"
    port = parsed.port or (443 if usar_https else 80)
    base_path = (parsed.path or "").rstrip("/")
    return usar_https, host, port, base_path


def _desplazar_xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


# ══════════════════════════════════════════════════════════════════════════════
# MÓDULO 0: GESTOR DE CLAVES
# ══════════════════════════════════════════════════════════════════════════════

class GestorClaves:
    """
    Almacenamiento seguro de API Keys por proveedor con dos niveles:

    Nivel A — keyring del sistema operativo (preferido, sin escritura en disco).
    Nivel B — PBKDF2-HMAC-SHA256 + flujo SHA-256 con nonce aleatorio + HMAC-SHA256
              guardado en JSON (fallback sin dependencias externas).

    Compatible con formatos anteriores (v1.9 y v2.0 XOR estático).
    """

    SERVICIO = "LightGPT"
    USUARIO_LEGACY = "api_key"
    VERSION_CIFRADO = "v21"
    SALT_FILENAME = "light_gpt_salt.bin"
    PBKDF2_ITER = 200_000

    def __init__(self, master_password: str = "", base_dir: str = BASE_DIR):
        self._master = master_password
        self.base_dir = base_dir
        self.salt_path = os.path.join(base_dir, self.SALT_FILENAME)
        self.config_path = os.path.join(base_dir, "light_gpt.json")
        self._cache_clave = None
        self._cache_token = None
        self._keyring_ok = self._probar_keyring()

    def _invalidar_cache(self):
        self._cache_clave = None
        self._cache_token = None

    def set_master_password(self, master_password: str):
        if master_password != self._master:
            self._master = master_password
            self._invalidar_cache()

    def _usuario_keyring(self, proveedor: str) -> str:
        prov = normalizar_proveedor(proveedor)
        return f"api_key:{prov}"

    def _probar_keyring(self) -> bool:
        try:
            import keyring
            keyring.set_password(self.SERVICIO, "__test__", "ok")
            val = keyring.get_password(self.SERVICIO, "__test__")
            keyring.delete_password(self.SERVICIO, "__test__")
            return val == "ok"
        except Exception:
            return False

    @property
    def usa_keyring(self) -> bool:
        return self._keyring_ok

    # ── API pública por proveedor ──────────────────────────────────────────────

    def guardar(self, api_key: str, proveedor: str = "Google") -> str:
        """Guarda la clave de un proveedor. Devuelve 'keyring' o 'pbkdf2'."""
        prov = normalizar_proveedor(proveedor)
        if self._keyring_ok:
            try:
                import keyring
                usuario = self._usuario_keyring(prov)
                if api_key:
                    keyring.set_password(self.SERVICIO, usuario, api_key)
                else:
                    try:
                        keyring.delete_password(self.SERVICIO, usuario)
                    except Exception:
                        pass
                return "keyring"
            except Exception:
                pass

        # Fallback local: devolvemos 'pbkdf2' (se persiste vía cifrar_para_json)
        _ = self.cifrar_para_json(api_key)
        return "pbkdf2"

    def cargar(self, proveedor: str = "Google") -> str:
        """Carga la clave del proveedor desde keyring o light_gpt.json."""
        prov = normalizar_proveedor(proveedor)
        if self._keyring_ok:
            try:
                import keyring
                val = keyring.get_password(self.SERVICIO, self._usuario_keyring(prov))
                if val:
                    return val
                # Compatibilidad v2.0: clave única guardada en USUARIO_LEGACY
                legacy = keyring.get_password(self.SERVICIO, self.USUARIO_LEGACY)
                if legacy:
                    return legacy
            except Exception:
                pass
        return self._cargar_pbkdf2(prov)

    def borrar(self, proveedor: str = None):
        """Borra la clave de un proveedor (o todas si proveedor is None)."""
        if self._keyring_ok:
            try:
                import keyring
                if proveedor:
                    usuarios = [self._usuario_keyring(proveedor), self.USUARIO_LEGACY]
                else:
                    usuarios = [self.USUARIO_LEGACY] + [
                        self._usuario_keyring(p) for p in PROVEEDORES_DEFAULT
                    ]
                for u in usuarios:
                    try:
                        keyring.delete_password(self.SERVICIO, u)
                    except Exception:
                        pass
            except Exception:
                pass

        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if proveedor is None:
                    data.pop("api_key", None)
                    data.pop("api_keys", None)
                else:
                    prov = normalizar_proveedor(proveedor)
                    if isinstance(data.get("api_keys"), dict):
                        data["api_keys"].pop(prov, None)
                        data["api_keys"].pop(prov.lower(), None)
                    data.pop("api_key", None)
                with open(self.config_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception:
                pass

    # ── Nivel B: PBKDF2 + SHA-256-CTR con nonce + HMAC-SHA256 ──────────────────

    def _obtener_o_crear_salt(self) -> bytes:
        if os.path.exists(self.salt_path):
            with open(self.salt_path, "rb") as f:
                salt = f.read()
            if len(salt) == 32:
                return salt
        salt = secrets.token_bytes(32)
        with open(self.salt_path, "wb") as f:
            f.write(salt)
        try:
            os.chmod(self.salt_path, 0o600)
        except OSError:
            pass
        self._invalidar_cache()
        return salt

    def _obtener_claves_derivadas(self):
        """
        Deriva una sola vez por contraseña:
          (clave_cifrado_32B, clave_hmac_32B, token_verificacion_hex)
        """
        if self._cache_clave is not None:
            return self._cache_clave

        salt = self._obtener_o_crear_salt()
        password = self._master.encode("utf-8") if self._master else b"__sin_master__"
        material = hashlib.pbkdf2_hmac(
            "sha256", password, salt, self.PBKDF2_ITER, dklen=64
        )
        k_enc = material[:32]
        k_mac = material[32:]
        token = hmac.new(k_mac, b"LightGPT-verify-v21", hashlib.sha256).hexdigest()
        self._cache_clave = (k_enc, k_mac, token)
        return self._cache_clave

    def token_verificacion(self) -> str:
        _, _, token = self._obtener_claves_derivadas()
        return token

    def verificar_master(self, token_esperado: str) -> bool:
        if not token_esperado:
            return True
        _, _, token_actual = self._obtener_claves_derivadas()
        return hmac.compare_digest(token_actual, token_esperado)

    @staticmethod
    def _keystream_sha256(k_enc: bytes, nonce: bytes, longitud: int) -> bytes:
        salida = bytearray()
        contador = 0
        while len(salida) < longitud:
            bloque = hashlib.sha256(k_enc + nonce + contador.to_bytes(4, "big")).digest()
            salida.extend(bloque)
            contador += 1
        return bytes(salida[:longitud])

    def cifrar_para_json(self, api_key: str) -> str:
        """
        Cifra la API key para guardar en JSON.
        Formato v21: 'v21:<base64(nonce16 + ciphertext + hmac32)>'.
        """
        if not api_key:
            return ""
        k_enc, k_mac, _ = self._obtener_claves_derivadas()
        nonce = secrets.token_bytes(16)
        plano = api_key.encode("utf-8")
        stream = self._keystream_sha256(k_enc, nonce, len(plano))
        cifrado = bytes(a ^ b for a, b in zip(plano, stream))
        tag = hmac.new(k_mac, nonce + cifrado, hashlib.sha256).digest()
        return f"{self.VERSION_CIFRADO}:{base64.b64encode(nonce + cifrado + tag).decode('ascii')}"

    def descifrar_de_json(self, texto_cifrado: str) -> str:
        """
        Descifra una API key desde JSON.
        Soporta formato v21 (autenticado) y formato legado v20 (XOR hex).
        Devuelve "" si la contraseña es incorrecta o el dato está dañado.
        """
        if not texto_cifrado:
            return ""
        try:
            if texto_cifrado.startswith(f"{self.VERSION_CIFRADO}:"):
                raw = base64.b64decode(texto_cifrado.split(":", 1)[1])
                if len(raw) < 48:
                    return ""
                nonce = raw[:16]
                cifrado = raw[16:-32]
                tag = raw[-32:]
                k_enc, k_mac, _ = self._obtener_claves_derivadas()
                tag_esperado = hmac.new(k_mac, nonce + cifrado, hashlib.sha256).digest()
                if not hmac.compare_digest(tag, tag_esperado):
                    return ""
                stream = self._keystream_sha256(k_enc, nonce, len(cifrado))
                plano = bytes(a ^ b for a, b in zip(cifrado, stream))
                return plano.decode("utf-8")

            # Compatibilidad v2.0 (XOR-256 en hex plano)
            cifrado = bytes.fromhex(texto_cifrado)
            k_enc, _, _ = self._obtener_claves_derivadas()
            plano = _desplazar_xor(cifrado, k_enc)
            return plano.decode("utf-8")
        except Exception:
            return ""

    def _cargar_pbkdf2(self, proveedor: str) -> str:
        if not os.path.exists(self.config_path):
            return ""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            storage = data.get("key_storage", "v19")
            api_keys = data.get("api_keys")
            if isinstance(api_keys, dict):
                entrada = api_keys.get(proveedor) or api_keys.get(proveedor.lower(), "")
                if entrada:
                    return self.descifrar_de_json(entrada) if storage != "v19" else self.migrar_v19(entrada)
            hex_key = data.get("api_key", "")
            if not hex_key:
                return ""
            if storage == "v19":
                return self.migrar_v19(hex_key)
            return self.descifrar_de_json(hex_key)
        except Exception:
            return ""

    # ── Compatibilidad con v1.9 (XOR simple) ──────────────────────────────────

    @staticmethod
    def migrar_v19(hex_viejo: str, cipher_key: str = "L@_Piedad") -> str:
        try:
            raw = bytes.fromhex(hex_viejo).decode("utf-8")
            return "".join(
                chr(ord(c) ^ ord(cipher_key[i % len(cipher_key)]))
                for i, c in enumerate(raw)
            )
        except Exception:
            return ""


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 1: MOTOR IA
# ══════════════════════════════════════════════════════════════════════════════

class MotorIA:
    """
    Núcleo del sistema. Gestiona conexiones, streaming, historial,
    system prompts, exportación y sincronización de modelos.
    """

    CONFIG_FILENAME = "light_gpt.json"

    CAPACIDADES_DEFAULT = {
        "gemini-2.0-flash": {"vision": True, "tools": True, "long_ctx": True},
        "gemini-1.5-flash": {"vision": True, "tools": True, "long_ctx": True},
        "gemini-1.5-pro": {"vision": True, "tools": True, "long_ctx": True},
        "llama-3.3-70b-versatile": {"vision": False, "tools": True, "long_ctx": False},
        "llama-3.1-8b-instant": {"vision": False, "tools": False, "long_ctx": False},
        "command-r": {"vision": False, "tools": True, "long_ctx": True},
        "command-light": {"vision": False, "tools": False, "long_ctx": False},
        "mistral-small-latest": {"vision": False, "tools": True, "long_ctx": False},
        "open-mistral-7b": {"vision": False, "tools": False, "long_ctx": False},
        "meta/llama-3.1-70b-instruct": {"vision": False, "tools": True, "long_ctx": False},
        "meta/llama-3.1-8b-instruct": {"vision": False, "tools": False, "long_ctx": False},
        "nvidia/nemotron-4-340b-instruct": {"vision": False, "tools": True, "long_ctx": False},
        "kilo-auto/free": {"vision": True, "tools": True, "long_ctx": True},
        "kilo-auto/efficient": {"vision": True, "tools": True, "long_ctx": True},
        "openrouter/free": {"vision": True, "tools": True, "long_ctx": True},
    }

    MODELOS_SUGERIDOS_DEFAULT = CLAVES_SUGERIDAS_DEFAULT

    def __init__(self, gestor_claves: GestorClaves, base_dir: str = BASE_DIR):
        self.gc = gestor_claves
        self.base_dir = base_dir
        self.config_path = os.path.join(base_dir, self.CONFIG_FILENAME)
        self.historial = []
        self._lock = threading.RLock()
        self.modelos_sugeridos = {k: list(v) for k, v in self.MODELOS_SUGERIDOS_DEFAULT.items()}
        self.todos_modelos = {}  # prov -> lista completa (para filtrar solo_free sin re-descargar)
        self.capacidades_conocidas = {k: dict(v) for k, v in self.CAPACIDADES_DEFAULT.items()}
        # Alias por compatibilidad externa
        self.CAPACIDADES_CONOCIDAS = self.capacidades_conocidas
        self._conn_activa = None
        self._evento_stop = threading.Event()
        self._ultima_respuesta_con_web = False
        self.config = self._cargar_config()

    # ── Configuración y Multiclaves ────────────────────────────────────────────

    def _defaults_config(self) -> dict:
        return {
            "provider": "Google",
            "model": "gemini-2.0-flash",
            "api_key": "",
            "api_keys": {},
            "key_storage": "pbkdf2",
            "master_verify": "",
            "ollama_host": "localhost:11434",
            "tokenrouter_host": "https://api.tokenrouter.com/v1",
            "custom_openai_url": "http://localhost:1234/v1",
            "custom_openai_model": "",
            "busqueda_web": False,
            "solo_gratis": True,
            "system_prompt_preset": "Ninguno",
            "system_prompt_custom": "",
            "temperature": 0.7,
        }

    def _cargar_config(self) -> dict:
        defaults = self._defaults_config()
        if not os.path.exists(self.config_path):
            return defaults
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return defaults

            cfg = {**defaults, **data}
            prov = normalizar_proveedor(cfg.get("provider", "Google"))
            cfg["provider"] = prov

            # Cargar todas las claves por proveedor (multiclave + migración legado)
            storage = data.get("key_storage", "v19")
            api_keys_raw = data.get("api_keys") if isinstance(data.get("api_keys"), dict) else {}
            claves_cargadas = {}

            # Si había clave única legado v1.9/v2.0, asociarla al proveedor guardado
            legacy_hex = data.get("api_key", "")
            if not api_keys_raw and legacy_hex and prov.lower() not in PROVEEDORES_SIN_CLAVE:
                api_keys_raw = {prov: legacy_hex}

            todos_provs = list(dict.fromkeys(PROVEEDORES_DEFAULT + list(api_keys_raw.keys())))
            for p_raw in todos_provs:
                p = normalizar_proveedor(p_raw)
                if p.lower() in PROVEEDORES_SIN_CLAVE:
                    continue
                clave = ""
                if self.gc.usa_keyring:
                    clave = self.gc.cargar(p)
                if not clave and api_keys_raw:
                    entrada = api_keys_raw.get(p) or api_keys_raw.get(p.lower(), "")
                    if entrada:
                        if storage == "v19":
                            clave = GestorClaves.migrar_v19(entrada)
                        else:
                            clave = self.gc.descifrar_de_json(entrada)
                if clave:
                    claves_cargadas[p] = clave

            cfg["api_keys"] = claves_cargadas
            cfg["api_key"] = claves_cargadas.get(prov, "")
            try:
                cfg["temperature"] = max(0.0, min(1.5, float(cfg.get("temperature", 0.7))))
            except (TypeError, ValueError):
                cfg["temperature"] = 0.7
            cfg["solo_gratis"] = bool(cfg.get("solo_gratis", True))
            return cfg
        except Exception:
            return defaults

    def obtener_api_key(self, proveedor: str = None) -> str:
        prov = normalizar_proveedor(proveedor or self.config.get("provider", "Google"))
        if prov.lower() in PROVEEDORES_SIN_CLAVE:
            return ""
        return self.config.get("api_keys", {}).get(prov, "")

    def establecer_api_key(self, proveedor: str, api_key: str):
        prov = normalizar_proveedor(proveedor)
        claves = self.config.setdefault("api_keys", {})
        if api_key:
            claves[prov] = api_key.strip()
        else:
            claves.pop(prov, None)
        if prov == normalizar_proveedor(self.config.get("provider", "")):
            self.config["api_key"] = claves.get(prov, "")

    def guardar_config(
        self,
        provider: str,
        model: str,
        api_key: str = None,
        busqueda_web: bool = None,
        **extras,
    ):
        prov = normalizar_proveedor(provider)
        with self._lock:
            self.config["provider"] = prov
            self.config["model"] = model.strip()
            if api_key is not None:
                if prov.lower() not in PROVEEDORES_SIN_CLAVE:
                    self.establecer_api_key(prov, api_key.strip())
            else:
                self.config["api_key"] = self.obtener_api_key(prov)
            if busqueda_web is not None:
                self.config["busqueda_web"] = bool(busqueda_web)

            for campo in (
                "ollama_host",
                "tokenrouter_host",
                "custom_openai_url",
                "custom_openai_model",
                "solo_gratis",
                "system_prompt_preset",
                "system_prompt_custom",
                "temperature",
            ):
                if campo in extras and extras[campo] is not None:
                    val = extras[campo]
                    if campo == "temperature":
                        try:
                            val = max(0.0, min(1.5, float(val)))
                        except (TypeError, ValueError):
                            val = 0.7
                    elif campo == "solo_gratis":
                        val = bool(val)
                    self.config[campo] = val

            self._persistir_config_disco()

    def _persistir_config_disco(self):
        datos_json = {k: v for k, v in self.config.items() if k != "api_keys"}
        datos_json["api_keys"] = {}
        datos_json["api_key"] = ""

        claves = self.config.get("api_keys", {})
        if self.gc.usa_keyring:
            # Sincronizar claves con keyring del SO; en disco solo se guarda un mapa vacío
            for p in PROVEEDORES_DEFAULT:
                if p.lower() in PROVEEDORES_SIN_CLAVE:
                    continue
                clave = claves.get(p, "")
                self.gc.guardar(clave, proveedor=p)
            try:
                import keyring
                keyring.delete_password(self.gc.SERVICIO, self.gc.USUARIO_LEGACY)
            except Exception:
                pass
            datos_json["key_storage"] = "keyring"
            datos_json["master_verify"] = ""
        else:
            # Cifrar cada proveedor en JSON usando un único método consistente
            datos_json["key_storage"] = "pbkdf2"
            datos_json["master_verify"] = self.gc.token_verificacion() if claves else ""
            for p, clave in claves.items():
                if clave:
                    datos_json["api_keys"][p] = self.gc.cifrar_para_json(clave)

        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(datos_json, f, ensure_ascii=False, indent=2)
            try:
                os.chmod(self.config_path, 0o600)
            except OSError:
                pass
        except OSError:
            pass

    def cambiar_proveedor_activo(self, nuevo_proveedor: str):
        prov = normalizar_proveedor(nuevo_proveedor)
        self.config["provider"] = prov
        self.config["api_key"] = self.obtener_api_key(prov)
        if prov == "Custom OpenAI" and self.config.get("custom_openai_model"):
            self.config["model"] = self.config["custom_openai_model"]
        else:
            sugeridos = self.modelos_sugeridos.get(prov, [])
            if sugeridos and self.config.get("model") not in sugeridos:
                self.config["model"] = sugeridos[0]

    def obtener_system_prompt(self) -> str:
        preset = self.config.get("system_prompt_preset", "Ninguno")
        if preset == "Personalizado":
            return (self.config.get("system_prompt_custom") or "").strip()
        return SYSTEM_PROMPTS_PREDEFINIDOS.get(preset, "").strip()

    # ── Capacidades ────────────────────────────────────────────────────────────

    def capacidades_modelo(self, modelo: str = None) -> dict:
        m = modelo if modelo is not None else self.config.get("model", "")
        defaults = {"vision": False, "tools": False, "long_ctx": False}
        info = self.capacidades_conocidas.get(m, {})
        if not info:
            low = (m or "").lower()
            es_v = any(x in low for x in ("vision", "vl", "pixtral", "omni", "llava", "gpt-4o", "gemini"))
            info = {"vision": es_v, "tools": True, "long_ctx": "gemini" in low or "128k" in low}
        return {**defaults, **info}

    def capacidades_modelo_actual(self) -> dict:
        return self.capacidades_modelo(self.config.get("model", ""))

    def modelo_soporta(self, cap: str) -> bool:
        return self.capacidades_modelo_actual().get(cap, False)

    # ── Historial y Exportación ────────────────────────────────────────────────

    def agregar_mensaje(self, role: str, content: str):
        with self._lock:
            self.historial.append({"role": role, "content": content})

    def quitar_ultimo_si_rol(self, role: str):
        with self._lock:
            if self.historial and self.historial[-1].get("role") == role:
                self.historial.pop()

    def limpiar_historial(self):
        with self._lock:
            self.historial.clear()

    def exportar_markdown(self) -> str:
        lineas = [
            f"# Conversación LightGPT",
            f"- **Fecha:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"- **Proveedor:** {self.config.get('provider', '')}",
            f"- **Modelo:** {self.config.get('model', '')}",
            "",
            "---",
            "",
        ]
        for msg in self.historial:
            rol = "Tú" if msg.get("role") == "user" else "IA"
            lineas.append(f"## {rol}\n\n{msg.get('content', '')}\n")
        return "\n".join(lineas)

    def exportar_json(self) -> str:
        payload = {
            "version": "2.1.0",
            "fecha": datetime.now().isoformat(timespec="seconds"),
            "provider": self.config.get("provider", ""),
            "model": self.config.get("model", ""),
            "historial": list(self.historial),
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def importar_json(self, contenido_json: str) -> int:
        data = json.loads(contenido_json)
        if not isinstance(data, dict) or not isinstance(data.get("historial"), list):
            raise ValueError("Formato de historial JSON no válido.")
        mensajes_limpios = []
        for m in data["historial"]:
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
                mensajes_limpios.append({"role": m["role"], "content": m["content"]})
        with self._lock:
            self.historial = mensajes_limpios
        return len(mensajes_limpios)

    # ── Búsqueda Web (DuckDuckGo) ──────────────────────────────────────────────

    def _buscar_duckduckgo(self, query: str) -> str:
        try:
            from ddgs import DDGS
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=4))
                if not results:
                    return ""
                snippets = []
                for r in results:
                    s = (r.get("body") or "").strip()[:500]
                    titulo = (r.get("title") or "").strip()
                    href = (r.get("href") or "").strip()
                    if s:
                        cabecera = f"[{titulo}]({href})" if titulo and href else titulo
                        snippets.append(f"{cabecera}: {s}" if cabecera else s)
                return "\n\n".join(snippets)
        except Exception:
            return ""

    @staticmethod
    def _envolver_consulta_web(query: str, contexto_web: str) -> str:
        return (
            f"Contexto de búsqueda web (DuckDuckGo):\n{contexto_web}\n\n"
            f"Responde a la siguiente instrucción usando la información anterior de forma concisa:\n{query}"
        )

    # ── Construcción de petición por proveedor ─────────────────────────────────

    def _resolver_tokenrouter_endpoint(self, key: str):
        """
        Por defecto usa https://api.tokenrouter.com/v1.
        Si el usuario puso una clave con prefijo 'tr_' y no personalizó el host
        manualmente a tokenrouter.io, selecciona automáticamente api.tokenrouter.io.
        """
        cfg_host = (self.config.get("tokenrouter_host") or "https://api.tokenrouter.com/v1").strip()
        if key.startswith("tr_") and "api.tokenrouter.com" in cfg_host:
            cfg_host = "https://api.tokenrouter.io/v1"
        usar_https, host, port, base_path = _parsear_url_host(cfg_host, "https", 443)
        if not base_path:
            base_path = "/v1"
        return usar_https, host, port, base_path

    def _construir_peticion(
        self,
        proveedor: str,
        modelo: str,
        key: str,
        busqueda_web: bool,
        stream: bool,
        history_snapshot: list,
    ) -> dict:
        p = proveedor.lower()
        sys_prompt = self.obtener_system_prompt()
        temp = float(self.config.get("temperature", 0.7))
        messages = list(history_snapshot)

        inyectar_ddg = busqueda_web and p in (
            "groq",
            "mistral",
            "openrouter",
            "kilo.ai",
            "tokenrouter",
            "nvidia",
            "cohere",
            "ollama",
            "custom openai",
        )
        uso_ddg = False
        if inyectar_ddg and messages:
            query = messages[-1]["content"]
            ddg_ctx = self._buscar_duckduckgo(query)
            if ddg_ctx:
                nuevo_texto = self._envolver_consulta_web(query, ddg_ctx)
                messages[-1] = {"role": "user", "content": nuevo_texto}
                uso_ddg = True

        headers = {"Content-Type": "application/json"}

        if p == "google":
            contents = []
            for msg in messages:
                rol = "model" if msg["role"] == "assistant" else "user"
                contents.append({"role": rol, "parts": [{"text": msg["content"]}]})
            payload = {
                "contents": contents,
                "generationConfig": {"temperature": temp},
            }
            if sys_prompt:
                payload["systemInstruction"] = {"parts": [{"text": sys_prompt}]}
            if busqueda_web:
                payload["tools"] = [{"google_search": {}}]
            url = f"/v1beta/models/{modelo}:generateContent?key={key}"
            return {
                "usar_https": True,
                "host": "generativelanguage.googleapis.com",
                "port": 443,
                "url": url,
                "headers": headers,
                "payload": payload,
                "usó_ddg": False,
            }

        if p == "cohere":
            headers["Authorization"] = f"Bearer {key}"
            cohere_msgs = []
            if sys_prompt:
                cohere_msgs.append({
                    "role": "system",
                    "content": [{"type": "text", "text": sys_prompt}],
                })
            for r in messages:
                cohere_msgs.append({
                    "role": r["role"],
                    "content": [{"type": "text", "text": r["content"]}],
                })
            payload = {"model": modelo, "messages": cohere_msgs, "temperature": temp}
            if stream:
                payload["stream"] = True
            return {
                "usar_https": True,
                "host": "api.cohere.ai",
                "port": 443,
                "url": "/v2/chat",
                "headers": headers,
                "payload": payload,
                "usó_ddg": uso_ddg,
            }

        if p == "ollama":
            ollama_msgs = []
            if sys_prompt:
                ollama_msgs.append({"role": "system", "content": sys_prompt})
            for r in messages:
                ollama_msgs.append({"role": r["role"], "content": r["content"]})
            usar_https, host, port, base_path = _parsear_url_host(
                self.config.get("ollama_host", "localhost:11434"), "http", 11434
            )
            url = f"{base_path}/api/chat"
            payload = {
                "model": modelo,
                "messages": ollama_msgs,
                "stream": bool(stream),
                "options": {"temperature": temp},
            }
            return {
                "usar_https": usar_https,
                "host": host,
                "port": port,
                "url": url,
                "headers": headers,
                "payload": payload,
                "usó_ddg": uso_ddg,
            }

        # Proveedores compatibles con OpenAI Chat Completions
        openai_msgs = []
        if sys_prompt:
            openai_msgs.append({"role": "system", "content": sys_prompt})
        for r in messages:
            openai_msgs.append({"role": r["role"], "content": r["content"]})

        payload = {
            "model": modelo,
            "messages": openai_msgs,
            "temperature": temp,
        }
        if stream:
            payload["stream"] = True

        if key:
            headers["Authorization"] = f"Bearer {key}"

        if p == "groq":
            usar_https, host, port, url = True, "api.groq.com", 443, "/openai/v1/chat/completions"
        elif p == "mistral":
            usar_https, host, port, url = True, "api.mistral.ai", 443, "/v1/chat/completions"
        elif p == "nvidia":
            usar_https, host, port, url = True, "integrate.api.nvidia.com", 443, "/v1/chat/completions"
        elif p == "openrouter":
            usar_https, host, port, url = True, "openrouter.ai", 443, "/api/v1/chat/completions"
            headers["HTTP-Referer"] = "https://github.com/jmcala/light_gpt"
            headers["X-Title"] = "LightGPT"
        elif p == "kilo.ai":
            usar_https, host, port, url = True, "ai-gateway.kilo.ai", 443, "/api/v1/chat/completions"
            headers["HTTP-Referer"] = "https://github.com/jmcala/light_gpt"
            headers["X-Title"] = "LightGPT"
        elif p == "tokenrouter":
            usar_https, host, port, base_path = self._resolver_tokenrouter_endpoint(key)
            url = f"{base_path}/chat/completions"
        elif p == "custom openai":
            usar_https, host, port, base_path = _parsear_url_host(
                self.config.get("custom_openai_url", "http://localhost:1234/v1"), "http", 1234
            )
            if not base_path:
                base_path = "/v1"
            url = f"{base_path}/chat/completions"
        else:
            usar_https, host, port, url = True, "openrouter.ai", 443, "/api/v1/chat/completions"
            headers["HTTP-Referer"] = "https://github.com/jmcala/light_gpt"
            headers["X-Title"] = "LightGPT"

        return {
            "usar_https": usar_https,
            "host": host,
            "port": port,
            "url": url,
            "headers": headers,
            "payload": payload,
            "usó_ddg": uso_ddg,
        }

    @staticmethod
    def _extraer_error_http(status: int, raw: str, proveedor: str) -> str:
        detalle = ""
        try:
            data = json.loads(raw)
            err = data.get("error")
            if isinstance(err, dict):
                detalle = err.get("message") or err.get("code") or str(err)
            elif isinstance(err, str):
                detalle = err
            elif isinstance(data.get("message"), str):
                detalle = data.get("message")
        except Exception:
            detalle = raw.strip()[:200]

        pista = ""
        if status == 401:
            pista = " (API Key inválida o no autorizada)"
        elif status == 403:
            pista = " (Acceso denegado o permisos insuficientes en tu plan)"
        elif status == 404:
            pista = " (Modelo o endpoint no encontrado; revisa el nombre del modelo)"
        elif status == 429:
            pista = " (Límite de peticiones alcanzado; espera unos segundos)"

        msg = f"Error HTTP {status} en {proveedor}{pista}"
        if detalle:
            msg += f": {detalle[:300]}"
        return msg

    def _abrir_conexion(self, usar_https: bool, host: str, port: int, timeout: int):
        if usar_https:
            return http.client.HTTPSConnection(host, port=port, timeout=timeout)
        return http.client.HTTPConnection(host, port=port, timeout=timeout)

    # ── Petición API Síncrona ──────────────────────────────────────────────────

    def peticion_api(self, busqueda_web: bool = False, stream: bool = False, streaming_callback=None) -> tuple:
        """
        Ejecuta la llamada HTTP.
        Devuelve siempre una tupla (texto_respuesta: str, usó_web: bool, es_error: bool).
        """
        proveedor = normalizar_proveedor(self.config.get("provider", "Google"))
        p = proveedor.lower()
        m = (self.config.get("model") or "").strip()
        key = self.obtener_api_key(proveedor)

        if not m:
            return ("⚠️ No hay ningún modelo seleccionado. Pulsa ⚙ para configurar.", False, True)
        if not key and p not in PROVEEDORES_SIN_CLAVE:
            return (f"⚠️ No hay API Key configurada para {proveedor}. Pulsa ⚙ para añadirla.", False, True)
        if p == "custom openai" and not (self.config.get("custom_openai_url") or "").strip():
            return ("⚠️ No hay URL configurada para Custom OpenAI. Pulsa ⚙ para definirla.", False, True)

        with self._lock:
            if not self.historial:
                return ("⚠️ El historial está vacío.", False, True)
            history_snapshot = list(self.historial)

        self._evento_stop.clear()
        self._ultima_respuesta_con_web = False

        soporta_stream = p != "google"
        usar_stream = bool(stream and streaming_callback and soporta_stream)

        try:
            req = self._construir_peticion(
                proveedor, m, key, busqueda_web, usar_stream, history_snapshot
            )
        except Exception as e:
            return (f"⚠️ Error preparando petición ({proveedor}): {e}", False, True)

        timeout = 300 if p in ("ollama", "custom openai") else 60
        conn = None
        try:
            conn = self._abrir_conexion(req["usar_https"], req["host"], req["port"], timeout)
            self._conn_activa = conn
            conn.request(
                "POST",
                req["url"],
                body=json.dumps(req["payload"]).encode("utf-8"),
                headers=req["headers"],
            )

            if self._evento_stop.is_set():
                return ("⏹ Petición cancelada por el usuario.", False, True)

            try:
                res = conn.getresponse()
            except (http.client.HTTPException, TimeoutError, OSError):
                if self._evento_stop.is_set():
                    return ("⏹ Petición cancelada por el usuario.", False, True)
                return ("⚠️ Timeout o error de red al conectar con el servidor. Reintenta.", False, True)

            if self._evento_stop.is_set():
                return ("⏹ Petición cancelada por el usuario.", False, True)

            if res.status >= 400:
                raw_err = res.read().decode("utf-8", errors="replace")
                return (f"⚠️ {self._extraer_error_http(res.status, raw_err, proveedor)}", False, True)

            if usar_stream:
                return self._leer_respuesta_streaming(res, p, proveedor, req["usó_ddg"], streaming_callback)

            raw = res.read().decode("utf-8", errors="replace")
        except OSError as e:
            if self._evento_stop.is_set():
                return ("⏹ Petición cancelada por el usuario.", False, True)
            return (f"⚠️ Error de conexión ({proveedor}): {e}", False, True)
        except Exception as e:
            if self._evento_stop.is_set():
                return ("⏹ Petición cancelada por el usuario.", False, True)
            return (f"⚠️ Error de conexión ({proveedor}): {e}", False, True)
        finally:
            self._conn_activa = None
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        # Parseo de respuesta completa (no streaming)
        if not raw.strip().startswith(("{", "[")):
            return (f"⚠️ Error de respuesta (No JSON): {raw[:200]}", False, True)

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return (f"⚠️ Error: la respuesta no es JSON válido. Detalle: {raw[:200]}", False, True)

        texto, usó_web, es_error = self._parsear_respuesta_json(p, data, req["usó_ddg"])
        self._ultima_respuesta_con_web = usó_web
        return (texto, usó_web, es_error)

    def _leer_respuesta_streaming(
        self, res, p: str, proveedor: str, usó_ddg: bool, streaming_callback
    ) -> tuple:
        """
        Lee SSE ('data: {...}\\n\\n') o NDJSON línea a línea según proveedor.
        Emite cada fragmento a streaming_callback(token).
        """
        texto_completo = []
        total_len = 0
        usó_web = usó_ddg
        buffer = ""
        cancelado = False
        es_ndjson = p in ("ollama", "cohere")

        while True:
            if self._evento_stop.is_set():
                cancelado = True
                break
            chunk = res.read(1024)
            if not chunk:
                break
            buffer += chunk.decode("utf-8", errors="replace")
            if len(buffer) > MAX_STREAM_SIN_GUARDAR:
                break

            while "\n" in buffer:
                linea, buffer = buffer.split("\n", 1)
                linea = linea.strip()
                if not linea:
                    continue

                # Formato SSE (OpenAI-compatible)
                if not es_ndjson:
                    if not linea.startswith("data:"):
                        continue
                    data_str = linea[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        ev = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if "error" in ev and ev["error"]:
                        err = ev["error"]
                        msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                        return (f"⚠️ Error streaming ({proveedor}): {msg}", False, True)
                    choices = ev.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta", {})
                        token = delta.get("content")
                        if isinstance(token, list):
                            token = "".join(
                                part.get("text", "") if isinstance(part, dict) else str(part)
                                for part in token
                            )
                        if isinstance(token, str) and token:
                            texto_completo.append(token)
                            total_len += len(token)
                            streaming_callback(token)
                            if total_len >= MAX_STREAM_SIN_GUARDAR:
                                break
                else:
                    # Formato NDJSON (Ollama y Cohere v2)
                    try:
                        ev = json.loads(linea)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("error"):
                        return (f"⚠️ Error streaming ({proveedor}): {ev['error']}", False, True)
                    token = ""
                    if p == "ollama":
                        token = ev.get("message", {}).get("content", "")
                        if ev.get("done"):
                            break
                    elif p == "cohere":
                        if ev.get("type") == "content-delta":
                            token = ev.get("delta", {}).get("message", {}).get("content", {}).get("text", "")
                        elif ev.get("type") in ("message-end", "done"):
                            break
                    if token:
                        texto_completo.append(token)
                        total_len += len(token)
                        streaming_callback(token)
                        if total_len >= MAX_STREAM_SIN_GUARDAR:
                            break

        if cancelado or self._evento_stop.is_set():
            return ("⏹ Petición cancelada por el usuario.", False, True)

        resultado = "".join(texto_completo)
        self._ultima_respuesta_con_web = usó_web
        return (resultado, usó_web, False)

    def _parsear_respuesta_json(self, p: str, data: dict, usó_ddg: bool) -> tuple:
        if p == "google":
            try:
                candidate = data["candidates"][0]
                grounding_meta = candidate.get("groundingMetadata", {})
                used_web = bool(
                    grounding_meta.get("webSearchQueries")
                    or grounding_meta.get("groundingChunks")
                    or grounding_meta.get("searchEntryPoint")
                )
                self._ultima_respuesta_con_web = used_web
                parts = candidate["content"]["parts"]
                texto = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
                return (texto, used_web, False)
            except (KeyError, IndexError, TypeError):
                if "error" in data:
                    err = data["error"]
                    msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                    return (f"⚠️ Error Google: {msg}", False, True)
                return (f"⚠️ Error procesando respuesta Google: {str(data)[:240]}", False, True)

        if p == "cohere":
            msg_obj = data.get("message")
            if isinstance(msg_obj, dict) and "content" in msg_obj:
                ans = msg_obj["content"]
                if isinstance(ans, list):
                    partes = [
                        part.get("text", "")
                        for part in ans
                        if isinstance(part, dict) and "text" in part
                    ]
                    if partes:
                        return ("\n".join(partes), usó_ddg, False)
            if isinstance(data.get("text"), str):
                return (data["text"], usó_ddg, False)
            if isinstance(msg_obj, str):
                return (f"⚠️ Error Cohere: {msg_obj}", False, True)
            if "error" in data:
                return (f"⚠️ Error Cohere: {data['error']}", False, True)
            return ("⚠️ Sin respuesta válida de Cohere.", False, True)

        if p == "ollama":
            if isinstance(data.get("message"), dict) and "content" in data["message"]:
                return (data["message"]["content"], usó_ddg, False)
            if "error" in data:
                return (f"⚠️ Error Ollama: {data['error']}", False, True)
            return (f"⚠️ Respuesta Ollama inesperada: {str(data)[:200]}", False, True)

        # Respuesta estándar OpenAI-compatible
        if isinstance(data.get("choices"), list) and data["choices"]:
            choice = data["choices"][0]
            ans = choice.get("message", {}).get("content", "")
            if not ans:
                ans = choice.get("text", "")
            if isinstance(ans, list):
                partes = []
                for part in ans:
                    if isinstance(part, dict) and "text" in part:
                        partes.append(part["text"])
                    elif isinstance(part, str):
                        partes.append(part)
                return ("\n".join(partes), usó_ddg, False)
            if ans is None:
                return ("", usó_ddg, False)
            if not isinstance(ans, str):
                return (str(ans), usó_ddg, False)
            return (ans, usó_ddg, False)

        if "error" in data:
            err = data["error"]
            if isinstance(err, dict):
                msg = err.get("message") or err.get("code") or str(err)
            else:
                msg = str(err)
            return (f"⚠️ Error API: {msg}", False, True)

        return (f"⚠️ Estructura de respuesta no reconocida: {str(data)[:200]}", False, True)

    # ── Petición Asíncrona ─────────────────────────────────────────────────────

    def peticion_api_async(self, callback, busqueda_web: bool = False, streaming_callback=None):
        """
        Lanza la petición en un hilo daemon.
        callback(respuesta: str, usó_web: bool, es_error: bool).
        """
        usar_stream = streaming_callback is not None and normalizar_proveedor(
            self.config.get("provider", "")
        ).lower() != "google"

        def _worker():
            resultado, usó_web, es_error = self.peticion_api(
                busqueda_web=busqueda_web,
                stream=usar_stream,
                streaming_callback=streaming_callback if usar_stream else None,
            )
            callback(resultado, usó_web, es_error)

        hilo = threading.Thread(target=_worker, daemon=True)
        hilo.start()

    def parar_peticion(self):
        """Señala la cancelación y cierra la conexión activa si existe."""
        self._evento_stop.set()
        conn = self._conn_activa
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    # ── Sincronización de Modelos (no bloqueante y con soporte Solo Gratis) ────

    def sincronizar_modelos(self, proveedor: str, solo_gratis: bool = None) -> tuple:
        """
        Consulta la lista actualizada de modelos del proveedor.
        Devuelve (ok: bool, mensaje: str).
        """
        prov = normalizar_proveedor(proveedor)
        key = self.obtener_api_key(prov)
        es_solo_gratis = self.config.get("solo_gratis", True) if solo_gratis is None else bool(solo_gratis)
        p = prov.lower()
        modelos_publicos = p in ("ollama", "custom openai", "openrouter", "kilo.ai")

        if not key and not modelos_publicos:
            return (False, f"Falta API Key para {prov}")

        conn = None
        try:
            usar_https, host, port, url, headers = self._endpoint_modelos(prov, key)
            conn = self._abrir_conexion(usar_https, host, port, 8)
            conn.request("GET", url, headers=headers)
            res = conn.getresponse()
            raw = res.read().decode("utf-8", errors="replace")
            if res.status >= 400:
                return (False, self._extraer_error_http(res.status, raw, prov))
            data = json.loads(raw)
        except Exception as e:
            return (False, f"Error conectando con {prov}: {e}")
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        try:
            return self._procesar_modelos_recibidos(prov, data, es_solo_gratis)
        except Exception as e:
            return (False, f"Error interpretando modelos de {prov}: {e}")

    def _endpoint_modelos(self, prov: str, key: str):
        headers = {"Content-Type": "application/json"}
        p = prov.lower()
        if p == "google":
            return True, "generativelanguage.googleapis.com", 443, f"/v1beta/models?key={key}", headers
        if p == "groq":
            headers["Authorization"] = f"Bearer {key}"
            return True, "api.groq.com", 443, "/openai/v1/models", headers
        if p == "cohere":
            headers["Authorization"] = f"Bearer {key}"
            return True, "api.cohere.ai", 443, "/v1/models", headers
        if p == "mistral":
            headers["Authorization"] = f"Bearer {key}"
            return True, "api.mistral.ai", 443, "/v1/models", headers
        if p == "nvidia":
            headers["Authorization"] = f"Bearer {key}"
            return True, "integrate.api.nvidia.com", 443, "/v1/models", headers
        if p == "openrouter":
            if key:
                headers["Authorization"] = f"Bearer {key}"
            return True, "openrouter.ai", 443, "/api/v1/models", headers
        if p == "kilo.ai":
            if key:
                headers["Authorization"] = f"Bearer {key}"
            return True, "ai-gateway.kilo.ai", 443, "/api/v1/models", headers
        if p == "tokenrouter":
            headers["Authorization"] = f"Bearer {key}"
            usar_https, host, port, base_path = self._resolver_tokenrouter_endpoint(key)
            return usar_https, host, port, f"{base_path}/models", headers
        if p == "ollama":
            usar_https, host, port, base_path = _parsear_url_host(
                self.config.get("ollama_host", "localhost:11434"), "http", 11434
            )
            return usar_https, host, port, f"{base_path}/api/tags", headers
        if p == "custom openai":
            if key:
                headers["Authorization"] = f"Bearer {key}"
            usar_https, host, port, base_path = _parsear_url_host(
                self.config.get("custom_openai_url", "http://localhost:1234/v1"), "http", 1234
            )
            if not base_path:
                base_path = "/v1"
            return usar_https, host, port, f"{base_path}/models", headers
        raise ValueError(f"Proveedor no soportado: {prov}")

    @staticmethod
    def _es_modelo_gratis(modelo_dict: dict) -> bool:
        mid = (modelo_dict.get("id") or modelo_dict.get("name") or "").lower()
        if ":free" in mid or mid.endswith("-free") or mid == "openrouter/free" or mid == "kilo-auto/free":
            return True
        pricing = modelo_dict.get("pricing")
        if isinstance(pricing, dict) and ("prompt" in pricing or "completion" in pricing):
            try:
                p_in = float(pricing.get("prompt", 1))
                p_out = float(pricing.get("completion", 1))
                p_req = float(pricing.get("request", 0) or 0)
                if p_in == 0.0 and p_out == 0.0 and p_req == 0.0:
                    # Excluir modelos que cobran extra por petición (ej. imagen/audio 0.1) si tienen texto 0
                    return True
            except (TypeError, ValueError):
                pass
        return False

    def _registrar_capacidades_openai(self, item: dict, mid: str):
        if mid in self.capacidades_conocidas:
            return
        modalities = item.get("architecture", {}).get("input_modalities", [])
        supported_params = item.get("supported_parameters", [])
        low = mid.lower()
        es_vision = ("image" in modalities) or any(x in low for x in ("vision", "vl", "pixtral", "omni", "gpt-4o"))
        es_tools = ("tools" in supported_params) if isinstance(supported_params, list) and supported_params else True
        es_long = ("200000" in str(item.get("context_length", ""))) or any(x in low for x in ("gemini", "128k", "200k", "sonnet", "gpt-5"))
        self.capacidades_conocidas[mid] = {
            "vision": es_vision,
            "tools": es_tools,
            "long_ctx": es_long,
        }

    def _procesar_modelos_recibidos(self, prov: str, data: dict, solo_gratis: bool) -> tuple:
        p = prov.lower()

        if p == "google":
            models = [
                m for m in data.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
            ]
            ids = sorted(m["name"].replace("models/", "") for m in models if "name" in m)
            for m in models:
                mid = m["name"].replace("models/", "")
                if mid not in self.capacidades_conocidas:
                    es_v = any(x in mid for x in ("vision", "1.5", "2.0", "2.5", "pro", "flash"))
                    self.capacidades_conocidas[mid] = {"vision": es_v, "tools": True, "long_ctx": es_v}
            self.modelos_sugeridos[prov] = ids or list(self.MODELOS_SUGERIDOS_DEFAULT["Google"])
            return (bool(ids), f"{len(ids)} modelos sincronizados")

        if p == "groq":
            ids = sorted(
                m["id"] for m in data.get("data", [])
                if isinstance(m, dict) and "id" in m and "whisper" not in m["id"].lower()
            )
            for m in data.get("data", []):
                if isinstance(m, dict) and "id" in m:
                    self._registrar_capacidades_openai(m, m["id"])
            self.modelos_sugeridos[prov] = ids or list(self.MODELOS_SUGERIDOS_DEFAULT["Groq"])
            return (bool(ids), f"{len(ids)} modelos sincronizados")

        if p == "cohere":
            ids = sorted(
                m["name"] for m in data.get("models", [])
                if isinstance(m, dict) and "name" in m and "chat" in m.get("endpoints", [])
            )
            self.modelos_sugeridos[prov] = ids or list(self.MODELOS_SUGERIDOS_DEFAULT["Cohere"])
            return (bool(ids), f"{len(ids)} modelos sincronizados")

        if p in ("mistral", "nvidia", "tokenrouter", "custom openai"):
            items = data.get("data", [])
            ids = sorted(
                m["id"] for m in items
                if isinstance(m, dict) and isinstance(m.get("id"), str)
            )
            for m in items:
                if isinstance(m, dict) and "id" in m:
                    self._registrar_capacidades_openai(m, m["id"])
            if p == "custom openai":
                self.modelos_sugeridos[prov] = ids
                return (bool(ids), f"{len(ids)} modelos encontrados")
            self.modelos_sugeridos[prov] = ids or list(self.MODELOS_SUGERIDOS_DEFAULT.get(prov, []))
            return (bool(ids), f"{len(ids)} modelos sincronizados")

        if p in ("openrouter", "kilo.ai"):
            items = [m for m in data.get("data", []) if isinstance(m, dict) and isinstance(m.get("id"), str)]
            for m in items:
                self._registrar_capacidades_openai(m, m["id"])
            self.todos_modelos[prov] = items
            gratis_items = [m for m in items if self._es_modelo_gratis(m)]
            gratis_ids = sorted(m["id"] for m in gratis_items)
            otros_ids = sorted(m["id"] for m in items if not self._es_modelo_gratis(m))

            if solo_gratis:
                seleccionados = gratis_ids or list(self.MODELOS_SUGERIDOS_DEFAULT.get(prov, []))
            else:
                # Gratuitos primero, luego el resto en orden alfabético
                seleccionados = gratis_ids + otros_ids

            self.modelos_sugeridos[prov] = seleccionados or list(self.MODELOS_SUGERIDOS_DEFAULT.get(prov, []))
            modo_txt = f"{len(gratis_ids)} gratuitos" if solo_gratis else f"{len(seleccionados)} ({len(gratis_ids)} gratis)"
            return (True, modo_txt)

        if p == "ollama":
            ids = sorted(
                m["name"] for m in data.get("models", [])
                if isinstance(m, dict) and isinstance(m.get("name"), str)
            )
            for mid in ids:
                if mid not in self.capacidades_conocidas:
                    low = mid.lower()
                    es_v = any(x in low for x in ("llava", "vision", "vl", "minicpm-v"))
                    self.capacidades_conocidas[mid] = {"vision": es_v, "tools": False, "long_ctx": False}
            self.modelos_sugeridos[prov] = ids
            return (bool(ids), f"{len(ids)} modelos locales")

        return (False, "Proveedor desconocido")

    def reordenar_modelos_gratis_locales(self, prov: str, solo_gratis: bool):
        """Aplica el filtro 'solo_gratis' al instante si ya descargamos los modelos de Kilo.ai u OpenRouter."""
        prov = normalizar_proveedor(prov)
        if prov not in self.todos_modelos:
            return False
        items = self.todos_modelos[prov]
        gratis_ids = sorted(m["id"] for m in items if self._es_modelo_gratis(m))
        otros_ids = sorted(m["id"] for m in items if not self._es_modelo_gratis(m))
        if solo_gratis:
            self.modelos_sugeridos[prov] = gratis_ids or list(self.MODELOS_SUGERIDOS_DEFAULT.get(prov, []))
        else:
            self.modelos_sugeridos[prov] = gratis_ids + otros_ids
        return True


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 2: RENDERIZADOR MARKDOWN (mejorado, sin dependencias)
# ══════════════════════════════════════════════════════════════════════════════

class MarkdownTk:
    FONT_NORMAL = ("DejaVu Sans", 10)
    FONT_BOLD = ("DejaVu Sans", 10, "bold")
    FONT_ITALIC = ("DejaVu Sans", 10, "italic")
    FONT_CODE = ("DejaVu Sans Mono", 9)
    FONT_H1 = ("DejaVu Sans", 16, "bold")
    FONT_H2 = ("DejaVu Sans", 13, "bold")
    FONT_H3 = ("DejaVu Sans", 11, "bold")
    COLOR_CODE_BG = "#1e1e1e"
    COLOR_CODE_FG = "#d4d4d4"
    COLOR_INLINE_BG = "#f0f0f0"
    COLOR_H1 = "#1a1a2e"
    COLOR_H2 = "#16213e"
    COLOR_HR = "#cccccc"

    def __init__(self, widget: tk.Text):
        self.w = widget
        self._configurar_tags()

    def _configurar_tags(self):
        w = self.w
        w.tag_config("normal", font=self.FONT_NORMAL)
        w.tag_config("bold", font=self.FONT_BOLD)
        w.tag_config("italic", font=self.FONT_ITALIC)
        w.tag_config("bold_italic", font=("DejaVu Sans", 10, "bold italic"))
        w.tag_config("code_inline", font=self.FONT_CODE, background=self.COLOR_INLINE_BG, relief="flat")
        w.tag_config("code_block", font=self.FONT_CODE, background=self.COLOR_CODE_BG, foreground=self.COLOR_CODE_FG,
                     lmargin1=10, lmargin2=10, rmargin=10, spacing1=4, spacing3=4)
        w.tag_config("h1", font=self.FONT_H1, foreground=self.COLOR_H1, spacing1=8, spacing3=4)
        w.tag_config("h2", font=self.FONT_H2, foreground=self.COLOR_H2, spacing1=6, spacing3=3)
        w.tag_config("h3", font=self.FONT_H3, spacing1=4, spacing3=2)
        w.tag_config("li", font=self.FONT_NORMAL, lmargin1=18, lmargin2=30)
        w.tag_config("hr", font=("DejaVu Sans", 3), background=self.COLOR_HR, relief="sunken", spacing1=6, spacing3=6)
        w.tag_config("table", font=("DejaVu Sans Mono", 9), background="#f5f5f5",
                     lmargin1=10, lmargin2=10, rmargin=10, spacing1=2, spacing3=2)
        w.tag_config("user_label", font=("DejaVu Sans", 10, "bold"), foreground="#1a73e8")
        w.tag_config("ia_label", font=("DejaVu Sans", 10, "bold"), foreground="#2e7d32")
        w.tag_config("sys_label", font=("DejaVu Sans", 9), foreground="#777777")
        w.tag_config("thinking_anim", font=("DejaVu Sans", 9), foreground="#aaaaaa")

    def insertar(self, texto: str, prefijo_tag: str = "ia_label", prefijo_texto: str = "IA"):
        w = self.w
        w.config(state="normal")
        w.insert(tk.END, f"{prefijo_texto}: ", prefijo_tag)
        lineas = texto.split("\n")
        i, n = 0, len(lineas)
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
            if re.match(r"^(\-{3,}|\*{3,}|_{3,})\s*$", linea):
                w.insert(tk.END, "\n" + "─" * 55 + "\n", "hr")
                i += 1
                continue
            h = re.match(r"^(#{1,6})\s+(.*)", linea)
            if h:
                nivel = min(len(h.group(1)), 3)
                w.insert(tk.END, "\n")
                self._insertar_inline(h.group(2), f"h{nivel}")
                w.insert(tk.END, "\n")
                i += 1
                continue
            li = re.match(r"^(\s*)([\-\*\+]|\d+\.)\s+(.*)", linea)
            if li:
                marcador = "•" if li.group(2) in ("-", "*", "+") else li.group(2)
                sangria = " " * min(len(li.group(1)), 12)
                w.insert(tk.END, f"\n{sangria}  {marcador} ", "li")
                self._insertar_inline(li.group(3), "li")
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
        w.config(state="disabled")
        w.see(tk.END)

    def _insertar_inline(self, texto: str, tag_base: str):
        w = self.w
        patron = re.compile(
            r"(\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`|__(.+?)__|_(.+?)_)"
        )
        pos = 0
        for m in patron.finditer(texto):
            if m.start() > pos:
                w.insert(tk.END, texto[pos:m.start()], tag_base)
            if m.group(2):
                w.insert(tk.END, m.group(2), "bold_italic")
            elif m.group(3):
                w.insert(tk.END, m.group(3), "bold")
            elif m.group(4):
                w.insert(tk.END, m.group(4), "italic")
            elif m.group(5):
                w.insert(tk.END, m.group(5), "code_inline")
            elif m.group(6):
                w.insert(tk.END, m.group(6), "bold")
            elif m.group(7):
                w.insert(tk.END, m.group(7), "italic")
            pos = m.end()
        if pos < len(texto):
            w.insert(tk.END, texto[pos:], tag_base)

    def _es_linea_tabla(self, linea: str) -> bool:
        t = linea.strip()
        return t.startswith("|") and t.count("|") >= 2

    def _es_separador_tabla(self, linea: str) -> bool:
        t = linea.strip()
        if not t.startswith("|") or t.count("|") < 2:
            return False
        celdas = [c.strip() for c in t.strip("|").split("|")]
        for c in celdas:
            if c and not re.match(r"^:?-{3,}:?$", c):
                return False
        return len([c for c in celdas if c]) > 0

    def _parsear_alineacion(self, linea: str) -> list:
        t = linea.strip()
        celdas = [c.strip() for c in t.strip("|").split("|")]
        alineaciones = []
        for c in celdas:
            if c.startswith(":") and c.endswith(":"):
                alineaciones.append("center")
            elif c.endswith(":"):
                alineaciones.append("right")
            else:
                alineaciones.append("left")
        return alineaciones

    def _parsear_celdas(self, linea: str) -> list:
        return [c.strip() for c in linea.strip().strip("|").split("|")]

    def _formatear_celda(self, texto: str, ancho: int, alineacion: str) -> str:
        if alineacion == "right":
            return texto.rjust(ancho)
        elif alineacion == "center":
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
            filas = [self._parsear_celdas(l) for l in lineas_tabla[idx_sep + 1:]]
        else:
            filas = [self._parsear_celdas(l) for l in lineas_tabla]
            alineaciones = ["left"] * len(filas[0]) if filas else []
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
            alineaciones.append("left")
        lineas_render = []
        if idx_sep is not None:
            cols = [
                self._formatear_celda(encabezados[j], anchos[j], "left")
                for j in range(len(encabezados[:num_cols]))
            ]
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

    ESTADO_LISTO = "listo"
    ESTADO_ESPERANDO = "esperando"
    _THINKING_FRAMES = ["⬤○○", "○⬤○", "○○⬤", "○⬤○"]

    def __init__(self, root: tk.Tk):
        self.root = root
        self._estado = self.ESTADO_LISTO
        self._widgets_chat = []
        self._thinking_activo = False
        self._thinking_after_id = None
        self._stream_start_index = None
        self._streaming_activo = False
        self._texto_streaming = ""
        self._stream_inicio_thinking = None
        self._master_cancelado = False

        self.root.title("Light GPT v2.1.0")
        w_ven, h_ven = 740, 840
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x_ven = max(0, (sw - w_ven) // 2)
        y_ven = max(0, (sh - h_ven) // 2)
        self.root.geometry(f"{w_ven}x{h_ven}+{x_ven}+{y_ven}")
        self.root.minsize(560, 480)
        self.root.withdraw()
        self.root.update()
        self._establecer_icono()

        # Detectar si keyring está disponible antes de pedir master password
        keyring_disponible = self._keyring_disponible()

        # Seguridad y Motor
        master = self._pedir_master_password(keyring_disponible)
        self.gc = GestorClaves(master_password=master, base_dir=BASE_DIR)
        self.motor = MotorIA(self.gc, base_dir=BASE_DIR)

        conf = self.motor.config
        prov_config = normalizar_proveedor(conf.get("provider", "Google"))
        modelo_config = conf.get("model", "")
        busqueda_config = conf.get("busqueda_web", False)

        self.siempre_encima = tk.BooleanVar(value=False)
        self.busqueda_web = tk.BooleanVar(value=busqueda_config)
        self.var_proveedor = tk.StringVar(value=prov_config)
        self.var_modelo = tk.StringVar(value=modelo_config)
        self.var_stream = tk.BooleanVar(value=True)

        self._construir_ui()
        self._sincronizar_barra_principal(prov_config, modelo_config)
        self._actualizar_controles()
        self._mostrar_info_seguridad()

        # Mostrar ventana principal solo cuando toda la UI está construida
        self.root.deiconify()
        self.root.update()
        self.root.lift()
        try:
            self.entrada.focus_set()
        except tk.TclError:
            pass

        if self._master_cancelado and prov_config.lower() not in PROVEEDORES_SIN_CLAVE and not self.motor.obtener_api_key(prov_config):
            self._insertar_info("🔒 API Keys bloqueadas (no se introdujo contraseña maestra). Puedes desbloquearlas o cambiarlas en ⚙.")

        # Sincronización de modelos en segundo plano (no bloquea la apertura)
        self._sincronizar_modelos_async(prov_config, silencioso=True)

    # ── Arranque seguro: keyring y master password ─────────────────────────────

    def _keyring_disponible(self) -> bool:
        try:
            import keyring
            keyring.set_password(GestorClaves.SERVICIO, "__probe__", "1")
            val = keyring.get_password(GestorClaves.SERVICIO, "__probe__")
            keyring.delete_password(GestorClaves.SERVICIO, "__probe__")
            return val == "1"
        except Exception:
            return False

    @staticmethod
    def _es_clave_descifrada_valida(texto: str) -> bool:
        return bool(texto) and all(32 <= ord(c) <= 126 for c in texto)

    def _pedir_master_password(self, keyring_disponible: bool) -> str:
        if keyring_disponible:
            return ""
        cfg_path = os.path.join(BASE_DIR, MotorIA.CONFIG_FILENAME)
        salt_path = os.path.join(BASE_DIR, GestorClaves.SALT_FILENAME)
        if not os.path.exists(cfg_path) or not os.path.exists(salt_path):
            return ""

        raw_cfg = {}
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return ""
            raw_cfg = data
            if data.get("key_storage") != "pbkdf2":
                return ""

            claves_cifradas = []
            if isinstance(data.get("api_keys"), dict):
                claves_cifradas.extend(v for v in data["api_keys"].values() if isinstance(v, str) and v)
            if isinstance(data.get("api_key"), str) and data["api_key"]:
                claves_cifradas.append(data["api_key"])

            if not claves_cifradas:
                return ""

            token_guardado = data.get("master_verify", "")
            gc_test = GestorClaves(master_password="", base_dir=BASE_DIR)
            if token_guardado:
                if gc_test.verificar_master(token_guardado):
                    return ""
            else:
                # Compatibilidad v2.0 sin master_verify: probar descifrado con "" y legado v19
                for cifrada in claves_cifradas:
                    if self._es_clave_descifrada_valida(gc_test.descifrar_de_json(cifrada)):
                        return ""
                    if self._es_clave_descifrada_valida(GestorClaves.migrar_v19(cifrada)):
                        return ""
        except Exception:
            return ""

        # Asegurar que Tk esté inicializado antes de abrir el diálogo modal
        self.root.update()

        res = {"pass": "", "cancelado": False}
        dialog = tk.Toplevel(self.root)
        dialog.title("Seguridad")
        dialog.geometry("380x195")
        dialog.resizable(False, False)
        # Nota: no usar transient(self.root) mientras self.root está withdraw(),
        # ya que en Wayland/XWayland (KWin) impide que la ventana se muestre.

        dialog.update_idletasks()
        x = max(0, self.root.winfo_screenwidth() // 2 - 190)
        y = max(0, self.root.winfo_screenheight() // 2 - 98)
        dialog.geometry(f"+{x}+{y}")

        tk.Label(dialog, text="Contraseña Maestra",
                 font=("DejaVu Sans", 10, "bold"), pady=10).pack()
        tk.Label(dialog, text="Introduce la clave para desbloquear tus API Keys:",
                 font=("DejaVu Sans", 8), fg="#555").pack()

        ent = tk.Entry(dialog, show="*", width=30, font=("DejaVu Sans", 10), relief="solid", bd=1)
        ent.pack(pady=12)
        ent.focus_set()

        def cerrar_dialog():
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            try:
                dialog.destroy()
            except tk.TclError:
                pass

        def confirmar(_=None):
            cand = ent.get()
            if token_guardado:
                gc_check = GestorClaves(master_password=cand, base_dir=BASE_DIR)
                if not gc_check.verificar_master(token_guardado):
                    messagebox.showerror(
                        "Contraseña incorrecta",
                        "La contraseña maestra no coincide.",
                        parent=dialog,
                    )
                    ent.select_range(0, tk.END)
                    ent.focus_set()
                    return
            elif claves_cifradas:
                # Verificación amigable para configuraciones legadas v2.0 sin master_verify
                gc_check = GestorClaves(master_password=cand, base_dir=BASE_DIR)
                ok_desc = any(
                    self._es_clave_descifrada_valida(gc_check.descifrar_de_json(c))
                    for c in claves_cifradas
                )
                if not ok_desc:
                    reintentar = messagebox.askretrycancel(
                        "Contraseña no válida",
                        "La contraseña introducida no pudo descifrar la API Key guardada.\n\n"
                        "Pulsa Reintentar para escribirla de nuevo o Cancelar para abrir LightGPT con las claves bloqueadas.",
                        parent=dialog,
                    )
                    if reintentar:
                        ent.select_range(0, tk.END)
                        ent.focus_set()
                        return
                    res["pass"] = ""
                    res["cancelado"] = True
                    cerrar_dialog()
                    return

            res["pass"] = cand
            cerrar_dialog()

        def cancelar():
            res["pass"] = ""
            res["cancelado"] = True
            cerrar_dialog()

        fb = tk.Frame(dialog)
        fb.pack(pady=4)
        tk.Button(fb, text="DESBLOQUEAR", command=confirmar,
                  bg="#1a73e8", fg="white", font=("DejaVu Sans", 9, "bold"),
                  padx=16, relief="flat").pack(side=tk.LEFT, padx=5)
        tk.Button(fb, text="Cancelar", command=cancelar,
                  relief="flat", padx=10).pack(side=tk.LEFT, padx=5)

        ent.bind("<Return>", confirmar)
        dialog.protocol("WM_DELETE_WINDOW", cancelar)
        dialog.grab_set()
        dialog.lift()
        try:
            ent.focus_force()
        except tk.TclError:
            pass
        self.root.wait_window(dialog)
        self._master_cancelado = res["cancelado"]
        return res["pass"]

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

    # ── Construcción de la Interfaz ────────────────────────────────────────────

    def _construir_ui(self):
        root = self.root

        # ── Barra superior compacta (Selector rápido de Proveedor y Modelo) ────
        frame_top = tk.Frame(root, bg="#e8eef5", padx=10, pady=5)
        frame_top.pack(fill=tk.X)

        tk.Label(frame_top, text="Proveedor:", bg="#e8eef5",
                 font=("DejaVu Sans", 8, "bold"), fg="#1a1a2e").pack(side=tk.LEFT)

        self.cb_prov_rapido = ttk.Combobox(
            frame_top,
            values=list(self.motor.modelos_sugeridos.keys()),
            textvariable=self.var_proveedor,
            state="readonly",
            width=13,
            font=("DejaVu Sans", 8),
        )
        self.cb_prov_rapido.pack(side=tk.LEFT, padx=(4, 10))
        self.cb_prov_rapido.bind("<<ComboboxSelected>>", self._on_proveedor_rapido)

        tk.Label(frame_top, text="Modelo:", bg="#e8eef5",
                 font=("DejaVu Sans", 8, "bold"), fg="#1a1a2e").pack(side=tk.LEFT)

        self.cb_mod_rapido = ttk.Combobox(
            frame_top,
            values=self.motor.modelos_sugeridos.get(self.var_proveedor.get(), []),
            textvariable=self.var_modelo,
            width=25,
            font=("DejaVu Sans", 8),
        )
        self.cb_mod_rapido.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 6))
        self.cb_mod_rapido.bind("<<ComboboxSelected>>", self._on_modelo_rapido)
        self.cb_mod_rapido.bind("<Return>", self._on_modelo_rapido)

        self.btn_sync_rapido = tk.Button(
            frame_top, text="🔄", command=self._refrescar_modelos_rapido,
            relief="flat", bg="#dce6f2", font=("DejaVu Sans", 8), padx=4
        )
        self.btn_sync_rapido.pack(side=tk.RIGHT)

        # ── Chat principal ─────────────────────────────────────────────────────
        self.chat_log = scrolledtext.ScrolledText(
            root, state="disabled", wrap="word",
            bg="#fafafa", font=("DejaVu Sans", 10), padx=8, pady=6
        )
        self.chat_log.pack(pady=(6, 0), padx=10, fill=tk.BOTH, expand=True)
        self.md = MarkdownTk(self.chat_log)

        # ── Barra de estado y acciones ─────────────────────────────────────────
        frame_mid = tk.Frame(root, bg="#f0f0f0", pady=4)
        frame_mid.pack(fill=tk.X, padx=10)

        sf = tk.Frame(frame_mid, bg="#f0f0f0")
        sf.pack(side=tk.LEFT, padx=4)

        self.lbl_status = tk.Label(
            sf, bg="#f0f0f0",
            text=f"MODO: {self.motor.config['provider'].upper()}",
            font=("DejaVu Sans", 8, "bold"), fg="#444"
        )
        self.lbl_status.pack(anchor="w")

        self.lbl_model = tk.Label(
            sf, bg="#f0f0f0",
            text=f"MODELO: {self.motor.config['model']}",
            font=("DejaVu Sans", 7), fg="#666"
        )
        self.lbl_model.pack(anchor="w")

        self.lbl_caps = tk.Label(sf, bg="#f0f0f0", text="",
                                 font=("DejaVu Sans", 7), fg="#2e7d32")
        self.lbl_caps.pack(anchor="w")

        self.lbl_sec = tk.Label(sf, bg="#f0f0f0", text="",
                                font=("DejaVu Sans", 7), fg="#1565c0")
        self.lbl_sec.pack(anchor="w")

        # Checkboxes de opciones rápidas
        self.chk_web = tk.Checkbutton(
            frame_mid, text="🌐 Web", variable=self.busqueda_web,
            command=self._guardar_ajustos_rapidos,
            font=("DejaVu Sans", 8), bg="#f0f0f0"
        )
        self.chk_web.pack(side=tk.LEFT, padx=3)

        tk.Checkbutton(
            frame_mid, text="⚡ Stream", variable=self.var_stream,
            font=("DejaVu Sans", 8), bg="#f0f0f0"
        ).pack(side=tk.LEFT, padx=3)

        tk.Checkbutton(
            frame_mid, text="📌 Top", variable=self.siempre_encima,
            command=self._toggle_top, font=("DejaVu Sans", 8), bg="#f0f0f0"
        ).pack(side=tk.LEFT, padx=3)

        # Botones de la derecha: guardar, cargar, limpiar, configuración
        tk.Button(frame_mid, text="⚙", command=self._abrir_config,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=3)
        tk.Button(frame_mid, text="🗑", command=self._reset_chat,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=3)
        tk.Button(frame_mid, text="💾", command=self._guardar_conversacion,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=3)
        tk.Button(frame_mid, text="📂", command=self._cargar_conversacion,
                  relief="flat", bg="#f0f0f0").pack(side=tk.RIGHT, padx=3)

        # ── Entrada inferior ───────────────────────────────────────────────────
        frame_bot = tk.Frame(root, pady=8)
        frame_bot.pack(fill=tk.X, padx=10, side=tk.BOTTOM)

        tk.Button(
            frame_bot, text="📎", font=("DejaVu Sans", 12),
            command=self._adjuntar_archivo
        ).pack(side=tk.LEFT, padx=4)

        self.entrada = tk.Text(
            frame_bot, font=("DejaVu Sans", 11),
            height=3, width=50, undo=True,
            relief="solid", bd=1
        )
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda _: self._on_boton_enviar())

        self.btn_enviar = tk.Button(
            frame_bot, text=" ➤ ", command=self._on_boton_enviar,
            bg="#1a73e8", fg="white", font=("DejaVu Sans", 14, "bold"), width=4
        )
        self.btn_enviar.pack(side=tk.RIGHT, padx=8)

        prov = self.motor.config["provider"]
        self._insertar_info(
            f'Sesión iniciada ({prov}). Ctrl+Enter para enviar · Modo CLI: light_gpt.py -p "pregunta"'
        )

    # ── Selector rápido de proveedor y modelo ──────────────────────────────────

    def _sincronizar_barra_principal(self, prov: str, modelo: str):
        self.var_proveedor.set(prov)
        modelos = list(self.motor.modelos_sugeridos.get(prov, []))
        if prov == "Custom OpenAI":
            mod_custom = self.motor.config.get("custom_openai_model") or modelo
            if mod_custom and mod_custom not in modelos:
                modelos.insert(0, mod_custom)
            self.var_modelo.set(mod_custom)
        else:
            if modelo and modelo not in modelos:
                modelos.insert(0, modelo)
            self.var_modelo.set(modelo)
        self.cb_mod_rapido["values"] = modelos
        self.lbl_status.config(text=f"MODO: {prov.upper()}")
        self.lbl_model.config(text=f"MODELO: {self.var_modelo.get()}")

    def _on_proveedor_rapido(self, _=None):
        prov = normalizar_proveedor(self.var_proveedor.get())
        self.motor.cambiar_proveedor_activo(prov)
        modelo = self.motor.config.get("model", "")
        self._sincronizar_barra_principal(prov, modelo)
        self._actualizar_controles()
        self._mostrar_info_seguridad()
        self._guardar_ajustos_rapidos()
        self._sincronizar_modelos_async(prov, silencioso=True)

    def _on_modelo_rapido(self, _=None):
        modelo = self.var_modelo.get().strip()
        if not modelo:
            return
        prov = normalizar_proveedor(self.var_proveedor.get())
        self.motor.config["provider"] = prov
        self.motor.config["model"] = modelo
        if prov == "Custom OpenAI":
            self.motor.config["custom_openai_model"] = modelo
        self.lbl_model.config(text=f"MODELO: {modelo}")
        self._actualizar_caps_label()
        self._guardar_ajustos_rapidos()

    def _refrescar_modelos_rapido(self):
        prov = normalizar_proveedor(self.var_proveedor.get())
        self._sincronizar_modelos_async(prov, silencioso=False)

    def _sincronizar_modelos_async(self, prov: str, silencioso: bool = True, callback=None):
        if not hasattr(self, "btn_sync_rapido"):
            return
        self.btn_sync_rapido.config(state=tk.DISABLED, text="…")

        def _worker():
            ok, msg = self.motor.sincronizar_modelos(prov)

            def _ui():
                try:
                    self.btn_sync_rapido.config(state=tk.NORMAL, text="🔄")
                except tk.TclError:
                    return
                prov_actual = normalizar_proveedor(self.var_proveedor.get())
                if prov_actual == prov:
                    modelos = list(self.motor.modelos_sugeridos.get(prov, []))
                    actual = self.var_modelo.get().strip()
                    if actual and actual not in modelos:
                        modelos.insert(0, actual)
                    self.cb_mod_rapido["values"] = modelos
                    if not actual and modelos and prov != "Custom OpenAI":
                        self.var_modelo.set(modelos[0])
                        self.motor.config["model"] = modelos[0]
                        self.lbl_model.config(text=f"MODELO: {modelos[0]}")
                    self._actualizar_caps_label()
                if not silencioso:
                    self._insertar_info(f"Modelos ({prov}): {msg}" if ok else f"⚠️ Sincronización ({prov}): {msg}")
                if callback:
                    callback(ok, msg)

            try:
                self.root.after(0, _ui)
            except tk.TclError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _guardar_ajustos_rapidos(self):
        prov = normalizar_proveedor(self.var_proveedor.get())
        mod = self.var_modelo.get().strip()
        if not mod:
            mod = self.motor.config.get("model", "")
        extras = {"temperature": self.motor.config.get("temperature", 0.7)}
        if prov == "Custom OpenAI":
            extras["custom_openai_model"] = mod
        self.motor.guardar_config(
            prov, mod, busqueda_web=self.busqueda_web.get(), **extras
        )

    # ── Botón inteligente (enviar / stop) ─────────────────────────────────────

    def _on_boton_enviar(self):
        if self._estado == self.ESTADO_LISTO:
            self._enviar()
        else:
            self._parar()

    def _set_estado_esperando(self):
        self._estado = self.ESTADO_ESPERANDO
        self.btn_enviar.config(text=" ⏹ ", bg="#c62828", font=("DejaVu Sans", 14, "bold"))
        self.root.config(cursor="watch")
        self.entrada.config(state=tk.DISABLED)

    def _set_estado_listo(self):
        self._estado = self.ESTADO_LISTO
        self.btn_enviar.config(text=" ➤ ", bg="#1a73e8", font=("DejaVu Sans", 14, "bold"))
        self.root.config(cursor="")
        self.entrada.config(state=tk.NORMAL)

    def _parar(self):
        self.motor.parar_peticion()

    # ── Indicador "pensando" seguro contra carreras ────────────────────────────

    def _insertar_thinking(self):
        w = self.chat_log
        w.config(state="normal")
        self._stream_inicio_thinking = w.index("end-1c")
        w.insert(tk.END, "IA: ", "ia_label")
        w.mark_set("anim_start", "end-1c")
        w.mark_gravity("anim_start", tk.LEFT)
        w.insert(tk.END, self._THINKING_FRAMES[0], "thinking_anim")
        w.mark_set("anim_end", "end-1c")
        w.mark_gravity("anim_end", tk.RIGHT)
        w.insert(tk.END, "\n\n")
        w.config(state="disabled")
        w.see(tk.END)

        self._thinking_activo = True
        self._thinking_frame_idx = 0
        self._animar_thinking()

    def _animar_thinking(self):
        if not self._thinking_activo or self._estado != self.ESTADO_ESPERANDO:
            return
        try:
            w = self.chat_log
            self._thinking_frame_idx = (self._thinking_frame_idx + 1) % len(self._THINKING_FRAMES)
            frame = self._THINKING_FRAMES[self._thinking_frame_idx]
            w.config(state="normal")
            w.delete("anim_start", "anim_end")
            w.insert("anim_start", frame, "thinking_anim")
            w.config(state="disabled")
            self._thinking_after_id = self.root.after(420, self._animar_thinking)
        except tk.TclError:
            self._thinking_activo = False

    def _borrar_thinking(self):
        if self._thinking_after_id is not None:
            try:
                self.root.after_cancel(self._thinking_after_id)
            except tk.TclError:
                pass
            self._thinking_after_id = None

        if not self._thinking_activo:
            return

        self._thinking_activo = False
        try:
            w = self.chat_log
            w.config(state="normal")
            if w.index("anim_start linestart") and self._stream_inicio_thinking:
                w.delete(self._stream_inicio_thinking, tk.END)
            else:
                idx = w.index("anim_start linestart")
                w.delete(idx, tk.END)
            w.mark_unset("anim_start", "anim_end")
            w.config(state="disabled")
        except tk.TclError:
            pass

    # ── Envío asíncrono y Streaming universal ──────────────────────────────────

    def _enviar(self):
        texto = self.entrada.get("1.0", tk.END).strip()
        if not texto:
            return

        # Asegurar que el modelo escrito en la barra rápida esté aplicado
        prov = normalizar_proveedor(self.var_proveedor.get())
        modelo = self.var_modelo.get().strip()
        self.motor.config["provider"] = prov
        self.motor.config["model"] = modelo
        if prov == "Custom OpenAI":
            self.motor.config["custom_openai_model"] = modelo
        self.motor.config["api_key"] = self.motor.obtener_api_key(prov)

        if prov.lower() not in PROVEEDORES_SIN_CLAVE and not self.motor.config["api_key"]:
            messagebox.showwarning(
                "Sin API Key",
                f"Configura tu API Key para {prov} en ⚙ antes de enviar."
            )
            return
        if not modelo:
            messagebox.showwarning("Sin modelo", "Selecciona o escribe un modelo válido.")
            return

        self.entrada.delete("1.0", tk.END)
        self._insertar_usuario(texto)
        self.motor.agregar_mensaje("user", texto)
        self._set_estado_esperando()
        self._streaming_activo = False
        self._texto_streaming = ""
        self._stream_truncated_aviso = False
        self._insertar_thinking()

        def on_respuesta(respuesta: str, usó_web: bool = False, es_error: bool = False):
            try:
                self.root.after(0, lambda: self._procesar_respuesta(respuesta, usó_web, es_error))
            except tk.TclError:
                pass

        self.motor.peticion_api_async(
            on_respuesta,
            busqueda_web=self.busqueda_web.get(),
            streaming_callback=self._on_token_streaming if self.var_stream.get() else None,
        )

    def _on_token_streaming(self, token: str):
        try:
            self.root.after(0, self._insertar_token_ui, token)
        except tk.TclError:
            pass

    def _insertar_token_ui(self, token: str):
        try:
            self.chat_log.config(state="normal")
            if not self._streaming_activo:
                self._borrar_thinking()
                usó_web = self.motor._ultima_respuesta_con_web
                prefijo = "IA 🌐:" if usó_web else "IA:"
                self._stream_start_index = self.chat_log.index("end-1c")
                self.chat_log.insert(tk.END, f"{prefijo} ", "ia_label")
                self._streaming_activo = True
                self._texto_streaming = token
            else:
                self._texto_streaming += token
            self.chat_log.insert(tk.END, token, "normal")
            self.chat_log.see(tk.END)
            self.chat_log.config(state="disabled")
        except tk.TclError:
            pass

    def _procesar_respuesta(self, respuesta: str, usó_web: bool = False, es_error: bool = False):
        self._borrar_thinking()
        self._set_estado_listo()

        if not respuesta and not es_error:
            respuesta = "⚠️ El modelo no devolvió ninguna respuesta."
            usó_web = False
            es_error = True

        if es_error:
            # Retirar mensaje user huérfano para no corromper el historial
            self.motor.quitar_ultimo_si_rol("user")
            if self._streaming_activo:
                # Si hubo texto parcial antes de cancelar/fallar, limpiamos el bloque incompleto
                self._limpiar_bloque_streaming()
            self._insertar_error(respuesta)
            return

        if self._streaming_activo:
            # Conservar el texto ya mostrado en vivo y añadir Markdown limpio + botón copiar
            texto_final = self._texto_streaming if self._texto_streaming else respuesta
            self._limpiar_bloque_streaming()
            self._insertar_respuesta_ia(texto_final, web=usó_web)
            self.motor.agregar_mensaje("assistant", texto_final)
        else:
            self._insertar_respuesta_ia(respuesta, web=usó_web)
            self.motor.agregar_mensaje("assistant", respuesta)

    def _limpiar_bloque_streaming(self):
        self._streaming_activo = False
        if self._stream_start_index is not None:
            try:
                self.chat_log.config(state="normal")
                self.chat_log.delete(self._stream_start_index, tk.END)
                self.chat_log.config(state="disabled")
            except tk.TclError:
                pass
            self._stream_start_index = None

    # ── Inserción en el chat ───────────────────────────────────────────────────

    def _insertar_info(self, texto: str):
        self.chat_log.config(state="normal")
        self.chat_log.insert(tk.END, f"  {texto}\n\n", "sys_label")
        self.chat_log.config(state="disabled")
        self.chat_log.see(tk.END)

    def _insertar_error(self, texto: str):
        self.chat_log.config(state="normal")
        self.chat_log.insert(tk.END, f"{texto}\n\n", "sys_label")
        self.chat_log.config(state="disabled")
        self.chat_log.see(tk.END)

    def _insertar_usuario(self, texto: str):
        self.chat_log.config(state="normal")
        self.chat_log.insert(tk.END, "Tú: ", "user_label")
        self.chat_log.insert(tk.END, texto + "\n\n", "normal")
        self.chat_log.config(state="disabled")
        self.chat_log.see(tk.END)

    def _insertar_respuesta_ia(self, texto: str, web: bool = False):
        prefijo = "IA 🌐:" if web else "IA:"
        self.md.insertar(texto, prefijo_tag="ia_label", prefijo_texto=prefijo)
        self.chat_log.config(state="normal")

        def copiar():
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(texto)
                btn.config(text=" ✓ ")
                self.root.after(1200, lambda: btn.config(text=" ❐ ") if btn.winfo_exists() else None)
            except tk.TclError:
                pass

        btn = tk.Button(
            self.chat_log, text=" ❐ ", font=("DejaVu Sans", 8),
            bg="#e8f5e9", relief="flat", command=copiar
        )
        self._widgets_chat.append(btn)
        self.chat_log.window_create(tk.END, window=btn)
        self.chat_log.insert(tk.END, "\n\n")
        self.chat_log.config(state="disabled")
        self.chat_log.see(tk.END)

    # ── Controles dinámicos y utilidades ───────────────────────────────────────

    def _actualizar_controles(self):
        self.chk_web.config(state=tk.NORMAL)
        self._actualizar_caps_label()

    def _actualizar_caps_label(self):
        caps = self.motor.capacidades_modelo_actual()
        partes = []
        if caps.get("vision"):
            partes.append("📷 Vision")
        if caps.get("tools"):
            partes.append("🔧 Tools")
        if caps.get("long_ctx"):
            partes.append("📄 Ctx largo")
        self.lbl_caps.config(text="  ".join(partes) if partes else "")

    def _mostrar_info_seguridad(self):
        prov = normalizar_proveedor(self.var_proveedor.get())
        if prov == "Ollama":
            self.lbl_sec.config(text="🖥 Ollama local/remoto (sin API Key)", fg="#2e7d32")
        elif prov == "Custom OpenAI":
            tiene_clave = bool(self.motor.obtener_api_key(prov))
            self.lbl_sec.config(
                text="🔌 Custom OpenAI (con clave)" if tiene_clave else "🔌 Custom OpenAI (sin clave)",
                fg="#00695c"
            )
        elif self.gc.usa_keyring:
            self.lbl_sec.config(text=f"🔐 keyring del SO · {prov}", fg="#1565c0")
        else:
            self.lbl_sec.config(text=f"🔒 PBKDF2-HMAC-SHA256 · {prov}", fg="#6a1b9a")

    def _toggle_top(self):
        self.root.attributes("-topmost", self.siempre_encima.get())

    def _reset_chat(self):
        self.motor.limpiar_historial()
        self._borrar_thinking()
        self._limpiar_bloque_streaming()
        for w_btn in self._widgets_chat:
            try:
                w_btn.destroy()
            except tk.TclError:
                pass
        self._widgets_chat.clear()
        self.chat_log.config(state="normal")
        self.chat_log.delete("1.0", tk.END)
        self.chat_log.config(state="disabled")
        self._insertar_info(">>> Sesión limpia.")

    # ── Guardar y Cargar Conversación ──────────────────────────────────────────

    def _guardar_conversacion(self):
        if not self.motor.historial:
            messagebox.showinfo("Guardar chat", "No hay mensajes en la conversación actual.")
            return
        ruta = filedialog.asksaveasfilename(
            title="Guardar conversación",
            defaultextension=".md",
            filetypes=[("Markdown (*.md)", "*.md"), ("JSON (*.json)", "*.json")],
        )
        if not ruta:
            return
        try:
            if ruta.lower().endswith(".json"):
                contenido = self.motor.exportar_json()
            else:
                contenido = self.motor.exportar_markdown()
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
            self._insertar_info(f"💾 Conversación guardada en: {os.path.basename(ruta)}")
        except OSError as e:
            messagebox.showerror("Error al guardar", str(e))

    def _cargar_conversacion(self):
        ruta = filedialog.askopenfilename(
            title="Cargar conversación (JSON)",
            filetypes=[("Historial LightGPT (*.json)", "*.json"), ("Todos", "*.*")],
        )
        if not ruta:
            return
        try:
            with open(ruta, "r", encoding="utf-8") as f:
                raw = f.read()
            datos = json.loads(raw)
            if not isinstance(datos, dict) or not isinstance(datos.get("historial"), list):
                raise ValueError("Formato de historial JSON no válido.")
            mensajes = [
                {"role": m["role"], "content": m["content"]}
                for m in datos["historial"]
                if isinstance(m, dict)
                and m.get("role") in ("user", "assistant")
                and isinstance(m.get("content"), str)
            ]
            if not mensajes:
                raise ValueError("El archivo no contiene mensajes válidos.")
            self._reset_chat()
            self.motor.historial = mensajes
            for m in mensajes:
                if m["role"] == "user":
                    self._insertar_usuario(m["content"])
                else:
                    self._insertar_respuesta_ia(m["content"])
            self._insertar_info(f"📂 Conversación cargada ({len(mensajes)} mensajes).")
        except Exception as e:
            messagebox.showerror("Error al cargar", str(e))

    # ── Adjuntar archivo (conservando texto previo y controlando tamaño) ──────

    def _adjuntar_archivo(self):
        tipos = [
            ("Texto / Código", "*.txt *.py *.js *.ts *.html *.css *.json *.c *.cpp *.h *.sh *.md *.csv *.log"),
            ("Todos", "*.*"),
        ]
        ruta = filedialog.askopenfilename(title="Seleccionar archivo", filetypes=tipos)
        if not ruta:
            return
        try:
            tam = os.path.getsize(ruta)
            if tam > MAX_ADJUNTAR_BYTES:
                resp = messagebox.askyesno(
                    "Archivo grande",
                    f"El archivo pesa {tam // 1024} KB (límite recomendado: {MAX_ADJUNTAR_BYTES // 1024} KB).\n"
                    "¿Quieres adjuntar solo los primeros 256 KB?"
                )
                if not resp:
                    return
                with open(ruta, "rb") as f:
                    contenido = f.read(MAX_ADJUNTAR_BYTES).decode("utf-8", errors="replace")
                contenido += "\n... [contenido truncado]"
            else:
                with open(ruta, "r", encoding="utf-8", errors="replace") as f:
                    contenido = f.read()

            nombre = os.path.basename(ruta)
            bloque = f"--- ARCHIVO: {nombre} ---\n{contenido}\n--- FIN ARCHIVO ---\n"
            actual = self.entrada.get("1.0", "end-1c")
            if actual.strip():
                self.entrada.insert(tk.END, "\n\n" + bloque)
            else:
                self.entrada.insert(tk.END, bloque)
            self.entrada.focus_set()
        except Exception as e:
            messagebox.showerror("Error al leer", str(e))

    # ── Ventana de Configuración ───────────────────────────────────────────────

    def _abrir_config(self):
        top = tk.Toplevel(self.root)
        top.title("⚙ Configuración de LightGPT")
        top.geometry("490x680")
        top.minsize(460, 620)
        top.transient(self.root)
        if hasattr(self, "icon_img"):
            top.iconphoto(True, self.icon_img)

        # Contenedor con scroll ligero si la pantalla es pequeña
        canvas = tk.Canvas(top, highlightthickness=0)
        scrollbar = ttk.Scrollbar(top, orient="vertical", command=canvas.yview)
        cont = tk.Frame(canvas, padx=16, pady=10)
        cont.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=cont, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        prov_inicial = normalizar_proveedor(self.motor.config.get("provider", "Google"))
        claves_temp = dict(self.motor.config.get("api_keys", {}))

        # ── Proveedor ──────────────────────────────────────────────────────────
        tk.Label(cont, text="Proveedor de IA:", font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(4, 2))
        cb_p = ttk.Combobox(
            cont,
            values=list(self.motor.modelos_sugeridos.keys()),
            state="readonly",
            width=32,
        )
        cb_p.set(prov_inicial)
        cb_p.pack(anchor="w", pady=(0, 6))

        # ── Modelo + Sincronización + Solo Gratuitos ────────────────────────────
        tk.Label(cont, text="Modelo:", font=("DejaVu Sans", 9, "bold")).pack(anchor="w", pady=(4, 2))
        fm = tk.Frame(cont)
        fm.pack(anchor="w", fill=tk.X, pady=(0, 4))

        cb_m = ttk.Combobox(
            fm,
            values=self.motor.modelos_sugeridos.get(prov_inicial, []),
            width=28,
        )
        cb_m.set(self.motor.config.get("model", ""))
        cb_m.pack(side=tk.LEFT, fill=tk.X, expand=True)

        lbl_sync = tk.Label(cont, text="", font=("DejaVu Sans", 7), fg="#666")
        lbl_sync.pack(anchor="w")

        # ── Campos específicos de proveedor ────────────────────────────────────
        # 1) API Key
        frame_api_key = tk.Frame(cont)
        tk.Label(frame_api_key, text="API KEY (guardada individualmente por proveedor):",
                 font=("DejaVu Sans", 8, "bold")).pack(anchor="w", pady=(4, 2))
        en_k = tk.Entry(frame_api_key, width=42, show="*")
        en_k.insert(0, claves_temp.get(prov_inicial, ""))
        en_k.pack(anchor="w", fill=tk.X)
        mostrar_clave_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            frame_api_key, text="Mostrar clave", variable=mostrar_clave_var,
            command=lambda: en_k.config(show="" if mostrar_clave_var.get() else "*"),
            font=("DejaVu Sans", 7)
        ).pack(anchor="w")

        # 2) Host Ollama
        frame_host = tk.Frame(cont)
        tk.Label(frame_host, text="Host o URL de Ollama (local o remoto):",
                 font=("DejaVu Sans", 8, "bold")).pack(anchor="w", pady=(4, 2))
        en_host = tk.Entry(frame_host, width=40)
        en_host.insert(0, self.motor.config.get("ollama_host", "localhost:11434"))
        en_host.pack(anchor="w", fill=tk.X)

        # 3) Host TokenRouter
        frame_tr = tk.Frame(cont)
        tk.Label(frame_tr, text="Base URL de TokenRouter (por defecto tokenrouter.com):",
                 font=("DejaVu Sans", 8, "bold")).pack(anchor="w", pady=(4, 2))
        en_tr_host = tk.Entry(frame_tr, width=40)
        en_tr_host.insert(0, self.motor.config.get("tokenrouter_host", "https://api.tokenrouter.com/v1"))
        en_tr_host.pack(anchor="w", fill=tk.X)

        # 4) Custom OpenAI URL
        frame_custom = tk.Frame(cont)
        tk.Label(frame_custom, text="Base URL (OpenAI-compatible, ej. http://localhost:1234/v1):",
                 font=("DejaVu Sans", 8, "bold")).pack(anchor="w", pady=(4, 2))
        en_custom_url = tk.Entry(frame_custom, width=40)
        en_custom_url.insert(0, self.motor.config.get("custom_openai_url", "http://localhost:1234/v1"))
        en_custom_url.pack(anchor="w", fill=tk.X)

        # 5) Checkbox "Solo gratuitos" (visible para Kilo.ai y OpenRouter)
        solo_gratis_var = tk.BooleanVar(value=bool(self.motor.config.get("solo_gratis", True)))
        chk_gratis = tk.Checkbutton(
            cont,
            text="🆓 Mostrar solo modelos gratuitos (Kilo.ai / OpenRouter)",
            variable=solo_gratis_var,
            font=("DejaVu Sans", 8, "bold"),
        )

        def refresh():
            prov_sel = normalizar_proveedor(cb_p.get())
            lbl_sync.config(text="Consultando modelos…", fg="#666")
            btn_ref.config(state=tk.DISABLED)
            top.update_idletasks()

            # Aplicar temporalmente valores escritos para que sincronizar los use
            if prov_sel.lower() not in PROVEEDORES_SIN_CLAVE:
                clave_actual = en_k.get().strip()
                if clave_actual:
                    claves_temp[prov_sel] = clave_actual
                else:
                    claves_temp.pop(prov_sel, None)
                self.motor.establecer_api_key(prov_sel, clave_actual)
            if prov_sel == "Ollama":
                self.motor.config["ollama_host"] = en_host.get().strip()
            elif prov_sel == "TokenRouter":
                self.motor.config["tokenrouter_host"] = en_tr_host.get().strip()
            elif prov_sel == "Custom OpenAI":
                self.motor.config["custom_openai_url"] = en_custom_url.get().strip()

            def al_terminar(ok, msg):
                try:
                    if not top.winfo_exists():
                        return
                    btn_ref.config(state=tk.NORMAL)
                    modelos = list(self.motor.modelos_sugeridos.get(prov_sel, []))
                    cb_m["values"] = modelos
                    if modelos and not cb_m.get().strip() and prov_sel != "Custom OpenAI":
                        cb_m.set(modelos[0])
                    lbl_sync.config(
                        text=f"✓ {msg}" if ok else f"✗ {msg}",
                        fg="#2e7d32" if ok else "#c62828",
                    )
                except tk.TclError:
                    pass

            def _run():
                ok, msg = self.motor.sincronizar_modelos(prov_sel, solo_gratis=solo_gratis_var.get())
                try:
                    top.after(0, lambda: al_terminar(ok, msg))
                except tk.TclError:
                    pass

            threading.Thread(target=_run, daemon=True).start()

        btn_ref = tk.Button(fm, text="🔄", command=refresh, padx=4)
        btn_ref.pack(side=tk.LEFT, padx=(4, 0))

        def on_toggle_gratis():
            prov_sel = normalizar_proveedor(cb_p.get())
            self.motor.config["solo_gratis"] = solo_gratis_var.get()
            if prov_sel in ("Kilo.ai", "OpenRouter"):
                aplicado = self.motor.reordenar_modelos_gratis_locales(prov_sel, solo_gratis_var.get())
                if aplicado:
                    modelos = list(self.motor.modelos_sugeridos.get(prov_sel, []))
                    cb_m["values"] = modelos
                    if cb_m.get() not in modelos and modelos:
                        cb_m.set(modelos[0])
                    lbl_sync.config(
                        text=f"Filtro aplicado ({len(modelos)} modelos)",
                        fg="#2e7d32"
                    )
                else:
                    refresh()

        chk_gratis.config(command=on_toggle_gratis)

        def _empaquetar_campos_proveedor(prov_sel: str):
            frame_api_key.pack_forget()
            frame_host.pack_forget()
            frame_tr.pack_forget()
            frame_custom.pack_forget()
            chk_gratis.pack_forget()

            if prov_sel == "Ollama":
                frame_host.pack(anchor="w", fill=tk.X, pady=(4, 4))
            elif prov_sel == "Custom OpenAI":
                frame_custom.pack(anchor="w", fill=tk.X, pady=(4, 2))
                frame_api_key.pack(anchor="w", fill=tk.X, pady=(4, 4))
            else:
                frame_api_key.pack(anchor="w", fill=tk.X, pady=(4, 4))
                if prov_sel == "TokenRouter":
                    frame_tr.pack(anchor="w", fill=tk.X, pady=(4, 4))
                if prov_sel in ("Kilo.ai", "OpenRouter"):
                    chk_gratis.pack(anchor="w", pady=(2, 4))

        prov_actual_en_ui = [prov_inicial]

        def on_provider_change(_=None):
            # Conservar la clave escrita para el proveedor anterior antes de cambiar
            prov_prev = prov_actual_en_ui[0]
            if prov_prev.lower() not in PROVEEDORES_SIN_CLAVE:
                val_prev = en_k.get().strip()
                if val_prev:
                    claves_temp[prov_prev] = val_prev
                else:
                    claves_temp.pop(prov_prev, None)

            prov_sel = normalizar_proveedor(cb_p.get())
            prov_actual_en_ui[0] = prov_sel
            lbl_sync.config(text="", fg="#666")
            en_k.delete(0, tk.END)
            clave_guardada = claves_temp.get(prov_sel, "")
            if clave_guardada:
                en_k.insert(0, clave_guardada)
            modelos = list(self.motor.modelos_sugeridos.get(prov_sel, []))
            cb_m["values"] = modelos
            if prov_sel == "Custom OpenAI":
                cb_m.set(self.motor.config.get("custom_openai_model", ""))
            else:
                cb_m.set(modelos[0] if modelos else "")
            _empaquetar_campos_proveedor(prov_sel)

        cb_p.bind("<<ComboboxSelected>>", on_provider_change)
        _empaquetar_campos_proveedor(prov_inicial)

        # ── System Prompt y Temperatura ────────────────────────────────────────
        ttk.Separator(cont, orient="horizontal").pack(fill=tk.X, pady=8)

        tk.Label(cont, text="Instrucción del sistema (System Prompt):",
                 font=("DejaVu Sans", 8, "bold")).pack(anchor="w")
        cb_sys = ttk.Combobox(
            cont,
            values=list(SYSTEM_PROMPTS_PREDEFINIDOS.keys()),
            state="readonly",
            width=28,
        )
        cb_sys.set(self.motor.config.get("system_prompt_preset", "Ninguno"))
        cb_sys.pack(anchor="w", pady=(2, 4))

        tk.Label(cont, text="System Prompt personalizado:",
                 font=("DejaVu Sans", 7), fg="#555").pack(anchor="w")
        txt_sys = tk.Text(cont, height=3, width=46, font=("DejaVu Sans", 8), relief="solid", bd=1)
        txt_sys.insert("1.0", self.motor.config.get("system_prompt_custom", ""))
        txt_sys.pack(anchor="w", fill=tk.X, pady=(2, 6))

        def on_sys_change(_=None):
            sel = cb_sys.get()
            if sel != "Personalizado":
                txt_sys.delete("1.0", tk.END)
                txt_sys.insert("1.0", SYSTEM_PROMPTS_PREDEFINIDOS.get(sel, ""))

        cb_sys.bind("<<ComboboxSelected>>", on_sys_change)

        frame_temp = tk.Frame(cont)
        frame_temp.pack(anchor="w", fill=tk.X, pady=(2, 6))
        tk.Label(frame_temp, text="Temperatura:", font=("DejaVu Sans", 8, "bold")).pack(side=tk.LEFT)
        temp_var = tk.DoubleVar(value=float(self.motor.config.get("temperature", 0.7)))
        lbl_temp_val = tk.Label(frame_temp, text=f"{temp_var.get():.1f}", width=4,
                                font=("DejaVu Sans", 8, "bold"))
        escala_temp = tk.Scale(
            frame_temp, from_=0.0, to=1.5, resolution=0.1, orient=tk.HORIZONTAL,
            variable=temp_var, showvalue=False, length=160,
            command=lambda _: lbl_temp_val.config(text=f"{temp_var.get():.1f}")
        )
        escala_temp.pack(side=tk.LEFT, padx=8)
        lbl_temp_val.pack(side=tk.LEFT)

        # ── Seguridad / Contraseña maestra ─────────────────────────────────────
        ttk.Separator(cont, orient="horizontal").pack(fill=tk.X, pady=8)

        nivel_txt = (
            "🔐 keyring del SO (claves en llavero del sistema)"
            if self.gc.usa_keyring
            else "🔒 PBKDF2-HMAC-SHA256 + flujo SHA-256 autenticado (local)"
        )
        tk.Label(cont, text=nivel_txt, font=("DejaVu Sans", 7), fg="#1565c0").pack(anchor="w")

        en_master = None
        if not self.gc.usa_keyring:
            tk.Label(cont, text="Contraseña maestra local (opcional):",
                     font=("DejaVu Sans", 8), fg="#444").pack(anchor="w", pady=(4, 2))
            en_master = tk.Entry(cont, width=32, show="*")
            en_master.insert(0, self.gc._master)
            en_master.pack(anchor="w", pady=(0, 2))
            tk.Label(cont, text="Si la cambias, se volverán a cifrar tus claves al guardar.",
                     font=("DejaVu Sans", 7), fg="#777").pack(anchor="w")

        # ── Botones inferiores ─────────────────────────────────────────────────
        fb = tk.Frame(cont)
        fb.pack(pady=14)

        def guardar():
            p = normalizar_proveedor(cb_p.get())
            m = cb_m.get().strip()
            key = en_k.get().strip()
            if not m and p != "Custom OpenAI":
                messagebox.showwarning("Sin modelo", "Selecciona o escribe un modelo.", parent=top)
                return
            if p == "Custom OpenAI" and not m:
                messagebox.showwarning("Sin modelo", "Indica el nombre del modelo en Custom OpenAI.", parent=top)
                return

            # Actualizar master password si procede
            if en_master is not None:
                self.gc.set_master_password(en_master.get())

            # Guardar configuraciones específicas de cada proveedor
            host_ollama = en_host.get().strip() or "localhost:11434"
            host_tr = en_tr_host.get().strip() or "https://api.tokenrouter.com/v1"
            url_custom = en_custom_url.get().strip() or "http://localhost:1234/v1"

            # Consolidar todas las claves editadas en la sesión de Configuración
            if p.lower() not in PROVEEDORES_SIN_CLAVE:
                if key:
                    claves_temp[p] = key
                else:
                    claves_temp.pop(p, None)

            for prov_k in list(PROVEEDORES_DEFAULT):
                if prov_k.lower() in PROVEEDORES_SIN_CLAVE:
                    continue
                self.motor.establecer_api_key(prov_k, claves_temp.get(prov_k, ""))

            sys_preset = cb_sys.get()
            sys_custom = txt_sys.get("1.0", tk.END).strip()
            if sys_preset != "Personalizado" and sys_preset in SYSTEM_PROMPTS_PREDEFINIDOS:
                sys_custom = ""

            self.motor.guardar_config(
                p,
                m,
                api_key=claves_temp.get(p, ""),
                busqueda_web=self.busqueda_web.get(),
                ollama_host=host_ollama,
                tokenrouter_host=host_tr,
                custom_openai_url=url_custom,
                custom_openai_model=m if p == "Custom OpenAI" else self.motor.config.get("custom_openai_model", ""),
                solo_gratis=solo_gratis_var.get(),
                system_prompt_preset=sys_preset,
                system_prompt_custom=sys_custom,
                temperature=temp_var.get(),
            )
            self._sincronizar_barra_principal(p, m)
            self._actualizar_controles()
            self._mostrar_info_seguridad()
            top.destroy()

        def limpiar_clave_proveedor():
            prov_sel = normalizar_proveedor(cb_p.get())
            en_k.delete(0, tk.END)
            claves_temp.pop(prov_sel, None)
            self.motor.establecer_api_key(prov_sel, "")
            self.motor.guardar_config(
                prov_sel,
                cb_m.get().strip() or self.motor.config.get("model", ""),
                api_key="",
                busqueda_web=self.busqueda_web.get(),
            )
            lbl_sync.config(text=f"Clave de {prov_sel} eliminada.", fg="#c62828")

        tk.Button(fb, text="GUARDAR", command=guardar,
                  bg="#4CAF50", fg="white", width=12).pack(side=tk.LEFT, padx=6)
        tk.Button(fb, text="Borrar clave", command=limpiar_clave_proveedor,
                  bg="#ef6c00", fg="white", width=12).pack(side=tk.LEFT, padx=6)
        tk.Button(fb, text="Cerrar", command=top.destroy,
                  relief="groove", width=10).pack(side=tk.LEFT, padx=6)


# ══════════════════════════════════════════════════════════════════════════════
# CAPA 4: MODO CLI LIGERO (sin Tkinter)
# ══════════════════════════════════════════════════════════════════════════════

def ejecutar_cli(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="light_gpt.py",
        description="LightGPT v2.1.0 — Cliente IA ultraligero (modo CLI y gráfico).",
    )
    parser.add_argument("-p", "--prompt", help="Pregunta o instrucción única para responder por consola.")
    parser.add_argument("-i", "--interactive", action="store_true", help="Inicia un chat interactivo en terminal.")
    parser.add_argument("--provider", help="Proveedor (Google, Groq, Cohere, Mistral, NVIDIA, OpenRouter, Kilo.ai, TokenRouter, Ollama, Custom OpenAI).")
    parser.add_argument("--model", help="ID del modelo a utilizar.")
    parser.add_argument("--api-key", help="API Key temporal (si no se indica, usa la guardada).")
    parser.add_argument("--host", help="Host Ollama o Base URL para TokenRouter / Custom OpenAI.")
    parser.add_argument("-s", "--system", help="System prompt personalizado.")
    parser.add_argument("-t", "--temperature", type=float, help="Temperatura (0.0 - 1.5).")
    parser.add_argument("-w", "--web", action="store_true", help="Activa búsqueda web (Google grounding o DuckDuckGo).")
    parser.add_argument("--no-stream", action="store_true", help="Desactiva streaming en terminal.")
    parser.add_argument("--free", action="store_true", help="Al listar modelos con --list-models, muestra solo gratuitos.")
    parser.add_argument("--list-models", action="store_true", help="Sincroniza y lista los modelos disponibles del proveedor.")
    parser.add_argument("--gui", action="store_true", help="Fuerza la apertura de la interfaz gráfica.")

    args = parser.parse_args(argv)

    if args.gui:
        return -1

    # Permitir entrada por tubería (stdin) si no hay terminal interactivo
    stdin_text = ""
    if not sys.stdin.isatty() and not args.interactive and not args.list_models:
        stdin_text = sys.stdin.read().strip()

    if not (args.prompt or args.interactive or args.list_models or stdin_text):
        # Sin argumentos CLI → abrir interfaz gráfica
        return -1

    gc = GestorClaves(master_password="", base_dir=BASE_DIR)
    motor = MotorIA(gc, base_dir=BASE_DIR)

    prov = normalizar_proveedor(args.provider or motor.config.get("provider", "Google"))
    motor.cambiar_proveedor_activo(prov)

    if args.model:
        motor.config["model"] = args.model.strip()
        if prov == "Custom OpenAI":
            motor.config["custom_openai_model"] = args.model.strip()
    if args.host:
        if prov == "Ollama":
            motor.config["ollama_host"] = args.host.strip()
        elif prov == "TokenRouter":
            motor.config["tokenrouter_host"] = args.host.strip()
        elif prov == "Custom OpenAI":
            motor.config["custom_openai_url"] = args.host.strip()
    if args.api_key:
        motor.establecer_api_key(prov, args.api_key.strip())
    elif prov.lower() not in PROVEEDORES_SIN_CLAVE and not motor.obtener_api_key(prov):
        # Si no hay clave guardada y estamos en terminal, pedirla discretamente si es necesario
        pass

    if args.system is not None:
        motor.config["system_prompt_preset"] = "Personalizado"
        motor.config["system_prompt_custom"] = args.system
    if args.temperature is not None:
        motor.config["temperature"] = max(0.0, min(1.5, args.temperature))

    # Si no se puede descifrar la clave guardada por falta de master password
    cfg_path = os.path.join(BASE_DIR, MotorIA.CONFIG_FILENAME)
    if (
        not args.api_key
        and prov.lower() not in PROVEEDORES_SIN_CLAVE
        and not motor.obtener_api_key(prov)
        and os.path.exists(cfg_path)
        and sys.stdin.isatty()
    ):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                raw_cfg = json.load(f)
            if raw_cfg.get("key_storage") == "pbkdf2" and not gc.usa_keyring:
                mp = getpass.getpass("Contraseña maestra (Enter para omitir): ")
                if mp:
                    gc.set_master_password(mp)
                    motor.config = motor._cargar_config()
                    motor.cambiar_proveedor_activo(prov)
                    if args.model:
                        motor.config["model"] = args.model.strip()
        except Exception:
            pass

    if args.list_models:
        ok, msg = motor.sincronizar_modelos(prov, solo_gratis=args.free)
        if not ok:
            print(f"Error: {msg}", file=sys.stderr)
            return 1
        print(f"Modelos disponibles en {prov} ({msg}):")
        for mid in motor.modelos_sugeridos.get(prov, []):
            print(f"  - {mid}")
        return 0

    stream_on = not args.no_stream

    def una_consulta(texto: str) -> bool:
        motor.agregar_mensaje("user", texto)
        hubo_token = [False]

        def on_tok(tok: str):
            hubo_token[0] = True
            sys.stdout.write(tok)
            sys.stdout.flush()

        resp, _, es_err = motor.peticion_api(
            busqueda_web=args.web,
            stream=stream_on,
            streaming_callback=on_tok if stream_on else None,
        )
        if es_err:
            motor.quitar_ultimo_si_rol("user")
            print(resp, file=sys.stderr)
            return False
        if not hubo_token[0]:
            print(resp)
        else:
            print()
        motor.agregar_mensaje("assistant", resp)
        return True

    if args.prompt or stdin_text:
        prompt_final = args.prompt if args.prompt else stdin_text
        if args.prompt and stdin_text:
            prompt_final = f"{args.prompt}\n\n{stdin_text}"
        return 0 if una_consulta(prompt_final) else 1

    # Modo chat interactivo en terminal
    print(f"LightGPT v2.1.0 (CLI) · Proveedor: {prov} · Modelo: {motor.config.get('model', '')}")
    print("Comandos: /salir, /limpiar, /guardar <archivo.json|.md>\n")
    while True:
        try:
            entrada = input("Tú> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nHasta pronto.")
            return 0
        if not entrada:
            continue
        if entrada.lower() in ("/salir", "/exit", "/quit"):
            return 0
        if entrada.lower() == "/limpiar":
            motor.limpiar_historial()
            print("Historial limpio.")
            continue
        if entrada.lower().startswith("/guardar "):
            ruta = entrada[9:].strip()
            contenido = motor.exportar_json() if ruta.lower().endswith(".json") else motor.exportar_markdown()
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
            print(f"Guardado en {ruta}")
            continue
        sys.stdout.write("IA> ")
        sys.stdout.flush()
        una_consulta(entrada)


# ══════════════════════════════════════════════════════════════════════════════
# PUNTO DE ENTRADA
# ══════════════════════════════════════════════════════════════════════════════

def _registrar_error_gui(exc_type, exc_val, exc_tb):
    detalle = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
    log_path = os.path.join(BASE_DIR, "light_gpt_error.log")
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat(timespec='seconds')}]\n{detalle}\n")
    except OSError:
        pass
    sys.stderr.write(detalle)
    try:
        messagebox.showerror(
            "Error en LightGPT",
            f"Ocurrió un error inesperado:\n\n{exc_val}\n\nDetalle guardado en:\n{log_path}",
        )
    except Exception:
        pass


def main():
    if len(sys.argv) > 1:
        codigo = ejecutar_cli(sys.argv[1:])
        if codigo >= 0:
            sys.exit(codigo)

    try:
        root = tk.Tk()
        root.report_callback_exception = _registrar_error_gui
        _app = LightGPT(root)
        root.mainloop()
    except Exception as exc:
        _registrar_error_gui(type(exc), exc, exc.__traceback__)
        sys.exit(1)


if __name__ == "__main__":
    main()
