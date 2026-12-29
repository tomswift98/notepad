"""Checks encodings, the Save As window, starting with a file name, and remembering settings."""
import json
import os
import signal
import sys
import tkinter
import unittest
from unittest import mock

from support import CANCEL, NO, YES, EditorTest, app

textfile = app.textfile


class EncodingTest(EditorTest):
    def test_recognizes_encodings(self):
        for data, text, encoding in (
                (b'plain', 'plain', textfile.DEFAULT),
                ('caf\u00e9'.encode('utf-8'), 'caf\u00e9', 'UTF-8'),
                (b'\xef\xbb\xbfcaf\xc3\xa9', 'caf\u00e9', textfile.UTF_8_MARKED),
                (b'caf\xe9', 'caf\u00e9', 'ANSI'),
                ('\ufeffcaf\u00e9'.encode('utf-16-le'), 'caf\u00e9', 'Unicode'),
                ('\ufeffcaf\u00e9'.encode('utf-16-be'), 'caf\u00e9', 'Unicode big endian')):
            with self.subTest(encoding):
                app.notepad.mark_saved()
                self.open(self.path('a.txt', data))
                self.assertEqual(self.contents(), text)
                self.assertEqual(app.ENCODING, encoding)
        app.notepad.mark_saved()
        app.new_file()
        self.assertEqual(app.ENCODING, textfile.DEFAULT)

    def test_detects_the_encoding_from_the_start_of_a_file(self):
        for data, encoding in ((b'plain', textfile.DEFAULT), (b'caf\xe9', 'ANSI'), (b'caf\xc3\xa9', 'UTF-8'),
                               (b'x' * 99999 + b'\xc3\xa9', textfile.DEFAULT), (b'\xff\xfea\0', 'Unicode'),
                               (b'\xef\xbb\xbfa', textfile.UTF_8_MARKED)):
            with self.subTest(data[-5:]):
                self.assertEqual(textfile.detect(self.path('a.txt', data)), encoding)
        self.assertEqual(textfile.detect(self.path('gone.txt')), textfile.DEFAULT)

    def test_reads_a_file_in_a_chosen_encoding(self):
        self.assertEqual(textfile.decode(b'caf\xc3\xa9', 'ANSI'), ('caf\u00c3\u00a9', 'ANSI'))
        self.assertEqual(textfile.decode(b'\xef\xbb\xbfa', 'UTF-8'), ('a', textfile.UTF_8_MARKED))
        self.assertEqual(textfile.decode(b'\xff\xfea\0', 'Unicode'), ('a', 'Unicode'))
        self.assertTrue(app.open_path(self.path('a.txt', b'keep')))
        self.assertFalse(app.open_path(self.path('b.txt', b'caf\xe9'), 'UTF-8'))
        self.assertEqual(self.contents(), 'keep')

    def save_as(self, encoding, name='out.txt'):
        path = self.path(name)
        with mock.patch.object(app, 'ask_save_name', return_value=(path, encoding)):
            self.assertTrue(app.save_file_as())
        return self.read(path)

    def test_save_as_every_encoding(self):
        app.LINE_ENDING = '\n'
        self.write('caf\u00e9\n')
        for encoding, data in (('ANSI', b'caf\xe9\n'), ('UTF-8', b'caf\xc3\xa9\n'),
                               ('Unicode', b'\xff\xfec\0a\0f\0\xe9\0\n\0'),
                               ('Unicode big endian', b'\xfe\xff\0c\0a\0f\0\xe9\0\n')):
            with self.subTest(encoding):
                self.assertEqual(self.save_as(encoding), data)
                self.assertEqual(app.ENCODING, encoding)
                app.save_file()
                self.assertEqual(self.read(app.FILE), data)

    def test_cancelled_save_as_keeps_the_encoding(self):
        self.open(self.path('a.txt', b'caf\xe9'))
        app.save_file_as()
        self.assertEqual(app.ENCODING, 'ANSI')


class SaveWindowTest(EditorTest):
    """The list of encodings in the Save As window. The one of Linux is in test_file_window.py."""

    def test_file_types_name_the_encodings_outside_linux(self):
        for system, kind, pattern, last in (('win32', 'Text Documents', '*.txt', ('All Files', '*')),
                                            ('aqua', 'All Files', '*', ('Text Documents', '*.txt'))):
            def choose(**options):
                self.assertEqual(options['typevariable'].get(), '%s, %s' % (kind, textfile.DEFAULT))
                self.assertEqual(options['filetypes'], [('%s, %s' % (kind, name), pattern)
                                                        for name in textfile.CHOICES] + [last])
                options['typevariable'].set(options['filetypes'][1][0])
                return 'a.txt'

            self.save_dialog.side_effect = choose
            with self.subTest(system), mock.patch.object(app.notepad, 'tk') as tk, \
                    mock.patch.object(app.notepad, 'is_mac', system == 'aqua'), \
                    mock.patch.object(app, 'StringVar', lambda _, value: tkinter.StringVar(self.window, value)):
                tk.call.return_value = system
                self.assertEqual(app.ask_save_name(), ('a.txt', 'Unicode'))


