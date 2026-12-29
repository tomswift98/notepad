"""Checks the selection, pasting, the status bar, the Font window, .LOG files and starting up."""
import json
import os
import subprocess
import sys
import tkinter
import unittest
from unittest import mock

from support import REPO, EditorTest, app

import filewindow


class ClassicLookTest(EditorTest):
    """Windows and Mac draw most of this themselves."""

    def skip_unless_linux(self):
        if not app.look.is_x11(self.window):
            self.skipTest('the system draws its own')

    def test_colors(self):
        self.skip_unless_linux()
        self.assertEqual(self.text.tag_cget('highlight', 'background'), app.look.BLUE)
        self.assertEqual(self.text.cget('background'), 'white')
        self.assertEqual(int(str(self.text.cget('highlightthickness'))), 0)
        self.assertEqual(str(app.notepad.file_menu.cget('activebackground')), app.look.BLUE)

    def test_scroll_bars(self):
        self.skip_unless_linux()
        bar = app.notepad.scroll_bar_y
        width = max(17, app.look.pixels(self.window, 17))
        self.assertAlmostEqual(bar.winfo_width(), width, delta=1)
        self.assertEqual(app.notepad.scroll_bar_x.winfo_height(), bar.winfo_width())
        self.assertTrue(bar.cget('style').startswith('Idle'))  # no slider, because everything fits
        self.text.insert('1.0', 'line\n' * 500)
        self.window.update()
        self.assertEqual(bar.cget('style'), '')
        self.assertAlmostEqual(bar.winfo_width(), width, delta=1)

    def test_dividing_lines_in_menus_are_half_as_tall_as_labels(self):
        self.skip_unless_linux()
        for menu in (app.notepad.file_menu, app.notepad.edit_menu, app.notepad.help_menu, app.notepad.context_menu):
            menu.update_idletasks()
            tops = [menu.yposition(i) for i in range(menu.index('end') + 1)]
            heights = {menu.type(i): below - top for i, (top, below) in enumerate(zip(tops, tops[1:]))}
            self.assertLessEqual(heights['separator'], heights['command'] * 0.6)
            self.assertGreaterEqual(heights['separator'], 5)

    def test_labels_of_menus_stay_the_same(self):
        self.assertEqual(app.notepad.edit_menu.entrycget('Go To...', 'label'), 'Go To...')

    def test_menus_keep_labels_off_the_border(self):
        self.skip_unless_linux()
        for menu in (app.notepad.file_menu, app.notepad.format_menu, app.notepad.context_menu):
            last = menu.index('end')
            self.assertEqual([menu.entrycget(i, 'state') for i in (0, last)], ['disabled', 'disabled'])
            self.assertLessEqual(menu.yposition(1) - menu.yposition(0), 6)

    def test_alt_keys(self):
        if app.notepad.is_mac:
            self.skipTest('a Mac has none')
        self.text.insert('1.0', 'one two One')
        app.notepad.show_find_replace()
        self.settle()
        dialog = app.notepad.dialog
        self.press('<Alt-n>', dialog.entry_find)
        dialog.entry_find.insert(0, 'one')
        self.press('<Alt-p>', dialog.entry_find)
        self.assertEqual(dialog.focus_get(), dialog.entry_replace)
        dialog.entry_replace.insert(0, 'six')
        self.press('<Alt-C>', dialog.entry_replace)  # with Caps Lock on
        self.assertTrue(dialog.match_case.get())
        self.press('<Alt-a>', dialog.entry_replace)
        self.assertEqual(self.contents(), 'six two One')
        self.assertEqual(dialog.entry_find.get(), 'one')  # nothing was typed

    def test_alt_keys_are_different_within_a_window(self):
        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        for show in (app.notepad.show_find, app.notepad.show_find_replace, app.notepad.show_goto,
                     app.notepad.show_page_setup, app.notepad.show_print):
            show()
            letters = []
            for widget in widgets(app.notepad.dialog):
                if 'underline' in widget.keys() and 'text' in widget.keys():
                    position = int(str(widget.cget('underline')))
                    if position >= 0:
                        letters.append(widget.cget('text')[position].lower())
            self.assertEqual(len(letters), len(set(letters)), letters)
            self.assertTrue(letters or app.notepad.is_mac)

    def test_resize_grip(self):
        if app.notepad.is_mac:
            self.skipTest('a Mac has none')
        corner, end = app.notepad.grips
        self.assertEqual((corner.winfo_ismapped(), end.winfo_ismapped()), (1, 0))
        app.notepad.thisViewMenu.invoke('Status Bar')
        self.window.update()
        self.assertEqual((corner.winfo_ismapped(), end.winfo_ismapped()), (0, 1))
        app.notepad.format_menu.invoke('Word Wrap')
        self.window.update()
        self.assertEqual((corner.winfo_ismapped(), end.winfo_ismapped()), (0, 0))

    def test_default_font(self):
        self.assertEqual(app.notepad.fnt.cget('family'), app.look.default_font_family(self.window))
        for installed, expected in ((['Menlo', 'Lucida Console'], 'Lucida Console'), (['Other'], 'Courier New')):
            with mock.patch.object(app.look.font, 'families', return_value=installed):
                self.assertEqual(app.look.default_font_family(self.window), expected)

    def test_windows_open_over_notepad(self):
        self.window.geometry('500x300+80+90')
        self.window.update()
        for show in (app.notepad.show_find, app.notepad.show_find_replace, app.notepad.show_goto,
                     app.notepad.show_page_setup, app.notepad.show_print):
            show()
            self.window.update()
            dialog = app.notepad.dialog
            self.assertEqual(dialog.state(), 'normal')
            self.assertGreater(dialog.winfo_rootx(), self.window.winfo_rootx())
            self.assertGreater(dialog.winfo_rooty(), self.window.winfo_rooty())
            dialog.quit()

    def test_windows_stay_on_the_screen(self):
        width, height = self.window.winfo_screenwidth(), self.window.winfo_screenheight()
        self.window.geometry('400x300+%d+%d' % (width - 200, height - 200))
        self.window.update()
        app.notepad.show_page_setup()
        self.window.update()
        dialog = app.notepad.dialog
        self.assertLessEqual(dialog.winfo_rootx() + dialog.winfo_width(), width)
        self.assertLessEqual(dialog.winfo_rooty() + dialog.winfo_height(), height)


