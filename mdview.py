#!/usr/bin/env python3
# Shows Markdown as formatted text in a window of its own, only to read. Pictures are named, not shown.
# Notepad opens it with Ctrl+M. It also runs by itself: python3 mdview.py file.md
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import bisect
import html
import os
import re
import sys
import webbrowser
from tkinter import Frame, Label, PhotoImage, TclError, Text, Tk, font, ttk
from urllib.parse import quote

DEEPEST = 12  # lists and quotes inside each other. Anything deeper is shown as plain text.
FONT = 'Times New Roman', 12
CODE_FONT = 'Courier New', 10
PICTURE = '\ufffc'  # stands for a picture between pieces of text

# All patterns here take a time that grows with the length of the line, not with its square. The tests check that.
HEADING = re.compile(r' {0,3}(#{1,6})(?: +(.*))?$')
FENCE = re.compile(r' {0,3}(`{3,}|~{3,})([^`]*)')
QUOTE = re.compile(r' {0,3}> ?')
ITEM = re.compile(r'( {0,3})([-*+]|\d{1,9}[.)])( +|$)')
REFERENCE = re.compile(r' {0,3}\[([^\[\]]+)\]:\s*<?([^\s<>]+)>?(?:\s+["\'(].*)?$')
TOKEN = re.compile(r'\\[!-/:-@\[-`{-~]|\\?\n|`+|\*+|_+|~~|!?\[|\]|<|&#?\w{1,32};|https?://[^\s<>()\[\]*`]+')
TARGET = re.compile(r'\(\s*(?:<([^<>\n]*)>|([^\s()<]*(?:\([^\s()]*\)[^\s()]*)*))(?:\s+(?:"[^"]*"|\'[^\']*\'))?\s*\)')
ADDRESS = re.compile(r'<([a-zA-Z][a-zA-Z0-9+.-]{1,31}:[^\s<>]*|[^\s<>@]+@[^\s<>@]+)>')
HTML_TAG = re.compile(r'<(img|br)\b([^<>]*)>', re.IGNORECASE)
HTML_SOURCE = re.compile(r'\b(src|alt)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')', re.IGNORECASE)


# Reading: from text to blocks, and from the text of a block to pieces

class Block:
    """A heading, paragraph, piece of code, table or line, and where it belongs."""

    def __init__(self, kind, content=None, level=0, columns=()):
        self.kind = kind
        self.content = content
        self.level = level  # of a heading
        self.columns = columns  # how those of a table are aligned: left, center or right
        self.path = []  # what it is inside of, from the outside in: 'quote', or a list item as (marker, widest)
        self.marker = False  # whether this is the first block of its list item, and shows the marker
        self.close = False  # whether it belongs right below the block before, as in most lists


def is_rule(line):
    marks = line.replace(' ', '')
    return len(marks) > 2 and marks[0] in '-*_' and marks == marks[0] * len(marks) and not line.startswith('    ')


def starts_block(line):
    """Return whether a line ends the paragraph above it."""
    item = ITEM.match(line)
    return bool(HEADING.match(line) or FENCE.match(line) or QUOTE.match(line) or is_rule(line)
                or item and item.end() < len(line) and (not item[2][0].isdigit() or item[2][:-1] == '1'))


def reference_name(name):
    return ' '.join(name.split()).lower()


def split_row(line):
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    cells = re.split(r'(?<!\\)\|', line)
    if len(cells) > 1 and not cells[-1].strip():
        cells.pop()
    return [cell.strip().replace('\\|', '|') for cell in cells]


def table_columns(line, below):
    """Return how the columns are aligned if a table starts with these two lines, or None."""
    if '|' not in line or '-' not in below or below.strip(' |:-'):
        return None
    marks = split_row(below)
    if len(marks) != len(split_row(line)) or not all(re.match(r':?-+:?$', mark) for mark in marks):
        return None
    return ['center' if mark[0] == mark[-1] == ':' else 'right' if mark[-1] == ':' else 'left' for mark in marks]


