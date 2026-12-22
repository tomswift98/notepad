# Text files for notepad.py: encodings and line endings.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import codecs
import os

ANSI = 'ANSI'
UNICODE = 'Unicode'
UNICODE_BIG_ENDIAN = 'Unicode big endian'
UTF_8 = 'UTF-8'
UTF_8_MARKED = 'UTF-8 with a mark'  # a file that starts with a byte order mark, which is kept

# What Notepad offers, in its order. UTF_8_MARKED counts as UTF-8 there.
CHOICES = (ANSI, UNICODE, UNICODE_BIG_ENDIAN, UTF_8)

# The codec, and the bytes the file starts with. "ANSI" is what Windows calls the encoding
# for its own language, so elsewhere use the one for Western Europe and America.
CODECS = {
    ANSI: ('mbcs' if os.name == 'nt' else 'cp1252', b''),
    UNICODE: ('utf-16-le', codecs.BOM_UTF16_LE),
    UNICODE_BIG_ENDIAN: ('utf-16-be', codecs.BOM_UTF16_BE),
    UTF_8: ('utf-8', b''),
    UTF_8_MARKED: ('utf-8', codecs.BOM_UTF8),
}

# for new documents, and files in which every encoding looks the same
DEFAULT = ANSI if os.name == 'nt' else UTF_8


def choice_for(encoding):
    """Return what to show for an encoding in the list of choices."""
    return UTF_8 if encoding == UTF_8_MARKED else encoding


def decode(data):
    """Return the text of a file and its encoding. Raise UnicodeError if it is not text."""
    for encoding in (UNICODE, UNICODE_BIG_ENDIAN, UTF_8_MARKED):
        codec, mark = CODECS[encoding]
        if data.startswith(mark):
            return data[len(mark):].decode(codec), encoding
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return data.decode(CODECS[ANSI][0]), ANSI
    return text, DEFAULT if len(text) == len(data) else UTF_8


def encode(text, encoding, errors='strict'):
    """Return the bytes for a file. Raise UnicodeEncodeError if the encoding lacks a character."""
    codec, mark = CODECS[encoding]
    return mark + text.encode(codec, errors)


def split_line_ending(text):
    """Return the text with plain \\n line endings, and the line ending it had most."""
    windows = text.count('\r\n')
    counts = {'\r\n': windows, '\n': text.count('\n') - windows, '\r': text.count('\r') - windows}
    line_ending = max(counts, key=counts.get) if any(counts.values()) else os.linesep
    return text.replace('\r\n', '\n').replace('\r', '\n'), line_ending
