(() => {
    document.getElementById('network-logout')?.addEventListener('click', async event => {
        const response = await fetch('/api/red/logout', {method: 'POST', headers: {'X-CSRF-Token': event.currentTarget.dataset.csrf}});
        if (response.ok) window.location.assign('/dashboard');
        else document.getElementById('estado-red').textContent = 'No se pudo cerrar la sesión.';
    });
    const put = (id, value) => { document.getElementById(id).textContent = value || '--'; };
    fetch('/api/red/estado', {cache: 'no-store'}).then(response => {
        if (!response.ok) throw new Error('No se pudo consultar Ethernet.');
        return response.json();
    }).then(data => {
        const active = data.addresses[0] || {};
        const saved = data.persistent || {};
        put('link', data.link === 'up' ? 'CONECTADO' : 'DESCONECTADO');
        put('ip', active.address); put('mask', active.mask); put('gateway', data.active_gateway);
        put('profile', data.profile); put('saved-address', saved.addresses);
        put('saved-gateway', saved.gateway); put('saved-dns', saved.dns);
        document.getElementById('address').value = (saved.addresses || '').split('/')[0];
        document.getElementById('saved-mask').value = (saved.addresses || '').split('/')[1] || '';
        document.getElementById('form-gateway').value = saved.gateway || '';
        document.getElementById('dns').value = saved.dns || '';
        put('estado-red', 'Consulta de solo lectura.');
    }).catch(error => put('estado-red', error.message));
})();
