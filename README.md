# notepad
Python clone of Microsoft's classic text editor.

![image](notepad.png)

This project aims to replicate the basic text editor that has shipped with the Microsoft Windows operating system since 1985. No specific version of the program is being targeted. The goal is to include the "greatest hits" of Notepad's features, and provide a versatile cross-platform editor with a familiar user interface.    

## Requirements
 - Python 3
 - Tkinter

## Usage
Start notepad using: 
```bash
python notepad.py
``` 

## Contributing
Users are encouraged to open any issues found with the program.

Pull requests are welcome to fix issues, or to add new features.

New features are welcome if they are present in a version of Microsoft Notepad, and are implemented in the same way. 

## Files
[notepad.py](notepad.py) - Main program, execute this to start

[printing.py](printing.py) - Page layout and printing on Linux, Mac and Windows

[settings.py](settings.py) - Remembers settings between sessions

[textfile.py](textfile.py) - Encodings and line endings

[tkfontchooser.py](tkfontchooser.py) - Copy of j4321's [tkfontchooser](www.github.com/j4321/tkfontchooser/), made 4/11/2019, with small fixes since

[fontpicker.py](fontpicker.py) - Modifications to [tkfontchooser](tkfontchooser.py) to make interface match Font dialog in Microsoft Notepad

[notepad.ico](notepad.ico) - Primary icon file on Windows

[notepad-icon.png](notepad-icon.png), [notepad-icon-48.png](notepad-icon-48.png) - Primary icon files on Linux and Mac

[transparent.ico](transparent.ico) - Transparent icon file used for popups

[test.txt](test.txt) - Some text used to test file open/save/save as features

## Acknowledgement
[Richard Brodie](https://en.wikipedia.org/wiki/Richard_Brodie_(programmer)/) - Original Microsoft Notepad author

[j4321](www.github.com/j4321/) - Author of tkFontChooser

[MrinalVerma](https://www.geeksforgeeks.org/make-notepad-using-tkinter/) - Author of educational article on using tkinter to create a simple text editor

## License
| Files | License |
| --- | --- |
| [tkfontchooser.py](tkfontchooser.py), [fontpicker.py](fontpicker.py) | [GPL v3](LICENSE-GPL-3.0) or later |
| [notepad.py](notepad.py), [printing.py](printing.py), [settings.py](settings.py), [textfile.py](textfile.py) and [tests](tests) | [GLWT](LICENSE), or GPL v3 or later. |

The Font dialog is based on j4321's GPL code and the editor imports it, so the complete program is distributed under GPL v3 or later. If you only want the editor code, without the Font dialog, take it under GLWT.
