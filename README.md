# Bot_win_catalogo_AutoCaptura

Bot visual de autocaptura para **CatalogoCNC + Universal Gcode Sender (UGS)** pensado para **Windows 10/11** (y compatible con **Linux**).

En lugar de grabar clics frágiles que fallan al cambiar de monitor o de resolución, este bot se conecta directamente a la API REST de `CatalogoCNC` (`http://127.0.0.1:8090`), abre automáticamente cada archivo `.nc` en UGS, detecta cuando UGS termina de renderizar el diseño en pantalla, recorta el área calibrada y sube la imagen PNG al catálogo dejándolo **🟢 LISTO** y sincronizado con las carpetas del Explorador de Windows.

---

## Cómo funciona (Arquitectura)

1. **Lectura directa de pendientes vía API:** consulta `GET /api/collections` en `CatalogoCNC` filtrando únicamente archivos compatibles con UGS (`.nc`, `.gcode`, `.ngc`, `.tap`) y saltando `.c2d`/`.dxf`.
2. **Apertura limpia en UGS:** invoca `POST /api/open-ugs` con la ruta exacta de cada diseño y enfoca la ventana de Universal Gcode Sender.
3. **Detección inteligente de renderizado:** captura el visor antes de abrir, espera `min_wait_sec`, monitorea diferencias visuales respecto al fotograma anterior hasta que supere el umbral de cambio y se estabilice (`stable_sec`), evitando capturas borrosas o repetidas.
4. **Cortacircuito automático:** si `N` archivos seguidos no producen cambio visual (por ejemplo si UGS quedó bloqueado por un diálogo modal), el bot se detiene automáticamente sin subir capturas repetidas.
5. **Reanudación segura:** guarda progreso en `progreso.json` tras cada diseño, conserva respaldo local en `capturas_backup/` y envía la captura PNG en base64 a `POST /api/save-clipboard-capture`.

---

## Uso rápido en Windows 10 / 11

### Requisitos previos
- Python 3.10+ instalado en Windows (`python` en `PATH` con `tkinter` incluido).
- Tu servidor local de [`CatalogoCNC`](https://github.com/lascsentinel-commits/CatalogoCNC-Private) corriendo en `http://127.0.0.1:8090` (`INICIAR_CATALOGO_WINDOWS.bat`).
- Universal Gcode Sender (`ugsplatform64.exe` / `ugsplatform.exe`) abierto con un diseño cualquiera para calibrar el recorte.

### Pasos
1. Haz doble clic en **`INICIAR_BOT_WINDOWS.bat`** (instala automáticamente `mss`, `pillow`, `requests`, `numpy` y abre el panel de control `gui_bot.py`).
2. Haz clic en **1. Conectar Catálogo** para verificar cuántos diseños pendientes (🔴) hay.
3. Haz clic en **2. Calibrar Zona UGS** y arrastra un rectángulo verde sobre el visor 3D de UGS (`ESC` para cancelar).
4. Haz clic en **Probar Recorte** para confirmar que la miniatura encuadra bien el diseño.
5. Haz clic en **3. Probar 1 Diseño** para validar todo el ciclo con un solo archivo.
6. Cuando veas la foto guardada en tu catálogo, haz clic en **4. Iniciar Auto-Captura**. Puedes pausar o detener en cualquier momento con **`ESC`**, y al volver a iniciar retomará desde donde quedó.

### Modo consola (CLI)
```bash
python bot_autocaptura.py --calibrar
python bot_autocaptura.py --probar-uno
python bot_autocaptura.py --iniciar --modo disenos --filtro pending --sincronizar-explorer
python bot_autocaptura.py --iniciar --modo variantes --filtro pending
```

---

## Prompt listo para tu Agente Antigravity (`agy`) en Windows

Pégale este prompt tal cual a tu `agy` en Windows:

```text
Necesito hacer dos cosas en este Windows para automatizar las capturas de mis diseños CNC en UGS:

1) Actualizar mi proyecto local de CatalogoCNC con la última versión pública de GitHub:
   - Repositorio: https://github.com/lascsentinel-commits/CatalogoCNC-Private.git
   - Si ya tengo una carpeta CatalogoCNC local, respalda primero mis archivos locales (captures/, catalog_data.json, updated_designs.json, ignored_designs.json, ignored_folders.json) antes de hacer git pull o clonar de nuevo.
   - Verifica que Python tenga fastapi, uvicorn, pydantic, pillow y python-multipart, asegúrate de que windows_explorer_integration/ugs_path.txt apunte a mi ugsplatform64.exe si hace falta, y levanta INICIAR_CATALOGO_WINDOWS.bat verificando que http://127.0.0.1:8090/api/collections responda HTTP 200.

2) Descargar e iniciar el bot de autocaptura en Windows:
   - Clona https://github.com/lascsentinel-commits/Bot_win_catalogo_AutoCaptura.git
   - Instala las dependencias de requirements.txt (mss, pillow, requests, numpy) en Python.
   - Abre Universal Gcode Sender (UGS) si no está abierto, ejecuta python gui_bot.py (o INICIAR_BOT_WINDOWS.bat), verifica conexión con http://127.0.0.1:8090 y déjame listo el panel para calibrar la zona del visor 3D de UGS y probar con 1 diseño antes de lanzar el lote completo.
```

---

## Pruebas automáticas

```bash
python -m unittest discover -s tests -v
```

---

## 🛡️ Capa de Seguridad y Mantenimiento Automatizado

Este repositorio cuenta con auditoría continua en GitHub Actions (`.github/workflows/security-scan.yml`) usando **únicamente herramientas 100% gratuitas / open-source**:

- **Detección de secretos:** `gitleaks` CLI `v8.30.1` (licencia MIT, sin cuotas ni llaves comerciales).
- **Auditoría de dependencias (CVE):** `google/osv-scanner-action` `v2.7.1` (Apache-2.0) contra la base pública OSV.
- **Análisis estático y pruebas:** `Bandit`, `Ruff` (reglas de seguridad), `ShellCheck` (scripts `.sh`) y `Pytest` (`tests/`).
- **Actualizaciones semanales:** `.github/dependabot.yml` para acciones, contenedores y dependencias.

> **📌 Regla obligatoria de mantenimiento:** Cada vez que se agregue una funcionalidad, portal o mejora de seguridad, se **debe actualizar también este `README.md`** en el mismo cambio o Pull Request.

---

## 🤝 Cómo Contribuir (Humanos e IA)

¡Las mejoras de la comunidad y las propuestas asistidas por **IA** (Claude, Antigravity, Cursor, Copilot, ChatGPT) son bienvenidas mediante **Fork + Pull Request**!

- Lee la guía paso a paso en [`CONTRIBUTING.md`](./CONTRIBUTING.md).
- Nadie modifica la rama principal directamente: envía tu PR desde un Fork y el Owner lo revisará tras pasar los escáneres gratuitos de seguridad.

---

## 📜 Términos de Uso
El uso de este repositorio está sujeto a [`TERMS_OF_USE.md`](./TERMS_OF_USE.md).
