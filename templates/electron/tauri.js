import { getCurrentWindow } from "@tauri-apps/api/window";
import { mount } from "./controls.js";

// Tauri 2. Requires the host's existing window permissions.
export async function attachTauri(group) {
    const win = getCurrentWindow();
    const actions = {
        close: () => win.close(),
        minimize: () => win.minimize(),
        maximize: () => win.maximize(),
        restore: () => win.unmaximize()
    };
    const dispose = [];
    let generation = 0;
    let refresh;
    async function sync() {
        const id = ++generation;
        const [active, maximized] = await Promise.all([win.isFocused(), win.isMaximized()]);
        if (id !== generation) return;
        if (refresh) refresh({active, maximized});
        else refresh = mount(group, actions, {active, maximized});
    }
    function detach() {
        generation++;
        dispose.splice(0).forEach(stop => stop());
        group.replaceChildren();
        group.classList.remove("ventura-tokyo-night");
    }
    try {
        dispose.push(await win.onFocusChanged(sync));
        dispose.push(await win.onResized(sync));
        await sync();
        return detach;
    } catch (error) {
        detach();
        throw error;
    }
}
