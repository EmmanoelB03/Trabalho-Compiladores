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
arquivo    = ( processo | diagrama ) { processo | diagrama } ;
diagrama   = "diagrama" id texto "{" processo { processo } "}" ;
processo   = "processo" id texto "{" { item } "}" ;
item       = elemento | raia | dado | referencia | associacao | fluxo | parametro | layout ;
elemento   = ( tipo id texto | "chamada" id texto "chama" id ) [ "em" id ] ;
tipo       = "inicio" | "tarefa" | "atividade" | "exclusivo" | "fim"
           | "manual" | "envio" | "recepcao" | "enlace_envio" | "enlace_recepcao"
           | "mensagem_recepcao" ;
raia       = "raia" id texto ;
dado       = "dado" id texto ;
referencia = "referencia" id texto "de" id ;
associacao = "associar" id "->" id ;
fluxo      = id trecho { trecho } ;
trecho     = "->" id [ "[" ( texto [ condicao ] | condicao ) "]" ] ;
condicao   = "condicao" texto ;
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

Um `processo` no nível superior gera um diagrama próprio. O bloco
`diagrama` agrupa processos que aparecem como pools no mesmo diagrama.
Os identificadores dos processos são únicos no arquivo. Uma `chamada` aponta
para um desses identificadores, inclusive quando o alvo está em outro
diagrama. A cláusula `em` associa o elemento a uma raia do próprio processo.
A anotação `["Sim" condicao ""]` mantém o rótulo e a condição vazia
presente no BPMN. O compilador grava condições textuais na saída.

Use `dado` para declarar um objeto de dados e `referencia` para indicar
uma ocorrência visual desse objeto. Uma associação pode apontar diretamente
para o objeto ou para uma referência específica. Se o objeto tiver referências,
seu identificador aponta para a primeira ocorrência na saída Bizagi.

~~~text
tarefa enviar "Enviar solicitação"
dado solicitacao "Solicitação"
referencia formulario "Formulário do SEI" de solicitacao
associar enviar -> formulario
mensagem_recepcao resposta "Aguardar resposta"
~~~

Uma associação de uma atividade para um dado registra uma saída. No sentido
inverso, registra uma entrada.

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

O importador aceita colaborações com participantes associados a processos,
raias simples, tarefas genéricas, de usuário, manuais, de envio e de recepção,
gateways exclusivos, eventos simples de início e fim, eventos de ligação,
recepção intermediária de mensagem sem `messageRef`, objetos de dados
simples com referências e associações sem direção explícita, e fluxos de
sequência com rótulos e condições textuais. Para atividades de
chamada, procura o processo no próprio BPMN ou em um arquivo `.bpmn` na
mesma pasta, pelo identificador ou pelo nome da chamada. Os processos
importados ficam no `.proc`, que pode ser compilado sozinho.

O layout é recalculado. Quando um BPMN não indica a raia de uma atividade
com `flowNodeRef`, o importador usa as posições verticais do BPMN DI para
inferir a raia. Fluxos de mensagem, raias aninhadas com conteúdo,
subprocessos embutidos e fluxos padrão ainda estão fora do subconjunto.

## Validação da saída

O exemplo foi verificado pelos XMLs internos do pacote `.bpm`. A saída
contém seis atividades e seis transições, com os rótulos **Sim** e **Não**
nas saídas do gateway. Também foi verificado que o parâmetro de espaçamento
altera as coordenadas geradas. O BPMN **Substituição de componentes e reparo**
também foi testado com **Acionar garantia**. O pacote contém dois diagramas,
36 atividades e 32 transições. O BPMN **Inclusão de novo tipo de documento no
SEI** gera um diagrama com 29 atividades, 25 transições, cinco objetos de
dados, cinco associações e uma recepção de mensagem. A abertura no Bizagi
Modeler ainda precisa ser verificada.
