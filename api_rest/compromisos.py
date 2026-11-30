"""CRUD de compromisos (tubo de trabajo) en la API v2. Mismas reglas que la web: alcance por delegación,
la delegación sale del funcionario responsable, cada cambio de estado queda en el historial y DELETE anula."""
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from control_gestion.models import CambioCompromiso, Compromiso
from cuentas.alcance import en_alcance, perfil_actual
from cuentas.auth import puede_ver
from cuentas.models import Funcionario
from requerimientos.models import Vecino


class AccesoCompromisos(BasePermission):
    message = 'Su perfil no tiene acceso al módulo de compromisos.'

    def has_permission(self, request, view):
        view.perfil = perfil_actual(request)  # se lee una vez y lo usan get_queryset y el serializer
        return puede_ver(view.perfil, 'compromisos')


class CompromisoSerializer(serializers.ModelSerializer):
    descripcion = serializers.CharField(min_length=10, max_length=255)
    vecino = serializers.PrimaryKeyRelatedField(queryset=Vecino.objects.none())
    funcionario = serializers.SlugRelatedField(slug_field='codigo', queryset=Funcionario.objects.none())
    delegacion = serializers.CharField(source='delegacion.nombre', read_only=True)

    class Meta:
        model = Compromiso
        fields = ['codigo', 'descripcion', 'vecino', 'funcionario', 'delegacion', 'origen', 'territorio', 'apoyo',
                  'observaciones', 'fecha_ingreso', 'fecha_compromiso', 'estado']
        read_only_fields = ['codigo', 'fecha_ingreso']
        extra_kwargs = {'observaciones': {'max_length': 5000}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perfil = self.context.get('perfil')
        if perfil is not None:  # solo se pueden elegir vecinos y funcionarios del propio alcance
            self.fields['vecino'].queryset = en_alcance(Vecino.objects.all(), perfil)
            self.fields['funcionario'].queryset = en_alcance(Funcionario.objects.select_related('delegacion'), perfil)

    def validate_funcionario(self, funcionario):
        if not funcionario.delegacion_id:
            raise serializers.ValidationError('El funcionario no tiene delegación asignada.')
        return funcionario

    def validate(self, datos):
        datos['delegacion'] = datos['funcionario'].delegacion  # igual que la web: no se elige por separado
        return datos


@extend_schema_view(
    list=extend_schema(summary='Listar compromisos de mi alcance'),
    retrieve=extend_schema(summary='Consultar un compromiso por código (TUB-001)'),
    create=extend_schema(summary='Crear un compromiso (el código TUB-### se genera solo)'),
    update=extend_schema(summary='Modificar un compromiso (el cambio de estado queda en el historial)'),
    destroy=extend_schema(summary='Anular un compromiso (no se borra: conserva historial y evidencias)'),
)
class CompromisoViewSet(viewsets.ModelViewSet):
    serializer_class = CompromisoSerializer
    permission_classes = [IsAuthenticated, AccesoCompromisos]
    lookup_field = 'codigo'
    http_method_names = ['get', 'post', 'put', 'delete', 'head', 'options']
    perfil = None

    def get_queryset(self):
        if self.perfil is None:  # generación del esquema de Swagger
            return Compromiso.objects.none()
        return en_alcance(Compromiso.objects.select_related('vecino', 'funcionario', 'delegacion'), self.perfil)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'perfil': self.perfil}

    def _historial(self, c, estado_anterior, obs_anterior, estado_nuevo):
        CambioCompromiso.objects.create(compromiso=c, autor=self.request.user, estado_anterior=estado_anterior,
                                        estado_nuevo=estado_nuevo, observacion_anterior=obs_anterior,
                                        observacion_nueva=c.observaciones)

    @transaction.atomic
    def perform_update(self, serializer):
        antes = (serializer.instance.estado, serializer.instance.observaciones)
        c = serializer.save()
        if antes != (c.estado, c.observaciones):
            self._historial(c, *antes, c.estado)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        c = self.get_object()
        self._historial(c, c.estado, c.observaciones, 'ANULADO')
        Compromiso.todos.filter(pk=c.pk).update(anulado_en=timezone.now())
        return Response(status=204)
