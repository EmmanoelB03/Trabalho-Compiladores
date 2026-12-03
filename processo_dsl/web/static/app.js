const $ = (id) => document.getElementById(id);
const fonte = $('fonte');
let ultimo = null;

function escapeHtml(valor) {
  return String(valor ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function atualizarLinhas() {
  const quantidade = Math.max(1, fonte.value.split('\n').length);
  $('linhas').textContent = Array.from({length: quantidade}, (_, i) => i + 1).join('\n');
}
fonte.addEventListener('input', atualizarLinhas);
fonte.addEventListener('scroll', () => { $('linhas').scrollTop = fonte.scrollTop; });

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

function mostrarStatus(texto, classe = '') { $('status').textContent = texto; $('status').className = classe; }

function renderTokens(lista) {
  if (!lista || !lista.length) { $('tokens').innerHTML = '<p class="muted">Nenhum token produzido.</p>'; return; }
  $('tokens').innerHTML = `<table><thead><tr><th>Tipo</th><th>Valor</th><th>Linha</th><th>Coluna</th></tr></thead><tbody>${lista.map(t => `<tr><td>${escapeHtml(t.tipo)}</td><td><code>${escapeHtml(t.valor)}</code></td><td>${t.linha}</td><td>${t.coluna}</td></tr>`).join('')}</tbody></table>`;
}

function renderSemantica(analise) {
  const sem = analise.semantica || {};
  let html = `<p class="${sem.status === 'válida' ? 'ok' : sem.status === 'inválida' ? 'error' : 'muted'}"><strong>Status:</strong> ${escapeHtml(sem.status || 'não executada')}</p>`;
  for (const aviso of (sem.avisos || [])) html += `<p class="diagnostic warning">Aviso: ${escapeHtml(aviso.mensagem)}</p>`;
  for (const diagnostico of (analise.diagnosticos || [])) html += `<p class="diagnostic error">${escapeHtml(diagnostico.tipo)}: ${escapeHtml(diagnostico.mensagem)}</p>`;
  if (sem.simbolos && Object.keys(sem.simbolos).length) html += `<h3>Tabela de símbolos</h3><pre class="code-output">${escapeHtml(JSON.stringify(sem.simbolos, null, 2))}</pre>`;
  $('semantica').innerHTML = html;
}

function renderPreview(preview) {
  const area = $('preview');
  if (!preview) { area.innerHTML = ''; return; }
  const byId = Object.fromEntries(preview.nodes.map(n => [n.id, n]));
  const linhas = preview.edges.map(e => {
    const a = byId[e.origem], b = byId[e.destino];
    if (!a || !b) return '';
    const x1 = a.x + a.largura, y1 = a.y + a.altura / 2, x2 = b.x, y2 = b.y + b.altura / 2;
    const label = e.rotulo || e.condicao || '';
    return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#76879a" marker-end="url(#seta)"/><text x="${(x1+x2)/2}" y="${(y1+y2)/2-5}" class="edge-label">${escapeHtml(label)}</text>`;
  }).join('');
  const nos = preview.nodes.map(n => {
    const gateway = ['exclusivo','paralelo'].includes(n.tipo);
    const inicioFim = ['inicio','fim'].includes(n.tipo);
    const shape = gateway ? `<polygon points="${n.x+n.largura/2},${n.y} ${n.x+n.largura},${n.y+n.altura/2} ${n.x+n.largura/2},${n.y+n.altura} ${n.x},${n.y+n.altura/2}" class="gateway"/>` : inicioFim ? `<ellipse cx="${n.x+n.largura/2}" cy="${n.y+n.altura/2}" rx="${n.largura/2}" ry="${n.altura/2}" class="event"/>` : `<rect x="${n.x}" y="${n.y}" width="${n.largura}" height="${n.altura}" rx="3" class="activity"/>`;
    return `<g><title>${escapeHtml(n.processo)} — ${escapeHtml(n.nome)}</title>${shape}<text x="${n.x+n.largura/2}" y="${n.y+n.altura/2+4}" text-anchor="middle" class="node-label">${escapeHtml(n.nome)}</text></g>`;
  }).join('');
  area.innerHTML = `<p class="muted">Prévia gráfica derivada da AST validada.</p><svg viewBox="0 0 ${preview.width} ${preview.height}" width="${preview.width}" height="${preview.height}" role="img" aria-label="Prévia do processo"><defs><marker id="seta" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#76879a"/></marker></defs><style>.activity{fill:#e8f0f7;stroke:#245c8d}.event{fill:#eef7f1;stroke:#26724d}.gateway{fill:#fff4dc;stroke:#8b641c}.node-label{font:12px system-ui;fill:#243447}.edge-label{font:11px system-ui;fill:#687789}</style>${linhas}${nos}</svg>`;
}

function render(analise) {
  ultimo = analise;
  renderTokens(analise.tokens);
  $('arvore').textContent = analise.arvore_sintatica || 'Etapa não executada.';
  $('ast').textContent = analise.ast ? JSON.stringify(analise.ast, null, 2) : 'Etapa não executada.';
  renderSemantica(analise); renderPreview(analise.preview);
}

async function analisar(compilarAgora = false) {
  try {
    mostrarStatus(compilarAgora ? 'Compilando…' : 'Analisando…');
    const corpo = {fonte: fonte.value, parametros: parametros()};
    const dados = await jsonFetch(compilarAgora ? '/api/compilar' : '/api/analisar', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(corpo)});
    render(dados.analise || dados);
    if (dados.saida) {
      $('saida').insertAdjacentHTML('afterbegin', `<p class="ok">Arquivo BPM gerado pelo backend Bizagi.</p><button id="baixar-bpm">Baixar processo.bpm</button>`);
      $('baixar-bpm').onclick = () => baixarBase64(dados.saida.conteudo, dados.saida.nome, dados.saida.mime);
    }
    mostrarStatus((dados.analise || dados).semantica?.status === 'válida' ? 'Análise concluída' : 'Há diagnósticos');
    document.querySelector('[data-tab="semantica"]').click();
  } catch (erro) { mostrarStatus(erro.message, 'error'); }
}

function baixarTexto(nome, texto, mime) { const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([texto], {type:mime})); link.download = nome; link.click(); URL.revokeObjectURL(link.href); }
function baixarBase64(base64, nome, mime) { const bin = atob(base64); const bytes = Uint8Array.from(bin, c => c.charCodeAt(0)); const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([bytes], {type:mime})); link.download = nome; link.click(); URL.revokeObjectURL(link.href); }

