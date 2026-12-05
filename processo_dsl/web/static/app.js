const $ = (id) => document.getElementById(id);
const fonte = $('fonte');
let ultimoPreview = null;
let escalaPreview = 1;
let zoomAutomatico = true;

function escapeHtml(valor) {
  return String(valor ?? '').replace(/[&<>"']/g, (caractere) => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[caractere]));
}

function atualizarLinhas() {
  const quantidade = Math.max(1, fonte.value.split('\n').length);
  $('linhas').textContent = Array.from({length: quantidade}, (_, indice) => indice + 1).join('\n');
}

function atualizarPosicao() {
  const antes = fonte.value.slice(0, fonte.selectionStart);
  const linhas = antes.split('\n');
  $('posicao').textContent = `Ln ${linhas.length}, Col ${linhas[linhas.length - 1].length + 1}`;
}

function mostrarStatus(texto, tipo = '') {
  $('status').textContent = texto;
  $('status').className = tipo;
  $('contagem').textContent = tipo === 'error' ? 'Verifique os diagnósticos' : tipo === 'ok' ? 'Compilação concluída' : 'Pronto';
  $('status').previousElementSibling.classList.toggle('error', tipo === 'error');
}

function escapeDownload(nome, conteudo, mime) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([conteudo], {type: mime}));
  link.download = nome;
  link.click();
  URL.revokeObjectURL(link.href);
}

function baixarBase64(base64, nome, mime) {
  const binario = atob(base64);
  const bytes = Uint8Array.from(binario, (caractere) => caractere.charCodeAt(0));
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([bytes], {type: mime}));
  link.download = nome;
  link.click();
  URL.revokeObjectURL(link.href);
}

async function jsonFetch(url, opcoes = {}) {
  const resposta = await fetch(url, opcoes);
  const corpo = await resposta.json();
  if (!resposta.ok) throw new Error(Array.isArray(corpo.detail) ? corpo.detail.join('\n') : (corpo.detail || 'Falha na operação'));
  return corpo;
}

function parametros() {
  const resultado = {};
  const texto = $('parametros').value.trim();
  if (!texto) return resultado;
  for (const parte of texto.split(/[;,\n]/)) {
    if (!parte.trim()) continue;
    const [nome, valor] = parte.split('=', 2);
    if (!nome || valor === undefined || !/^-?\d+$/.test(valor.trim())) throw new Error(`Parâmetro inválido: ${parte}`);
    resultado[nome.trim()] = Number(valor.trim());
  }
  return resultado;
}

function renderTokens(lista) {
  if (!lista || !lista.length) {
    $('tokens').innerHTML = '<div class="empty-inline">Nenhum token produzido.</div>';
    return;
  }
  $('tokens').innerHTML = `<table><thead><tr><th>Tipo</th><th>Valor</th><th>Linha</th><th>Coluna</th></tr></thead><tbody>${lista.map((token) => `<tr><td>${escapeHtml(token.tipo)}</td><td><code>${escapeHtml(token.valor)}</code></td><td>${token.linha}</td><td>${token.coluna}</td></tr>`).join('')}</tbody></table>`;
}

function renderDiagnosticos(analise) {
  const diagnosticos = analise.diagnosticos || [];
  const avisos = (analise.semantica && analise.semantica.avisos) || [];
  if (!diagnosticos.length && !avisos.length) {
    $('diagnosticos').innerHTML = '<p class="result-heading ok">Nenhum erro ou aviso encontrado.</p><div class="empty-inline">As etapas executaram sem diagnósticos.</div>';
    return;
  }
  let html = '';
  for (const diagnostico of diagnosticos) html += `<p class="diagnostic error">${escapeHtml(diagnostico.tipo)}: ${escapeHtml(diagnostico.mensagem)}</p>`;
  for (const aviso of avisos) html += `<p class="diagnostic warning">Aviso: ${escapeHtml(aviso.mensagem)}</p>`;
  $('diagnosticos').innerHTML = html;
}

