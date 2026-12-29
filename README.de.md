<div align="center">

# 📈 EarnWatch

**Alle passiven Einnahmen an einem Ort – selbst gehostet, privat und sicher.**

[![Docker-Image](https://img.shields.io/badge/docker-ghcr.io-2496ED?logo=docker&logoColor=white)](https://github.com/kryptostar10-source/earnwatch/pkgs/container/earnwatch)
[![Umbrel](https://img.shields.io/badge/Umbrel-Community--App-5351FB)](#installation-auf-umbrel)
![Selbst gehostet](https://img.shields.io/badge/selbst%20gehostet-100%25-22c55e)
![Plattformen](https://img.shields.io/badge/Plattformen-63-f59e0b)

🌐 **[Webseite](https://kryptostar10-source.github.io/earnwatch/)** · 🇩🇪 **Deutsch** · 🇬🇧 [English](README.md)

<img src="docs/screenshots/earnwatch-desktop.jpg" alt="EarnWatch Übersicht im Stil Liquid Glass" width="100%">

</div>

EarnWatch läuft auf deinem eigenen Heimserver (Proxmox, jeder Docker-Host oder Umbrel), fragt deine Kontostände bei
Bandbreiten-Apps, GPU-Marktplätzen und Mining-Pools ab und zeigt dir, was du **heute, diese Woche, diesen Monat und dieses Jahr**
verdienst – am PC, auf dem iPhone und unterwegs über Tailscale. Deine Zugangsdaten verlassen nie deinen Server und
werden verschlüsselt gespeichert.

> Alle Bilder zeigen **Beispieldaten**.

---

## ✨ Das kann EarnWatch

<table>
<tr>
<td width="50%" valign="top">

**💰 Einnahmen auf einen Blick**<br>
Heute / Woche / Monat / Jahr, live mitlaufendes Guthaben, gestapeltes Tagesdiagramm und Anteile je Plattform.
Auszahlungen werden automatisch erkannt. Die Prognose sagt, wo der Monat landet und wann die nächste Auszahlung kommt.

**🧩 63 Plattformen zur Auswahl**<br>
Aussuchen, Häkchen setzen, fertig – mit Suche und vier Gruppen. 54 liest EarnWatch selbst ab, bei den übrigen trägst
du den Stand ein.

**⛏️ Mining und GPU**<br>
Miner online, Hashrate und Guthaben je Pool, dazu vermietete Grafikkarten. Die Karten sind nur da, solange etwas läuft.

**🖥️ Deine Rechner live**<br>
Kleine Agenten für **Windows, Linux und Raspberry Pi** melden CPU, RAM, Netzwerk, Stromverbrauch und welche
Verdienst-Apps laufen – jede Sekunde, unterschrieben, auch aus anderen Netzen über Tailscale.

</td>
<td width="50%" valign="top">

**⚡ Strom gegen Einnahmen**<br>
Watt live, kWh pro Tag, Kosten zu deinem Strompreis – für jeden Rechner und für alle zusammen, mit dem, was nach
Abzug vom Verdienst übrig bleibt.

**🎨 Sechs Stile**<br>
Liquid Glass, Dot, Frost, Peach, Folio und ein Desktop wie macOS mit Dock. Dazu eine Auswahl mit Fotos,
animierten Hintergründen und deinem eigenen Bild. Hell und dunkel.

**🔒 Sicher von Anfang an**<br>
2FA oder Face ID / Passkey, verschlüsselte Zugänge, strenge Sicherheits-Header, unterschriebene Agenten,
Nur-Lese-Spiegel für einen zweiten Server, nächtliche Backups.

</td>
</tr>
</table>

<div align="center">
<img src="docs/screenshots/earnwatch-iphone.jpg" alt="EarnWatch auf dem iPhone: Übersicht, Plattform-Seite und Rechner-Seite" width="100%">
</div>

---

## Inhalt

1. [Unterstützte Plattformen](#unterstützte-plattformen)
2. [Was du brauchst](#was-du-brauchst)
3. [Installation auf Umbrel](#installation-auf-umbrel)
4. [Installation Schritt für Schritt](#installation-schritt-für-schritt)
5. [Erste Anmeldung](#erste-anmeldung)
6. [Plattformen hinzufügen](#plattformen-hinzufügen)
7. [Prognose, Mining und GPU](#prognose-mining-und-gpu)
8. [Rechner überwachen](#rechner-überwachen)
9. [Stil auswählen](#stil-auswählen)
10. [Als Programm für Windows & Mac](#als-programm-für-windows--mac)
11. [Aufs iPhone holen](#aufs-iphone-holen)
12. [Von unterwegs über Tailscale](#von-unterwegs-über-tailscale)
13. [Benachrichtigungen aufs Handy](#benachrichtigungen-aufs-handy)
14. [Updates & Backups](#updates--backups)
15. [Hilfe bei Problemen](#hilfe-bei-problemen)
16. [Sicherheit](#sicherheit)
17. [Aufbau des Projekts](#aufbau-des-projekts)
18. [Lizenz](#lizenz)

---

## Unterstützte Plattformen

**Diese 54 liest EarnWatch selbst ab:**

| | Plattform | Was EarnWatch braucht |
|---|---|---|
| 🌐 | **Honeygain** (+ JumpTask), **Earn.fm**, **Repocket**, **ProxyBase** | E-Mail + Passwort |
| 🌐 | **Pawns.app** ¹ | E-Mail + Passwort |
| 🌐 | **Bitping** | E-Mail + Passwort (oder Token) |
| 🌐 | **EarnApp** | Browser-Cookie `oauth-refresh-token` |
| 🌐 | **IdlePay** | Browser-Sitzung („Als cURL kopieren“) |
| 🌐 | **Traffmonetizer** | `authToken` aus dem Browser |
| 🌐 | **PacketStream** | Browser-Cookie `auth` |
| 🌐 | **ProxyRack** | API-Schlüssel |
| 🌐 | **URnetwork** | E-Mail + Passwort, API-Schlüssel oder Wallet-Adresse |
| 🌐 | **Storj** | IP-Adresse deines Nodes |
| 🌐 | **MystNodes**, **Sia** (hostd) | IP-Adresse und Passwort deines Nodes |
| 🌐 | **Anyone Protocol** | Fingerabdruck des Relays |
| 🧩 | **Wipter** | E-Mail + Passwort |
| 🧩 | **eBesucher** | Benutzername + API-Schlüssel |
| 🧩 | **Grass**, **Teneo Protocol** | Token aus dem Browser |
| 🧩 | **Bytelixir** | Browser-Cookie `remember_web_…` |
| 🧩 | **Theta Edge Node**, **Helium**, **Nodle**, **Sentinel dVPN** | Nur Wallet-Adresse |
| 🎮 | **Vast.ai**, **Clore.ai** | API-Schlüssel |
| 🎮 | **Salad** | Browser-Cookie `auth` |
| 🎮 | **Flux**, **Golem Network**, **io.net**, **Nosana** | Nur Wallet-Adresse |
| ⛏️ | **Duino-Coin** | Nur Benutzername |
| ⛏️ | **unMineable** | Coin + Wallet-Adresse |
| ⛏️ | **DigiByte** (HMPool), **SupportXMR**, **XMRig** (MoneroOcean), **OCEAN**, **2Miners** (Ethereum Classic), **HeroMiners** (Kaspa), **SRBMiner** (Pearl) | Nur Wallet-Adresse |
| ⛏️ | **Kryptex** mit zwölf Pools: Monero, Tari (RandomX und Cuckaroo29), Ethereum Classic, Ravencoin, Ergo, Conflux, Nexa, Pearl, Quai, Quantus, Xelis | Nur Wallet-Adresse |

**Bei diesen 9 trägst du den Stand selbst ein**, weil es keine brauchbare Schnittstelle gibt:

- 🌐 ProxyLite, ProxyBase Markets
- 🧩 Bytebenefit, Dawn Internet, Deeper Network, PassiveApp, Spide, Titan Network, UpRock

🌐 = Bandwidth Sharing · 🧩 = Browser, Apps & Nodes · 🎮 = GPU-Leistung · ⛏️ = Crypto-Mining

¹ Das Teilen der Internetleitung hat Pawns laut [eigener Webseite](https://pawns.app/llm-info) eingestellt. Umfragen und Spiele gibt es dort weiter.

Welche Dienste zur Auswahl stehen, richtet sich nach der Liste der aktiven Dienste von
[CashPilot](https://github.com/GeiserX/CashPilot). Die Abrufe und Texte in EarnWatch sind eigene.
EarnWatch ist mit keiner dieser Plattformen verbunden.

---

## Was du brauchst

- Einen Server mit **Linux und Docker**, z. B. eine **Ubuntu- oder Debian-VM auf Proxmox**
  (eine VM ist einfacher als ein LXC-Container)
- Eine **freie IP-Adresse** in deinem Heimnetz für EarnWatch, die dein Router nicht automatisch vergibt
  (z. B. `192.168.178.250`)
- Zugang zum Terminal des Servers als **root** bzw. mit `sudo`

**Docker ist noch nicht installiert?** Auf Ubuntu/Debian geht das mit einem Befehl:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

Prüfen: `sudo docker compose version` sollte eine Versionsnummer anzeigen.

---

## Installation auf Umbrel

EarnWatch gibt es auch als App für **umbrelOS**, über einen eigenen Community App Store.

1. In Umbrel den **App Store** öffnen → oben rechts auf **„⋯“** → **Community App Stores**.
2. Diesen Link einfügen und auf **Add** klicken:
   ```
   https://github.com/kryptostar10-source/earnwatch
   ```
3. Den neuen **„Kryptostar App Store“** öffnen → **EarnWatch** → **Install**.
4. EarnWatch auf dem Umbrel-Startbildschirm öffnen und dein Konto anlegen (kein Einrichtungs-Token nötig –
   Umbrels Login schützt die App schon).

Weiter geht es mit [Plattformen hinzufügen](#plattformen-hinzufügen).

**Unterschiede zur Server-Version:** Updates und Backups übernimmt Umbrel. Die Earn-App-Container, die LAN-Sperre
und der Container-Wächter sind nicht dabei (Earn-Apps, falls vorhanden, direkt aus dem Umbrel App Store installieren).
Face ID / Passkeys brauchen HTTPS und gehen deshalb über Umbrels lokale Adresse nicht. Für den Zugriff von unterwegs
die Tailscale-App aus dem Umbrel App Store nehmen. Läuft auf Umbrel Home und Raspberry Pi (Intel/AMD und ARM).

---

## Installation Schritt für Schritt

### 1. Herunterladen

Im Terminal des Servers:

```bash
sudo apt install -y git
sudo git clone https://github.com/kryptostar10-source/earnwatch.git /opt/earnwatch
cd /opt/earnwatch
```

### 2. Installation starten

```bash
sudo bash install.sh
```

Das Skript stellt dir ein paar Fragen. Bei allem, was in eckigen Klammern **groß** geschrieben ist,
reicht **Enter** (`[J/n]` = Enter heißt Ja, `[j/N]` = Enter heißt Nein).

| Frage | Was du machst |
|---|---|
| **Erkanntes Netzwerk … Stimmt das?** | Meist einfach **Enter** |
| **Freie IP für EarnWatch** | Eine freie Adresse eintippen, z. B. `192.168.178.250`. Das Skript prüft, ob sie wirklich frei ist |
| **Fernzugriff über Tailscale einrichten?** | **j**, wenn du EarnWatch auch unterwegs nutzen willst (siehe [Tailscale](#von-unterwegs-über-tailscale)), sonst Enter |
| **Earn-Apps als Container mitlaufen lassen?** | **j**, wenn Honeygain, EarnApp, Pawns oder Earn.fm auf dem Server Geld verdienen sollen. Danach je App fragen, E-Mail/Passwort eingeben |
| **LAN-Sperre einrichten?** | **Enter** (empfohlen): Die Earn-Apps kommen dann nicht an dein Heimnetz |
| **Nächtliches Backup?** | **Enter** |
| **Sonntags automatisch aktualisieren?** | **Enter** |
| **Container-Wächter?** | **Enter** |

> Läuft eine App wie Honeygain schon auf deinem PC, lass sie auf dem Server weg:
> Honeygain und Pawns bezahlen **nur ein Gerät pro Internetanschluss**.

### 3. Fertig

Am Ende zeigt das Skript zum Beispiel:

```
Fertig!
  Öffne von PC/Handy:   https://192.168.178.250   (Zertifikatswarnung einmal bestätigen)
  Einrichtungs-Token:   Xy7…
```

Den **Einrichtungs-Token** brauchst du gleich für die erste Anmeldung. Er steht auch in `/opt/earnwatch/.env`.

> **Wichtig:** Vom Server selbst ist die neue IP nicht erreichbar – das ist bei dieser Netzwerk-Art normal.
> Öffne EarnWatch vom **PC oder Handy** aus.

---

## Erste Anmeldung

1. Am PC im Browser `https://<deine EarnWatch-IP>` öffnen.
2. Die **Zertifikatswarnung** einmal bestätigen („Erweitert“ → „Weiter zu …“). Das Zertifikat ist selbst
   erstellt, das ist im Heimnetz normal. Wie du die Warnung dauerhaft loswirst, steht unter [Sicherheit](#sicherheit).
3. **Einrichtungs-Token** eingeben, Benutzername und Passwort (mindestens 12 Zeichen) festlegen.
4. Empfohlen: Unter **Einstellungen → Zwei-Faktor-Anmeldung → Mit QR-Code einrichten** 2FA einschalten
   (Google/Microsoft Authenticator, Aegis, 2FAS …). Die 8 Wiederherstellungscodes gut aufbewahren.

---

## Plattformen hinzufügen

1. Links in der Seitenleiste auf **Plattform hinzufügen** klicken (am Handy oben auf das **+**, im Stil Desktop auf das
   **+** im Dock).
2. Eine der vier Gruppen wählen oder nach Name oder Coin suchen, zum Beispiel „Monero“.
3. **Häkchen setzen.** Die Plattform hat sofort eine eigene Seite: **Seite öffnen**, Zugang eintragen, **Speichern**.

EarnWatch ruft gleich zum ersten Mal ab und danach von selbst (Standard: stündlich). Nimmst du das Häkchen weg,
verschwindet die Plattform wieder. Was EarnWatch schon gemessen hat, bleibt gespeichert.

<img src="docs/screenshots/earnwatch-plattformen.jpg" alt="Plattform hinzufügen: Suche, vier Gruppen und Plattformen mit Häkchen" width="100%">

<details>
<summary><b>Honeygain, Pawns.app, Earn.fm, Repocket</b> – E-Mail und Passwort</summary>

Einfach E-Mail und Passwort wie auf der Webseite eintragen.

Meldest du dich dort mit **Google oder Apple** an, hast du kein eigenes Passwort. Setz dir eins:
- Honeygain: auf dashboard.honeygain.com abmelden → „Passwort vergessen“ → neues Passwort setzen
- Pawns: auf dashboard.pawns.app in den Einstellungen ein Passwort festlegen
- Repocket: auf app.repocket.com ein Passwort setzen

Honeygain JumpTask braucht nichts Eigenes – es nutzt automatisch den Honeygain-Zugang.
</details>

<details>
<summary><b>EarnApp</b> – Cookie aus dem Browser</summary>

1. Am PC auf **earnapp.com** einloggen.
2. **F12** drücken → Reiter **Anwendung** (Application) → links **Cookies** → `https://earnapp.com`.
3. Den Wert von **`oauth-refresh-token`** kopieren und in EarnWatch einfügen.
</details>

<details>
<summary><b>Grass</b> – Token aus dem Browser</summary>

1. Am PC auf **app.grass.io** einloggen.
2. **F12** → **Anwendung** → **Lokaler Speicher** → `https://app.grass.io`.
3. Den Wert von **`accessToken`** (manchmal `token`) kopieren.

EarnWatch warnt dich 3 Tage bevor dieser Token abläuft.
</details>

<details>
<summary><b>Bytelixir</b> – Cookie aus dem Browser (auch mit 2FA)</summary>

1. Auf **dash.bytelixir.com** abmelden und **mit Haken bei „Remember Me“** neu anmelden
   (inklusive 2FA-Code, falls aktiv).
2. **F12** → **Anwendung** → **Cookies** → `https://dash.bytelixir.com`.
3. Kopieren:
   - **`remember_web_…`** (langer Name, Pflicht – hält etwa ein Jahr)
   - `bytelixir_session`
   - `XSRF-TOKEN` (optional)

Gibt es kein `remember_web_…`, hast du ohne den Haken angemeldet.
</details>

<details>
<summary><b>Traffmonetizer, PacketStream, ProxyRack, Salad</b> – Wert aus dem Browser</summary>

Die Schritte stehen jeweils auf der Seite der Plattform. Solche Sitzungen laufen nach einiger Zeit ab. EarnWatch meldet
das, dann kopierst du den Wert neu.
</details>

<details>
<summary><b>Storj, MystNodes, Sia</b> – dein eigener Node im Heimnetz</summary>

EarnWatch fragt deinen Node direkt, ohne Umweg über das Internet: **Storj** auf Port 14002, **MystNodes** auf Port 4449,
**Sia** (hostd) auf Port 9980.
Trag die IP-Adresse des Geräts ein, auf dem der Node läuft, zum Beispiel `192.168.1.50`. Läuft er in Docker, muss der
Port freigegeben sein (`-p 14002:14002`). Erlaubt sind nur Adressen aus dem Heimnetz und von Tailscale.
</details>

<details>
<summary><b>Wipter, URnetwork, eBesucher</b></summary>

- **Wipter:** E-Mail und Passwort wie in der Wipter-App.
- **URnetwork:** E-Mail und Passwort wie in der App. Oder nur die Bittensor-Adresse der Wallet, die du dort für Auszahlungen
  verbunden hast. URnetwork rechnet einmal pro Woche ab und bezahlt in SN25.
- **eBesucher:** im Mitgliederbereich unter Benutzername → **API** die Schnittstelle einschalten, dann Benutzername und
  API-Schlüssel eintragen. eBesucher nennt darüber nur den Verdienst, keinen Kontostand. EarnWatch zeigt darum die BTP des
  laufenden Monats.
</details>

<details>
<summary><b>Helium, Nosana, Golem und andere</b> – nur die Wallet-Adresse</summary>

Bei Helium, Nodle, Sentinel, Flux, Golem, io.net und Nosana landet die Belohnung in deiner Wallet. Ihr Stand ist öffentlich,
darum reicht die Adresse. Nimm am besten eine Wallet, auf der nur die Belohnungen ankommen: Alles, was dort eingeht, zählt als
Einnahme. Trag nie den privaten Schlüssel oder die Wiederherstellungswörter ein – EarnWatch braucht sie nicht.
</details>

<details>
<summary><b>Plattformen von Hand</b> und <b>Duino-Coin</b></summary>

- **Von Hand** (ProxyLite, UpRock, Titan …): Den Kontostand trägst du auf der Übersicht oder auf der Seite der Plattform
  selbst ein. Bei Dollar-Plattformen geht auch ein Betrag in Euro, wenn du **€** dahinter schreibst. Das geht auch bei
  Plattformen wie Wipter oder Helium, solange du dort keinen Zugang gespeichert hast.
- **Duino-Coin** braucht nur deinen **Benutzernamen** – die Kontostände sind öffentlich. Deine Miner (z. B. ESP32) stehen
  auf einer [eigenen Seite](#duino-coin).
</details>

<details>
<summary><b>Bitping, IdlePay</b></summary>

- **Bitping:** E-Mail und Passwort von app.bitping.com. Bei 2FA oder Google-Anmeldung stattdessen das Token einfügen.
- **IdlePay** verlangt beim Anmelden eine Sicherheitsprüfung (Captcha). Darum nutzt EarnWatch deine Browser-Sitzung:
  auf app.idlepay.io anmelden → **F12** → **Netzwerk** → neu laden → Rechtsklick auf den Eintrag `overview` →
  **Kopieren → Als cURL kopieren (bash)** → alles in EarnWatch einfügen. Wie ein Passwort behandeln.
</details>

<details>
<summary><b>Mining-Pools</b> – nur die Wallet-Adresse</summary>

- **DigiByte:** deine DGB-Wallet-Adresse von digi.hmpool.io – die Daten sind öffentlich, kein Passwort nötig.
- **unMineable:** der Coin (z. B. SHIB, DOGE) und deine Wallet-Adresse, genau wie im Miner
  (`COIN:ADRESSE.WORKER`). Die ganze Miner-Zeile einfügen geht auch.
- **SupportXMR, MoneroOcean, OCEAN, 2Miners, HeroMiners:** die Adresse, mit der du dort minst.
- **Kryptex:** geht, wenn du auf deine Wallet-Adresse minst. Für Kryptex-Konten (E-Mail) gibt es keine öffentliche Abfrage.
</details>

<details>
<summary><b>Vast.ai, Clore.ai</b> – API-Schlüssel</summary>

Den Schlüssel legst du bei cloud.vast.ai unter „Keys“ an, bei clore.ai in deinem Konto unter „API“. Bei Vast.ai reicht
ein eingeschränkter Schlüssel, der nur lesen darf. EarnWatch zeigt auch, wie viele deiner GPUs gerade vermietet sind.
</details>

> Tageseinnahmen entstehen aus dem Unterschied zwischen zwei Abrufen. Das Diagramm füllt sich deshalb
> in den ersten Stunden. Honeygain bringt seine letzten 30 Tage gleich mit.

---

## Prognose, Mining und GPU

**Prognose:** Für jede Plattform einzeln rechnet EarnWatch aus, was bis zum Monatsende noch dazukommt. Neue Tage zählen
mehr als alte, starke und schwache Wochentage werden berücksichtigt, ein einmaliger Bonus zählt kaum. Kommt von
einer Plattform nichts mehr, sinkt die Erwartung. Die Karte zeigt den Monat Tag für Tag, die Spanne, in der er meistens
landet, die nächsten 30 Tage, was nach dem Strom übrig bleibt, und wann die nächsten Auszahlungen fällig werden.

**Crypto-Mining und GPU:** Zwei eigene Karten zeigen je Pool Miner online, Hashrate und Guthaben und bei Vast.ai und
Clore.ai die vermieteten GPUs. Läuft nichts, verschwinden sie nach zwei Stunden von selbst (vermietete GPUs nach zwei Tagen).

<img src="docs/screenshots/earnwatch-prognose.jpg" alt="Karten Prognose, Strom, Crypto-Mining und GPU" width="820">

### Duino-Coin

Ein Tipp auf das Duino-Coin-Banner öffnet eine eigene Seite. Dort liegt jeder Miner als kleines Board auf einer Platine. Bei jedem
angenommenen Share leuchtet seine Lampe, ein Lichtpunkt läuft über die Leiterbahn zum Chip und das Guthaben zählt weiter.
Meldet sich ein Miner nicht mehr, steht es ganz oben und sein Board ist rot umrandet.

<img src="docs/screenshots/earnwatch-duino-coin.jpg" alt="Duino-Coin-Seite: Platine mit sieben ESP32 und einem Prozessor, in der Mitte der Chip mit dem Guthaben" width="100%">

Darunter stehen der Verdienst im Vergleich zum Zeitraum davor (bis zur gleichen Uhrzeit), jeder Miner mit Hashrate, Shares, Ping
und Ertrag, der Verlauf des Guthabens, ein Kalender, deine Überweisungen und Zahlen zum ganzen Duino-Coin-Netz. Überweisungen
zählen dabei weder als Einnahme noch als Verlust. **Ertrag** heißt: Duino-Coin zahlt für jeden weiteren Miner der gleichen Art
etwas weniger, der erste bekommt 100 %. Solange die Seite offen ist, fragt EarnWatch alle fünf Sekunden nach.

---

## Rechner überwachen

**Einstellungen → Rechner:** Namen eingeben, **Windows, Linux oder Raspberry Pi** wählen und
**Rechner hinzufügen** klicken. EarnWatch zeigt einen Befehl, der nur einmal angezeigt wird:

- **Windows:** in eine normale PowerShell einfügen (keine Admin-Rechte nötig). Der Agent startet mit Windows und läuft unsichtbar.
- **Linux / Raspberry Pi:** ins Terminal einfügen (auch per SSH) und einmal das `sudo`-Passwort eingeben. Es wird ein
  kleiner systemd-Dienst eingerichtet, der als eigener Benutzer ohne Sonderrechte läuft und nur `python3` braucht.

Danach meldet der Rechner jede Sekunde CPU, RAM, Download/Upload, Strom und die laufenden Verdienst-Apps.
Jeder Rechner hat einen eigenen Schlüssel, jede Meldung ist unterschrieben. Gibt es ein neues Mess-Programm, zeigt die
Seite des Rechners den Befehl zum Aktualisieren an. Welche Apps erkannt werden, steht unten auf derselben Seite;
Browser-Erweiterungen, Handy-Apps und eigene Geräte (z. B. Helium) haben auf dem PC kein Programm und fehlen dort.

**Rechner in einem anderen Netz?** Er muss EarnWatch nur *erreichen*. Tailscale auf dem Rechner und dem Server
installieren und beim Hinzufügen im Feld „Adresse“ die Tailscale-Adresse des Servers eintragen (z. B. `http://100.x.y.z:8080`).

### Stromverbrauch: gemessen oder geschätzt

Auf der Seite des Rechners steht, woher der Wert kommt:

| Rechner | Woher der Wert kommt |
|---|---|
| Windows 11 | Meist direkt von Windows, nichts einzustellen |
| Windows 10, und überall wo „geschätzt“ steht | Aus **HWiNFO** (siehe unten) |
| Linux mit Intel- oder AMD-Prozessor | Direkt vom Prozessor |
| Raspberry Pi, virtuelle Maschinen | Geschätzt aus der CPU-Last |

**Werte aus HWiNFO übernehmen** – einmal einstellen, die kostenlose Version genügt:

1. HWiNFO öffnen, **Nur Sensoren** (Sensors-only) anhaken. Unter **Einstellungen** (Settings) **Auto-Start** anhaken, dann starten.
2. Unten im Sensorfenster auf das Zahnrad **Sensoren konfigurieren** (Configure Sensors) klicken, Reiter **HWiNFO-Gadget** öffnen.
3. Oben die Berichterstellung im Gadget aktivieren (**Enable reporting to Gadget**).
4. In der Liste **CPU-Gesamt-Leistungsaufnahme** (CPU Package Power) anklicken und **Wert zum Gadget melden**
   (Report value in Gadget) anhaken. Hat der PC eine eigene Grafikkarte, dasselbe mit **GPU Power**. Dann **OK**.

HWiNFO muss dafür laufen, das Fenster kannst du minimieren. Die Alternative „Shared Memory Support“ erkennt EarnWatch auch,
sie schaltet sich in der kostenlosen Version aber nach 12 Stunden ab.

Gemessen werden Prozessor und Grafikkarte. Für Mainboard, RAM, SSD und Netzteil kommt ein fester Zuschlag dazu, den du auf der
Seite des Rechners änderst. Bei geschätzten Werten trägst du dort Leerlauf- und Volllast-Watt ein. Beides lässt sich mit einer
Messsteckdose einmal ablesen.

**Alle zusammen:** Die Karte „Strom“ auf der Übersicht zeigt, wie viel Watt alle Rechner gerade brauchen, dazu Verbrauch
und Kosten für Heute, Woche und Monat (ab dem zweiten Monat auch gesamt) und was davon nach Abzug vom Verdienst übrig
bleibt. Den Strompreis änderst du auf der Seite eines Rechners. Wird ein Rechner gelöscht, bleibt sein Verbrauch in der
Summe erhalten.

<img src="docs/screenshots/earnwatch-strom.jpg" alt="Karte „Strom“: Watt aller Rechner, Verbrauch, Kosten und was übrig bleibt" width="520">

---

## Stil auswählen

**Einstellungen → Allgemein**

- **Stil:** Liquid Glass, Dot, Frost, Peach, Folio oder Desktop (wie macOS, mit Dock)
- **Design (hell/dunkel):** automatisch wie dein iPhone/PC, immer hell oder immer dunkel
  (Frost und Peach sind immer hell)
- **Währung:** Dollar oder Euro (Kurs kommt täglich automatisch von der Europäischen Zentralbank)

Auf **Speichern** drücken – die Seite stellt sofort um.

**Hintergrund aussuchen (Folio und Desktop):** im Dock auf **Hintergrund** tippen oder unter *Einstellungen → Hintergrund*
öffnen. Antippen reicht: Das Bild erscheint sofort in voller Größe und ist gespeichert. Mit den Pfeiltasten blätterst du
weiter. Zur Auswahl stehen Fotos, animierte Bilder, 3D-Bilder, Farbverläufe und dein eigenes Bild. Auf dem Handy und bei
„Bewegung reduzieren“ stehen die animierten Hintergründe still, das schont den Akku.
Woher die Fotos kommen, steht unter dem Bild und in [app/walls/QUELLEN.md](app/walls/QUELLEN.md).

<img src="docs/screenshots/earnwatch-hintergrund.jpg" alt="Hintergrund aussuchen: Polarlicht in voller Größe, darunter alle Bilder zur Auswahl" width="100%">

**Großer Monitor (z. B. 32 Zoll):** Ab 1800 Pixel Fensterbreite nutzt die Übersicht automatisch die ganze Breite.
Oben stehen Guthaben, Einnahmen und Heute/Woche/Monat/Jahr nebeneinander, darunter Diagramm und letzte Aktivität,
weiter unten Mining und „Dein Jahr“ sowie die beiden Tabellen nebeneinander. Bei 4K ohne Skalierung (3840 Pixel)
wird alles 1,5-fach dargestellt, damit die Schrift lesbar bleibt. Die übrigen Seiten stehen mittig.
Fenster einfach maximieren oder im Browser mit **F11** auf Vollbild schalten.

---

## Als Programm für Windows & Mac

EarnWatch gibt es auch als eigenes Programm mit Symbol – ohne Browser, in einem eigenen Fenster.

**Installieren ohne Warnmeldung (empfohlen)** – einen Befehl kopieren und einfügen. Derselbe Befehl
aktualisiert später auf die neueste Version.

**Mac** – Programm **Terminal** öffnen:

```bash
curl -fsSL https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-mac.sh | bash
```

**Windows** – **PowerShell** öffnen (Startmenü → „PowerShell“):

```powershell
irm https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-windows.ps1 | iex
```

Die Skripte laden die neueste Version aus den [GitHub-Releases](https://github.com/kryptostar10-source/earnwatch/releases/latest), prüfen die Prüfsumme (SHA-256) und
installieren nur für deinen Benutzer – ohne Administrator-Passwort. Stimmt die Prüfsumme nicht, wird nichts installiert.

Beim ersten Start gibst du die Adresse ein, unter der du EarnWatch sonst im Browser öffnest (z. B.
`http://192.168.2.50:8090` oder deine Tailscale-Adresse). Fragt der Mac, ob EarnWatch **Geräte im lokalen Netzwerk**
finden darf: **Erlauben**. Die Adresse änderst du später im Menü **EarnWatch → Adresse ändern**. Die App speichert
nur die Adresse, kein Passwort.

<details>
<summary>Lieber selbst herunterladen? (mit Warnmeldung beim ersten Öffnen)</summary>

Auf der [Release-Seite](https://github.com/kryptostar10-source/earnwatch/releases/latest) gibt es `EarnWatch_…_x64-setup.exe` (Windows) und `EarnWatch_…_universal.dmg` (Mac).
Weil die App kein kostenpflichtiges Zertifikat von Microsoft/Apple hat, warnen die Systeme dann einmal:

- **Windows** („Der Computer wurde durch Windows geschützt“): **Weitere Informationen → Trotzdem ausführen**.
- **Mac** („Apple konnte nicht überprüfen …“): **Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen**,
  oder einmal im Terminal `xattr -cr /Applications/EarnWatch.app`.

</details>

Die Anmeldung mit Face ID/Passkey klappt im Programm nicht überall – Benutzername und Passwort gehen immer.

---

## Aufs iPhone holen

EarnWatch lässt sich wie eine App auf den Home-Bildschirm legen:

1. Seite in **Safari** öffnen.
2. Teilen-Knopf → **„Zum Home-Bildschirm“**.
3. Beim Login den Haken **„Auf diesem Gerät angemeldet bleiben“** lassen. Dann bleibst du angemeldet, solange du
   EarnWatch mindestens alle 90 Tage öffnest.

Handy, Mac und Windows-PC können gleichzeitig angemeldet sein. Unter **Einstellungen → Angemeldete Geräte** siehst du alle und
meldest einzelne ab. Ein neues Passwort meldet alle Geräte ab. Öffne EarnWatch auf einem Gerät immer über dieselbe Adresse:
Für jede Adresse (IP, Tailscale-Name) merkt sich der Browser eine eigene Anmeldung.

**Face ID statt Passwort:** Einstellungen → **Face ID / Passkey** → Passwort eingeben → „Passkey hinzufügen“.
Danach auf der Login-Seite „Mit Face ID anmelden“. Das geht nur über die **Tailscale-Adresse** (…ts.net),
nicht über die IP.

**Widget auf dem Home-Bildschirm:** Einstellungen → **iPhone-Widget** → „Widget einrichten“ (am besten über die
Tailscale-Adresse). Das angezeigte Skript in die kostenlose App **Scriptable** kopieren. Der Schlüssel darf nur
Summen lesen und lässt sich jederzeit löschen.

---

## Von unterwegs über Tailscale

Mit Tailscale erreichst du **nur EarnWatch** von unterwegs – mit echtem Zertifikat, ohne Portfreigabe im Router.
Dein restliches Heimnetz bleibt unsichtbar, aus dem offenen Internet ist die Seite nicht erreichbar.

1. Kostenloses Konto auf **login.tailscale.com** anlegen.
2. Auf **login.tailscale.com/admin/dns** **MagicDNS** und **HTTPS Certificates** einschalten.
3. Auf **login.tailscale.com/admin/settings/keys** → **„Generate auth key“** → Schlüssel kopieren.
4. Auf dem Server `sudo bash /opt/earnwatch/install.sh` → bei „Tailscale“ **j** → Schlüssel einfügen
   (man sieht beim Einfügen keine Zeichen, das ist normal) → Rest mit Enter.
5. Tailscale-App aufs iPhone, mit demselben Konto anmelden.

Am Ende zeigt das Skript deine Adresse, z. B. `https://earnwatch.tail1234.ts.net`.

> **Tipp:** In der Tailscale-Verwaltung beim Gerät „earnwatch“ unter „…“ **Disable key expiry** wählen,
> sonst musst du es nach 180 Tagen neu anmelden.

---

## Benachrichtigungen aufs Handy

**Einstellungen → Benachrichtigungen aufs Handy**

1. App **ntfy** aus dem App Store installieren (kostenlos, ohne Anmeldung – nicht verwechseln mit ähnlich
   klingenden Apps).
2. In EarnWatch das vorgeschlagene **Thema** speichern.
3. In der ntfy-App auf **„+“** → genau dieses Thema abonnieren.
4. In EarnWatch **„Test senden“** drücken.

Alternativ oder zusätzlich geht **Telegram** (Bot-Token + Chat-ID).

Gemeldet wird (einzeln abschaltbar):
💰 Auszahlung möglich · ⚠️ Abruf fehlgeschlagen · 📴 Gerät/Miner offline · 🔐 neue Anmeldung ·
🔑 Sicherheits-Änderungen · 📊 Tageszusammenfassung · 🏅 neuer Erfolg · 🐳 Container abgestürzt · ⏳ Login läuft bald ab

> Das ntfy-Thema ist wie ein Passwort: Wer es kennt, kann mitlesen.

---

## Updates & Backups

**Aktualisieren** (holt die neueste Version und Sicherheits-Updates):

```bash
cd /opt/earnwatch && sudo git pull && sudo docker compose up -d --build
```

Hast du bei der Installation „Sonntags automatisch aktualisieren“ gewählt, passiert das von selbst.
Nach größeren Updates einmal `sudo bash install.sh` ausführen (alles mit Enter) – dann werden auch neue
Hintergrund-Dienste eingerichtet. Deine Daten und Einstellungen bleiben immer erhalten.

**Backups** laufen jede Nacht um 3:30 nach `/var/backups/earnwatch` (die letzten 7 bleiben):

```bash
sudo bash /opt/earnwatch/backup.sh                 # Backup jetzt
sudo bash /opt/earnwatch/restore.sh                # vorhandene Backups anzeigen
sudo bash /opt/earnwatch/restore.sh <datei>        # wiederherstellen
systemctl list-timers 'earnwatch-*'                # wann läuft was
```

Kopier ab und zu ein Backup auf einen anderen Rechner oder USB-Stick. Es enthält den Schlüssel zu deinen
gespeicherten Zugangsdaten – also sicher aufbewahren.

---

## Hilfe bei Problemen

<details>
<summary><b>Die Seite lädt nicht</b></summary>

- Vom **PC oder Handy** öffnen, nicht vom Server selbst.
- In Proxmox bei der VM unter *Hardware → Netzwerkkarte* die **Firewall** ausschalten
  (EarnWatch nutzt eine zusätzliche MAC-Adresse).
- Läuft alles? `cd /opt/earnwatch && sudo docker compose ps`
</details>

<details>
<summary><b>Ein Container steht auf „Restarting“</b> (Honeygain, Pawns …)</summary>

Log ansehen:

```bash
sudo docker logs --tail 20 honeygain
```

- `not_valid_login_credentials` → E-Mail oder Passwort falsch. Neu eintragen (prüft die Daten direkt beim Anbieter):
  ```bash
  sudo bash /opt/earnwatch/zugangsdaten.sh honeygain
  ```
- `too many tries to log in` (Pawns) → Pawns sperrt kurz. `sudo bash zugangsdaten.sh pawns` und bei der Sperr-Frage
  **j** – dann startet Pawns erst nach 60 Minuten neu.
- `please use SDK or gui app` (Pawns) → Pawns lässt die Kommandozeile für dein Konto nicht zu. Lass Pawns
  dann mit der normalen App auf dem PC laufen und nimm es auf dem Server heraus (siehe nächster Punkt).
</details>

<details>
<summary><b>Honeygain zeigt „network unused“ / eine App verdient auf dem Server nichts</b></summary>

Honeygain und Pawns bezahlen **nur ein Gerät pro Internetanschluss**. Läuft die App schon auf deinem PC,
nimm sie auf dem Server heraus:

```bash
cd /opt/earnwatch && sudo docker compose stop honeygain && sudo docker compose rm -f honeygain
sudo nano .env      # in COMPOSE_PROFILES das Wort "honeygain" samt Komma löschen
```

Deine Einnahmen siehst du trotzdem weiter in EarnWatch – die werden direkt aus deinem Konto gelesen.
</details>

<details>
<summary><b>Tailscale steht auf „Restarting“</b></summary>

Meist ist das Gerät abgemeldet (gelöscht oder nach 180 Tagen abgelaufen). Neuen Auth-Key erzeugen
(siehe [Tailscale](#von-unterwegs-über-tailscale)), dann `sudo bash /opt/earnwatch/install.sh` → bei Tailscale **j** →
Schlüssel einfügen.
</details>

<details>
<summary><b>Bytelixir: „Kontostand nicht gefunden“ oder „Sitzung abgelaufen“</b></summary>

- „Sitzung abgelaufen“ → Cookies neu kopieren (siehe [Plattformen hinzufügen](#plattformen-hinzufügen)).
- „Kontostand nicht gefunden“ → Bytelixir hat seine Seite geändert. Bitte ein Issue auf GitHub öffnen.
</details>

<details>
<summary><b>„sudo systemctl …“ meldet „Failed to connect to bus“</b></summary>

Du bist wahrscheinlich in Ubuntu unter Windows (WSL) oder in einem Container. Dann statt `systemctl`:

```bash
sudo service docker start
```
</details>

<details>
<summary><b>2FA-Handy und Wiederherstellungscodes verloren</b></summary>

```bash
cd /opt/earnwatch && sudo docker compose stop earnwatch
sudo docker run --rm -v earnwatch_earnwatch_data:/d alpine sh -c "apk add -q sqlite && sqlite3 /d/earnwatch.db 'UPDATE users SET totp_secret=NULL, recovery=NULL, session_ver=session_ver+1'"
sudo docker compose start earnwatch
```
</details>

<details>
<summary><b>Passwort vergessen</b></summary>

Konto zurücksetzen und mit dem Einrichtungs-Token (steht in `/opt/earnwatch/.env`) neu anlegen.
Deine gespeicherten Daten bleiben erhalten.

```bash
cd /opt/earnwatch && sudo docker compose stop earnwatch
sudo docker run --rm -v earnwatch_earnwatch_data:/d alpine sh -c "apk add -q sqlite && sqlite3 /d/earnwatch.db 'DELETE FROM users'"
sudo docker compose start earnwatch
```
</details>

<details>
<summary><b>Läuft nach einem Neustart alles von selbst wieder?</b></summary>

Ja. Alle Container starten von allein, auch die LAN-Sperre, Backups und Updates.
Ausnahme: Container, die du vorher **von Hand gestoppt** hast, bleiben aus. Wieder starten mit
`cd /opt/earnwatch && sudo docker compose up -d`. Damit die Proxmox-VM selbst hochfährt, bei ihr
unter *Optionen* **„Start at boot“** einschalten.
</details>

---

## Sicherheit

EarnWatch ist von Grund auf auf Sicherheit gebaut:

| | |
|---|---|
| **Erreichbarkeit** | Eigene IP im Heimnetz, nur **HTTPS**, nur aus privaten Netzen. Von unterwegs nur über Tailscale – nie offen im Internet |
| **Login** | Passwort-Hash mit scrypt, Sperre nach 5 Fehlversuchen (pro IP **und** pro Benutzer), optional **2FA** oder **Passkey/Face ID** |
| **Zugangsdaten** | Verschlüsselt gespeichert, werden **nie** wieder angezeigt oder ins Log geschrieben |
| **Abrufe** | Nur feste HTTPS-Adressen der Anbieter, Weiterleitungen zu fremden Servern sind gesperrt. Eigene Nodes (Storj, MystNodes, Sia) nur über IP-Adressen aus dem Heimnetz oder von Tailscale |
| **Web-Schutz** | Jedes Formular braucht einen geheimen Schlüssel (CSRF) und wird auf Herkunft geprüft. Strenge CSP: JavaScript **nur aus den mitgelieferten EarnWatch-Dateien** – nichts Fremdes, nichts direkt in der Seite |
| **Container** | EarnWatch läuft ohne Root-Rechte, mit schreibgeschütztem Dateisystem und **ohne Zugriff auf Docker** |
| **Schadsoftware** | Der EarnWatch-Prozess kann nach dem Start **keine anderen Programme ausführen** (Kernel-Sperre), im Image gibt es keine Shell und keine Paketverwaltung. Pakete werden nur mit passender Prüfsumme eingebaut; Code und Images werden bei jeder Änderung und wöchentlich auf Viren und bekannte Lücken geprüft |
| **Earn-Apps** | Laufen in einem eigenen Netz und dürfen per **LAN-Sperre** nicht in dein Heimnetz |
| **Ersteinrichtung** | Das erste Konto lässt sich nur mit dem geheimen Einrichtungs-Token anlegen |

**Zertifikatswarnung dauerhaft loswerden:** Das Stammzertifikat von EarnWatch einmal auf deinen Geräten installieren:

```bash
cd /opt/earnwatch && sudo docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt > earnwatch-root.crt
```

Die Datei auf PC/Mac/Handy kopieren und als vertrauenswürdige Stammzertifizierungsstelle importieren
(Windows: Doppelklick → „Vertrauenswürdige Stammzertifizierungsstellen“, Mac: Schlüsselbund → „Immer vertrauen“).

> Die Tokens von Grass, EarnApp und Bytelixir sind Login-Schlüssel – wer sie hat, kommt in dein Konto.
> Gib sie nie weiter.

---

## Aufbau des Projekts

```
earnwatch/
├── install.sh            # Einrichtung (Fragen beantworten, fertig)
├── update.sh             # Update (mit Backup vorher)
├── backup.sh / restore.sh
├── zugangsdaten.sh       # Logins der Earn-App-Container neu eintragen und prüfen
├── healthcheck.sh        # Container-Wächter (läuft alle 5 Min.)
├── lan-guard.sh          # LAN-Sperre für die Earn-Apps
├── docker-compose.yml    # EarnWatch + Caddy (HTTPS) + Tailscale + Earn-Apps
├── Caddyfile
├── .env.example
├── umbrel-app-store.yml  # Umbrel Community App Store
├── kryptostar-earnwatch/ # die Umbrel-App (Beschreibung + Compose)
├── docs/screenshots/     # Bilder dieser Anleitung
├── tests/                # prüft Mess-Programme, Anmeldung, Abrufe und die Duino-Coin-Seite (läuft bei GitHub)
└── app/earnwatch/        # Python-App (Starlette)
    ├── main.py           # Seiten, Login, Sicherheit, Zeitplan
    ├── collectors.py, services.py   # Abruf der Plattformen
    ├── fetch.py, prices.py          # sichere Verbindungen, Kurse der Coins
    ├── stats.py, forecast.py        # Einnahmen, Prognose
    ├── mining.py, charts.py
    ├── duco.py, ducoview.py         # Duino-Coin: Miner und Shares zählen, Platine zeichnen
    ├── webauthn.py       # Face ID / Passkey
    ├── notify.py, events.py
    └── templates/ static/
```

Die Schriften **Sora** und **JetBrains Mono** stehen unter der SIL Open Font License
(Lizenzen in `app/earnwatch/static/fonts/`) und werden lokal ausgeliefert – es wird nichts von außen nachgeladen.

## Lizenz

EarnWatch ist freie Software: © 2026 kryptostar10, veröffentlicht unter der
**[GNU Affero General Public License v3.0 oder später](LICENSE)** (AGPL-3.0-or-later).
Du darfst EarnWatch nutzen, verändern und weitergeben. Wer eine veränderte Version weitergibt
oder anderen über das Netz anbietet, muss deren Quellcode unter derselben Lizenz offenlegen.
EarnWatch wird ohne jede Gewährleistung bereitgestellt.
