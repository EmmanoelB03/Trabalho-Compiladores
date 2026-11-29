from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from processo_dsl.compilador import compilar
from processo_dsl.importador import importar
from processo_dsl.linguagem import ErroDSL, Parser, validar
from test_compilador import NS as XPDL, diagramas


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
            escrever_bpmn(arquivo, '<process id="p"><inclusiveGateway id="g"/></process>')
            with self.assertRaisesRegex(ErroDSL, "inclusiveGateway"):
                importar(arquivo)

    def test_associacoes_com_propriedade_e_porta_de_saida(self):
        corpo = '''
            <process id="p">
                <startEvent id="i"/>
                <dataObject id="entrada" name="Entrada"/>
                <dataObjectReference id="visual" dataObjectRef="entrada"/>
                <dataObject id="anexo" name="Anexo"/>
                <dataObject id="saida" name="Saída"/>
                <userTask id="a" name="Processar">
                    <property id="param"/>
                    <ioSpecification>
                        <dataOutput id="resultado"><dataState id="estado"/></dataOutput>
                        <inputSet id="inputs"/>
                        <outputSet id="outputs"><dataOutputRefs>resultado</dataOutputRefs></outputSet>
                    </ioSpecification>
                    <dataInputAssociation id="ler">
                        <sourceRef>entrada</sourceRef><sourceRef>anexo</sourceRef>
                        <targetRef>param</targetRef>
                    </dataInputAssociation>
                    <dataOutputAssociation id="gravar">
                        <sourceRef>resultado</sourceRef><targetRef>saida</targetRef>
                    </dataOutputAssociation>
                </userTask>
                <association id="visual_entrada" sourceRef="visual" targetRef="a"/>
                <sequenceFlow id="fluxo" sourceRef="i" targetRef="a"/>
            </process>
        '''
        with TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            arquivo = pasta / "dados.bpmn"
            escrever_bpmn(arquivo, corpo)
            fonte = importar(arquivo)
            saida = pasta / "dados.bpm"
            compilar(fonte, saida, {})
            raiz, = diagramas(saida)

        self.assertEqual(fonte.count("associar"), 3)
        self.assertIn("associar visual -> a", fonte)
        self.assertIn("associar anexo -> a", fonte)
        self.assertIn("associar a -> saida", fonte)
        atividade = raiz.find(".//x:Activity[@Name='Processar']", XPDL)
        artefatos = {d.attrib["Name"]: d.attrib["Id"] for d in raiz.findall(".//x:DataObject", XPDL)}
        self.assertCountEqual(
            [entrada.attrib["ArtifactId"] for entrada in atividade.findall(".//x:Input", XPDL)],
            [artefatos["Entrada"], artefatos["Anexo"]],
        )
        self.assertEqual(atividade.find(".//x:Output", XPDL).attrib["ArtifactId"], artefatos["Saída"])
        self.assertEqual(len(raiz.findall(".//x:DataAssociation", XPDL)), 3)

    def test_rejeita_associacoes_sem_porta_local_ou_com_transformacao(self):
        corpo = '''
            <process id="p">
                <dataObject id="entrada"/>
                <userTask id="a">
                    <property id="local"/>
                    <dataInputAssociation id="dados">
                        <sourceRef>entrada</sourceRef><targetRef>PORTA</targetRef>
                        TRANSFORMACAO
                    </dataInputAssociation>
                </userTask>
            </process>
        '''
        with TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "dados.bpmn"
            for porta, transformacao, erro in (
                ("ausente", "", "porta desconhecida"),
                ("local", "<transformation/>", "transformation"),
            ):
                escrever_bpmn(
                    arquivo, corpo.replace("PORTA", porta).replace("TRANSFORMACAO", transformacao)
                )
                with self.subTest(porta=porta), self.assertRaisesRegex(ErroDSL, erro):
                    importar(arquivo)

    def test_importa_e_compila_gateway_paralelo(self):
        fluxos = (("i", "abrir"), ("abrir", "a"), ("abrir", "b"), ("a", "fechar"),
                  ("b", "fechar"), ("fechar", "f"))
        elementos = '''
            <startEvent id="i"/>
            <parallelGateway id="abrir" name="Abrir"/>
            <userTask id="a"/><userTask id="b"/>
            <parallelGateway id="fechar" name="Fechar"/>
            <exclusiveGateway id="x" name="Exclusivo"/>
            <endEvent id="f"/>
        '''
        elementos += "".join(
            f'<sequenceFlow id="s{n}" sourceRef="{a}" targetRef="{b}"/>'
            for n, (a, b) in enumerate(fluxos)
        )
        with TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "paralelo.bpmn"
            saida = entrada.with_suffix(".bpm")
            escrever_bpmn(entrada, f'<process id="p">{elementos}</process>')
            fonte = importar(entrada)
            compilar(fonte, saida, {})
            raiz, = diagramas(saida)
        ids = {a.attrib["Name"]: a for a in raiz.findall(".//x:Activity", XPDL)}
        transicoes = raiz.findall(".//x:Transition", XPDL)
        self.assertEqual(len(transicoes), 6)
        for nome, direcao in (("Abrir", "From"), ("Fechar", "To")):
            self.assertEqual(ids[nome].find("x:Route", XPDL).attrib["GatewayType"], "Parallel")
            self.assertEqual(sum(t.attrib[direcao] == ids[nome].attrib["Id"] for t in transicoes), 2)
        self.assertIsNone(ids["Exclusivo"].find("x:Route", XPDL).get("GatewayType"))

    def test_fluxos_de_mensagem_entre_atividades_e_pools(self):
        corpo = '''
            <collaboration id="d">
                <participant id="A" processRef="a"/>
                <participant id="B" processRef="b"/>
                <messageFlow id="ab" name="Pedido" sourceRef="enviar" targetRef="receber"/>
                <messageFlow id="ba" name="Retorno" sourceRef="B" targetRef="A"/>
            </collaboration>
            <process id="a" name="A">
                <startEvent id="i"/><userTask id="enviar" name="Enviar"/>
                <sequenceFlow id="s" sourceRef="i" targetRef="enviar"/>
            </process>
            <process id="b" name="B">
                <receiveTask id="receber" name="Receber"/>
            </process>
        '''
        with TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "mensagem.bpmn"
            saida = entrada.with_suffix(".bpm")
            escrever_bpmn(entrada, corpo)
            fonte = importar(entrada)
            self.assertIn('mensagem a.enviar -> b.receber "Pedido"', fonte)
            self.assertIn('mensagem b -> a "Retorno"', fonte)
            compilar(fonte, saida, {})
            raiz, = diagramas(saida)

        pools = {p.get("Name"): p.get("Id") for p in raiz.findall(".//x:Pool", XPDL)}
        nos = {a.get("Name"): a.get("Id") for a in raiz.findall(".//x:Activity", XPDL)}
        arestas = {m.get("Name"): m for m in raiz.findall("./x:MessageFlows/x:MessageFlow", XPDL)}
        self.assertEqual(set(arestas), {"Pedido", "Retorno"})
        for nome, origem, destino in (
            ("Pedido", nos["Enviar"], nos["Receber"]),
            ("Retorno", pools["B"], pools["A"]),
        ):
            with self.subTest(nome=nome):
                elemento = arestas[nome]
                self.assertEqual((elemento.get("Source"), elemento.get("Target")), (origem, destino))
                self.assertGreaterEqual(len(elemento.findall(".//x:Coordinates", XPDL)), 2)
        self.assertEqual(len(raiz.findall(".//x:Transition", XPDL)), 1)
