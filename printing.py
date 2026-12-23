# Printing for notepad.py: page layout, and sending pages to a printer.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).
#
# Everything here is measured in points, 72 to an inch.

import ctypes
import os
import subprocess
import tempfile
from datetime import datetime

import safefile

INCH = 72.0
MILLIMETER = INCH / 25.4

# width and height, and the number Windows uses for the size
PAPERS = {
    'Letter': (8.5 * INCH, 11 * INCH, 1),
    'Legal': (8.5 * INCH, 14 * INCH, 5),
    'Executive': (7.25 * INCH, 10.5 * INCH, 7),
    'A3': (297 * MILLIMETER, 420 * MILLIMETER, 8),
    'A4': (210 * MILLIMETER, 297 * MILLIMETER, 9),
    'A5': (148 * MILLIMETER, 210 * MILLIMETER, 11),
}
LETTER_COUNTRIES = ('US', 'CA', 'MX', 'PH', 'CL', 'CO', 'VE')


class PrintError(Exception):
    """Printing failed. The message is meant for the user."""


class PageSetup:
    """What the Page Setup window controls. Starts with Notepad's own defaults."""

    def __init__(self, language=''):
        self.inches = not language or language[3:5].upper() in LETTER_COUNTRIES
        self.paper = 'Letter' if self.inches else 'A4'
        self.landscape = False
        self.left = self.right = 0.75 * INCH if self.inches else 20 * MILLIMETER
        self.top = self.bottom = 1 * INCH if self.inches else 25 * MILLIMETER
        self.header = '&f'
        self.footer = 'Page &p'

    def fits(self):
        """Return whether the margins leave at least an inch of paper to print on."""
        width, height = self.page_size()
        return (min(self.left, self.right, self.top, self.bottom) >= 0
                and width - self.left - self.right >= INCH and height - self.top - self.bottom >= INCH)

    def page_size(self):
        width, height = PAPERS[self.paper][:2]
        return (height, width) if self.landscape else (width, height)


class Font:
    def __init__(self, family, size, bold=False, italic=False):
        self.family = family
        self.size = size
        self.bold = bold
        self.italic = italic


# Page layout. A "device" is one of the classes further down. It can measure text and draw it.

def expand_codes(template, name, page, now=None):
    """Fill in a header or footer. Return its left, center and right parts."""
    now = now or datetime.now()
    values = {'f': name, 'p': str(page), 'd': now.strftime('%m/%d/%Y'), 't': now.strftime('%I:%M %p'), '&': '&'}
    parts = {'l': '', 'c': '', 'r': ''}
    # As in Notepad: unless it starts by choosing a side, all of it is centered
    aligned = template[:2].lower() in ('&l', '&c', '&r')
    side = 'c'

    i = 0
    while i < len(template):
        if template[i] == '&' and i + 1 < len(template):
            code = template[i + 1].lower()
            if code in parts:
                side = code if aligned else 'c'
            else:
                parts[side] += values.get(code, '')
            i += 2
        else:
            parts[side] += template[i]
            i += 1
    return parts['l'], parts['c'], parts['r']


def fitting_length(text, width, measure):
    """Return how many characters of text fit in width, but at least 1."""
    low, high = 1, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if measure(text[:middle]) <= width:
            low = middle
        else:
            high = middle - 1
    return low


def wrap_line(line, width, measure):
    """Break a line where it reaches the edge of the paper, between words if possible."""
    line = line.expandtabs(8)
    rows = []
    start = 0
    while True:
        # Measuring is slow, so do not try all that is left of a very long line at first
        guess = 200
        while start + guess < len(line) and measure(line[start:start + guess]) <= width:
            guess *= 2
        piece = line[start:start + guess]
        if start + guess >= len(line) and (not piece or measure(piece) <= width):
            rows.append(piece)
            return rows
        end = start + fitting_length(piece, width, measure)
        if line[end:end + 1] not in ('', ' '):
            end = line.rfind(' ', start, end) + 1 or end
        rows.append(line[start:end].rstrip())
        start = end
        while line[start:start + 1] == ' ':
            start += 1


