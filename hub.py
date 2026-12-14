#!/usr/bin/env python3
"""Hall Hub: voice assistant, music search, to-do list, weather and a dashboard.

English and Hindi speech recognition run side by side. When the internet is up (and an
API key is set), what you say goes to Claude Haiku 5.5, which answers and uses the hub's
tools. When it isn't, the fixed Hindi and English commands in README.md work offline.
"""
import datetime
import difflib
import json
import logging
import math
import os
import random
import re
import socket
import struct
import subprocess
import threading
import time
import urllib.request
import wave
from pathlib import Path
from subprocess import DEVNULL

import anthropic
import sounddevice as sd
from flask import Flask, Response, jsonify, request, send_from_directory
from vosk import KaldiRecognizer, Model as VoskModel

import config
import hindi

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
DATA.mkdir(exist_ok=True)
TODO_FILE = DATA / "todo.json"
TODO_TIMES = DATA / "todo-added.json"    # when each item was added, for the dashboard
PLAYLIST = DATA / "playlist.m3u"
GALLERY_FILE = DATA / "gallery.json"     # folder and seconds changed from the dashboard
GALLERY_ROOTS = (Path.home(), Path("/media"), Path("/mnt"))   # folders the gallery may show
WEATHER_FILE = DATA / "weather.json"     # last forecast, kept for days with no internet
WEATHER_STALE = 3 * 3600                 # older than this, replies say when it's from
MPV_SOCKET = "/tmp/hallhub-mpv.sock"
BEEP = "/tmp/hallhub-beep.wav"
SAY_WAV = "/tmp/hallhub-say.wav"
RATE, BLOCK = 16000, 1280            # 80 ms of audio per block
LISTEN_SECONDS = 7
AUDIO_EXT = {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".wma"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
WAKE_NAME = config.WAKE_PHRASES[0].title()          # "Hey Magic"
HINDI = config.REPLY_LANGUAGE == "hindi"
CITY = config.CITY_HINDI if HINDI else config.CITY

state = {"status": "Starting…", "heard": "", "reply": "", "weather": None, "online": False, "screen": "on"}
last_used = time.time()              # last time someone used the assistant (for screen sleep)
state_lock = threading.Lock()
speak_lock = threading.Lock()
todo_lock = threading.Lock()
music = None
music_gen = 0                        # changes whenever a command touches the music

JOKES = [
    "Why did the computer go to the doctor? It had a virus.",
    "Why was the laptop cold? It left its Windows open.",
    "Parallel lines have so much in common. It's a shame they'll never meet.",
    "I told my wifi a joke. It didn't get the connection.",
    "Why do programmers prefer dark mode? Because light attracts bugs.",
]

NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
NUMBER_WORDS.update({w: 10 * i for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)})
NUMBER_WORDS.update({"a": 1, "an": 1})


def t(english, hindi_text):
    """Pick the reply in the configured language."""
    return hindi_text if HINDI else english


# ---------- shared state ----------

def set_state(**values):
    with state_lock:
        state.update(values)


def get_state(key):
    with state_lock:
        return state[key]


def load_todo():
    try:
        return json.loads(TODO_FILE.read_text())
    except (OSError, ValueError):
        return []


def save_todo(items):
    TODO_FILE.write_text(json.dumps(items, indent=1, ensure_ascii=False))
    try:                                 # forget the times of items that are gone
        times = load_todo_times()
        TODO_TIMES.write_text(json.dumps({k: v for k, v in times.items() if k in items}, ensure_ascii=False))
    except OSError:
        pass


def load_todo_times():
    try:
        return json.loads(TODO_TIMES.read_text())
    except (OSError, ValueError):
        return {}


# ---------- sound ----------

def make_beep():
    with wave.open(BEEP, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * 880 * i / RATE)))
            for i in range(int(RATE * 0.15))))


def say(text):
    print("Hub:", text, flush=True)
    set_state(reply=text)
    with speak_lock:
        was_playing = music_is_playing()
        if was_playing:
            mpv_send("set_property", "pause", True)
        voice = config.HINDI_VOICE if hindi.has_hindi(text) else config.VOICE
        subprocess.run(["piper", "-m", str(BASE / voice), "-f", SAY_WAV],
                       input=text.encode(), stdout=DEVNULL, stderr=DEVNULL)
        subprocess.run(["pw-play", SAY_WAV], stderr=DEVNULL)
        if was_playing:
            mpv_send("set_property", "pause", False)


def change_volume(direction):
    step = "10%+" if direction == "up" else "10%-"
    subprocess.run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", step])
    return t(f"Volume turned {direction}.",
             "आवाज़ बढ़ा दी गई है।" if direction == "up" else "आवाज़ कम कर दी गई है।")


# ---------- music ----------

