<div align="center">

# 📈 EarnWatch

**All your passive income in one place – self-hosted, private and secure.**

[![Docker image](https://img.shields.io/badge/docker-ghcr.io-2496ED?logo=docker&logoColor=white)](https://github.com/kryptostar10-source/earnwatch/pkgs/container/earnwatch)
[![Umbrel](https://img.shields.io/badge/Umbrel-community%20app-5351FB)](#install-on-umbrel)
![Self-hosted](https://img.shields.io/badge/self--hosted-100%25-22c55e)
![Platforms](https://img.shields.io/badge/platforms-63-f59e0b)

🌐 **[Website](https://kryptostar10-source.github.io/earnwatch/)** · 🇬🇧 **English** · 🇩🇪 [Deutsch](README.de.md)

<img src="docs/screenshots/earnwatch-desktop.jpg" alt="EarnWatch dashboard in the Liquid Glass style" width="100%">

</div>

EarnWatch runs on your own home server (Proxmox, any Docker host or Umbrel), checks your balances on bandwidth-sharing
apps, GPU marketplaces and mining pools and shows what you earn **today, this week, this month and this year** – on your PC, your iPhone
and on the go via Tailscale. Your logins never leave your server, and they are stored encrypted.

> Screenshots show **sample data**. The interface is in **German**.

---

## ✨ Highlights

<table>
<tr>
<td width="50%" valign="top">

**💰 Earnings at a glance**<br>
Today / week / month / year, a live balance counter, stacked daily chart and the share of each platform. Payouts are
detected automatically. The forecast tells you where the month will end up and when the next payout is due.

**🧩 63 platforms to choose from**<br>
Pick, tick, done – with search and four groups. EarnWatch reads 54 of them by itself, for the rest you enter the balance.

**⛏️ Mining and GPUs**<br>
Miners online, hash rate and balance per pool, plus rented graphics cards. The cards are only there while something is running.

**🖥️ Your computers, live**<br>
Small agents for **Windows, Linux and Raspberry Pi** report CPU, RAM, network, power use and which earn
apps are running – every second, signed, also from other networks via Tailscale.

</td>
<td width="50%" valign="top">

**⚡ Electricity vs. earnings**<br>
Watts live, kWh per day, costs at your electricity price – for each computer and for all of them together, including
what is left of your earnings.

**🎨 Six styles**<br>
Liquid Glass, Dot, Frost, Peach, Folio and a macOS-like Desktop with dock. Plus a gallery with photos, animated
wallpapers and your own picture. Light and dark.

**🔒 Secure by default**<br>
2FA or Face ID / passkey, encrypted credentials, strict security headers, signed agents,
read-only mirror for a second server, nightly backups.

</td>
</tr>
</table>

<div align="center">
<img src="docs/screenshots/earnwatch-iphone.jpg" alt="EarnWatch on the iPhone: dashboard, platform page and computer page" width="100%">
</div>

---

## Contents

1. [Supported platforms](#supported-platforms)
2. [Requirements](#requirements)
3. [Install on Umbrel](#install-on-umbrel)
4. [Installation step by step](#installation-step-by-step)
5. [First login](#first-login)
6. [Adding your platforms](#adding-your-platforms)
7. [Forecast, mining and GPUs](#forecast-mining-and-gpus)
8. [Monitoring your computers](#monitoring-your-computers)
9. [Choosing a style](#choosing-a-style)
10. [Desktop app for Windows & Mac](#desktop-app-for-windows--mac)
11. [Using it on your iPhone](#using-it-on-your-iphone)
12. [Remote access with Tailscale](#remote-access-with-tailscale)
13. [Phone notifications](#phone-notifications)
14. [Updates & backups](#updates--backups)
15. [Troubleshooting](#troubleshooting)
16. [Security](#security)
17. [Project structure](#project-structure)
18. [License](#license)

---

## Supported platforms

**EarnWatch reads these 54 by itself:**

| | Platform | What EarnWatch needs |
|---|---|---|
| 🌐 | **Honeygain** (+ JumpTask), **Earn.fm**, **Repocket**, **ProxyBase** | Email + password |
| 🌐 | **Pawns.app** ¹ | Email + password |
| 🌐 | **Bitping** | Email + password (or token) |
| 🌐 | **EarnApp** | Browser cookie `oauth-refresh-token` |
| 🌐 | **IdlePay** | Browser session ("Copy as cURL") |
| 🌐 | **Traffmonetizer** | `authToken` from your browser |
| 🌐 | **PacketStream** | Browser cookie `auth` |
| 🌐 | **ProxyRack** | API key |
| 🌐 | **URnetwork** | Email + password, API key or wallet address |
| 🌐 | **Storj** | IP address of your node |
| 🌐 | **MystNodes**, **Sia** (hostd) | IP address and password of your node |
| 🌐 | **Anyone Protocol** | Fingerprint of your relay |
| 🧩 | **Wipter** | Email + password |
| 🧩 | **eBesucher** | Username + API key |
| 🧩 | **Grass**, **Teneo Protocol** | Token from your browser |
| 🧩 | **Bytelixir** | Browser cookie `remember_web_…` |
| 🧩 | **Theta Edge Node**, **Helium**, **Nodle**, **Sentinel dVPN** | Wallet address only |
| 🎮 | **Vast.ai**, **Clore.ai** | API key |
| 🎮 | **Salad** | Browser cookie `auth` |
| 🎮 | **Flux**, **Golem Network**, **io.net**, **Nosana** | Wallet address only |
| ⛏️ | **Duino-Coin** | Username only |
| ⛏️ | **unMineable** | Coin + wallet address |
| ⛏️ | **DigiByte** (HMPool), **SupportXMR**, **XMRig** (MoneroOcean), **OCEAN**, **2Miners** (Ethereum Classic), **HeroMiners** (Kaspa), **SRBMiner** (Pearl) | Wallet address only |
| ⛏️ | **Kryptex** with twelve pools: Monero, Tari (RandomX and Cuckaroo29), Ethereum Classic, Ravencoin, Ergo, Conflux, Nexa, Pearl, Quai, Quantus, Xelis | Wallet address only |

**For these 9 you enter the balance yourself**, because there is no usable API:

- 🌐 ProxyLite, ProxyBase Markets
- 🧩 Bytebenefit, Dawn Internet, Deeper Network, PassiveApp, Spide, Titan Network, UpRock

🌐 = Bandwidth Sharing · 🧩 = Browser, apps & nodes · 🎮 = GPU power · ⛏️ = Crypto mining

¹ According to [its own website](https://pawns.app/llm-info), Pawns has discontinued bandwidth sharing. Surveys and games are still available there.

The selection follows the list of active services in [CashPilot](https://github.com/GeiserX/CashPilot). The readers and
texts in EarnWatch are its own. EarnWatch is not affiliated with any of these platforms.

---

## Requirements

- A server running **Linux and Docker**, e.g. an **Ubuntu or Debian VM on Proxmox**
  (a VM is easier than an LXC container)
- A **free IP address** in your home network for EarnWatch that your router does not hand out automatically
  (e.g. `192.168.178.250`)
- Terminal access to the server as **root** or with `sudo`

**Docker not installed yet?** On Ubuntu/Debian it takes one command:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

Check: `sudo docker compose version` should print a version number.

---

## Install on Umbrel

EarnWatch is also available as an app for **umbrelOS** through its own community app store.

1. In Umbrel open the **App Store** → click **"⋯"** (top right) → **Community App Stores**.
2. Paste this link and click **Add**:
   ```
   https://github.com/kryptostar10-source/earnwatch
   ```
3. Open the new **"Kryptostar App Store"** → **EarnWatch** → **Install**.
4. Open EarnWatch from your Umbrel home screen and create your account (no setup token needed –
   your Umbrel login already protects the app).

Then continue with [Adding your platforms](#adding-your-platforms).

**Differences to the server version:** Umbrel takes care of updates and backups. The earning-app containers,
LAN lock and container watchdog are not included (install earning apps from the Umbrel App Store if available).
Face ID / passkeys need HTTPS and therefore don't work on Umbrel's local address. For remote access use the
Tailscale app from the Umbrel App Store. Runs on Umbrel Home and Raspberry Pi (Intel/AMD and ARM).

---

## Installation step by step

### 1. Download

In the server's terminal:

```bash
sudo apt install -y git
sudo git clone https://github.com/kryptostar10-source/earnwatch.git /opt/earnwatch
cd /opt/earnwatch
```

### 2. Run the installer

```bash
sudo bash install.sh
```

The installer asks a few questions **in German**. Here is what they mean. Wherever the brackets show a
**capital** letter, just press **Enter** (`[J/n]` = Enter means yes, `[j/N]` = Enter means no; `j` = yes).

| Question (German) | Meaning | What to do |
|---|---|---|
| **Erkanntes Netzwerk … Stimmt das?** | Detected network – correct? | Usually just **Enter** |
| **Freie IP für EarnWatch** | Free IP for EarnWatch | Type a free address, e.g. `192.168.178.250`. The script checks that it really is free |
| **Fernzugriff über Tailscale einrichten?** | Set up remote access via Tailscale? | **j** if you want to use EarnWatch on the go (see [Tailscale](#remote-access-with-tailscale)), otherwise Enter |
| **Earn-Apps als Container mitlaufen lassen?** | Run earning apps as containers? | **j** if Honeygain, EarnApp, Pawns or Earn.fm should earn on the server. It then asks per app for email/password |
| **LAN-Sperre einrichten?** | Set up the LAN lock? | **Enter** (recommended): the earning apps can't reach your home network |
| **Jede Nacht ein Backup machen?** | Nightly backup? | **Enter** |
| **Jeden Sonntag automatisch aktualisieren?** | Auto-update every Sunday? | **Enter** |
| **Container-Wächter?** | Container watchdog? | **Enter** |

> If an app like Honeygain already runs on your PC, leave it off the server:
> Honeygain and Pawns pay for **only one device per internet connection**.

### 3. Done

At the end the script shows something like:

```
Fertig!
  Öffne von PC/Handy:   https://192.168.178.250   (Zertifikatswarnung einmal bestätigen)
  Einrichtungs-Token:   Xy7…
```

You need the **setup token** (*Einrichtungs-Token*) for your first login. It is also stored in `/opt/earnwatch/.env`.

> **Important:** The new IP cannot be reached from the server itself – that is normal for this network type.
> Open EarnWatch from your **PC or phone**.

---

## First login

1. On your PC, open `https://<your EarnWatch IP>` in the browser.
2. Accept the **certificate warning** once ("Advanced" → "Proceed to …"). The certificate is self-signed,
   which is normal on a home network. See [Security](#security) for how to get rid of the warning for good.
3. Enter the **setup token** and choose a username and password (at least 12 characters).
4. Recommended: turn on 2FA under **Einstellungen → Zwei-Faktor-Anmeldung → Mit QR-Code einrichten**
   (Settings → Two-factor login → Set up with QR code) using Google/Microsoft Authenticator, Aegis, 2FAS, …
   Keep the 8 recovery codes somewhere safe.

---

## Adding your platforms

1. Click **Plattform hinzufügen** (Add platform) in the sidebar on the left (on a phone the **+** at the top, in the
   Desktop style the **+** in the dock).
2. Pick one of the four groups or search by name or coin, for example "Monero".
3. **Tick the box.** The platform gets its own page right away: **Seite öffnen** (Open page), enter your login,
   **Speichern** (Save).

EarnWatch fetches the balance immediately and then by itself (every hour by default). Untick a platform and it
disappears again. Everything EarnWatch has already measured stays saved.

<img src="docs/screenshots/earnwatch-plattformen.jpg" alt="Adding a platform: search, four groups and platforms with tick boxes" width="100%">

<details>
<summary><b>Honeygain, Pawns.app, Earn.fm, Repocket</b> – email and password</summary>

Enter the same email and password you use on their website.

If you sign in there with **Google or Apple**, you don't have your own password. Set one first:
- Honeygain: log out on dashboard.honeygain.com → "Forgot password" → set a new password
- Pawns: set a password in the settings on dashboard.pawns.app
- Repocket: set a password on app.repocket.com

Honeygain JumpTask needs nothing extra – it uses your Honeygain login automatically.
</details>

<details>
<summary><b>EarnApp</b> – cookie from your browser</summary>

1. Log in to **earnapp.com** on your PC.
2. Press **F12** → **Application** tab → **Cookies** on the left → `https://earnapp.com`.
3. Copy the value of **`oauth-refresh-token`** and paste it into EarnWatch.
</details>

<details>
<summary><b>Grass</b> – token from your browser</summary>

1. Log in to **app.grass.io** on your PC.
2. **F12** → **Application** → **Local Storage** → `https://app.grass.io`.
3. Copy the value of **`accessToken`** (sometimes `token`).

EarnWatch warns you 3 days before this token expires.
</details>

<details>
<summary><b>Bytelixir</b> – cookie from your browser (works with 2FA too)</summary>

1. Log out on **dash.bytelixir.com** and log in again **with "Remember Me" ticked**
   (including your 2FA code if enabled).
2. **F12** → **Application** → **Cookies** → `https://dash.bytelixir.com`.
3. Copy:
   - **`remember_web_…`** (long name, required – lasts about a year)
   - `bytelixir_session`
   - `XSRF-TOKEN` (optional)

If there is no `remember_web_…` cookie, you logged in without the "Remember Me" tick.
</details>

<details>
<summary><b>Traffmonetizer, PacketStream, ProxyRack, Salad</b> – value from your browser</summary>

The steps are shown on the page of each platform. These sessions expire after a while. EarnWatch tells you, then you
copy the value again.
</details>

<details>
<summary><b>Storj, MystNodes, Sia</b> – your own node at home</summary>

EarnWatch asks your node directly, without a detour through the internet: **Storj** on port 14002, **MystNodes** on
port 4449, **Sia** (hostd) on port 9980. Enter the IP address of the device your node runs on, for example `192.168.1.50`. If it runs in Docker, the
port must be published (`-p 14002:14002`). Only addresses from your home network and from Tailscale are allowed.
</details>

<details>
<summary><b>Wipter, URnetwork, eBesucher</b></summary>

- **Wipter:** email and password as in the Wipter app.
- **URnetwork:** email and password as in the app. Or just the Bittensor address of the wallet you connected there for
  payouts. URnetwork settles once a week and pays in SN25.
- **eBesucher:** switch on the interface in the member area under username → **API**, then enter your username and API key.
  It only reports earnings, not a balance, so EarnWatch shows the BTP of the current month.
</details>

<details>
<summary><b>Helium, Nosana, Golem and others</b> – just the wallet address</summary>

With Helium, Nodle, Sentinel, Flux, Golem, io.net and Nosana the reward ends up in your wallet. Its balance is public, so the
address is enough. Best use a wallet that only receives the rewards: everything that comes in counts as earnings. Never enter
the private key or the recovery phrase – EarnWatch does not need them.
</details>

<details>
<summary><b>Platforms by hand</b> and <b>Duino-Coin</b></summary>

- **By hand** (ProxyLite, UpRock, Titan …): enter the balance yourself on the dashboard or on the page of the platform.
  For platforms in dollars you can also type an amount in euros if you add **€**. This also works for platforms such as
  Wipter or Helium as long as you have not saved a login there.
- **Duino-Coin** only needs your **username** – balances are public. Your miners (e.g. ESP32) have
  [a page of their own](#duino-coin).
</details>

<details>
<summary><b>Bitping, IdlePay</b></summary>

- **Bitping:** email and password from app.bitping.com. If you use 2FA or Google sign-in, paste the token instead.
- **IdlePay** asks for a verification check (captcha) when signing in, so EarnWatch uses your browser session:
  log in on app.idlepay.io → **F12** → **Network** → reload → right-click the `overview` request →
  **Copy → Copy as cURL (bash)** → paste everything into EarnWatch. Treat it like a password.
</details>

<details>
<summary><b>Mining pools</b> – wallet address only</summary>

- **DigiByte:** your DGB wallet address from digi.hmpool.io – the data is public, no password.
- **unMineable:** the coin (e.g. SHIB, DOGE) and your wallet address, exactly as in your miner
  (`COIN:ADDRESS.WORKER`). You can also paste the whole miner line.
- **SupportXMR, MoneroOcean, OCEAN, 2Miners, HeroMiners:** the address you mine to.
- **Kryptex:** works if you mine to your wallet address. There is no public API for Kryptex accounts (email).
</details>

<details>
<summary><b>Vast.ai, Clore.ai</b> – API key</summary>

Create the key on cloud.vast.ai under "Keys", or on clore.ai in your account under "API". For Vast.ai a restricted
read-only key is enough. EarnWatch also shows how many of your GPUs are rented right now.
</details>

> Daily earnings are calculated from the difference between two fetches, so the chart fills up over the first
> few hours. Honeygain brings its last 30 days right away.

---

## Forecast, mining and GPUs

**Forecast:** EarnWatch works out for each platform separately what will still come in until the end of the month. Recent
days count more than old ones, strong and weak weekdays are taken into account, a one-time bonus hardly counts. If a
platform stops paying, the expectation drops. The card shows the month day by day, the range it usually ends up in, the
next 30 days, what is left after electricity, and when the next payouts are due.

**Crypto mining and GPUs:** two cards show miners online, hash rate and balance per pool, and rented GPUs on Vast.ai and
Clore.ai. If nothing is running they disappear by themselves after two hours (rented GPUs after two days).

<img src="docs/screenshots/earnwatch-prognose.jpg" alt="Cards: forecast, electricity, crypto mining and GPU" width="820">

### Duino-Coin

Tapping the Duino-Coin banner opens a page of its own. Every miner sits on a circuit board there. With each accepted share its
lamp lights up, a spark runs along the trace to the chip, and the balance counts on. If a miner stops reporting, the page says so
at the very top and outlines its board in red.

<img src="docs/screenshots/earnwatch-duino-coin.jpg" alt="Duino-Coin page: circuit board with seven ESP32 and a processor, the chip with the balance in the middle" width="100%">

Below you find your earnings compared with the period before (up to the same time of day), every miner with hash rate, shares, ping
and yield, the course of your balance, a calendar, your transfers, and figures for the whole Duino-Coin network. Transfers count
neither as earnings nor as a loss. **Yield** (Ertrag) means: Duino-Coin pays a little less for every additional miner of the same
kind, the first one gets 100 %. While the page is open, EarnWatch asks every five seconds.

---

## Monitoring your computers

**Einstellungen → Rechner** (Settings → Computers): enter a name, pick **Windows, Linux or Raspberry Pi** and click
**Rechner hinzufügen**. EarnWatch shows a one-time command:

- **Windows:** paste it into a normal PowerShell (no admin needed). The agent starts with Windows and runs hidden.
- **Linux / Raspberry Pi:** paste it into a terminal (or via SSH) and enter your `sudo` password once. It installs a
  small systemd service that runs as its own unprivileged user and needs only `python3`.

The computer then reports CPU, RAM, download/upload, power and the running earn apps every second.
Each computer has its own key; every report is signed. When there is a new agent, the computer's page shows the update command.
The same page lists which apps are recognised; browser extensions, phone apps and separate devices (e.g. Helium) have no program on the PC.

**Computer in another network?** It only needs to *reach* EarnWatch. Install Tailscale on that computer and on your
server and enter the server's Tailscale address (e.g. `http://100.x.y.z:8080`) in the "Adresse" field when adding it.

### Power use: measured or estimated

The computer's page tells you where the value comes from:

| Computer | Source |
|---|---|
| Windows 11 | Usually Windows itself, nothing to set up |
| Windows 10, and wherever it says "geschätzt" (estimated) | **HWiNFO** (see below) |
| Linux with an Intel or AMD CPU | The CPU itself |
| Raspberry Pi, virtual machines | Estimated from CPU load |

**Using HWiNFO's readings** – set it up once, the free version is enough:

1. Open HWiNFO and tick **Sensors-only**. Under **Settings** tick **Auto Start**, then start it.
2. At the bottom of the sensor window click the gear **Configure Sensors** and open the **HWiNFO Gadget** tab.
3. Tick **Enable reporting to Gadget** at the top.
4. Select **CPU Package Power** in the list and tick **Report value in Gadget**. If the PC has a dedicated graphics card, do the
   same for **GPU Power**. Then click **OK**.

HWiNFO has to keep running; you can minimise its window. EarnWatch also understands "Shared Memory Support", but the free version
turns that off after 12 hours.

CPU and graphics card are measured. Mainboard, RAM, SSD and power supply are added as a fixed value that you can change on the
computer's page. For estimated values you enter idle and full-load watts there. A plug-in power meter gives you both numbers.

**All together:** the "Strom" (power) card on the dashboard shows how many watts all computers use right now, plus usage
and cost for today, this week and this month (from the second month on also in total) and what is left of your earnings.
Change the electricity price on the page of any computer. If you delete a computer, its usage stays in the total.

<img src="docs/screenshots/earnwatch-strom.jpg" alt="Power card: watts of all computers, usage, cost and what is left" width="520">

---

## Choosing a style

**Einstellungen → Allgemein** (Settings → General)

- **Stil** (style): Liquid Glass, Dot, Frost, Peach, Folio or Desktop (macOS-like, with dock)
- **Design (hell/dunkel)** (light/dark): automatic like your iPhone/PC, always light or always dark
  (Frost and Peach are always light)
- **Währung** (currency): US dollar or euro (the rate comes automatically every day from the European Central Bank)

Press **Speichern** (Save) – the page switches right away.

**Picking a wallpaper (Folio and Desktop):** tap **Hintergrund** (wallpaper) in the dock or open *Einstellungen →
Hintergrund*. One tap is enough: the picture appears in full size and is saved. Use the arrow keys to browse. There are
photos, animated wallpapers, 3D renders, colour gradients and your own picture. On phones and with "reduce motion" the
animated ones stand still to save battery. Credits are shown below the picture and in
[app/walls/QUELLEN.md](app/walls/QUELLEN.md).

<img src="docs/screenshots/earnwatch-hintergrund.jpg" alt="Picking a wallpaper: northern lights in full size, all pictures below" width="100%">

**Large monitor (e.g. 32 inch):** from a window width of 1800 pixels the dashboard automatically uses the full width.
Balance, earnings and today/week/month/year sit side by side at the top, the chart and recent activity below, then
mining and "Dein Jahr" plus the two tables side by side. On 4K without scaling (3840 pixels) everything is shown at
1.5× so the text stays readable. The other pages are centred. Just maximise the window or press **F11** for full screen.

---

## Desktop app for Windows & Mac

EarnWatch is also available as a program with its own icon – no browser, its own window.

**Install without any warning (recommended)** – copy and paste one command. The same command updates to the latest
version later.

**Mac** – open **Terminal**:

```bash
curl -fsSL https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-mac.sh | bash
```

**Windows** – open **PowerShell** (Start menu → "PowerShell"):

```powershell
irm https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-windows.ps1 | iex
```

The scripts download the latest version from the [GitHub releases](https://github.com/kryptostar10-source/earnwatch/releases/latest), verify the checksum (SHA-256) and install
for your user only – no admin password. If the checksum doesn't match, nothing is installed.

On first start, enter the address you normally open EarnWatch with in the browser (e.g. `http://192.168.2.50:8090`
or your Tailscale address). If your Mac asks whether EarnWatch may find **devices on your local network**: **Allow**.
You can change the address later via **EarnWatch → Adresse ändern** in the menu. The app only stores the address,
never a password.

<details>
<summary>Prefer to download it yourself? (shows a warning on first launch)</summary>

The [release page](https://github.com/kryptostar10-source/earnwatch/releases/latest) has `EarnWatch_…_x64-setup.exe` (Windows) and `EarnWatch_…_universal.dmg` (Mac).
Since the app has no paid Microsoft/Apple certificate, the system warns once:

- **Windows** ("Windows protected your PC"): **More info → Run anyway**.
- **Mac** ("Apple could not verify …"): **System Settings → Privacy & Security → Open Anyway**,
  or run `xattr -cr /Applications/EarnWatch.app` once in Terminal.

</details>

Passkey/Face ID sign-in may not work inside the app – username and password always do.

---

## Using it on your iPhone

You can put EarnWatch on your home screen like an app:

1. Open the page in **Safari**.
2. Share button → **"Add to Home Screen"**.
3. When logging in, keep **"Auf diesem Gerät angemeldet bleiben"** (stay signed in on this device) ticked. You then stay
   signed in as long as you open EarnWatch at least every 90 days.

Phone, Mac and Windows PC can be signed in at the same time. **Settings → Angemeldete Geräte** lists them all and lets you sign
out single devices. A new password signs out every device. Always use the same address on a device: browsers keep a separate
login for each address (IP, Tailscale name).

**Face ID instead of a password:** Settings → **Face ID / Passkey** → enter your password → "Passkey hinzufügen"
(add passkey). After that use "Mit Face ID anmelden" (sign in with Face ID) on the login page. This only works via your
**Tailscale address** (…ts.net), not via the IP.

**Home screen widget:** Settings → **iPhone-Widget** → "Widget einrichten" (set up widget), ideally via the Tailscale
address. Copy the script shown into the free app **Scriptable**. The key can only read totals and can be deleted at any time.

---

## Remote access with Tailscale

With Tailscale you can reach **only EarnWatch** on the go – with a real certificate and no port forwarding on your router.
The rest of your home network stays invisible, and the page is not reachable from the open internet.

1. Create a free account at **login.tailscale.com**.
2. At **login.tailscale.com/admin/dns** turn on **MagicDNS** and **HTTPS Certificates**.
3. At **login.tailscale.com/admin/settings/keys** → **"Generate auth key"** → copy the key.
4. On the server run `sudo bash /opt/earnwatch/install.sh` → answer **j** at "Tailscale" → paste the key
   (you won't see any characters while pasting, that's normal) → press Enter for the rest.
5. Install the Tailscale app on your iPhone and sign in with the same account.

At the end the script shows your address, e.g. `https://earnwatch.tail1234.ts.net`.

> **Tip:** In the Tailscale admin, open "…" on the device "earnwatch" and choose **Disable key expiry**,
> otherwise you have to sign it in again after 180 days.

---

## Phone notifications

**Einstellungen → Benachrichtigungen aufs Handy** (Settings → Phone notifications)

1. Install the app **ntfy** (free, no account – don't confuse it with similar-sounding apps).
2. Save the suggested **topic** in EarnWatch.
3. In the ntfy app tap **"+"** → subscribe to exactly that topic.
4. Press **"Test senden"** (send test) in EarnWatch.

**Telegram** works as an alternative or in addition (bot token + chat ID).

You can be notified about (each can be switched off):
💰 payout possible · ⚠️ fetch failed · 📴 device/miner offline · 🔐 new login ·
🔑 security changes · 📊 daily summary · 🏅 new achievement · 🐳 container crashed · ⏳ login about to expire

> The ntfy topic is like a password: anyone who knows it can read along.

---

## Updates & backups

**Update** (gets the latest version and security updates):

```bash
cd /opt/earnwatch && sudo git pull && sudo docker compose up -d --build
```

If you chose "auto-update every Sunday" during installation, this happens by itself.
After bigger updates, run `sudo bash install.sh` once (Enter for everything) so new background services get set up too.
Your data and settings are always kept.

**Backups** run every night at 3:30 into `/var/backups/earnwatch` (the last 7 are kept):

```bash
sudo bash /opt/earnwatch/backup.sh                 # back up now
sudo bash /opt/earnwatch/restore.sh                # list available backups
sudo bash /opt/earnwatch/restore.sh <file>         # restore
systemctl list-timers 'earnwatch-*'                # what runs when
```

Copy a backup to another computer or a USB stick now and then. It contains the key to your stored logins,
so keep it safe.

---

## Troubleshooting

<details>
<summary><b>The page doesn't load</b></summary>

- Open it from your **PC or phone**, not from the server itself.
- In Proxmox, turn off the **firewall** on the VM under *Hardware → Network Device*
  (EarnWatch uses an additional MAC address).
- Is everything running? `cd /opt/earnwatch && sudo docker compose ps`
</details>

<details>
<summary><b>A container keeps "Restarting"</b> (Honeygain, Pawns, …)</summary>

Look at the log:

```bash
sudo docker logs --tail 20 honeygain
```

- `not_valid_login_credentials` → wrong email or password. Enter them again (the script checks them directly with the provider):
  ```bash
  sudo bash /opt/earnwatch/zugangsdaten.sh honeygain
  ```
- `too many tries to log in` (Pawns) → Pawns blocks you for a while. Run `sudo bash zugangsdaten.sh pawns` and answer
  **j** to the lock question – Pawns then only restarts after 60 minutes.
- `please use SDK or gui app` (Pawns) → Pawns doesn't allow the command-line client for your account. Run Pawns
  with the normal app on your PC instead and remove it from the server (see next point).
</details>

<details>
<summary><b>Honeygain shows "network unused" / an app earns nothing on the server</b></summary>

Honeygain and Pawns pay for **only one device per internet connection**. If the app already runs on your PC,
remove it from the server:

```bash
cd /opt/earnwatch && sudo docker compose stop honeygain && sudo docker compose rm -f honeygain
sudo nano .env      # in COMPOSE_PROFILES delete the word "honeygain" together with its comma
```

You still see your earnings in EarnWatch – they are read directly from your account.
</details>

<details>
<summary><b>Tailscale keeps "Restarting"</b></summary>

Usually the device was logged out (deleted, or expired after 180 days). Create a new auth key
(see [Tailscale](#remote-access-with-tailscale)), then run `sudo bash /opt/earnwatch/install.sh` → answer **j** at
Tailscale → paste the key.
</details>

<details>
<summary><b>Bytelixir: "Kontostand nicht gefunden" or "Sitzung abgelaufen"</b></summary>

- "Sitzung abgelaufen" (session expired) → copy the cookies again (see [Adding your platforms](#adding-your-platforms)).
- "Kontostand nicht gefunden" (balance not found) → Bytelixir changed its page. Please open an issue on GitHub.
</details>

<details>
<summary><b>"sudo systemctl …" says "Failed to connect to bus"</b></summary>

You are probably in Ubuntu on Windows (WSL) or inside a container. Use this instead of `systemctl`:

```bash
sudo service docker start
```
</details>

<details>
<summary><b>Lost your 2FA phone and recovery codes</b></summary>

```bash
cd /opt/earnwatch && sudo docker compose stop earnwatch
sudo docker run --rm -v earnwatch_earnwatch_data:/d alpine sh -c "apk add -q sqlite && sqlite3 /d/earnwatch.db 'UPDATE users SET totp_secret=NULL, recovery=NULL, session_ver=session_ver+1'"
sudo docker compose start earnwatch
```
</details>

<details>
<summary><b>Forgot your password</b></summary>

Reset the account and create a new one with the setup token (found in `/opt/earnwatch/.env`).
Your stored data is kept.

```bash
cd /opt/earnwatch && sudo docker compose stop earnwatch
sudo docker run --rm -v earnwatch_earnwatch_data:/d alpine sh -c "apk add -q sqlite && sqlite3 /d/earnwatch.db 'DELETE FROM users'"
sudo docker compose start earnwatch
```
</details>

<details>
<summary><b>Does everything start again by itself after a reboot?</b></summary>

Yes. All containers start on their own, and so do the LAN lock, backups and updates.
Exception: containers you **stopped by hand** stay off. Start them again with
`cd /opt/earnwatch && sudo docker compose up -d`. For the Proxmox VM itself to boot, turn on
**"Start at boot"** under the VM's *Options*.
</details>

---

## Security

EarnWatch is built with security in mind from the ground up:

| | |
|---|---|
| **Access** | Its own IP in your home network, **HTTPS only**, private networks only. On the go only via Tailscale – never open to the internet |
| **Login** | scrypt password hashing, lock after 5 failed attempts (per IP **and** per user), optional **2FA** or **passkey/Face ID** |
| **Stored logins** | Encrypted, **never** shown again or written to logs |
| **Fetching** | Only fixed HTTPS addresses of the providers, redirects to other servers are blocked. Your own nodes (Storj, MystNodes, Sia) only via IP addresses from your home network or Tailscale |
| **Web protection** | Every form needs a secret token (CSRF) and its origin is checked. Strict CSP: JavaScript **only from EarnWatch's own bundled files** – nothing third-party, nothing inline |
| **Container** | EarnWatch runs without root, with a read-only file system and **no access to Docker** |
| **Malware** | Once started, the EarnWatch process **cannot run any other program** (kernel lock); the image has no shell and no package manager. Packages are only installed if their checksum matches; code and images are scanned for viruses and known vulnerabilities on every change and weekly |
| **Earning apps** | Run in their own network and are blocked from your home network by the **LAN lock** |
| **First setup** | The first account can only be created with the secret setup token |

**Get rid of the certificate warning for good:** install EarnWatch's root certificate on your devices once:

```bash
cd /opt/earnwatch && sudo docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt > earnwatch-root.crt
```

Copy the file to your PC/Mac/phone and import it as a trusted root certificate authority
(Windows: double-click → "Trusted Root Certification Authorities", Mac: Keychain Access → "Always Trust").

> The tokens for Grass, EarnApp and Bytelixir are login keys – whoever has them can get into your account.
> Never share them.

---

## Project structure

```
earnwatch/
├── install.sh            # setup (answer the questions, done)
├── update.sh             # update (with a backup first)
├── backup.sh / restore.sh
├── zugangsdaten.sh       # re-enter and check the logins of the earning-app containers
├── healthcheck.sh        # container watchdog (runs every 5 min)
├── lan-guard.sh          # LAN lock for the earning apps
├── docker-compose.yml    # EarnWatch + Caddy (HTTPS) + Tailscale + earning apps
├── Caddyfile
├── .env.example
├── umbrel-app-store.yml  # Umbrel community app store
├── kryptostar-earnwatch/ # the Umbrel app (manifest + compose)
├── docs/screenshots/     # images in this guide
├── tests/                # checks agents, login, fetching and the Duino-Coin page (runs on GitHub)
└── app/earnwatch/        # Python app (Starlette)
    ├── main.py           # pages, login, security, scheduler
    ├── collectors.py, services.py   # fetching the platforms
    ├── fetch.py, prices.py          # secure connections, coin prices
    ├── stats.py, forecast.py        # earnings, forecast
    ├── mining.py, charts.py
    ├── duco.py, ducoview.py         # Duino-Coin: counting miners and shares, drawing the board
    ├── webauthn.py       # Face ID / passkey
    ├── notify.py, events.py
    └── templates/ static/
```

The fonts **Sora** and **JetBrains Mono** are licensed under the SIL Open Font License
(licenses in `app/earnwatch/static/fonts/`) and are served locally – nothing is loaded from outside.

## License

EarnWatch is free software: © 2026 kryptostar10, released under the
**[GNU Affero General Public License v3.0 or later](LICENSE)** (AGPL-3.0-or-later).
You may use, modify and share EarnWatch. If you distribute a modified version or offer it to others
over a network, you must make its source code available under the same license.
EarnWatch comes without any warranty.