def paginate(text, setup, device):
    """Return a list of pages, each a list of the rows on it."""
    width, height = setup.page_size()
    # the header and the footer take a row each, and leave a row free next to the text
    rows_for_notes = 2 * bool(setup.header) + 2 * bool(setup.footer)
    available = height - setup.top - setup.bottom - rows_for_notes * device.line_height
    rows_per_page = max(1, int(available / device.line_height + 0.001))

    rows = []
    for line in text.split('\n'):
        rows += wrap_line(line, width - setup.left - setup.right, device.measure)
    if len(rows) > 1 and not rows[-1]:
        rows.pop()  # a final line break does not start another line
    return [rows[i:i + rows_per_page] for i in range(0, len(rows), rows_per_page)]


def draw_pages(text, name, setup, device, first=1, last=None):
    """Draw the pages from first to last. Return how many were drawn."""
    width, height = setup.page_size()
    pages = paginate(text, setup, device)
    now = datetime.now()
    drawn = 0

    def draw_note(template, page, y):
        left, center, right = expand_codes(template, name, page, now)
        device.draw(left, setup.left, y)
        middle = (setup.left + width - setup.right) / 2
        device.draw(center, middle - device.measure(center) / 2, y)
        device.draw(right, width - setup.right - device.measure(right), y)

    for number, rows in enumerate(pages, 1):
        if number < first or (last is not None and number > last):
            continue
        device.start_page()
        y = setup.top
        if setup.header:
            draw_note(setup.header, number, y)
            y += 2 * device.line_height
        for row in rows:
            device.draw(row, setup.left, y)
            y += device.line_height
        if setup.footer:
            draw_note(setup.footer, number, height - setup.bottom - device.line_height)
        device.end_page()
        drawn += 1
    return drawn


# Linux desktops all have Pango, which can write a PDF in any font and script

class PangoPdf:
    """Writes a PDF file with the system's own text engine."""

    SCALE = 1024.0

    def __init__(self, path, size, font):
        self.load_libraries()
        cairo, pango, pangocairo = self.cairo, self.pango, self.pangocairo
        self.surface = cairo.cairo_pdf_surface_create(os.fsencode(path), *size)
        self.context = cairo.cairo_create(self.surface)
        self.layout = pangocairo.pango_cairo_create_layout(self.context)

        description = pango.pango_font_description_new()
        pango.pango_font_description_set_family(description, font.family.encode('utf-8'))
        pango.pango_font_description_set_absolute_size(description, font.size * self.SCALE)
        pango.pango_font_description_set_weight(description, 700 if font.bold else 400)
        pango.pango_font_description_set_style(description, 2 if font.italic else 0)
        pango.pango_layout_set_font_description(self.layout, description)
        pango.pango_font_description_free(description)
        pango.pango_layout_set_single_paragraph_mode(self.layout, 1)
        self.line_height = self.size_of('Ag')[1]
        self.baseline = pango.pango_layout_get_baseline(self.layout)

    @classmethod
    def load_libraries(cls):
        """Raise OSError if this system does not have them."""
        if hasattr(cls, 'cairo'):
            return
        pointer, number, integer, text = ctypes.c_void_p, ctypes.c_double, ctypes.c_int, ctypes.c_char_p
        cairo = ctypes.CDLL('libcairo.so.2')
        pango = ctypes.CDLL('libpango-1.0.so.0')
        pangocairo = ctypes.CDLL('libpangocairo-1.0.so.0')
        gobject = ctypes.CDLL('libgobject-2.0.so.0')

        for library, name, result, arguments in (
                (cairo, 'cairo_pdf_surface_create', pointer, (text, number, number)),
                (cairo, 'cairo_create', pointer, (pointer,)),
                (cairo, 'cairo_move_to', None, (pointer, number, number)),
                (cairo, 'cairo_show_page', None, (pointer,)),
                (cairo, 'cairo_destroy', None, (pointer,)),
                (cairo, 'cairo_surface_finish', None, (pointer,)),
                (cairo, 'cairo_surface_status', integer, (pointer,)),
                (cairo, 'cairo_surface_destroy', None, (pointer,)),
                (pango, 'pango_font_description_new', pointer, ()),
                (pango, 'pango_font_description_free', None, (pointer,)),
                (pango, 'pango_font_description_set_family', None, (pointer, text)),
                (pango, 'pango_font_description_set_absolute_size', None, (pointer, number)),
                (pango, 'pango_font_description_set_weight', None, (pointer, integer)),
                (pango, 'pango_font_description_set_style', None, (pointer, integer)),
                (pango, 'pango_layout_set_font_description', None, (pointer, pointer)),
                (pango, 'pango_layout_set_single_paragraph_mode', None, (pointer, integer)),
                (pango, 'pango_layout_set_text', None, (pointer, text, integer)),
                (pango, 'pango_layout_get_size', None, (pointer, ctypes.POINTER(integer), ctypes.POINTER(integer))),
                (pango, 'pango_layout_get_baseline', integer, (pointer,)),
                (pangocairo, 'pango_cairo_create_layout', pointer, (pointer,)),
                (pangocairo, 'pango_cairo_show_layout', None, (pointer, pointer)),
                (gobject, 'g_object_unref', None, (pointer,))):
            function = getattr(library, name)
            function.restype = result
            function.argtypes = arguments
        cls.pango, cls.pangocairo, cls.gobject, cls.cairo = pango, pangocairo, gobject, cairo

    def set_text(self, text):
        data = text.replace('\0', ' ').encode('utf-8', 'replace')
        self.pango.pango_layout_set_text(self.layout, data, len(data))

    def size_of(self, text):
        self.set_text(text)
        width, height = ctypes.c_int(), ctypes.c_int()
        self.pango.pango_layout_get_size(self.layout, ctypes.byref(width), ctypes.byref(height))
        return width.value / self.SCALE, height.value / self.SCALE

    def measure(self, text):
        return self.size_of(text)[0]

    def start_page(self):
        pass

    def draw(self, text, x, y):
        if text:
            self.set_text(text)
            # line up rows that borrow taller characters from another font, such as emoji
            y += (self.baseline - self.pango.pango_layout_get_baseline(self.layout)) / self.SCALE
            self.cairo.cairo_move_to(self.context, x, y)
            self.pangocairo.pango_cairo_show_layout(self.context, self.layout)

    def end_page(self):
        self.cairo.cairo_show_page(self.context)

    def close(self):
        self.cairo.cairo_surface_finish(self.surface)
        failed = self.cairo.cairo_surface_status(self.surface)
        self.gobject.g_object_unref(self.layout)
        self.cairo.cairo_destroy(self.context)
        self.cairo.cairo_surface_destroy(self.surface)
        if failed:
            raise PrintError('Unable to write the pages to a file.')


