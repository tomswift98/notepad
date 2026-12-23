"""Checks that saving keeps every byte the user did not change, and never leaves a damaged file."""
import errno
import io
import os
import random
import signal
import stat
import struct
import sys
import time
import unittest
from unittest import mock

from support import EditorTest, app

import safefile
import textfile

LINUX = sys.platform.startswith('linux')
SET_FLAGS = 0x40006602 | struct.calcsize('l') << 16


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

    @unittest.skipIf(os.name == 'nt', 'needs a pipe with a name')
    def test_refuses_what_is_not_a_file(self):
        path = os.path.join(self.folder, 'pipe')
        os.mkfifo(path)
        signal.signal(signal.SIGALRM, lambda *_: self.fail('it waits for the pipe'))
        self.addCleanup(signal.alarm, 0)
        signal.alarm(10)
        self.assertFalse(app.open_path(path))
        self.assertFalse(app.open_path(os.devnull))
        self.assertEqual(self.error.call_count, 2)
        with self.assertRaises(OSError):
            safefile.write(path, b'new', self.folder)

        # a file that turned into something else in the meantime
        self.open(self.path('a.txt', b'one'))
        os.unlink(app.FILE)
        os.mkfifo(app.FILE)
        self.assertFalse(app.save_file())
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

    def test_asks_about_more_signs_for_zero_bytes(self):
        path = self.path('a.txt', b'a\0b\0\n')
        self.open(path)
        self.text.delete('1.0')
        self.assertTrue(app.save_file())
        self.ask_ok.assert_not_called()
        self.text.insert('end-1c', '\u2400')
        self.assertFalse(app.save_file())
        self.assertEqual(self.read(path), b'\0b\0\n')
        self.ask_ok.return_value = True
        for _ in range(2):
            self.assertTrue(app.save_file())
        self.assertEqual(self.read(path), b'\0b\0\n\0')
        self.assertEqual(self.ask_ok.call_count, 2)  # not again for the ones that were saved

    def test_asks_about_a_pasted_or_typed_sign_when_another_one_is_gone(self):
        def paste():
            self.window.clipboard_clear()
            self.window.clipboard_append('\u2400')
            app.notepad.on_paste(None)

        def type_it():
            app.notepad.on_key(mock.Mock(char='\u2400'))
            self.text.insert('insert', '\u2400')

        path = self.path('a.txt', b'a\0b\n')
        for add in (paste, type_it):
            self.ask_ok.reset_mock()
            self.path('a.txt', b'a\0b\n')
            app.notepad.mark_saved()
            self.open(path)
            self.text.delete('1.1')
            self.text.mark_set('insert', '1.2')
            add()
            self.assertFalse(app.save_file())
            self.ask_ok.assert_called_once()
            self.assertEqual(self.read(path), b'a\0b\n')
        self.ask_ok.return_value = True
        for _ in range(2):
            self.assertTrue(app.save_file())
        self.assertEqual(self.ask_ok.call_count, 2)  # once more, and not again after it was saved

    def test_unicode_without_a_mark_does_not_get_one(self):
        for encoding, codec in (('Unicode', 'utf-16-le'), ('Unicode big endian', 'utf-16-be')):
            path = self.path('a.txt', 'key=1\n'.encode(codec))
            self.assertTrue(app.open_path(path, encoding))
            self.assertEqual(self.contents(), 'key=1\n')
            app.save_file()
            self.assertEqual(self.read(path), 'key=1\n'.encode(codec))
            self.assertEqual(textfile.choice_for(app.ENCODING), encoding)

            marked = self.path('b.txt', '\ufeffkey=1\n'.encode(codec))
            self.assertTrue(app.open_path(marked, encoding))
            app.save_file()
            self.assertEqual((self.contents(), self.read(marked)), ('key=1\n', '\ufeffkey=1\n'.encode(codec)))
            self.assertEqual(app.ENCODING, encoding)
        self.assertEqual(textfile.decode(b'', 'Unicode'), ('', 'Unicode'))  # a new file, so with a mark

    def test_a_file_that_does_not_fit_in_memory(self):
        path = self.path('a.txt', b'x')
        for command in (lambda: app.open_path(path), lambda: app.open_from_command_line([path])):
            self.error.reset_mock()
            with mock.patch.object(app, 'open', create=True) as fake:
                fake.return_value.__enter__.return_value.read.side_effect = MemoryError
                command()
            self.assertIn('too large', self.error.call_args[0][1])
        self.assertEqual(app.FILE, '')

    def test_refuses_messages_of_the_kernel(self):
        path = self.path('a.txt', b'x')
        for real, refused in (('/proc/kmsg', True), ('/sys/kernel/debug/tracing/trace_pipe', True),
                              ('/sys/kernel/tracing/per_cpu/cpu0/trace_pipe_raw', True),
                              ('/proc/cpuinfo', False), ('/home/tom/trace_pipe', False)):
            with self.subTest(real), mock.patch.object(safefile, 'follow_links', return_value=real):
                if refused:
                    with self.assertRaises(OSError):
                        safefile.check_kind(path)
                else:
                    safefile.check_kind(path)

    def test_new_document_forgets_the_old_one(self):
        self.open(self.path('a.txt', b'one\r\ntwo\n\0'))
        app.new_file()
        self.assertEqual((app.MIXED_LINES, app.ZERO_SIGN, app.ZERO_COUNT, app.ON_DISK), (None, None, 0, None))

    def test_pasted_line_endings(self):
        path = self.path('a.txt', b'x\n')
        self.open(path)
        self.window.clipboard_clear()
        self.window.clipboard_append('one\rtwo\r\n')
        app.notepad.on_paste(None)
        app.save_file()
        self.assertEqual(self.read(path), b'one\ntwo\nx\n')

    def test_line_endings_pasted_with_a_middle_click(self):
        path = self.path('a.txt', b'x\ny\n')
        self.open(path)
        self.text.tag_add('sel', '2.0', '2.1')
        with mock.patch.object(app.notepad, 'selection_get', return_value='one\r\ntwo\r\n'):
            self.text.event_generate('<<PasteSelection>>', x=1, y=1)
        self.window.update()
        self.assertEqual(self.contents(), 'one\ntwo\nx\ny\n')
        self.assertEqual(self.text.get('sel.first', 'sel.last'), 'y')
        app.save_file()
        self.assertEqual(self.read(path), b'one\ntwo\nx\ny\n')
        self.text.edit_undo()
        self.assertEqual(self.contents(), 'x\ny\n')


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

    def test_a_moved_line_keeps_its_ending(self):
        chance = random.Random(2)
        for _ in range(300):
            lines = [('line %d' % i, chance.choice(('\n', '\r\n'))) for i in range(chance.randrange(3, 30))]
            memory = textfile.MixedLines(''.join(map(''.join, lines)))
            line = lines.pop(chance.randrange(len(lines)))
            lines.insert(chance.randrange(len(lines) + 1), line)
            self.assertEqual(memory.restore(''.join(line + '\n' for line, _ in lines)), ''.join(map(''.join, lines)))

    def test_equal_lines_that_were_moved(self):
        memory = textfile.MixedLines('a\nb\n}\r\n}\r\nc\nd\n')
        self.assertEqual(memory.restore('}\n}\na\nb\nc\nd\n'), '}\r\n}\r\na\nb\nc\nd\n')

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

    def test_notices_a_change_while_another_question_is_open(self):
        path = self.path('a.txt', b'caf\xe9\n')
        self.open(path)
        self.text.insert('1.0', '\u4e2d')
        questions = []

        def answer(_, message, **__):
            questions.append(message)
            if 'question marks' in message:
                self.path('a.txt', b'theirs')
                return True
            return False

        self.ask_ok.side_effect = answer
        self.assertFalse(app.save_file())
        self.assertEqual(self.read(path), b'theirs')
        self.assertEqual(len(questions), 2)
        self.assertIn('Another program', questions[1])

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

    def test_a_copy_that_cannot_be_deleted_is_no_failure(self):
        path = self.path('a.txt', b'old')
        with self.elsewhere, mock.patch.object(safefile.os, 'unlink', side_effect=OSError(errno.EIO, 'broken')):
            safefile.write(path, b'new', self.spare)
        self.assertEqual(self.read(path), b'new')
        self.assertEqual(len(self.leftovers()), 1)

    def test_long_names(self):
        for name in ('x' * 250, '\u6f22' * 84):
            path = os.path.join(self.folder, name)
            try:
                self.path(name, b'old')
            except OSError:
                continue  # the system does not take such a name
            for swap in (False, LINUX):
                with mock.patch.object(safefile, 'may_be_replaced', return_value=swap):
                    safefile.write(path, b'new', self.spare)
                self.assertEqual(self.read(path), b'new')

    def crash_while_saving(self, path, data):
        """Leave behind what is there if the program ends in the middle of a save."""
        class Crash(BaseException):
            pass

        def crash(target, _):
            with open(target, 'r+b') as f:
                f.write(data)
            raise Crash

        with self.elsewhere, mock.patch.object(safefile, 'write_into', side_effect=crash):
            with self.assertRaises(Crash):
                safefile.write(path, b'new', os.path.dirname(app.settings.PATH))

    def test_tells_where_the_old_contents_are_after_a_crash(self):
        path = self.path('a.txt', b'precious')
        self.path('b.txt', b'other')
        self.crash_while_saving(path, b'n')
        copy, = self.leftovers()
        self.open(path)
        self.warning.assert_called_once()
        shown, = [line for line in self.warning.call_args[0][1].split('\n') if line.endswith(safefile.COPY)]
        self.assertTrue(os.path.samefile(shown, os.path.join(self.folder, copy)))  # Windows can spell a folder two ways
        self.assertEqual(self.read(os.path.join(self.folder, copy)), b'precious')
        self.open(os.path.join(self.folder, 'b.txt'))
        self.warning.assert_called_once()

    def test_tells_where_the_old_contents_are_if_what_is_left_is_not_text(self):
        for mark, codec, rest in ((b'\xef\xbb\xbf', 'utf-8', b'a'), (b'\xff\xfe', 'utf-16-le', b'\x3d\xd8')):
            old = mark + '\u6f22\u5b57'.encode(codec)
            path = self.path('a.txt', old)
            self.crash_while_saving(path, mark + rest)
            copy, = self.leftovers()
            self.error.reset_mock()
            self.assertFalse(app.open_path(path))
            self.error.assert_called_once()
            self.assertIn(copy, self.error.call_args[0][1])
            self.assertEqual(self.read(os.path.join(self.folder, copy)), old)
            os.unlink(os.path.join(self.folder, copy))

    def test_an_incomplete_copy_is_not_called_the_old_contents(self):
        class Crash(BaseException):
            pass

        def crash(f, data):
            f.write(data[:4])
            f.flush()
            raise Crash

        path = self.path('a.txt', b'precious')
        with self.elsewhere, mock.patch.object(safefile, 'write_all', side_effect=crash):
            with self.assertRaises(Crash):
                safefile.write(path, b'new', os.path.dirname(app.settings.PATH))
        self.assertEqual(len(self.leftovers()), 1)
        self.open(path)
        self.assertEqual(self.contents(), 'precious')
        self.warning.assert_not_called()

    @unittest.skipIf(os.name == 'nt', 'Windows has no owners like these')
    def test_folders_made_with_sudo_belong_to_the_user(self):
        path = os.path.join(self.folder, 'config', 'python-notepad', 'settings.json')
        owner = os.stat(self.folder)
        with mock.patch.object(app.settings, 'PATH', path), mock.patch.object(safefile.os, 'geteuid', return_value=0), \
                mock.patch.object(safefile.os, 'chown') as chown:
            app.settings.save({'word_wrap': True})
            self.assertEqual(app.settings.load(), {'word_wrap': True})
        folder = os.path.dirname(path)
        self.assertEqual([call[0] for call in chown.call_args_list], [
            (name, owner.st_uid, owner.st_gid) for name in (os.path.dirname(folder), folder, path + '.new')])

    def test_a_copy_that_is_not_needed_goes_away(self):
        path = self.path('a.txt', b'precious')
        self.crash_while_saving(path, b'')
        self.assertEqual(len(self.leftovers()), 1)
        self.open(path)
        self.warning.assert_not_called()
        self.assertEqual(self.leftovers(), [])

    def test_finds_a_copy_in_the_spare_folder(self):
        path = self.path('a.txt', b'precious')
        os.mkdir(os.path.join(self.folder, 'c'))
        other = self.path(os.path.join('c', 'a.txt'), b'another')
        make = safefile.tempfile.mkstemp

        def only_spare(dir, **options):
            if dir != os.path.dirname(app.settings.PATH):
                raise PermissionError(errno.EACCES, 'no')
            return make(dir=dir, **options)

        with mock.patch.object(safefile.tempfile, 'mkstemp', side_effect=only_spare):
            self.crash_while_saving(path, b'n')
        self.open(other)  # has the same name, but is in another folder
        self.warning.assert_not_called()
        self.open(path)
        self.warning.assert_called_once()

    @unittest.skipUnless(LINUX, 'only Linux has these')
    def test_settings_of_the_system_have_to_be_taken_whole(self):
        class Setting(io.BytesIO):
            def write(self, data):
                return super().write(data[:4])

        with mock.patch.object(safefile, 'open', create=True, side_effect=lambda *_, **__: Setting()), \
                mock.patch.object(safefile, 'check_kind'), \
                mock.patch.object(safefile.os.path, 'exists', return_value=True):
            safefile.write('/proc/sys/none', b'1234', self.spare)
            with self.assertRaises(OSError):
                safefile.write('/proc/sys/none', b'12345', self.spare)

    @unittest.skipUnless(LINUX, 'files are only swapped on Linux')
    def test_keeps_attributes(self):
        path = self.path('a.txt', b'old')
        with open(path, 'rb') as f:
            try:
                safefile.fcntl.ioctl(f, SET_FLAGS, struct.pack('l', safefile.file_flags(f.fileno()) | 0x40))
            except OSError:
                self.skipTest('this disk has none')
            flags = safefile.file_flags(f.fileno())
        self.assertTrue(flags & 0x40)  # chattr +d
        number = os.stat(path).st_ino
        with mock.patch.object(safefile, 'may_be_replaced', return_value=True):
            safefile.write(path, b'new', self.spare)
        with open(path, 'rb') as f:
            self.assertEqual((f.read(), safefile.file_flags(f.fileno())), (b'new', flags))
        self.assertEqual(os.stat(path).st_ino, number)  # written in place instead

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

    @unittest.skipUnless(LINUX, 'files are only swapped on Linux')
    def test_a_full_disk_still_takes_a_shorter_text(self):
        real = safefile.write_all
        for data, fits in ((b'short', True), (b'longer than before', False)):
            path = self.path('a.txt', b'precious')
            # no room for a second file, but there is for writing in place
            answers = [OSError(errno.ENOSPC, 'full')] + [mock.DEFAULT] * 5
            with mock.patch.object(safefile, 'may_be_replaced', return_value=True), \
                    mock.patch.object(safefile, 'write_all', wraps=real, side_effect=answers):
                if fits:
                    safefile.write(path, data, self.spare)
                else:
                    with self.assertRaises(OSError):
                        safefile.write(path, data, self.spare)
            self.assertEqual((self.read(path), self.leftovers()), (data if fits else b'precious', []))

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
