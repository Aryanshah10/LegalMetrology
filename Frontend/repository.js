import { supabase } from './supabaseClient.js';

let statesLoaded = false;

function getStatusTagHTML(status) {
  if (status === 'compliant') return `<span class="tag-pass">Compliant</span>`;
  if (status === 'non-compliant') return `<span class="tag-fail">Violation</span>`;
  return `<span class="tag-fail" style="border-color: var(--line); color: var(--muted); background: none;">Pending</span>`;
}

function renderRows(rows) {
  const tbody = document.getElementById('repositoryTableBody');

  if (!rows || rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6">No checks match these filters.</td></tr>`;
    return;
  }

  tbody.innerHTML = rows.map(row => `
    <tr>
      <td>${row.common_name}</td>
      <td>${row.brand_company_name}</td>
      <td>${row.manufacturer_state}</td>
      <td>${row.check_date}</td>
      <td>${getStatusTagHTML(row.overall_status)}</td>
      <td>
        ${row.pdf
          ? `<button class="btn-sm" onclick="window.open('${row.pdf}', '_blank')">View PDF</button>`
          : `<span class="btn-sm" style="opacity:.4;">No PDF</span>`}
      </td>
    </tr>
  `).join('');
}

async function loadStatesDropdown() {
  if (statesLoaded) return;

  const { data, error } = await supabase
    .from('locations')
    .select('state_name')
    .order('state_name');

  if (error) {
    console.error('Failed to load states:', error);
    return;
  }

  const select = document.getElementById('filterState');
  data.forEach(row => {
    const opt = document.createElement('option');
    opt.value = row.state_name;
    opt.textContent = row.state_name;
    select.appendChild(opt);
  });

  statesLoaded = true;
}

async function fetchFilteredChecks() {
  const status = document.getElementById('filterStatus').value;
  const dateFrom = document.getElementById('filterDateFrom').value;
  const dateTo = document.getElementById('filterDateTo').value;
  const state = document.getElementById('filterState').value;
  const search = document.getElementById('filterSearch').value.trim();

  let query = supabase.from('checks_repository').select('*');

  if (status) {
    query = query.eq('overall_status', status);
  }
  if (dateFrom) {
    query = query.gte('check_date', dateFrom);
  }
  if (dateTo) {
    query = query.lte('check_date', dateTo);
  }
  if (state) {
    query = query.eq('manufacturer_state', state);
  }
  if (search) {
    // matches company name OR product name, case-insensitive
    query = query.or(`brand_company_name.ilike.%${search}%,common_name.ilike.%${search}%`);
  }

  query = query.order('check_date', { ascending: false });

  const { data, error } = await query;

  if (error) {
    console.error('Repository fetch error:', error);
    document.getElementById('repositoryTableBody').innerHTML =
      `<tr><td colspan="6">Error loading data.</td></tr>`;
    return;
  }

  renderRows(data);
}

export async function initRepository() {
  await loadStatesDropdown();
  await fetchFilteredChecks(); // initial unfiltered load

  const btn = document.getElementById('applyFiltersBtn');
  // avoid stacking duplicate listeners if initRepository runs more than once
  btn.replaceWith(btn.cloneNode(true));
  document.getElementById('applyFiltersBtn').addEventListener('click', fetchFilteredChecks);
}