# A Mac has Core Text, which also finds other fonts for characters that the chosen one does not have

class CoreTextPdf:
    """Writes a PDF file with the text engine of a Mac."""

    LIBRARY = '/System/Library/Frameworks/{0}.framework/{0}'
    ITALIC, BOLD = 1, 2
    UTF_8 = 0x08000100

    def __init__(self, path, size, font):
        self.load_libraries()
        self.path = path
        self.page_height = size[1]
        self.font = self.make_font(font)
        self.ascent = self.text.CTFontGetAscent(self.font)
        self.line_height = (self.ascent + self.text.CTFontGetDescent(self.font)
                            + self.text.CTFontGetLeading(self.font))
        self.attributes = self.dictionary('kCTFontAttributeName', self.font)

        # Collect the file in memory, and let Python write it, which says so if that fails
        self.data = self.core.CFDataCreateMutable(None, 0)
        consumer = self.graphics.CGDataConsumerCreateWithCFData(self.data)
        self.context = self.graphics.CGPDFContextCreate(consumer, (ctypes.c_double * 4)(0, 0, *size), None)
        self.graphics.CGDataConsumerRelease(consumer)

    @classmethod
    def load_libraries(cls):
        """Raise OSError if this system does not have them."""
        if hasattr(cls, 'core'):
            return
        pointer, number, integer, unsigned = ctypes.c_void_p, ctypes.c_double, ctypes.c_long, ctypes.c_uint32
        core, graphics, text = (ctypes.CDLL(cls.LIBRARY.format(name))
                                for name in ('CoreFoundation', 'CoreGraphics', 'CoreText'))

        for library, name, result, arguments in (
                (core, 'CFRelease', None, (pointer,)),
                (core, 'CFStringCreateWithBytes', pointer,
                 (pointer, ctypes.c_char_p, integer, unsigned, ctypes.c_ubyte)),
                (core, 'CFDictionaryCreate', pointer, (pointer, pointer, pointer, integer, pointer, pointer)),
                (core, 'CFAttributedStringCreate', pointer, (pointer, pointer, pointer)),
                (core, 'CFDataCreateMutable', pointer, (pointer, integer)),
                (core, 'CFDataGetLength', integer, (pointer,)),
                (core, 'CFDataGetBytePtr', pointer, (pointer,)),
                (graphics, 'CGDataConsumerCreateWithCFData', pointer, (pointer,)),
                (graphics, 'CGDataConsumerRelease', None, (pointer,)),
                (graphics, 'CGPDFContextCreate', pointer, (pointer, pointer, pointer)),
                (graphics, 'CGPDFContextBeginPage', None, (pointer, pointer)),
                (graphics, 'CGPDFContextEndPage', None, (pointer,)),
                (graphics, 'CGPDFContextClose', None, (pointer,)),
                (graphics, 'CGContextSetTextPosition', None, (pointer, number, number)),
                (graphics, 'CGContextRelease', None, (pointer,)),
                (text, 'CTFontDescriptorCreateWithAttributes', pointer, (pointer,)),
                (text, 'CTFontCreateWithFontDescriptor', pointer, (pointer, number, pointer)),
                (text, 'CTFontCreateCopyWithSymbolicTraits', pointer, (pointer, number, pointer, unsigned, unsigned)),
                (text, 'CTFontGetAscent', number, (pointer,)),
                (text, 'CTFontGetDescent', number, (pointer,)),
                (text, 'CTFontGetLeading', number, (pointer,)),
                (text, 'CTLineCreateWithAttributedString', pointer, (pointer,)),
                (text, 'CTLineGetTypographicBounds', number, (pointer, pointer, pointer, pointer)),
                (text, 'CTLineDraw', None, (pointer, pointer))):
            function = getattr(library, name)
            function.restype = result
            function.argtypes = arguments
        cls.graphics, cls.text, cls.core = graphics, text, core

    def string(self, text):
        data = text.replace('\0', ' ').encode('utf-8', 'replace')
        return self.core.CFStringCreateWithBytes(None, data, len(data), self.UTF_8, 0)

    def dictionary(self, key, value):
        """Make a dictionary of one value, under a key that Core Text has a name for."""
        def address(name):
            return ctypes.addressof(ctypes.c_char.in_dll(self.core, name))
        return self.core.CFDictionaryCreate(
            None, ctypes.byref(ctypes.c_void_p.in_dll(self.text, key)), ctypes.byref(ctypes.c_void_p(value)), 1,
            address('kCFTypeDictionaryKeyCallBacks'), address('kCFTypeDictionaryValueCallBacks'))

    def make_font(self, font):
        family = self.string(font.family)
        attributes = self.dictionary('kCTFontFamilyNameAttribute', family)
        descriptor = self.text.CTFontDescriptorCreateWithAttributes(attributes)
        result = self.text.CTFontCreateWithFontDescriptor(descriptor, font.size, None)
        for item in (descriptor, attributes, family):
            self.core.CFRelease(item)

        # one at a time, because a font may have a bold style but no italic one
        for wanted, trait in ((font.bold, self.BOLD), (font.italic, self.ITALIC)):
            if wanted:
                styled = self.text.CTFontCreateCopyWithSymbolicTraits(result, 0, None, trait, trait)
                if styled:
                    self.core.CFRelease(result)
                    result = styled
        return result

    def make_line(self, text):
        string = self.string(text)
        attributed = self.core.CFAttributedStringCreate(None, string, self.attributes)
        line = self.text.CTLineCreateWithAttributedString(attributed)
        self.core.CFRelease(attributed)
        self.core.CFRelease(string)
        return line

    def measure(self, text):
        if not text:
            return 0
        line = self.make_line(text)
        width = self.text.CTLineGetTypographicBounds(line, None, None, None)
        self.core.CFRelease(line)
        return width

    def start_page(self):
        self.graphics.CGPDFContextBeginPage(self.context, None)

    def draw(self, text, x, y):
        if text:
            line = self.make_line(text)
            # counts from the bottom of the page, up to the line the letters stand on
            self.graphics.CGContextSetTextPosition(self.context, x, self.page_height - y - self.ascent)
            self.text.CTLineDraw(line, self.context)
            self.core.CFRelease(line)

    def end_page(self):
        self.graphics.CGPDFContextEndPage(self.context)

    def close(self):
        self.graphics.CGPDFContextClose(self.context)
        self.graphics.CGContextRelease(self.context)
        data = ctypes.string_at(self.core.CFDataGetBytePtr(self.data), self.core.CFDataGetLength(self.data))
        for item in (self.data, self.attributes, self.font):
            self.core.CFRelease(item)
        with open(self.path, 'wb') as f:
            f.write(data)


