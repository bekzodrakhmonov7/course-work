"""Text cut into sentences by the Unicode sentence-boundary rules (UAX #29, through ICU), the same in every
language: the passages found, at answer time, and the answering model's answer as it arrives (docs/adr/0023).

Two shapes of the documentation are kept whole beside the rules: a table row, which Docling writes as a run of
`row, Header = value.` cells, is one sentence with its headers, and a list item, one line, is one sentence with its
number. Quote numbers written after a sentence's full stop, after a space, `… days. [1]`, or right after it,
`… days.[1]`, stay with that sentence.
"""

from __future__ import annotations

import re

from icu4py.breakers import SentenceBreaker

# The root locale: the rules alone, the same in every language.
_LOCALE = "root"
# Paragraph separators and sentence ends (Sentence_Break Sep, ATerm, STerm): once one of them, or a letter, follows an
# end, more text can no longer undo it (UAX #29, SB8).
_ENDS = ".\u2024\ufe52\uff0e!?\u0589\u061f\u06d4\u203c\u203d\u2047\u2048\u2049\u3002\ufe56\ufe57\uff01\uff1f\uff61"
_DECIDING = "\n\r\x85\u2028\u2029" + _ENDS


# Quote numbers, `[1][2]`, after a sentence's end and its spaces, or right after the end.
_QUOTE_NUMBERS = re.compile(r"(?:\[\d+\][ \t]*)+")
# A sentence's end, with the closing marks and quote numbers that may follow it, at the end of a text.
_ENDED = re.compile("[" + re.escape(_ENDS) + "]" + r"[\"'\u201d\u2019\u00bb)\]]*[ \t]*(?:\[\d+\][ \t]*)*\Z")
# The beginning of quote numbers that may yet be whole.
_QUOTE_NUMBERS_BEGUN = re.compile(r"(?:\[\d+\][ \t]*)*\[\d*\Z")
# A list item's number alone, which is no sentence of its own.
_ITEM_NUMBER = re.compile(r"\d{1,3}[.)]")
# A table cell as Docling writes it: `row, Header = value.`, the value up to a full stop followed by a space or the end.
_CELL = re.compile(r"(?P<row>[^\s,=.][^,=.\n]*?), (?P<header>[^=\n,]+?) = (?P<value>[^\n]*?)\.(?=[ \t]|\Z)")


def _boundaries(text: str, final: bool) -> list[int]:
    """Where each sentence of `text` ends. Unless `final`, more text may follow, and an end that the text after it
    could yet undo is not given; with `final`, the end of the text is one."""
    ends: list[int] = []
    rule_end = 0
    # ICU's offsets count UTF-16 units, so the ends are summed from the pieces, which are Python strings.
    for piece in SentenceBreaker(text, _LOCALE):
        rule_end += len(piece)
        end = rule_end
        if end < len(text):
            # By the rules an opening bracket right after a sentence's end still belongs to that sentence, so quote
            # numbers written with no space, `… days.[1]`, begin one character before the end the rules give.
            begin = end - 1 if text[end - 1] == "[" else end
            if numbers := _QUOTE_NUMBERS.match(text, begin):
                end = numbers.end()
            elif not final and _QUOTE_NUMBERS_BEGUN.match(text, end):
                break
        if ends and end <= ends[-1]:
            continue
        if not final and (end >= len(text) or not any(c.isalpha() or c in _DECIDING for c in text[end:])):
            break
        ends.append(min(end, len(text)))
    if final and (not ends or ends[-1] < len(text)):
        ends.append(len(text))
    return ends


def _pieces(text: str, final: bool) -> tuple[list[str], str]:
    """The sentences of `text` by the rules, as written, and the text after the last whose end is certain."""
    pieces, start = [], 0
    for end in _boundaries(text, final):
        pieces.append(text[start:end])
        start = end
    return pieces, text[start:]


def _kept_whole(pieces: list[str]) -> list[str]:
    """`pieces` stripped, without empty ones, a list item's number joined to its item and a table row's cells to
    one sentence."""
    out: list[str] = []
    for piece in (p.strip() for p in pieces):
        if not piece:
            continue
        if out and _ITEM_NUMBER.fullmatch(out[-1]) and "\n" not in out[-1]:
            out[-1] = f"{out[-1]} {piece}"
        else:
            out.append(piece)
    return out


def _cells_as_rows(text: str) -> list[tuple[bool, str]]:
    """`text` as runs: (True, a table row's cells) for each row of Docling's cells, (False, other text)."""
    runs: list[tuple[bool, str]] = []
    start = 0
    row_key, row_start, row_end = None, 0, 0
    for cell in _CELL.finditer(text):
        key = cell["row"].strip()
        between = text[row_end:cell.start()]
        if row_key is not None and key == row_key and not between.strip():
            row_end = cell.end()
            continue
        if row_key is not None:
            runs.append((True, text[row_start:row_end]))
            start = row_end
        cell_start = cell.start() + len(cell["row"]) - len(cell["row"].lstrip())
        if text[start:cell_start].strip():
            runs.append((False, text[start:cell_start]))
        row_key, row_start, row_end = key, cell_start, cell.end()
    if row_key is not None:
        runs.append((True, text[row_start:row_end]))
        start = row_end
    if text[start:].strip():
        runs.append((False, text[start:]))
    return runs


def sentences(text: str) -> list[str]:
    """The sentences of `text`, a passage's or a whole answer's, in order and stripped."""
    out: list[str] = []
    for is_row, run in _cells_as_rows(text):
        out += [run.strip()] if is_row else _kept_whole(_pieces(run, final=True)[0])
    return out


def complete_sentences(text: str, *, final: bool = False) -> tuple[list[str], str]:
    """The sentences of `text`, an answer arriving, that are certainly whole, stripped, and the text after them, which
    more text may yet extend; with `final`, the answer has ended, and every sentence is whole."""
    pieces, rest = _pieces(text, final=final)
    # A list item's number waits for its item.
    if not final and pieces and _ITEM_NUMBER.fullmatch(pieces[-1].strip()):
        rest = pieces.pop() + rest
    return _kept_whole(pieces), rest


def ends_finished(sentence: str) -> bool:
    """Whether `sentence`, the last of an answer cut short, ends as a sentence does: in a full stop, question or
    exclamation mark, with any quote numbers after it; a list item's number alone does not."""
    sentence = sentence.strip()
    return not _ITEM_NUMBER.fullmatch(sentence) and bool(_ENDED.search(sentence))
