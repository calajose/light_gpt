# 📔 Fichero de Situación: Proyecto LightGPT v1.1 (Multi-Plataforma)

Este documento es la memoria técnica activa del proyecto. Debe usarse para iniciar nuevas sesiones de desarrollo, garantizando que el modelo mantenga el contexto sobre la arquitectura híbrida y la hoja de ruta establecida.

---

## 🛠️ Estado Actual del Sistema
* **Nombre:** LightGPT.
* **Lenguaje:** Python 3.x.
* **Dependencias Core:** `http.client`, `json`, `base64`, `os`, `platform`.
* **Seguridad:** API Keys ofuscadas mediante operación XOR + Hexadecimal en `light_gpt.json`.
* **Sistemas Operativos:** - **antiX (32-bit):** Optimizado para procesadores Intel Atom (Uso de Tkinter).
  - **MX Linux / Cachy OS (64-bit):** Estaciones de trabajo principales.
* **Funcionalidades Actuales:**
  - Conector universal para Google Gemini, Groq, Cohere y OpenRouter.
  - Sincronización dinámica de modelos disponibles por proveedor.
  - Botón "Clip" para adjuntar archivos (lectura y envío de texto).
  - Instalador automatizado para Linux (`.sh` y `.desktop`).

---

## 🚀 Hoja de Ruta Fusionada (Backlog Priorizado)

El desarrollo se divide en fases para asegurar la compatibilidad con hardware antiguo mientras se expande a Android.

### Fase 1: Refactorización Estructural (El "Cerebro")
1. **Clase `MotorIA`:** Separar toda la lógica de conexión, cifrado y gestión de historial de la interfaz gráfica (MVC).
2. **Selector de Interfaz Inteligente:** Implementar lógica de arranque basada en `platform.machine()`:
   - **Modo Classic (Atom/32bits):** Lanza GUI en `Tkinter`.
   - **Modo Modern (64bits/Android):** Lanza GUI en `Flet`.
3. **Master Password:** Añadir una capa de seguridad opcional para cifrar las llaves en disco.

### Fase 2: Visualización y Markdown
1. **Renderizado de Markdown en Atom:** Crear un formateador básico para `Tkinter` que reconozca negritas y bloques de código (`code`).
2. **Markdown Nativo en Flet:** Implementar visualización profesional para la versión 64-bit/Android.
3. **Persistencia:** Guardado de historial de chats y gestión de "System Prompts" locales.

### Fase 3: Capacidades Avanzadas y Multimodal
1. **Análisis Multimodal:** Evolucionar el botón de adjuntar para soportar imágenes y documentos (Vision API).
2. **Búsqueda Web:** Perfeccionar la integración de la herramienta de búsqueda en vivo.

### Fase 4: Despliegue Móvil (Android)
1. **Interfaz Táctil:** Adaptar el diseño de Flet para ergonomía móvil (Material Design).
2. **Compilación APK:** Configuración del entorno de compilación nativa.
3. **Android Storage:** Adaptar el selector de archivos al sistema de permisos de Android.

---

## 📋 Notas para la próxima sesión
> "Hola Gemini. Retomamos el proyecto **LightGPT**. Disponemos de la lógica funcional en Tkinter, pero vamos a iniciar la **Fase 1** de la Hoja de Ruta:
> 1. Crear la clase independiente `MotorIA`.
> 2. Implementar el **Selector de Interfaz** para distinguir entre el procesador de 32 bits (Atom) y sistemas modernos (Flet/Android).
> 3. Asegurar que los imports de Flet no rompan la ejecución en el Atom."
