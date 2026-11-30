"""Permisos por rol para la API v2. Reutiliza el rol SIGED (superusuario) y is_staff."""
from cuentas.alcance import es_superusuario, perfil_actual


def es_admin(request):
    return bool(request.user.is_staff or es_superusuario(perfil_actual(request)))
