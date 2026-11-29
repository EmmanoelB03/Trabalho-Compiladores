"""Interface de linha de comando do compilador."""

import argparse
from pathlib import Path
import sys
from xml.etree import ElementTree as ET

from .compilador import compilar
from .importador import importar
from .linguagem import ErroDSL, ErrosDSL, Parser, validar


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

    args = parser.parse_args()
    intermediario = getattr(args, "intermediario", None)
    caminhos = [args.entrada, args.saida]
    if intermediario is not None:
        caminhos.append(intermediario)

    avisos_importacao: list[str] = []
    try:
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
