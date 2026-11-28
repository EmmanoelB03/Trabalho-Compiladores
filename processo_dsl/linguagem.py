"""Análise léxica, sintática e semântica da linguagem intermediária."""

from dataclasses import dataclass
import json
import re

ESPACAMENTO_PADRAO = 180
TIPOS_BPMN = {
    "inicio": "startEvent",
    "fim": "endEvent",
    "tarefa": "userTask",
    "atividade": "task",
    "exclusivo": "exclusiveGateway",
}

IDENTIFICADOR = r"[A-Za-z_][A-Za-z_0-9]*"
PALAVRAS_RESERVADAS = {
    "processo", "parametro", "inteiro", "layout", "espacamento", *TIPOS_BPMN,
}

TOKEN = re.compile(
    r'(?P<espaco>\s+|\#[^\n]*)|(?P<texto>"(?:[^"\\\n\r]|\\[^\n\r])*")'
    rf'|(?P<id>{IDENTIFICADOR})|(?P<numero>-?[0-9]+)|(?P<simbolo>->|[{{}}:\[\]=])'
)


class ErroDSL(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    tipo: str
    valor: str
    linha: int
    coluna: int

    def erro(self, mensagem: str) -> ErroDSL:
        return ErroDSL(f"linha {self.linha}, coluna {self.coluna}: {mensagem}")


def tokens(fonte: str):
    linha = coluna = 1
    posicao = 0
    while posicao < len(fonte):
        trecho = TOKEN.match(fonte, posicao)
        if trecho is None:
            raise ErroDSL(
                f"linha {linha}, coluna {coluna}: caractere inesperado {fonte[posicao]!r}"
            )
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


@dataclass
class Fluxo:
    origem: Token
    destino: Token
    rotulo: str


@dataclass
class Programa:
    id: Token
    nome: str
    elementos: list[Elemento]
    fluxos: list[Fluxo]
    parametros: list[tuple[Token, int]]
    espacamento: Token | None


class Parser:
    def __init__(self, fonte: str):
        self.tokens = iter(tokens(fonte))
        self.atual = next(self.tokens)

    def aceitar(self, valor: str) -> bool:
        if self.atual.valor == valor:
            self.avancar()
            return True
        return False

    def avancar(self) -> Token:
        token = self.atual
        self.atual = next(self.tokens)
        return token

    def exigir(self, valor: str) -> None:
        if not self.aceitar(valor):
            raise self.atual.erro(f"esperado {valor!r}")

    def ler(self, tipo: str, descricao: str) -> Token:
        if self.atual.tipo != tipo:
            raise self.atual.erro(f"esperado {descricao}")
        return self.avancar()

    def identificador(self) -> Token:
        token = self.ler("id", "identificador")
        if token.valor in PALAVRAS_RESERVADAS:
            raise token.erro(f"{token.valor!r} é uma palavra reservada")
        return token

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

    def programa(self) -> Programa:
        self.exigir("processo")
        id_processo = self.identificador()
        nome = self.texto()
        self.exigir("{")
        programa = Programa(id_processo, nome, [], [], [], None)
        while not self.aceitar("}"):
            token = self.atual
            if token.valor in TIPOS_BPMN:
                tipo = self.avancar().valor
                programa.elementos.append(Elemento(tipo, self.identificador(), self.texto()))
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
                raise token.erro("esperado elemento, fluxo, parâmetro, layout ou '}'")
        if self.atual.tipo != "eof":
            raise self.atual.erro("esperado fim do arquivo")
        return programa

    def fluxos(self) -> list[Fluxo]:
        origem = self.identificador()
        self.exigir("->")
        fluxos = []
        while True:
            destino = self.identificador()
            rotulo = ""
            if self.aceitar("["):
                rotulo = self.texto()
                self.exigir("]")
            fluxos.append(Fluxo(origem, destino, rotulo))
            if not self.aceitar("->"):
                return fluxos
            origem = destino


def ler_inteiro(token: Token) -> int:
    try:
        return int(token.valor)
    except ValueError as exc:
        raise token.erro("inteiro grande demais") from exc


def validar(programa: Programa, argumentos: dict[str, int]) -> int:
    elementos = {}
    for elemento in programa.elementos:
        id_elemento = elemento.id.valor
        if id_elemento in elementos:
            raise elemento.id.erro(f"elemento {id_elemento!r} já declarado")
        elementos[id_elemento] = elemento.tipo
    if not elementos:
        raise programa.id.erro("o processo precisa de pelo menos um elemento")

    for fluxo in programa.fluxos:
        for referencia in (fluxo.origem, fluxo.destino):
            if referencia.valor not in elementos:
                raise referencia.erro(f"elemento {referencia.valor!r} não declarado")
        if elementos[fluxo.origem.valor] == "fim":
            raise fluxo.origem.erro("evento de fim não pode ter fluxo de saída")
        if elementos[fluxo.destino.valor] == "inicio":
            raise fluxo.destino.erro("evento de início não pode receber fluxo")

    parametros = {}
    for nome, valor in programa.parametros:
        if nome.valor in parametros:
            raise nome.erro(f"parâmetro {nome.valor!r} já declarado")
        parametros[nome.valor] = valor
    for nome, valor in argumentos.items():
        if nome not in parametros:
            raise ErroDSL(f"parâmetro {nome!r} não declarado")
        parametros[nome] = valor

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
