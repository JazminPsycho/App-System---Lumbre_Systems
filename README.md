# Nexus

Automatización personal modular para Linux, de Lumbre Systems / JAPs.
Requiere Python 3.11+ en Linux. Desde una copia local, ejecutar:

```sh
python3 -m cli list --top
python3 -m cli home
python3 -m cli profile estudio
python3 -m cli run 01
python3 -m cli history
python3 scripts/measure.py
```

Copiá config/config.example.json a nexus/config.json bajo XDG_CONFIG_HOME
(por defecto ~/.config). Para perfiles y materias, indicá rutas absolutas
elegidas explícitamente. Los perfiles muestran una vista previa. La opción
`--open` solicita apertura mediante xdg-open y requiere sesión gráfica.
Nexus no cierra las aplicaciones abiertas por la usuaria. Volver al modo
anterior no exige restaurar preferencias porque los modos no las cambian.

```sh
printf '%s\n' '{"action":"add","text":"Ejemplo de idea"}' | python3 -m cli run 33
printf '%s\n' '{"action":"start","subject":"Álgebra"}' | python3 -m cli run 41
printf '%s\n' '{"action":"stop"}' | python3 -m cli run 41
printf '%s\n' '{"action":"start","minutes":25}' | python3 -m cli run 35
python3 -m cli run 34
```

El historial guarda ID, momento, resultado y código de salida, hasta mil
ejecuciones. Los datos voluntarios se guardan en el directorio XDG de datos.
Para desactivar un módulo, agregá su ID a `disabled`. Para cancelar
concentración, ejecutá 35 con `{"action":"cancel"}`. Para retirar la copia
local, conservá o trasladá por separado tus archivos XDG. No hay un
servicio de usuario que detener.

Códigos de la CLI. 0 éxito, 1 fallo del módulo, 2 entrada o configuración
inválida, 69 no disponible, 75 ejecutor ocupado, 124 timeout y 130 interrupción.

[Catálogo de automatizaciones](catalog.json) · [Estado de las etapas](ROADMAP.md) ·
[Seguridad](SECURITY.md)

Para consultar proyectos, añadí a `repositories` un objeto que asocie el
nombre de cada proyecto con la ruta absoluta a la raíz de su repositorio.
Usá repositorios propios y de confianza. Nexus consulta hasta diez sin
contactar remotos. Los borradores se muestran para revisión manual.

```sh
python3 -m cli run 51
printf '%s\n' '{"repository":"Ejemplo"}' | python3 -m cli run 52
printf '%s\n' '{"repository":"Ejemplo"}' | python3 -m cli run 82
```

El informe preventivo se consulta con `python3 -m cli run 02`. Usa una
ventana de siete días para errores visibles y sólo recomienda acciones.
El ID 06 consulta espacio de la partición del repositorio.
Para previsualizar Descargas o capturas, asociá un nombre a una carpeta
explícita en `file_roots`. El recorrido es de un solo nivel.

```sh
printf '%s\n' '{"root":"descargas"}' | python3 -m cli run 11
printf '%s\n' '{"root":"capturas","project":"Álgebra"}' | python3 -m cli run 16
```

Para aplicar en una carpeta aprobada, repetí los argumentos de la vista
previa y agregá `"action":"apply"`, `"confirm":true` y `"token":"..."`.
Si cambió la selección, volvé a generar la vista previa. Cada archivo
se mueve de forma atómica y sin sobrescritura; consultá el resultado por
archivo. El lote se registra antes del primer movimiento.

Si la ejecución se interrumpe, usá `{"root":"capturas","action":"batches"}`
con el mismo ID para obtener el lote. Usá
`{"root":"capturas","action":"undo","batch":"..."}` para revertir
los archivos que todavía coincidan y no tengan conflictos. Las carpetas de
clasificación vacías se conservan. Usá raíces controladas por la usuaria,
sin reorganizaciones simultáneas desde otros programas. El estado XDG
de movimientos contiene nombres de archivos y debe mantenerse privado.

### Respaldo local

En `backups`, registrá cada proyecto con `source`, `store` y `restore`
absolutos, separados y en directorios controlados por la usuaria.
El origen debe haber sido seleccionado explícitamente para copia y debe
contener sólo datos que se puedan guardar sin cifrado. Cada versión admite
hasta 64 MiB y mil entradas. Usá el respaldo como copia de contenido;
los permisos originales y metadatos del sistema de archivos no se restauran.

