"""Checks the Open and Save As windows that are used on Linux."""
import io
import os
import signal
import threading
import unittest
from unittest import mock

import filewindow
from support import EditorTest, app

mounted_drives = filewindow.mounted_drives  # the tests of the window replace it

TYPES = [('Text Documents', '*.txt'), ('All Files', '*')]


class FileWindowTest(EditorTest):
    def setUp(self):
        super().setUp()
        if self.window.tk.call('tk', 'windowingsystem') != 'x11':
            self.skipTest('these windows belong to the system here')
        self.warning = self.patch(filewindow.messagebox, 'showwarning')
        self.replace = self.patch(filewindow.messagebox, 'askyesno')
        self.replace.return_value = False
        details = mock.patch.object(filewindow.FileWindow, 'details', False)
        details.start()
        self.addCleanup(details.stop)

        # a home folder with nothing but what the test puts there
        self.home = os.path.join(self.folder, 'home')
        for name in ('home', 'home/Documents', 'home/Documents/Letters', 'home/Desktop'):
            os.mkdir(os.path.join(self.folder, name))
        self.documents = os.path.join(self.home, 'Documents')
        environment = mock.patch.dict(os.environ, HOME=self.home)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME'):
            os.environ.pop(name, None)
        drives = mock.patch.object(filewindow, 'mounted_drives', return_value=[])
        drives.start()
        self.addCleanup(drives.stop)

    def document(self, name, data=b'hello'):
        return self.path(os.path.join('home', 'Documents', name), data)

    def use(self, action, save=False, **options):
        """Open the window, do something in it, and return the path that was chosen, or ''."""
        self.window.after(50, lambda: self.act(action))
        ask = filewindow.asksaveasfilename if save else filewindow.askopenfilename
        defaults = dict(parent=self.window, initialdir=self.documents, filetypes=TYPES, defaultextension='.txt')
        return ask(**dict(defaults, **options))

    def act(self, action):
        """Do something in the window as soon as it is there, then close it."""
        window = next(child for child in self.window.winfo_children() if isinstance(child, filewindow.FileWindow))
        if window.grab_status() is None:
            self.window.after(50, lambda: self.act(action))
            return
        self.settle()
        try:
            action(window)
            self.window.update()
        finally:
            if window.winfo_exists():
                window.destroy()

    @staticmethod
    def names(window):
        return [item.name for item in window.view.items]

    def choose(self, window, name):
        window.view.select(self.names(window).index(name))
        window.on_select()

    def enter(self, name, **options):
        def action(window):
            window.name.set(name)
            window.accept()
        return self.use(action, **options)

    # --- what is shown

    def test_shows_folders_and_text_documents(self):
        for name in ('part 10.txt', 'Part 2.TXT', 'README', '.hidden.txt', 'photo.jpg'):
            self.document(name)
        os.mkdir(os.path.join(self.documents, '.hidden'))

        def action(window):
            self.assertEqual(self.names(window), ['Letters', 'Part 2.TXT', 'part 10.txt'])
            self.assertEqual(window.name.get(), '*.txt')
            self.assertTrue(window.name_box.selection_present())
            self.choose(window, 'part 10.txt')
            self.assertFalse(window.name_box.selection_present())
            window.name.set('*.txt')
            window.type_box.current(1)
            window.on_type(None)
            self.assertEqual(self.names(window), ['Letters', 'Part 2.TXT', 'part 10.txt', 'photo.jpg', 'README'])
            self.assertEqual(window.name.get(), '*.*')
            for pattern, found in (('*.jpg', ['photo.jpg']), ('.*', ['.hidden.txt']),
                                   ('*.jpg;r*', ['photo.jpg', 'README'])):
                window.name.set(pattern)
                window.accept()
                self.assertEqual(self.names(window)[1:], found)
        self.assertEqual(self.use(action), '')

    def test_notepad_starts_with_all_files(self):
        for name in ('a.txt', 'README', 'notes.md'):
            self.document(name)

        def look(window):
            self.assertEqual(self.names(window), ['Letters', 'a.txt', 'notes.md', 'README'])
            self.assertEqual(window.type_box.get(), 'All Files')
            window.name.set('Makefile')
            window.accept()

        app.notepad.last_folder = self.documents
        with mock.patch.object(app, 'askopenfilename', filewindow.askopenfilename), \
                mock.patch.object(app, 'asksaveasfilename', filewindow.asksaveasfilename):
            self.window.after(50, lambda: self.act(look))
            self.assertEqual(app.ask_save_name()[0], os.path.join(self.documents, 'Makefile'))  # no .txt
            self.document('Makefile.txt')
            self.window.after(50, lambda: self.act(lambda window: (window.name.set('Makefile'), window.accept())))
            app.open_file()
        self.assertEqual(app.FILE, os.path.join(self.documents, 'Makefile.txt'))  # still found without typing .txt

    def test_labels(self):
        def labels(window):
            shown.extend(child.cget('text') for child in window.winfo_children() if child.winfo_class() == 'Label')
        shown = []
        self.use(labels)
        self.assertEqual(shown, ['Look in:', 'File name:', 'Files of type:'])
        shown = []
        self.use(labels, save=True, encodingvariable=app.StringVar(self.window, 'ANSI'))
        self.assertEqual(shown, ['Save in:', 'File name:', 'Save as type:', 'Encoding:'])

    def test_details(self):
        self.document('a.txt', b'x' * 1500)
        self.document('b.txt', b'')

        def action(window):
            window.shows_details.set('Details')
            window.change_view()
            tree = window.view.tree
            self.assertEqual([str(value) for value in tree.item('0', 'values')[:2]], ['', 'File Folder'])
            self.assertEqual(list(tree.item('1', 'values')[:2]), ['2 KB', 'Text Document'])
            self.choose(window, 'a.txt')
            window.view.sort(1)
            self.assertEqual(self.names(window), ['Letters', 'b.txt', 'a.txt'])
            self.assertEqual(window.view.selected().name, 'a.txt')
            window.view.sort(1)
            self.assertEqual(self.names(window), ['a.txt', 'b.txt', 'Letters'])
            self.settle()
            window.accept()
        self.assertEqual(self.use(action), os.path.join(self.documents, 'a.txt'))

    def test_draws_only_part_of_a_large_folder(self):
        for i in range(500):
            self.document('%d.txt' % i, b'')

        def action(window):
            canvas = window.view.canvas
            self.assertLess(len(canvas.find_all()), 700)
            self.press('<End>', canvas)
            self.assertEqual(window.name.get(), '499.txt')
            left, _, _, _ = window.view.place_of(window.view.index)
            self.assertLess(left - canvas.canvasx(0), canvas.winfo_width())
            self.press('<Home>', canvas)
            self.assertEqual(canvas.canvasx(0), 0)
        self.use(action)

    # --- going places

    def test_folders(self):
        self.document('Letters/bob.txt')

        def action(window):
            self.assertEqual(window.location, self.documents)
            self.choose(window, 'Letters')
            self.assertEqual(window.name.get(), '*.txt')
            window.accept()
            self.assertEqual(self.names(window), ['bob.txt'])
            self.assertEqual(window.look_in.get(), 'Letters')
            window.go_up()
            window.go_up()
            self.assertEqual(window.location, self.home)
            self.assertEqual(window.look_in.get(), 'Home')
            for place in (self.documents, os.path.join(self.documents, 'Letters'), self.documents):
                window.go_back()
                self.assertEqual(window.location, place)
            self.assertEqual(window.back_button.cget('state'), 'disabled')
            window.go('/')
            self.assertEqual(window.look_in.get(), 'File System')
            self.assertEqual(window.up_button.cget('state'), 'disabled')
        self.use(action)

    def test_every_place_in_the_list_and_the_bar(self):
        def action(window):
            for i in range(len(window.choices)):
                window.go(os.path.join(self.documents, 'Letters'))
                location = window.choices[i]
                window.look_in.current(i)
                window.on_look_in(None)
                self.assertEqual(window.location, location)
                self.assertFalse(window.look_in.get().startswith(' '))
            for location in (os.path.join(self.home, 'Desktop'), self.home, '/'):
                window.on_place(location)
                self.assertEqual((window.location, window.place.get()), (location, location))
        self.use(action)
        self.warning.assert_not_called()

    def test_folder_that_cannot_be_read(self):
        def action(window):
            with mock.patch.object(filewindow.os, 'scandir', side_effect=PermissionError(13, 'Permission denied')):
                self.choose(window, 'Letters')
                window.accept()
            self.assertEqual(window.location, self.documents)
        self.use(action)
        self.assertIn('Permission denied', self.warning.call_args[0][1])

    def test_starts_in_the_given_folder_or_at_home(self):
        found = []
        for folder in (os.path.join(self.home, 'Desktop'), os.path.join(self.home, 'gone'), None, ''):
            self.use(lambda window: found.append(window.look_in.get()), initialdir=folder)
        self.assertEqual(found, ['Desktop', 'Home', 'Home', 'Home'])

    def test_only_shows_places_that_exist(self):
        def places(window):
            bar = next(child for child in window.winfo_children()
                       if [button.winfo_class() for button in child.winfo_children()][:1] == ['Radiobutton'])
            shown.append([button.cget('text') for button in bar.winfo_children()])
            shown.append([text.strip() for text in window.look_in.cget('values')])
        shown = []
        filewindow.mounted_drives.return_value = ['/media/tom/STICK']
        self.use(places, initialdir=self.home)
        self.assertEqual(shown, [['Home', 'Desktop', 'File System'], ['Home', 'Desktop', 'File System', 'STICK']])

        shown = []
        os.rmdir(os.path.join(self.home, 'Desktop'))
        self.use(places, initialdir=self.home)
        self.assertEqual(shown, [['Home', 'File System'], ['Home', 'File System', 'STICK']])

    def test_desktop_of_another_language(self):
        os.mkdir(os.path.join(self.home, 'Schreibtisch'))
        os.mkdir(os.path.join(self.home, '.config'))
        self.path('home/.config/user-dirs.dirs', b'XDG_DESKTOP_DIR="$HOME/Schreibtisch"\n')
        self.assertEqual(filewindow.desktop_folder(), os.path.join(self.home, 'Schreibtisch'))
        self.path('home/.config/user-dirs.dirs', b'XDG_DESKTOP_DIR="$HOME/"\n')  # how to turn it off
        self.assertIsNone(filewindow.desktop_folder())

    # --- the keyboard

    def test_typing_in_the_list(self):
        for name in ('apple.txt', 'bean.txt', 'beet.txt', 'corn.txt'):
            self.document(name)

        def action(window):
            canvas = window.view.canvas
            for key, name in (('b', 'bean.txt'), ('e', 'bean.txt'), ('e', 'beet.txt'), ('t', 'beet.txt')):
                self.press(key, canvas)
                self.assertEqual(window.view.selected().name, name)
            window.view.typed_at -= 5
            for name in ('bean.txt', 'beet.txt'):
                self.press('b', canvas)
                self.assertEqual(window.view.selected().name, name)
            self.press('<BackSpace>', canvas)
            self.assertEqual(window.location, self.home)
        self.use(action)

    def test_enter_and_escape(self):
        path = self.document('a.txt')

        def action(window):
            window.name.set('a')
            self.press('<Return>', window.name_box)
        self.assertEqual(self.use(action), path)
        self.assertEqual(self.use(lambda window: self.press('<Escape>', window.name_box)), '')

    # --- opening

    def test_open_typed_names(self):
        plain, text, letter = self.document('notes'), self.document('todo.txt'), self.document('Letters/bob.txt')
        self.assertEqual(self.enter('notes'), plain)
        self.assertEqual(self.enter('todo'), text)
        self.assertEqual(self.enter('todo.txt'), text)
        self.assertEqual(self.enter('Letters/bob'), letter)
        self.assertEqual(self.enter('~/Documents/todo.txt', initialdir='/'), text)
        self.assertEqual(self.enter(text), text)
        self.warning.assert_not_called()

        for name in ('gone', '"todo"', '/dev/null', ''):
            self.assertEqual(self.enter(name), '')
        self.assertEqual(self.warning.call_count, 3)

    def test_names_that_are_patterns_or_cannot_be_shown(self):
        star = self.document('what*.txt')
        self.assertEqual(self.enter('what*.txt'), star)
        broken = os.path.join(self.documents, os.fsdecode(b'caf\xe9.txt'))
        try:
            open(broken, 'w').close()
        except OSError:
            return  # this disk only takes proper names

        def action(window):
            i = [item.path for item in window.view.items].index(broken)
            window.view.select(i)
            window.on_select()
            window.accept()
        self.assertEqual(self.use(action), broken)

    def test_encoding_of_the_chosen_file(self):
        self.document('ansi.txt', b'caf\xe9')
        self.document('unicode.txt', b'\xff\xfeh\0i\0')
        encoding = app.StringVar(self.window)

        def look(window):
            for name, shown in (('ansi.txt', 'ANSI'), ('unicode.txt', 'Unicode')):
                self.choose(window, name)
                self.assertEqual(window.encoding_box.get(), shown)
            window.accept()
        self.use(look, encodingvariable=encoding)
        self.assertEqual(encoding.get(), '')  # left to Notepad

        def change(window):
            self.choose(window, 'ansi.txt')
            window.encoding_box.set('Unicode big endian')
            window.encoding_box.event_generate('<<ComboboxSelected>>')
            self.window.update()
            window.accept()
        self.use(change, encodingvariable=encoding)
        self.assertEqual(encoding.get(), 'Unicode big endian')

    # --- saving

    def test_save_adds_txt_to_text_documents(self):
        def save(name, **options):
            path = self.enter(name, save=True, **options)
            return os.path.basename(path)
        self.assertEqual(save('a'), 'a.txt')
        self.assertEqual(save('a.md'), 'a.md')
        self.assertEqual(save('"a"'), 'a')
        self.assertEqual(save('.profile'), '.profile')
        self.assertEqual(save('hosts', initialfile='README'), 'hosts')  # starts with All Files

    def test_asks_before_replacing(self):
        path = self.document('a.txt')
        self.assertEqual(self.enter('a', save=True), '')
        self.replace.assert_called_once()
        self.assertEqual(self.replace.call_args[1]['default'], 'no')
        self.replace.return_value = True
        self.assertEqual(self.enter('a', save=True), path)

    def test_places_that_cannot_be_saved_to(self):
        self.assertEqual(self.enter('gone/a', save=True), '')
        self.assertEqual(self.enter('/dev/null', save=True, initialfile='x'), '')
        self.assertEqual(self.warning.call_count, 2)

    def test_save_button_opens_a_chosen_folder(self):
        def action(window):
            self.choose(window, 'Letters')
            self.assertEqual(window.main_button.cget('text'), 'Open')
            window.accept()
            self.assertEqual(window.main_button.cget('text'), 'Save')
            window.accept()
        path = self.use(action, save=True, initialfile='x.txt')
        self.assertEqual(path, os.path.join(self.documents, 'Letters/x.txt'))

    def test_new_folder(self):
        os.mkdir(os.path.join(self.documents, 'New Folder'))

        def action(window):
            for details in ('List', 'Details'):
                window.shows_details.set(details)
                window.change_view()
                window.new_folder()
                self.settle()
                entry = window.focus_lastfor()
                self.assertEqual(entry.get(), 'New Folder (2)')
                entry.delete(0, 'end')
                entry.insert(0, 'My ' + details)
                self.press('<Return>', entry)
                self.assertEqual(window.view.selected().name, 'My ' + details)
            window.new_folder()
            self.settle()
            self.press('<Escape>', window.focus_lastfor())
            self.assertEqual(window.view.selected().name, 'New Folder (2)')
            window.new_folder()
            self.settle()
            entry = window.focus_lastfor()
            entry.insert('end', '/x')
            self.press('<Return>', entry)
        self.use(action, save=True)
        self.warning.assert_called_once()
        self.assertEqual(sorted(os.listdir(self.documents)), ['Letters', 'My Details', 'My List', 'New Folder',
                                                              'New Folder (2)', 'New Folder (3)'])

    # --- together with the editor

    def test_open_and_save_from_the_menu(self):
        app.askopenfilename, app.asksaveasfilename = filewindow.askopenfilename, filewindow.asksaveasfilename
        self.document('a.txt', b'caf\xc3\xa9')
        app.notepad.last_folder = self.documents

        def run(action):
            def wait():
                window = next(child for child in self.window.winfo_children()
                              if isinstance(child, filewindow.FileWindow))
                if window.grab_status() is None:
                    self.window.after(50, wait)
                else:
                    action(window)
            self.window.after(50, wait)

        def open_as_ansi(window):
            self.choose(window, 'a.txt')
            window.encoding_box.set('ANSI')
            window.on_encoding(None)
            window.accept()
        run(open_as_ansi)
        app.open_file()
        self.assertEqual((self.contents(), app.ENCODING), ('caf\u00c3\u00a9', 'ANSI'))

        def save_as_unicode(window):
            self.assertEqual((window.name.get(), window.encoding_box.get()), ('a.txt', 'ANSI'))
            window.go(os.path.join(self.home, 'Desktop'))
            window.name.set('b.txt')
            window.encoding_box.set('Unicode')
            window.accept()
        self.write('hi')
        run(save_as_unicode)
        self.assertTrue(app.save_file_as())
        saved = os.path.join(self.home, 'Desktop', 'b.txt')
        self.assertEqual(self.read(saved), b'\xff\xfeh\0i\0')

        run(lambda window: window.destroy())
        self.assertFalse(app.save_file_as())
        self.assertEqual((app.FILE, app.ENCODING), (saved, 'Unicode'))

        # and the next time
        app.notepad.save_settings()
        app.notepad.last_folder = None
        app.notepad.load_settings()
        self.assertEqual(app.notepad.last_folder, os.path.dirname(saved))

    # --- names and places that are out of the ordinary

    def test_two_slashes(self):
        self.document('a.txt')
        signal.signal(signal.SIGALRM, lambda *_: self.fail('it goes on forever'))
        self.addCleanup(signal.alarm, 0)
        signal.alarm(20)

        def action(window):
            self.assertEqual(window.location, self.documents)
            for name, folder in (('//', '/'), ('/' + self.home, self.home)):
                window.name.set(name)
                window.accept()
                self.assertEqual(window.location, folder)
            window.name.set('/' + self.documents + '/a.txt')
            window.accept()
        self.assertEqual(self.use(action, initialdir='/' + self.documents), os.path.join(self.documents, 'a.txt'))

    def test_names_with_spaces_or_quotes_around_them(self):
        for name in ('a.txt', ' a.txt', 'a.txt ', '"a.txt"'):
            self.document(name)

        def pick(name, *steps):
            def action(window):
                window.type_box.current(1)
                window.on_type(None)
                self.choose(window, name)
                for step in steps:
                    step(window)
                window.accept()
            return action

        def change_filter(window):
            window.type_box.current(0)
            window.on_type(None)

        for name in (' a.txt', 'a.txt ', '"a.txt"'):
            for steps in ((), (filewindow.FileWindow.refresh,), (change_filter,)):
                self.assertEqual(self.use(pick(name, *steps)), os.path.join(self.documents, name))
        for name in (' a.txt', 'a.txt '):
            self.assertEqual(self.enter(name), os.path.join(self.documents, name))
        self.assertEqual(self.enter('  a.txt'), os.path.join(self.documents, 'a.txt'))

    def test_picked_file_is_forgotten_in_another_folder(self):
        self.document('a.txt')

        def action(window):
            self.choose(window, 'a.txt')
            window.go_up()
            window.accept()
        self.assertEqual(self.use(action), '')
        self.warning.assert_called_once()

    def test_drives_with_odd_names(self):
        mounts = ('/dev/sdb1 /media/tom/My\u00a0Disk vfat rw 0 0\n/dev/sdc1 /media/tom/a\\040b ext4 rw 0 0\n'
                  '/dev/sdd1 /media/tom/\u3000 ext4 rw 0 0\nserver:/x /net/share nfs4 rw 0 0\n')
        with mock.patch.object(filewindow, 'open', create=True, side_effect=lambda *_, **__: io.StringIO(mounts)), \
                mock.patch.object(filewindow.os, 'listdir', return_value=[]):
            self.assertEqual(mounted_drives(), ['/media/tom/My\u00a0Disk', '/media/tom/a b', '/media/tom/\u3000',
                                                '/net/share'])

    def lose_the_drive(self, *gone):
        """Let looking at some paths take forever, like on a network drive that is gone."""
        forever = threading.Event()
        self.addCleanup(forever.set)

        def wrap(module, name):
            real = getattr(module, name)

            def look(path, *arguments, **options):
                if isinstance(path, str) and path.startswith(gone):
                    if threading.current_thread() is threading.main_thread():
                        self.fail('%s would freeze Notepad' % name)
                    forever.wait(30)
                return real(path, *arguments, **options)
            patcher = mock.patch.object(module, name, look)
            patcher.start()
            self.addCleanup(patcher.stop)

        for name in ('isdir', 'isfile', 'exists', 'lexists'):
            wrap(os.path, name)
        for name in ('scandir', 'stat'):
            wrap(os, name)
        for name, value in (('PATIENCE', 0.3), ('PATIENCE_FOR_ONE', 0.2), ('no_answer', {})):
            patcher = mock.patch.object(filewindow, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_drive_that_does_not_answer(self):
        gone = os.path.join(self.folder, 'drive')
        self.lose_the_drive(gone)

        def action(window):
            self.assertEqual(window.location, self.home)  # rather than the folder used last
            window.go(gone)
            self.assertEqual(self.warning.call_count, 1)
            self.assertIn('not accessible', self.warning.call_args[0][1])
            for name in (gone, os.path.join(gone, 'a.txt'), os.path.join(gone, '*.log')):
                self.warning.reset_mock()
                window.name.set(name)
                window.accept()
                self.assertEqual(window.location, self.home)
                self.warning.assert_called_once()
        for save in (False, True):
            self.warning.reset_mock()
            self.assertEqual(self.use(action, save=save, initialdir=gone), '')

    def test_a_drive_that_goes_away_after_a_file_is_picked(self):
        path = self.document('a.txt')

        def action(window):
            self.choose(window, 'a.txt')
            self.lose_the_drive(path)
            window.accept()
            self.assertTrue(window.winfo_exists())
            self.assertIn('not accessible', self.warning.call_args[0][1])
        self.assertEqual(self.use(action), '')

    def test_links_to_a_drive_that_does_not_answer(self):
        self.document('a.txt')
        os.symlink('a.txt', os.path.join(self.documents, 'c.txt'))
        os.symlink('Letters', os.path.join(self.documents, 'More'))
        gone = [os.path.join(self.documents, name) for name in ('b1', 'b2.txt')]
        for name in gone:
            os.symlink('nowhere', name)
        self.lose_the_drive(*gone)

        def action(window):
            for view in ('List', 'Details'):
                window.shows_details.set(view)
                window.change_view()
                window.refresh()
                self.assertEqual(self.names(window), ['Letters', 'More', 'a.txt', 'c.txt'])
        self.use(action)


if __name__ == '__main__':
    unittest.main()
