"""Shared setup for the tests: starts the real editor with its message boxes and file dialogs faked."""
import logging
import os
import sys
import tempfile
import tkinter
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import notepad as app  # noqa: E402

logging.disable(logging.CRITICAL)  # some tests fail on purpose, which would look alarming

YES, NO, CANCEL = True, False, None


class EditorTest(unittest.TestCase):
    def setUp(self):
        try:
            self.window = tkinter.Tk()
        except tkinter.TclError as error:
            self.skipTest('no display: %s' % error)
        self.addCleanup(self.close_window)

        # Tk prints errors from callbacks and carries on, so collect them to fail the test
        self.callback_errors = []
        self.window.report_callback_exception = lambda *error: self.callback_errors.append(error[1])

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

        # never touch the settings of whoever runs the tests
        settings_path = mock.patch.object(app.settings, 'PATH', os.path.join(self.folder, 'settings', 'settings.json'))
        settings_path.start()
        self.addCleanup(settings_path.stop)

        self.ask = self.patch(app.messagebox, 'askyesnocancel')
        self.ask_ok = self.patch(app.messagebox, 'askokcancel')
        self.error = self.patch(app.messagebox, 'showerror')
        self.info = self.patch(app.messagebox, 'showinfo')
        self.warning = self.patch(app.messagebox, 'showwarning')
        self.open_dialog = self.patch(app, 'askopenfilename')
        self.save_dialog = self.patch(app, 'asksaveasfilename')
        # unless a test says otherwise, every question is cancelled
        self.ask.return_value = CANCEL
        self.ask_ok.return_value = False
        self.open_dialog.return_value = self.save_dialog.return_value = ''

        app.FILE = ''
        app.LINE_ENDING = os.linesep
        app.MIXED_LINES = app.ZERO_SIGN = app.ON_DISK = None
        app.ZERO_COUNT = app.IN_USE = 0
        app.ENCODING = app.textfile.DEFAULT
        app.notepad = app.Interface(self.window)
        self.text = app.notepad.text_area
        self.window.update()

    def tearDown(self):
        self.assertEqual(self.callback_errors, [])

    def patch(self, target, name):
        patcher = mock.patch.object(target, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def close_window(self):
        try:
            # Tk 8.6 crashes if a program ends while one of its closed windows still counts as focused, and the next
            # one in the same process takes the focus. Only the tests run several in one process.
            self.window.focus_force()
            self.window.update()
            self.window.destroy()
        except tkinter.TclError:
            pass  # the test already closed it

    def path(self, name, data=None):
        path = os.path.join(self.folder, name)
        if data is not None:
            with open(path, 'wb') as f:
                f.write(data)
        return path

    def read(self, path):
        with open(path, 'rb') as f:
            return f.read()

    def open(self, path):
        self.open_dialog.return_value = path
        app.open_file()

    def contents(self):
        return self.text.get('1.0', 'end-1c')

    def click_window_x(self):
        """Do what the window manager does. Return True if the app closed."""
        try:
            self.window.tk.call(self.window.protocol('WM_DELETE_WINDOW'))
        except (SystemExit, tkinter.TclError):
            pass  # Tk reports the app exiting as an error outside of mainloop
        return not self.window_exists()

    def window_exists(self):
        try:
            return bool(self.window.winfo_exists())
        except tkinter.TclError:
            return False

    def settle(self):
        """Give the desktop time to place and focus a window. It does so in its own time on Linux."""
        self.window.update()
        if self.window.tk.call('tk', 'windowingsystem') == 'x11':
            self.window.after(150, lambda: self.window.setvar('settled', 1))
            self.window.wait_variable('settled')
            self.window.update()

    def press(self, key, widget=None):
        """Send a real key press, such as '<Control-n>'. On a Mac, press the Mac version of a shortcut."""
        if app.notepad.is_mac:
            key = key.replace('<Control-h>', '<Command-H>').replace('<Control-', '<Command-')
        widget = widget or self.text
        widget.focus_force()
        self.window.update()
        widget.event_generate(key)
        self.window.update()

    def write(self, text, cursor='1.0'):
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)
        self.text.mark_set('insert', cursor)
        self.text.edit_reset()

    def selected(self):
        return [str(index) for index in self.text.tag_ranges('sel')]
