"""Posiciona os fluxos validados para a prévia SVG."""

from collections import defaultdict
from dataclasses import dataclass

from ..linguagem import Diagrama, ENLACES, Programa
from ..topologia import colunas_topologicas


EVENTOS = {"inicio", "fim", "mensagem_recepcao", *ENLACES}
GATEWAYS = {"exclusivo", "paralelo"}
LARGURA_TAREFA = 144
PASSO_Y = 104
MARGEM = 18

Vertice = str | tuple[int, int]


@dataclass
class Trecho:
    fluxo: int
    origem: Vertice
    destino: Vertice
    inicial: bool
    canal: int = 0


def gerar_preview(diagramas: list[Diagrama], espacamentos: dict[str, int]) -> dict:
    nodes, edges, groups = [], [], []
    largura, altura = 0, 0
    for diagrama in diagramas:
        for processo in diagrama.processos:
            if not processo.elementos:
                continue
            if groups:
                altura += 14
            nos, fluxos, width, height = _posicionar(
                processo, espacamentos[processo.id.valor], altura
            )
            nodes.extend(nos)
            edges.extend(fluxos)
            groups.append({"nome": processo.nome, "y": altura, "height": height})
            largura = max(largura, width)
            altura += height
    return {"nodes": nodes, "edges": edges, "groups": groups, "width": largura, "height": altura}


