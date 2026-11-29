from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from test_compilador import BPMN, NS, RAIZ, diagramas


def executar(*argumentos):
    return subprocess.run(
        [sys.executable, "-m", "processo_dsl", *argumentos],
        cwd=RAIZ, capture_output=True, text=True,
    )


class TestCLI(unittest.TestCase):
    def test_tres_comandos_e_parametro(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            fonte = pasta / "exemplo.proc"
            bpm = pasta / "exemplo.bpm"
            auto = pasta / "outro.proc"
            comandos = (
                ("importar", BPMN, fonte),
                ("compilar", fonte, bpm, "--param", "distancia=260"),
                ("converter", BPMN, pasta / "outro.bpm", "--intermediario", auto),
            )
            for comando in comandos:
                with self.subTest(comando=comando[0]):
                    resultado = executar(*comando)
                    self.assertEqual(resultado.returncode, 0, resultado.stderr)
                    self.assertEqual((resultado.stdout, resultado.stderr), ("", ""))
            self.assertEqual(fonte.read_bytes(), auto.read_bytes())
            raiz, = diagramas(bpm)
            coord = {
                a.attrib["Name"]: int(a.find(".//x:Coordinates", NS).attrib["XCoordinate"])
                for a in raiz.findall(".//x:Activity", NS)
            }
            self.assertEqual(coord["Analisar documentos"] - coord["Solicitação recebida"], 260)

    def test_avisos_aparecem_uma_vez_em_stderr(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            bpmn = pasta / "aviso.bpmn"
            bpmn.write_text(
                '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">'
                '<process id="p"><userTask id="a"/></process></definitions>',
                encoding="utf-8",
            )
            fonte = pasta / "aviso.proc"
            bpm = pasta / "aviso.bpm"
            for comando in (("importar", bpmn, fonte), ("converter", bpmn, bpm)):
                with self.subTest(comando=comando[0]):
                    r = executar(*comando)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(r.stdout, "")
                    self.assertEqual(r.stderr.count("Aviso: linha "), 1)
                    self.assertIn("processo sem evento de início", r.stderr)

    def test_dado_isolado_sem_aviso_de_raia_e_erro_preserva_saida(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            fonte = pasta / "dado.proc"
            bpm = pasta / "dado.bpm"
            fonte.write_text('processo p "P" { dado d "Dado" }', encoding="utf-8")
            r = executar("compilar", fonte, bpm)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
            anterior = bpm.read_bytes()
            fonte.write_text('processo p "P" { dado d "Dado" associar d -> ausente }', encoding="utf-8")
            r = executar("compilar", fonte, bpm)
            self.assertEqual(r.returncode, 1)
            self.assertIn("Erro: linha ", r.stderr)
            self.assertEqual(bpm.read_bytes(), anterior)

    def test_extensao_externa_gera_aviso_nos_dois_modos_de_importacao(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            bpmn = pasta / "externo.bpmn"
            bpmn.write_text(
                '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" '
                'xmlns:ext="urn:editor" xmlns:biz="http://www.bizagi.com/bpmn20">'
                '<process id="p"><startEvent id="i"><extensionElements>'
                '<biz:BizagiExtensions/><ext:formulario/>'
                '</extensionElements></startEvent></process></definitions>',
                encoding="utf-8",
            )
            for comando, extensao in (("importar", ".proc"), ("converter", ".bpm")):
                with self.subTest(comando=comando):
                    saida = pasta / ("saida" + extensao)
                    r = executar(comando, bpmn, saida)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertTrue(saida.exists())
                    self.assertEqual(r.stdout, "")
                    self.assertEqual(r.stderr.count("extensão ignorada"), 1)
                    self.assertIn("externo.bpmn, elemento 'i'", r.stderr)
                    self.assertIn("{urn:editor}formulario", r.stderr)
                    self.assertNotIn("BizagiExtensions", r.stderr)

    def test_mostra_varios_erros_sem_gravar_pacote(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            fonte = pasta / "erros.proc"
            bpm = pasta / "erros.bpm"
            fonte.write_text(
                'processo p "P" {\n'
                '    @\n'
                '    tarefa a "Texto aberto\n'
                '    layout espacamento = ]\n'
                '    inicio i "Início"\n'
                '}\n'
                'processo q "Q" {\n'
                '    tarefa ]\n'
                '}\n',
                encoding="utf-8",
            )
            r = executar("compilar", fonte, bpm)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stdout, "")
            self.assertEqual(
                r.stderr.splitlines(),
                [
                    "Erro: linha 2, coluna 5: caractere inesperado '@'",
                    "Erro: linha 3, coluna 14: texto não terminado",
                    "Erro: linha 4, coluna 26: esperado identificador",
                    "Erro: linha 8, coluna 12: esperado identificador",
                ],
            )
            self.assertFalse(bpm.exists())