def mpv_send(*command):
    """Send one command to the running mpv player; returns its reply or None."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(MPV_SOCKET)
            s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
            buf = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    return None
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    if line.strip():
                        msg = json.loads(line)
                        if "error" in msg:
                            return msg
    except (OSError, ValueError):
        return None


def music_alive():
    return music is not None and music.poll() is None


def music_is_playing():
    if not music_alive():
        return False
    reply = mpv_send("get_property", "pause")
    return bool(reply) and reply.get("data") is False


def now_playing():
    if not music_alive():
        return ""
    return (mpv_send("get_property", "media-title") or {}).get("data") or ""


def split_song_name(stem):
    """'03 - Tum Hi Ho - Arijit Singh' -> ('Tum Hi Ho', 'Arijit Singh')."""
    stem = re.sub(r"^\s*\d{1,3}\s*[-._)]\s*", "", stem).replace("_", " ").strip()
    title, _, artist = stem.partition(" - ")
    return title.strip() or stem, artist.strip()


def music_info():
    """What the now-playing card shows, or None when nothing is loaded."""
    if not music_alive():
        return None

    def prop(name):
        return (mpv_send("get_property", name) or {}).get("data")

    path = prop("path")
    if not path:
        return None
    meta = {str(k).lower(): v for k, v in (prop("metadata") or {}).items()}
    title, artist = split_song_name(Path(path).stem)
    pos, count = prop("playlist-pos"), prop("playlist-count") or 0
    upcoming = prop(f"playlist/{pos + 1}/filename") if isinstance(pos, int) and pos + 1 < count else None
    return {
        "title": meta.get("title") or title,
        "artist": meta.get("artist") or artist,
        "album": meta.get("album") or "",
        "position": prop("time-pos") or 0,
        "duration": prop("duration") or 0,
        "paused": prop("pause") is True,
        "index": pos + 1 if isinstance(pos, int) else 0,
        "count": count,
        "next": split_song_name(Path(upcoming).stem)[0] if upcoming else "",
        "path": path,
    }


cover_cache = {}


def cover_art(path):
    """(mime, bytes) of a song's album art: from the file's tags, else cover.jpg/folder.jpg beside it."""
    if path in cover_cache:
        return cover_cache[path]
    art = None
    try:
        import mutagen
        tags = mutagen.File(path)
        if tags is not None:
            pictures = getattr(tags, "pictures", None)          # FLAC, Ogg
            if pictures:
                art = (pictures[0].mime, pictures[0].data)
            elif tags.tags:
                for key in tags.tags.keys():
                    if str(key).startswith("APIC"):                # MP3
                        art = (tags.tags[key].mime, tags.tags[key].data)
                        break
                if not art and "covr" in tags.tags:               # M4A
                    data = tags.tags["covr"][0]
                    art = ("image/png" if getattr(data, "imageformat", 0) == 14 else "image/jpeg", bytes(data))
    except Exception as error:      # a bad file must never stop the hub; mutagen has many error types
        print("Cover art failed:", error, flush=True)
    if not art:
        for name in ("cover.jpg", "folder.jpg", "cover.png", "front.jpg"):
            picture = Path(path).parent / name
            if picture.is_file():
                art = ("image/png" if name.endswith("png") else "image/jpeg", picture.read_bytes())
                break
    if len(cover_cache) > 50:
        cover_cache.clear()
    cover_cache[path] = art
    return art


def stop_music():
    global music, music_gen
    if music_alive():
        music.terminate()
    music = None
    music_gen += 1


def play_files(paths, shuffle=False):
    global music, music_gen
    stop_music()
    PLAYLIST.write_text("\n".join(str(p) for p in paths) + "\n")
    args = ["mpv", "--no-video", "--really-quiet", f"--input-ipc-server={MPV_SOCKET}",
            f"--playlist={PLAYLIST}"]
    if shuffle:
        args.insert(1, "--shuffle")
    music = subprocess.Popen(args, stdout=DEVNULL, stderr=DEVNULL)
    music_gen += 1


def music_control(action):
    global music_gen
    if not music_alive():
        return t("No music is playing.", "अभी कोई गाना नहीं चल रहा।")
    if action not in ("what", "what_is_playing"):
        music_gen += 1
    if action == "pause":
        mpv_send("set_property", "pause", True)
        return t("Paused.", "गाना रोक दिया गया है।")
    if action == "resume":
        mpv_send("set_property", "pause", False)
        return t("Resumed.", "गाना फिर से चल रहा है।")
    if action == "next":
        mpv_send("playlist-next", "force")
        mpv_send("set_property", "pause", False)   # the hub paused it to listen; mpv keeps that
        return t("Skipped to the next song.", "अगला गाना चल रहा है।")
    if action == "stop":
        stop_music()
        return t("Stopped the music.", "गाना बंद कर दिया गया है।")
    title = now_playing()
    if not title:
        return t("I'm not sure what's playing.", "पता नहीं कौन सा गाना है।")
    return t(f"This is {title}.", "गाने का नाम स्क्रीन पर दिख रहा है।")


def simplify(latin):
    """Make Latin spellings comparable: 'Tum Hee Hoo' and 'tum hi ho' both become 'tum hi ho'."""
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", latin.lower().replace("_", " "))
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    for old, new in (("aa", "a"), ("ee", "i"), ("oo", "u"), ("ph", "f"), ("w", "v"), ("z", "j")):
        text = text.replace(old, new)
    return " ".join(text.split())


def scan_music():
    songs = []
    for root, _, files in os.walk(config.MUSIC_DIR):
        for name in files:
            if Path(name).suffix.lower() in AUDIO_EXT:
                songs.append(Path(root, name))
    return songs


def fuzzy_overlap(query_tokens, tokens):
    if not query_tokens:
        return 0
    hits = sum(1 for tok in query_tokens
               if tok in tokens or difflib.get_close_matches(tok, tokens, n=1, cutoff=0.8))
    return hits / len(query_tokens)


def search_songs(query, songs, artist=False):
    if hindi.has_hindi(query):
        query = hindi.transliterate(query)
    q = simplify(query)
    q_tokens = q.split()
    scored = []
    for path in songs:
        title = simplify(path.stem)
        tokens = simplify(os.path.relpath(path, config.MUSIC_DIR)).split()
        overlap = fuzzy_overlap(q_tokens, tokens)
        if artist:
            score = overlap
        else:
            score = max(difflib.SequenceMatcher(None, q, title).ratio(), overlap * 0.95)
        if score >= 0.6:
            scored.append((score, path))
    scored.sort(key=lambda item: -item[0])
    return [path for _, path in scored]


def play_music(query="", mode="all"):
    """mode: "all" (shuffle everything), "artist" (all songs matching query) or "song"."""
    songs = scan_music()
    if not songs:
        return t("There are no songs in the music folder.", "म्यूज़िक फ़ोल्डर में कोई गाना नहीं है।")
    if mode == "all" or not query.strip():
        play_files(songs, shuffle=True)
        return t(f"Shuffling all {len(songs)} songs.", f"सारे {len(songs)} गाने चल रहे हैं।")
    if mode == "artist":
        matches = search_songs(query, songs, artist=True)
        if not matches:
            return t(f"No songs found for {query}.", "ऐसे कोई गाने नहीं मिले।")
        play_files(matches, shuffle=True)
        return t(f"Playing {len(matches)} songs for {query}.", f"{len(matches)} गाने चल रहे हैं।")
    matches = search_songs(query, songs)
    if not matches:
        return t(f"No song found matching {query}.", "यह गाना नहीं मिला।")
    play_files(matches[:1])
    return t(f"Playing {matches[0].stem.replace('_', ' ')}.", "गाना चल रहा है।")


def parse_play(query):
    query = re.sub(r"^(?:the )?(?:song|track) ", "", query).strip()
    if query in {"", "music", "some music", "songs", "some songs", "a song", "something",
                 "anything", "my music", "all songs", "all music"}:
        return play_music(mode="all")
    by_artist = re.match(r"^(?:songs|music|something|anything) (?:by|from|of) (.+)", query)
    if by_artist:
        return play_music(by_artist.group(1), mode="artist")
    return play_music(query, mode="song")


# ---------- to-do list ----------

LIST_WORDS = r"(?:my |the )?(?:(?:to do|todo|to-do|shopping) )?list"


def spoken_item(item):
    """In Hindi replies, only say the item if it is written in Hindi."""
    return item if not HINDI or hindi.has_hindi(item) else ""


def todo_add(item):
    item = item.strip()
    with todo_lock:
        items = load_todo()
        items.append(item)
        times = load_todo_times()
        times.setdefault(item, time.time())
        TODO_TIMES.write_text(json.dumps(times, ensure_ascii=False))
        save_todo(items)
    return t(f"Added {item} to the list.", f"{spoken_item(item)} लिस्ट में जोड़ दिया गया है।".strip())


def todo_remove(item):
    with todo_lock:
        items = load_todo()
        match = difflib.get_close_matches(item.strip(), items, n=1, cutoff=0.5)
        if not match:
            return t(f"{item.strip()} is not on the list.", "यह लिस्ट में नहीं मिला।")
        items.remove(match[0])
        save_todo(items)
    return t(f"Removed {match[0]} from the list.", f"{spoken_item(match[0])} लिस्ट से हटा दिया गया है।".strip())


def todo_clear():
    with todo_lock:
        save_todo([])
    return t("The list is now empty.", "लिस्ट खाली कर दी गई है।")


def todo_read():
    items = load_todo()
    if not items:
        return t("Your list is empty.", "आपकी लिस्ट खाली है।")
    if HINDI and not all(hindi.has_hindi(i) for i in items):
        return f"लिस्ट में {len(items)} चीज़ें हैं, स्क्रीन पर देखिए।"
    return t(f"You have {len(items)} things on your list: " + ", ".join(items) + ".",
             f"लिस्ट में {len(items)} चीज़ें हैं: " + ", ".join(items) + "।")


def parse_todo(text):
    add = (re.match(rf"^(?:add|put) (.+?) (?:to|on|in) {LIST_WORDS}$", text)
           or re.match(r"^remind me to (.+)$", text))
    remove = re.match(rf"^(?:remove|delete|cross off|tick off) (.+?) (?:from|off|on) {LIST_WORDS}$", text)
    if add:
        return todo_add(add.group(1))
    if remove:
        return todo_remove(remove.group(1))
    if "clear" in text or "empty" in text:
        return todo_clear()
    return todo_read()


# ---------- timers ----------

def words_to_number(text):
    total, found = 0, False
    for word in text.split():
        if word.isdigit():
            total += int(word)
            found = True
        elif word in NUMBER_WORDS:
            total += NUMBER_WORDS[word]
            found = True
    return total if found else None


def start_timer(seconds, label):
    seconds = int(seconds)
    if seconds <= 0:
        return t("The timer length must be more than zero.", "टाइमर का समय शून्य से ज़्यादा होना चाहिए।")

    def ring():
        for _ in range(3):
            subprocess.run(["pw-play", BEEP], stderr=DEVNULL)
        say(t(f"Your {label} timer is done.", f"{label} का टाइमर पूरा हो गया।"))

    threading.Timer(seconds, ring).start()
    return t(f"Timer set for {label}.", f"{label} का टाइमर लगा दिया गया है।")


def parse_timer(text):
    match = re.search(r"(?:for|timer) (.+?) (second|minute|hour)s?\b", text)
    amount = words_to_number(match.group(1)) if match else None
    if not amount:
        return timer_help()
    unit = match.group(2)
    seconds = amount * {"second": 1, "minute": 60, "hour": 3600}[unit]
    hindi_unit = {"second": "सेकंड", "minute": "मिनट", "hour": "घंटे"}[unit]
    return start_timer(seconds, t(f"{amount} {unit}{'s' if amount != 1 else ''}", f"{amount} {hindi_unit}"))


def timer_help():
    return t("Say something like: set a timer for five minutes.",
             "ऐसे बोलिए: पांच मिनट का टाइमर लगाओ।")


# ---------- time, date, weather ----------

def time_text():
    now = datetime.datetime.now()
    return hindi.time_text(now) if HINDI else "It's " + now.strftime("%I:%M %p").lstrip("0")


def date_text():
    now = datetime.datetime.now()
    return hindi.date_text(now) if HINDI else "Today is " + now.strftime("%A, %d %B %Y")


def describe_weather(code):
    table = [((0,), "Clear", "☀️"), ((1, 2), "Partly cloudy", "⛅"), ((3,), "Cloudy", "☁️"),
             ((45, 48), "Foggy", "🌫️"), (range(51, 58), "Drizzle", "🌦️"),
             (range(61, 68), "Rain", "🌧️"), (range(71, 78), "Snow", "❄️"),
             (range(80, 83), "Showers", "🌦️"), (range(95, 100), "Thunderstorm", "⛈️")]
    for codes, text, icon in table:
        if code in codes:
            return text, icon
    return "Unknown", "🌡️"


def load_weather():
    try:
        return json.loads(WEATHER_FILE.read_text())
    except (OSError, ValueError):
        return None


def weather_loop():
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={config.LATITUDE}&longitude={config.LONGITUDE}"
           "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code,is_day"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
           "&timezone=auto&forecast_days=2")
    while True:
        try:
            with urllib.request.urlopen(url, timeout=20) as response:
                data = json.load(response)
            daily, current = data["daily"], data["current"]
            now_text, now_icon = describe_weather(current["weather_code"])
            if not current.get("is_day", 1) and current["weather_code"] in (0, 1, 2):
                now_icon = "🌙" if current["weather_code"] == 0 else "☁️"
            tomorrow_text, tomorrow_icon = describe_weather(daily["weather_code"][1])
            weather = {
                "updated": time.time(),
                "city": config.CITY,
                "temp": round(data["current"]["temperature_2m"]),
                "text": now_text, "icon": now_icon,
                "max": round(daily["temperature_2m_max"][0]),
                "min": round(daily["temperature_2m_min"][0]),
                "feels": round(current.get("apparent_temperature", current["temperature_2m"])),
                "humidity": current.get("relative_humidity_2m"),
                "wind": round(current.get("wind_speed_10m") or 0),
                "rain": (daily.get("precipitation_probability_max") or [None])[0],
                "sunrise": (daily.get("sunrise") or [""])[0],
                "sunset": (daily.get("sunset") or [""])[0],
                "tomorrow": {"text": tomorrow_text, "icon": tomorrow_icon,
                             "max": round(daily["temperature_2m_max"][1]),
                             "min": round(daily["temperature_2m_min"][1]),
                             "rain": (daily.get("precipitation_probability_max") or [None, None])[1]},
            }
            set_state(weather=weather)
            WEATHER_FILE.write_text(json.dumps(weather))
            wait = 15 * 60
        except (OSError, ValueError, KeyError, IndexError) as error:
            print("Weather update failed:", error, flush=True)
            wait = 60                    # try again soon: a plugged-in phone may bring internet
        time.sleep(wait)


def weather_text(tomorrow=False):
    w = get_state("weather")
    old = None
    if w and time.time() - w.get("updated", 0) > WEATHER_STALE:
        old = datetime.datetime.fromtimestamp(w.get("updated", 0))
    if HINDI:
        text = hindi.weather_text(w, CITY, tomorrow)
        if old:
            text += f" यह जानकारी {old.day} {hindi.MONTHS[old.month - 1]} की है, तब से इंटरनेट नहीं मिला।"
        return text
    if not w:
        return "I don't have the weather yet. I need internet once to get it."
    if tomorrow:
        tm = w["tomorrow"]
        text = f"Tomorrow in {w['city']}: {tm['text']}, between {tm['min']} and {tm['max']} degrees."
    else:
        text = (f"It's {w['temp']} degrees and {w['text'].lower()} in {w['city']}. "
                f"Today's range is {w['min']} to {w['max']} degrees.")
    if old:
        text += f" That's from {old.strftime('%d %B').lstrip('0')}, the last time I had internet."
    return text


# ---------- bluetooth soundbar ----------

def soundbar_connected():
    info = subprocess.run(["bluetoothctl", "info", config.SOUNDBAR_MAC],
                          capture_output=True, text=True).stdout
    return "Connected: yes" in info


def connect_soundbar():
    if not config.SOUNDBAR_MAC:
        return t("No soundbar is set up yet.", "अभी कोई साउंडबार सेट नहीं है।")
    subprocess.run(["bluetoothctl", "connect", config.SOUNDBAR_MAC],
                   stdout=DEVNULL, stderr=DEVNULL, timeout=30)
    if soundbar_connected():
        return t("Soundbar connected.", "साउंडबार जुड़ गया है।")
    return t("I couldn't reach the soundbar. Is it on?", "साउंडबार से कनेक्शन नहीं हो पा रहा। क्या वह चालू है?")


def soundbar_loop():
    while True:
        try:
            if not soundbar_connected():
                connect_soundbar()
        except (OSError, subprocess.SubprocessError) as error:
            print("Soundbar check failed:", error, flush=True)
        time.sleep(60)


# ---------- internet check ----------

def internet_loop():
    while True:
        try:
            socket.create_connection(("api.anthropic.com", 443), timeout=3).close()
            set_state(online=True)
        except OSError:
            set_state(online=False)
        time.sleep(30)


# ---------- actions shared by Claude and the offline commands ----------

def run_tool(name, args):
    if name == "play_music":
        return play_music(args.get("query", ""), args.get("mode", "song"))
    if name == "music_control":
        action = args.get("action", "")
        return music_control("what" if action == "what_is_playing" else action)
    if name == "change_volume":
        return change_volume(args.get("direction", "up"))
    if name == "add_todo":
        return todo_add(args["item"])
    if name == "remove_todo":
        return todo_remove(args["item"])
    if name == "clear_todo":
        return todo_clear()
    if name == "set_timer":
        return start_timer(args["seconds"], args.get("label") or f"{args['seconds']} seconds")
    if name == "connect_soundbar":
        return connect_soundbar()
    # offline-only intents
    if name == "read_todo":
        return todo_read()
    if name == "weather":
        return weather_text(args.get("tomorrow", False))
    if name == "time":
        return time_text()
    if name == "date":
        return date_text()
    if name == "joke":
        return random.choice(hindi.JOKES if HINDI else JOKES)
    if name == "timer_help":
        return timer_help()
    if name == "help":
        return t("I can play songs, read the weather, set timers, keep your to-do list, "
                 "and tell the time. Try: play songs by Arijit Singh.",
                 "आप मुझसे गाने चलवा सकते हैं, मौसम पूछ सकते हैं, टाइमर लगवा सकते हैं और लिस्ट बनवा सकते हैं। "
                 "बोलिए: अरिजीत सिंह के गाने चलाओ।")
    raise ValueError(f"Unknown tool {name}")


# ---------- offline mode: fixed commands ----------

def english_command(text):
    """Return a reply for a fixed English command, or None if it isn't one."""
    s = text.strip()
    for prefix in ("please ", "can you ", "could you "):
        if s.startswith(prefix):
            s = s[len(prefix):]
    if not s:
        return None
    if s == "play" or s.startswith("play "):
        return parse_play(s[5:].strip())
    if re.search(r"\blist\b", s) or s.startswith("remind me to "):
        return parse_todo(s)
    if "timer" in s:
        return parse_timer(s)
    if re.search(r"\b(weather|temperature|rain)\b", s):
        return weather_text("tomorrow" in s)
    if re.search(r"\b(volume|louder|quieter|softer|sound)\b", s) or re.search(r"\bturn (it )?(up|down)\b", s):
        if re.search(r"\b(up|raise|increase|louder|higher|more)\b", s):
            return change_volume("up")
        if re.search(r"\b(down|lower|decrease|reduce|quieter|softer|less)\b", s):
            return change_volume("down")
    if re.search(r"\b(next|skip)\b", s) or re.search(r"\bchange\b.*\b(track|song|music)\b", s) \
            or re.search(r"\b(another|different) (track|song)\b", s):
        return music_control("next")
    if "pause" in s:
        return music_control("pause")
    if "resume" in s or "continue" in s:
        return music_control("resume")
    if "stop" in s:
        return music_control("stop")
    if "what song" in s or "what's playing" in s or "what is playing" in s:
        return music_control("what")
    if "connect" in s and "sound" in s:
        return connect_soundbar()
    if re.search(r"\btime\b", s):
        return time_text()
    if re.search(r"\b(date|day)\b", s):
        return date_text()
    if "joke" in s:
        return run_tool("joke", {})
    if "what can you do" in s or "help" in s:
        return run_tool("help", {})
    return None