class CommandLineTest(EditorTest):
    def start(self, *words):
        return app.open_from_command_line(words)

    def test_opens_a_file(self):
        path = self.path('two words.txt', b'hello')
        self.assertTrue(self.start(path))
        self.assertEqual((self.contents(), app.FILE), ('hello', path))
        self.assertEqual(self.window.title(), 'two words.txt - Notepad')

    def test_takes_all_words_as_one_name_and_fills_in_txt(self):
        self.path('two words.txt', b'hello')
        self.assertTrue(self.start(os.path.join(self.folder, 'two'), 'words'))
        self.assertEqual(self.contents(), 'hello')

    def test_prefers_a_file_without_an_extension_that_exists(self):
        self.path('README', b'plain')
        self.path('README.txt', b'text')
        self.start(self.path('README'))
        self.assertEqual(self.contents(), 'plain')

    def test_offers_to_create_a_missing_file(self):
        path = self.path('new.txt')
        self.ask.return_value = CANCEL
        self.assertFalse(self.start(path))
        self.assertIn(path, self.ask.call_args[0][1])
        self.assertFalse(os.path.exists(path))

        self.ask.return_value = NO
        self.assertTrue(self.start(path))
        self.assertEqual(app.FILE, '')

        self.ask.return_value = YES
        self.assertTrue(self.start(path))
        self.assertEqual((self.read(path), app.FILE), (b'', path))

    def test_a_folder_or_a_missing_folder(self):
        self.assertTrue(self.start(self.folder))
        self.ask.return_value = YES
        self.assertTrue(self.start(os.path.join(self.folder, 'missing', 'a.txt')))
        self.assertEqual(self.error.call_count, 2)
        self.assertEqual(app.FILE, '')

    def test_files_opened_from_the_mac_finder(self):
        path = self.path('a.txt', b'hello')
        self.write('unsaved')
        app.open_documents(path)
        self.assertEqual(self.contents(), 'unsaved')
        self.ask.return_value = NO
        app.open_documents(path, 'another')
        self.assertEqual(self.contents(), 'hello')

    def test_main_opens_the_file(self):
        self.window.destroy()
        path = self.path('a.txt', b'hello')
        with mock.patch.object(sys, 'argv', ['notepad.py', path]), \
                mock.patch.object(app.Interface, 'run', lambda self: None):
            app.main()
        self.window = app.notepad.master
        self.assertEqual(app.notepad.get_text(), 'hello')


class LinkTest(EditorTest):
    @unittest.skipIf(os.name == 'nt', 'needs links')
    def test_creates_the_file_that_a_link_leads_to(self):
        link, target = self.path('link.txt'), self.path('target.txt')
        os.symlink('target.txt', link)
        self.ask.return_value = YES
        self.assertTrue(app.open_from_command_line([link]))
        self.error.assert_not_called()
        self.assertTrue(os.path.islink(link))
        self.assertEqual((self.read(target), app.FILE), (b'', link))


