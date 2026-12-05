# Processo DSL — compilador de processos de negócio

Projeto acadêmico da disciplina de Compiladores. O projeto implementa a
**Processo DSL**, uma linguagem textual específica para descrever processos de
negócio, validar sua topologia e gerar pacotes `.bpm` pelo backend Bizagi do
projeto. Também é possível importar um subconjunto de BPMN 2.0 para a DSL.

```text
BPMN → importador → DSL (.proc) → Lark → AST → semântica → modelo Bizagi → .bpm
```

## Equipe

| Integrante |
| --- |
| Gabriel Lins Alves do Nascimento |
| João Ricardo Lopes da Silva |
| José Lúcio Oliveira da Silva Júnior |
| Leticia Rodrigues Quirino |
| Emmanoel Barbosa |

## Motivação

Representar um processo diretamente em XML BPMN exige manipular muitos
identificadores, referências e coordenadas. A DSL concentra a descrição do
processo em declarações legíveis e fluxos com setas. Isso facilita escrever,
revisar e validar um processo antes da geração do pacote `.bpm`, sem exigir
edição manual de XML.

## Descrição informal

Uma fonte contém declarações de `processo` e `diagrama`. Um diagrama agrupa
processos e pode declarar mensagens entre pools. Um processo declara elementos
BPMN, como `inicio`, `tarefa`, `atividade`, `exclusivo`, `paralelo`, `manual`,
`envio`, `recepcao`, `enlace_envio`, `enlace_recepcao`, `mensagem_recepcao`,
`chamada` e `fim`, e os
conecta com `->`. A linguagem também suporta raias, objetos de dados,
associações, parâmetros de layout, chamadas entre processos, eventos de
enlace e mensagens entre pools.

Exemplo mínimo:

```text
processo pedido "Pedido" {
    inicio inicio "Receber"
    tarefa analisar "Analisar"
    fim fim "Encerrar"

    inicio -> analisar -> fim
}
```

