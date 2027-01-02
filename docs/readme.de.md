<h1 align="center">TARS</h1>

<p align="center">
  <a href="https://github.com/Timexx/tars/actions/workflows/checks.yml"><img src="https://github.com/Timexx/tars/actions/workflows/checks.yml/badge.svg?branch=main" alt="Checks: ob gerade alle Tests bestehen"></a>
  <a href="https://github.com/Timexx/tars/actions/workflows/validate.yml"><img src="https://github.com/Timexx/tars/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validate: ob Home Assistant TARS als Integration annimmt"></a>
  <a href="https://github.com/Timexx/tars/releases"><img src="https://img.shields.io/badge/Version-1.4.0-c2702d?labelColor=2f363d" alt="Version 1.4.0"></a>
  <a href="#was-du-brauchst"><img src="https://img.shields.io/badge/Home_Assistant-2026.12.2%2B-18a0d8?labelColor=2f363d&logo=homeassistant&logoColor=white" alt="Braucht Home Assistant 2026.12.2 oder neuer"></a>
  <a href="../LICENSE"><img src="https://img.shields.io/badge/Lizenz-Apache_2.0-6e7781?labelColor=2f363d" alt="Lizenz: Apache 2.0"></a>
</p>

<p align="center"><b>Ein Smart Home, das schon fertig ist.</b></p>

<p align="center">
  Eine schöne Seite für alle im Haus, und die Automationen dahinter sind schon dabei. TARS läuft in Home Assistant.<br>
  Ihr seht, was zu Hause gerade passiert und was als Nächstes kommt.
</p>

<p align="center">
  <img src="pictures/de/hero.webp" width="900" alt="Zwei Ansichten von TARS am Abend. Euer Zuhause: alles auf einer Seite, mit Licht in fünf Räumen. Gästezugang: das Handy eines Gastes, nur mit dem Licht im eigenen Zimmer">
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=Timexx&repository=tars&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="TARS im Marketplace von Home Assistant öffnen"></a>
</p>

<p align="center"><a href="../README.md">English</a> · Deutsch</p>

## Warum es TARS gibt

Du kommst mit vollen Händen heim, und im Flur soll das Licht angehen. Home Assistant kann das, wie fast alles. Aber das
Einrichten ist kompliziert und kostet viel Zeit: die Automation, die Ausnahme für die Nacht, die Seite, auf der alle das
Licht bedienen. Dann kommt der nächste Raum.

Mir ging es so, und meinen Freunden auch. Deshalb habe ich eine fertige Lösung gebaut: TARS installieren, ein paar Fragen
beantworten, und euer Smart Home läuft.

<table>
  <tr><td><b>Schnell fertig</b></td><td>TARS findet eure Räume und Geräte und schlägt den Rest vor. Du änderst, was nicht passt, und startest.</td></tr>
  <tr><td><b>Automationen sind dabei</b></td><td>Licht, Wecken, Gäste, Kameras, Luft: Du schaltest ein, was du möchtest, statt es zu bauen.</td></tr>
  <tr><td><b>Schön und leicht zu verstehen</b></td><td>Eine Seite mit klaren Worten und großen Knöpfen. Du musst kein Dashboard zusammenstellen.</td></tr>
  <tr><td><b>Ihr seht, was gerade passiert</b></td><td>Wo Licht an ist, wer zu Besuch ist und was jemanden braucht.</td></tr>
  <tr><td><b>Ihr seht, was als Nächstes kommt</b></td><td>Um 21:30 wird das Licht ruhiger, um 22:45 beginnt die Nacht, um 06:15 weckt dich das Licht.</td></tr>
</table>

*Alle Bilder zeigen eine erfundene Wohnung.*

## Das ist schon dabei

<table>
  <tr><td><b>Besuch über Nacht</b></td><td>Code scannen, und das Handy hat das Licht des Zimmers. Ohne Konto, ohne App.</td></tr>
  <tr><td><b>Aufstehen</b></td><td>Das Licht im Schlafzimmer wird 20 Minuten lang langsam heller, bis es Zeit ist. Morgen ausschlafen? Ein Tipp reicht.</td></tr>
  <tr><td><b>Hände voll</b></td><td>Im Flur geht das Licht an, wenn du hereinkommst, und wieder aus, wenn niemand da ist.</td></tr>
  <tr><td><b>Durch den Tag</b></td><td>Die Lampen werden im Lauf des Tages wärmer und ruhiger. Niemand muss daran denken.</td></tr>
  <tr><td><b>Spät noch lesen</b></td><td>Du hast die Lampe selbst angemacht, also bleibt sie an: eine Stunde, bis zur Nacht oder bis zum Morgen, wie ihr mögt.</td></tr>
  <tr><td><b>Filmabend</b></td><td>Ein Tipp, und die Lampen gehen eine Gruppe nach der anderen herunter.</td></tr>
  <tr><td><b>Ihr seid verreist</b></td><td>Abends sieht es bewohnt aus, und dein Handy sagt dir, wenn sich etwas bewegt. Mit Kamera zeigt es dir auch, was.</td></tr>
