"""Aplicação web leve para demonstrar o pipeline real da DSL."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
import base64
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..compilador import compilar
from ..importador import importar
from ..linguagem import (
    ErroDSL,
    ErrosDSL,
    Parser,
    Token,
    tokens,
    validar,
)

RAIZ = Path(__file__).resolve().parents[2]
EXEMPLOS = RAIZ / "exemplos"
LIMITE_ARQUIVO = 5 * 1024 * 1024

app = FastAPI(title="Processo DSL", description="Compilador acadêmico de processos de negócio")


class FonteRequest(BaseModel):
    fonte: str = Field(max_length=LIMITE_ARQUIVO)
    parametros: dict[str, int] = Field(default_factory=dict)


def _erro_textos(exc: Exception) -> list[str]:
    if isinstance(exc, ErrosDSL):
        return [str(erro) for erro in exc.erros]
    return [str(exc)]


def _jsonavel(valor: Any):
    if isinstance(valor, Token):
        return {
            "tipo": valor.terminal or valor.tipo,
            "valor": valor.valor,
            "linha": valor.linha,
            "coluna": valor.coluna,
        }
    if is_dataclass(valor):
        return {campo.name: _jsonavel(getattr(valor, campo.name)) for campo in fields(valor)}
    if isinstance(valor, (list, tuple)):
        return [_jsonavel(item) for item in valor]
    if isinstance(valor, dict):
        return {str(chave): _jsonavel(item) for chave, item in valor.items()}
    return valor


def _tokens_json(fonte: str):
    return [_jsonavel(token) for token in tokens(fonte)]


def _avisos_json(avisos):
    return [
        {
            "mensagem": str(aviso),
            "linha": aviso.token.linha,
            "coluna": aviso.token.coluna,
        }
        for aviso in avisos
    ]


def _preview(diagramas):
    """Gera dados SVG simples a partir da AST validada, sem inventar etapas."""
    nodes = []
    edges = []
    por_id = {}
    for diagrama in diagramas:
        for processo in diagrama.processos:
            for indice, elemento in enumerate(processo.elementos):
                node_id = f"{processo.id.valor}:{elemento.id.valor}"
                node = {
                    "id": node_id,
                    "processo": processo.nome,
                    "elemento": elemento.id.valor,
                    "nome": elemento.nome,
                    "tipo": elemento.tipo,
                    "x": 70 + (indice % 4) * 220,
                    "y": 70 + (indice // 4) * 100,
                    "largura": 170 if elemento.tipo not in {"inicio", "fim"} else 70,
                    "altura": 48 if elemento.tipo not in {"inicio", "fim"} else 70,
                }
                nodes.append(node)
                por_id[node_id] = node
            for fluxo in processo.fluxos:
                origem = por_id.get(f"{processo.id.valor}:{fluxo.origem.valor}")
                destino = por_id.get(f"{processo.id.valor}:{fluxo.destino.valor}")
                if origem and destino:
                    edges.append({
                        "origem": origem["id"], "destino": destino["id"],
                        "rotulo": fluxo.rotulo, "condicao": fluxo.condicao,
                    })
    largura = max([node["x"] + node["largura"] + 40 for node in nodes] or [640])
    altura = max([node["y"] + node["altura"] + 40 for node in nodes] or [260])
    return {"nodes": nodes, "edges": edges, "width": largura, "height": altura}


def analisar_fonte(fonte: str, parametros: dict[str, int] | None = None) -> dict[str, Any]:
    parametros = parametros or {}
    resultado: dict[str, Any] = {
        "tokens": [], "arvore_sintatica": None, "ast": None,
        "semantica": {"status": "não executada", "avisos": [], "simbolos": {}},
        "preview": None, "diagnosticos": [],
    }
    try:
        resultado["tokens"] = _tokens_json(fonte)
    except Exception as exc:
        resultado["diagnosticos"].extend({"tipo": "léxico", "mensagem": msg} for msg in _erro_textos(exc))
        resultado["semantica"]["status"] = "bloqueada"
        return resultado
    try:
        parser = Parser(fonte)
        diagramas = parser.arquivo()
        resultado["arvore_sintatica"] = parser.arvore.pretty() if parser.arvore else None
        resultado["ast"] = _jsonavel(diagramas)
    except Exception as exc:
        resultado["diagnosticos"].extend({"tipo": "sintático", "mensagem": msg} for msg in _erro_textos(exc))
        resultado["semantica"]["status"] = "bloqueada"
        return resultado
    try:
        validacao = validar(diagramas, parametros)
        resultado["semantica"] = {
            "status": "válida", "avisos": _avisos_json(validacao.avisos),
            "simbolos": {
                processo.id.valor: [elemento.id.valor for elemento in processo.elementos]
                for diagrama in diagramas for processo in diagrama.processos
            },
        }
        resultado["preview"] = _preview(diagramas)
    except Exception as exc:
        resultado["diagnosticos"].extend({"tipo": "semântico", "mensagem": msg} for msg in _erro_textos(exc))
        resultado["semantica"]["status"] = "inválida"
    return resultado


def _validar_parametros(parametros: dict[str, int]) -> dict[str, int]:
    for nome, valor in parametros.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", nome) or not isinstance(valor, int):
            raise HTTPException(status_code=422, detail=f"parâmetro inválido: {nome}")
    return parametros


@app.get("/")
def inicio():
    return FileResponse(Path(__file__).with_name("templates") / "index.html")


@app.get("/static/{caminho:path}")
def estatico(caminho: str):
    base = Path(__file__).with_name("static").resolve()
    arquivo = (base / caminho).resolve()
    if base not in arquivo.parents or not arquivo.is_file():
        raise HTTPException(status_code=404, detail="recurso não encontrado")
    return FileResponse(arquivo)


@app.get("/api/exemplos")
def listar_exemplos():
    return {"exemplos": sorted(arquivo.name for arquivo in EXEMPLOS.glob("*.proc"))}


@app.get("/api/exemplos/{nome}")
def carregar_exemplo(nome: str):
    if Path(nome).name != nome or Path(nome).suffix != ".proc":
        raise HTTPException(status_code=400, detail="exemplo inválido")
    arquivo = (EXEMPLOS / nome).resolve()
    if EXEMPLOS.resolve() not in arquivo.parents or not arquivo.is_file():
        raise HTTPException(status_code=404, detail="exemplo não encontrado")
    return {"nome": nome, "fonte": arquivo.read_text(encoding="utf-8")}


@app.post("/api/analisar")
def analisar(request: FonteRequest):
    return analisar_fonte(request.fonte, _validar_parametros(request.parametros))


@app.post("/api/compilar")
def compilar_endpoint(request: FonteRequest):
    parametros = _validar_parametros(request.parametros)
    analise = analisar_fonte(request.fonte, parametros)
    if analise["semantica"]["status"] != "válida":
        return {"analise": analise, "saida": None}
    with TemporaryDirectory(prefix="processo-dsl-") as temporario:
        destino = Path(temporario) / "processo.bpm"
        avisos = compilar(request.fonte, destino, parametros)
        dados = base64.b64encode(destino.read_bytes()).decode("ascii")
    analise["saida"] = {"nome": "processo.bpm", "mime": "application/octet-stream", "conteudo": dados}
    analise["avisos_compilacao"] = [str(aviso) for aviso in avisos]
    return {"analise": analise, "saida": analise["saida"]}


async def _ler_upload(upload: UploadFile, destino: Path) -> None:
    nome = Path(upload.filename or "").name
    if not nome or Path(nome).suffix.lower() != ".bpmn":
        raise HTTPException(status_code=400, detail="envie arquivos .bpmn")
    dados = await upload.read(LIMITE_ARQUIVO + 1)
    if len(dados) > LIMITE_ARQUIVO:
        raise HTTPException(status_code=413, detail="arquivo maior que 5 MiB")
    destino.joinpath(nome).write_bytes(dados)


@app.post("/api/importar")
async def importar_endpoint(files: list[UploadFile] = File(...)):
    if not files or len(files) > 10:
        raise HTTPException(status_code=400, detail="envie entre um e dez arquivos BPMN")
    with TemporaryDirectory(prefix="processo-dsl-import-") as temporario:
        pasta = Path(temporario)
        principal = None
        for upload in files:
            caminho = pasta / Path(upload.filename or "").name
            if caminho.exists():
                raise HTTPException(status_code=400, detail="nomes de arquivos repetidos não são aceitos")
            await _ler_upload(upload, pasta)
            principal = principal or caminho
        avisos: list[str] = []
        try:
            fonte = importar(principal, avisos=avisos)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=_erro_textos(exc)) from exc
    resultado = analisar_fonte(fonte)
    resultado["avisos_importacao"] = avisos
    resultado["fonte"] = fonte
    return resultado
