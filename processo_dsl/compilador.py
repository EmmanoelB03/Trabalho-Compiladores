"""Gera um projeto Bizagi a partir do programa intermediário validado."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .bizagi.bizagi_generator import BizagiGenerator, BizagiProject
from .bizagi.layout import AutoLayout
from .bizagi.models import Activity, Association, DataObject, Lane, MessageFlow, Pool, Transition
from .linguagem import Aviso, ENLACES, Parser, Programa, TIPOS_BPMN, validar

SUBTIPOS_EVENTO = {
    **dict.fromkeys(ENLACES, "LinkEvent"),
    "mensagem_recepcao": "MessageEvent",
}


def compilar(fonte: str, destino: Path, parametros: dict[str, int]) -> list[Aviso]:
    diagramas = Parser(fonte).arquivo()
    validacao = validar(diagramas, parametros)

    projeto = BizagiProject()
    pools = {}
    for diagrama in diagramas:
        gerador = projeto.add(BizagiGenerator(diagrama.nome))
        for processo in diagrama.processos:
            pools[processo.id.valor] = gerador.add_pool(processo.nome)

    for diagrama, gerador in zip(diagramas, projeto.generators):
        passos = {}
        atividades = {}
        for processo in diagrama.processos:
            chave = processo.id.valor
            pool = pools[chave]
            atividades[chave] = preencher_pool(processo, pool, pools)
            passos[pool.id] = validacao.espacamentos[chave]
        for mensagem in diagrama.mensagens:
            id_origem, id_destino = (
                atividades[ponta.processo.valor][ponta.elemento.valor].id
                if ponta.elemento else pools[ponta.processo.valor].id
                for ponta in (mensagem.origem, mensagem.destino)
            )
            gerador.message_flows.append(
                MessageFlow(str(uuid4()), id_origem, id_destino, mensagem.nome)
            )
        AutoLayout().apply(gerador.pools, passos, gerador.message_flows)

    with TemporaryDirectory(dir=destino.parent) as temporario:
        pacote = Path(temporario) / destino.name
        projeto.save(str(pacote))
        pacote.replace(destino)
    return validacao.avisos


def preencher_pool(
    programa: Programa, pool: Pool, pools: dict[str, Pool]
) -> dict[str, Activity]:
    raias = {
        declaracao.valor: Lane(id=str(uuid4()), name=nome)
        for declaracao, nome in programa.raias
    }
    pool.lanes.extend(raias.values())
    raia_padrao = Lane(id=str(uuid4()), name="")
    atividades = {}
    for elemento in programa.elementos:
        atividade = Activity(
            id=str(uuid4()),
            name=elemento.nome,
            activity_type=TIPOS_BPMN[elemento.tipo],
            width=0,
            height=0,
            event_sub_type=SUBTIPOS_EVENTO.get(elemento.tipo, ""),
            is_throw=elemento.tipo == "enlace_envio",
            subflow_id=pools[elemento.chamada.valor].process_id if elemento.chamada else "",
        )
        atividades[elemento.id.valor] = atividade
        raia = raias[elemento.raia.valor] if elemento.raia else raia_padrao
        raia.activities.append(atividade)
    if raia_padrao.activities or not pool.lanes:
        pool.lanes.append(raia_padrao)

    for fluxo in programa.fluxos:
        pool.transitions.append(
            Transition(
                from_id=atividades[fluxo.origem.valor].id,
                to_id=atividades[fluxo.destino.valor].id,
                label=fluxo.rotulo,
                condition=fluxo.condicao,
            )
        )

    dados = gerar_dados(programa, pool)
    elementos = atividades | dados
    for associacao in programa.associacoes:
        origem = elementos[associacao.origem.valor]
        destino = elementos[associacao.destino.valor]
        pool.associations.append(Association(str(uuid4()), origem.id, destino.id))
        if isinstance(origem, Activity) and isinstance(destino, DataObject):
            if destino.id not in origem.output_artifact_ids:
                origem.output_artifact_ids.append(destino.id)
        if isinstance(origem, DataObject) and isinstance(destino, Activity):
            if origem.id not in destino.input_artifact_ids:
                destino.input_artifact_ids.append(origem.id)
    return atividades


def gerar_dados(programa: Programa, pool: Pool) -> dict[str, DataObject]:
    objetos = {dado.id.valor: dado for dado in programa.dados if dado.objeto is None}
    dados = {}
    for dado in programa.dados:
        if dado.objeto is None:
            continue
        chave = dado.objeto.valor
        visual = DataObject(str(uuid4()), dado.nome or objetos[chave].nome)
        pool.data_objects.append(visual)
        dados[dado.id.valor] = visual
        dados.setdefault(chave, visual)
    for chave, objeto in objetos.items():
        if chave not in dados:
            visual = DataObject(str(uuid4()), objeto.nome)
            pool.data_objects.append(visual)
            dados[chave] = visual
    return dados
