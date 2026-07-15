import tkinter as tk
from tkinter import scrolledtext, messagebox, ttk
import json
import os
import http.client

class LightGPT:
    def __init__(self, root):
        self.root = root
        self.root.title("Light GPT - Free Edition 2026")
        self.root.geometry("600x750")

        self.config_file = "light_gpt.json"

        # Diccionario base
        self.modelos_sugeridos = {
            "Google": ["Cargando..."],
            "Mistral": ["mistral-small-latest", "mistral-tiny"],
            "OpenRouter": ["Cargando gratis..."]
        }

        self.config = self.cargar_config()
        self.historial = []
        self.ultima_respuesta = ""

        # --- UI: CHAT ---
        self.chat_log = scrolledtext.ScrolledText(root, state='disabled', wrap='word', bg="#ffffff", font=("Arial", 10))
        self.chat_log.pack(pady=10, padx=10, fill=tk.BOTH, expand=True)
        self.chat_log.tag_config("user", foreground="#1a73e8", font=("Arial", 10, "bold"))
        self.chat_log.tag_config("ia", foreground="#202124")

        # --- BOTONERA ---
        frame_mid = tk.Frame(root)
        frame_mid.pack(pady=5)
        self.lbl_status = tk.Label(frame_mid, text=f"Modo: {self.config['provider'].upper()}", fg="#555", font=("Arial", 8, "bold"))
        self.lbl_status.pack(side=tk.LEFT, padx=10)

        tk.Button(frame_mid, text="⚙ Config", command=self.abrir_config).pack(side=tk.LEFT, padx=5)
        tk.Button(frame_mid, text="📋 Copiar IA", command=self.copiar, bg="#4CAF50", fg="white").pack(side=tk.LEFT, padx=5)
        tk.Button(frame_mid, text="🗑 Reset", command=self.reset_chat).pack(side=tk.LEFT, padx=5)

        # --- UI: ENTRADA ---
        frame_bot = tk.Frame(root)
        frame_bot.pack(pady=10, fill=tk.X, side=tk.BOTTOM)
        self.entrada = tk.Entry(frame_bot, font=("Arial", 11))
        self.entrada.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        self.entrada.bind("<Return>", self.enviar)
        tk.Button(frame_bot, text="ENVIAR", command=self.enviar, bg="#1a73e8", fg="white", width=10).pack(side=tk.RIGHT, padx=10)

        # Sincronización inicial
        self.sincronizar_modelos()

    def cargar_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r") as f: return json.load(f)
            except: pass
        return {"api_key": "", "model": "gemini-1.5-flash", "provider": "Google"}

    def sincronizar_modelos(self):
        """Obtiene modelos de Google, OpenRouter y Mistral en tiempo real"""
        key = self.config["api_key"]
        if not key: return

        # 1. Sincronizar GOOGLE
        if self.config["provider"] == "Google":
            try:
                conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=5)
                conn.request("GET", f"/v1/models?key={key}")
                data = json.loads(conn.getresponse().read().decode())
                modelos = [m['name'].replace('models/', '') for m in data['models']
                          if 'generateContent' in m.get('supportedGenerationMethods', [])]
                if modelos: self.modelos_sugeridos["Google"] = sorted(modelos)
            except: pass

        # 2. Sincronizar MISTRAL
        elif self.config["provider"] == "Mistral":
            try:
                conn = http.client.HTTPSConnection("api.mistral.ai", timeout=5)
                headers = {"Authorization": f"Bearer {key}"}
                conn.request("GET", "/v1/models", headers=headers)
                data = json.loads(conn.getresponse().read().decode())
                # Filtramos para obtener IDs limpios (ej: mistral-small-latest)
                modelos = [m['id'] for m in data['data'] if 'capabilities' in m and m['capabilities'].get('completion_chat', True)]
                if modelos: self.modelos_sugeridos["Mistral"] = sorted(modelos)
            except: pass

        # 3. Sincronizar OPENROUTER (Siempre intenta cargar los gratis)
        try:
            conn = http.client.HTTPSConnection("openrouter.ai", timeout=5)
            conn.request("GET", "/api/v1/models")
            res = conn.getresponse()
            if res.status == 200:
                data = json.loads(res.read().decode())
                modelos_free = [m['id'] for m in data['data'] if ":free" in m['id'] or (float(m.get('pricing', {}).get('prompt', 1)) == 0)]
                if modelos_free:
                    self.modelos_sugeridos["OpenRouter"] = ["openrouter/free"] + sorted(modelos_free)
        except: pass

    def copiar(self):
        if self.ultima_respuesta:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.ultima_respuesta)
            messagebox.showinfo("Copiado", "Respuesta copiada")

    def reset_chat(self):
        self.historial = []
        self.chat_log.config(state='normal')
        self.chat_log.delete(1.0, tk.END)
        self.chat_log.insert(tk.END, f">>> Light GPT: Modo {self.config['provider']} listo.\n\n")
        self.chat_log.config(state='disabled')

    def enviar(self, event=None):
        texto = self.entrada.get().strip()
        if not texto or not self.config["api_key"]: return
        self.entrada.delete(0, tk.END)
        self.escribir(f"Tú: {texto}", "user")

        prov = self.config["provider"].lower()
        if prov == "google":
            self.historial.append({"role": "user", "parts": [{"text": texto}]})
        else:
            self.historial.append({"role": "user", "content": texto})

        self.root.config(cursor="watch")
        resp = self.peticion_api()

        if resp:
            self.escribir(f"IA: {resp}", "ia")
            self.ultima_respuesta = resp
            if prov == "google":
                self.historial.append({"role": "model", "parts": [{"text": resp}]})
            else:
                self.historial.append({"role": "assistant", "content": resp})
        self.root.config(cursor="")

    def escribir(self, mensaje, tag):
        self.chat_log.config(state='normal')
        self.chat_log.insert(tk.END, mensaje + "\n\n", tag)
        self.chat_log.config(state='disabled'); self.chat_log.see(tk.END)

    def peticion_api(self, reintento=False):
        p = self.config["provider"].lower()
        # Si es el segundo intento y falló OpenRouter, forzamos el modelo gratuito genérico
        m = "openrouter/free" if (reintento and p == "openrouter") else self.config["model"]
        key = self.config["api_key"]

        try:
            if p == "google":
                host, url = "generativelanguage.googleapis.com", f"/v1/models/{m}:generateContent?key={key}"
                payload = {"contents": self.historial}
                headers = {'Content-Type': 'application/json'}
            elif p == "mistral":
                host, url = "api.mistral.ai", "/v1/chat/completions"
                payload = {"model": m, "messages": self.historial}
                headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            else: # OpenRouter
                host, url = "openrouter.ai", "/api/v1/chat/completions"
                payload = {"model": m, "messages": self.historial}
                headers = {
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost",
                    "X-Title": "LightGPT_Netbook"
                }

            conn = http.client.HTTPSConnection(host, timeout=15)
            conn.request("POST", url, body=json.dumps(payload), headers=headers)
            res = conn.getresponse()
            data = json.loads(res.read().decode())

            if p == "google":
                if 'candidates' in data: return data['candidates'][0]['content']['parts'][0]['text']
                return f"Error Google: {data.get('error', {}).get('message', 'Error')}"
            else:
                if 'choices' in data:
                    return data['choices'][0]['message']['content']

                # SI FALLA OPENROUTER Y NO HEMOS REINTENTADO:
                if p == "openrouter" and not reintento:
                    self.escribir("(!) El modelo específico falló. Reintentando con el gratuito genérico...", "ia")
                    return self.peticion_api(reintento=True)

                error_msg = data.get('error', {}).get('message', 'Error de proveedor')
                return f"Error {p}: {error_msg}"

        except Exception as e:
            if not reintento and p == "openrouter":
                return self.peticion_api(reintento=True)
            return f"Error conexión: {str(e)}"

    def abrir_config(self):
        top = tk.Toplevel(self.root)
        top.title("Configuración")
        top.geometry("400x420")

        tk.Label(top, text="Proveedor:", font=("Arial", 9, "bold")).pack(pady=5)
        combo_prov = ttk.Combobox(top, values=list(self.modelos_sugeridos.keys()), state="readonly")
        combo_prov.set(self.config["provider"])
        combo_prov.pack(pady=5)

        tk.Label(top, text="Modelo (solo gratis detectados):", font=("Arial", 9, "bold")).pack(pady=5)
        combo_mod = ttk.Combobox(top, values=self.modelos_sugeridos[self.config["provider"]])
        combo_mod.set(self.config["model"])
        combo_mod.pack(pady=5)

        def actualizar_ui(event):
            p = combo_prov.get()
            combo_mod['values'] = self.modelos_sugeridos[p]
            combo_mod.set(self.modelos_sugeridos[p][0])

        combo_prov.bind("<<ComboboxSelected>>", actualizar_ui)

        tk.Label(top, text="API KEY:", font=("Arial", 9, "bold")).pack(pady=5)
        ent_key = tk.Entry(top, width=45, show="*")
        ent_key.insert(0, self.config["api_key"])
        ent_key.pack(pady=5)

        def guardar():
            self.config = {"provider": combo_prov.get(), "api_key": ent_key.get(), "model": combo_mod.get()}
            with open(self.config_file, "w") as f: json.dump(self.config, f)
            self.lbl_status.config(text=f"Modo: {self.config['provider'].upper()}")
            self.sincronizar_modelos() # Volver a sincronizar tras guardar
            top.destroy()
            self.reset_chat()

        tk.Button(top, text="GUARDAR Y ACTUALIZAR LISTAS", command=guardar, bg="#4CAF50", fg="white", font=("Arial", 10, "bold")).pack(pady=30)

if __name__ == "__main__":
    root = tk.Tk(); app = LightGPT(root); root.mainloop()
