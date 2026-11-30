"""Calendario de la agenda colectiva (compromisos, actividades y eventos de organizaciones)."""
import calendar
from datetime import date

from django.shortcuts import render
from django.utils import timezone

from control_gestion.consultas import (
    queryset_actividades,
    queryset_compromisos,
)
from control_gestion.models import EventoAgenda
from cuentas.auth import requerir_modulo


def agenda_view(request):
    bloqueo = requerir_modulo(request, "agenda")
    if bloqueo:
        return bloqueo
    from cuentas.alcance import en_alcance, perfil_acceso
    perfil, error = perfil_acceso(request, 'agenda')
    if error is not None:
        return error
    from cuentas.auth import puede_ver
    puede_mover_compromisos = puede_ver(perfil, 'compromisos')
    puede_mover_agenda = request.user.has_perm('control_gestion.change_eventoagenda')
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get("anio") or hoy.year)
        mes = int(request.GET.get("mes") or hoy.month)
        if not 2 <= anio <= 9998 or not 1 <= mes <= 12:
            raise ValueError
    except (TypeError, ValueError):
        anio, mes = hoy.year, hoy.month
    vista = (request.GET.get("vista") or "calendario").strip().lower()
    if vista not in {"calendario", "lista"}:
        vista = "calendario"

    eventos = []
    from core.busqueda import buscar
    q = request.GET.get('q', '').strip()
    eventos_agenda = en_alcance(EventoAgenda.objects.select_related('delegacion', 'responsable', 'organizacion'), perfil)
    eventos_agenda = buscar(eventos_agenda.filter(fecha__year=anio, fecha__month=mes), q,
                            ['codigo', 'titulo', 'tipo', 'lugar', 'responsable__nombre', 'delegacion__nombre', 'organizacion__nombre'])
    for item in eventos_agenda:
        organizacion = item.organizacion.nombre if item.organizacion_id else ""
        eventos.append(
            {
                "id": item.codigo,
                "titulo": item.titulo,
                "detalle": " · ".join(x for x in (f"{item.hora:%H:%M}", organizacion, item.lugar or "") if x),
                "organizacion": organizacion,
                "tipo": f"Organización · {item.tipo or 'Actividad'}" if organizacion else (item.tipo or "Agenda"),
                "fecha": item.fecha,
                "fecha_iso": item.fecha.strftime("%Y-%m-%d"),
                "delegacion": item.delegacion.nombre,
                "responsable": item.responsable.nombre if item.responsable_id else "",
                "origen": "agenda",
                "movible": puede_mover_agenda,
                "clase": "text-bg-success" if organizacion else "text-bg-primary",
            }
        )
    compromisos = en_alcance(queryset_compromisos(), perfil).filter(fecha_compromiso__year=anio, fecha_compromiso__month=mes)
    compromisos = buscar(compromisos, q, ['codigo', 'descripcion', 'funcionario__nombre', 'delegacion__nombre'])
    for item in compromisos:
        eventos.append(
            {
                "id": item.codigo,
                "titulo": item.descripcion,
                "detalle": f"{item.vecino.nombre_mostrado} · {item.estado}",
                "tipo": "Compromiso ciudadano",
                "fecha": item.fecha_compromiso,
                "fecha_iso": item.fecha_compromiso.strftime("%Y-%m-%d"),
                "delegacion": item.delegacion.nombre,
                "responsable": item.funcionario.nombre_mostrado,
                "origen": "compromiso",
                "movible": puede_mover_compromisos,
                "clase": "text-bg-warning",
            }
        )
    actividades = en_alcance(queryset_actividades(), perfil).filter(fecha_actividad__year=anio, fecha_actividad__month=mes)
    actividades = buscar(actividades, q, ['codigo', 'servicio', 'funcionario__nombre', 'delegacion__nombre'])
    for item in actividades:
        eventos.append(
            {
                "id": item.codigo,
                "titulo": item.servicio,
                "detalle": f"{item.contacto} · {item.codigo_verificador}",
                "tipo": "Actividad diaria",
                "fecha": item.fecha_actividad,
                "fecha_iso": item.fecha_actividad.strftime("%Y-%m-%d"),
                "delegacion": item.delegacion.nombre,
                "responsable": item.funcionario.nombre_mostrado,
                "origen": "actividad",
                "clase": "text-bg-success",
            }
        )
    eventos.sort(key=lambda item: (item["fecha"], item.get("titulo") or ""))

    por_dia = {}
    for evento in eventos:
        if evento["fecha"].year == anio and evento["fecha"].month == mes:
            por_dia.setdefault(evento["fecha"].day, []).append(evento)

    cal = calendar.Calendar(firstweekday=0)
    semanas = []
    for semana in cal.monthdayscalendar(anio, mes):
        fila = []
        for dia in semana:
            fila.append(
                {
                    "dia": dia,
                    "fecha_iso": date(anio, mes, dia).isoformat() if dia else "",
                    "eventos": por_dia.get(dia, []) if dia else [],
                    "es_hoy": bool(dia) and date(anio, mes, dia) == hoy,
                }
            )
        semanas.append(fila)

    if mes == 1:
        prev_anio, prev_mes = anio - 1, 12
    else:
        prev_anio, prev_mes = anio, mes - 1
    if mes == 12:
        next_anio, next_mes = anio + 1, 1
    else:
        next_anio, next_mes = anio, mes + 1

    lista_mes = [item for item in eventos if item["fecha"].year == anio and item["fecha"].month == mes]
    meses_es = [
        "",
        "Enero",
        "Febrero",
        "Marzo",
        "Abril",
        "Mayo",
        "Junio",
        "Julio",
        "Agosto",
        "Septiembre",
        "Octubre",
        "Noviembre",
        "Diciembre",
    ]
    contexto = {
        "vista": vista,
        "q": q,
        "anio": anio,
        "mes": mes,
        "nombre_mes": meses_es[mes],
        "semanas": semanas,
        "dias_semana": ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"],
        "lista_mes": lista_mes,
        "total_mes": len(lista_mes),
        "prev_anio": prev_anio,
        "prev_mes": prev_mes,
        "next_anio": next_anio,
        "next_mes": next_mes,
        "hoy": hoy.strftime("%Y-%m-%d"),
    }
    return render(request, "control_gestion/agenda.html", contexto)