def _posicionar(processo: Programa, espacamento: int, topo: int) -> tuple:
    elementos = {elemento.id.valor: elemento for elemento in processo.elementos}
    saidas = {chave: [] for chave in elementos}
    entradas = set()
    for fluxo in processo.fluxos:
        saidas[fluxo.origem.valor].append(fluxo.destino.valor)
        entradas.add(fluxo.destino.valor)
    inicios = [chave for chave, elemento in elementos.items() if elemento.tipo == "inicio"]
    raizes = [chave for chave in elementos if chave not in entradas]
    colunas, retornos = colunas_topologicas(saidas, (*inicios, *raizes))

    camadas: list[list[Vertice]] = [[] for _ in range(max(colunas.values()) + 1)]
    trechos: list[list[Trecho]] = [[] for _ in range(len(camadas) - 1)]
    for chave, coluna in colunas.items():
        camadas[coluna].append(chave)
    rotulos = [fluxo.rotulo or fluxo.condicao or "" for fluxo in processo.fluxos]
    fluxos_retorno = {}
    for indice, fluxo in enumerate(processo.fluxos):
        origem, destino = fluxo.origem.valor, fluxo.destino.valor
        if (origem, destino) in retornos:
            fluxos_retorno[indice] = (origem, destino)
            continue
        # Arestas longas ocupam uma posição livre nas colunas intermediárias.
        inicio, fim = colunas[origem], colunas[destino]
        caminho: list[Vertice] = [origem]
        for coluna in range(inicio + 1, fim):
            virtual = (indice, coluna)
            camadas[coluna].append(virtual)
            caminho.append(virtual)
        caminho.append(destino)
        for coluna, (a, b) in enumerate(zip(caminho, caminho[1:]), inicio):
            trechos[coluna].append(Trecho(indice, a, b, coluna == inicio))

    centro = topo + 45 + max(map(len, camadas)) * PASSO_Y / 2
    ys = _alinhar_camadas(camadas, trechos, centro)
    dimensoes = {
        chave: _dimensoes(elemento.tipo) for chave, elemento in elementos.items()
    }
    larguras = [
        max(
            (_largura_coluna(elementos[chave].nome, dimensoes[chave][0])
             for chave in camada if isinstance(chave, str)),
            default=0,
        )
        for camada in camadas
    ]
    reserva_antes = [10] * len(camadas)
    reserva_depois = [10] * len(camadas)
    canais_retorno = {}
    for indice, (origem, destino) in fluxos_retorno.items():
        a, b = colunas[origem], colunas[destino]
        canais_retorno[indice] = (reserva_depois[a], reserva_antes[b])
        reserva_depois[a] += 7
        reserva_antes[b] += 7

    rotulos_posicionados = {}
    centros_x, inicio_intervalos, larguras_intervalos = [], [], []
    x = MARGEM + reserva_antes[0]
    for coluna, largura in enumerate(larguras):
        centros_x.append(x + largura / 2)
        x += largura + reserva_depois[coluna]
        if coluna == len(trechos):
            break
        grupo = trechos[coluna]
        canais = _distribuir_canais(grupo, ys)
        rotulos_por_linha = defaultdict(list)
        for trecho in grupo:
            if trecho.inicial and rotulos[trecho.fluxo]:
                rotulos_por_linha[ys[trecho.destino]].append(trecho.fluxo)
        largura_rotulos = 0
        for y, indices in rotulos_por_linha.items():
            posicao = 4
            for indice in indices:
                largura_label = _largura_rotulo(rotulos[indice])
                rotulos_posicionados[indice] = (x + posicao, y - 20, largura_label)
                posicao += largura_label + 4
            largura_rotulos = max(largura_rotulos, posicao)
        intervalo = max(
            min(espacamento, 480) - LARGURA_TAREFA - 20, 20,
            largura_rotulos, (canais + 1) * 8,
        )
        inicio_intervalos.append(x)
        larguras_intervalos.append(intervalo)
        x += intervalo + reserva_antes[coluna + 1]

    largura_preview = max(184, x + MARGEM)
    base = max(ys.values()) + 78
    prefixo = f"{processo.id.valor}:"
    nos = []
    for chave, elemento in elementos.items():
        largura, altura = dimensoes[chave]
        nos.append({
            "id": prefixo + chave, "processo": processo.nome, "elemento": chave,
            "nome": elemento.nome, "tipo": elemento.tipo, "x": centros_x[colunas[chave]] - largura / 2,
            "y": ys[chave] - altura / 2, "largura": largura, "altura": altura,
        })

    rotas = [[] for _ in processo.fluxos]
    for coluna, grupo in enumerate(trechos):
        canais = max((trecho.canal for trecho in grupo), default=0)
        for trecho in grupo:
            x0 = centros_x[coluna] + dimensoes.get(trecho.origem, (0, 0))[0] / 2
            x1 = centros_x[coluna + 1] - dimensoes.get(trecho.destino, (0, 0))[0] / 2
            y0, y1 = ys[trecho.origem], ys[trecho.destino]
            meio = inicio_intervalos[coluna] + larguras_intervalos[coluna] * trecho.canal / (canais + 1)
            pontos = [(x0, y0), (x1, y1)] if y0 == y1 else [
                (x0, y0), (meio, y0), (meio, y1), (x1, y1),
            ]
            rotas[trecho.fluxo].extend(pontos if trecho.inicial else pontos[1:])

    for nivel, (indice, (origem, destino)) in enumerate(fluxos_retorno.items()):
        a, b = colunas[origem], colunas[destino]
        reserva_a, reserva_b = canais_retorno[indice]
        x0 = centros_x[a] + dimensoes[origem][0] / 2
        x1 = centros_x[b] - dimensoes[destino][0] / 2
        saida = centros_x[a] + larguras[a] / 2 + reserva_a
        entrada = centros_x[b] - larguras[b] / 2 - reserva_b
        y0, y1 = ys[origem], ys[destino]
        y = base + 20 + 24 * nivel
        rotas[indice] = [(x0, y0), (saida, y0), (saida, y), (entrada, y), (entrada, y1), (x1, y1)]
        if rotulos[indice]:
            largura = _largura_rotulo(rotulos[indice])
            x_rotulo = max(4, min(largura_preview - largura - 4, (saida + entrada - largura) / 2))
            rotulos_posicionados[indice] = (x_rotulo, y - 20, largura)

    fluxos = []
    for indice, fluxo in enumerate(processo.fluxos):
        fluxos.append({
            "origem": prefixo + fluxo.origem.valor, "destino": prefixo + fluxo.destino.valor,
            "rotulo": fluxo.rotulo, "condicao": fluxo.condicao, "pontos": rotas[indice],
            "rotulo_posicao": rotulos_posicionados.get(indice), "retorno": indice in fluxos_retorno,
        })
    altura = base - topo + 24 * len(fluxos_retorno) + 4
    return nos, fluxos, largura_preview, altura


