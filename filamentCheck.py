# -*- coding: utf-8 -*-
"""Extra de Klipper: comprueba al arrancar que el filamento requerido por el
G-code coincide con el carrete activo de la maquina (active_filament_id).

Se carga como extra desde klippy/extras/filament_check.py (symlink a este
fichero del repo Klipper-Spoolman-Sync) con la seccion [filament_check] en
printer.cfg. Registra el comando G-code CHECK_START_FILAMENT, que usa la macro
_START_FILAMENT_CHECK al principio de START_PRINT (antes de _START_HOME).

- Si coincide: no imprime nada en consola; solo deja traza en klippy.log.
- Si no coincide (o no hay carrete activo): llama directamente a la macro
  _START_FILAMENT_MISMATCH, que avisa (consola/Telegram) y cancela con
  CANCEL_PRINT de forma sincrona. No depende de klipper-cancel-early.
- No usa HTTP ni requests: lee el G-code activo, save_variables de Klipper y la
  cache local filament_cache.json.
"""

import json
import logging
import os
import re

ASSERT_RE = re.compile(r"\bASSERT_ACTIVE_FILAMENT\s+ID=(\d+)")
DEFAULT_GCODE_PATH = "/home/pi/printer_data/gcodes"
DEFAULT_CACHE_FILE = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "filament_cache.json"
)


class FilamentCheck:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object("gcode")
        self.gcode_path = os.path.expanduser(
            config.get("gcode_path", DEFAULT_GCODE_PATH)
        )
        self.cache_file = os.path.expanduser(
            config.get("cache_file", DEFAULT_CACHE_FILE)
        )
        self.gcode.register_command(
            "CHECK_START_FILAMENT",
            self.cmd_CHECK_START_FILAMENT,
            desc=self.cmd_CHECK_START_FILAMENT_help,
        )

    cmd_CHECK_START_FILAMENT_help = (
        "Valida el primer filamento del G-code activo contra active_filament_id"
    )

    def _filament_info(self, fid):
        try:
            with open(self.cache_file, "r", encoding="utf-8") as fh:
                cache = json.load(fh)
            data = cache.get(str(fid))
            if data:
                return (
                    f"{data.get('vendor', '')} {data.get('name', '???')} "
                    f"({data.get('material', '???')})"
                ).strip()
        except Exception:
            pass
        return "Desconocido"

    @staticmethod
    def _parse_gcode(filepath):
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

    @staticmethod
    def _quote(value):
        text = str(value).replace('"', "'").replace("\r", " ").replace("\n", " ")
        return f'"{text}"'

    def cmd_CHECK_START_FILAMENT(self, gcmd):
        eventtime = self.reactor.monotonic()
        print_stats = self.printer.lookup_object("print_stats", None)
        if print_stats is None:
            logging.error("filament_check: print_stats no disponible")
            return
        filename = (print_stats.get_status(eventtime).get("filename") or "").strip()
        if not filename:
            logging.info("filament_check: sin archivo de impresion activo; no se valida")
            return

        filename = filename.strip('"')
        filepath = (
            filename
            if os.path.isabs(filename)
            else os.path.join(self.gcode_path, filename)
        )
        if not os.path.exists(filepath):
            logging.error("filament_check: no existe el G-code %s", filepath)
            return

        try:
            ids, secuencia = self._parse_gcode(filepath)
        except Exception:
            logging.exception("filament_check: no pude leer %s", filepath)
            return

        if not ids:
            logging.info(
                "filament_check: %s sin ASSERT_ACTIVE_FILAMENT; no se valida",
                filename,
            )
            return

        save_vars = self.printer.lookup_object("save_variables", None)
        if save_vars is None:
            logging.error("filament_check: save_variables no disponible")
            return
        variables = save_vars.get_status(eventtime).get("variables", {})

        def as_int(key):
            try:
                return int(variables.get(key, 0) or 0)
            except (TypeError, ValueError):
                return 0

        requerido = ids[0]
        activo_id = as_int("active_filament_id")
        activo_info = (
            f"{variables.get('active_spool_material', '')} "
            f"{variables.get('active_spool_name', '')}"
        ).strip()
        if activo_id <= 0:
            activo_info = "sin carrete activo"
        requerido_info = self._filament_info(requerido)
        secuencia_txt = ", ".join(f"ID {i}" for i in ids)
        logging.info(
            "filament_check: requerido=%d activo=%d secuencia=%s",
            requerido,
            activo_id,
            secuencia_txt,
        )

        if activo_id <= 0 or requerido != activo_id:
            logging.info(
                "filament_check: conflicto requerido=%d activo=%d; llamando a "
                "_START_FILAMENT_MISMATCH",
                requerido,
                activo_id,
            )
            script = (
                "_START_FILAMENT_MISMATCH "
                f"REQUIRED={requerido} "
                f"ACTIVE={activo_id} "
                f"REQUIRED_INFO={self._quote(requerido_info)} "
                f"ACTIVE_INFO={self._quote(activo_info)}"
            )
            try:
                self.gcode.run_script_from_command(script)
            except Exception:
                logging.exception(
                    "filament_check: fallo ejecutando _START_FILAMENT_MISMATCH"
                )
                self.gcode.run_script_from_command("CANCEL_PRINT")
            return

        logging.info(
            "filament_check: ID %d (%s) coincide con el carrete activo (%s)",
            requerido,
            requerido_info,
            activo_info,
        )


def load_config(config):
    return FilamentCheck(config)
