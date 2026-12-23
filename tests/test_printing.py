"""Checks page layout, the PDF files, and the Page Setup and Print windows. Never uses a real printer."""
import os
import re
import sys
import unittest
from datetime import datetime
from unittest import mock

from support import EditorTest, app

printing = app.printing


class FakeDevice:
    """Every character is 6 points wide, every row 12 points high."""
    line_height = 12.0

    def __init__(self):
        self.pages = []

    def measure(self, text):
        return 6.0 * len(text)

    def start_page(self):
        self.pages.append([])

    def draw(self, text, x, y):
        if text:
            self.pages[-1].append((text, round(x, 2), round(y, 2)))

    def end_page(self):
        pass


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.setup = printing.PageSetup('en_US.UTF-8')
        self.device = FakeDevice()

    def test_paper_depends_on_the_country(self):
        self.assertEqual(self.setup.paper, 'Letter')
        self.assertEqual(printing.PageSetup('de_DE.UTF-8').paper, 'A4')

    def test_header_and_footer_codes(self):
        now = datetime(2026, 12, 21, 18, 5)
        for template, expected in {
            '&f': ('', 'a.txt', ''),
            'Page &p': ('', 'Page 7', ''),
            '&l&f&cMiddle&rPage &p': ('a.txt', 'Middle', 'Page 7'),
            '&R&d &T': ('', '', '12/21/2026 06:05 PM'),
            'Title &lleft': ('', 'Title left', ''),  # Notepad centers this, whatever the codes say
            'Salt && pepper &': ('', 'Salt & pepper &', ''),
            '': ('', '', ''),
        }.items():
            with self.subTest(template):
                self.assertEqual(printing.expand_codes(template, 'a.txt', 7, now), expected)

    def test_wraps_between_words(self):
        def wrap(text):
            return printing.wrap_line(text, 60, self.device.measure)
        self.assertEqual(wrap('one two three four'), ['one two', 'three four'])
        self.assertEqual(wrap('exactly 10'), ['exactly 10'])
        self.assertEqual(wrap('x' * 25), ['x' * 10, 'x' * 10, 'x' * 5])
        self.assertEqual(wrap(''), [''])
        self.assertEqual(''.join(wrap('y' * 5000)), 'y' * 5000)
        self.assertEqual(wrap('one two  ' * 100), ['one two'] * 99 + ['one two  '])

    def test_a_very_long_line_does_not_take_forever(self):
        measured = []

        def measure(text):
            measured.append(len(text))
            return 6.0 * len(text)
        text = '{"key":1}, ' * 10000
        rows = printing.wrap_line(text, 600, measure)
        self.assertEqual(' '.join(rows).split(), text.split())
        self.assertLess(sum(measured), 50 * len(text))  # and not some of it for each row

    def test_pages(self):
        # 9 inches is 54 rows, of which the header and the footer use 4
        text = '\n'.join(str(i) for i in range(1, 121)) + '\n'
        self.assertEqual(printing.draw_pages(text, 'a.txt', self.setup, self.device), 3)
        first, second, third = self.device.pages
        self.assertEqual(first[0], ('a.txt', 291, 72))
        self.assertEqual(first[1], ('1', 54, 96))
        self.assertEqual(first[50][0], '50')
        self.assertEqual(first[-1], ('Page 1', 288, 708))
        self.assertEqual(second[1][0], '51')
        self.assertEqual([row[0] for row in third], ['a.txt'] + [str(i) for i in range(101, 121)] + ['Page 3'])
        for page in self.device.pages:
            self.assertLess(page[-2][2] + 12, page[-1][2])  # the text stays clear of the footer

    def test_no_header_or_footer(self):
        self.setup.header = self.setup.footer = ''
        printing.draw_pages('x\n' * 54, 'a.txt', self.setup, self.device)
        self.assertEqual(len(self.device.pages), 1)
        self.assertEqual(self.device.pages[0][0], ('x', 54, 72))

    def test_page_range(self):
        text = 'x\n' * 200
        self.assertEqual(printing.draw_pages(text, 'a', self.setup, self.device, 2, 3), 2)
        self.assertEqual([page[-1][0] for page in self.device.pages], ['Page 2', 'Page 3'])
        self.assertEqual(printing.draw_pages(text, 'a', self.setup, self.device, 9, 9), 0)

    def test_landscape_turns_the_paper(self):
        self.setup.landscape = True
        self.assertEqual(self.setup.page_size(), (792, 612))


