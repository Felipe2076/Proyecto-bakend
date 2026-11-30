"""Segunda auditoría 30-11: correo y estado en «Modificar usuario», foto del superusuario y tickets sin
delegación. Datos ficticios."""
from django.test import RequestFactory, TestCase

from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.fotos import puede_ver_foto
from cuentas.mantenedores import MANTENEDORES
from cuentas.models import Delegacion

CLAVE = 'Prueba123!'


class SegundaAuditoriaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro, _ = Delegacion.objects.get_or_create(nombre='Centro (prueba auditoría 2)')
        cls.admin = crear_cuenta(codigo='USR-B1', rut='33100180-5', password=CLAVE, rol_codigo='administrador',
                                 correo='admin.b@example.test', nombre='Berta Admin (ficticio)', delegacion=cls.centro)
        cls.colega = crear_cuenta(codigo='USR-B2', rut='33100181-3', password=CLAVE, rol_codigo='funcionario',
                                  correo='colega.b@example.test', nombre='Carlos Colega (ficticio)', delegacion=cls.centro)
        cls.super = crear_cuenta(codigo='USR-B3', rut='33100182-1', password=CLAVE, rol_codigo='superusuario',
                                 correo='super.b@example.test', nombre='Sara Super (ficticio)', delegacion=cls.centro)

    def formulario(self, quien, editado):
        mant = next(m for m in MANTENEDORES if m.modelo.__name__ == 'Usuario')
        pedido = RequestFactory().get('/')
        pedido._perfil_siged = quien
        return mant.formulario(pedido, instance=editado)

    def test_administrador_no_cambia_correo_ni_su_propio_estado(self):
        self.assertTrue(self.formulario(self.admin, self.colega).fields['correo'].disabled)
        self.assertFalse(self.formulario(self.admin, self.colega).fields['estado'].disabled)
        self.assertTrue(self.formulario(self.admin, self.admin).fields['estado'].disabled)
        self.assertFalse(self.formulario(self.super, self.colega).fields['correo'].disabled)

    def test_foto_del_superusuario_no_la_ve_su_delegacion(self):
        self.assertFalse(puede_ver_foto(self.colega, self.super))
        self.assertTrue(puede_ver_foto(self.colega, self.admin))
        self.assertTrue(puede_ver_foto(self.super, self.colega))

    def test_sin_delegacion_no_registra_tickets(self):
        self.colega.delegacion = None
        self.colega.save()
        self.client.force_login(self.colega.user)
        respuesta = self.client.get('/requerimientos/nuevo/')
        self.assertEqual((respuesta.status_code, respuesta['Location']), (302, '/'))
