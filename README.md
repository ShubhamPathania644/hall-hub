# Hall Hub

Turn an old laptop into a hub that sits in the hall and runs by itself. **It doesn't need home internet.**

- **Voice assistant**: say "Hey Magic", then ask in Hindi or English. Speech is understood on the laptop itself, so it works with no internet and costs nothing to use. It knows over 60 commands: music, volume, to-do list, timers, alarms, reminders, weather, sums and more.
- **Music**: finds and plays songs stored on the laptop, through a Bluetooth soundbar.
- **Security camera**: the webcam records motion clips and keeps them for 30 days.
- **Its own Wi‑Fi hotspot**: your MacBook or iPhone joins it to open the files, live camera, dashboard and terminal.
- **Dashboard**: a photo gallery of stacked cards from any folder you pick, with clock, weather and a to-do list that the assistant manages.

Built for an Acer laptop (Intel Pentium, 8 GB RAM, 256 GB SSD) running Debian 13 with no desktop, but any similar laptop works.

---

## What works without internet

| Works offline | Needs internet |
|---|---|
| "Hey Magic" wake phrase, Hindi + English speech recognition, voice replies, every voice command | Weather updates. The last forecast stays on screen, marked with its date |
| Music, volume, Bluetooth soundbar | Updates (`git pull`, Debian security updates) |
| To-do list, timers, alarms, reminders, stopwatch, time, date, sums, jokes | |
| Camera recording, live view and recordings over the hotspot | |
| Photo gallery, clock, file sharing over the hotspot | |

Internet is needed **once, for setup**: about 1–2 GB, taken from your iPhone's Personal Hotspot. After that, plugging in an iPhone by USB refreshes the weather whenever you want ([see below](#internet-from-your-iphone-optional)).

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

### 6. Pair the soundbar (optional)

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

### 7. Reboot

```bash
sudo reboot
```

The laptop stops using the iPhone's Wi‑Fi and starts its own **HallHub** hotspot. The dashboard appears on screen by itself. You can unplug the keyboard and turn off the iPhone's hotspot. From now on the laptop only needs power.

### 8. Add songs and photos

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

- Within a minute the hub refreshes the weather.
- The HallHub hotspot keeps running and shares that internet, so your Mac gets internet too.
- The voice assistant works the same with or without it.

It uses very little data: a weather update every 15 minutes. An Android phone works the same way with **USB tethering** turned on.

### Voice commands (say "Hey Magic", wait for the beep, then speak)

Everything is understood on the laptop: no internet, no account, no cost per question. Hindi and English are recognised side by side, so either works at any time. `REPLY_LANGUAGE` picks the language of the spoken replies. Each line below lists a few ways to say the same thing.

#### Hindi

| | |
|---|---|
| Play | गाना चलाओ · अरिजीत सिंह के गाने चलाओ · तुम ही हो चलाओ · सारे गाने मिलाकर चलाओ |
| Control | अगला गाना · गाना बदलो · पिछला गाना · रोको · फिर से चलाओ · बंद करो · गाना शुरू से चलाओ |
| Seek, repeat, shuffle | गाना तीस सेकंड आगे करो · गाना पीछे करो · ये गाना रिपीट करो · रिपीट बंद करो · शफल करो · शफल बंद करो |
| About the song | कौन सा गाना है · ये गाना किसने गाया है · कितने गाने हैं |
| Volume | आवाज़ बढ़ाओ · आवाज़ कम करो · आवाज़ पचास पर करो · पूरी आवाज़ करो · आवाज़ बंद करो · आवाज़ चालू करो · आवाज़ कितनी है |
| To-do | दूध लिस्ट में जोड़ो · दूध लिस्ट से हटाओ · लिस्ट में क्या है · लिस्ट में कितनी चीज़ें हैं · लिस्ट साफ़ करो |
| Timer | पांच मिनट का टाइमर लगाओ · डेढ़ घंटे का टाइमर लगाओ · टाइमर में कितना समय बचा है · टाइमर बंद करो |
| Alarm | सुबह छह बजे का अलार्म लगाओ · सुबह साढ़े छह बजे जगा देना · सवा सात बजे का अलार्म · कौन से अलार्म लगे हैं · अलार्म हटाओ |
| Reminder | दस मिनट बाद याद दिलाना कि दूध उबल रहा है |
| Stopwatch | स्टॉपवॉच शुरू करो · स्टॉपवॉच कितनी हुई · स्टॉपवॉच बंद करो |
| Weather | मौसम कैसा है · कल का मौसम · कल बारिश होगी क्या · सूरज कब डूबेगा · हवा में नमी कितनी है |
| Time and date | कितने बजे हैं · आज कौन सा दिन है · कल कौन सा दिन है |
| Laptop | स्क्रीन बंद करो · स्क्रीन चालू करो · बैटरी कितनी है · वाईफ़ाई का पासवर्ड क्या है · इंटरनेट चल रहा है क्या · साउंडबार जोड़ो · साउंडबार हटाओ |
| Sums and fun | पच्चीस गुणा चार कितना होता है · सौ भाग पांच · दो सौ पचास जमा पचास · सिक्का उछालो · पासा फेंको · कोई नंबर बताओ · चुटकुला सुनाओ |
| Other | नमस्ते · धन्यवाद · फिर से बोलो · तुम क्या कर सकते हो |

