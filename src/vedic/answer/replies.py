"""The fixed replies. Code chooses them; a model never writes them.

Texts exist in English, in Hindi in Devanagari and in Hindi in Roman letters. Any other
language gets English until its texts are written (C2.6). The society checks the Hindi.
"""

from __future__ import annotations

from typing import Literal

FixedKind = Literal[
    "not_found",
    "not_found_related",  # not found, with related mantras listed below it (D-54)
    "partial",
    "out_of_scope",
    "blocked",
    "error",
    "greeting",
    "thanks",
    "limited",  # approved_only mode: only approved answers can be given now
    "busy",  # off mode, or the request's deadline cut the answer before any sentence was shown
    "passages_only",  # passages_only mode: the matching passages, with no written answer
]

_TEXTS: dict[str, dict[FixedKind, str]] = {
    "en": {
        "not_found": "The commentaries in the library do not answer this question.",
        "not_found_related": (
            "The commentaries in the library do not answer this question. "
            "These mantras may be related to it."
        ),
        "partial": "Part of your question is not answered by the commentaries in the library.",
        "out_of_scope": (
            "This chatbot answers only from the Vedic mantras and their commentaries "
            "in its library."
        ),
        "blocked": "This question cannot be answered here.",
        "error": "Something went wrong. Please try again.",
        "greeting": "Namaste. Ask a question about the Vedic mantras and their commentaries.",
        "thanks": "You are welcome. Ask another question whenever you like.",
        "limited": (
            "Right now this service can give only answers that the committee has approved. "
            "Please try again later."
        ),
        "busy": "The service is busy right now. Please try again later.",
        "passages_only": (
            "Writing is paused right now. These passages from the library match your question."
        ),
    },
    "hi-Deva": {
        "not_found": "पुस्तकालय की टीकाओं में इस प्रश्न का उत्तर नहीं मिला।",
        "not_found_related": (
            "पुस्तकालय की टीकाओं में इस प्रश्न का उत्तर नहीं मिला। ये मन्त्र इससे सम्बन्धित हो सकते हैं।"
        ),
        "partial": "आपके प्रश्न के कुछ भाग का उत्तर पुस्तकालय की टीकाओं में नहीं है।",
        "out_of_scope": ("यहाँ केवल पुस्तकालय के वैदिक मन्त्रों और उनकी टीकाओं से उत्तर दिए जाते हैं।"),
        "blocked": "इस प्रश्न का उत्तर यहाँ नहीं दिया जा सकता।",
        "error": "कुछ गड़बड़ हो गई। कृपया फिर से प्रयास करें।",
        "greeting": "नमस्ते। वैदिक मन्त्रों और उनकी टीकाओं के बारे में प्रश्न पूछिए।",
        "thanks": "धन्यवाद। जब चाहें, दूसरा प्रश्न पूछिए।",
        "limited": ("अभी यह सेवा केवल समिति द्वारा स्वीकृत उत्तर दे सकती है। कृपया बाद में फिर से प्रयास करें।"),
        "busy": "सेवा अभी व्यस्त है। कृपया बाद में फिर से प्रयास करें।",
        "passages_only": "अभी उत्तर लिखना रुका हुआ है। पुस्तकालय के ये अंश आपके प्रश्न से मेल खाते हैं।",
    },
    "hi-Latn": {
        "not_found": "Pustakalaya ki tikaon mein is prashn ka uttar nahin mila.",
        "not_found_related": (
            "Pustakalaya ki tikaon mein is prashn ka uttar nahin mila. "
            "Ye mantra isse sambandhit ho sakte hain."
        ),
        "partial": "Aapke prashn ke kuchh bhaag ka uttar pustakalaya ki tikaon mein nahin hai.",
        "out_of_scope": (
            "Yahan keval pustakalaya ke vaidik mantron aur unki tikaon se uttar diye jaate hain."
        ),
        "blocked": "Is prashn ka uttar yahan nahin diya ja sakta.",
        "error": "Kuchh gadbad ho gayi. Kripya phir se prayaas karein.",
        "greeting": "Namaste. Vaidik mantron aur unki tikaon ke baare mein prashn poochhiye.",
        "thanks": "Dhanyavaad. Jab chahein, doosra prashn poochhiye.",
        "limited": (
            "Abhi yeh seva keval samiti dwara svikrit uttar de sakti hai. "
            "Kripya baad mein phir se prayaas karein."
        ),
        "busy": "Seva abhi vyast hai. Kripya baad mein phir se prayaas karein.",
        "passages_only": (
            "Abhi uttar likhna ruka hua hai. "
            "Pustakalaya ke ye ansh aapke prashn se mel khaate hain."
        ),
    },
}


def fixed_reply(kind: FixedKind, language: str, script: str) -> str:
    """The fixed text of this kind, in the user's language and script where it exists."""
    if language == "hi":
        return _TEXTS["hi-Latn" if script == "Latn" else "hi-Deva"][kind]
    return _TEXTS["en"][kind]
