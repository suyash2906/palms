// PALMS finds and moves the windows of KDE by way of this. KWin, KDE's window manager, runs it as
// long as PALMS runs. PALMS itself is in palms/system/kde.py, which loads it.
//
// A script cannot be called. So it is this one that asks PALMS what there is to do, and says with
// the next question what came of it. Both are JSON. Places are those of KWin.

const PALMS = "@PALMS@";                                  // the connection that answers, and no other
const PATH = "/org/palms/Desktop", NAME = "org.palms.Desktop";

const box = ({x, y, width, height}) => [x, y, x + width, y + height];
const known = window => window.managed && !window.deleted && !window.skipTaskbar &&
    (window.normalWindow || window.dialog || window.utility);
const here = window => window.onAllDesktops || !window.desktops.length ||
    window.desktops.includes(workspace.currentDesktop);
const seen = window => !window.minimized && here(window);
const whole = window => workspace.clientArea(KWin.MaximizeArea, window);

let listener = "";

function find(id) {
    const found = workspace.windowList().find(window => String(window.internalId) === id);
    if (!found)
        throw new Error("gone");
    return found;
}

function large(window) {
    const now = box(window.frameGeometry), most = box(whole(window));
    return now.every((n, i) => Math.abs(n - most[i]) < 1.5);
}

function about(window) {
    return {
        id: String(window.internalId), process: window.pid, title: window.caption,
        box: box(window.frameGeometry), seen: seen(window),
        above: window.keepAbove, active: window.active,
        large: !window.fullScreen && large(window), whole: window.fullScreen,
        closes: window.closeable, grows: window.maximizable, hides: window.minimizable,
        waits: workspace.windowList().some(other => other.transientFor === window && other.modal),
    };
}

const does = {
    hello: () => workspace.windowList().length,           // (older ones do not know this)
    where: () => [workspace.cursorPos.x, workspace.cursorPos.y],
    screens: () => ({
        size: [workspace.virtualScreenSize.width, workspace.virtualScreenSize.height],
        all: workspace.screens.map(screen => ({
            name: screen.name, maker: screen.manufacturer, model: screen.model,
            box: box(screen.geometry),
            primary: screen === (workspace.screenOrder || workspace.screens)[0],    // (6.0 has none)
            work: box(workspace.clientArea(KWin.MaximizeArea, screen, workspace.currentDesktop)),
        })),
    }),
    // Tells this other connection when the keys are pressed that pause PALMS.
    listen: who => {
        if (!listener)
            registerShortcut("PALMS", "PALMS: pause, or go on", "Ctrl+Alt+P",
                () => callDBus(listener, PATH, NAME, "Pressed"));
        listener = who;
        return true;
    },

    // Front to back.
    windows: () => workspace.stackingOrder.filter(window => known(window) && seen(window))
        .reverse().map(about),
    window: id => about(find(id)),
    close: id => find(id).closeWindow(),
    minimise: id => { find(id).minimized = true; },
    large: (id, yes) => find(id).setMaximize(yes, yes),
    whole: (id, yes) => { find(id).fullScreen = yes; },
    move: (id, left, top, right, bottom) => {
        const window = find(id), now = window.frameGeometry;
        window.frameGeometry = {
            x: left, y: top,
            width: window.resizeable ? right - left : now.width,
            height: window.resizeable ? bottom - top : now.height,
        };
    },
    front: id => {
        const window = find(id);
        window.minimized = false;
        workspace.activeWindow = window;
    },
};

function ask(told) {
    callDBus(PALMS, PATH, NAME, "Next", JSON.stringify(told), text => {
        const [what, ...values] = JSON.parse(text);
        let answer;
        try {
            answer = {told: does[what](...values)};
        } catch (problem) {
            answer = {failed: String(problem)};
        }
        ask(answer);
    });
}

ask({told: "ready"});
