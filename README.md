# Klipper-Spoolman-Sync

Integración y sincronización de información de filamentos entre **Klipper** y **Spoolman**.

Este proyecto proporciona un conjunto de scripts y macros para:
1.  **Analizar** el G-code en Klipper para detectar cambios de filamento definidos por el usuario.
2.  **Consultar** la API de Spoolman para obtener los detalles del filamento (nombre y material).
3.  **Enviar** notificaciones de cambio de filamento a Klipper a través de Moonraker, permitiendo la integración con macros personalizadas.
4.  **Caché local** para evitar consultas repetidas a Spoolman y reducir el delay en pausas.

## Requisitos

Para utilizar este proyecto, necesitarás:

*   Un entorno de impresión 3D basado en **Klipper** y **Moonraker**.
*   Una instancia de **Spoolman** en funcionamiento.
*   **Python 3** con las siguientes librerías:
    *   `requests`
    *   `configparser`

Puedes instalar las dependencias de Python con el siguiente comando:

```bash
pip install -r requirements.txt
```

## Instalación y Configuración

### 1. Clonar el Repositorio

Clona este repositorio en tu máquina Klipper (por ejemplo, en `/home/pi/`):

```bash
git clone https://github.com/joseto1298/Klipper-Spoolman-Sync.git
cd Klipper-Spoolman-Sync
```

### 2. Crea y activa el entorno virtual e instala dependencias:
```ini
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configuración (`config.ini`)

Edita el archivo `config.ini` para que coincida con tu configuración local:

```ini
[Spoolman]
SPOOLMAN_URL = http://<IP_SPOOLMAN>:<PUERTO>/api/v1/filament/

[Klipper]
GCODE_PATH = /home/pi/printer_data/gcodes/

