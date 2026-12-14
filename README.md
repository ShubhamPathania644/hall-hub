# Hall Hub

Turn an old laptop into a hub that sits in the hall and runs by itself. **It doesn't need home internet.**

- **Voice assistant**: say "Hey Magic", then ask in Hindi or English. It answers with fixed commands that work offline. When internet is available (for example an iPhone plugged in by USB), it switches to Claude Haiku 5.5 for natural questions.
- **Music**: finds and plays songs stored on the laptop, through a Bluetooth soundbar.
- **Security camera**: the webcam records motion clips and keeps them for 30 days.
- **Its own Wi‑Fi hotspot**: your MacBook or iPhone joins it to open the files, live camera, dashboard and terminal.
- **Dashboard**: a photo gallery of stacked cards from any folder you pick, with clock, weather and a to-do list that the assistant manages.

Built for an Acer laptop (Intel Pentium, 8 GB RAM, 256 GB SSD) running Debian 13 with no desktop, but any similar laptop works.

---

## What works without internet

| Works offline | Needs internet |
|---|---|
| "Hey Magic" wake phrase, Hindi + English speech recognition, voice replies | 🧠 Claude mode: natural questions, news, cricket scores |
| Music, volume, Bluetooth soundbar | Weather updates. The last forecast stays on screen, marked with its date |
| To-do list, timers, time, date, jokes | Updates (`git pull`, Debian security updates) |
| Camera recording, live view and recordings over the hotspot | |
| Photo gallery, clock, file sharing over the hotspot | |

Internet is needed **once, for setup**: about 1–2 GB, taken from your iPhone's Personal Hotspot. After that, plugging in an iPhone by USB brings Claude mode and weather back whenever you want ([see below](#internet-from-your-iphone-optional)).

---

## What you need

| Item | Why |
|---|---|
| The laptop | Built-in webcam, mic, Wi‑Fi and Bluetooth are used |
| A USB stick, 4 GB or more | To install Debian (it will be wiped) |
| A USB keyboard | Only during installation |
| An iPhone (or Android) with mobile data | Internet for setup, about 1–2 GB |
| A Mac or PC | To prepare the USB stick |
| A Bluetooth soundbar (optional) | Without one, the laptop speakers are used |
| A Claude API key (optional) | For Claude mode when internet is available |

---

## Setup

### 1. Make the Debian installer USB (on your Mac)

