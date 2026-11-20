"""Case and Latin-mark folding: the one rule by which two texts that differ only so are one.

Case is ignored, and so are the marks on Latin letters (`įmonė` is `imone`);
other letters, Cyrillic among them, are kept as they are (`й` stays `й`).
Everything else in the text is kept.
"""

import unicodedata


def folded(text: str) -> str:
    """`text` in lower case, with the marks on its Latin letters taken off."""
    kept = []
    latin_base = False
    for char in unicodedata.normalize("NFD", text.lower()):
        if unicodedata.combining(char):
            if not latin_base:
                kept.append(char)
            continue
        latin_base = unicodedata.name(char, "").startswith("LATIN")
        kept.append(char)
    # Composed again, so that a mark kept on a letter that is not Latin (`й`) is one character with it.
    return unicodedata.normalize("NFC", "".join(kept))
