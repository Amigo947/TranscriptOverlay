"""Devanagari -> everyday Roman Hinglish ("main kal meeting mein aaunga").

Only used when a model writes Hindi in Devanagari (plain Whisper models). The Hinglish
fine-tunes already write Roman text. Rules: common words from a small dictionary,
the rest letter by letter with Hindi schwa deletion (kamala -> kamla, kal not kala).
"""
import re
import unicodedata

_VIRAMA = "्"
_NUKTA = "़"
_ANUSVARA = "ं"
_CHANDRABINDU = "ँ"
_VISARGA = "ः"

_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "ळ": "l",
    "": "gy",   # ज्ञ
    "": "ksh",  # क्ष
}
# Consonant + nukta (Urdu/Persian sounds).
_NUKTA_FORMS = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f", "य": "y", "न": "n", "र": "r", "ल": "l"}
_LABIALS = ("p", "b", "m")

_COMMON_WORDS = {
    "है": "hai", "हैं": "hain", "में": "mein", "मैं": "main", "नहीं": "nahin", "नही": "nahi",
    "कि": "ki", "की": "ki", "के": "ke", "का": "ka", "को": "ko", "से": "se", "और": "aur",
    "हम": "hum", "तुम": "tum", "यह": "yeh", "वह": "woh", "ये": "ye", "वो": "wo",
    "क्या": "kya", "क्यों": "kyon", "हाँ": "haan", "हां": "haan", "भी": "bhi", "ही": "hi",
    "तो": "to", "जो": "jo", "पर": "par", "एक": "ek", "आप": "aap", "अब": "ab", "सब": "sab",
    "कुछ": "kuch", "बहुत": "bahut", "ठीक": "theek", "मुझे": "mujhe", "हमें": "humein",
    "उन्हें": "unhein", "यहाँ": "yahan", "वहाँ": "wahan", "कहाँ": "kahan", "जब": "jab",
    "तब": "tab", "अगर": "agar", "लेकिन": "lekin", "क्योंकि": "kyunki", "था": "tha",
    "थी": "thi", "थे": "the", "गया": "gaya", "करना": "karna", "करते": "karte", "इसलिए": "isliye",
}
_COMMON_WORDS = {unicodedata.normalize("NFD", k): v for k, v in _COMMON_WORDS.items()}

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_DEVANAGARI = re.compile(r"[ऀ-ॣ०-ॿ]")
_WORD = re.compile(r"[ऀ-ॣ०-ॿ]+")


def has_devanagari(text):
    return bool(_DEVANAGARI.search(text))


def _units(word):
    """Split a word into [consonant, vowel, has_inherent_a, nasal/visarga tail] units."""
    units = []
    i = 0
    while i < len(word):
        ch = word[i]
        if ch in _CONSONANTS:
            roman = _CONSONANTS[ch]
            if i + 1 < len(word) and word[i + 1] == _NUKTA:
                roman = _NUKTA_FORMS.get(ch, roman)
                i += 1
            unit = [roman, "a", True, ""]
            if i + 1 < len(word):
                nxt = word[i + 1]
                if nxt == _VIRAMA:
                    unit[1], unit[2] = "", False
                    i += 1
                elif nxt in _MATRAS:
                    unit[1], unit[2] = _MATRAS[nxt], False
                    i += 1
            units.append(unit)
        elif ch in _VOWELS:
            units.append(["", _VOWELS[ch], False, ""])
        elif ch in (_ANUSVARA, _CHANDRABINDU):
            if units:
                units[-1][3] = "N"
        elif ch == _VISARGA:
            if units:
                units[-1][3] = "h"
        elif ch == "ॐ":
            units.append(["", "om", False, ""])
        elif ch == _NUKTA:
            pass
        else:
            units.append([ch, "", False, ""])
        i += 1
    return units


def _word_to_roman(word):
    if word in _COMMON_WORDS:
        return _COMMON_WORDS[word]
    units = _units(word)
    n = len(units)
    if n > 1:
        last = units[-1]
        if last[2] and not last[3]:
            last[1] = ""
        # Medial schwa deletion, right to left: V C a C V -> V C C V. Not after a nasal
        # (zindagi, not zindgi): that would make a three-consonant cluster.
        for k in range(n - 2, 0, -1):
            u, prev, nxt = units[k], units[k - 1], units[k + 1]
            if u[2] and u[1] and not u[3] and prev[1] and not prev[3] and nxt[0] and nxt[1]:
                u[1] = ""
        # A long vowel letter right after another vowel reads short: aaoonga -> aaunga.
        for k in range(1, n):
            if not units[k][0] and units[k - 1][1]:
                units[k][1] = {"oo": "u", "ee": "i"}.get(units[k][1], units[k][1])
        # Everyday spelling shortens long vowels at the end: karnaa -> karna.
        last = units[-1]
        if last[0]:
            last[1] = {"aa": "a", "ee": "i", "oo": "u"}.get(last[1], last[1])

    out = []
    for k, (cons, vowel, _inherent, tail) in enumerate(units):
        out.append(cons + vowel)
        if tail == "N":
            following = units[k + 1][0] if k + 1 < n else ""
            out.append("m" if following.startswith(_LABIALS) else "n")
        elif tail:
            out.append(tail)
    return "".join(out)


def to_roman(text):
    if not has_devanagari(text):
        return text
    t = unicodedata.normalize("NFD", text)
    t = t.replace("।", ".").replace("॥", ".").translate(_DIGITS)
    t = t.replace("ज" + _VIRAMA + "ञ", "").replace("क" + _VIRAMA + "ष", "")
    t = _WORD.sub(lambda m: _word_to_roman(m.group()), t)
    t = unicodedata.normalize("NFC", t)
    t = re.sub(r"\s+([.,!?])", r"\1", t)
    t = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
    return t
