# Python clone of Microsoft's classic text editor.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import logging as log
import os
import re
import shutil
import signal
import subprocess
import sys
import hashlib
import locale
import webbrowser
from functools import wraps
from urllib.parse import quote_plus
from datetime import datetime
from tkinter import Frame, Text, LabelFrame, Menu, Button, Checkbutton, Radiobutton, Label, Entry, font, \
    BooleanVar, IntVar, PhotoImage, TclError, Tk, HORIZONTAL, VERTICAL, WORD, SUNKEN, INSERT, NONE, END, \
    Toplevel, messagebox, READABLE, Spinbox, Listbox, StringVar, Canvas, SEL_FIRST, SEL_LAST, NORMAL, DISABLED
from tkinter import ttk
from tkinter.ttk import Combobox, Sizegrip
import fontpicker
import look
from filewindow import askopenfilename, asksaveasfilename, in_time
import printing
import safefile
import settings
import textfile


def keeps_document(function):
    """For what asks questions about the document. Until it is done, nothing else may put another one in its place."""
    @wraps(function)
    def run(*arguments, **options):
        global IN_USE
        IN_USE += 1
        try:
            return function(*arguments, **options)
        finally:
            IN_USE -= 1
    return run


class Interface(Frame):
    def __init__(self, master=None, *_):
        look.use_classic_look(master)
        Frame.__init__(self, master)
        self.master = master

        # settings variables
        self.word_wrap = BooleanVar()
        self.word_wrap.set(False)
        self.__show_status_bar = BooleanVar()
        self.__show_status_bar.set(False)
        self.fnt = font.Font(family=look.default_font_family(self), size=10)
        self.is_mac = self.tk.call('tk', 'windowingsystem') == 'aqua'

        # last search, shared by Find, Replace and F3
        self.dialog = None
        self.search_string = ''
        self.search_match_case = False
        self.search_up = False
        self.match_length = IntVar(self)

        self.markdown = None  # the window of show_markdown

        self.page_setup = printing.PageSetup(system_language())

        self.last_folder = None  # for the Open and Save As windows on Linux
        self.zero_sign_added = False  # since the file was opened or saved, see note_zero_sign

        self.load_settings()

        # init methods
        self.__init_main_window()
        self.__build_status_bar()
        self.__build_menu_bar()
        self.__bind_shortcuts()
        self.toggle_word_wrap()
        self.restore_window()
        self.__build_context_menu()
        self.can_drop = self.__accept_dropped_files()

        self.mark_saved()

    def __init_main_window(self):
        self.text_area = Text(self.master, undo=True)
        self.text_area.config(font=self.fnt, wrap=WORD)
        self.__init_selection()

        # To add scrollbar
        self.scroll_bar_x = look.scroll_bar(self.master, orient=HORIZONTAL)
        self.scroll_bar_y = look.scroll_bar(self.master, orient=VERTICAL)

        try:
            if os.name == 'nt':
                self.master.wm_iconbitmap(os.path.join(look.IMAGES, 'notepad.ico'))
            else:
                # .ico files only work on Windows
                self.icons = [PhotoImage(master=self.master, file=os.path.join(look.IMAGES, name))
                              for name in ('notepad-icon.png', 'notepad-icon-48.png')]
                self.master.wm_iconphoto(True, *self.icons)
        except TclError as error:
            log.error('unable to set the window icon: %s', error)

        # Set the window text
        self.master.title('Untitled - Notepad')

        # closing the window goes through the same save check as File > Exit
        self.master.protocol('WM_DELETE_WINDOW', self.quit_application)
        if self.is_mac:
            self.master.createcommand('::tk::mac::Quit', self.quit_application)
            self.master.createcommand('::tk::mac::OpenDocument', open_documents)  # from Finder

        # To make the text area auto resizable
        self.master.grid_rowconfigure(0, weight=1)
        self.master.grid_columnconfigure(0, weight=1)

        self.text_area.grid(column=0, row=0, sticky='nsew')

        self.scroll_bar_y.grid(column=1, row=0, sticky='nsew')
        self.scroll_bar_x.grid(column=0, row=1, stic='nsew')

        # Scrollbar will adjust automatically according to the content
        self.scroll_bar_x.config(command=self.text_area.xview)
        self.scroll_bar_y.config(command=self.text_area.yview)
        self.text_area.config(xscrollcommand=self.scroll_bar_x.set, yscrollcommand=self.on_scroll)

        self.text_area.focus()

    def __init_selection(self):
        """Highlight only the selected text.

        Tk fills a selected line all the way to the edge of the window, unlike Notepad. So make its
        own highlight invisible and draw one with a separate tag, see show_selection.
        """
        text_area = self.text_area
        text_area.tag_configure('highlight', background=text_area.cget('selectbackground'),
                                foreground=text_area.cget('selectforeground'))
        text_area.config(selectbackground=text_area.cget('background'),
                         selectforeground=text_area.cget('foreground'),
                         inactiveselectbackground=text_area.cget('background'),
                         selectborderwidth=0)
        text_area.tag_raise('highlight', 'sel')
        self.refresh_id = None
        self.shown_selection = ()

    def __accept_dropped_files(self):
        """Open files that are dropped on the window. Return whether this system can do that."""
        if not load_tkdnd(self.master):
            log.info('drag and drop is off, because tkdnd is not installed')
            return False
        call = self.tk.call
        call('tkdnd::drop_target', 'register', self.master, 'DND_Files')
        call('bind', self.master, '<<Drop:DND_Files>>', self.register(self.on_drop) + ' %D')
        return True

    def on_drop(self, names):
        if is_asking():
            return 'refuse_drop'
        paths = [repair_name(path) for path in self.tk.splitlist(names)]
        # The other program waits until this returns, so any question has to come later
        self.after(1, lambda: open_documents(*paths))
        return 'copy'  # never "move", or the other program may delete the file

    def __build_menu_bar(self):
        # main and submenus
        self.menu_bar = Menu(self.master)
        self.file_menu = Menu(self.menu_bar, tearoff=0)
        self.edit_menu = Menu(self.menu_bar, tearoff=0, postcommand=self.update_edit_menu)
        self.format_menu = Menu(self.menu_bar, tearoff=0)
        self.thisViewMenu = Menu(self.menu_bar, tearoff=0)
        self.help_menu = Menu(self.menu_bar, tearoff=0)

        # File Menu
        self.menu_bar.add_cascade(label='File', underline=0, menu=self.file_menu)
        self.file_menu.add_command(label='New', underline=0, accelerator=self.shortcut_label('N'), command=new_file)
        self.file_menu.add_command(label='Open...', underline=0, accelerator=self.shortcut_label('O'),
                                   command=open_file)
        self.file_menu.add_command(label='Save', underline=0, accelerator=self.shortcut_label('S'), command=save_file)
        self.file_menu.add_command(label='Save As...', underline=5, command=save_file_as)
        self.file_menu.add_separator()
        self.file_menu.add_command(label='Page Setup...', underline=8, command=self.show_page_setup)
        self.file_menu.add_command(label='Print...', underline=0, accelerator=self.shortcut_label('P'),
                                   command=self.show_print)
        self.file_menu.add_separator()
        self.file_menu.add_command(label='Exit', underline=1, command=self.quit_from_menu)

        # Edit Menu
        self.menu_bar.add_cascade(label='Edit', underline=0, menu=self.edit_menu)
        self.edit_menu.add_command(label='Undo', underline=0, accelerator=self.shortcut_label('Z'), command=self.undo)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label='Cut', underline=2, accelerator=self.shortcut_label('X'), command=self.cut)
        self.edit_menu.add_command(label='Copy', underline=0, accelerator=self.shortcut_label('C'), command=self.copy)
        self.edit_menu.add_command(label='Paste', underline=0, accelerator=self.shortcut_label('V'), command=self.paste)
        self.edit_menu.add_command(label='Delete', underline=2, accelerator='Del', command=self.delete)
        self.edit_menu.add_command(label='Search with Bing...', underline=0, accelerator=self.shortcut_label('B'),
                                   command=self.search_selected_text)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label='Find...', underline=0, accelerator=self.shortcut_label('F'),
                                   command=self.show_find)
        self.edit_menu.add_command(label='Find Next', underline=5, accelerator='F3', command=self.find_next)
        self.edit_menu.add_command(label='Replace...', underline=0, accelerator=self.shortcut_label('H'),
                                   command=self.show_find_replace)
        self.edit_menu.add_command(label='Go To...', underline=0, accelerator=self.shortcut_label('G'),
                                   command=self.show_goto)
        self.edit_menu.add_separator()
        self.edit_menu.add_command(label='Select All', underline=7, accelerator=self.shortcut_label('A'),
                                   command=lambda: self.select_all())
        self.edit_menu.add_command(label='Time/Date', underline=5, accelerator='F5', command=self.time_date)

        # Format Menu
        self.menu_bar.add_cascade(label='Format', underline=1, menu=self.format_menu)
        self.format_menu.add_checkbutton(label='Word Wrap', underline=0, variable=self.word_wrap,
                                         command=self.toggle_word_wrap)
        self.format_menu.add_command(label='Font...', underline=0, command=self.set_font)

        # View Menu
        self.menu_bar.add_cascade(label='View', underline=0, menu=self.thisViewMenu)
        self.thisViewMenu.add_checkbutton(label='Status Bar', underline=0, variable=self.__show_status_bar,
                                          command=self.toggle_status_bar)

        # Help Menu
        self.menu_bar.add_cascade(label='Help', underline=0, menu=self.help_menu)
        self.help_menu.add_command(label='View Help', underline=5, command=self.get_help)
        self.help_menu.add_separator()
        self.help_menu.add_command(label='About Notepad', underline=0, command=show_about)

        if look.is_x11(self):
            self.menu_bar.config(borderwidth=0)
            self.menu_gap = PhotoImage(master=self, width=look.pixels(self, 16), height=1)
            for menu in (self.file_menu, self.edit_menu, self.format_menu, self.thisViewMenu, self.help_menu):
                look.space_out_menu(menu, self.menu_gap)
        self.master.config(menu=self.menu_bar)

    def __build_context_menu(self):
        # Built once and never destroyed. Tk keeps track of the open menu, and when that disappears
        # the menus at the top get stuck.
        # It has no shortcuts, as in Notepad.
        menu = self.context_menu = Menu(self.master, tearoff=0)
        menu.add_command(label='Undo', underline=2, command=self.undo)
        menu.add_separator()
        menu.add_command(label='Cut', underline=2, command=self.cut)
        menu.add_command(label='Copy', underline=0, command=self.copy)
        menu.add_command(label='Paste', underline=0, command=self.paste)
        menu.add_command(label='Delete', underline=2, command=self.delete)
        menu.add_separator()
        menu.add_command(label='Select All', underline=2, command=self.select_all)
        menu.add_separator()
        menu.add_command(label='Search with Bing...', underline=0, command=self.search_selected_text)
        if look.is_x11(self):
            look.space_out_menu(menu, self.menu_gap)

    def show_context_menu(self, event):
        self.gray_out(self.context_menu)
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def set_font(self):
        fnt = fontpicker.ask_font(self.master,
                                  family=self.fnt.actual(option='family'),
                                  size=self.fnt.cget('size'),
                                  weight=self.fnt.cget('weight'),
                                  slant=self.fnt.cget('slant'))

        if fnt:
            self.fnt = font.Font(family=fnt['family'],
                                 size=int(fnt['size']),
                                 weight=fnt['weight'],
                                 slant=fnt['slant'])

            self.text_area.config(font=self.fnt)

    def __build_status_bar(self):
        # An empty part, the position, and the line endings, which are the one thing borrowed from Windows 10
        self.status_bar = Frame(self.master)
        for column, weight in ((0, 2), (1, 1), (2, 1)):
            self.status_bar.grid_columnconfigure(column, weight=weight, uniform='part')
        Label(self.status_bar, bd=1, relief=SUNKEN).grid(row=0, column=0, sticky='nsew', padx=(0, 2))
        self.position = Label(self.status_bar, text='  Ln 1, Col 1', bd=1, relief=SUNKEN, anchor='w', width=1)
        self.position.grid(row=0, column=1, sticky='nsew', padx=(0, 2))
        self.line_ending = Label(self.status_bar, bd=1, relief=SUNKEN, anchor='w', width=1)
        self.line_ending.grid(row=0, column=2, sticky='nsew')

        # For resizing the window, in the corner of the scroll bars or of the status bar. A Mac has none.
        self.grips = []
        if not self.is_mac:
            corner, end = Sizegrip(self.master), Sizegrip(self.status_bar)
            corner.grid(row=1, column=1, sticky='se')
            end.place(relx=1, rely=1, anchor='se', x=-1, y=-1)
            self.grips = [corner, end]
        self.toggle_status_bar()

    def toggle_status_bar(self):
        # Notepad has no status bar while word wrap is on
        shown = self.__show_status_bar.get() and not self.word_wrap.get()
        if shown:
            self.status_bar.grid(column=0, row=2, columnspan=2, sticky='sew')
        else:
            self.status_bar.grid_forget()
        if self.grips:
            if shown or self.word_wrap.get():
                self.grips[0].grid_remove()
            else:
                self.grips[0].grid()

    def toggle_word_wrap(self):
        """Turn word wrap on or off, and with it the features that depend on it, as in Notepad."""
        wrap = self.word_wrap.get()
        self.text_area.config(wrap=WORD if wrap else NONE)
        if wrap:
            self.scroll_bar_x.grid_forget()
        else:
            self.scroll_bar_x.grid(column=0, row=1, sticky='nsew')

        state = DISABLED if wrap else NORMAL
        self.edit_menu.entryconfig('Go To...', state=state)
        self.thisViewMenu.entryconfig('Status Bar', state=state)
        self.toggle_status_bar()
        self.refresh()

    def update_edit_menu(self):
        """Gray out what cannot be used right now. Runs when the menu opens."""
        self.gray_out(self.edit_menu)
        has_text = self.text_area.compare('1.0', '<', 'end-1c')
        for label in ('Find...', 'Find Next'):
            self.edit_menu.entryconfig(label, state=NORMAL if has_text else DISABLED)

    def gray_out(self, menu):
        """Do that for the commands that the Edit menu and the right-click menu share."""
        try:
            can_paste = bool(self.clipboard_get())
        except TclError:
            can_paste = False
        selected = bool(self.text_area.tag_ranges('sel'))

        for label, usable in (('Undo', self.text_area.edit('canundo')), ('Cut', selected), ('Copy', selected),
                              ('Paste', can_paste), ('Delete', selected), ('Search with Bing...', selected)):
            menu.entryconfig(label, state=NORMAL if usable else DISABLED)

    def shortcut_label(self, key):
        """Return the text the menus show for a shortcut."""
        if not self.is_mac:
            return 'Ctrl+' + key
        # Command+H always hides the app on a Mac. Option would turn the letter into a symbol.
        return 'Shift-Command-H' if key == 'H' else 'Command-' + key

    def __bind_shortcuts(self):
        shortcuts = {
            'a': self.select_all,
            'b': self.search_selected_text,
            'f': self.show_find,
            'g': self.show_goto,
            'h': self.show_find_replace,
            'm': self.show_markdown,
            'n': new_file,
            'o': open_file,
            'p': self.show_print,
            's': save_file,
        }

        if self.is_mac:
            modifier = 'Command'
            del shortcuts['h'], shortcuts['m']
            self.bind_shortcut('<Command-H>', self.show_find_replace)
            self.bind_shortcut('<Control-m>', self.show_markdown)  # Command+M minimizes a window
        else:
            modifier = 'Control'
            # Tk gives these keys Emacs meanings, such as deleting text. Notepad does nothing.
            for key in 'dektwy':
                shortcuts[key] = lambda *_: None

        for key, command in shortcuts.items():
            # the upper case version is what arrives with Shift or Caps Lock
            self.bind_shortcut('<%s-%s>' % (modifier, key), command)
            self.bind_shortcut('<%s-%s>' % (modifier, key.upper()), command)

        self.master.bind_class('Text', '<F5>', self.time_date)
        self.master.bind_class('Text', '<F3>', self.find_next)
        self.text_area.bind('<Any-KeyPress>', self.on_key)
        for event in ('<ButtonRelease-1>', '<B1-Motion>', '<<Selection>>', '<<Undo>>', '<<Redo>>',
                      '<<Cut>>', '<Configure>'):
            self.text_area.bind(event, self.refresh)
        self.text_area.bind('<Button-1>', self.on_click)
        self.text_area.bind('<Button-3>', self.show_context_menu)
        if self.is_mac:
            # Tk 8.6 calls the right button 2 on a Mac, where Control and a click means the same
            self.text_area.bind('<Button-2>', self.show_context_menu)
            self.text_area.bind('<Control-Button-1>', self.show_context_menu)
        # not on the text area itself, where it would run for Ctrl+Y as well
        self.master.bind_class('Text', '<<Paste>>', self.on_paste)
        self.master.bind_class('Text', '<<PasteSelection>>', self.on_middle_click)

    def bind_shortcut(self, sequence, command):
        def run(event):
            command(event)
            self.refresh()
            return 'break'  # keep Tk's own action for this key from running as well

        self.text_area.bind(sequence, run)

    def quit_from_menu(self):
        # Tk crashes if the menu is gone before it is done with it. A program that waits for Notepad, such as
        # crontab -e, then throws the text away.
        self.after(1, self.quit_application)

    def ask_before_logout(self):
        """Do what Notepad does when the computer is about to log out or shut down."""
        if os.name == 'nt':
            # Windows tells Tk, which passes it on by this name. Windows then ends Notepad itself, or leaves it open
            # if another program stops the logout.
            self.master.protocol('WM_SAVE_YOURSELF', self.on_logout)
        elif not self.is_mac:  # a Mac quits its programs the normal way
            # Python only gets to see a signal once Tk has something to do, so let the signal wake it up
            self.signals, writer = os.pipe()
            os.set_blocking(writer, False)
            self.tk.createfilehandler(self.signals, READABLE, self.on_signal)
            signal.set_wakeup_fd(writer)
            signal.signal(signal.SIGTERM, lambda *_: None)

    def on_logout(self):
        if not is_asking() and confirm_close():
            self.save_settings()

    def on_signal(self, *_):
        # Other signals, such as Ctrl+C in a terminal, arrive here as well
        if signal.SIGTERM in os.read(self.signals, 4096):
            self.after(1, self.on_terminate)

    def on_terminate(self):
        if not is_asking():
            self.quit_application()
        elif not self.has_changed():
            # There is nothing to lose, so end at once, as any program does
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            os.kill(os.getpid(), signal.SIGTERM)

    @keeps_document
    def quit_application(self):
        if not confirm_close():
            return
        self.save_settings()
        self.master.destroy()
        sys.exit()

    def load_settings(self):
        """Pick up where the last session ended. Ignore anything that makes no sense."""
        values = settings.load()
        self.word_wrap.set(settings.flag(values, 'word_wrap'))
        self.__show_status_bar.set(settings.flag(values, 'status_bar'))

        size = settings.number(values, 'font_size', 1, fontpicker.LARGEST_SIZE)
        if size:
            self.fnt = font.Font(family=settings.text(values, 'font_family') or self.fnt.cget('family'),
                                 size=int(size),
                                 weight='bold' if settings.flag(values, 'font_bold') else 'normal',
                                 slant='italic' if settings.flag(values, 'font_italic') else 'roman')

        setup = printing.PageSetup(system_language())
        paper = settings.text(values, 'paper')
        setup.paper = paper if paper in printing.PAPERS else setup.paper
        setup.landscape = settings.flag(values, 'landscape')
        setup.header = settings.text(values, 'header', setup.header)
        setup.footer = settings.text(values, 'footer', setup.footer)
        for side in ('left', 'right', 'top', 'bottom'):
            setattr(setup, side, settings.number(values, 'margin_' + side, 0, 10000, getattr(setup, side)))
        if setup.fits():
            self.page_setup = setup

        self.window_size = {name: settings.number(values, 'window_' + name, -100000, 100000)
                            for name in ('width', 'height', 'x', 'y')}

        self.last_folder = settings.folder(values, 'last_folder')

    def remember_folder(self, path):
        """Note where a file was opened or saved. Only Linux needs it, the others keep track by themselves."""
        if look.is_x11(self):
            self.last_folder = os.path.dirname(os.path.abspath(path))

    def restore_window(self):
        width, height, x, y = (self.window_size[name] for name in ('width', 'height', 'x', 'y'))
        if None in (width, height, x, y):
            return
        master = self.master
        width = int(min(max(width, 200), master.winfo_screenwidth()))
        height = int(min(max(height, 100), master.winfo_screenheight()))
        geometry = '%dx%d' % (width, height)

        # leave the place to the system if the title bar would be off the screen, say after unplugging one
        left, top = master.winfo_vrootx(), master.winfo_vrooty()
        right = left + max(master.winfo_vrootwidth(), master.winfo_screenwidth())
        bottom = top + max(master.winfo_vrootheight(), master.winfo_screenheight())
        if left - width + 100 <= x <= right - 100 and top <= y <= bottom - 100:
            geometry += '+%d+%d' % (x, y)
        if os.name == 'nt':
            # Let the menu bar settle first. It would take its height from the window every time.
            master.update_idletasks()
        master.geometry(geometry)

    def remember_window(self):
        """Note the size and place of the window, unless it is maximized or minimized."""
        maximized = self.master.state() != 'normal'
        if self.tk.call('tk', 'windowingsystem') == 'x11':
            maximized = maximized or bool(self.master.attributes('-zoomed'))
        match = re.match(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$', self.master.geometry())
        if match and not maximized:
            self.window_size = dict(zip(('width', 'height', 'x', 'y'), map(int, match.groups())))

    def save_settings(self):
        self.remember_window()
        setup = self.page_setup
        values = {
            'word_wrap': self.word_wrap.get(),
            'status_bar': self.__show_status_bar.get(),
            'font_family': self.fnt.cget('family'),
            'font_size': abs(self.fnt.cget('size')),
            'font_bold': self.fnt.cget('weight') == 'bold',
            'font_italic': self.fnt.cget('slant') == 'italic',
            'paper': setup.paper,
            'landscape': setup.landscape,
            'header': setup.header,
            'footer': setup.footer,
        }
        for side in ('left', 'right', 'top', 'bottom'):
            values['margin_' + side] = getattr(setup, side)
        for name, value in self.window_size.items():
            if value is not None:
                values['window_' + name] = value
        if self.last_folder:
            values['last_folder'] = self.last_folder
        settings.save(values)

    def undo(self, *_):
        self.text_area.event_generate('<<Undo>>')

    def on_click(self, *_):
        self.refresh()

    def on_scroll(self, first, last):
        self.scroll_bar_y.set(first, last)
        self.refresh()

    def refresh(self, *_):
        """Update the status bar and the highlight, once Tk has finished moving the cursor."""
        if self.refresh_id is None:
            self.refresh_id = self.after_idle(self.refresh_now)

    def destroy(self):
        if self.refresh_id is not None:
            self.after_cancel(self.refresh_id)
        self.refresh_id = 'closed'  # so that nothing is scheduled any more
        Frame.destroy(self)

    def refresh_now(self):
        self.refresh_id = None
        self.update_status_bar()
        self.show_selection()

    def update_status_bar(self):
        self.line_ending.config(text='  ' + textfile.describe_line_ending(LINE_ENDING, MIXED_LINES))
        row, col = map(int, self.text_area.index(INSERT).split('.'))
        self.position.config(text='  Ln %d, Col %d' % (row, col + 1))

    def show_selection(self):
        """Highlight the selected text that is on the screen, line by line."""
        text_area = self.text_area
        shown = self.visible_selection() if text_area.tag_ranges('sel') else ()

        # Compare with what is there, because this also runs after every key press and scroll
        if shown != tuple(str(index) for index in text_area.tag_ranges('highlight')):
            text_area.tag_remove('highlight', '1.0', END)
            if shown:
                text_area.tag_add('highlight', *shown)

    def visible_selection(self):
        """Return the start and end of each piece of selected text on the screen."""
        text_area = self.text_area
        first, last = text_area.index(SEL_FIRST), text_area.index(SEL_LAST)
        bottom = text_area.index('@0,%d' % text_area.winfo_height())
        pieces = []

        start = text_area.index('@0,0 display linestart')
        while text_area.compare(start, '<=', bottom) and text_area.compare(start, '<', last):
            # the last character of a line on the screen: a line break, or where word wrap split it
            end = text_area.index(start + ' display lineend')
            following = text_area.index(end + '+1c')
            if not text_area.get(end).isspace():
                end = following

            piece_start = first if text_area.compare(first, '>', start) else start
            piece_end = last if text_area.compare(last, '<', end) else end
            if text_area.compare(piece_start, '<', piece_end):
                if pieces and pieces[-1] == piece_start:
                    pieces[-1] = piece_end  # Tk joins pieces that touch
                else:
                    pieces += [piece_start, piece_end]

            if text_area.compare(following, '<=', start):
                break
            start = following
        return tuple(pieces)

    def cut(self, *_):
        self.text_area.event_generate('<<Cut>>')

    def copy(self, *_):
        self.text_area.event_generate('<<Copy>>')

    def paste(self, *_):
        self.text_area.event_generate('<<Paste>>')

    def on_paste(self, _):
        """Paste over the selection. On Linux, Tk would keep the selected text."""
        try:
            self.insert_text(self.clipboard_get())
        except TclError:
            log.info('nothing to paste')
        return 'break'

    def on_middle_click(self, event):
        """Paste what is selected in any program, as on every Linux desktop. The selection stays."""
        try:
            # from Tk, where dragging with this button scrolls
            if self.tk.getboolean(self.tk.globalgetvar('::tk::Priv(mouseMoved)')):
                return 'break'
        except TclError:
            pass  # it has not moved yet
        try:
            text = self.selection_get()
        except TclError:
            log.info('nothing to paste')
            return 'break'
        self.text_area.focus()
        self.text_area.mark_set(INSERT, '@%d,%d' % (event.x, event.y))
        self.insert_text(text, keep_selection=True)
        return 'break'

    def on_key(self, event):
        self.note_zero_sign(event.char)
        self.refresh()

    def note_zero_sign(self, text):
        """Remember that the sign for a zero byte was typed or pasted, so that saving asks what is meant."""
        if ZERO_SIGN and ZERO_SIGN in text:
            self.zero_sign_added = True

    def insert_text(self, text, keep_selection=False):
        """Insert text at the cursor, in place of the selection, as a single undo step."""
        text = textfile.split_line_ending(text)[0]
        self.note_zero_sign(text)
        self.begin_undo_step()
        if self.text_area.tag_ranges('sel') and not keep_selection:
            self.text_area.delete(SEL_FIRST, SEL_LAST)
        self.text_area.insert(INSERT, text)
        self.end_undo_step()
        self.text_area.see(INSERT)
        self.refresh()

    def select_all(self, *_):
        self.text_area.tag_add('sel', '1.0', 'end-1c')

    def delete(self, *_):
        self.text_area.event_generate('<Delete>')

    def search_selected_text(self, *_):
        try:
            s = self.text_area.get(SEL_FIRST, SEL_LAST)
            if s is not None:
                search_with_bing(s)
            else:
                log.debug('selection was empty, not searching with bing')
        except TclError:
            print('TclError - Probably because nothing was selected ')

    def time_date(self, *_):
        now = datetime.now()
        self.insert_text(now.strftime("%I:%M %p %m/%d/%Y"))

    def show_find(self, *_):
        self.show_dialog(FindWindow)

    def show_find_replace(self, *_):
        self.show_dialog(FindReplaceWindow)

    def show_goto(self, *_):
        if not self.word_wrap.get():
            self.show_dialog(GotoWindow)

    def show_page_setup(self):
        self.show_dialog(PageSetupWindow)

    def show_print(self, *_):
        self.show_dialog(PrintWindow)

    def show_markdown(self, *_):
        """Show the document as formatted Markdown in another window, or show it again there.

        This is the only way to get there. No version of Notepad worth copying has it, so it is not in a menu."""
        from mdview import MarkdownView  # only now, to start faster
        if self.markdown is None or not self.markdown.winfo_exists():
            window = Toplevel(self.master)
            window.withdraw()
            if os.name == 'nt':
                window.wm_iconbitmap(os.path.join(look.IMAGES, 'notepad.ico'))
            window.geometry('%dx%d' % (self.master.winfo_width(), self.master.winfo_height()))
            window.bind('<Escape>', lambda _: window.destroy())
            self.markdown = MarkdownView(window, look.scroll_bar)
            self.markdown.pack(fill='both', expand=True)
            look.place_over(window, self.master)
            window.update_idletasks()
        window = self.markdown.master
        window.title((os.path.basename(FILE) or 'Untitled') + ' - Markdown')
        self.markdown.show(self.get_text())
        window.lift()
        self.markdown.text.focus()

    def print_font(self):
        return printing.Font(self.fnt.actual('family'), abs(self.fnt.cget('size')),
                             self.fnt.cget('weight') == 'bold', self.fnt.cget('slant') == 'italic')

    def show_dialog(self, window_class):
        """Open a dialog, or go back to it if it is already open. Only one is open at a time."""
        if self.dialog is not None and self.dialog.winfo_exists():
            if type(self.dialog) is window_class:
                self.dialog.lift()
                self.dialog.first_field.focus()
                return
            self.dialog.quit()
        self.dialog = window_class(master=self)
        look.place_over(self.dialog, self.master)
        self.dialog.first_field.focus()

    @staticmethod
    def get_help():
        search_with_bing("get help with notepad in windows 10")

    def run(self):
        # Run main application
        self.master.mainloop()

    def set_title(self, string):
        self.master.title(string + ' - Notepad')

    def clear_text(self):
        self.text_area.delete(1.0, END)

    def get_text(self):
        # Tk always keeps one extra newline at the end, which is not part of the document
        return self.text_area.get('1.0', 'end-1c')

    def write_text(self, text, start_index=1.0):
        self.text_area.insert(start_index, text)

    def load_text(self, text):
        """Replace the whole document, so that undo cannot go back past this point. Return what is there now."""
        self.clear_text()
        self.write_text(text)
        self.text_area.edit_reset()
        self.text_area.mark_set(INSERT, '1.0')
        self.text_area.see(INSERT)
        shown = self.mark_saved()
        self.refresh()
        return shown

    def add_log_entry(self):
        """Start a new entry at the end of a .LOG file."""
        self.text_area.mark_set(INSERT, END)
        if self.text_area.get('end-2c') != '\n':
            self.text_area.insert(INSERT, '\n')
        self.time_date()
        self.insert_text('\n')

    def mark_saved(self):
        """Remember the text as it is now, and return it."""
        text = self.get_text()
        self.last_hash = get_signature(text)
        self.zero_sign_added = False
        return text

    def find_next(self, *_):
        """Repeat the last search, or ask for one."""
        if self.search_string:
            self.find()
        else:
            self.show_find()

    def find(self):
        """Select the next match. Return False, and say so, if there is none."""
        match = self.search_backwards() if self.search_up else self.search_forwards(self.selection_end())

        if match is None:
            messagebox.showinfo('Notepad', 'Cannot find "%s"' % self.search_string, parent=self.dialog_parent())
            return False

        start, end = match
        self.text_area.tag_remove('sel', '1.0', END)
        self.text_area.tag_add('sel', start, end)
        self.text_area.mark_set(INSERT, end)
        self.text_area.see(INSERT)
        self.refresh()
        return True

    def dialog_parent(self):
        if self.dialog is not None and self.dialog.winfo_exists():
            return self.dialog
        return self.master

    def selection_start(self):
        return self.text_area.index(SEL_FIRST if self.text_area.tag_ranges('sel') else INSERT)

    def selection_end(self):
        return self.text_area.index(SEL_LAST if self.text_area.tag_ranges('sel') else INSERT)

    def search(self, start, stop, backwards=False):
        """Return where the first match starts, or '' if there is none, and set match_length."""
        if self.search_match_case:
            options = {'exact': True}
            pattern = self.search_string
        else:
            # Tk 8.6 crashes on a plain nocase search if the text has emoji, but not on a regexp
            # one. '***=' makes the rest of a regexp literal.
            options = {'regexp': True, 'nocase': True}
            pattern = '***=' + self.search_string
        return self.text_area.search(pattern, start, stopindex=stop, backwards=backwards,
                                     count=self.match_length, **options)

    def search_forwards(self, index):
        """Return the start and end of the first match from index on, or None."""
        start = self.search(index, END)
        if not start:
            return None
        return start, self.match_end(start)

    def match_end(self, start):
        """Return where a match ends that search has just found.

        Tk 8.6 counts an emoji as two columns, also in match_length, but as one character. So start+2c would take
        the character after an emoji too. A match never goes on in the next line."""
        line, column = str(start).split('.')
        return self.text_area.index('%s.%d' % (line, int(column) + self.match_length.get()))

    def search_backwards(self):
        """Return the start and end of the last match that ends before the selection, or None."""
        limit = self.selection_start()
        start = limit
        while True:
            start = self.search(start, '1.0', backwards=True)
            if not start:
                return None
            end = self.match_end(start)
            if self.text_area.compare(end, '<=', limit):
                return start, end

    def replace(self, replacement):
        """Replace the selected match, if there is one, and move on to the next."""
        if self.text_area.tag_ranges('sel'):
            start, end = self.selection_start(), self.selection_end()
            if self.search_forwards(start) == (start, end):
                self.begin_undo_step()
                self.text_area.mark_set(INSERT, self.replace_range(start, end, replacement))
                self.end_undo_step()
        self.find()

    def replace_all(self, replacement):
        """Replace every match in the document, as a single undo step."""
        self.begin_undo_step()
        match = self.search_forwards('1.0')
        found = match is not None
        while match is not None:
            match = self.search_forwards(self.replace_range(match[0], match[1], replacement))
        self.end_undo_step()
        self.refresh()

        if not found:
            messagebox.showinfo('Notepad', 'Cannot find "%s"' % self.search_string, parent=self.dialog_parent())

    def begin_undo_step(self):
        self.text_area.config(autoseparators=False)
        self.text_area.edit_separator()

    def end_undo_step(self):
        self.text_area.edit_separator()
        self.text_area.config(autoseparators=True)

    def replace_range(self, start, end, replacement):
        """Swap the text between two positions. Return where the new text ends."""
        self.note_zero_sign(replacement)
        self.text_area.mark_set('replaced', end)  # moves along to the end of the inserted text
        self.text_area.insert(end, replacement)
        self.text_area.delete(start, end)
        return self.text_area.index('replaced')

    def has_changed(self):
        return get_signature(self.get_text()) != self.last_hash


class Dialog(Toplevel):
    """A small window where Enter presses the main button and Esc closes it."""

    def __init__(self, master, title, **kwargs):
        Toplevel.__init__(self, master, **kwargs)
        self.withdraw()  # until it is complete and in its place, see show_dialog

        self.master = master
        self.first_field = None  # set by subclasses
        self.main_button = None  # set by subclasses

        self.title(title)
        self.resizable(False, False)
        self.transient(master.master)
        self.protocol('WM_DELETE_WINDOW', self.quit)

        if os.name == 'nt':
            self.wm_iconbitmap(os.path.join(look.IMAGES, 'transparent.ico'))

        self.bind('<Return>', self.on_enter)
        self.bind('<KP_Enter>', self.on_enter)
        self.bind('<Escape>', self.quit)

    def set_size(self, width, height):
        """Set the size in dialog units, for a window that is laid out with put()."""
        x_unit, y_unit = look.dialog_units(self)
        self.config(width=round(width * x_unit), height=round(height * y_unit))

    def put(self, widget, x, y, width, height):
        """Place something in the window, in dialog units like in Windows."""
        x_unit, y_unit = look.dialog_units(self)
        widget.place(x=round(x * x_unit), y=round(y * y_unit), width=round(width * x_unit),
                     height=round(height * y_unit))
        return widget

    def on_enter(self, _):
        focused = self.focus_get()
        button = focused if isinstance(focused, (Button, ttk.Button)) else self.main_button
        button.invoke()
        return 'break'

    def quit(self, *_):
        self.destroy()
        self.master.text_area.focus()


class GotoWindow(Dialog):
    def __init__(self, master, **kwargs):
        Dialog.__init__(self, master, 'Go To Line', **kwargs)

        label = Label(self, text='Line Number:', anchor='w', padx=0, pady=0)
        self.set_size(130, 56)
        self.put(label, 10, 7, 68, 10)
        self.entry_line = self.first_field = self.put(Entry(self), 10, 19, 110, 12)
        self.entry_line.insert(0, master.text_area.index(INSERT).split('.')[0])
        self.entry_line.selection_range(0, END)
        self.entry_line.focus()
        look.add_alt_key(self, label, 0, self.entry_line)

        # go to, cancel buttons
        self.main_button = self.put(ttk.Button(self, text='Go To', default='active', command=self.goto), 35, 35, 40, 14)
        self.put(ttk.Button(self, text='Cancel', default='normal', command=self.quit), 80, 35, 40, 14)

    def goto(self):
        text_area = self.master.text_area
        last_line = int(text_area.index('end-1c').split('.')[0])

        try:
            line = int(self.entry_line.get())
        except ValueError:
            line = 0

        if not 1 <= line <= last_line:
            messagebox.showinfo('Notepad - Go To Line', 'Enter a line number from 1 to %d.' % last_line, parent=self)
            self.entry_line.selection_range(0, END)
            self.entry_line.focus()
            return

        text_area.tag_remove('sel', '1.0', END)
        text_area.mark_set(INSERT, '%d.0' % line)
        text_area.see(INSERT)
        self.master.refresh()
        self.quit()


class SearchDialog(Dialog):
    """What Find and Replace have in common. The sizes are those of Windows, in dialog units."""

    SIZE = BOX = BUTTONS = MATCH_CASE = None  # set by subclasses

    def __init__(self, master, title, **kwargs):
        Dialog.__init__(self, master, title, **kwargs)
        self.set_size(*self.SIZE)

        self.match_case = BooleanVar(self, master.search_match_case)

        label = self.add_label('Find what:', 8)
        # exportselection would clear the match selected in the document
        self.entry_find = self.first_field = self.add_box(7)
        self.entry_find.insert(0, master.search_string)
        self.entry_find.selection_range(0, END)
        self.entry_find.focus()
        look.add_alt_key(self, label, 2, self.entry_find)

        self.buttons = []
        self.main_button = self.add_button('Find Next', self.find, 0)
        self.main_button.config(default='active')
        self.search_buttons = [self.main_button]  # only usable when there is something to search for

        self.entry_find.config(validate='key', validatecommand=(self.register(self.on_edit), '%P'))

    def add_label(self, text, y):
        return self.put(Label(self, text=text, anchor='w', padx=0, pady=0), 4, y, self.BOX[0] - 5, 10)

    def add_box(self, y):
        x, width = self.BOX
        return self.put(Entry(self, exportselection=False), x, y, width, 12)

    def add_button(self, text, command, alt_key=None):
        x, y, step = self.BUTTONS
        button = ttk.Button(self, text=text, default='normal', command=command)
        self.put(button, x, y + step * len(self.buttons), 50, 14)
        self.buttons.append(button)
        if alt_key is not None:
            look.add_alt_key(self, button, alt_key)
        return button

    def add_match_case(self):
        check = Checkbutton(self, text='Match case', variable=self.match_case, anchor='w', padx=0, pady=0)
        self.put(check, *self.MATCH_CASE, 64, 12)
        look.add_alt_key(self, check, 6)

    def on_edit(self, new_text):
        self.enable_buttons(new_text)
        return True

    def enable_buttons(self, search_string):
        for button in self.search_buttons:
            button.config(state=NORMAL if search_string else DISABLED)

    def remember_search(self):
        self.master.search_string = self.entry_find.get()
        self.master.search_match_case = self.match_case.get()

    def find(self):
        self.remember_search()
        self.master.find()


class FindReplaceWindow(SearchDialog):
    SIZE = 230, 78
    BOX = 54, 114  # left and width
    BUTTONS = 174, 5, 17  # left, top and distance
    MATCH_CASE = 4, 58

    def __init__(self, master, **kwargs):
        SearchDialog.__init__(self, master, 'Replace', **kwargs)

        label = self.add_label('Replace with:', 26)
        self.entry_replace = self.add_box(25)
        look.add_alt_key(self, label, 2, self.entry_replace)

        self.search_buttons.append(self.add_button('Replace', self.replace, 0))
        self.search_buttons.append(self.add_button('Replace All', self.replace_all, 8))
        self.add_button('Cancel', self.quit)
        self.add_match_case()
        self.enable_buttons(self.entry_find.get())

    def remember_search(self):
        SearchDialog.remember_search(self)
        self.master.search_up = False  # Replace has no direction, it always goes down

    def replace(self):
        self.remember_search()
        self.master.replace(self.entry_replace.get())

    def replace_all(self):
        self.remember_search()
        self.master.replace_all(self.entry_replace.get())


class FindWindow(SearchDialog):
    SIZE = 236, 62
    BOX = 47, 128
    BUTTONS = 182, 5, 18
    MATCH_CASE = 4, 42

    def __init__(self, master, **kwargs):
        SearchDialog.__init__(self, master, 'Find', **kwargs)

        self.direction_up = BooleanVar(self, master.search_up)

        self.add_button('Cancel', self.quit)
        self.add_match_case()

        # directional radiobutton
        self.put(LabelFrame(self, text='Direction'), 100, 24, 75, 30)
        up, down = (Radiobutton(self, text=text, variable=self.direction_up, value=value, anchor='w', padx=0, pady=0)
                    for text, value in (('Up', True), ('Down', False)))
        # slightly wider than in Windows, because Tk needs more room
        self.put(up, 104, 37, 28, 12)
        self.put(down, 133, 37, 38, 12)
        look.add_alt_key(self, up, 0)
        look.add_alt_key(self, down, 0)

        self.enable_buttons(self.entry_find.get())

    def remember_search(self):
        SearchDialog.remember_search(self)
        self.master.search_up = self.direction_up.get()


class PageSetupWindow(Dialog):
    def __init__(self, master, **kwargs):
        Dialog.__init__(self, master, 'Page Setup', **kwargs)

        setup = master.page_setup
        self.unit = printing.INCH if setup.inches else printing.MILLIMETER

        paper_box = LabelFrame(self, text='Paper', padx=8, pady=6)
        paper_box.grid(row=0, column=0, columnspan=2, sticky='nsew', padx=(10, 5), pady=(8, 4))
        label = Label(paper_box, text='Size:')
        label.grid(row=0, column=0, padx=(0, 10))
        self.paper = StringVar(self, setup.paper)
        self.paper_menu = Combobox(paper_box, textvariable=self.paper, values=list(printing.PAPERS), width=30,
                                   state='readonly')
        self.paper_menu.grid(row=0, column=1)
        look.add_alt_key(self, label, 2, self.paper_menu)

        orientation_box = LabelFrame(self, text='Orientation', padx=8, pady=4)
        orientation_box.grid(row=1, column=0, sticky='nsew', padx=(10, 5), pady=4)
        self.landscape = BooleanVar(self, setup.landscape)
        for text, value in (('Portrait', False), ('Landscape', True)):
            button = Radiobutton(orientation_box, text=text, variable=self.landscape, value=value)
            button.grid(sticky='w', pady=2)
            look.add_alt_key(self, button, 1)

        margins_box = LabelFrame(self, text='Margins (%s)' % ('inches' if setup.inches else 'millimeters'),
                                 padx=8, pady=4)
        margins_box.grid(row=1, column=1, sticky='nsew', padx=5, pady=4)
        self.margins = {}
        for i, side in enumerate(('left', 'right', 'top', 'bottom')):
            label = Label(margins_box, text=side.capitalize() + ':')
            label.grid(row=i // 2, column=i % 2 * 2, sticky='w', padx=(4, 6))
            self.margins[side] = Entry(margins_box, width=7)
            self.margins[side].insert(0, '%g' % round(getattr(setup, side) / self.unit, 3))
            self.margins[side].grid(row=i // 2, column=i % 2 * 2 + 1, padx=(0, 6), pady=3)
            look.add_alt_key(self, label, 0, self.margins[side])

        notes = Frame(self)
        notes.grid(row=2, column=0, columnspan=2, sticky='ew', padx=(10, 5), pady=6)
        notes.grid_columnconfigure(1, weight=1)
        self.notes = {}
        for i, note in enumerate(('header', 'footer')):
            label = Label(notes, text=note.capitalize() + ':')
            label.grid(row=i, column=0, sticky='w', padx=(0, 10))
            self.notes[note] = Entry(notes)
            self.notes[note].insert(0, getattr(setup, note))
            self.notes[note].grid(row=i, column=1, sticky='ew', pady=3)
            look.add_alt_key(self, label, 0, self.notes[note])

        preview_box = LabelFrame(self, text='Preview', padx=10, pady=6)
        preview_box.grid(row=0, column=2, rowspan=3, sticky='nsew', padx=(5, 10), pady=(8, 6))
        self.preview_size = look.pixels(self, 150)
        self.preview = Canvas(preview_box, width=self.preview_size, height=self.preview_size + look.pixels(self, 20),
                              highlightthickness=0)
        self.preview.pack(expand=True)

        buttons = Frame(self)
        buttons.grid(row=3, column=0, columnspan=3, sticky='e', padx=10, pady=(2, 10))
        self.main_button = Button(buttons, text='OK', width=8, command=self.ok)
        self.main_button.grid(row=0, column=0, padx=(0, 6))
        Button(buttons, text='Cancel', width=8, command=self.quit).grid(row=0, column=1)

        for variable in (self.paper, self.landscape):
            variable.trace_add('write', self.draw_preview)
        for entry in self.margins.values():
            entry.bind('<KeyRelease>', self.draw_preview)
        self.first_field = self.paper_menu
        self.first_field.focus()
        self.draw_preview()

    def read_setup(self):
        """Return the settings in the window, or None if the margins make no sense."""
        setup = printing.PageSetup()
        setup.inches = self.master.page_setup.inches
        setup.paper = self.paper.get()
        setup.landscape = self.landscape.get()
        for note, entry in self.notes.items():
            setattr(setup, note, entry.get())
        try:
            for side, entry in self.margins.items():
                setattr(setup, side, float(entry.get().replace(',', '.')) * self.unit)
        except ValueError:
            return None
        return setup if setup.fits() else None

    def draw_preview(self, *_):
        setup = self.read_setup()
        if setup is None:
            return
        width, height = setup.page_size()
        size, step = self.preview_size, look.pixels(self, 5)
        scale = size / max(width, height, 11 * printing.INCH)
        x, y = (size - width * scale) / 2, (size + 3 * step - height * scale) / 2

        self.preview.delete('all')
        self.preview.create_rectangle(x + 4, y + 4, x + 4 + width * scale, y + 4 + height * scale, fill='gray50',
                                      width=0)
        self.preview.create_rectangle(x, y, x + width * scale, y + height * scale, fill='white', outline='black')
        left, right = x + setup.left * scale, x + (width - setup.right) * scale
        row, bottom = y + setup.top * scale, y + (height - setup.bottom) * scale
        self.preview.create_rectangle(left, row, right, bottom, outline='gray70', dash=(1, 1))
        lengths = (0.95, 0.8, 0.9, 0.6)
        i = 0
        row += step - 1
        while row < bottom - 2:
            self.preview.create_line(left + 2, row, left + 2 + (right - left - 4) * lengths[i % 4], row, fill='gray40')
            row += step
            i += 1

    def ok(self):
        setup = self.read_setup()
        if setup is None:
            messagebox.showinfo('Page Setup', 'The margins do not fit on the paper. Enter different margins.',
                                parent=self)
            return
        self.master.page_setup = setup
        self.quit()


class PrintWindow(Dialog):
    def __init__(self, master, **kwargs):
        Dialog.__init__(self, master, 'Print', **kwargs)

        self.printers, default = printing.printers()

        printer_box = LabelFrame(self, text='Select Printer', padx=8, pady=6)
        printer_box.grid(row=0, column=0, columnspan=2, sticky='nsew', padx=10, pady=(8, 4))
        self.printer_list = Listbox(printer_box, width=58, height=5, exportselection=False)
        self.printer_list.insert(END, *self.printers)
        self.printer_list.grid(row=0, column=0, sticky='nsew')
        scroll_bar = look.scroll_bar(printer_box, orient=VERTICAL, command=self.printer_list.yview)
        scroll_bar.grid(row=0, column=1, sticky='ns')
        self.printer_list.config(yscrollcommand=scroll_bar.set)
        if self.printers:
            i = self.printers.index(default) if default else 0
            self.printer_list.selection_set(i)
            self.printer_list.activate(i)
            self.printer_list.see(i)

        # On Windows, printing to a file is up to the printer
        self.to_file = BooleanVar(self, not self.printers and os.name != 'nt')
        if os.name != 'nt':
            check = Checkbutton(printer_box, text='Print to file', variable=self.to_file)
            check.grid(row=1, column=0, sticky='w')
            look.add_alt_key(self, check, 9)

        range_box = LabelFrame(self, text='Page Range', padx=8, pady=6)
        range_box.grid(row=1, column=0, sticky='nsew', padx=(10, 5), pady=4)
        self.some_pages = BooleanVar(self, False)
        for row, (text, value, alt_key) in enumerate((('All', False, 1), ('Pages:', True, 2))):
            button = Radiobutton(range_box, text=text, variable=self.some_pages, value=value)
            button.grid(row=row, column=0, sticky='w')
            look.add_alt_key(self, button, alt_key)
        self.pages = Entry(range_box, width=12)
        self.pages.grid(row=1, column=1, sticky='w')
        self.pages.bind('<Key>', lambda event: self.some_pages.set(True) if event.char.isdigit() else None)
        Label(range_box, text='Enter a single page or a page range.\nFor example, 5-12', justify='left').grid(
            row=2, column=0, columnspan=2, sticky='w', pady=(4, 0))

        copies_box = LabelFrame(self, text='Copies', padx=8, pady=6)
        copies_box.grid(row=1, column=1, sticky='nsew', padx=(5, 10), pady=4)
        label = Label(copies_box, text='Number of copies:')
        label.grid(row=0, column=0, padx=(0, 6))
        self.copies = Spinbox(copies_box, from_=1, to=99, width=4)
        self.copies.grid(row=0, column=1)
        look.add_alt_key(self, label, 10, self.copies)

        buttons = Frame(self)
        buttons.grid(row=2, column=0, columnspan=2, sticky='e', padx=10, pady=(4, 10))
        self.main_button = Button(buttons, text='Print', width=8, command=self.print)
        self.main_button.grid(row=0, column=0, padx=(0, 6))
        look.add_alt_key(self, self.main_button, 0)
        Button(buttons, text='Cancel', width=8, command=self.quit).grid(row=0, column=1)

        self.first_field = self.printer_list
        self.first_field.focus()

    def page_range(self):
        """Return the first and last page, with None for the end. Raise ValueError if they make no sense."""
        if not self.some_pages.get():
            return 1, None
        first, dash, last = self.pages.get().partition('-')
        first = int(first)
        last = int(last) if dash else first
        if not 1 <= first <= last:
            raise ValueError
        return first, last

    def print(self):
        try:
            first, last = self.page_range()
        except ValueError:
            messagebox.showinfo('Print', 'Enter a page number, such as 5, or a page range, such as 5-12.', parent=self)
            self.pages.focus()
            return
        copies = self.copies.get()
        if not copies.isdigit() or not 1 <= int(copies) <= 99:
            messagebox.showinfo('Print', 'Enter a number of copies from 1 to 99.', parent=self)
            self.copies.focus()
            return

        name = os.path.basename(FILE) or 'Untitled'
        details = (self.master.get_text(), name, self.master.page_setup, self.master.print_font(), first, last)
        selection = self.printer_list.curselection()
        path = None
        if self.to_file.get():
            path = asksaveasfilename(parent=self, title='Print to File', defaultextension='.pdf',
                                     initialfile=os.path.splitext(name)[0] + '.pdf',
                                     filetypes=[('PDF Files', '*.pdf'), ('All Files', '*')],
                                     initialdir=os.path.dirname(FILE) or self.master.last_folder)
            if not path:
                return
        elif not selection:
            messagebox.showinfo('Print', 'Before you can print, you need to install and select a printer.', parent=self)
            return

        if not confirm_lost_characters(details[0], self):
            return
        self.config(cursor='watch')
        self.update_idletasks()
        try:
            if path:
                drawn = printing.print_to_file(path, *details)
            else:
                drawn = printing.print_text(self.printers[selection[0]], int(copies), *details)
        except (printing.PrintError, OSError) as error:
            log.error('unable to print: %s', error)
            messagebox.showerror('Notepad', 'Unable to print.\n\n%s' % error, parent=self)
            return
        finally:
            self.config(cursor='')

        if not drawn:
            messagebox.showinfo('Print', 'The document does not have page %d.' % first, parent=self)
            return
        self.quit()


def is_asking():
    """Return whether a question or a window such as Save As has to be answered first."""
    # The windows that belong to the system, such as all questions on a Mac, are not known to Tk
    return IN_USE > 0 or bool(notepad.tk.call('grab', 'current'))


def confirm_close():
    """Offer to save unsaved changes. Return True if it is safe to discard the current text."""
    if not notepad.has_changed():
        return True

    answer = messagebox.askyesnocancel('Notepad', 'The text in the %s file has changed.\n\n'
                                       'Do you want to save the changes?' % (FILE or 'Untitled'), icon='warning')
    if answer is None:
        return False
    if answer:
        return save_file()
    return True


@keeps_document
def open_file(*_):
    if not confirm_close():
        return

    if look.is_x11(notepad):
        choice = StringVar(notepad)  # stays empty unless the user chooses an encoding
        path = askopenfilename(parent=notepad.master, defaultextension='.txt', initialdir=notepad.last_folder,
                               filetypes=[('Text Documents', '*.txt'), ('All Files', '*')], initialtype=1,
                               encodingvariable=choice)
        encoding = choice.get()
    else:
        path = askopenfilename(defaultextension='.txt', initialdir='.',
                               filetypes=[('All Files', '*'), ('Text Documents', '*.txt'), ('Log Files', '*.log')])
        encoding = None
    if path:
        open_path(path, encoding)


def open_documents(*paths):
    """Open the first of the files dropped on the window, or handed over by a Mac. There is only one window.

    Do nothing while a question is open. The answer could then save the wrong document."""
    if paths and not is_asking():
        open_document(paths[0])


@keeps_document
def open_document(path):
    if confirm_close():
        open_path(path)


def open_path(path, encoding=None):
    """Open a file in place of the current document. Return whether that worked."""
    global FILE, LINE_ENDING, MIXED_LINES, ZERO_SIGN, ZERO_COUNT, ENCODING, ON_DISK

    # Read everything before touching the current document, so a failure leaves it as it was
    contents = read_file(path, encoding)
    if contents is None:
        return False
    file_text, encoding, data = contents
    try:
        text, zero_sign = textfile.hide_zeros(file_text)
    except UnicodeError as error:
        unable_to_open(path, error, data)
        return False

    FILE = path
    notepad.remember_folder(path)
    ENCODING = encoding
    ZERO_SIGN = zero_sign
    ZERO_COUNT = file_text.count('\0')
    MIXED_LINES = textfile.mixed_lines(text)
    ON_DISK = get_digest(data)
    text, LINE_ENDING = textfile.split_line_ending(text)
    if notepad.load_text(text) != text:  # not known to happen, but saving would then damage the file
        new_file()
        messagebox.showerror('Notepad', 'This file cannot be shown exactly, so it was not opened:\n' + path)
        return False
    notepad.set_title(os.path.basename(FILE))
    log.info(FILE + " opened")

    copy = find_old_contents(path, data)
    if copy:
        messagebox.showwarning('Notepad', '%s\n\nNotepad stopped while it was saving this file, so part of it may be '
                               'missing. What was in it before is in:\n%s\n\nIf the file is fine, delete that copy. '
                               'Then this message goes away.' % (path, copy))

    if text.split('\n', 1)[0].strip().upper() == '.LOG':
        log.info(FILE + ' is a log, appending time stamp.')
        notepad.add_log_entry()
    return True


def read_file(path, encoding=None):
    """Return the text, encoding and bytes of a file, or None after telling the user what is wrong."""
    data = None
    try:
        log.info("attempting to open file " + path)
        safefile.check_kind(path)
        with open(path, 'rb') as f:
            data = f.read()
        return textfile.decode(data, encoding) + (data,)
    except (OSError, UnicodeError) as error:
        unable_to_open(path, error, data)
    except (MemoryError, OverflowError):
        unable_to_open(path, 'This file is too large for Notepad.')
    return None


def unable_to_open(path, reason, data=None):
    """Tell the user why a file cannot be opened. If it could be read, a save that was cut short can be to blame."""
    log.error('unable to open %s: %s', path, reason)
    message = 'Unable to open this file:\n%s\n\n%s' % (path, reason)
    copy = find_old_contents(path, data) if data is not None else None
    if copy:
        message += ('\n\nNotepad stopped while it was saving this file, so part of it may be missing. '
                    'What was in it before is in:\n%s' % copy)
    messagebox.showerror('Notepad', message)


def find_old_contents(path, data):
    return safefile.interrupted_save(path, data, os.path.dirname(settings.PATH))


def command_line_path(words):
    """Like Notepad, take everything as one name, and fill in .txt"""
    path = os.path.abspath(' '.join(words))
    if not os.path.exists(path) and not os.path.splitext(path)[1]:
        path += '.txt'
    return path


def confirm_lost_characters(text, parent):
    """Return whether to print, after asking if some characters cannot be printed."""
    return not printing.loses_characters(text) or messagebox.askokcancel(
        'Notepad', 'Some characters in this text cannot be printed on this system. If you go on, they are printed as '
                   'question marks.\n\nThe text itself does not change.', icon='warning', parent=parent)


def print_from_command_line(words):
    """Print a file on the default printer, for notepad /p file.txt. Return whether that worked."""
    path = command_line_path(words)
    contents = read_file(path)
    if contents is None:
        return False
    text, _ = textfile.split_line_ending(contents[0])

    printer = printing.printers()[1]
    if printer is None:
        messagebox.showinfo('Notepad', 'Before you can print, you need to install a printer and make it the default.')
        return False
    if not confirm_lost_characters(text, notepad):
        return False
    try:
        printing.print_text(printer, 1, text, os.path.basename(path), notepad.page_setup, notepad.print_font(), 1, None)
    except (printing.PrintError, OSError) as error:
        log.error('unable to print: %s', error)
        messagebox.showerror('Notepad', 'Unable to print.\n\n%s' % error)
        return False
    return True


@keeps_document
def open_from_command_line(words):
    """Open the file named when starting Notepad. Return False to not start after all."""
    path = command_line_path(words)
    if os.path.exists(path):
        open_path(path)
        return True

    answer = messagebox.askyesnocancel('Notepad', 'Cannot find the %s file.\n\n'
                                       'Do you want to create a new file?' % path, icon='warning')
    if answer:
        try:
            safefile.create(safefile.follow_links(path), b'')
        except OSError as error:
            messagebox.showerror('Notepad', 'Unable to create this file:\n' + path + '\n\n' + str(error))
        else:
            open_path(path)
    return answer is not None


@keeps_document
def new_file(*_):
    global FILE, LINE_ENDING, MIXED_LINES, ZERO_SIGN, ZERO_COUNT, ENCODING, ON_DISK

    if not confirm_close():
        return

    notepad.set_title('Untitled')
    FILE = ''
    LINE_ENDING = os.linesep
    MIXED_LINES = ZERO_SIGN = ON_DISK = None
    ZERO_COUNT = 0
    ENCODING = textfile.DEFAULT
    notepad.load_text('')


@keeps_document
def save_file_as():
    """Ask where to save. Return True only if the file was written."""
    global FILE, ENCODING

    path, encoding = ask_save_name()
    if not path or not write_file(path, encoding):
        return False

    FILE = path
    ENCODING = encoding
    notepad.remember_folder(path)
    notepad.set_title(os.path.basename(FILE))
    return True


def ask_save_name():
    """Show the Save As window. Return the path, or something empty, and the encoding."""
    current = textfile.choice_for(ENCODING)
    options = dict(initialfile=os.path.basename(FILE) or 'Untitled.txt', defaultextension='.txt')

    if look.is_x11(notepad):
        choice = StringVar(notepad, current)
        path = asksaveasfilename(parent=notepad.master, filetypes=[('Text Documents', '*.txt'), ('All Files', '*')],
                                 initialtype=1, initialdir=os.path.dirname(FILE) or notepad.last_folder,
                                 encodingvariable=choice, **options)
        chosen = choice.get()
    else:
        # The window belongs to the system, where the list of file types is all there is to add to
        kinds = [('Text Documents', '*.txt'), ('All Files', '*')]
        if notepad.is_mac:
            kinds.reverse()  # a Mac insists on .txt for text documents, even after a name like notes.md
        (kind, pattern), other = kinds
        types = {'%s, %s' % (kind, name): name for name in textfile.CHOICES}
        choice = StringVar(notepad, '%s, %s' % (kind, current))
        path = asksaveasfilename(filetypes=[(name, pattern) for name in types] + [other],
                                 typevariable=choice, **options)
        chosen = types.get(choice.get(), current)
    return path, ENCODING if chosen == current else chosen


@keeps_document
def save_file(*_):
    """Save to the current file, or ask for one. Return True only if the file was written."""
    if FILE:
        return write_file(FILE, ENCODING)
    return save_file_as()


def write_file(path, encoding):
    """Return whether the file was written."""
    global LINE_ENDING, MIXED_LINES, ZERO_COUNT, ON_DISK

    try:
        text = notepad.get_text()
        text = MIXED_LINES.restore(text) if MIXED_LINES else text.replace('\n', LINE_ENDING)
        mixed_lines, line_ending = None, LINE_ENDING
        if MIXED_LINES:
            # it can have only one kind left, and not the one it had most
            mixed_lines, line_ending = textfile.mixed_lines(text), textfile.split_line_ending(text)[1]
        zero_count = text.count(ZERO_SIGN) if ZERO_SIGN else 0
        added = zero_count > ZERO_COUNT or zero_count and notepad.zero_sign_added
        if added and not messagebox.askokcancel(
                'Notepad', '%s\n\nThis file has zero bytes, which are shown as %s. You have added this sign to the '
                'text. If you go on, each of them is saved as a zero byte.' % (path, ZERO_SIGN), icon='warning'):
            return False
        if ZERO_SIGN:
            text = text.replace(ZERO_SIGN, '\0')
        try:
            data = textfile.encode(text, encoding)
        except UnicodeEncodeError:
            if not messagebox.askokcancel('Notepad', '%s\n\nSome characters in this text do not exist in the %s '
                                          'encoding. If you go on, they are saved as question marks.\n\nTo keep them, '
                                          'click Cancel, then use Save As and choose Unicode or UTF-8.'
                                          % (path, textfile.choice_for(encoding)), icon='warning'):
                return False
            data = textfile.encode(text, encoding, 'replace')
        try:
            in_time(contact_drive, path)
        except TimeoutError:
            raise OSError('The drive does not answer.\n\nYour text is still here. Try again later, or use Save As to '
                          'keep it somewhere else.')
        if not confirm_overwrite(path):  # last, because the questions above can stay open for a long time
            return False
        safefile.write(path, data, os.path.dirname(settings.PATH))
    except (OSError, UnicodeError) as error:
        log.error('unable to save %s: %s', path, error)
        reason = str(error)
        if isinstance(error, PermissionError):
            reason = ('You do not have permission to change it.\n\nYour text is still here. '
                      'To keep it, use Save As with another name.')
        messagebox.showerror('Notepad', 'Unable to save this file:\n' + path + '\n\n' + reason)
        return False

    MIXED_LINES, LINE_ENDING = mixed_lines, line_ending
    ZERO_COUNT = zero_count
    ON_DISK = get_digest(data)
    notepad.mark_saved()
    notepad.refresh()
    return True


def contact_drive(path):
    """Return if the drive that a file is on answers. If it is a network drive that is gone, this can take forever.

    Only ask, and write later. Otherwise a save that was given up could still go through when the drive is back."""
    try:
        # Unlike looking at the file, the system never answers this from what it remembers
        shutil.disk_usage(os.path.dirname(safefile.follow_links(path)))
    except OSError:
        pass  # it does answer. Saving will say what is wrong.


def confirm_overwrite(path):
    """Ask before undoing what another program did to the file since it was opened. Return whether to go on."""
    if path != FILE or ON_DISK is None or not os.path.isfile(path):
        return True  # if it is gone, there is nothing to lose
    try:
        with open(path, 'rb') as f:
            unchanged = get_digest(f.read()) == ON_DISK
    except OSError:
        return True  # saving will say what is wrong
    return unchanged or messagebox.askokcancel(
        'Notepad', '%s\n\nAnother program has changed this file since you opened it. If you go on, those changes are '
                   'lost.\n\nTo keep both, click Cancel, then use Save As with another name.' % path,
        icon='warning', default='cancel')


def repair_name(path):
    """Old versions of tkdnd on Linux garble the accents in a file name. Undo that."""
    if not os.path.exists(path):
        try:
            repaired = path.encode('latin-1').decode('utf-8')
        except UnicodeError:
            return path
        if os.path.exists(repaired):
            return repaired
    return path


def load_tkdnd(window):
    """Load the Tk extension for drag and drop. Return whether it is there, because Notepad works without it."""
    try:
        from tkinterdnd2 import TkinterDnD  # from pip, and in the packaged programs
        TkinterDnD._require(window)
        return True
    except (ImportError, RuntimeError):
        pass
    try:
        window.tk.call('package', 'require', 'tkdnd')  # from a Linux package
        return True
    except TclError:
        return False


def system_language():
    """Return something like 'en_US', or '' if it is not known."""
    for name in ('LC_ALL', 'LC_PAPER', 'LANG'):
        if os.environ.get(name):
            return os.environ[name]
    return locale.getlocale()[0] or ''


def search_with_bing(string):
    url = "https://www.bing.com/search?q=" + quote_plus(string.strip())
    webbrowser.open(url, 2)


def version():
    """Return something like '1.2.5'. The packages have it in a file. A copy of the repository asks git."""
    folder = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(folder, 'VERSION'), encoding='ascii') as f:
            return f.read().strip()
    except OSError:
        pass
    if os.path.exists(os.path.join(folder, '.git')):
        try:
            # the last tag, and how many commits came after it, such as v1.2.5-4-gead76d4
            tag = subprocess.run(['git', '-C', folder, 'describe', '--tags'], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=2, check=True).stdout
            return tag.decode('ascii').strip().lstrip('v')
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return 'unknown'


def show_about():
    messagebox.showinfo('Notepad', 'Microsoft Windows\nVersion %s\n(c) 1983 Microsoft Corporation' % version())


def get_digest(data):
    return hashlib.sha256(data).digest()


def get_signature(contents):
    m = hashlib.md5()
    m.update(contents.encode('utf-8'))
    return m.hexdigest()


# global vars
FILE = ''  # path to current file
LINE_ENDING = os.linesep  # line ending of the current file, kept when saving
MIXED_LINES = None  # a textfile.MixedLines if the current file has several kinds
ZERO_SIGN = None  # what is shown for zero bytes, if the current file has any
ZERO_COUNT = 0  # how many of them there were when it was read or written
ON_DISK = None  # digest of the current file as it was read or written
ENCODING = textfile.DEFAULT  # one of textfile.CODECS, kept when saving
IN_USE = 0  # how many functions with keeps_document are running
notepad = None  # the running Interface, set by main()


def main():
    global notepad
    log.basicConfig(level=log.INFO)
    window = Tk(className='Notepad')  # the name that a Linux desktop knows the program by
    look.follow_desktop_scale(window)  # before anything measures the screen
    window.geometry('%dx%d' % (look.pixels(window, 800), look.pixels(window, 600)))
    words = sys.argv[1:]
    if len(words) > 1 and words[0].lower() == '/p':
        window.withdraw()
        notepad = Interface(window)
        printed = print_from_command_line(words[1:])
        window.destroy()
        sys.exit(0 if printed else 1)
    notepad = Interface(window)
    notepad.ask_before_logout()
    if words:
        window.update()  # show the window first, behind any question about the file
        if not open_from_command_line(words):
            window.destroy()
            return
    notepad.run()


if __name__ == '__main__':
    main()
