import { supabase } from './supabaseClient.js';

async function checkUser() {
    const { data: { session } } = await supabase.auth.getSession();
    const loginBtn = document.querySelector('.login');

    if (session && loginBtn) {
        loginBtn.textContent = 'Dashboard';
        loginBtn.href = '/Frontend/officer.html';
    }
}

checkUser();

const MAX_IMAGES = 6;
const imageUpload = document.getElementById('image-upload');
const fileName = document.getElementById('file-name');
const startCheck = document.getElementById('start-check');
const uploadBox = document.getElementById('upload-box');
const uploadLabel = document.getElementById('upload-label');
const previewGrid = document.getElementById('preview-grid');

const selectedFiles = [];
const previewUrls = new Map();

function revokePreview(file) {
    const url = previewUrls.get(file);
    if (url) {
        URL.revokeObjectURL(url);
        previewUrls.delete(file);
    }
}

function updateUI() {
    const count = selectedFiles.length;
    startCheck.disabled = count === 0;
    if (count === 0) {
        fileName.textContent = '';
    } else if (count >= MAX_IMAGES) {
        fileName.textContent = `${count} of ${MAX_IMAGES} photos selected · Maximum reached`;
    } else {
        fileName.textContent = `${count} of ${MAX_IMAGES} photo${count === 1 ? '' : 's'} selected`;
    }
}

function renderPreviews() {
    previewGrid.replaceChildren();

    if (selectedFiles.length === 0) {
        previewGrid.hidden = true;
        uploadLabel.hidden = false;
        uploadBox.classList.remove('has-preview');
        updateUI();
        return;
    }

    uploadBox.classList.add('has-preview');
    uploadLabel.hidden = true;
    previewGrid.hidden = false;

    selectedFiles.forEach((file, index) => {
        const item = document.createElement('div');
        item.className = 'preview-item';

        const img = document.createElement('img');
        img.src = previewUrls.get(file);
        img.alt = `Label photo ${index + 1}`;

        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'preview-remove';
        removeBtn.setAttribute('aria-label', `Remove photo ${index + 1}`);
        removeBtn.textContent = '×';
        removeBtn.addEventListener('click', (event) => {
            event.preventDefault();
            event.stopPropagation();
            revokePreview(file);
            selectedFiles.splice(index, 1);
            renderPreviews();
        });

        item.append(img, removeBtn);
        previewGrid.appendChild(item);
    });

    if (selectedFiles.length < MAX_IMAGES) {
        const addTile = document.createElement('button');
        addTile.type = 'button';
        addTile.className = 'preview-add';
        addTile.innerHTML = '<span>+</span>Add photo';
        addTile.addEventListener('click', (event) => {
            event.preventDefault();
            event.stopPropagation();
            imageUpload.click();
        });
        previewGrid.appendChild(addTile);
    }

    updateUI();
}

imageUpload.addEventListener('change', function () {
    const incoming = Array.from(this.files);
    this.value = '';

    if (!incoming.length) return;

    const slotsLeft = MAX_IMAGES - selectedFiles.length;
    if (slotsLeft <= 0) {
        fileName.textContent = `Maximum ${MAX_IMAGES} photos reached. Remove one to add another.`;
        return;
    }

    incoming.slice(0, slotsLeft).forEach((file) => {
        selectedFiles.push(file);
        previewUrls.set(file, URL.createObjectURL(file));
    });

    renderPreviews();
});

renderPreviews();

const resultsContainer = document.getElementById('results-container');

function escapeHtml(str) {
    if (!str) return '';
    return String(str).replace(/[&<>'"]/g, 
        tag => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            "'": '&#39;',
            '"': '&quot;'
        }[tag] || tag)
    );
}

function resetAll() {
    selectedFiles.forEach((file) => revokePreview(file));
    selectedFiles.length = 0;
    renderPreviews();
    if (resultsContainer) {
        resultsContainer.innerHTML = '';
        resultsContainer.hidden = true;
    }
}

