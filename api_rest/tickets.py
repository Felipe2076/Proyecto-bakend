"""CRUD de tickets (requerimientos SGR) en la API v2. Mismas reglas que la web: alcance por delegación, el ticket
queda en la delegación de quien lo registra y va a su delegado, y solo se borra un ticket recién ingresado."""
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, status, viewsets
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from cuentas.alcance import en_alcance, es_superusuario, perfil_actual
from cuentas.auth import puede_ver
from cuentas.models import Funcionario
from cuentas.servicios import delegado_de, siguiente_codigo
from requerimientos.consultas import tickets_visibles
from requerimientos.models import AreaSoporte, CanalIngreso, Requerimiento, TipoGestion, Vecino


class AccesoTickets(BasePermission):
    message = 'Su perfil no tiene acceso al módulo de tickets.'

    def has_permission(self, request, view):
        view.perfil = perfil_actual(request)  # se lee una vez y lo usan get_queryset y el serializer
        return puede_ver(view.perfil, 'requerimientos')


class TicketSerializer(serializers.ModelSerializer):
    descripcion = serializers.CharField(min_length=10, max_length=5000)
    vecino = serializers.PrimaryKeyRelatedField(queryset=Vecino.objects.none())
    canal_ingreso = serializers.SlugRelatedField(slug_field='nombre', queryset=CanalIngreso.objects.filter(activo=True))
    tipo_gestion = serializers.SlugRelatedField(slug_field='nombre', queryset=TipoGestion.objects.all())
    area = serializers.SlugRelatedField(slug_field='codigo', queryset=AreaSoporte.objects.all())
    funcionario = serializers.SlugRelatedField(slug_field='codigo', queryset=Funcionario.objects.none(),
                                               required=False, allow_null=True)
    delegacion = serializers.CharField(source='delegacion.nombre', read_only=True)

    class Meta:
        model = Requerimiento
        fields = ['codigo', 'descripcion', 'vecino', 'canal_ingreso', 'tipo_gestion', 'area', 'funcionario',
                  'delegacion', 'estado', 'fecha_ingreso', 'fecha_resolucion']
        read_only_fields = ['codigo', 'fecha_ingreso', 'fecha_resolucion']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perfil = self.context.get('perfil')
        if perfil is not None:  # solo vecinos y funcionarios del propio alcance
            self.fields['vecino'].queryset = en_alcance(Vecino.objects.all(), perfil)
            self.fields['funcionario'].queryset = en_alcance(Funcionario.objects.all(), perfil)

    def validate(self, datos):
        perfil = self.context['perfil']
        if self.instance is None:
            # Igual que la web: la delegación es la de quien registra; el superusuario usa la del vecino.
            delegacion = datos['vecino'].delegacion if es_superusuario(perfil) else perfil.delegacion
            if delegacion is None:
                raise serializers.ValidationError('No hay delegación para el ticket: asigne una a su perfil o al vecino.')
            datos['delegacion'] = delegacion
        if not datos.get('funcionario'):
            datos['funcionario'] = delegado_de(datos.get('delegacion') or self.instance.delegacion)
        datos['asignado_a'] = datos['funcionario'].nombre if datos['funcionario'] else ''
        return datos

    def create(self, datos):
        datos['codigo'] = siguiente_codigo(Requerimiento, 'codigo', 'TK-', 4, minimo=1000)
        return super().create(datos)


@extend_schema_view(
    list=extend_schema(summary='Listar tickets de mi alcance (filtro opcional ?estado=Pendiente)'),
    retrieve=extend_schema(summary='Consultar un ticket por código (TK-1001)'),
    create=extend_schema(summary='Crear un ticket (código TK-#### automático; se asigna al delegado si no se indica)'),
    update=extend_schema(summary='Modificar un ticket (al pasar a Resuelto se fija la fecha de resolución)'),
    destroy=extend_schema(summary='Eliminar un ticket recién ingresado (solo Pendiente y sin evidencias)'),
)
class TicketViewSet(viewsets.ModelViewSet):
    serializer_class = TicketSerializer
    permission_classes = [IsAuthenticated, AccesoTickets]
    lookup_field = 'codigo'
    http_method_names = ['get', 'post', 'put', 'delete', 'head', 'options']
    perfil = None

    def get_queryset(self):
        if self.perfil is None:  # generación del esquema de Swagger
            return Requerimiento.objects.none()
        tickets = tickets_visibles(self.perfil)
        estado = self.request.query_params.get('estado')
        if estado:
            tickets = tickets.filter(estado=estado)
        return tickets

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'perfil': self.perfil}

    def destroy(self, request, *args, **kwargs):
        ticket = self.get_object()
        # Un ticket con gestión o evidencias es historia del vecino: se resuelve, no se borra.
        if ticket.estado != Requerimiento.Estado.PENDIENTE or ticket.evidencias.exists():
            return Response({'error': 'Conflict', 'detalle': 'Solo se elimina un ticket Pendiente y sin evidencias; '
                             'los demás se cierran pasando el estado a Resuelto.'}, status=status.HTTP_409_CONFLICT)
        ticket.delete()  # la señal post_delete deja la constancia para que la app móvil también lo quite
        return Response(status=status.HTTP_204_NO_CONTENT)
