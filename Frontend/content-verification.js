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

// Re-check button state whenever the text fields change
commonNameInput.addEventListener('input', updateUI);
brandNameInput.addEventListener('input', updateUI);

startCheck.addEventListener('click', async () => {
  if (!canSubmit()) return;

  startCheck.disabled = true;
  const originalText = startCheck.textContent;
  startCheck.textContent = 'Processing Labels (Please Wait)...';

  const formData = new FormData();
  formData.append('common_name', commonNameInput.value.trim());
  formData.append('brand_name', brandNameInput.value.trim());
  selectedFiles.forEach((file) => {
    formData.append('images', file);
  });

  try {
    const response = await fetch('/api/check', {
      method: 'POST',
      body: formData,
    });

    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      throw new Error(data.detail || `Server error: ${response.status} ${response.statusText}`);
    }

    if (data.status === 'success') {
      const resultMsg = data.compliant
        ? '✅ Compliant: All mandatory declarations present.'
        : '❌ Non-compliant: Issues found in the label declarations.';

      alert(`Compliance Check Complete!\n\n${resultMsg}\n\nClick OK to download the detailed PDF report.`);
      window.open(data.pdf_url, '_blank');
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

renderPreviews();