class MessageBoxTest(EditorTest):
    def test_linux_draws_them_in_the_normal_font(self):
        if self.window.tk.call('tk', 'windowingsystem') != 'x11':
            self.skipTest('the system draws its own')
        self.window.tk.eval('option add *Dialog.msg.font TkCaptionFont widgetDefault')  # as Tk does
        box = app.Frame(self.window, class_='Dialog')
        label = app.Label(box, name='msg')
        self.assertEqual(str(label.cget('font')), 'TkDefaultFont')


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
        return app.notepad.position.cget('text').strip()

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

    def test_status_bar_shows_the_line_endings(self):
        def shown():
            self.window.update()
            return app.notepad.line_ending.cget('text').strip()
        system = 'Windows (CRLF)' if os.name == 'nt' else 'Unix (LF)'
        self.assertEqual(shown(), system)
        for data, text in ((b'a\r\nb\r\n', 'Windows (CRLF)'), (b'a\nb\n', 'Unix (LF)'), (b'a\rb\r', 'Macintosh (CR)'),
                           (b'a', system), (b'a\nb\r\nc\r\n', 'Mixed (mostly CRLF)')):
            self.open(self.path('a.txt', data))
            self.assertEqual(shown(), text)
        self.text.delete('1.0', '2.0')
        app.save_file()
        self.assertEqual(shown(), 'Windows (CRLF)')
        app.new_file()
        self.assertEqual(shown(), system)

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


