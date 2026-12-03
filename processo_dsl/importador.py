"""Traduz o subconjunto BPMN aceito para texto da linguagem intermediária."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
import re
from uuid import UUID
import warnings
try:
    from defusedxml import ElementTree as ET
except ImportError:  # permite usar o importador legado antes da instalação local
    from xml.etree import ElementTree as ET

from .linguagem import (
    ESPACAMENTO_PADRAO, ErroDSL, IDENTIFICADOR, PALAVRAS_RESERVADAS, TIPOS_BPMN,
)

NS = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
TIPOS_DSL = {
    NS + valor: nome for nome, valor in TIPOS_BPMN.items() if nome != "mensagem_recepcao"
}
OBJETO = NS + "dataObject"
REFERENCIA = NS + "dataObjectReference"
ASSOCIACAO = NS + "association"
MENSAGEM = NS + "messageFlow"
ENTRADA = NS + "dataInputAssociation"
SAIDA = NS + "dataOutputAssociation"
IO_SPEC = NS + "ioSpecification"
PROPRIEDADE = NS + "property"
ESTADO = NS + "dataState"
IO_ATIVIDADE = {ENTRADA, SAIDA, IO_SPEC, PROPRIEDADE}
ATIVIDADES_COM_DADOS = {"atividade", "tarefa", "manual", "envio", "recepcao", "chamada"}
DI = "{http://www.omg.org/spec/BPMN/20100524/DI}"
DC = "{http://www.omg.org/spec/DD/20100524/DC}"
BIZAGI = "{http://www.bizagi.com/bpmn20}"
METADADOS = {NS + nome for nome in ("documentation", "incoming", "outgoing")}


@dataclass(frozen=True)
class Conexao:
    origem: str
    destino: str
    rotulo: str
    condicao: str | None = None


def importar(caminho: Path, *, avisos: list[str] | None = None) -> str:
    leitor = Importador(avisos)
    leitor.carregar(caminho)
    return "\n".join(leitor.diagramas.values())


class Importador:
    def __init__(self, avisos: list[str] | None):
        self.ids_processos = {}
        self.ids_usados = set()
        self.diagramas = {}
        self.avisos = avisos

    def carregar(self, caminho: Path) -> dict[str, str]:
        caminho = caminho.resolve()
        if caminho in self.ids_processos:
            return self.ids_processos[caminho]
        raiz = ET.parse(caminho).getroot()
        if raiz.tag != NS + "definitions":
            raise ErroDSL("esperado um documento BPMN 2.0 com raiz definitions")

        for aviso in remover_extensoes(raiz, caminho):
            if self.avisos is None:
                warnings.warn(aviso, stacklevel=2)
            else:
                self.avisos.append(aviso)
        exigir_conteudo(raiz, {NS + "process", NS + "collaboration", DI + "BPMNDiagram"})
        participantes, refs_participantes, mensagens = ler_colaboracoes(raiz)
        processos = [
            processo for processo in raiz.findall(NS + "process")
            if any(filho.tag in TIPOS_DSL for filho in processo)
            or any(not metadado(filho) and filho.tag != NS + "laneSet" for filho in processo)
        ]
        if not processos:
            raise ErroDSL(f"nenhum processo com atividades em {caminho.name!r}")

        ids = {}
        for processo in processos:
            original = atributo(processo, "id")
            if original in ids:
                raise ErroDSL(f"ID de processo BPMN duplicado: {original!r}")
            ids[original] = identificador_livre(original, self.ids_usados)
        self.ids_processos[caminho] = ids
        # Registra a posição do diagrama antes de ler as chamadas para manter a ordem.
        self.diagramas[caminho] = ""
        formas = ler_formas(raiz)
        pontas = {
            participante: ids[processo]
            for participante, processo in refs_participantes.items() if processo in ids
        }
        blocos = [
            self.traduzir_processo(processo, caminho, participantes, formas, pontas)
            for processo in processos
        ]
        linhas_mensagem = ler_mensagens(mensagens, pontas)
        if len(blocos) == 1 and not linhas_mensagem:
            self.diagramas[caminho] = "\n".join(blocos[0]) + "\n"
        else:
            nome = raiz.get("name") or caminho.stem
            id_diagrama = identificador_livre(caminho.stem, self.ids_usados)
            corpo = "\n\n".join(
                "\n".join(f"    {linha}" if linha else "" for linha in bloco)
                for bloco in blocos
            )
            if linhas_mensagem:
                corpo += "\n\n" + "\n".join(f"    {linha}" for linha in linhas_mensagem)
            self.diagramas[caminho] = f"diagrama {id_diagrama} {texto(nome)} {{\n{corpo}\n}}\n"
        return ids

    def resolver_chamada(self, caminho: Path, chamada: ET.Element) -> str:
        referencia = chamada.get("calledElement", "")
        nome = chamada.get("name", "")
        local = procurar_processo(self.ids_processos[caminho], referencia)
        if local:
            return local
        for candidato in dict.fromkeys((referencia, nome)):
            if not candidato or "/" in candidato or "\\" in candidato:
                continue
            arquivo = caminho.with_name(f"{candidato}.bpmn")
            if arquivo.is_file():
                ids = self.carregar(arquivo)
                alvo = procurar_processo(ids, referencia)
                if alvo:
                    return alvo
                if not referencia and len(ids) == 1:
                    return next(iter(ids.values()))
                raise ErroDSL(
                    f"processo chamado {referencia!r} não encontrado em {arquivo.name!r}"
                )
        raise ErroDSL(f"arquivo do subprocesso {nome or referencia!r} não encontrado em {caminho.parent}")

    def traduzir_processo(self, processo, caminho, participantes, formas, pontas) -> list[str]:
        id_original = atributo(processo, "id")
        id_processo = self.ids_processos[caminho][id_original]
        nome = participantes.get(id_original) or processo.get("name", id_original)
        exigir_conteudo(
            processo,
            {*TIPOS_DSL, NS + "sequenceFlow", NS + "laneSet", OBJETO, REFERENCIA, ASSOCIACAO},
        )
        raias, membros = ler_raias(processo)
        usados = set()
        ids_raias = {chave: identificador_livre(chave, usados) for chave in raias}
        ids = {}
        io_atividades = []
        declaracoes = [
            f"    raia {ids_raias[chave]} {texto(nome_raia)}"
            for chave, nome_raia in raias.items()
        ]
        for elemento in processo:
            tipo = TIPOS_DSL.get(elemento.tag)
            if tipo is None:
                continue
            original = atributo(elemento, "id")
            if original in pontas:
                raise ErroDSL(f"ID BPMN duplicado: {original!r}")
            if "default" in elemento.attrib:
                raise ErroDSL(f"fluxo padrão não suportado em {original!r}")
            ids[original] = identificador_livre(original, usados)
            pontas[original] = f"{id_processo}.{ids[original]}"
            nome_elemento = elemento.get("name", "")
            mensagem = elemento.find(NS + "messageEventDefinition")
            if tipo == "enlace_recepcao" and mensagem is not None:
                ler_evento_mensagem(elemento, mensagem)
                tipo = "mensagem_recepcao"
            elif tipo in ("enlace_envio", "enlace_recepcao"):
                nome_elemento = ler_enlace(elemento, nome_elemento)
            elif tipo in ATIVIDADES_COM_DADOS:
                exigir_conteudo(elemento, IO_ATIVIDADE)
                io_atividades.append(elemento)
            else:
                exigir_conteudo(elemento)
            declaracao = f"    {tipo} {ids[original]} {texto(nome_elemento)}"
            if tipo == "chamada":
                declaracao += f" chama {self.resolver_chamada(caminho, elemento)}"
            raia = membros.get(original) or inferir_raia(original, raias, formas)
            if raia:
                declaracao += f" em {ids_raias[raia]}"
            declaracoes.append(declaracao)

        for membro in membros.keys() - ids.keys():
            raise ErroDSL(f"raia faz referência a elemento BPMN desconhecido: {membro!r}")
        conexoes = [ler_fluxo(fluxo, ids) for fluxo in processo.findall(NS + "sequenceFlow")]
        dados, visuais = ler_dados(processo, ids, usados)
        declaracoes.extend(dados)
        associacoes = [ler_associacao(assoc, ids) for assoc in processo.findall(ASSOCIACAO)]
        existentes = {(visuais.get(a, a), visuais.get(b, b)) for a, b in associacoes}
        for atividade in io_atividades:
            for pontas in ler_io_atividade(atividade, ids, visuais):
                if pontas not in existentes:
                    existentes.add(pontas)
                    associacoes.append(pontas)
        return [
            f"processo {id_processo} {texto(nome)} {{",
            f"    parametro distancia: inteiro = {ESPACAMENTO_PADRAO}",
            "    layout espacamento = distancia",
            "",
            *declaracoes,
            "",
            *(f"    {cadeia}" for cadeia in encadear(conexoes)),
            *(f"    associar {origem} -> {destino}" for origem, destino in associacoes),
            "}",
        ]


def ler_colaboracoes(
    raiz: ET.Element,
) -> tuple[dict[str, str], dict[str, str], list[ET.Element]]:
    nomes = {}
    participantes = {}
    mensagens = []
    for colaboracao in raiz.findall(NS + "collaboration"):
        exigir_conteudo(colaboracao, {NS + "participant", MENSAGEM})
        mensagens.extend(colaboracao.findall(MENSAGEM))
        for participante in colaboracao.findall(NS + "participant"):
            exigir_conteudo(participante)
            processo = atributo(participante, "processRef")
            if processo in nomes:
                raise ErroDSL(f"mais de um participante para o processo {processo!r}")
            nomes[processo] = participante.get("name", "")
            chave = participante.get("id")
            if chave:
                if chave in participantes:
                    raise ErroDSL(f"ID de participante BPMN duplicado: {chave!r}")
                participantes[chave] = processo
    for processo in nomes.keys() - {p.get("id") for p in raiz.findall(NS + "process")}:
        raise ErroDSL(f"participante aponta para processo desconhecido: {processo!r}")
    return nomes, participantes, mensagens


def ler_mensagens(mensagens: list[ET.Element], pontas: dict[str, str]) -> list[str]:
    linhas = []
    for mensagem in mensagens:
        exigir_conteudo(mensagem)
        if mensagem.get("messageRef"):
            raise ErroDSL(f"fluxo com referência a mensagem fora do subconjunto: {mensagem.get('id')!r}")
        origem = atributo(mensagem, "sourceRef")
        destino = atributo(mensagem, "targetRef")
        for ponta in (origem, destino):
            if ponta not in pontas:
                raise ErroDSL(f"fluxo de mensagem aponta para participante ou nó desconhecido: {ponta!r}")
        linhas.append(
            f"mensagem {pontas[origem]} -> {pontas[destino]} {texto(mensagem.get('name', ''))}"
        )
    return linhas


def procurar_processo(ids: dict[str, str], referencia: str) -> str | None:
    if referencia in ids:
        return ids[referencia]
    chave = uuid_bpmn(referencia)
    if chave is None:
        return None
    encontrados = [alvo for original, alvo in ids.items() if uuid_bpmn(original) == chave]
    if len(encontrados) > 1:
        raise ErroDSL(f"referência de processo ambígua: {referencia!r}")
    return encontrados[0] if encontrados else None


def uuid_bpmn(id_original: str) -> UUID | None:
    try:
        return UUID(id_original.lower().removeprefix("id_"))
    except ValueError:
        return None


def ler_raias(processo: ET.Element):
    raias = {}
    membros = {}
    for conjunto in processo.findall(NS + "laneSet"):
        exigir_conteudo(conjunto, {NS + "lane"})
        for raia in conjunto.findall(NS + "lane"):
            exigir_conteudo(raia, {NS + "flowNodeRef", NS + "childLaneSet"})
            for filho in raia.findall(NS + "childLaneSet"):
                exigir_conteudo(filho)
            chave = atributo(raia, "id")
            if chave in raias:
                raise ErroDSL(f"ID de raia BPMN duplicado: {chave!r}")
            raias[chave] = raia.get("name", "")
            for ref in raia.findall(NS + "flowNodeRef"):
                membro = (ref.text or "").strip()
                if membro in membros and membros[membro] != chave:
                    raise ErroDSL(f"elemento BPMN {membro!r} pertence a mais de uma raia")
                membros[membro] = chave
    return raias, membros


def ler_formas(raiz: ET.Element) -> dict[str, tuple[float, float]]:
    alturas = {}
    for forma in raiz.iter(DI + "BPMNShape"):
        nome = forma.get("bpmnElement")
        limites = forma.find(DC + "Bounds")
        if nome and limites is not None and "y" in limites.attrib and "height" in limites.attrib:
            topo = float(limites.attrib["y"])
            alturas.setdefault(nome, (topo, float(limites.attrib["height"])))
    return alturas


def inferir_raia(elemento: str, raias, formas) -> str | None:
    if elemento in formas:
        topo, altura = formas[elemento]
        centro = topo + altura / 2
        for raia in raias:
            if raia in formas:
                inicio, tamanho = formas[raia]
                if inicio <= centro < inicio + tamanho:
                    return raia
    return None


def ler_enlace(elemento: ET.Element, nome: str) -> str:
    exigir_conteudo(elemento, {NS + "linkEventDefinition"})
    ligacoes = elemento.findall(NS + "linkEventDefinition")
    if len(ligacoes) != 1:
        raise ErroDSL(f"evento intermediário sem uma única ligação: {elemento.get('id')!r}")
    exigir_conteudo(ligacoes[0])
    ligacao = ligacoes[0].get("name", "")
    if nome and ligacao and nome != ligacao:
        raise ErroDSL(f"evento e ligação com nomes diferentes em {elemento.get('id')!r}")
    return ligacao or nome


def ler_evento_mensagem(evento: ET.Element, mensagem: ET.Element) -> None:
    exigir_conteudo(evento, {NS + "messageEventDefinition"})
    exigir_conteudo(mensagem)
    if len(evento.findall(NS + "messageEventDefinition")) != 1 or mensagem.get("messageRef"):
        raise ErroDSL(f"evento com definição de mensagem fora do subconjunto: {evento.get('id')!r}")


def ler_dados(
    processo: ET.Element, ids: dict[str, str], usados: set[str]
) -> tuple[list[str], dict[str, str]]:
    objetos = {}
    declaracoes = []
    visuais = {}
    for tipo in (OBJETO, REFERENCIA):
        for dado in processo.findall(tipo):
            exigir_dado_simples(dado)
            original = atributo(dado, "id")
            if original in ids:
                raise ErroDSL(f"ID BPMN duplicado: {original!r}")
            if dado.get("isCollection") in ("true", "1"):
                raise ErroDSL(f"coleção de objetos de dados fora do subconjunto: {original!r}")
            chave = identificador_livre(original, usados)
            ids[original] = chave
            nome = texto(dado.get("name", ""))
            if tipo == OBJETO:
                objetos[original] = chave
                declaracoes.append(f"    dado {chave} {nome}")
            else:
                objeto = atributo(dado, "dataObjectRef")
                if objeto not in objetos:
                    raise ErroDSL(f"referência aponta para objeto de dados desconhecido: {objeto!r}")
                base = objetos[objeto]
                declaracoes.append(f"    referencia {chave} {nome} de {base}")
                visuais[chave] = chave
                visuais.setdefault(base, chave)
    for base in objetos.values():
        visuais.setdefault(base, base)
    return declaracoes, visuais


def exigir_dado_simples(dado: ET.Element) -> None:
    exigir_conteudo(dado, {ESTADO})
    for estado in dado.findall(ESTADO):
        exigir_conteudo(estado)
        if estado.get("name") or (estado.text or "").strip():
            raise ErroDSL(f"estado de objeto de dados fora do subconjunto: {dado.get('id')!r}")


def ler_io_atividade(
    atividade: ET.Element, ids: dict[str, str], visuais: dict[str, str]
) -> Iterator[tuple[str, str]]:
    atividade_bpmn = atributo(atividade, "id")
    chave = ids[atividade_bpmn]
    propriedades = {atividade_bpmn}
    for propriedade in atividade.findall(PROPRIEDADE):
        exigir_dado_simples(propriedade)
        propriedades.add(atributo(propriedade, "id"))

    entradas = set(propriedades)
    saidas = set(propriedades)
    for especificacao in atividade.findall(IO_SPEC):
        exigir_conteudo(especificacao, {
            NS + nome for nome in ("dataInput", "dataOutput", "inputSet", "outputSet")
        })
        for nome, portas in (("dataInput", entradas), ("dataOutput", saidas)):
            for porta in especificacao.findall(NS + nome):
                exigir_dado_simples(porta)
                portas.add(atributo(porta, "id"))
        for prefixo in ("input", "output"):
            for grupo in especificacao.findall(NS + prefixo + "Set"):
                exigir_conteudo(grupo, {
                    NS + "data" + prefixo.capitalize() + "Refs",
                    NS + "optional" + prefixo.capitalize() + "Refs",
                    NS + "whileExecuting" + prefixo.capitalize() + "Refs",
                    NS + ("outputSetRefs" if prefixo == "input" else "inputSetRefs"),
                })

    for associacao in atividade:
        if associacao.tag not in (ENTRADA, SAIDA):
            continue
        exigir_conteudo(associacao, {NS + "sourceRef", NS + "targetRef"})
        refs_origem = associacao.findall(NS + "sourceRef")
        refs_destino = associacao.findall(NS + "targetRef")
        for ref in (*refs_origem, *refs_destino):
            exigir_conteudo(ref)
        origens = [(ref.text or "").strip() for ref in refs_origem]
        destinos = [(ref.text or "").strip() for ref in refs_destino]
        if not origens or len(destinos) != 1 or not all(origens + destinos):
            raise ErroDSL(f"associação de dados incompleta: {associacao.get('id')!r}")
        entrada = associacao.tag == ENTRADA
        locais = destinos if entrada else origens
        if any(porta not in (entradas if entrada else saidas) for porta in locais):
            raise ErroDSL(
                f"associação de dados {associacao.get('id')!r} aponta para porta desconhecida "
                f"na atividade {atividade_bpmn!r}"
            )
        for ponta in origens if entrada else destinos:
            dado = visuais.get(ids.get(ponta, ""))
            if dado is None:
                raise ErroDSL(f"associação de dados aponta para objeto desconhecido: {ponta!r}")
            yield (dado, chave) if entrada else (chave, dado)


def ler_associacao(associacao: ET.Element, ids: dict[str, str]) -> tuple[str, str]:
    exigir_conteudo(associacao)
    if associacao.get("associationDirection", "None") != "None":
        raise ErroDSL(
            f"associação com direção explícita fora do subconjunto: {associacao.get('id')!r}"
        )
    origem, destino = (atributo(associacao, nome) for nome in ("sourceRef", "targetRef"))
    for ponta in (origem, destino):
        if ponta not in ids:
            raise ErroDSL(f"associação BPMN aponta para elemento desconhecido: {ponta!r}")
    return ids[origem], ids[destino]


def ler_fluxo(fluxo: ET.Element, ids: dict[str, str]) -> Conexao:
    exigir_conteudo(fluxo, {NS + "conditionExpression"})
    origem = atributo(fluxo, "sourceRef")
    destino = atributo(fluxo, "targetRef")
    for referencia in (origem, destino):
        if referencia not in ids:
            raise ErroDSL(f"fluxo BPMN aponta para elemento desconhecido: {referencia!r}")
    condicoes = fluxo.findall(NS + "conditionExpression")
    condicao = None
    if condicoes:
        if len(condicoes) != 1 or len(condicoes[0]) or condicoes[0].get("language"):
            raise ErroDSL(f"condição BPMN fora do subconjunto: {fluxo.get('id')!r}")
        condicao = condicoes[0].text or ""
    return Conexao(ids[origem], ids[destino], fluxo.get("name", ""), condicao)


def remover_extensoes(raiz: ET.Element, caminho: Path) -> Iterator[str]:
    for elemento in raiz.iter():
        for bloco in elemento.findall(NS + "extensionElements"):
            for extensao in list(bloco):
                if extensao.tag == BIZAGI + "BizagiExtensions":
                    continue
                bloco.remove(extensao)
                contexto = elemento.get("id") or elemento.tag.split("}")[-1]
                yield f"{caminho.name}, elemento {contexto!r}: extensão ignorada {extensao.tag!r}"


def texto(valor: str) -> str:
    return json.dumps(valor, ensure_ascii=False)


def atributo(elemento: ET.Element, nome: str) -> str:
    valor = elemento.get(nome)
    if not valor:
        raise ErroDSL(f"{elemento.tag.split('}')[-1]} sem atributo {nome!r}")
    return valor


def metadado(elemento: ET.Element) -> bool:
    return elemento.tag in METADADOS or (
        elemento.tag == NS + "extensionElements"
        and all(filho.tag == BIZAGI + "BizagiExtensions" for filho in elemento)
    )


def exigir_conteudo(elemento: ET.Element, permitidos=()) -> None:
    for filho in elemento:
        if filho.tag not in permitidos and not metadado(filho):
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
            anotacoes = []
            if conexao.rotulo:
                anotacoes.append(texto(conexao.rotulo))
            if conexao.condicao is not None:
                anotacoes.append(f"condicao {texto(conexao.condicao)}")
            if anotacoes:
                partes.append(" [" + " ".join(anotacoes) + "]")
            if not linear(conexao.destino):
                break
            indice = saidas[conexao.destino][0]
        yield "".join(partes)
