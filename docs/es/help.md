## Conectar un dispositivo
1. En el ordenador, inicia Commander y pulsa **Compartir pantalla**.
2. En el otro dispositivo, escanea el código de la aplicación anfitriona, o abre la dirección para invitados que muestra y escribe el PIN.
3. Pulsa **Aceptar** en la aplicación anfitriona. Un dispositivo vinculado se conecta la próxima vez sin preguntar. **Permitir una vez** lo deja entrar hasta que se desconecte.

## Control táctil
Con **Tacto** en **pantalla táctil** (en **Menú**), tus dedos actúan como una pantalla táctil del ordenador: hasta diez, así que funcionan el pellizco y los gestos del escritorio.

Con **ratón** o **panel táctil**: arrastrar mueve el puntero, tocar hace clic, mantener y soltar hace clic derecho, mantener y arrastrar arrastra, dos dedos desplazan y un toque con dos dedos abre el teclado.

Con el teclado en pantalla abierto, una barra en la parte superior tiene Esc, Tab, Ctrl, Alt, Win, las flechas y F1 a F12. Ctrl, Alt y Win quedan pulsadas hasta la tecla siguiente: Ctrl y luego `c` copia.

`Alt+Mayús` devuelve el teclado y el ratón a tu dispositivo, y otra vez al ordenador.

**Menú** tiene además: **Girar para llenar la pantalla**, para una imagen ancha en un móvil en vertical. **Teclas para dejar el control**, para elegir las teclas. **El ratón actúa como**, para enviar un ratón real como un dedo. **Lápiz**, donde **lápiz con presión** envía presión e inclinación a los programas de dibujo.

## El dispositivo no se conecta
- Los dos deben estar en la misma red. Un cable USB funciona con la conexión compartida por USB.
- Sin red común: pulsa **Punto de acceso Wi-Fi** en la aplicación anfitriona, activa el punto de acceso y conecta el dispositivo a él.
- Con **Cifrado**, empareja con la dirección que acaba en `.local`: es la misma por Wi-Fi, cable y punto de acceso, así que solo emparejas una vez. Algunos dispositivos antiguos no encuentran esos nombres.
- Permite el puerto TCP 8080 y el puerto UDP 47811 en el cortafuegos del ordenador.
- Tras varios PIN incorrectos, pulsa **Nuevo PIN** en la aplicación anfitriona.
- **Permitir que se conecten dispositivos** está desactivado en la aplicación anfitriona: ningún dispositivo puede conectarse hasta activarlo.

## El tacto, el ratón o el teclado no hacen nada
- Comprueba **Permitir ratón y tacto** y **Permitir escribir** para el dispositivo en la aplicación anfitriona.
- Para escribir hace falta **Cifrado** (`--encrypt`).
- En Linux hace falta acceso a `/dev/uinput`. Hasta reiniciar: `sudo setfacl -m u:$USER:rw /dev/uinput`. Esto permite que cualquier programa que ejecutes simule entradas. Después, detén e inicia el servidor.
- En Wayland con varios monitores, elige en los ajustes de pantalla qué monitor cubre la pantalla táctil, o usa **ratón**.

## La imagen va lenta o borrosa
- Usa un cable USB o Wi-Fi de 5 GHz cerca del router.
- Baja **Resolución** o **Fotogramas** en **Menú**, o sube **Calidad** si la red lo permite.
- **como esta pantalla** en **Resolución** no envía más píxeles de los que el dispositivo puede mostrar.
- **Fotogramas** llega a 120, hasta donde lo permitan el navegador y las dos pantallas. La aplicación anfitriona puede fijar los fotogramas y la calidad máximos de cada dispositivo.

## Ampliar en vez de duplicar
En KDE, pulsa **Añadir monitor virtual** en la aplicación anfitriona y comparte ese monitor. En otros sistemas, añade uno con el sistema o con un controlador de pantalla virtual.

## Dónde están tus datos
El ordenador guarda los dispositivos vinculados y los ajustes en la carpeta `.commander` de tu carpeta personal. Cada navegador o aplicación guarda su propia vinculación. En **Ajustes** puedes borrarlos, y exportar e importar los ajustes. Las vinculaciones nunca se exportan.
