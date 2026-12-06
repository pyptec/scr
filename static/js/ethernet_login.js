document.getElementById('network-login').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const status = document.getElementById('login-status');
    try {
        const response = await fetch('/api/red/login', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({username: form.username.value, password: form.password.value})});
        form.password.value = '';
        if (!response.ok) throw new Error('No fue posible iniciar sesión.');
        window.location.assign('/dashboard/red');
    } catch (error) { form.password.value = ''; status.textContent = error.message; }
});
