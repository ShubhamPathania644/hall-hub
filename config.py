"""Hall Hub settings. Change these, then run: systemctl --user restart hall-hub"""
import os

# Wake phrase: the hub answers only after hearing one of these (it ignores "Alexa" and everything else).
WAKE_PHRASES = ("hey magic", "hi magic")
WAKE_CONFIDENCE = 0.65        # 0 to 1: raise to 0.8 if it wakes up by mistake, lower to 0.5 if it misses you
# Optional: a custom-trained openWakeWord model for the phrase, e.g. "models/hey_magic.onnx".
# When the file exists it is used instead of the speech model (more accurate, see README.md).
WAKE_MODEL = "models/hey_magic.onnx"

# Screen sleep: after this many minutes with nobody using the assistant, the screen goes
# completely dark and the laptop looks switched off. The camera keeps recording.
# Saying the wake phrase turns the screen back on. 0 = never turn the screen off.
SCREEN_OFF_MINUTES = 10
SCREEN_ON_WHILE_MUSIC = True  # keep the screen on while a song is playing

# Weather location (Open-Meteo, free, no account needed)
CITY = "Mohali"
CITY_HINDI = "मोहाली"          # how the Hindi voice says the city
LATITUDE = 30.77
LONGITUDE = 76.69

# Where your songs are kept (folders inside are fine)
MUSIC_DIR = os.path.expanduser("~/Music")

# Gallery: the photos shown as stacked cards, one after another (folders inside are fine).
# Starting values: you can also change the folder and the seconds from the dashboard on
# your phone (tap the "Auto-looping" button). Those changes are kept in data/gallery.json.
GALLERY_DIR = os.path.expanduser("~/Pictures")   # e.g. "/media/hdd/Photos/Goa trip"
GALLERY_SECONDS = 10                             # how long each photo stays in front
GALLERY_ORDER = "name"                           # "name" (A to Z) or "shuffle"

# Soundbar Bluetooth address, e.g. "AA:BB:CC:DD:EE:FF" (see README.md). Empty = laptop speakers
SOUNDBAR_MAC = ""

# Smart mode: when the internet is up, requests go to Claude; otherwise fixed commands.
# The API key goes in data/anthropic.env (see README.md), not here.
USE_CLAUDE = True
CLAUDE_MODEL = "claude-haiku-5-5"
WEB_SEARCH = True             # lets Claude look up news, scores, prices (billed per search)

# Reply language: "hindi" or "english". In Hindi mode Claude answers in Hindi and the
# Hindi voice speaks it. Offline fixed-command replies are in Hindi too.
REPLY_LANGUAGE = "hindi"
# Hindi voices: "hi_IN-priyamvada-medium.onnx", "hi_IN-pratham-medium.onnx",
# or "hi_IN-rohan-medium.onnx" (male; needs Piper 1.5+). After changing, re-run setup.sh
HINDI_VOICE = "hi_IN-priyamvada-medium.onnx"

# Hotspot: the laptop makes its own Wi-Fi, so your phone and Mac can reach it with no
# home internet. setup.sh creates it; the password is in data/hotspot-password.txt
HOTSPOT_NAME = "HallHub"
# Let phones and Macs on the hotspot open the dashboard at http://hallhub.local:8000
DASHBOARD_ON_NETWORK = True

# Speech models (downloaded by setup.sh)
VOICE = "en_US-lessac-medium.onnx"
VOSK_MODEL = "vosk-model-small-en-in-0.4"
VOSK_HINDI_MODEL = "vosk-model-small-hi-0.22"
# Speech recognition languages, run side by side: ("en", "hi"), ("hi",) or ("en",)
SPEECH_LANGUAGES = ("en", "hi")
