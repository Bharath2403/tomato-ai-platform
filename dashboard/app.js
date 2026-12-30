let spendChart = null;
let archRendered = false;

function switchTab(tab) {
  ['obs', 'teams', 'prompts', 'arch'].forEach((t) => {
    document.getElementById(`view-${t}`).classList.toggle('hidden', t !== tab);
    document.getElementById(`tab-${t}`).classList.toggle('tab-active', t === tab);
  });
  if (tab === 'teams') loadTeams();
  if (tab === 'prompts') loadPromptsAndEvals();
  if (tab === 'arch' && !archRendered && window.mermaid) {
    archRendered = true;
    window.mermaid.run({ querySelector: '#view-arch .mermaid' });
  }
}

function renderTraceRow(t) {
  const flags = [
    t.cache_hit ? '<span class="px-2 py-0.5 rounded-full bg-sky-500/15 border border-sky-500/30 text-sky-300 font-medium">CACHE</span>' : '',
    t.fallback_used ? '<span class="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-amber-300 font-medium">FALLBACK</span>' : '',
    t.pii_redacted ? '<span class="px-2 py-0.5 rounded-full bg-purple-500/15 border border-purple-500/30 text-purple-300 font-medium">PII</span>' : '',
    t.ab_variant ? `<span class="px-2 py-0.5 rounded-full bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 font-medium">A/B:${t.ab_variant}</span>` : '',
  ].filter(Boolean).join(' ');

  const statusBadge = t.status === 'success'
    ? '<span class="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 font-medium">success</span>'
    : '<span class="px-2 py-0.5 rounded-full bg-red-500/15 text-red-400 font-medium">error</span>';

  return `
    <tr class="hover:bg-slate-800/35 transition-colors">
      <td class="py-2.5 pr-3">
        <span class="font-semibold text-slate-100">${t.provider || '-'}</span>
        <span class="text-slate-500 mx-1">/</span>
        <span class="mono text-[11px] text-slate-400">${t.model || '-'}</span>
      </td>
      <td class="py-2.5 pr-3 mono text-slate-300">${t.tokens_in || 0} → ${t.tokens_out || 0}</td>
      <td class="py-2.5 pr-3 mono text-amber-300">₹${Number(t.cost_inr || 0).toFixed(4)}</td>
      <td class="py-2.5 pr-3 mono text-slate-300">${t.latency_ms || 0} ms</td>
      <td class="py-2.5 pr-3 space-x-1">${flags || '<span class="text-slate-600">-</span>'}</td>
      <td class="py-2.5">${statusBadge}</td>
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
    const cls = state === 'closed' ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
      : state === 'half_open' ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
      : 'bg-red-500/10 text-red-300 border-red-500/30';
    const dot = state === 'closed' ? 'bg-emerald-400' : state === 'half_open' ? 'bg-amber-400' : 'bg-red-400';
    return `<span class="px-2.5 py-1 rounded-full border ${cls} flex items-center gap-1.5"><span class="w-1.5 h-1.5 rounded-full ${dot}"></span>${prov}: ${state}</span>`;
  }).join('');

  document.getElementById('trace-rows').innerHTML = (data.recent_traces || []).map(renderTraceRow).join('');

  const topTeams = (data.spend_by_team || []).filter((t) => Number(t.spent_inr) > 0).slice(0, 8);
  const chartTeams = topTeams.length ? topTeams : (data.spend_by_team || []).slice(0, 6);
  const labels = chartTeams.map((t) => t.team_name.replace('eval-team-', 'team-'));
  const values = chartTeams.map((t) => Number(t.spent_inr));
  const ctx = document.getElementById('spendChart').getContext('2d');
  if (spendChart) spendChart.destroy();
  spendChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'Spend (₹)',
        data: values,
        backgroundColor: 'rgba(239, 68, 68, 0.85)',
        hoverBackgroundColor: '#f97316',
        borderRadius: 6,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(148,163,184,0.1)' } },
      },
    },
  });
}

async function loadTeams() {
  const res = await fetch('/api/control/teams');
  if (!res.ok) return;
  const data = await res.json();
  document.getElementById('team-rows').innerHTML = (data.teams || []).map((t) => {
    const pct = t.budget_inr > 0 ? Math.min(100, (t.spent_inr / t.budget_inr) * 100).toFixed(2) : 0;
    return `
      <tr class="hover:bg-slate-800/35 transition-colors">
        <td class="py-3 font-semibold text-white">${t.name}</td>
        <td class="py-3"><span class="px-2 py-0.5 rounded bg-slate-800 text-slate-200 border border-slate-700">${t.routing_policy}</span></td>
        <td class="py-3">
          <div class="mono text-[11px]">₹${t.spent_inr.toFixed(4)} / ₹${t.budget_inr.toFixed(2)} <span class="text-slate-400">(${pct}%)</span></div>
          <div class="w-36 h-1.5 bg-slate-800 rounded-full mt-1.5 overflow-hidden"><div class="h-1.5 bg-gradient-to-r from-red-500 to-orange-400 rounded-full" style="width:${pct}%"></div></div>
        </td>
        <td class="py-3 mono text-slate-300">${t.rpm_limit}</td>
        <td class="py-3 text-slate-400">${(t.blocked_topics || []).join(', ') || '-'}</td>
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
      <div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 flex items-start justify-between gap-3">
        <div>
          <div class="font-semibold text-white flex items-center gap-2">
            <span>${p.name}</span>
            <span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 text-[11px]">v${p.version}</span>
            ${p.is_active ? '<span class="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px]">LIVE</span>' : ''}
          </div>
          <div class="text-slate-400 mt-1.5 leading-relaxed">${p.template}</div>
        </div>
        ${!p.is_active ? `<button onclick="promotePrompt('${p.name}', ${p.version})" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-red-600 text-white font-medium shrink-0 transition">Promote</button>` : ''}
      </div>`).join('');
  }
  if (eRes.ok) {
    const eData = await eRes.json();
    document.getElementById('eval-list').innerHTML = (eData.eval_runs || []).map((r) => {
      const rows = Object.entries(r.results || {}).map(([combo, m]) => `
        <tr class="border-t border-slate-800/70">
          <td class="py-1.5 font-medium text-slate-200">v${m.version} · <span class="mono text-[11px] text-slate-400">${m.model}</span></td>
          <td class="py-1.5 mono text-emerald-400">${(Number(m.accuracy || 0) * 100).toFixed(0)}%</td>
          <td class="py-1.5 mono text-slate-300">${m.avg_latency_ms || 0} ms</td>
          <td class="py-1.5 mono text-amber-300">₹${Number(m.avg_cost_inr || 0).toFixed(4)}</td>
        </tr>`).join('');
      return `
        <div class="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800">
          <div class="flex justify-between items-center font-semibold text-white mb-2">
            <span>${r.prompt_name} <span class="text-slate-400 font-normal">(v${r.version_a} vs v${r.version_b})</span></span>
            <span class="px-2 py-0.5 rounded-full bg-sky-500/15 border border-sky-500/30 text-[10px] text-sky-300">${r.status}</span>
          </div>
          <table class="w-full text-[11px] text-left">
            <thead class="text-slate-500"><tr><th>Variant</th><th>Accuracy</th><th>Avg Latency</th><th>Avg Cost</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="4" class="py-2 text-slate-500">No results</td></tr>'}</tbody>
          </table>
        </div>`;
    }).join('');
  }
}

async function promotePrompt(name, version) {
  await fetch(`/api/control/prompts/${name}/promote/${version}`, { method: 'POST' });
  loadPromptsAndEvals();
}

function copyKey(key) {
  navigator.clipboard.writeText(key);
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
  banner.innerHTML = data.api_key
    ? `<span>Created team <b>${data.name}</b> · Key: <code class="mono text-white">${data.api_key}</code></span>
       <button type="button" onclick="copyKey('${data.api_key}')" class="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-600 text-white">Copy</button>`
    : JSON.stringify(data);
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

// Live SSE feed (skipped if browser tab is hidden to save serverless memory)
if (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') {
  const evtSource = new EventSource('/api/dashboard/stream');
  evtSource.onmessage = (event) => {
    try {
      const trace = JSON.parse(event.data);
      const tbody = document.getElementById('trace-rows');
      tbody.insertAdjacentHTML('afterbegin', renderTraceRow(trace));
      while (tbody.children.length > 25) tbody.removeChild(tbody.lastChild);
    } catch (_) {}
  };
}

loadMetrics();
setInterval(() => {
  if (!document.hidden) loadMetrics();
}, 15000);
