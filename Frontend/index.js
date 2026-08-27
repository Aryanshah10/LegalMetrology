const modal = document.getElementById('loginModal');
const openBtn = document.getElementById('openModalBtn');
const imageInput = document.getElementById('imageInput');
const previewBox = document.getElementById('previewBox');
const resultContent = document.getElementById('resultContent');

// Open Modal
openBtn.addEventListener('click', () => {
  modal.style.display = 'flex';
});

// Close Modal when clicking the dark background
window.addEventListener('click', (e) => {
  if (e.target === modal) modal.style.display = 'none';
});

// Close Modal when receiving close signal from LoginPage
window.addEventListener('message', (event) => {
  if (event.data === 'closeModal') {
    modal.style.display = 'none';
  }
});

// Image preview
imageInput.addEventListener('change', function () {
  const file = this.files[0];
  if (file) {
    const reader = new FileReader();
    reader.onload = (e) => {
      previewBox.innerHTML = `<img src="${e.target.result}" alt="Preview">`;
    };
    reader.readAsDataURL(file);
  }
});

// Scan simulation
function scanLabel() {
  if (!imageInput.files[0]) {
    alert('Please choose an image first.');
    return;
  }
  resultContent.innerHTML = '<p>⏳ Scanning label against Legal Metrology Rules...</p>';
  setTimeout(() => {
    resultContent.innerHTML = `
      <p style="color: green; font-weight: bold;">✔ COMPLIANCE PASSED</p>
      <p>• Manufacturer Details: Valid</p>
      <p>• Net Quantity: Valid (Standard Metric Units)</p>
      <p>• MRP: Valid (Inclusive of all taxes)</p>
      <p>• Readability: Valid</p>
    `;
  }, 800);
}