def offline_answer(heard):
    """Try the Hindi commands, then the English ones."""
    intent = hindi.parse(heard.get("hi", ""))
    if intent:
        return run_tool(*intent)
    reply = english_command(heard.get("en", ""))
    if reply:
        return reply
    return t("Sorry, I don't know that one offline.", "माफ़ कीजिए, बिना इंटरनेट के यह नहीं हो पाएगा।")


# ---------- online mode: Claude Haiku 5.5 ----------

claude = anthropic.Anthropic(timeout=30.0, max_retries=1) if (
    config.USE_CLAUDE and os.environ.get("ANTHROPIC_API_KEY")) else None
convo = []
convo_last = 0.0
container_id = None
claude_tools_ran = False

SYSTEM_PROMPT = (
    f"You are Hall Hub, a voice assistant running on a laptop in the hall of a home in "
    f"{config.CITY}, India. People speak to you in English, Hindi or a mix; your reply is "
    "spoken aloud by a text-to-speech voice and shown on a small screen. Keep every reply "
    "short: one or two sentences, under 40 words, with no lists, markdown, emoji or links. "
    "Use the tools to control music, the to-do list, timers, volume and the Bluetooth "
    "soundbar, then confirm briefly what happened. Each request is heard by two speech "
    "recognizers at once, one for English and one for Hindi; usually only one of them makes "
    "sense, and both can contain mistakes, especially in song titles and Indian names. Work "
    "out the most likely meaning rather than asking. Song files are named in Latin letters, "
    "so search for songs using Latin spelling (for example 'tum hi ho', 'arijit singh'), and "
    "when a search finds nothing, try once more with a corrected spelling. Each message "
    "begins with live context (time, weather, to-do list, what is playing); use it to answer "
    "questions about those. Use web search only for questions that need current "
    "information, such as news, scores or prices."
) + (
    " Always reply in simple, everyday spoken Hindi written in Devanagari script, the way "
    "people talk at home; common English words such as music, timer or list are fine, but "
    "write them in Devanagari too (म्यूज़िक, टाइमर, लिस्ट). Write song titles and names in "
    "Devanagari as well, and write numbers as digits. Never use Latin letters in a reply. "
    "Prefer phrasing that doesn't mark the speaker's gender, such as 'गाना चल रहा है'."
    if HINDI else ""
)

