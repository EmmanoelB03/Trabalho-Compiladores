"""Interface de linha de comando do compilador."""

import argparse
from dataclasses import fields, is_dataclass
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from .compilador import compilar
from .importador import importar
from .linguagem import ErroDSL, ErrosDSL, Parser, Token, tokens, validar


def parametros_do_comando(valores: list[str]) -> dict[str, int]:
    parametros = {}
    for item in valores:
        nome, separador, valor = item.partition("=")
        if not nome or not separador:
            raise ErroDSL(f"parâmetro inválido {item!r}. Use NOME=INTEIRO")
        if nome in parametros:
            raise ErroDSL(f"parâmetro {nome!r} repetido na linha de comando")
        try:
            parametros[nome] = int(valor)
        except ValueError as exc:
            raise ErroDSL(f"valor de {nome!r} precisa ser um inteiro") from exc
    return parametros


def serializar(valor):
    if isinstance(valor, Token):
        return {
            "tipo": valor.terminal or valor.tipo, "valor": valor.valor,
            "linha": valor.linha, "coluna": valor.coluna,
        }
    if is_dataclass(valor):
        return {campo.name: serializar(getattr(valor, campo.name)) for campo in fields(valor)}
    if isinstance(valor, (list, tuple)):
        return [serializar(item) for item in valor]
    if isinstance(valor, dict):
        return {str(chave): serializar(item) for chave, item in valor.items()}
    return valor


def main() -> int:
    parser = argparse.ArgumentParser(description="Compilador BPMN → DSL → Bizagi.")
    comandos = parser.add_subparsers(dest="comando", required=True)
    for nome, ajuda in (
        ("importar", "traduz um .bpmn para a DSL"),
        ("compilar", "compila a DSL para .bpm"),
        ("converter", "traduz e compila um .bpmn para .bpm"),
    ):
        comando = comandos.add_parser(nome, help=ajuda)
        comando.add_argument("entrada", type=Path)
        comando.add_argument("saida", type=Path)
        if nome != "importar":
            comando.add_argument("--param", action="append", default=[], metavar="NOME=INTEIRO")
        if nome == "converter":
            comando.add_argument("--intermediario", type=Path, metavar="ARQUIVO.proc")
    analisar = comandos.add_parser("analisar", help="exibe as etapas do compilador sem gerar .bpm")
    analisar.add_argument("entrada", type=Path)
    analisar.add_argument("--param", action="append", default=[], metavar="NOME=INTEIRO")
    analisar.add_argument("--tokens", action="store_true", help="exibe os tokens reais do Lark")
    analisar.add_argument("--arvore", action="store_true", help="exibe a árvore concreta do Lark")
    analisar.add_argument("--ast", action="store_true", help="exibe a AST")

    args = parser.parse_args()
    intermediario = getattr(args, "intermediario", None)
    caminhos = [args.entrada]
    if hasattr(args, "saida"):
        caminhos.append(args.saida)
    if intermediario is not None:
        caminhos.append(intermediario)

    avisos_importacao: list[str] = []
    try:
        if args.comando == "analisar":
            fonte = args.entrada.read_text(encoding="utf-8")
            parser_lark = Parser(fonte)
            diagramas = parser_lark.arquivo()
            validacao = validar(diagramas, parametros_do_comando(args.param))
            mostrar_tudo = not (args.tokens or args.arvore or args.ast)
            if args.tokens or mostrar_tudo:
                print("TOKENS")
                for token in tokens(fonte):
                    print(json.dumps({
                        "tipo": token.terminal or token.tipo, "valor": token.valor,
                        "linha": token.linha, "coluna": token.coluna,
                    }, ensure_ascii=False))
            if args.arvore or mostrar_tudo:
                print("ÁRVORE SINTÁTICA")
                print(parser_lark.arvore.pretty())
            if args.ast or mostrar_tudo:
                print("AST")
                print(json.dumps(serializar(diagramas), ensure_ascii=False, indent=2))
            for aviso in validacao.avisos:
                print(f"Aviso: {aviso}", file=sys.stderr)
            return 0
        if len({caminho.resolve() for caminho in caminhos}) != len(caminhos):
            raise ErroDSL("entrada, saída e arquivo intermediário devem ter caminhos distintos")
        if args.comando == "importar":
            fonte = importar(args.entrada, avisos=avisos_importacao)
            avisos = validar(Parser(fonte).arquivo(), {}).avisos
            args.saida.write_text(fonte, encoding="utf-8")
        else:
            if args.comando == "converter":
                fonte = importar(args.entrada, avisos=avisos_importacao)
            else:
                fonte = args.entrada.read_text(encoding="utf-8")
            avisos = compilar(fonte, args.saida, parametros_do_comando(args.param))
            if intermediario is not None:
                intermediario.write_text(fonte, encoding="utf-8")
        for aviso in avisos:
            print(f"Aviso: {aviso}", file=sys.stderr)
    except ErrosDSL as exc:
        for erro in exc.erros:
            print(f"Erro: {erro}", file=sys.stderr)
        return 1
    except (OSError, ValueError, OverflowError, ET.ParseError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
    finally:
        for aviso in avisos_importacao:
            print(f"Aviso: {aviso}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