class PrintFromCommandLineTest(EditorTest):
    def setUp(self):
        super().setUp()
        self.window.destroy()  # main makes its own
        self.printers = self.patch(app.printing, 'printers')
        self.printers.return_value = (['Home', 'Office'], 'Office')
        self.print_text = self.patch(app.printing, 'print_text')

    def main(self, *words):
        """Run the whole program. Return its exit code, or None if it stayed open."""
        self.shown = []
        with mock.patch.object(sys, 'argv', ['notepad.py'] + list(words)), \
                mock.patch.object(app.Interface, 'run', lambda notepad: self.shown.append(notepad)):
            try:
                app.main()
            except SystemExit as stop:
                return stop.code
        self.window = app.notepad.master
        return None

    def test_prints_on_the_default_printer_without_opening(self):
        path = self.path('two words.txt', b'.LOG\r\nhello\r\n')
        for words in (['/p', path], ['/P'] + path.split(' ')):
            self.assertEqual(self.main(*words), 0)
            printer, copies, text, name, setup, font, first, last = self.print_text.call_args[0]
            self.assertEqual((printer, copies, name, first, last), ('Office', 1, 'two words.txt', 1, None))
            self.assertEqual(text, '.LOG\nhello\n')
        self.assertEqual(self.print_text.call_count, 2)
        self.assertEqual(self.shown, [])
        self.assertEqual(self.read(path), b'.LOG\r\nhello\r\n')

    def test_uses_the_saved_font_and_page_setup(self):
        os.makedirs(os.path.dirname(app.settings.PATH))
        with open(app.settings.PATH, 'w') as f:
            json.dump({'font_family': 'Any Font', 'font_size': 17, 'paper': 'A5'}, f)
        self.main('/p', self.path('a.txt', b'hello'))
        setup, font = self.print_text.call_args[0][4:6]
        self.assertEqual((setup.paper, font.size), ('A5', 17))

    def test_problems_are_shown(self):
        path = self.path('a.txt', b'hello')
        self.assertEqual(self.main('/p', self.path('missing.txt')), 1)
        self.error.assert_called_once()

        self.printers.return_value = (['Home'], None)
        self.assertEqual(self.main('/p', path), 1)
        self.info.assert_called_once()
        self.print_text.assert_not_called()

        self.printers.return_value = (['Home'], 'Home')
        self.print_text.side_effect = app.printing.PrintError('out of paper')
        self.assertEqual(self.main('/p', path), 1)
        self.assertIn('out of paper', self.error.call_args[0][1])

    def test_other_names_still_open(self):
        path = self.path('p', b'hello')
        self.assertIsNone(self.main(path))
        self.assertEqual(app.notepad.get_text(), 'hello')
        self.print_text.assert_not_called()


class DropTest(EditorTest):
    def drop(self, *paths):
        """Do what tkdnd does when files are dropped. Return the answer to the other program."""
        if not app.notepad.can_drop:
            self.skipTest('tkdnd is not installed')
        script = self.window.tk.call('bind', self.window, '<<Drop:DND_Files>>')
        command = str(script).split()[0]
        answer = self.window.tk.call(command, self.window.tk.call('list', *paths))
        self.changed_during_drop = app.FILE
        self.window.after(20, lambda: self.window.setvar('waited', 1))
        self.window.wait_variable('waited')
        return answer

    def test_opens_the_first_file(self):
        path = self.path('two {words} $x.txt', b'hello')
        self.assertEqual(self.drop(path, self.path('b.txt', b'other')), 'copy')
        self.assertEqual(self.changed_during_drop, '')  # the other program must not have to wait
        self.assertEqual((self.contents(), app.FILE), ('hello', path))

    def test_repairs_accents_garbled_by_old_versions_of_tkdnd(self):
        path = self.path('caf\u00e9.txt', b'hello')
        self.drop(path.encode('utf-8').decode('latin-1'))
        self.assertEqual(app.FILE, path)

    def test_asks_to_save_first(self):
        self.text.insert('1.0', 'unsaved')
        path = self.path('a.txt', b'hello')
        self.drop(path)
        self.assertEqual(self.contents(), 'unsaved')
        self.ask.return_value = NO
        self.drop(path)
        self.assertEqual(self.contents(), 'hello')

    def test_a_folder_shows_an_error(self):
        self.drop(self.folder)
        self.error.assert_called_once()
        self.assertEqual(app.FILE, '')

    def test_refused_while_another_window_waits_for_an_answer(self):
        box = tkinter.Toplevel(self.window)
        box.wait_visibility()
        box.grab_set()
        self.assertEqual(self.drop(self.path('a.txt', b'hello')), 'refuse_drop')
        self.assertEqual(app.FILE, '')

    def test_works_without_tkdnd(self):
        self.window.destroy()
        self.window = tkinter.Tk()
        with mock.patch.object(app, 'load_tkdnd', return_value=False):
            app.notepad = app.Interface(self.window)
        self.assertFalse(app.notepad.can_drop)
        self.assertTrue(app.open_path(self.path('a.txt', b'hello')))


