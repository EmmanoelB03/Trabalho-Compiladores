"""Gera um projeto Bizagi a partir do programa intermediário validado."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .bizagi.bizagi_generator import BizagiGenerator
from .bizagi.layout import AutoLayout
from .bizagi.models import Activity, Lane, Transition
from .linguagem import Parser, TIPOS_BPMN, validar


def compilar(fonte: str, destino: Path, parametros: dict[str, int]) -> None:
    programa = Parser(fonte).programa()
    espacamento = validar(programa, parametros)

    gerador = BizagiGenerator(programa.nome)
    pool = gerador.add_pool(programa.nome)
    raia = Lane(id=str(uuid4()), name="")
    pool.lanes.append(raia)

    ids = {}
    for elemento in programa.elementos:
        atividade = Activity(
            id=str(uuid4()),
            name=elemento.nome,
            activity_type=TIPOS_BPMN[elemento.tipo],
            width=0,
            height=0,
        )
        ids[elemento.id.valor] = atividade.id
        raia.activities.append(atividade)

    for fluxo in programa.fluxos:
        pool.transitions.append(
            Transition(
                from_id=ids[fluxo.origem.valor],
                to_id=ids[fluxo.destino.valor],
                label=fluxo.rotulo,
            )
        )

    layout = AutoLayout()
    layout.H_STEP = espacamento
    layout.apply(gerador.pools)

    with TemporaryDirectory(dir=destino.parent) as temporario:
        pacote = Path(temporario) / destino.name
        gerador.save(str(pacote))
        pacote.replace(destino)
