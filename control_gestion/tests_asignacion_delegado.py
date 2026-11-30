"""El responsable de una actividad de organización y de un ticket nuevo es el delegado de la delegación. Datos ficticios."""
from django.test import TestCase

from control_gestion.forms import EventoAgendaForm
from cuentas.fabrica_pruebas import crear_cuenta
from cuentas.models import Cargo, Delegacion
from cuentas.servicios import delegado_de


class AsignacionDelegadoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.centro, _ = Delegacion.objects.get_or_create(nombre='Centro (prueba asignación)')
        cls.sin_delegado, _ = Delegacion.objects.get_or_create(nombre='Sin delegado (prueba)')
        cargo = Cargo.objects.create(nombre='Delegada territorial (prueba)')
        cls.delegada = crear_cuenta(codigo='USR-AD1', rut='33100150-3', password='Prueba123!', rol_codigo='funcionario',
                                    correo='delegada@example.test', nombre='Dora Delegada (ficticio)', delegacion=cls.centro,
                                    cargo=cargo)
        cls.otro = crear_cuenta(codigo='USR-AD2', rut='33100151-1', password='Prueba123!', rol_codigo='funcionario',
                                correo='otro@example.test', nombre='Otto Funcionario (ficticio)', delegacion=cls.centro)
        cls.admin = crear_cuenta(codigo='USR-AD3', rut='33100152-K', password='Prueba123!', rol_codigo='administrador',
                                 correo='admin@example.test', nombre='Ada Administradora (ficticio)', delegacion=cls.sin_delegado)

    def test_delegado_por_cargo_y_respaldo_administrador(self):
        self.assertEqual(delegado_de(self.centro), self.delegada.funcionario)
        self.assertEqual(delegado_de(self.sin_delegado), self.admin.funcionario)
        self.assertIsNone(delegado_de(None))

    def test_actividad_de_organizacion_no_elige_funcionario(self):
        form = EventoAgendaForm(data={'titulo': 'Asamblea ficticia', 'tipo': 'Asamblea', 'fecha': '2026-12-10', 'hora': '18:00',
                                      'delegacion': self.centro.pk, 'lugar': 'Sede', 'responsable': self.otro.funcionario.pk})
        self.assertNotIn('responsable', form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save().responsable, self.delegada.funcionario)
