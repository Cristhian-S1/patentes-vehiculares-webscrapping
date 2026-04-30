#!/usr/bin/env python3
"""
Web scraper para https://www.patentechile.com/

Estrategia (en orden):
  1) patchright (Playwright parcheado contra detección) headless=new.
  2) Playwright estándar en modo HEADED (ventana visible) con stealth.
  3) Playwright estándar headless como último recurso.

Cloudscraper se descartó: NO resuelve Cloudflare Turnstile, solo el
challenge JS antiguo. El sitio usa Turnstile, así que es inútil aquí.

Uso:
    python main.py AA1122
    python main.py AA1122 --headless     # forzar headless
    python main.py                        # pide la patente
"""

import sys
import json
import time
from datetime import datetime
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("[ERROR] Falta beautifulsoup4. Instala con:")
    print("    pip install beautifulsoup4 lxml patchright playwright")
    print("    patchright install chromium")
    print("    playwright install chromium")
    sys.exit(1)

BASE_URL = "https://www.patentechile.com"
HOME_URL = f"{BASE_URL}/"
RESULTS_PATH = "/resultados"

SUCCESS_MARKERS = ("tbl-results", "<b>Marca</b>")

# Carpeta para guardar el perfil persistente del navegador.
# Mantener cookies de Cloudflare entre ejecuciones acelera muchísimo
# las consultas posteriores (no hay que volver a pasar Turnstile).
PROFILE_DIR = Path.home() / ".patentechile_profile"
PROFILE_DIR.mkdir(exist_ok=True)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def parse_results_html(html: str, patente: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", id="tbl-results")
    if table is None:
        raise ValueError("No se encontró la tabla #tbl-results.")

    data_map: dict[str, str] = {}
    for tr in table.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 2:
            continue
        label_tag = tds[0].find("b")
        if not label_tag:
            continue
        label = label_tag.get_text(strip=True).lower()
        value = tds[1].get_text(strip=True)
        if label and value and label not in data_map:
            data_map[label] = value

    marca, modelo, color = data_map.get("marca"), data_map.get("modelo"), data_map.get("color")
    if not all([marca, modelo, color]):
        raise ValueError(
            f"Datos incompletos. Marca={marca!r}, Modelo={modelo!r}, Color={color!r}"
        )

    return {
        "Patente": patente.upper(),
        "Marca": marca,
        "Modelo": modelo,
        "Color": color,
        "Fecha consulta": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def html_looks_valid(html: str | None) -> bool:
    return bool(html) and all(m in html for m in SUCCESS_MARKERS)


# ---------------------------------------------------------------------------
# Lógica común de navegación: rellenar y esperar resultados
# ---------------------------------------------------------------------------
def _do_search(page, patente: str, label: str) -> str:
    """Llena el formulario y espera la tabla. `page` debe ser una página ya
    abierta en el home y con el desafío de Cloudflare ya resuelto."""

    print(f"[{label}] Navegando al home...")
    page.goto(HOME_URL, wait_until="domcontentloaded", timeout=90_000)

    # Esperar a que el desafío de Cloudflare termine y aparezca el input.
    # Si Turnstile sigue activo, #inputTerm no estará accesible aún.
    print(f"[{label}] Esperando que cargue el formulario (puede tardar si hay Turnstile)...")
    page.wait_for_selector("#inputTerm", state="visible", timeout=90_000)
    # Pausa breve para que termine cualquier handler JS inicial
    page.wait_for_timeout(500)

    print(f"[{label}] Patente: {patente}. Llenando formulario...")
    page.fill("#inputTerm", patente)
    page.wait_for_timeout(200)

    # El click puede provocar navegación a /resultados O ser una llamada AJAX.
    # Cubrimos ambas con expect_navigation pero ignorando timeout si no navega.
    try:
        with page.expect_navigation(
            url=lambda u: RESULTS_PATH in u, timeout=15_000, wait_until="domcontentloaded"
        ):
            page.click("#searchBtn")
        print(f"[{label}] Navegó a: {page.url}")
    except Exception:
        # Si no hubo navegación, asumimos que la tabla se inyecta en la misma página
        print(f"[{label}] Sin navegación, esperando inyección de tabla en la página actual...")

    # Ahora sí esperamos la tabla. Damos tiempo extra porque algunos servidores tardan.
    print(f"[{label}] URL actual: {page.url}")
    try:
        page.wait_for_selector("table#tbl-results", state="attached", timeout=45_000)
    except Exception:
        # Diagnóstico antes de morir
        title = page.title()
        url = page.url
        body_snippet = page.evaluate("() => document.body.innerText.slice(0, 400)")
        print(f"[{label}] FALLA. Título='{title}', URL={url}")
        print(f"[{label}] Snippet del body:\n{body_snippet}")
        # Guardar screenshot para depurar
        shot = Path.cwd() / f"debug_{label}.png"
        try:
            page.screenshot(path=str(shot), full_page=True)
            print(f"[{label}] Screenshot guardado en {shot}")
        except Exception:
            pass
        raise

    # Espera adicional a que el contenido se renderice del todo
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        pass

    return page.content()


# ---------------------------------------------------------------------------
# Estrategia 1: patchright (recomendado contra Turnstile)
# ---------------------------------------------------------------------------
def fetch_with_patchright(patente: str, headless: bool = True) -> str | None:
    try:
        from patchright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        print("[patchright] No instalado. Saltando. (pip install patchright && patchright install chromium)")
        return None

    print(f"[patchright] Iniciando (headless={headless})...")
    try:
        with sync_playwright() as p:
            # patchright recomienda usar contexto persistente con Chrome real
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR / "patchright"),
                channel="chrome",            # usa el Chrome instalado del sistema si existe
                headless=headless,
                no_viewport=True,
                user_agent=USER_AGENT,
                locale="es-CL",
                timezone_id="America/Santiago",
            )
            page = context.pages[0] if context.pages else context.new_page()
            html = _do_search(page, patente, "patchright")
            context.close()
            return html
    except Exception as e:
        print(f"[patchright] Falló: {e}")
        return None