CLIENT_TOOLS = [
    {"name": "play_music",
     "description": "Play songs from the home music library (files on this laptop, named in "
                    "Latin letters). mode 'song' plays the best match for a title, 'artist' plays "
                    "every song matching an artist, film or album name, 'all' shuffles everything.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "Song title, artist, film or album in Latin letters; empty for 'all'."},
         "mode": {"type": "string", "enum": ["song", "artist", "all"]}},
         "required": ["query", "mode"]}},
    {"name": "music_control",
     "description": "Control the music that is playing.",
     "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["pause", "resume", "next", "stop", "what_is_playing"]}},
         "required": ["action"]}},
    {"name": "change_volume",
     "description": "Turn the speaker volume up or down by one step.",
     "input_schema": {"type": "object", "properties": {
         "direction": {"type": "string", "enum": ["up", "down"]}},
         "required": ["direction"]}},
    {"name": "add_todo",
     "description": "Add one item to the household to-do list shown on the screen. "
                    "Write the item in the language the user used.",
     "input_schema": {"type": "object", "properties": {
         "item": {"type": "string", "description": "Short item text, e.g. 'दूध लाना' or 'buy milk'."}},
         "required": ["item"]}},
    {"name": "remove_todo",
     "description": "Remove one item (closest match) from the to-do list.",
     "input_schema": {"type": "object", "properties": {"item": {"type": "string"}},
                      "required": ["item"]}},
    {"name": "clear_todo",
     "description": "Remove every item from the to-do list.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "set_timer",
     "description": "Start a countdown timer that beeps and announces when done.",
     "input_schema": {"type": "object", "properties": {
         "seconds": {"type": "integer", "description": "Length of the timer in seconds."},
         "label": {"type": "string", "description": "How to announce it, e.g. '10 मिनट' or 'चावल'."}},
         "required": ["seconds", "label"]}},
    {"name": "connect_soundbar",
     "description": "Reconnect the Bluetooth soundbar.",
     "input_schema": {"type": "object", "properties": {}}},
]


