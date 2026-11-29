"""The fixed replies. Code chooses them; a model never writes them.

Texts exist in English, in Hindi in Devanagari and in Hindi in Roman letters. Any other
language gets English until its texts are written (C2.6). The society checks the Hindi.
"""

from __future__ import annotations

from typing import Literal

FixedKind = Literal[
    "not_found", "partial", "out_of_scope", "blocked", "error", "greeting", "thanks"
]

_TEXTS: dict[str, dict[FixedKind, str]] = {
    "en": {
        "not_found": "The commentaries in the library do not answer this question.",
        "partial": "Part of your question is not answered by the commentaries in the library.",
        "out_of_scope": (
            "This chatbot answers only from the Vedic mantras and their commentaries "
            "in its library."
        ),
        "blocked": "This question cannot be answered here.",
        "error": "Something went wrong. Please try again.",
        "greeting": "Namaste. Ask a question about the Vedic mantras and their commentaries.",
        "thanks": "You are welcome. Ask another question whenever you like.",
    },
    "hi-Deva": {
        "not_found": "पुस्तकालय की टीकाओं में इस प्रश्न का उत्तर नहीं मिला।",
        "partial": "आपके प्रश्न के कुछ भाग का उत्तर पुस्तकालय की टीकाओं में नहीं है।",
        "out_of_scope": ("यहाँ केवल पुस्तकालय के वैदिक मन्त्रों और उनकी टीकाओं से उत्तर दिए जाते हैं।"),
        "blocked": "इस प्रश्न का उत्तर यहाँ नहीं दिया जा सकता।",
        "error": "कुछ गड़बड़ हो गई। कृपया फिर से प्रयास करें।",
        "greeting": "नमस्ते। वैदिक मन्त्रों और उनकी टीकाओं के बारे में प्रश्न पूछिए।",
        "thanks": "धन्यवाद। जब चाहें, दूसरा प्रश्न पूछिए।",
    },
    "hi-Latn": {
        "not_found": "Pustakalaya ki tikaon mein is prashn ka uttar nahin mila.",
        "partial": "Aapke prashn ke kuchh bhaag ka uttar pustakalaya ki tikaon mein nahin hai.",
        "out_of_scope": (
            "Yahan keval pustakalaya ke vaidik mantron aur unki tikaon se uttar diye jaate hain."
        ),
        "blocked": "Is prashn ka uttar yahan nahin diya ja sakta.",
        "error": "Kuchh gadbad ho gayi. Kripya phir se prayaas karein.",
        "greeting": "Namaste. Vaidik mantron aur unki tikaon ke baare mein prashn poochhiye.",
        "thanks": "Dhanyavaad. Jab chahein, doosra prashn poochhiye.",
    },
}


def fixed_reply(kind: FixedKind, language: str, script: str) -> str:
    """The fixed text of this kind, in the user's language and script where it exists."""
    if language == "hi":
        return _TEXTS["hi-Latn" if script == "Latn" else "hi-Deva"][kind]
    return _TEXTS["en"][kind]
