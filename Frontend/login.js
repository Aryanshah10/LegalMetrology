document.querySelector('.intro').textContent = 'Verify packaged commodities against Legal Metrology Rules, 2011 with smart label scanning to quickly detect missing, incorrect, or non-compliant declarations.';
document.querySelector('.tabs')?.remove();
document.querySelector('.forgot')?.remove();
document.querySelector('.social')?.remove();
document.querySelector('form')?.addEventListener('submit', event => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.checkValidity()) return form.reportValidity();
    sessionStorage.setItem('legalMetrologySignedIn', 'true');
    window.location.href = 'index.html';
});