class PdfTest(EditorTest):
    def test_writes_a_pdf_in_the_chosen_font(self):
        path = self.path('a.pdf')
        text = 'caf\u00e9 \u4e2d\u6587 \U0001f600 \0 \x0c (\\)\n' * 60
        font = printing.Font('Courier New', 10, bold=True, italic=True)
        self.assertEqual(printing.write_pdf(path, text, 'a', printing.PageSetup('en_US'), font), 2)
        data = self.read(path)
        self.assertTrue(data.startswith(b'%PDF-'))
        self.assertTrue(data.rstrip().endswith(b'%%EOF'))

    def test_writes_a_pdf_without_pango(self):
        path = self.path('a.pdf')
        with mock.patch.object(printing, 'pdf_class', return_value=printing.CourierPdf):
            printing.write_pdf(path, 'a (b) \\ caf\u00e9 \u4e2d\n' * 60, 'a', printing.PageSetup('en_US'),
                               printing.Font('Any', 10))
        data = self.read(path)
        self.assertIn(b'/Count 2', data)
        self.assertIn(b'(a \\(b\\) \\\\ caf\xe9 ?)', data)
        start = int(data.split(b'startxref\n')[1].split()[0])
        self.assertTrue(data[start:].startswith(b'xref'))

    @unittest.skipUnless(sys.platform == 'darwin', 'only a Mac has Core Text')
    def test_core_text(self):
        self.assertIs(printing.pdf_class(), printing.CoreTextPdf)
        path = self.path('a.pdf')
        text = 'caf\u00e9 \u4e2d\u6587\n' * 60
        font = printing.Font('Times New Roman', 10, bold=True)
        printing.write_pdf(path, text, 'a', printing.PageSetup('en_US'), font)
        data = self.read(path)
        self.assertEqual(len(re.findall(rb'/Type\s*/Page\b', data)), 2)
        self.assertRegex(data, rb'TimesNewRoman[A-Za-z]*-Bold')

        device = printing.CoreTextPdf(path, (612, 792), printing.Font('Courier New', 10))
        self.assertAlmostEqual(device.measure('x' * 100), 600, delta=1)
        self.assertAlmostEqual(device.measure('x '), 12, delta=0.1)
        self.assertAlmostEqual(device.line_height, 11.33, delta=0.1)
        self.assertGreater(device.measure('\u4e2d'), 8)  # from another font, because Courier New lacks it
        device.close()

    def test_knows_when_characters_get_lost(self):
        if os.name == 'nt':
            self.skipTest('Windows prints without a PDF file')
        with mock.patch.object(printing, 'pdf_class', return_value=printing.PangoPdf):
            self.assertFalse(printing.loses_characters('\u4e2d'))
        with mock.patch.object(printing, 'pdf_class', return_value=printing.CourierPdf):
            self.assertTrue(printing.loses_characters('\u4e2d'))
            self.assertFalse(printing.loses_characters('caf\u00e9 \u20ac\n\t'))

    def test_a_folder_that_does_not_exist(self):
        with self.assertRaises(printing.PrintError):
            printing.write_pdf(os.path.join(self.folder, 'missing', 'a.pdf'), 'a', 'a', printing.PageSetup(),
                               printing.Font('Courier New', 10))

    def test_cups_gets_the_file_and_the_options(self):
        def run(*command):
            self.assertTrue(self.read(command[-1]).startswith(b'%PDF-'))
            commands.append(command)
        commands = []
        with mock.patch.object(printing, 'run_cups', run):
            printing.print_with_cups('Office', 3, 'text', '-odd name', printing.PageSetup('de_DE'),
                                     printing.Font('Courier New', 10), 1, None)
        self.assertEqual(commands[0][:-1], ('lp', '-d', 'Office', '-n', '3', '-t', '-odd name', '-o', 'media=A4', '--'))
        self.assertFalse(os.path.exists(commands[0][-1]))


