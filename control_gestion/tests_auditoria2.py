"""Auditoría 30-11, puntos 10 a 18: anular compromisos, asignación de tickets por código, delegación de
quien registra, actividades propias, sincronización por tramos y cuentas desactivadas. Datos ficticios."""
from datetime import timedelta

from django.test import RequestFactory, TestCase
from django.utils import timezone

from control_gestion import tests_kanban
from control_gestion.api_sincronizacion import _desde, _tramo
from control_gestion.models import Actividad, CambioCompromiso, Compromiso, Meta
from control_gestion.revision import ErrorRevision
from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.models import EstadoRegistro, Funcionario
from cuentas.perfiles import sincronizar_usuario
from requerimientos.models import Requerimiento, Vecino

CLAVE = 'Prueba123!'


class AuditoriaPuntos10a18Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tests_kanban.KanbanTests.setUpTestData.__func__(cls)  # admin (superusuario), funcionario, centro, rural, ticket
        for perfil in (cls.admin, cls.funcionario):
            sincronizar_usuario(perfil)
        cls.vecino = Vecino.objects.create(nombre='Vecina Auditoría', delegacion=cls.centro)

    def entrar(self, perfil):
        self.client.force_login(perfil.user)

    def test_anular_conserva_historial_y_lo_oculta(self):
        c = Compromiso.objects.create(descripcion='Compromiso a anular', vecino=self.vecino, delegacion=self.centro,
                                      funcionario=self.funcionario.funcionario,
                                      fecha_compromiso=timezone.localdate() + timedelta(days=3))
        self.entrar(self.admin)
        self.assertEqual(self.client.post(f'/control/compromisos/{c.codigo}/eliminar/').status_code, 302)
        self.assertFalse(Compromiso.objects.filter(pk=c.pk).exists())
        self.assertIsNotNone(Compromiso.todos.get(pk=c.pk).anulado_en)
        self.assertTrue(CambioCompromiso.objects.filter(compromiso_id=c.pk, estado_nuevo='ANULADO').exists())
        nuevo = Compromiso.objects.create(descripcion='Otro', vecino=self.vecino, delegacion=self.centro,
                                          funcionario=self.funcionario.funcionario,
                                          fecha_compromiso=timezone.localdate())
        self.assertNotEqual(nuevo.codigo, c.codigo)  # el código del anulado no se reutiliza

    def test_ticket_con_asignado_en_texto_cambia_de_estado(self):
        self.entrar(self.admin)
        r = self.client.post(f'/requerimientos/{self.ticket.codigo}/',
                             {'estado_proceso': 'En Proceso', 'funcionario_asignado': '__actual__'})
        self.assertEqual(r.status_code, 302)
        self.ticket.refresh_from_db()
        self.assertEqual((self.ticket.estado, self.ticket.asignado_a), ('En Proceso', 'Equipo original'))

    def test_homonimo_de_otra_delegacion_no_se_asigna(self):
        nombre = 'María Homónima (ficticio)'
        rural = crear_cuenta(codigo='USR-H1', rut='33100170-8', password=CLAVE, rol_codigo='funcionario',
                             correo='h1@example.test', nombre=nombre, delegacion=self.rural).funcionario
        centro = crear_cuenta(codigo='USR-H2', rut='33100171-6', password=CLAVE, rol_codigo='funcionario',
                              correo='h2@example.test', nombre=nombre, delegacion=self.centro).funcionario
        self.entrar(self.admin)
        url = f'/requerimientos/{self.ticket.codigo}/'
        self.client.post(url, {'estado_proceso': 'Pendiente', 'funcionario_asignado': rural.codigo})
        self.ticket.refresh_from_db()
        self.assertNotEqual(self.ticket.funcionario_id, rural.pk)
        self.client.post(url, {'estado_proceso': 'Pendiente', 'funcionario_asignado': centro.codigo})
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.funcionario_id, centro.pk)

    def test_funcionario_ve_solo_sus_actividades(self):
        meta = Meta.objects.create(nombre='Ítem auditoría (ficticio)')
        colega = crear_cuenta(codigo='USR-C1', rut='33100172-4', password=CLAVE, rol_codigo='funcionario',
                              correo='c1@example.test', nombre='Colega Centro (ficticio)', delegacion=self.centro)
        hoy = timezone.localdate()
        propia = Actividad.objects.create(funcionario=self.funcionario.funcionario, delegacion=self.centro, meta=meta,
                                          servicio='Visita propia', fecha_actividad=hoy)
        ajena = Actividad.objects.create(funcionario=colega.funcionario, delegacion=self.centro, meta=meta,
                                         servicio='Visita del colega', fecha_actividad=hoy)
        self.entrar(self.funcionario)
        codigos = [a['id_actividad'] for a in self.client.get('/control/actividades/?trimestre=todos').context['actividades']]
        self.assertIn(propia.codigo, codigos)
        self.assertNotIn(ajena.codigo, codigos)

    def test_sincronizacion_fecha_imposible_y_tramos(self):
        pedido = RequestFactory().get('/', {'desde': '2026-13-01T00:00:00'})
        with self.assertRaises(ErrorRevision) as error:
            _desde(pedido)
        self.assertEqual(error.exception.status, 400)
        filas, corte = _tramo(Funcionario.objects.all(), 'pk', 1)
        self.assertEqual(len(filas), 1)
        self.assertEqual(corte, filas[0].pk)  # hay más: el próximo «desde» sigue desde la última enviada
        self.assertIsNone(_tramo(Funcionario.objects.all(), 'pk', 1000)[1])

    def test_mover_sin_estado_anterior_se_rechaza(self):
        c = Compromiso.objects.create(descripcion='Compromiso concurrencia', vecino=self.vecino, delegacion=self.centro,
                                      funcionario=self.funcionario.funcionario, estado='PENDIENTE',
                                      fecha_compromiso=timezone.localdate() + timedelta(days=3))
        self.entrar(self.admin)
        r = self.client.post('/control/tubo-trabajo/', {'id_compromiso': c.codigo, 'estado': 'REALIZADO'},
                             HTTP_ACCEPT='application/json')
        self.assertEqual(r.status_code, 409)
        c.refresh_from_db()
        self.assertEqual(c.estado, 'PENDIENTE')

    def test_evidencia_desde_el_admin_respeta_la_regla_unica(self):
        from django.contrib.auth.models import Permission, User
        tecnico = User.objects.create_user('tecnico-auditoria', password='x', is_staff=True)
        tecnico.user_permissions.add(Permission.objects.get(codename='view_actividad'))
        self.client.force_login(tecnico)  # cuenta técnica sin perfil municipal
        r = self.client.get('/admin/actividad-evidencia/ACT-001/')
        self.assertEqual(r.status_code, 302)

    def test_desactivar_el_perfil_apaga_el_acceso(self):
        self.funcionario.estado = EstadoRegistro.INACTIVO
        self.funcionario.save()
        self.funcionario.user.refresh_from_db()
        self.assertFalse(self.funcionario.user.is_active)


class TicketEnDelegacionPropiaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tests_kanban.KanbanTests.setUpTestData.__func__(cls)
        sincronizar_usuario(cls.funcionario)

    def test_ventanilla_registra_en_su_delegacion(self):
        self.client.force_login(self.funcionario.user)
        formulario = self.client.get('/requerimientos/nuevo/')
        self.assertEqual(formulario.context['delegaciones'], [self.centro.nombre])
        datos = {'vecino_nombre': 'Vecino Derivado Prueba', 'telefono_whatsapp': '+56900008888',
                 'email': 'derivado@example.test', 'delegacion': self.rural.nombre, 'canal_ingreso': 'Ventanilla',
                 'tipo_entrada': 'CONSULTA', 'area_tematica': 'Operaciones', 'es_extranjero': 'no',
                 'descripcion': 'Ticket de prueba para verificar la delegación de quien registra.'}
        self.client.post('/requerimientos/nuevo/', datos)
        ticket = Requerimiento.objects.filter(vecino__nombre='Vecino Derivado Prueba').first()
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket.delegacion, self.centro)
