"""Evidencia en Excel (.xlsx): se acepta un libro real; se rechazan archivos falsos y planillas con macros."""
import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from control_gestion.evidencias import formato, tipo_evidencia, validar_archivo


def libro(*extra):
    datos = io.BytesIO()
    with zipfile.ZipFile(datos, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('xl/workbook.xml', '<workbook/>')
        for nombre in extra:
            z.writestr(nombre, 'x')
    return SimpleUploadedFile('planilla.xlsx', datos.getvalue())


class EvidenciaExcelTests(SimpleTestCase):
    def test_acepta_un_excel_real(self):
        validar_archivo(libro())

    def test_rechaza_macros(self):
        with self.assertRaisesMessage(ValueError, 'macros'):
            validar_archivo(libro('xl/vbaProject.bin'))

    def test_rechaza_un_falso_xlsx(self):
        with self.assertRaisesMessage(ValueError, 'Excel'):
            validar_archivo(SimpleUploadedFile('planilla.xlsx', b'no soy un zip'))
        datos = io.BytesIO()
        with zipfile.ZipFile(datos, 'w') as z:
            z.writestr('otra/cosa.txt', 'x')
        with self.assertRaisesMessage(ValueError, 'Excel'):
            validar_archivo(SimpleUploadedFile('planilla.xlsx', datos.getvalue()))

    def test_sigue_rechazando_otros_tipos(self):
        with self.assertRaises(ValueError):
            validar_archivo(SimpleUploadedFile('virus.exe', b'MZ'))

    def test_formato_y_tipo(self):
        self.assertEqual((formato('a.xlsx'), tipo_evidencia('a.xlsx')), ('excel', 'PLANILLA'))
        self.assertEqual((formato('a.PDF'), tipo_evidencia('a.pdf')), ('pdf', 'DOCUMENTO'))
        self.assertEqual((formato('a.jpg'), tipo_evidencia('a.jpg')), ('imagen', 'FOTO'))
