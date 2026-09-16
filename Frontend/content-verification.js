import { supabase } from './supabaseClient.js';
window.supabase = supabase;
const MAX_IMAGES = 6;

const commonNameInput = document.getElementById('cvCommonName');
const brandNameInput = document.getElementById('cvBrandName');
const imageUpload = document.getElementById('cv-image-upload');
const fileName = document.getElementById('cv-file-name');
const startCheck = document.getElementById('cv-start-check');
const uploadBox = document.getElementById('cv-upload-box');
const uploadLabel = document.getElementById('cv-upload-label');
const previewGrid = document.getElementById('cv-preview-grid');

const selectedFiles = [];
const previewUrls = new Map();

function revokePreview(file) {
  const url = previewUrls.get(file);
  if (url) {
    URL.revokeObjectURL(url);
    previewUrls.delete(file);
  }
}

function canSubmit() {
  return (
    commonNameInput.value.trim().length > 0 &&
    brandNameInput.value.trim().length > 0 &&
    selectedFiles.length > 0
  );
}

function updateUI() {
  const count = selectedFiles.length;

  if (count === 0) {
    fileName.textContent = '';
  } else if (count >= MAX_IMAGES) {
    fileName.textContent = `${count} of ${MAX_IMAGES} photos selected · Maximum reached`;
  } else {
    fileName.textContent = `${count} of ${MAX_IMAGES} photo${count === 1 ? '' : 's'} selected`;
  }

  startCheck.disabled = !canSubmit();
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

// Results Section Elements
const resultsSection = document.getElementById('cv-results');
const complianceBanner = document.getElementById('cv-compliance-banner');
const extractionBody = document.getElementById('cv-extraction-body');
const btnStateViolations = document.getElementById('btn-state-violations');
const btnViewPdf = document.getElementById('btn-view-pdf');
const violationsPanel = document.getElementById('cv-violations-panel');
const violationsList = document.getElementById('cv-violations-list');

let currentPdfUrl = null;
let currentViolations = [];

// Base64 to Blob helper
function b64toBlob(b64Data, contentType = '', sliceSize = 512) {
  const byteCharacters = atob(b64Data);
  const byteArrays = [];

  for (let offset = 0; offset < byteCharacters.length; offset += sliceSize) {
    const slice = byteCharacters.slice(offset, offset + sliceSize);

    const byteNumbers = new Array(slice.length);
    for (let i = 0; i < slice.length; i++) {
      byteNumbers[i] = slice.charCodeAt(i);
    }

    const byteArray = new Uint8Array(byteNumbers);
    byteArrays.push(byteArray);
  }

  return new Blob(byteArrays, { type: contentType });
}

// Map the extracted keys to readable labels
const extractionLabels = {
  common_name: 'Common / Generic Name',
  brand_name: 'Brand / Company Name',
  manufacturer_name_address: 'Manufacturer / Marketer',
  mrp_value: 'MRP',
  mrp_has_tax_clause: 'MRP Tax Clause',
  net_qty_value: 'Net Quantity',
  state_mentioned: 'State Mentioned',
  website: 'Website',
  manufacturer_email: 'Consumer Care Email',
  manufacturer_phone: 'Consumer Care Phone',
  mfg_date: 'Date of Manufacture / Pkg',
  exp_date: 'Date of Expiry / Best Before',
  batch_number: 'Batch / Lot Number',
  usp_value: 'Unit Sale Price (USP)'
};

function formatExtractionValue(key, value) {
  if (value === null || value === undefined || value === '') return '<span class="muted">Not detected</span>';
  
  if (key === 'mrp_has_tax_clause') return value ? 'Declared' : 'Missing / Not Adjacent';
  if (key === 'mrp_value' || key === 'usp_value') return `Rs. ${value}`;
  
  if (Array.isArray(value)) {
    if (value.length === 0) return '<span class="muted">Not detected</span>';
    
    // Special handling for dates_found
    if (key === 'dates_found') {
       return value.map(d => `${d[0]} ${d[1] ? `(${d[1]})` : ''}`).join(', ');
    }
    return value.join(', ');
  }
  
  return value;
}

startCheck.addEventListener('click', async () => {
  if (!canSubmit()) return;

  startCheck.disabled = true;
  const originalText = startCheck.textContent;
  startCheck.textContent = 'Processing Labels (Please Wait)...';
  
  // Hide previous results
  resultsSection.hidden = true;
  violationsPanel.hidden = true;

  const formData = new FormData();
  formData.append('common_name', commonNameInput.value.trim());
  formData.append('brand_name', brandNameInput.value.trim());

  // Pass active officer name from the page
  let activeOfficer = '';
  const officerNameEl = document.getElementById('officerName');
  if (officerNameEl && officerNameEl.textContent) {
    const txt = officerNameEl.textContent.trim();
    if (txt && txt !== 'Loading...' && txt !== 'Unknown Officer') {
      activeOfficer = txt;
    }
  }
  formData.append('officer_name', activeOfficer);

  selectedFiles.forEach((file) => {
    formData.append('images', file);
  });

  try {
    const API_BASE = window.location.port === '8000' ? '' : 'http://localhost:8000';
    const response = await fetch(`${API_BASE}/api/check`, {
      method: 'POST',
      body: formData,
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(data.detail || `Server error: ${response.status} ${response.statusText}`);
    }

    if (data.status === 'success') {
      // 1. Update UI
      resultsSection.hidden = false;
      
      // Banner
      complianceBanner.className = 'compliance-banner ' + (data.compliant ? 'pass' : 'fail');
      complianceBanner.textContent = data.compliant 
        ? 'Compliant: All mandatory declarations present'
        : 'Non-compliant: Issues found in label declarations';
        
      // Extraction Table
      extractionBody.innerHTML = '';
      for (const [key, label] of Object.entries(extractionLabels)) {
        let val;
        // common_name and brand_name come from the top-level response (officer's manual input)
        if (key === 'common_name') {
          val = data.common_name || null;
        } else if (key === 'brand_name') {
          val = data.brand_name || null;
        } else {
          val = data.extraction[key];
        }
        // Special case for net quantity to combine value and unit
        if (key === 'net_qty_value' && val !== null && val !== undefined) {
          val = `${val} ${data.extraction['net_qty_unit'] || ''}`.trim();
        }
        
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td>${label}</td>
          <td>${formatExtractionValue(key, val)}</td>
        `;
        extractionBody.appendChild(tr);
      }
      
      // Violations Button
      currentViolations = data.flags.filter(f => f.severity === 'violation');
      btnStateViolations.disabled = currentViolations.length === 0;
      
      // 2. Upload PDF to Supabase Storage
      let supabasePdfUrl = null;
      if (data.pdf_base64 && window.supabase) {
        try {
          const pdfBlob = b64toBlob(data.pdf_base64, 'application/pdf');
          // generate a unique filename
          const storageFilename = `${Date.now()}_${data.pdf_filename}`;
          
          const { data: uploadData, error: uploadError } = await window.supabase.storage
            .from('compliance-reports')
            .upload(storageFilename, pdfBlob, {
              contentType: 'application/pdf',
              upsert: true
            });
            
          if (uploadError) throw uploadError;
          
          const { data: publicUrlData } = window.supabase.storage
            .from('compliance-reports')
            .getPublicUrl(storageFilename);
            
          supabasePdfUrl = publicUrlData.publicUrl;
        } catch (err) {
          console.error("Failed to upload PDF to Supabase:", err);
          // Fallback to absolute local URL so it works from any port
          supabasePdfUrl = `http://localhost:8000${data.pdf_url}`;
        }
      } else {
        supabasePdfUrl = `http://localhost:8000${data.pdf_url}`;
      }
      
      currentPdfUrl = supabasePdfUrl;
      
      // 3. Database Integration
      if (window.supabase) {
        try {
          const { data: { session } } = await window.supabase.auth.getSession();
          if (session) {
            const officer_id = session.user.email.split('@')[0];
            const cName = commonNameInput.value.trim();
            const bName = brandNameInput.value.trim();
            const sMentioned = data.extraction.state_mentioned;
            
            // Resolve State ID
            let state_id = null;
            if (sMentioned) {
              const { data: stateData } = await window.supabase
                .from('locations')
                .select('state_id')
                .ilike('state_name', `%${sMentioned}%`)
                .limit(1);
              if (stateData && stateData.length > 0) {
                state_id = stateData[0].state_id;
              }
            }
            
            // Product logic
            let pid = null;
            const { data: existingProd } = await window.supabase
              .from('products')
              .select('pid')
              .eq('common_name', cName)
              .eq('brand_company_name', bName)
              .limit(1);
              
            if (existingProd && existingProd.length > 0) {
              pid = existingProd[0].pid;
            } else {
             const { data: allProd } = await window.supabase.from('products').select('pid');
const nextPid = allProd && allProd.length > 0
  ? Math.max(...allProd.map(p => parseInt(p.pid, 10) || 0)) + 1
  : 1;
              
              const { data: newProd, error: prodErr } = await window.supabase
                .from('products')
                .insert({
                  pid: nextPid.toString(),
                  common_name: cName,
                  brand_company_name: bName,
                  manufacturer_state_id: state_id
                })
                .select('pid');
                
              if (!prodErr && newProd && newProd.length > 0) {
                pid = newProd[0].pid;
              }
            }
            
            // Check logic
            if (pid) {
              const { data: maxCheck } = await window.supabase.from('checks').select('check_id').order('check_id', { ascending: false }).limit(1);
              const nextCheckId = (maxCheck && maxCheck.length > 0) ? parseInt(maxCheck[0].check_id) + 1 : 1;
              
              const today = new Date().toISOString().split('T')[0];
              
              await window.supabase.from('checks').insert({
                check_id: nextCheckId.toString(),
                officer_id: officer_id,
                pid: pid,
                check_date: today,
                overall_status: data.compliant ? 'compliant' : 'non-compliant',
                pdf: supabasePdfUrl,
                violations_summary: data.flags // Store all flags
              });
            }
          }
        } catch (dbErr) {
          console.error("Database sync failed:", dbErr);
        }
      }

    } else {
      alert(data.detail || 'Error during processing.');
    }
  } catch (error) {
    console.error(error);
    alert('Failed to run compliance check: ' + error.message);
  } finally {
    startCheck.disabled = !canSubmit();
    startCheck.textContent = originalText;
  }
});

btnStateViolations.addEventListener('click', () => {
  violationsPanel.hidden = !violationsPanel.hidden;
  if (!violationsPanel.hidden) {
    violationsList.innerHTML = currentViolations.map(v => `
      <li>
        <strong>${v.rule_citation}</strong>: ${v.message}
      </li>
    `).join('');
  }
});

btnViewPdf.addEventListener('click', () => {
  if (currentPdfUrl) {
    window.open(currentPdfUrl, '_blank');
  }
});

// Expose supabase globally for this script since it's imported in officer.js 
// We will import it directly here instead to be safe.

renderPreviews();