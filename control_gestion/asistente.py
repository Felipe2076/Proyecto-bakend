"""Asistente de SIGED, hecho en el propio sistema: no usa servicios de IA externos ni tiene costo por uso.

Entiende la pregunta con reglas simples sobre el texto normalizado (sin tildes, tolerante a faltas de
ortografía con difflib): reconoce temas (cómo ingresar un ticket, subir evidencia…), códigos (TK-, TUB-,
ORG-, ACT-), RUT y pedidos de cifras («vencidos», «mis pendientes»). Para datos usa el mismo buscador y
los mismos permisos que el usuario tiene en la web, así que nunca muestra más de lo que esa persona puede ver.
Solo consulta: no crea, cambia ni borra nada.
"""
import difflib
import json
import re

from django.http import JsonResponse
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from control_gestion.buscador import _fuentes, _resultados
from cuentas.alcance import en_alcance
from control_gestion.consultas import queryset_compromisos
from cuentas.alcance import perfil_actual
from requerimientos.consultas import tickets_visibles
from core.busqueda import normalizar
from core.seguridad import LimiteExcedido, clave_limite, consumir
from cuentas.auth import puede_ver

MAX_PREGUNTA = 300
LIMITE_POR_USUARIO = 60  # preguntas cada 15 minutos: protege la base, no hay costo por pregunta

_CODIGO = re.compile(r"\b(TK|TUB|ORG|ACT|ATN)-?\s?(\d+)\b", re.I)  # con números: «actividad» no es ACT-IVIDAD
_RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b")
VACIAS = set("""a al algo alguien como con cual cuales cuando de del donde dónde el en es esta este esto hay hacer hago
la las le lo los me mi mis necesito para por puedo que quiero se ser si sobre su sus tengo un una uno unos ver y ya
busca buscar busco encuentra encontrar muestra mostrar dime dame quien quién informacion información datos favor hola""".split())


def _ruta(nombre, consulta=""):
    try:
        return reverse(nombre) + consulta
    except NoReverseMatch:
        return ""


def _enlace(texto, nombre, consulta=""):
    ruta = _ruta(nombre, consulta)
    return f"[{texto}]({ruta})" if ruta else texto