startCheck.addEventListener('click', async () => {
    if (selectedFiles.length === 0) return;

    startCheck.disabled = true;
    const originalText = startCheck.textContent;
    startCheck.textContent = 'Processing Labels...';

    if (resultsContainer) {
        resultsContainer.hidden = false;
        resultsContainer.innerHTML = `
            <div class="results-loading">
                <div class="spinner"></div>
                <div>
                    <strong>Scanning &amp; Verifying Labels...</strong>
                    <div style="font-size:12px;opacity:0.8;margin-top:3px;">Running OCR &amp; checking Legal Metrology (Packaged Commodities) Rules</div>
                </div>
            </div>
        `;
    }

    const formData = new FormData();
    selectedFiles.forEach((file) => {
        formData.append('images', file);
    });

    const API_BASE = window.location.port === '8000' || window.location.pathname.startsWith('/Frontend')
        ? '' 
        : 'http://localhost:8000';

    try {
        const response = await fetch(`${API_BASE}/api/check`, {
            method: 'POST',
            body: formData,
        });

        const data = await response.json().catch(() => ({}));

        if (!response.ok) {
            throw new Error(data.detail || `Server error: ${response.status} ${response.statusText}`);
        }
        
        if (data.status === 'success') {
            // Include both violations and warnings to display on the citizen home page
            const allFlags = data.flags || [];
            const issues = allFlags.filter(f => f.severity === 'violation' || f.severity === 'warning');

            if (!resultsContainer) return;

            if (issues.length > 0) {
                // If there's at least one violation, we consider it non-compliant overall. 
                // Otherwise, it might just be warnings.
                const hasViolation = issues.some(f => f.severity === 'violation');
                const headerTitle = hasViolation ? `Issues Detected (${issues.length})` : `Warnings (${issues.length})`;
                const headerSub = hasViolation 
                    ? "The product label violates mandatory provisions under the Legal Metrology (Packaged Commodities) Rules, 2011." 
                    : "The product label is mostly compliant, but has some warnings or missing non-critical information.";
                const headerClass = hasViolation ? "result-header--violation" : "result-header--compliant";
                const headerIcon = hasViolation ? "⚠️" : "⚠️";

                resultsContainer.innerHTML = `
                    <div class="result-header ${headerClass}">
                        <span class="result-status-icon">${headerIcon}</span>
                        <div>
                            <h3 class="result-status-title">${headerTitle}</h3>
                            <p class="result-status-sub">${headerSub}</p>
                        </div>
                    </div>
                    <div class="violations-list">
                        ${issues.map((v, i) => {
                            const isWarning = v.severity === 'warning';
                            const badgeText = isWarning ? 'Warning' : 'Violation';
                            // We can reuse violation-card styling or add inline styles for warning colors if needed
                            const cardStyle = isWarning ? 'border-left-color: #fbbf24; background: rgba(251, 191, 36, 0.05); border-color: rgba(251, 191, 36, 0.22);' : '';
                            const badgeStyle = isWarning ? 'color: #fbbf24;' : '';

                            return `
                            <div class="violation-card" style="${cardStyle}">
                                <div class="violation-header-row">
                                    <span class="violation-badge" style="${badgeStyle}">${badgeText} ${i + 1}</span>
                                    <span class="violation-citation">${escapeHtml(v.rule_citation)}</span>
                                </div>
                                <div class="violation-message">${escapeHtml(v.message)}</div>
                            </div>
                            `;
                        }).join('')}
                    </div>
                    <div class="results-actions">
                        <button type="button" class="reset-btn" id="reset-check-btn" style="background: rgba(247, 249, 252, 0.1); border-color: var(--ink);">Check Another Label</button>
                    </div>
                `;
            } else {
                resultsContainer.innerHTML = `
                    <div class="result-header result-header--compliant">
                        <span class="result-status-icon">✅</span>
                        <div>
                            <h3 class="result-status-title">Compliant — No Issues Detected</h3>
                            <p class="result-status-sub">All mandatory declarations are present and satisfy the Legal Metrology (Packaged Commodities) Rules, 2011.</p>
                        </div>
                    </div>
                    <div class="results-actions">
                        <button type="button" class="reset-btn" id="reset-check-btn" style="background: rgba(247, 249, 252, 0.1); border-color: var(--ink);">Check Another Label</button>
                    </div>
                `;
            }

            const resetBtn = document.getElementById('reset-check-btn');
            if (resetBtn) {
                resetBtn.addEventListener('click', resetAll);
            }

            // Smooth scroll to results
            resultsContainer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } else {
            if (resultsContainer) {
                resultsContainer.innerHTML = `
                    <div class="result-header result-header--violation">
                        <span class="result-status-icon">❌</span>
                        <div>
                            <h3 class="result-status-title">Inspection Failed</h3>
                            <p class="result-status-sub">${escapeHtml(data.detail || 'An unexpected error occurred while processing the labels.')}</p>
                        </div>
                    </div>
                `;
            }
        }

    } catch (error) {
        console.error(error);
        if (resultsContainer) {
            resultsContainer.innerHTML = `
                <div class="result-header result-header--violation">
                    <span class="result-status-icon">❌</span>
                    <div>
                        <h3 class="result-status-title">Connection Error</h3>
                        <p class="result-status-sub">Could not connect to the compliance verification server (${escapeHtml(error.message)}). Ensure the backend is running.</p>
                    </div>
                </div>
            `;
        }
    } finally {
        startCheck.disabled = false;
        startCheck.textContent = originalText;
    }
});