class CourierPdf:
    """Writes a PDF file without any help, if all else fails. Only knows Courier and Western characters."""

    def __init__(self, path, size, font):
        self.path = path
        self.page_width, self.page_height = size
        self.font_size = font.size
        self.font_name = 'Courier' + {(False, False): '', (True, False): '-Bold', (False, True): '-Oblique',
                                      (True, True): '-BoldOblique'}[bool(font.bold), bool(font.italic)]
        self.line_height = font.size * 1.13
        self.pages = []

    def measure(self, text):
        return len(text) * 0.6 * self.font_size

    def start_page(self):
        self.pages.append([])

    def draw(self, text, x, y):
        if text:
            data = text.encode('cp1252', 'replace')
            for special in (b'\\', b'(', b')'):
                data = data.replace(special, b'\\' + special)
            # a PDF counts from the bottom of the page, up to the line the letters stand on
            position = '%.2f %.2f' % (x, self.page_height - y - 0.8 * self.font_size)
            self.pages[-1].append(b'BT /F %.2f Tf %s Td (%s) Tj ET' % (self.font_size, position.encode(), data))

    def end_page(self):
        pass

    def close(self):
        kids = ' '.join('%d 0 R' % (4 + 2 * i) for i in range(len(self.pages)))
        objects = [
            b'<< /Type /Catalog /Pages 2 0 R >>',
            ('<< /Type /Pages /Count %d /Kids [%s] /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F 3 0 R >> >> >>'
             % (len(self.pages), kids, self.page_width, self.page_height)).encode(),
            ('<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>' % self.font_name).encode(),
        ]
        for i, page in enumerate(self.pages):
            content = b'\n'.join(page)
            objects.append(b'<< /Type /Page /Parent 2 0 R /Contents %d 0 R >>' % (5 + 2 * i))
            objects.append(b'<< /Length %d >>\nstream\n%s\nendstream' % (len(content), content))

        data = bytearray(b'%PDF-1.4\n')
        offsets = []
        for i, item in enumerate(objects, 1):
            offsets.append(len(data))
            data += b'%d 0 obj\n%s\nendobj\n' % (i, item)
        table = b''.join(b'%010d 00000 n \n' % offset for offset in offsets)
        data += b'xref\n0 %d\n0000000000 65535 f \n%strailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (
            len(objects) + 1, table, len(objects) + 1, len(data))
        with open(self.path, 'wb') as f:
            f.write(data)