def claude_tools():
    tools = list(CLIENT_TOOLS)
    if config.WEB_SEARCH:
        tools.append({"type": "web_search_20260318", "name": "web_search", "max_uses": 2,
                      "user_location": {"type": "approximate", "city": config.CITY,
                                        "country": "IN", "timezone": "Asia/Kolkata"}})
    return tools


def live_context():
    now = datetime.datetime.now()
    todo = load_todo()
    return "\n".join([
        f"[Live context] {now.strftime('%A, %d %B %Y, %I:%M %p')}",
        f"Weather: {weather_text()} {weather_text(tomorrow=True)}",
        "To-do list: " + ("; ".join(todo) if todo else "empty"),
        "Now playing: " + (now_playing() or "nothing"),
    ])


def describe_heard(heard):
    lines = []
    if "en" in heard:
        lines.append(f'English recognizer heard: "{heard["en"]}"')
    if "hi" in heard:
        lines.append(f'Hindi recognizer heard: "{heard["hi"]}"')
    return "\n".join(lines)


def ask_claude(heard):
    """One spoken request -> Claude (with tools) -> reply text."""
    global convo, convo_last, container_id, claude_tools_ran
    claude_tools_ran = False
    if time.time() - convo_last > 300 or len(convo) > 30:   # start fresh after 5 quiet minutes
        convo, container_id = [], None
    convo_last = time.time()
    convo.append({"role": "user", "content": f"{live_context()}\n\n{describe_heard(heard)}"})
    try:
        for _ in range(8):
            extra = {"container": container_id} if container_id else {}
            response = claude.messages.create(
                model=config.CLAUDE_MODEL,
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=claude_tools(),
                output_config={"effort": "low"},
                messages=convo,
                **extra,
            )
            convo.append({"role": "assistant", "content": response.content})
            if getattr(response, "container", None):
                container_id = response.container.id
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason != "tool_use":
                break
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                claude_tools_ran = True
                try:
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": run_tool(block.name, block.input)})
                except Exception as error:  # report any tool failure back to Claude
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": f"Error: {error}", "is_error": True})
            convo.append({"role": "user", "content": results})
        else:
            raise RuntimeError("Claude took too many steps")
    except Exception:
        convo, container_id = [], None
        raise
    if response.stop_reason == "refusal":
        convo, container_id = [], None
        return t("Sorry, I can't help with that one.", "माफ़ कीजिए, इसमें मदद नहीं हो पाएगी।")
    reply = " ".join(b.text for b in response.content if b.type == "text").strip()
    return reply or t("Done.", "हो गया।")