</table>

Nichts davon musst du bauen. Du suchst aus, was du möchtest, und alles lässt sich einzeln ausschalten.

**[Alle Funktionen ansehen](functions.de.md)**

## Euer Zuhause, für alle, die da sind

In vielen Smart Homes gibt es eine Person, die weiß, wie alles geht. Alle anderen fragen sie oder tasten im Dunkeln nach
dem Schalter. TARS ist auch für die anderen da: für alle, die gerade kochen, und für den Besuch auf dem Schlafsofa.

Was ist an, was braucht jemanden, und was kommt heute noch. Eine Lampe heißt Lampe, eine Uhrzeit ist eine Uhrzeit, und
jeder Knopf ist groß genug für den Daumen. Auf Deutsch und Englisch, am Handy, am Tablet und am großen Bildschirm.

<p align="center">
  <img src="pictures/de/phones.webp" width="900" alt="Drei Handys am Abend. Übersicht: ein Gast, das Licht in jedem Raum und was heute noch kommt. Ein Raum: Lichtmomente, Szenen, Lampen und das Licht des ganzen Wohnzimmers. Gästezugang: Helligkeit und vier Szenen, nur für das eigene Zimmer">
</p>

Alle, die sich bei eurem Home Assistant anmelden, können sie benutzen. Ändern, wie TARS arbeitet, können nur Admins.

## Ein Bild, das mit eurem Zuhause lebt

Du kommst heim, machst Licht, und auf dem Tablet im Flur geht auch in einer kleinen Hütte ein Fenster an. Sucht euch für
die Startseite ein Bild aus, das zu euch passt. Es gibt neun, von den Bergen bis zur Lichterkette, und keines steht je
still.

<p align="center">
  <img src="pictures/de/covers.webp" width="900" alt="Alle neun Titelbilder: Berge, Meer, Wald, Dünen, Nordlicht, Offene Tür, Synapse, Tagesbogen und Lichterkette">
</p>

Jedes zeigt in Echtzeit, wie es bei euch gerade ist. Geht ein Licht an oder die Sonne unter, geht das Bild mit. Dafür
müsst ihr nichts tun.

<p align="center">
  <img src="pictures/de/covers-moments.webp" width="900" alt="Der Wald auf der Startseite zu vier Zeiten: am Nachmittag mit Sonne zwischen den Bäumen, am Abend mit Licht in der Hütte, in der Nacht mit einer Eule vor dem Mond und im Schnee mit einem Pinguin">
</p>

| Bei euch zu Hause | Im Bild |
|---|---|
| **Eine Lampe geht an** | Der Himmel nimmt etwas von ihrer Farbe an. Im Wald geht ein Fenster an, auf der Lichterkette die Birne des Raums. |
| **Die Sonne geht unter** | Auch dort wird es Abend und dann Nacht. Der Wolf heult, und über dem See tanzt das Nordlicht. |
| **Abends sind alle Lichter aus** | Das Bild wird dunkler und ruhiger. |
| **Es schneit, oder bald** | Im Wald steht ein Pinguin mit Schal, bis zu zwei Tage im Voraus. Auf dem Meer treiben Eisberge vorbei. |
| **Ihr seid verreist** | In der Landschaft steht eine Hütte, und darin ist Licht, sobald bei euch Licht an ist. |

<p align="center">
  <img src="pictures/de/covers-live.webp" width="900" alt="Ein Raum nach dem anderen bekommt Licht, und auf der Lichterkette leuchtet jeweils die Birne des Raums in derselben Farbe. Dann gehen alle Lichter aus">
</p>

Admins wählen das Bild in den Einstellungen unter **Titelbild**, und alle im Haus sehen es. Mögt ihr es schlicht, bleibt
ihr bei „Nur Licht“. Vom Schnee weiß TARS aus dem Wetterbericht in eurem Home Assistant.

## Das Licht geht aus wie im Kino

