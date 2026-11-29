"""
layout.py — AutoLayout: posicionamento topológico de pools/lanes e geração de waypoints.
"""

from __future__ import annotations
from collections import defaultdict
from collections.abc import Sequence
from typing import Dict, List, Tuple

from .models import Pool, Lane, Activity, DataObject, MessageFlow, Point


class AutoLayout:
    H_STEP     = 180
    V_STEP     = 110
    MARGIN_X   = 80
    MARGIN_Y   = 55
    LANE_MIN_H = 180
    POOL_HDR   = 30
    LANE_HDR   = 30
    CANVAS_X   = 100
    CANVAS_Y   = 50
    POOL_GAP   = 80

    def apply(
        self, pools: List[Pool], horizontal_steps: dict[str, int] | None = None,
        message_flows: Sequence[MessageFlow] = (),
    ) -> None:
        horizontal_steps = horizontal_steps or {}
        pool_y = self.CANVAS_Y
        for pool in pools:
            if self._needs_layout(pool):
                retornos = self._layout_pool(pool, pool_y, horizontal_steps.get(pool.id, self.H_STEP))
                self._gen_waypoints(pool, retornos)
            pool_y += pool.height + self.POOL_GAP
        if message_flows:
            self._layout_mensagens(pools, message_flows)

    def _layout_mensagens(self, pools: list[Pool], mensagens: Sequence[MessageFlow]) -> None:
        pontas = {pool.id: (pool, pool, indice) for indice, pool in enumerate(pools)}
        pontas.update(
            (atividade.id, (pool, atividade, indice))
            for indice, pool in enumerate(pools)
            for raia in pool.lanes for atividade in raia.activities
        )
        lateral = max(pool.x + pool.width for pool in pools) + self.POOL_GAP / 2
        for mensagem in mensagens:
            pool_a, origem, indice_a = pontas[mensagem.source_id]
            pool_b, destino, indice_b = pontas[mensagem.target_id]
            descendo = indice_a < indice_b
            margem = self.POOL_GAP / 2
            borda_a = pool_a.y + pool_a.height if descendo else pool_a.y
            borda_b = pool_b.y if descendo else pool_b.y + pool_b.height
            xa = origem.x + origem.width / 2
            xb = destino.x + destino.width / 2
            ya = origem.y + origem.height if descendo else origem.y
            yb = destino.y if descendo else destino.y + destino.height
            if abs(indice_a - indice_b) == 1:
                meio = (borda_a + borda_b) / 2
                rota = [Point(xa, meio), Point(xb, meio)]
            else:
                saida = borda_a + margem if descendo else borda_a - margem
                chegada = borda_b - margem if descendo else borda_b + margem
                rota = [
                    Point(xa, saida), Point(lateral, saida),
                    Point(lateral, chegada), Point(xb, chegada),
                ]
            pontos = [Point(xa, ya), *rota, Point(xb, yb)]
            mensagem.points = [
                ponto for indice, ponto in enumerate(pontos)
                if indice == 0 or ponto != pontos[indice - 1]
            ]

    @staticmethod
    def _needs_layout(pool: Pool) -> bool:
        for lane in pool.lanes:
            for act in lane.activities:
                if act.x != 0 or act.y != 0:
                    return False
        return True

    def _layout_pool(
        self, pool: Pool, pool_y: float, horizontal_step: int
    ) -> set[tuple[str, str]]:
        pool.x = self.CANVAS_X
        pool.y = pool_y

        all_acts: Dict[str, Activity] = {
            a.id: a for lane in pool.lanes for a in lane.activities
        }
        outgoing: Dict[str, List[str]] = {aid: [] for aid in all_acts}
        in_deg:   Dict[str, int]       = {aid: 0  for aid in all_acts}
        for t in pool.transitions:
            if t.from_id in all_acts and t.to_id in all_acts:
                outgoing[t.from_id].append(t.to_id)
                in_deg[t.to_id] += 1

        columns, retornos = self._topo_columns(all_acts, outgoing, in_deg)
        dados_por_raia = self._dados_por_raia(pool)

        lane_y_offset = 0
        max_pool_w    = 0
        for lane in pool.lanes:
            self._layout_lane(lane, pool, columns, lane_y_offset, horizontal_step)
            dados = dados_por_raia.get(lane.id, [])
            if dados:
                self._layout_dados(lane, pool, dados)
            lane_y_offset += lane.height
            max_pool_w = max(max_pool_w, lane.width)

        pool.width  = max(600, max_pool_w)
        pool.height = max(200, lane_y_offset)
        return retornos

    @staticmethod
    def _dados_por_raia(pool: Pool) -> dict[str, list[tuple[DataObject, Activity | None]]]:
        if not pool.data_objects or not pool.lanes:
            return {}
        atividades = {
            a.id: (lane.id, a) for lane in pool.lanes for a in lane.activities
        }
        ancoras = {}
        for assoc in pool.associations:
            if assoc.source_id in atividades:
                ancoras.setdefault(assoc.target_id, atividades[assoc.source_id])
            if assoc.target_id in atividades:
                ancoras.setdefault(assoc.source_id, atividades[assoc.target_id])
        dados = defaultdict(list)
        for dado in pool.data_objects:
            raia_id, ancora = ancoras.get(dado.id, (pool.lanes[0].id, None))
            dados[raia_id].append((dado, ancora))
        return dados

    def _layout_dados(
        self, lane: Lane, pool: Pool, dados: list[tuple[DataObject, Activity | None]]
    ) -> None:
        margem_x = int(lane.x + self.MARGIN_X)
        x_livre = margem_x
        y = lane.y + lane.height
        for dado, ancora in sorted(dados, key=lambda item: item[1].x if item[1] else margem_x):
            x = ancora.x + (ancora.width - dado.width) // 2 if ancora else margem_x
            dado.x = max(x_livre, x)
            dado.y = y
            x_livre = dado.x + max(dado.width, 100) + 20
        # O texto do objeto fica abaixo do ícone.
        lane.height += max(dado.height for dado, _ in dados) + 100
        lane.width = max(lane.width, int(x_livre - pool.x + self.MARGIN_X))

    def _layout_lane(
        self,
        lane: Lane,
        pool: Pool,
        columns: Dict[str, int],
        y_offset: float,
        horizontal_step: int,
    ) -> None:
        lane.x = pool.x + self.POOL_HDR + self.LANE_HDR
        lane.y = pool.y + y_offset

        act_map: Dict[str, Activity] = {a.id: a for a in lane.activities}
        lane_cols = {aid: col for aid, col in columns.items() if aid in act_map}

        col_groups: Dict[int, List[str]] = defaultdict(list)
        for aid, col in lane_cols.items():
            col_groups[col].append(aid)

        for col in col_groups:
            col_groups[col].sort(
                key=lambda aid: (0 if "event" in act_map[aid].activity_type.lower() else 1)
            )

        max_col  = max(lane_cols.values(), default=0) if lane_cols else 0
        max_rows = max((len(v) for v in col_groups.values()), default=1)

        lane_w = max(600,
            self.POOL_HDR + self.LANE_HDR + self.MARGIN_X
            + (max_col + 1) * horizontal_step + self.MARGIN_X)
        lane_h = max(self.LANE_MIN_H,
            self.MARGIN_Y + max_rows * self.V_STEP + self.MARGIN_Y)
        lane.width  = lane_w
        lane.height = lane_h

        for col, act_ids in col_groups.items():
            n = len(act_ids)
            for row, aid in enumerate(act_ids):
                act = act_map[aid]
                ew, eh = self._elem_size(act.activity_type)
                if act.width  == 0: act.width  = ew
                if act.height == 0: act.height = eh

                cx = pool.x + self.POOL_HDR + self.LANE_HDR + self.MARGIN_X + col * horizontal_step
                total_h = n * self.V_STEP
                inner_h = lane_h - 2 * self.MARGIN_Y
                start_y = lane.y + self.MARGIN_Y + max(0, (inner_h - total_h) // 2)
                cy = start_y + row * self.V_STEP

                act.x = cx
                act.y = cy
                lane.width = max(lane.width, int(act.x - pool.x + act.width + self.MARGIN_X))

    @staticmethod
    def _topo_columns(
        all_acts: Dict[str, Activity],
        outgoing: Dict[str, List[str]],
        in_deg: Dict[str, int],
    ) -> tuple[dict[str, int], set[tuple[str, str]]]:
        inicios = [chave for chave, ato in all_acts.items() if ato.activity_type == "startEvent"]
        raizes = [chave for chave in all_acts if in_deg[chave] == 0]
        visitados = set()
        ativos = set()
        ordem = []
        retornos = set()

        # Uma aresta para um ancestral da busca fecha um ciclo.
        for raiz in (*inicios, *raizes, *all_acts):
            if raiz in visitados:
                continue
            visitados.add(raiz)
            ativos.add(raiz)
            pilha = [(raiz, iter(outgoing[raiz]))]
            while pilha:
                origem, destinos = pilha[-1]
                destino = next(destinos, None)
                if destino is None:
                    ordem.append(origem)
                    ativos.remove(origem)
                    pilha.pop()
                elif destino in ativos:
                    retornos.add((origem, destino))
                elif destino not in visitados:
                    visitados.add(destino)
                    ativos.add(destino)
                    pilha.append((destino, iter(outgoing[destino])))

        columns = dict.fromkeys(all_acts, 0)
        for origem in reversed(ordem):
            for destino in outgoing[origem]:
                if (origem, destino) not in retornos:
                    columns[destino] = max(columns[destino], columns[origem] + 1)
        return columns, retornos

    def _gen_waypoints(self, pool: Pool, retornos: set[tuple[str, str]]) -> None:
        fundo = pool.y + pool.height
        nivel_retorno = fundo
        act_map = {a.id: a for lane in pool.lanes for a in lane.activities}
        for t in pool.transitions:
            if t.points:
                continue
            src = act_map.get(t.from_id)
            tgt = act_map.get(t.to_id)
            if not (src and tgt):
                continue

            sx = src.x + src.width
            sy = src.y + src.height // 2
            tx = tgt.x
            ty = tgt.y + tgt.height // 2

            if (t.from_id, t.to_id) in retornos:
                nivel_retorno += 20
                saida = sx + 8
                entrada = tx - 8
                t.points = [
                    Point(sx, sy), Point(saida, sy), Point(saida, nivel_retorno),
                    Point(entrada, nivel_retorno), Point(entrada, ty), Point(tx, ty),
                ]
            elif abs(sy - ty) < 5:
                t.points = [Point(sx, sy), Point(tx, ty)]
            else:
                mid_x = (sx + tx) / 2
                t.points = [Point(sx, sy), Point(mid_x, sy), Point(mid_x, ty), Point(tx, ty)]

        if nivel_retorno > fundo:
            reserva = nivel_retorno - fundo + 20
            pool.height += reserva
            pool.lanes[-1].height += reserva

        elementos = act_map | {dado.id: dado for dado in pool.data_objects}
        for assoc in pool.associations:
            if assoc.points:
                continue
            origem = elementos.get(assoc.source_id)
            destino = elementos.get(assoc.target_id)
            if origem is None or destino is None:
                continue
            if origem.y == destino.y:
                esquerda, direita = (origem, destino) if origem.x <= destino.x else (destino, origem)
                pontos = [
                    Point(esquerda.x + esquerda.width, esquerda.y + esquerda.height / 2),
                    Point(direita.x, direita.y + direita.height / 2),
                ]
                assoc.points = pontos if esquerda is origem else pontos[::-1]
            else:
                sx = origem.x + origem.width / 2
                tx = destino.x + destino.width / 2
                sy = origem.y + origem.height if origem.y < destino.y else origem.y
                ty = destino.y if origem.y < destino.y else destino.y + destino.height
                meio = (sy + ty) / 2
                assoc.points = [Point(sx, sy), Point(sx, meio), Point(tx, meio), Point(tx, ty)]

    @staticmethod
    def _elem_size(activity_type: str) -> Tuple[int, int]:
        tag = activity_type.lower()
        if "event"   in tag: return (30, 30)
        if "gateway" in tag: return (40, 40)
        return (100, 70)
