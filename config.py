"""Hall Hub settings. Change these, then run: systemctl --user restart hall-hub"""
import os

# Wake word. Built-in choices: "alexa", "hey_jarvis", "hey_mycroft"
WAKE_WORD = "alexa"
WAKE_THRESHOLD = 0.5          # raise to 0.7 if it wakes up by mistake

# Weather location (Open-Meteo, free, no account needed)
CITY = "Mohali"
CITY_HINDI = "मोहाली"          # how the Hindi voice says the city
LATITUDE = 30.77
LONGITUDE = 76.69

# Where your songs and slideshow photos are kept (folders inside are fine)
MUSIC_DIR = os.path.expanduser("~/Music")
PHOTOS_DIR = os.path.expanduser("~/Pictures")
SLIDE_SECONDS = 15

# Soundbar Bluetooth address, e.g. "AA:BB:CC:DD:EE:FF" (see README.txt). Empty = laptop speakers
SOUNDBAR_MAC = ""

# Smart mode: when the internet is up, requests go to Claude; otherwise fixed commands.
# The API key goes in data/anthropic.env (see README.txt), not here.
USE_CLAUDE = True
CLAUDE_MODEL = "claude-haiku-5-5"
WEB_SEARCH = True             # lets Claude look up news, scores, prices (billed per search)

# Reply language: "hindi" or "english". In Hindi mode Claude answers in Hindi and the
# Hindi voice speaks it. Offline fixed-command replies stay in English (English voice).
REPLY_LANGUAGE = "hindi"
# Hindi voices: "hi_IN-priyamvada-medium.onnx", "hi_IN-pratham-medium.onnx",
# or "hi_IN-rohan-medium.onnx" (male; needs Piper 1.5+). After changing, re-run setup.sh
HINDI_VOICE = "hi_IN-priyamvada-medium.onnx"

# Speech models (downloaded by setup.sh)
VOICE = "en_US-lessac-medium.onnx"
VOSK_MODEL = "vosk-model-small-en-in-0.4"
VOSK_HINDI_MODEL = "vosk-model-small-hi-0.22"
# Speech recognition languages, run side by side: ("en", "hi"), ("hi",) or ("en",)
SPEECH_LANGUAGES = ("en", "hi")
