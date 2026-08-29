import { supabase } from './supabaseClient.js';

async function checkUser() {
    const { data: { session } } = await supabase.auth.getSession();
    const loginBtn = document.querySelector('.login');
    
    if (session && loginBtn) {
        loginBtn.textContent = 'Dashboard';
        loginBtn.href = './Frontend/officer.html'; // Direct logged-in users to the dashboard instead of login
    }
}

checkUser();

document.getElementById('image-upload').addEventListener('change', function () { 
    document.getElementById('file-name').textContent = this.files[0] ? 'Selected: ' + this.files[0].name : ''; 
});