def pdf_class():
    """Return the best way to write a PDF file on this system."""
    for device in (PangoPdf, CoreTextPdf):
        try:
            device.load_libraries()
            return device
        except OSError:
            pass
    return CourierPdf


def loses_characters(text):
    """Return whether some characters would be printed as question marks."""
    if os.name == 'nt' or pdf_class() is not CourierPdf:
        return False
    try:
        text.encode('cp1252')
    except UnicodeEncodeError:
        return True
    return False


def print_to_file(path, *details):
    """Like write_pdf, but leave the file as it is if there are no pages, or if something goes wrong."""
    handle, temporary = tempfile.mkstemp(suffix='.pdf')
    os.close(handle)
    try:
        drawn = write_pdf(temporary, *details)
        if drawn:
            with open(temporary, 'rb') as f:
                safefile.write(path, f.read(), tempfile.gettempdir())
    finally:
        safefile.remove(temporary)
    return drawn


def write_pdf(path, text, name, setup, font, first=1, last=None):
    """Write the pages to a PDF file. Return how many there were."""
    device = pdf_class()(path, setup.page_size(), font)
    try:
        drawn = draw_pages(text, name, setup, device, first, last)
    finally:
        try:
            device.close()
        except OSError as error:
            raise PrintError('Unable to write the pages to a file.\n\n%s' % error)
    return drawn


