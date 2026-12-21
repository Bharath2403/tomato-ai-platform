let spendChart = null;

function switchTab(tab) {
  ['obs', 'teams', 'prompts'].forEach((t) => {
    document.getElementById(`view-${t}`).classList.toggle('hidden', t !== tab);
    document.getElementById(`tab-${t}`).classList.toggle('tab-active', t === tab);
  });
  if (tab === 'teams') loadTeams();
  if (tab === 'prompts') loadPromptsAndEvals();
}

function renderTraceRow(t) {
  const flags = [
    t.cache_hit ? '<span class="px-1.5 py-0.5 rounded bg-sky-900/60 text-sky-300">CACHE</span>' : '',
    t.fallback_used ? '<span class="px-1.5 py-0.5 rounded bg-amber-900/60 text-amber-300">FALLBACK</span>' : '',
    t.pii_redacted ? '<span class="px-1.5 py-0.5 rounded bg-purple-900/60 text-purple-300">PII</span>' : '',
    t.ab_variant ? `<span class="px-1.5 py-0.5 rounded bg-indigo-900/60 text-indigo-300">A/B:${t.ab_variant}</span>` : '',
  ].filter(Boolean).join(' ');

  const statusColor = t.status === 'success' ? 'text-emerald-400' : 'text-red-400';
  return `
    <tr>
      <td class="py-2 pr-3 font-medium text-slate-200">${t.provider || '-'} / <span class="text-slate-400">${t.model || '-'}</span></td>
      <td class="py-2 pr-3 text-slate-300">${t.tokens_in || 0} → ${t.tokens_out || 0}</td>
      <td class="py-2 pr-3 text-amber-300">₹${Number(t.cost_inr || 0).toFixed(4)}</td>
      <td class="py-2 pr-3 text-slate-300">${t.latency_ms || 0} ms</td>
      <td class="py-2 pr-3 space-x-1">${flags || '<span class="text-slate-600">-</span>'}</td>
      <td class="py-2 font-medium ${statusColor}">${t.status}</td>
    </tr>`;
}

async function loadMetrics() {
  const res = await fetch('/api/dashboard/metrics');
  if (!res.ok) return;
  const data = await res.json();
  const s = data.summary;

  document.getElementById('kpi-requests').textContent = s.total_requests;
  document.getElementById('kpi-latency').textContent = `${s.p50_latency_ms} / ${s.p95_latency_ms} ms`;
  document.getElementById('kpi-error').textContent = `${s.error_rate_pct}%`;
  document.getElementById('kpi-cache').textContent = `${s.cache_hit_rate_pct}%`;
  document.getElementById('kpi-spend').textContent = `₹${Number(s.total_spend_inr).toFixed(4)}`;

  const healthEl = document.getElementById('provider-health');
  healthEl.innerHTML = Object.entries(data.provider_health || {}).map(([prov, state]) => {
    const cls = state === 'closed' ? 'bg-emerald-950 text-emerald-300 border-emerald-700'
      : state === 'half_open' ? 'bg-amber-950 text-amber-300 border-amber-700'
      : 'bg-red-950 text-red-300 border-red-700';
    return `<span class="px-2.5 py-1 rounded-full border ${cls}">${prov}: ${state}</span>`;
  }).join('');

  document.getElementById('trace-rows').innerHTML = (data.recent_traces || []).map(renderTraceRow).join('');

  const labels = (data.spend_by_team || []).map((t) => t.team_name);
  const values = (data.spend_by_team || []).map((t) => t.spent_inr);
  const ctx = document.getElementById('spendChart').getContext('2d');
  if (spendChart) spendChart.destroy();
  spendChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [{ label: 'Spend (₹)', data: values, backgroundColor: '#ef4444', borderRadius: 6 }],
    },
    options: {
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: '#94a3b8' }, grid: { display: false } },
        y: { ticks: { color: '#94a3b8' }, grid: { color: '#1e293b' } },
      },
    },
  });
}

