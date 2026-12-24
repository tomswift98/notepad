#!/bin/sh
# Build dist/notepad.old_VERSION_all.deb, for Debian, Ubuntu, Mint and MX Linux.
# Usage: packaging/build_deb.sh VERSION
set -eu

version=${1:?give a version, such as 1.0}
cd "$(dirname "$0")/.."
name=notepad.old  # was python-notepad until 1.1, which it replaces
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
chmod 755 "$build"

install -d "$build/DEBIAN" "$build/usr/bin"
install -Dm644 -t "$build/usr/share/$name" notepad.py look.py filewindow.py printing.py safefile.py settings.py textfile.py mdview.py \
    fontpicker.py tkfontchooser.py
install -Dm644 -t "$build/usr/share/$name/images" images/notepad-icon.png images/notepad-icon-48.png \
    images/message-info.png images/message-warning.png images/message-error.png images/file-icons.png
install -Dm644 images/notepad-icon.png "$build/usr/share/icons/hicolor/256x256/apps/$name.png"
install -Dm644 images/notepad-icon-48.png "$build/usr/share/icons/hicolor/48x48/apps/$name.png"
install -Dm644 packaging/$name.desktop "$build/usr/share/applications/$name.desktop"

cat > "$build/usr/bin/$name" <<END
#!/usr/bin/python3
# Import the program instead of running its file, because Python only keeps the compiled form of what it imports
import sys
sys.path[0] = '/usr/share/$name'
import notepad
notepad.main()
END
chmod 755 "$build/usr/bin/$name"

install -d "$build/usr/share/doc/$name"
{
    echo "https://github.com/tomswift98/notepad"
    echo
    echo "The complete program is under the GNU General Public License, version 3 or later."
    echo "On Debian systems, its text is in /usr/share/common-licenses/GPL-3."
    echo
    echo "tkfontchooser.py is Copyright 2016-2017 Juliette Monsel."
    echo
    echo "notepad.py, look.py, filewindow.py, printing.py, safefile.py, settings.py, textfile.py and mdview.py are also available under this license:"
    echo
    cat LICENSE
} > "$build/usr/share/doc/$name/copyright"
chmod 644 "$build/usr/share/doc/$name/copyright"

cat > "$build/DEBIAN/control" <<END
Package: $name
Version: $version
Architecture: all
Maintainer: tomswift98 <tomswift98@users.noreply.github.com>
Installed-Size: $(du -ks "$build/usr" | cut -f1)
Depends: python3 (>= 3.7), python3-tk
Conflicts: python-notepad
Replaces: python-notepad
Recommends: cups-client, libpangocairo-1.0-0, tkdnd
Section: editors
Priority: optional
Homepage: https://github.com/tomswift98/notepad
Description: Python clone of Microsoft's classic text editor
 A plain text editor that looks and acts like the Notepad of Windows XP.
END

# compile the program once, and leave nothing behind when it is removed
cat > "$build/DEBIAN/postinst" <<END
#!/bin/sh
set -e
if [ "\$1" = configure ]; then py3compile -p $name /usr/share/$name || true; fi
END
cat > "$build/DEBIAN/prerm" <<END
#!/bin/sh
set -e
py3clean -p $name || true
END
chmod 755 "$build/DEBIAN/postinst" "$build/DEBIAN/prerm"

mkdir -p dist
dpkg-deb --root-owner-group --build "$build" "dist/${name}_${version}_all.deb"
