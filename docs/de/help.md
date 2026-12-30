## Ein Gerät verbinden
1. Auf dem Computer Commander starten und **Bildschirm freigeben** anklicken.
2. Auf dem anderen Gerät den Code in der Host-App scannen oder die dort angezeigte Adresse für Gäste öffnen und die PIN eingeben.
3. In der Host-App **Annehmen** anklicken. Ein gekoppeltes Gerät verbindet sich danach ohne Nachfrage. **Einmal erlauben** gilt, bis es sich trennt.

## Steuerung per Berührung
Steht **Touch** auf **Touchscreen** (im **Menü**), wirken die Finger wie ein Touchscreen am Computer: bis zu zehn, also funktionieren Zoomen mit zwei Fingern und die Gesten des Desktops.

Mit **Maus** oder **Trackpad**: Ziehen bewegt den Zeiger, Tippen klickt, Halten und Loslassen ist ein Rechtsklick, Halten und Ziehen zieht, zwei Finger scrollen, ein Zwei-Finger-Tipp öffnet die Tastatur.

Bei geöffneter Bildschirmtastatur zeigt eine Leiste am oberen Rand Esc, Tab, Strg, Alt, Win, die Pfeile und F1 bis F12. Strg, Alt und Win bleiben bis zur nächsten Taste gedrückt: Strg, dann `c` kopiert.

`Alt+Umschalt` gibt Tastatur und Maus an das Gerät zurück und dann wieder an den Computer.

Im **Menü** gibt es außerdem: **Drehen, um den Bildschirm zu füllen**, für ein breites Bild auf einem hochkant gehaltenen Telefon. **Tasten zum Beenden der Steuerung**, um die Tasten zu wählen. **Maus wirkt als**, um eine echte Maus als Finger zu senden. **Stift**, wo **Stift mit Druck** Druck und Neigung an Zeichenprogramme sendet.

## Das Gerät verbindet sich nicht
- Beide müssen im selben Netzwerk sein. Für ein Kabel siehe **Ein USB-Kabel verwenden**.
- Kein gemeinsames Netzwerk: in der Host-App **WLAN-Hotspot** anklicken, den Hotspot einschalten und das Gerät damit verbinden.
- Mit **Verschlüsselt** über die Adresse koppeln, die auf `.local` endet: Sie bleibt über WLAN, Kabel und Hotspot gleich, also genügt eine Kopplung. Manche ältere Geräte finden solche Namen nicht.
- In der Firewall des Computers TCP-Port 8080 und UDP-Port 47811 freigeben.
- Nach mehreren falschen PINs in der Host-App **Neue PIN** drücken.
- **Verbindungen zulassen** ist in der Host-App ausgeschaltet: Bis zum Einschalten kann sich kein Gerät verbinden.

## Ein USB-Kabel verwenden
- **Android:** in den Entwickleroptionen des Handys **USB-Debugging** einschalten. In der Host-App **USB-Kabel (Android)** einschalten, das Handy anschließen und diesen Computer dort erlauben. Die Commander-App öffnet sich von selbst, oder der Browser, wenn sie nicht installiert ist.
- Der Computer braucht `adb`: `sudo apt install adb` unter Debian und Ubuntu, sonst Googles Android Platform Tools.
- WLAN oder mobile Daten am Handy eingeschaltet lassen und den Computer in irgendeinem Netzwerk. Es muss nicht dasselbe sein, und das Bild läuft trotzdem über das Kabel. Ganz ohne Netzwerk USB-Tethering verwenden.
- Ein Handy mit aktivem USB-Debugging gehorcht den Computern, die du erlaubt hast. Schalte es aus, wenn du es nicht mehr brauchst.
- **iPhone und iPad:** **Persönlicher Hotspot** einschalten und das Kabel anschließen.

## Berührung, Maus oder Tippen tun nichts
- In der Host-App **Maus und Touch erlauben** und **Tippen erlauben** für das Gerät prüfen.
- Zum Tippen braucht es **Verschlüsselt** (`--encrypt`).
- Unter Linux in der Host-App **Fernsteuerung erlauben** anklicken und das Administratorpasswort eingeben. Einmal genügt. Ab dann kann jedes von dir gestartete Programm Eingaben vortäuschen. Zum Rückgängigmachen `/etc/udev/rules.d/60-commander-uinput.rules` löschen und neu starten.
- Unter Wayland mit mehreren Monitoren in den Anzeigeeinstellungen wählen, welchen Monitor der Touchscreen abdeckt, oder **Maus** nehmen.

## Das Bild ist langsam oder unscharf
- USB-Kabel oder 5-GHz-WLAN in Routernähe verwenden.
- Im **Menü** **Auflösung** oder **Bildrate** senken oder **Qualität** erhöhen, wenn das Netzwerk es erlaubt.
- **wie dieser Bildschirm** unter **Auflösung** sendet nicht mehr Pixel, als das Gerät zeigen kann.
- **Bildrate** geht bis 120, soweit der Browser und beide Bildschirme das schaffen. Die Host-App kann für jedes Gerät eine höchste Bildrate und Qualität festlegen.

## Erweitern statt spiegeln
In der Host-App **Virtuellen Monitor hinzufügen** anklicken und diesen Monitor freigeben.
- **KDE:** vorher `krfb` installieren.
- **GNOME, Sway und Hyprland:** auf den meisten Systemen ist nichts zu installieren.
- **Windows:** beim ersten Mal **Virtuelle Monitore einrichten** anklicken. Das lädt das Setup-Programm des Projekts Virtual Display Driver von GitHub und öffnet es. Dort den Treiber installieren, dann zur Host-App zurückkehren.
- **Mac und andere Desktops:** einen Monitor mit dem System oder einem Programm für virtuelle Anzeigen anlegen.

## Wo deine Daten liegen
Der Computer speichert gekoppelte Geräte und Einstellungen im Ordner `.commander` im persönlichen Ordner. Jeder Browser und jede App speichert die eigene Kopplung. Unter **Einstellungen** lassen sie sich löschen, und die Einstellungen exportieren und importieren. Kopplungen werden nie exportiert.
