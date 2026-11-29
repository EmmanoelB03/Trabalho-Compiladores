"""Análise léxica, sintática e semântica da linguagem intermediária."""

from collections import defaultdict
from dataclasses import dataclass, field
import json
import re

ESPACAMENTO_PADRAO = 180
TIPOS_BPMN = {
    "inicio": "startEvent",
    "fim": "endEvent",
    "tarefa": "userTask",
    "atividade": "task",
    "exclusivo": "exclusiveGateway",
    "paralelo": "parallelGateway",
    "manual": "manualTask",
    "envio": "sendTask",
    "recepcao": "receiveTask",
    "enlace_envio": "intermediateThrowEvent",
    "enlace_recepcao": "intermediateCatchEvent",
    "mensagem_recepcao": "intermediateCatchEvent",
    "chamada": "callActivity",
}
ENLACES = {"enlace_envio", "enlace_recepcao"}

IDENTIFICADOR = r"[A-Za-z_][A-Za-z_0-9]*"
PALAVRAS_RESERVADAS = {
    "diagrama", "processo", "raia", "em", "chama", "condicao",
    "dado", "referencia", "de", "associar",
    "parametro", "inteiro", "layout", "espacamento", *(TIPOS_BPMN.keys() - {"paralelo"}),
}

INICIOS_ITEM = {*TIPOS_BPMN, "raia", "dado", "referencia", "associar", "parametro", "layout"}

TOKEN = re.compile(
    r'(?P<espaco>\s+|\#[^\n]*)|(?P<texto>"(?:[^"\\\n\r]|\\[^\n\r])*")'
    rf'|(?P<id>{IDENTIFICADOR})|(?P<numero>-?[0-9]+)|(?P<simbolo>->|[{{}}:\[\]=.])'
)


class ErroDSL(ValueError):
    pass


class ErrosDSL(ErroDSL):
    def __init__(self, erros: list[ErroDSL]):
        self.erros = erros
        super().__init__("\n".join(map(str, erros)))


@dataclass(frozen=True)
class Token:
    tipo: str
    valor: str
    linha: int
    coluna: int

    def localizar(self, mensagem: str) -> str:
        return f"linha {self.linha}, coluna {self.coluna}: {mensagem}"

    def erro(self, mensagem: str) -> ErroDSL:
        if self.tipo == "erro":
            mensagem = self.valor
        return ErroDSL(self.localizar(mensagem))


@dataclass(frozen=True)
class Aviso:
    token: Token
    mensagem: str

    def __str__(self) -> str:
        return self.token.localizar(self.mensagem)


def tokens(fonte: str, *, recuperar: bool = False):
    linha = coluna = 1
    posicao = 0
    while posicao < len(fonte):
        trecho = TOKEN.match(fonte, posicao)
        if trecho is None:
            caractere = fonte[posicao]
            mensagem = (
                "texto não terminado" if caractere == '"' else f"caractere inesperado {caractere!r}"
            )
            token = Token("erro", mensagem, linha, coluna)
            if not recuperar:
                raise token.erro(mensagem)
            yield token
            fim = fonte.find("\n", posicao)
            if fim == -1:
                coluna += len(fonte) - posicao
                break
            coluna += fim - posicao
            posicao = fim
            continue
        valor = trecho.group()
        tipo = trecho.lastgroup
        if tipo != "espaco":
            yield Token(tipo, valor, linha, coluna)
        quebras = valor.count("\n")
        if quebras:
            linha += quebras
            coluna = len(valor.rsplit("\n", 1)[1]) + 1
        else:
            coluna += len(valor)
        posicao = trecho.end()
    yield Token("eof", "", linha, coluna)


@dataclass
class Elemento:
    tipo: str
    id: Token
    nome: str
    raia: Token | None = None
    chamada: Token | None = None


@dataclass
class Fluxo:
    origem: Token
    destino: Token
    rotulo: str
    condicao: str | None = None


@dataclass
class Dado:
    id: Token
    nome: str
    objeto: Token | None = None


@dataclass
class Associacao:
    origem: Token
    destino: Token


