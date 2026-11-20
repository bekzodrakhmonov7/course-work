"""The words of a text: the one rule both indexing a passage and asking a question go through.

A word is an unbroken run of letters and digits; anything else only separates
words. Case and the marks on Latin letters are folded away (`course_work/folding.py`).
No word is dropped and no form of a word is brought to another.
"""

import re

from course_work.folding import folded

_WORD = re.compile(r"[^\W_]+")


def words(text: str) -> list[str]:
    """The distinct words of `text`, in the order they first appear."""
    return list(dict.fromkeys(_WORD.findall(folded(text))))
