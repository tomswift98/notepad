"""Checks that saving keeps every byte the user did not change, and never leaves a damaged file."""
import errno
import os
import random
import stat
import sys
import time
import unittest
from unittest import mock

from support import EditorTest, app

import safefile
import textfile

LINUX = sys.platform.startswith('linux')


class ExactTest(EditorTest):
    FILES = {
        'Linux': b'a\nb\n',
        'Windows': b'a\r\nb\r\n',
        'old Mac': b'a\rb\r',
        'no newline at the end': b'a\nb',
        'empty': b'',
        'only newlines': b'\n\n\n',
        'mostly Linux': b'a\nb\r\nc\nd\n',
        'mostly Windows': b'a\r\nb\nc\r\n',
        'stray return': b'a\rb\nc\nd\n',
        'zero bytes': b'a\0b\0\nc\n',
        'zero bytes and their sign': 'a\0\u2400\n'.encode(),
        'Western': b'caf\xe9\n',
        'Western with a gap': b'caf\xe9 \x81\x9d\n',
        'emoji': '\U0001f600\n'.encode(),
        'marked': b'\xef\xbb\xbfa\n',
        'Unicode': b'\xff\xfea\0\r\0\n\0',
        'control characters': b'a\t\x0c\x0b\x1b[0m\x7f\n',
        'other separators': 'a\u2028b\u0085c\u2029\n'.encode(),
    }

    def test_an_edit_changes_nothing_else(self):
        for name, data in self.FILES.items():
            with self.subTest(name):
                path = self.path('a.txt', data)
                app.notepad.mark_saved()
                self.open(path)
                app.save_file()
                self.assertEqual(self.read(path), data)
                self.text.insert('1.0', '#')
                app.save_file()
                start = {b'\xef': 3, b'\xff': 2}.get(data[:1], 0)
                added = b'#\0' if start == 2 else b'#'
                self.assertEqual(self.read(path), data[:start] + added + data[start:])
        self.error.assert_not_called()

    def test_refuses_what_is_not_text(self):
        for data in (bytes(range(256)), b'\x7fELF\x02\x01\0\0\xff\xfe', b'\xff\xfea'):
            path = self.path('a', data)
            self.open(path)
            self.assertEqual(self.contents(), '')
            self.assertEqual(self.read(path), data)
        self.assertEqual(self.error.call_count, 3)

    def test_refuses_what_tk_cannot_show(self):
        path = self.path('a.txt', b'hello')
        with mock.patch.object(app.notepad, 'get_text', return_value='hell'):
            self.assertFalse(app.open_path(path))
        self.assertEqual((app.FILE, self.contents()), ('', ''))

    def test_mixed_line_endings_after_edits(self):
        path = self.path('a.txt', b'one\r\ntwo\nthree\r\nfour\n')
        self.open(path)
        self.text.insert('2.end', '\nnew')
        self.text.delete('1.0', '1.end')
        app.save_file()
        self.assertEqual(self.read(path), b'\r\ntwo\nnew\nthree\r\nfour\n')
        self.text.edit_undo()
        self.text.insert('end-1c', 'five\n')
        app.save_file()  # compares with the last version that was saved
        self.assertTrue(self.read(path).endswith(b'three\r\nfour\nfive\n'))

    def test_mixed_file_that_is_not_mixed_any_more(self):
        path = self.path('a.txt', b'one\ntwo\nthree\r\nfour')
        self.open(path)
        self.text.delete('1.0', '3.0')
        for _ in range(2):
            self.assertTrue(app.save_file())
            self.assertEqual(self.read(path), b'three\r\nfour')
        self.text.insert('end-1c', '\nfive')
        app.save_file()
        self.assertEqual(self.read(path), b'three\r\nfour\r\nfive')

    def test_new_document_forgets_the_old_one(self):
        self.open(self.path('a.txt', b'one\r\ntwo\n\0'))
        app.new_file()
        self.assertEqual((app.MIXED_LINES, app.ZERO_SIGN, app.ON_DISK), (None, None, None))

    def test_pasted_line_endings(self):
        path = self.path('a.txt', b'x\n')
        self.open(path)
        self.window.clipboard_clear()
        self.window.clipboard_append('one\rtwo\r\n')
        app.notepad.on_paste(None)
        app.save_file()
        self.assertEqual(self.read(path), b'one\ntwo\nx\n')


