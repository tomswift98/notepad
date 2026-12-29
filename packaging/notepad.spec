# PyInstaller settings for the Windows, Mac and Linux programs.
# Run from the top folder: pyinstaller packaging/notepad.spec
import os
import sys

import tkinterdnd2  # noqa: F401, stop here if it is missing, rather than leave out drag and drop

root = os.path.dirname(SPECPATH)
version = os.environ.get('VERSION', '0.0.0')


def files(*names, folder='.'):
    return [(os.path.join(root, folder, name), folder) for name in names]


with open(os.path.join(workpath, 'VERSION'), 'w') as f:
    f.write(version)  # for the About window

data = files('LICENSE', 'LICENSE-GPL-3.0') + [(os.path.join(workpath, 'VERSION'), '.')]
data += [(os.path.join(root, 'packaging', name), '.') for name in ('LICENSE-tkdnd', 'LICENSE-libraries')]
if sys.platform == 'win32':
    data += files('notepad.ico', 'transparent.ico', folder='images')
else:
    data += files('notepad-icon.png', 'notepad-icon-48.png', 'message-info.png', 'message-warning.png',
                  'message-error.png', 'file-icons.png', folder='images')

a = Analysis([os.path.join(root, 'packaging', 'start.py')], pathex=[root], datas=data,
             excludes=['PIL', 'numpy', 'unittest', 'pydoc', 'test'])

if sys.platform.startswith('linux'):
    # Every desktop has these, and mixing versions of them breaks printing, which uses the system's Pango
    system = ('libX11', 'libXau', 'libXdmcp', 'libXext', 'libXrender', 'libxcb', 'libbrotli', 'libcairo',
              'libdatrie', 'libexpat', 'libfontconfig', 'libfreetype', 'libfribidi', 'libgio',
              'libglib', 'libgmodule', 'libgobject', 'libgraphite2', 'libharfbuzz', 'libpango', 'libpcre',
              'libpixman', 'libpng', 'libthai', 'libbsd', 'libmd', 'libz.', 'libuuid', 'libselinux', 'libmount',
              'libblkid')
    a.binaries = [item for item in a.binaries if not os.path.basename(item[0]).startswith(system)]

pyz = PYZ(a.pure)

if sys.platform == 'darwin':
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name='Notepad', console=False, upx=False,
              target_arch=os.environ.get('MAC_ARCH') or None)
    folder = COLLECT(exe, a.binaries, a.datas, name='Notepad', upx=False)
    app = BUNDLE(folder, name='Notepad.app', icon=os.path.join(root, 'images', 'notepad-icon.png'),
                 bundle_identifier='io.github.tomswift98.notepad', version=version,
                 info_plist={
                     'CFBundleShortVersionString': version,
                     'CFBundleVersion': version,
                     'NSHighResolutionCapable': True,
                     'LSApplicationCategoryType': 'public.app-category.productivity',
                     # offer it for text files, but do not take them over
                     'CFBundleDocumentTypes': [{
                         'CFBundleTypeName': 'Text document',
                         'CFBundleTypeRole': 'Editor',
                         'LSHandlerRank': 'Alternate',
                         'LSItemContentTypes': ['public.plain-text'],
                     }],
                 })
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name='notepad', console=False, upx=False,
              icon=os.path.join(root, 'images', 'notepad.ico') if sys.platform == 'win32' else None)
