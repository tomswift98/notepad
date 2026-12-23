# notepad
Python clone of Microsoft's classic text editor.

![image](images/screenshot.png)

This project aims to replicate the basic text editor that has shipped with the Microsoft Windows operating system since 1985. No specific version of the program is being targeted. The goal is to include the "greatest hits" of Notepad's features, and provide a versatile cross-platform editor with a familiar user interface.    

## Download
Get the latest version from the [Releases page](https://github.com/tomswift98/notepad/releases).

| System | File | Install |
| --- | --- | --- |
| Debian, Ubuntu, Mint, MX Linux | `notepad.old_*_all.deb` | See below, or `sudo apt install ./notepad.old_*_all.deb` |
| Other Linux | `Notepad-*-linux-x86_64.tar.gz` | Extract and run `notepad` |
| Windows | `Notepad-*-windows.zip` | Extract and run `notepad.exe` |
| Mac | `Notepad-*-mac.zip` | Extract and move `Notepad` to Applications |

The programs are not signed. Windows may ask for confirmation: choose More info, then Run anyway. A Mac blocks it the first time: open System Settings, Privacy & Security, then choose Open Anyway.

### Install and update with apt
On Debian 12, Ubuntu 22.04, Mint 21, MX Linux 23, or anything newer:
```bash
sudo curl -fLo /etc/apt/sources.list.d/notepad.old.sources https://github.com/tomswift98/notepad/releases/latest/download/notepad.old.sources
sudo apt update
sudo apt install notepad.old
```
Notepad is then in the menu, and `notepad.old file.txt` opens a file from a terminal. The name is short for the Notepad from before. Some versions of Wine already have a command called `notepad`.

Up to version 1.1, the package and its command were called `python-notepad`. Installing `notepad.old` replaces it and keeps your settings.

New versions arrive with the other updates of the system. To stop that, delete `/etc/apt/sources.list.d/notepad.old.sources`.

`Packages`, `InRelease` and `notepad.old.sources` on the Releases page are for apt. There is no need to download them by hand.

## Running from source
Requires Python 3 and Tkinter.
```bash
python notepad.py
python notepad.py file.txt
python notepad.py /p file.txt
``` 
The last one prints the file on the default printer without opening a window.

To open files by dropping them on the window, install `tkdnd` from your Linux system, or run `pip install tkinterdnd2`. Everything else works without it. The downloads above include it, except the `.deb`, which recommends it.

## Contributing
Users are encouraged to open any issues found with the program.

Pull requests are welcome to fix issues, or to add new features.

New features are welcome if they are present in a version of Microsoft Notepad, and are implemented in the same way. 

## Releasing
Push a tag, and GitHub builds the programs and publishes them if the tests pass.
```bash
git tag v1.0
git push origin v1.0
```
The release is also the source for apt, which has to be signed. The private key is in the secret `APT_SIGNING_KEY`, under Settings, Secrets and variables, Actions. Keep a copy of it somewhere safe: with a different key, everyone who installed Notepad with apt has to download `notepad.old.sources` again.

To make a key:
```bash
export GNUPGHOME="$(mktemp -d)"
gpg --batch --passphrase '' --quick-generate-key 'Notepad releases' ed25519 sign never
(umask 077; gpg --armor --export-secret-keys > ~/notepad-signing-key.asc)
```
Paste everything in `notepad-signing-key.asc` into the secret.

## Files
[notepad.py](notepad.py) - Main program, execute this to start

[look.py](look.py) - Colors, scroll bars and window positions like those of old Notepad

[filewindow.py](filewindow.py) - The Open and Save As windows on Linux

[printing.py](printing.py) - Page layout and printing on Linux, Mac and Windows

[safefile.py](safefile.py) - Saves files without risking what was in them

[settings.py](settings.py) - Remembers settings between sessions

[textfile.py](textfile.py) - Encodings and line endings

[tkfontchooser.py](tkfontchooser.py) - Copy of j4321's [tkfontchooser](www.github.com/j4321/tkfontchooser/), made 4/11/2019, with small fixes since

[fontpicker.py](fontpicker.py) - Modifications to [tkfontchooser](tkfontchooser.py) to make interface match Font dialog in Microsoft Notepad

[images](images) - Icons for the program, its message boxes and the file window, and the screenshot above

[packaging](packaging) - Builds the programs for each system

[tests](tests) - The tests, and [test.txt](tests/test.txt), some text used to test file open/save/save as features

## Acknowledgement
[Richard Brodie](https://en.wikipedia.org/wiki/Richard_Brodie_(programmer)) - Original Microsoft Notepad author

[j4321](https://www.github.com/j4321/) - Author of tkFontChooser

[MrinalVerma](https://www.geeksforgeeks.org/make-notepad-using-tkinter/) - Author of educational article on using tkinter to create a simple text editor

## License
| Files | License |
| --- | --- |
| [tkfontchooser.py](tkfontchooser.py), [fontpicker.py](fontpicker.py) | [GPL v3](LICENSE-GPL-3.0) or later |
| [tkinterdnd2 and tkdnd](packaging/LICENSE-tkdnd), included in the downloads for drag and drop | MIT and Tcl license |
| [Python, Tcl/Tk and other libraries](packaging/LICENSE-libraries), included in the downloads other than the .deb | their own, all free to pass on |
| [notepad.py](notepad.py), [look.py](look.py), [filewindow.py](filewindow.py), [printing.py](printing.py), [safefile.py](safefile.py), [settings.py](settings.py), [textfile.py](textfile.py) and [tests](tests) | [GLWT](LICENSE), or GPL v3 or later. |

The Font dialog is based on j4321's GPL code and the editor imports it, so the complete program is distributed under GPL v3 or later. If you only want the editor code, without the Font dialog, take it under GLWT.