# Temas que el asistente sabe explicar: palabras clave, módulo de permiso (None = todos) y respuesta.
TEMAS = [
    {"claves": ["ingresar ticket", "nuevo ticket", "crear ticket", "registrar ticket", "reclamo", "requerimiento nuevo",
                "registrar requerimiento", "solicitud vecino", "ingresar reclamo"], "modulo": "requerimientos",
     "respuesta": lambda: f"Para registrar un requerimiento abre {_enlace('Ingresar ticket', 'nuevo_requerimiento')}:\n"
                          "- Escribe el RUT del vecino: si ya existe, sus datos se completan solos.\n"
                          "- Elige canal, tipo y área, y describe el problema.\n"
                          "- Al guardar se genera el código TK y queda en estado Pendiente."},
    {"claves": ["subir evidencia", "evidencia", "foto", "fotos", "adjuntar", "pdf", "archivo", "respaldo"], "modulo": None,
     "respuesta": lambda: f"Las evidencias se suben sin salir de la pantalla: en {_enlace('Compromisos', 'tubo_trabajo')}, "
                          f"en el {_enlace('Tablero Kanban', 'kanban')} o en {_enlace('Actividad y evidencia', 'actividades_diarias')}, "
                          "usa el botón **Evidencias** de la fila o tarjeta. Acepta fotos (JPG, PNG) y PDF de hasta 10 MB. "
                          "Al pasar el puntero sobre el botón ves una vista previa de las que ya están."},
    {"claves": ["cambiar estado", "mover compromiso", "estado compromiso", "marcar realizado", "realizado", "en proceso"],
     "modulo": "compromisos",
     "respuesta": lambda: f"En {_enlace('Compromisos', 'tubo_trabajo')} haz clic en la etiqueta de estado de la fila y elige el nuevo "
                          f"estado; se guarda al instante. En la vista {_enlace('de tarjetas', 'tubo_cartas')} también puedes arrastrar la tarjeta."},
    {"claves": ["nuevo compromiso", "crear compromiso", "registrar compromiso", "compromiso vecino"], "modulo": "compromisos",
     "respuesta": lambda: f"Abre {_enlace('Nuevo compromiso', 'compromiso_nuevo')}, elige el vecino, el responsable y la fecha "
                          "comprometida. Queda en estado Ingresado y luego lo mueves por las etapas."},
    {"claves": ["kanban", "mover ticket", "estado ticket", "tablero", "cuello botella"], "modulo": "requerimientos",
     "respuesta": lambda: f"En el {_enlace('Tablero Kanban', 'kanban')} arrastras cada ticket a su nueva columna; con el interruptor "
                          "**Tabla / Kanban** cambias la vista sin perder los filtros."},
    {"claves": ["semaforo", "metas", "cumplimiento", "desempeno", "rendimiento", "indicador", "puntaje"], "modulo": "control_gestion",
     "respuesta": lambda: f"El cumplimiento está en el {_enlace('Semáforo SGR', 'semaforo_sgr')}: compara el avance real con lo esperado "
                          f"según los días del trimestre. El detalle por persona está en {_enlace('Metas por funcionario', 'funcionarios')}."},
    {"claves": ["actividad diaria", "registrar actividad", "actividades", "matriz"], "modulo": "actividades",
     "respuesta": lambda: f"Registra tu trabajo diario en {_enlace('Actividad y evidencia', 'actividades_diarias')}: elige el ítem de la "
                          "matriz, el contacto y el servicio. Puedes registrar hasta 7 por día y solo suma cuando se aprueba."},
    {"claves": ["agenda", "calendario", "evento", "reunion", "actividad organizacion"], "modulo": "agenda",
     "respuesta": lambda: f"La {_enlace('Agenda colectiva', 'agenda')} reúne eventos, compromisos y actividades por fecha; "
                          "puedes arrastrar un elemento a otro día para reprogramarlo."},
    {"claves": ["organizacion", "organizaciones", "junta vecinos", "jjvv", "directiva", "club"], "modulo": None,
     "respuesta": lambda: f"Las organizaciones están en {_enlace('Mantenedores › Organizaciones', 'mant_organizaciones')}. "
                          "Ahí ves su directiva, territorio y sus actividades. También puedo buscar una por nombre."},
    {"claves": ["encuesta", "satisfaccion", "evaluar atencion"], "modulo": "encuestas",
     "respuesta": lambda: f"En {_enlace('Encuesta 1-5', 'encuestas')} registras la nota del vecino o compartes un enlace para que "
                          "responda. Solo se puede con tickets resueltos."},
    {"claves": ["excel", "exportar", "descargar", "informe", "reporte"], "modulo": None,
     "respuesta": lambda: "Cada listado tiene el botón **Exportar a Excel**, que descarga exactamente lo que estás filtrando. "
                          f"Por ejemplo en {_enlace('Compromisos', 'tubo_trabajo')} o en {_enlace('Listado de tickets', 'lista_requerimientos')}."},
    {"claves": ["contrasena", "clave", "password", "olvide", "cambiar clave"], "modulo": None,
     "respuesta": lambda: f"Si olvidaste tu clave, usa {_enlace('Recuperar contraseña', 'recuperar_contrasena')}: llega un código de un "
                          f"solo uso a tu correo. Tus datos y foto están en {_enlace('Mi perfil', 'mi_perfil')}."},
    {"claves": ["usuario nuevo", "crear usuario", "crear cuenta", "dar acceso", "permisos"], "modulo": "administracion",
     "respuesta": lambda: f"Las cuentas se crean en {_enlace('Usuarios', 'admin_usuarios')}; la persona recibe un enlace de "
                          "activación por correo. Cada administrador solo crea cuentas de su delegación."},
    {"claves": ["avisos", "notificaciones", "alertas"], "modulo": "notificaciones",
     "respuesta": lambda: f"Tus avisos automáticos (compromisos vencidos, directivas por vencer) están en {_enlace('Avisos', 'notificaciones')}."},
]

PIDE_CIFRAS = ["vencidos", "vencido", "atrasados", "pendientes", "mis pendientes", "resumen", "cuantos", "cuantas", "como voy"]


def _palabras(texto):
    return [p for p in re.findall(r"[a-z0-9ñ]+", normalizar(texto)) if p not in VACIAS]


def _coincide(palabras, frase):
    """Puntaje 0-1: cuántas palabras de la frase clave aparecen (o se parecen) en la pregunta."""
    partes = frase.split()
    hits = sum(1 for p in partes if p in palabras or difflib.get_close_matches(p, palabras, n=1, cutoff=0.8))
    return hits / len(partes)


def _tema(perfil, palabras):
    mejor, puntaje = None, 0.0
    for tema in TEMAS:
        if tema["modulo"] and not puede_ver(perfil, tema["modulo"]):
            continue
        p = max(_coincide(palabras, c) * (1 + 0.15 * (len(c.split()) - 1)) for c in tema["claves"])
        if p > puntaje:
            mejor, puntaje = tema, p
    return mejor if puntaje >= 0.99 else None


