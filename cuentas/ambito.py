"""Ámbito territorial de la petición: solo el superusuario consulta otras delegaciones.

Lee el perfil que el middleware carga de la base en cada petición (``request._perfil_siged``), el mismo
que usa ``cuentas.alcance``; sin perfil, no se ve ninguna delegación.
"""

from django.contrib import messages
from django.shortcuts import redirect

from cuentas.alcance import es_superusuario


def _perfil(request):
    return getattr(request, "_perfil_siged", None)


def delegacion_propia(request):
    perfil = _perfil(request)
    return perfil.delegacion.nombre.strip() if perfil is not None and perfil.delegacion_id else ""


def denegar_otra_delegacion(request, nombre):
    """Redirige al panel si ``nombre`` es una delegación distinta de la propia.

    El superusuario no tiene esta restricción. Un nombre vacío no se niega:
    la vista puede aplicar su filtro por defecto.
    """
    if es_superusuario(_perfil(request)):
        return None
    pedida = (nombre or "").strip()
    # Sin delegación propia, un perfil que no es superusuario no consulta ninguna delegación.
    if pedida and pedida != delegacion_propia(request):
        messages.error(request, "No puede consultar otra delegación.")
        return redirect("inicio")
    return None


def limitar_a_delegacion(request, filas, clave="delegacion"):
    """Filas de la delegación propia; el superusuario ve todas (ISO 27002 8.3)."""
    if es_superusuario(_perfil(request)):
        return filas
    propia = delegacion_propia(request)
    return [fila for fila in filas if propia and (fila.get(clave) or "") == propia]


def delegacion_por_defecto(request, pedida, por_defecto=""):
    if pedida or es_superusuario(_perfil(request)):
        # Sin elección, el superusuario parte por su propia delegación (antes, una fija: «Rural»).
        return pedida or delegacion_propia(request) or por_defecto
    return delegacion_propia(request) or por_defecto
