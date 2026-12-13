# AmbiMouse 1.2.4

**For ambidextrous users and anyone training their other hand: use a left-handed and right-handed mouse at once.** Swaps buttons only on mice you pick; no mouse software needed.

![A left-handed and a right-handed mouse: AmbiMouse turns the left-handed mouse's right button into a left click](README.images/demo.gif)

<a href="README.images/tray-menu.png"><img src="README.images/tray-menu.png" alt="Tray menu" height="133"></a>&nbsp;&nbsp;&nbsp;<a href="README.images/settings.png"><img src="README.images/settings.png" alt="Settings" height="133"></a>&nbsp;&nbsp;&nbsp;<a href="README.images/invert-scrolling.png"><img src="README.images/invert-scrolling.png" alt="Invert Scrolling" height="133"></a>

## Features

**No installer, just [download](../../releases/download/1.2.4/AmbiMouse-1.2.4.zip) and `run`. No dependencies except Python.**

- **Per-Mouse Buttons** - Swap the left and right buttons of only the mice you pick. The others stay as they are.
- **Both Mice At Once** - Each click is matched to the mouse that made it, so both mice work side by side.
- **Any Mouse** - No mouse software needed. Windows' own button setting stays as it is.
- **Swap On The Fly** - Check or uncheck mice in the tray menu at any time.
- **Invert Scrolling** - Optionally reverse the scrolling per mouse while their buttons are swapped.

## Requirements

- Windows 11
- [Python](https://www.python.org/downloads/) 3.10 or newer

## Getting started

Open the AmbiMouse folder and run:

```
run
```

AmbiMouse starts in the system tray (a mouse with a blue and an orange button). You can also double-click `AmbiMouse.pyw`.

| Command | |
|---|---|
| `run` | Start AmbiMouse |
| `run stop` | Exit |

## Tray menu

- **Your mice** - Check a mouse to swap its buttons. The menu stays open, so you can check several.
- **Pause** - Stops swapping for now.
- **Settings**
    - **Start With Windows** - Starts at sign-in.
    - **Add To Start Menu** - Adds AmbiMouse to the Start menu.
    - **Invert Scrolling** - Optionally reverse the scrolling per mouse while their buttons are swapped.
    - **Show Advanced** - Shows these options:
        - **Settings Folder** - Where settings are saved. **Apply** moves them there; **Default** moves them back. If both folders have settings, you pick which to keep.
        - **Machine-code Input** (Faster & Experimental) - Handles mouse moves with less CPU. Off by default.
        - **Show Console** - Shows a log of what AmbiMouse does.
    - **Check For Updates** - Checks GitHub for a newer version. **Update Now** downloads it, replaces this copy and restarts AmbiMouse, logging each step.
- **Exit** - Quits. Every mouse goes back to normal.

## Known limitations

- Remote Desktop: the menu says "No Mice Over Remote Desktop". Run AmbiMouse on the PC the mice are plugged into.
- Remote streaming apps: the menu says "No Mice Found". Run AmbiMouse on the PC the mice are plugged into.

## License

[MIT](LICENSE)