@dataclass
class Programa:
    id: Token
    nome: str
    elementos: list[Elemento]
    fluxos: list[Fluxo]
    parametros: list[tuple[Token, int]]
    espacamento: Token | None
    raias: list[tuple[Token, str]] = field(default_factory=list)
    dados: list[Dado] = field(default_factory=list)
    associacoes: list[Associacao] = field(default_factory=list)


@dataclass
class PontaMensagem:
    processo: Token
    elemento: Token | None


@dataclass
class Mensagem:
    origem: PontaMensagem
    destino: PontaMensagem
    nome: str


@dataclass
class Diagrama:
    id: Token
    nome: str
    processos: list[Programa]
    mensagens: list[Mensagem] = field(default_factory=list)


@dataclass
class ResultadoValidacao:
    espacamentos: dict[str, int]
    avisos: list[Aviso]


class Parser:
    def __init__(self, fonte: str):
        self.tokens = iter(tokens(fonte, recuperar=True))
        self.atual = next(self.tokens)
        self.seguinte: Token | None = None
        self.erros: list[ErroDSL] = []

    def aceitar(self, valor: str) -> bool:
        if self.atual.valor == valor:
            self.avancar()
            return True
        return False

    def avancar(self) -> Token:
        token = self.atual
        self.atual = self.seguinte if self.seguinte is not None else next(self.tokens)
        self.seguinte = None
        return token

    def espiar(self) -> Token:
        if self.seguinte is None:
            self.seguinte = next(self.tokens)
        return self.seguinte

    def exigir(self, valor: str) -> None:
        if not self.aceitar(valor):
            raise self.atual.erro(f"esperado {valor!r}")

    def ler(self, tipo: str, descricao: str) -> Token:
        if self.atual.tipo != tipo:
            raise self.atual.erro(f"esperado {descricao}")
        return self.avancar()

    def identificador(self) -> Token:
        if self.atual.valor in PALAVRAS_RESERVADAS:
            raise self.atual.erro(f"{self.atual.valor!r} é uma palavra reservada")
        return self.ler("id", "identificador")

    def texto(self) -> str:
        token = self.ler("texto", "texto entre aspas")
        try:
            texto = json.loads(token.valor)
        except json.JSONDecodeError as exc:
            raise token.erro("texto com escape inválido") from exc
        if any(
            ord(char) < 32 and char not in "\t\n\r"
            or 0xD800 <= ord(char) <= 0xDFFF
            or ord(char) in (0xFFFE, 0xFFFF)
            for char in texto
        ):
            raise token.erro("texto contém caractere incompatível com XML")
        return texto

    def arquivo(self) -> list[Diagrama]:
        diagramas = []
        while self.atual.tipo != "eof":
            inicio = self.atual
            try:
                if self.aceitar("diagrama"):
                    diagramas.append(self.diagrama())
                else:
                    processo = self.processo()
                    diagramas.append(Diagrama(processo.id, processo.nome, [processo]))
            except ErroDSL as erro:
                self.erros.append(erro)
                self.sincronizar(inicio, {"processo", "diagrama"})
        if self.erros:
            raise ErrosDSL(self.erros)
        if not diagramas:
            raise self.atual.erro("esperado um processo ou diagrama")
        return diagramas

    def diagrama(self) -> Diagrama:
        id_diagrama = self.identificador()
        nome = self.texto()
        self.exigir("{")
        processos = []
        mensagens = []
        erros_antes = len(self.erros)
        while self.atual.tipo != "eof" and self.atual.valor not in {"}", "diagrama"}:
            inicio = self.atual
            try:
                if self.aceitar("mensagem"):
                    origem = self.ponta_mensagem()
                    self.exigir("->")
                    destino = self.ponta_mensagem()
                    mensagens.append(Mensagem(origem, destino, self.texto()))
                else:
                    processos.append(self.processo())
            except ErroDSL as erro:
                self.erros.append(erro)
                self.sincronizar(inicio, {"processo", "diagrama", "mensagem", "}"})
        fechado = self.fechar_bloco(erros_antes)
        if fechado and not processos and len(self.erros) == erros_antes:
            self.erros.append(id_diagrama.erro("esperado um processo no diagrama"))
        return Diagrama(id_diagrama, nome, processos, mensagens)

    def ponta_mensagem(self) -> PontaMensagem:
        processo = self.identificador()
        elemento = self.identificador() if self.aceitar(".") else None
        return PontaMensagem(processo, elemento)

    def processo(self) -> Programa:
        self.exigir("processo")
        id_processo = self.identificador()
        nome = self.texto()
        self.exigir("{")
        programa = Programa(id_processo, nome, [], [], [], None)
        limites = {"}", "processo", "diagrama"}
        erros_antes = len(self.erros)
        while self.atual.tipo != "eof" and self.atual.valor not in limites:
            inicio = self.atual
            try:
                self.item(programa)
            except ErroDSL as erro:
                self.erros.append(erro)
                self.sincronizar(inicio, limites | INICIOS_ITEM, por_linha=True)
        self.fechar_bloco(erros_antes)
        return programa

    def fechar_bloco(self, erros_antes: int) -> bool:
        if self.aceitar("}"):
            return True
        if self.atual.tipo != "eof" or len(self.erros) == erros_antes:
            self.erros.append(self.atual.erro("esperado '}'"))
        return False

    def sincronizar(self, inicio: Token, limites: set[str], *, por_linha: bool = False) -> None:
        if self.atual is inicio and self.atual.tipo != "eof":
            self.avancar()
        while self.atual.tipo != "eof" and self.atual.valor not in limites:
            if self.atual.linha > inicio.linha and (
                self.atual.tipo == "erro" or (por_linha and self.atual.tipo == "id")
            ):
                break
            self.avancar()

    def item(self, programa: Programa) -> None:
        token = self.atual
        # "paralelo" continua válido como ID em programas anteriores.
        if token.valor in TIPOS_BPMN and (
            token.valor != "paralelo" or self.espiar().valor != "->"
        ):
            tipo = self.avancar().valor
            elemento = Elemento(tipo, self.identificador(), self.texto())
            if tipo == "chamada":
                self.exigir("chama")
                elemento.chamada = self.identificador()
            if self.aceitar("em"):
                elemento.raia = self.identificador()
            programa.elementos.append(elemento)
        elif self.aceitar("raia"):
            programa.raias.append((self.identificador(), self.texto()))
        elif self.aceitar("dado"):
            programa.dados.append(Dado(self.identificador(), self.texto()))
        elif self.aceitar("referencia"):
            dado = Dado(self.identificador(), self.texto())
            self.exigir("de")
            dado.objeto = self.identificador()
            programa.dados.append(dado)
        elif self.aceitar("associar"):
            origem = self.identificador()
            self.exigir("->")
            programa.associacoes.append(Associacao(origem, self.identificador()))
        elif self.aceitar("parametro"):
            nome_parametro = self.identificador()
            self.exigir(":")
            self.exigir("inteiro")
            self.exigir("=")
            numero = self.ler("numero", "número inteiro")
            programa.parametros.append((nome_parametro, ler_inteiro(numero)))
        elif self.aceitar("layout"):
            if programa.espacamento is not None:
                raise token.erro("layout já declarado")
            self.exigir("espacamento")
            self.exigir("=")
            if self.atual.tipo == "numero":
                programa.espacamento = self.avancar()
            else:
                programa.espacamento = self.identificador()
        elif token.tipo == "id":
            programa.fluxos.extend(self.fluxos())
        else:
            raise token.erro("esperada uma declaração, conexão ou '}'")

    def fluxos(self) -> list[Fluxo]:
        origem = self.identificador()
        self.exigir("->")
        fluxos = []
        while True:
            destino = self.identificador()
            rotulo = ""
            condicao = None
            if self.aceitar("["):
                if self.atual.tipo == "texto":
                    rotulo = self.texto()
                elif self.atual.valor != "condicao":
                    raise self.atual.erro("esperado rótulo ou condição")
                if self.aceitar("condicao"):
                    condicao = self.texto()
                self.exigir("]")
            fluxos.append(Fluxo(origem, destino, rotulo, condicao))
            if not self.aceitar("->"):
                return fluxos
            origem = destino


