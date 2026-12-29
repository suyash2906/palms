<img src="palms.png" width="96" align="left" alt="">

# PALMS

**Use your computer with your hands, from across the room.**<br clear="left">

![An animation of PALMS: a hand points and pinches to tick off a note, takes the window with a fist, throws it away, and scrolls with two fingers](demo.gif)

<sub>An animation, not a recording.</sub>

PALMS sees your hand and your face through the webcam. Point to move the cursor, pinch to click,
and take hold of a window with your fist: throw it aside to close it, or carry it to your other
screen. It knows which screen you are looking at.

It runs on Windows, macOS and Linux, though on the last two [it is still new](#limits). It is free,
needs no account, and works only on your computer:
[no picture is ever sent or saved](#private-and-free).

![All gestures](gestures.png)

## Set it up

You need a webcam, 2 GB of free space, and one of these:

- **Windows** 10 or 11
- **macOS** 14 or newer, with an Apple or an Intel processor
- **Linux** from 2022 or newer, with an Intel or AMD processor: any desktop on X11, and on Wayland
  GNOME 45 to 50 or KDE Plasma 6. [Which one do I have?](#linux)

Copy the line for your system, paste it into the window named here, and press Enter. That fetches
PALMS into the folder `PALMS` in your home folder, sets it up, and starts it. It takes a few minutes.
Everything it needs is kept in that folder. Outside of it there is only an entry in your menu, and on
Windows an icon on the desktop.

**Windows**, in PowerShell:

```powershell
irm https://raw.githubusercontent.com/suyash2906/palms/main/setup/install.ps1 | iex
```

**macOS**, in Terminal, and **Linux**, in a terminal window:

```sh
curl -fsSL https://raw.githubusercontent.com/suyash2906/palms/main/setup/install.sh | sh
```

From then on, start PALMS like any other program: from the Start menu, from Spotlight, or from the menu
of your desktop. It no longer needs the internet.

<details>
<summary><b>Without that line</b></summary>

[Download PALMS as a ZIP file](https://github.com/suyash2906/palms/archive/refs/heads/main.zip) and
unpack it to where it shall stay. Then:

- Windows: double-click `palms.bat`. If Windows warns of it, choose "More info", "Run anyway".
- macOS and Linux: open a terminal in that folder and type `sh palms.sh`.

</details>

<details>
<summary><b>macOS: two permissions</b></summary>

macOS asks before a program may use the camera, and before it may move the cursor. PALMS runs in a
Terminal window, so what you allow there is Terminal:

1. **Camera:** choose OK when it asks.
2. **Accessibility:** choose "Open System Settings" and switch Terminal on.

PALMS waits for both and goes on by itself. If you chose something else at first, both are in System
Settings, Privacy & Security.

Also, click the green camera symbol in the menu bar and switch **Reactions** off. Otherwise macOS
draws balloons and fireworks into the picture when you hold up your thumb. If your iPhone turns up as
the camera, see [Settings](#settings).

</details>

<a name="linux"></a>
<details>
<summary><b>Linux: which desktop, and what it may ask</b></summary>

- **GNOME on Wayland**, as in Ubuntu and Fedora, lets no program move the cursor. So PALMS brings a
  small [extension for GNOME](palms/system/gnome-extension/extension.js), which answers only PALMS. After
  the first start you have to log out and in again, once.
- **KDE Plasma 6 on Wayland**, as in Kubuntu and Fedora KDE: nothing to do. An entry in the menu that
  you do not see allows PALMS to move the cursor, and as long as PALMS runs, KDE runs a small
  [script](palms/system/kwin-script.js) for it, which finds and moves the windows.
- **Any desktop on X11**, such as Cinnamon, XFCE or MATE: nothing to do.
- **Others on Wayland**, such as Sway, Hyprland or COSMIC, do not work. Choose the X11 session where you
  log in, if there is one.
- If your system lacks some small packages for drawing PALMS' display, it shows which, and offers to
  install them.

`echo $XDG_SESSION_TYPE $XDG_CURRENT_DESKTOP` tells you what you have.

</details>

## Use it

1. Start PALMS. After a few seconds it says that it is ready.
2. Face a screen and hold up an open hand. The screen lights up at its edges, and a ring marks the
   cursor.
3. Lower your hand to stop. PALMS then does nothing until you hold up an open hand again.

**Hold your hand up while you use it:** fingers pointing up, beside your chest or your face. A hand
that hangs down or lies somewhere is at rest for PALMS. And one right at your face does not wake it up,
so you can scratch your head or drink.

| To | Do this |
|---|---|
| Pause PALMS and turn the camera off | `Ctrl+Alt+P` (Mac: `Control+Option+P`), or click its icon by the clock |
| Go on | The same again |
| End PALMS | Choose Quit in the menu of that icon, or close the window it runs in |
| Get PALMS out of the way for a moment | Move the real mouse. PALMS lets go at once |

### Learn it

The practice takes you through all gestures in about a quarter of an hour, with breaks. Nothing you do
there reaches your own windows.

Windows:

```powershell
& "$HOME\PALMS\palms.bat" practice
```

macOS and Linux:

```sh
~/PALMS/palms.sh practice
```

These work the same way:

| Command | What it does |
|---|---|
| `practice --only right throw swipe` | Practises only some of them |
| `practice --only speed` | Finds out in 2 minutes which speed of the cursor suits you |
| `range-check` | Learns in 2 minutes how you look at your screens, and measures how well PALMS sees you |

### All gestures in words

Either hand works. "Pinch" means that thumb and finger touch.

| Do this | And this happens |
|---|---|
| Open hand, held up | PALMS wakes up. While it is awake, an open hand moves nothing, so you can bring your arm back |
| One finger up, move | The cursor moves. A slow hand moves it finely, a quick one across the whole screen |
| Pinch with the first finger, briefly | Click. Twice quickly: double-click |
| Pinch with the first finger, keep it and move | Drag, or mark text |
| From an open hand, pinch with the middle finger, briefly | Right-click, as soon as they part again |
| From an open hand, pinch with the ring finger, briefly | Middle-click, the same way |
| Two fingers up, move up or down | Scroll |
| Open hand, then a fist | Takes hold of the top window on the screen you look at |
| ... throw it aside and open the hand on the way | It turns dark, and closes as soon as your hand comes back, or after 1.5 seconds. A fist before that keeps it |
| ... look at the other screen, open the hand | Puts it there |
| ... a second fist, pull apart or push together | Makes it as large as the screen, or puts it away |
| ... open the hand where it is | Nothing: it stays as it was |
| Sweep an open hand aside | To the app before this one. Several times: further back. Your arm's way back does not count |
| Sweep an open hand up | All windows. Again: back |
| Pinch with both hands, pull apart or push together | Zoom in or out |
| Thumbs-up, then open the hand | Play or pause |
| Thumbs-up, lean it to the right or left and hold it | Louder or quieter |
| Thumbs-up, flick it to the right or left and back | Next track, or the one before |

### Which screen

PALMS knows from your system's display settings where the screens are. Which one you look at it takes
from your head and eyes:

- The cursor goes to the screen that you look at. While you drag something it stays.
- If it is on the wrong one, push the cursor over the edge to the other. PALMS believes your hand more
  than its own eyes.
- It gets better with a range check.

### Settings

They are in `config.toml` in the folder of PALMS, each with a short explanation: how fast the cursor and
pages move, and which camera to use. After a change, start PALMS again.

## Private and free

- **No picture leaves your computer, and none is saved.** Each one is looked at in memory and thrown
  away. The practice and the range check write down positions as numbers, in the folder `data`. You can
  delete that at any time.
- **PALMS never uses the internet** once it is set up. Python's networking is switched off when it
  starts, and [a test](tests/test_local_only.py) looks through the libraries it uses for internet code.
- **Nothing to pay:** no account, key, trial or subscription, neither for PALMS nor for what it is made
  of.
- MediaPipe, which finds the hands, stays at version 0.10.21.
  [Later ones send usage statistics to Google](https://github.com/google-ai-edge/mediapipe/issues/6291).

## Bring it up to date, or remove it

The line from [Set it up](#set-it-up) also brings PALMS up to date. Your settings stay as they are.

To remove PALMS, take it out of the menu and then delete its folder. Nothing else is left. (On a Mac,
also switch Terminal off again under Accessibility, unless something else needs it.)

Windows:

```powershell
& "$HOME\PALMS\palms.bat" remove
```

macOS and Linux:

```sh
~/PALMS/palms.sh remove
```

## If something does not work

| What you see | What to do |
|---|---|
| "The camera's shutter is closed" | Slide it open, or switch the camera on. Many laptops have a key for it |
| It does not wake up | Hold the open hand still for a moment, fingers up, beside your chest or face but not in front of it, and face a screen |
| A thumbs-up or a fist does nothing | PALMS may be asleep. Hold up your open hand first |
| A right-click becomes something else, or nothing | Start with an open hand, let only the middle finger touch the thumb, and part them again within a second |
| A throw only puts the window down | Throw it faster, and open the hand while it still moves. 12 cm are enough |
| A window stays open although you threw it away | A fist before it closed keeps it. Bring your hand back open, then make the next fist |
| A sweep does nothing | Hold the open hand still for a moment. Then sweep it 30 cm or more, quickly, and keep it open |
| Gestures get lost | More light. In a dim room the camera blurs quick hands. PALMS says so when it is too dark |
| It thinks you look at the other screen | Push the cursor over the edge. If that happens often, do the range check |
| "... runs as administrator" | Windows does not let ordinary programs click there. Use the real mouse for that window |
| The cursor does not move while you use the real mouse | That is meant: PALMS steps back for 1.5 seconds |
| It asks about unsaved work after a throw | A throw presses the window's X, so the program asks as usual. Answer it with a click |
| The camera is dark in other programs | PALMS sets it to short exposures and puts that back when it ends. If it was ended by force, start it once more and end it normally |

## Limits

- The camera has to see you: a laptop's lid stays open and faces the room.
- Your eyes choose the screen, your hand does the aiming. A webcam is not precise enough to tell what
  exactly you look at.
- PALMS never types, and it cannot use the lock screen or the questions your system asks about
  permissions.
- With a real camera and a real hand it has been used on Windows 11, from 0.8 to 2.4 m away. On macOS and
  Linux it has passed its tests, with made-up hands and real windows, but nobody has used it there yet.
  If you do, [tell how it went](https://github.com/suyash2906/palms/issues).
- On a Mac, zooming acts on the window that is in use, not on the one under the cursor.

## How it is made

Two processes. One has the camera and finds hands and face (`tracker.py`). The other turns that into
what the computer does, and draws the display:

| File in `palms` | What it does |
|---|---|
| `app.py` | Starts everything and holds it together |
| `tracker.py`, `hands.py`, `shapes.py`, `strokes.py` | See hands, their shapes and quick moves |
| `screens.py` | Which screen is looked at |
| `gestures.py` | Decides which gesture it is, with `buttons.py`, `grip.py` and `extras.py` |
| `pointer.py`, `mouse.py`, `keys.py`, `windows.py` | Move the cursor, press buttons and keys, find and move windows |
| `hud.py`, `tray.py` | The display and the icon |
| `practice.py`, `pictures.py`, `rangecheck.py` | The practice, its drawings and the sheet above, the range check |
| `system/` | All that differs between Windows, macOS and Linux |

The tests need no camera and touch nothing of yours. In the folder of PALMS, with
[uv](https://docs.astral.sh/uv/) installed:

```sh
uv run --group dev pytest
```

Those with `PALMS_REAL=1` move the real cursor and open windows of their own, so leave the computer alone
while they run.

PALMS is made with [MediaPipe](https://github.com/google-ai-edge/mediapipe),
[OpenCV](https://github.com/opencv/opencv), [Qt for Python](https://doc.qt.io/qtforpython-6/) and
[NumPy](https://github.com/numpy/numpy).

## Licence

[MIT](LICENSE)
