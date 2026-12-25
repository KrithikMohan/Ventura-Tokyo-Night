// Host supplies existing, narrowly scoped actions and authoritative window state.
export function mount(group, actions, initial) {
    let state = initial;
    group.classList.add("ventura-tokyo-night");
    const buttons = ["close","minimize","maximize"].map((role) => {
        const button = document.createElement("button");
        button.type = "button";
        button.addEventListener("click", () => actions[button.dataset.action]());
        group.append(button);
        return button;
    });
    function refresh(next) {
        state = next;
        buttons.forEach((button,i) => {
            const role = ["close","minimize",state.maximized?"restore":"maximize"][i];
            button.title = button.dataset.action = role;
            button.setAttribute("aria-label",role);
            button.disabled = !actions[role];
            const stem = "./assets/"+role+(state.active?"":"-inactive");
            for (const suffix of ["normal","hover","pressed"]) {
                const url = new URL(stem+(suffix==="normal"?"":"-"+suffix)+".svg",import.meta.url);
                button.style.setProperty("--"+suffix,'url("'+url.href+'")');
            }
        });
    }
    refresh(initial);
    return refresh;
}
