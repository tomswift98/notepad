"""Makes the program look like classic Notepad where the system does not do so by itself."""
import ctypes
import os
from tkinter import Button, Checkbutton, PhotoImage, Radiobutton, Scrollbar, TclError, font, ttk

# the colors of the Windows Classic theme
GRAY = '#d4d0c8'
DARK_GRAY = '#808080'
TROUGH = '#eae8e4'
BLUE = '#0a246a'

IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'images')

SCROLL_BAR_WIDTH = 17  # pixels at the usual 96 dots per inch, as in Windows XP
ARROW_BORDER = 2  # pixels that a scroll bar is wider than its arrows


def is_x11(window):
    """Windows and Mac draw their own menus, buttons and scroll bars. On Linux that is up to Tk."""
    return window.tk.call('tk', 'windowingsystem') == 'x11'


def follow_desktop_scale(window):
    """Use the scale that is set in Xfce, KDE or GNOME, for screens with small pixels. Tk 8.6 does not look at it."""
    if not is_x11(window):
        return
    dots = desktop_dots_per_inch()
    if dots:
        window.tk.call('tk', 'scaling', dots / 72)
        for name in font.names(window):  # they were measured for the old scale
            named = font.nametofont(name, window)
            size = named.cget('size')
            if size < 0:  # in pixels, as in some copies of Tk, which would never grow
                size = round(-size * 72 / 96)
            named.config(size=size)


def desktop_dots_per_inch():
    """Return what the desktop tells X programs, 96 for a scale of 100%, or None if it says nothing useful."""
    try:
        x11 = ctypes.CDLL('libX11.so.6')
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XGetDefault.restype = ctypes.c_char_p
        x11.XGetDefault.argtypes = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p
        x11.XCloseDisplay.argtypes = ctypes.c_void_p,
        display = x11.XOpenDisplay(None)
        if not display:
            return None
        value = x11.XGetDefault(display, b'Xft', b'dpi')
        x11.XCloseDisplay(display)
        dots = float(value or 0)
    except (OSError, AttributeError, ValueError):
        return None
    return dots if 48 <= dots <= 768 else None


def use_classic_look(window):
    """Set the colors and shapes on Linux. Has to run before anything is put in the window."""
    if not is_x11(window):
        return
    window.config(background=GRAY)

    # When several of these fit, Tk takes the last one
    for pattern, value in (
            ('*background', GRAY), ('*activeBackground', GRAY), ('*highlightBackground', GRAY),
            ('*disabledForeground', DARK_GRAY), ('*troughColor', TROUGH),
            ('*selectBackground', BLUE), ('*selectForeground', 'white'),
            ('*Menu.activeBackground', BLUE), ('*Menu.activeForeground', 'white'),
            ('*Menu.activeBorderWidth', 0), ('*Menu.borderWidth', 2),
            # Tk draws message boxes itself, in large bold letters and breaking lines early
            ('*Dialog.msg.font', 'TkDefaultFont'), ('*Dialog.msg.wrapLength', '5i')):
        window.option_add(pattern, value)
    for name in ('Text', 'Entry', 'Listbox', 'Spinbox'):
        window.option_add('*%s.background' % name, 'white')
        window.option_add('*%s.highlightThickness' % name, 0)  # the black outline
    window.option_add('*Entry.borderWidth', 2)

    style = ttk.Style(window)
    style.theme_use('alt')
    style.configure('.', background=GRAY, troughcolor=TROUGH, selectbackground=BLUE, selectforeground='white')
    style.map('.', background=[], foreground=[('disabled', DARK_GRAY)])
    for name in ('TEntry', 'TCombobox'):
        style.map(name, fieldbackground=[('readonly', 'white')])
    arrow_size = max(SCROLL_BAR_WIDTH, pixels(window, SCROLL_BAR_WIDTH)) - ARROW_BORDER
    center_arrows(window, style, arrow_size)
    style.configure('TScrollbar', arrowsize=arrow_size)
    style.map('TScrollbar', background=[], arrowcolor=[('disabled', DARK_GRAY)])
    for direction, first, last, sides in (('Vertical', 'up', 'down', 'ns'), ('Horizontal', 'left', 'right', 'ew')):
        part = direction + '.Scrollbar.'
        style.layout('Idle.%s.TScrollbar' % direction, [(part + 'trough', {'sticky': sides, 'children': [
            (part + first + 'arrow', {'side': 'top' if sides == 'ns' else 'left', 'sticky': ''}),
            (part + last + 'arrow', {'side': 'bottom' if sides == 'ns' else 'right', 'sticky': ''})]})])


    if icon_scale(window) > 1:
        enlarge_marks(window)

    # Tk's own icons for message boxes are a light bulb and a red and white triangle
    for name, file in (('information', 'info'), ('warning', 'warning'), ('error', 'error')):
        try:
            icon = PhotoImage(master=window, file=os.path.join(IMAGES, 'message-%s.png' % file))
            times = icon_scale(window)
            window.tk.call('::tk::icons::' + name, 'configure', '-data', '', '-file', '')
            window.tk.call('::tk::icons::' + name, 'copy', icon, '-zoom', times, times, '-shrink')
        except TclError:
            pass  # keep the ones of Tk


