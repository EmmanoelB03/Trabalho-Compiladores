import unittest

from processo_dsl.linguagem import ErroDSL, Parser, tokens, validar


def analisar(fonte, parametros=None):
    return validar(Parser(fonte).arquivo(), parametros or {})


class TestLinguagem(unittest.TestCase):
    def test_fluxo_e_tokens(self):
        fonte = 'processo p "P" {\n# início\ninicio i "I"\ntarefa a "A"\nfim f "F"\ni -> a ["Sim" condicao "x"] -> f\n}'
        seta = next(t for t in tokens(fonte) if t.valor == "->")
        self.assertEqual((seta.linha, seta.coluna), (6, 3))
        diagrama, = Parser(fonte).arquivo()
        processo, = diagrama.processos
        self.assertEqual(
            [(f.origem.valor, f.destino.valor, f.rotulo, f.condicao) for f in processo.fluxos],
            [("i", "a", "Sim", "x"), ("a", "f", "", None)],
        )
        self.assertEqual(analisar(fonte).avisos, [])

    def test_erros_com_posicao(self):
        casos = (
            ('processo p "P" {\n@ }', "linha 2, coluna 1: caractere inesperado"),
            ('processo p "P\n{}', "linha 1, coluna 12: texto não terminado"),
            ('processo p "P" {\ninicio i "I"\ni -> }', "linha 3, coluna 6: esperado identificador"),
            ('processo p "P" {\ninicio i "I"\ni -> a\n}', "linha 3, coluna 6: elemento 'a' não declarado"),
        )
        for fonte, mensagem in casos:
            with self.subTest(mensagem=mensagem), self.assertRaises(ErroDSL) as erro:
                analisar(fonte)
            self.assertIn(mensagem, str(erro.exception))

    def test_enlaces_entre_pools_e_mensagem(self):
        fonte = '''
        diagrama d "D" {
            processo p "P" {
                inicio i "I"
                enlace_envio e "Ligação"
                enlace_envio outro "Ligação"
                i -> e
                i -> outro
            }
            processo q "Q" {
                inicio i "I"
                enlace_recepcao r "Ligação"
                mensagem_recepcao m "Mensagem"
                fim f "F"
                r -> m -> f
            }
        }
        '''
        self.assertEqual(analisar(fonte).avisos, [])

    def test_erros_de_enlace(self):
        modelo = 'processo p "P" { inicio i "I" enlace_envio e "L" enlace_recepcao r "L" %s }'
        for fonte, erro in (
            (modelo % 'e -> r', "não pode ter fluxo de saída"),
            (modelo % 'i -> r', "não pode receber fluxo"),
            (modelo.replace('enlace_recepcao r "L"', 'enlace_recepcao r "Outro"') % '',
             "sem recepção no diagrama"),
        ):
            with self.subTest(erro=erro), self.assertRaisesRegex(ErroDSL, "linha .*" + erro):
                analisar(fonte)

    def test_avisos_de_topologia_e_associacoes(self):
        fonte = '''processo p "P" {
            tarefa t "T"
            tarefa u "U"
            exclusivo g "G"
            enlace_recepcao r "L"
            associar t -> u
            t -> u
            t -> u
            t -> u [condicao "outra"]
        }'''
        avisos = [str(a) for a in analisar(fonte).avisos]
        for texto in ("associação deveria", "sem evento de início", "fluxo repetido",
                      "gateway exclusivo sem fluxo de saída", "sem envio correspondente"):
            self.assertEqual(sum(texto in aviso for aviso in avisos), 1)
        self.assertTrue(all(aviso.startswith("linha ") for aviso in avisos))

    def test_aviso_de_recebimento_ambiguo(self):
        resultado = analisar('''
        processo p "P" {
            inicio i "I"
            enlace_envio e "L"
            enlace_recepcao a "L"
            enlace_recepcao b "L"
        }''')
        self.assertCountEqual(
            [a.mensagem for a in resultado.avisos],
            ["recepção ambígua para o enlace 'L'", "recepção repetida do enlace 'L' no processo"],
        )

    def test_espacamento_preserva_intervalo_anterior(self):
        modelo = '''processo p "P" {
            inicio i "I"
            parametro d: inteiro = 180
            layout espacamento = %s
        }'''
        for valor in (1, 119, 120, 180, 260, 1000, 1001):
            with self.subTest(valor=valor):
                self.assertEqual(analisar(modelo % valor).espacamentos["p"], valor)
                self.assertEqual(analisar(modelo % "d", {"d": valor}).espacamentos["p"], valor)
        for fonte, parametros in ((modelo % 0, {}), (modelo % "d", {"d": 0})):
            with self.assertRaisesRegex(ErroDSL, "espaçamento precisa ser um inteiro positivo"):
                analisar(fonte, parametros)

    def test_paralelo_ainda_pode_ser_identificador(self):
        fonte = '''processo paralelo "P" {
            inicio i "I"
            tarefa paralelo "Tarefa"
            paralelo bifurcacao "Gateway"
            fim f "F"
            i -> paralelo
            paralelo -> bifurcacao -> f
        }'''
        diagrama, = Parser(fonte).arquivo()
        processo, = diagrama.processos
        self.assertEqual(
            [(e.tipo, e.id.valor) for e in processo.elementos],
            [("inicio", "i"), ("tarefa", "paralelo"), ("paralelo", "bifurcacao"), ("fim", "f")],
        )
        self.assertEqual(analisar(fonte).avisos, [])

    def test_mensagem_exige_pontas_no_diagrama_e_pools_diferentes(self):
        modelo = '''
        diagrama d "D" {
            processo a "A" { inicio i "I" }
            processo b "B" { inicio i "I" }
            mensagem a.i -> %s "Mensagem"
        }'''
        self.assertEqual(analisar(modelo % "b.i").avisos, [])
        for ponta, mensagem in (
            ("a.i", "pools diferentes"),
            ("b.ausente", "elemento 'ausente' não declarado"),
            ("externo.i", "processo 'externo' não declarado"),
        ):
            with self.subTest(ponta=ponta), self.assertRaisesRegex(ErroDSL, mensagem):
                analisar(modelo % ponta)
