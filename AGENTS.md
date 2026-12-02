# REGLAS PERMANENTES SAMEE200 ALKOSTO

## 1. Lectura obligatoria de bitácora
En cada intervención leer los últimos cinco prompts completos y sus resultados, incluidos avances, decisiones, errores y pendientes, en `docs/bitacora/2026-12-01_samee200_alkosto_08c.md`. Leer las instrucciones vigentes de AGENTS.md, consultar secciones anteriores cuando exista una dependencia técnica y verificar el estado real del código y Git. No asumir que un prompt anterior se implementó sin evidencia. Leer íntegramente la bitácora cuando la tarea lo requiera expresamente.

## 2. Continuidad arquitectónica
Preservar el concepto original, arquitectura, decisiones técnicas y funcionalidades aprobadas. Informar contradicciones antes de introducir cambios que alteren el concepto.

## 3. Bitácora maestra única
Mantener una única bitácora acumulativa. Registrar íntegramente cada prompt recibido y las decisiones, cambios, pruebas, evidencias, resultados, limitaciones y pendientes. No eliminar el historial anterior.

## 4. Auditoría previa
Inspeccionar el estado Git y el código antes de modificar archivos. No sobrescribir cambios ajenos.

## 5. Evidencias
No inventar resultados ni declarar pruebas no ejecutadas. Diferenciar pruebas sintéticas, históricas, visuales, de laboratorio y físicas.

## 6. Flujo Git obligatorio
Todo cambio de código y documentación se realiza exclusivamente desde el PC. La Raspberry únicamente recibe cambios mediante `git pull --ff-only`. No editar código, realizar commit ni push desde Raspberry. No utilizar operaciones Git destructivas.

## 7. Autorizaciones
No publicar cambios ni realizar despliegues sin la autorización correspondiente. No iniciar fases posteriores sin revisión de los resultados anteriores.

## 8. Seguridad e integridad
No publicar secretos, credenciales, certificados, bases de datos ni logs operativos. Preservar configuraciones locales y la integridad de las bases operativas.

## 9. Formato de trabajo
Mantener los apartados ROL, TAREA, CONTEXTO, AUDITORÍA PREVIA, FUNCIONALIDAD, VALIDACIÓN, EVIDENCIAS, BITÁCORA, RESTRICCIONES, CRITERIOS DE ACEPTACIÓN y FORMATO DE ENTREGA.
