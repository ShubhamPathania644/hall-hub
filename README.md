# Hall Hub

Turn an old laptop into a hub that sits in the hall and runs by itself:

- **Voice assistant**: say "Alexa", then ask in Hindi or English. When the internet is up it uses Claude Haiku 5.5. When it's down, it switches to fixed commands that work offline.
- **Music**: finds and plays songs stored on the laptop, through a Bluetooth soundbar.
- **Security camera**: the webcam records motion clips. You can watch live from any phone or Mac on the home Wi‑Fi.
- **Dashboard**: a photo slideshow with clock, weather and a to-do list that the assistant manages.

Built for an Acer laptop (Intel Pentium, 8 GB RAM, 256 GB SSD) running Debian 13 with no desktop, but any similar laptop works.

---

## What you need

| Item | Why |
|---|---|
| The laptop | Built-in webcam, mic, Wi‑Fi and Bluetooth are used |
| A USB stick, 4 GB or more | To install Debian (it will be wiped) |
| A USB keyboard | Only during installation |
| A Mac or PC | To prepare the USB stick and, later, to copy songs and photos |
| A Bluetooth soundbar (optional) | Without one, the laptop speakers are used |
| A Claude API key (optional) | For smart mode. Without one, only the fixed commands work |

---

## Setup

### 1. Make the Debian installer USB (on your Mac)

