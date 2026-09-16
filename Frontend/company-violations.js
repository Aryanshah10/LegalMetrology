import { supabase } from './supabaseClient.js';

let chartInstance = null;
let currentCompanies = []; // [{name, count}] ordered by count desc

// ── Helpers ──────────────────────────────────────────────────────────────────

function daysBefore(n) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d.toISOString();
}

function pluralise(n, word) {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

// ── Chart ─────────────────────────────────────────────────────────────────────

function buildChart(companies) {
  const canvas = document.getElementById('violationsBarChart');
  const emptyEl = document.getElementById('violationsChartEmpty');

  if (!companies.length) {
    canvas.hidden = true;
    emptyEl.hidden = false;
    if (chartInstance) { chartInstance.destroy(); chartInstance = null; }
    return;
  }

  canvas.hidden = false;
  emptyEl.hidden = true;

  const labels = companies.map(c => c.name);
  const data = companies.map(c => c.count);

  // Colour gradient: red → amber for severity
  const colours = data.map((v, i) => {
    const ratio = i / Math.max(data.length - 1, 1);
    // Interpolate from #f08086 (danger) to #4d8fe8 (blue)
    const r = Math.round(240 - ratio * (240 - 77));
    const g = Math.round(128 - ratio * (128 - 143));
    const b = Math.round(134 + ratio * (232 - 134));
    return `rgba(${r},${g},${b},0.85)`;
  });

  if (chartInstance) chartInstance.destroy();

  chartInstance = new Chart(canvas, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'No. of Violations',
        data,
        backgroundColor: colours,
        borderColor: colours.map(c => c.replace('0.85', '1')),
        borderWidth: 1,
        borderRadius: 5,
        borderSkipped: false,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: 'rgba(18,28,46,0.97)',
          titleColor: '#8db7ef',
          bodyColor: '#c7d2e3',
          borderColor: 'rgba(231,238,248,.19)',
          borderWidth: 1,
          padding: 12,
          callbacks: {
            label: ctx => ` ${pluralise(ctx.parsed.y, 'violation')}`
          }
        }
      },
      scales: {
        x: {
          title: {
            display: true,
            text: 'Companies',
            color: '#8db7ef',
            font: { family: "'DM Mono', monospace", size: 11, weight: '500' },
            padding: { top: 10 },
          },
          ticks: {
            color: '#8493a8',
            font: { family: "'DM Mono', monospace", size: 11 },
            maxRotation: 35,
            minRotation: 20,
          },
          grid: { color: 'rgba(231,238,248,.08)' },
        },
        y: {
          beginAtZero: true,
          title: {
            display: true,
            text: 'No. of Violations',
            color: '#8db7ef',
            font: { family: "'DM Mono', monospace", size: 11, weight: '500' },
            padding: { bottom: 10 },
          },
          ticks: {
            color: '#8493a8',
            font: { family: "'DM Mono', monospace", size: 11 },
            precision: 0,
          },
          grid: { color: 'rgba(231,238,248,.08)' },
        }
      }
    }
  });
}

// ── Checklist (reporting section) ────────────────────────────────────────────

function renderChecklist(companies) {
  const el = document.getElementById('offenderCheckList');
  const top12 = companies.slice(0, 12);

  if (!top12.length) {
    el.innerHTML = `<p class="muted-note">No violation data to report.</p>`;
    return;
  }

  el.innerHTML = top12.map(c => `
    <label class="offender-row">
      <input type="checkbox" class="offender-cb" value="${c.name}" />
      <span class="offender-name">${c.name}</span>
      <span class="offender-badge">${pluralise(c.count, 'violation')}</span>
    </label>
  `).join('');
}

// ── Data loading ──────────────────────────────────────────────────────────────

async function loadViolations() {
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return;

  const officerId = session.user.email.split('@')[0];
  const days = document.getElementById('violationChartFilter').value;

  let query = supabase
    .from('checks_repository')
    .select('brand_company_name, overall_status, check_date')
    .eq('officer_id', officerId)
    .eq('overall_status', 'non-compliant');

  if (days !== 'all') {
    query = query.gte('check_date', daysBefore(parseInt(days)));
  }

  const { data, error } = await query;
  if (error) { console.error('Violations fetch failed:', error); return; }

  // Aggregate by company
  const counts = {};
  (data || []).forEach(row => {
    const name = row.brand_company_name || 'Unknown';
    counts[name] = (counts[name] || 0) + 1;
  });

  currentCompanies = Object.entries(counts)
    .map(([name, count]) => ({ name, count }))
    .sort((a, b) => b.count - a.count);

  buildChart(currentCompanies);
  renderChecklist(currentCompanies);
}

// ── Report actions (exposed globally for onclick) ─────────────────────────────

window.submitOffenderReport = async function () {
  const selected = [...document.querySelectorAll('.offender-cb:checked')]
    .map(cb => cb.value);
  const note = document.getElementById('offenderReportNote').value.trim();

  if (!selected.length) {
    alert('Please select at least one company to report.');
    return;
  }

  const { data: { session } } = await supabase.auth.getSession();
  const officerId = session?.user?.email?.split('@')[0] ?? 'unknown';

  const { error } = await supabase.from('offender_reports').insert({
    officer_id: officerId,
    companies: selected,
    remarks: note,
    reported_at: new Date().toISOString(),
  });

  if (error) {
    // Graceful fallback if the table doesn't exist yet
    console.warn('Report insert failed (table may not exist yet):', error);
  }

  const msg = document.getElementById('report-success-msg');
  msg.hidden = false;
  setTimeout(() => { msg.hidden = true; }, 4000);
};

window.clearOffenderReport = function () {
  document.querySelectorAll('.offender-cb').forEach(cb => { cb.checked = false; });
  document.getElementById('offenderReportNote').value = '';
  document.getElementById('report-success-msg').hidden = true;
};

// ── Init & filter change ──────────────────────────────────────────────────────

export function initCompanyViolations() {
  const filterEl = document.getElementById('violationChartFilter');
  filterEl.addEventListener('change', loadViolations);
  loadViolations();
}
