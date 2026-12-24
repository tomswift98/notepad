"""Checks the Markdown window that opens with Ctrl+M."""
import time
import unittest

from support import EditorTest, app

import mdview

POST = '# A *trip*\n\n1. one\n2. two\n\n| a | b |\n|---|--:|\n| c | d |\n\n![photo](photo.jpg)\n'


class ReadingTest(unittest.TestCase):
    def blocks(self, text):
        return [(''.join('>' if place == 'quote' else '-' for place in block.path) + ''.join(block.marker or []),
                 block.kind, block.content) for block in mdview.read_document(text)[0]]

    def pieces(self, text):
        return [(piece[0], ' '.join(piece[1])) for piece in mdview.read_pieces(text)]

    def test_headings(self):
        blocks = mdview.read_document('# One\n### Three ###\nTwo\n---\n#hashtag\n')[0]
        self.assertEqual([(block.kind, block.content, block.level) for block in blocks],
                         [('heading', 'One', 1), ('heading', 'Three', 3), ('heading', 'Two', 2),
                          ('text', '#hashtag', 0)])

    def test_lists_count_and_nest(self):
        self.assertEqual(self.blocks('3. a\n3. b\n   - c\n\n     more\n3. d'),
                         [('-3.', 'text', 'a'), ('-4.', 'text', 'b'), ('--\u2022', 'text', 'c'),
                          ('--', 'text', 'more'), ('-5.', 'text', 'd')])

    def test_a_number_in_a_paragraph_does_not_start_a_list(self):
        self.assertEqual(self.blocks('It was in\n1986. A great year.'), [('', 'text', 'It was in\n1986. A great year.')])

    def test_tables(self):
        block, = mdview.read_document('a | b | c\n:-- | :-: | --:\n1 | 2 \\| 3\n1|2|3|4')[0]
        self.assertEqual(block.columns, ['left', 'center', 'right'])
        self.assertEqual(block.content, [['a', 'b', 'c'], ['1', '2 | 3', ''], ['1', '2', '3']])

    def test_code_quotes_and_lines(self):
        self.assertEqual(self.blocks('```py\n# a\n\n- b\n```\n> x\n> > y\n\n* * *\n    indented'),
                         [('', 'code', '# a\n\n- b'), ('>', 'text', 'x'), ('>>', 'text', 'y'), ('', 'rule', None),
                          ('', 'code', 'indented')])

    def test_top_of_a_blog_post(self):
        self.assertEqual(self.blocks('---\ntitle: x\n---\n\ntext')[0], ('', 'code', 'title: x'))

    def test_emphasis(self):
        self.assertEqual(self.pieces('*a* __b__ ***c*** ~~d~~ `*e*`'),
                         [('a', 'italic'), (' ', ''), ('b', 'bold'), (' ', ''), ('c', 'bold italic'), (' ', ''),
                          ('d', 'strike'), (' ', ''), ('*e*', 'code')])
        self.assertEqual(self.pieces('**a *b* c**'), [('a ', 'bold'), ('b', 'bold italic'), (' c', 'bold')])
        for plain in ('some_file_name', '2 * 3 * 4', '**open', '* a *'):
            self.assertEqual(self.pieces(plain), [(plain, '')])
        self.assertEqual(self.pieces('\\*a\\* &eacute; \\``'), [('*a* \u00e9 ``', '')])

    def test_several_spaces_count_as_one(self):
        self.assertEqual(self.pieces('- a.  b [c ](x) d `e  f`'),
                         [('- a. b ', ''), ('c ', 'link:x'), ('d ', ''), ('e  f', 'code')])

    def test_line_breaks(self):
        self.assertEqual(self.pieces('a\nb  \nc\\\nd<br>e'), [('a b\nc\nd\ne', '')])

    def test_links_and_pictures(self):
        self.assertEqual(self.pieces('[a **b**](http://x "title") <http://y> http://z.'),
                         [('a ', 'link:http://x'), ('b', 'bold link:http://x'), (' ', ''), ('http://y', 'link:http://y'),
                          (' ', ''), ('http://z', 'link:http://z'), ('.', '')])
        blocks, references = mdview.read_document('[Some  text][] and [b][id]\n\n[some text]: http://x\n[id]: y')
        self.assertEqual([piece[1] for piece in mdview.read_pieces(blocks[0].content, references)],
                         [('link:http://x',), (), ('link:y',)])
        for text in ('![the *cat*](a.png)', '<img alt="the cat" src="a.png">'):
            self.assertEqual(mdview.read_pieces(text), [(mdview.PICTURE, (), 'a.png', 'the cat')])

    def test_only_web_addresses_open(self):
        for address in ('http://x.org/a?b=c#d', 'https://x.org/%20', 'HTTPS://X'):
            self.assertEqual(mdview.web_address(address), address)
        self.assertEqual(mdview.web_address('http://x/a"b c\n'), 'http://x/a%22b%20c%0A')
        for address in ('', 'file:///etc/passwd', 'C:\\a.exe', '\\\\server\\a.exe', '//server/a.exe', 'javascript:alert(1)',
                        'ms-settings:', 'mailto:a@b', '/page/', '#top', '-x', ' http://x', 'http:x', 'http:///x',
                        'http://'):
            self.assertIsNone(mdview.web_address(address), address)

    def test_long_lines_do_not_freeze(self):
        for unit in ('#', '*', '_', '`', '[', '![', '](', '[a](', '*a _b ', '**a *b ', '<!--', '<a@', '~~', '> ', '- ',
                     '|', '(', '- a\n', 'a\n', '```\n', '`a``b', ' '):
            text = '# ' + unit * (100000 // len(unit)) + 'x'
            for version in (text, text[2:]):
                start = time.perf_counter()
                for block in mdview.read_document(version)[0]:
                    if block.kind in ('text', 'heading'):
                        mdview.read_pieces(block.content)
                self.assertLess(time.perf_counter() - start, 5, repr(unit))


class MarkdownWindowTest(EditorTest):
    def show(self, text=POST):
        self.write(text)
        app.notepad.mark_saved()
        self.press('<Control-m>') if not app.notepad.is_mac else self.press_on_mac()
        self.settle()
        return app.notepad.markdown.text

    def press_on_mac(self):
        self.text.focus_force()
        self.window.update()
        self.text.event_generate('<Control-m>')
        self.window.update()

    def test_it_shows_formatted_text(self):
        view = self.show()
        shown = view.get('1.0', 'end')
        for text in ('A trip', '1.\tone', '2.\ttwo', '\ta\tb', '\tc\td', '[Picture: photo]'):
            self.assertIn(text, shown)
        self.assertNotIn('#', shown)
        self.assertEqual(str(view.cget('state')), 'disabled')

    def test_it_shows_what_is_not_saved_and_uses_one_window(self):
        self.show('first')
        window = app.notepad.markdown.master
        view = self.show('second')
        self.assertIs(app.notepad.markdown.master, window)
        self.assertEqual(view.get('1.0', 'end').strip(), 'second')
        view.focus_force()
        self.window.update()
        view.event_generate('<Escape>')
        self.window.update()
        self.assertFalse(app.notepad.markdown.winfo_exists())
        self.assertEqual(self.show('third').get('1.0', 'end').strip(), 'third')

    def test_nothing_in_it_changes_the_document(self):
        view = self.show()
        self.window.clipboard_clear()
        self.window.clipboard_append('pasted')
        app.notepad.search_string = 'one'
        shown = view.get('1.0', 'end')
        for key in ('<F3>', '<F5>', '<<Paste>>', '<<PasteSelection>>', '<<Cut>>', '<Delete>', '<Return>', 'x'):
            view.focus_force()
            self.window.update()
            view.event_generate(key)
            self.window.update()
            self.assertEqual((self.contents(), view.get('1.0', 'end')), (POST, shown), key)
        self.assertEqual(self.selected(), [])
        self.assertFalse(app.notepad.has_changed())

    def click(self, view, text):
        view.see('1.0')
        self.window.update()
        x, y, width, height = view.bbox(view.search(text, '1.0'))
        where = {'x': x + width // 2, 'y': y + height // 2}
        for event in ('<Motion>', '<Button-1>', '<ButtonRelease-1>'):
            view.event_generate(event, **where)
            self.window.update()

    def test_links_open_in_the_browser(self):
        browser = self.patch(mdview.webbrowser, 'open')
        view = self.show('[web](http://x.org/a) then [file](file:///etc/passwd) and text\n\n'
                         '|a|\n|-|\n|[cell](https://y)|')
        shown = app.notepad.markdown.address
        self.click(view, 'web')
        browser.assert_called_once_with('http://x.org/a', 2)
        self.assertEqual((shown.cget('text'), view.cget('cursor')), ('http://x.org/a', 'hand2'))
        self.click(view, 'cell')
        browser.assert_called_with('https://y', 2)
        browser.reset_mock()
        self.click(view, 'file')
        self.assertEqual((shown.cget('text'), view.cget('cursor')), ('file:///etc/passwd', 'xterm'))
        self.click(view, 'text')
        self.assertEqual(shown.cget('text'), '')
        browser.assert_not_called()
        view.tag_add('sel', '1.0', '1.5')  # as after selecting text up to there
        view.event_generate('<ButtonRelease-1>', x=view.bbox('1.1')[0], y=view.bbox('1.1')[1] + 2)
        browser.assert_not_called()

    def test_fonts(self):
        view = self.show('text `code`')
        fonts = [app.notepad.markdown.fonts[tag] for index in ('1.0', '1.6') for tag in view.tag_names(index)
                 if tag.startswith('font')]
        self.assertEqual([(font.cget('family'), font.cget('size')) for font in fonts],
                         [('Times New Roman', 12), ('Courier New', 10)])

    def test_saving_and_closing(self):
        path = self.path('post.md', POST.encode())
        self.open(path)
        self.show(self.contents())
        app.save_file()
        self.assertEqual(self.read(path), POST.encode())
        self.assertTrue(self.click_window_x())

    def test_tables_fit_the_window(self):
        view = self.show('|a|b|\n|-|-|\n|%s|%s|\n' % ('many words ' * 60, 'x' * 500))
        view.update_idletasks()
        for line in range(1, int(view.index('end').split('.')[0])):
            view.see('%d.0' % line)
            end = view.bbox('%d.end-1c' % line)
            if end:
                self.assertLessEqual(end[0] + end[2], view.winfo_width())


if __name__ == '__main__':
    unittest.main()
