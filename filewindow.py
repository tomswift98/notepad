"""The Open and Save As windows. On Linux they look and act like those of Windows XP, with the
Windows Classic theme, but show the places of Linux. Windows and Mac have their own, which are used there."""
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import errno
import fnmatch
import logging as log
import math
import os
import re
import threading
import time
import tkinter.filedialog
from collections import namedtuple
from tkinter import Button, Canvas, Entry, Frame, Label, Menu, Menubutton, PhotoImage, Radiobutton, StringVar, \
    TclError, Toplevel, font, messagebox, ttk

import look
import safefile
import textfile

NETWORK_TYPES = ('nfs', 'nfs4', 'cifs', 'smb3', 'smbfs', 'fuse.sshfs', 'davfs', 'fuse.davfs')

# file-icons.png has a row of large icons, and a row of small ones below it
LARGE_ICONS = ('home', 'desktop', 'drive')
SMALL_ICONS = ('back', 'up', 'new', 'views', 'folder', 'file', 'home', 'desktop', 'drive')

Item = namedtuple('Item', 'name path is_folder icon')


def askopenfilename(encodingvariable=None, **options):
    """Like the one of Tk. Return a path, or '' after Cancel. The window for Linux needs the parent option.

    Only the one for Linux knows initialtype, the number of the file type to start with.
    The encoding is one more option for Linux. It is only set if the user chose one, rather than leave
    the one that was found."""
    if 'parent' not in options or not look.is_x11(options['parent']):
        return tkinter.filedialog.askopenfilename(**options)
    return FileWindow(save=False, encodingvariable=encodingvariable, **options).ask()


def asksaveasfilename(encodingvariable=None, **options):
    """Like the one of Tk, with the same extra option. Here the encoding is always set, except after Cancel."""
    if 'parent' not in options or not look.is_x11(options['parent']):
        return tkinter.filedialog.asksaveasfilename(**options)
    return FileWindow(save=True, encodingvariable=encodingvariable, **options).ask()


# --- waiting for drives

# The system can wait forever for a network drive that is gone. So look at files in a second thread, and leave
# it behind if nothing comes back for this many seconds. A disk that was asleep needs a few to wake up.
PATIENCE = 10
PATIENCE_FOR_ONE = 2  # for something that is only one of many in a folder
no_answer = {}  # when a path did not answer, to not wait for it again soon


def gather(iterator, patience):
    """Return a list of what comes out of an iterator, and whether that was all. Stop when it takes too long."""
    found, problems = [], []

    def run():
        try:
            for thing in iterator:
                found.append(thing)
        except Exception as error:
            problems.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    count = -1
    while thread.is_alive() and len(found) > count:  # a slow drive is fine as long as there is progress
        count = len(found)
        thread.join(patience)
    complete = not thread.is_alive()
    if problems:
        raise problems[0]
    return found[:], complete


def in_time(function, *arguments, patience=None):
    """Call a function that looks at files. Raise TimeoutError if it does not come back."""
    found, complete = gather((function(*arguments) for _ in range(1)), patience or PATIENCE)
    if not complete:
        raise TimeoutError(errno.ETIMEDOUT, 'It does not answer')
    return found[0]


def was_silent(path):
    """Return whether a path did not answer in the last minute."""
    return time.monotonic() - no_answer.get(path, -math.inf) < 60


def each_in_time(function, paths):
    """Call a function for each path. Return a dictionary of the results, without those that do not come back."""
    results = {}
    patience = PATIENCE_FOR_ONE
    left = [path for path in paths if not was_silent(path)]
    while left:
        found, complete = gather((function(path) for path in left), patience)
        results.update(zip(left, found))
        if complete or len(found) == len(left):
            break
        no_answer[left[len(found)]] = time.monotonic()
        left = left[len(found) + 1:]
        patience = PATIENCE_FOR_ONE / 10  # the others that are slow are probably on the same drive
    return results


# --- the places


def desktop_folder():
    """Return the folder that is shown on the desktop, or None if there is none."""
    home = os.path.expanduser('~')
    folder = os.path.join(home, 'Desktop')
    config = os.environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config')
    try:
        with open(os.path.join(config, 'user-dirs.dirs'), encoding='utf-8') as f:
            match = re.search(r'^\s*XDG_DESKTOP_DIR="(.*)"', f.read(), re.MULTILINE)
        if match:
            folder = match.group(1).replace('$HOME', home)
    except (OSError, UnicodeError):
        pass
    folder = os.path.normpath(folder)
    try:
        found = folder != os.path.normpath(home) and in_time(os.path.isdir, folder, patience=PATIENCE_FOR_ONE)
    except TimeoutError:
        found = False
    return folder if found else None


def mounted_drives():
    """Return the folders of drives such as USB sticks, followed by those of network drives."""
    drives, network = [], []
    try:
        # the system only writes plain spaces and line breaks in another way, not the many other kinds there are
        with open('/proc/mounts', encoding='utf-8', errors='surrogateescape', newline='\n') as f:
            for line in f:
                _, folder, kind = line.split(' ')[:3]
                folder = re.sub(r'\\([0-7]{3})', lambda match: chr(int(match.group(1), 8)), folder)
                if kind in NETWORK_TYPES:
                    network.append(folder)
                elif folder.startswith(('/media/', '/run/media/', '/mnt/')):
                    drives.append(folder)
    except (OSError, ValueError):
        pass
    try:
        # where the file managers of most desktops connect to other computers
        desktop = '/run/user/%d/gvfs' % os.getuid()
        network += [os.path.join(desktop, name) for name in in_time(os.listdir, desktop, patience=PATIENCE_FOR_ONE)]
    except OSError:
        pass
    return sorted(drives) + sorted(network)


