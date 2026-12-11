#!/bin/bash
# Hall Hub installer for Debian 13 (no desktop). Run as your normal user: bash setup.sh
set -euo pipefail
if [ "$(id -u)" -eq 0 ]; then echo "Run this as your normal user, not root."; exit 1; fi

SRC="$(cd "$(dirname "$0")" && pwd)"
DIR="$HOME/hall-hub"
if [ "$SRC" != "$DIR" ]; then mkdir -p "$DIR"; cp -r "$SRC"/. "$DIR"/; fi
mkdir -p "$HOME/Music" "$HOME/Pictures" "$DIR/data"

echo "== Installing system packages =="
sudo apt update
sudo apt install -y python3-venv python3-dev libportaudio2 \
  pipewire pipewire-pulse pipewire-alsa wireplumber libspa-0.2-bluetooth bluez \
  mpv cage chromium fonts-dejavu fonts-noto-core fonts-noto-color-emoji brightnessctl \
  motion v4l-utils avahi-daemon cron unzip wget curl
sudo usermod -aG audio,video,bluetooth,motion "$USER"

echo "== Installing Python packages =="
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install --upgrade pip
"$DIR/venv/bin/pip" install anthropic flask vosk sounddevice numpy piper-tts onnxruntime \
  tqdm scipy scikit-learn requests
# openwakeword asks for tflite-runtime, which has no build for this Python; it runs on onnx instead
"$DIR/venv/bin/pip" install --no-deps openwakeword
"$DIR/venv/bin/python" -c "from openwakeword.utils import download_models; download_models()"

echo "== Downloading speech models =="
cd "$DIR"
if [ ! -d vosk-model-small-en-in-0.4 ]; then
  wget -q --show-progress https://alphacephei.com/vosk/models/vosk-model-small-en-in-0.4.zip
  unzip -q vosk-model-small-en-in-0.4.zip && rm vosk-model-small-en-in-0.4.zip
fi
if [ ! -d vosk-model-small-hi-0.22 ]; then
  wget -q --show-progress https://alphacephei.com/vosk/models/vosk-model-small-hi-0.22.zip
  unzip -q vosk-model-small-hi-0.22.zip && rm vosk-model-small-hi-0.22.zip
fi
for f in en_US-lessac-medium.onnx en_US-lessac-medium.onnx.json; do
  [ -f "$f" ] || wget -q --show-progress "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/$f"
done
HINDI_VOICE="$(cd "$DIR" && python3 -c 'import config; print(config.HINDI_VOICE)')"
HINDI_SPEAKER="$(echo "$HINDI_VOICE" | cut -d- -f2)"
for f in "$HINDI_VOICE" "$HINDI_VOICE.json"; do
  [ -f "$f" ] || wget -q --show-progress "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/$HINDI_SPEAKER/medium/$f"
done

echo "== Setting up the security camera =="
CONF=/etc/motion/motion.conf
set_motion() {
  if sudo grep -qE "^[#; ]*$1( |$)" "$CONF"; then
    sudo sed -i -E "s|^[#; ]*$1( .*)?$|$1 $2|" "$CONF"
  else
    echo "$1 $2" | sudo tee -a "$CONF" >/dev/null
  fi
}
CAM_PASS_FILE="$DIR/data/camera-password.txt"
[ -f "$CAM_PASS_FILE" ] || tr -dc 'a-zA-Z0-9' </dev/urandom | head -c 12 > "$CAM_PASS_FILE"
set_motion video_device /dev/video0
set_motion width 1280
set_motion height 720
set_motion framerate 8
set_motion threshold 1500
set_motion event_gap 30
set_motion movie_output on
set_motion movie_codec mp4
set_motion picture_output off
set_motion target_dir /var/lib/motion
set_motion text_left HALL
set_motion stream_localhost off
set_motion stream_port 8081
set_motion stream_maxrate 5
set_motion stream_auth_method 2
set_motion stream_authentication "hall:$(cat "$CAM_PASS_FILE")"
sudo systemctl enable --now motion
sudo systemctl restart motion
echo '0 3 * * * root find /var/lib/motion -type f -mtime +30 -delete' | sudo tee /etc/cron.d/hallcam-cleanup >/dev/null

echo "== Keeping the laptop awake =="
sudo mkdir -p /etc/systemd/logind.conf.d
sudo tee /etc/systemd/logind.conf.d/hall-hub.conf >/dev/null <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
EOF
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target

echo "== Claude API key file =="
ENV_FILE="$DIR/data/anthropic.env"
[ -f "$ENV_FILE" ] || echo "ANTHROPIC_API_KEY=" > "$ENV_FILE"
chmod 600 "$ENV_FILE"

echo "== Starting the hub automatically =="
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/hall-hub.service" <<EOF
[Unit]
Description=Hall Hub voice assistant and dashboard
After=pipewire.service wireplumber.service

[Service]
WorkingDirectory=$DIR
Environment=PATH=$DIR/venv/bin:/usr/local/bin:/usr/bin:/bin
EnvironmentFile=-$DIR/data/anthropic.env
ExecStart=$DIR/venv/bin/python $DIR/hub.py
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
EOF
sudo loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable hall-hub.service

echo "== Showing the dashboard on screen at startup =="
sudo mkdir -p /etc/systemd/system/getty@tty1.service.d
sudo tee /etc/systemd/system/getty@tty1.service.d/autologin.conf >/dev/null <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $USER --noclear %I \$TERM
EOF
if ! grep -q "hall-hub kiosk" "$HOME/.bash_profile" 2>/dev/null; then
  cat >> "$HOME/.bash_profile" <<'EOF'
# hall-hub kiosk
[ -f ~/.profile ] && . ~/.profile
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ "$(tty)" = "/dev/tty1" ]; then
  brightnessctl -q set 100% || true
  until curl -s -o /dev/null http://127.0.0.1:8000; do sleep 2; done
  exec cage -s -- chromium --kiosk --noerrdialogs --disable-infobars --no-first-run \
    --disable-session-crashed-bubble --password-store=basic http://127.0.0.1:8000
fi
EOF
fi

echo
echo "Setup finished."
echo "Camera live view (from a phone or Mac on the same Wi-Fi): http://$(hostname).local:8081"
echo "  user: hall   password: $(cat "$CAM_PASS_FILE")"
echo "Next: add your Claude API key and pair your soundbar (see README.txt), then run: sudo reboot"
