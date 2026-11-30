"""CRUD de compromisos en la API v2: GET, POST, PUT, DELETE (anula), alcance, validación e historial."""
import datetime

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from control_gestion.models import CambioCompromiso, Compromiso
from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.models import Delegacion
from requerimientos.models import Vecino

CLAVE = 'Prueba123!'
URL = '/api/v2/compromisos/'


class CompromisosApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro, _ = Delegacion.objects.get_or_create(nombre='Delegación Centro (prueba API)')
        cls.norte, _ = Delegacion.objects.get_or_create(nombre='Delegación Norte (prueba API)')
        cls.func = crear_cuenta(codigo='USR-APC1', rut='33100122-8', password=CLAVE, rol_codigo='funcionario',
                                correo='func.apc@example.test', nombre='Beto Prueba (ficticio)', delegacion=cls.centro)
        cls.otro = crear_cuenta(codigo='USR-APC2', rut='33100120-1', password=CLAVE, rol_codigo='funcionario',
                                correo='otro.apc@example.test', nombre='Ana Norte (ficticio)', delegacion=cls.norte)
        cls.vecino = Vecino.objects.create(nombre='Vecina Prueba (ficticio)', delegacion=cls.centro)
        cls.vecino_norte = Vecino.objects.create(nombre='Vecino Norte (ficticio)', delegacion=cls.norte)
        cls.comp = Compromiso.objects.create(descripcion='Reparar luminaria de la plaza', vecino=cls.vecino,
                                             funcionario=cls.func.funcionario, delegacion=cls.centro,
                                             fecha_compromiso=datetime.date(2026, 12, 15))
        cls.comp_norte = Compromiso.objects.create(descripcion='Compromiso de otra delegación', vecino=cls.vecino_norte,
                                                   funcionario=cls.otro.funcionario, delegacion=cls.norte,
                                                   fecha_compromiso=datetime.date(2026, 12, 15))

    def setUp(self):
        cache.clear()
        self.api = APIClient()
        r = self.api.post('/api/v2/token/', {'rut': '33100122-8', 'password': CLAVE}, format='json')
        self.api.credentials(HTTP_AUTHORIZATION='Bearer ' + r.json()['access'])

    def datos(self, **cambios):
        return {'descripcion': 'Limpiar microbasural del pasaje', 'vecino': self.vecino.pk,
                'funcionario': self.func.funcionario.codigo, 'fecha_compromiso': '2026-12-20',
                'estado': 'INGRESADO', **cambios}

    def test_sin_token_401(self):
        self.assertEqual(APIClient().get(URL).status_code, 401)

    def test_get_lista_solo_mi_delegacion(self):
        r = self.api.get(URL)
        self.assertEqual(r.status_code, 200)
        codigos = [c['codigo'] for c in r.json()['results']]
        self.assertEqual(codigos, [self.comp.codigo])

    def test_get_detalle_y_404_fuera_de_alcance(self):
        r = self.api.get(f'{URL}{self.comp.codigo}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['delegacion'], self.centro.nombre)
        self.assertEqual(self.api.get(f'{URL}{self.comp_norte.codigo}/').status_code, 404)

    def test_post_crea_con_codigo_y_delegacion_del_funcionario(self):
        r = self.api.post(URL, self.datos(), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['codigo'].startswith('TUB-'))
        self.assertEqual(r.json()['delegacion'], self.centro.nombre)

    def test_post_valida_campos(self):
        r = self.api.post(URL, self.datos(descripcion='corta', estado='INVENTADO'), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()['detalle']), {'descripcion', 'estado'})

    def test_post_no_acepta_vecino_ni_funcionario_de_otra_delegacion(self):
        r = self.api.post(URL, self.datos(vecino=self.vecino_norte.pk, funcionario=self.otro.funcionario.codigo),
                          format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.json()['detalle']), {'vecino', 'funcionario'})

    def test_put_modifica_y_deja_historial(self):
        r = self.api.put(f'{URL}{self.comp.codigo}/', self.datos(estado='EN PROCESO'), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['codigo'], self.comp.codigo)  # el código no cambia
        cambio = CambioCompromiso.objects.get(compromiso=self.comp)
        self.assertEqual((cambio.estado_anterior, cambio.estado_nuevo), ('INGRESADO', 'EN PROCESO'))

    def test_put_fuera_de_alcance_404(self):
        self.assertEqual(self.api.put(f'{URL}{self.comp_norte.codigo}/', self.datos(), format='json').status_code, 404)

    def test_delete_anula_sin_borrar(self):
        self.assertEqual(self.api.delete(f'{URL}{self.comp.codigo}/').status_code, 204)
        self.assertFalse(Compromiso.objects.filter(pk=self.comp.pk).exists())  # oculto en todo el sistema
        self.assertIsNotNone(Compromiso.todos.get(pk=self.comp.pk).anulado_en)  # pero sigue en la base
        self.assertEqual(CambioCompromiso.objects.get(compromiso=self.comp).estado_nuevo, 'ANULADO')
        self.assertEqual(self.api.get(f'{URL}{self.comp.codigo}/').status_code, 404)

    def test_patch_no_habilitado(self):
        self.assertEqual(self.api.patch(f'{URL}{self.comp.codigo}/', {}, format='json').status_code, 405)