class SettingsTest(EditorTest):
    def restart(self):
        """Close the editor the way a user does, and start a new one."""
        with self.assertRaises(SystemExit):
            app.notepad.quit_application()
        self.window = tkinter.Tk()
        self.window.report_callback_exception = lambda *error: self.callback_errors.append(error[1])
        app.notepad = app.Interface(self.window)
        self.text = app.notepad.text_area
        self.settle()

    def saved(self, **values):
        os.makedirs(os.path.dirname(app.settings.PATH), exist_ok=True)
        with open(app.settings.PATH, 'w') as f:
            json.dump(values, f)

    def test_everything_comes_back(self):
        notepad = app.notepad
        notepad.thisViewMenu.invoke('Status Bar')
        notepad.format_menu.invoke('Word Wrap')
        notepad.fnt = app.font.Font(family='Any Font', size=17, weight='bold', slant='italic')
        setup = notepad.page_setup
        setup.paper, setup.landscape, setup.header, setup.footer, setup.left = 'A5', True, '&l&f', '', 100
        self.settle()
        self.window.geometry('640x480+50+60')
        self.settle()

        self.restart()
        notepad = app.notepad
        self.assertTrue(notepad.word_wrap.get())
        self.assertEqual(self.text.cget('wrap'), 'word')
        self.assertFalse(notepad.status_bar.winfo_ismapped())
        self.assertEqual([notepad.fnt.cget(name) for name in ('family', 'size', 'weight', 'slant')],
                         ['Any Font', 17, 'bold', 'italic'])
        self.assertEqual(str(self.text.cget('font')), str(notepad.fnt))
        setup = notepad.page_setup
        self.assertEqual((setup.paper, setup.landscape, setup.header, setup.footer, setup.left),
                         ('A5', True, '&l&f', '', 100))
        self.assertEqual((self.window.winfo_width(), self.window.winfo_height()), (640, 480))

        notepad.format_menu.invoke('Word Wrap')
        self.window.update()
        self.assertTrue(notepad.status_bar.winfo_ismapped())

    def test_the_window_does_not_creep(self):
        self.settle()
        self.window.geometry('640x480+50+60')
        self.settle()
        before = self.window.geometry()
        for _ in range(3):
            self.restart()
            self.assertEqual(self.window.geometry(), before)

    def test_cancelling_the_close_saves_nothing(self):
        self.write('x')
        app.notepad.quit_application()
        self.assertFalse(os.path.exists(app.settings.PATH))

    def test_nonsense_is_ignored(self):
        self.saved(word_wrap='yes', status_bar=3, font_size=-4, font_family=5, paper='Napkin', header=None,
                   margin_left='wide', margin_top=9000, window_width=True, window_height=1e9, extra=[1])
        self.restart_without_saving()
        self.assertFalse(app.notepad.word_wrap.get())
        self.assertEqual(app.notepad.fnt.cget('size'), 10)
        self.assertIn(app.notepad.page_setup.paper, ('Letter', 'A4'))
        self.assertTrue(app.notepad.page_setup.fits())

        for contents in ('', '{', '[]', 'null', '\0', '{"font_size": NaN}'):
            with self.subTest(contents):
                with open(app.settings.PATH, 'w') as f:
                    f.write(contents)
                self.restart_without_saving()
                self.assertEqual(app.notepad.fnt.cget('size'), 10)

    def test_half_a_character_is_ignored(self):
        os.makedirs(os.path.dirname(app.settings.PATH), exist_ok=True)
        with open(app.settings.PATH, 'w') as f:
            f.write(r'{"font_size": 12, "font_family": "\ud800", "header": "\ud800", "last_folder": "/a\udcff"}')
        self.restart_without_saving()
        self.assertEqual(app.notepad.fnt.cget('size'), 12)
        self.assertEqual(app.notepad.page_setup.header, '&f')
        self.assertEqual(app.notepad.last_folder, '/a\udcff')  # a real name on Linux

    @unittest.skipIf(os.name == 'nt', 'needs a pipe with a name')
    def test_a_pipe_in_place_of_the_settings(self):
        os.makedirs(os.path.dirname(app.settings.PATH), exist_ok=True)
        os.mkfifo(app.settings.PATH)
        signal.signal(signal.SIGALRM, lambda *_: self.fail('it waits for the pipe'))
        self.addCleanup(signal.alarm, 0)
        signal.alarm(10)
        self.assertEqual(app.settings.load(), {})
        app.settings.save({'word_wrap': True})
        self.assertEqual(app.settings.load(), {'word_wrap': True})

    def restart_without_saving(self):
        with mock.patch.object(app.settings, 'save'):
            self.restart()

    def test_a_window_off_the_screen_comes_back_onto_it(self):
        for x, y in ((90000, 100), (100, 90000), (-9000, 100), (100, -900)):
            with self.subTest((x, y)):
                self.saved(window_width=500, window_height=300, window_x=x, window_y=y)
                self.restart_without_saving()
                self.assertEqual(self.window.winfo_width(), 500)
                self.assertTrue(-400 < self.window.winfo_rootx() < self.window.winfo_screenwidth())
                self.assertTrue(-50 < self.window.winfo_rooty() < self.window.winfo_screenheight())

    def test_a_folder_that_cannot_be_written(self):
        blocker = self.path('blocker', b'')
        with mock.patch.object(app.settings, 'PATH', os.path.join(blocker, 'settings.json')):
            app.settings.save({})
            self.assertEqual(app.settings.load(), {})


if __name__ == '__main__':
    unittest.main()
