"""The words of a text: the one rule both indexing a passage and asking a question go through.

A word is an unbroken run of letters and digits; anything else only separates
words. Case is ignored, and so are the marks on Latin letters (`įmonė` is
`imone`); other letters, Cyrillic among them, are kept as they are (`й` stays
`й`). No word is dropped and no form of a word is brought to another.
"""

import re
import unicodedata

_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> list[str]:
    """The distinct words of `text`, in the order they first appear."""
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
    plain = unicodedata.normalize("NFC", "".join(kept))
    return list(dict.fromkeys(_WORD.findall(plain)))
