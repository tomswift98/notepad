"""Checks that the editor never throws away text without asking.

Run from the repository root with: python3 -m unittest discover tests
Needs a display, because it drives the real window.
"""
import os
import unittest

from support import CANCEL, NO, YES, EditorTest, app


class DataLossTest(EditorTest):
    # closing the window

    def test_window_x_asks_and_cancel_keeps_the_text(self):
        self.text.insert('1.0', 'unsaved')
        self.ask.return_value = CANCEL
        self.assertFalse(self.click_window_x())
        self.ask.assert_called_once()
        self.assertEqual(self.contents(), 'unsaved')

    def test_window_x_closes_when_user_declines_to_save(self):
        self.text.insert('1.0', 'unsaved')
        self.ask.return_value = NO
        self.assertTrue(self.click_window_x())

    def test_window_x_saves_then_closes(self):
        self.text.insert('1.0', 'unsaved')
        self.ask.return_value = YES
        self.save_dialog.return_value = path = self.path('new.txt')
        self.assertTrue(self.click_window_x())
        self.assertIn(b'unsaved', self.read(path))

    def test_no_question_when_nothing_changed(self):
        self.assertTrue(self.click_window_x())
        self.ask.assert_not_called()

    def test_no_question_after_opening_or_saving(self):
        self.open(self.path('a.txt', b'hello\n'))
        self.assertFalse(app.notepad.has_changed())
        self.text.insert('1.0', 'more ')
        self.assertTrue(app.notepad.has_changed())
        self.assertTrue(app.save_file())
        self.assertFalse(app.notepad.has_changed())

    # answering "save", then cancelling the Save As box ('' or () depending on Tk)

    def test_cancelled_save_as_keeps_the_text(self):
        for action in (self.click_window_x, app.new_file, app.open_file):
            for cancelled in ('', ()):
                with self.subTest(action=action.__name__, cancelled=cancelled):
                    self.text.delete('1.0', 'end')
                    self.text.insert('1.0', 'unsaved')
                    self.ask.return_value = YES
                    self.save_dialog.return_value = cancelled
                    self.assertFalse(action())
                    self.assertEqual(self.contents(), 'unsaved')
        self.open_dialog.assert_not_called()

    def test_failed_save_does_not_close(self):
        self.text.insert('1.0', 'unsaved')
        self.ask.return_value = YES
        self.save_dialog.return_value = os.path.join(self.folder, 'missing', 'a.txt')
        self.assertFalse(self.click_window_x())
        self.error.assert_called_once()
        self.assertTrue(app.notepad.has_changed())

    # opening files

    def test_unreadable_file_is_left_alone(self):
        good = self.path('good.txt', b'good\n')
        bad = self.path('bad.txt', b'\xff\xfea\0b')  # says it is UTF-16, but ends in half a character
        self.open(good)
        self.open(bad)
        self.error.assert_called_once()
        self.assertEqual(self.contents(), 'good\n')
        self.assertEqual(app.FILE, good)
        app.save_file()
        self.assertEqual(self.read(bad), b'\xff\xfea\0b')

    def test_cancelled_dialogs_keep_the_current_file(self):
        path = self.path('a.txt', b'hello\n')
        self.open(path)
        for cancelled in ('', ()):
            self.open(cancelled)
            self.save_dialog.return_value = cancelled
            app.save_file_as()
            self.assertEqual(app.FILE, path)
            self.assertEqual(self.contents(), 'hello\n')

    def test_undo_cannot_remove_the_opened_text(self):
        self.open(self.path('a.txt', b'hello\n'))
        self.text.event_generate('<<Undo>>')
        self.window.update()
        self.assertEqual(self.contents(), 'hello\n')
        self.text.insert('1.0', 'typed ')
        self.text.event_generate('<<Undo>>')
        self.window.update()
        self.assertEqual(self.contents(), 'hello\n')

    # saving files

    def test_open_and_save_gives_back_the_same_bytes(self):
        samples = {
            'linux': b'one\ntwo\n',
            'windows': b'one\r\ntwo\r\n',
            'old mac': b'one\rtwo\r',
            'no final newline': b'one\r\ntwo',
            'blank lines at the end': b'one\n\n\n',
            'empty': b'',
            'only a newline': b'\n',
            'accents and emoji': 'caf\u00e9 \u2603 \U0001f600\n'.encode('utf-8'),
            'byte order mark': b'\xef\xbb\xbfcaf\xc3\xa9\r\n',
            'only a byte order mark': b'\xef\xbb\xbf',
            'ANSI': b'caf\xe9 \x80\r\n',
            'Unicode': '\ufeffcaf\u00e9 \U0001f600\r\n'.encode('utf-16-le'),
            'Unicode big endian': '\ufeffcaf\u00e9 \u4e2d\n'.encode('utf-16-be'),
        }
        path = self.path('same.txt')
        for name, data in samples.items():
            with self.subTest(name):
                app.notepad.mark_saved()
                self.path('same.txt', data)
                self.open(path)
                for _ in range(3):
                    self.assertTrue(app.save_file())
                self.assertEqual(self.read(path), data)

    def test_new_lines_use_the_line_ending_of_the_file(self):
        path = self.path('a.txt', b'one\r\ntwo\r\n')
        self.open(path)
        self.text.insert('end', 'three\n')
        app.save_file()
        self.assertEqual(self.read(path), b'one\r\ntwo\r\nthree\r\n')

    def test_new_document_uses_the_line_ending_of_the_system(self):
        self.open(self.path('a.txt', b'one\rtwo\r'))
        app.new_file()
        self.text.insert('1.0', 'one\ntwo')
        self.save_dialog.return_value = path = self.path('new.txt')
        app.save_file()
        self.assertEqual(self.read(path), ('one' + os.linesep + 'two').encode())

    def test_characters_the_encoding_lacks(self):
        path = self.path('a.txt', b'caf\xe9')
        self.open(path)
        self.text.insert('1.0', '\u4e2d')
        self.assertFalse(app.save_file())
        self.ask_ok.assert_called_once()
        self.assertEqual(self.read(path), b'caf\xe9')
        self.assertTrue(app.notepad.has_changed())

        self.ask_ok.return_value = True
        self.assertTrue(app.save_file())
        self.assertEqual(self.read(path), b'?caf\xe9')


if __name__ == '__main__':
    unittest.main()