def answer(heard):
    """Use Claude when online, the fixed commands otherwise (or if Claude fails)."""
    if claude and get_state("online"):
        set_state(status="Thinking…")
        try:
            return ask_claude(heard)
        except anthropic.AuthenticationError:
            print("Claude: the API key was rejected. Using fixed commands.", flush=True)
        except anthropic.RateLimitError:
            print("Claude: rate limited. Using fixed commands.", flush=True)
        except anthropic.APIStatusError as error:
            print(f"Claude: API error {error.status_code}. Using fixed commands.", flush=True)
        except anthropic.APIConnectionError:
            print("Claude: connection failed. Using fixed commands.", flush=True)
            set_state(online=False)
        except RuntimeError as error:
            print(f"Claude: {error}", flush=True)
        if claude_tools_ran:   # don't repeat an action that already happened
            return t("I did part of that, but lost the connection.", "आधा काम हुआ, पर इंटरनेट कट गया।")
    return offline_answer(heard)


# ---------- listening ----------

class WakeListener:
    """Hears the wake phrase and nothing else.

    With a custom openWakeWord model (config.WAKE_MODEL) it uses that. Otherwise the English
    speech model listens with a grammar of only the wake phrases, so any other speech comes
    out as unknown, and a phrase counts only when every word is heard with enough confidence."""

    def __init__(self, english_model):
        custom = BASE / config.WAKE_MODEL if config.WAKE_MODEL else None
        self.oww = self.rec = None
        if custom and custom.is_file():
            from openwakeword.model import Model
            self.oww = Model(wakeword_models=[str(custom)], inference_framework="onnx")
            print("Wake phrase: custom model", custom.name, flush=True)
        else:
            phrases = [p.lower() for p in config.WAKE_PHRASES]
            self.rec = KaldiRecognizer(english_model, RATE, json.dumps(phrases + ["[unk]"]))
            self.rec.SetWords(True)
            self.phrases = set(phrases)
            print("Wake phrase:", " / ".join(phrases), flush=True)

    def heard(self, data):
        if self.oww:
            return max(self.oww.predict(data[:, 0]).values()) > config.WAKE_CONFIDENCE
        if not self.rec.AcceptWaveform(data.tobytes()):
            return False
        result = json.loads(self.rec.Result())
        words = result.get("result", [])
        hit = (result.get("text", "") in self.phrases and words
               and min(w.get("conf", 0) for w in words) >= config.WAKE_CONFIDENCE)
        if result.get("text") and result["text"] != "[unk]":
            print("Wake check:", result["text"], [round(w.get("conf", 0), 2) for w in words], flush=True)
        return bool(hit)

    def reset(self):
        if self.oww:
            self.oww.reset()
        else:
            self.rec.Reset()


