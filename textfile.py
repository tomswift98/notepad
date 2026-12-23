# Text files for notepad.py: encodings and line endings.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import codecs
import os
import re
from bisect import bisect_left
from collections import Counter, deque

ANSI = 'ANSI'
UNICODE = 'Unicode'
UNICODE_BIG_ENDIAN = 'Unicode big endian'
UTF_8 = 'UTF-8'
# These keep the byte order mark at the start of a file, or the lack of one
UTF_8_MARKED = 'UTF-8 with a mark'
UNICODE_UNMARKED = 'Unicode without a mark'
UNICODE_BIG_ENDIAN_UNMARKED = 'Unicode big endian without a mark'

# What Notepad offers, in its order. The other three count as one of these, see choice_for.
CHOICES = (ANSI, UNICODE, UNICODE_BIG_ENDIAN, UTF_8)

# The codec, and the bytes the file starts with. "ANSI" is what Windows calls the encoding
# for its own language, so elsewhere use the one for Western Europe and America.
CODECS = {
    ANSI: ('mbcs' if os.name == 'nt' else 'cp1252', b''),
    UNICODE: ('utf-16-le', codecs.BOM_UTF16_LE),
    UNICODE_BIG_ENDIAN: ('utf-16-be', codecs.BOM_UTF16_BE),
    UTF_8: ('utf-8', b''),
    UTF_8_MARKED: ('utf-8', codecs.BOM_UTF8),
    UNICODE_UNMARKED: ('utf-16-le', b''),
    UNICODE_BIG_ENDIAN_UNMARKED: ('utf-16-be', b''),
}
# The same encoding, with the mark that Notepad does not give it by itself, or without the one that it does
OTHER_MARK = {UTF_8: UTF_8_MARKED, UNICODE: UNICODE_UNMARKED, UNICODE_BIG_ENDIAN: UNICODE_BIG_ENDIAN_UNMARKED}

# for new documents, and files in which every encoding looks the same
DEFAULT = ANSI if os.name == 'nt' else UTF_8


def choice_for(encoding):
    """Return what to show for an encoding in the list of choices."""
    return next((choice for choice, other in OTHER_MARK.items() if other == encoding), encoding)


def decode(data, chosen=None):
    """Return the text of a file and its encoding. Raise UnicodeError if it is not text.

    The encoding is recognized from the contents, unless the user chose one of CHOICES."""
    if chosen:
        encoding = chosen
        if chosen == UTF_8:
            if data.startswith(CODECS[UTF_8_MARKED][1]):
                encoding = UTF_8_MARKED
        elif data and not data.startswith(CODECS[chosen][1]):  # an empty file can still get its mark
            encoding = OTHER_MARK[chosen]
        codec, mark = CODECS[encoding]
        return data[len(mark):].decode(codec, error_handling(codec, 'strict')), encoding
    for encoding in (UNICODE, UNICODE_BIG_ENDIAN, UTF_8_MARKED):
        codec, mark = CODECS[encoding]
        if data.startswith(mark):
            return data[len(mark):].decode(codec), encoding
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        if b'\0' in data:
            raise UnicodeError('This is not a text file.')
        codec = CODECS[ANSI][0]
        return data.decode(codec, error_handling(codec, 'strict')), ANSI
    return text, DEFAULT if len(text) == len(data) else UTF_8


def detect(path):
    """Return the encoding of a file from how it starts, or DEFAULT if it cannot be read."""
    try:
        with open(path, 'rb') as f:
            data = f.read(100000)
            complete = not f.read(1)
    except OSError:
        return DEFAULT
    for encoding in (UNICODE, UNICODE_BIG_ENDIAN, UTF_8_MARKED):
        if data.startswith(CODECS[encoding][1]):
            return encoding
    try:
        # the start of a large file can end in the middle of a character, which is fine
        text = codecs.getincrementaldecoder('utf-8')().decode(data, complete)
    except UnicodeDecodeError:
        return ANSI
    return DEFAULT if text.isascii() else UTF_8


def encode(text, encoding, errors='strict'):
    """Return the bytes for a file. Raise UnicodeEncodeError if the encoding lacks a character."""
    codec, mark = CODECS[encoding]
    return mark + text.encode(codec, error_handling(codec, errors))


def error_handling(codec, errors):
    return 'notepad-' + errors if codec == 'cp1252' else errors


LINE_ENDINGS = re.compile('\r\n|\r|\n')


def split_line_ending(text):
    """Return the text with plain \\n line endings, and the line ending it had most."""
    found = count_line_endings(text)
    line_ending = max(found, key=found.get) if any(found.values()) else os.linesep
    return text.replace('\r\n', '\n').replace('\r', '\n'), line_ending


def count_line_endings(text):
    """Return how many there are of each kind. Much faster than LINE_ENDINGS for a large file."""
    pairs = text.count('\r\n')
    return {'\r\n': pairs, '\n': text.count('\n') - pairs, '\r': text.count('\r') - pairs}