function renderSemantica(analise) {
  const semantica = analise.semantica || {};
  const classe = semantica.status === 'válida' ? 'ok' : semantica.status === 'inválida' ? 'error' : '';
  let html = `<p class="result-heading ${classe}">Status: ${escapeHtml(semantica.status || 'não executada')}</p>`;
  if (semantica.simbolos && Object.keys(semantica.simbolos).length) {
    html += '<p class="muted">Tabela de símbolos</p>';
    html += `<pre class="code-output">${escapeHtml(JSON.stringify(semantica.simbolos, null, 2))}</pre>`;
  }
  $('semantica').innerHTML = html;
}

function escalaAjustada() {
  const area = $('preview');
  return Math.min(1, Math.max(1, area.offsetWidth - 24) / ultimoPreview.width,
    Math.max(1, area.offsetHeight - 24) / ultimoPreview.height);
}

function aplicarZoom() {
  const svg = $('processo-svg');
  if (!svg) return;
  const ajustada = escalaAjustada();
  if (zoomAutomatico) escalaPreview = ajustada;
  svg.style.width = `${ultimoPreview.width * escalaPreview}px`;
  svg.style.height = `${ultimoPreview.height * escalaPreview}px`;
  $('zoomValor').textContent = `${Math.round(escalaPreview * 100)}%`;
  $('zoomMenos').disabled = escalaPreview <= Math.min(.4, ajustada);
  $('zoomMais').disabled = escalaPreview >= 2;
}

function mudarZoom(fator) {
  zoomAutomatico = false;
  const minimo = Math.min(.4, escalaAjustada());
  escalaPreview = Math.min(2, Math.max(minimo, escalaPreview * fator));
  aplicarZoom();
}

function caixaTexto(classe, x, y, largura, altura, texto) {
  return `<foreignObject x="${x}" y="${y}" width="${largura}" height="${altura}"><div class="diagram-label-box"><span class="${classe}">${escapeHtml(texto)}</span></div></foreignObject>`;
}

function desenharNo(no) {
  const {x, y, largura, altura, tipo, nome} = no;
  const cx = x + largura / 2, cy = y + altura / 2;
  const gateway = ['exclusivo', 'paralelo'].includes(tipo);
  const evento = ['inicio', 'fim', 'enlace_envio', 'enlace_recepcao', 'mensagem_recepcao'].includes(tipo);
  const simbolos = {exclusivo: '×', paralelo: '+', enlace_envio: '→', enlace_recepcao: '→', mensagem_recepcao: '✉'};
  let forma;
  if (gateway) {
    forma = `<polygon points="${cx},${y} ${x + largura},${cy} ${cx},${y + altura} ${x},${cy}" class="gateway"/>`;
  } else if (evento) {
    const classe = tipo === 'fim' ? 'event end-event' : 'event';
    forma = `<circle cx="${cx}" cy="${cy}" r="${largura / 2}" class="${classe}"/>`;
  } else {
    forma = `<rect x="${x}" y="${y}" width="${largura}" height="${altura}" rx="6" class="activity"/>`;
  }
  const simbolo = simbolos[tipo] || '';
  const icone = simbolo ? `<text x="${cx}" y="${cy}" class="diagram-symbol" aria-hidden="true">${simbolo}</text>` : '';
  let legenda = '';
  if (nome.trim()) {
    legenda = gateway || evento
      ? caixaTexto('node-label outside-label', cx - 64, y + altura + 5, 128, 45, nome)
      : caixaTexto('node-label', x + 8, y + 4, largura - 16, altura - 8, nome);
  }
  return `<g><title>${escapeHtml(nome || tipo)}</title>${forma}${icone}${legenda}</g>`;
}

