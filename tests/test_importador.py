from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from processo_dsl.importador import importar
from processo_dsl.linguagem import ErroDSL, Parser, validar


NS = "http://www.omg.org/spec/BPMN/20100524/MODEL"


def escrever_bpmn(arquivo, corpo):
    arquivo.write_text(f'<definitions xmlns="{NS}">{corpo}</definitions>', encoding="utf-8")


class TestImportador(unittest.TestCase):
    def test_raias_e_chamada_local(self):
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "local.bpmn"
            escrever_bpmn(arquivo, '''
                <process id="p">
                    <laneSet><lane id="r" name="Raia"><flowNodeRef>c</flowNodeRef></lane></laneSet>
                    <callActivity id="c" name="Chamada" calledElement="sub"/>
                </process>
                <process id="sub"><startEvent id="inicio"/></process>
            ''')
            diagramas = Parser(importar(arquivo)).arquivo()
        diagrama, = diagramas
        primeiro, segundo = diagrama.processos
        elemento, = primeiro.elementos
        self.assertEqual(elemento.raia.valor, "r")
        self.assertEqual(elemento.chamada.valor, segundo.id.valor)
        validar(diagramas, {})

    def test_chamada_externa_e_compilacao_independente(self):
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            principal = pasta / "principal.bpmn"
            escrever_bpmn(principal, '''
                <process id="p">
                    <callActivity id="c" name="Subprocesso" calledElement="sub"/>
                </process>
            ''')
            escrever_bpmn(pasta / "Subprocesso.bpmn", '''
                <process id="sub"><startEvent id="inicio"/></process>
            ''')
            fonte = importar(principal)
        diagramas = Parser(fonte).arquivo()
        self.assertEqual(len(diagramas), 2)
        chamada = diagramas[0].processos[0].elementos[0]
        self.assertEqual(chamada.chamada.valor, diagramas[1].processos[0].id.valor)
        validar(diagramas, {})

    def test_rejeita_elemento_fora_do_subconjunto(self):
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "erro.bpmn"
            escrever_bpmn(arquivo, '<process id="p"><parallelGateway id="g"/></process>')
            with self.assertRaisesRegex(ErroDSL, "parallelGateway"):
                importar(arquivo)
