# AmbiMouse 1.3.0

**For ambidextrous users and anyone training their other hand: use a left-handed and right-handed mouse at once.** Swaps buttons only on mice you pick; no mouse software needed.

![A left-handed and a right-handed mouse: AmbiMouse turns the left-handed mouse's right button into a left click](README.images/demo.gif)

<a href="README.images/tray-menu.png"><img src="README.images/tray-menu.png" alt="Tray menu" height="133"></a>&nbsp;&nbsp;&nbsp;<a href="README.images/settings.png"><img src="README.images/settings.png" alt="Settings" height="133"></a>&nbsp;&nbsp;&nbsp;<a href="README.images/invert-scrolling.png"><img src="README.images/invert-scrolling.png" alt="Invert Scrolling" height="133"></a>

## Features

**No installer, just [download](../../releases/download/1.3.0/AmbiMouse-1.3.0.zip) and `run`. No dependencies except Python.**

- **Per-Mouse Buttons** - Swap the left and right buttons of only the mice you pick. The others stay as they are.
- **Both Mice At Once** - Each click is matched to the mouse that made it, so both mice work side by side.
- **Any Mouse** - No mouse software needed. Windows' own button setting stays as it is.
- **Swap On The Fly** - Check or uncheck mice in the tray menu at any time.
- **Invert Scrolling** - Optionally reverse the scrolling per mouse while their buttons are swapped.
- **Remap Buttons** - On the mice you check, Back, Forward, scrolling left / right and swiping up / down can press keys instead, like Ctrl + Win + Left, or do nothing. Each one separately.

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

- **Your mice** - Check a mouse to swap its buttons (unless **Invert Mouse Clicks** is off) and remap them with Remap Buttons. The menu stays open, so you can check several.
- **Pause** - Stops swapping and remapping for now.
- **Settings**
    - **Start With Windows** - Starts at sign-in.
    - **Add To Start Menu** - Adds AmbiMouse to the Start menu.
    - **Invert Mouse Clicks** - Swaps the checked mice's left and right buttons (on by default). Off: the checked mice keep their clicks and only get Remap Buttons and Invert Scrolling.
    - **Invert Scrolling** - Optionally reverse the scrolling per mouse while their buttons are swapped.
    - **Remap Buttons** - Back, Forward, Scroll Left, Scroll Right, Swipe Up and Swipe Down of the checked mice: click **Record** and press keys together (Ctrl, Alt, Shift, Win and any others) to press them instead. Back and Forward hold the keys while held; each swipe or tilt presses them once (two-finger swipes too; Swipe Up / Down replace the Win + Tab / Win + D a touchpad mouse sends). **Do Nothing** turns one off. **Clear** gives the button back.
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
