**DESCRIPCIÓN GENERAL**
La solución le pide al usuario compartir y darle acceso completo a una carpeta en Google Drive, La carpeta debe contener los archivos pst y documentos fuente que se usaran para contestar los oficios que solicite el MEN y el oficio de preguntas que se debe contestar en la siguiente estructura:
Fuentes:
├── Archivos_PST:
│   ├── archivo1.pst
│   ├── archivo2.pst
│   └── ...
├── Documentos_Fuente:
│   ├── documento1.pdf
│   ├── documento2.pdf
│   └── ...

Respuestas:
├── oficios_MEN:
│   ├── oficio1.pdf
│   ├── oficio2.pdf
│   └── ...

Pregunta
|── oficio_preguntas.pdf

**Flujo de trabajo**

1. El usuario comparte la carpeta en Google Drive con la cuenta de correo electrónico que se le proporcionará mediante el dashboard que corre localmente en la máquina del usuario.
2. La solución leerá los archivospst y documentos fuente que se encuentran en la carpeta compartida y los cargará en la memoria.
3. El usuario podrá ver el listado de oficios del MEN y el oficio de preguntas que se debe contestar.
4. El usuario podrá contestar cada oficio y el oficio de preguntas.
5. La solución generará los archivos pdf correspondientes en la carpeta de respuestas.
6. el sistema devuelve en una carpeta en el drive el oficio de respuesta y un documento pdf con el detalle de fuentes utilizado para responder el oficio.

**Requisitos técnicos**

* El sistema debe ser capaz de leer archivos pst y documentos pdf. en la nube gcp.
* El sistema debe ser capaz de generar archivos pdf.
* El sistema debe ser capaz de compartir carpetas en Google Drive.
* El sistema debe ser capaz de guardar archivos en Google Drive.
* El sistema debe ser capaz de leer archivos de Google Drive.
* El sistema debe ser capaz de eliminar archivos de Google Drive.
* El sistema debe ser capaz de buscar archivos en Google Drive.
* El sistema debe ser capaz de ordenar archivos en Google Drive.
* El sistema debe ser capaz de filtrar archivos en Google Drive.
* El sistema debe ser capaz de ver archivos en Google Drive.
