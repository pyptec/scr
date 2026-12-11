# 08F.2M: comprobación de campo de solo lectura

Ejecutar por el operador en Raspberry, sin editar el repositorio ni reiniciar servicios. Los resultados pueden contener identificadores y direcciones: revisarlos antes de compartirlos. No guardan datos ni cambian la base. El nombre `medidor.service` procede de la bitácora; confirmar que corresponde a la instalación.

```bash
systemctl show medidor.service --property=LoadState,ActiveState,SubState,ActiveEnterTimestamp
systemctl show samee-dashboard.service --property=LoadState,ActiveState,SubState
timeout 35s python3 - <<'PY'
import datetime, json, time, urllib.parse, urllib.request

base = 'http://127.0.0.1:8080'
fin = int(time.time())
inicio = fin - 3600
for path, params in [('/api/estado', {}),
                     ('/api/solar/consolidado', {'inicio': inicio, 'fin': fin, 'visual': 1})]:
    url = base + path + ('?' + urllib.parse.urlencode(params) if params else '')
    with urllib.request.urlopen(url, timeout=30) as response:
        data = json.load(response)
        print('\nHTTP', response.status, path)
        if path == '/api/estado':
            # Respuesta completa, revisar posibles IP antes de compartir.
            print(json.dumps(data, ensure_ascii=False, indent=2))
            print('CPU/RAM/IP/Connected Meter carecen de timestamp individual en este contrato.')
        else:
            print('Solicitado UTC', datetime.datetime.fromtimestamp(inicio, datetime.timezone.utc),
                  datetime.datetime.fromtimestamp(fin, datetime.timezone.utc), '(fin exclusivo)')
            print('Gateway configurado:', data.get('gateway_id'), 'Ramas:', data.get('ramas'))
            for device, row in data.get('dispositivos', {}).items():
                energy = row.get('generacion_periodo') or {}
                print('Rama', device, 'última potencia UTC:', row.get('potencia_timestamp_utc'),
                      'estado:', row.get('potencia_quality'), 'último contador UTC:',
                      row.get('contador_positivo_timestamp_utc'))
                print('Energía/calidad:', energy.get('kwh'), energy.get('quality'),
                      'cobertura:', energy.get('cobertura'), 'lagunas:', energy.get('lagunas_internas'),
                      'segmentos:', energy.get('segmentos_disponibles'),
                      'rechazados:', energy.get('segmentos_rechazados'))
            print('Total común:', data.get('generacion_total_kwh'))
PY
```

La última potencia se limita al rango solicitado y no es necesariamente la última lectura global del medidor. `estado_datos` usa la última medición de toda la base; no demuestra comunicación con cada rama ni el estado del servicio. `Connected Meter` no tiene aquí una semántica física acreditada. Comparar tiempos y calidad de ambas ramas con los valores del panel y con el estado del servicio, sin inferir calibración ni una falla física a partir de una ausencia. Para un intervalo histórico específico sustituir `inicio` y `fin` por Unix UTC; fin es exclusivo. `systemctl show` informa el servicio, no demuestra por sí solo la recepción Modbus.

Si no es posible ejecutar el navegador automatizado en otro PC, abrir `/dashboard/calidad`, consultar un período con datos y usar el modo adaptable del navegador en 320, 375, 390, 768 y 1366 px. Comprobar ausencia de scroll horizontal, legibilidad y contraste, fechas Colombia, unidades, detalles expandibles, advertencias y ausencia de afirmaciones de cobertura de muestras o calibración certificada. Registrar fecha, versión, resolución y capturas, separando datos sintéticos de datos de campo.
