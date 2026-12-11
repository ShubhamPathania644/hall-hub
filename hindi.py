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
NUMBERS.update({normalise("छः"): 6, normalise("पाँच"): 5})


# ---------- offline commands ----------

PLAY = r"(?:चलाओ|बजाओ|सुनाओ|लगाओ|चला दो|बजा दो|सुना दो|लगा दो|चलाइए|बजाइए|सुनाइए|प्ले करो)"
SONG = r"(?:गाना|गाने|गीत|सॉन्ग|सांग|म्यूजिक|संगीत)"
LIST = r"(?:लिस्ट|सूची)"


def parse(text):
    """Return (intent, args) for a Hindi command, or None if it isn't one."""
    t = normalise(text)
    if not t:
        return None
    # music controls first, so "फिर से चलाओ" isn't taken as a song name
    if re.search(r"बंद करो|बंद कर दो|स्टॉप|रोक दो", t):
        return "music_control", {"action": "stop"}
    if re.search(r"फिर से (?:चलाओ|बजाओ)|जारी रखो|रिज्यूम", t):
        return "music_control", {"action": "resume"}
    if re.search(r"पॉज|रोको|रुको", t):
        return "music_control", {"action": "pause"}
    if re.search(r"अगला|अगले|नेक्स्ट|दूसरा गाना|गाना बदलो|बदल दो", t):
        return "music_control", {"action": "next"}
    if re.search(r"कौन ?सा गाना|ये कौन सा|यह कौन सा", t):
        return "music_control", {"action": "what_is_playing"}
    if re.search(r"आवाज|वॉल्यूम|वॉल्युम|साउंड (?:बढा|कम|धीमा|तेज)", t) and not re.search(r"साउंड ?बार", t):
        if re.search(r"बढा|तेज|ज्यादा|ऊंची", t):
            return "change_volume", {"direction": "up"}
        if re.search(r"कम|धीमा|धीरे|नीचे", t):
            return "change_volume", {"direction": "down"}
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
        return "read_todo", {}

    # timers
    if re.search(r"टाइमर|अलार्म", t):
        m = re.search(r"(\S+) (सेकंड|मिनट|घंटे|घंटा)", t)
        if m:
            word, unit = m.groups()
            unit_seconds = {"सेकंड": 1, "मिनट": 60, "घंटे": 3600, "घंटा": 3600}[unit]
            if word in ("आधा", "आधे") and unit_seconds == 3600:
                return "set_timer", {"seconds": 1800, "label": "आधे घंटे"}
            amount = int(word) if word.isdigit() else NUMBERS.get(word)
            if amount:
                unit_label = "घंटे" if unit_seconds == 3600 else unit
                return "set_timer", {"seconds": amount * unit_seconds, "label": f"{amount} {unit_label}"}
        return "timer_help", {}

    if re.search(r"मौसम|बारिश|तापमान|ठंड|गर्मी", t):
        return "weather", {"tomorrow": "कल" in t.split()}
    if re.search(r"समय|टाइम|बजे|बज रहे", t):
        return "time", {}
    if re.search(r"तारीख|डेट|कौन सा दिन|क्या दिन|आज कौन", t):
        return "date", {}
    if re.search(r"चुटकुला|जोक|हंसाओ", t):
        return "joke", {}
    if re.search(r"साउंड ?बार", t):
        return "connect_soundbar", {}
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


def time_text(now):
    hour = now.hour
    part = "सुबह" if 4 <= hour < 12 else "दोपहर" if hour < 16 else "शाम" if hour < 20 else "रात"
    h12 = hour % 12 or 12
    if now.minute == 0:
        return f"अभी {part} के {h12} बजे हैं।"
    return f"अभी {part} के {h12} बजकर {now.minute} मिनट हुए हैं।"


def date_text(now):
    return f"आज {WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year} है।"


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