```sh
printf '%s\n' '{"project":"Ejemplo","action":"create"}' | python3 -m cli run 21
printf '%s\n' '{"project":"Ejemplo","action":"list"}' | python3 -m cli run 21
printf '%s\n' '{"project":"Ejemplo","action":"restore","version":"REEMPLAZAR"}' | python3 -m cli run 21
```

La restauración comprueba hashes y estructura y escribe en una carpeta
nueva. Una versión interrumpida sin manifiesto no se lista. Tras un timeout
de restauración, usá un destino aislado nuevo y revisá la carpeta anterior
antes de reutilizarla. Para desactivar futuras ejecuciones, agregá
`21` a `disabled`. Conservá las copias existentes por separado.

### Instalación local

Desde el repositorio, elegí un directorio nuevo con padre existente.

```sh
python3 scripts/install.py /ruta/absoluta/nexus-local
/ruta/absoluta/nexus-local/nexus home
```

El instalador copia sólo el runtime y archivos de referencia explícitos.
Para retirar la instalación, quitá exclusivamente ese directorio después
de verificar su ruta. Los datos, la configuración y los logs XDG están
fuera de la instalación y se conservan por separado.

### Postulaciones y biblioteca de conocimiento

El ID 81 registra postulaciones manuales. La acción `update` admite
`status`, `cv` y `follow_up`, y conserva los campos omitidos.
En `references`, asociá nombres a archivos TXT o Markdown seleccionados,
codificados en UTF-8 y de hasta 64 KiB. El índice guarda una copia buscable
del texto en la base local. Para vaciarlo, configurá un objeto
`references` vacío y volvé a ejecutar la acción `index`.

```sh
printf '%s\n' '{"action":"add","company":"Ejemplo","role":"Práctica"}' | python3 -m cli run 81
python3 -m cli run 81
printf '%s\n' '{"action":"index"}' | python3 -m cli run 42
printf '%s\n' '{"query":"matrices"}' | python3 -m cli run 42
```

### Panel gráfico y JazLand

Ejecutá `python3 -m gui` desde el repositorio o `nexus gui` desde la
instalación. Requiere Tkinter y una pantalla gráfica. El panel usa el
mismo ejecutor que la CLI y sólo ofrece ejecución de módulos disponibles.
El historial se puede consultar desde ambos puntos de entrada.

Configurá las carpetas autorizadas de JazLand en `music_roots`.
El ID 91 devuelve el inventario y metadatos técnicos para WAV y FLAC.
Otros formatos aparecen con sus datos de archivo. La consulta no convierte audio.

```sh
printf '%s\n' '{"root":"JazLand"}' | python3 -m cli run 91
```

### Bastión y transferencia desde iPhone

El ID 61 requiere una cuenta SSH de lectura y acceso autorizado. En
`bastion`, configurá `authorized`, `host`, `user`, `port` y un
`known_hosts` dedicado con la clave previamente verificada. El cliente
usa autenticación por clave mediante un agente SSH existente. Las listas
opcionales `disks`, `services` y `backups` seleccionan rutas y unidades
explícitas. Excluí discos defectuosos. `python3 -m cli run 61` realiza
una consulta acotada. Volvé a poner `authorized` en `false` para desactivarla.

El ID 20 se inicia con `python3 -m cli transfer` y requiere terminal,
permiso explícito para abrir el puerto local y un certificado TLS que Safari
pueda verificar. En `transfer`, configurá `authorized`, `bind` como
dirección IPv4 privada, `port`, `cert`, `key`, `inbox` y `outbox`.
Elegí dos carpetas aisladas y no anidadas. Usá el directorio de salida
sólo para archivos que quieras compartir. El máximo es 16 MiB por archivo,
cuatro veces ese límite por sesión y hasta 5 minutos. Generá una clave
aleatoria de un solo uso de 24 a 80 caracteres ASCII seguros y proporcionála
en el prompt oculto y en la página de Safari. Evitá incluir la clave en
comandos, URLs o archivos de configuración.