def read_document(text):
    """Return the blocks of a document, and the addresses that its links refer to by name."""
    lines = text.expandtabs(4).split('\n')
    blocks, references = [], {}
    # the title, date and so on at the top of a blog post
    if lines[0].rstrip() in ('---', '+++'):
        mark = lines[0].rstrip()
        end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == mark), None)
        if end is not None and lines[1].strip():
            blocks.append(Block('code', '\n'.join(lines[1:end])))
            lines = lines[end + 1:]
    return blocks + read_blocks(lines, references), references


def read_blocks(lines, references, depth=0):
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        heading, fence, item = HEADING.match(line), FENCE.match(line), ITEM.match(line)
        start = i
        i += 1

        if line.startswith('    '):
            while i < len(lines) and (lines[i].startswith('    ') or not lines[i].strip()):
                i += 1
            blocks.append(Block('code', '\n'.join(row[4:] for row in lines[start:i]).rstrip()))
        elif heading:
            title = (heading[2] or '').rstrip()
            shorter = title.rstrip('#')
            title = shorter.rstrip() if not shorter or shorter.endswith(' ') else title
            blocks.append(Block('heading', title, level=len(heading[1])))
        elif fence and (fence[1][0] == '~' or '`' not in line[fence.end():]):
            indent = len(line) - len(line.lstrip())
            end = re.compile(' {0,3}%s{%d,} *$' % (re.escape(fence[1][0]), len(fence[1])))
            while i < len(lines) and not end.match(lines[i]):
                i += 1
            rows = [row[min(indent, len(row) - len(row.lstrip())):] for row in lines[start + 1:i]]
            blocks.append(Block('code', '\n'.join(rows)))
            i += 1
        elif is_rule(line):
            blocks.append(Block('rule'))
        elif QUOTE.match(line) and depth < DEEPEST:
            while i < len(lines) and lines[i].strip() and (QUOTE.match(lines[i]) or not starts_block(lines[i])):
                i += 1
            inside = read_blocks([QUOTE.sub('', row, count=1) for row in lines[start:i]], references, depth + 1)
            for block in inside:
                block.path.insert(0, 'quote')
            blocks += inside
        elif item and depth < DEEPEST:
            i = read_list(lines, start, blocks, references, depth)
        elif i < len(lines) and table_columns(line, lines[i]):
            columns = table_columns(line, lines[i])
            i += 1
            while i < len(lines) and lines[i].strip() and not starts_block(lines[i]):
                i += 1
            rows = [split_row(row) for row in [line] + lines[start + 2:i]]
            rows = [(row + [''] * len(columns))[:len(columns)] for row in rows]
            blocks.append(Block('table', rows, columns=columns))
        elif REFERENCE.match(line) or i < len(lines) and line.rstrip().endswith(']:') and lines[i].strip() \
                and REFERENCE.match(line + lines[i]):
            whole = REFERENCE.match(line)
            if not whole:  # the address is on the next line
                whole = REFERENCE.match(line + lines[i])
                i += 1
            references.setdefault(reference_name(whole[1]), whole[2])
        else:
            level = 0
            while i < len(lines) and lines[i].strip():
                if re.match(r' {0,3}(=+|-+) *$', lines[i]):
                    level = 1 if '=' in lines[i] else 2
                    break
                if starts_block(lines[i]) or i + 1 < len(lines) and table_columns(lines[i], lines[i + 1]):
                    break
                i += 1
            content = '\n'.join(row.lstrip() for row in lines[start:i]).rstrip()
            blocks.append(Block('heading' if level else 'text', content, level=level))
            i += bool(level)
    return blocks


