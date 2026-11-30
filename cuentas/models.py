"""Modelos de cuentas: roles, usuarios, cargos, delegaciones, funcionarios y parámetros."""

from django.conf import settings
from django.db import models
from core.sincronizacion import SincronizableMixin
from core.codigos import CodigoAutomaticoMixin


class EstadoRegistro(models.TextChoices):
    ACTIVO = "activo", "Activo"
    INACTIVO = "inactivo", "Inactivo"


class Rol(models.Model):
    """Perfil de acceso al sistema (Administrador, Jefatura, Funcionario, Ventanilla)."""

    codigo = models.SlugField("código", max_length=30, unique=True,
                              help_text="Clave usada por el sistema (ej: administrador).")
    nombre = models.CharField(max_length=80, unique=True)
    descripcion = models.CharField("descripción", max_length=255, blank=True)
    grupo = models.OneToOneField('auth.Group', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='rol_municipal', verbose_name='grupo de permisos')

    class Meta:
        verbose_name = "rol"
        verbose_name_plural = "roles"
        ordering = ["nombre"]
        permissions = [
            ('acceso_requerimientos', 'Acceder a Atención ciudadana y tickets'),
            ('acceso_matriz_sgr', 'Acceder a Indicadores y metas'),
            ('acceso_control_gestion', 'Acceder a Panel de gestión'),
            ('acceso_actividades', 'Acceder a Actividad y evidencia'),
            ('acceso_agenda', 'Acceder a Agenda colectiva'),
            ('acceso_compromisos', 'Acceder a Compromisos ciudadanos'),
            ('acceso_notificaciones', 'Acceder a Avisos'),
            ('acceso_encuestas', 'Acceder a Encuestas'),
            ('acceso_administracion', 'Acceder a Administración del sistema'),
            ('acceso_mantenedores', 'Acceder a Mantenedores autorizados'),
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from cuentas.perfiles import asegurar_grupo
        asegurar_grupo(self, self._state.db)

    def __str__(self):
        return self.nombre


class Delegacion(SincronizableMixin, models.Model):
    """Delegación municipal territorial."""

    nombre = models.CharField(max_length=100, unique=True)
    direccion = models.CharField("dirección", max_length=200, blank=True)
    comuna = models.CharField(max_length=80, default="La Serena")

    # Control de sincronización con la app móvil (ver core/sincronizacion.py).
    uuid = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    actualizado = models.DateTimeField("actualizado", null=True, blank=True, editable=False, db_index=True)
    version = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "delegación municipal"
        verbose_name_plural = "delegaciones municipales"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Cargo(CodigoAutomaticoMixin, models.Model):
    """Cargo o función de un funcionario municipal."""

    prefijo_codigo = "CARGO-"
    codigo = models.CharField("código", max_length=20, unique=True, null=True, blank=True)
    nombre = models.CharField(max_length=100, unique=True)
    descripcion = models.CharField("descripción", max_length=255, blank=True)
    modulo_principal = models.CharField("módulo principal", max_length=80, blank=True)

    class Meta:
        verbose_name = "cargo"
        verbose_name_plural = "cargos"
        ordering = ["nombre"]

    def __str__(self):
        return self.nombre


class Funcionario(SincronizableMixin, CodigoAutomaticoMixin, models.Model):
    """Persona trabajadora: RUT, nombre y delegación viven en esta fila.

    ``nombre`` se conserva como texto compuesto para las pantallas actuales.
    El identificador de acceso es ``rut`` (normalizado, sin puntos).
    """

    prefijo_codigo = "FUN-"
    codigo = models.CharField("código", max_length=20, unique=True, help_text="Ej: FUN-001")
    rut = models.CharField(
        "RUT",
        max_length=10,
        help_text="Normalizado, sin puntos. Ejemplo visible: 33.100.001-9.",
    )
    nombres = models.CharField(max_length=60)
    apellido_paterno = models.CharField("apellido paterno", max_length=60)
    apellido_materno = models.CharField("apellido materno", max_length=60, null=True, blank=True)
    nombre = models.CharField(max_length=120)

    # Control de sincronización con la app móvil (ver core/sincronizacion.py).
    uuid = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    actualizado = models.DateTimeField("actualizado", null=True, blank=True, editable=False, db_index=True)
    version = models.PositiveIntegerField(null=True, blank=True, editable=False)
    es_simulacion = models.BooleanField("dato de simulación", default=False)
    cargo = models.ForeignKey(Cargo, on_delete=models.PROTECT, related_name="funcionarios")
    delegacion = models.ForeignKey(Delegacion, on_delete=models.PROTECT, related_name="funcionarios",
                                   verbose_name="delegación")
    fecha_ultimo_ingreso = models.DateField("fecha último ingreso", null=True, blank=True)
    estado = models.CharField(max_length=10, choices=EstadoRegistro.choices, default=EstadoRegistro.ACTIVO)

    class Meta:
        verbose_name = "funcionario"
        verbose_name_plural = "funcionarios"
        ordering = ["codigo"]
        constraints = [
            models.UniqueConstraint(fields=["rut"], name="uq_funcionario_rut"),
        ]
        indexes = [
            models.Index(
                fields=["delegacion", "apellido_paterno", "nombres"],
                name="idx_fun_deleg_apellido",
            ),
        ]

    def __str__(self):
        return f"{self.nombre_mostrado} ({self.codigo})"

    @property
    def nombre_completo(self):
        """Nombre compuesto que se guarda, sin la marca de simulación."""
        from cuentas.simulacion import nombre_almacenado

        return nombre_almacenado(self.nombres, self.apellido_paterno, self.apellido_materno or "")

    @property
    def nombre_mostrado(self):
        from cuentas.simulacion import con_marca

        return con_marca(self.nombre, self.es_simulacion)

    def clean(self):
        from django.core.exceptions import ValidationError

        from core.validaciones import MENSAJE_NOMBRE, MENSAJE_RUT, normalizar_rut, validar_nombre, validar_rut

        self.rut = normalizar_rut(self.rut or "")
        if not validar_rut(self.rut):
            raise ValidationError({"rut": MENSAJE_RUT})
        self.nombres = " ".join((self.nombres or "").split())
        self.apellido_paterno = " ".join((self.apellido_paterno or "").split())
        if self.apellido_materno:
            self.apellido_materno = " ".join(self.apellido_materno.split()) or None
        errores = {}
        for campo in ("nombres", "apellido_paterno", "apellido_materno"):
            valor = getattr(self, campo) or ""
            if valor and not validar_nombre(valor):
                errores[campo] = MENSAJE_NOMBRE
        if self.nombre and not validar_nombre(" ".join(self.nombre.replace("(ficticio)", "").split())):
            errores["nombre"] = MENSAJE_NOMBRE
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError

        from core.validaciones import MENSAJE_NOMBRE

        if not (self.nombres or "").strip() and self.nombre:
            limpio = self.nombre.replace("(ficticio)", "").strip()
            partes = limpio.split()
            self.nombres = (partes[0] if partes else "Sin")[:60]
            self.apellido_paterno = (partes[1] if len(partes) > 1 else "Registro")[:60]
            if len(partes) > 2 and not self.apellido_materno:
                self.apellido_materno = " ".join(partes[2:])[:60]
        if (self.nombres or "").strip() and (self.apellido_paterno or "").strip():
            self.nombre = self.nombre_completo[:120]
        else:
            self.nombre = " ".join((self.nombre or "").replace("(ficticio)", "").split())[:120]
        if "(" in (self.nombre or "") or ")" in (self.nombre or ""):
            raise ValidationError({"nombre": MENSAJE_NOMBRE})
        super().save(*args, **kwargs)


def ruta_foto_perfil(instancia, nombre):
    """Nombre aleatorio: la ruta no revela RUT ni nombre de la persona."""
    import uuid as _uuid

    return f"fotos/{_uuid.uuid4().hex}.jpg"


class Usuario(SincronizableMixin, models.Model):
    """Usuario del sistema. Se enlaza (opcional) con el User de django.contrib.auth."""

    codigo = models.CharField("código", max_length=20, unique=True, null=True, blank=True,
                              help_text="Ej: USR-001")
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="perfil", verbose_name="usuario Django")
    username = models.CharField("nombre de usuario", max_length=150, unique=True)
    nombre = models.CharField(max_length=120)
    correo = models.EmailField(unique=True)
    rol = models.ForeignKey(Rol, on_delete=models.PROTECT, related_name="usuarios")
    cargo = models.ForeignKey(Cargo, on_delete=models.SET_NULL, null=True, blank=True, related_name="usuarios")
    delegacion = models.ForeignKey(Delegacion, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="usuarios", verbose_name="delegación")
    funcionario = models.OneToOneField(Funcionario, on_delete=models.PROTECT, related_name="usuario")
    estado = models.CharField(max_length=10, choices=EstadoRegistro.choices, default=EstadoRegistro.ACTIVO)
    creado = models.DateTimeField(auto_now_add=True)
    foto = models.ImageField("foto de perfil", upload_to=ruta_foto_perfil, null=True, blank=True, max_length=120)
    foto_actualizada = models.DateTimeField("foto actualizada", null=True, blank=True, editable=False)

    # Control de sincronización con la app móvil (ver core/sincronizacion.py).
    uuid = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    actualizado = models.DateTimeField("actualizado", null=True, blank=True, editable=False, db_index=True)
    version = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"
        ordering = ["nombre"]

    def __str__(self):
        return f"{self.nombre_mostrado} ({self.username})"

    @property
    def nombre_mostrado(self):
        """La marca sale del funcionario. Esta tabla no tiene columna propia."""
        from cuentas.simulacion import con_marca

        es_simulacion = bool(self.funcionario_id and self.funcionario.es_simulacion)
        return con_marca(self.nombre, es_simulacion)

    @property
    def activo(self):
        return self.estado == EstadoRegistro.ACTIVO

    def save(self, *args, **kwargs):
        from django.core.exceptions import ValidationError

        from core.validaciones import MENSAJE_NOMBRE

        self.nombre = " ".join((self.nombre or "").replace("(ficticio)", "").split())[:120]
        if "(" in self.nombre or ")" in self.nombre:
            raise ValidationError({"nombre": MENSAJE_NOMBRE})
        super().save(*args, **kwargs)
        from cuentas.perfiles import sincronizar_usuario
        sincronizar_usuario(self)
        if self.user_id:
            # Desactivar el perfil (también desde /admin/) apaga el acceso real: login, API y admin técnico.
            type(self.user).objects.using(self._state.db).filter(pk=self.user_id).exclude(
                is_active=self.activo).update(is_active=self.activo)


