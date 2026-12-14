#!/usr/bin/env python3
"""Hall Hub: voice assistant, music search, to-do list, weather and a dashboard.

Everything runs on the laptop, with no internet and no paid services: English and Hindi
speech recognition run side by side, and the commands listed in README.md are matched
offline. Internet, when there is some, is only used to refresh the weather.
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

state = {"status": "Starting…", "heard": "", "reply": "", "weather": None, "online": False, "screen": "on",
         "panel_until": 0}         # the commands panel is open on the laptop screen until this time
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
    global last_spoken
    last_spoken = text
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


SINK = "@DEFAULT_AUDIO_SINK@"


def wpctl(*args):
    return subprocess.run(["wpctl", *args], capture_output=True, text=True).stdout


def change_volume(direction):
    wpctl("set-mute", SINK, "0")
    wpctl("set-volume", "-l", "1.0", SINK, "10%+" if direction == "up" else "10%-")
    return t(f"Volume turned {direction}.",
             "आवाज़ बढ़ा दी गई है।" if direction == "up" else "आवाज़ कम कर दी गई है।")


def set_volume(percent):
    percent = max(0, min(100, int(percent)))
    wpctl("set-mute", SINK, "0")
    wpctl("set-volume", "-l", "1.0", SINK, f"{percent / 100:.2f}")
    return t(f"Volume set to {percent} percent.", f"आवाज़ {percent} पर कर दी गई है।")


def mute(on=True):
    wpctl("set-mute", SINK, "1" if on else "0")
    if on:
        return t("Muted. Say Hey Magic, unmute, to bring the sound back.",
                 "आवाज़ बंद कर दी गई है। वापस लाने के लिए बोलिए: आवाज़ चालू करो।")
    return t("The sound is back on.", "आवाज़ चालू कर दी गई है।")


def volume_level():
    out = wpctl("get-volume", SINK)          # e.g. "Volume: 0.40" or "Volume: 0.40 [MUTED]"
    match = re.search(r"(\d+(?:\.\d+)?)", out)
    if not match:
        return t("I couldn't read the volume.", "आवाज़ का पता नहीं चल पाया।")
    percent = round(float(match.group(1)) * 100)
    if "MUTED" in out:
        return t(f"The sound is muted. The volume is at {percent} percent.",
                 f"आवाज़ बंद है। वॉल्यूम {percent} पर है।")
    return t(f"The volume is at {percent} percent.", f"आवाज़ {percent} पर है।")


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


KEEPS_RESUME = {"what", "who", "shuffle_on", "shuffle_off", "repeat_on", "repeat_off"}


def unpause():
    """The hub pauses music while it listens; a command that moves playback starts it again."""
    mpv_send("set_property", "pause", False)


def music_control(action):
    global music_gen
    if action == "what_is_playing":
        action = "what"
    if not music_alive():
        return t("No music is playing.", "अभी कोई गाना नहीं चल रहा।")
    if action not in KEEPS_RESUME:   # these leave the music to resume after the reply
        music_gen += 1
    if action == "pause":
        mpv_send("set_property", "pause", True)
        return t("Paused.", "गाना रोक दिया गया है।")
    if action == "resume":
        unpause()
        return t("Resumed.", "गाना फिर से चल रहा है।")
    if action == "next":
        mpv_send("playlist-next", "force")
        unpause()                    # mpv keeps the pause the hub set to listen
        return t("Skipped to the next song.", "अगला गाना चल रहा है।")
    if action == "previous":
        pos = (mpv_send("get_property", "playlist-pos") or {}).get("data")
        if not pos:
            mpv_send("seek", 0, "absolute")
            unpause()
            return t("This is the first song, so I started it again.",
                     "यह पहला गाना है, इसलिए शुरू से चला दिया है।")
        mpv_send("playlist-prev", "force")
        unpause()
        return t("Playing the previous song.", "पिछला गाना चल रहा है।")
    if action == "restart":
        mpv_send("seek", 0, "absolute")
        unpause()
        return t("Playing this song from the start.", "गाना शुरू से चल रहा है।")
    if action == "stop":
        stop_music()
        return t("Stopped the music.", "गाना बंद कर दिया गया है।")
    if action in ("shuffle_on", "shuffle_off"):
        on = action == "shuffle_on"
        mpv_send("playlist-shuffle" if on else "playlist-unshuffle")
        return t("Shuffle is on." if on else "Shuffle is off.",
                 "गाने अब मिलाकर चलेंगे।" if on else "गाने अब क्रम से चलेंगे।")
    if action in ("repeat_on", "repeat_off"):
        on = action == "repeat_on"
        mpv_send("set_property", "loop-file", "inf" if on else "no")
        return t("This song will repeat." if on else "Repeat is off.",
                 "यह गाना बार-बार चलेगा।" if on else "रिपीट बंद कर दिया गया है।")
    if action == "who":
        artist = (music_info() or {}).get("artist")
        if not artist:
            return t("I don't know who sings this one.", "इस गाने के गायक का पता नहीं।")
        return t(f"This is {artist}.", f"यह गाना {artist} का है।" if hindi.has_hindi(artist)
                 else "गायक का नाम स्क्रीन पर दिख रहा है।")
    title = now_playing()
    if not title:
        return t("I'm not sure what's playing.", "पता नहीं कौन सा गाना है।")
    return t(f"This is {title}.", "गाने का नाम स्क्रीन पर दिख रहा है।")


def seek_music(seconds):
    global music_gen
    if not music_alive():
        return t("No music is playing.", "अभी कोई गाना नहीं चल रहा।")
    music_gen += 1
    mpv_send("seek", int(seconds), "relative")
    unpause()
    amount = speak_duration(abs(seconds))
    if seconds > 0:
        return t(f"Skipped ahead {amount}.", f"गाना {amount} आगे कर दिया है।")
    return t(f"Went back {amount}.", f"गाना {amount} पीछे कर दिया है।")


def song_count():
    count = len(scan_music())
    return t(f"You have {count} songs.", f"आपके पास {count} गाने हैं।")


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
    """'songs by Arijit Singh' -> a play_music command."""
    query = re.sub(r"^(?:the )?(?:song|track) ", "", query).strip()
    if query in {"", "music", "some music", "songs", "some songs", "a song", "something",
                 "anything", "my music", "all songs", "all music", "all my songs"}:
        return "play_music", {"query": "", "mode": "all"}
    by_artist = re.match(r"^(?:songs|music|something|anything) (?:by|from|of) (.+)", query)
    if by_artist:
        return "play_music", {"query": by_artist.group(1), "mode": "artist"}
    return "play_music", {"query": query, "mode": "song"}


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


def todo_count():
    count = len(load_todo())
    if not count:
        return t("Your list is empty.", "आपकी लिस्ट खाली है।")
    return t(f"You have {count} thing{'s' if count != 1 else ''} on your list.", f"लिस्ट में {count} चीज़ें हैं।")


def parse_todo(text):
    """An English to-do sentence -> a command."""
    add = (re.match(rf"^(?:add|put|write) (.+?) (?:to|on|in|into) {LIST_WORDS}$", text)
           or re.match(r"^remind me to (.+)$", text))
    remove = re.match(rf"^(?:remove|delete|cross off|tick off|take) (.+?) (?:from|off|on) {LIST_WORDS}$", text)
    if add:
        return "add_todo", {"item": add.group(1)}
    if remove:
        return "remove_todo", {"item": remove.group(1)}
    if re.search(r"\b(clear|empty|delete everything)\b", text):
        return "clear_todo", {}
    if re.search(r"\bhow many\b", text):
        return "todo_count", {}
    return "read_todo", {}


# ---------- numbers and durations ----------

UNITS = {"second": 1, "seconds": 1, "sec": 1, "secs": 1, "minute": 60, "minutes": 60,
         "min": 60, "mins": 60, "hour": 3600, "hours": 3600}


def words_to_number(text, strict=False):
    """'twenty five' -> 25, 'two hundred and five' -> 205, '7' -> 7.
    strict: every word must belong to the number, otherwise None."""
    total = current = 0
    found = False
    for word in text.replace("-", " ").split():
        if word.isdigit():
            current += int(word)
        elif word in NUMBER_WORDS:
            current += NUMBER_WORDS[word]
        elif word == "hundred":
            current = (current or 1) * 100
        elif word == "thousand":
            total += (current or 1) * 1000
            current = 0
        elif word == "and" and found:
            continue
        else:
            if strict:
                return None
            continue
        found = True
    return total + current if found else None


def parse_duration(text):
    """'five minutes' -> 300, 'an hour and a half' -> 5400, 'half an hour' -> 1800,
    'one hour and thirty minutes' -> 5400. None when no length is said."""
    words = text.replace("-", " ").split()
    total, number, last_unit, i = 0, [], None, 0
    while i < len(words):
        word = words[i]
        if word == "half" and words[i + 1:i + 3] in (["an", "hour"], ["a", "minute"]):
            total += UNITS[words[i + 2]] // 2
            i += 3
            continue
        if words[i:i + 3] == ["and", "a", "half"] and last_unit:
            total += last_unit // 2
            i += 3
            continue
        if word in UNITS:
            if len(number) > 1 and number[0] in ("a", "an"):
                number = number[1:]      # "a five minute timer"
            amount = words_to_number(" ".join(number), strict=True) if number else None
            if amount:
                total += amount * UNITS[word]
                last_unit = UNITS[word]
            number = []
        elif word in NUMBER_WORDS or word.isdigit() or word in ("hundred", "thousand") \
                or (word == "and" and number):
            number.append(word)
        else:
            number = []
        i += 1
    return total or None


def speak_duration(seconds):
    seconds = int(round(abs(seconds)))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if HINDI:
        parts = ([f"{hours} {'घंटा' if hours == 1 else 'घंटे'}"] if hours else []) + \
                ([f"{minutes} मिनट"] if minutes else []) + ([f"{secs} सेकंड"] if secs else [])
        return " ".join(parts) or "0 सेकंड"

    def unit(n, word):
        return f"{n} {word}{'' if n == 1 else 's'}"
    parts = ([unit(hours, "hour")] if hours else []) + ([unit(minutes, "minute")] if minutes else []) \
        + ([unit(secs, "second")] if secs else [])
    if not parts:
        return "0 seconds"
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


# ---------- timers and reminders ----------

timers = []                          # {"label", "end", "reminder", "timer"}
timers_lock = threading.Lock()


def wake_screen():
    mark_used()
    threading.Thread(target=set_screen, args=(True,), daemon=True).start()


def reminder_words(text):
    """Hindi replies say the reminder only if it is written in Hindi."""
    if not HINDI or hindi.has_hindi(text):
        return text
    return "स्क्रीन पर देखिए"


def start_timer(seconds, label=None, reminder=None):
    seconds = int(seconds)
    if seconds <= 0:
        return t("The timer length must be more than zero.", "टाइमर का समय शून्य से ज़्यादा होना चाहिए।")
    label = label or speak_duration(seconds)
    entry = {"label": label, "end": time.time() + seconds, "reminder": reminder}

    def ring():
        with timers_lock:
            if entry not in timers:      # cancelled
                return
            timers.remove(entry)
        wake_screen()
        for _ in range(3):
            subprocess.run(["pw-play", BEEP], stderr=DEVNULL)
        if reminder:
            say(t(f"Reminder: {reminder}.", f"याद दिला रहे हैं: {reminder_words(reminder)}।"))
        else:
            say(t(f"Your {label} timer is done.", f"{label} का टाइमर पूरा हो गया।"))

    entry["timer"] = threading.Timer(seconds, ring)
    entry["timer"].daemon = True
    with timers_lock:
        timers.append(entry)
    entry["timer"].start()
    if reminder:
        return t(f"Okay, I'll remind you in {speak_duration(seconds)}.",
                 f"ठीक है, {speak_duration(seconds)} बाद याद दिला दिया जाएगा।")
    return t(f"Timer set for {label}.", f"{label} का टाइमर लगा दिया गया है।")


def cancel_timers():
    with timers_lock:
        count = len(timers)
        for entry in timers:
            entry["timer"].cancel()
        timers.clear()
    if not count:
        return t("There's no timer running.", "कोई टाइमर नहीं चल रहा।")
    return t("Cancelled the timer." if count == 1 else f"Cancelled {count} timers.",
             "टाइमर बंद कर दिया गया है।" if count == 1 else f"{count} टाइमर बंद कर दिए गए हैं।")


def timer_left():
    with timers_lock:
        if not timers:
            return t("There's no timer running.", "कोई टाइमर नहीं चल रहा।")
        entry = min(timers, key=lambda e: e["end"])
    left = speak_duration(max(1, math.ceil(entry["end"] - time.time())))
    if entry["reminder"]:
        return t(f"{left} until your reminder.", f"रिमाइंडर में {left} बाकी हैं।")
    return t(f"{left} left on the timer.", f"टाइमर में {left} बाकी हैं।")


def timer_help():
    return t("Say something like: set a timer for five minutes.",
             "ऐसे बोलिए: पांच मिनट का टाइमर लगाओ।")


# ---------- alarms ----------

ALARM_FILE = DATA / "alarms.json"
alarm_lock = threading.Lock()


def load_alarms():
    try:
        return json.loads(ALARM_FILE.read_text())
    except (OSError, ValueError):
        return []


def clock_words(hour, minute):
    if HINDI:
        return hindi.clock_text(hour, minute)
    return datetime.time(hour, minute).strftime("%I:%M %p").lstrip("0")


def pick_hour(hour, minute, period=None):
    """hour as said (1-12, or 0-23) -> 0-23. With no am/pm said, the next time it comes round."""
    if period == "am":
        return hour % 12
    if period == "pm":
        return hour % 12 + 12
    if hour == 0 or hour > 12:
        return hour
    now = datetime.datetime.now()
    for h in (hour % 12, hour % 12 + 12):
        if (h, minute) > (now.hour, now.minute):
            return h
    return hour % 12


def parse_clock(text):
    """'six thirty am' -> (6, 30, 'am'), 'quarter past seven' -> (7, 15, None). None if no time."""
    period = None
    if re.search(r"\b(a ?m|in the morning|morning)\b", text):
        period = "am"
    elif re.search(r"\b(p ?m|in the (afternoon|evening)|evening|afternoon|tonight|at night)\b", text):
        period = "pm"
    text = re.sub(r"\b(a ?m|p ?m|in the (morning|afternoon|evening)|morning|evening|afternoon|tonight|"
                  r"at night|o'? ?clock)\b", " ", text).replace(":", " ")
    match = re.search(r"\b(half|quarter) (past|to) (\w+)", text)
    if match:
        hour = words_to_number(match.group(3), strict=True)
        if hour is None or not 1 <= hour <= 12:
            return None
        minute = 30 if match.group(1) == "half" else 15
        if match.group(2) == "to":
            hour, minute = (hour - 1) or 12, 60 - minute
        return hour, minute, period
    words = text.split()
    start = next((i for i, w in enumerate(words) if w.isdigit() or w in NUMBER_WORDS and w not in ("a", "an")), None)
    if start is None:
        return None
    hour = words_to_number(words[start], strict=True)
    rest = []
    for word in words[start + 1:]:
        if word.isdigit() or word in NUMBER_WORDS or word in ("oh", "o"):
            rest.append(word)
        else:
            break
    rest = [w for w in rest if w not in ("oh", "o")]
    minute = words_to_number(" ".join(rest), strict=True) if rest else 0
    if hour is None or minute is None or not (0 <= hour <= 23 and 0 <= minute < 60):
        return None
    return hour, minute, period


def set_alarm(hour, minute):
    key = f"{hour:02d}:{minute:02d}"
    with alarm_lock:
        alarms = sorted(set(load_alarms()) | {key})
        ALARM_FILE.write_text(json.dumps(alarms))
    return t(f"Alarm set for {clock_words(hour, minute)}.", f"{clock_words(hour, minute)} का अलार्म लगा दिया गया है।")


def cancel_alarms():
    with alarm_lock:
        count = len(load_alarms())
        ALARM_FILE.write_text("[]")
    if not count:
        return t("You have no alarms.", "कोई अलार्म नहीं लगा है।")
    return t("Alarm cancelled." if count == 1 else f"Cancelled {count} alarms.",
             "अलार्म हटा दिया गया है।" if count == 1 else f"{count} अलार्म हटा दिए गए हैं।")


def list_alarms():
    alarms = load_alarms()
    if not alarms:
        return t("You have no alarms.", "कोई अलार्म नहीं लगा है।")
    said = [clock_words(*map(int, a.split(":"))) for a in alarms]
    if len(said) == 1:
        return t(f"You have an alarm at {said[0]}.", f"{said[0]} का अलार्म लगा है।")
    return t(f"You have alarms at {', '.join(said[:-1])} and {said[-1]}.",
             f"{len(said)} अलार्म लगे हैं: " + ", ".join(said) + "।")


def alarm_help():
    return t("Say something like: set an alarm for six thirty in the morning.",
             "ऐसे बोलिए: सुबह साढ़े छह बजे का अलार्म लगाओ।")


def ring_alarm(now):
    wake_screen()
    for _ in range(2):
        for _ in range(4):
            subprocess.run(["pw-play", BEEP], stderr=DEVNULL)
        say(t(f"It's {clock_words(now.hour, now.minute)}. This is your alarm.",
              f"{clock_words(now.hour, now.minute)} हो गए हैं। यह आपका अलार्म है।"))


def alarm_loop():
    """Rings each alarm once, at its minute, then removes it."""
    while True:
        try:
            now = datetime.datetime.now()
            key = now.strftime("%H:%M")
            with alarm_lock:
                alarms = load_alarms()
                due = key in alarms
                if due:
                    ALARM_FILE.write_text(json.dumps([a for a in alarms if a != key]))
            if due:
                ring_alarm(now)
        except Exception as error:       # this loop must keep running whatever happens
            print("Alarm check failed:", error, flush=True)
        time.sleep(5)


# ---------- stopwatch ----------

stopwatch_start = None


def stopwatch(action):
    global stopwatch_start
    if action == "start":
        stopwatch_start = time.time()
        return t("Stopwatch started.", "स्टॉपवॉच शुरू हो गई है।")
    if stopwatch_start is None:
        return t("The stopwatch isn't running.", "स्टॉपवॉच नहीं चल रही।")
    elapsed = speak_duration(max(1, round(time.time() - stopwatch_start)))
    if action == "stop":
        stopwatch_start = None
        return t(f"Stopped at {elapsed}.", f"स्टॉपवॉच {elapsed} पर रोक दी गई।")
    return t(f"{elapsed} so far.", f"अब तक {elapsed} हुए हैं।")


# ---------- time, date, weather ----------

def time_text():
    now = datetime.datetime.now()
    return hindi.time_text(now) if HINDI else "It's " + now.strftime("%I:%M %p").lstrip("0")


def date_text(tomorrow=False):
    day = datetime.datetime.now() + datetime.timedelta(days=1 if tomorrow else 0)
    if HINDI:
        return hindi.date_text(day, tomorrow)
    return ("Tomorrow is " if tomorrow else "Today is ") + day.strftime("%A, %d %B %Y").replace(" 0", " ")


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


def weather_age_note(w):
    """A note saying the forecast is old, or "" when it is fresh."""
    if not w or time.time() - w.get("updated", 0) <= WEATHER_STALE:
        return ""
    old = datetime.datetime.fromtimestamp(w.get("updated", 0))
    return t(f" That's from {old.strftime('%d %B').lstrip('0')}, the last time I had internet.",
             f" यह जानकारी {old.day} {hindi.MONTHS[old.month - 1]} की है, तब से इंटरनेट नहीं मिला।")


def weather_text(tomorrow=False):
    w = get_state("weather")
    if HINDI:
        return hindi.weather_text(w, CITY, tomorrow) + weather_age_note(w)
    if not w:
        return "I don't have the weather yet. I need internet once to get it."
    if tomorrow:
        tm = w["tomorrow"]
        text = f"Tomorrow in {w['city']}: {tm['text']}, between {tm['min']} and {tm['max']} degrees."
    else:
        text = (f"It's {w['temp']} degrees and {w['text'].lower()} in {w['city']}. "
                f"Today's range is {w['min']} to {w['max']} degrees.")
    return text + weather_age_note(w)


def weather_detail(kind, tomorrow=False):
    """Sunrise and sunset, chance of rain, humidity or wind, from the last forecast."""
    w = get_state("weather")
    if not w:
        return weather_text()
    note = weather_age_note(w)
    if kind == "sun" and w.get("sunrise") and w.get("sunset"):
        rise, down = (datetime.datetime.fromisoformat(w[k]) for k in ("sunrise", "sunset"))
        return t(f"Sunrise is at {clock_words(rise.hour, rise.minute)} and sunset at "
                 f"{clock_words(down.hour, down.minute)}.",
                 f"आज सूरज {clock_words(rise.hour, rise.minute)} पर निकलेगा और "
                 f"{clock_words(down.hour, down.minute)} पर डूबेगा।") + note
    if kind == "rain":
        rain = (w.get("tomorrow") or {}).get("rain") if tomorrow else w.get("rain")
        if rain is not None:
            return t(f"There's a {rain} percent chance of rain {'tomorrow' if tomorrow else 'today'}.",
                     f"{'कल' if tomorrow else 'आज'} बारिश की संभावना {rain} प्रतिशत है।") + note
    if kind == "humidity" and w.get("humidity") is not None:
        return t(f"The humidity is {w['humidity']} percent.", f"हवा में नमी {w['humidity']} प्रतिशत है।") + note
    if kind == "wind" and w.get("wind") is not None:
        return t(f"The wind is {w['wind']} kilometres per hour.",
                 f"हवा {w['wind']} किलोमीटर प्रति घंटे की रफ़्तार से चल रही है।") + note
    return weather_text(tomorrow)


# ---------- bluetooth soundbar ----------

def soundbar_connected():
    info = subprocess.run(["bluetoothctl", "info", config.SOUNDBAR_MAC],
                          capture_output=True, text=True).stdout
    return "Connected: yes" in info


soundbar_wanted = True               # False after "disconnect the soundbar", until "connect"


def connect_soundbar():
    global soundbar_wanted
    if not config.SOUNDBAR_MAC:
        return t("No soundbar is set up yet.", "अभी कोई साउंडबार सेट नहीं है।")
    soundbar_wanted = True
    subprocess.run(["bluetoothctl", "connect", config.SOUNDBAR_MAC],
                   stdout=DEVNULL, stderr=DEVNULL, timeout=30)
    if soundbar_connected():
        return t("Soundbar connected.", "साउंडबार जुड़ गया है।")
    return t("I couldn't reach the soundbar. Is it on?", "साउंडबार से कनेक्शन नहीं हो पा रहा। क्या वह चालू है?")


def disconnect_soundbar():
    global soundbar_wanted
    if not config.SOUNDBAR_MAC:
        return t("No soundbar is set up, so I'm already using the laptop speakers.",
                 "कोई साउंडबार सेट नहीं है, आवाज़ लैपटॉप के स्पीकर से ही आ रही है।")
    soundbar_wanted = False
    subprocess.run(["bluetoothctl", "disconnect", config.SOUNDBAR_MAC],
                   stdout=DEVNULL, stderr=DEVNULL, timeout=30)
    return t("Soundbar disconnected. I'm using the laptop speakers now.",
             "साउंडबार हटा दिया गया है। अब आवाज़ लैपटॉप के स्पीकर से आएगी।")


def soundbar_loop():
    while True:
        try:
            if soundbar_wanted and not soundbar_connected():
                connect_soundbar()
        except (OSError, subprocess.SubprocessError) as error:
            print("Soundbar check failed:", error, flush=True)
        time.sleep(60)


# ---------- internet check ----------

def internet_loop():
    while True:
        try:
            socket.create_connection(("api.open-meteo.com", 443), timeout=3).close()
            set_state(online=True)
        except OSError:
            set_state(online=False)
        time.sleep(30)


# ---------- laptop, network and fun ----------

def screen_command(on):
    if on:
        wake_screen()
        return t("The screen is on.", "स्क्रीन चालू है।")
    threading.Thread(target=set_screen, args=(False,), daemon=True).start()
    return t("Turning the screen off. Say Hey Magic to bring it back.",
             "स्क्रीन बंद की जा रही है। वापस चालू करने के लिए हे मैजिक बोलिए।")


def battery_text():
    for battery in sorted(Path("/sys/class/power_supply").glob("BAT*")):
        try:
            level = int((battery / "capacity").read_text())
            status = (battery / "status").read_text().strip()
        except (OSError, ValueError):
            continue
        if status == "Full":
            return t(f"The battery is full, at {level} percent.", f"बैटरी पूरी भरी है, {level} प्रतिशत।")
        if status == "Charging":
            return t(f"The battery is at {level} percent and charging.", f"बैटरी {level} प्रतिशत है और चार्ज हो रही है।")
        if status == "Discharging":
            return t(f"The battery is at {level} percent. The charger isn't plugged in.",
                     f"बैटरी {level} प्रतिशत है। चार्जर नहीं लगा है।")
        return t(f"The battery is at {level} percent.", f"बैटरी {level} प्रतिशत है।")
    return t("I couldn't find a battery.", "बैटरी की जानकारी नहीं मिली।")


def wifi_password():
    try:
        password = (DATA / "hotspot-password.txt").read_text().strip()
    except OSError:
        return t("I don't know the Wi-Fi password. It's set up by setup.sh.", "वाईफ़ाई का पासवर्ड नहीं मिला।")
    spelled = " ".join(password)
    return t(f"The Wi-Fi is called {config.HOTSPOT_NAME} and the password is {spelled}.",
             f"वाईफ़ाई का नाम {config.HOTSPOT_NAME} है और पासवर्ड है: {spelled}")


def internet_text():
    if get_state("online"):
        return t("Yes, the internet is connected.", "हां, इंटरनेट चल रहा है।")
    return t("There's no internet right now. Plug in an iPhone with Personal Hotspot on to get it.",
             "अभी इंटरनेट नहीं है। आईफ़ोन को यूएसबी से जोड़कर पर्सनल हॉटस्पॉट चालू कीजिए।")


def coin():
    heads = random.random() < 0.5
    return t("Heads." if heads else "Tails.", "सिक्का उछाला: चित आया।" if heads else "सिक्का उछाला: पट आया।")


def dice():
    n = random.randint(1, 6)
    return t(f"You rolled a {n}.", f"पासे पर {n} आया।")


def random_number(low=1, high=100):
    low, high = sorted((int(low), int(high)))
    n = random.randint(low, high)
    return t(f"Your number is {n}.", f"आपका नंबर है {n}।")


def calculate(a, op, b):
    if op == "divide" and b == 0:
        return t("I can't divide by zero.", "शून्य से भाग नहीं हो सकता।")
    result = {"plus": a + b, "minus": a - b, "times": a * b, "divide": a / b if b else 0,
              "percent": a * b / 100}[op]
    result = int(result) if abs(result - round(result)) < 1e-9 else round(result, 2)
    return t(f"That's {result}.", f"जवाब है {result}।")


def greet():
    hour = datetime.datetime.now().hour
    if HINDI:
        return "नमस्ते!"
    return "Good morning!" if 4 <= hour < 12 else "Good afternoon!" if hour < 17 else "Good evening!"


def help_text():
    return t("I work without internet. I can play, skip, go back, repeat or shuffle songs, change the volume, "
             "keep your to-do list, set timers, alarms and reminders, run a stopwatch, tell the time, date "
             "and weather, do sums, flip a coin and tell jokes. Try: play songs by Arijit Singh.",
             "यह हब बिना इंटरनेट के काम करता है। गाने चलाना, बदलना, दोहराना, आवाज़ कम-ज़्यादा करना, लिस्ट, "
             "टाइमर, अलार्म, रिमाइंडर, स्टॉपवॉच, समय, तारीख, मौसम, हिसाब और चुटकुले, सब हो जाता है। "
             "बोलिए: अरिजीत सिंह के गाने चलाओ।")


# ---------- the commands panel ----------

# What the dashboard's commands panel shows. Every example here is checked against the parsers.
COMMAND_GUIDE = [
    {"area": "Play music", "icon": "🎵",
     "en": ["play music", "play songs by Arijit Singh", "play Tum Hi Ho", "shuffle all songs"],
     "hi": ["गाना चलाओ", "अरिजीत सिंह के गाने चलाओ", "तुम ही हो चलाओ"]},
    {"area": "Control", "icon": "⏯️",
     "en": ["next · change the track", "previous song", "pause · resume · stop", "restart the song"],
     "hi": ["अगला गाना · गाना बदलो", "पिछला गाना", "रोको · फिर से चलाओ · बंद करो"]},
    {"area": "Seek, repeat, shuffle", "icon": "🔁",
     "en": ["skip ahead thirty seconds", "rewind", "repeat this song · repeat off", "shuffle on · shuffle off"],
     "hi": ["गाना तीस सेकंड आगे करो", "ये गाना रिपीट करो", "शफल करो"]},
    {"area": "About the song", "icon": "🎤",
     "en": ["what song is this", "who sings this", "how many songs do I have"],
     "hi": ["कौन सा गाना है", "ये गाना किसने गाया है", "कितने गाने हैं"]},
    {"area": "Volume", "icon": "🔊",
     "en": ["volume up · volume down", "set the volume to fifty", "max volume", "mute · unmute",
            "what's the volume"],
     "hi": ["आवाज़ बढ़ाओ · आवाज़ कम करो", "आवाज़ पचास पर करो", "आवाज़ बंद करो · आवाज़ चालू करो"]},
    {"area": "To-do list", "icon": "📝",
     "en": ["add milk to my list", "remove milk from my list", "what's on my list", "clear my list"],
     "hi": ["दूध लिस्ट में जोड़ो", "दूध लिस्ट से हटाओ", "लिस्ट में क्या है"]},
    {"area": "Timers", "icon": "⏲️",
     "en": ["set a timer for ten minutes", "how much time is left", "cancel the timer"],
     "hi": ["पांच मिनट का टाइमर लगाओ", "टाइमर में कितना समय बचा है", "टाइमर बंद करो"]},
    {"area": "Alarms", "icon": "⏰",
     "en": ["set an alarm for six thirty am", "wake me up at seven", "what alarms do I have",
            "cancel my alarms"],
     "hi": ["सुबह साढ़े छह बजे का अलार्म लगाओ", "कौन से अलार्म लगे हैं", "अलार्म हटाओ"]},
    {"area": "Reminders, stopwatch", "icon": "🔔",
     "en": ["remind me in ten minutes to check the rice", "start the stopwatch", "stop the stopwatch"],
     "hi": ["दस मिनट बाद याद दिलाना कि दूध उबल रहा है", "स्टॉपवॉच शुरू करो"]},
    {"area": "Weather", "icon": "🌤️",
     "en": ["what's the weather", "will it rain tomorrow", "when is sunset", "what's the humidity"],
     "hi": ["मौसम कैसा है", "कल बारिश होगी क्या", "सूरज कब डूबेगा"]},
    {"area": "Time and date", "icon": "🕒",
     "en": ["what time is it", "what's the date", "what day is tomorrow"],
     "hi": ["कितने बजे हैं", "आज कौन सा दिन है", "कल कौन सा दिन है"]},
    {"area": "Laptop", "icon": "💻",
     "en": ["turn off the screen", "what's the battery", "what's the Wi-Fi password",
            "is the internet working", "disconnect the soundbar"],
     "hi": ["स्क्रीन बंद करो", "बैटरी कितनी है", "वाईफ़ाई का पासवर्ड क्या है"]},
    {"area": "Sums", "icon": "🧮",
     "en": ["what is twenty five times four", "one hundred divided by eight", "ten percent of two hundred"],
     "hi": ["पच्चीस गुणा चार कितना होता है", "सौ भाग पांच"]},
    {"area": "Fun", "icon": "🎲",
     "en": ["flip a coin", "roll a dice", "pick a number between one and ten", "tell me a joke"],
     "hi": ["सिक्का उछालो", "पासा फेंको", "चुटकुला सुनाओ"]},
    {"area": "Talk, and this list", "icon": "💬",
     "en": ["hello · thank you", "say that again", "show commands · close commands"],
     "hi": ["नमस्ते · धन्यवाद", "फिर से बोलो", "कमांड दिखाओ · कमांड बंद करो"]},
]
PANEL_SECONDS = 120                  # a panel opened by voice closes by itself after this


def open_panel(seconds=PANEL_SECONDS):
    wake_screen()
    set_state(panel_until=time.time() + seconds)


def show_commands():
    open_panel()
    return t("Here are all the commands. Say Hey Magic, close commands, to hide them.",
             "सारी कमांड स्क्रीन पर दिख रही हैं। हटाने के लिए बोलिए: कमांड बंद करो।")


def hide_commands():
    set_state(panel_until=0)
    return t("Closed the commands.", "कमांड की लिस्ट बंद कर दी गई है।")


def help_command():
    open_panel()
    return help_text() + t(" The full list is on the screen.", " पूरी लिस्ट स्क्रीन पर है।")


# ---------- running a command ----------

last_spoken = ""


def run_tool(name, args):
    """Carry out one command. Both the Hindi and the English parser produce these."""
    a = args
    actions = {
        "play_music": lambda: play_music(a.get("query", ""), a.get("mode", "song")),
        "music_control": lambda: music_control(a.get("action", "")),
        "seek_music": lambda: seek_music(a["seconds"]),
        "song_count": song_count,
        "change_volume": lambda: change_volume(a.get("direction", "up")),
        "set_volume": lambda: set_volume(a["percent"]),
        "mute": lambda: mute(a.get("on", True)),
        "volume_level": volume_level,
        "add_todo": lambda: todo_add(a["item"]),
        "remove_todo": lambda: todo_remove(a["item"]),
        "clear_todo": todo_clear,
        "read_todo": todo_read,
        "todo_count": todo_count,
        "set_timer": lambda: start_timer(a["seconds"], a.get("label")),
        "set_reminder": lambda: start_timer(a["seconds"], reminder=a["text"]),
        "cancel_timer": cancel_timers,
        "timer_left": timer_left,
        "timer_help": timer_help,
        "set_alarm": lambda: set_alarm(pick_hour(a["hour"], a.get("minute", 0), a.get("period")),
                                       a.get("minute", 0)),
        "cancel_alarm": cancel_alarms,
        "list_alarms": list_alarms,
        "alarm_help": alarm_help,
        "stopwatch": lambda: stopwatch(a.get("action", "status")),
        "time": time_text,
        "date": lambda: date_text(a.get("tomorrow", False)),
        "weather": lambda: weather_text(a.get("tomorrow", False)),
        "weather_detail": lambda: weather_detail(a["kind"], a.get("tomorrow", False)),
        "connect_soundbar": connect_soundbar,
        "disconnect_soundbar": disconnect_soundbar,
        "screen": lambda: screen_command(a.get("on", False)),
        "battery": battery_text,
        "wifi_password": wifi_password,
        "internet": internet_text,
        "joke": lambda: random.choice(hindi.JOKES if HINDI else JOKES),
        "coin": coin,
        "dice": dice,
        "random_number": lambda: random_number(a.get("low", 1), a.get("high", 100)),
        "calculate": lambda: calculate(a["a"], a["op"], a["b"]),
        "greet": greet,
        "thanks": lambda: t("You're welcome.", "आपका स्वागत है।"),
        "cancel": lambda: t("Okay.", "ठीक है।"),
        "repeat_reply": lambda: last_spoken or t("I haven't said anything yet.", "अभी तक कुछ नहीं कहा।"),
        "help": help_command,
        "show_commands": show_commands,
        "hide_commands": hide_commands,
    }
    if name not in actions:
        raise ValueError(f"Unknown command {name}")
    return actions[name]()


# ---------- English commands ----------

FILLERS = ("please ", "can you ", "could you ", "would you ", "will you ", "ok ", "okay ", "hey ",
           "magic ", "now ", "just ", "i want to ", "i want you to ")
MATHS = {"plus": "plus", "add": "plus", "minus": "minus", "times": "times", "multiplied by": "times",
         "into": "times", "x": "times", "divided by": "divide", "over": "divide"}


def english_parse(text):
    """Return (command, args) for an English sentence, or None if it isn't one."""
    s = " ".join(text.lower().replace("stop watch", "stopwatch").split())
    stripped = True
    while stripped:
        stripped = False
        for filler in FILLERS:
            if s.startswith(filler):
                s, stripped = s[len(filler):], True
    s = re.sub(r" (please|for me)$", "", s)
    if not s:
        return None

    def has(pattern):
        return re.search(pattern, s)

    # small talk
    if re.fullmatch(r"(hi|hello|hey|namaste|good (morning|afternoon|evening|night))( there| magic)?", s):
        return "greet", {}
    if has(r"\b(thank you|thanks)\b"):
        return "thanks", {}
    if re.fullmatch(r"(never ?mind|nothing|cancel|forget it|no)", s):
        return "cancel", {}
    if has(r"\b(say (that|it) again|repeat (that|what you said)|what did you say|come again|pardon)\b"):
        return "repeat_reply", {}

    # the commands panel
    if has(r"\b(close|hide|dismiss)\b") and (has(r"\b(commands?|panel|help)\b")
                                            or re.fullmatch(r"(close|hide|dismiss)( (it|this|that))?", s)):
        return "hide_commands", {}
    if has(r"\bcommands?\b"):
        return "show_commands", {}

    # stopwatch, alarms, reminders, timers (before "stop", which would stop the music)
    if has(r"\bstopwatch\b"):
        if has(r"\b(start|begin)\b"):
            return "stopwatch", {"action": "start"}
        if has(r"\b(stop|end|finish|pause)\b"):
            return "stopwatch", {"action": "stop"}
        return "stopwatch", {"action": "status"}
    if has(r"\balarms?\b") or has(r"\bwake me\b"):
        if has(r"\b(cancel|delete|remove|clear|turn off|switch off|stop)\b"):
            return "cancel_alarm", {}
        when = re.search(r"\b(?:for|at)\b (.+)$", s)
        clock = parse_clock(when.group(1) if when else s)
        if clock:
            return "set_alarm", dict(zip(("hour", "minute", "period"), clock))
        if has(r"\b(what|which|list|any|do i have|show)\b"):
            return "list_alarms", {}
        return "alarm_help", {}
    match = re.match(r"^remind me (?:in|after) (.+?) (?:to|that|about) (.+)$", s)
    if match and parse_duration(match.group(1)):
        return "set_reminder", {"seconds": parse_duration(match.group(1)), "text": match.group(2)}
    match = re.match(r"^remind me (?:to|that|about) (.+?) (?:in|after) (.+)$", s)
    if match and parse_duration(match.group(2)):
        return "set_reminder", {"seconds": parse_duration(match.group(2)), "text": match.group(1)}
    if has(r"\btimers?\b"):
        if has(r"\b(cancel|stop|delete|remove|clear|turn off)\b"):
            return "cancel_timer", {}
        if has(r"\b(how (much|long)|left|remaining)\b"):
            return "timer_left", {}
        seconds = parse_duration(s)
        return ("set_timer", {"seconds": seconds}) if seconds else ("timer_help", {})
    if has(r"\b(how much time is left|how long is left|time left)\b"):
        return "timer_left", {}

    # playing music
    if s == "play" or s.startswith("play "):
        rest = s[5:].strip()
        if has(r"\b(previous|last) (song|track|one)\b") or rest == "previous":
            return "music_control", {"action": "previous"}
        if has(r"\bnext (song|track|one)\b") or rest == "next":
            return "music_control", {"action": "next"}
        if re.fullmatch(r"(it |this |this song |the song |that )?(again|from the (start|beginning))", rest):
            return "music_control", {"action": "restart"}
        if re.fullmatch(r"(something|anything) else|(another|a different) (song|track)", rest):
            return "music_control", {"action": "next"}
        return parse_play(rest)
    if has(r"\bshuffle\b|\bshuffling\b"):
        if has(r"\b(off|stop|no|don't|disable)\b"):
            return "music_control", {"action": "shuffle_off"}
        if has(r"\b(songs|music)\b"):
            return "play_music", {"query": "", "mode": "all"}
        return "music_control", {"action": "shuffle_on"}

    # to-do list
    if has(r"\blist\b") or s.startswith("remind me to "):
        return parse_todo(s)

    # weather
    tomorrow = "tomorrow" in s.split()
    if has(r"\b(sunrise|sunset|sun ?(rise|set)|sun (come up|go down))\b") or has(r"\bwhen (does|will) the sun\b"):
        return "weather_detail", {"kind": "sun"}
    if has(r"\b(will it rain|is it going to rain|chance of rain|umbrella)\b"):
        return "weather_detail", {"kind": "rain", "tomorrow": tomorrow}
    if has(r"\bhumid(ity)?\b"):
        return "weather_detail", {"kind": "humidity"}
    if has(r"\b(wind|windy)\b"):
        return "weather_detail", {"kind": "wind"}
    if has(r"\b(weather|temperature|rain|forecast|hot|cold)\b"):
        return "weather", {"tomorrow": tomorrow}

    # laptop and network (before music: "turn off the screen" isn't "stop")
    if has(r"\b(sound ?bar|speakers?)\b"):
        if has(r"\bdisconnect\b|\blaptop speakers?\b"):
            return "disconnect_soundbar", {}
        if has(r"\b(connect|reconnect)\b"):
            return "connect_soundbar", {}
    if has(r"\b(screen|display)\b"):
        if has(r"\b(off|sleep|black)\b"):
            return "screen", {"on": False}
        if has(r"\b(on|wake)\b"):
            return "screen", {"on": True}
    if has(r"\b(battery|charging|charge)\b"):
        return "battery", {}
    if has(r"\bpassword\b") or has(r"\b(wi ?fi|hotspot) (name|details)\b"):
        return "wifi_password", {}
    if has(r"\b(internet|online)\b"):
        return "internet", {}

    # volume
    if has(r"\bun ?mute\b") or has(r"\b(sound|volume) back on\b"):
        return "mute", {"on": False}
    if has(r"\bmute\b") or has(r"\b(turn|switch) off the (sound|volume)\b"):
        return "mute", {"on": True}
    if has(r"\b(max(imum)?|full) volume\b|\bvolume (to )?(max(imum)?|full)\b"):
        return "set_volume", {"percent": 100}
    match = (re.search(r"\b(?:volume|sound)\b.*?\b(?:to|at)\b (.+?)(?: percent| per cent)?$", s)
             or re.search(r"\bvolume (.+?)(?: percent| per cent)?$", s))
    level = words_to_number(match.group(1), strict=True) if match else None
    if level is not None and 0 <= level <= 100:
        return "set_volume", {"percent": level * 10 if level <= 10 else level}   # "volume five" = 50%
    if has(r"\b(what'?s|what is) the volume\b|\bhow loud\b|\b(volume level|current volume)\b"):
        return "volume_level", {}
    if has(r"\b(volume|louder|quieter|softer|sound)\b") or has(r"\bturn (it )?(up|down)\b"):
        if has(r"\b(up|raise|increase|louder|higher|more)\b"):
            return "change_volume", {"direction": "up"}
        if has(r"\b(down|lower|decrease|reduce|quieter|softer|less)\b"):
            return "change_volume", {"direction": "down"}

    # music controls
    if has(r"\b(seconds?|minutes?)\b") and has(r"\b(forward|ahead|back|backwards?|rewind)\b"):
        seconds = parse_duration(s) or 30
        return "seek_music", {"seconds": -seconds if has(r"\b(back|backwards?|rewind)\b") else seconds}
    if re.fullmatch(r"(fast forward|skip ahead|go forward|forward)", s):
        return "seek_music", {"seconds": 30}
    if re.fullmatch(r"(rewind|rewind a bit|go back a bit|back a bit)", s):
        return "seek_music", {"seconds": -30}
    if has(r"\b(previous|last) (song|track|one)\b") or re.fullmatch(r"(go back|back|previous)", s):
        return "music_control", {"action": "previous"}
    if has(r"\b(restart|start (it )?over|from the (start|beginning)|play (it|this|that) again)\b"):
        return "music_control", {"action": "restart"}
    if has(r"\b(repeat|loop)\b"):
        if has(r"\b(off|stop|no|don't|disable)\b"):
            return "music_control", {"action": "repeat_off"}
        return "music_control", {"action": "repeat_on"}
    if has(r"\bwho (sings|is singing|sang|is this)\b|\b(which|what) (artist|singer)\b|\bwhose song\b"
           r"|\bwho is the (artist|singer)\b"):
        return "music_control", {"action": "who"}
    if has(r"\bhow many songs\b"):
        return "song_count", {}
    if has(r"\b(next|skip)\b") or has(r"\bchange\b.*\b(track|song|music)\b") \
            or has(r"\b(another|different) (track|song)\b"):
        return "music_control", {"action": "next"}
    if has(r"\bpause\b"):
        return "music_control", {"action": "pause"}
    if has(r"\b(resume|continue|unpause)\b"):
        return "music_control", {"action": "resume"}
    if has(r"\bstop\b"):
        return "music_control", {"action": "stop"}
    if has(r"\bwhat song\b|\bwhat'?s playing\b|\bwhat is playing\b|\bwhich song\b"):
        return "music_control", {"action": "what"}

    # fun and sums
    if has(r"\b(flip|toss) a coin\b|\bheads or tails\b|\bcoin\b"):
        return "coin", {}
    if has(r"\broll (a |the )?(dice|die)\b|\bdice\b"):
        return "dice", {}
    match = re.search(r"\b(?:random number|pick a number|choose a number)\b(?: between (.+?) and (.+))?$", s)
    if match:
        low = words_to_number(match.group(1) or "", strict=True)
        high = words_to_number(match.group(2) or "", strict=True)
        return "random_number", {"low": low or 1, "high": high or 100} if low is not None and high else {}
    if has(r"\bjoke\b|\bmake me laugh\b"):
        return "joke", {}
    sums = re.sub(r"^(what is|what's|whats|how much is|calculate|tell me) ", "", s).rstrip("?")
    match = re.fullmatch(r"(.+?) percent of (.+)", sums)
    if match:
        a, b = (words_to_number(g, strict=True) for g in match.groups())
        if a is not None and b is not None:
            return "calculate", {"a": a, "op": "percent", "b": b}
    match = re.fullmatch(r"(.+?) (plus|add|minus|times|multiplied by|into|x|divided by|over) (.+)", sums)
    if match:
        a, b = words_to_number(match.group(1), strict=True), words_to_number(match.group(3), strict=True)
        if a is not None and b is not None:
            return "calculate", {"a": a, "op": MATHS[match.group(2)], "b": b}

    # time and date
    if has(r"\btime\b") and not tomorrow:
        return "time", {}
    if has(r"\b(date|day|today)\b"):
        return "date", {"tomorrow": tomorrow}
    if has(r"\b(what can you do|help)\b"):
        return "help", {}
    return None


