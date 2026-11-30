"""Persistencia JSON local para el mockup (sin MySQL ni APIs de negocio)."""

import json
import logging
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)


def ruta_data(nombre_archivo):
    return Path(settings.BASE_DIR) / "data" / nombre_archivo


def cargar_json_seguro(nombre_archivo, fallback=None):
    if fallback is None:
        fallback = []
    ruta = ruta_data(nombre_archivo)
    try:
        with open(ruta, "r", encoding="utf-8") as archivo:
            return json.load(archivo)
    except FileNotFoundError:
        logger.error("Archivo no encontrado: %s", ruta)
        return fallback
    except json.JSONDecodeError as err:
        logger.error("Error al decodificar JSON %s: %s", nombre_archivo, err)
        return fallback
    except OSError as err:
        logger.error("Error inesperado en %s: %s", nombre_archivo, err)
        return fallback