Ein Lichtmoment bringt die Lampen eines Raums nacheinander an oder herunter, jede mit ihrem eigenen Licht. Du stellst ihn
auf einem Bild deines Raums zusammen und siehst ihn dir dort zuerst an. Dann startet er mit einem Tipp, oder immer, wenn
im Raum das Licht angeht.

<p align="center">
  <img src="pictures/de/film.webp" width="900" alt="Die Seite, auf der du einen Lichtmoment zusammenstellst, auf einem Tablet. Er läuft: Erst gehen die Lampen oben herunter, dann die in der Mitte, am Ende werden die Lichtstreifen rot und blau">
</p>

## Gäste fühlen sich zu Hause

Besuch bleibt übers Wochenende. Ein Code auf deinem Handy, und das andere Handy begrüßt den Gast mit Namen und hat das
Licht im Gästezimmer: hell, gemütlich, zum Lesen, für die Nacht. Der Gast bestimmt, wann es ausgeht und wann es weckt.

Gäste sehen ihr Zimmer und die Räume, die du dazugibst, sonst nichts. Nach ein bis sechs Tagen endet das von selbst. Beim
nächsten Mal reicht ein Tipp auf den Namen. Das heißt gesicherter Gästezugang, und
[hier steht, was ihn schützt](guests.md) (auf Englisch).

<p align="center">
  <img src="pictures/de/guest-code.webp" width="900" alt="So kommt ein Gast hinein: Ihr zeigt einen Code auf eurem Handy, euer Gast scannt ihn und hat das Licht im eigenen Zimmer, ohne App und ohne Konto">
</p>

## Luft, die sich meldet

TARS sagt dir, wenn ein Raum lange zu feucht oder zu trocken ist, nicht nach jeder Dusche. Und es sagt, ob Lüften gerade
hilft, denn manchmal ist die Luft draußen feuchter.

<p align="center">
  <img src="pictures/de/climate.webp" width="900" alt="Auf dem Tablet das Klima in jedem Raum, mit dem Rat, im Bad zu lüften. Auf dem Handy das Bad: Temperatur, Feuchte, die letzten 24 Stunden und dass zehn Minuten reichen">
</p>

## Ihr seht, was sich bewegt hat

Etwas bewegt sich, und niemand ist zu Hause? Habt ihr Kameras, ist in der Meldung auf dem Handy schon das Foto, und das
Video kommt kurz darauf. Wer nachgesehen hat, hakt es ab, und auf allen Handys ist es erledigt.

Das geht mit den Kameras in eurem Home Assistant, egal von welchem Hersteller. Videos sind stumm, außer ihr wollt Ton. Das
Zimmer eines Gastes wird während des Besuchs nicht gefilmt. Ihr wählt, wer die Aufnahmen sehen darf und wie lange sie
bleiben. Und solltet ihr sie einmal für die Polizei brauchen, packt TARS alles in eine Datei.

<p align="center">
  <img src="pictures/de/cameras.webp" width="900" alt="Eine Meldung der Kamera im Flur, auf dem Tablet und am Handy: die Aufnahme, Knöpfe zum Abhaken, Exportieren und Löschen, und die Liste aller Meldungen">
</p>

## Etwas, das es nur bei euch gibt

Heute Abend muss die Tonne raus, und die Palme im Wohnzimmer braucht Wasser. TARS kann nicht alles kennen, was bei euch
zählt. Darum könnt ihr eigene Bausteine hinzufügen: eine Karte, ein Fenster mit mehr dahinter, einen Eintrag unter „Als
Nächstes“. Sie heißen **Extras**, und ihr findet sie in den Einstellungen.

| Du fragst dich | Mit Extras |
|---|---|
| **Muss ich programmieren können?** | Nein, deine KI kann es bauen. TARS hat dafür einen Text, in dem nur noch dein Wunsch fehlt. Baust du lieber selbst, gibt es eine Vorlage. |
| **Nimmt ein Update es wieder weg?** | Nein. Ein Extra liegt in einem eigenen Ordner, und kein Update von TARS fasst ihn an. |
| **Was kann es?** | Alles, was du auch kannst. Es kennt eure Räume und Geräte, schaltet Licht und schickt Meldungen. Schalte also nur ein, was du kennst. |
| **Wo sehe ich es?** | Wo du willst. Du ziehst es über oder unter eure Räume. |
| **Und wenn es einen Fehler hat?** | Dann macht nur dieses Extra Pause. Ein Tipp zeigt dir, was schiefging. |

