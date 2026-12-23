"""Checks the Open and Save As windows that are used on Linux."""
import os
import unittest
from unittest import mock

import filewindow
from support import EditorTest, app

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
        def run():
            window = next(child for child in self.window.winfo_children()
                          if isinstance(child, filewindow.FileWindow))
            if window.grab_status() is None:
                self.window.after(50, run)
                return
            self.settle()
            try:
                action(window)
                self.window.update()
            finally:
                if window.winfo_exists():
                    window.destroy()

        self.window.after(50, run)
        ask = filewindow.asksaveasfilename if save else filewindow.askopenfilename
        defaults = dict(parent=self.window, initialdir=self.documents, filetypes=TYPES, defaultextension='.txt')
        return ask(**dict(defaults, **options))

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
            window.name.set('b')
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


if __name__ == '__main__':
    unittest.main()