O arquivo `.proc` é a entrada textual do compilador; o `.bpm` é o pacote
gerado. O importador aceita o subconjunto BPMN documentado em
[Subconjunto BPMN](#limitações).

## Definição formal

A gramática executada pelo compilador está em
[`processo_dsl/gramatica.lark`](processo_dsl/gramatica.lark). Ela define os
terminais `IDENTIFICADOR`, `INTEIRO`, `TEXTO`, `ARROW` e as palavras reservadas
de declarações. Comentários começam com `#`; espaços e quebras de linha são
ignorados pelo lexer do Lark. Textos usam aspas duplas e escapes JSON.

As produções principais são:

```ebnf
arquivo       ::= declaracao*;
declaracao    ::= diagrama | processo;
diagrama      ::= "diagrama" IDENTIFICADOR TEXTO "{" (mensagem | processo)* "}";
processo      ::= "processo" IDENTIFICADOR TEXTO "{" item* "}";
elemento      ::= tipo IDENTIFICADOR TEXTO ["em" IDENTIFICADOR]
                | "chamada" IDENTIFICADOR TEXTO "chama" IDENTIFICADOR;
fluxo         ::= IDENTIFICADOR "->" conexao ("->" conexao)*;
conexao       ::= IDENTIFICADOR ["[" TEXTO ["condicao" TEXTO] "]"];
```

Embora a produção `arquivo` permita uma lista vazia na gramática, a fachada
`Parser` rejeita uma fonte vazia e exige pelo menos um processo ou diagrama.

As regras semânticas são implementadas em `validar`: identificadores e
parâmetros duplicados, referências inexistentes, raias inválidas, fluxos
incompatíveis com eventos, chamadas entre processos, associações, enlaces e
espaçamento são verificados antes da geração do arquivo.

## Arquitetura do compilador

O caminho principal usa `Lark(..., parser="lalr", lexer="contextual")`.
O lexer contextual permite que `paralelo` seja um gateway numa declaração e
um identificador quando aparece no início de um fluxo. O `Transformer`
`_ArvoreParaAST` converte a árvore concreta do Lark nos modelos `Diagrama`,
`Programa`, `Elemento` e demais classes existentes. O parser descendente
legado só é usado para recuperar múltiplos diagnósticos de uma fonte inválida;
nenhum programa válido é compilado por ele.

```mermaid
flowchart LR
    F[Arquivo .proc] --> L[Lexer Lark]
    L --> P[Parser LALR]
    P --> T[Árvore sintática concreta]
    T --> X[Transformer]
    X --> A[AST da DSL]
    A --> S[Análise semântica e tabelas de símbolos]
    S --> M[Modelo intermediário Bizagi]
    M --> G[Layout e serialização XPDL]
    G --> B[Pacote .bpm]
```

Tokens reais, a árvore concreta, a AST e os diagnósticos podem ser vistos no
comando `analisar` ou na interface web. A árvore concreta preserva as regras
da gramática; a AST remove detalhes sintáticos e é a estrutura consumida pelo
backend.

## Execução pelo GitHub Codespaces

O repositório inclui [`.devcontainer/devcontainer.json`](.devcontainer/devcontainer.json),
que instala as dependências e encaminha a porta 8000.

1. Abra o repositório no GitHub e selecione **Code → Codespaces → Create codespace**.
2. Aguarde a criação do ambiente e a instalação de `requirements.txt`.
3. No terminal do Codespace, execute:

   ```bash
   python -m uvicorn processo_dsl.web.app:app --host 0.0.0.0 --port 8000
   ```

4. Abra a porta encaminhada **8000** no navegador.

Não é necessário Bizagi Modeler, banco de dados, Docker manual ou serviço
externo para usar o compilador. A configuração do Codespaces foi preparada,
mas a execução neste ambiente local não constitui validação em um Codespace
real.

## Execução local

Requer Python 3.10 ou posterior.

```bash
python3 -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn processo_dsl.web.app:app --host 127.0.0.1 --port 8000
```

Para usar a CLI:

```bash
python3 -m processo_dsl importar exemplos/solicitacao.bpmn solicitacao.proc
python3 -m processo_dsl compilar solicitacao.proc solicitacao.bpm --param distancia=260
python3 -m processo_dsl converter exemplos/solicitacao.bpmn solicitacao.bpm \
    --intermediario solicitacao.proc --param distancia=260
```

## Guia de utilização

Na interface web, carregue um exemplo ou escreva um programa no editor. O
botão **Importar BPMN** aceita de um a dez arquivos `.bpmn`, mantendo-os em um
diretório temporário isolado para que atividades de chamada possam procurar
arquivos complementares. Depois de editar a DSL:

- **Analisar** executa lexer, parser, transformação e validação semântica.
- **Tokens**, **Árvore sintática**, **AST** e **Análise semântica** mostram os
  resultados reais dessas etapas.
- **Compilar .bpm** usa o gerador Bizagi existente e disponibiliza o download.
- `Ctrl+S` baixa a fonte atual como `processo.proc`.
- A **Prévia do processo** organiza as etapas em colunas seguindo o fluxo e
  ajusta o zoom ao espaço disponível. Use **Expandir** para inspecionar diagramas
  maiores. A aba **Saída** oferece o download após a compilação.

A prévia mostra os nós e fluxos de sequência da AST validada. O arquivo `.bpm`
inclui metadados adicionais, como raias, associações de dados e mensagens entre
pools.

## Exemplos

| Arquivo | Finalidade |
| --- | --- |
| [`compras.proc`](exemplos/compras.proc) | aprovação condicional e ramos paralelos de durações diferentes |
| [`incidentes.proc`](exemplos/incidentes.proc) | triagem por prioridade e retorno ao diagnóstico |
| [`admissao.proc`](exemplos/admissao.proc) | chamada entre dois processos e provisionamento em paralelo |
| [`solicitacao.proc`](exemplos/solicitacao.proc) | decisão condicional e parâmetro de layout |
| [`sequencial.proc`](exemplos/sequencial.proc) | processo sequencial mínimo |
| [`paralelo.proc`](exemplos/paralelo.proc) | gateway paralelo |
| [`dados.proc`](exemplos/dados.proc) | objeto, referência e associação |
| [`invalido-lexico.proc`](exemplos/invalido-lexico.proc) | caractere não reconhecido |
| [`invalido-sintatico.proc`](exemplos/invalido-sintatico.proc) | declaração incompleta |
| [`invalido-semantico.proc`](exemplos/invalido-semantico.proc) | referência não declarada |

Para inspecionar todas as etapas sem gerar `.bpm`:

```bash
python3 -m processo_dsl analisar exemplos/solicitacao.proc
python3 -m processo_dsl analisar exemplos/solicitacao.proc --tokens
python3 -m processo_dsl analisar exemplos/solicitacao.proc --arvore
python3 -m processo_dsl analisar exemplos/solicitacao.proc --ast
```

## Tratamento de erros

Na interface web, erros léxicos, sintáticos e semânticos são diferenciados e
informam linha e coluna. Na CLI, as mensagens de erro são enviadas para
`stderr` e também informam linha e coluna. Por exemplo,
`invalido-lexico.proc` contém `@`; um erro sintático ocorre quando uma
declaração não possui seus campos obrigatórios; e um erro semântico ocorre
quando `i -> ausente` referencia um elemento inexistente.
Avisos, como processo sem evento de início, não bloqueiam a compilação quando
a regra original permite continuar. Se a validação falhar, o gerador não
substitui um `.bpm` válido existente.

## Testes

Com as dependências instaladas:

```bash
python3 -m unittest discover -s tests -v
```

Os testes cobrem o contrato legado, transformação Lark, posições dos tokens,
árvore, AST, análise semântica, importação BPMN, geração do pacote Bizagi,
CLI e funções da interface web.

## Limitações conhecidas

- O importador cobre o subconjunto BPMN documentado no código: processos,
  colaborações, participantes, raias simples, tarefas suportadas, eventos
  básicos, gateways exclusivos/paralelos, mensagens, dados, associações e
  fluxos de sequência com rótulos/condições.
- Subprocessos embutidos, anotações, fluxos padrão, transformações de
  associações e extensões específicas de editores não fazem parte do
  subconjunto; extensões ignoradas geram aviso.
- A recuperação de vários erros mantém a estratégia legada de sincronização,
  portanto alguns erros sintáticos podem limitar a precisão da continuação.
- A prévia SVG é apenas visualização do grafo validado e não verifica a
  abertura no Bizagi Modeler.
- O arquivo `.bpm` é validado estruturalmente pelos testes XML. A abertura
  manual no Bizagi Modeler ainda precisa ser confirmada por um integrante com
  esse aplicativo.
- A configuração de Codespaces está versionada, mas a execução em um
  Codespace real não foi realizada neste ambiente.

## Estrutura do repositório

| Caminho | Responsabilidade |
| --- | --- |
| [`processo_dsl/gramatica.lark`](processo_dsl/gramatica.lark) | gramática formal executada pelo Lark |
| [`processo_dsl/linguagem.py`](processo_dsl/linguagem.py) | lexer, parser Lark, Transformer, AST e semântica |
| [`processo_dsl/importador.py`](processo_dsl/importador.py) | BPMN 2.0 → DSL |
| [`processo_dsl/compilador.py`](processo_dsl/compilador.py) | AST → modelo Bizagi |
| [`processo_dsl/bizagi/`](processo_dsl/bizagi/) | modelos, layout e pacote `.bpm` |
| [`processo_dsl/web/`](processo_dsl/web/) | FastAPI, editor, abas e prévia SVG |
| [`processo_dsl/__main__.py`](processo_dsl/__main__.py) | CLI existente e comando de inspeção |
| [`tests/`](tests/) | testes de unidade e integração |

## Matriz de conformidade

| Requisito | Status | Evidência |
| --- | --- | --- |
| Linguagem de domínio específico | Atendido | DSL de processos e exemplos |
| Lark obrigatório | Atendido | `gramatica.lark`, `Parser`, `Transformer` |
| Tokens e posições | Atendido | `tokens()` e aba Tokens |
| Árvore sintática e AST | Atendido | `Parser.arvore`, `_ArvoreParaAST`, abas correspondentes |
| Análise semântica | Atendido | `validar()` e tabela de símbolos web |
| Geração `.bpm` | Atendido | `compilador.py` e testes XPDL |
| CLI | Atendido | comandos `importar`, `compilar`, `converter`, `analisar` |
| Interface web | Atendido | FastAPI em `processo_dsl/web/` |
| Prévia gráfica | Atendido com limitações | SVG baseado na AST validada |
| Codespaces | Configurado | `.devcontainer/devcontainer.json` |
| Documentação e exemplos | Atendido | este README e `exemplos/` |

## Referências

- [Lark — documentação oficial](https://lark-parser.readthedocs.io/)
- [Python — documentação oficial](https://docs.python.org/3/)
- [FastAPI — documentação oficial](https://fastapi.tiangolo.com/)
- [GitHub Codespaces — documentação](https://docs.github.com/en/codespaces)
- [BPMN 2.0.2 — especificação OMG](https://www.omg.org/spec/BPMN/2.0.2/)