[So baust du eins](extras.md) (auf Englisch). Auch eine Integration, die du selbst gebaut hast, kann ihre eigene Seite
mitbringen.

## Was ihr habt, bleibt

Euer Zuhause funktioniert schon, und ihr habt Zeit hineingesteckt. Darum:

- Bevor du TARS startest, wird nichts geschaltet.
- TARS zeigt, welche Automationen dieselben Lampen schalten. Es übernimmt eine nur, wenn du zu genau dieser Ja sagst. Die
  alte wird ausgeschaltet, nie gelöscht, und ein Tipp holt sie zurück.
- Was auf Rauch, Wasser, Gas oder Einbruch reagiert, bleibt an.
- Eure Räume in Home Assistant werden gelesen, nie geändert. Was du in TARS änderst, kannst du rückgängig machen.
- Entfernst du TARS, schaltet es eure Automationen wieder ein, nennt die, bei denen das nicht geht, und gibt euch eure
  Startseite zurück.

## Was TARS nicht macht

- Es ist keine Alarmanlage. Es sagt dir, dass sich etwas bewegt, aber es ruft niemanden an und öffnet nie ein Schloss.
- Es verbindet keine Geräte. Was in Home Assistant funktioniert, funktioniert in TARS.
- Es ist jung. Mach vorher eine Sicherung: TARS bietet sie dir vor dem Start an.

## Was du brauchst

- Home Assistant ab 2026.12.2, mit Lampen, die dort schon funktionieren. Philips Hue ist willkommen, aber nicht nötig.
- Für Licht bei Bewegung einen Bewegungsmelder, für die Luft einen Feuchtesensor.
- Für Meldungen die App von Home Assistant auf dem Handy.
- Für Aufnahmen eine Kamera in deinem Home Assistant. TARS filmt selbst. Nimmt auch UniFi Protect, Reolink oder Frigate
  auf, holt es sich von dort das bessere Video. Diese drei sind bisher nur mit nachgebauten Geräten getestet.
- Für Gäste eine Adresse deines Home Assistant, die von außen mit HTTPS erreichbar ist, oder Home Assistant Cloud.

## Installieren

1. Nimm den Knopf oben. Oder öffne in Home Assistant **Einstellungen**, **Marketplace**, **Über Link hinzufügen** und füge
   `https://github.com/Timexx/tars` ein. Home Assistant fragt vielleicht zuerst nach einem kostenlosen GitHub-Konto.
2. Installiere TARS. Möchte Home Assistant neu starten, mach das zuerst.
3. Füge TARS hinzu, wenn danach gefragt wird, oder später unter **Einstellungen**, **Geräte & Dienste**.
4. Öffne **TARS einrichten** in der Seitenleiste.

## Einrichten

TARS sieht sich zuerst um und schlägt Räume, Geräte und euren Tag vor. Du änderst, was nicht passt, eine Frage nach der
anderen. Zu programmieren gibt es nichts. Du kannst jederzeit aufhören und später weitermachen, auch auf einem anderen
Gerät.

<p align="center">
  <img src="pictures/de/setup-rooms.webp" width="900" alt="Die Einrichtung auf einem Tablet zeigt die Räume, die TARS gefunden hat, nach Etagen">
</p>

Sagst du lieber, was du willst, [kann deine KI alles einstellen](ai.md) (auf Englisch): Räume, euren Tag, jede Funktion,
Szenen und Lichtmomente. Du sagst „In der Küche soll das Licht schneller ausgehen“, und der Vorschlag wartet auf eurer
Übersicht. Du liest, was sich ändert, lässt weg, was du nicht willst, und sagst Ja oder Nein. Vorher passiert nichts.

## Euer Zuhause bleibt eures

- TARS läuft in eurem Home Assistant. Es hat keine Cloud, kein Konto und verfolgt niemanden.
- Aufnahmen bleiben auf der Festplatte eures Home Assistant. Deine KI sieht sie nie.
- Meldungen nehmen den Weg, auf dem die App von Home Assistant sie schickt. Ein Foto darin lädt sie direkt aus eurem Home
  Assistant.
- Deine KI erfährt nur etwas, wenn du sie um Hilfe bittest: die Namen von Räumen und Geräten und wie TARS eingestellt
  ist. Personen, Gäste und Kameras bleiben außen vor, solange du sie nicht erlaubst. Wer zu Hause ist, wer eure Gäste
  sind und was in Meldungen steht, sagt TARS ihr nie. Verbindest du sie direkt, meldest du dich dafür bei Home Assistant
  an. Mach das nur in einer App, der du vertraust, denn mit deiner Anmeldung könnte sie mehr tun, als TARS erlaubt.