class MixedLinesTest(unittest.TestCase):
    def test_random_edits(self):
        chance = random.Random(1)
        for _ in range(300):
            # every line is different, so that it is certain which ones are left
            lines = [('line %d' % i, chance.choice(('\n', '\r\n', '\r'))) for i in range(chance.randrange(2, 40))]
            text = ''.join(map(''.join, lines)) + 'end'
            memory = textfile.MixedLines(text)
            self.assertEqual(memory.restore(textfile.split_line_ending(text)[0]), text)
            kept = [line for line in lines if chance.random() < 0.8]
            for i in range(chance.randrange(4)):
                kept.insert(chance.randrange(len(kept) + 1), ('new %d' % i, None))
            result = memory.restore('\n'.join([line for line, _ in kept] + ['end']))
            pieces = textfile.LINE_ENDINGS.split(result), textfile.LINE_ENDINGS.findall(result)
            self.assertEqual(pieces[0], [line for line, _ in kept] + ['end'])
            for (line, ending), found in zip(kept, pieces[1]):
                self.assertIn(found, (ending,) if ending else ('\n', '\r\n', '\r'), line)

    def test_large_file(self):
        lines = ['value %d' % (i % 1000 if i % 3 else i) for i in range(100000)]
        text = '\n'.join(lines[:50000]) + '\r\n' + '\r\n'.join(lines[50000:])
        memory = textfile.MixedLines(text)
        lines[10] = 'changed'
        del lines[70000:70005]
        lines[-2] = 'changed too'
        start = time.monotonic()
        result = memory.restore('\n'.join(lines))
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(result, '\n'.join(lines[:50000]) + '\r\n' + '\r\n'.join(lines[50000:]))


class OtherProgramTest(EditorTest):
    def test_asks_before_undoing_what_another_program_did(self):
        path = self.path('a.txt', b'one')
        self.open(path)
        self.write('mine')
        self.path('a.txt', b'theirs')
        self.assertFalse(app.save_file())
        self.assertEqual(self.read(path), b'theirs')
        self.assertTrue(app.notepad.has_changed())
        self.ask_ok.assert_called_once()

        self.ask_ok.return_value = True
        self.assertTrue(app.save_file())
        self.assertEqual(self.read(path), b'mine')
        self.write('again')
        self.assertTrue(app.save_file())
        self.assertEqual(self.ask_ok.call_count, 2)

    def test_does_not_ask_without_a_reason(self):
        path = self.path('a.txt', b'one')
        self.open(path)
        self.path('a.txt', b'one')  # written again, but the same
        self.assertTrue(app.save_file())
        os.unlink(path)
        self.write('two')
        self.assertTrue(app.save_file())
        self.assertEqual(self.read(path), b'two')
        self.ask_ok.assert_not_called()


