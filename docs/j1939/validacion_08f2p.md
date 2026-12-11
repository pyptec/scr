# Validación posterior 08F.2P

La implementación se ensaya en PC con datos sintéticos. El despliegue requiere autorización independiente, revisión del commit y una ventana de operación; no se ejecutó en esta fase. La Raspberry recibe código únicamente mediante `git pull --ff-only`, después de comprobar rama, commit remoto y árbol local. No ejecutar migraciones ni reiniciar servicios sin un procedimiento y autorización específicos. Esta fase reutiliza la tabla opcional de observaciones de la migración 004 y no añade migraciones; si esa tabla no existe, no se guardan estas observaciones periódicas.

## Comprobación en campo, solo lectura

Identificar el puerto local y confirmar el servicio en la instalación. Los siguientes comandos no reinician servicios ni alteran SQLite; las respuestas pueden contener datos sensibles, revisarlas antes de compartirlas.

```bash
systemctl show samee200-j1939.service --property=LoadState,ActiveState,SubState
timeout 15s curl -fsS --max-time 10 http://127.0.0.1:8080/api/j1939/status
timeout 15s curl -fsS --max-time 10 'http://127.0.0.1:8080/api/j1939/engine/sessions?limit=5&offset=0'
date -u '+Raspberry UTC: %Y-%m-%dT%H:%M:%SZ'
```

Para una sesión, consultar `/api/j1939/engine/sessions/<session_id>` con un identificador obtenido de la lista; no modificar la base. Comparar primera observación, identificadores START/STOP, tiempos UTC, lagunas y segundos verificados con la evidencia persistida. El tiempo desde primera observación no prueba el inicio real. Los snapshots se limitan a uno por minuto y a la cuota configurada: sus extremos y máximo/mínimo son de las observaciones persistidas, no necesariamente de toda la sesión. SA EA no demuestra por sí solo identidad física estable de ECU; el usuario responsable identificó el campo FEF7 DC 1 como voltaje de batería para SAMEE200 Alkosto; esta confirmación no acredita calibración ni se extiende a otras instalaciones. La diferencia previa/posterior de horómetro sigue siendo estimación no verificada; no equivale a duración medida ni prueba continuidad del contador.

Comparar la hora UTC del navegador con la del equipo: ejecutar `new Date().toISOString()` en la consola del navegador cerca de la consulta anterior y registrar el instante de cada comprobación. La diferencia incluye latencia y no prueba por sí sola una desviación exacta; no cambiar NTP ni relojes automáticamente. Verificar valores desactualizados o futuros y mantenerlos sin declarar vigentes.
