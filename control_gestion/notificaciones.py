"""Bandeja de notificaciones del usuario (avisos automáticos y leídos en la sesión)."""

from django.contrib import messages
from django.shortcuts import redirect, render

from config.context_processors import _enlace_seguro, _notificaciones_base
from cuentas.auth import requerir_modulo


def notificaciones_view(request):
    bloqueo = requerir_modulo(request, "notificaciones")
    if bloqueo:
        return bloqueo
    perfil = getattr(request, "_perfil_siged", None)
    leidas = set(request.session.get("notificaciones_leidas") or [])
    if request.method == "POST":
        accion = (request.POST.get("accion") or "").strip()
        if accion == "leer_todas":
            ids = [item.get("id") for item in _notificaciones_base(perfil) if item.get("id")]
            request.session["notificaciones_leidas"] = ids
            messages.success(request, "Todas las notificaciones se marcaron como leídas.")
        else:
            notif_id = (request.POST.get("id") or "").strip()
            if notif_id:
                leidas.add(notif_id)
                request.session["notificaciones_leidas"] = list(leidas)
                messages.info(request, "Notificación marcada como leída.")
        return redirect("notificaciones")

    items = []
    for item in _notificaciones_base(perfil):
        copia = dict(item)
        copia["leida"] = copia.get("id") in leidas
        copia["enlace"] = _enlace_seguro(copia.get("enlace"))  # nunca javascript: ni sitios externos
        items.append(copia)
    contexto = {
        "notificaciones": items,
        "total": len(items),
        "total_pendientes": sum(1 for item in items if not item["leida"]),
    }
    return render(request, "control_gestion/notificaciones.html", contexto)