La sesión termina al vencer o con Ctrl+C. Usá una clave nueva al reabrirla.
Las cargas se publican como archivos opacos sin sobrescribir ni ejecutar
contenido. Revisá los archivos antes de abrirlos. La validación TCP/TLS
y Safari quedan pendientes de un entorno autorizado.

### Inventario e integridad

Los IDs 17 y 19 consultan las raíces explícitas de `file_roots`.
El inventario muestra archivos regulares, tamaño y fecha de modificación.
El informe 19 admite `min_bytes` y `limit`. Ambos excluyen enlaces.
Los resultados se pueden redirigir a un archivo nuevo cuando se necesite
exportarlos. Guardalos fuera de Git si contienen información privada.

Los IDs 25, 26 y 27 reutilizan la configuración de `backups`.
El 25 genera un manifiesto en stdout o comprueba una versión con
`"action":"verify"` y su `version`. El resultado incluye `integro`
y las diferencias. El 26 compara el proyecto actual con una versión
explícita o, por defecto, la última publicada. El 27 prueba una
restauración en el destino configurado y exige una versión explícita.

Concentración utiliza el perfil `concentracion`. El temporizador es
consultable bajo demanda y sólo abre sus recursos si se pasa
`"open":true` al iniciarlo. Para terminar antes, usá `"action":"cancel"`.

### Tiempo voluntario y ejercicios

- 36 acepta `start`, `restart`, `status` y `cancel`. Configurá
  `work_minutes`, `break_minutes` y `cycles`. La fase se calcula
  al consultar; el temporizador no queda ejecutándose en segundo plano.
- 39 admite `start` con una etiqueta `label`, `stop`, `list` y
  `edit`. La edición de sesiones cerradas requiere `id`, `started`
  y `ended` en formato ISO 8601 con zona horaria. 47 usa el mismo
  formato para corregir sesiones UTN o informar totales por materia.
- 40 resume la semana de la fecha `date` o la actual. Agrupa
  sesiones cerradas por el día en el que empezaron. 34 también muestra
  las sesiones voluntarias del día.
- 46 genera ejercicios de suma, resta y multiplicación. Conservá
  `seed`, `operation` y `difficulty` y reenviá esos campos con
  `"action":"check"` y el número `answer` para corregir.

### Duplicados, fechas y ZIP

12 agrupa por tamaño y SHA-256. Sólo informa y procesa hasta 64 MiB
de candidatos por consulta. 14 requiere `"basis":"mtime_utc"` y propone
carpetas de año y mes, mostrando colisiones entre propuestas. Ambos
reciben `root` de `file_roots`.

Para 15, registrá una carpeta de extracción aislada en `archive_roots`.
La entrada selecciona `root`, `archive` como nombre de un ZIP en esa
raíz, `output` como nombre de la raíz de extracción, `destination` como
nombre nuevo y `confirm:true`. Se admiten ZIP clásicos sin cifrado,
con hasta 300 entradas, 16 MiB comprimidos y 64 MiB extraídos. Si un
timeout deja una extracción incompleta, revisá esa carpeta antes de
quitarla o probá de nuevo con un nombre nuevo.

### Renombrado masivo

El ID 13 recibe entre uno y cien pares `from` y `to` de archivos
regulares ubicados directamente en una raíz de `file_roots`. La vista
previa indica si el lote es aplicable y enumera los conflictos por par.

```sh
printf '%s\n' '{"root":"descargas","renames":[{"from":"apunte.txt","to":"álgebra.txt"}]}' | python3 -m cli run 13
```

Para aplicar un lote válido, reenviá los pares con `"action":"apply"`,
`"confirm":true` y el `token` de la vista previa. El lote exige
destinos libres ajenos al conjunto de orígenes, lo que excluye
intercambios y cadenas. Cada cambio es atómico y sin sobrescritura.
Consultá el estado por archivo si aparece un conflicto durante la ejecución.

Después de una interrupción, listá los lotes con
`{"root":"descargas","action":"batches"}` y revertí el que corresponda con
`{"root":"descargas","action":"undo","batch":"ID_DEL_LOTE"}`, siempre con
el ID de módulo 13. La reversión conserva cualquier archivo que ocupe el
nombre original y deja los conflictos para revisión.
