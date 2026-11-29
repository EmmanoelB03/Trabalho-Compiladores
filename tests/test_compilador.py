from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from processo_dsl.compilador import compilar
from processo_dsl.importador import importar


RAIZ = Path(__file__).resolve().parents[1]
BPMN = RAIZ / "exemplos" / "solicitacao.bpmn"
PROC = BPMN.with_suffix(".proc")
NS = {"x": "http://www.wfmc.org/2009/XPDL2.2"}


def diagramas(arquivo):
    with ZipFile(arquivo) as pacote:
        if pacote.testzip() is not None:
            raise AssertionError("Pacote .bpm inválido")
        for nome in pacote.namelist():
            if nome.endswith(".diag"):
                with ZipFile(BytesIO(pacote.read(nome))) as diag:
                    if diag.testzip() is not None:
                        raise AssertionError("Pacote .diag inválido")
                    raiz = ET.fromstring(diag.read("Diagram.xml"))
                    if nome != raiz.attrib["Id"] + ".diag":
                        raise AssertionError("ID do diagrama diverge do nome no pacote")
                    yield raiz


class TestCompilador(unittest.TestCase):
    def test_exemplo_de_referencia(self):
        fonte = importar(BPMN)
        self.assertEqual(fonte, PROC.read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "modelo.bpm"
            compilar(fonte, arquivo, {"distancia": 260})
            raiz, = diagramas(arquivo)
        atividades = raiz.findall(".//x:Activity", NS)
        transicoes = raiz.findall(".//x:Transition", NS)
        ids = {atividade.attrib["Id"] for atividade in atividades}
        self.assertEqual(len(atividades), 6)
        self.assertEqual(len(transicoes), 6)
        self.assertEqual({t.attrib["Name"] for t in transicoes}, {"", "Sim", "Não"})
        self.assertTrue(all(t.attrib["From"] in ids and t.attrib["To"] in ids for t in transicoes))

    def test_dois_pools_com_raias_e_associacao(self):
        fonte = '''
        diagrama d "D" {
            processo p "Principal" {
                raia r "Atendimento"
                inicio i "Início" em r
                tarefa a "Responder" em r
                dado resposta "Resposta"
                i -> a [condicao "valida"]
                associar a -> resposta
            }
            processo q "Outro" {
                raia s "Análise"
                inicio j "Começar" em s
                tarefa b "Analisar" em s
                dado pedido "Pedido"
                associar pedido -> b
                j -> b
            }
        }
        '''
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "modelo.bpm"
            compilar(fonte, arquivo, {})
            raiz, = diagramas(arquivo)

        caixas = raiz.findall("./x:Pools/x:Pool/x:NodeGraphicsInfos/x:NodeGraphicsInfo", NS)
        self.assertEqual(len(caixas), 2)
        ys = [int(c.find("x:Coordinates", NS).attrib["YCoordinate"]) for c in caixas]
        self.assertLessEqual(ys[0] + int(caixas[0].attrib["Height"]), ys[1])
        for no in raiz.findall(".//x:Lane", NS):
            self.assertTrue(no.attrib["ParentPool"])
        for tag in ("DataObject", "Association", "DataAssociation"):
            self.assertEqual(len(raiz.findall(f".//x:{tag}", NS)), 2)
        self.assertEqual(raiz.findtext(".//x:Condition/x:Expression", namespaces=NS), "valida")

    def test_tipos_de_atividade(self):
        fonte = '''
        processo p "P" {
            inicio i "Início"
            fim f "Fim"
            tarefa t "Usuário"
            atividade a "Genérica"
            exclusivo g "Decisão"
            manual m "Manual"
            envio e "Envio"
            recepcao r "Recepção"
            enlace_envio l "Ligação"
            enlace_recepcao c "Ligação"
            mensagem_recepcao ms "Mensagem"
            chamada ch "Chamada" chama sub
            i -> t -> a -> g -> m -> e -> r -> l
            c -> ms -> ch -> f
        }
        processo sub "Subprocesso" {
            inicio i "Início"
        }
        '''
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "tipos.bpm"
            compilar(fonte, arquivo, {})
            principal, sub = diagramas(arquivo)
        atividades = {
            a.attrib["Name"]: a for a in principal.findall(".//x:Activity", NS)
            if a.attrib["Name"] != "Ligação"
        }
        generica = atividades["Genérica"].find("x:Implementation/x:Task", NS)
        self.assertIsNotNone(generica)
        self.assertEqual(len(generica), 0)
        for nome, tipo in (
            ("Usuário", "TaskUser"), ("Manual", "TaskManual"),
            ("Envio", "TaskSend"), ("Recepção", "TaskReceive"),
        ):
            with self.subTest(nome=nome):
                self.assertIsNotNone(atividades[nome].find(f"x:Implementation/x:Task/x:{tipo}", NS))
        for nome, caminho in (
            ("Início", "x:Event/x:StartEvent"), ("Fim", "x:Event/x:EndEvent"),
            ("Decisão", "x:Route"), ("Mensagem", ".//x:TriggerResultMessage"),
        ):
            with self.subTest(nome=nome):
                self.assertIsNotNone(atividades[nome].find(caminho, NS))
        enlaces = principal.findall(".//x:TriggerResultLink", NS)
        self.assertCountEqual([no.get("CatchThrow") for no in enlaces], ["THROW", None])
        chamada = atividades["Chamada"].find(".//x:SubFlow", NS)
        self.assertEqual(chamada.attrib["Id"], sub.find(".//x:WorkflowProcess", NS).attrib["Id"])

    def test_ciclo_preserva_ordem_entre_atividades_e_rota_livre(self):
        declaracoes = [
            'inicio i "I"', 'fim f "F"', 'tarefa c "C"',
            'tarefa b "B"', 'exclusivo g "G"', 'tarefa a "A"',
        ]
        fluxos = 'i -> a -> g g -> a ["retorno"] g -> b -> c -> f'
        for ordem in (declaracoes, list(reversed(declaracoes))):
            with self.subTest(ordem=ordem), TemporaryDirectory() as tmp:
                arquivo = Path(tmp) / "ciclo.bpm"
                compilar("processo p \"P\" {" + "\n".join(ordem) + "\n" + fluxos + "}", arquivo, {})
                raiz, = diagramas(arquivo)
                atividades = raiz.findall(".//x:Activity", NS)
                caixas = {}
                for atividade in atividades:
                    grafico = atividade.find("x:NodeGraphicsInfos/x:NodeGraphicsInfo", NS)
                    x, y = ponto(grafico.find("x:Coordinates", NS))
                    caixas[atividade.attrib["Name"]] = (
                        x, y, x + int(grafico.attrib["Width"]), y + int(grafico.attrib["Height"])
                    )
                xs = [caixas[nome][0] for nome in ("I", "A", "G", "B", "C", "F")]
                self.assertEqual(sorted(set(xs)), xs)
                transicoes = raiz.findall(".//x:Transition", NS)
                self.assertEqual(len(transicoes), 6)
                retorno = next(t for t in transicoes if t.attrib["Name"] == "retorno")
                pontos = [ponto(c) for c in retorno.findall(".//x:Coordinates", NS)]
                self.assertGreaterEqual(len(pontos), 4)
                pool = raiz.find("./x:Pools/x:Pool/x:NodeGraphicsInfos/x:NodeGraphicsInfo", NS)
                px, py = ponto(pool.find("x:Coordinates", NS))
                limites = (px, py, px + int(pool.attrib["Width"]), py + int(pool.attrib["Height"]))
                for x, y in pontos:
                    self.assertTrue(limites[0] <= x <= limites[2] and limites[1] <= y <= limites[3])
                for inicio, fim in zip(pontos, pontos[1:]):
                    for caixa in caixas.values():
                        self.assertFalse(cruza_interior(inicio, fim, caixa))

    def test_cadeia_longa_e_processo_sem_raiz(self):
        cadeias = (
            (['tarefa a "A"', 'tarefa b "B"'], "a -> b -> a a -> a", 3),
            ([f'tarefa a{i} ""' for i in range(5000)],
             " -> ".join(f"a{i}" for i in range(5000)), 4999),
        )
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "modelo.bpm"
            for nos, fluxo, total in cadeias:
                with self.subTest(total=total):
                    compilar('processo p "P" {\n' + '\n'.join(nos) + '\n' + fluxo + '}', arquivo, {})
                    raiz, = diagramas(arquivo)
                    self.assertEqual(len(raiz.findall(".//x:Transition", NS)), total)


def ponto(no):
    return int(no.attrib["XCoordinate"]), int(no.attrib["YCoordinate"])


def cruza_interior(inicio, fim, caixa):
    x1, y1 = inicio
    x2, y2 = fim
    esquerda, topo, direita, fundo = caixa
    if y1 == y2:
        return topo < y1 < fundo and min(x1, x2) < direita and max(x1, x2) > esquerda
    if x1 == x2:
        return esquerda < x1 < direita and min(y1, y2) < fundo and max(y1, y2) > topo
    raise AssertionError("A rota de retorno deve ter segmentos ortogonais")
