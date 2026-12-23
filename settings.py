# Remembers the settings of notepad.py between sessions.
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import json
import logging as log
import os
import sys

import safefile


def default_path():
    home = os.path.expanduser('~')
    if os.name == 'nt':
        folder = os.environ.get('APPDATA') or home
    elif sys.platform == 'darwin':
        folder = os.path.join(home, 'Library', 'Application Support')
    else:
        folder = os.environ.get('XDG_CONFIG_HOME') or os.path.join(home, '.config')
    return os.path.join(folder, 'python-notepad', 'settings.json')


PATH = default_path()


def load():
    """Return the saved settings, or an empty dictionary. Never fails, the file is not that important."""
    try:
        safefile.check_kind(PATH)  # a pipe or a device could keep Notepad waiting forever
        with open(PATH, encoding='utf-8') as f:
            values = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError, MemoryError) as error:
        log.error('unable to read the settings: %s', error)
        return {}
    return values if isinstance(values, dict) else {}


def save(values):
    """Write the settings. The old ones stay if that fails."""
    temporary = PATH + '.new'
    try:
        safefile.make_folder(os.path.dirname(PATH))
        with open(temporary, 'w', encoding='utf-8') as f:
            json.dump(values, f, indent=4)
        safefile.inherit_owner(temporary)
        os.replace(temporary, PATH)
    except OSError as error:
        log.error('unable to save the settings: %s', error)


def number(values, name, lowest, highest, default=None):
    """Return a number from the settings, or the default if it is missing or makes no sense."""
    value = values.get(name)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and lowest <= value <= highest:
        return value
    return default


def text(values, name, default=None):
    """Return a text that can be shown, or the default."""
    value = values.get(name)
    if isinstance(value, str):
        try:
            value.encode('utf-8')  # half of a character stops Tk
            return value
        except UnicodeEncodeError:
            pass
    return default


def folder(values, name):
    """Return a path, or None. On Linux, its name can have characters that cannot be shown."""
    value = values.get(name)
    return value if isinstance(value, str) else None


def flag(values, name, default=False):
    value = values.get(name)
    return value if isinstance(value, bool) else default
