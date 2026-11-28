# Compilador BPMN → DSL → Bizagi

Projeto da disciplina de Compiladores. O leitor traduz um diagrama BPMN 2.0
para uma DSL textual de processos. O compilador lê essa DSL, valida o grafo
e gera um projeto `.bpm` com o gerador Bizagi reutilizado do projeto
bpmnToBpm. A linguagem intermediária reduz a quantidade de linhas usadas
para descrever fluxos e pode ser editada e compilada separadamente.

~~~text
.bpmn → leitor BPMN → .proc → lexer e parser → análise semântica → gerador Bizagi → .bpm
~~~

## Como executar

Rode os comandos na raiz do projeto com Python 3.10 ou posterior. O
compilador usa a biblioteca padrão e não requer instalação de dependências.

Importe o BPMN, abra o arquivo intermediário em um editor e compile.

~~~bash
python3 -m processo_dsl importar exemplos/solicitacao.bpmn solicitacao.proc
python3 -m processo_dsl compilar solicitacao.proc solicitacao.bpm --param distancia=260
~~~

Para fazer as duas etapas em uma chamada e salvar também a DSL, use
`converter` com `--intermediario`.

~~~bash
python3 -m processo_dsl converter exemplos/solicitacao.bpmn solicitacao.bpm \
    --intermediario solicitacao.proc --param distancia=260
~~~

## Regras da DSL

O exemplo completo está em [solicitacao.proc](exemplos/solicitacao.proc).
Cada seta indica um fluxo de sequência. Um rótulo entre colchetes pertence à
seta imediatamente anterior. O exemplo reúne seis conexões em três linhas.

~~~text
recebido -> analisar -> decidir
decidir -> aprovar ["Sim"] -> encerrado
decidir -> devolver ["Não"] -> encerrado
~~~

~~~ebnf
programa   = "processo" id texto "{" { item } "}" ;
item       = elemento | fluxo | parametro | layout ;
elemento   = tipo id texto ;
tipo       = "inicio" | "tarefa" | "atividade" | "exclusivo" | "fim" ;
fluxo      = id trecho { trecho } ;
trecho     = "->" id [ "[" texto "]" ] ;
parametro  = "parametro" id ":" "inteiro" "=" numero ;
layout     = "layout" "espacamento" "=" ( numero | id ) ;
~~~

Identificadores usam letras ASCII, dígitos e sublinhados, com letra ou
sublinhado na primeira posição. Textos usam aspas duplas e escapes JSON.
O comentário começa com `#` e acaba no fim da linha.

O parser expande as cadeias em transições individuais. A análise semântica
verifica declarações duplicadas, referências a elementos e parâmetros,
conexões de entrada em eventos de início ou de saída em eventos de fim,
e espaçamento positivo. Erros na fonte da DSL indicam a linha e a coluna.
Por exemplo, `decidir -> arquivar` passa pelo parser, mas a análise
semântica rejeita o programa se `arquivar` não tiver sido declarado.

O espaçamento horizontal padrão é 180. O programa pode definir um valor
literal ou ler um parâmetro inteiro. Use `--param` para sobrescrever o valor
de um parâmetro declarado na DSL. Por exemplo, compile o mesmo `.proc`
com `distancia=180` e `distancia=260` para comparar o posicionamento dos
elementos nos dois arquivos `.bpm`. As conexões permanecem as mesmas.

## Estrutura do projeto

| Arquivo | Responsabilidade |
| --- | --- |
| [importador.py](processo_dsl/importador.py) | Lê o XML do BPMN e escreve a DSL, agrupando sequências de conexões em cadeias. |
| [linguagem.py](processo_dsl/linguagem.py) | Tokeniza a fonte, interpreta a gramática e valida elementos, fluxos e parâmetros. |
| [compilador.py](processo_dsl/compilador.py) | Transforma o programa validado no modelo interno usado pelo gerador. |
| [bizagi/](processo_dsl/bizagi/) | Contém o modelo de dados, o cálculo de layout e a geração do pacote `.bpm`. |
| [exemplos/](exemplos/) | Contém o BPMN de demonstração e o arquivo intermediário correspondente. |

## Subconjunto BPMN

O importador aceita um processo com eventos simples de início e fim, tarefas
genéricas, tarefas de usuário, gateways exclusivos e fluxos de sequência com
rótulos. Ele informa quando encontra estruturas fora do subconjunto, como
raias, subprocessos, colaborações, condições de fluxo e fluxos padrão.
O layout é calculado pelo gerador. As coordenadas do BPMN DI são ignoradas.

## Validação da saída

O exemplo foi verificado pelos XMLs internos do pacote `.bpm`. A saída
contém seis atividades e seis transições, com os rótulos **Sim** e **Não**
nas saídas do gateway. Também foi verificado que o parâmetro de espaçamento
altera as coordenadas geradas. A abertura no Bizagi Modeler ainda precisa
ser verificada.