def ler_inteiro(token: Token) -> int:
    try:
        return int(token.valor)
    except ValueError as exc:
        raise token.erro("inteiro grande demais") from exc


def validar(diagramas: list[Diagrama], argumentos: dict[str, int]) -> ResultadoValidacao:
    nomes_diagramas = set()
    processos = {}
    for diagrama in diagramas:
        if diagrama.id.valor in nomes_diagramas:
            raise diagrama.id.erro(f"diagrama {diagrama.id.valor!r} já declarado")
        nomes_diagramas.add(diagrama.id.valor)
        for processo in diagrama.processos:
            if processo.id.valor in processos:
                raise processo.id.erro(f"processo {processo.id.valor!r} já declarado")
            processos[processo.id.valor] = processo
    declarados = {nome.valor for p in processos.values() for nome, _ in p.parametros}
    for nome in argumentos.keys() - declarados:
        raise ErroDSL(f"parâmetro {nome!r} não declarado")
    avisos: list[Aviso] = []
    espacamentos = {
        nome: validar_processo(processo, argumentos, processos, avisos)
        for nome, processo in processos.items()
    }
    for diagrama in diagramas:
        validar_enlaces(diagrama, avisos)
        validar_mensagens(diagrama)
    return ResultadoValidacao(espacamentos, avisos)


