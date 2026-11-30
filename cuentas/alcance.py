"""Quién es el usuario y qué puede ver. Único lugar de estas reglas (web, app móvil y API).

Solo el superusuario ve todas las delegaciones. Los demás roles, incluido el administrador, quedan en su
propia delegación; con ``propio=True`` cada uno ve solo lo suyo.
"""
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect

ROL_SUPERUSUARIO = 'superusuario'


def es_superusuario(perfil):
    return bool(perfil is not None and getattr(perfil, 'rol_id', None) and perfil.rol.codigo == ROL_SUPERUSUARIO)


def perfil_actual(request):
    """Perfil vigente leído de la base en cada petición: un permiso revocado no sobrevive en una sesión antigua."""
    if not request.user.is_authenticated:
        return None
    from cuentas.models import EstadoRegistro, Usuario
    return Usuario.objects.select_related('rol', 'delegacion').filter(
        user=request.user, estado=EstadoRegistro.ACTIVO, user__is_active=True).first()


def perfil_acceso(request, modulo):
    """(perfil, None) si puede usar el módulo; si no, (None, respuesta): login, 403 JSON o aviso y vuelta al inicio."""
    from cuentas.auth import puede_ver
    perfil = perfil_actual(request)
    if perfil is None:
        return None, redirect('login')
    if not puede_ver(perfil, modulo):
        texto = 'Su perfil no tiene acceso a este módulo.'
        if 'application/json' in request.headers.get('Accept', ''):
            return None, JsonResponse({'error': texto}, status=403)
        messages.error(request, texto)
        return None, redirect('inicio')
    return perfil, None


def en_alcance(qs, perfil, propio=False):
    """Filas que el perfil puede ver. ``qs`` debe tener ``delegacion`` (y ``funcionario`` si ``propio``)."""
    if propio:
        return qs.filter(funcionario_id=perfil.funcionario_id) if perfil.funcionario_id else qs.none()
    if es_superusuario(perfil):
        return qs
    return qs.filter(delegacion_id=perfil.delegacion_id) if perfil.delegacion_id else qs.none()
