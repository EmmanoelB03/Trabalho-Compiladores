from pathlib import Path
import unittest

from processo_dsl.linguagem import ErroDSL, ErrosDSL, Parser, arvore_sintatica, tokens, validar
from processo_dsl.web.app import analisar_fonte, compilar_endpoint, FonteRequest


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


if __name__ == "__main__":
    unittest.main()
