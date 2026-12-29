"""What differs between Windows, macOS and Linux. Nothing else in PALMS knows which one it is.

Each of them has a module here, and all of these offer the same:

    NAME, FONT          what it is called, and the font of its display
    PAUSE               the keys that pause PALMS, as they are written on the keyboard
    BARRED, NO_CAMERA   what to say about a window that is out of reach, and why a camera
                        might not open
    prepare()           before Qt or anything else begins
    introduce(qt)       tells the system who this is, once Qt is there
    missing()           what its owner has to do first, or "". Before Qt is there
    put_in_menu(folder) so that it starts like any other program. Returns what to say then
    take_out_of_menu()  and that undone
    alone(name)         None if PALMS runs already. Else what to call when it ends
    when_closed(...)    the window it runs in is closed: end in good order
    full_speed()        this is in use, though it is never in front
    shelter(), apart()  the camera's process does not go down with that window: called by the
                        thread that starts it, and by that process itself
    screens(), layout() where the screens are, and only that
    Cursor              the real mouse, and the few keys that PALMS presses
    Desk                the windows of other programs
    PauseKey            hears the pause keys, whatever program is being used
    volume()            how loud it is, from 0 to 1
    light_panel()       whether the icon lies on a light ground
    beep(pitch, ms)     a short tone
    sees_through()      whether windows can be seen through here, as the display has to be
    float_above(widget) the display lies above everything. Before it is shown
    cover(widget)       shows a window of PALMS itself on all of its screen, over every bar there
    come_forward(...)   and this one is the active one now
    picture(...)        a live picture of a window, for the one in the hand, or None
    open_camera(...)    a palms.camera.Source
    Controls            the switches of the camera's driver
"""

import sys

if sys.platform == "win32":
    from palms.system.windows import *          # noqa: F401, F403
elif sys.platform == "darwin":
    from palms.system.macos import *            # noqa: F401, F403
else:
    from palms.system.linux import *            # noqa: F401, F403
