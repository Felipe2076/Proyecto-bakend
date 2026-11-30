"""Asistente propio de SIGED (sin IA externa): validaciones, permisos, temas, códigos, RUT y cifras. Datos ficticios."""
import json
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from control_gestion import asistente
from control_gestion.models import Compromiso
from control_gestion.tests_movil import MovilTests
from requerimientos.models import Vecino


class AsistenteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        MovilTests.setUpTestData.__func__(cls)  # delegaciones centro/rural y cuentas ficticias (cls.fun = funcionario centro)
        Vecino.objects.create(nombre='María José González', rut='33500001-3', delegacion=cls.centro)
        Vecino.objects.create(nombre='Vecina Rural Escondida', delegacion=cls.rural)

    def setUp(self):
        cache.clear()
        self.client.force_login(self.fun.user)

    def pedir(self, pregunta):
        return self.client.post(reverse('asistente'), json.dumps({'pregunta': pregunta}),
                                content_type='application/json', secure=True)

    def test_sin_sesion_no_responde(self):
        self.client.logout()
        self.assertIn(self.pedir('hola').status_code, (302, 401))

    def test_valida_la_pregunta(self):
        self.assertEqual(self.pedir('   ').status_code, 400)
        self.assertEqual(self.pedir('x' * 301).status_code, 400)
        r = self.client.post(reverse('asistente'), 'no es json', content_type='application/json', secure=True)
        self.assertEqual(r.status_code, 400)

    def test_explica_como_subir_evidencia_aunque_tenga_faltas(self):
        r = self.pedir('como subo una evidensia').json()['respuesta']
        self.assertIn('Evidencias', r)
        self.assertIn('/control/tubo-trabajo/', r)

    def test_busca_por_nombre_y_respeta_la_delegacion(self):
        self.assertIn('María José González', self.pedir('busca a maria gonzalez').json()['respuesta'])
        self.assertNotIn('Escondida', self.pedir('vecina escondida').json()['respuesta'])

    def test_busca_por_rut(self):
        self.assertIn('María José González', self.pedir('quién es 33.500.001-3').json()['respuesta'])

    def test_codigo_que_no_existe(self):
        self.assertIn('No encontré **TK-9999**', self.pedir('dame el TK-9999').json()['respuesta'])

    def test_cifras_de_vencidos(self):
        vecino = Vecino.objects.get(rut='33500001-3')
        Compromiso.objects.create(descripcion='Compromiso vencido ficticio', vecino=vecino, funcionario=self.fun.funcionario,
                                  delegacion=self.centro, fecha_compromiso=timezone.localdate() - timedelta(days=3))
        r = self.pedir('cuántos vencidos tengo').json()['respuesta']
        self.assertIn('**1** compromisos vencidos', r)

    def test_no_recomienda_pantallas_sin_permiso(self):
        r = self.pedir('crear usuario nuevo').json()['respuesta']
        self.assertNotIn('/administracion/usuarios/', r)

    def test_sin_coincidencias_ofrece_ayuda(self):
        d = self.pedir('zzqx wwvv').json()
        self.assertIn('Puedo ayudarte', d['respuesta'])
        self.assertTrue(d['sugerencias'])

    def test_limite_de_preguntas(self):
        asistente.LIMITE_POR_USUARIO, antes = 2, asistente.LIMITE_POR_USUARIO
        try:
            self.assertEqual([self.pedir('hola').status_code for _ in range(3)], [200, 200, 429])
        finally:
            asistente.LIMITE_POR_USUARIO = antes
