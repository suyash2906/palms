// PALMS moves the cursor and the windows by way of this. On Wayland no ordinary program may do
// that, but an extension of the shell may. It answers nobody but PALMS: see _admit().
//
// Everything is asked with one method, Ask(what, values), and values and answers are JSON.
// Places are those of the shell. PALMS itself is in palms/system/gnome.py.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const NAME = 'org.palms.Desktop';
const PATH = '/org/palms/Desktop';
const INTERFACE = `
<node>
  <interface name="${NAME}">
    <method name="Ask">
      <arg name="what" type="s" direction="in"/>
      <arg name="values" type="s" direction="in"/>
      <arg name="answer" type="s" direction="out"/>
    </method>
    <signal name="Pressed"/>
  </interface>
</node>`;

const PAUSE = '<Control><Alt>p';
const BUTTONS = {
    left: Clutter.BUTTON_PRIMARY, right: Clutter.BUTTON_SECONDARY, middle: Clutter.BUTTON_MIDDLE,
};
const KEYS = {
    apps: Clutter.KEY_Alt_L, tab: Clutter.KEY_Tab, ctrl: Clutter.KEY_Control_L,
    play: Clutter.KEY_AudioPlay, next: Clutter.KEY_AudioNext, previous: Clutter.KEY_AudioPrev,
    louder: Clutter.KEY_AudioRaiseVolume, quieter: Clutter.KEY_AudioLowerVolume,
};
// What people know as windows. Menus, panels and the like have other types.
const WINDOWS = [
    Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG,
    Meta.WindowType.UTILITY,
];

const now = () => GLib.get_monotonic_time();

export default class Palms extends Extension {
    enable() {
        // Who may ask: for each connection what tells that it is gone, and what it holds down.
        this._callers = new Map();
        this._pausing = null;                             // the connection that waits for the keys
        this._pauses = Meta.KeyBindingAction.NONE;

        const backend = global.stage.context?.get_backend?.() ?? Clutter.get_default_backend();
        const seat = backend.get_default_seat();
        this._mouse = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        this._keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);

        this._pressed = global.display.connect('accelerator-activated', (_display, action) => {
            if (this._pausing && action === this._pauses)
                Gio.DBus.session.emit_signal(this._pausing, PATH, NAME, 'Pressed', null);
        });
        this._object = Gio.DBusExportedObject.wrapJSObject(INTERFACE, this);
        this._object.export(Gio.DBus.session, PATH);
        this._name = Gio.DBus.session.own_name(NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    }

    // The shell does this too while the screen is locked. PALMS cannot do anything then.
    disable() {
        Gio.DBus.session.unown_name(this._name);
        this._object.unexport();
        for (const who of [...this._callers.keys()])
            this._forget(who);
        global.display.disconnect(this._pressed);
        this._callers = this._object = this._mouse = this._keyboard = null;
    }

    AskAsync([what, values], invocation) {
        try {
            const who = invocation.get_sender();
            if (!this._callers.has(who) && !this._admit(who)) {
                invocation.return_dbus_error(`${NAME}.Refused`, 'This is only for PALMS.');
                return;
            }
            const answer = this._answers[what].call(this, who, ...JSON.parse(values));
            invocation.return_value(new GLib.Variant('(s)', [JSON.stringify(answer ?? null)]));
        } catch (problem) {
            invocation.return_dbus_error(`${NAME}.Failed`, `${problem}`);
        }
    }

    // Else any program could use the mouse. Only one that lies in the folder of PALMS may, and
    // that folder is written down next to this file.
    _admit(who) {
        const [process] = Gio.DBus.session.call_sync(
            'org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
            'GetConnectionUnixProcessID', new GLib.Variant('(s)', [who]), null,
            Gio.DBusCallFlags.NONE, 1000, null).deepUnpack();
        const program = GLib.file_read_link(`/proc/${process}/exe`);
        const [, folder] = this.dir.get_child('folder').load_contents(null);
        if (!program.startsWith(`${new TextDecoder().decode(folder).trim()}/`))
            return false;
        const watch = Gio.bus_watch_name_on_connection(
            Gio.DBus.session, who, Gio.BusNameWatcherFlags.NONE, null, () => this._forget(who));
        this._callers.set(who, {watch, buttons: new Set(), keys: new Set()});
        return true;
    }

    // It is gone. Nothing may stay pressed.
    _forget(who) {
        const caller = this._callers.get(who);
        if (!caller)
            return;
        for (const name of caller.buttons)
            this._mouse.notify_button(now(), BUTTONS[name], Clutter.ButtonState.RELEASED);
        for (const name of caller.keys)
            this._keyboard.notify_keyval(now(), KEYS[name], Clutter.KeyState.RELEASED);
        if (this._pausing === who)
            this._listen(null);
        Gio.bus_unwatch_name(caller.watch);
        this._callers.delete(who);
    }