class LayoutTest(EditorTest):
    """Find, Replace and Go To are laid out in the units of Windows, which have to fit every font."""

    def test_nothing_is_cut_off(self):
        default = app.font.nametofont('TkDefaultFont', self.window)
        # A Mac always uses 13 for its windows. Its round buttons do not shrink with smaller letters.
        for size in (default.cget('size'), 9, 10, 14) + (() if app.notepad.is_mac else (8,)):
            default.config(size=size)
            for show in (app.notepad.show_find, app.notepad.show_find_replace, app.notepad.show_goto):
                show()
                dialog = app.notepad.dialog
                self.settle()
                for widget in dialog.winfo_children():
                    with self.subTest(size=size, window=dialog.title(), widget=str(widget)):
                        self.assertLessEqual(widget.winfo_x() + widget.winfo_width(), dialog.winfo_width())
                        self.assertLessEqual(widget.winfo_y() + widget.winfo_height(), dialog.winfo_height())
                        if widget.winfo_class() in ('Label', 'Checkbutton', 'Radiobutton'):
                            self.assertLessEqual(widget.winfo_reqwidth(), widget.winfo_width())
                        elif widget.winfo_class() == 'TButton':
                            text = default.measure(widget.cget('text'))
                            self.assertLess(text + 6, widget.winfo_width())

    def test_buttons_line_up(self):
        app.notepad.show_goto()
        self.settle()
        dialog = app.notepad.dialog
        cancel = next(widget for widget in dialog.winfo_children()
                      if widget.winfo_class() == 'TButton' and widget.cget('text') == 'Cancel')
        self.assertAlmostEqual(cancel.winfo_x() + cancel.winfo_width(),
                               dialog.entry_line.winfo_x() + dialog.entry_line.winfo_width(), delta=1)
        app.notepad.show_find_replace()
        self.settle()
        buttons = app.notepad.dialog.buttons
        shapes = {(button.winfo_x(), button.winfo_width(), button.winfo_height()) for button in buttons}
        self.assertEqual(len(shapes), 1)


SCALE_SCRIPT = """
import json, sys, tkinter
from tkinter import font
import filewindow, look, notepad, settings
settings.PATH = sys.argv[1]
window = tkinter.Tk()
default = font.nametofont('TkDefaultFont')
if int(sys.argv[2]):
    default.config(size=int(sys.argv[2]))
look.follow_desktop_scale(window)
notepad.notepad = editor = notepad.Interface(window)
window.update()
files = filewindow.FileWindow(window, save=False)
found = {'width': files.winfo_reqwidth(), 'icon': files.images['folder'].width(), 'row': files.view.row_height,
         'line': default.metrics('linespace')}
files.destroy()
editor.show_find()
window.update()
found['too small'] = [(str(widget), widget.winfo_reqwidth(), widget.winfo_width())
                      for widget in editor.dialog.winfo_children()
                      if widget.winfo_class() in ('Label', 'Checkbutton', 'Radiobutton')
                      and widget.winfo_reqwidth() > widget.winfo_width()]
print(json.dumps(found))
"""


