"""Measures how fast Notepad is and what it uses. Linux only, with nothing to install.

    python3 tests/benchmark.py                          everything, a few minutes
    python3 tests/benchmark.py --quick                  fewer runs and smaller files
    python3 tests/benchmark.py --against "mousepad --disable-server {}" --against "featherpad -s {}"
    python3 tests/benchmark.py --json after.json        keep the numbers
    python3 tests/benchmark.py --compare before.json    show what changed since then

Leave the mouse and keyboard alone while it runs, because windows open and close. It uses its own settings, not yours.
Compare numbers only with others from the same computer.
"""
import argparse
import ctypes
import json
import os
import shlex
import signal
import statistics
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TICKS = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100
LINE = 'The quick brown fox jumps over the lazy dog, line %07d. WMWMWMWMWMWMWMWMWMWMWMWMWMWMWM\n'

# The least that a Python program with a text window can be: what is above this is up to Notepad
BARE_TK = '''
import sys, tkinter
window = tkinter.Tk()
window.geometry('800x600')
text = tkinter.Text(window, undo=True, wrap='none')
text.pack(expand=True, fill='both')
text.insert('1.0', open(sys.argv[1], encoding='utf-8').read())
window.mainloop()
'''


# ---- Looking at the screen ----

class Screen:
    """Finds new windows, and tells when there is text in them. Works the same for every program."""

    class Image(ctypes.Structure):
        _fields_ = [('width', ctypes.c_int), ('height', ctypes.c_int), ('xoffset', ctypes.c_int),
                    ('format', ctypes.c_int), ('data', ctypes.c_void_p), ('byte_order', ctypes.c_int),
                    ('bitmap_unit', ctypes.c_int), ('bitmap_bit_order', ctypes.c_int), ('bitmap_pad', ctypes.c_int),
                    ('depth', ctypes.c_int), ('bytes_per_line', ctypes.c_int)]

    def __init__(self):
        x = self.x = ctypes.CDLL('libX11.so.6')
        window, pointer, long = ctypes.c_ulong, ctypes.c_void_p, ctypes.c_long
        x.XOpenDisplay.restype = pointer
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [pointer], window
        x.XInternAtom.argtypes, x.XInternAtom.restype = [pointer, ctypes.c_char_p, ctypes.c_int], window
        x.XGetWindowProperty.argtypes = [pointer, window, window, long, long, ctypes.c_int, window] + [pointer] * 5
        x.XGetGeometry.argtypes = [pointer, window] + [pointer] * 7
        x.XGetImage.argtypes = [pointer, window] + [ctypes.c_int] * 2 + [ctypes.c_uint] * 2 + [window, ctypes.c_int]
        x.XGetImage.restype = ctypes.POINTER(self.Image)
        x.XDestroyImage.argtypes = [ctypes.POINTER(self.Image)]
        x.XFree.argtypes = [pointer]
        # a window can disappear while we look at it, which would otherwise end this program
        self.handler = ctypes.CFUNCTYPE(ctypes.c_int, pointer, pointer)(lambda *_: 0)
        x.XSetErrorHandler(self.handler)
        self.display = x.XOpenDisplay(None)
        if not self.display:
            sys.exit('There is no screen. Try: xvfb-run -s "-screen 0 1280x900x24" sh -c "fluxbox & sleep 2; '
                     'python3 tests/benchmark.py"')
        self.root = x.XDefaultRootWindow(self.display)
        self.client_list = x.XInternAtom(self.display, b'_NET_CLIENT_LIST', 0)
        if self.windows() is None:
            sys.exit('This needs a window manager, such as Fluxbox.')

    def windows(self):
        """Return the windows that the window manager knows, or None if there is no window manager."""
        kind, size, count, rest = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.c_void_p()
        self.x.XGetWindowProperty(self.display, self.root, self.client_list, 0, 4096, 0, 33, ctypes.byref(kind),
                                  ctypes.byref(size), ctypes.byref(count), ctypes.byref(rest), ctypes.byref(data))
        if not kind.value:
            return None
        found = set((ctypes.c_ulong * count.value).from_address(data.value)) if count.value else set()
        if data.value:
            self.x.XFree(data)
        return found

    def has_text(self, window):
        """Return whether a strip through the middle of the window is more than one plain color."""
        root, x, y = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_int()
        width, height, border, depth = (ctypes.c_uint() for _ in range(4))
        if not self.x.XGetGeometry(self.display, window, *map(ctypes.byref, (root, x, y, width, height, border, depth))):
            return False
        if width.value < 300 or height.value < 200:
            return False
        image = self.x.XGetImage(self.display, window, 100, height.value // 2, 150, 40, ctypes.c_ulong(-1).value, 2)
        if not image:
            return False
        data = ctypes.string_at(image.contents.data, image.contents.bytes_per_line * image.contents.height)
        self.x.XDestroyImage(image)
        return data != data[:4] * (len(data) // 4)


# ---- Looking at a program from outside ----

def family(pid):
    """Return a process and everything it started. The single-file program, for example, is two processes."""
    found = [pid]
    for parent in found:
        try:
            for task in os.listdir('/proc/%d/task' % parent):
                with open('/proc/%d/task/%s/children' % (parent, task)) as f:
                    found += map(int, f.read().split())
        except OSError:
            pass
    return found


def cpu_seconds(pids):
    total = 0
    for pid in pids:
        try:
            with open('/proc/%d/stat' % pid) as f:
                fields = f.read().rpartition(')')[2].split()
            total += int(fields[11]) + int(fields[12])
        except OSError:
            pass
    return total / TICKS


def wakeups(pids):
    total = 0
    for pid in pids:
        try:
            with open('/proc/%d/status' % pid) as f:
                total += sum(int(line.split()[1]) for line in f if 'ctxt_switches' in line)
        except OSError:
            pass
    return total


def memory(pids):
    """Return megabytes: everything it touches, its fair share of that, and what closing it would free."""
    sizes = dict.fromkeys(('Rss', 'Pss', 'Private_Clean', 'Private_Dirty'), 0)
    for pid in pids:
        try:
            with open('/proc/%d/smaps_rollup' % pid) as f:
                for line in f:
                    name = line.split(':')[0]
                    if name in sizes:
                        sizes[name] += int(line.split()[1]) / 1024
        except OSError:
            pass
    return sizes['Rss'], sizes['Pss'], sizes['Private_Clean'] + sizes['Private_Dirty']


def run_once(screen, command, path, environment, idle=0):
    """Start a program with a file. Return what it cost until the text was on the screen, and after that."""
    before = screen.windows()
    words = [path if word == '{}' else word for word in command]
    start = time.perf_counter()
    process = subprocess.Popen(words, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    result = {}
    try:
        shown = False
        while not shown:
            if process.poll() is not None or time.perf_counter() - start > 120:
                raise RuntimeError('%s did not show the file' % words[0])
            shown = any(screen.has_text(window) for window in screen.windows() - before)
            time.sleep(0.001)
        result['text on screen (ms)'] = (time.perf_counter() - start) * 1000

        # it may still be busy, so wait until it has done nothing for half a second
        used, quiet_since = -1, time.perf_counter()
        while time.perf_counter() - quiet_since < 0.5 and time.perf_counter() - start < 180:
            now = cpu_seconds(family(process.pid))
            if now > used + 0.011:  # one tick is the cursor
                used, quiet_since = now, time.perf_counter()
            time.sleep(0.02)
        pids = family(process.pid)
        result['CPU to get there (ms)'] = used * 1000
        for name, value in zip(('memory, all (MB)', 'memory, share (MB)', 'memory, own (MB)'), memory(pids)):
            result[name] = value
        if idle:
            time.sleep(1)
            cpu, wakes = cpu_seconds(pids), wakeups(pids)
            time.sleep(idle)
            result['idle CPU (%)'] = (cpu_seconds(pids) - cpu) / idle * 100
            result['idle wake-ups (per s)'] = (wakeups(pids) - wakes) / idle
    finally:
        for pid in reversed(family(process.pid)):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        process.wait()
        deadline = time.perf_counter() + 5
        while screen.windows() - before and time.perf_counter() < deadline:
            time.sleep(0.01)
    return result


# ---- Looking at Notepad from inside ----

def inside(path, line_count):
    """Runs in a process of its own. Do things in the real editor and print how long each took, in ms."""
    sys.path.insert(0, REPO)
    import logging
    from tkinter import Tk
    import notepad as app
    logging.disable(logging.CRITICAL)

    window = Tk(className='Notepad')
    window.geometry('800x600')
    editor = app.notepad = app.Interface(window)
    editor.word_wrap.set(False)
    editor.toggle_word_wrap()
    window.update()
    text = editor.text_area
    text.focus_force()
    window.update()
    results = {}

    def measure(name, action, times=1):
        taken = []
        for _ in range(times):
            start = time.perf_counter()
            action()
            window.update()  # until it is drawn
            taken.append((time.perf_counter() - start) * 1000)
        results[name + ' (ms)'] = statistics.median(taken)
        if times >= 100:
            results[name + ', slowest 1% (ms)'] = sorted(taken)[int(times * 0.99)]

    measure('open', lambda: app.open_path(path))
    middle = '%d.10' % (line_count // 2)
    text.mark_set('insert', middle)
    text.see('insert')
    window.update()
    measure('type a letter', lambda: text.event_generate('<Key>', keysym='a'), 200)
    measure('page down', lambda: text.event_generate('<Next>'), 100)
    measure('jump to the end', lambda: text.see('end'))
    measure('jump to the start', lambda: text.see('1.0'))
    measure('select all', editor.select_all)
    measure('extend the selection', lambda: text.event_generate('<Shift-Left>'), 1)
    text.tag_remove('sel', '1.0', 'end')
    window.update()

    editor.search_string = 'line %07d' % (line_count - 5)
    text.mark_set('insert', '1.0')
    measure('find near the end', editor.find)
    measure('check for changes', editor.has_changed)
    measure('save', app.save_file)
    text.tag_remove('sel', '1.0', 'end')
    editor.search_string = 'lazy'
    measure('replace all, one per line', lambda: editor.replace_all('sleepy'))
    measure('undo that', editor.undo)
    with open('/proc/self/status') as f:
        results['most memory (MB)'] = next(int(line.split()[1]) for line in f if line.startswith('VmHWM')) / 1024
    print(json.dumps(results))
    sys.stdout.flush()
    os._exit(0)


# ---- Putting it together ----

def median_of(runs):
    return {name: statistics.median(run[name] for run in runs if name in run) for run in runs for name in run}


def show_table(title, columns, before=None):
    """Print a dictionary of columns, each a dictionary of rows."""
    names = list(dict.fromkeys(name for column in columns.values() for name in column))
    width = max(map(len, names)) + 2
    size = max([20 if before else 12] + [len(name) + 2 for name in columns])
    print('\n' + title)
    print(' ' * width + ''.join(name.rjust(size) for name in columns))
    for name in names:
        cells = []
        for column, values in columns.items():
            value = values.get(name)
            cell = '' if value is None else '%.0f' % value if value >= 100 else '%.1f' % value
            old = (before or {}).get(column, {}).get(name)
            if old and value is not None:
                cell += ' (%+.0f%%)' % ((value / old - 1) * 100)
            cells.append(cell.rjust(size))
        print(name.ljust(width) + ''.join(cells))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--runs', type=int, default=10, help='how often to start each program')
    parser.add_argument('--quick', action='store_true', help='3 runs, and no 10 MB file')
    parser.add_argument('--against', action='append', default=[], metavar='COMMAND',
                        help='another editor to start as well, with {} for the file')
    parser.add_argument('--json', metavar='FILE', help='write the numbers to a file')
    parser.add_argument('--compare', metavar='FILE', help='show the change since an earlier --json')
    parser.add_argument('--inside', nargs=2, help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.inside:
        return inside(options.inside[0], int(options.inside[1]))
    if not sys.platform.startswith('linux'):
        sys.exit('This only works on Linux.')

    before = {}
    if options.compare:
        with open(options.compare) as f:
            before = json.load(f)
    runs = 3 if options.quick else options.runs
    screen = Screen()
    python = sys.executable
    programs = {'Notepad': [python, os.path.join(REPO, 'notepad.py'), '{}'],
                'bare Python+Tk': [python, '-c', BARE_TK, '{}']}
    for command in options.against:
        words = shlex.split(command)
        programs[os.path.basename(words[0])] = words if '{}' in words else words + ['{}']

    with tempfile.TemporaryDirectory() as folder:
        environment = dict(os.environ, XDG_CONFIG_HOME=os.path.join(folder, 'config'), PYTHONPATH='')
        files = {}
        for name, size in (('10 KB', 10**4), ('1 MB', 10**6), ('10 MB', 10**7)):
            if options.quick and size > 10**6:
                continue
            count = size // len(LINE % 0)
            path = os.path.join(folder, name.replace(' ', '') + '.txt')
            with open(path, 'w') as f:
                f.writelines(LINE % i for i in range(1, count + 1))
            files[name] = path, count

        # Take turns, so that something else on the computer does not slow down only one of them.
        # The first round only gets everything into the disk cache.
        small = files['10 KB'][0]
        starts = {name: [] for name in programs}
        for i in range(runs + 1):
            for name, command in programs.items():
                print('\rstarting programs, round %d of %d ' % (i, runs), end='', file=sys.stderr, flush=True)
                result = run_once(screen, command, small, environment, idle=10 if i == 1 else 0)
                if i:
                    starts[name].append(result)
        results = {'start': {name: median_of(found) for name, found in starts.items()}}

        work = {}
        for name, (path, count) in files.items():
            found = []
            for i in range(3):
                print('\rediting a file of %s, round %d of 3 ' % (name, i + 1), end='', file=sys.stderr, flush=True)
                with open(path, 'w') as f:
                    f.writelines(LINE % j for j in range(1, count + 1))
                output = subprocess.run([python, os.path.abspath(__file__), '--inside', path, str(count)],
                                        env=environment, stdout=subprocess.PIPE, check=True, timeout=900).stdout
                found.append(json.loads(output))
            work[name] = median_of(found)
        results['work'] = work
        print(file=sys.stderr)

    show_table('Starting with a 10 KB file (median of %d)' % runs, results['start'], before.get('start'))
    show_table('Working in Notepad, by size of the file (median of 3)', results['work'], before.get('work'))
    if options.json:
        with open(options.json, 'w') as f:
            json.dump(results, f, indent=1)


if __name__ == '__main__':
    main()