class SafeFileTest(EditorTest):
    def setUp(self):
        super().setUp()
        self.spare = os.path.join(self.folder, 'spare')
        # the folder of the test is a temporary one, where files are never swapped
        self.elsewhere = mock.patch.object(safefile, 'may_be_replaced', return_value=False)

    def leftovers(self):
        return [name for name in os.listdir(self.folder) if name.endswith('.tmp')]

    def test_creates_shortens_and_lengthens(self):
        path = os.path.join(self.folder, 'a.txt')
        for swap in (False, LINUX):
            for data in (b'first', b'x', b'much longer than before', b''):
                with self.subTest(swap=swap, data=data), \
                        mock.patch.object(safefile, 'may_be_replaced', return_value=swap):
                    safefile.write(path, data, self.spare)
                    self.assertEqual(self.read(path), data)
        self.assertEqual(self.leftovers(), [])

    def test_failure_in_the_middle_keeps_the_old_contents(self):
        path = self.path('a.txt', b'precious')
        real = safefile.write_into

        def fail(target, data):
            if data == b'new':
                real(target, b'n')
                raise OSError(errno.ENOSPC, 'No space left on device')
            real(target, data)

        with self.elsewhere, mock.patch.object(safefile, 'write_into', side_effect=fail):
            with self.assertRaises(OSError):
                safefile.write(path, b'new', self.spare)
        self.assertEqual(self.read(path), b'precious')
        self.assertEqual(self.leftovers(), [])

    def test_a_file_that_cannot_be_put_back_leaves_a_copy(self):
        path = self.path('a.txt', b'precious')
        with self.elsewhere, mock.patch.object(safefile, 'write_into', side_effect=OSError(errno.EIO, 'broken')):
            with self.assertRaises(safefile.DamagedError) as caught:
                safefile.write(path, b'new', self.spare)
        copy, = self.leftovers()
        self.assertIn(copy, str(caught.exception))
        self.assertEqual(self.read(os.path.join(self.folder, copy)), b'precious')

    def test_no_room_for_a_copy_changes_nothing(self):
        path = self.path('a.txt', b'precious')
        with self.elsewhere, mock.patch.object(safefile.tempfile, 'mkstemp', side_effect=OSError(errno.ENOSPC, 'full')):
            with self.assertRaises(OSError):
                safefile.write(path, b'new', self.spare)
        self.assertEqual(self.read(path), b'precious')

    @unittest.skipUnless(LINUX, 'files are only swapped on Linux')
    def test_swapping_fails_safely(self):
        path = self.path('a.txt', b'precious')
        with mock.patch.object(safefile, 'may_be_replaced', return_value=True):
            with mock.patch.object(safefile, 'write_all', side_effect=OSError(errno.ENOSPC, 'full')):
                with self.assertRaises(OSError):
                    safefile.write(path, b'new', self.spare)
            self.assertEqual((self.read(path), self.leftovers()), (b'precious', []))
            with mock.patch.object(safefile, 'copy_properties', side_effect=OSError(errno.EPERM, 'no')):
                safefile.write(path, b'new', self.spare)
        self.assertEqual((self.read(path), self.leftovers()), (b'new', []))

    @unittest.skipIf(os.name == 'nt', 'needs the permissions of Linux and Mac')
    def test_keeps_links_and_permissions(self):
        for swap in (False, LINUX):
            with self.subTest(swap=swap), mock.patch.object(safefile, 'may_be_replaced', return_value=swap):
                path = self.path('a.txt', b'old')
                link = os.path.join(self.folder, 'link%d' % swap)
                os.symlink('a.txt', link)
                os.chmod(path, 0o640)
                safefile.write(link, b'new', self.spare)
                self.assertTrue(os.path.islink(link))
                self.assertEqual((self.read(path), stat.S_IMODE(os.stat(path).st_mode)), (b'new', 0o640))
                os.unlink(link)  # only Linux swaps, so elsewhere both rounds use the same name

    @unittest.skipUnless(LINUX, 'files are only swapped on Linux')
    def test_a_second_name_stays(self):
        path = self.path('a.txt', b'old')
        self.assertFalse(safefile.may_be_replaced(path))  # a temporary folder
        with mock.patch.object(safefile.tempfile, 'gettempdir', return_value='/nowhere'), \
                mock.patch.object(safefile.os.path, 'realpath', side_effect=lambda name: name + 'x'):
            self.assertTrue(safefile.may_be_replaced(path))
            os.link(path, os.path.join(self.folder, 'b.txt'))
            self.assertFalse(safefile.may_be_replaced(path))

    @unittest.skipIf(not hasattr(os, 'geteuid') or os.geteuid() == 0, 'needs an ordinary user')
    def test_read_only_file(self):
        path = self.path('a.txt', b'old')
        os.chmod(path, 0o400)
        self.open(path)
        self.write('new')
        self.assertFalse(app.save_file())
        self.assertEqual(self.read(path), b'old')
        self.assertIn('permission', self.error.call_args[0][1])
        self.assertEqual(self.contents(), 'new')


class ExitTest(EditorTest):
    def test_the_menu_is_done_before_the_window_closes(self):
        with mock.patch.object(app.notepad, 'quit_application') as quit_application:
            app.notepad.file_menu.invoke('Exit')
            quit_application.assert_not_called()  # it would crash after a key press in a real menu
            self.window.after(100, lambda: self.window.setvar('waited', 1))
            self.window.wait_variable('waited')
            quit_application.assert_called_once()


if __name__ == '__main__':
    unittest.main()