# ---------------------------------------------------------------------------
# Estrategia 2: Playwright estándar (headed por defecto, más fiable contra CF)
# ---------------------------------------------------------------------------
def fetch_with_playwright(patente: str, headless: bool = False) -> str | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("playwright no instalado: pip install playwright && playwright install chromium")

    try:
        from playwright_stealth import Stealth  # nueva API
        stealth_factory = Stealth()
    except ImportError:
        try:
            from playwright_stealth import stealth_sync  # API antigua
            stealth_factory = None
        except ImportError:
            stealth_sync = None
            stealth_factory = None

    print(f"[playwright] Iniciando (headless={headless})...")
    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR / "playwright"),
                headless=headless,
                channel="chrome",  # intentar usar Chrome real; si no, cae a chromium bundled
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--disable-features=IsolateOrigins,site-per-process",
                ],
                user_agent=USER_AGENT,
                viewport={"width": 1366, "height": 768},
                locale="es-CL",
                timezone_id="America/Santiago",
            )
            page = context.pages[0] if context.pages else context.new_page()

            # Aplicar stealth si está disponible
            if stealth_factory:
                stealth_factory.apply_stealth_sync(page)
            elif "stealth_sync" in dir():
                try:
                    stealth_sync(page)  # type: ignore
                except Exception:
                    pass

            html = _do_search(page, patente, f"pw-{'hl' if headless else 'hd'}")
            context.close()
            return html
    except Exception as e:
        print(f"[playwright] Falló: {e}")
        return None


# ---------------------------------------------------------------------------
# Orquestador
# ---------------------------------------------------------------------------
def consultar_patente(patente: str, force_headless: bool = False) -> dict:
    print(f"[INFO] Consultando patente: {patente}")
    t0 = time.time()

    attempts = []
    if force_headless:
        # Si el usuario fuerza headless, probamos patchright headless y luego playwright headless
        attempts.append(("patchright-headless", lambda: fetch_with_patchright(patente, headless=True)))
        attempts.append(("playwright-headless", lambda: fetch_with_playwright(patente, headless=True)))
    else:
        # Orden óptimo por velocidad/fiabilidad:
        # 1) patchright headless (rápido y suele pasar Turnstile)
        # 2) playwright HEADED (ventana visible, casi siempre pasa)
        # 3) playwright headless (último recurso)
        attempts.append(("patchright-headless", lambda: fetch_with_patchright(patente, headless=True)))
        attempts.append(("playwright-headed",   lambda: fetch_with_playwright(patente, headless=False)))
        attempts.append(("playwright-headless", lambda: fetch_with_playwright(patente, headless=True)))

    last_html = None
    for name, fn in attempts:
        print(f"\n[INFO] === Intento: {name} ===")
        try:
            html = fn()
        except Exception as e:
            print(f"[INFO] {name} lanzó excepción: {e}")
            continue
        if html_looks_valid(html):
            print(f"[INFO] {name} OK en {time.time()-t0:.1f}s")
            return parse_results_html(html, patente)
        else:
            last_html = html
            print(f"[INFO] {name} no devolvió HTML válido, probando siguiente...")

    raise RuntimeError(
        "No se pudo obtener la tabla de resultados con ninguna estrategia. "
        "Revisa los screenshots debug_*.png. Posibles causas: la patente no existe, "
        "Cloudflare Turnstile está bloqueando, o el sitio cambió."
    )


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    force_headless = "--headless" in flags

    if args:
        patente = args[0].strip().upper()
    else:
        patente = input("Ingrese patente (ej: AA1122): ").strip().upper()

    if not patente:
        print("[ERROR] Debes ingresar una patente.")
        sys.exit(1)

    resultado = consultar_patente(patente, force_headless=force_headless)
    print("\n" + "=" * 50)
    print(json.dumps(resultado, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()