- Fremde finden keine Gäste-Seite. Während sich ein Gast verbindet, gibt es eine Seite, und sie nennt keinen Namen.

## Bei jeder Änderung geprüft

Licht, das nicht angeht, nervt, und der Gästezugang muss halten. Deshalb läuft jede Änderung durch all das, bevor sie bei
euch ankommt:

- **Mehr als 4.000 Unit- und Integrationstests:** Licht, Zeiten, Nachrichten, Gäste, Kameras und die Nächte, in denen
  die Uhr umgestellt wird.
- **Ein echtes Home Assistant mit erfundenen Wohnungen.** Dort wird TARS eingerichtet, gestartet, neu gestartet und
  entfernt. Gäste kommen und gehen, Kameras filmen, und Fremde dürfen nichts finden.
- **Eine Suche nach Privatem.** Nichts kommt hinein, in dem ein Passwort, ein Schlüssel oder die Adresse eines echten
  Zuhauses steht.

Du kannst [auf GitHub zusehen](https://github.com/Timexx/tars/actions) und
[alles selbst laufen lassen](../dev/README.md) (auf Englisch).

## Fragen

<details>
<summary><b>Muss ich meine Dashboards aufgeben?</b></summary>

Nein. TARS ist eine Seite mehr. Am Ende der Einrichtung fragt es, ob es eure Startseite sein soll, und das kannst du
jederzeit ändern.
</details>

<details>
<summary><b>Ich schalte eine Lampe an der Wand. Stört das TARS?</b></summary>

Nein. Menschen gehen vor. Was jemand von Hand schaltet, bleibt so lange, wie ihr es gewählt habt, egal ob an der Wand, mit
einer Fernbedienung oder in einer anderen App.
</details>

<details>
<summary><b>Was passiert, wenn eine Lampe keinen Strom hatte?</b></summary>

Viele Lampen leuchten hell, wenn sie wieder Strom haben. Du wählst, was dann passiert: In Räumen mit Sensor macht TARS
weiter wie gewohnt, oder das Licht bleibt an.
</details>

<details>
<summary><b>Geht es ohne Internet?</b></summary>

Das Licht und die Seite zu Hause: ja. Meldungen aufs Handy und die Seite für Gäste brauchen eine Verbindung.
</details>

<details>
<summary><b>Wie werde ich es wieder los?</b></summary>

Lösche TARS zuerst unter <b>Einstellungen</b>, <b>Geräte &amp; Dienste</b>, dann entferne es im Marketplace. Eure
Automationen werden wieder eingeschaltet. Aufnahmen eurer Kameras werden nicht gelöscht: Sie liegen dann im Medienordner
unter <b>TARS recordings</b>, für alle, die sich bei eurem Home Assistant anmelden.
</details>

## Mitmachen

Die besten Ideen kommen aus dem Alltag. „Mein Vater sucht den Schalter an der falschen Stelle“ hilft genauso wie eine
fertige Lösung.

- **Etwas ist komisch oder fehlt?** [Schreib es hier auf](https://github.com/Timexx/tars/issues/new/choose), gern auf
  Deutsch. Unter <b>TARS einstellen</b>, <b>Hilfe</b> gibt es dafür einen Bericht zum Einfügen,
  [ohne Namen, Adressen und Zeiten](report.md).
- **Du hast eine Sicherheitslücke gefunden?** [Sag es uns vertraulich](../SECURITY.md).
- **Du baust gern?** [Bau ein Extra](extras.md), oder lass [deine Automationen nutzen, was TARS weiß](build.md). Zum
  Ausprobieren gibt es [eine erfundene Wohnung](../dev/README.md) (alles auf Englisch).
- **TARS macht eure Abende schöner?** Ein Stern hilft anderen, es zu finden.

TARS entsteht in der Freizeit, eine Antwort kann also ein paar Tage dauern. Es wurde mit Hilfe von KI gebaut, und ein
Mensch entscheidet, was hineinkommt.

## Lizenz

[Apache License 2.0](../LICENSE)

<p align="center">
  <a href="https://my.home-assistant.io/redirect/marketplace_repository/?owner=Timexx&repository=tars&category=integration"><img src="https://my.home-assistant.io/badges/marketplace_repository.svg" alt="TARS im Marketplace von Home Assistant öffnen"></a>
</p>
