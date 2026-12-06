"""Consultas de solo lectura de eth0; sin aceptar argumentos del cliente."""
import ipaddress
import json
import subprocess
import uuid
from pathlib import Path


def _run(args):
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=5).stdout


def read_status(run=_run, sysfs=Path('/sys/class/net/eth0')):
    data = json.loads(run(['ip', '-j', '-4', 'addr', 'show', 'dev', 'eth0']))
    if len(data) != 1 or data[0].get('ifname') != 'eth0':
        raise ValueError('unexpected interface')
    addresses = []
    for item in data[0].get('addr_info', []):
        if item.get('family') == 'inet':
            interface = ipaddress.IPv4Interface(f"{item['local']}/{item['prefixlen']}")
            addresses.append({'address': str(interface.ip), 'prefix': interface.network.prefixlen,
                              'mask': str(interface.netmask)})
    def device_field(field):
        value = run(['nmcli', '-g', field, 'device', 'show', 'eth0']).strip()
        return None if value in ('', '--') else value
    profile = device_field('GENERAL.CONNECTION')
    profile_uuid = device_field('GENERAL.CON-UUID')
    active_gateway = device_field('IP4.GATEWAY')
    persistent = None
    if not profile_uuid:
        # Only profiles explicitly bound to eth0 are safe candidates. An
        # unbound wired profile can also be used by another interface.
        candidates = []
        for value in run(['nmcli', '-g', 'UUID', 'connection', 'show']).splitlines():
            try:
                candidate = str(uuid.UUID(value.strip()))
            except ValueError as exc:
                raise ValueError('UUID de perfil inválido') from exc
            def candidate_field(field):
                return run(['nmcli', '-g', field, 'connection', 'show', 'uuid', candidate]).strip()
            if (candidate_field('connection.type') in ('802-3-ethernet', 'ethernet') and
                    candidate_field('connection.interface-name') == 'eth0'):
                candidates.append(candidate)
        if len(candidates) > 1:
            raise ValueError('Existen varios perfiles Ethernet asociados a eth0')
        if candidates:
            profile_uuid = candidates[0]
            profile = run(['nmcli', '-g', 'connection.id', 'connection', 'show', 'uuid', profile_uuid]).strip()
    if profile_uuid:
        profile_uuid = str(uuid.UUID(profile_uuid))
        def setting(field):
            value = run(['nmcli', '-g', field, 'connection', 'show', 'uuid', profile_uuid]).strip()
            return None if value in ('', '--') else value
        persistent = {key: setting('ipv4.' + key) for key in ('method', 'addresses', 'gateway', 'dns', 'routes', 'never-default')}
    return {'interface': 'eth0', 'addresses': addresses, 'mac': (sysfs / 'address').read_text().strip(),
            'link': (sysfs / 'operstate').read_text().strip(), 'profile': profile,
            'profile_uuid': profile_uuid, 'active_gateway': active_gateway, 'persistent': persistent}