class WindowTest(EditorTest):
    def setUp(self):
        super().setUp()
        self.printers = self.patch(printing, 'printers')
        self.printers.return_value = (['Home', 'Office'], 'Office')
        self.print_text = self.patch(printing, 'print_text')
        self.print_text.return_value = 1

    def fill(self, entry, text):
        entry.delete(0, 'end')
        entry.insert(0, text)

    def test_page_setup_is_used_and_remembered(self):
        app.notepad.file_menu.invoke('Page Setup...')
        dialog = app.notepad.dialog
        unit = dialog.unit
        dialog.paper.set('Legal')
        dialog.landscape.set(True)
        self.fill(dialog.margins['left'], '30' if unit != printing.INCH else '1.5')
        self.fill(dialog.notes['header'], '&l&f')
        dialog.main_button.invoke()
        self.assertFalse(dialog.winfo_exists())

        self.press('<Control-p>')
        app.notepad.dialog.main_button.invoke()
        setup = self.print_text.call_args[0][4]
        self.assertEqual((setup.paper, setup.landscape, setup.header, setup.footer),
                         ('Legal', True, '&l&f', 'Page &p'))
        self.assertAlmostEqual(setup.left, (30 if unit != printing.INCH else 1.5) * unit)

    def test_cancelling_page_setup_changes_nothing(self):
        before = app.notepad.page_setup
        app.notepad.show_page_setup()
        app.notepad.dialog.paper.set('A5')
        self.press('<Escape>', app.notepad.dialog.notes['header'])
        self.assertIs(app.notepad.page_setup, before)

    def test_page_setup_refuses_impossible_margins(self):
        app.notepad.show_page_setup()
        dialog = app.notepad.dialog
        for margin in ('', 'abc', '-1', '9999', 'nan'):
            with self.subTest(margin):
                self.info.reset_mock()
                self.fill(dialog.margins['top'], margin)
                dialog.main_button.invoke()
                self.info.assert_called_once()
                self.assertTrue(dialog.winfo_exists())

    def test_print(self):
        self.open(self.path('a.txt', b'hello\n'))
        self.press('<Control-p>')
        dialog = app.notepad.dialog
        self.fill(dialog.copies, '2')
        self.fill(dialog.pages, '2-3')
        dialog.some_pages.set(True)
        self.press('<Return>', dialog.pages)
        printer, copies, text, name, _, font, first, last = self.print_text.call_args[0]
        self.assertEqual((printer, copies, text, name, first, last), ('Office', 2, 'hello\n', 'a.txt', 2, 3))
        self.assertEqual(font.size, 10)
        self.assertFalse(dialog.winfo_exists())

    def test_print_warns_about_lost_characters(self):
        self.patch(printing, 'loses_characters').return_value = True
        app.notepad.show_print()
        window = app.notepad.dialog
        window.main_button.invoke()
        self.ask_ok.assert_called_once()
        self.print_text.assert_not_called()
        self.assertTrue(window.winfo_exists())

        self.ask_ok.return_value = True
        window.main_button.invoke()
        self.print_text.assert_called_once()

    def test_print_refuses_bad_input(self):
        app.notepad.show_print()
        dialog = app.notepad.dialog
        dialog.some_pages.set(True)
        for pages in ('', 'x', '0', '3-2', '1-2-3', '-4'):
            self.info.reset_mock()
            self.fill(dialog.pages, pages)
            dialog.main_button.invoke()
            self.info.assert_called_once()
        dialog.some_pages.set(False)
        for copies in ('', '0', '100', 'x'):
            self.info.reset_mock()
            self.fill(dialog.copies, copies)
            dialog.main_button.invoke()
            self.info.assert_called_once()
        self.print_text.assert_not_called()

    def test_print_reports_problems(self):
        app.notepad.show_print()
        self.print_text.side_effect = printing.PrintError('out of paper')
        app.notepad.dialog.main_button.invoke()
        self.assertIn('out of paper', self.error.call_args[0][1])
        self.print_text.side_effect = None
        self.print_text.return_value = 0
        app.notepad.dialog.main_button.invoke()
        self.assertIn('does not have page 1', self.info.call_args[0][1])
        self.assertTrue(app.notepad.dialog.winfo_exists())

    def test_no_printer(self):
        self.printers.return_value = ([], None)
        app.notepad.show_print()
        app.notepad.dialog.to_file.set(False)
        app.notepad.dialog.main_button.invoke()
        self.info.assert_called_once()

    def test_print_to_file(self):
        self.write('hello')
        app.notepad.show_print()
        app.notepad.dialog.to_file.set(True)
        self.save_dialog.return_value = path = self.path('out.pdf')
        app.notepad.dialog.main_button.invoke()
        self.assertTrue(self.read(path).startswith(b'%PDF-'))
        self.assertEqual(self.save_dialog.call_args[1]['initialfile'], 'Untitled.pdf')

    def test_print_to_file_without_the_page_keeps_the_file(self):
        self.write('hello')
        app.notepad.show_print()
        dialog = app.notepad.dialog
        dialog.to_file.set(True)
        dialog.some_pages.set(True)
        dialog.pages.insert(0, '9')
        self.save_dialog.return_value = path = self.path('out.pdf', b'precious')
        dialog.main_button.invoke()
        self.assertEqual(self.read(path), b'precious')
        self.assertIn('page 9', self.info.call_args[0][1])


