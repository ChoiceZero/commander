# Privacidad

Commander no tiene cuentas, anuncios ni telemetría. Los desarrolladores no reciben nada de la aplicación.

## Qué viaja por tu red
La imagen, el sonido, los toques y el texto van directamente entre tu ordenador y tus dispositivos. No se usa ningún servidor fuera de tu ordenador.

Cuando un dispositivo busca anfitriones, el ordenador responde con su nombre, el puerto y si usa cifrado. El ordenador ve el nombre y la dirección de red del dispositivo.

Sin cifrado (`--encrypt`), el PIN y la clave de vinculación cruzan la red sin cifrar.

## Qué se guarda
- **Ordenador:** los dispositivos vinculados (nombre y un resumen de cada clave), el certificado y la clave de cifrado y los ajustes de las ventanas, en la carpeta `.commander` de tu carpeta personal. La aplicación anfitriona guarda los ajustes de pantalla en su navegador.
- **Navegador invitado:** la clave de vinculación, el nombre del dispositivo y tus ajustes.
- **Aplicaciones Android:** la última dirección, las huellas de certificados de confianza, tus ajustes y la vinculación. No se hace copia en la nube.

## Conexiones a internet
Solo ocurren si tú las pides:
- La **búsqueda de actualizaciones** (desactivada salvo que la actives o pulses el botón) y la página de **Novedades** piden a GitHub la lista de versiones. GitHub ve tu dirección de red.
- **Configurar monitores virtuales** (Windows) descarga de GitHub el instalador de Virtual Display Driver. GitHub ve tu dirección de red.
- **Informar de un error** abre una incidencia de GitHub ya rellenada con la versión, el tipo de sistema y el tipo de error. No se envía nada hasta que la mandes.
- Los enlaces al repositorio, a los desarrolladores y a las páginas de apoyo abren esos sitios.

## Permisos
- **Captura de pantalla** (ordenador): el navegador la pide cada vez que compartes.
- **Micrófono** (Linux, solo con **Enviar sonido**): se usa para capturar lo que suena por los altavoces, no tu micrófono. Para encontrar esa fuente, el navegador abre un momento el micrófono predeterminado y lo cierra sin usarlo.
- **Cámara** (Android): solo mientras escaneas un código de vinculación.
- **Notificaciones** (Android): muestran que una conexión sigue abierta en segundo plano.
- Android también permite a las aplicaciones usar la red, mantener activo el procesador y mantener esa conexión en segundo plano.

## Cómo borrarlo
**Ajustes** y **Borrar datos** elimina lo que guarda un navegador o una aplicación. Detén antes el servidor. Borrar la carpeta `.commander` elimina lo que guarda el ordenador. **Olvidar** en la aplicación anfitriona anula la vinculación de un dispositivo.