    // Hear the pause keys for this connection. False if they are taken already.
    _listen(who) {
        if (this._pauses !== Meta.KeyBindingAction.NONE) {
            global.display.ungrab_accelerator(this._pauses);
            this._pauses = Meta.KeyBindingAction.NONE;
        }
        this._pausing = who;
        if (!who)
            return true;
        this._pauses = global.display.grab_accelerator(PAUSE, Meta.KeyBindingFlags.IGNORE_AUTOREPEAT);
        if (this._pauses === Meta.KeyBindingAction.NONE)
            return false;
        Main.wm.allowKeybinding(Meta.external_binding_name_for_action(this._pauses),
            Shell.ActionMode.ALL);
        return true;
    }

    _all() {
        return global.get_window_actors().map(actor => actor.meta_window)
            .filter(window => window && WINDOWS.includes(window.get_window_type()));
    }

    _find(id) {
        const found = this._all().find(window => window.get_id() === id);
        if (!found)
            throw new Error('gone');
        return found;
    }

    _about(window) {
        const {x, y, width, height} = window.get_frame_rect();
        return {
            id: window.get_id(), process: window.get_pid(), title: window.get_title() ?? '',
            box: [x, y, x + width, y + height], seen: window.showing_on_its_workspace(),
            above: window.is_above(), active: window.has_focus(),
            // GNOME 49 has another way to say these two.
            large: window.is_maximized?.() ?? window.get_maximized() === Meta.MaximizeFlags.BOTH,
            whole: window.is_fullscreen(), closes: window.can_close(),
            grows: window.can_maximize(), hides: window.can_minimize(),
            resizes: window.allows_resize(),
            waits: this._all().some(other => other.get_transient_for() === window &&
                other.get_window_type() === Meta.WindowType.MODAL_DIALOG),
        };
    }

    _answers = {
        hello() {
            return this.metadata['version-name'];
        },

        // -- the mouse and the keys
        where() {
            const [x, y] = global.get_pointer();
            return [x, y];
        },
        place(_who, x, y) {
            this._mouse.notify_absolute_motion(now(), x, y);
        },
        button(who, name, down) {
            const {buttons} = this._callers.get(who);
            if (down)
                buttons.add(name);
            else
                buttons.delete(name);
            this._mouse.notify_button(now(), BUTTONS[name],
                down ? Clutter.ButtonState.PRESSED : Clutter.ButtonState.RELEASED);
        },
        // How far to scroll, as a touchpad does: 10 is a notch of a wheel.
        scroll(_who, right, down) {
            this._mouse.notify_scroll_continuous(now(), right, down, Clutter.ScrollSource.FINGER,
                Clutter.ScrollFinishFlags.NONE);
        },
        key(who, name, down) {
            const {keys} = this._callers.get(who);
            if (down)
                keys.add(name);
            else
                keys.delete(name);
            this._keyboard.notify_keyval(now(), KEYS[name],
                down ? Clutter.KeyState.PRESSED : Clutter.KeyState.RELEASED);
        },
        overview() {
            Main.overview.toggle();
        },
        listen(who) {
            return this._listen(who);
        },

        // -- the screens
        screens() {
            return {
                size: [global.stage.width, global.stage.height],
                all: Main.layoutManager.monitors.map((monitor, i) => {
                    const free = Main.layoutManager.getWorkAreaForMonitor(i);
                    const box = ({x, y, width, height}) => [x, y, x + width, y + height];
                    return {
                        box: box(monitor), work: box(free),
                        primary: i === Main.layoutManager.primaryIndex,
                    };
                }),
            };
        },

        // -- the windows
        windows() {
            const here = global.workspace_manager.get_active_workspace();
            return this._all().filter(window => window.located_on_workspace(here) &&
                window.showing_on_its_workspace() && !window.is_skip_taskbar())
                .reverse().map(window => this._about(window));
        },
        window(_who, id) {
            const found = this._all().find(window => window.get_id() === id);
            return found ? this._about(found) : null;
        },
        close(_who, id) {
            this._find(id).delete(global.get_current_time());
        },
        minimise(_who, id) {
            this._find(id).minimize();
        },
        large(_who, id, yes) {
            const window = this._find(id);
            const change = (yes ? window.maximize : window.unmaximize).bind(window);
            if (window.is_maximized)
                change();
            else
                change(Meta.MaximizeFlags.BOTH);
        },
        whole(_who, id, yes) {
            const window = this._find(id);
            if (yes)
                window.make_fullscreen();
            else
                window.unmake_fullscreen();
        },
        move(_who, id, left, top, right, bottom) {
            const window = this._find(id);
            if (window.allows_resize())
                window.move_resize_frame(true, left, top, right - left, bottom - top);
            else
                window.move_frame(true, left, top);
        },
        front(_who, id) {
            Main.activateWindow(this._find(id));
        },
    };
}