Song files keep their English names. Hindi song names are converted to Latin letters to find them.

#### English

| | |
|---|---|
| Play | play music · play songs by Arijit Singh · play Tum Hi Ho · shuffle all songs · play something else |
| Control | next · skip · change the track · previous song · go back · pause · resume · stop · restart the song · play it again |
| Seek, repeat, shuffle | skip ahead thirty seconds · go back ten seconds · fast forward · rewind · repeat this song · turn off repeat · shuffle on · shuffle off |
| About the song | what song is this · who sings this · how many songs do I have |
| Volume | volume up · raise the volume · turn it up · volume down · lower the volume · set the volume to fifty · volume five (50%) · max volume · mute · unmute · what's the volume |
| To-do | add milk to my list · remind me to call the plumber · remove milk from my list · what's on my list · how many things are on my list · clear my list |
| Timer | set a timer for ten minutes · set a five minute timer · set a timer for an hour and a half · how much time is left · cancel the timer |
| Alarm | set an alarm for six thirty am · wake me up at seven in the morning · alarm for quarter to eight · what alarms do I have · cancel my alarms |
| Reminder | remind me in ten minutes to check the rice · remind me to call mom in half an hour |
| Stopwatch | start the stopwatch · how long on the stopwatch · stop the stopwatch |
| Weather | what's the weather · what's the weather tomorrow · will it rain tomorrow · when is sunset · what's the humidity · how windy is it |
| Time and date | what time is it · what's the date · what day is tomorrow |
| Laptop | turn off the screen · turn on the screen · what's the battery · what's the Wi-Fi password · is the internet working · connect the soundbar · disconnect the soundbar |
| Sums and fun | what is twenty five times four · one hundred divided by eight · ten percent of two hundred and fifty · flip a coin · roll a dice · pick a number between one and ten · tell me a joke |
| Other | hello · thank you · say that again · never mind · what can you do |

Good to know:

- An alarm rings once, at its time, then is removed. Without "am"/"pm" (or सुबह/शाम), it is set for the next time that hour comes round. Alarms are kept if the laptop restarts; timers, reminders and the stopwatch are not.
- A muted hub can't speak its replies, but it still hears "Hey Magic, unmute".
- "Disconnect the soundbar" stops the hub reconnecting it every minute, until you say "connect the soundbar".
- The Wi‑Fi password is spoken letter by letter and shown on the screen, for guests.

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

Your passwords, to-do list, alarms, saved weather and downloaded models aren't tracked by git, so updating keeps them.

## Troubleshooting

| Problem | Try |
|---|---|
| See what it hears, and any errors | `journalctl --user -u hall-hub -f` |
| HallHub Wi‑Fi doesn't appear | `nmcli connection up HallHub-hotspot` shows the error. Some Wi‑Fi cards can't make a hotspot. Setup warns about this, and a USB Wi‑Fi dongle that supports "AP mode" fixes it |
| iPhone plugged in but the weather doesn't update | Unlock the iPhone and tap **Trust**, check that Personal Hotspot is on, then look at `nmcli device` |
| It didn't understand a command | `journalctl --user -u hall-hub -f` shows what each recogniser heard (`Heard:`) and the command it picked (`Command:`). Speak after the beep, and use the wording in the tables above |
| Can't sign in to file sharing | Set the password again: `sudo smbpasswd -a $USER` |
| `hallhub.local` not found | Use `10.42.0.1` instead |
| Camera not working | `systemctl status motion` · check the webcam is found: `v4l2-ctl --list-devices` |
| Doesn't wake up | Say "Hey Magic" clearly as two words, closer to the laptop. Check the mic: `wpctl status` |
| Wakes by mistake | `WAKE_CONFIDENCE = 0.8` in `config.py`. Words that sound very close, like "hey Maggie", can still wake it |
| Screen doesn't turn off | Look for `wlopm` and `brightnessctl` errors in `journalctl --user -u hall-hub -f`. Install them with `sudo apt install wlopm brightnessctl` |
| Screen blank after boot | Log in with the USB keyboard and look at `journalctl --user -u hall-hub -b` |
| Need the old Wi‑Fi setup back | `sudo cp /etc/network/interfaces.before-hallhub /etc/network/interfaces`, then reboot |
