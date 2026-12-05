from pathlib import Path
import unittest

from processo_dsl.linguagem import ErroDSL, ErrosDSL, Parser, arvore_sintatica, tokens, validar
from processo_dsl.web.app import analisar_fonte, carregar_exemplo, compilar_endpoint, FonteRequest, listar_exemplos


RAIZ = Path(__file__).resolve().parents[1]


class TestLarkEInterfaceWeb(unittest.TestCase):
    def test_parser_produz_arvore_lark_e_tokens_com_posicao(self):
        fonte = (RAIZ / "exemplos" / "solicitacao.proc").read_text(encoding="utf-8")
        parser = Parser(fonte)
        diagramas = parser.arquivo()
        self.assertEqual(len(diagramas), 1)
        self.assertEqual(parser.arvore.data, "start")
        lexemas = list(tokens(fonte))
        self.assertEqual(lexemas[0].terminal, "PROCESSO")
        self.assertTrue(all(token.linha >= 1 and token.coluna >= 1 for token in lexemas))
        arvore, ast = arvore_sintatica(fonte)
        self.assertEqual(arvore.data, "start")
        self.assertEqual(ast[0].processos[0].id.valor, "solicitacao")

    def test_exemplos_validos_e_invalidos_refletem_a_gramatica(self):
        for nome in ("sequencial.proc", "paralelo.proc", "dados.proc", "solicitacao.proc"):
            with self.subTest(nome=nome):
                self.assertTrue(Parser((RAIZ / "exemplos" / nome).read_text()).arquivo())
        for nome in ("invalido-lexico.proc", "invalido-sintatico.proc"):
            with self.subTest(nome=nome), self.assertRaises(ErrosDSL):
                Parser((RAIZ / "exemplos" / nome).read_text()).arquivo()
        semantico = Parser((RAIZ / "exemplos/invalido-semantico.proc").read_text()).arquivo()
        with self.assertRaises(ErroDSL):
            validar(semantico, {})

    def test_api_analisar_e_compilar_usam_pipeline_real(self):
        fonte = (RAIZ / "exemplos" / "solicitacao.proc").read_text(encoding="utf-8")
        dados = analisar_fonte(fonte)
        self.assertEqual(dados["semantica"]["status"], "válida")
        self.assertIsNotNone(dados["arvore_sintatica"])
        self.assertTrue(dados["tokens"])
        self.assertTrue(dados["preview"]["nodes"])

        resposta = compilar_endpoint(FonteRequest(fonte=fonte))
        self.assertEqual(resposta["analise"]["semantica"]["status"], "válida")
        self.assertTrue(resposta["saida"]["conteudo"])

    def test_api_bloqueia_semantica_e_rejeita_nome_de_upload_invalido(self):
        fonte = 'processo p "P" { inicio i "I" i -> ausente }'
        resposta = analisar_fonte(fonte)
        self.assertEqual(resposta["semantica"]["status"], "inválida")
        self.assertIsNone(resposta["preview"])

    def test_preview_alinha_ramos_pelas_conexoes_independentemente_das_declaracoes(self):
        fonte = """
        processo p "Decisão" {
            fim f "Concluído"
            tarefa b "Solicitar correção"
            exclusivo g "Aceito?"
            tarefa a "Registrar aprovação"
            inicio i "Pedido recebido"
            i -> g
            g -> a ["Sim"] -> f
            g -> b ["Não"] -> f
        }
        """
        preview = analisar_fonte(fonte)["preview"]
        nos = {no["elemento"]: no for no in preview["nodes"]}
        self.assertLess(nos["i"]["x"], nos["g"]["x"])
        self.assertLess(nos["g"]["x"], nos["a"]["x"])
        self.assertEqual(nos["a"]["x"], nos["b"]["x"])
        self.assertNotEqual(nos["a"]["y"], nos["b"]["y"])
        self.assertGreater(nos["f"]["x"], nos["b"]["x"])
        self.assertEqual(nos["i"]["y"], nos["f"]["y"])

    def test_exemplos_completos_estao_no_menu_e_geram_pacotes(self):
        for nome in ("admissao.proc", "compras.proc", "incidentes.proc"):
            with self.subTest(nome=nome):
                self.assertIn(nome, listar_exemplos()["exemplos"])
                fonte = carregar_exemplo(nome)["fonte"]
                resultado = compilar_endpoint(FonteRequest(fonte=fonte))
                self.assertEqual(resultado["analise"]["diagnosticos"], [])
                self.assertEqual(resultado["analise"]["semantica"]["avisos"], [])
                self.assertTrue(resultado["saida"]["conteudo"])

    def test_preview_de_incidentes_reserva_espaco_para_loop(self):
        preview = analisar_fonte(carregar_exemplo("incidentes.proc")["fonte"])["preview"]
        arestas = [a for a in preview["edges"] if a["retorno"]]
        self.assertEqual(len(arestas), 1)
        retorno, = arestas
        self.assertEqual(retorno["rotulo"], "Repetir diagnóstico")
        pontos = retorno["pontos"]
        self.assertGreater(pontos[0][0], pontos[-1][0])
        self.assertGreater(max(y for _, y in pontos), max(n["y"] + n["altura"] for n in preview["nodes"]))
        for (x0, y0), (x1, y1) in zip(pontos, pontos[1:]):
            self.assertTrue(x0 == x1 or y0 == y1)
        self.assertLess(max(y for _, y in pontos), preview["height"])


if __name__ == "__main__":
    unittest.main()
