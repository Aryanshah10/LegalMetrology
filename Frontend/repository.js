import { supabase } from './supabaseClient.js';

let statesLoaded = false;
let currentPage = 1;
let pageSize = 20;
let totalRows = 0;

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

function renderPageNav() {
  const nav = document.getElementById('pageNav');
  const totalPages = Math.max(1, Math.ceil(totalRows / pageSize));

  // Clamp currentPage in case pageSize changed and pushed it out of range
  if (currentPage > totalPages) currentPage = totalPages;

  let html = '';

  html += `<button ${currentPage === 1 ? 'disabled' : ''} data-page="${currentPage - 1}">‹ Prev</button>`;

  // Simple windowed page numbers: show up to 5 page buttons around current
  const start = Math.max(1, currentPage - 2);
  const end = Math.min(totalPages, start + 4);

  for (let p = start; p <= end; p++) {
    html += `<button class="${p === currentPage ? 'active-page' : ''}" data-page="${p}">${p}</button>`;
  }

  html += `<button ${currentPage === totalPages ? 'disabled' : ''} data-page="${currentPage + 1}">Next ›</button>`;

  nav.innerHTML = html;

  nav.querySelectorAll('button[data-page]').forEach(btn => {
    btn.addEventListener('click', () => {
      currentPage = parseInt(btn.dataset.page, 10);
      fetchFilteredChecks();
    });
  });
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
  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return;

  const officerId = session.user.email.split('@')[0];

  const status = document.getElementById('filterStatus').value;
  const dateFrom = document.getElementById('filterDateFrom').value;
  const dateTo = document.getElementById('filterDateTo').value;
  const state = document.getElementById('filterState').value;
  const search = document.getElementById('filterSearch').value.trim();

  let query = supabase
    .from('checks_repository')
    .select('*', { count: 'exact' }) // 'exact' gives us total row count for pagination
    .eq('officer_id', officerId);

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
    query = query.or(`brand_company_name.ilike.%${search}%,common_name.ilike.%${search}%`);
  }

  query = query.order('check_date', { ascending: false });

  // Pagination range: e.g. page 2, pageSize 20 -> rows 20 to 39
  const fromIdx = (currentPage - 1) * pageSize;
  const toIdx = fromIdx + pageSize - 1;
  query = query.range(fromIdx, toIdx);

  const { data, error, count } = await query;

  if (error) {
    console.error('Repository fetch error:', error);
    document.getElementById('repositoryTableBody').innerHTML =
      `<tr><td colspan="6">Error loading data.</td></tr>`;
    return;
  }

  totalRows = count || 0;
  renderRows(data);
  renderPageNav();
}

export async function initRepository() {
  await loadStatesDropdown();

  currentPage = 1; // reset to page 1 each time the tab is opened
  await fetchFilteredChecks();

  const applyBtn = document.getElementById('applyFiltersBtn');
  applyBtn.replaceWith(applyBtn.cloneNode(true));
  document.getElementById('applyFiltersBtn').addEventListener('click', () => {
    currentPage = 1; // reset to page 1 whenever filters change
    fetchFilteredChecks();
  });

  const pageSizeSelect = document.getElementById('pageSizeSelect');
  pageSizeSelect.replaceWith(pageSizeSelect.cloneNode(true));
  document.getElementById('pageSizeSelect').addEventListener('change', (e) => {
    pageSize = parseInt(e.target.value, 10);
    currentPage = 1;
    fetchFilteredChecks();
  });
}