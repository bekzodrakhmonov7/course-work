"""Text cut into sentences by the Unicode sentence-boundary rules (UAX #29, rules SB3 to SB11), the same in every
language: the passages found, at answer time, and the answering model's answer as it arrives (docs/adr/0023).

Two shapes of the documentation are kept whole beside the rules: a table row, which Docling writes as a run of
`row, Header = value.` cells, is one sentence with its headers, and a list item, one line, is one sentence with its
number. Quote numbers written after a sentence's full stop, `… days. [1]`, stay with that sentence.
"""

from __future__ import annotations

import re
import unicodedata

# Sentence_Break classes (UAX #29, table 4) as far as the rules below tell them apart.
_SEP, _SP, _LOWER, _UPPER, _OLETTER, _NUMERIC, _ATERM, _STERM, _CLOSE, _SCONTINUE, _EXTEND, _OTHER = range(12)

_SEPARATORS = "\n\r\x85  "
_ATERMS = ".․﹒．"
_STERMS = "!?։؟۔܀܁܂߹।॥‼‽⁇⁈⁉。﹖﹗！？｡"
_SCONTINUES = ",-:;՝،؍߸᠂᠈–—、︐︑︓︱︲﹐﹑﹕﹘﹣，－：；､"
_QUOTATION_MARKS = "\"'«»‘’‚‛“”„‟‹›「」『』"


def _class(char: str) -> int:
    if char in _SEPARATORS:
        return _SEP
    if char in _ATERMS:
        return _ATERM
    if char in _STERMS:
        return _STERM
    if char in _SCONTINUES:
        return _SCONTINUE
    if char.isspace():
        return _SP
    category = unicodedata.category(char)
    if category == "Ll":
        return _LOWER
    if category in ("Lu", "Lt"):
        return _UPPER
    if category[0] == "L":
        return _OLETTER
    if category == "Nd":
        return _NUMERIC
    if category in ("Ps", "Pe", "Pi", "Pf") or char in _QUOTATION_MARKS:
        return _CLOSE
    if category in ("Mn", "Me", "Mc", "Cf"):
        return _EXTEND
    return _OTHER


# Quote numbers, `[1][2]`, after a sentence's end and its spaces.
_QUOTE_NUMBERS = re.compile(r"(?:\[\d+\][ \t]*)+")
# The beginning of quote numbers that may yet be whole.
_QUOTE_NUMBERS_BEGUN = re.compile(r"(?:\[\d+\][ \t]*)*\[\d*\Z")
# A list item's number alone, which is no sentence of its own.
_ITEM_NUMBER = re.compile(r"\d{1,3}[.)]")
# A table cell as Docling writes it: `row, Header = value.`, the value up to a full stop followed by a space or the end.
_CELL = re.compile(r"(?P<row>[^\s,=.][^,=.\n]*?), (?P<header>[^=\n,]+?) = (?P<value>[^\n]*?)\.(?=[ \t]|\Z)")


def _boundaries(text: str, final: bool) -> list[int]:
    """Where each sentence of `text` ends. Unless `final`, more text may follow, and an end that the text after it
    could yet undo is not given; with `final`, the end of the text is one."""
    classes = [_class(c) for c in text]
    # SB5: an Extend or Format character belongs to the one before it.
    bases = [i for i, c in enumerate(classes) if c != _EXTEND or i == 0]
    ends = []

    def at(k: int) -> int | None:
        return classes[bases[k]] if k < len(bases) else None

    k = 0
    while k < len(bases):
        c = at(k)
        if c == _SEP:
            # SB3, SB4: a paragraph separator ends a sentence, CR LF being one.
            if text[bases[k]] == "\r" and k + 1 < len(bases) and text[bases[k + 1]] == "\n":
                k += 1
            if k + 1 < len(bases) or final:
                ends.append(bases[k] + 1)
            k += 1
            continue
        if c not in (_ATERM, _STERM):
            k += 1
            continue
        nxt = at(k + 1)
        if nxt is None and not final:
            break
        if c == _ATERM and (nxt == _NUMERIC or (nxt == _UPPER and k > 0 and at(k - 1) in (_UPPER, _LOWER))):
            k += 1  # SB6, SB7
            continue
        # SB9, SB10: closing punctuation, then spaces, then perhaps a paragraph separator, stay with the sentence.
        r = k + 1
        if r < len(bases) and (numbers := _QUOTE_NUMBERS.match(text, bases[r])):
            r += len(numbers[0])
        while at(r) == _CLOSE:
            r += 1
        while at(r) == _SP:
            r += 1
        rest = text[bases[r]:] if r < len(bases) else ""
        if numbers := _QUOTE_NUMBERS.match(rest):
            r += len(numbers[0])
        elif not final and _QUOTE_NUMBERS_BEGUN.match(rest):
            break
        if at(r) == _SEP:
            if text[bases[r]] == "\r" and at(r + 1) == _SEP and text[bases[r + 1]] == "\n":
                r += 1
            r += 1
        elif c == _ATERM:
            # SB8: a full stop before a lowercase word, past anything but letters, separators and ends, ends nothing.
            ahead = r
            while ahead < len(bases) and at(ahead) not in (_OLETTER, _UPPER, _LOWER, _SEP, _ATERM, _STERM):
                ahead += 1
            if ahead == len(bases) and not final:
                break
            if at(ahead) == _LOWER:
                k += 1
                continue
        if at(r) in (_SCONTINUE, _ATERM, _STERM):
            k += 1  # SB8a
            continue
        if r == len(bases) and not final:
            break
        ends.append(bases[r] if r < len(bases) else len(text))
        k = r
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