def read_list(lines, i, blocks, references, depth):
    """Add the blocks of a list, and return the line after it."""
    kind = ITEM.match(lines[i])[2][-1]
    number = None if kind in '-*+' else int(ITEM.match(lines[i])[2][:-1])
    items = []
    loose = blank = False
    while i < len(lines):
        item = ITEM.match(lines[i])
        if not item or item[2][-1] != kind or is_rule(lines[i]):
            break
        loose = loose or blank
        spaces = len(item[3])
        indent = len(item[1]) + len(item[2]) + (spaces if 1 <= spaces <= 4 else 1)
        rows = [lines[i][indent:]]
        blank = fenced = False
        i += 1
        while i < len(lines):
            line = lines[i]
            inside = line.startswith(' ' * indent)
            if line.strip() and not inside and (blank or fenced or starts_block(line) or ITEM.match(line)):
                break
            if line.strip():
                # a blank line only spreads out this list if it is not part of code or of a list inside
                loose = loose or blank and not fenced and not line.startswith(' ' * (indent + 2))
                if inside and FENCE.match(line[indent:]):
                    fenced = not fenced
            blank = not line.strip()
            rows.append(line[indent:] if inside else line.strip())
            i += 1
        items.append(read_blocks(rows, references, depth + 1) or [Block('text', '')])

    first = len(blocks)
    last_marker = '\u2022' if number is None else '%d%s' % (number + len(items) - 1, kind)
    for n, inside in enumerate(items):
        marker = last_marker if number is None else '%d%s' % (number + n, kind)
        for block in inside:
            block.path.insert(0, (marker, last_marker))
            block.close = block.close or not loose
        inside[0].marker = [marker] + (inside[0].marker or [])
        blocks += inside
    blocks[first].close = False  # the list as a whole keeps its distance, unless it is inside another
    return i


def read_pieces(text, references=()):
    """Split the text of a block into pieces: (text, styles) or (PICTURE, styles, source, description).

    The style of a link is 'link:' and its address."""
    pieces = []  # text, or a tuple for a picture
    code = set()  # which pieces are code, where nothing has a meaning
    ranges = []  # first piece, the one after the last, and the style between them
    openers = {'*': [], '_': [], '~': []}  # where emphasis can start: piece and number of marks
    brackets = []  # piece, and where the text after it starts
    no_link_before = 0  # because a link cannot have another inside
    ticks = {}
    for match in re.finditer('`+', text):
        ticks.setdefault(len(match[0]), []).append(match.start())
    last_comment = text.rfind('-->')

    def forget_after(index):
        for waiting in openers.values():
            while waiting and waiting[-1][0] >= index:
                waiting.pop()

    def add_picture(index, source, description):
        del pieces[index:]
        while ranges and ranges[-1][0] >= index:
            ranges.pop()
        forget_after(index)
        pieces.append((source, description))

    at = 0
    while True:
        match = TOKEN.search(text, at)
        if not match:
            pieces.append(html.unescape(text[at:]))
            break
        if match.start() > at:
            pieces.append(text[at:match.start()])
        token, start, at = match[0], match.start(), match.end()

        if token[0] == '\n' or token == '\\\n':
            before = pieces[-1] if pieces and isinstance(pieces[-1], str) else ''
            if before:
                pieces[-1] = before.rstrip(' ')
            pieces.append('\n' if token[0] == '\\' or before.endswith('  ') else ' ')
        elif token[0] == '\\':
            pieces.append(token[1])
        elif token[0] == '&':
            pieces.append(html.unescape(token))
        elif token[0] == '`':
            same = ticks.get(len(token), ())
            following = bisect.bisect_right(same, start)
            if following < len(same):
                content = text[at:same[following]].replace('\n', ' ')
                if content.strip() and content[0] == content[-1] == ' ':
                    content = content[1:-1]
                code.add(len(pieces))
                pieces.append(content)
                at = same[following] + len(token)
            else:
                pieces.append(token)
        elif token[0] in '*_~':
            add_emphasis(token, text[start - 1:start], text[at:at + 1], pieces, ranges, openers, forget_after)
        elif token in ('[', '!['):
            brackets.append((len(pieces), at, token))
            pieces.append(token)
        elif token == ']':
            if not brackets:
                pieces.append(token)
                continue
            index, inside, opener = brackets.pop()
            target = TARGET.match(text, at)
            address = None
            if target:
                address, end = target[1] or target[2] or '', target.end()
            elif references and start - inside < 1000:
                name = re.compile(r'\[([^\[\]]{0,999})\]').match(text, at)
                end = name.end() if name else at
                address = references.get(reference_name((name and name[1]) or text[inside:start]))
            if address is None or opener == '[' and index < no_link_before:
                pieces.append(token)
            elif opener == '![':
                description = ''.join(piece if isinstance(piece, str) else piece[1] for piece in pieces[index + 1:])
                add_picture(index, address, description)
                at = end
            else:
                pieces[index] = ''
                forget_after(index)
                address = re.sub(r'\\([!-/:-@\[-`{-~])', r'\1', html.unescape(address))
                ranges.append((index, len(pieces), 'link:' + address))
                no_link_before = index
                at = end
        elif token == '<':
            address, tag = ADDRESS.match(text, start), HTML_TAG.match(text, start)
            if address:
                ranges.append((len(pieces), len(pieces) + 1, 'link:' + address[1]))
                pieces.append(address[1])
                at = address.end()
            elif tag:
                at = tag.end()
                values = {name.lower(): html.unescape(a or b) for name, a, b in HTML_SOURCE.findall(tag[2])}
                if tag[1].lower() == 'br':
                    pieces.append('\n')
                else:
                    add_picture(len(pieces), values.get('src', ''), values.get('alt', ''))
            elif text.startswith('<!--', start) and last_comment >= at + 3:
                at = text.index('-->', at + 3) + 3
            else:
                pieces.append(token)
        else:  # an address without anything around it
            address = token.rstrip('.,:;!?\'"_~')
            ranges.append((len(pieces), len(pieces) + 1, 'link:' + address))
            pieces.append(address)
            at = start + len(address)

    # Add up what starts and ends at each piece
    changes = {}
    for first, last, style in ranges:
        changes.setdefault(first, []).append((style, 1))
        changes.setdefault(last, []).append((style, -1))
    counts, styles, result = {}, (), []
    after_space = False  # several spaces count as one, also when a link ends in between
    for i, piece in enumerate(pieces):
        if i in changes:
            for style, change in changes[i]:
                counts[style] = counts.get(style, 0) + change
            styles = tuple(sorted(style for style, count in counts.items() if count))
        if isinstance(piece, str) and i not in code:
            piece = re.sub('  +', ' ', piece)
            piece = piece[1:] if after_space and piece.startswith(' ') else piece
        if piece:
            after_space = isinstance(piece, str) and i not in code and piece.endswith(' ')
        if isinstance(piece, tuple):
            result.append((PICTURE, styles) + piece)
        elif piece:
            own = styles + ('code',) if i in code else styles
            if result and result[-1][1] == own and len(result[-1]) == 2 and result[-1][0] != PICTURE:
                result[-1][0].append(piece)
            else:
                result.append(([piece], own))
    return [piece if piece[0] is PICTURE else (''.join(piece[0]), piece[1]) for piece in result]


