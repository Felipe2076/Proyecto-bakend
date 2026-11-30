"""Consultas ORM compartidas: parámetros, sesión, códigos y claves.

Las vistas no leen `data/*.json`. El comando `importar_json` sigue siendo
quien carga esos archivos hacia la base.
"""

import re

from cuentas.auth import etiqueta_rol
from cuentas.models import Delegacion, Funcionario, ParametroSistema
from cuentas.vocabulario import CANALES_INGRESO, DELEGACIONES_OFICIALES
from requerimientos.models import CanalIngreso


def errores_clave(password):
    """Reglas del mockup de 'Crear nueva contraseña'."""
    errores = []
    if len(password or "") < 8:
        errores.append("Mínimo 8 caracteres.")
    if not re.search(r"[A-Z]", password or ""):
        errores.append("Al menos una letra mayúscula.")
    if not re.search(r"[a-z]", password or ""):
        errores.append("Al menos una letra minúscula.")
    if not re.search(r"\d", password or ""):
        errores.append("Al menos un número.")
    if not re.search(r"[^A-Za-z0-9]", password or ""):
        errores.append("Al menos un carácter especial (por ejemplo ! @ # $ %).")
    return errores


def siguiente_codigo(modelo, campo, prefijo, ancho=3, minimo=0):
    """Siguiente código con prefijo (USR-001, TK-1001, ACT-001)."""
    from core.codigos import siguiente
    return siguiente(modelo,campo,prefijo,ancho,minimo)


import contextvars

# Memoria de la petición en curso: la abre y la cierra el middleware. Fuera de una
# petición (comandos, pruebas que llaman funciones directamente) no se guarda nada.
CACHE_PETICION = contextvars.ContextVar("siged_cache_peticion", default=None)


def obtener_parametros():
    """Parámetros del sistema (ParametroSistema + canales activos), leídos una vez por petición."""
    memoria = CACHE_PETICION.get()
    if memoria is not None and "parametros" in memoria:
        return dict(memoria["parametros"])
    datos = _leer_parametros()
    if memoria is not None:
        memoria["parametros"] = datos
    return dict(datos)


def _leer_parametros():
    params = ParametroSistema.objects.order_by("pk").first()
    canales = list(
        CanalIngreso.objects.filter(activo=True).order_by("nombre").values_list("nombre", flat=True)
    )
    datos = {
        "nombre_sistema": "SIGED-SGR Delegaciones La Serena",
        "comuna": "La Serena",
        "region": "Región de Coquimbo",
        "sla_verde_max_dias": 3,
        "sla_amarillo_max_dias": 5,
        "meta_tubo_porcentaje": 80,
        "encuesta_habilitada": True,
        "max_atenciones_mismo_usuario": 3,
        "canales_ingreso": canales or list(CANALES_INGRESO),
    }
    if params is None:
        return datos
    datos.update(
        {
            "nombre_sistema": params.nombre_sistema,
            "comuna": params.comuna,
            "region": params.region,
            "sla_verde_max_dias": params.sla_verde_max_dias,
            "sla_amarillo_max_dias": params.sla_amarillo_max_dias,
            "meta_tubo_porcentaje": params.meta_tubo_porcentaje,
            "encuesta_habilitada": params.encuesta_habilitada,
            "max_atenciones_mismo_usuario": params.max_atenciones_mismo_usuario,
        }
    )
    return datos


def nombres_delegaciones():
    desde_bd = list(Delegacion.objects.order_by("nombre").values_list("nombre", flat=True))
    if not desde_bd:
        return list(DELEGACIONES_OFICIALES)
    oficiales = [nombre for nombre in DELEGACIONES_OFICIALES if nombre in desde_bd]
    resto = [nombre for nombre in desde_bd if nombre not in oficiales]
    return oficiales + resto


def funcionario_por_texto(texto):
    """Busca un funcionario por nombre o por 'Nombre (área)'."""
    if not texto:
        return None
    limpio = re.sub(r"\(.*?\)", "", texto).strip()
    if not limpio or limpio.lower().startswith("por asignar"):
        return None
    # Solo coincidencia exacta: un prefijo podía asignar a otra persona.
    return Funcionario.objects.filter(nombre__iexact=limpio).first()


