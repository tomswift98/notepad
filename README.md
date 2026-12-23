# notepad
Python clone of Microsoft's classic text editor.

![image](images/screenshot.png)

This project aims to replicate the basic text editor that has shipped with the Microsoft Windows operating system since 1985. No specific version of the program is being targeted. The goal is to include the "greatest hits" of Notepad's features, and provide a versatile cross-platform editor with a familiar user interface.    

## Download
Get the latest version from the [Releases page](https://github.com/tomswift98/notepad/releases).

| System | File | Install |
| --- | --- | --- |
| Debian, Ubuntu, Mint, MX Linux | `python-notepad_*_all.deb` | See below, or `sudo apt install ./python-notepad_*_all.deb` |
| Other Linux | `Notepad-*-linux-x86_64.tar.gz` | Extract and run `notepad` |
| Windows | `Notepad-*-windows.zip` | Extract and run `notepad.exe` |
| Mac | `Notepad-*-mac.zip` | Extract and move `Notepad` to Applications |

The programs are not signed. Windows may ask for confirmation: choose More info, then Run anyway. A Mac blocks it the first time: open System Settings, Privacy & Security, then choose Open Anyway.

### Install and update with apt
On Debian 12, Ubuntu 22.04, Mint 21, MX Linux 23, or anything newer:
```bash
sudo curl -fLo /etc/apt/sources.list.d/python-notepad.sources https://github.com/tomswift98/notepad/releases/latest/download/python-notepad.sources
sudo apt update
sudo apt install python-notepad
```
New versions then arrive with the other updates of the system. To stop that, delete `/etc/apt/sources.list.d/python-notepad.sources`.

`Packages`, `InRelease` and `python-notepad.sources` on the Releases page are for apt. There is no need to download them by hand.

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
The release is also the source for apt, which has to be signed. The private key is in the secret `APT_SIGNING_KEY`, under Settings, Secrets and variables, Actions. Keep a copy of it somewhere safe: with a different key, everyone who installed Notepad with apt has to download `python-notepad.sources` again.

To make a key:
```bash
export GNUPGHOME="$(mktemp -d)"
gpg --batch --passphrase '' --quick-generate-key 'Notepad releases' ed25519 sign never
(umask 077; gpg --armor --export-secret-keys > ~/notepad-signing-key.asc)
```
Paste everything in `notepad-signing-key.asc` into the secret.

## Line endings and system files
Every file keeps its own line endings, encoding, permissions and links, also when it has a mix of line endings. Only what you edit changes. New files get the line endings of the system that Notepad runs on. The status bar shows which kind a file has. If saving fails, for example because the disk is full, the file stays what it was. If Notepad is stopped in the middle of a save, it tells you where the old text is when you open the file again.

To edit a file that belongs to the system on Linux, let `sudoedit` start Notepad. Notepad then runs as you, and only the finished file is copied with extra rights:
```bash
SUDO_EDITOR=python-notepad sudoedit /etc/hosts
```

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
| [notepad.py](notepad.py), [look.py](look.py), [filewindow.py](filewindow.py), [printing.py](printing.py), [safefile.py](safefile.py), [settings.py](settings.py), [textfile.py](textfile.py) and [tests](tests) | [GLWT](LICENSE), or GPL v3 or later. |

The Font dialog is based on j4321's GPL code and the editor imports it, so the complete program is distributed under GPL v3 or later. If you only want the editor code, without the Font dialog, take it under GLWT.