function renderPreview(preview) {
  const area = $('preview');
  ultimoPreview = preview?.nodes.length ? preview : null;
  zoomAutomatico = true;
  for (const id of ['zoomMenos', 'zoomMais', 'ajustarPreview', 'expandirPreview']) {
    $(id).disabled = !ultimoPreview;
  }
  if (!ultimoPreview) {
    $('zoomValor').textContent = '—';
    area.innerHTML = preview
      ? '<div class="empty-state"><p>Nenhuma etapa de fluxo no modelo.</p></div>'
      : '<div class="empty-state"><p>Nenhum processo analisado</p><span>Execute a análise para visualizar o grafo.</span></div>';
    return;
  }

  const grupos = preview.groups.map(({nome, y, height}) =>
    `<g><title>${escapeHtml(nome)}</title><rect class="diagram-group" x="1" y="${y + 1}" width="${preview.width - 2}" height="${height - 2}" rx="8"/>${caixaTexto('diagram-group-title', 16, y + 9, preview.width - 32, 22, nome)}</g>`
  ).join('');
  const linhas = preview.edges.map(({pontos, retorno, rotulo, condicao}) => {
    const classe = retorno ? 'diagram-edge return-edge' : 'diagram-edge';
    const rota = pontos.map(([x, y]) => `${x},${y}`).join(' ');
    return `<polyline class="${classe}" points="${rota}" marker-end="url(#seta)"><title>${escapeHtml([rotulo, condicao].filter(Boolean).join(' · '))}</title></polyline>`;
  }).join('');
  const rotulos = preview.edges.map(({rotulo, condicao, rotulo_posicao: posicao}) => {
    if (!posicao) return '';
    const [x, y, largura] = posicao;
    return `<g><title>${escapeHtml([rotulo, condicao].filter(Boolean).join(' · '))}</title>${caixaTexto('edge-label', x, y, largura, 18, rotulo || condicao)}</g>`;
  }).join('');
  const nos = preview.nodes.map(desenharNo).join('');
  area.innerHTML = `<svg id="processo-svg" viewBox="0 0 ${preview.width} ${preview.height}" width="${preview.width}" height="${preview.height}" role="img" aria-label="Diagrama de fluxo do processo">
    <defs><marker id="seta" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,1 L7,4 L0,7 z" fill="#607986"/></marker></defs>
    ${grupos}${linhas}${nos}${rotulos}
  </svg>`;
  aplicarZoom();
  area.scrollTo(0, 0);
}

function renderSaida(saida) {
  if (!saida) {
    $('saida').innerHTML = '<div class="empty-inline">O arquivo compilado aparecerá aqui.</div>';
    return;
  }
  $('saida').innerHTML = `<p class="result-heading ok">Arquivo gerado</p><p class="muted">${escapeHtml(saida.nome)}</p><div class="result-actions"><button id="baixarBpm" type="button">Baixar arquivo</button></div>`;
  $('baixarBpm').onclick = () => baixarBase64(saida.conteudo, saida.nome, saida.mime);
}

function render(analise, saida = null) {
  renderTokens(analise.tokens);
  $('arvore').textContent = analise.arvore_sintatica || 'Etapa não executada.';
  $('ast').textContent = analise.ast ? JSON.stringify(analise.ast, null, 2) : 'Etapa não executada.';
  renderDiagnosticos(analise);
  renderSemantica(analise);
  renderPreview(analise.preview);
  renderSaida(saida);
  const quantidade = (analise.diagnosticos || []).length;
  $('contagem').textContent = quantidade ? `${quantidade} diagnóstico(s)` : 'Nenhum diagnóstico';
}

async function analisar(compilarAgora = false) {
  try {
    mostrarStatus(compilarAgora ? 'Compilando…' : 'Analisando…');
    const corpo = {fonte: fonte.value, parametros: parametros()};
    const dados = await jsonFetch(compilarAgora ? '/api/compilar' : '/api/analisar', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(corpo)});
    const analise = dados.analise || dados;
    render(analise, dados.saida || null);
    mostrarStatus(analise.semantica?.status === 'válida' ? (compilarAgora ? 'Compilado' : 'Análise concluída') : 'Há diagnósticos', analise.semantica?.status === 'válida' ? 'ok' : 'error');
    selecionarAba('diagnosticos');
  } catch (erro) {
    mostrarStatus(erro.message, 'error');
  }
}

function selecionarAba(id) {
  document.querySelectorAll('.tab, .analysis-content').forEach((elemento) => elemento.classList.remove('active'));
  document.querySelectorAll('.tab').forEach((tab) => tab.setAttribute('aria-selected', tab.dataset.tab === id ? 'true' : 'false'));
  const tab = document.querySelector(`[data-tab="${id}"]`);
  if (tab) tab.classList.add('active');
  $(id).classList.add('active');
}