def center_arrows(window, style, size):
    """Tk draws the triangle of a drop-down list too low in its button. Put a picture of one in the middle instead."""
    picture = PhotoImage(master=window, width=size - ARROW_BORDER, height=size - ARROW_BORDER)
    middle, height = picture.width() // 2, max(4, size // 4)
    for i in range(height):
        row = middle - height // 2 + i
        picture.put('black', to=(middle - height + 1 + i, row, middle + height - i, row + 1))
    window.arrow_picture = picture  # Tk forgets it when nothing refers to it
    if 'Arrow.picture' not in style.element_names():
        style.element_create('Arrow.picture', 'image', picture)
        style.element_create('Arrow.border', 'from', 'alt')
    style.configure('TCombobox', relief='raised', borderwidth=2)
    style.layout('TCombobox', [('Combobox.field', {'sticky': 'nswe', 'children': [
        ('Arrow.border', {'side': 'right', 'sticky': 'ns', 'children': [
            ('Arrow.fill', {'sticky': 'nswe', 'children': [('Arrow.picture', {'sticky': ''})]})]}),
        ('Combobox.padding', {'expand': '1', 'sticky': 'nswe', 'children': [
            ('Combobox.textarea', {'sticky': 'nswe'})]})]})])


# The marks of Windows, in pixels: D and K are the shadow, L and G the light, W the inside, and X only when it is on
CHECK_MARK = (
    'DDDDDDDDDDDDL', 'DKKKKKKKKKKGL', 'DKWWWWWWWWWGL', 'DKWWWWWWWXWGL', 'DKWWWWWWXXWGL',
    'DKWXWWWXXXWGL', 'DKWXXWXXXWWGL', 'DKWXXXXXWWWGL', 'DKWWXXXWWWWGL', 'DKWWWXWWWWWGL',
    'DKWWWWWWWWWGL', 'DGGGGGGGGGGGL', 'LLLLLLLLLLLLL')
ROUND_MARK = (
    '    DDDD    ', '  DDKKKKDD  ', ' DKKWWWWKKL ', ' DKWWWWWWGL ', 'DKWWWXXWWWGL', 'DKWWXXXXWWGL', 'DKWWXXXXWWGL',
    'DKWWWXXWWWGL', ' DKWWWWWWGL ', ' DGGWWWWGGL ', '  LLGGGGLL  ', '    LLLL    ')


def enlarge_marks(window):
    """Use pictures for check boxes and round buttons. Tk draws its own in one size, which is tiny on such a screen."""
    times = icon_scale(window)
    window.marks = []  # Tk forgets them when nothing refers to them
    for kind, rows in (('Checkbutton', CHECK_MARK), ('Radiobutton', ROUND_MARK)):
        for option, on in (('image', False), ('selectImage', True)):
            colors = {'D': DARK_GRAY, 'K': '#404040', 'L': 'white', 'G': GRAY, 'W': 'white',
                      'X': 'black' if on else 'white'}
            picture = PhotoImage(master=window, width=(len(rows[0]) + 5) * times, height=len(rows) * times)
            for y, row in enumerate(rows):
                for x, name in enumerate(row):
                    if name in colors:
                        picture.put(colors[name], to=(x * times, y * times, (x + 1) * times, (y + 1) * times))
            window.marks.append(picture)
            window.option_add('*%s.%s' % (kind, option), picture)
        for option, value in (('indicatorOn', 0), ('compound', 'left'), ('borderWidth', 0), ('selectColor', GRAY)):
            window.option_add('*%s.%s' % (kind, option), value)


def icon_scale(window):
    """Return how many times to enlarge icons for the screen: twice from about 160%. Whole steps keep them sharp."""
    return max(1, int(window.winfo_fpixels('1i') / 96 + 0.4)) if is_x11(window) else 1


def pixels(window, count):
    """Scale a number of pixels to the resolution of the screen."""
    return round(count * window.winfo_fpixels('1i') / 96)