def validar_mensagens(diagrama: Diagrama) -> None:
    elementos = {
        processo.id.valor: {elemento.id.valor for elemento in processo.elementos}
        for processo in diagrama.processos
    }
    for mensagem in diagrama.mensagens:
        for ponta in (mensagem.origem, mensagem.destino):
            processo = ponta.processo
            if processo.valor not in elementos:
                raise processo.erro(f"processo {processo.valor!r} não declarado neste diagrama")
            if ponta.elemento and ponta.elemento.valor not in elementos[processo.valor]:
                raise ponta.elemento.erro(
                    f"elemento {ponta.elemento.valor!r} não declarado em {processo.valor!r}"
                )
        if mensagem.origem.processo.valor == mensagem.destino.processo.valor:
            raise mensagem.destino.processo.erro("mensagem precisa conectar pools diferentes")


def validar_processo(
    programa: Programa, argumentos: dict[str, int], processos: dict[str, Programa],
    avisos: list[Aviso],
) -> int:
    raias = set()
    for raia, _ in programa.raias:
        if raia.valor in raias:
            raise raia.erro(f"raia {raia.valor!r} já declarada")
        raias.add(raia.valor)

    elementos = {}
    for elemento in programa.elementos:
        id_elemento = elemento.id.valor
        if id_elemento in elementos:
            raise elemento.id.erro(f"elemento {id_elemento!r} já declarado")
        elementos[id_elemento] = elemento.tipo
        if elemento.raia and elemento.raia.valor not in raias:
            raise elemento.raia.erro(f"raia {elemento.raia.valor!r} não declarada")
        if elemento.chamada and elemento.chamada.valor not in processos:
            raise elemento.chamada.erro(
                f"processo chamado {elemento.chamada.valor!r} não declarado"
            )
        if elemento.tipo in ENLACES and not elemento.nome.strip():
            raise elemento.id.erro("um evento de ligação precisa de nome")
    validar_dados(programa, elementos, avisos)
    if not elementos and not programa.dados:
        raise programa.id.erro("o processo precisa de pelo menos um elemento")
    if elementos and "inicio" not in elementos.values():
        avisos.append(Aviso(programa.id, "processo sem evento de início"))

    fluxos = set()
    origens = set()
    for fluxo in programa.fluxos:
        for referencia in (fluxo.origem, fluxo.destino):
            if referencia.valor not in elementos:
                raise referencia.erro(f"elemento {referencia.valor!r} não declarado")
        origem = fluxo.origem.valor
        destino = fluxo.destino.valor
        origens.add(origem)
        if elementos[origem] == "fim":
            raise fluxo.origem.erro("evento de fim não pode ter fluxo de saída")
        if elementos[destino] == "inicio":
            raise fluxo.destino.erro("evento de início não pode receber fluxo")
        if elementos[origem] == "enlace_envio":
            raise fluxo.origem.erro("evento de envio de enlace não pode ter fluxo de saída")
        if elementos[destino] == "enlace_recepcao":
            raise fluxo.destino.erro("evento de recepção de enlace não pode receber fluxo")
        chave = (origem, destino, fluxo.rotulo, fluxo.condicao)
        if chave in fluxos:
            avisos.append(Aviso(fluxo.origem, f"fluxo repetido de {origem!r} para {destino!r}"))
        fluxos.add(chave)
    for elemento in programa.elementos:
        if elemento.tipo in {"exclusivo", "paralelo"} and elemento.id.valor not in origens:
            avisos.append(Aviso(elemento.id, f"gateway {elemento.tipo} sem fluxo de saída"))

    parametros = {}
    for nome, valor in programa.parametros:
        if nome.valor in parametros:
            raise nome.erro(f"parâmetro {nome.valor!r} já declarado")
        parametros[nome.valor] = argumentos.get(nome.valor, valor)

    token = programa.espacamento
    if token is None:
        return ESPACAMENTO_PADRAO
    if token.tipo == "numero":
        valor = ler_inteiro(token)
    else:
        if token.valor not in parametros:
            raise token.erro(f"parâmetro {token.valor!r} não declarado")
        valor = parametros[token.valor]
    if valor <= 0:
        raise token.erro("o espaçamento precisa ser um inteiro positivo")
    return valor