def _cifras(perfil):
    hoy = timezone.localdate()
    lineas = []
    if puede_ver(perfil, "compromisos"):
        comp = en_alcance(queryset_compromisos(), perfil).exclude(estado="REALIZADO")
        vencidos = comp.filter(fecha_compromiso__lt=hoy).count()
        lineas.append(f"- **{vencidos}** compromisos vencidos y **{comp.count()}** sin realizar · "
                      f"{_enlace('ver vencidos', 'tubo_trabajo', '?estado=VENCIDO')}")
    if puede_ver(perfil, "requerimientos"):
        abiertos = tickets_visibles(perfil).exclude(estado="Resuelto").count()
        lineas.append(f"- **{abiertos}** tickets sin resolver · {_enlace('ver listado', 'lista_requerimientos')}")
    if not lineas:
        return "Con tu perfil no tengo cifras de tickets ni compromisos para mostrarte."
    alcance = "de todas las delegaciones" if perfil.rol.codigo == "superusuario" else (
        f"de {perfil.delegacion.nombre}" if perfil.delegacion_id else "de tu delegación")
    return f"Esto es lo que hay hoy {alcance}:\n" + "\n".join(lineas)


def _resultados_texto(grupos, buscado):
    lineas = [f"Encontré esto para «{buscado}»:"]
    for g in grupos:
        for item in g["items"][:4]:
            detalle = f" — {item['detalle']}" if item.get("detalle") else ""
            lineas.append(f"- {g['titulo'][:-1] if g['titulo'].endswith('s') else g['titulo']}: [{item['texto']}]({item['url']}){detalle}")
    return "\n".join(lineas)


def responder(perfil, user, pregunta):
    """Devuelve (respuesta en Markdown simple, sugerencias para seguir)."""
    fuentes = _fuentes(perfil, user)
    codigo = _CODIGO.search(pregunta)
    if codigo:
        buscado = f"{codigo.group(1).upper()}-{codigo.group(2).upper()}"
        grupos = _resultados(buscado, fuentes)
        if grupos:
            return _resultados_texto(grupos, buscado), []
        return f"No encontré **{buscado}**. Puede que no exista o que no tengas permiso para verlo.", []
    rut = _RUT.search(pregunta)
    if rut:
        grupos = _resultados(rut.group(0).replace(".", ""), fuentes)
        if grupos:
            return _resultados_texto(grupos, rut.group(0)), []
        return (f"No hay vecinos ni tickets con el RUT {rut.group(0)} en tu alcance. "
                f"Puedes registrarlo al {_enlace('ingresar un ticket', 'nuevo_requerimiento')}."), []

    palabras = _palabras(pregunta)
    if any(_coincide(palabras, c) >= 0.99 for c in PIDE_CIFRAS):
        return _cifras(perfil), ["¿Cómo cambio el estado de un compromiso?"]
    tema = _tema(perfil, palabras)
    if tema:
        return tema["respuesta"](), []
    if palabras:
        buscado = " ".join(palabras)[:80]
        grupos = _resultados(buscado, fuentes)
        if not grupos and len(palabras) > 1:  # prueba palabra por palabra, la más larga primero
            for p in sorted(palabras, key=len, reverse=True):
                if len(p) >= 3 and (grupos := _resultados(p, fuentes)):
                    buscado = p
                    break
        if grupos:
            return _resultados_texto(grupos, buscado), []
    return ("No encontré nada con eso. Puedo ayudarte con:\n"
            "- Buscar un código (TK-1001, TUB-007), un RUT o un nombre.\n"
            "- Explicar cómo ingresar un ticket, subir evidencia o cambiar un estado.\n"
            "- Mostrar tus pendientes y compromisos vencidos."), ["Mis pendientes", "¿Cómo subo una evidencia?"]


@never_cache
@require_POST
def asistente(request):
    perfil = perfil_actual(request)
    if perfil is None:
        return JsonResponse({"error": "La sesión terminó. Vuelva a iniciar sesión."}, status=401)
    try:
        datos = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Solicitud inválida."}, status=400)
    pregunta = " ".join(str(datos.get("pregunta") or "").split()) if isinstance(datos, dict) else ""
    if not pregunta:
        return JsonResponse({"error": "Escriba una pregunta."}, status=400)
    if len(pregunta) > MAX_PREGUNTA:
        return JsonResponse({"error": f"La pregunta puede tener hasta {MAX_PREGUNTA} caracteres."}, status=400)
    try:
        consumir({clave_limite("asistente-usuario", request.user.pk): LIMITE_POR_USUARIO})
    except LimiteExcedido:
        return JsonResponse({"error": "Hizo muchas preguntas seguidas. Espere unos minutos e intente de nuevo."}, status=429)
    respuesta, sugerencias = responder(perfil, request.user, pregunta)
    return JsonResponse({"respuesta": respuesta, "sugerencias": sugerencias})
