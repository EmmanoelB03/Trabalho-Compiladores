"""Gera um projeto Bizagi a partir do programa intermediário validado."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .bizagi.bizagi_generator import BizagiGenerator, BizagiProject
from .bizagi.layout import AutoLayout
from .bizagi.models import Activity, Lane, Pool, Transition
from .linguagem import ENLACES, Parser, Programa, TIPOS_BPMN, validar


def compilar(fonte: str, destino: Path, parametros: dict[str, int]) -> None:
    diagramas = Parser(fonte).arquivo()
    espacamentos = validar(diagramas, parametros)

    projeto = BizagiProject()
    pools = {}
    for diagrama in diagramas:
        gerador = projeto.add(BizagiGenerator(diagrama.nome))
        for processo in diagrama.processos:
            pools[processo.id.valor] = gerador.add_pool(processo.nome)

    for diagrama, gerador in zip(diagramas, projeto.generators):
        passos = {}
        for processo in diagrama.processos:
            chave = processo.id.valor
            pool = pools[chave]
            preencher_pool(processo, pool, pools)
            passos[pool.id] = espacamentos[chave]
        AutoLayout().apply(gerador.pools, passos)

    with TemporaryDirectory(dir=destino.parent) as temporario:
        pacote = Path(temporario) / destino.name
        projeto.save(str(pacote))
        pacote.replace(destino)


def preencher_pool(programa: Programa, pool: Pool, pools: dict[str, Pool]) -> None:
    raias = {
        declaracao.valor: Lane(id=str(uuid4()), name=nome)
        for declaracao, nome in programa.raias
    }
    pool.lanes.extend(raias.values())
    raia_padrao = Lane(id=str(uuid4()), name="")
    ids = {}
    for elemento in programa.elementos:
        atividade = Activity(
            id=str(uuid4()),
            name=elemento.nome,
            activity_type=TIPOS_BPMN[elemento.tipo],
            width=0,
            height=0,
            event_sub_type="LinkEvent" if elemento.tipo in ENLACES else "",
            is_throw=elemento.tipo == "enlace_envio",
            subflow_id=pools[elemento.chamada.valor].process_id if elemento.chamada else "",
        )
        ids[elemento.id.valor] = atividade.id
        raia = raias[elemento.raia.valor] if elemento.raia else raia_padrao
        raia.activities.append(atividade)
    if raia_padrao.activities:
        pool.lanes.append(raia_padrao)

    for fluxo in programa.fluxos:
        pool.transitions.append(
            Transition(
                from_id=ids[fluxo.origem.valor],
                to_id=ids[fluxo.destino.valor],
                label=fluxo.rotulo,
                condition=fluxo.condicao,
            )
        )
