"""Questions that come at a bad moment, and drives that do not answer."""
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from support import CANCEL, EditorTest, NO, REPO, YES, app


class WhileAsking(EditorTest):
    def test_a_file_from_finder_does_not_replace_the_text_during_a_question(self):
        first, second = self.path('first.txt', b'first'), self.path('second.txt', b'second\r\n')
        self.open(first)
        self.write('changed')

        def answer(*_, **__):
            app.open_documents(second)
            return YES

        self.ask.side_effect = answer
        app.new_file()
        self.assertEqual(self.ask.call_count, 1)
        self.assertEqual(self.read(first), b'changed')
        self.assertEqual(self.read(second), b'second\r\n')
        self.assertEqual(app.FILE, '')

    def test_or_during_the_save_as_window(self):
        second = self.path('second.txt', b'second')
        self.write('text')
        self.save_dialog.side_effect = lambda *_, **__: app.open_documents(second) or self.path('new.txt')
        self.assertTrue(app.save_file())
        self.assertEqual(self.read(self.path('new.txt')), b'text')
        self.assertEqual(self.contents(), 'text')

    def test_it_opens_after_the_question(self):
        self.write('changed')
        app.new_file()  # cancelled
        self.ask.return_value = NO
        app.open_documents(self.path('second.txt', b'second'))
        self.assertEqual(self.contents(), 'second')

    def test_a_problem_does_not_keep_files_out(self):
        self.write('changed')
        self.ask.side_effect = ZeroDivisionError
        self.assertRaises(ZeroDivisionError, app.new_file)
        self.assertFalse(app.is_asking())


class Logout(EditorTest):
    def setUp(self):
        super().setUp()
        self.quit = self.patch(app.sys, 'exit')

    def test_windows_asks_and_saves(self):
        path = self.path('a.txt', b'old')
        self.open(path)
        self.write('new')
        self.ask.return_value = YES
        with mock.patch.object(app.os, 'name', 'nt'), mock.patch.object(app.safefile.os, 'name', os.name):
            app.notepad.ask_before_logout()
        self.window.tk.call(self.window.protocol('WM_SAVE_YOURSELF'))
        self.assertEqual(self.read(path), b'new')
        self.assertTrue(self.window_exists())  # another program can still stop the logout

    def test_asks_only_once(self):
        self.write('new')
        self.ask.side_effect = lambda *_, **__: app.notepad.on_logout() or app.notepad.on_terminate() or CANCEL
        app.notepad.on_terminate()
        self.assertEqual(self.ask.call_count, 1)
        self.assertTrue(self.window_exists())


@unittest.skipUnless(sys.platform.startswith('linux'), 'the signal of a Linux desktop')
class Terminate(EditorTest):
    """Sends the real signal to the real program."""
    PROGRAM = '''
import sys
sys.path.insert(0, %r)
import notepad as app
app.settings.PATH = sys.argv.pop()
answer = sys.argv.pop()
def ask(*_, **__):
    print('asked', flush=True)
    return {'yes': True, 'no': False, 'cancel': None}[answer]
app.messagebox.askyesnocancel = ask
run = app.Interface.run
def start(self):
    if answer != 'unchanged':
        self.text_area.insert('1.0', 'typed ')
    # long after the window has settled, so that nothing but the signal wakes it up
    self.after(700, lambda: print('ready', flush=True))
    run(self)
app.Interface.run = start
app.main()
'''

    def start(self, answer):
        self.file = self.path('a.txt', b'text')
        program = subprocess.Popen([sys.executable, '-c', self.PROGRAM % REPO, self.file, answer,
                                    self.path('program.json')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(program.stdout.close)
        self.addCleanup(program.wait)
        self.addCleanup(program.kill)
        limit = threading.Timer(30, program.kill)  # so that a test fails instead of waiting forever
        limit.start()
        self.addCleanup(limit.cancel)
        self.assertEqual(program.stdout.readline(), b'ready\n')
        program.send_signal(signal.SIGTERM)
        return program

    def test_saves(self):
        program = self.start('yes')
        self.assertEqual(program.wait(10), 0)
        self.assertEqual(self.read(self.file), b'typed text')

    def test_does_not_save(self):
        program = self.start('no')
        self.assertEqual(program.wait(10), 0)
        self.assertEqual(self.read(self.file), b'text')

    def test_stays_open_and_asks_again(self):
        program = self.start('cancel')
        self.assertEqual(program.stdout.readline(), b'asked\n')
        time.sleep(0.5)
        self.assertIsNone(program.poll())
        program.send_signal(signal.SIGTERM)
        self.assertEqual(program.stdout.readline(), b'asked\n')

    def test_does_not_ask_without_changes(self):
        program = self.start('unchanged')
        self.assertEqual(program.wait(10), 0)
        self.assertEqual(program.stdout.read(), b'')


class SilentDrive(EditorTest):
    def setUp(self):
        super().setUp()
        self.back = threading.Event()
        self.addCleanup(self.back.set)
        patience = mock.patch.object(app.sys.modules['filewindow'], 'PATIENCE', 0.2)
        patience.start()
        self.addCleanup(patience.stop)

    def test_saving_gives_up_and_never_writes_later(self):
        path = self.path('a.txt', b'old')
        self.open(path)
        self.write('new')
        usage = app.shutil.disk_usage
        with mock.patch.object(app.shutil, 'disk_usage', lambda folder: self.back.wait(10) and usage(folder)):
            start = time.monotonic()
            self.assertFalse(app.save_file())
            self.assertLess(time.monotonic() - start, 5)
            self.assertIn('does not answer', self.error.call_args[0][1])
            self.back.set()
            time.sleep(0.2)
        self.assertEqual(self.read(path), b'old')
        self.assertEqual(self.contents(), 'new')
        self.assertTrue(app.notepad.has_changed())
        self.assertTrue(app.save_file())  # the drive is back
        self.assertEqual(self.read(path), b'new')

    def test_a_drive_that_cannot_tell_its_size_is_fine(self):
        self.save_dialog.return_value = path = self.path('a.txt')
        self.write('text')
        with mock.patch.object(app.shutil, 'disk_usage', side_effect=OSError):
            self.assertTrue(app.save_file())
        self.assertEqual(self.read(path), b'text')


class ContextMenu(EditorTest):
    def test_has_no_shortcuts(self):
        menu = app.notepad.context_menu
        for i in range(menu.index('end') + 1):
            if menu.type(i) != 'separator':
                self.assertEqual(menu.entrycget(i, 'accelerator').strip(), '')


if __name__ == '__main__':
    unittest.main()
