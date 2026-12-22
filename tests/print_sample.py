"""Writes PDF files to look at, to check how printing comes out: python3 tests/print_sample.py FOLDER"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import printing  # noqa: E402

TEXT = """The quick brown fox jumps over the lazy dog. 0123456789
iiiiiiiiii|
WWWWWWWWWW|   these two bars line up in a font like Courier New

French:    \u00e9l\u00e8ve, gar\u00e7on, \u0153uvre
Russian:   \u041f\u0440\u0438\u0432\u0435\u0442, \u043c\u0438\u0440
Greek:     \u039a\u03b1\u03bb\u03b7\u03bc\u03ad\u03c1\u03b1
Chinese:   \u4f60\u597d\uff0c\u4e16\u754c
Japanese:  \u3053\u3093\u306b\u3061\u306f
Hebrew:    \u05e9\u05dc\u05d5\u05dd
Arabic:    \u0645\u0631\u062d\u0628\u0627
Emoji:     \U0001f600 \U0001f389

""" + "This long line has to break between words at the edge of the paper. " * 4 + "\n" + "x" * 200 + "\n"

if __name__ == '__main__':
    folder = sys.argv[1]
    os.makedirs(folder, exist_ok=True)
    for name, font in (('courier', printing.Font('Courier New', 10)),
                       ('courier-bold-italic', printing.Font('Courier New', 10, bold=True, italic=True)),
                       ('times', printing.Font('Times New Roman', 14))):
        printing.write_pdf(os.path.join(folder, name + '.pdf'), TEXT, name + '.txt', printing.PageSetup('en_US'), font)
    print('written with', printing.pdf_class().__name__)
