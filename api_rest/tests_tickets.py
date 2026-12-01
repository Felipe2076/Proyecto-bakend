"""CRUD de tickets en la API v2: GET, POST, PUT, DELETE, alcance, delegado automático y validación."""
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.models import Cargo, Delegacion, Funcionario
from requerimientos.models import AreaSoporte, CanalIngreso, Requerimiento, TipoGestion, Vecino

CLAVE = 'Prueba123!'
URL = '/api/v2/tickets/'


class TicketsApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro, _ = Delegacion.objects.get_or_create(nombre='Delegación Centro (prueba tickets)')
        cls.norte, _ = Delegacion.objects.get_or_create(nombre='Delegación Norte (prueba tickets)')
        cls.func = crear_cuenta(codigo='USR-APT1', rut='33100122-8', password=CLAVE, rol_codigo='funcionario',
                                correo='func.apt@example.test', nombre='Beto Prueba (ficticio)', delegacion=cls.centro)
        cls.otro = crear_cuenta(codigo='USR-APT2', rut='33100120-1', password=CLAVE, rol_codigo='funcionario',
                                correo='otro.apt@example.test', nombre='Ana Norte (ficticio)', delegacion=cls.norte)
        delegado = Cargo.objects.create(nombre='Delegado/a de prueba')
        cls.delegado = Funcionario.objects.create(codigo='FUN-DLG1', rut='33100131-0', nombres='Dora',
                                                  apellido_paterno='Delegada', nombre='Dora Delegada (ficticio)',
                                                  cargo=delegado, delegacion=cls.centro)
        cls.vecino = Vecino.objects.create(nombre='Vecina Prueba (ficticio)', delegacion=cls.centro)
        cls.vecino_norte = Vecino.objects.create(nombre='Vecino Norte (ficticio)', delegacion=cls.norte)
        cls.canal = CanalIngreso.objects.create(nombre='Ventanilla (prueba)')
        cls.tipo = TipoGestion.objects.create(nombre='Solicitud (prueba)')
        cls.area = AreaSoporte.objects.create(codigo='AREA-T01', nombre='Aseo y ornato (prueba)')
        comunes = dict(canal_ingreso=cls.canal, tipo_gestion=cls.tipo, area=cls.area)
        cls.ticket = Requerimiento.objects.create(codigo='TK-1001', vecino=cls.vecino, delegacion=cls.centro,
                                                  descripcion='Poda de árbol en la vereda', **comunes)
        cls.ticket_norte = Requerimiento.objects.create(codigo='TK-1002', vecino=cls.vecino_norte,
                                                        delegacion=cls.norte, descripcion='Ticket de otra delegación',
                                                        **comunes)

    def setUp(self):
        cache.clear()
        self.api = APIClient()
        r = self.api.post('/api/v2/token/', {'rut': '33100122-8', 'password': CLAVE}, format='json')
        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + r.json()['access'])

    def datos(self, **cambios):
        return {'descripcion': 'Retiro de escombros en la esquina', 'vecino': self.vecino.pk,
                'canal_ingreso': self.canal.nombre, 'tipo_gestion': self.tipo.nombre, 'area': self.area.codigo,
                'estado': 'Pendiente', **cambios}

    def test_sin_token_401(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_get_lista_solo_mi_delegacion(self):
        r = self.api.get(URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t['codigo'] for t in r.json()['results']], ['TK-1001'])

    def test_filtro_por_estado(self):
        Requerimiento.objects.create(codigo='TK-1009', vecino=self.vecino, delegacion=self.centro, estado='En Proceso',
                                     descripcion='Otro ticket ya en gestión', canal_ingreso=self.canal,
                                     tipo_gestion=self.tipo, area=self.area)
        codigos = lambda q: [t['codigo'] for t in self.api.get(URL + q).json()['results']]
        self.assertEqual(codigos('?estado=Pendiente'), ['TK-1001'])
        self.assertEqual(codigos('?estado=En Proceso'), ['TK-1009'])
        self.assertEqual(sorted(codigos('')), ['TK-1001', 'TK-1009'])  # sin filtro, la lista completa de mi alcance

    def test_get_detalle_y_404_fuera_de_alcance(self):
        self.assertEqual(self.api.get(f'{URL}TK-1001/').json()['delegacion'], self.centro.nombre)
        self.assertEqual(self.api.get(f'{URL}TK-1002/').status_code, 404)

    def test_post_crea_en_mi_delegacion_y_asigna_delegado(self):
        r = self.api.post(URL, self.datos(), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['codigo'], 'TK-1003')
        self.assertEqual(r.json()['delegacion'], self.centro.nombre)
        self.assertEqual(r.json()['funcionario'], 'FUN-DLG1')
        self.assertEqual(Requerimiento.objects.get(codigo='TK-1003').asignado_a, self.delegado.nombre)

    def test_post_valida_campos_y_alcance(self):
        r = self.api.post(URL, self.datos(descripcion='corta', estado='Inventado', vecino=self.vecino_norte.pk,
                                          area='AREA-NO'), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()['detalle']), {'descripcion', 'estado', 'vecino', 'area'})

    def test_put_resuelto_fija_fecha_y_mantiene_codigo(self):
        r = self.api.put(f'{URL}TK-1001/', self.datos(estado='Resuelto'), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['codigo'], 'TK-1001')
        self.assertIsNotNone(r.json()['fecha_resolucion'])

    def test_put_fuera_de_alcance_404(self):
        self.assertEqual(self.api.put(f'{URL}TK-1002/', self.datos(), format='json').status_code, 404)

    def test_delete_pendiente_sin_evidencias(self):
        self.assertEqual(self.api.delete(f'{URL}TK-1001/').status_code, 204)
        self.assertFalse(Requerimiento.objects.filter(codigo='TK-1001').exists())

    def test_delete_con_gestion_409(self):
        Requerimiento.objects.filter(codigo='TK-1001').update(estado='En Proceso')
        r = self.api.delete(f'{URL}TK-1001/')
        self.assertEqual(r.status_code, 409)
        self.assertTrue(Requerimiento.objects.filter(codigo='TK-1001').exists())

    def test_patch_no_habilitado(self):
        self.assertEqual(self.api.patch(f'{URL}TK-1001/', {}, format='json').status_code, 405)
