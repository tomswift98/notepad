"""Makes the program look like classic Notepad where the system does not do so by itself."""
import os
from tkinter import Button, Checkbutton, Radiobutton, Scrollbar, TclError, font, ttk

# the colors of the Windows Classic theme
GRAY = '#d4d0c8'
DARK_GRAY = '#808080'
TROUGH = '#eae8e4'
BLUE = '#0a246a'

FOLDER = os.path.dirname(os.path.abspath(__file__))

SCROLL_BAR_WIDTH = 17  # pixels at the usual 96 dots per inch, as in Windows XP
ARROW_BORDER = 2  # pixels that a scroll bar is wider than its arrows


def is_x11(window):
    """Windows and Mac draw their own menus, buttons and scroll bars. On Linux that is up to Tk."""
    return window.tk.call('tk', 'windowingsystem') == 'x11'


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
    style.configure('TCombobox', arrowsize=arrow_size)
    style.configure('TScrollbar', arrowsize=arrow_size)
    style.map('TScrollbar', background=[], arrowcolor=[('disabled', DARK_GRAY)])
    for direction, first, last, sides in (('Vertical', 'up', 'down', 'ns'), ('Horizontal', 'left', 'right', 'ew')):
        part = direction + '.Scrollbar.'
        style.layout('Idle.%s.TScrollbar' % direction, [(part + 'trough', {'sticky': sides, 'children': [
            (part + first + 'arrow', {'side': 'top' if sides == 'ns' else 'left', 'sticky': ''}),
            (part + last + 'arrow', {'side': 'bottom' if sides == 'ns' else 'right', 'sticky': ''})]})])


    # Tk's own icons for message boxes are a light bulb and a red and white triangle
    for name, file in (('information', 'info'), ('warning', 'warning'), ('error', 'error')):
        try:
            window.tk.call('::tk::icons::' + name, 'configure', '-data', '', '-file',
                           os.path.join(FOLDER, 'message-%s.png' % file))
        except TclError:
            pass  # keep the ones of Tk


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
    menu.divider_font = divider_font(menu)  # Tk forgets it when nothing refers to it
    menu.config(font=menu.divider_font)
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
    menu.edge_font = font.Font(menu, size=-1)
    for position in (0, 'end'):
        options = {'state': 'disabled', 'font': menu.edge_font, 'image': gap}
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