async function loadTeams() {
  const res = await fetch('/api/control/teams');
  if (!res.ok) return;
  const data = await res.json();
  document.getElementById('team-rows').innerHTML = (data.teams || []).map((t) => {
    const pct = t.budget_inr > 0 ? Math.min(100, (t.spent_inr / t.budget_inr) * 100).toFixed(1) : 0;
    return `
      <tr>
        <td class="py-2.5 font-medium text-white">${t.name}</td>
        <td class="py-2.5 text-slate-300">${t.routing_policy}</td>
        <td class="py-2.5">
          <div>₹${t.spent_inr.toFixed(4)} / ₹${t.budget_inr.toFixed(2)} (${pct}%)</div>
          <div class="w-32 h-1.5 bg-slate-800 rounded mt-1"><div class="h-1.5 bg-red-500 rounded" style="width:${pct}%"></div></div>
        </td>
        <td class="py-2.5 text-slate-300">${t.rpm_limit}</td>
        <td class="py-2.5 text-slate-400">${(t.blocked_topics || []).join(', ') || '-'}</td>
      </tr>`;
  }).join('');
}

async function loadPromptsAndEvals() {
  const [pRes, eRes] = await Promise.all([
    fetch('/api/control/prompts'),
    fetch('/api/control/prompts/evals'),
  ]);
  if (pRes.ok) {
    const pData = await pRes.json();
    document.getElementById('prompt-list').innerHTML = (pData.prompts || []).map((p) => `
      <div class="p-3 rounded-lg bg-slate-900/80 border border-slate-800 flex items-start justify-between gap-3">
        <div>
          <div class="font-semibold text-white">${p.name} <span class="text-slate-400">v${p.version}</span>
            ${p.is_active ? '<span class="ml-2 px-1.5 py-0.5 rounded bg-emerald-900/60 text-emerald-300">LIVE</span>' : ''}
          </div>
          <div class="text-slate-400 mt-1">${p.template}</div>
        </div>
        ${!p.is_active ? `<button onclick="promotePrompt('${p.name}', ${p.version})" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-red-600 text-white shrink-0">Promote</button>` : ''}
      </div>`).join('');
  }
  if (eRes.ok) {
    const eData = await eRes.json();
    document.getElementById('eval-list').innerHTML = (eData.eval_runs || []).map((r) => `
      <div class="p-3 rounded-lg bg-slate-900/80 border border-slate-800">
        <div class="flex justify-between font-semibold text-white">
          <span>${r.prompt_name} (v${r.version_a} vs v${r.version_b})</span>
          <span class="text-xs text-sky-400">${r.status}</span>
        </div>
        <pre class="mt-2 text-[11px] text-slate-300 overflow-x-auto">${JSON.stringify(r.results, null, 2)}</pre>
      </div>`).join('');
  }
}

async function promotePrompt(name, version) {
  await fetch(`/api/control/prompts/${name}/promote/${version}`, { method: 'POST' });
  loadPromptsAndEvals();
}

document.getElementById('create-team-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const res = await fetch('/api/control/teams', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: document.getElementById('team-name').value,
      routing_policy: document.getElementById('team-policy').value,
      budget_inr: Number(document.getElementById('team-budget').value),
      rpm_limit: Number(document.getElementById('team-rpm').value),
    }),
  });
  const data = await res.json();
  const banner = document.getElementById('new-key-banner');
  banner.classList.remove('hidden');
  banner.textContent = data.api_key ? `Created team '${data.name}'! API Key: ${data.api_key}` : JSON.stringify(data);
  loadTeams();
});

document.getElementById('create-prompt-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const vars = document.getElementById('prompt-vars').value.split(',').map((s) => s.trim()).filter(Boolean);
  await fetch('/api/control/prompts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: document.getElementById('prompt-name').value,
      template: document.getElementById('prompt-template').value,
      variables: vars,
    }),
  });
  loadPromptsAndEvals();
});

// Live SSE feed
const evtSource = new EventSource('/api/dashboard/stream');
evtSource.onmessage = (event) => {
  try {
    const trace = JSON.parse(event.data);
    const tbody = document.getElementById('trace-rows');
    tbody.insertAdjacentHTML('afterbegin', renderTraceRow(trace));
    while (tbody.children.length > 25) tbody.removeChild(tbody.lastChild);
  } catch (_) {}
};

loadMetrics();
setInterval(loadMetrics, 10000);
