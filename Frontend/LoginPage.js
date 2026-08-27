let currentMode = 'login';

const loginTab = document.getElementById('loginTab');
const signupTab = document.getElementById('signupTab');
const submitBtn = document.getElementById('submitBtn');
const footerNote = document.getElementById('footerNote');

// Toggle Login / Sign Up
function switchMode(mode) {
  currentMode = mode;
  if (mode === 'login') {
    if (loginTab) loginTab.classList.add('active');
    if (signupTab) signupTab.classList.remove('active');
    if (submitBtn) submitBtn.textContent = 'Login';
    if (footerNote) footerNote.innerHTML = `Don't have an account? <span onclick="switchMode('signup')">Sign up here</span>`;
  } else {
    if (signupTab) signupTab.classList.add('active');
    if (loginTab) loginTab.classList.remove('active');
    if (submitBtn) submitBtn.textContent = 'Sign Up';
    if (footerNote) footerNote.innerHTML = `Already have an account? <span onclick="switchMode('login')">Login here</span>`;
  }
}

// Close Action: Closes modal or goes back to index.html
function closeWindow() {
  if (window.parent && window.parent !== window) {
    window.parent.postMessage('closeModal', '*');
  } else {
    window.location.href = 'index.html';
  }
}

// Handle Form Submission -> Redirect to dashboard.html
function handleSubmit(e) {
  e.preventDefault();
  
  const emailInput = document.getElementById('email') || document.getElementById('userEmail');
  const email = emailInput ? emailInput.value : 'Officer';

  alert(`${currentMode === 'login' ? 'Logged in' : 'Signed up'} as: ${email}`);

  // Redirect the main parent browser window to dashboard.html
  window.top.location.href = 'dashboard.html';
}