class ClassicTest(EditorTest):
    """The parts of Notepad that depend on each other."""

    def state(self, menu, label):
        return menu.entrycget(label, 'state')

    def test_word_wrap_turns_off_go_to_and_the_status_bar(self):
        notepad = app.notepad
        self.assertFalse(notepad.word_wrap.get())
        self.assertFalse(notepad.status_bar.winfo_ismapped())
        notepad.thisViewMenu.invoke('Status Bar')
        self.window.update()
        self.assertTrue(notepad.status_bar.winfo_ismapped())

        notepad.format_menu.invoke('Word Wrap')
        self.window.update()
        self.assertEqual(self.state(notepad.edit_menu, 'Go To...'), 'disabled')
        self.assertEqual(self.state(notepad.thisViewMenu, 'Status Bar'), 'disabled')
        self.assertFalse(notepad.status_bar.winfo_ismapped())
        self.press('<Control-g>')
        self.assertIsNone(notepad.dialog)

        notepad.format_menu.invoke('Word Wrap')
        self.window.update()
        self.assertEqual(self.state(notepad.edit_menu, 'Go To...'), 'normal')
        self.assertTrue(notepad.status_bar.winfo_ismapped())

    def test_edit_menu_grays_out_what_cannot_be_used(self):
        menu = app.notepad.edit_menu
        self.window.clipboard_clear()
        app.notepad.update_edit_menu()
        for label in ('Undo', 'Cut', 'Copy', 'Paste', 'Delete', 'Search with Bing...', 'Find...', 'Find Next'):
            self.assertEqual(self.state(menu, label), 'disabled', label)
        for label in ('Replace...', 'Select All', 'Time/Date'):
            self.assertEqual(self.state(menu, label), 'normal', label)

        self.press('<a>')
        self.press('<Control-a>')
        self.window.clipboard_append('x')
        app.notepad.update_edit_menu()
        for label in ('Undo', 'Cut', 'Copy', 'Paste', 'Delete', 'Search with Bing...', 'Find...', 'Find Next'):
            self.assertEqual(self.state(menu, label), 'normal', label)

    def test_save_question_names_the_file(self):
        self.text.insert('1.0', 'x')
        app.confirm_close()
        self.assertIn('The text in the Untitled file has changed.', self.ask.call_args[0][1])


if __name__ == '__main__':
    unittest.main()