def in_order(name):
    """Sort like Windows: ignore case, and put 'part 2' before 'part 10'."""
    return [int(part) if i % 2 else part for i, part in enumerate(re.split(r'(\d+)', name.casefold()))]


def matches(name, patterns):
    """Return whether to show a file. A hidden one only shows up for a pattern that starts with a dot."""
    return any(fnmatch.fnmatchcase(name.casefold(), '*' if pattern == '*.*' else pattern.casefold())
               and (not name.startswith('.') or pattern.startswith('.')) for pattern in patterns)


def list_folder(folder, patterns):
    """Return the folders and matching files in a folder. Raise OSError if it cannot be read."""
    def look_in():
        with os.scandir(folder) as entries:
            for entry in entries:
                # do not follow links yet, because they can lead to a drive that does not answer
                yield entry.name, entry.path, None if entry.is_symlink() else kind_of(entry)

    found, complete = gather(look_in(), PATIENCE)
    if not complete:
        no_answer[folder] = time.monotonic()
        raise TimeoutError(errno.ETIMEDOUT, 'It does not answer')
    links = each_in_time(kind_of_path, [path for _, path, kind in found if kind is None])

    folders, files = [], []
    for name, path, kind in found:
        kind = kind or links.get(path)
        if kind == 'folder' and not name.startswith('.'):
            folders.append(Item(name, path, True, 'folder'))
        elif kind == 'file' and matches(name, patterns):
            files.append(Item(name, path, False, 'file'))
    return sorted(folders, key=lambda item: in_order(item.name)) + sorted(files, key=lambda item: in_order(item.name))


def kind_of(entry):
    """Return 'folder', 'file' or 'other' for something that is not a link."""
    try:
        return 'folder' if entry.is_dir() else 'file' if entry.is_file() else 'other'
    except OSError:
        return 'other'


def kind_of_path(path):
    """The same for a path, or 'other' if there is nothing, say for a link that goes in circles."""
    return 'folder' if os.path.isdir(path) else 'file' if os.path.isfile(path) else 'other'


def find_encoding(path):
    safefile.check_kind(path)
    return textfile.detect(path)


# --- the list of files


class FileView(Frame):
    """What both ways to show the files have in common."""

    def __init__(self, master, images, on_select, on_open, on_up):
        Frame.__init__(self, master, relief='sunken', borderwidth=2, background='white')
        self.images = images
        self.on_select, self.on_open, self.on_up = on_select, on_open, on_up
        self.items = []
        self.index = None
        self.typed, self.typed_at = '', 0
        self.font = font.Font(self, font='TkDefaultFont')

    def bind_keys(self, widget):
        widget.bind('<Key>', self.on_key)
        widget.bind('<BackSpace>', lambda _: self.on_up() or 'break')
        for key, step in (('Up', self.step(-1)), ('Down', self.step(1)),
                          ('Home', lambda: 0), ('End', lambda: len(self.items) - 1),
                          ('Left', lambda: self.step(-self.rows())()), ('Right', lambda: self.step(self.rows())()),
                          ('Prior', lambda: self.step(-self.page())()), ('Next', lambda: self.step(self.page())())):
            widget.bind('<%s>' % key, lambda _, step=step: self.move_to(step()))

    def step(self, count):
        return lambda: 0 if self.index is None else self.index + count

    def move_to(self, index):
        if self.items:
            self.select(min(max(index, 0), len(self.items) - 1))
            self.on_select()
        return 'break'

    def on_key(self, event):
        """Go to the item that starts with what is typed."""
        if not event.char.isprintable() or not event.char or event.state & 0x4c:  # Ctrl, Alt or the Windows key
            return None
        now = time.monotonic()
        self.typed = (self.typed if now - self.typed_at < 1 else '') + event.char.casefold()
        self.typed_at = now
        if self.typed.strip(self.typed[0]) == '':
            self.typed, start = self.typed[0], self.step(1)()  # the same letter again goes to the next one
        else:
            start = self.index or 0
        for i in list(range(start, len(self.items))) + list(range(min(start, len(self.items)))):
            if self.items[i].name.casefold().startswith(self.typed):
                return self.move_to(i)
        return 'break'

    def show(self, items):
        self.items = list(items)
        self.index = None
        self.fill()

    def selected(self):
        return None if self.index is None else self.items[self.index]