def wayland_env():
    """Environment that reaches the kiosk's screen (cage), or None if it isn't running."""
    run = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    sockets = sorted(p.name for p in Path(run).glob("wayland-*") if not p.name.endswith(".lock"))
    return dict(os.environ, XDG_RUNTIME_DIR=run, WAYLAND_DISPLAY=sockets[0]) if sockets else None


def set_screen(on):
    """Turn the laptop's screen fully on or off. The dashboard also goes black, in case
    the display or backlight can't be switched off on this laptop."""
    if get_state("screen") == ("on" if on else "off"):
        return
    set_state(screen="on" if on else "off")
    print("Screen", "on" if on else "off", flush=True)
    if not on:
        time.sleep(2)                    # let the dashboard fade to black first
    for command, env in ((["wlopm", "--on" if on else "--off", "*"], wayland_env()),
                         (["brightnessctl", "-q", "set", "100%" if on else "0"], None)):
        if command[0] == "wlopm" and not env:
            continue
        try:
            subprocess.run(command, env=env, stdout=DEVNULL, stderr=DEVNULL, timeout=10)
        except (OSError, subprocess.SubprocessError) as error:
            print("Screen command failed:", command[0], error, flush=True)


def mark_used():
    global last_used
    last_used = time.time()


def screen_loop():
    """Turns the screen off after config.SCREEN_OFF_MINUTES with nobody using the assistant."""
    while True:
        time.sleep(15)
        try:
            if config.SCREEN_ON_WHILE_MUSIC and music_is_playing():
                mark_used()
            idle = time.time() - last_used
            if idle > config.SCREEN_OFF_MINUTES * 60 and get_state("screen") == "on":
                set_screen(False)
        except Exception as error:       # this loop must keep running whatever happens
            print("Screen check failed:", error, flush=True)


def listen_for_command(stream, recognizers):
    """Feed the same audio to every recognizer; returns {"en": text, "hi": text}."""
    results = {}
    grace = None                     # once one model finishes, give the others ~1 second
    for _ in range(int(LISTEN_SECONDS * RATE / BLOCK)):
        data, _ = stream.read(BLOCK)
        audio = data.tobytes()
        for lang, rec in recognizers.items():
            if lang not in results and rec.AcceptWaveform(audio):
                results[lang] = json.loads(rec.Result()).get("text", "")
        if len(results) == len(recognizers):
            break
        if results:
            grace = 12 if grace is None else grace - 1
            if grace <= 0:
                break
    for lang, rec in recognizers.items():
        if lang not in results:
            results[lang] = json.loads(rec.FinalResult()).get("text", "")
    return results


def heard_text(heard):
    return " / ".join(text for text in (heard.get("hi", ""), heard.get("en", "")) if text)


# ---------- dashboard ----------

app = Flask(__name__, static_folder=None)
logging.getLogger("werkzeug").setLevel(logging.WARNING)