function limparEditor() {
  fonte.value = '';
  $('arquivoAtual').textContent = 'sem arquivo';
  atualizarLinhas(); atualizarPosicao();
  render({tokens: [], arvore_sintatica: null, ast: null, semantica: {status: 'não executada'}, diagnosticos: [], preview: null});
  mostrarStatus('Novo arquivo');
}

async function carregarExemplos() {
  const dados = await jsonFetch('/api/exemplos');
  $('exemplo').innerHTML += dados.exemplos.map((nome) => `<option value="${escapeHtml(nome)}">${escapeHtml(nome)}</option>`).join('');
}

$('novo').onclick = limparEditor;
$('abrir').onclick = () => $('arquivoProc').click();
$('salvar').onclick = () => escapeDownload('processo.proc', fonte.value, 'text/plain;charset=utf-8');
$('arquivoProc').onchange = (evento) => {
  const arquivo = evento.target.files[0];
  if (!arquivo) return;
  const leitor = new FileReader();
  leitor.onload = () => { fonte.value = leitor.result; $('arquivoAtual').textContent = arquivo.name; atualizarLinhas(); atualizarPosicao(); mostrarStatus('DSL aberta'); };
  leitor.onerror = () => mostrarStatus('Não foi possível abrir o arquivo', 'error');
  leitor.readAsText(arquivo);
};
$('carregar').onclick = async () => {
  try {
    const nome = $('exemplo').value;
    if (!nome) return;
    const dados = await jsonFetch(`/api/exemplos/${encodeURIComponent(nome)}`);
    fonte.value = dados.fonte; $('arquivoAtual').textContent = nome; atualizarLinhas(); atualizarPosicao(); mostrarStatus(`${nome} carregado`);
  } catch (erro) { mostrarStatus(erro.message, 'error'); }
};
$('analisar').onclick = () => analisar(false);
$('compilar').onclick = () => analisar(true);
$('bpmn').onchange = async (evento) => {
  if (!evento.target.files.length) return;
  try {
    mostrarStatus('Importando BPMN…');
    const form = new FormData();
    for (const arquivo of evento.target.files) form.append('files', arquivo);
    const dados = await jsonFetch('/api/importar', {method: 'POST', body: form});
    fonte.value = dados.fonte || ''; $('arquivoAtual').textContent = 'BPMN importado'; atualizarLinhas(); atualizarPosicao(); render(dados); mostrarStatus('BPMN importado');
  } catch (erro) { mostrarStatus(erro.message, 'error'); }
};
$('zoomMenos').onclick = () => mudarZoom(1 / 1.25);
$('zoomMais').onclick = () => mudarZoom(1.25);
$('ajustarPreview').onclick = () => {
  zoomAutomatico = true;
  aplicarZoom();
  $('preview').scrollTo(0, 0);
};
new ResizeObserver(aplicarZoom).observe($('preview'));

const dialogoPreview = $('previewDialog');
const painelPreview = $('previewPane');
const botaoExpandir = $('expandirPreview');
const localPreview = document.createComment('Posição da prévia na área de trabalho');
botaoExpandir.onclick = () => {
  if (dialogoPreview.open) {
    dialogoPreview.close();
    return;
  }
  painelPreview.replaceWith(localPreview);
  dialogoPreview.append(painelPreview);
  dialogoPreview.showModal();
  botaoExpandir.textContent = 'Fechar';
  botaoExpandir.focus();
};
dialogoPreview.addEventListener('close', () => {
  localPreview.replaceWith(painelPreview);
  botaoExpandir.textContent = 'Expandir';
  botaoExpandir.focus();
});
document.querySelectorAll('.tab').forEach((tab) => { tab.onclick = () => selecionarAba(tab.dataset.tab); });
fonte.addEventListener('input', atualizarLinhas);
fonte.addEventListener('click', atualizarPosicao);
fonte.addEventListener('keyup', atualizarPosicao);
fonte.addEventListener('scroll', () => { $('linhas').scrollTop = fonte.scrollTop; });
document.addEventListener('keydown', (evento) => {
  if ((evento.ctrlKey || evento.metaKey) && evento.key === 's') { evento.preventDefault(); escapeDownload('processo.proc', fonte.value, 'text/plain;charset=utf-8'); }
});
carregarExemplos().catch(() => {});
atualizarLinhas(); atualizarPosicao();