def answer(heard):
    """Try the Hindi commands, then the English ones."""
    command = hindi.parse(heard.get("hi", "")) or english_parse(heard.get("en", ""))
    if not command:
        return t("Sorry, I don't know that one. Say Hey Magic, what can you do, to hear the commands.",
                 "माफ़ कीजिए, यह मुझे नहीं आता। सुनने के लिए बोलिए: तुम क्या कर सकते हो।")
    print("Command:", command, flush=True)
    try:
        return run_tool(*command)
    except Exception as error:           # a failed command must not stop the hub listening
        print("Command failed:", command, repr(error), flush=True)
        return t("Sorry, something went wrong with that.", "माफ़ कीजिए, कुछ गड़बड़ हो गई।")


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
    snapshot["gallery"] = gallery_settings()
    snapshot["panel_left"] = max(0, round(snapshot.pop("panel_until") - time.time()))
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


@app.route("/api/commands")
def api_commands():
    return jsonify(guide=COMMAND_GUIDE, seconds=PANEL_SECONDS)


@app.route("/api/panel", methods=["POST"])
def api_panel():
    """Opens or closes the commands panel on the laptop screen (its close button uses this)."""
    body = request.get_json(silent=True) or {}
    if body.get("open"):
        open_panel()
    else:
        set_state(panel_until=0)
    return jsonify(open=bool(body.get("open")))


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
    threading.Thread(target=alarm_loop, daemon=True).start()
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
