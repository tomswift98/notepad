"""Checks the selection, pasting, the status bar, the Font window, .LOG files and starting up."""
import os
import subprocess
import sys
import unittest
from unittest import mock

from support import REPO, EditorTest, app


class EditingTest(EditorTest):
    def highlighted(self):
        self.window.update()
        ranges = [str(index) for index in self.text.tag_ranges('highlight')]
        return [self.text.get(*ranges[i:i + 2]) for i in range(0, len(ranges), 2)]

    def test_highlight_covers_only_the_text(self):
        self.write('short\n\na longer line\nlast')
        self.press('<Control-a>')
        self.assertEqual(self.highlighted(), ['short', 'a longer line', 'last'])
        self.press('<Right>')
        self.assertEqual(self.highlighted(), [])

    def test_highlight_stops_where_word_wrap_breaks_a_line(self):
        app.notepad.format_menu.invoke('Word Wrap')
        self.write('some words ' * 40)
        self.press('<Control-a>')
        pieces = self.highlighted()
        self.assertGreater(len(pieces), 2)
        for piece in pieces[:-1]:
            self.assertEqual(piece, piece.strip())

    def test_highlight_follows_the_window_when_scrolling(self):
        self.write('\n'.join('line %d' % i for i in range(5000)))
        self.press('<Control-a>')
        self.assertIn('line 0', self.highlighted())
        self.text.see('4000.0')
        self.window.update()
        self.assertIn('line 3999', self.highlighted())
        self.assertLess(len(self.highlighted()), 100)

    def test_highlight_of_part_of_the_text(self):
        self.write('abcdef\nghijkl')
        self.text.tag_add('sel', '1.2', '2.3')
        self.assertEqual(self.highlighted(), ['cdef', 'ghi'])

    def test_copy_keeps_the_line_breaks(self):
        self.write('a\n\nb\n')
        self.press('<Control-a>')
        app.notepad.copy()
        self.window.update()
        self.assertEqual(self.window.clipboard_get(), 'a\n\nb\n')
        self.assertEqual(self.window.selection_get(), 'a\n\nb\n')

    def test_paste_replaces_the_selection(self):
        self.window.clipboard_clear()
        self.window.clipboard_append('NEW')
        for paste in (app.notepad.paste, lambda: self.press('<Control-v>')):
            self.write('one old two')
            self.text.tag_add('sel', '1.4', '1.7')
            self.text.mark_set('insert', '1.7')
            paste()
            self.window.update()
            self.assertEqual(self.contents(), 'one NEW two')
            self.press('<Control-z>')
            self.assertEqual(self.contents(), 'one old two')

    def test_paste_with_an_empty_clipboard_changes_nothing(self):
        self.window.clipboard_clear()
        self.write('abc')
        self.press('<Control-a>')
        self.press('<Control-v>')
        self.assertEqual(self.contents(), 'abc')

    def test_time_and_date_replaces_the_selection(self):
        self.write('abc')
        self.press('<Control-a>')
        self.press('<F5>')
        self.assertRegex(self.contents(), r'^\d\d:\d\d [AP]M \d\d/\d\d/\d{4}$')

    def test_right_click_menu_survives_a_click(self):
        # Destroying it while it was open left the menus at the top stuck
        menu = app.notepad.context_menu
        self.write('abc')
        with mock.patch.object(menu, 'tk_popup') as popup:
            self.text.event_generate('<Button-3>', x=5, y=5)
        popup.assert_called_once()
        self.assertEqual(menu.entrycget('Copy', 'state'), 'disabled')
        self.text.event_generate('<Button-1>', x=5, y=5)
        self.text.event_generate('<ButtonRelease-1>', x=5, y=5)
        self.window.update()
        self.assertTrue(menu.winfo_exists())
        self.assertIs(app.notepad.context_menu, menu)

    # status bar

    def position(self):
        self.window.update()
        return app.notepad.status_bar.cget('text').strip()

    def test_status_bar_follows_the_cursor(self):
        self.write('abc\ndef')
        self.press('<Right>')
        self.assertEqual(self.position(), 'Ln 1, Col 2')
        self.press('<Down>')
        self.assertEqual(self.position(), 'Ln 2, Col 2')
        self.press('<x>')
        self.assertEqual(self.position(), 'Ln 2, Col 3')
        app.notepad.undo()
        self.assertEqual(self.position(), 'Ln 2, Col 2')
        x, y, _, height = self.text.bbox('1.3')
        self.text.event_generate('<Button-1>', x=x, y=y + height // 2)
        self.assertEqual(self.position(), 'Ln 1, Col 4')

    def test_status_bar_does_not_cover_the_scroll_bar(self):
        for _ in range(3):
            app.notepad.thisViewMenu.invoke('Status Bar')
        self.assertEqual(app.notepad.scroll_bar_x.grid_info()['row'], 1)
        self.assertEqual(app.notepad.status_bar.grid_info()['row'], 2)

    # opening

    def test_opened_file_starts_at_the_top(self):
        self.open(self.path('a.txt', b'line\n' * 500))
        self.assertEqual(self.position(), 'Ln 1, Col 1')
        self.assertEqual(self.text.index('@0,0'), '1.0')

    def test_log_files_get_a_new_entry(self):
        stamp = r'\d\d:\d\d [AP]M \d\d/\d\d/\d{4}\n$'
        for data, start in ((b'.LOG', r'^\.LOG\n'), (b'.LOG\n', r'^\.LOG\n'), (b'.LOG\nold', r'^\.LOG\nold\n')):
            with self.subTest(data):
                app.notepad.mark_saved()
                self.open(self.path('a.log', data))
                self.assertRegex(self.contents(), start + stamp)
                self.assertEqual(self.text.index('insert'), self.text.index('end-1c'))
        app.notepad.mark_saved()
        self.open(self.path('b.txt', b'.logical notes'))
        self.assertEqual(self.contents(), '.logical notes')


class FontTest(EditorTest):
    def setUp(self):
        super().setUp()
        self.font_info = self.patch(app.fontpicker.messagebox, 'showinfo')
        self.family = app.notepad.fnt.actual('family')

    def choose(self, action, **font):
        """Open the Font window, do something in it, and return the chosen font."""
        def run():
            dialog = next((child for child in self.window.winfo_children()
                           if isinstance(child, app.fontpicker.FontChooser)), None)
            if dialog is None or not dialog.list_format.winfo_viewable():
                self.window.after(50, run)
                return
            try:
                action(dialog)
                self.window.update()
            finally:
                if dialog.winfo_exists():
                    dialog.quit()

        self.window.after(50, run)
        options = dict(family=self.family, size=10, weight='normal', slant='roman')
        options.update(font)
        return app.fontpicker.ask_font(**options)

    def test_shows_the_current_style(self):
        shown = []
        for weight, slant, style in (('normal', 'roman', 'Regular'), ('normal', 'italic', 'Italic'),
                                     ('bold', 'roman', 'Bold'), ('bold', 'italic', 'Bold Italic')):
            font = self.choose(lambda dialog: (shown.append(dialog.entry_format.get()), dialog.ok()),
                               weight=weight, slant=slant)
            self.assertEqual(shown[-1], style)
            self.assertEqual((font['weight'], font['slant']), (weight, slant))

    def test_choosing_a_style(self):
        def action(dialog):
            dialog.list_format.selection_clear(0, 'end')
            dialog.list_format.selection_set(3)
            dialog.list_format.event_generate('<<ListboxSelect>>')
            dialog.ok()
        font = self.choose(action)
        self.assertEqual((font['weight'], font['slant']), ('bold', 'italic'))

    @staticmethod
    def type_size(dialog, size):
        dialog.entry_size.delete(0, 'end')
        dialog.entry_size.insert(0, size)

    def test_typed_size_is_used(self):
        for size in (12, 33):
            font = self.choose(lambda dialog: (self.type_size(dialog, str(size)), dialog.ok()))
            self.assertEqual(font['size'], size)

    def test_bad_size_is_refused(self):
        for size in ('', '0'):
            self.font_info.reset_mock()
            self.assertFalse(self.choose(lambda dialog: (self.type_size(dialog, size), dialog.ok())))
            self.font_info.assert_called_once()

    def test_enter_accepts_and_escape_cancels(self):
        self.assertTrue(self.choose(lambda dialog: self.press('<Return>', dialog.entry_size)))
        self.assertFalse(self.choose(lambda dialog: self.press('<Escape>', dialog.entry_size)))

    def test_arrow_keys_stop_at_the_ends(self):
        def action(dialog):
            for entry, listbox in ((dialog.entry_family, dialog.list_family), (dialog.entry_size, dialog.list_size)):
                for key, end in (('<Down>', listbox.size() - 1), ('<Up>', 0)):
                    listbox.selection_clear(0, 'end')
                    listbox.selection_set(end)
                    self.press(key, entry)
                    self.assertEqual(listbox.curselection(), (end,))
        self.choose(action)


class StartTest(EditorTest):
    def test_has_an_icon(self):
        if os.name != 'nt':
            self.assertEqual([icon.width() for icon in app.notepad.icons], [256, 48])

    def test_menu_letters(self):
        menu = app.notepad.menu_bar
        letters = {}
        for i in range(menu.index('end') + 1):
            if menu.type(i) == 'cascade':
                label = menu.entrycget(i, 'label')
                letters[label] = label[int(menu.entrycget(i, 'underline'))]
        self.assertEqual(letters, {'File': 'F', 'Edit': 'E', 'Format': 'o', 'View': 'V', 'Help': 'H'})

    def test_save_as_suggests_a_usable_name(self):
        self.save_dialog.return_value = ''
        app.save_file_as()
        self.assertEqual(self.save_dialog.call_args[1]['initialfile'], 'Untitled.txt')
        self.open(self.path('a.txt', b''))
        app.save_file_as()
        self.assertEqual(self.save_dialog.call_args[1]['initialfile'], 'a.txt')

    def test_starts_without_a_language_and_without_warnings(self):
        env = dict(os.environ, LC_ALL='C', PYTHONPATH=REPO, PYTHONDONTWRITEBYTECODE='1')
        env.pop('LANG', None)
        result = subprocess.run([sys.executable, '-W', 'error', '-c', 'import notepad'], env=env,
                                cwd=self.folder, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.stderr, '')


if __name__ == '__main__':
    unittest.main()