# Linux and Mac both print with CUPS, which takes PDF files

def run_cups(*command):
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                                env=dict(os.environ, LC_ALL='C'))
    except (OSError, subprocess.TimeoutExpired):
        raise PrintError('The printing system is not available.')
    if result.returncode:
        raise PrintError(result.stderr.decode('utf-8', 'replace').strip() or 'The printing system reported an error.')
    return result.stdout.decode('utf-8', 'replace')


def cups_printers():
    """Return the names of the printers, and the default one or None."""
    try:
        names = run_cups('lpstat', '-e').split()
    except PrintError:
        return [], None
    try:
        default = run_cups('lpstat', '-d').partition(':')[2].strip()
    except PrintError:
        default = None
    return names, default if default in names else None


def print_with_cups(printer, copies, text, name, setup, font, first, last):
    handle, path = tempfile.mkstemp(suffix='.pdf')
    os.close(handle)
    try:
        drawn = write_pdf(path, text, name, setup, font, first, last)
        if drawn:
            run_cups('lp', '-d', printer, '-n', str(copies), '-t', name, '-o', 'media=' + setup.paper, '--', path)
    finally:
        os.remove(path)
    return drawn


# Windows draws straight on the printer

class WindowsPrinter:
    """Draws on a Windows printer."""

    def __init__(self, printer, name, setup, font):
        self.gdi = gdi = ctypes.WinDLL('gdi32')
        handle, integer, text = ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p
        for function, result, arguments in (
                ('CreateDCW', handle, (text, text, text, handle)),
                ('DeleteDC', integer, (handle,)),
                ('GetDeviceCaps', integer, (handle, integer)),
                ('CreateFontW', handle, (integer,) * 5 + (ctypes.c_uint32,) * 8 + (text,)),
                ('SelectObject', handle, (handle, handle)),
                ('DeleteObject', integer, (handle,)),
                ('GetTextExtentPoint32W', integer, (handle, text, integer, handle)),
                ('TextOutW', integer, (handle, integer, integer, text, integer)),
                ('SetBkMode', integer, (handle, integer)),
                ('StartDocW', integer, (handle, handle)),
                ('StartPage', integer, (handle,)),
                ('EndPage', integer, (handle,)),
                ('EndDoc', integer, (handle,)),
                ('AbortDoc', integer, (handle,))):
            getattr(gdi, function).restype = result
            getattr(gdi, function).argtypes = arguments

        self.context = gdi.CreateDCW('WINSPOOL', printer, None, windows_paper_settings(printer, setup))
        if not self.context:
            raise PrintError('Unable to use the printer "%s".' % printer)

        # dots per inch, and the edge of the paper that the printer cannot reach
        self.scale_x = gdi.GetDeviceCaps(self.context, 88) / INCH
        self.scale_y = gdi.GetDeviceCaps(self.context, 90) / INCH
        self.offset_x = gdi.GetDeviceCaps(self.context, 112)
        self.offset_y = gdi.GetDeviceCaps(self.context, 113)

        self.font = gdi.CreateFontW(-round(font.size * self.scale_y), 0, 0, 0, 700 if font.bold else 400,
                                    font.italic, 0, 0, 1, 0, 0, 0, 0, font.family)
        self.name = name
        self.started = False
        self.prepare()
        self.line_height = self.size_of('Ag')[1]

    def prepare(self):
        # some printers forget these at the start of each page
        self.gdi.SelectObject(self.context, self.font)
        self.gdi.SetBkMode(self.context, 1)

    def size_of(self, text):
        size = (ctypes.c_long * 2)()
        self.gdi.GetTextExtentPoint32W(self.context, text, len(text.encode('utf-16-le')) // 2, size)
        return size[0] / self.scale_x, size[1] / self.scale_y

    def measure(self, text):
        return self.size_of(text)[0]

    def check(self, result):
        if result <= 0:
            raise PrintError('The printer reported an error.')

    def start_page(self):
        if not self.started:
            class DocInfo(ctypes.Structure):
                _fields_ = [('size', ctypes.c_int), ('name', ctypes.c_wchar_p), ('output', ctypes.c_wchar_p),
                            ('data_type', ctypes.c_wchar_p), ('type', ctypes.c_uint32)]

            info = DocInfo(name=self.name)
            info.size = ctypes.sizeof(info)
            self.check(self.gdi.StartDocW(self.context, ctypes.byref(info)))
            self.started = True
        self.check(self.gdi.StartPage(self.context))
        self.prepare()

    def draw(self, text, x, y):
        if text:
            self.gdi.TextOutW(self.context, round(x * self.scale_x) - self.offset_x,
                              round(y * self.scale_y) - self.offset_y, text, len(text.encode('utf-16-le')) // 2)

    def end_page(self):
        self.check(self.gdi.EndPage(self.context))

    def close(self, failed=False):
        if self.started:
            (self.gdi.AbortDoc if failed else self.gdi.EndDoc)(self.context)
        self.gdi.DeleteDC(self.context)
        self.gdi.DeleteObject(self.font)


def windows_spooler():
    spooler = ctypes.WinDLL('winspool.drv')
    handle, text, number = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32
    spooler.OpenPrinterW.argtypes = (text, ctypes.POINTER(handle), handle)
    spooler.ClosePrinter.argtypes = (handle,)
    spooler.DocumentPropertiesW.argtypes = (handle, handle, text, handle, handle, number)
    spooler.DocumentPropertiesW.restype = ctypes.c_long
    spooler.GetDefaultPrinterW.argtypes = (text, ctypes.POINTER(number))
    spooler.EnumPrintersW.argtypes = (number, text, number, handle, number,
                                      ctypes.POINTER(number), ctypes.POINTER(number))
    return spooler


def windows_paper_settings(printer, setup):
    """Return the printer's usual settings with the chosen paper, or None if it does not say."""
    spooler = windows_spooler()
    handle = ctypes.c_void_p()
    if not spooler.OpenPrinterW(printer, ctypes.byref(handle), None):
        return None
    try:
        size = spooler.DocumentPropertiesW(None, handle, printer, None, None, 0)
        if size <= 0:
            return None
        settings = ctypes.create_string_buffer(size)
        if spooler.DocumentPropertiesW(None, handle, printer, settings, None, 2) != 1:
            return None

        # In a DEVMODEW, dmFields is at 72, followed by dmOrientation and dmPaperSize
        fields = ctypes.c_uint32.from_buffer(settings, 72)
        fields.value |= 1 | 2
        ctypes.c_short.from_buffer(settings, 76).value = 2 if setup.landscape else 1
        ctypes.c_short.from_buffer(settings, 78).value = PAPERS[setup.paper][2]
        spooler.DocumentPropertiesW(None, handle, printer, settings, settings, 2 | 8)  # let the driver check it
        return settings
    finally:
        spooler.ClosePrinter(handle)


def windows_printers():
    """Return the names of the printers, and the default one or None."""
    class PrinterInfo(ctypes.Structure):
        _fields_ = [('printer', ctypes.c_wchar_p), ('server', ctypes.c_wchar_p), ('attributes', ctypes.c_uint32)]

    spooler = windows_spooler()
    needed, count = ctypes.c_uint32(), ctypes.c_uint32()
    local_and_network, level = 2 | 4, 4
    spooler.EnumPrintersW(local_and_network, None, level, None, 0, ctypes.byref(needed), ctypes.byref(count))
    buffer = ctypes.create_string_buffer(max(needed.value, 1))
    if not spooler.EnumPrintersW(local_and_network, None, level, buffer, needed.value,
                                 ctypes.byref(needed), ctypes.byref(count)):
        return [], None
    names = [info.printer for info in (PrinterInfo * count.value).from_buffer(buffer)]

    length = ctypes.c_uint32(1024)
    default = ctypes.create_unicode_buffer(length.value)
    found = spooler.GetDefaultPrinterW(default, ctypes.byref(length))
    return names, default.value if found and default.value in names else None


def print_on_windows(printer, copies, text, name, setup, font, first, last):
    drawn = 0
    for _ in range(copies):
        device = WindowsPrinter(printer, name, setup, font)
        failed = True
        try:
            drawn = draw_pages(text, name, setup, device, first, last)
            failed = False
        finally:
            device.close(failed)
    return drawn


if os.name == 'nt':
    printers, print_text = windows_printers, print_on_windows
else:
    printers, print_text = cups_printers, print_with_cups
