"""Traduz o subconjunto BPMN aceito para texto da linguagem intermediária."""

from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from .linguagem import (
    ESPACAMENTO_PADRAO, ErroDSL, IDENTIFICADOR, PALAVRAS_RESERVADAS, TIPOS_BPMN,
)

NS = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
TIPOS_DSL = {NS + valor: nome for nome, valor in TIPOS_BPMN.items()}
METADADOS = {NS + nome for nome in ("documentation", "incoming", "outgoing")}


@dataclass(frozen=True)
class Conexao:
    origem: str
    destino: str
    rotulo: str


def importar(caminho: Path) -> str:
    raiz = ET.parse(caminho).getroot()
    if raiz.tag != NS + "definitions":
        raise ErroDSL("esperado um documento BPMN 2.0 com raiz definitions")
    for elemento in raiz:
        if elemento.tag.startswith(NS) and elemento.tag not in {
            NS + "process", NS + "documentation",
        }:
            raise ErroDSL(f"elemento BPMN fora do subconjunto: {elemento.tag.split('}')[-1]}")
    processos = raiz.findall(NS + "process")
    if len(processos) != 1:
        raise ErroDSL("a importação requer exatamente um processo BPMN")

    processo = processos[0]
    id_processo = atributo(processo, "id")
    nome = processo.get("name", id_processo)
    ids = {}
    usados = set()
    declaracoes = []
    fluxos = []
    for elemento in processo:
        if elemento.tag == NS + "sequenceFlow":
            exigir_conteudo_basico(elemento)
            fluxos.append(elemento)
        elif elemento.tag in TIPOS_DSL:
            exigir_conteudo_basico(elemento)
            if "default" in elemento.attrib:
                raise ErroDSL(f"fluxo padrão não suportado em {elemento.get('id')!r}")
            id_original = atributo(elemento, "id")
            if id_original in ids:
                raise ErroDSL(f"ID BPMN duplicado: {id_original!r}")
            nome_dsl = identificador_livre(id_original, usados)
            ids[id_original] = nome_dsl
            declaracoes.append(
                f"    {TIPOS_DSL[elemento.tag]} {nome_dsl} {texto(elemento.get('name', ''))}"
            )
        elif elemento.tag != NS + "documentation":
            raise ErroDSL(f"elemento BPMN fora do subconjunto: {elemento.tag.split('}')[-1]}")

    conexoes = []
    for fluxo in fluxos:
        origem = atributo(fluxo, "sourceRef")
        destino = atributo(fluxo, "targetRef")
        for referencia in (origem, destino):
            if referencia not in ids:
                raise ErroDSL(f"fluxo BPMN aponta para elemento desconhecido: {referencia!r}")
        conexoes.append(Conexao(ids[origem], ids[destino], fluxo.get("name", "")))

    nome_dsl = identificador_livre(id_processo, set())
    linhas = [
        f"processo {nome_dsl} {texto(nome)} {{",
        f"    parametro distancia: inteiro = {ESPACAMENTO_PADRAO}",
        "    layout espacamento = distancia",
        "",
        *declaracoes,
        "",
        *(f"    {cadeia}" for cadeia in encadear(conexoes)),
        "}",
        "",
    ]
    return "\n".join(linhas)


def texto(valor: str) -> str:
    return json.dumps(valor, ensure_ascii=False)


def atributo(elemento: ET.Element, nome: str) -> str:
    valor = elemento.get(nome)
    if not valor:
        raise ErroDSL(f"{elemento.tag.split('}')[-1]} sem atributo {nome!r}")
    return valor


def exigir_conteudo_basico(elemento: ET.Element) -> None:
    for filho in elemento:
        if filho.tag not in METADADOS:
            raise ErroDSL(
                f"conteúdo BPMN fora do subconjunto: {filho.tag.split('}')[-1]} "
                f"em {elemento.get('id')!r}"
            )


def identificador_livre(original: str, usados: set[str]) -> str:
    base = original
    if not re.fullmatch(IDENTIFICADOR, original) or original in PALAVRAS_RESERVADAS:
        base = re.sub(r"[^A-Za-z_0-9]", "_", original)
        if not re.fullmatch(IDENTIFICADOR, base) or base in PALAVRAS_RESERVADAS:
            base = f"no_{base}"
    candidato = base
    sufixo = 2
    while candidato in usados:
        candidato = f"{base}_{sufixo}"
        sufixo += 1
    usados.add(candidato)
    return candidato


def encadear(conexoes: list[Conexao]):
    entradas = defaultdict(list)
    saidas = defaultdict(list)
    for indice, conexao in enumerate(conexoes):
        entradas[conexao.destino].append(indice)
        saidas[conexao.origem].append(indice)

    def linear(elemento: str) -> bool:
        return len(entradas[elemento]) == len(saidas[elemento]) == 1

    inicios = [
        indice for indice, conexao in enumerate(conexoes) if not linear(conexao.origem)
    ]
    visitados = set()
    # O segundo percurso inclui componentes que são inteiramente cíclicos.
    for indice in (*inicios, *range(len(conexoes))):
        if indice in visitados:
            continue
        partes = [conexoes[indice].origem]
        while indice not in visitados:
            visitados.add(indice)
            conexao = conexoes[indice]
            partes.append(f" -> {conexao.destino}")
            if conexao.rotulo:
                partes.append(f" [{texto(conexao.rotulo)}]")
            if not linear(conexao.destino):
                break
            indice = saidas[conexao.destino][0]
        yield "".join(partes)
