"""Correcciones de la auditoría del 30-11-2026: login, recuperación, tokens de la API v2, asistente y cargos.
Datos ficticios."""
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from control_gestion.asistente import _CODIGO
from control_gestion.evidencias import es_cargo_delegado
from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.models import Delegacion
from cuentas.servicios import anular_tokens_api
from cuentas.views import _next_seguro

CLAVE = 'Prueba123!'


class ReglasSimplesTests(SimpleTestCase):
    def test_asistente_no_confunde_palabras_con_codigos(self):
        for frase in ('¿Cómo registro una actividad?', 'organizaciones', 'el tubo de trabajo'):
            self.assertIsNone(_CODIGO.search(frase), frase)
        for frase in ('estado del TK-1001', 'tub 7', 'ACT-012'):
            self.assertIsNotNone(_CODIGO.search(frase), frase)

    def test_next_solo_acepta_rutas_internas(self):
        for malo in ('/\\sitio-malo.example', '//sitio-malo.example', 'https://sitio-malo.example', '', None):
            self.assertEqual(_next_seguro(malo), '/', malo)
        self.assertEqual(_next_seguro('/control/tubo-trabajo/?vista=tabla'), '/control/tubo-trabajo/?vista=tabla')

    def test_cargo_delegado_por_palabra_completa(self):
        self.assertTrue(es_cargo_delegado('Delegada territorial'))
        self.assertTrue(es_cargo_delegado('Delegado'))
        self.assertFalse(es_cargo_delegado('Subdelegado'))
        self.assertFalse(es_cargo_delegado('Asistente de delegación'))


class LoginYTokensTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        centro, _ = Delegacion.objects.get_or_create(nombre='Centro (prueba auditoría)')
        cls.cuenta = crear_cuenta(codigo='USR-AU1', rut='33100160-0', password=CLAVE, rol_codigo='funcionario',
                                  correo='auditoria@example.test', nombre='Aldo Auditoría (ficticio)', delegacion=centro)
        cls.rut = cls.cuenta.user.username

    @override_settings(SIGED_LIMITE_LOGIN_CUENTA=3, SIGED_PROXY_CONFIABLE=[])
    def test_intentos_ajenos_no_bloquean_al_titular_en_otro_equipo(self):
        for _ in range(3):
            self.client.post('/login/', {'rut': self.rut, 'password': 'mala'}, REMOTE_ADDR='10.0.0.1')
        self.assertEqual(self.client.post('/login/', {'rut': self.rut, 'password': 'mala'},
                                          REMOTE_ADDR='10.0.0.1').status_code, 429)
        self.assertEqual(self.client.post('/login/', {'rut': self.rut, 'password': CLAVE},
                                          REMOTE_ADDR='10.0.0.2').status_code, 302)

    @override_settings(SIGED_LIMITE_LOGIN_IP=2, SIGED_PROXY_CONFIABLE=[])
    def test_un_ingreso_correcto_no_reinicia_la_cuota_de_la_ip(self):
        self.client.post('/login/', {'rut': '11111111-1', 'password': 'x'}, REMOTE_ADDR='10.0.0.3')
        self.assertEqual(self.client.post('/login/', {'rut': self.rut, 'password': CLAVE},
                                          REMOTE_ADDR='10.0.0.3').status_code, 302)
        self.client.post('/logout/')
        self.assertEqual(self.client.post('/login/', {'rut': '22222222-2', 'password': 'x'},
                                          REMOTE_ADDR='10.0.0.3').status_code, 429)

    def test_refresh_usado_o_anulado_ya_no_sirve(self):
        api = APIClient()
        tokens = api.post('/api/v2/token/', {'rut': self.rut, 'password': CLAVE}, format='json').json()
        self.assertEqual(api.post('/api/v2/token/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 200)
        self.assertEqual(api.post('/api/v2/token/refresh/', {'refresh': tokens['refresh']}, format='json').status_code, 401)
        nuevo = api.post('/api/v2/token/', {'rut': self.rut, 'password': CLAVE}, format='json').json()
        anular_tokens_api(self.cuenta.user)  # lo que hace el cambio de clave
        self.assertEqual(api.post('/api/v2/token/refresh/', {'refresh': nuevo['refresh']}, format='json').status_code, 401)

    def test_regla_unica_de_alcance(self):
        from cuentas.alcance import en_alcance
        from cuentas.models import Funcionario
        otra, _ = Delegacion.objects.get_or_create(nombre='Otra (prueba auditoría)')
        qs = Funcionario.objects.filter(pk=self.cuenta.funcionario_id)
        self.assertEqual(list(en_alcance(qs, self.cuenta)), [self.cuenta.funcionario])
        self.cuenta.delegacion = otra  # mismo perfil en otra delegación: ya no ve la fila
        self.assertEqual(list(en_alcance(qs, self.cuenta)), [])  # «propio» lo cubre tests_auditoria2 (actividades)

    def test_verificar_codigo_movil_tiene_cuota(self):
        api = APIClient()
        respuestas = [api.post('/api/v1/recuperar/verificar/', {'correo': 'auditoria@example.test', 'codigo': '000000'},
                               format='json', secure=True).status_code for _ in range(11)]
        self.assertEqual(respuestas[:10], [422] * 10)
        self.assertEqual(respuestas[10], 429)