def add_emphasis(token, before, after, pieces, ranges, openers, forget_after):
    """Handle a run of * or _ or ~~, which can end emphasis, start it, or mean nothing."""
    def is_mark(letter):
        return bool(letter) and not letter.isalnum() and not letter.isspace()

    mark, count = token[0], len(token)
    space_before, space_after = not before or before.isspace(), not after or after.isspace()
    can_open = not space_after and (not is_mark(after) or space_before or is_mark(before))
    can_close = not space_before and (not is_mark(before) or space_after or is_mark(after))
    both = can_open and can_close
    if mark == '_':  # not inside a word, as in some_file_name
        can_open, can_close = (can_open and (not can_close or is_mark(before)),
                               can_close and (not can_open or is_mark(after)))
    index = len(pieces)
    pieces.append('')
    waiting = openers[mark]
    while can_close and count and waiting:
        first, available, first_both, first_length = waiting[-1]
        if mark != '~' and (both or first_both) and (first_length + len(token)) % 3 == 0 \
                and (first_length % 3 or len(token) % 3):
            break  # as in *one**two*
        used = min(2, count, available)
        ranges.append((first + 1, index, {1: 'italic', 2: 'bold'}[used] if mark != '~' else 'strike'))
        count -= used
        pieces[first] = mark * (available - used)
        forget_after(first)
        if available > used:
            waiting.append((first, available - used, first_both, first_length))
    pieces[index] = mark * count
    if can_open and count:
        waiting.append((index, count, both, len(token)))


# Showing