def _dimensoes(tipo: str) -> tuple[int, int]:
    if tipo in EVENTOS:
        return 32, 32
    if tipo in GATEWAYS:
        return 46, 46
    return LARGURA_TAREFA, 56


def _largura_coluna(nome: str, largura: int) -> int:
    return max(largura, 128) if nome.strip() else largura


def _largura_rotulo(texto: str) -> int:
    return min(144, max(34, len(texto) * 7 + 12))


def _alinhar_camadas(
    camadas: list[list[Vertice]], trechos: list[list[Trecho]], centro: float,
) -> dict[Vertice, float]:
    ys = {
        no: centro + (linha - (len(camada) - 1) / 2) * PASSO_Y
        for camada in camadas for linha, no in enumerate(camada)
    }
    # Ordena cada coluna pela posição dos vizinhos para reduzir cruzamentos.
    for para_direita in (True, False, True):
        ordem = range(len(trechos)) if para_direita else reversed(range(len(trechos)))
        for coluna in ordem:
            vizinhos = defaultdict(list)
            for trecho in trechos[coluna]:
                no, vizinho = ((trecho.destino, trecho.origem) if para_direita
                               else (trecho.origem, trecho.destino))
                vizinhos[no].append(ys[vizinho])
            camada = camadas[coluna + int(para_direita)]
            posicoes = sorted(ys[no] for no in camada)
            camada.sort(key=lambda no: sum(vizinhos[no]) / len(vizinhos[no]) if vizinhos[no] else ys[no])
            ys.update(zip(camada, posicoes))

    # Mantém sequências na linha da etapa anterior e centraliza junções.
    meia_linha = PASSO_Y / 2
    for coluna, grupo in enumerate(trechos, 1):
        anteriores = defaultdict(set)
        seguintes = defaultdict(set)
        for trecho in grupo:
            anteriores[trecho.destino].add(trecho.origem)
            seguintes[trecho.origem].add(trecho.destino)
        camada = camadas[coluna]
        alvos = []
        for no in camada:
            origens = anteriores[no]
            if not origens or (len(origens) == 1 and len(seguintes[next(iter(origens))]) > 1):
                alvos.append(ys[no])
                continue
            linhas = [ys[origem] for origem in origens]
            alvo = (min(linhas) + max(linhas)) / 2
            alvos.append(centro + round((alvo - centro) / meia_linha) * meia_linha)
        for linha in sorted(range(len(camada)), key=lambda i: abs(alvos[i] - centro), reverse=True):
            minimo = ys[camada[linha - 1]] + PASSO_Y if linha else float("-inf")
            maximo = ys[camada[linha + 1]] - PASSO_Y if linha + 1 < len(camada) else float("inf")
            ys[camada[linha]] = min(maximo, max(minimo, alvos[linha]))
    return ys


def _distribuir_canais(trechos: list[Trecho], ys: dict[Vertice, float]) -> int:
    # Trechos que só se tocam no centro de um nó podem usar o mesmo canal.
    intervalos = sorted(
        ((min(ys[t.origem], ys[t.destino]), max(ys[t.origem], ys[t.destino]), t) for t in trechos),
        key=lambda intervalo: intervalo[:2],
    )
    fins = []
    for inicio, fim, trecho in intervalos:
        if inicio == fim:
            continue
        canal = next((i for i, ocupado in enumerate(fins) if ocupado <= inicio), len(fins))
        if canal == len(fins):
            fins.append(fim)
        fins[canal] = fim
        trecho.canal = canal + 1
    return len(fins)
