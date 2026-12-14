"""Hindi support for Hall Hub: offline command parsing, transliteration and reply phrases."""
import re
import unicodedata

DEVANAGARI = re.compile("[ऀ-ॿ]")
NUKTA, VIRAMA = "़", "्"


def normalise(text):
    """Remove nukta and chandrabindu variations so speech output matches the patterns."""
    text = unicodedata.normalize("NFD", text).replace(NUKTA, "").replace("ँ", "ं")
    text = re.sub(r"[।,.?!]", " ", text)
    return " ".join(text.split())


# ---------- transliteration (Devanagari -> rough Latin, for matching song file names) ----------

CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j",
    "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t",
    "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh",
    "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s",
    "ह": "h", "ळ": "l",
}
VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
          "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au"}
MATRAS = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e",
          "ै": "ai", "ो": "o", "ौ": "au"}
SIGNS = {"ं": "n", "ः": "h"}


def transliterate(text):
    chars = list(normalise(text))
    out = []
    for i, ch in enumerate(chars):
        nxt = chars[i + 1] if i + 1 < len(chars) else ""
        if ch in CONSONANTS:
            out.append(CONSONANTS[ch])
            # inherent "a" only when another consonant or nasal sign follows (drops at word end)
            if nxt in CONSONANTS or nxt in SIGNS:
                out.append("a")
        elif ch in VOWELS:
            out.append(VOWELS[ch])
        elif ch in MATRAS:
            out.append(MATRAS[ch])
        elif ch in SIGNS:
            out.append(SIGNS[ch])
        elif ch == VIRAMA:
            continue
        else:
            out.append(ch)
    return "".join(out)


# ---------- numbers ----------

NUMBERS = {normalise(w): n for n, w in enumerate(
    "शून्य एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह "
    "उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस "
    "तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस "
    "पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन "
    "सत्तावन अट्ठावन उनसठ साठ".split())}
NUMBERS.update({normalise(w): n for n, w in enumerate(
    "इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर "
    "पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी "
    "सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे "
    "निन्यानवे".split(), start=61)})
NUMBERS.update({normalise("छः"): 6, normalise("पाँच"): 5, normalise("छे"): 6})
FRACTIONS = {normalise("डेढ़"): 1.5, "ढाई": 2.5, "आधा": 0.5, "आधे": 0.5}


def number(words):
    """'दो सौ पचास' -> 250, '7' -> 7. None if any word isn't part of a number."""
    total = current = 0
    found = False
    for word in words.split():
        if word.isdigit():
            current += int(word)
        elif word in NUMBERS:
            current += NUMBERS[word]
        elif word == "सौ":
            current = (current or 1) * 100
        elif word == "हजार":
            total += (current or 1) * 1000
            current = 0
        else:
            return None
        found = True
    return total + current if found else None


def duration(t):
    """'पांच मिनट' -> 300, 'डेढ़ घंटा' -> 5400, 'एक घंटा तीस मिनट' -> 5400. None if no length."""
    total = 0
    for word, unit in re.findall(r"(\S+) (सेकंड|सेकेंड|मिनट|घंटे|घंटा|घंटों)", t):
        amount = FRACTIONS.get(word) or number(word)
        if amount:
            total += amount * (3600 if unit.startswith("घंट") else 60 if unit == "मिनट" else 1)
    return int(total) or None


def parse_clock(t):
    """'सुबह साढ़े छह बजे' -> (6, 30, 'am'), 'सात बजकर दस मिनट' -> (7, 10, None). None if no time."""
    period = "am" if "सुबह" in t else "pm" if re.search(r"दोपहर|शाम", t) else None
    m = re.search(r"(\S+) बजकर (\S+) मिनट", t)
    if m:
        hour, minute = number(m.group(1)), number(m.group(2))
    else:
        m = re.search(r"(?:(साढे|सवा|पौने) )?(\S+) बजे", t)
        if not m:
            return None
        part, word = m.groups()
        if word in ("डेढ", "ढाई"):
            hour, minute = (1, 30) if word == "डेढ" else (2, 30)
        else:
            hour, minute = number(word), 0
            if hour is not None and part:
                if part == "पौने":
                    hour, minute = (hour - 1) or 12, 45
                else:
                    minute = 30 if part == "साढे" else 15
    if hour is None or minute is None or not (0 <= hour <= 23 and 0 <= minute < 60):
        return None
    if "रात" in t:
        period = "am" if hour == 12 or hour < 5 else "pm"
    return hour, minute, period


# ---------- offline commands ----------