def web_address(address):
    """Return an address that is safe to hand to the browser, or None.

    Anything else could start a program or open a file, which is how Microsoft's Notepad went wrong."""
    if not re.match(r'https?://[^/\\]', address, re.IGNORECASE):
        return None
    return quote(address, safe="%/:?#[]@!$&'()*+,;=~")


def name_picture(piece):
    return '[Picture: %s]' % (piece[3] or piece[2][:200])


class MarkdownView(Frame):
    """Formatted text with a scroll bar, and the address of a link below it. It can be copied, but not changed."""

    def __init__(self, master, scroll_bar=ttk.Scrollbar):
        Frame.__init__(self, master)
        self.address = Label(self, anchor='w', bd=1, relief='sunken', width=1)
        self.address.pack(side='bottom', fill='x')
        self.text = Text(self, wrap='word', padx=10, pady=8, font=FONT, state='disabled', width=1,
                         height=1, background='white', foreground='black', highlightthickness=0)
        bar = scroll_bar(self, orient='vertical', command=self.text.yview)
        self.text.config(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.text.pack(side='left', fill='both', expand=True)

        self.source = None
        self.fonts, self.widths, self.drawn = {}, {}, {}
        self.filled_width = 0
        self.resize_id = None
        self.unit = max(4, self.measure('n', ()))  # everything grows with the font
        self.text.tag_configure('quote', foreground='#606060')
        self.text.tag_configure('block-code', background='#f0f0f0')
        self.text.tag_configure('code', background='#f0f0f0')
        self.text.tag_configure('link', foreground='#0000c0', underline=True)
        self.text.tag_configure('strike', overstrike=True)
        self.text.tag_configure('picture', foreground='#808080')
        for lines in (1, 2):
            self.text.tag_configure('gap %d' % lines, font=(FONT[0], -self.unit * lines))
        self.text.tag_configure('line', font=(FONT[0], -1), wrap='none')
        self.text.tag_raise('sel')

        # Notepad gives these a meaning in every text box, which would change its document from here
        for event in ('<F3>', '<F5>', '<<Paste>>', '<<PasteSelection>>'):
            self.text.bind(event, lambda _: 'break')
        self.text.bind('<Button-1>', lambda _: self.text.focus_set(), add=True)
        self.text.bind('<Configure>', self.on_resize)
        self.text.tag_bind('link', '<Motion>', self.on_link)
        self.text.tag_bind('link', '<Leave>', self.on_leave_link)
        self.text.tag_bind('link', '<ButtonRelease-1>', self.on_click_link)

    def destroy(self):
        if self.resize_id is not None:
            self.after_cancel(self.resize_id)
        Frame.destroy(self)

    def link_at(self, event):
        for tag in self.text.tag_names('@%d,%d' % (event.x, event.y)):
            if tag.startswith('link:'):
                return tag[5:]
        return ''

    def on_link(self, event):
        """Show where a link goes, because its text can say something else."""
        address = self.link_at(event)
        self.address.config(text=address[:500])
        self.text.config(cursor='hand2' if web_address(address) else 'xterm')

    def on_leave_link(self, _):
        self.address.config(text='')
        self.text.config(cursor='xterm')

    def on_click_link(self, event):
        address = web_address(self.link_at(event))
        if address and not self.text.tag_ranges('sel'):  # selecting text can end on a link as well
            webbrowser.open(address, 2)

    def on_resize(self, event):
        """Tables and lines depend on the width, so do it again when that has changed."""
        if self.source is not None and event.width != self.filled_width:
            if self.resize_id is not None:
                self.after_cancel(self.resize_id)
            self.resize_id = self.after(150, self.fill)

    def show(self, source):
        """Show other text."""
        self.source = source
        self.update_idletasks()  # to know the width
        self.fill()

    def fill(self):
        self.resize_id = None
        text = self.text
        self.filled_width = text.winfo_width()
        self.page = max(100, self.filled_width - 2 * 10 - 4)
        top = text.yview()[0]
        text.config(state='normal')
        text.delete('1.0', 'end')
        self.lines = {}
        blocks, references = read_document(self.source)
        parts = []
        for block in blocks:
            if parts and not (block.close and block.kind == 'text'):
                # a small line of its own, because a distance above a line would get the background of the line
                parts.append(('\n', ('gap %d' % (2 if block.kind == 'heading' else 1),)))
            parts += self.lay_out(block, references)
        # In one go as far as possible, because each call takes time
        batch = []
        for part in parts:
            if isinstance(part, tuple):
                batch += part
            else:
                if batch:
                    text.insert('end', *batch)
                    batch = []
                part()
        if batch:
            text.insert('end', *batch)
        text.config(state='disabled')
        text.yview_moveto(top)

    def style(self, styles, level=0):
        """Return the tags for a combination of styles, such as bold and italic in a heading."""
        name = 'font %d %s' % (level, ' '.join(style for style in styles if style in ('bold', 'italic', 'code')))
        if name not in self.fonts:
            family, size = CODE_FONT if 'code' in styles else FONT
            size = round(size * {1: 1.8, 2: 1.45, 3: 1.2}.get(level, 1))
            self.fonts[name] = font.Font(root=self, family=family, size=size,
                                         weight='bold' if level or 'bold' in styles else 'normal',
                                         slant='italic' if 'italic' in styles else 'roman')
            self.text.tag_configure(name, font=self.fonts[name])
        tags = (name,)
        for style in styles:
            if style.startswith('link:'):
                tags += ('link', style)
            elif style in ('code', 'strike'):
                tags += (style,)
        return tags

    def measure(self, text, styles):
        key = text, 'bold' in styles, 'italic' in styles, 'code' in styles
        if key not in self.widths:
            self.widths[key] = self.fonts[self.style(styles)[0]].measure(text)
        return self.widths[key]

    def place(self, block):
        """Return where the text of a block starts, and the tag for that."""
        unit = self.unit
        left = hanging = 0
        stops = []
        inside = len(block.path) - len(block.marker or ())
        for i, container in enumerate(block.path):
            if i == inside:
                hanging = left + 2 * unit
            if container == 'quote':
                left += 3 * unit
            else:
                left += 3 * unit + self.measure(container[1], ())
                stops.append(left)
        first = hanging if block.marker else left
        if block.kind == 'code':
            left += unit
            first = first if block.marker else left
        name = 'place %d %d %s' % (first, left, stops)
        if name not in self.lines:
            self.lines[name] = True
            self.text.tag_configure(name, lmargin1=first, lmargin2=left,
                                    tabs=[stop for stop in stops if stop > first] or '')
            self.text.tag_configure(name + ' more', lmargin1=left, lmargin2=left)
        return left, name

    def lay_out(self, block, references):
        """Return what to insert for a block: tuples of text and tags, and functions that do more."""
        left, place = self.place(block)
        tags = (place,) + (('quote',) if 'quote' in block.path else ())
        parts = [(''.join(marker + '\t' for marker in block.marker), tags)] if block.marker else []

        if block.kind == 'code':
            look = ('block-code',) + self.style(('code',))
            more = (place + ' more',) + tags[1:] + look
            first, newline, rest = block.content.partition('\n')
            parts.append((first + '\n', tags + look))
            if newline:
                parts.append((rest + '\n', more))
        elif block.kind == 'rule':
            parts.append(self.line(left, self.page - left, '#808080'))
        elif block.kind == 'table':
            if parts:
                parts.append(('\n', tags))
            parts += self.lay_out_table(block, left, tags, references)
        else:
            for piece in read_pieces(block.content, references):
                if piece[0] is PICTURE:
                    parts.append((name_picture(piece), tags + self.style(piece[1], block.level) + ('picture',)))
                else:
                    # only the first line has a distance to what is above
                    first, newline, rest = piece[0].partition('\n')
                    parts.append((first + newline, tags + self.style(piece[1], block.level)))
                    if newline:
                        tags = (place + ' more',) + tags[1:]
                        parts.append((rest, tags + self.style(piece[1], block.level)))
            parts.append(('\n', tags + self.style((), block.level)))
        return parts

    def line(self, left, width, color):
        """Return a function that draws a line. It is a picture, so a long table does not need many windows."""
        def draw():
            key = 'line', width, color
            if key not in self.drawn:
                self.drawn[key] = PhotoImage(master=self, width=width, height=1)
                self.drawn[key].put(color, to=(0, 0, width, 1))
            name = 'indent %d' % left
            self.text.tag_configure(name, lmargin1=left)
            start = self.text.index('end-1c')
            self.text.image_create('end', image=self.drawn[key])
            self.text.insert('end', '\n')
            self.text.tag_add('line', start, 'end-1c')
            self.text.tag_add(name, start, 'end-1c')
        return draw

    def lay_out_table(self, block, left, tags, references):
        gap = 2 * self.unit
        rows = []
        for i, row in enumerate(block.content):
            cells = []
            for cell in row:
                words = []  # (text, styles), with the spaces and line breaks as words of their own
                for piece in read_pieces(cell, references):
                    text = name_picture(piece) if piece[0] is PICTURE else piece[0]
                    styles = piece[1] if i else tuple(sorted(set(piece[1]) | {'bold'}))
                    words += [(word, styles) for word in re.findall(r'\n| +|[^ \n]+', text)]
                cells.append(words)
            rows.append(cells)

        widths = [max(self.unit, *(sum(self.measure(*word) for word in row[i]) for row in rows)) + 1
                  for i in range(len(block.columns))]
        available = self.page - left - gap * len(widths)
        if sum(widths) > available:
            # narrow columns stay as they are, and the others share the rest
            share, waiting = available, sorted(widths)
            while waiting and waiting[0] <= share / len(waiting):
                share -= waiting.pop(0)
            most = max(4 * self.unit, int(share / max(1, len(waiting))))
            widths = [min(width, most) for width in widths]

        stops, at = [], left + gap // 2
        for width, align in zip(widths, block.columns):
            stops += [{'left': at, 'center': at + width // 2, 'right': at + width}[align], align]
            at += width + gap
        total = at - left - gap // 2
        name = 'table %d %s' % (left, stops)
        self.text.tag_configure(name, tabs=stops, wrap='none', lmargin1=left, spacing1=self.unit // 3,
                                spacing3=self.unit // 3)
        own = (name,) + tags[1:]

        parts = [self.line(left, total, '#808080')]
        for i, row in enumerate(rows):
            cells = [self.wrap(words, width) for words, width in zip(row, widths)]
            for n in range(max(map(len, cells))):
                for cell in cells:
                    parts.append(('\t', own))
                    parts += [(text, own + self.style(styles)) for text, styles in (cell[n] if n < len(cell) else ())]
                parts.append(('\n', own))
            parts.append(self.line(left, total, '#808080' if i in (0, len(rows) - 1) else '#d0d0d0'))
        return parts

    def wrap(self, words, width):
        """Divide the words of a cell over lines that fit."""
        lines, used = [[]], 0
        words = words[::-1]
        while words:
            word, styles = words.pop()
            size = self.measure(word, styles) if word != '\n' else 0
            if word == '\n' or used and word.strip() and used + size > width:
                lines.append([])
                used = 0
                if word == '\n':
                    continue
            if size > width and word.strip():  # a word that is too long, such as an address
                fits = max(1, int(len(word) * width / size))
                while fits > 1 and self.fonts[self.style(styles)[0]].measure(word[:fits]) > width:
                    fits -= 1
                if fits < len(word):
                    words.append((word[fits:], styles))
                    word, size = word[:fits], width
            if used or word.strip():
                lines[-1].append((word, styles))
                used += size
        return lines


def main():
    if len(sys.argv) != 2:
        sys.exit('Usage: python3 mdview.py file.md')
    path = os.path.abspath(sys.argv[1])
    try:
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            text = f.read()
        window = Tk(className='Markdown')
    except (OSError, TclError) as error:
        sys.exit(str(error))
    window.title(os.path.basename(path) + ' - Markdown')
    window.geometry('800x600')
    view = MarkdownView(window)
    view.pack(fill='both', expand=True)
    window.bind('<Escape>', lambda _: window.destroy())
    view.text.focus()
    view.show(text)
    window.mainloop()


if __name__ == '__main__':
    main()