class ScaleTest(EditorTest):
    """On Linux, the desktop says how much to enlarge everything."""

    def setUp(self):
        super().setUp()
        if not app.look.is_x11(self.window):
            self.skipTest('Windows and Mac see to this themselves')

    def start(self, dots, size=None):
        """Start Notepad on a desktop with this scale, and return what it looks like.

        It has to be a new program with a real setting, because Tk leaves the size of letters to a library that reads
        the setting itself, and only once."""
        with open(self.path('scale'), 'w') as f:
            f.write('Xft.dpi: %d\n' % dots)
        env = dict(os.environ, XENVIRONMENT=self.path('scale'), PYTHONPATH=REPO)  # goes before that of the desktop
        result = subprocess.run([sys.executable, '-c', SCALE_SCRIPT, self.path('settings.json'), str(size or 0)],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        return json.loads(result.stdout.decode())

    def test_everything_grows(self):
        found = {}
        for dots, icon in ((96, 16), (120, 16), (144, 16), (192, 32), (288, 48)):
            found[dots] = self.start(dots)
            self.assertEqual(found[dots]['icon'], icon)
            self.assertGreaterEqual(found[dots]['row'], found[dots]['line'])
            self.assertEqual(found[dots]['too small'], [], dots)
        self.assertAlmostEqual(found[192]['width'] / found[96]['width'], 2, delta=0.25)

    def test_fonts_in_pixels_grow_too(self):
        small, large = (self.start(dots, size=-12) for dots in (96, 192))
        self.assertAlmostEqual(large['line'] / small['line'], 2, delta=0.2)
        self.assertEqual(large['too small'], [])

    def test_reads_the_scale_of_the_desktop(self):
        with mock.patch.object(app.look.ctypes, 'CDLL') as library:
            for value, dots in ((b'192', 192), (b'96.5', 96.5), (None, None), (b'x', None), (b'-1', None),
                                (b'9999', None)):
                library.return_value.XGetDefault.return_value = value
                self.assertEqual(app.look.desktop_dots_per_inch(), dots)
            library.side_effect = OSError
            self.assertIsNone(app.look.desktop_dots_per_inch())

    def test_nothing_changes_without_a_setting(self):
        before = self.window.winfo_fpixels('1i')
        with mock.patch.object(app.look, 'desktop_dots_per_inch', return_value=None):
            app.look.follow_desktop_scale(self.window)
        self.assertEqual(self.window.winfo_fpixels('1i'), before)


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
        for size in ('', '0', '1001', '4872'):
            self.font_info.reset_mock()
            self.assertFalse(self.choose(lambda dialog: (self.type_size(dialog, size), dialog.ok())))
            self.font_info.assert_called_once()

    def test_enter_accepts_and_escape_cancels(self):
        self.assertTrue(self.choose(lambda dialog: self.press('<Return>', dialog.entry_size)))
        self.assertFalse(self.choose(lambda dialog: self.press('<Escape>', dialog.entry_size)))

    def test_style_box_cannot_be_changed_except_with_the_arrow_keys(self):
        def action(dialog):
            for key in ('x', '<BackSpace>'):
                self.press(key, dialog.entry_format)
            self.assertEqual(dialog.var_format.get(), 'Regular')
            for key, style in (('<Down>', 'Italic'), ('<Down>', 'Bold'), ('<Up>', 'Italic'), ('<Up>', 'Regular'),
                               ('<Up>', 'Regular'), ('<Down>', 'Italic')):
                self.press(key, dialog.entry_format)
                self.assertEqual(dialog.entry_format.get(), style)
            dialog.ok()
        self.assertEqual(self.choose(action)['slant'], 'italic')

    def test_offers_the_sizes_of_windows(self):
        sizes = []
        self.choose(lambda dialog: sizes.extend(dialog.list_size.get(0, 'end')))
        self.assertEqual([int(size) for size in sizes], [8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72])

    def test_large_sample_does_not_change_the_window(self):
        def action(dialog):
            size = dialog.winfo_width(), dialog.winfo_height()
            self.type_size(dialog, '72')
            self.settle()
            self.assertEqual((dialog.winfo_width(), dialog.winfo_height()), size)
        self.choose(action)

    def test_sample_ignores_an_enormous_size(self):
        # on Linux, Tk ends the whole program for one
        def action(dialog):
            self.type_size(dialog, '48')
            dialog.entry_size.insert('end', '72')
            sizes.append(dialog.preview_font.cget('size'))
        sizes = []
        self.choose(action)
        self.assertLess(sizes[0], 1001)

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

    def test_every_image_is_there(self):
        # a missing one is not an error, because Notepad then uses the icons of Tk
        if self.window.tk.call('tk', 'windowingsystem') == 'x11':
            for name in ('information', 'warning', 'error'):
                self.assertEqual(self.window.tk.call('::tk::icons::' + name, 'cget', '-data'), '', name)
        for name in ('notepad.ico', 'transparent.ico', 'file-icons.png'):
            self.assertTrue(os.path.isfile(os.path.join(app.look.IMAGES, name)), name)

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


class AboutTest(EditorTest):
    def test_about_shows_the_version(self):
        with open(self.path('VERSION'), 'w') as f:
            f.write('1.3\n')
        with mock.patch.object(app, '__file__', self.path('notepad.py')):
            app.show_about()
            self.assertEqual(self.info.call_args[0][1].splitlines(),
                             ['Microsoft Windows', 'Version 1.3', '(c) 1983 Microsoft Corporation'])
            os.remove(self.path('VERSION'))
            self.assertEqual(app.version(), 'unknown')

    def test_a_copy_of_the_repository_asks_git(self):
        os.mkdir(self.path('.git'))
        with mock.patch.object(app, '__file__', self.path('notepad.py')):
            with mock.patch.object(app.subprocess, 'run') as run:
                run.return_value.stdout = b'v1.2.5-4-gead76d4\n'
                self.assertEqual(app.version(), '1.2.5-4-gead76d4')
                run.side_effect = FileNotFoundError  # git is not installed
                self.assertEqual(app.version(), 'unknown')
            self.assertEqual(app.version(), 'unknown')  # not a real repository, so git gives an error


if __name__ == '__main__':
    unittest.main()
