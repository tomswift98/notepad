"""Checks encodings, the Save As window, starting with a file name, and remembering settings."""
import json
import os
import sys
import tkinter.filedialog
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
    """The list of encodings in the Save As window."""

    def test_file_types_name_the_encodings_outside_linux(self):
        def choose(**options):
            self.assertEqual(options['typevariable'].get(), 'Text Documents, ' + textfile.DEFAULT)
            names = [name for name, _ in options['filetypes']]
            self.assertEqual(names[:4], ['Text Documents, ' + name for name in textfile.CHOICES])
            options['typevariable'].set(names[1])
            return 'a.txt'

        self.save_dialog.side_effect = choose
        with mock.patch.object(app.notepad, 'tk') as tk:
            tk.call.return_value = 'win32'
            variable = mock.patch.object(app, 'StringVar', lambda master, value: tkinter.StringVar(self.window, value))
            with variable:
                self.assertEqual(app.ask_save_name(), ('a.txt', 'Unicode'))

    def test_the_real_window_on_linux(self):
        if self.window.tk.call('tk', 'windowingsystem') != 'x11':
            self.skipTest('the Save As window belongs to the system here')
        app.asksaveasfilename = tkinter.filedialog.asksaveasfilename  # undone when the patch stops
        rows = app.EncodingList.ROWS
        call = self.window.tk.call
        path = self.path('real.txt')
        seen = []

        def use():
            if not int(call('winfo', 'exists', rows + '.encoding')):
                self.window.after(50, use)
                return
            seen.append(call(rows + '.encoding', 'get'))
            call(rows + '.encoding', 'set', 'Unicode')
            call(rows + '.ent', 'delete', 0, 'end')
            call(rows + '.ent', 'insert', 0, path)
            call(rows + '.ok', 'invoke')

        self.write('hi')
        self.window.after(50, use)
        self.assertTrue(app.save_file_as())
        self.assertEqual(seen, ['UTF-8'])
        self.assertEqual(self.read(path), b'\xff\xfeh\0i\0')
        self.assertEqual(int(call('winfo', 'exists', rows + '.encoding')), 0)

        # and once more, cancelled at once
        self.window.after(50, lambda: call(rows + '.cancel', 'invoke'))
        self.assertFalse(app.save_file_as())
        self.assertEqual(app.ENCODING, 'Unicode')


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


class SettingsTest(EditorTest):
    def restart(self):
        """Close the editor the way a user does, and start a new one."""
        with self.assertRaises(SystemExit):
            app.notepad.quit_application()
        self.window = tkinter.Tk()
        self.window.report_callback_exception = lambda *error: self.callback_errors.append(error[1])
        app.notepad = app.Interface(self.window)
        self.text = app.notepad.text_area
        self.window.update()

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
        self.window.geometry('640x480+50+60')
        self.window.update()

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
        self.window.geometry('640x480+50+60')
        self.window.update()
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