[Moonraker]
MOONRAKER_URL = http://<IP_MOONRAKER>:<PUERTO>/
```

| Sección | Clave | Descripción |
| :--- | :--- | :--- |
| `[Spoolman]` | `SPOOLMAN_URL` | URL base de la API de Spoolman para filamentos. **Asegúrate de que termina en `/filament/`**. |
| `[Klipper]` | `GCODE_PATH` | Ruta absoluta donde Klipper guarda los archivos G-code. |
| `[Moonraker]` | `MOONRAKER_URL` | URL base de la API de Moonraker. **Asegúrate de que termina en `/`**. (También se acepta `MOONRAKER_BASE_URL` como alias). |

### 4. Macros de Klipper y shell_command (`klipper_macros-shell_command.cfg`)

Copia el contenido del archivo `klipper_macros.cfg` y añádelo a tu archivo de configuración de Klipper (por ejemplo, `printer.cfg`).

Este archivo contiene las siguientes macros:

| Macro | Descripción |
| :--- | :--- |
| `_FILAMENT_INFO` | Macro que recibe la información del filamento (ID, Nombre, Material) desde `filamentNotice.py`. **Aquí es donde puedes añadir lógica personalizada**, como enviar notificaciones a Telegram o Discord, o actualizar una pantalla. |
| `_FILAMENT_LIST` | Macro que ejecuta el shell_command `FILAMENT_LIST` mandado los datos necesarios. |
| `_START_FILAMENT_CHECK` | Macro que llama al comando Klipper `CHECK_START_FILAMENT` (extra `filamentCheck.py`) al principio de `START_PRINT` para comparar el filamento requerido con el carrete activo. |
| `_START_FILAMENT_MISMATCH` | Macro que recibe `REQUIRED`/`ACTIVE`/`REQUIRED_INFO`/`ACTIVE_INFO`, avisa por consola/Telegram, marca `start_invalid=True` y cancela con `CANCEL_PRINT`. |
| `CLEAR_FILAMENT_CACHE` | Macro que ejecuta el shell_command `CLEAR_FILAMENT_CACHE` para limpiar la caché de filamentos. |

| shell_command | Descripción |
| :--- | :--- |
| `FILAMENT_LIST` | Ejecuta el script filamentList.py para analizar el G-code en busca de IDs de filamento. |
| `FILAMENT_NOTICE` | Ejecuta el script filamentNotice.py para consultar un ID de filamento y enviar la info a Klipper. |
| `CLEAR_FILAMENT_CACHE` | Ejecuta el script clearCache.py para eliminar la caché de filamentos. |

### 5. Integración con el Slicer

Para que el sistema funcione, debes añadir un comando de cambio de filamento en tu *slicer* (por ejemplo, PrusaSlicer o Cura) que incluya el ID del filamento de Spoolman.

El comando debe tener el formato:

```gcode
ASSERT_ACTIVE_FILAMENT ID=<ID_DE_SPOOLMAN>
```

**Ejemplo:** Si el filamento que vas a usar tiene el ID `123` en Spoolman, el comando en el G-code debe ser:

```gcode
ASSERT_ACTIVE_FILAMENT ID=123
```
### 6. Integración con moonraker

Añadir en el fichero moonraker.conf o ejecutar el siguiente comando:

```ini
[update_manager Klipper-Spoolman-Sync]
type: git_repo
primary_branch: main
path: /home/pi/Klipper-Spoolman-Sync
origin: https://github.com/joseto1298/Klipper-Spoolman-Sync.git
virtualenv: /home/pi/Klipper-Spoolman-Sync/venv
requirements: /home/pi/Klipper-Spoolman-Sync/requirements.txt
managed_services: klipper
```

También puedes copiar el archivo `moonraker.conf` incluido en este repositorio.

## Uso

### 1. Mostrar la Secuencia de Filamentos

Añádir la macro `_FILAMENT_LIST`en el g-code de incio para ver la secuencia de filamentos que se utilizarán en el trabajo de impresión:

```gcode
_FILAMENT_LIST 
```

El script `filamentList.py` analizará el G-code y mostrará en la consola de Klipper la lista de filamentos requeridos, consultando sus nombres y materiales en Spoolman.


### 1b. Comprobar el filamento antes de `START_PRINT`

`_START_FILAMENT_CHECK` debe llamarse al principio de `START_PRINT`, después de `_START_VALIDATE` (sensor/boquilla) y antes de `_START_HOME` (home, calor, purga y malla):

```gcode
_START_VALIDATE NOZZLE={gcode_nozzle}
_START_FILAMENT_CHECK
_START_HOME BEDTEMP={bed_temperature} NOZZLETEMP={nozzle_temperature}
```

`filamentCheck.py` es ahora un **extra de Klipper** que registra el comando `CHECK_START_FILAMENT`:

1. Lee el G-code activo (`print_stats.filename` + `GCODE_PATH`), ignora comentarios y extrae el **primer** `ASSERT_ACTIVE_FILAMENT ID=...` y la secuencia completa de filamentos.
2. Lee directamente `save_variables` de Klipper (`active_filament_id`, `active_spool_id`, nombre y material del carrete activo) y la caché local `filament_cache.json`.
3. Si el primer ID requerido coincide, **no imprime nada en consola** (solo deja traza en `klippy.log`) y deja continuar.
4. Si no coincide (o no hay carrete activo), llama directamente a la macro `_START_FILAMENT_MISMATCH`, que avisa por consola/Telegram, marca `start_invalid=True` y ejecuta `CANCEL_PRINT` de forma síncrona. No depende de `klipper-cancel-early`: la cancelación se aplica dentro del propio `START_PRINT`, por lo que no se hace home, no se calienta, no se purga ni se mide malla.
5. En impresiones multifilamento valida el primero al arrancar; los cambios posteriores siguen cubiertos por `ASSERT_ACTIVE_FILAMENT`.

Si el G-code no contiene `ASSERT_ACTIVE_FILAMENT`, deja una traza en el log pero no bloquea la impresión.

#### Carga como extra de Klipper

`filamentCheck.py` vive en este repo y se enlaza en `klippy/extras/`:

```bash
ln -s /home/pi/Klipper-Spoolman-Sync/filamentCheck.py ~/klipper/klippy/extras/filament_check.py
```

Y se añade en `printer.cfg`:

```ini
[filament_check]
# opcionales:
# gcode_path: /home/pi/printer_data/gcodes
# cache_file: /home/pi/Klipper-Spoolman-Sync/filament_cache.json
```

Con esto `CHECK_START_FILAMENT` y la macro `_START_FILAMENT_CHECK` quedan disponibles sin shell_command ni `klipper-cancel-early`.

### 2. Notificar un Cambio de Filamento

Cuando Klipper necesite cambiar de filamento (por ejemplo, `M600`), debes llamar a la shell_command `FILAMENT_NOTICE` con el ID del filamento:

```gcode
RUN_SHELL_COMMAND CMD=FILAMENT_NOTICE PARAMS="{id}"
```

Esta shell_command ejecutará `filamentNotice.py`, que:
1.  Consulta Spoolman para obtener el nombre y material del filamento (o carga desde caché local).
2.  Llama a la macro `_FILAMENT_INFO` en Klipper con los datos obtenidos.

**Nota:** Se pueden usar ambos sistemas o uno solo dependiendo de las necesidades.

### 3. Limpiar Caché de Filamentos

Si has actualizado información de filamentos en Spoolman y necesitas forzar una actualización:

```gcode
CLEAR_FILAMENT_CACHE
```

Esto eliminará la caché local (`filament_cache.json`) y la próxima consulta volverá a consultar Spoolman.

## Cómo Funciona

### Flujo del Sistema

```
┌─────────────────────────────────────────────────────────┐
│                    INICIO DE IMPRESIÓN                   │
└─────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  1. Slicer ejecuta: _FILAMENT_LIST                      │
│     → filamentList.py analiza el G-code                 │
│     → Busca comandos ASSERT_ACTIVE_FILAMENT ID=XX       │
│     → Consulta Spoolman (o caché) por cada ID           │
│     → Muestra en consola: "PLA eSun, PETG Prusa..."    │
└─────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  2. Durante la impresión, Klipper detecta cambio        │
│     → Ejecuta: FILAMENT_NOTICE PARAMS="123"            │
│     → filamentNotice.py recibe ID 123                  │
│     → ¿Está en filament_cache.json?                    │
│         NO → Consulta Spoolman → Guarda en caché       │
│         SÍ → Lee del JSON (instantáneo)                │
│     → Envía a Moonraker: _FILAMENT_INFO ID=123 NAME=..│
└─────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│  3. Klipper ejecuta macro _FILAMENT_INFO                │
│     → M117 REQUERIDO: PLA eSun                         │
│     → RESPOND MSG="Atención: Se requiere ID 123..."    │
│     → (Aquí puedes añadir Telegram, Discord, etc.)      │
└─────────────────────────────────────────────────────────┘
```

### Caché Local

El sistema utiliza un archivo `filament_cache.json` para almacenar los datos de filamentos consultados previamente:

| Escenario | Comportamiento |
| :--- | :--- |
| Primera consulta de un filamento | HTTP a Spoolman → Guarda en JSON → Delay ~2-3s |
| Consultas siguientes del mismo filamento | Lee del JSON → Sin delay |
| Tras ejecutar `CLEAR_FILAMENT_CACHE` | Elimina JSON → Vuelve a consultar Spoolman |

**Ejemplo de caché:**
```json
{
  "123": {"name": "PLA eSun", "material": "PLA", "vendor": "eSun"},
  "456": {"name": "PETG Prusa", "material": "PETG", "vendor": "Prusa"}
}
```

## Estructura del Proyecto

| Archivo | Descripción |
| :--- | :--- |
| `config.ini` | Archivo de configuración para las URLs de Spoolman, Klipper y Moonraker. |
| `requirements.txt` | Dependencias de Python (`requests`, `configparser`). |
| `filamentList.py` | Script para analizar un archivo G-code y listar la secuencia de filamentos requeridos. Incluye caché local. |
| `filamentNotice.py` | Script para consultar Spoolman y enviar la información del filamento a Klipper a través de Moonraker. Incluye caché local. |
| `clearCache.py` | Script para eliminar la caché de filamentos y forzar consultas frescas a Spoolman. |
| `moonraker.conf` | Configuración de Moonraker para integrar el proyecto con el update_manager. |
| `klipper_macros-shell_command.cfg` | Macros de Klipper (`_FILAMENT_LIST`, `_FILAMENT_INFO`, `CLEAR_FILAMENT_CACHE`) y shell_command (`FILAMENT_LIST`, `FILAMENT_NOTICE`, `CLEAR_FILAMENT_CACHE`) para la integración. |

## Contribución

Siéntete libre de abrir *issues* o enviar *pull requests* para mejorar la funcionalidad o la documentación.

## Licencia

MIT License


## Scripts incluidos

| Script | Función |
| :--- | :--- |
| `filamentList.py` | Lista los filamentos requeridos por el G-code (`ASSERT_ACTIVE_FILAMENT`). |
| `filamentCheck.py` | Extra de Klipper (`[filament_check]`): comprueba el primer filamento requerido contra `active_filament_id`; si no coincide, llama a la macro `_START_FILAMENT_MISMATCH`. |
| `filamentNotice.py` | Consulta Spoolman y envía `_FILAMENT_INFO` a Klipper vía Moonraker. |
| `clearCache.py` | Borra `filament_cache.json`. |
