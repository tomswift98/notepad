"""Checks the keyboard shortcuts, Find, Replace and Go To."""
import time
import tkinter
import unittest
from unittest import mock

from support import NO, EditorTest, app


class ShortcutTest(EditorTest):
    def test_new(self):
        for key in ('<Control-n>', '<Control-N>', '<Control-Lock-N>', '<Control-Lock-n>'):
            self.write('abc')
            self.ask.return_value = NO
            self.press(key)
            self.assertEqual(self.contents(), '')

    def test_open(self):
        self.open_dialog.return_value = self.path('a.txt', b'hello\n')
        self.press('<Control-o>')
        self.assertEqual(self.contents(), 'hello\n')

    def test_leftover_emacs_keys_do_nothing(self):
        if app.notepad.is_mac:
            self.skipTest('these keys work in every Mac app, and are not Command shortcuts')
        for key in 'dektwy':
            for name in (key, key.upper(), 'Lock-' + key.upper(), 'Lock-' + key):
                with self.subTest(name):
                    self.write('one two\nthree four', cursor='2.5')
                    self.press('<Control-%s>' % name)
                    self.assertEqual(self.contents(), 'one two\nthree four')
                    self.assertEqual(self.text.index('insert'), '2.5')

    def test_undo_still_works(self):
        self.press('<a>')
        self.press('<Control-z>')
        self.assertEqual(self.contents(), '')

    def test_bing_gets_the_whole_selection(self):
        self.write('C# & F# tips')
        self.press('<Control-a>')
        with mock.patch.object(app.webbrowser, 'open') as browser:
            self.press('<Control-b>')
        self.assertEqual(browser.call_args[0][0], 'https://www.bing.com/search?q=C%23+%26+F%23+tips')

    def test_mac_uses_the_command_key(self):
        self.window.destroy()

        class MacEditor(app.Interface):
            """The editor as it sets itself up on a Mac, run on this system."""
            @property
            def is_mac(self):
                return True

            @is_mac.setter
            def is_mac(self, _):
                pass

        self.window = tkinter.Tk()
        self.window.report_callback_exception = lambda *error: self.callback_errors.append(error[1])
        with mock.patch.object(app, 'Interface', MacEditor):
            app.notepad = app.Interface(self.window)
        self.text = app.notepad.text_area
        self.assertEqual(app.notepad.file_menu.entrycget('New', 'accelerator').strip(), 'Command-N')
        self.assertEqual(app.notepad.edit_menu.entrycget('Replace...', 'accelerator').strip(), 'Shift-Command-H')
        for key in ('<Command-n>', '<Command-s>', '<Command-f>', '<Command-H>', '<Button-2>',
                    '<Control-Button-1>'):
            self.assertTrue(self.text.bind(key), key)