class IconView(FileView):
    """The usual list, in columns from top to bottom. It draws only what can be seen, for folders with many files."""

    def __init__(self, master, images, on_select, on_open, on_up):
        FileView.__init__(self, master, images, on_select, on_open, on_up)
        self.icon_size = images['file'].width()
        self.row_height = max(self.font.metrics('linespace'), self.icon_size) + 1
        self.column_width = self.row_count = 1
        self.canvas = Canvas(self, background='white', borderwidth=0, highlightthickness=0, takefocus=1,
                             width=look.pixels(self, 450), height=look.pixels(self, 280))
        self.scroll_bar = look.scroll_bar(self, orient='horizontal', command=self.scroll)
        self.canvas.config(xscrollcommand=self.scroll_bar.set)
        self.grid_propagate(False)
        self.config(width=look.pixels(self, 450), height=look.pixels(self, 280))
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky='nsew')

        self.bind('<Configure>', lambda _: self.arrange())
        self.canvas.bind('<Button-1>', self.on_click)
        self.canvas.bind('<Double-Button-1>', self.on_double_click)
        self.canvas.bind('<FocusIn>', lambda _: self.draw())
        self.canvas.bind('<FocusOut>', lambda _: self.draw())
        for button, step in ((4, -1), (5, 1)):
            self.canvas.bind('<Button-%d>' % button, lambda _, step=step: self.scroll('scroll', step, 'units'))
        self.bind_keys(self.canvas)

    def rows(self):
        return self.row_count

    def page(self):
        return self.row_count * max(1, self.canvas.winfo_width() // self.column_width)

    def take_focus(self):
        self.canvas.focus_set()

    def fill(self):
        longest = sorted((item.name for item in self.items), key=len, reverse=True)[:30]  # measuring all is slow
        self.text_width = max([self.font.measure(name) for name in longest], default=0)
        self.arrange()
        self.canvas.xview_moveto(0)
        self.draw()

    def arrange(self):
        """Divide the items over columns. The scroll bar only appears if there are too many."""
        width, height = self.winfo_width() - 4, self.winfo_height() - 4
        if width < 20 or height < 20:
            return  # not on the screen yet
        self.column_width = min(self.text_width + self.icon_size + 18, width)
        self.row_count = max(1, height // self.row_height)
        too_wide = math.ceil(len(self.items) / self.row_count) * self.column_width > width
        if too_wide:
            self.row_count = max(1, (height - self.scroll_bar.winfo_reqheight()) // self.row_height)
            self.scroll_bar.grid(row=1, column=0, sticky='ew')
        else:
            self.scroll_bar.grid_remove()
        columns = math.ceil(len(self.items) / self.row_count)
        self.canvas.config(scrollregion=(0, 0, max(width, columns * self.column_width), 1),
                           xscrollincrement=self.column_width)
        self.draw()

    def draw(self):
        canvas = self.canvas
        canvas.delete('all')
        first = int(canvas.canvasx(0) // self.column_width) * self.row_count
        columns = canvas.winfo_width() // self.column_width + 2
        has_focus = canvas.focus_get() is canvas
        for i in range(max(first, 0), min(first + columns * self.row_count, len(self.items))):
            item = self.items[i]
            x, y, width, height = self.place_of(i)
            name = item.name
            if self.font.measure(name) > width - 4:
                while name and self.font.measure(name + '...') > width - 4:
                    name = name[:-1]
                name += '...'
            canvas.create_image(x - self.icon_size - 3, y + height // 2, image=self.images[item.icon], anchor='w')
            color = 'black'
            if i == self.index:
                color = 'white' if has_focus else 'black'
                canvas.create_rectangle(x, y, x + self.font.measure(name) + 4, y + height, width=0,
                                        fill=look.BLUE if has_focus else look.GRAY)
            canvas.create_text(x + 2, y + height // 2, text=name, anchor='w', font=self.font, fill=color)

    def place_of(self, i):
        """Return the left, top, width and height of the name of an item, in the canvas."""
        column, row = divmod(i, self.row_count)
        left = self.icon_size + 5
        return (column * self.column_width + left, row * self.row_height,
                self.column_width - left - 4, self.row_height)

    def item_at(self, event):
        column, x = divmod(self.canvas.canvasx(event.x), self.column_width)
        row = event.y // self.row_height
        i = int(column) * self.row_count + row
        if row < self.row_count and i < len(self.items) \
                and x < self.icon_size + 9 + self.font.measure(self.items[i].name):
            return i
        return None

    def on_click(self, event):
        self.canvas.focus_set()
        self.select(self.item_at(event))
        self.on_select()

    def on_double_click(self, event):
        if self.item_at(event) is not None:
            self.on_open()

    def select(self, index):
        self.index = index
        if index is not None:
            column = index // self.row_count
            first = int(self.canvas.canvasx(0) // self.column_width)
            seen = max(1, self.canvas.winfo_width() // self.column_width)
            if not first <= column < first + seen:
                self.canvas.xview_scroll(column - first if column < first else column - first - seen + 1, 'units')
        self.draw()

    def scroll(self, *how):
        self.canvas.xview(*how)
        self.draw()

    def edit_box(self):
        """Return where to type a new name for the selected item."""
        x, y, width, height = self.place_of(self.index)
        return self.canvas, x - self.canvas.canvasx(0), y, max(width, look.pixels(self, 120)), height + 2


class DetailsView(FileView):
    """The list with the size, type and date of every file."""

    COLUMNS = ('Name', 'Size', 'Type', 'Date Modified')

    def __init__(self, master, images, on_select, on_open, on_up):
        FileView.__init__(self, master, images, on_select, on_open, on_up)
        self.sorted_by = None
        self.infos = {}
        self.config(width=look.pixels(self, 450), height=look.pixels(self, 280))
        self.grid_propagate(False)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        style = ttk.Style(self)
        style.layout('Files.Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
        row_height = max(self.font.metrics('linespace'), images['file'].height()) + 1
        style.configure('Files.Treeview', rowheight=row_height, indent=0, background='white', fieldbackground='white')
        style.map('Files.Treeview', background=[('selected', '!focus', look.GRAY), ('selected', look.BLUE)],
                  foreground=[('selected', '!focus', 'black'), ('selected', 'white')])
        style.configure('Files.Treeview.Heading', relief='raised', font='TkDefaultFont')
        style.layout('Files.Treeview.Item', [('Treeitem.padding', {'sticky': 'nswe', 'children': [
            ('Treeitem.image', {'side': 'left', 'sticky': ''}), ('Treeitem.text', {'side': 'left', 'sticky': ''})]})])
        self.tree = ttk.Treeview(self, columns=self.COLUMNS[1:], style='Files.Treeview', selectmode='browse')
        widths = [self.font.measure(text) + 16 for text in ('99,999 KB', 'Text Document', '12/22/2026 10:00 AM')]
        widths.insert(0, max(look.pixels(self, 120), look.pixels(self, 430) - sum(widths)))
        for i, (name, width) in enumerate(zip(self.COLUMNS, widths)):
            side = 'e' if name == 'Size' else 'w'
            column = '#%d' % i
            self.tree.heading(column, text=name, anchor=side, command=lambda i=i: self.sort(i))
            self.tree.column(column, width=width, minwidth=widths[0] if i == 0 else 20, anchor=side,
                             stretch=i == 0)
        self.scroll_bar = look.scroll_bar(self, orient='vertical', command=self.tree.yview)
        self.side_scroll_bar = look.scroll_bar(self, orient='horizontal', command=self.tree.xview)
        self.tree.config(yscrollcommand=self.scroll_bar.set, xscrollcommand=self.on_side_scroll)
        self.tree.grid(row=0, column=0, sticky='nsew')
        self.scroll_bar.grid(row=0, column=1, sticky='ns')

        self.tree.bind('<<TreeviewSelect>>', self.on_tree_select)
        self.tree.bind('<Double-Button-1>', self.on_double_click)
        self.bind_keys(self.tree)

    def on_side_scroll(self, first, last):
        """Only show the scroll bar at the bottom if the columns are wider than the window."""
        self.side_scroll_bar.set(first, last)
        if float(first) > 0 or float(last) < 1:
            self.side_scroll_bar.grid(row=1, column=0, sticky='ew')
        else:
            self.side_scroll_bar.grid_remove()

    def rows(self):
        return 0  # Left and Right have nowhere to go

    def page(self):
        return max(1, self.tree.winfo_height() // int(ttk.Style(self).lookup('Files.Treeview', 'rowheight')) - 2)

    def take_focus(self):
        self.tree.focus_set()

    def details(self, item):
        """Return the size, type and time to sort by, and how to show them."""
        try:
            info = self.infos[item.path]
            size, changed = info.st_size, info.st_mtime
            shown_time = time.strftime('%m/%d/%Y %I:%M %p', time.localtime(changed))
        except (KeyError, OSError, ValueError, OverflowError):
            size, changed, shown_time = 0, 0, ''
        if item.is_folder:
            return ('', 'File Folder', changed), ('', 'File Folder', shown_time)
        extension = os.path.splitext(item.name)[1][1:]
        kind = 'Text Document' if extension.lower() == 'txt' else (extension.upper() + ' File').strip()
        return (size, kind, changed), ('{:,} KB'.format(math.ceil(size / 1024)), kind, shown_time)

    def fill(self):
        self.infos = each_in_time(stat_or_none, [item.path for item in self.items])
        self.infos = {path: info for path, info in self.infos.items() if info}
        self.tree.delete(*self.tree.get_children())
        for i, item in enumerate(self.items):
            self.tree.insert('', 'end', i, text=' ' + item.name, image=self.images[item.icon],
                             values=self.details(item)[1])

    def sort(self, column):
        """Sort by a column, or the other way around when that was already done. Folders stay together."""
        backward = self.sorted_by == (column, False)
        self.sorted_by = (column, backward)
        chosen = self.selected()
        key = (lambda item: in_order(item.name)) if column == 0 else lambda item: self.details(item)[0][column - 1]
        folders = sorted((item for item in self.items if item.is_folder), key=key, reverse=backward)
        files = sorted((item for item in self.items if not item.is_folder), key=key, reverse=backward)
        self.show(files + folders if backward else folders + files)
        if chosen:
            self.select(self.items.index(chosen))

    def on_tree_select(self, _):
        chosen = self.tree.selection()
        index = int(chosen[0]) if chosen else None
        if index != self.index:
            self.index = index
            self.on_select()

    def on_double_click(self, event):
        if self.tree.identify_row(event.y) and self.tree.identify_region(event.x, event.y) in ('tree', 'cell'):
            self.on_open()

    def select(self, index):
        self.index = index
        if index is None:
            self.tree.selection_set(())
        else:
            self.tree.selection_set(str(index))
            self.tree.focus(str(index))
            self.tree.see(str(index))

    def edit_box(self):
        self.update_idletasks()
        x, y, width, height = self.tree.bbox(str(self.index), '#0')
        icon = self.images['file'].width() + 4
        return self.tree, x + icon, y, width - icon, height + 2


def stat_or_none(path):
    try:
        return os.stat(path)
    except OSError:
        return None


# --- the window


class FileWindow(Toplevel):
    details = False  # how the files were shown last, kept until Notepad closes

    def __init__(self, parent, save, title=None, initialdir=None, initialfile='', defaultextension='',
                 filetypes=(('All Files', '*'),), initialtype=0, encodingvariable=None):
        Toplevel.__init__(self, parent)
        self.withdraw()  # until it is complete and in its place
        self.title(title or ('Save As' if save else 'Open'))
        self.transient(parent)
        try:
            self.attributes('-type', 'dialog')
        except TclError:
            pass
        self.save = save
        self.default_extension = defaultextension
        self.file_types = [(name, (patterns,) if isinstance(patterns, str) else tuple(patterns))
                           for name, patterns in filetypes]
        self.encoding = encodingvariable
        self.encoding_was_chosen = False
        self.result = ''

        self.home = os.path.normpath(os.path.expanduser('~'))
        self.desktop = desktop_folder()
        self.drives = mounted_drives()
        self.location = None
        self.history = []
        self.choices = []  # what the list at the top offers
        self.patterns = self.file_types[initialtype][1]
        self.chosen_file = None  # the file in the list that the name belongs to
        self.chosen_folder = None  # the folder in the list that the main button opens
        self.filling_in = False

        self.images = self.cut_icons()
        self.build()
        self.type_box.current(initialtype)
        self.bind('<Return>', self.on_enter)
        self.bind('<KP_Enter>', self.on_enter)
        self.bind('<Escape>', lambda _: self.destroy())
        self.bind('<F4>', lambda _: self.look_in.event_generate('<Down>'))
        self.bind('<F5>', self.on_refresh_key)

        # A file with another extension would be missing from the list of text documents
        if initialfile and not matches(initialfile, self.patterns):
            self.type_box.current(len(self.file_types) - 1)
            self.patterns = self.file_types[-1][1]
        self.first_name = initialfile or self.pattern_text()
        self.fill_in(self.first_name)
        for place in (initialdir, self.home, '/'):
            if place and not was_silent(single_slash(place)) and self.go(os.path.abspath(place), complain=False):
                break

        look.place_over(self, parent)
        self.minsize(self.winfo_reqwidth() * 3 // 4, self.winfo_reqheight() * 3 // 4)
        self.name_box.focus_set()
        self.name_box.selection_range(0, 'end')
        self.name_box.icursor('end')

    def ask(self):
        """Wait for the user. Return the path, or '' after Cancel."""
        self.wait_visibility()
        self.grab_set()
        self.wait_window()
        return self.result

    def cut_icons(self):
        sheet = PhotoImage(master=self, file=os.path.join(look.IMAGES, 'file-icons.png'))
        self.scale = times = look.icon_scale(self)
        images = {}
        for names, size, top in ((LARGE_ICONS, 32, 0), (SMALL_ICONS, 16, 32)):
            for i, name in enumerate(names):
                image = PhotoImage(master=self, width=size * times, height=size * times)
                self.tk.call(image, 'copy', sheet, '-from', i * size, top, (i + 1) * size, top + size,
                             '-zoom', times, times)
                images[name if size == 16 else 'large ' + name] = image

        # a small black triangle beside the icon of the view menu
        views = PhotoImage(master=self, width=27 * times, height=16 * times)
        self.tk.call(views, 'copy', images['views'])
        for i in range(4):
            views.put('black', to=tuple(times * side for side in (20 + i, 7 + i, 27 - i, 8 + i)))
        images['views'] = views
        return images

    def build(self):
        self.columnconfigure(3, weight=1)
        self.rowconfigure(1, weight=1)

        # the row at the top
        label = Label(self, text='Save in:' if self.save else 'Look in:')
        label.grid(row=0, column=0, sticky='e', padx=(8, 4), pady=(10, 6))
        style = ttk.Style(self)
        style.configure('LookIn.TCombobox', padding=(16 * self.scale + 6, 1, 1, 1))
        self.look_in = ttk.Combobox(self, state='readonly', style='LookIn.TCombobox', width=30, height=20,
                                    postcommand=self.on_look_in_opens)
        self.look_in.grid(row=0, column=1, columnspan=3, sticky='ew', pady=(10, 6))
        self.look_in.bind('<<ComboboxSelected>>', self.on_look_in)
        self.look_in_icon = Label(self.look_in, background='white', borderwidth=0)
        self.look_in_icon.place(x=4, rely=0.5, anchor='w')
        self.look_in_icon.bind('<Button-1>', lambda _: self.look_in.event_generate('<Down>'))
        look.add_alt_key(self, label, 5, self.look_in)

        tools = Frame(self)
        tools.grid(row=0, column=4, sticky='w', padx=(12, 10), pady=(10, 6))
        self.back_button = self.add_tool(tools, 'back', self.go_back)
        self.up_button = self.add_tool(tools, 'up', self.go_up)
        self.new_button = self.add_tool(tools, 'new', self.new_folder)
        views = Menubutton(tools, image=self.images['views'], relief='flat', borderwidth=1, padx=2, pady=2,
                           highlightthickness=0)
        views.menu = Menu(views, tearoff=False)
        self.shows_details = StringVar(self, 'Details' if FileWindow.details else 'List')
        for name in ('List', 'Details'):
            views.menu.add_radiobutton(label=name, underline=0, variable=self.shows_details, value=name,
                                       command=self.change_view)
        views.config(menu=views.menu)
        views.pack(side='left')

        # the bar on the left
        bar = Frame(self, background=look.DARK_GRAY, relief='sunken', borderwidth=2)
        bar.grid(row=1, column=0, rowspan=4, sticky='nsw', padx=(8, 6), pady=(0, 14))
        self.place = StringVar(self)
        for location in filter(None, (self.home, self.desktop, '/')):
            button = Radiobutton(bar, text=self.name_of(location), compound='top', indicatoron=False,
                                 image=self.images['large ' + self.icon_of(location)],
                                 selectimage=self.images['large ' + self.icon_of(location)],
                                 variable=self.place, value=location, command=lambda to=location: self.on_place(to),
                                 background=look.DARK_GRAY, activebackground=look.DARK_GRAY, foreground='white',
                                 activeforeground='white', selectcolor=look.DARK_GRAY, offrelief='flat',
                                 overrelief='raised', borderwidth=1, highlightthickness=0,
                                 width=look.pixels(self, 84), pady=6)
            button.pack(fill='x', pady=(0, 4))

        # the files
        views = [view(self, self.images, self.on_select, self.accept, self.go_up) for view in (IconView, DetailsView)]
        self.icon_view, self.details_view = views
        self.view = None
        self.change_view()

        # the rows at the bottom
        self.name = StringVar(self)
        self.name_box = ttk.Entry(self, textvariable=self.name, width=34)
        self.name.trace_add('write', self.on_typed)
        self.name_box.bind('<FocusIn>', lambda _: self.choose_folder(None))
        self.type_box = ttk.Combobox(self, state='readonly', values=[self.type_text(i)
                                                                     for i in range(len(self.file_types))])
        self.type_box.bind('<<ComboboxSelected>>', self.on_type)
        rows = [('File name:', 5, self.name_box),
                ('Save as type:' if self.save else 'Files of type:', 8 if self.save else 9, self.type_box)]
        if self.encoding is not None:
            current = self.encoding.get()
            self.encoding_box = ttk.Combobox(self, state='readonly', values=textfile.CHOICES)
            self.encoding_box.set(current or textfile.DEFAULT)
            self.encoding_box.bind('<<ComboboxSelected>>', self.on_encoding)
            rows.append(('Encoding:', 0, self.encoding_box))
        for i, (text, letter, box) in enumerate(rows):
            last = i == len(rows) - 1
            label = Label(self, text=text)
            label.grid(row=2 + i, column=1, sticky='w', padx=(0, 10), pady=(6 if i == 0 else 3, 14 if last else 3))
            box.grid(row=2 + i, column=2, columnspan=2, sticky='ew', pady=(6 if i == 0 else 3, 14 if last else 3))
            look.add_alt_key(self, label, letter, box)

        self.main_button = ttk.Button(self, text='Save' if self.save else 'Open', width=11, default='active',
                                      command=self.accept)
        self.main_button.grid(row=2, column=4, sticky='e', padx=(16, 10), pady=(6, 3))
        look.add_alt_key(self, self.main_button, 0)
        cancel = ttk.Button(self, text='Cancel', width=11, default='normal', command=self.destroy)
        cancel.grid(row=3, column=4, sticky='ne', padx=(16, 10), pady=(3, 14 if len(rows) == 2 else 3))
        ttk.Sizegrip(self).place(relx=1, rely=1, anchor='se')

    def add_tool(self, master, icon, command):
        button = Button(master, image=self.images[icon], relief='flat', overrelief='raised', borderwidth=1,
                        padx=2, pady=2, highlightthickness=0, takefocus=0, command=command)
        button.pack(side='left', padx=(0, 5))
        return button

    # --- going places

    def go(self, location, complain=True, remember=True):
        """Show a folder. Return whether that worked."""
        location = single_slash(location)
        try:
            items = list_folder(location, self.patterns)
        except (OSError, ValueError) as error:  # a name in the settings can be impossible
            log.error('unable to list %s: %s', location, error)
            if complain:
                self.not_accessible(location, error)
            self.place.set(self.location or '')
            return False
        if remember and self.location not in (None, location):
            self.history.append(self.location)
        self.location = location
        self.place.set(location)
        self.show_location()
        self.back_button.config(state='normal' if self.history else 'disabled')
        self.up_button.config(state='disabled' if location == '/' else 'normal')
        self.new_button.config(state='normal' if os.access(location, os.W_OK) else 'disabled')
        self.show_items(items)
        return True

    def show_items(self, items):
        self.choose_folder(None)
        self.chosen_file = None
        self.view.show(items)

    def on_refresh_key(self, _):
        no_answer.clear()  # the drive may be back
        self.refresh()

    def refresh(self):
        """List the files again. The name in the box still belongs to the same file."""
        chosen = self.chosen_file
        if self.go(self.location, remember=False) and chosen:
            self.chosen_file = chosen
            if chosen in self.view.items:
                self.view.select(self.view.items.index(chosen))

    def go_up(self):
        if self.location != '/':
            self.go(os.path.dirname(self.location))

    def go_back(self):
        if self.history:
            self.go(self.history.pop(), remember=False)
            self.back_button.config(state='normal' if self.history else 'disabled')

    def on_place(self, location):
        if location != self.location:
            self.go(location)

    def name_of(self, location):
        names = {'/': 'File System', self.home: 'Home', self.desktop: 'Desktop'}
        return names.get(location) or os.path.basename(location)

    def icon_of(self, location):
        if location == '/' or location in self.drives:
            return 'drive'
        return {self.home: 'home', self.desktop: 'desktop'}.get(location, 'folder')

    def show_location(self):
        """Fill the list at the top: the usual places, with the way to the current folder below one of them."""
        choices = [(0, 'Home', self.home), (1, 'Desktop', self.desktop), (0, 'File System', '/')]
        choices += [(0, self.name_of(path), path) for path in self.drives]
        choices = [choice for choice in choices if choice[2]]

        locations = [location for _, _, location in choices]
        if self.location not in locations:
            above = []
            folder = self.location
            while folder not in locations:
                above.insert(0, folder)
                folder = os.path.dirname(folder)
            i = locations.index(folder)
            depth = choices[i][0] + 1
            choices[i + 1:i + 1] = [(depth + j, self.name_of(path), path) for j, path in enumerate(above)]
            locations = [location for _, _, location in choices]

        self.choices = locations
        self.look_in.config(values=['      ' * depth + name for depth, name, _ in choices])
        i = locations.index(self.location)
        self.look_in.set(choices[i][1])
        self.look_in_icon.config(image=self.images[self.icon_of(self.location)])

    def on_look_in_opens(self):
        """Mark the current place in the list. Its text is indented there, so put back the plain one right after."""
        name = self.look_in.get()
        self.look_in.current(self.choices.index(self.location))
        self.look_in.after_idle(self.look_in.set, name)

    def on_look_in(self, _):
        location = self.choices[self.look_in.current()]
        if not self.go(location):
            self.show_location()
        self.look_in.selection_clear()

    # --- choosing a file

    def change_view(self):
        FileWindow.details = self.shows_details.get() == 'Details'
        view = self.details_view if FileWindow.details else self.icon_view
        if view is self.view:
            return
        old, self.view = self.view, view
        view.grid(row=1, column=1, columnspan=4, sticky='nsew', padx=(0, 10))
        if old:
            old.grid_remove()
            view.show(old.items)
            view.select(old.index)
            view.take_focus()

    def on_select(self):
        """Follow the selection in the list."""
        item = self.view.selected()
        self.choose_folder(item if item and item.is_folder else None)
        if item and not item.is_folder:
            self.fill_in(item.name)
            self.chosen_file = item
            if self.encoding is not None and not self.save:
                self.encoding_was_chosen = False
                try:
                    encoding = in_time(find_encoding, item.path, patience=PATIENCE_FOR_ONE)
                except OSError:
                    encoding = textfile.DEFAULT
                self.encoding_box.set(textfile.choice_for(encoding))

    def choose_folder(self, item):
        self.chosen_folder = item
        if self.save:
            self.main_button.config(text='Open' if item else 'Save')

    def fill_in(self, name):
        self.filling_in = True
        self.name.set(name)
        self.name_box.selection_clear()  # otherwise part of the new name stays marked
        self.filling_in = False

    def on_typed(self, *_):
        if not self.filling_in:
            self.chosen_file = None
            self.choose_folder(None)
            if self.view.index is not None:
                self.view.select(None)

    def on_encoding(self, _):
        self.encoding_was_chosen = True
        self.encoding_box.selection_clear()

    def type_text(self, i):
        name, patterns = self.file_types[i]
        return name if patterns == ('*',) else '%s (%s)' % (name, ';'.join(patterns))

    def pattern_text(self):
        return '*.*' if self.patterns == ('*',) else ';'.join(self.patterns)

    def on_type(self, _):
        self.type_box.selection_clear()
        self.patterns = self.file_types[self.type_box.current()][1]
        if not self.chosen_file and (not self.name.get() or is_pattern(self.name.get())):
            self.fill_in(self.pattern_text())
        self.refresh()

    def on_enter(self, _):
        focused = self.focus_get()
        if isinstance(focused, (Button, ttk.Button)):
            focused.invoke()
        else:
            self.accept()
        return 'break'

    def accept(self):
        """Do what the main button says: open the chosen folder, or finish with the file."""
        if self.chosen_folder:
            self.go(self.chosen_folder.path)
            return
        path = None
        try:
            if self.chosen_file:
                path, exact = self.chosen_file.path, True  # may have characters that cannot be shown
            else:
                path, exact = self.typed_path()
                if not path:
                    return
            if in_time(os.path.isdir, path):
                if self.go(os.path.abspath(path)):
                    self.fill_in(self.first_name)
                    self.name_box.selection_range(0, 'end')
                return
            path = self.check_save(path, exact) if self.save else self.check_open(path, exact)
        except TimeoutError as error:
            self.not_accessible(path or self.name.get(), error)
            path = None
        if not path:
            self.name_box.focus_set()
            self.name_box.selection_range(0, 'end')
            return
        self.result = path
        if self.encoding is not None:
            self.encoding.set(self.encoding_box.get() if self.save or self.encoding_was_chosen else '')
        self.destroy()

    def typed_path(self):
        """Return the path for the name in the box, and whether to take it literally, without adding .txt."""
        text = self.name.get()
        if text != text.strip() and in_time(os.path.lexists, os.path.join(self.location, text)):
            return single_slash(os.path.normpath(os.path.join(self.location, text))), True
        text = text.strip()
        exact = len(text) > 2 and text[0] == text[-1] == '"'
        if exact:
            text = text[1:-1]
        if not text:
            return None, False
        path = os.path.join(self.location, text)
        if not exact and not in_time(os.path.lexists, path):
            if is_pattern(os.path.basename(text)):
                self.use_pattern(os.path.join(self.location, os.path.expanduser(text)), '/' in text)
                return None, False
            path = os.path.join(self.location, os.path.expanduser(text))
        return single_slash(os.path.normpath(path)), exact

    def use_pattern(self, path, has_folder):
        """Show only certain files, for a name like *.log or ~/notes/*.md"""
        folder, pattern = os.path.split(path)
        old, self.patterns = self.patterns, tuple(part.strip() for part in pattern.split(';') if part.strip())
        if not self.go(os.path.normpath(folder) if has_folder else self.location):
            self.patterns = old
            return
        self.fill_in(pattern)
        self.name_box.selection_range(0, 'end')

    def check_open(self, path, exact):
        """Return the path of the file to open, or None after telling the user what is wrong."""
        if not in_time(os.path.exists, path) and not exact and not has_extension(path) \
                and in_time(os.path.exists, path + self.default_extension):
            path += self.default_extension
        if in_time(os.path.isfile, path):
            return path
        if in_time(os.path.exists, path):
            self.complain('%s\nThis is not a file that can be opened.' % path)
        else:
            self.complain('%s\nFile not found.\nPlease verify the correct file name was given.' % path)
        return None

    def check_save(self, path, exact):
        """Return the path to save to, or None if that is impossible or would replace a file to be kept."""
        if not exact and not has_extension(path) and self.patterns != ('*',):
            path += self.default_extension
        if not in_time(os.path.isdir, os.path.dirname(path)):
            self.complain('%s\nPath does not exist.\nPlease verify the correct path was given.' % path)
            return None
        if in_time(os.path.exists, path):
            if not in_time(os.path.isfile, path):
                self.complain('%s\nThere is something else with this name.\nPlease choose another.' % path)
                return None
            if not messagebox.askyesno(self.title(), '%s already exists.\nDo you want to replace it?' % path,
                                       icon='warning', default='no', parent=self):
                return None
        return path

    def not_accessible(self, path, error):
        self.complain('%s is not accessible.\n\n%s.' % (path, getattr(error, 'strerror', None) or error))

    def complain(self, message):
        messagebox.showwarning(self.title(), message, parent=self)

    # --- new folders

    def new_folder(self):
        """Make a folder, and let the user type a name for it."""
        name, count = 'New Folder', 1
        while os.path.lexists(os.path.join(self.location, name)):
            count += 1
            name = 'New Folder (%d)' % count
        try:
            os.mkdir(os.path.join(self.location, name))
        except OSError as error:
            self.complain('Unable to create the folder.\n\n%s.' % error.strerror)
            return
        self.refresh()
        self.select_name(name)
        self.rename(name)

    def select_name(self, name):
        for i, item in enumerate(self.view.items):
            if item.name == name:
                self.view.select(i)
                self.on_select()
                break

    def rename(self, name):
        master, x, y, width, height = self.view.edit_box()
        entry = Entry(master, relief='solid', borderwidth=1, highlightthickness=0, font='TkDefaultFont')
        entry.insert(0, name)
        entry.selection_range(0, 'end')
        entry.place(x=x, y=y, width=width, height=height)
        entry.focus_set()

        def finish(keep):
            if not entry.winfo_exists() or getattr(entry, 'done', False):
                return 'break'
            entry.done = True  # closing it takes the focus away, which would finish it again
            new_name = entry.get().strip()
            entry.destroy()
            self.view.take_focus()
            if keep and new_name not in ('', name):
                self.finish_rename(name, new_name)
            return 'break'

        entry.bind('<Return>', lambda _: finish(True))
        entry.bind('<KP_Enter>', lambda _: finish(True))
        entry.bind('<Escape>', lambda _: finish(False))
        entry.bind('<FocusOut>', lambda _: finish(True))

    def finish_rename(self, name, new_name):
        old, new = (os.path.join(self.location, part) for part in (name, new_name))
        if '/' in new_name or new_name in ('.', '..'):
            self.complain('A folder name cannot be . or .. and cannot contain a slash.')
            return
        if os.path.lexists(new):
            self.complain('Cannot rename %s: There is already something with the name %s.' % (name, new_name))
            return
        try:
            os.rename(old, new)
        except OSError as error:
            self.complain('Cannot rename %s.\n\n%s.' % (name, error.strerror))
            return
        self.refresh()
        self.select_name(new_name)


def single_slash(path):
    """Python keeps two slashes at the start of a path, because some systems give them a meaning. Linux does not."""
    return '/' + path.lstrip('/')


def is_pattern(name):
    return '*' in name or '?' in name


def has_extension(path):
    name = os.path.basename(path)
    return name.startswith('.') or bool(os.path.splitext(name)[1])