1. Download the **Debian 13 netinst** image (the `amd64` `.iso`) from https://www.debian.org/distrib/netinst
2. Install **balenaEtcher** (https://etcher.balena.io), choose the `.iso`, choose the USB stick, then click **Flash**.

### 2. Turn on your iPhone's hotspot

On the iPhone: **Settings → Personal Hotspot → Allow Others to Join**. Stay on that screen while the laptop looks for Wi‑Fi so the iPhone stays visible, and keep the phone on a charger.

On Android: **Settings → Hotspot & tethering → Wi‑Fi hotspot**.

### 3. Install Debian on the laptop

1. Plug in the USB stick and the USB keyboard. Turn the laptop on and keep tapping **F12** to open the boot menu, then pick the USB stick.
   - If no boot menu appears: tap **F2** at power‑on to open the BIOS, set **F12 Boot Menu** to *Enabled* (Main tab), save with F10, then try again. On some Acers you also need to turn off *Secure Boot*.
2. Choose **Install** (the text installer), then go through the screens:

   | Screen | Answer |
   |---|---|
   | Language / location / keyboard | English · India · American English |
   | Network | Pick **your iPhone's hotspot** and enter its password |
   | Hostname | `hallhub` |
   | Domain name | leave empty |
   | Root password | **leave empty**. Your own user then gets `sudo` |
   | Full name / username / password | anything you'll remember (e.g. user `hall`) |
   | Partitioning | *Guided – use entire disk* → *All files in one partition* → finish → **Yes** |
   | Software selection | **untick** *Debian desktop environment* and *GNOME*; **tick** *SSH server* and *standard system utilities* |
   | GRUB boot loader | **Yes**, on the laptop's disk (`/dev/sda` or `/dev/nvme0n1`) |

3. When it says installation is complete, remove the USB stick and press **Continue**. The laptop reboots to a text login. Log in with your username and password.

### 4. Get Hall Hub and run the installer

With the iPhone hotspot still on, type on the laptop:

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/ShubhamPathania644/hall-hub.git ~/hall-hub
bash ~/hall-hub/setup.sh
```

The installer takes 10–20 minutes. Near the end it asks you to **choose a file sharing password** (you can reuse your laptop password). It:

- installs audio, Bluetooth, the camera software, the music player and the screen kiosk
- downloads the English and Hindi speech models and voices
- sets up the camera, the **HallHub** Wi‑Fi hotspot and file sharing
- stops the laptop from sleeping when the lid is closed
- makes the hub, hotspot and dashboard start automatically at every boot

At the end it prints the **hotspot password**, the **camera password** and the addresses. Write them down. The hotspot and camera passwords are also saved in `~/hall-hub/data/`.

It's safe to run again.

### 5. Set your city (optional)

The weather is set to Mohali. To change it:

```bash
nano ~/hall-hub/config.py
```

Set `CITY`, `CITY_HINDI`, `LATITUDE` and `LONGITUDE`. You can find a city's latitude and longitude on Google Maps: right‑click the city and the first line shows them.

### 6. Add your Claude API key (optional)

Only useful if you'll sometimes plug in an iPhone for internet.

1. Create a key at https://platform.claude.com (**Settings → API keys**) and add credit under **Billing**. Haiku 5.5 is very cheap for this use.
2. On the laptop:
   ```bash
   nano ~/hall-hub/data/anthropic.env
   ```
   Make the line read `ANTHROPIC_API_KEY=sk-ant-...your key...`, then save (Ctrl+O, Enter, Ctrl+X).

This file is never uploaded to GitHub. Keep the key private.

### 7. Pair the soundbar (optional)

Put the soundbar in Bluetooth pairing mode, then on the laptop:

```bash
bluetoothctl
```

Type these one line at a time:

```
power on
agent on
default-agent
scan on          # wait until the soundbar's name appears with an address like AA:BB:CC:DD:EE:FF
scan off
pair AA:BB:CC:DD:EE:FF
trust AA:BB:CC:DD:EE:FF
connect AA:BB:CC:DD:EE:FF
quit
```

Then put that address in `~/hall-hub/config.py` as `SOUNDBAR_MAC = "AA:BB:CC:DD:EE:FF"`. If the soundbar drops, the hub reconnects to it every minute.

### 8. Reboot

```bash
sudo reboot
```

The laptop stops using the iPhone's Wi‑Fi and starts its own **HallHub** hotspot. The dashboard appears on screen by itself. You can unplug the keyboard and turn off the iPhone's hotspot. From now on the laptop only needs power.

### 9. Add songs and photos

Join the **HallHub** Wi‑Fi on your Mac, then in Finder: **Go → Connect to Server** (⌘K) → `smb://hallhub.local` → **Connect**. Sign in with your laptop username and the file sharing password, then pick **Hall Hub**. Drag songs into the **Music** folder and photos into **Pictures** (or another folder: see [Gallery](#gallery)).

Songs are found by their file names, so names like `Tum Hi Ho - Arijit Singh.mp3` work best. Folders inside `Music` are fine.

---

## Using it

### From your MacBook or iPhone (join the HallHub Wi‑Fi first)

| What | Address | Sign in |
|---|---|---|
| Files: songs, photos, everything in your home folder | `smb://hallhub.local` → **Hall Hub** | laptop username + file sharing password |
| Camera recordings | `smb://hallhub.local` → **Camera recordings** (read-only) | same |
| Live camera | http://hallhub.local:8081 | user `hall` + camera password |
| Dashboard: to-do list, now playing, weather | http://hallhub.local:8000 | none |
| Terminal | `ssh hall@hallhub.local` | laptop username + password |

- **iPhone files**: open the **Files** app → **⋯** (top right) → **Connect to Server** → `smb://hallhub.local`.
- **iPhone terminal**: use an SSH app such as Termius.
- **If `hallhub.local` doesn't open**: use `10.42.0.1` instead, for example `http://10.42.0.1:8081`.

While connected to HallHub, a Mac has no internet unless a phone is plugged into the laptop (see below). An iPhone keeps using mobile data and shows "No Internet Connection" under HallHub. That's normal.

### Internet from your iPhone (optional)

Plug the iPhone into the laptop with its charging cable and turn on **Personal Hotspot**. The first time, unlock the iPhone and tap **Trust**.

- Within a minute the hub switches to **🧠 Claude** and refreshes the weather.
- The HallHub hotspot keeps running and shares that internet, so your Mac gets internet too.
- When you unplug the iPhone, the hub goes back to **📴 Offline** by itself.

It uses very little data: a few KB per question, plus a weather update every 15 minutes. An Android phone works the same way with **USB tethering** turned on.

### Two modes (shown at the bottom-left of the screen)

- **🧠 Claude**: internet is available and an API key is set. Talk naturally and ask anything, e.g. "play something romantic by Arijit", "what's the cricket score", "add eggs and bread to the list".
- **📴 Offline**: no internet. The fixed commands below still work.

The hub checks every 30 seconds and switches by itself. Hindi and English are recognised side by side. With `REPLY_LANGUAGE = "hindi"`, replies are in Hindi in both modes.

### Hindi fixed commands (say "Hey Magic", wait for the beep, then speak)

| | |
|---|---|
| Music | गाना चलाओ · अरिजीत सिंह के गाने चलाओ · तुम ही हो चलाओ · अगला गाना · रोको · फिर से चलाओ · बंद करो · कौन सा गाना है · आवाज़ बढ़ाओ · आवाज़ कम करो |
| To-do | दूध लिस्ट में जोड़ो · दूध लिस्ट से हटाओ · लिस्ट में क्या है · लिस्ट साफ़ करो |
| Timer | पांच मिनट का टाइमर लगाओ · आधे घंटे का टाइमर लगाओ |
| Other | मौसम कैसा है · कल का मौसम · कितने बजे हैं · आज कौन सा दिन है · चुटकुला सुनाओ · साउंडबार जोड़ो |

Song files keep their English names. Hindi song names are converted to Latin letters to find them.

### English fixed commands

| | |
|---|---|
| Music | play music · play songs by Arijit Singh · play Tum Hi Ho · next · change the track · pause · resume · stop · what song is this · volume up · raise the volume · turn it up · volume down · lower the volume · turn it down |
| To-do | add milk to my list · remind me to call the plumber · remove milk from my list · what's on my list · clear my list |
| Weather | what's the weather · what's the weather tomorrow |
| Other | what time is it · what's the date · set a timer for ten minutes · tell me a joke · connect the soundbar · what can you do |

With no internet, the weather answer is the last forecast the hub got, and it says which day that was from.

### Gallery

The dashboard shows your photos as stacked cards: the front photo stays for a few seconds (the white bar shows how long), then slides away and the next one comes forward. It loops forever.

- **Which folder**: `GALLERY_DIR` in `config.py`, `~/Pictures` to start with. Folders inside it are included. It can be any folder in your home folder, or on a USB hard disk under `/media` or `/mnt`.
- **How long each photo stays**: `GALLERY_SECONDS` in `config.py`, 10 to start with.
- **Order**: `GALLERY_ORDER = "name"` shows them A to Z, one after another. `"shuffle"` mixes them.

**Change it from your phone or Mac** without touching `config.py`: open the dashboard (http://hallhub.local:8000), tap **Auto-looping · 10s** above the photos, type the folder path (for example `~/Pictures/Goa trip`) and the seconds, then tap **Save**. The laptop screen switches within a few seconds. The **‹ ›** arrows go back and forward on the device you're using.

New photos copied into the folder show up within 5 minutes.

### Screen sleep

If nobody says "Hey Magic" for 10 minutes, the screen turns off and stays black, so anyone walking into the hall sees a laptop that looks switched off. The security camera keeps recording the whole time.

- Say **"Hey Magic"** and the screen comes back on.
- While music is playing, the screen stays on.
- Phones and Macs on the HallHub Wi‑Fi still see the dashboard normally.
- The laptop's power light stays on, and some webcams have a light that shows while recording.

Change the minutes with `SCREEN_OFF_MINUTES` in `config.py` (`0` keeps the screen on all the time).

### Security camera

- Clips are saved when motion is detected, and deleted after 30 days.
- Watch live at http://hallhub.local:8081, or open old clips from the **Camera recordings** share.

---

## Settings

Everything is in `~/hall-hub/config.py`: wake phrase, screen sleep, city, folders, gallery folder and speed, soundbar, reply language, voices, hotspot name. After a change:

```bash
systemctl --user restart hall-hub
```

| Setting | What it does |
|---|---|
| `USE_CLAUDE = False` | Fixed commands only, even when internet is available |
| `WEB_SEARCH = False` | Stops Claude searching the web (billed per search) |
| `REPLY_LANGUAGE = "english"` | Replies in English instead of Hindi |
| `HINDI_VOICE` | `hi_IN-priyamvada-medium.onnx` (default), `hi_IN-pratham-medium.onnx`, or `hi_IN-rohan-medium.onnx` (male, needs Piper 1.5+). Re-run `bash ~/hall-hub/setup.sh` after changing it (needs internet, so plug in the iPhone) |
| `HOTSPOT_NAME` | The Wi‑Fi name. Re-run `setup.sh` after changing it, then reboot |
| `GALLERY_DIR`, `GALLERY_SECONDS`, `GALLERY_ORDER` | The gallery's folder, seconds per photo and order (see [Gallery](#gallery)) |
| `DASHBOARD_ON_NETWORK = False` | Dashboard only on the laptop screen, not on phones |
| `WAKE_PHRASES` | What wakes it up: `("hey magic", "hi magic")`. It ignores everything else, including "Alexa" |
| `WAKE_CONFIDENCE = 0.8` | Use this if it wakes up by mistake (0.65 to start with) |
| `SCREEN_OFF_MINUTES = 10` | Minutes with nobody using it before the screen turns off. `0` keeps it on |
| `SCREEN_ON_WHILE_MUSIC = False` | Lets the screen turn off even while music plays |

To change the hotspot password, put the new one (8 characters or more) in `~/hall-hub/data/hotspot-password.txt`, run `bash ~/hall-hub/setup.sh` again, then reboot.

## Updating

Plug in the iPhone for internet ([see above](#internet-from-your-iphone-optional)), then:

```bash
cd ~/hall-hub && git pull && bash setup.sh && systemctl --user restart hall-hub
```

Your API key, passwords, to-do list, saved weather and downloaded models aren't tracked by git, so updating keeps them.

## Troubleshooting

| Problem | Try |
|---|---|
| See what it hears, and any errors | `journalctl --user -u hall-hub -f` |
| HallHub Wi‑Fi doesn't appear | `nmcli connection up HallHub-hotspot` shows the error. Some Wi‑Fi cards can't make a hotspot. Setup warns about this, and a USB Wi‑Fi dongle that supports "AP mode" fixes it |
| iPhone plugged in but still 📴 Offline | Unlock the iPhone and tap **Trust**, check that Personal Hotspot is on, then look at `nmcli device` |
| Can't sign in to file sharing | Set the password again: `sudo smbpasswd -a $USER` |
| `hallhub.local` not found | Use `10.42.0.1` instead |
| Camera not working | `systemctl status motion` · check the webcam is found: `v4l2-ctl --list-devices` |
| Doesn't wake up | Say "Hey Magic" clearly as two words, closer to the laptop. Check the mic: `wpctl status` |
| Wakes by mistake | `WAKE_CONFIDENCE = 0.8` in `config.py`. Words that sound very close, like "hey Maggie", can still wake it |
| Screen doesn't turn off | Look for `wlopm` and `brightnessctl` errors in `journalctl --user -u hall-hub -f`. Install them with `sudo apt install wlopm brightnessctl` |
| Screen blank after boot | Log in with the USB keyboard and look at `journalctl --user -u hall-hub -b` |
| Need the old Wi‑Fi setup back | `sudo cp /etc/network/interfaces.before-hallhub /etc/network/interfaces`, then reboot |