@app.route("/")
def dashboard():
    return send_from_directory(BASE / "static", "index.html")


@app.route("/api/state")
def api_state():
    with state_lock:
        snapshot = dict(state)
    snapshot["todo"] = load_todo()
    times = load_todo_times()
    snapshot["todo_items"] = [{"text": item, "added": times.get(item)} for item in snapshot["todo"]]
    info = music_info()
    if info:
        info.pop("path")
    snapshot["song"] = info
    snapshot["now_playing"] = now_playing()
    snapshot["paused"] = bool(snapshot["now_playing"]) and not music_is_playing()
    snapshot["mode"] = "claude" if (claude and snapshot["online"]) else "offline"
    snapshot["gallery"] = gallery_settings()
    return jsonify(snapshot)


def gallery_settings():
    settings = {"folder": config.GALLERY_DIR, "seconds": config.GALLERY_SECONDS}
    try:
        saved = json.loads(GALLERY_FILE.read_text())
        settings.update({key: saved[key] for key in settings if key in saved})
    except (OSError, ValueError):
        pass
    return settings


def allowed_folder(folder):
    return any(folder == root or root in folder.parents for root in GALLERY_ROOTS)


@app.route("/api/cover")
def api_cover():
    info = music_info()
    art = cover_art(info["path"]) if info else None
    if not art:
        return Response(status=404)
    return Response(art[1], mimetype=art[0], headers={"Cache-Control": "max-age=3600"})


@app.route("/api/photos")
def api_photos():
    folder = gallery_settings()["folder"]
    photos = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if Path(name).suffix.lower() in PHOTO_EXT and not name.startswith("."):
                photos.append(os.path.relpath(os.path.join(root, name), folder))
    if config.GALLERY_ORDER == "shuffle":
        random.shuffle(photos)
    else:
        photos.sort(key=str.lower)
    return jsonify({"photos": photos, "folder": folder, "title": Path(folder).name or folder})


@app.route("/api/gallery", methods=["POST"])
def api_gallery():
    body = request.get_json(silent=True) or {}
    settings = gallery_settings()
    if "seconds" in body:
        try:
            seconds = int(body["seconds"])
        except (TypeError, ValueError):
            return jsonify(error="Seconds must be a whole number."), 400
        if not 3 <= seconds <= 3600:
            return jsonify(error="Pick between 3 and 3600 seconds."), 400
        settings["seconds"] = seconds
    if "folder" in body:
        folder = Path(os.path.expanduser(str(body["folder"]).strip())).resolve()
        if not folder.is_dir():
            return jsonify(error=f"There's no folder {folder} on the laptop."), 400
        if not allowed_folder(folder):
            return jsonify(error="Pick a folder inside your home folder, /media or /mnt."), 400
        settings["folder"] = str(folder)
    GALLERY_FILE.write_text(json.dumps(settings))
    return jsonify(settings)


@app.route("/photos/<path:name>")
def photo(name):
    return send_from_directory(gallery_settings()["folder"], name)


# ---------- main ----------

def main():
    set_state(weather=load_weather())
    host = "0.0.0.0" if config.DASHBOARD_ON_NETWORK else "127.0.0.1"
    threading.Thread(target=lambda: app.run(host=host, port=8000, use_reloader=False),
                     daemon=True).start()
    threading.Thread(target=weather_loop, daemon=True).start()
    threading.Thread(target=internet_loop, daemon=True).start()
    if config.SOUNDBAR_MAC:
        threading.Thread(target=soundbar_loop, daemon=True).start()
    if config.SCREEN_OFF_MINUTES:
        threading.Thread(target=screen_loop, daemon=True).start()
    if config.USE_CLAUDE and not claude:
        print("No ANTHROPIC_API_KEY set: using fixed commands only.", flush=True)
    subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "0"], stderr=DEVNULL)
    subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", "1.0"], stderr=DEVNULL)

    english = VoskModel(str(BASE / config.VOSK_MODEL))   # also hears the wake phrase
    wake = WakeListener(english)
    speech_models = {"en": english}
    if "hi" in config.SPEECH_LANGUAGES:
        speech_models["hi"] = VoskModel(str(BASE / config.VOSK_HINDI_MODEL))
    if "en" not in config.SPEECH_LANGUAGES:
        del speech_models["en"]
    make_beep()
    say(t("Hall hub ready.", "हॉल हब तैयार है।"))

    while True:
        set_state(status=f"Say “{WAKE_NAME}”")
        with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=BLOCK) as stream:
            while True:
                data, _ = stream.read(BLOCK)
                if wake.heard(data):
                    break
            mark_used()
            threading.Thread(target=set_screen, args=(True,), daemon=True).start()
            was_playing, gen = music_is_playing(), music_gen
            if was_playing:
                mpv_send("set_property", "pause", True)
            subprocess.Popen(["pw-play", BEEP], stderr=DEVNULL)
            set_state(status="Listening…", heard="", reply="")
            recognizers = {lang: KaldiRecognizer(model, RATE) for lang, model in speech_models.items()}
            heard = listen_for_command(stream, recognizers)
        wake.reset()
        print("Heard:", heard, flush=True)
        set_state(status="Working…", heard=heard_text(heard))
        if any(heard.values()):
            say(answer(heard))
        if was_playing and gen == music_gen:
            mpv_send("set_property", "pause", False)
        mark_used()


if __name__ == "__main__":
    main()
