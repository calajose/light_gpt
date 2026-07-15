import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk
import json
import os
import http.client
import time

class LightGPT:
    def __init__(self, root):
        self.root = root
        self.root.title("Light GPT - Global Edition")
        self.root.geometry("650x800")

        self.establecer_icono_pixel_art()
        self.siempre_encima = tk.BooleanVar(value=False)
        self.config_file = "light_gpt.json"

        # Diccionario con todos los proveedores gratuitos
        self.modelos_sugeridos = {
            "Google": ["gemini-2.0-flash"],
            "Groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
            "HuggingFace": ["meta-llama/Llama-3.2-3B-Instruct"],
            "Cohere": ["command-r"],
            "Mistral": ["mistral-small-latest", "open-mistral-7b"],
            "OpenRouter": ["openrouter/free"]
        }

        self.config = self.cargar_config()
        self.historial = []
        self.busqueda_web = tk.BooleanVar(value=False)

        # --- UI: CHAT LOG ---
        self.chat_log = scrolledtext.ScrolledText(root, state='disabled', wrap='word', bg="#ffffff", font=("Arial", 10))
        self.chat_log.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)
        self.chat_log.tag_config("user", foreground="#1a73e8", font=("Arial", 10, "bold"))

        # --- PANEL DE CONTROL ---
        frame_mid = tk.Frame(root)
        frame_mid.pack(pady=5, fill=tk.X)
        self.lbl_status = tk.Label(frame_mid, text=f"Modo: {self.config['provider'].upper()}", font=("Arial", 8, "bold"))
        self.lbl_status.pack(side=tk.LEFT, padx=10)
        self.chk_web = tk.Checkbutton(frame_mid, text="🌐 Web", variable=self.busqueda_web, font=("Arial", 8))
        self.chk_web.pack(side=tk.LEFT, padx=5)
        self.chk_top = tk.Checkbutton(frame_mid, text="📌 Top", variable=self.siempre_encima, command=self.toggle_top, font=("Arial", 8))
        self.chk_top.pack(side=tk.LEFT, padx=5)
        tk.Button(frame_mid, text="⚙", command=self.abrir_config).pack(side=tk.RIGHT, padx=5)
        tk.Button(frame_mid, text="🗑", command=self.reset_chat).pack(side=tk.RIGHT, padx=5)

        # --- UI: ENTRADA ---
        frame_bot = tk.Frame(root)
        frame_bot.pack(pady=10, padx=10, fill=tk.X, side=tk.BOTTOM)
        self.entrada = tk.Text(frame_bot, font=("Arial", 11), height=3, width=50, undo=True)
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda e: self.enviar())
        self.btn_enviar = tk.Button(frame_bot, text=" ➤ ", command=self.enviar, bg="#1a73e8", fg="white", font=("Arial", 14, "bold"), width=4)
        self.btn_enviar.pack(side=tk.RIGHT, padx=10)

        self.actualizar_ui_busqueda()
        self.sincronizar_modelos()

    def establecer_icono_pixel_art(self):
        try:
            self.icon_img = tk.PhotoImage(width=32, height=32)
            self.icon_img.put("#f0f0f0", (0, 0, 31, 31))
            self.icon_img.put("#444444", (6, 8, 26, 24))
            self.icon_img.put("#444444", (15, 4, 17, 8))
            self.icon_img.put("#ff0000", (14, 2, 18, 5))
            self.icon_img.put("#00ffff", (9, 12, 13, 16))
            self.icon_img.put("#00ffff", (19, 12, 23, 16))
            self.icon_img.put("#ffffff", (11, 20, 21, 22))
            self.root.iconphoto(True, self.icon_img)
            self.root.wm_class("LightGPT", "LightGPT")
        except: pass

    def toggle_top(self):
        self.root.attributes("-topmost", self.siempre_encima.get())

    def actualizar_ui_busqueda(self):
        self.chk_web.config(state=tk.NORMAL if self.config["provider"].lower() == "google" else tk.DISABLED)
        if self.config["provider"].lower() != "google": self.busqueda_web.set(False)

    def cargar_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f: return json.load(f)
            except: pass
        return {"api_key": "", "model": "gemini-2.0-flash", "provider": "Google"}

    def peticion_api(self):
        p, m, key = self.config["provider"].lower(), self.config["model"], self.config["api_key"]
        if p == "google":
            history = [{"role": "model" if msg["role"] == "assistant" else "user", "parts": [{"text": msg["content"]}]} for msg in self.historial]
        else:
            history = [{"role": msg["role"], "content": msg["content"]} for msg in self.historial]

        try:
            headers = {"Content-Type": "application/json"}
            if p != "google": headers["Authorization"] = f"Bearer {key}"

            if p == "google":
                host, url = "generativelanguage.googleapis.com", f"/v1beta/models/{m}:generateContent?key={key}"
                payload = {"contents": history}
                if self.busqueda_web.get(): payload["tools"] = [{"google_search": {}}]
            elif p == "huggingface":
                # URL Directa por modelo para máxima estabilidad
                host = "router.huggingface.co"
                url = f"/hf-inference/models/{m}/v1/chat/completions"

                payload = {
                    "messages": history,
                    "max_tokens": 500,
                    "stream": False
                }
            elif p == "groq":
                host, url = "api.groq.com", "/openai/v1/chat/completions"
                payload = {"model": m, "messages": history}
            elif p == "cohere":
                # Host y URL correctos para la API de Chat
                host, url = "api.cohere.ai", "/v1/chat"

                # Cohere requiere que el historial se llame 'chat_history'
                # y el mensaje actual se envíe por separado en 'message'
                chat_history = []
                for msg in self.historial[:-1]:
                    role = "USER" if msg["role"] == "user" else "CHATBOT"
                    chat_history.append({"role": role, "message": msg["content"]})

                payload = {
                    "model": m,
                    "message": self.historial[-1]["content"],
                    "chat_history": chat_history,
                    "connectors": [] # Esto asegura que no intente usar búsqueda de pago
                }
            elif p == "mistral":
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload = {"model": m, "messages": history}
            else: # OpenRouter
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload = {"model": m, "messages": history}

            conn = http.client.HTTPSConnection(host, timeout=30)
            conn.request("POST", url, body=json.dumps(payload), headers=headers)
            res_raw = conn.getresponse().read().decode()
            data = json.loads(res_raw)

            # --- LÓGICA DE EXTRACCIÓN ROBUSTA ---
            if p == "google":
                return data['candidates'][0]['content']['parts'][0]['text']
            elif p == "cohere":
                return data.get('text', 'Error: No se recibió texto de Cohere')
            elif p == "huggingface":
                if isinstance(data, dict):
                    if 'choices' in data and len(data['choices']) > 0:
                        return data['choices'][0]['message'].get('content', '')

                    if 'error' in data:
                        err_msg = str(data['error'])
                        if "paused" in err_msg.lower():
                            return "⚠️ Este modelo está en pausa en los servidores de HF. Por favor, pulsa 🔄 en Config y elige otro modelo de la lista."
                        return f"HF Error: {err_msg}"

            # Intento genérico para Groq, Mistral, OpenRouter, HuggingFace
            if 'choices' in data and len(data['choices']) > 0:
                choice = data['choices'][0]
                if 'message' in choice:
                    return choice['message'].get('content', '')
                return choice.get('text', '')

            # Si el modelo devuelve el texto directamente (común en HuggingFace)
            if isinstance(data, list) and len(data) > 0 and 'generated_text' in data[0]:
                return data[0]['generated_text']

            # Mensaje de error detallado si falla todo lo anterior
            if 'error' in data:
                return f"Error de la API: {data['error'].get('message', 'Desconocido')}"

            return f"Error: Estructura de respuesta no reconocida. JSON: {res_raw[:100]}..."

        except Exception as e:
            return f"Error de conexión: {str(e)}"

    def sincronizar_modelos(self, p_especifico=None):
        key = self.config["api_key"]
        if not key: return
        p = p_especifico if p_especifico else self.config["provider"]
        try:
            if p == "Groq":
                conn = http.client.HTTPSConnection("api.groq.com", timeout=5)
                conn.request("GET", "/openai/v1/models", headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Groq"] = sorted([m['id'] for m in data['data'] if "whisper" not in m['id']])
            elif p == "Cohere":
                conn = http.client.HTTPSConnection("api.cohere.ai", timeout=5)
                # Usamos el token en los headers para la sincronización también
                headers = {"Authorization": f"Bearer {key}"}
                conn.request("GET", "/v1/models", headers=headers)
                res = conn.getresponse()
                if res.status == 200:
                    data = json.loads(res.read().decode())
                    # Filtramos: Solo modelos 'command' que son los de chat
                    modelos_vivos = [m['name'] for m in data['models'] if "command" in m['name']]
                    self.modelos_sugeridos["Cohere"] = sorted(modelos_vivos)
            elif p == "Mistral":
                conn = http.client.HTTPSConnection("api.mistral.ai", timeout=5)
                conn.request("GET", "/v1/models", headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Mistral"] = sorted([m['id'] for m in data['data']])
            elif p == "OpenRouter":
                conn = http.client.HTTPSConnection("openrouter.ai", timeout=5)
                conn.request("GET", "/api/v1/models")
                res = conn.getresponse()
                if res.status == 200:
                    data = json.loads(res.read().decode())
                    # FILTRO DINÁMICO: Solo modelos que tengan "free" en su nombre técnico
                    modelos_vivos = [m['id'] for m in data['data'] if "free" in m['id'].lower()]
                    self.modelos_sugeridos["OpenRouter"] = sorted(modelos_vivos) if modelos_vivos else ["openrouter/free"]
            elif p == "Google":
                conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=5)
                conn.request("GET", f"/v1beta/models?key={key}")
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Google"] = sorted([m['name'].replace('models/', '') for m in data['models'] if 'generateContent' in m.get('supportedGenerationMethods', [])])
            elif p == "HuggingFace":
                conn_list = http.client.HTTPSConnection("huggingface.co", timeout=5)
                # Obtenemos los 20 más populares para testear
                url_list = "/api/models?filter=conversational&sort=downloads&direction=-1&limit=20"
                conn_list.request("GET", url_list)
                res_list = conn_list.getresponse()

                if res_list.status == 200:
                    raw_data = json.loads(res_list.read().decode())
                    modelos_vivos = []

                    # Probamos cada modelo para ver si está "Ready"
                    for m in raw_data:
                        m_id = m['id']
                        try:
                            conn_check = http.client.HTTPSConnection("router.huggingface.co", timeout=2)
                            # Petición vacía solo para ver el status del endpoint
                            check_url = f"/hf-inference/models/{m_id}"
                            conn_check.request("GET", check_url, headers={"Authorization": f"Bearer {key}"})
                            status_res = conn_check.getresponse()

                            # Si no está pausado (403) ni desaparecido (404)
                            if status_res.status in [200, 503]: # 503 significa "Cargando", pero vivo
                                modelos_vivos.append(m_id)
                        except: continue

                    self.modelos_sugeridos["HuggingFace"] = modelos_vivos if modelos_vivos else ["meta-llama/Llama-3.2-3B-Instruct"]
        except: pass

    def abrir_config(self):
        top = tk.Toplevel(self.root); top.title("⚙ Config"); top.geometry("400x420")
        if hasattr(self, 'icon_img'): top.iconphoto(True, self.icon_img)
        tk.Label(top, text="Proveedor:", font=("Arial", 9, "bold")).pack(pady=5)
        cb_p = ttk.Combobox(top, values=list(self.modelos_sugeridos.keys()), state="readonly")
        cb_p.set(self.config["provider"]); cb_p.pack(pady=5)
        tk.Label(top, text="Modelo:", font=("Arial", 9, "bold")).pack(pady=5)
        f_m = tk.Frame(top); f_m.pack(pady=5)
        cb_m = ttk.Combobox(f_m, values=self.modelos_sugeridos[self.config["provider"]], width=30)
        cb_m.set(self.config["model"]); cb_m.pack(side=tk.LEFT)
        def refresh():
            self.config["api_key"] = en_k.get()
            self.sincronizar_modelos(cb_p.get())
            cb_m['values'] = self.modelos_sugeridos[cb_p.get()]
        tk.Button(f_m, text="🔄", command=refresh).pack(side=tk.LEFT, padx=5)
        cb_p.bind("<<ComboboxSelected>>", lambda e: (cb_m.config(values=self.modelos_sugeridos[cb_p.get()]), cb_m.set("")))
        tk.Label(top, text="API KEY:", font=("Arial", 9, "bold")).pack(pady=5)
        en_k = tk.Entry(top, width=40, show="*"); en_k.insert(0, self.config["api_key"]); en_k.pack(pady=5)
        f_b = tk.Frame(top); f_b.pack(pady=30)
        def save():
            self.config = {"provider": cb_p.get(), "api_key": en_k.get(), "model": cb_m.get()}
            with open(self.config_file, "w") as f: json.dump(self.config, f)
            self.lbl_status.config(text=f"Modo: {self.config['provider'].upper()}"); self.actualizar_ui_busqueda(); top.destroy()
        tk.Button(f_b, text="GUARDAR", command=save, bg="#4CAF50", fg="white", width=12).pack(side=tk.LEFT, padx=5)
        tk.Button(f_b, text="LIMPIAR", command=lambda: (en_k.delete(0, tk.END), cb_m.set("")), bg="#f44336", fg="white", width=12).pack(side=tk.LEFT, padx=5)

    def escribir_efecto_ia(self, texto):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, f"IA: {texto}\n")
        btn_copy = tk.Button(self.chat_log, text=" ❐ ", font=("Arial", 8), command=lambda t=texto: (self.root.clipboard_clear(), self.root.clipboard_append(t)), bg="#f1f3f4")
        self.chat_log.window_create(tk.END, window=btn_copy)
        self.chat_log.insert(tk.END, "\n\n")
        self.chat_log.config(state='disabled'); self.chat_log.see(tk.END)

    def enviar(self):
        t = self.entrada.get("1.0", tk.END).strip()
        if not t or not self.config["api_key"]: return
        self.entrada.delete("1.0", tk.END)
        self.chat_log.config(state='normal'); self.chat_log.insert(tk.END, f"Tú: {t}\n\n", "user"); self.chat_log.config(state='disabled')
        self.historial.append({"role": "user", "content": t})
        self.btn_enviar.config(state=tk.DISABLED); self.root.config(cursor="watch")
        res = self.peticion_api()
        if res: self.escribir_efecto_ia(res); self.historial.append({"role": "assistant", "content": res})
        self.btn_enviar.config(state=tk.NORMAL); self.root.config(cursor="")

    def reset_chat(self):
        self.historial = []; self.chat_log.config(state='normal'); self.chat_log.delete(1.0, tk.END); self.chat_log.insert(tk.END, ">>> Sesión limpia.\n\n"); self.chat_log.config(state='disabled')

if __name__ == "__main__":
    root = tk.Tk(); app = LightGPT(root); root.mainloop()