1. Download the **Debian 13 netinst** image (the `amd64` `.iso`) from https://www.debian.org/distrib/netinst
2. Install **balenaEtcher** (https://etcher.balena.io), choose the `.iso`, choose the USB stick, then click **Flash**.

### 2. Install Debian on the laptop

1. Plug in the USB stick and the USB keyboard. Turn the laptop on and keep tapping **F12** to open the boot menu, then pick the USB stick.
   - If no boot menu appears: tap **F2** at power‑on to open the BIOS, set **F12 Boot Menu** to *Enabled* (Main tab), save with F10, then try again. On some Acers you also need to turn off *Secure Boot*.
2. Choose **Install** (the text installer), then go through the screens:

   | Screen | Answer |
   |---|---|
   | Language / location / keyboard | English · India · American English |
   | Network | Pick your Wi‑Fi and enter its password |
   | Hostname | `hallhub` |
   | Domain name | leave empty |
   | Root password | **leave empty**. Your own user then gets `sudo` |
   | Full name / username / password | anything you'll remember (e.g. user `hall`) |
   | Partitioning | *Guided – use entire disk* → *All files in one partition* → finish → **Yes** |
   | Software selection | **untick** *Debian desktop environment* and *GNOME*; **tick** *SSH server* and *standard system utilities* |
   | GRUB boot loader | **Yes**, on the laptop's disk (`/dev/sda` or `/dev/nvme0n1`) |

3. When it says installation is complete, remove the USB stick and press **Continue**. The laptop reboots to a text login. Log in with your username and password.

### 3. Get Hall Hub and run the installer

On the laptop (or over SSH from your Mac: `ssh hall@hallhub.local`):

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/ShubhamPathania644/hall-hub.git ~/hall-hub
bash ~/hall-hub/setup.sh
```

The installer takes 10–20 minutes. It:

- installs audio, Bluetooth, the camera software, the music player and the screen kiosk
- downloads the English and Hindi speech models and voices
- sets up the camera with a random password (printed at the end and saved in `~/hall-hub/data/camera-password.txt`)
- stops the laptop from sleeping when the lid is closed
- makes the hub and the dashboard start automatically at every boot

It's safe to run again.

### 4. Set your city (optional)

The weather is set to Mohali. To change it:

```bash
nano ~/hall-hub/config.py
```

Set `CITY`, `CITY_HINDI`, `LATITUDE` and `LONGITUDE`. You can find a city's latitude and longitude on Google Maps: right‑click the city and the first line shows them.

### 5. Add your Claude API key (optional, for smart mode)

1. Create a key at https://platform.claude.com (**Settings → API keys**) and add credit under **Billing**. Haiku 5.5 is very cheap for this use.
2. On the laptop:
   ```bash
   nano ~/hall-hub/data/anthropic.env
   ```
   Make the line read `ANTHROPIC_API_KEY=sk-ant-...your key...`, then save (Ctrl+O, Enter, Ctrl+X).

This file is never uploaded to GitHub. Keep the key private.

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

The dashboard appears on screen by itself. You can unplug the keyboard. From now on the laptop only needs power and Wi‑Fi.

### 8. Add songs and photos (from your Mac, on the same Wi‑Fi)

Replace `hall` with your username on the laptop:

```bash
scp -r ~/Music/Hindi  hall@hallhub.local:Music/
scp -r ~/Pictures/Hall hall@hallhub.local:Pictures/
```

Songs are found by their file names, so names like `Tum Hi Ho - Arijit Singh.mp3` work best. Folders inside `Music` are fine.

---

## Using it

### Two modes (shown at the bottom-left of the screen)

- **🧠 Claude**: the internet is up and an API key is set. Talk naturally and ask anything, e.g. "play something romantic by Arijit", "what's the cricket score", "add eggs and bread to the list".
- **📴 Offline**: there's no internet. The fixed commands below still work.

The hub checks the connection every 30 seconds and switches by itself. Hindi and English are recognised side by side. With `REPLY_LANGUAGE = "hindi"`, replies are in Hindi in both modes.

### Hindi fixed commands (say "Alexa", wait for the beep, then speak)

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
| Music | play music · play songs by Arijit Singh · play Tum Hi Ho · next · pause · resume · stop · what song is this · volume up · volume down |
| To-do | add milk to my list · remind me to call the plumber · remove milk from my list · what's on my list · clear my list |
| Weather | what's the weather · what's the weather tomorrow |
| Other | what time is it · what's the date · set a timer for ten minutes · tell me a joke · connect the soundbar · what can you do |

### Security camera

- **Live view**: open http://hallhub.local:8081 in any browser on the home Wi‑Fi. User `hall`, password in `~/hall-hub/data/camera-password.txt`.
- **Recordings**: clips are saved when motion is detected. Copy them to your Mac with:
  ```bash
  scp -r hall@hallhub.local:/var/lib/motion ~/Desktop/hall-recordings
  ```
- Clips older than 30 days are deleted automatically.

---

## Settings

Everything is in `~/hall-hub/config.py`: wake word, city, folders, slideshow speed, soundbar, reply language, voices. After a change:

```bash
systemctl --user restart hall-hub
```

| Setting | What it does |
|---|---|
| `USE_CLAUDE = False` | Fixed commands only, never uses the internet for answers |
| `WEB_SEARCH = False` | Stops Claude searching the web (billed per search) |
| `REPLY_LANGUAGE = "english"` | Replies in English instead of Hindi |
| `HINDI_VOICE` | `hi_IN-priyamvada-medium.onnx` (default), `hi_IN-pratham-medium.onnx`, or `hi_IN-rohan-medium.onnx` (male, needs Piper 1.5+). Re-run `bash ~/hall-hub/setup.sh` after changing it to download the voice. Samples: https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN |
| `WAKE_THRESHOLD = 0.7` | Use this if it wakes up by mistake |

## Updating

```bash
cd ~/hall-hub && git pull && systemctl --user restart hall-hub
```

Your API key, camera password, to-do list and downloaded models aren't tracked by git, so updating keeps them.

## Troubleshooting

| Problem | Try |
|---|---|
| See what it hears, and any errors | `journalctl --user -u hall-hub -f` |
| Camera not working | `systemctl status motion` · check the webcam is found: `v4l2-ctl --list-devices` |
| Doesn't wake up | Speak closer. Check the mic: `wpctl status` |
| Wakes by mistake | `WAKE_THRESHOLD = 0.7` in `config.py` |
| Stuck in 📴 Offline with internet up | Check the key in `~/hall-hub/data/anthropic.env`, and that there's credit under Billing |
| `hallhub.local` not found from the Mac | Use the laptop's IP address instead: run `hostname -I` on the laptop |
| Screen blank after boot | Log in with the USB keyboard and look at `journalctl --user -u hall-hub -b` |
