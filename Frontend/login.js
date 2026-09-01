import { supabase } from './supabaseClient.js';

document.querySelector('.intro').textContent = 'Verify packaged commodities against Legal Metrology Rules, 2011 with smart label scanning to quickly detect missing, incorrect, or non-compliant declarations.';
document.querySelector('.tabs')?.remove();
document.querySelector('.forgot')?.remove();
document.querySelector('.social')?.remove();

document.querySelector('.eye')?.addEventListener('click', () => {
    const password = document.getElementById('password');
    const eye = document.querySelector('.eye');
    if (!password) return;
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    if (eye) {
        eye.textContent = show ? 'Hide' : 'Show';
        eye.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    }
});

document.querySelector('form')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.checkValidity()) return form.reportValidity();

    const username = document.getElementById('username').value.trim();
    const password = document.getElementById('password').value;

    const isValidCode = /^\d{8}$/.test(username);
    if (!isValidCode) {
        return alert('Your code must be exactly 8 numbers.');
    }

    // Format for Supabase behind the scenes
    const email = `${username}@legalmetrology.gov.in`; 

    try {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
        
        // Redirecting to the officer dashboard upon successful login
        window.location.href = './officer.html'; 
    } catch (error) {
        alert('Login failed: ' + error.message); 
    }
});