# Datenschutz

Commander hat keine Konten, keine Werbung und keine Telemetrie. Die Entwickler erhalten nichts von der App.

## Was durch dein Netzwerk läuft
Bild, Ton, Berührungen und Eingaben gehen direkt zwischen Computer und Geräten. Es wird kein Server außerhalb deines Computers genutzt.

Sucht ein Gerät nach Hosts, antwortet der Computer mit Name, Port und Angabe zur Verschlüsselung. Der Computer sieht Name und Netzwerkadresse des Geräts.

Ohne Verschlüsselung (`--encrypt`) laufen PIN und Kopplungsschlüssel unverschlüsselt durch das Netzwerk.

## Was gespeichert wird
- **Computer:** gekoppelte Geräte (Name und Prüfsumme jedes Schlüssels), Zertifikat und Schlüssel sowie Fenstereinstellungen im Ordner `.commander` im persönlichen Ordner. Die Host-App speichert Anzeigeeinstellungen in ihrem Browser.
- **Gast-Browser:** Kopplungsschlüssel, Gerätename und deine Einstellungen.
- **Android-Apps:** letzte Host-Adresse, Fingerabdrücke vertrauter Zertifikate, Einstellungen und Kopplung. Nichts wird in der Cloud gesichert.

## Verbindungen ins Internet
Sie geschehen nur, wenn du sie anforderst:
- Die **Update-Prüfung** (aus, bis du sie einschaltest oder den Knopf drückst) und die Seite **Änderungen** fragen GitHub nach der Liste der Veröffentlichungen. GitHub sieht deine Netzwerkadresse.
- **Virtuelle Monitore einrichten** (Windows) lädt das Setup-Programm von Virtual Display Driver von GitHub. GitHub sieht deine Netzwerkadresse.
- **Fehler melden** öffnet ein vorausgefülltes GitHub-Issue mit Version, Art des Systems und Art des Fehlers. Nichts wird gesendet, bevor du es abschickst.
- Links zu Repository, Entwicklern und Unterstützungsseiten öffnen diese Seiten.

## Berechtigungen
- **Bildschirmaufnahme** (Computer): Der Browser fragt bei jeder Freigabe.
- **Mikrofon** (Linux, nur mit **Ton übertragen**): nimmt auf, was die Lautsprecher abspielen, nicht dein Mikrofon. Um diese Quelle zu finden, öffnet der Browser kurz das Standardmikrofon und schließt es ungenutzt.
- **Kamera** (Android): nur beim Scannen eines Kopplungscodes.
- **Benachrichtigungen** (Android): zeigen, dass eine Verbindung im Hintergrund offen bleibt.
- Android erlaubt den Apps außerdem, das Netzwerk zu nutzen, den Prozessor wach zu halten und diese Verbindung im Hintergrund zu führen.

## Löschen
**Einstellungen**, dann **Daten löschen**, entfernt, was ein Browser oder eine App speichert. Zuerst den Server stoppen. Das Löschen des Ordners `.commander` entfernt, was der Computer speichert. **Vergessen** in der Host-App beendet die Kopplung eines Geräts.
