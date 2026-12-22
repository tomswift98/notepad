# Python clone of Microsoft's classic text editor.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import logging as log
import os
import hashlib
import locale
import webbrowser
from urllib.parse import quote_plus
from datetime import datetime
from tkinter import Frame, Text, LabelFrame, Scrollbar, Menu, Button, Checkbutton, Radiobutton, Label, Entry, font, \
    BooleanVar, IntVar, PhotoImage, TclError, Tk, HORIZONTAL, VERTICAL, WORD, SUNKEN, INSERT, NONE, END, \
    Toplevel, messagebox, Spinbox, Listbox, OptionMenu, StringVar, Canvas, SEL_FIRST, SEL_LAST, NORMAL, DISABLED
from tkinter.filedialog import askopenfilename
from tkinter.filedialog import asksaveasfilename
import fontpicker
import printing

FOLDER = os.path.dirname(os.path.abspath(__file__))


class Interface(Frame):
    def __init__(self, master=None, *_):
        Frame.__init__(self, master)
        self.master = master

        # settings variables
        self.word_wrap = BooleanVar()
        self.word_wrap.set(False)
        self.__show_status_bar = BooleanVar()
        self.__show_status_bar.set(False)
        self.fnt = font.Font(family="Courier New", size=10)
        self.is_mac = self.tk.call('tk', 'windowingsystem') == 'aqua'

        # last search, shared by Find, Replace and F3
        self.dialog = None
        self.search_string = ''
        self.search_match_case = False
        self.search_up = False
        self.match_length = IntVar(self)

        self.page_setup = printing.PageSetup(system_language())

        # init methods
        self.__init_main_window()
        self.__build_status_bar()
        self.__build_menu_bar()
        self.__bind_shortcuts()
        self.toggle_word_wrap()
        self.context_menu = Menu(self.master, tearoff=0)

        self.mark_saved()

    def __init_main_window(self):
        self.text_area = Text(self.master, undo=True)
        self.text_area.config(font=self.fnt, wrap=WORD)
        self.__init_selection()

        # To add scrollbar
        self.scroll_bar_x = Scrollbar(self.master, orient=HORIZONTAL)
        self.scroll_bar_y = Scrollbar(self.master, orient=VERTICAL)

        try:
            if os.name == 'nt':
                self.master.wm_iconbitmap(os.path.join(FOLDER, 'notepad.ico'))
            else:
                # .ico files only work on Windows
                self.icon = PhotoImage(master=self.master, file=os.path.join(FOLDER, 'notepad-icon.png'))
                self.master.wm_iconphoto(True, self.icon)
        except TclError as error:
            log.error('unable to set the window icon: %s', error)

        # Set the window text
        self.master.title('Untitled - Notepad')

        # closing the window goes through the same save check as File > Exit
        self.master.protocol('WM_DELETE_WINDOW', self.quit_application)
        if self.is_mac:
            self.master.createcommand('::tk::mac::Quit', self.quit_application)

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
        self.file_menu.add_command(label='Exit', underline=1, command=self.quit_application)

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
        self.menu_bar.add_cascade(label='Format', underline=0, menu=self.format_menu)
        self.format_menu.add_checkbutton(label='Word Wrap', underline=0, variable=self.word_wrap,
                                         command=self.toggle_word_wrap)
        self.format_menu.add_command(label='Font...', underline=0, command=self.set_font)

        # View Menu
        self.menu_bar.add_cascade(label='View', underline=1, menu=self.thisViewMenu)
        self.thisViewMenu.add_checkbutton(label='Status Bar', underline=0, variable=self.__show_status_bar,
                                          command=self.toggle_status_bar)

        # Help Menu
        self.menu_bar.add_cascade(label='Help', underline=0, menu=self.help_menu)
        self.help_menu.add_command(label='View Help', underline=5, command=self.get_help)
        self.help_menu.add_separator()
        self.help_menu.add_command(label='About Notepad', underline=0, command=show_about)

        self.master.config(menu=self.menu_bar)

    def show_context_menu(self, event):
        try:
            self.context_menu = Menu(self.master, tearoff=0)
            self.context_menu.add_command(label='Undo', underline=2, accelerator=self.shortcut_label('Z'),
                                          command=self.undo)
            self.context_menu.add_separator()
            self.context_menu.add_command(label='Cut', underline=2, accelerator=self.shortcut_label('X'),
                                          command=self.cut)
            self.context_menu.add_command(label='Copy', underline=0, accelerator=self.shortcut_label('C'),
                                          command=self.copy)
            self.context_menu.add_command(label='Paste', underline=0, accelerator=self.shortcut_label('V'),
                                          command=self.paste)
            self.context_menu.add_command(label='Delete', underline=2, accelerator='Del', command=self.delete)
            self.context_menu.add_separator()
            self.context_menu.add_command(label='Select All', underline=2, accelerator=self.shortcut_label('A'),
                                          command=self.select_all)
            self.context_menu.add_separator()
            self.context_menu.add_command(label='Search with Bing...', underline=0,
                                          accelerator=self.shortcut_label('B'),
                                          command=self.search_selected_text)
            self.context_menu.tk_popup(event.x_root, event.y_root)

        finally:
            self.context_menu.grab_release()

    def set_font(self):
        fnt = fontpicker.ask_font(family=self.fnt.actual(option='family'),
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
        self.status_bar = Label(self.master, text="Ln 1, Col 1\t", bd=1, relief=SUNKEN, anchor='e')
        self.toggle_status_bar()

    def toggle_status_bar(self):
        # Notepad has no status bar while word wrap is on
        if self.__show_status_bar.get() and not self.word_wrap.get():
            self.status_bar.grid(column=0, row=2, columnspan=2, sticky='sew')
        else:
            self.status_bar.grid_forget()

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
        def enable(condition, *labels):
            for label in labels:
                self.edit_menu.entryconfig(label, state=NORMAL if condition else DISABLED)

        try:
            can_paste = bool(self.clipboard_get())
        except TclError:
            can_paste = False

        enable(self.text_area.edit('canundo'), 'Undo')
        enable(self.text_area.tag_ranges('sel'), 'Cut', 'Copy', 'Delete', 'Search with Bing...')
        enable(can_paste, 'Paste')
        enable(self.text_area.compare('1.0', '<', 'end-1c'), 'Find...', 'Find Next')

    def shortcut_label(self, key):
        """Return the text the menus show for a shortcut."""
        if not self.is_mac:
            return 'Ctrl+' + key
        # Command+H always hides the app on a Mac
        return 'Option-Command-F' if key == 'H' else 'Command-' + key

    def __bind_shortcuts(self):
        shortcuts = {
            'a': self.select_all,
            'b': self.search_selected_text,
            'f': self.show_find,
            'g': self.show_goto,
            'h': self.show_find_replace,
            'n': new_file,
            'o': open_file,
            'p': self.show_print,
            's': save_file,
        }

        if self.is_mac:
            modifier = 'Command'
            del shortcuts['h']
            self.bind_shortcut('<Option-Command-f>', self.show_find_replace)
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
        for event in ('<Any-KeyPress>', '<ButtonRelease-1>', '<B1-Motion>', '<<Selection>>', '<<Undo>>', '<<Redo>>',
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

    def bind_shortcut(self, sequence, command):
        def run(event):
            command(event)
            self.refresh()
            return 'break'  # keep Tk's own action for this key from running as well

        self.text_area.bind(sequence, run)

    def quit_application(self):
        if not confirm_close():
            return
        self.master.destroy()
        exit()

    def undo(self, *_):
        self.text_area.event_generate('<<Undo>>')

    def on_click(self, *_):
        self.refresh()
        self.context_menu.destroy()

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
        row, col = map(int, self.text_area.index(INSERT).split('.'))
        self.status_bar.config(text='Ln %d, Col %d\t' % (row, col + 1))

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
            self.insert_text(self.clipboard_get().replace('\r\n', '\n'))
        except TclError:
            log.info('nothing to paste')
        return 'break'

    def insert_text(self, text):
        """Insert text at the cursor, in place of the selection, as a single undo step."""
        self.begin_undo_step()
        if self.text_area.tag_ranges('sel'):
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
        """Replace the whole document, so that undo cannot go back past this point."""
        self.clear_text()
        self.write_text(text)
        self.text_area.edit_reset()
        self.text_area.mark_set(INSERT, '1.0')
        self.text_area.see(INSERT)
        self.mark_saved()
        self.refresh()

    def add_log_entry(self):
        """Start a new entry at the end of a .LOG file."""
        self.text_area.mark_set(INSERT, END)
        if self.text_area.get('end-2c') != '\n':
            self.text_area.insert(INSERT, '\n')
        self.time_date()
        self.insert_text('\n')

    def mark_saved(self):
        self.last_hash = get_signature(self.get_text())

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
        return start, self.text_area.index('%s+%dc' % (start, self.match_length.get()))

    def search_backwards(self):
        """Return the start and end of the last match that ends before the selection, or None."""
        limit = self.selection_start()
        start = limit
        while True:
            start = self.search(start, '1.0', backwards=True)
            if not start:
                return None
            end = self.text_area.index('%s+%dc' % (start, self.match_length.get()))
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

        self.master = master
        self.first_field = None  # set by subclasses
        self.main_button = None  # set by subclasses

        self.title(title)
        self.resizable(False, False)
        self.transient(master.master)
        self.protocol('WM_DELETE_WINDOW', self.quit)

        if os.name == 'nt':
            self.wm_iconbitmap(os.path.join(FOLDER, 'transparent.ico'))

        self.bind('<Return>', self.on_enter)
        self.bind('<KP_Enter>', self.on_enter)
        self.bind('<Escape>', self.quit)

    def on_enter(self, _):
        focused = self.focus_get()
        button = focused if isinstance(focused, Button) else self.main_button
        button.invoke()
        return 'break'

    def quit(self, *_):
        self.destroy()
        self.master.text_area.focus()


class GotoWindow(Dialog):
    def __init__(self, master, **kwargs):
        Dialog.__init__(self, master, 'Go To Line', **kwargs)

        Label(self, text='Line Number:').grid(row=0, column=0, sticky='nw', pady=(10, 0), padx=5)
        self.entry_line = self.first_field = Entry(self, width=35)
        self.entry_line.insert(0, master.text_area.index(INSERT).split('.')[0])
        self.entry_line.selection_range(0, END)
        self.entry_line.grid(row=1, column=0, columnspan=2, sticky='new', padx=5, pady=(0, 10))
        self.entry_line.focus()

        # go to, cancel buttons
        self.button_box = Frame(self)
        self.main_button = Button(self.button_box, text='Go To', command=self.goto)
        self.main_button.grid(row=0, column=0, padx=0, pady=(0, 5), sticky='e')
        Button(self.button_box, text='Cancel',
               command=self.quit).grid(row=0, column=1, padx=(5, 10), pady=(0, 5), sticky='e')
        self.button_box.grid(column=1, row=2)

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
    """What Find and Replace have in common."""

    def __init__(self, master, title, **kwargs):
        Dialog.__init__(self, master, title, **kwargs)

        self.match_case = BooleanVar(self, master.search_match_case)

        Label(self, text='Find what:').grid(row=1, column=1, sticky='new', pady=(12, 10), padx=(5, 10))
        # exportselection would clear the match selected in the document
        self.entry_find = self.first_field = Entry(self, width=25, exportselection=False)
        self.entry_find.insert(0, master.search_string)
        self.entry_find.selection_range(0, END)
        self.entry_find.grid(row=1, column=2, columnspan=2, sticky='new', padx=(0, 0), pady=(10, 10))
        self.entry_find.focus()

        self.button_frame = Frame(self)
        self.button_frame.grid(row=1, column=4, rowspan=4, pady=(10, 0), padx=(10, 5), sticky='ne')
        self.main_button = self.add_button('Find Next', self.find)
        self.search_buttons = [self.main_button]  # only usable when there is something to search for

        self.entry_find.config(validate='key', validatecommand=(self.register(self.on_edit), '%P'))

    def add_button(self, text, command):
        button = Button(self.button_frame, text=text, command=command)
        button.grid(column=0, padx=5, pady=(0, 5), sticky='new')
        return button

    def add_match_case(self, row):
        Checkbutton(self, text='Match case', variable=self.match_case).grid(
            row=row, column=1, sticky='sw', padx=5, pady=10, columnspan=2)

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
    def __init__(self, master, **kwargs):
        SearchDialog.__init__(self, master, 'Replace', **kwargs)

        Label(self, text='Replace with:').grid(row=2, column=1, sticky='new', pady=(6, 10), padx=(5, 10))
        self.entry_replace = Entry(self, width=25, exportselection=False)
        self.entry_replace.grid(row=2, column=2, columnspan=2, sticky='new', padx=(0, 0), pady=(5, 10))

        self.search_buttons.append(self.add_button('Replace', self.replace))
        self.search_buttons.append(self.add_button('Replace All', self.replace_all))
        self.add_button('Cancel', self.quit)
        self.add_match_case(row=3)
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
    def __init__(self, master, **kwargs):
        SearchDialog.__init__(self, master, 'Find', **kwargs)

        self.direction_up = BooleanVar(self, master.search_up)

        self.add_button('Cancel', self.quit)
        self.add_match_case(row=2)

        # directional radiobutton
        self.direction_box = LabelFrame(self, text='Direction')
        self.direction_box.grid(row=2, column=3, sticky='ne', pady=(0, 10))
        Radiobutton(self.direction_box, text='Up', variable=self.direction_up,
                    value=True).grid(row=1, column=1, padx=5)
        Radiobutton(self.direction_box, text='Down', variable=self.direction_up,
                    value=False).grid(row=1, column=2, padx=(0, 5))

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
        Label(paper_box, text='Size:').grid(row=0, column=0, padx=(0, 10))
        self.paper = StringVar(self, setup.paper)
        self.paper_menu = OptionMenu(paper_box, self.paper, *printing.PAPERS)
        self.paper_menu.config(width=24, anchor='w')
        self.paper_menu.grid(row=0, column=1)

        orientation_box = LabelFrame(self, text='Orientation', padx=8, pady=4)
        orientation_box.grid(row=1, column=0, sticky='nsew', padx=(10, 5), pady=4)
        self.landscape = BooleanVar(self, setup.landscape)
        Radiobutton(orientation_box, text='Portrait', variable=self.landscape, value=False).grid(sticky='w', pady=2)
        Radiobutton(orientation_box, text='Landscape', variable=self.landscape, value=True).grid(sticky='w', pady=2)

        margins_box = LabelFrame(self, text='Margins (%s)' % ('inches' if setup.inches else 'millimeters'),
                                 padx=8, pady=4)
        margins_box.grid(row=1, column=1, sticky='nsew', padx=5, pady=4)
        self.margins = {}
        for i, side in enumerate(('left', 'right', 'top', 'bottom')):
            Label(margins_box, text=side.capitalize() + ':').grid(row=i // 2, column=i % 2 * 2, sticky='w', padx=(4, 6))
            self.margins[side] = Entry(margins_box, width=7)
            self.margins[side].insert(0, '%g' % round(getattr(setup, side) / self.unit, 3))
            self.margins[side].grid(row=i // 2, column=i % 2 * 2 + 1, padx=(0, 6), pady=3)

        notes = Frame(self)
        notes.grid(row=2, column=0, columnspan=2, sticky='ew', padx=(10, 5), pady=6)
        notes.grid_columnconfigure(1, weight=1)
        self.notes = {}
        for i, note in enumerate(('header', 'footer')):
            Label(notes, text=note.capitalize() + ':').grid(row=i, column=0, sticky='w', padx=(0, 10))
            self.notes[note] = Entry(notes)
            self.notes[note].insert(0, getattr(setup, note))
            self.notes[note].grid(row=i, column=1, sticky='ew', pady=3)

        preview_box = LabelFrame(self, text='Preview', padx=10, pady=6)
        preview_box.grid(row=0, column=2, rowspan=3, sticky='nsew', padx=(5, 10), pady=(8, 6))
        self.preview = Canvas(preview_box, width=150, height=170, highlightthickness=0)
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
                margin = float(entry.get().replace(',', '.')) * self.unit
                if not margin >= 0:
                    return None
                setattr(setup, side, margin)
        except ValueError:
            return None

        # there has to be an inch of paper left to print on
        width, height = setup.page_size()
        if width - setup.left - setup.right < printing.INCH or height - setup.top - setup.bottom < printing.INCH:
            return None
        return setup

    def draw_preview(self, *_):
        setup = self.read_setup()
        if setup is None:
            return
        width, height = setup.page_size()
        scale = 150 / max(width, height, 11 * printing.INCH)
        x, y = (150 - width * scale) / 2, (166 - height * scale) / 2

        self.preview.delete('all')
        self.preview.create_rectangle(x + 4, y + 4, x + 4 + width * scale, y + 4 + height * scale, fill='gray50',
                                      width=0)
        self.preview.create_rectangle(x, y, x + width * scale, y + height * scale, fill='white', outline='black')
        left, right = x + setup.left * scale, x + (width - setup.right) * scale
        row, bottom = y + setup.top * scale, y + (height - setup.bottom) * scale
        self.preview.create_rectangle(left, row, right, bottom, outline='gray70', dash=(1, 1))
        lengths = (0.95, 0.8, 0.9, 0.6)
        i = 0
        row += 4
        while row < bottom - 2:
            self.preview.create_line(left + 2, row, left + 2 + (right - left - 4) * lengths[i % 4], row, fill='gray40')
            row += 5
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
        scroll_bar = Scrollbar(printer_box, orient=VERTICAL, command=self.printer_list.yview)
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
            Checkbutton(printer_box, text='Print to file', variable=self.to_file).grid(row=1, column=0, sticky='w')

        range_box = LabelFrame(self, text='Page Range', padx=8, pady=6)
        range_box.grid(row=1, column=0, sticky='nsew', padx=(10, 5), pady=4)
        self.some_pages = BooleanVar(self, False)
        Radiobutton(range_box, text='All', variable=self.some_pages, value=False).grid(row=0, column=0, sticky='w')
        Radiobutton(range_box, text='Pages:', variable=self.some_pages, value=True).grid(row=1, column=0, sticky='w')
        self.pages = Entry(range_box, width=12)
        self.pages.grid(row=1, column=1, sticky='w')
        self.pages.bind('<Key>', lambda event: self.some_pages.set(True) if event.char.isdigit() else None)
        Label(range_box, text='Enter a single page or a page range.\nFor example, 5-12', justify='left').grid(
            row=2, column=0, columnspan=2, sticky='w', pady=(4, 0))

        copies_box = LabelFrame(self, text='Copies', padx=8, pady=6)
        copies_box.grid(row=1, column=1, sticky='nsew', padx=(5, 10), pady=4)
        Label(copies_box, text='Number of copies:').grid(row=0, column=0, padx=(0, 6))
        self.copies = Spinbox(copies_box, from_=1, to=99, width=4)
        self.copies.grid(row=0, column=1)

        buttons = Frame(self)
        buttons.grid(row=2, column=0, columnspan=2, sticky='e', padx=10, pady=(4, 10))
        self.main_button = Button(buttons, text='Print', width=8, command=self.print)
        self.main_button.grid(row=0, column=0, padx=(0, 6))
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
                                     filetypes=[('PDF Files', '*.pdf'), ('All Files', '*')])
            if not path:
                return
        elif not selection:
            messagebox.showinfo('Print', 'Before you can print, you need to install and select a printer.', parent=self)
            return

        self.config(cursor='watch')
        self.update_idletasks()
        try:
            if path:
                drawn = printing.write_pdf(path, *details)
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


def open_file(*_):
    global FILE, LINE_ENDING

    if not confirm_close():
        return

    path = askopenfilename(defaultextension='.txt',
                           initialdir='.',
                           filetypes=[('All Files', '*'),
                                      ('Text Documents', '*.txt'),
                                      ('Log Files', '*.log')])
    if not path:
        return

    # Read everything before touching the current document, so a failure leaves it as it was
    try:
        log.info("attempting to open file " + path)
        text, line_ending = read_file(path)
    except (OSError, UnicodeError) as error:
        log.error('unable to open %s: %s', path, error)
        messagebox.showerror('Notepad', 'Unable to open this file:\n' + path + '\n\n' + str(error))
        return

    FILE = path
    LINE_ENDING = line_ending
    notepad.load_text(text)
    notepad.set_title(os.path.basename(FILE))
    log.info(FILE + " opened")

    if text.split('\n', 1)[0].strip().upper() == '.LOG':
        log.info(FILE + ' is a log, appending time stamp.')
        notepad.add_log_entry()


def new_file(*_):
    global FILE, LINE_ENDING

    if not confirm_close():
        return

    notepad.set_title('Untitled')
    FILE = ''
    LINE_ENDING = os.linesep
    notepad.load_text('')


def save_file_as():
    """Ask where to save. Return True only if the file was written."""
    global FILE

    path = asksaveasfilename(initialfile=os.path.basename(FILE) or 'Untitled.txt', defaultextension='.txt',
                             filetypes=[('All Files', '*'), ('Text Documents', '*.txt')])
    if not path or not write_file(path):
        return False

    FILE = path
    notepad.set_title(os.path.basename(FILE))
    return True


def save_file(*_):
    """Save to the current file, or ask for one. Return True only if the file was written."""
    if FILE:
        return write_file(FILE)
    return save_file_as()


def read_file(path):
    """Return the text with plain \\n line endings, and the line ending the file uses."""
    with open(path, 'rb') as f:
        text = f.read().decode(locale.getpreferredencoding(False))

    windows = text.count('\r\n')
    counts = {'\r\n': windows, '\n': text.count('\n') - windows, '\r': text.count('\r') - windows}
    line_ending = max(counts, key=counts.get) if any(counts.values()) else os.linesep

    return text.replace('\r\n', '\n').replace('\r', '\n'), line_ending


def write_file(path):
    try:
        # Convert everything first. Opening the file for writing empties it, so nothing may fail after that.
        data = notepad.get_text().replace('\n', LINE_ENDING).encode(locale.getpreferredencoding(False))
        with open(path, 'wb') as f:
            f.write(data)
    except (OSError, UnicodeError) as error:
        log.error('unable to save %s: %s', path, error)
        messagebox.showerror('Notepad', 'Unable to save this file:\n' + path + '\n\n' + str(error))
        return False

    notepad.mark_saved()
    return True


def system_language():
    """Return something like 'en_US', or '' if it is not known."""
    for name in ('LC_ALL', 'LC_PAPER', 'LANG'):
        if os.environ.get(name):
            return os.environ[name]
    return locale.getlocale()[0] or ''


def search_with_bing(string):
    url = "https://www.bing.com/search?q=" + quote_plus(string.strip())
    webbrowser.open(url, 2)


def show_about():
    messagebox.showinfo('Notepad', 'Microsoft Windows\n(c) 1983 Microsoft Corporation')


def get_signature(contents):
    m = hashlib.md5()
    m.update(contents.encode('utf-8'))
    return m.hexdigest()


# global vars
FILE = ''  # path to current file
LINE_ENDING = os.linesep  # line ending of the current file, kept when saving
notepad = None  # the running Interface, set by main()


def main():
    global notepad
    log.basicConfig(level=log.INFO)
    window = Tk()
    window.geometry("800x600")
    notepad = Interface(window)
    notepad.run()


if __name__ == '__main__':
    main()
