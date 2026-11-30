"""Compromisos con el ciudadano: ficha, evidencia, alta/edición y anulación."""
from datetime import datetime

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_safe
from django.utils import timezone

from control_gestion.consultas import (
    compromiso_a_dict,
    queryset_compromisos,
)
from control_gestion.models import Compromiso
from control_gestion.views import ESTADOS_TUBO
from cuentas.auth import requerir_modulo
from cuentas.models import Delegacion, Funcionario
from cuentas.servicios import nombres_delegaciones, siguiente_codigo
from requerimientos.models import Vecino


def _parse_fecha(valor):
    try:
        return datetime.strptime(str(valor), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@require_safe
def compromiso_detalle_view(request, id_compromiso):
    from cuentas.alcance import en_alcance, perfil_acceso
    perfil, error = perfil_acceso(request, 'compromisos')
    if error is not None:
        return error
    compromiso = get_object_or_404(en_alcance(queryset_compromisos(), perfil), codigo=id_compromiso)
    desde_tubo = request.GET.get('vista') == 'tarjetas'
    volver = reverse('tubo_cartas' if desde_tubo else 'tubo_trabajo')
    filtros = request.GET.copy()
    for key in set(filtros) - {'q', 'delegacion', 'estado', 'page', 'per_page'}:
        filtros.pop(key, None)
    if filtros:
        volver += '?' + filtros.urlencode()
    return render(request, 'control_gestion/compromiso_detalle.html', {
        'compromiso': compromiso_a_dict(compromiso), 'volver': volver, 'desde_tubo': desde_tubo,
        'estado': compromiso.get_estado_display(), 'origen': compromiso.get_origen_display(),
        'evidencias': compromiso.evidencias.select_related('subido_por'),
    })


def evidencia_compromiso_view(request, pk):
    """Archivo de evidencia de un compromiso, con el mismo alcance por delegación que la ficha."""
    from django.http import Http404
    from control_gestion.models import EvidenciaCompromiso
    from cuentas.alcance import en_alcance, perfil_acceso
    perfil, error = perfil_acceso(request, 'compromisos')
    if error is not None:
        return error
    e = EvidenciaCompromiso.objects.select_related('compromiso').filter(pk=pk).first()
    if e is None or not en_alcance(Compromiso.objects.filter(pk=e.compromiso_id), perfil).exists():
        raise Http404('Sin evidencia')
    from control_gestion.evidencias import servir_archivo
    return servir_archivo(e.archivo)


def compromiso_form_view(request, id_compromiso=None):
    bloqueo = requerir_modulo(request, "compromisos")
    if bloqueo:
        return bloqueo
    from cuentas.alcance import en_alcance, perfil_acceso
    perfil, error = perfil_acceso(request, 'compromisos')
    if error is not None: return error
    disponibles = en_alcance(Funcionario.objects.select_related('delegacion'), perfil)
    actual = None
    if id_compromiso:
        actual = get_object_or_404(
            en_alcance(Compromiso.objects.select_related("vecino", "funcionario", "delegacion"), perfil),
            codigo=id_compromiso,
        )
    errores = {}
    valores = compromiso_a_dict(actual) if actual else {}
    if request.method == "POST":
        valores = {
            "descripcion": (request.POST.get("descripcion") or "").strip(),
            "vecino": (request.POST.get("vecino") or "").strip(),
            "id_funcionario": (request.POST.get("id_funcionario") or "").strip(),
            "delegacion": (request.POST.get("delegacion") or "").strip(),
            "fecha_compromiso": (request.POST.get("fecha_compromiso") or "").strip(),
            "estado": (request.POST.get("estado") or "").strip().upper(),
        }
        for campo in ('territorio','apoyo','observaciones'):
            valores[campo] = request.POST.get(campo,'').strip()
        valores['origen'] = request.POST.get('origen','EXT')
        if valores['origen'] not in ('INT','EXT'):
            errores['origen'] = 'Seleccione Interno o Externo.'
        for campo, limite in (('territorio',150),('apoyo',200),('observaciones',5000)):
            if len(valores[campo]) > limite:
                errores[campo] = f'El máximo permitido es {limite} caracteres.'
        if len(valores["descripcion"]) < 10:
            errores["descripcion"] = "Describa el compromiso (mínimo 10 caracteres)."
        # La marca «(ficticio)» que se muestra en pantalla no es parte del nombre guardado.
        valores["vecino"] = " ".join(valores["vecino"].replace("(ficticio)", "").split())
        mismo_vecino = bool(actual) and valores["vecino"].casefold() == actual.vecino.nombre.casefold()
        if len(valores["vecino"]) < 3:
            errores["vecino"] = "Indique el vecino u organización (mínimo 3 caracteres)."
        elif not mismo_vecino and ("(" in valores["vecino"] or ")" in valores["vecino"]):
            errores["vecino"] = "No use paréntesis en el nombre del vecino u organización."
        funcionario = disponibles.filter(codigo=valores["id_funcionario"]).first()
        if funcionario is None:
            errores["id_funcionario"] = "Seleccione el funcionario responsable."
        elif funcionario.delegacion_id:
            # La delegación es la del responsable: no se pide elegirla por separado.
            valores["delegacion"] = funcionario.delegacion.nombre
        if valores["delegacion"] not in nombres_delegaciones():
            errores["delegacion"] = "Seleccione la delegación."
        fecha = _parse_fecha(valores["fecha_compromiso"])
        if not fecha:
            errores["fecha_compromiso"] = "Ingrese una fecha de compromiso válida."
        if valores["estado"] not in ESTADOS_TUBO:
            errores["estado"] = "Seleccione un estado del tubo de trabajo."
        if errores:
            messages.error(request, "Hay errores de validación en el compromiso. Revise los campos marcados.")
        else:
            delegacion, _ = Delegacion.objects.get_or_create(
                nombre=valores["delegacion"], defaults={"comuna": "La Serena"}
            )
            if mismo_vecino:
                vecino = actual.vecino  # editar sin cambiar el vecino no crea uno nuevo
            else:
                vecino = (Vecino.objects.filter(nombre__iexact=valores["vecino"], delegacion=delegacion).first()
                          or Vecino.objects.create(nombre=valores["vecino"], delegacion=delegacion))
            if actual:
                estado_anterior, obs_anterior = actual.estado, actual.observaciones
                actual.descripcion = valores["descripcion"]
                actual.vecino = vecino
                actual.funcionario = funcionario
                actual.delegacion = delegacion
                actual.fecha_compromiso = fecha
                actual.estado = valores["estado"]
                for campo in ('origen','territorio','apoyo','observaciones'):
                    setattr(actual,campo,valores[campo])
                actual.save()
                if (estado_anterior, obs_anterior) != (actual.estado, actual.observaciones):
                    from control_gestion.models import CambioCompromiso
                    CambioCompromiso.objects.create(
                        compromiso=actual, autor=request.user, estado_anterior=estado_anterior,
                        estado_nuevo=actual.estado, observacion_anterior=obs_anterior,
                        observacion_nueva=actual.observaciones)
                messages.success(request, f"Compromiso {id_compromiso} actualizado.")
            else:
                codigo = siguiente_codigo(Compromiso, "codigo", "TUB-", 3)
                Compromiso.objects.create(
                    codigo=codigo,
                    descripcion=valores["descripcion"],
                    vecino=vecino,
                    funcionario=funcionario,
                    delegacion=delegacion,
                    fecha_ingreso=timezone.localdate(),
                    fecha_compromiso=fecha,
                    estado=valores["estado"],
                    **{campo:valores[campo] for campo in ('origen','territorio','apoyo','observaciones')},
                )
                messages.success(request, f"Compromiso {codigo} registrado en la agenda colectiva.")
            # Vuelve a la vista desde la que se abrió (Tabla o Kanban/tubo de cartas).
            return redirect("tubo_cartas" if request.GET.get("vista") == "tarjetas" else "tubo_trabajo")
    contexto = {
        "valores": valores,
        "errores": errores,
        "estados": ESTADOS_TUBO,
        "delegaciones": nombres_delegaciones(),
        "funcionarios": [{"id_funcionario": f.codigo, "nombre": f.nombre, "delegacion": f.delegacion.nombre} for f in disponibles],
        "modo_edicion": bool(actual),
        "id_compromiso": id_compromiso,
    }
    return render(request, "control_gestion/compromiso_form.html", contexto)


def compromiso_eliminar_view(request, id_compromiso):
    bloqueo = requerir_modulo(request, "compromisos")
    if bloqueo:
        return bloqueo
    from cuentas.alcance import en_alcance, perfil_acceso
    perfil,error=perfil_acceso(request,'compromisos')
    if error is not None:return error
    actual = get_object_or_404(
        en_alcance(Compromiso.objects.select_related("vecino", "funcionario", "delegacion"),perfil),
        codigo=id_compromiso,
    )
    if request.method == "POST":
        # Se anula, no se borra: el historial de cambios y las evidencias quedan como respaldo.
        from django.db import transaction
        from django.utils import timezone
        from control_gestion.models import CambioCompromiso
        with transaction.atomic():
            CambioCompromiso.objects.create(compromiso=actual, autor=request.user, estado_anterior=actual.estado,
                                            estado_nuevo="ANULADO", observacion_anterior=actual.observaciones,
                                            observacion_nueva=actual.observaciones)
            Compromiso.todos.filter(pk=actual.pk).update(anulado_en=timezone.now())
        messages.success(request, f"Compromiso {id_compromiso} anulado. Su historial y evidencias se conservan.")
        return redirect("tubo_trabajo")
    return render(
        request,
        "control_gestion/compromiso_eliminar.html",
        {"compromiso": compromiso_a_dict(actual)},
    )
