"""Validación pura de parámetros IPv4; no modifica el sistema."""
import ipaddress


def validate_static_ipv4(address, mask, gateway='', dns=None, local_networks=()):
    if any(not isinstance(value, str) or not value or value != value.strip()
           for value in (address, mask)) or not isinstance(gateway, str) or gateway != gateway.strip():
        raise ValueError('IP y máscara son obligatorias; gateway debe ser texto válido')
    try:
        ip = ipaddress.IPv4Address(address)
        gw = ipaddress.IPv4Address(gateway) if gateway else None
        network = ipaddress.IPv4Network(f'{ip}/{mask}', strict=False)
    except (ValueError, ipaddress.AddressValueError, ipaddress.NetmaskValueError) as exc:
        raise ValueError('Dirección o máscara IPv4 inválida') from exc
    if '/' in mask or not all(part.isdecimal() for part in mask.split('.')) or len(mask.split('.')) != 4:
        raise ValueError('La máscara debe estar en formato decimal de cuatro octetos')
    if ip.is_unspecified or ip.is_multicast or ip.is_loopback or ip.is_link_local or (gw and (gw.is_unspecified or gw.is_multicast or gw.is_loopback or gw.is_link_local)):
        raise ValueError('Dirección no válida para esta configuración Ethernet')
    if gw and (ip == gw or gw not in network):
        raise ValueError('La puerta de enlace debe ser distinta y pertenecer a la subred')
    if network.prefixlen <= 30 and (ip in (network.network_address, network.broadcast_address) or (gw and gw in (network.network_address, network.broadcast_address))):
        raise ValueError('La dirección o puerta de enlace corresponde a red o broadcast')
    for local in local_networks:
        try:
            other = ipaddress.IPv4Network(local, strict=False)
        except (ValueError, TypeError) as exc:
            raise ValueError('Subred local inválida') from exc
        if network.overlaps(other):
            raise ValueError('La subred Ethernet coincide con otra red local')
    if dns is not None:
        if not isinstance(dns, list) or len(dns) > 3:
            raise ValueError('DNS debe ser una lista de hasta tres direcciones')
        servers = []
        for value in dns:
            if not isinstance(value, str) or value != value.strip():
                raise ValueError('DNS inválido')
            try:
                server = ipaddress.IPv4Address(value)
            except ValueError as exc:
                raise ValueError('DNS inválido') from exc
            if server.is_unspecified or server.is_multicast or server.is_loopback or server.is_link_local or server.is_reserved:
                raise ValueError('DNS inválido')
            servers.append(str(server))
    result = {'address': str(ip), 'mask': str(network.netmask), 'prefix': network.prefixlen,
              'gateway': str(gw) if gw else None, 'dashboard_url': f'http://{ip}:8080/dashboard'}
    if dns is not None:
        result['dns'] = servers
    return result
