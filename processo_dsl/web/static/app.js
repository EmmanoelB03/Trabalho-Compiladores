const $ = (id) => document.getElementById(id);
const fonte = $('fonte');
let ultimoPreview = null;
let escalaPreview = 1;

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

function aplicarZoom() {
  const svg = $('processo-svg');
  $('zoomValor').textContent = `${Math.round(escalaPreview * 100)}%`;
  if (svg) {
    svg.style.width = `${ultimoPreview.width * escalaPreview}px`;
    svg.style.height = `${ultimoPreview.height * escalaPreview}px`;
  }
}

function renderPreview(preview) {
  const area = $('preview');
  ultimoPreview = preview;
  if (!preview) {
    area.innerHTML = '<div class="empty-state"><span class="empty-mark" aria-hidden="true">◇</span><p>Nenhum processo analisado</p><span>Execute a análise para visualizar o grafo.</span></div>';
    return;
  }
  const porId = Object.fromEntries(preview.nodes.map((no) => [no.id, no]));
  const linhas = preview.edges.map((aresta) => {
    const origem = porId[aresta.origem], destino = porId[aresta.destino];
    if (!origem || !destino) return '';
    const x1 = origem.x + origem.largura, y1 = origem.y + origem.altura / 2;
    const x2 = destino.x, y2 = destino.y + destino.altura / 2;
    const rotulo = aresta.rotulo || aresta.condicao || '';
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#71808c" marker-end="url(#seta)"/><text x="${(x1+x2)/2}" y="${(y1+y2)/2-5}" class="edge-label">${escapeHtml(rotulo)}</text>`;
  }).join('');
  const nos = preview.nodes.map((no) => {
    const gateway = ['exclusivo', 'paralelo'].includes(no.tipo);
    const evento = ['inicio', 'fim'].includes(no.tipo);
    const forma = gateway
      ? `<polygon points="${no.x+no.largura/2},${no.y} ${no.x+no.largura},${no.y+no.altura/2} ${no.x+no.largura/2},${no.y+no.altura} ${no.x},${no.y+no.altura/2}" class="gateway"/>`
      : evento
        ? `<ellipse cx="${no.x+no.largura/2}" cy="${no.y+no.altura/2}" rx="${no.largura/2}" ry="${no.altura/2}" class="event"/>`
        : `<rect x="${no.x}" y="${no.y}" width="${no.largura}" height="${no.altura}" rx="3" class="activity"/>`;
    return `<g><title>${escapeHtml(no.processo)} — ${escapeHtml(no.nome)}</title>${forma}<text x="${no.x+no.largura/2}" y="${no.y+no.altura/2+4}" text-anchor="middle" class="node-label">${escapeHtml(no.nome)}</text></g>`;
  }).join('');
  area.innerHTML = `<svg id="processo-svg" viewBox="0 0 ${preview.width} ${preview.height}" width="${preview.width}" height="${preview.height}" role="img" aria-label="Prévia do processo"><defs><marker id="seta" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#71808c"/></marker></defs><style>.activity{fill:#edf3f6;stroke:#315c78}.event{fill:#eef6f0;stroke:#357a50}.gateway{fill:#f8f1e4;stroke:#a87825}.node-label{font:12px system-ui;fill:#262626}.edge-label{font:11px system-ui;fill:#737373}</style>${linhas}${nos}</svg>`;
  aplicarZoom();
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
$('zoomMenos').onclick = () => { escalaPreview = Math.max(.6, escalaPreview - .1); aplicarZoom(); };
$('zoomMais').onclick = () => { escalaPreview = Math.min(1.6, escalaPreview + .1); aplicarZoom(); };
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
