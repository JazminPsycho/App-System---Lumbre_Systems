# Seguridad

Usar únicamente datos ficticios en las pruebas. Mantener XDG, credenciales,
configuración privada y resultados personales fuera de Git. El ejecutor
registra sólo metadatos de ejecución y no guarda argumentos ni resultados.
Usar destinos explícitos, permisos mínimos, límites y reversión verificable.
Los módulos futuros de archivos deben previsualizar por defecto. Activaciones
persistentes, cambios de sistema, Bastión, credenciales y publicación requieren
autorización según el plan. Evitar el Seagate defectuoso.

La bitácora privada de movimientos contiene nombres e identidades de
archivos para permitir reversión. Las carpetas aprobadas para movimientos
deben estar bajo control de la usuaria y sin reorganización concurrente
por herramientas ajenas. Cada archivo se mueve con RENAME_NOREPLACE.

Las integraciones de red están desactivadas en el ejemplo. Bastión usa un
known_hosts dedicado y verificación estricta. En transferencia, usar un
certificado válido para la IP elegida, clave temporal y directorios aislados.
Nexus no procesa el contenido de los archivos entrantes.

La extracción ZIP exige confirmación, destino nuevo y control privado de
la raíz. Limita entradas y bytes. Rechaza rutas absolutas, componentes
inseguros, archivos especiales, enlaces y nombres duplicados. La vista
previa de fechas y la consulta de duplicados trabajan en sólo lectura.