class ClassicScrollbar(ttk.Scrollbar):
    """A scroll bar without a slider when there is nothing to scroll."""

    def set(self, first, last):
        ttk.Scrollbar.set(self, first, last)
        idle = float(first) <= 0 and float(last) >= 1
        style = 'Idle.%s.TScrollbar' % str(self.cget('orient')).capitalize() if idle else ''
        if str(self.cget('style')) != style:
            self.config(style=style)


def scroll_bar(master, **options):
    """Make a scroll bar. The plain one of Tk is native on Windows and Mac, but looks like old Unix on Linux."""
    return (ClassicScrollbar if is_x11(master) else Scrollbar)(master, **options)


def space_out_menu(menu, gap):
    """On Linux, leave the space around the labels that Windows does. The gap is an empty image."""
    # A dividing line is as tall as the font of the whole menu, twice as tall as on Windows. So that
    # one gets a tiny font, and every label its own.
    window = menu.nametowidget('.')
    if not hasattr(window, 'menu_fonts'):
        # Measuring is slow, so all menus share them. Tk forgets them when nothing refers to them.
        window.menu_fonts = divider_font(menu), font.Font(menu, size=-1)
    divider, edge = window.menu_fonts
    menu.config(font=divider)
    entries = range(menu.index('end') + 1)
    has_check_mark = any(menu.type(i) == 'checkbutton' for i in entries)  # then Tk leaves space on the left
    for i in entries:
        if menu.type(i) == 'separator':
            continue
        menu.entryconfig(i, font='TkMenuFont')
        if not has_check_mark:
            menu.entryconfig(i, image=gap, compound='left')
        shortcut = menu.entrycget(i, 'accelerator')
        if shortcut:
            menu.entryconfig(i, accelerator=shortcut + '    ')

    # Keep the first and last label off the border, with entries that are almost flat and cannot be chosen
    for position in (0, 'end'):
        options = {'state': 'disabled', 'font': edge, 'image': gap}
        if position == 0:
            menu.insert_command(0, **options)
        else:
            menu.add_command(**options)


def divider_font(menu):
    """Return a font with lines half as tall as those of the menus."""
    wanted = font.Font(menu, name='TkMenuFont', exists=True).metrics('linespace') // 2
    tiny = font.Font(menu, font='TkMenuFont')
    size = wanted
    while size > 1:
        tiny.config(size=-size)  # negative means pixels
        if tiny.metrics('linespace') <= wanted:
            break
        size -= 1
    return tiny


def add_alt_key(window, widget, position, target=None):
    """Underline a letter of a label or button, and let Alt with that letter press or focus the target."""
    if window.tk.call('tk', 'windowingsystem') == 'aqua':
        return  # a Mac has nothing like it, and types special characters with that key
    target = target or widget
    widget.config(underline=position)

    def run(_):
        target.focus_set()
        if isinstance(target, (Button, Checkbutton, Radiobutton, ttk.Button)):
            target.invoke()
        elif hasattr(target, 'selection_range'):
            target.selection_range(0, 'end')
        return 'break'

    letter = widget.cget('text')[position]
    for key in (letter.lower(), letter.upper()):  # upper case with Caps Lock on
        window.bind('<Alt-%s>' % key, run)


def dialog_units(window):
    """Return the pixels in a horizontal and a vertical dialog unit. Windows lays out its dialogs in these, so that
    they grow with the font: a quarter of the width of an average letter, and an eighth of the height of a line."""
    letters = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    default = font.Font(window, name='TkDefaultFont', exists=True)
    return default.measure(letters) / len(letters) / 4, default.metrics('linespace') / 8


def place_over(window, parent):
    """Show a hidden window over its parent, a little below the menu bar, but always on the screen."""
    window.update_idletasks()  # to know its size
    left, top = window.winfo_vrootx(), window.winfo_vrooty()
    right = left + max(window.winfo_vrootwidth(), window.winfo_screenwidth())
    bottom = top + max(window.winfo_vrootheight(), window.winfo_screenheight())
    x = min(parent.winfo_rootx() + pixels(window, 45), right - window.winfo_reqwidth() - 20)
    y = min(parent.winfo_rooty() + pixels(window, 60), bottom - window.winfo_reqheight() - 60)
    window.geometry('+%d+%d' % (max(x, left), max(y, top)))
    window.deiconify()


def default_font_family(window):
    """Lucida Console, as in Windows 2000 to 7, or the closest thing that Linux and Mac have."""
    installed = set(font.families(window))
    for family in ('Lucida Console', 'DejaVu Sans Mono', 'Menlo'):
        if family in installed:
            return family
    return 'Courier New'