def anular_tokens_api(user):
    """Al cambiar la clave, los refresh token de la API v2 ya emitidos dejan de servir."""
    from django.apps import apps
    if not apps.is_installed("rest_framework_simplejwt.token_blacklist"):
        return  # despliegue sin API v2: no hay tokens que anular
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
    pendientes = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create([BlacklistedToken(token=t) for t in pendientes], ignore_conflicts=True)


def delegado_de(delegacion):
    """Responsable automático de una delegación: el funcionario con cargo «Delegado/a…»; si no hay,
    el administrador de esa delegación. Lo usan las actividades de organizaciones y los tickets."""
    if delegacion is None:
        return None
    from cuentas.models import EstadoRegistro, Usuario
    delegado = (Funcionario.objects.filter(delegacion=delegacion, cargo__nombre__istartswith="delegad")
                .order_by("pk").first())
    if delegado is None:
        admin = (Usuario.objects.select_related("funcionario")
                 .filter(delegacion=delegacion, rol__codigo="administrador", estado=EstadoRegistro.ACTIVO)
                 .order_by("pk").first())
        delegado = admin.funcionario if admin else None
    return delegado


_HASH_FICTICIO = None


def _hash_ficticio():
    """Hash fijo para igualar el tiempo de respuesta cuando el RUT no existe."""
    global _HASH_FICTICIO
    if _HASH_FICTICIO is None:
        from django.contrib.auth.hashers import make_password

        _HASH_FICTICIO = make_password("tiempo-parejo-siged-no-es-clave")
    return _HASH_FICTICIO


def sesion_desde_usuario(usuario):
    from core.validaciones import enmascarar_rut, formatear_rut

    fun = usuario.funcionario if usuario.funcionario_id else None
    rol = usuario.rol.codigo if usuario.rol_id else ""
    if fun is not None:
        nombre = fun.nombre_mostrado
        delegacion = fun.delegacion.nombre if fun.delegacion_id else ""
        rut = fun.rut or ""
        cargo = fun.cargo.nombre if fun.cargo_id else ""
        id_funcionario = fun.codigo
    else:
        nombre = usuario.nombre_mostrado
        delegacion = usuario.delegacion.nombre if usuario.delegacion_id else ""
        rut = ""
        cargo = usuario.cargo.nombre if usuario.cargo_id else ""
        id_funcionario = ""
    if not cargo and usuario.cargo_id:
        cargo = usuario.cargo.nombre
    if not delegacion and usuario.delegacion_id:
        delegacion = usuario.delegacion.nombre
    return {
        "id_usuario": usuario.codigo or "",
        "username": rut or usuario.username,
        "rut": rut,
        "rut_visible": formatear_rut(rut) if rut else "",
        "rut_enmascarado": enmascarar_rut(rut) if rut else "",
        "nombre": nombre,
        "email": usuario.correo,
        "rol": rol,
        "rol_etiqueta": etiqueta_rol(rol),
        "cargo": cargo,
        "delegacion": delegacion,
        "id_funcionario": id_funcionario,
        "activo": usuario.activo,
        "grupo": usuario.rol.grupo.name if usuario.rol_id and usuario.rol.grupo_id else "",
        "permisos": sorted(usuario.user.get_all_permissions()) if usuario.user_id and usuario.activo and usuario.user.is_active else [],
    }


def autenticar(rut, password):
    """Busca la cuenta activa por RUT normalizado y comprueba la clave.

    Cualquier fallo (formato, DV, inexistente, inactivo, clave mala) devuelve
    None. Si el RUT no corresponde a una cuenta, igual se verifica un hash
    ficticio para no adelantar la respuesta.
    """
    from django.contrib.auth.hashers import check_password

    from core.validaciones import rut_normalizado_valido
    from cuentas.models import Usuario

    normal = rut_normalizado_valido(rut or "")
    usuario = None
    if normal:
        usuario = (
            Usuario.objects.select_related(
                "rol", "cargo", "delegacion", "funcionario", "funcionario__delegacion",
                "funcionario__cargo", "user",
            )
            .filter(funcionario__rut=normal)
            .first()
        )
    clave = password or ""
    if usuario is None or not usuario.activo or usuario.user_id is None or not usuario.user.is_active:
        check_password(clave, _hash_ficticio())
        return None
    if not usuario.user.check_password(clave):
        return None
    return usuario
