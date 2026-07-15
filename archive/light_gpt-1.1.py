import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk
import json
import os
import http.client
import time

class LightGPT:
    def __init__(self, root):
        self.root = root
        # Añadimos un emoji al título para que actúe de icono en Wayland
        self.root.title("🤖 Light GPT - Ultimate Netbook")
        self.root.geometry("650x800")

        # Icono de respaldo sólido
        try:
            self.icon = tk.PhotoImage(width=32, height=32)
            self.icon.put("#1a73e8", (0, 0, 31, 31))
            self.root.iconphoto(True, self.icon)
        except: pass

        self.config_file = "light_gpt.json"
        self.modelos_sugeridos = {
            "Google": ["gemini-2.0-flash"],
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
        self.chat_log.tag_config("ia", foreground="#202124")

        # --- PANEL DE CONTROL ---
        frame_mid = tk.Frame(root)
        frame_mid.pack(pady=5, fill=tk.X)
        self.lbl_status = tk.Label(frame_mid, text=f"Modo: {self.config['provider'].upper()}", font=("Arial", 8, "bold"))
        self.lbl_status.pack(side=tk.LEFT, padx=10)

        self.chk_web = tk.Checkbutton(frame_mid, text="🌐 Búsqueda Web", variable=self.busqueda_web, font=("Arial", 8))
        self.chk_web.pack(side=tk.LEFT, padx=10)

        tk.Button(frame_mid, text="⚙ Config", command=self.abrir_config).pack(side=tk.RIGHT, padx=5)
        tk.Button(frame_mid, text="🗑 Reset", command=self.reset_chat).pack(side=tk.RIGHT, padx=5)

        # --- UI: ENTRADA ---
        frame_bot = tk.Frame(root)
        frame_bot.pack(pady=10, padx=10, fill=tk.X, side=tk.BOTTOM)
        self.entrada = tk.Text(frame_bot, font=("Arial", 11), height=4, width=50, undo=True)
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entrada.bind("<Control-Return>", lambda e: self.enviar())

        self.btn_enviar = tk.Button(frame_bot, text=" ➤ ", command=self.enviar, bg="#1a73e8", fg="white", font=("Arial", 14, "bold"), width=5, height=2)
        self.btn_enviar.pack(side=tk.RIGHT, padx=10)

        self.actualizar_ui_busqueda()
        self.sincronizar_modelos()

    def actualizar_ui_busqueda(self):
        if self.config["provider"].lower() == "google":
            self.chk_web.config(state=tk.NORMAL)
        else:
            self.busqueda_web.set(False)
            self.chk_web.config(state=tk.DISABLED)

    def cargar_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f: return json.load(f)
            except: pass
        return {"api_key": "", "model": "gemini-2.0-flash", "provider": "Google"}

    def copiar_texto(self, texto):
        self.root.clipboard_clear(); self.root.clipboard_append(texto)

    def escribir_efecto_ia(self, texto_completo):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, "IA: ", "ia")
        for char in texto_completo:
            self.chat_log.insert(tk.END, char, "ia")
            self.root.update_idletasks()
            time.sleep(0.002)
        self.chat_log.insert(tk.END, "\n")
        btn_copy = tk.Button(self.chat_log, text=" ❐ ", font=("Arial", 9), command=lambda t=texto_completo: self.copiar_texto(t), bg="#f1f3f4", relief=tk.FLAT)
        self.chat_log.window_create(tk.END, window=btn_copy)
        self.chat_log.insert(tk.END, "\n\n")
        self.chat_log.config(state='disabled'); self.chat_log.see(tk.END)

    def enviar(self):
        texto = self.entrada.get("1.0", tk.END).strip()
        if not texto or not self.config["api_key"]: return
        self.entrada.delete("1.0", tk.END)
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, f"Tú: {texto}\n\n", "user")
        self.chat_log.config(state='disabled')
        self.historial.append({"role": "user", "content": texto})
        self.btn_enviar.config(state=tk.DISABLED); self.root.config(cursor="watch")
        resp = self.peticion_api()
        if resp:
            self.escribir_efecto_ia(resp)
            self.historial.append({"role": "assistant", "content": resp})
        self.btn_enviar.config(state=tk.NORMAL); self.root.config(cursor="")

    def peticion_api(self):
        p, m, key = self.config["provider"].lower(), self.config["model"], self.config["api_key"]
        if p == "google":
            history_payload = [{"role": "model" if msg["role"] == "assistant" else "user", "parts": [{"text": msg["content"]}]} for msg in self.historial]
        else:
            history_payload = [{"role": msg["role"], "content": msg["content"]} for msg in self.historial]
        try:
            if p == "google":
                host, url = "generativelanguage.googleapis.com", f"/v1beta/models/{m}:generateContent?key={key}"
                payload = {"contents": history_payload}
                if self.busqueda_web.get(): payload["tools"] = [{"google_search": {}}]
            elif p == "mistral":
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload = {"model": m, "messages": history_payload}
            else:
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload = {"model": m, "messages": history_payload}

            headers = {"Content-Type": "application/json"}
            if p != "google": headers["Authorization"] = f"Bearer {key}"
            conn = http.client.HTTPSConnection(host, timeout=35)
            conn.request("POST", url, body=json.dumps(payload), headers=headers)
            data = json.loads(conn.getresponse().read().decode())
            if p == "google":
                return data['candidates'][0]['content']['parts'][0]['text'] if 'candidates' in data else f"Error: {data.get('error', {}).get('message')}"
            return data['choices'][0]['message']['content'] if 'choices' in data else f"Error: {data.get('error', {}).get('message')}"
        except Exception as e: return f"Error Crítico: {str(e)}"

    def sincronizar_modelos(self, p_especifico=None):
        key = self.config["api_key"]
        if not key: return
        provs = [p_especifico] if p_especifico else ["Google", "Mistral", "OpenRouter"]
        for p in provs:
            try:
                if p == "Google":
                    conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=4)
                    conn.request("GET", f"/v1beta/models?key={key}")
                    res = conn.getresponse()
                    if res.status == 200:
                        data = json.loads(res.read().decode())
                        self.modelos_sugeridos["Google"] = sorted([m['name'].replace('models/', '') for m in data['models'] if 'generateContent' in m.get('supportedGenerationMethods', [])])
                elif p == "Mistral":
                    conn = http.client.HTTPSConnection("api.mistral.ai", timeout=4)
                    conn.request("GET", "/v1/models", headers={"Authorization": f"Bearer {key}"})
                    res = conn.getresponse()
                    if res.status == 200:
                        self.modelos_sugeridos["Mistral"] = sorted([m['id'] for m in json.loads(res.read().decode())['data']])
                elif p == "OpenRouter":
                    conn = http.client.HTTPSConnection("openrouter.ai", timeout=4)
                    conn.request("GET", "/api/v1/models")
                    res = conn.getresponse()
                    if res.status == 200:
                        self.modelos_sugeridos["OpenRouter"] = ["openrouter/free"] + sorted([m['id'] for m in json.loads(res.read().decode())['data']])
            except: pass

    def abrir_config(self):
        top = tk.Toplevel(self.root); top.title("⚙ Configuración"); top.geometry("420x420")

        tk.Label(top, text="Proveedor:", font=("Arial", 9, "bold")).pack(pady=5)
        cb_p = ttk.Combobox(top, values=list(self.modelos_sugeridos.keys()), state="readonly")
        cb_p.set(self.config["provider"]); cb_p.pack(pady=5)

        tk.Label(top, text="Modelo:", font=("Arial", 9, "bold")).pack(pady=5)
        f_model = tk.Frame(top)
        f_model.pack(pady=5)
        cb_m = ttk.Combobox(f_model, values=self.modelos_sugeridos[self.config["provider"]], width=35)
        cb_m.set(self.config["model"]); cb_m.pack(side=tk.LEFT)

        def refresh_manual():
            self.config["api_key"] = en_k.get()
            self.sincronizar_modelos(cb_p.get())
            cb_m['values'] = self.modelos_sugeridos[cb_p.get()]

        tk.Button(f_model, text=" 🔄 ", command=refresh_manual, font=("Arial", 8)).pack(side=tk.LEFT, padx=5)

        # Al cambiar proveedor en el desplegable, actualizamos lista y estado de búsqueda
        def al_cambiar_proveedor(e):
            p = cb_p.get()
            cb_m.config(values=self.modelos_sugeridos[p])
            cb_m.set("") # Limpiar modelo para obligar a elegir

        cb_p.bind("<<ComboboxSelected>>", al_cambiar_proveedor)

        tk.Label(top, text="API KEY:", font=("Arial", 9, "bold")).pack(pady=5)
        en_k = tk.Entry(top, width=45, show="*")
        en_k.insert(0, self.config["api_key"]); en_k.pack(pady=5)

        f_btns = tk.Frame(top)
        f_btns.pack(pady=30)

        def save():
            if not cb_m.get().strip():
                messagebox.showwarning("Atención", "Selecciona un modelo.")
                return
            self.config = {"provider": cb_p.get(), "api_key": en_k.get(), "model": cb_m.get()}
            with open(self.config_file, "w") as f: json.dump(self.config, f)
            self.lbl_status.config(text=f"Modo: {self.config['provider'].upper()}")
            self.actualizar_ui_busqueda()
            top.destroy(); self.reset_chat()

        def clear():
            en_k.delete(0, tk.END)
            cb_m.set("")

        tk.Button(f_btns, text="GUARDAR", command=save, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), width=12).pack(side=tk.LEFT, padx=10)
        tk.Button(f_btns, text="LIMPIAR", command=clear, bg="#f44336", fg="white", font=("Arial", 10, "bold"), width=12).pack(side=tk.LEFT, padx=10)

    def reset_chat(self):
        self.historial = []; self.chat_log.config(state='normal')
        self.chat_log.delete(1.0, tk.END); self.chat_log.insert(tk.END, ">>> Sesión limpia.\n\n")
        self.chat_log.config(state='disabled')

if __name__ == "__main__":
    root = tk.Tk(); app = LightGPT(root); root.mainloop()