def describe_line_ending(line_ending, mixed_lines=None):
    """Return what the status bar says, in the words of Windows 10."""
    system, name = {'\r\n': ('Windows', 'CRLF'), '\n': ('Unix', 'LF'), '\r': ('Macintosh', 'CR')}[line_ending]
    return 'Mixed (mostly %s)' % name if mixed_lines else '%s (%s)' % (system, name)


class MixedLines:
    """Remembers the line ending of every line, for a file that has more than one kind."""

    def __init__(self, text):
        self.lines = LINE_ENDINGS.split(text)
        self.endings = LINE_ENDINGS.findall(text)

    def restore(self, text):
        """Return an edited text with the old endings. A new line gets the ending of the one above it."""
        lines = text.split('\n')
        endings = [None] * len(lines)
        for old, new in matching_lines(self.lines, lines):
            if old < len(self.endings):
                endings[new] = self.endings[old]
        previous = next((ending for ending in endings if ending), self.endings[0])
        for i, ending in enumerate(endings):
            previous = endings[i] = ending or previous
        endings[-1] = ''  # nothing follows the last line
        return ''.join(line + ending for line, ending in zip(lines, endings))


def mixed_lines(text):
    """Return a MixedLines, or None if all line endings are the same."""
    kinds = sum(count > 0 for count in count_line_endings(text).values())
    return MixedLines(text) if kinds > 1 else None


def matching_lines(old, new):
    """Return the pairs of indexes of lines that are the same in two versions, were moved, or were edited in place.

    Like a tool that shows the differences: it looks for lines that exist once in both versions, and fills in
    what is between them. That is fast for large files too."""
    pairs, edited = [], []
    parts = [(0, len(old), 0, len(new))]
    while parts:
        a, a_end, b, b_end = parts.pop()
        while a < a_end and b < b_end and old[a] == new[b]:
            pairs.append((a, b))
            a, b = a + 1, b + 1
        while a < a_end and b < b_end and old[a_end - 1] == new[b_end - 1]:
            a_end, b_end = a_end - 1, b_end - 1
            pairs.append((a_end, b_end))
        if a == a_end or b == b_end:
            continue
        anchors = common_order(old, a, a_end, new, b, b_end)
        if anchors:
            for i, j in anchors + [(a_end, b_end)]:
                parts.append((a, i, b, j))
                a, b = i, j
            # each part starts with its anchor, which the first loop takes away
        else:
            edited.append((a, a_end, b, b_end))

    # what is left can still be somewhere else
    old_left = set(range(len(old))).difference(i for i, _ in pairs)
    new_left = set(range(len(new))).difference(j for _, j in pairs)
    places = {}
    for i in sorted(old_left):
        places.setdefault(old[i], deque()).append(i)
    for j in sorted(new_left):
        if places.get(new[j]):
            i = places[new[j]].popleft()
            pairs.append((i, j))
            old_left.remove(i)
            new_left.remove(j)
    for a, a_end, b, b_end in edited:
        pairs += zip((i for i in range(a, a_end) if i in old_left), (j for j in range(b, b_end) if j in new_left))
    return pairs


def common_order(old, a, a_end, new, b, b_end):
    """Return the longest series of lines that exist once in both parts, in the same order."""
    old_count, new_count = Counter(old[a:a_end]), Counter(new[b:b_end])
    place = {new[j]: j for j in range(b, b_end) if new_count[new[j]] == 1}
    ends, piles, before = [], [], {}  # the usual way to find the longest rising series
    for i in range(a, a_end):
        j = place.get(old[i]) if old_count[old[i]] == 1 else None
        if j is None:
            continue
        pile = bisect_left(ends, j)
        before[(i, j)] = piles[pile - 1] if pile else None
        ends[pile:pile + 1] = [j]
        piles[pile:pile + 1] = [(i, j)]
    series = []
    pair = piles[-1] if piles else None
    while pair:
        series.append(pair)
        pair = before[pair]
    return series[::-1]


# Tk ends a text at a zero byte, so show something else in its place
ZERO_SIGNS = ('\u2400', '\ue000', '\ue001', '\ue002')


def hide_zeros(text):
    """Return the text without zero bytes, and the sign that stands for them, or None if there are none."""
    if '\0' not in text:
        return text, None
    for sign in ZERO_SIGNS:
        if sign not in text:
            return text.replace('\0', sign), sign
    raise UnicodeError('The file has zero bytes, which cannot be shown.')


def allow_gaps(error):
    """Let the few bytes without a meaning in Windows' Western encoding through as they are, like Windows does."""
    if isinstance(error, UnicodeDecodeError):
        return ''.join(map(chr, error.object[error.start:error.end])), error.end
    if all(char in '\x81\x8d\x8f\x90\x9d' for char in error.object[error.start:error.end]):
        return bytes(map(ord, error.object[error.start:error.end])), error.end
    raise error


def allow_gaps_or_replace(error):
    char = error.object[error.start]
    return bytes([ord(char)]) if char in '\x81\x8d\x8f\x90\x9d' else b'?', error.start + 1


codecs.register_error('notepad-strict', allow_gaps)
codecs.register_error('notepad-replace', allow_gaps_or_replace)
