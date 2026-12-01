"""Permisos por rol para la API v2. Reutiliza el rol SIGED (superusuario) y is_staff."""
from rest_framework.permissions import SAFE_METHODS, BasePermission

from cuentas.alcance import es_superusuario, perfil_actual


def es_admin(request):
    return bool(request.user.is_staff or es_superusuario(perfil_actual(request)))


class AdminEscribeUsuarioLee(BasePermission):
    """Perfil Usuario: solo lectura. Perfil Administrador: todas las operaciones (mantenedores de organizaciones y vecinos)."""
    message = "Su perfil solo permite consultar. Las modificaciones requieren perfil administrador."

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated
                    and (request.method in SAFE_METHODS or es_admin(request)))