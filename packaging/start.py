"""What the packaged program runs. With --self-test, check that everything it needs was packaged."""
import os
import sys
import tempfile

# A packaged program looks for libraries in its own folder first. Do not pass that on to the
# programs it starts, such as lp and the web browser, which need the ones of the system.
if getattr(sys, 'frozen', False) and sys.platform.startswith('linux'):
    original = os.environ.pop('LD_LIBRARY_PATH_ORIG', None)
    os.environ.pop('LD_LIBRARY_PATH', None)
    if original:
        os.environ['LD_LIBRARY_PATH'] = original

import filewindow  # noqa: E402
import look  # noqa: E402
import notepad  # noqa: E402
import printing  # noqa: E402
import settings  # noqa: E402


def self_test():
    with tempfile.TemporaryDirectory() as folder:
        settings.PATH = os.path.join(folder, 'settings.json')
        window = notepad.Tk(className='Notepad')
        editor = notepad.notepad = notepad.Interface(window)
        window.update()
        if not editor.can_drop:
            raise RuntimeError('drag and drop is missing')
        if os.name == 'nt':
            window.wm_iconbitmap(os.path.join(look.IMAGES, 'notepad.ico'))
        elif len(editor.icons) != 2:
            raise RuntimeError('the icons are missing')

        path = os.path.join(folder, 'test.txt')
        with open(path, 'wb') as f:
            f.write('caf\u00e9 \u4e2d\n'.encode('utf-16'))
        if not notepad.open_path(path) or editor.get_text() != 'caf\u00e9 \u4e2d\n':
            raise RuntimeError('unable to read a file')

        expected = os.environ.get('VERSION')
        if expected and notepad.version() != expected:
            raise RuntimeError('the version is %s, not %s' % (notepad.version(), expected))

        for show in (editor.show_find_replace, editor.show_page_setup, editor.show_print):
            show()
            window.update()
        if sys.platform.startswith('linux'):
            filewindow.FileWindow(window, save=False).destroy()
            # the icons of Tk have data, and ours take their place without it
            for name in ('information', 'warning', 'error'):
                if window.tk.call('::tk::icons::' + name, 'cget', '-data'):
                    raise RuntimeError('the icons for message boxes are missing')
        editor.show_markdown()
        window.update()
        if sys.platform == 'darwin' and printing.pdf_class() is not printing.CoreTextPdf:
            raise RuntimeError('unable to print in the chosen font')
        pdf = os.path.join(folder, 'test.pdf')
        printing.write_pdf(pdf, editor.get_text(), 'test', editor.page_setup, editor.print_font())
        if os.path.getsize(pdf) < 500:
            raise RuntimeError('unable to print')
        editor.save_settings()
        if not settings.load():
            raise RuntimeError('unable to save the settings')
        window.destroy()


if sys.argv[1:] == ['--self-test']:
    # os._exit, because a program without a console would show an error in a window and wait
    try:
        self_test()
    except BaseException as error:
        if sys.stderr:
            print('self-test failed: %r' % error, file=sys.stderr, flush=True)
        os._exit(1)
    os._exit(0)

notepad.main()