PLAY = r"(?:चलाओ|बजाओ|सुनाओ|लगाओ|चला दो|बजा दो|सुना दो|लगा दो|चलाइए|बजाइए|सुनाइए|प्ले करो)"
SONG = r"(?:गाना|गाने|गीत|सॉन्ग|सांग|म्यूजिक|संगीत)"
LIST = r"(?:लिस्ट|सूची)"


def parse(text):
    """Return (command, args) for a Hindi sentence, or None if it isn't one."""
    t = normalise(text)
    if not t:
        return None
    words = t.split()
    tomorrow = "कल" in words

    # small talk
    if re.fullmatch(r"(नमस्ते|नमस्कार|हेलो|हैलो|हाय|सुप्रभात|शुभ रात्रि)( जी)?", t):
        return "greet", {}
    if re.search(r"धन्यवाद|शुक्रिया|थैंक", t):
        return "thanks", {}
    if re.fullmatch(r"(कुछ नहीं|रहने दो|छोडो|कैंसल)", t):
        return "cancel", {}
    if re.search(r"(फिर से|दोबारा|एक बार और) (बोलो|बोलिए|बताओ|बताइए|कहो)|क्या कहा", t):
        return "repeat_reply", {}

    # the commands panel on the screen
    if "कमांड" in t:
        return ("hide_commands", {}) if re.search(r"बंद|हटा", t) else ("show_commands", {})

    # stopwatch, reminders, alarms and timers come before "बंद करो", which stops the music
    if re.search(r"स्टॉप ?वॉच", t):
        if re.search(r"शुरू|चालू|स्टार्ट", t):
            return "stopwatch", {"action": "start"}
        if re.search(r"बंद|रोको|रोक दो", t):
            return "stopwatch", {"action": "stop"}
        return "stopwatch", {"action": "status"}
    m = re.search(r"(.+?) बाद याद (?:दिलाना|दिलाओ|दिला देना|दिलाइए|दिला दो)(?: कि)? ?(.*)", t)
    if m and duration(m.group(1)):
        return "set_reminder", {"seconds": duration(m.group(1)), "text": m.group(2) or "रिमाइंडर"}
    if "अलार्म" in t or re.search(r"जगा देना|जगाना|जगा दो|उठा देना", t):
        if re.search(r"बंद|हटाओ|हटा दो|कैंसल|रद्द|मिटा", t):
            return "cancel_alarm", {}
        clock = parse_clock(t)
        if clock:
            return "set_alarm", dict(zip(("hour", "minute", "period"), clock))
        if re.search(r"कौन|कितने|क्या|बताओ", t):
            return "list_alarms", {}
        return "alarm_help", {}
    if "टाइमर" in t:
        if re.search(r"बंद|हटाओ|हटा दो|कैंसल|रद्द", t):
            return "cancel_timer", {}
        if re.search(r"कितना|कितने|बाकी|बचा", t):
            return "timer_left", {}
        seconds = duration(t)
        return ("set_timer", {"seconds": seconds}) if seconds else ("timer_help", {})

    # laptop and network
    if "स्क्रीन" in t:
        if re.search(r"बंद|ऑफ", t):
            return "screen", {"on": False}
        if re.search(r"चालू|ऑन|खोलो", t):
            return "screen", {"on": True}
    if re.search(r"साउंड ?बार|स्पीकर", t):
        if re.search(r"बंद|हटाओ|हटा दो|डिस्कनेक्ट|लैपटॉप", t):
            return "disconnect_soundbar", {}
        return "connect_soundbar", {}
    if re.search(r"बैटरी|चार्ज", t):
        return "battery", {}
    if "पासवर्ड" in t or re.search(r"वाई[ -]?फाई", t):
        return "wifi_password", {}
    if "इंटरनेट" in t or "नेट" in words:
        return "internet", {}

    # volume ("आवाज़ बंद करो" mutes rather than stopping the music)
    if "म्यूट" in t:
        return "mute", {"on": "अनम्यूट" not in t}
    if re.search(r"आवाज|वॉल्यूम|वॉल्युम|साउंड", t):
        if "बंद" in t:
            return "mute", {"on": True}
        if re.search(r"चालू|वापस", t):
            return "mute", {"on": False}
        if re.search(r"पूरी|फुल|सबसे (ज्यादा|तेज)", t):
            return "set_volume", {"percent": 100}
        m = re.search(r"(\S+) (?:पर|प्रतिशत|परसेंट|पे|तक)\b", t) or \
            re.search(r"(?:आवाज|वॉल्यूम|वॉल्युम) (\S+) (?:कर|करो|कर दो)\b", t)
        level = number(m.group(1)) if m else None
        if level is not None and 0 <= level <= 100:
            return "set_volume", {"percent": level * 10 if level <= 10 else level}
        if re.search(r"कितनी|कितना", t):
            return "volume_level", {}
        if re.search(r"बढा|तेज|ज्यादा|ऊंची", t):
            return "change_volume", {"direction": "up"}
        if re.search(r"कम|धीमा|धीरे|नीचे", t):
            return "change_volume", {"direction": "down"}

    # music controls (before "फिर से चलाओ" and before song names)
    if re.search(r"रिपीट|दोहराओ|बार बार", t):
        return "music_control", {"action": "repeat_off" if "बंद" in t else "repeat_on"}
    if "शफल" in t or re.search(r"मिला ?कर|मिक्स", t):
        if re.search(r"बंद|क्रम से", t):
            return "music_control", {"action": "shuffle_off"}
        if re.search(PLAY, t):
            return "play_music", {"query": "", "mode": "all"}
        return "music_control", {"action": "shuffle_on"}
    if re.search(r"पिछला|पिछले|प्रीवियस", t):
        return "music_control", {"action": "previous"}
    if re.search(r"शुरू से|फिर से शुरू|दोबारा शुरू", t):
        return "music_control", {"action": "restart"}
    if re.search(r"आगे|पीछे", t) and re.search(r"करो|कर दो|बढाओ|ले जाओ|सेकंड|मिनट", t) \
            and not re.search(LIST, t):
        seconds = duration(t) or 30
        return "seek_music", {"seconds": -seconds if "पीछे" in t else seconds}
    if re.search(r"किसने गाया|कौन गा|किसका गाना|किसकी आवाज|सिंगर|गायक", t):
        return "music_control", {"action": "who"}
    if "कितने गाने" in t:
        return "song_count", {}
    if re.search(r"बंद करो|बंद कर दो|स्टॉप|रोक दो", t):
        return "music_control", {"action": "stop"}
    if re.search(r"फिर से (?:चलाओ|बजाओ)|जारी रखो|रिज्यूम", t):
        return "music_control", {"action": "resume"}
    if re.search(r"पॉज|रोको|रुको", t):
        return "music_control", {"action": "pause"}
    if re.search(r"अगला|अगले|नेक्स्ट|दूसरा गाना|गाना बदलो|बदल दो", t):
        return "music_control", {"action": "next"}
    if re.search(r"कौन ?सा गाना|ये कौन सा|यह कौन सा", t):
        return "music_control", {"action": "what"}
    if re.fullmatch(rf"(?:कोई |कुछ |सारे )?{SONG} {PLAY}", t):
        return "play_music", {"query": "", "mode": "all"}
    m = re.fullmatch(rf"(.+?) (?:का|के|की) {SONG} {PLAY}", t)
    if m:
        return "play_music", {"query": transliterate(m.group(1)), "mode": "artist"}

    # to-do list
    m = re.fullmatch(rf"(.+?) (?:को )?{LIST} में (?:जोडो|डालो|लिखो|जोड दो|डाल दो|लिख दो|ऐड करो)", t)
    if m:
        return "add_todo", {"item": m.group(1)}
    m = re.fullmatch(rf"(.+?) (?:को )?{LIST} से (?:हटाओ|हटा दो|निकालो|निकाल दो|काटो|काट दो)", t)
    if m:
        return "remove_todo", {"item": m.group(1)}
    if re.search(LIST, t):
        if re.search(r"साफ|खाली|मिटा", t):
            return "clear_todo", {}
        if re.search(r"कितनी|कितने", t):
            return "todo_count", {}
        return "read_todo", {}

    # weather
    if re.search(r"सूरज|सूर्योदय|सूर्यास्त|सनराइज|सनसेट", t):
        return "weather_detail", {"kind": "sun"}
    if re.search(r"बारिश होगी|बारिश की संभावना|बारिश का चांस|छाता", t):
        return "weather_detail", {"kind": "rain", "tomorrow": tomorrow}
    if re.search(r"नमी|ह्यूमिडिटी|उमस", t):
        return "weather_detail", {"kind": "humidity"}
    if re.search(r"हवा (?:कितनी|कैसी|तेज)", t):
        return "weather_detail", {"kind": "wind"}
    if re.search(r"मौसम|बारिश|तापमान|ठंड|गर्मी", t):
        return "weather", {"tomorrow": tomorrow}

    # date, time
    if re.search(r"तारीख|डेट|कौन ?सा दिन|क्या दिन|आज कौन", t):
        return "date", {"tomorrow": tomorrow}
    if re.search(r"समय|टाइम|बजे|बज रहे", t):
        return "time", {}

    # fun and sums
    if re.search(r"सिक्का|टॉस", t):
        return "coin", {}
    if re.search(r"पासा|डाइस", t):
        return "dice", {}
    if re.search(r"कोई (?:नंबर|संख्या)|रैंडम", t):
        return "random_number", {}
    m = re.fullmatch(r"(.+?) (जमा|प्लस|और|घटा|माइनस|गुणा|गुना|इंटू|भाग|डिवाइड)(?: बटा)? (.+?)"
                     r"(?: कितना| कितने| क्या)?(?: होता है| होते हैं| हुआ| है| हैं)?", t)
    if m:
        a, b = number(m.group(1)), number(m.group(3))
        op = {"जमा": "plus", "प्लस": "plus", "और": "plus", "घटा": "minus", "माइनस": "minus",
              "गुणा": "times", "गुना": "times", "इंटू": "times", "भाग": "divide", "डिवाइड": "divide"}[m.group(2)]
        if a is not None and b is not None:
            return "calculate", {"a": a, "op": op, "b": b}
    if re.search(r"चुटकुला|जोक|हंसाओ", t):
        return "joke", {}
    if re.search(r"क्या (?:कर|क्या कर) सकते|मदद|हेल्प", t):
        return "help", {}
    # last: "<song name> चलाओ" (checked late so "टाइमर लगाओ" or "चुटकुला सुनाओ" aren't songs)
    m = re.fullmatch(rf"(.+?) (?:{SONG} )?{PLAY}", t)
    if m:
        return "play_music", {"query": transliterate(m.group(1)), "mode": "song"}
    return None


