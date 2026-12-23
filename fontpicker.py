# Font dialog in the style of Microsoft Notepad.
# Copyright 2019 tomswift98
#
# Modified version of tkFontChooser (see tkfontchooser.py),
# Copyright 2016-2017 Juliette Monsel. Changed since November 2019 to match
# the layout and behavior of Notepad's own Font dialog.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version. It comes with no warranty.
# See LICENSE-GPL-3.0 for the full text.

import os
import webbrowser
from tkinter import Label as Lbl
from tkinter import Toplevel, Listbox, StringVar, LabelFrame, messagebox
from tkinter.font import families, Font
from tkinter.ttk import Frame, Label, Button, Style, Entry, Combobox

import look
import tkfontchooser  # file taken 11/4/2019


# Far more than anyone needs. On Linux, Tk ends the whole program for letters that the screen has no memory for.
LARGEST_SIZE = 1000


class FontChooser(tkfontchooser.FontChooser):
    def __init__(self, master, font_dict=None, text='AaBbYyZz', title='Font', **kwargs):

        Toplevel.__init__(self, master, **kwargs)
        self.withdraw()  # until it is complete and in its place
        self.title(title)

        self.transient(self.master)

        if os.name == 'nt':
            self.wm_iconbitmap(os.path.join(look.IMAGES, 'transparent.ico'))

        self.resizable(False, False)
        self.protocol('WM_DELETE_WINDOW', self.quit)
        self._validate_family = self.register(self.validate_font_family)
        self._validate_size = self.register(self.validate_font_size)

        # --- variable storing the chosen font
        self.res = ''

        style = Style(self)
        style.configure('prev.TLabel')
        bg = style.lookup('TLabel', 'background')
        self.configure(bg=bg)

        # --- family list
        self.fonts = list(set(families()))
        self.fonts.append('TkDefaultFont')
        self.fonts.sort()
        for i in range(len(self.fonts)):
            self.fonts[i] = self.fonts[i].replace(' ', '\\ ')
        max_length = int(2.5 * max([len(font) for font in self.fonts])) // 3 - 2
        self.sizes = ['%i' % i for i in (8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72)]
        # --- font default
        font_dict['weight'] = font_dict.get('weight', 'normal')
        font_dict['slant'] = font_dict.get('slant', 'roman')
        font_dict['underline'] = font_dict.get('underline', False)
        font_dict['overstrike'] = font_dict.get('overstrike', False)
        font_dict['family'] = font_dict.get('family', self.fonts[0].replace('\\ ', ' '))
        font_dict['size'] = font_dict.get('size', 10)

        # --- format list
        self.formats = ['Regular', 'Italic', 'Bold', 'Bold Italic']

        # --- creation of the widgets
        self.font_family = StringVar(self, ' '.join(self.fonts))
        self.font_size = StringVar(self, ' '.join(self.sizes))
        self.format_type = StringVar(self, self.formats)

        # ------ Size and family
        self.var_size = StringVar(self)
        self.entry_family = Entry(self, width=max_length, validate='key',
                                  validatecommand=(self._validate_family, '%d', '%S',
                                                   '%i', '%s', '%V'))
        self.entry_size = Entry(self, width=8, validate='key',
                                textvariable=self.var_size,
                                validatecommand=(self._validate_size, '%d', '%P', '%V'))

        self.var_format = StringVar(self)
        # Not read-only, because Windows would make it gray. Instead, it refuses every change.
        self.entry_format = Entry(self, textvariable=self.var_format, validate='key',
                                  validatecommand=(self.register(lambda: False),))

        self.list_family = Listbox(self, selectmode='browse',
                                   listvariable=self.font_family,
                                   highlightthickness=0,
                                   exportselection=False,
                                   width=max_length,
                                   height=7)
        self.list_size = Listbox(self, selectmode='browse',
                                 listvariable=self.font_size,
                                 highlightthickness=0,
                                 exportselection=False,
                                 width=6,
                                 height=7)
        self.list_format = Listbox(self, selectmode='browse',
                                   listvariable=self.format_type,
                                   highlightthickness=0,
                                   exportselection=False,
                                   width=16,
                                   height=7)
        self.scroll_family = look.scroll_bar(self, orient='vertical', command=self.list_family.yview)
        self.scroll_size = look.scroll_bar(self, orient='vertical', command=self.list_size.yview)
        self.family_label = Label(self, text='Font:')
        self.style_label = Label(self, text='Font style:')
        self.size_label = Label(self, text='Size:')

        self.script_label = Label(self, text='Script:')
        self.script_box = Combobox(self, values=['Western'])

        self.more_fonts_label = Lbl(self, text='Show more fonts', underline=1, fg='blue', cursor='hand2')
        f = Font(self.more_fonts_label, self.more_fonts_label.cget("font"))
        f.configure(underline=True)
        self.more_fonts_label.configure(font=f)

        self.preview_font = Font(self, **font_dict)
        if len(text) > 30:
            text = text[:30]
        self.preview_window = LabelFrame(self, relief='groove', text='Sample', bd=1)

        # --- widget configuration
        self.list_family.configure(yscrollcommand=self.scroll_family.set)
        self.list_size.configure(yscrollcommand=self.scroll_size.set)

        self.entry_family.insert(0, font_dict['family'])
        self.entry_family.selection_clear()
        self.entry_family.icursor('end')
        i = 2 * (font_dict['weight'] == 'bold') + (font_dict['slant'] == 'italic')
        self.var_format.set(self.formats[i])
        self.list_format.selection_set(i)
        self.entry_size.insert(0, font_dict['size'])

        try:
            i = self.fonts.index(self.entry_family.get().replace(' ', '\\ '))
        except ValueError:
            # unknown font
            i = 0
        self.list_family.selection_clear(0, 'end')
        self.list_family.selection_set(i)
        self.list_family.see(i)
        try:
            i = self.sizes.index(self.entry_size.get())
            self.list_size.selection_clear(0, 'end')
            self.list_size.selection_set(i)
            self.list_size.see(i)
        except ValueError:
            # size not in listtsg
            pass

        # font family location config
        self.family_label.grid(row=0, column=0, sticky='nsew', pady=(10, 1), padx=(10, 1))
        self.entry_family.grid(row=1, column=0, sticky='nsew', pady=(1, 1), padx=(10, 0), columnspan=2)
        self.list_family.grid(row=2, column=0, sticky='nsew', pady=(1, 10), padx=(10, 0))
        self.scroll_family.grid(row=2, column=1, sticky='ns', pady=(1, 10))

        # font style/format location config
        self.style_label.grid(row=0, column=2, sticky='nsew', pady=(10, 1), padx=(15, 1))
        self.entry_format.grid(row=1, column=2, sticky='nsew', pady=(1, 1), padx=(15, 0))
        self.list_format.grid(row=2, column=2, sticky='nsew', pady=(1, 10), padx=(15, 0))

        # font size location config
        self.size_label.grid(row=0, column=3, sticky='nsew', pady=(10, 1), padx=(15, 1))
        self.entry_size.grid(row=1, column=3, sticky='nsew', pady=(1, 1), padx=(15, 0), columnspan=2)
        self.list_size.grid(row=2, column=3, sticky='nsew', pady=(1, 10), padx=(15, 0))
        self.scroll_size.grid(row=2, column=4, sticky='nsew', pady=(1, 10))

        # font preview location config
        self.preview_window.grid(row=3, column=2, columnspan=3, sticky='nsew', padx=(15, 0), pady=(4, 10))
        preview_box = Frame(self.preview_window, relief='sunken', borderwidth=2, height=look.pixels(self, 50))
        preview_box.pack(fill='both', expand=True, padx=10, pady=(4, 10))
        inside = Frame(preview_box)  # keeps large letters off the border
        inside.pack(fill='both', expand=True)
        preview_box.pack_propagate(False)
        preview = Label(inside, text=text, font=self.preview_font, anchor='center')
        preview.place(relx=0.5, rely=0.5, anchor='center')

        self.script_label.grid(row=4, column=2, sticky='nsw', padx=(15, 0))
        self.script_box.grid(row=5, column=2, columnspan=3, sticky='ew', pady=(1, 15), padx=(15, 0))
        self.script_box.current(0)

        self.more_fonts_label.grid(row=5, column=0, pady=(1, 15), padx=(10, 0), sticky='nsw')

        # at the top right, as in Windows XP
        button_frame = Frame(self)
        button_frame.grid(row=1, column=5, rowspan=2, sticky='n', padx=(15, 10))

        Button(button_frame, text='OK', width=10, default='active', command=self.ok).grid(row=0, column=0)
        Button(button_frame, text='Cancel', width=10, default='normal', command=self.quit).grid(row=1, column=0,
                                                                                              pady=(6, 0))

        for label, position, box in ((self.family_label, 0, self.entry_family), (self.style_label, 7, self.list_format),
                                     (self.size_label, 0, self.entry_size), (self.script_label, 2, self.script_box)):
            look.add_alt_key(self, label, position, box)

        self.list_family.bind('<<ListboxSelect>>', self.update_entry_family)
        self.list_format.bind('<<ListboxSelect>>', self.update_entry_format)
        self.list_size.bind('<<ListboxSelect>>', self.update_entry_size, add=True)
        self.list_family.bind('<KeyPress>', self.keypress)
        self.entry_family.bind('<Tab>', self.tab)
        self.var_size.trace_add('write', self.change_font_size)
        self.more_fonts_label.bind('<Button-1>', search_fonts)

        self.entry_family.bind('<Down>', self.down_family)
        self.entry_size.bind('<Down>', self.down_size)
        self.entry_family.bind('<Up>', self.up_family)
        self.entry_size.bind('<Up>', self.up_size)
        self.entry_format.bind('<Down>', lambda _: self.move(self.list_format, 1))
        self.entry_format.bind('<Up>', lambda _: self.move(self.list_format, -1))
        self.bind_class('TEntry', '<Control-a>', self.select_all)
        self.bind('<Return>', self.on_enter)
        self.bind('<KP_Enter>', self.on_enter)
        self.bind('<Escape>', lambda _: self.quit())

        look.place_over(self, self.master)
        self.wait_visibility(self)
        self.grab_set()
        self.entry_family.focus_set()
        self.lift()

    def on_enter(self, _):
        focused = self.focus_get()
        if isinstance(focused, Button):
            focused.invoke()
        else:
            self.ok()

    def update_entry_format(self, _):
        selection = self.list_format.curselection()
        if selection:
            i = selection[0]
            self.var_format.set(self.formats[i])
            self.preview_font.configure(weight=['normal', 'bold'][i // 2], slant=['roman', 'italic'][i % 2])

    def change_font_size(self, *_):
        """Show the typed size in the sample, as soon as it is a usable one."""
        size = self.var_size.get()
        if usable_size(size):
            self.preview_font.configure(size=int(size))

    # The arrow keys move through the lists from the entry above them, and stop at either end

    def up_family(self, _):
        self.move(self.list_family, -1)

    def down_family(self, _):
        self.move(self.list_family, 1)

    def up_size(self, _):
        self.move(self.list_size, -1)

    def down_size(self, _):
        self.move(self.list_size, 1)

    @staticmethod
    def move(listbox, step):
        selection = listbox.curselection()
        i = selection[0] + step if selection else 0
        i = min(max(i, 0), listbox.size() - 1)
        listbox.selection_clear(0, 'end')
        listbox.selection_set(i)
        listbox.see(i)
        listbox.event_generate('<<ListboxSelect>>')

    def ok(self):
        """Use what the entries say, or explain what is wrong with them."""
        size = self.var_size.get()
        if not usable_size(size):
            messagebox.showinfo('Font', 'Size must be a number from 1 to %d.' % LARGEST_SIZE, parent=self)
            self.entry_size.focus_set()
            return
        if self.entry_family.get().replace(' ', '\\ ') not in self.fonts:
            messagebox.showinfo('Font', 'There is no font with that name.', parent=self)
            self.entry_family.focus_set()
            return
        self.change_font_family()
        self.change_font_size()
        # what was chosen, and not actual(), which is what this screen could make of it
        self.res = self.preview_font.configure()
        self.quit()


def usable_size(text):
    return text.isdecimal() and 1 <= int(text) <= LARGEST_SIZE


def search_fonts(*_):
    url = 'https://www.bing.com/search?q=' + 'how+to+get+more+fonts+in+windows+10'
    webbrowser.open(url, 2)


def ask_font(master=None, text='AaBbYyZz', title='Font', **font_args):
    chooser = FontChooser(master, font_args, text, title)
    chooser.wait_window(chooser)
    return chooser.get_res()
