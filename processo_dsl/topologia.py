"""Ordenação de nós de um fluxo que pode conter ciclos."""

from collections.abc import Iterable, Mapping, Sequence


def colunas_topologicas(
    saidas: Mapping[str, Sequence[str]], raizes: Iterable[str],
) -> tuple[dict[str, int], set[tuple[str, str]]]:
    visitados = set()
    ativos = set()
    ordem = []
    retornos = set()

    # Uma aresta para um ancestral da busca fecha um ciclo.
    for raiz in (*raizes, *saidas):
        if raiz in visitados:
            continue
        visitados.add(raiz)
        ativos.add(raiz)
        pilha = [(raiz, iter(saidas[raiz]))]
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
                pilha.append((destino, iter(saidas[destino])))

    colunas = dict.fromkeys(saidas, 0)
    for origem in reversed(ordem):
        for destino in saidas[origem]:
            if (origem, destino) not in retornos:
                colunas[destino] = max(colunas[destino], colunas[origem] + 1)
    return colunas, retornos
