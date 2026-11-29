"""Fixed texts shown to the visitor, in Hindi, Hindi in Roman letters, and English.

The decision to show one is made by code. Other reply languages get the English text.
"""

from __future__ import annotations

from typing import Literal

Voice = Literal["hi", "hi_latn", "en"]

_TEXTS: dict[str, dict[Voice, str]] = {
    "decline": {
        "hi": "क्षमा करें, पुस्तकालय के भाष्यों में इस प्रश्न का उत्तर नहीं मिला। नीचे कुछ संबंधित मन्त्र हैं।",
        "hi_latn": "Kshama karein, pustakalaya ke bhashyon mein is prashn ka uttar nahin mila. "
        "Neeche kuch sambandhit mantra hain.",
        "en": "Sorry, the library's commentaries do not answer this question. "
        "Some related mantras are listed below.",
    },
    "out_of_scope": {
        "hi": "मैं केवल वेदों और उनके भाष्यों से जुड़े प्रश्नों का उत्तर दे सकता हूँ।",
        "hi_latn": "Main keval Vedon aur unke bhashyon se jude prashnon ka uttar de sakta hoon.",
        "en": "I can answer only questions about the Vedas and their commentaries.",
    },
    "missing": {
        "hi": "यह मन्त्र पुस्तकालय में नहीं मिला: {ref}",
        "hi_latn": "Yeh mantra pustakalaya mein nahin mila: {ref}",
        "en": "This mantra is not in the library: {ref}",
    },
    "ambiguous": {
        "hi": "आप किस मन्त्र के बारे में पूछ रहे हैं? {options}",
        "hi_latn": "Aap kis mantra ke baare mein poochh rahe hain? {options}",
        "en": "Which mantra do you mean? {options}",
    },
    "list": {
        "hi": "{count} मन्त्र ({label})",
        "hi_latn": "{count} mantra ({label})",
        "en": "{count} mantras ({label})",
    },
    "broad": {
        "hi": "इस विषय पर चुने हुए मन्त्र",
        "hi_latn": "Is vishay par chune hue mantra",
        "en": "Selected mantras on this theme",
    },
    "busy": {
        "hi": "सेवा अभी व्यस्त है। कृपया थोड़ी देर बाद पूछें।",
        "hi_latn": "Seva abhi vyast hai. Kripya thodi der baad poochhein.",
        "en": "The service is busy. Please ask again a little later.",
    },
    "limited": {
        "hi": "बहुत अधिक प्रश्न। कृपया एक मिनट बाद पूछें।",
        "hi_latn": "Bahut adhik prashn. Kripya ek minute baad poochhein.",
        "en": "Too many questions. Please wait a minute and ask again.",
    },
    "closed": {
        "hi": "सेवा अभी बंद है।",
        "hi_latn": "Seva abhi band hai.",
        "en": "The service is closed at the moment.",
    },
    "error": {
        "hi": "कुछ गड़बड़ हुई। कृपया फिर से पूछें।",
        "hi_latn": "Kuch gadbad hui. Kripya phir se poochhein.",
        "en": "Something went wrong. Please ask again.",
    },
}


def voice_for(language: str, script: str) -> Voice:
    if language == "hi":
        return "hi_latn" if script == "Latn" else "hi"
    return "en"


def guess_voice(question: str) -> Voice:
    """A voice from the question alone, for replies made before the plan step."""
    if any("ऀ" <= char <= "ॿ" for char in question):
        return "hi"
    return "en"


def text(key: str, voice: Voice, **values: object) -> str:
    return _TEXTS[key][voice].format(**values)
