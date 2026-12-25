import { mount } from "./controls.js";

// The application supplies its initial maximize state before showing the frame.
export function attachNW(group, maximized) {
    const win = nw.Window.get();
    const state = {active: document.hasFocus(), maximized};
    const refresh = mount(group, {
        close: () => win.close(),
        minimize: () => win.minimize(),
        maximize: () => win.maximize(),
        restore: () => win.restore()
    }, state);
    const update = change => () => refresh(Object.assign(state, change));
    const listeners = {
        focus: update({active:true}), blur: update({active:false}),
        maximize: update({maximized:true}), restore: update({maximized:false})
    };
    for (const [event, callback] of Object.entries(listeners)) win.on(event, callback);
    return () => {
        for (const [event, callback] of Object.entries(listeners)) win.removeListener(event, callback);
        group.replaceChildren();
        group.classList.remove("ventura-tokyo-night");
    };
}