class SearchTest(EditorTest):
    def dialog(self, key, **fields):
        self.press(key)
        self.settle()
        dialog = app.notepad.dialog
        for name, value in fields.items():
            field = getattr(dialog, name)
            if isinstance(value, bool):
                field.set(value)
            else:
                field.delete(0, 'end')
                field.insert(0, value)
        self.window.update()
        return dialog

    def click(self, label):
        for button in app.notepad.dialog.buttons:
            if button.cget('text') == label:
                button.invoke()
                self.window.update()
                return
        self.fail('no button called ' + label)

    def hits(self, count):
        found = []
        for _ in range(count):
            self.click('Find Next')
            found.append(self.selected()[0])
        return found

    # find

    def test_find_down_stops_at_the_end(self):
        self.write('Cat cat\ncat')
        self.dialog('<Control-f>', entry_find='cat')
        self.assertEqual(self.hits(3), ['1.0', '1.4', '2.0'])
        self.info.assert_not_called()
        self.click('Find Next')
        self.assertEqual(self.info.call_args[0], ('Notepad', 'Cannot find "cat"'))
        self.assertEqual(self.selected(), ['2.0', '2.3'])

    def test_find_up_stops_at_the_start(self):
        self.write('cat cat cat', cursor='1.6')  # inside the second word, which must not count
        self.dialog('<Control-f>', entry_find='cat', direction_up=True)
        self.assertEqual(self.hits(1), ['1.0'])
        self.click('Find Next')
        self.info.assert_called_once()

    def test_replace_an_emoji_and_nothing_else(self):
        car, wide = '\U0001f697', '\U0001d400'
        for text, search, replacement in (('%s car 200\n%s fuel 60\n' % (car, car), car + ' ', 'Auto '),
                                          ('%s%s\nab%sb' % (car, car, car), car, ''),
                                          ('x%sy%s\nz' % (car, wide), wide, car + wide),
                                          ('a%sb%sb' % (car, car), car + 'b', 'a')):
            for match_case in (False, True):
                with self.subTest(text, match_case=match_case):
                    self.write(text)
                    self.dialog('<Control-h>', entry_find=search, entry_replace=replacement, match_case=match_case)
                    self.click('Replace All')
                    self.assertEqual(self.contents(), text.replace(search, replacement))
                    self.text.edit_undo()
                    self.assertEqual(self.contents(), text)

    def test_find_selects_a_whole_emoji(self):
        for up in (False, True):
            self.write('a\U0001f697b', cursor='end' if up else '1.0')
            self.dialog('<Control-f>', entry_find='\U0001f697', direction_up=up)
            self.click('Find Next')
            self.assertEqual(self.text.get('sel.first', 'sel.last'), '\U0001f697')

    def test_find_survives_emoji(self):
        # Tk's own case-insensitive search crashes the whole program here
        for up in (False, True):
            with self.subTest(up=up):
                self.write('\U0001f600 there \U0001f600 THERE \U0001f600', cursor='end' if up else '1.0')
                self.dialog('<Control-f>', entry_find='there', direction_up=up)
                found = []
                for _ in range(2):
                    self.click('Find Next')
                    found.append(self.text.get('sel.first', 'sel.last'))
                self.assertEqual(found, ['THERE', 'there'] if up else ['there', 'THERE'])

    def test_match_case(self):
        self.write('Cat CAT cat')
        self.dialog('<Control-f>', entry_find='cat', match_case=True)
        self.assertEqual(self.hits(1), ['1.8'])

    def test_f3_repeats_the_search_with_its_options(self):
        self.write('cat CAT cat')
        self.dialog('<Control-f>', entry_find='cat', match_case=True)
        self.assertEqual(self.hits(1), ['1.0'])
        self.press('<F3>')
        self.assertEqual(self.selected(), ['1.8', '1.11'])
        app.notepad.search_up = True
        self.press('<F3>')
        self.assertEqual(self.selected(), ['1.0', '1.3'])

    def test_f3_opens_find_when_there_is_no_search_yet(self):
        self.press('<F3>')
        self.assertIsInstance(app.notepad.dialog, app.FindWindow)

    def test_enter_searches_and_escape_closes(self):
        self.write('cat cat')
        dialog = self.dialog('<Control-f>', entry_find='cat')
        self.press('<Return>', dialog.entry_find)
        self.press('<Return>', dialog.entry_find)
        self.assertEqual(self.selected(), ['1.4', '1.7'])
        self.press('<Escape>', dialog.entry_find)
        self.assertFalse(dialog.winfo_exists())

    def test_nothing_to_search_for(self):
        dialog = self.dialog('<Control-f>')
        self.assertEqual(str(dialog.main_button.cget('state')), 'disabled')
        dialog.entry_find.insert(0, 'x')
        self.assertEqual(str(dialog.main_button.cget('state')), 'normal')

    def test_typing_in_the_search_box_keeps_the_match_selected(self):
        self.write('cat')
        dialog = self.dialog('<Control-f>', entry_find='cat')
        self.hits(1)
        dialog.entry_find.selection_range(0, 'end')
        self.window.update()
        self.assertEqual(self.selected(), ['1.0', '1.3'])

    def test_find_does_not_break_typing(self):
        self.dialog('<Control-f>')
        for letter in 'Button':
            self.press('<KeyPress-%s>' % letter)
        self.assertEqual(self.contents(), 'Button')

    def test_one_dialog_at_a_time_and_it_remembers(self):
        self.write('cat')
        first = self.dialog('<Control-f>', entry_find='cat')
        self.hits(1)
        self.press('<Control-f>')
        self.settle()
        self.assertIs(app.notepad.dialog, first)
        self.press('<Control-h>')
        self.assertFalse(first.winfo_exists())
        self.assertEqual(app.notepad.dialog.entry_find.get(), 'cat')

    # replace

    def test_replace_one_at_a_time(self):
        self.write('Cat cat cat')
        self.dialog('<Control-h>', entry_find='cat', entry_replace='dog')
        self.click('Replace')
        self.assertEqual(self.contents(), 'Cat cat cat')  # nothing was selected yet, so only find
        self.click('Replace')
        self.assertEqual(self.contents(), 'dog cat cat')
        self.assertEqual(self.selected(), ['1.4', '1.7'])
        self.press('<Control-z>')
        self.assertEqual(self.contents(), 'Cat cat cat')

    def test_replace_leaves_other_selections_alone(self):
        self.write('bird cat')
        self.text.tag_add('sel', '1.0', '1.4')
        self.dialog('<Control-h>', entry_find='cat', entry_replace='dog')
        self.click('Replace')
        self.assertEqual(self.contents(), 'bird cat')
        self.assertEqual(self.selected(), ['1.5', '1.8'])

    def test_replace_all(self):
        cases = [
            ('Cat cat\nconcat', 'cat', 'dog', False, 'dog dog\ncondog'),
            ('Cat cat', 'cat', 'dog', True, 'Cat dog'),
            ('a a a', 'a', 'aa', False, 'aa aa aa'),
            ('aaaa', 'aa', 'a', False, 'aa'),
            ('one, two', ', ', '', False, 'onetwo'),
            ('\U0001f600x\U0001f600x', 'x', '\U0001f600', False, '\U0001f600' * 4),
            ('-exact a.c abc', 'a.c', '-end', False, '-exact -end abc'),
        ]
        for before, find, replacement, match_case, after in cases:
            with self.subTest(before):
                self.write(before, cursor='end')
                self.dialog('<Control-h>', entry_find=find, entry_replace=replacement, match_case=match_case)
                self.click('Replace All')
                self.assertEqual(self.contents(), after)
                self.press('<Control-z>')
                self.assertEqual(self.contents(), before)
        self.info.assert_not_called()

    def test_replace_all_reports_no_match(self):
        self.write('cat')
        self.dialog('<Control-h>', entry_find='zebra')
        self.click('Replace All')
        self.info.assert_called_once()
        self.assertTrue(app.notepad.dialog.winfo_exists())

    def test_replace_all_is_quick_in_a_big_file(self):
        self.write('the cat and the dog\n' * 20000)
        self.dialog('<Control-h>', entry_find='the', entry_replace='a')
        start = time.time()
        self.click('Replace All')
        self.assertLess(time.time() - start, 20)
        self.assertEqual(self.contents(), 'a cat and a dog\n' * 20000)

    # go to

    def go_to(self, line):
        dialog = self.dialog('<Control-g>', entry_line=line)
        self.press('<Return>', dialog.entry_line)
        return dialog

    def test_go_to(self):
        self.write('a\nb\nc')
        dialog = self.go_to('3')
        self.assertEqual(self.text.index('insert'), '3.0')
        self.assertFalse(dialog.winfo_exists())

    def test_go_to_rejects_bad_lines(self):
        self.write('a\nb\nc', cursor='2.0')
        for line in ('', 'abc', '0', '-1', '4', '2.5'):
            with self.subTest(line):
                self.info.reset_mock()
                dialog = self.go_to(line)
                self.assertIn('from 1 to 3', self.info.call_args[0][1])
                self.assertTrue(dialog.winfo_exists())
                self.assertEqual(self.text.index('insert'), '2.0')


if __name__ == '__main__':
    unittest.main()
