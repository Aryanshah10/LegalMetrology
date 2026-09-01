import { supabase } from './supabaseClient.js';

function getStatusTagHTML(status) {
  if (status === 'compliant') return `<span class="tag-pass">Compliant</span>`;
  if (status === 'non-compliant') return `<span class="tag-fail">Violation</span>`;
  return `<span class="tag-fail" style="border-color: var(--line); color: var(--muted); background: none;">Pending</span>`;
}

function renderRecentChecks(rows) {
  const tbody = document.getElementById('recentChecksBody');

  if (!rows || rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="4">No checks yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows.map(row => `
    <tr>
      <td>${row.common_name}</td>
      <td>${row.brand_company_name}</td>
      <td>${row.check_date}</td>
      <td>${getStatusTagHTML(row.overall_status)}</td>
    </tr>
  `).join('');
}

function renderWatchList(topOffenders) {
  const list = document.getElementById('watchListBody');

  if (!topOffenders || topOffenders.length === 0) {
    list.innerHTML = `<li>No repeat violations found — clean record so far.</li>`;
    return;
  }

  list.innerHTML = topOffenders.map(([company, count]) => `
    <li>⚠️ <strong>${company}</strong> — ${count} violation${count === 1 ? '' : 's'} found across your checks</li>
  `).join('');
}

export async function initDashboard() {
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return;

  const officerId = session.user.email.split('@')[0];

  // 1. Officer name
  const { data: officer, error: officerError } = await supabase
    .from('officers')
    .select('name')
    .eq('officer_id', officerId)
    .single();

  const nameEl = document.getElementById('officerName');
  if (officerError || !officer) {
    console.error('Officer lookup failed:', officerError);
    nameEl.textContent = 'Unknown Officer';
  } else {
    nameEl.textContent = officer.name;
  }

  // 2. Pull this officer's checks joined with product info (for company names)
  const { data: checks, error: checksError } = await supabase
    .from('checks_repository') // reuse the joined view we already built for Repository
    .select('*')
    .eq('officer_id', officerId); // NOTE: see caveat below if checks_repository doesn't include officer_id

  if (checksError) {
    console.error('Checks fetch failed:', checksError);
    return;
  }

  // --- Stat cards ---
  const total = checks.length;
  const compliant = checks.filter(c => c.overall_status === 'compliant').length;
  const violations = checks.filter(c => c.overall_status === 'non-compliant').length;
  const rate = total > 0 ? ((compliant / total) * 100).toFixed(1) : '0.0';

  document.getElementById('statTotalScanned').textContent = total.toLocaleString();
  document.getElementById('statCompliant').textContent = compliant.toLocaleString();
  document.getElementById('statViolations').textContent = violations.toLocaleString();
  document.getElementById('statComplianceRate').textContent = `${rate}%`;

  // --- Recently checked products (top 5 by date) ---
  const recent = [...checks]
    .sort((a, b) => new Date(b.check_date) - new Date(a.check_date))
    .slice(0, 5);
  renderRecentChecks(recent);

  // --- Repeat offender watch list (top 3 companies by violation count) ---
  const violationCounts = {};
  checks
    .filter(c => c.overall_status === 'non-compliant')
    .forEach(c => {
      const company = c.brand_company_name || 'Unknown';
      violationCounts[company] = (violationCounts[company] || 0) + 1;
    });

  const topOffenders = Object.entries(violationCounts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 3);

  renderWatchList(topOffenders);
}