async function carregarExemplos() { const dados = await jsonFetch('/api/exemplos'); $('exemplo').innerHTML += dados.exemplos.map(n => `<option value="${escapeHtml(n)}">${escapeHtml(n)}</option>`).join(''); }
$('carregar').onclick = async () => { try { const nome = $('exemplo').value; if (!nome) return; const dados = await jsonFetch(`/api/exemplos/${encodeURIComponent(nome)}`); fonte.value = dados.fonte; atualizarLinhas(); mostrarStatus(`${nome} carregado`); } catch (erro) { mostrarStatus(erro.message, 'error'); } };
$('analisar').onclick = () => analisar(false); $('compilar').onclick = () => analisar(true);
$('limpar').onclick = () => { fonte.value = ''; atualizarLinhas(); render({tokens:[], arvore_sintatica:null, ast:null, semantica:{status:'não executada'}, diagnosticos:[], preview:null}); mostrarStatus('Editor limpo'); };
$('bpmn').onchange = async (evento) => { if (!evento.target.files.length) return; try { mostrarStatus('Importando BPMN…'); const form = new FormData(); for (const arquivo of evento.target.files) form.append('files', arquivo); const dados = await jsonFetch('/api/importar', {method:'POST', body:form}); fonte.value = dados.fonte || ''; atualizarLinhas(); render(dados); mostrarStatus('BPMN importado para DSL'); } catch (erro) { mostrarStatus(erro.message, 'error'); } };
document.querySelectorAll('.tab').forEach(tab => tab.onclick = () => { document.querySelectorAll('.tab, .tab-content').forEach(el => el.classList.remove('active')); tab.classList.add('active'); $(tab.dataset.tab).classList.add('active'); });
document.addEventListener('keydown', e => { if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); baixarTexto('processo.proc', fonte.value, 'text/plain;charset=utf-8'); } });
carregarExemplos().catch(() => {}); atualizarLinhas();