class ParametroSistema(models.Model):
    """Parámetros generales del sistema (un solo registro)."""

    nombre_sistema = models.CharField(max_length=120, default="SIGED-SGR Delegaciones La Serena")
    comuna = models.CharField(max_length=80, default="La Serena")
    region = models.CharField("región", max_length=80, default="Región de Coquimbo")
    sla_verde_max_dias = models.PositiveSmallIntegerField("SLA verde (máx. días)", default=3)
    sla_amarillo_max_dias = models.PositiveSmallIntegerField("SLA amarillo (máx. días)", default=5)
    meta_tubo_porcentaje = models.PositiveSmallIntegerField("meta tubo (%)", default=80)
    encuesta_habilitada = models.BooleanField(default=True)
    max_atenciones_mismo_usuario = models.PositiveSmallIntegerField(default=3)

    class Meta:
        verbose_name = "parámetro del sistema"
        verbose_name_plural = "parámetros del sistema"
        ordering = ["id"]

    def __str__(self):
        return self.nombre_sistema


class CodigoUnUso(models.Model):
    """Código de un solo uso. En la base solo está el HMAC-SHA256, nunca el valor."""

    PROPOSITO_RECUPERAR = "RECUPERAR_CLAVE"
    CANAL_CORREO = "CORREO"
    MAX_INTENTOS = 5
    VIGENCIA_MINUTOS = 10

    proposito = models.CharField(max_length=20)
    usuario = models.ForeignKey(
        Usuario,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="codigos_un_uso",
        db_index=False,
    )
    cuenta_vecino_id = models.PositiveBigIntegerField(null=True, blank=True)
    codigo_hash = models.CharField(max_length=64)
    canal = models.CharField(max_length=10, default=CANAL_CORREO)
    destino_mascara = models.CharField(max_length=80, null=True, blank=True)
    expira_en = models.DateTimeField()
    intentos = models.PositiveSmallIntegerField(default=0)
    usado_en = models.DateTimeField(null=True, blank=True)
    anulado_en = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    ip_origen = models.CharField(max_length=45, null=True, blank=True)

    class Meta:
        db_table = "codigo_un_uso"
        verbose_name = "código de un solo uso"
        verbose_name_plural = "códigos de un solo uso"
        ordering = ["-creado_en"]
        indexes = [
            models.Index(fields=["usuario", "proposito", "creado_en"], name="idx_codigo_dueno"),
            models.Index(fields=["cuenta_vecino_id", "proposito", "creado_en"], name="idx_codigo_vecino"),
            models.Index(fields=["expira_en"], name="idx_codigo_expira"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(intentos__lte=5), name="ck_codigo_intentos"),
            models.CheckConstraint(
                condition=models.Q(proposito__in=["RECUPERAR_CLAVE", "MFA_EMAIL", "LOGIN_VECINO", "VERIFICAR_CORREO"]),
                name="ck_codigo_proposito",
            ),
            models.CheckConstraint(condition=models.Q(canal__in=["CORREO", "SMS"]), name="ck_codigo_canal"),
        ]

    def __str__(self):
        return f"{self.proposito} usuario {self.usuario_id}"


class SecuenciaCodigo(models.Model):
    clave = models.CharField(max_length=150, unique=True)
    ultimo = models.PositiveBigIntegerField(default=0)