# ---------- replies ----------

WEEKDAYS = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()

WEATHER = {  # English label -> (sentence, short form)
    "Clear": ("आसमान साफ़ है", "आसमान साफ़"), "Partly cloudy": ("हल्के बादल हैं", "हल्के बादल"),
    "Cloudy": ("बादल छाए हैं", "बादल"), "Foggy": ("कोहरा है", "कोहरा"),
    "Drizzle": ("बूंदाबांदी हो रही है", "बूंदाबांदी"), "Rain": ("बारिश हो रही है", "बारिश"),
    "Snow": ("बर्फ़ गिर रही है", "बर्फ़बारी"), "Showers": ("बौछारें पड़ रही हैं", "बौछारें"),
    "Thunderstorm": ("आंधी-तूफ़ान है", "आंधी-तूफ़ान"), "Unknown": ("मौसम का पता नहीं", "पता नहीं"),
}

JOKES = [
    "मरीज़: डॉक्टर साहब, मुझे भूलने की बीमारी है। डॉक्टर: कब से? मरीज़: कौन सी बीमारी?",
    "टीचर: होमवर्क क्यों नहीं किया? छात्र: बिजली चली गई थी। टीचर: तो मोमबत्ती जला लेते। "
    "छात्र: माचिस भी तो अंधेरे में ही थी!",
    "पत्नी: सुनो, मैं मोटी लग रही हूँ क्या? पति: नहीं तो! पत्नी: फिर फ़ोन पर इतना ज़ूम क्यों कर रहे हो?",
    "पप्पू: पापा, मैं बड़ा होकर वाई-फ़ाई बनूंगा। पापा: क्यों? पप्पू: ताकि सब मुझे ढूँढते रहें।",
]


