import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk, filedialog
import json
import os
import http.client
import time

class LightGPT:
    def _cipher(self, text, key="L@_Piedad"):
        return "".join(chr(ord(c) ^ ord(key[i % len(key)])) for i, c in enumerate(text))

    def _to_hex(self, text): return text.encode().hex()
    def _from_hex(self, hex_str):
        try: return bytes.fromhex(hex_str).decode()
        except: return ""

    def __init__(self, root):
        self.root = root
        self.root.title("Light GPT - Stable Edition")
        self.root.geometry("650x800")

        self.establecer_icono_pixel_art()
        self.siempre_encima = tk.BooleanVar(value=False)
        self.config_file = "light_gpt.json"

        self.modelos_sugeridos = {
            "Google": ["gemini-2.0-flash", "gemini-1.5-flash"],
            "Groq": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
            "Cohere": ["command-r", "command-light"],
            "Mistral": ["mistral-small-latest", "open-mistral-7b"],
            "OpenRouter": ["openrouter/free"]
        }

        self.config = self.cargar_config()
        self.historial = []
        self.busqueda_web = tk.BooleanVar(value=False)

        # Variable para controlar el cambio de proveedor y actualizar el Checkbox
        self.var_p_actual = tk.StringVar(value=self.config["provider"])
        self.var_p_actual.trace_add("write", lambda *args: self.actualizar_ui_busqueda())

        self.chat_log = scrolledtext.ScrolledText(root, state='disabled', wrap='word', bg="#ffffff", font=("Arial", 10))
        self.chat_log.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)
        self.chat_log.tag_config("user", foreground="#1a73e8", font=("Arial", 10, "bold"))

        frame_mid = tk.Frame(root)
        frame_mid.pack(pady=5, fill=tk.X)
        status_container = tk.Frame(frame_mid)
        status_container.pack(side=tk.LEFT, padx=10)

        self.lbl_status = tk.Label(status_container, text=f"MODO: {self.config['provider'].upper()}",
                                   font=("Arial", 8, "bold"), fg="#555")
        self.lbl_status.pack(anchor="w")

        self.lbl_model_status = tk.Label(status_container, text=f"MODELO: {self.config['model']}",
                                         font=("Arial", 7), fg="#888")
        self.lbl_model_status.pack(anchor="w")

        self.chk_web = tk.Checkbutton(frame_mid, text="🌐 Web", variable=self.busqueda_web, font=("Arial", 8))
        self.chk_web.pack(side=tk.LEFT, padx=5)
        self.chk_top = tk.Checkbutton(frame_mid, text="📌 Top", variable=self.siempre_encima, command=self.toggle_top, font=("Arial", 8))
        self.chk_top.pack(side=tk.LEFT, padx=5)
        tk.Button(frame_mid, text="⚙", command=self.abrir_config).pack(side=tk.RIGHT, padx=5)
        tk.Button(frame_mid, text="🗑", command=self.reset_chat).pack(side=tk.RIGHT, padx=5)

        frame_bot = tk.Frame(root)
        frame_bot.pack(pady=10, padx=10, fill=tk.X, side=tk.BOTTOM)

        self.btn_file = tk.Button(frame_bot, text="📎", command=self.adjuntar_archivo, font=("Arial", 12))
        self.btn_file.pack(side=tk.LEFT, padx=5)

        self.entrada = tk.Text(frame_bot, font=("Arial", 11), height=3, width=50, undo=True)
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda e: self.enviar())
        self.btn_enviar = tk.Button(frame_bot, text=" ➤ ", command=self.enviar, bg="#1a73e8", fg="white", font=("Arial", 14, "bold"), width=4)
        self.btn_enviar.pack(side=tk.RIGHT, padx=10)

        self.actualizar_ui_busqueda()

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
        # Usamos la variable de control o la config guardada
        proveedor = self.var_p_actual.get().lower()
        is_google = proveedor == "google"
        self.chk_web.config(state=tk.NORMAL if is_google else tk.DISABLED)
        if not is_google: self.busqueda_web.set(False)

    def cargar_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f:
                    data = json.load(f)
                    if data.get("api_key"):
                        raw_cipher = self._from_hex(data["api_key"])
                        data["api_key"] = self._cipher(raw_cipher)
                    return data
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
            elif p == "groq":
                host, url = "api.groq.com", "/openai/v1/chat/completions"
                payload = {"model": m, "messages": history}
            elif p == "cohere":
                host, url = "api.cohere.ai", "/v1/chat"
                chat_history = [{"role": "USER" if msg["role"] == "user" else "CHATBOT", "message": msg["content"]} for msg in self.historial[:-1]]
                payload = {"model": m, "message": self.historial[-1]["content"], "chat_history": chat_history}
            elif p == "mistral":
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload = {"model": m, "messages": history}
            else: # OpenRouter
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload = {"model": m, "messages": history}

            conn = http.client.HTTPSConnection(host, timeout=60)
            conn.request("POST", url, body=json.dumps(payload), headers=headers)
            try:
                res = conn.getresponse()
            except (http.client.HTTPException, TimeoutError):
                return "⚠️ Error: La IA está tardando demasiado en responder (Timeout). Reintenta con un texto más corto o espera un momento."

            res_raw = res.read().decode()
            if not res_raw.strip().startswith(('{', '[')):
                return f"Error de respuesta (No JSON): {res_raw[:100]}"
            data = json.loads(res_raw)

            if p == "google": return data['candidates'][0]['content']['parts'][0]['text']
            if p == "cohere": return data.get('text', 'Sin respuesta de Cohere')
            if 'choices' in data and len(data['choices']) > 0:
                choice = data['choices'][0]
                if 'message' in choice: return choice['message'].get('content', '')
                return choice.get('text', '')
            if 'error' in data: return f"Error API: {data['error'].get('message', 'Desconocido')}"
            return "Error: Estructura no reconocida."
        except Exception as e: return f"Error de conexión: {str(e)}"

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
                conn.request("GET", "/v1/models", headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Cohere"] = sorted([m['name'] for m in data['models'] if "chat" in m.get('endpoints', [])])
            elif p == "Mistral":
                conn = http.client.HTTPSConnection("api.mistral.ai", timeout=5)
                conn.request("GET", "/v1/models", headers={"Authorization": f"Bearer {key}"})
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Mistral"] = sorted([m['id'] for m in data['data']])
            elif p == "OpenRouter":
                conn = http.client.HTTPSConnection("openrouter.ai", timeout=5)
                conn.request("GET", "/api/v1/models")
                data = json.loads(conn.getresponse().read().decode())
                modelos_free = [m['id'] for m in data['data'] if ":free" in m['id'].lower()]
                self.modelos_sugeridos["OpenRouter"] = sorted(modelos_free) if modelos_free else ["openrouter/free"]
            elif p == "Google":
                conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=5)
                conn.request("GET", f"/v1beta/models?key={key}")
                data = json.loads(conn.getresponse().read().decode())
                self.modelos_sugeridos["Google"] = sorted([m['name'].replace('models/', '') for m in data['models'] if 'generateContent' in m.get('supportedGenerationMethods', [])])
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
            key_cifrada = self._to_hex(self._cipher(en_k.get()))
            self.config = {"provider": cb_p.get(), "api_key": en_k.get(), "model": cb_m.get()}

            # Actualizamos la variable de control para que el Checkbox reaccione
            self.var_p_actual.set(self.config["provider"])

            config_para_disco = {**self.config, "api_key": key_cifrada}
            with open(self.config_file, "w") as f:
                json.dump(config_para_disco, f)

            self.lbl_status.config(text=f"MODO: {self.config['provider'].upper()}")
            self.lbl_model_status.config(text=f"MODELO: {self.config['model']}")
            top.destroy()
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

    def adjuntar_archivo(self):
        ruta = filedialog.askopenfilename(
            title="Seleccionar archivo para analizar",
            filetypes=[("Archivos de texto", "*.txt *.py *.js *.html *.css *.json *.c *.cpp"), ("Todos", "*.*")]
        )
        if ruta:
            try:
                with open(ruta, 'r', encoding='utf-8') as f:
                    contenido = f.read()
                nombre_archivo = os.path.basename(ruta)
                prompt_archivo = f"--- ARCHIVO ADJUNTO: {nombre_archivo} ---\n\n{contenido}\n\n--- FIN DEL ARCHIVO ---\n"
                self.entrada.delete("1.0", tk.END); self.entrada.insert(tk.END, prompt_archivo)
                messagebox.showinfo("Archivo cargado", f"Se ha cargado '{nombre_archivo}'.")
            except Exception as e:
                messagebox.showerror("Error", f"No se pudo leer el archivo: {e}")

if __name__ == "__main__":
    root = tk.Tk(); app = LightGPT(root); root.mainloop()