def validar_dados(programa: Programa, elementos: dict[str, str], avisos: list[Aviso]) -> None:
    ids = set(elementos)
    objetos = set()
    for dado in programa.dados:
        chave = dado.id.valor
        if chave in ids:
            raise dado.id.erro(f"elemento {chave!r} já declarado")
        ids.add(chave)
        if dado.objeto is None:
            objetos.add(chave)
    for dado in programa.dados:
        if dado.objeto is not None and dado.objeto.valor not in objetos:
            raise dado.objeto.erro(f"objeto de dados {dado.objeto.valor!r} não declarado")
    for associacao in programa.associacoes:
        for ponta in (associacao.origem, associacao.destino):
            if ponta.valor not in ids:
                raise ponta.erro(f"elemento da associação {ponta.valor!r} não declarado")
        origem_atividade = associacao.origem.valor in elementos
        destino_atividade = associacao.destino.valor in elementos
        if origem_atividade == destino_atividade:
            avisos.append(Aviso(
                associacao.origem, "a associação deveria ligar um elemento de fluxo a um dado"
            ))


def validar_enlaces(diagrama: Diagrama, avisos: list[Aviso]) -> None:
    recepcoes = defaultdict(list)
    envios = []
    for processo in diagrama.processos:
        for elemento in processo.elementos:
            if elemento.tipo == "enlace_recepcao":
                recepcoes[elemento.nome].append((processo.id.valor, elemento.id))
            elif elemento.tipo == "enlace_envio":
                envios.append((processo.id.valor, elemento))

    com_envio = set()
    for processo, envio in envios:
        candidatas = recepcoes[envio.nome]
        locais = [token for dono, token in candidatas if dono == processo]
        alvos = locais or [token for _, token in candidatas]
        if not alvos:
            raise envio.id.erro(f"enlace {envio.nome!r} sem recepção no diagrama")
        if len(alvos) > 1:
            avisos.append(Aviso(envio.id, f"recepção ambígua para o enlace {envio.nome!r}"))
        com_envio.update(alvos)

    for nome, candidatas in recepcoes.items():
        locais = set()
        for processo, token in candidatas:
            if processo in locais:
                avisos.append(Aviso(token, f"recepção repetida do enlace {nome!r} no processo"))
            locais.add(processo)
            if token not in com_envio:
                avisos.append(Aviso(token, f"enlace {nome!r} sem envio correspondente"))