def clock_text(hour, minute):
    """(6, 30) -> 'सुबह के 6 बजकर 30 मिनट'."""
    part = "सुबह" if 4 <= hour < 12 else "दोपहर" if 12 <= hour < 16 else "शाम" if 16 <= hour < 20 else "रात"
    h12 = hour % 12 or 12
    return f"{part} के {h12} बजे" if minute == 0 else f"{part} के {h12} बजकर {minute} मिनट"


def time_text(now):
    return f"अभी {clock_text(now.hour, now.minute)} {'हैं' if now.minute == 0 else 'हुए हैं'}।"


def date_text(day, tomorrow=False):
    return f"{'कल' if tomorrow else 'आज'} {WEEKDAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]} {day.year} है।"


def weather_text(w, city, tomorrow=False):
    if not w:
        return "अभी मौसम की जानकारी नहीं है। इसके लिए एक बार इंटरनेट चाहिए।"
    if tomorrow:
        t = w["tomorrow"]
        return f"कल {city} में {WEATHER[t['text']][1]} रहेगा, तापमान {t['min']} से {t['max']} डिग्री।"
    return (f"{city} में अभी {w['temp']} डिग्री है और {WEATHER[w['text']][0]}। "
            f"आज तापमान {w['min']} से {w['max']} डिग्री रहेगा।")


def has_hindi(text):
    return bool(DEVANAGARI.search(text))
