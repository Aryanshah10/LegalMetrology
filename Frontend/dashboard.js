// Switch dynamic feature views in the main area
function switchFeature(featureId, navElement) {
  // 1. Hide all feature views
  const views = document.querySelectorAll('.feature-view');
  views.forEach(view => view.classList.remove('active'));

  // 2. Remove active state from sidebar items
  const navItems = document.querySelectorAll('.nav-item');
  navItems.forEach(item => item.classList.remove('active'));

  // 3. Activate selected feature view and sidebar item
  const activeView = document.getElementById(featureId);
  if (activeView) {
    activeView.classList.add('active');
  }
  if (navElement) {
    navElement.classList.add('active');
  }

  // 4. Update the header feature breadcrumb text
  const featureNames = {
    dashboardFront: 'Officer Console / Dashboard Front',
    contentVerification: 'Officer Console / Content Verification',
    addBarcodeQR: 'Officer Console / Add Barcode or QR',
    heatmap: 'Officer Console / Regional Heatmap',
    repository: 'Officer Console / Product Repository'
  };

  const headerTitle = document.getElementById('headerFeatureTitle');
  if (headerTitle && featureNames[featureId]) {
    headerTitle.textContent = featureNames[featureId];
  }
}

// Verification simulation function
function verifyRule() {
  const input = document.getElementById('verifyInput').value.trim();
  const resultBox = document.getElementById('verifyResult');

  if (!input) {
    alert('Please enter a Batch No or Product Name.');
    return;
  }

  resultBox.innerHTML = `
    <p style="color: #2b6cb0; font-weight: bold; margin-bottom: 6px;">Results for "${input}":</p>
    <ul style="list-style: none; display: flex; flex-direction: column; gap: 4px;">
      <li>✅ Manufacturer address verified (Rule 6).</li>
      <li>✅ Net quantity formatted in standard units (Rule 11).</li>
      <li>⚠️ Consumer care email is valid; contact helpline pending verification.</li>
    </ul>
  `;
}

// Barcode saving simulation
function saveBarcode() {
  const code = document.getElementById('manualBarcode').value.trim();
  const file = document.getElementById('barcodeFile').files[0];

  if (!code && !file) {
    alert('Please enter a barcode number or choose a barcode image.');
    return;
  }

  alert(`Barcode recorded successfully into the Legal Metrology national repository.`);
  document.getElementById('manualBarcode').value = '';
}

// Download PDF report simulation
function downloadReport(reportId) {
  alert(`Generating and downloading compliance certificate for ${reportId}...`);
}

// Logout action - returns to the main landing index page
function logout() {
  const confirmLogout = confirm('Are you sure you want to log out of the Officer Console?');
  if (confirmLogout) {
    window.location.href = 'index.html';
  }
}