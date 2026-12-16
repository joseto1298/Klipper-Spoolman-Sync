#!/home/pi/Klipper-Spoolman-Sync/venv/bin/python3
# -*- coding: utf-8 -*-

"""Comprueba al arrancar que el filamento requerido por el G-code coincide
con el carrete activo de la maquina (active_filament_id en Klipper/Spoolman).

Se invoca desde la macro _START_FILAMENT_CHECK (antes de _START_HOME) mediante
el shell command FILAMENT_CHECK. Si no coincide, avisa por consola/Telegram y
dispara /printer/print/cancel; con cancel_early.py instalado, Klipper marca
print_stats.state=cancelled de inmediato y START_PRINT se salta home, calor,
purga y malla.
"""

import configparser
import json
import os
import re
import sys
import threading
import time

import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.ini")
CACHE_FILE = "filament_cache.json"
ASSERT_RE = re.compile(r"\bASSERT_ACTIVE_FILAMENT\s+ID=(\d+)")
HTTP_TIMEOUT = 5


def load_config():
    config = configparser.ConfigParser()
    config.read(CONFIG_PATH)
    try:
        spoolman_url = config.get("Spoolman", "SPOOLMAN_URL")
        gcode_path = config.get(
            "Klipper", "GCODE_PATH", fallback="/home/pi/printer_data/gcodes/"
        )
        moonraker_url = config.get("Moonraker", "MOONRAKER_URL", fallback=None)
        if not moonraker_url:
            moonraker_url = config.get(
                "Moonraker", "MOONRAKER_BASE_URL", fallback="http://127.0.0.1:7125/"
            )
        return spoolman_url, gcode_path, moonraker_url
    except Exception:
        return None, "/home/pi/printer_data/gcodes/", "http://127.0.0.1:7125/"


def load_cache():
    path = os.path.join(BASE_DIR, CACHE_FILE)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {}
    return {}


def save_cache(cache):
    path = os.path.join(BASE_DIR, CACHE_FILE)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=2)


def get_filament_info(fid, spoolman_url):
    cache = load_cache()
    key = str(fid)
    if key in cache:
        data = cache[key]
        return (
            f"{data.get('vendor', '')} {data.get('name', '???')} "
            f"({data.get('material', '???')})"
        ).strip()

    if spoolman_url:
        try:
            resp = requests.get(f"{spoolman_url}{fid}", timeout=3)
            if resp.status_code == 200:
                data = resp.json()
                vendor = (data.get("vendor") or {}).get("name", "")
                name = data.get("name", "???")
                material = data.get("material", "???")
                cache[key] = {
                    "name": name,
                    "material": material,
                    "vendor": vendor,
                }
                save_cache(cache)
                return f"{vendor} {name} ({material})".strip()
        except Exception:
            pass
    return f"ID {fid} (Desconocido)"


def parse_gcode(filepath):
    ids_unicos = []
    secuencia = []
    ultimo_id = None
    with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            code = line.split(";", 1)[0]
            match = ASSERT_RE.search(code)
            if not match:
                continue
            fid = int(match.group(1))
            if fid not in ids_unicos:
                ids_unicos.append(fid)
            if fid != ultimo_id:
                secuencia.append(fid)
                ultimo_id = fid
    return ids_unicos, secuencia


def get_machine_filament(moonraker_url):
    base = moonraker_url.rstrip("/")
    url = base + "/printer/objects/query?save_variables&print_stats"
    resp = requests.get(url, timeout=HTTP_TIMEOUT)
    resp.raise_for_status()
    status = resp.json().get("result", {}).get("status", {})
    variables = status.get("save_variables", {}).get("variables", {})

    def as_int(key):
        try:
            return int(variables.get(key, 0) or 0)
        except (TypeError, ValueError):
            return 0

    return {
        "active_filament_id": as_int("active_filament_id"),
        "active_spool_id": as_int("active_spool_id"),
        "active_spool_name": str(variables.get("active_spool_name", "") or ""),
        "active_spool_material": str(
            variables.get("active_spool_material", "") or ""
        ),
    }


def cancel_print(moonraker_url):
    base = moonraker_url.rstrip("/")
    cancel_url = base + "/printer/print/cancel"

    def _fire():
        try:
            requests.post(cancel_url, timeout=10)
        except Exception:
            pass

    threading.Thread(target=_fire, daemon=True).start()

    deadline = time.time() + 2.0
    while time.time() < deadline:
        try:
            resp = requests.get(
                base + "/printer/objects/query?print_stats", timeout=0.5
            )
            state = (
                resp.json()
                .get("result", {})
                .get("status", {})
                .get("print_stats", {})
                .get("state")
            )
            if state == "cancelled":
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def main():
    if len(sys.argv) < 2:
        print("Uso: filamentCheck.py <archivo.gcode>")
        return 0

    spoolman_url, gcode_path, moonraker_url = load_config()
    filename = sys.argv[1].strip().strip('"')
    filepath = (
        filename if os.path.isabs(filename) else os.path.join(gcode_path, filename)
    )
    if not os.path.exists(filepath):
        print(f"❌ CHECK_FILAMENTO: no existe {filepath}")
        return 0

    ids, secuencia = parse_gcode(filepath)
    if not ids:
        print(
            "⚠️ CHECK_FILAMENTO: el G-code no declara ASSERT_ACTIVE_FILAMENT; "
            "no se puede validar el filamento."
        )
        return 0

    try:
        maquina = get_machine_filament(moonraker_url)
    except Exception as exc:
        print(f"❌ CHECK_FILAMENTO: no pude consultar Moonraker: {exc}")
        if cancel_print(moonraker_url):
            print("🛑 Impresión cancelada antes de START_PRINT.")
        return 0

    requerido = ids[0]
    activo_id = maquina["active_filament_id"]
    if activo_id > 0:
        activo_txt = (
            f"ID {activo_id} — {maquina['active_spool_material']} "
            f"{maquina['active_spool_name']}"
        ).strip()
    else:
        activo_txt = "ninguno (sin carrete activo en Spoolman)"

    info_requerido = get_filament_info(requerido, spoolman_url)
    secuencia_txt = ", ".join(f"ID {i}" for i in ids)

    if activo_id <= 0 or requerido != activo_id:
        print(
            "🚫 CHECK_FILAMENTO: el filamento requerido no coincide con el "
            "carrete activo de la máquina."
        )
        print(f"   Requerido: ID {requerido} ({info_requerido})")
        print(f"   Activo:    {activo_txt}")
        print(f"   Filamentos en el G-code: {secuencia_txt}")
        if len(secuencia) > 1:
            print(f"   Cambios de filamento previstos: {len(secuencia) - 1}")
        print(
            "   Activa el carrete correcto en Spoolman/Mainsail y vuelve a "
            "lanzar la impresión."
        )
        if cancel_print(moonraker_url):
            print(
                "🛑 Impresión cancelada antes de START_PRINT, sin hacer home "
                "ni calentar."
            )
        else:
            print(
                "⚠️ No se pudo confirmar la cancelación temprana "
                "(¿falta klipper-cancel-early?)."
            )
        return 0

    print(
        f"✅ CHECK_FILAMENTO: ID {requerido} ({info_requerido}) coincide con "
        f"el carrete activo ({activo_txt})."
    )
    if len(ids) > 1:
        print(
            f"ℹ️ El G-code requiere {len(ids)} filamentos: {secuencia_txt}; "
            f"cambios previstos: {len(secuencia) - 1}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
