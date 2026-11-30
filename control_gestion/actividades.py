"""Actividad y evidencia: registro diario y listado de actividades por trimestre."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone

from control_gestion.consultas import (
    actividad_a_dict,
    funcionario_base,
    queryset_actividades,
    queryset_funcionarios,
    registrar_actividad_desde_formulario,
)
from cuentas.auth import requerir_modulo
from cuentas.servicios import nombres_delegaciones


def actividades_diarias_view(request):
    bloqueo = requerir_modulo(request, "actividades")
    if bloqueo:
        return bloqueo
    from cuentas.alcance import en_alcance, perfil_acceso
    from core.busqueda import buscar
    perfil,error=perfil_acceso(request,'actividades')
    if error is not None: return error
    from control_gestion.evidencias import puede_validar
    funcionarios_qs=en_alcance(queryset_funcionarios(),perfil)
    if not puede_validar(perfil):
        # Solo jefaturas con revisión registran a nombre de su equipo; el resto, lo propio.
        funcionarios_qs = funcionarios_qs.filter(pk=perfil.funcionario_id) if perfil.funcionario_id else funcionarios_qs.none()
    funcionarios = [funcionario_base(item) for item in funcionarios_qs]
    errores = {}
    valores = {}
    if request.method == "POST":
        id_funcionario = (request.POST.get("id_funcionario") or "").strip()
        valores = {
            "id_funcionario": id_funcionario,
            "contacto": request.POST.get("contacto", ""),
            "item": request.POST.get("item", ""),
            "servicio": request.POST.get("servicio", ""),
            "fecha_actividad": request.POST.get("fecha_actividad", ""),
            "imagen_verificadora": request.POST.get("imagen_verificadora", ""),
        }
        if not id_funcionario or not funcionarios_qs.filter(codigo=id_funcionario).exists():
            errores["id_funcionario"] = "Seleccione el funcionario que registra la actividad."
            messages.error(request, "Seleccione un funcionario para registrar la actividad.")
        else:
            nueva, errores_form = registrar_actividad_desde_formulario(
                id_funcionario, request.POST, request.FILES, autor=request.user
            )
            errores.update(errores_form)
            if errores:
                messages.error(request, "Revise los campos obligatorios y el formato de la actividad.")
            elif nueva:
                messages.success(
                    request,
                    f"Actividad {nueva.get('id_actividad')} registrada con evidencia «{nueva.get('imagen_verificadora')}».",
                )
                return redirect("actividades_diarias")

    from control_gestion.trimestres import opciones_trimestres, seleccionar_trimestre
    actividades_qs = en_alcance(queryset_actividades(), perfil)
    if not puede_validar(perfil) and perfil.rol.codigo != "jefatura":
        # Igual que la app: cada funcionario ve lo suyo; jefatura, delegado y administración ven al equipo.
        actividades_qs = actividades_qs.filter(funcionario_id=perfil.funcionario_id) if perfil.funcionario_id else actividades_qs.none()
    periodo, actual = seleccionar_trimestre(request.GET.get('trimestre', ''))
    trimestres = opciones_trimestres(actividades_qs, periodo, actual)
    if periodo:
        actividades_qs = actividades_qs.filter(fecha_actividad__range=(periodo['fecha_inicio'], periodo['fecha_termino']))
    actividades_qs = buscar(actividades_qs,request.GET.get('q',''),['codigo','servicio','contacto','meta__nombre','funcionario__nombre','funcionario__rut','delegacion__nombre','codigo_verificador'])
    filtro_delegacion = request.GET.get("delegacion", "").strip()
    filtro_funcionario = request.GET.get("funcionario", "").strip()
    if filtro_delegacion:
        actividades_qs = actividades_qs.filter(delegacion__nombre=filtro_delegacion)
    if filtro_funcionario:
        actividades_qs = actividades_qs.filter(funcionario__codigo=filtro_funcionario)
    from core.paginacion import paginar
    pagina_actividades,paginacion=paginar(request,actividades_qs)
    actividades = [actividad_a_dict(item) for item in pagina_actividades]
    items_por_funcionario = {
        item.get("id_funcionario"): [meta.get("item") for meta in item.get("items", [])] for item in funcionarios
    }
    contexto = {
        "actividades": actividades,
        "trimestres": trimestres,
        "trimestre_actual": actual,
        "trimestre_seleccionado": periodo['clave'] if periodo else 'todos',
        "funcionarios": funcionarios,
        "delegaciones": nombres_delegaciones(),
        "filtro_delegacion": filtro_delegacion,
        "filtro_funcionario": filtro_funcionario,
        "errores": errores,
        "valores": valores,
        "items_por_funcionario": items_por_funcionario,
        "fecha_hoy": timezone.localdate().strftime("%Y-%m-%d"),
        "total": paginacion["paginator"].count,
        **paginacion,
        "q": request.GET.get("q", ""),
    }
    from control_gestion.evidencias import puede_validar
    contexto["puede_validar_evidencia"] = puede_validar(perfil)
    contexto["funcionario_actual_codigo"] = perfil.funcionario.codigo if perfil.funcionario_id else ""
    return render(request, "control_gestion/actividades.html", contexto)
