# 🚗 PatenteChile Scraper

Herramienta de web scraping para consultar información de vehículos a partir de su patente en [patentechile.com](https://www.patentechile.com/), con soporte para evasión de Cloudflare Turnstile.

---

## 📋 Descripción

Este scraper permite obtener datos de un vehículo (marca, modelo y color) ingresando su patente. El sitio está protegido por **Cloudflare Turnstile** (el captcha moderno de Cloudflare), por lo que se implementa una estrategia en cascada con múltiples motores de navegación para maximizar la tasa de éxito.

### Datos que retorna

| Campo | Descripción |
|---|---|
| `Patente` | Patente consultada (normalizada en mayúsculas) |
| `Marca` | Marca del vehículo (ej: Toyota) |
| `Modelo` | Modelo del vehículo (ej: Corolla) |
| `Color` | Color registrado del vehículo |
| `Fecha consulta` | Timestamp de la consulta |

---

## ⚙️ ¿Por qué no funciona Cloudscraper aquí?

`cloudscraper` resuelve el **challenge JS antiguo** de Cloudflare (IUAM), pero **no resuelve Cloudflare Turnstile**, que es el sistema de protección que usa este sitio. Por eso se descartó y se optó por automatización de navegador real.

---

## 🛡️ Estrategia antibot (cascada de intentos)

El orquestador prueba los siguientes métodos en orden, deteniéndose en el primero que devuelva HTML válido con la tabla de resultados:

### 1. `patchright` headless *(recomendado)*
Playwright parcheado específicamente contra los mecanismos de detección de bots de Cloudflare. Corre en modo headless (`headless=new`), es el más rápido y el que tiene mayor probabilidad de pasar Turnstile sin interacción del usuario.

### 2. Playwright estándar headed *(fallback robusto)*
Playwright estándar con una ventana de navegador **visible**. Al ser una sesión con interfaz gráfica real, es mucho más difícil de detectar como bot. Se aplica `playwright-stealth` si está instalado para reducir las señales de automatización.

### 3. Playwright estándar headless *(último recurso)*
Mismo motor que el anterior pero sin ventana visible. Tiene la menor tasa de éxito frente a Turnstile, pero se incluye como último intento.

### Perfil persistente del navegador
Las cookies de Cloudflare se guardan en `~/.patentechile_profile/` entre ejecuciones. Esto significa que, una vez que se pasa el Turnstile por primera vez, las consultas posteriores son significativamente más rápidas al reutilizar la sesión validada.

---

## 📦 Requisitos

- Python 3.10+
- Chrome o Chromium instalado en el sistema (recomendado para `channel="chrome"`)

### Dependencias Python

```bash
pip install beautifulsoup4 lxml playwright playwright-stealth patchright
```

### Instalación de navegadores

```bash
# Chromium para Playwright estándar
playwright install chromium

# Chromium para patchright
patchright install chromium
```

> **Nota:** `playwright-stealth` es opcional pero recomendado. Si no está instalado, el fallback headed funciona igual, solo sin las mitigaciones extra de stealth.

---

## 🚀 Uso

### Pasar la patente como argumento

```bash
python main.py AA1122
```

### Modo interactivo (sin argumentos)

```bash
python main.py
# Ingrese patente (ej: AA1122): _
```

### Forzar modo headless (sin ventana visible)

```bash
python main.py AA1122 --headless
```

> En modo `--headless` se omite el intento con ventana visible. Útil para entornos de servidor sin display.

---

## 📤 Salida

El resultado se imprime en formato JSON en consola:

```json
{
  "Patente": "AA1122",
  "Marca": "Toyota",
  "Modelo": "Corolla",
  "Color": "Blanco",
  "Fecha consulta": "2026-04-29 14:35:22"
}
```

---

## 🐛 Depuración

Si ninguna estrategia logra obtener los datos, el script guarda automáticamente screenshots en el directorio de trabajo:

```
debug_patchright-headless.png
debug_pw-hd.png
debug_pw-hl.png
```

Estos archivos muestran el estado visual del navegador en el momento del fallo, lo que permite diagnosticar si Cloudflare está bloqueando, si la patente no existe o si el sitio cambió su estructura.

---

## 🗂️ Estructura del proyecto

```
.
├── main.py              # Script principal
├── requeriments.txt     # Dependencias del proyecto
└── README.md            # Este archivo
```

### Descripción de módulos internos (`main.py`)

| Función / Componente | Descripción |
|---|---|
| `parse_results_html()` | Parsea el HTML con BeautifulSoup y extrae marca, modelo y color de `#tbl-results` |
| `html_looks_valid()` | Verifica que el HTML contenga los marcadores de éxito antes de parsear |
| `_do_search()` | Lógica compartida de navegación: llena el formulario y espera la tabla |
| `fetch_with_patchright()` | Estrategia 1: patchright con perfil persistente |
| `fetch_with_playwright()` | Estrategia 2/3: Playwright estándar con stealth opcional |
| `consultar_patente()` | Orquestador que ejecuta la cascada de estrategias |
| `PROFILE_DIR` | `~/.patentechile_profile/` — almacena cookies de sesión entre ejecuciones |

---

## ⚠️ Consideraciones

- El sitio puede requerir resolver el Turnstile **manualmente** en la primera ejecución con playwright headed (ventana visible). Una vez completado, las sesiones posteriores se benefician del perfil persistente.
- Si el sitio cambia su estructura HTML (nombre de tabla o campos), actualizar `parse_results_html()` y `SUCCESS_MARKERS`.
- El uso de este scraper debe respetar los términos de servicio de [patentechile.com](https://www.patentechile.com/).
