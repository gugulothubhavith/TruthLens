import { el, icon } from "./dom.js";
let menuId = 0;
/** Use the top layer so options also work inside a scrolling dialog. */
export function menu({ name, choices, selected, compact, caption, wrap }) {
    const root = el("div", "menu-anchor");
    const trigger = el("button", "menu-trigger");
    const list = el("div", "menu-list");
    const selecting = selected !== undefined;
    const label = el("span");
    trigger.type = "button";
    trigger.setAttribute("aria-label", name);
    trigger.setAttribute("aria-haspopup", "menu");
    trigger.setAttribute("aria-expanded", "false");
    list.id = "menu-options-" + ++menuId;
    list.setAttribute("role", "menu");
    list.setAttribute("aria-label", name);
    list.popover = "auto";
    trigger.popoverTargetElement = list;
    trigger.setAttribute("aria-controls", list.id);
    if (compact)
        root.classList.add("compact");
    if (wrap)
        root.classList.add("wrap-label");
    if (!selecting) {
        if (caption)
            trigger.append(el("span", "", caption), icon("down"));
        else
            trigger.append(icon("more"));
        trigger.title = name;
    }
    function select(index) {
        const item = choices[index];
        selected = index;
        label.textContent = item.label;
        trigger.replaceChildren(...(item.glyph ? [icon(item.glyph)] : []), label, icon("down"));
        trigger.setAttribute("aria-description", item.label);
        items.forEach((option, i) => option.setAttribute("aria-checked", String(i === index)));
    }
    const items = choices.map((item, index) => {
        const option = el("button", "menu-item", item.glyph && icon(item.glyph), el("span", "", item.label, item.detail && el("small", "menu-item-detail", item.detail)), selecting && icon("check"));
        option.type = "button";
        option.tabIndex = -1;
        option.setAttribute("role", selecting ? "menuitemradio" : "menuitem");
        option.addEventListener("click", () => {
            if (selecting)
                select(index);
            list.hidePopover();
            trigger.focus({ preventScroll: true });
            item.run();
        });
        return option;
    });
    if (selected !== undefined)
        select(selected);
    list.append(...items);
    root.append(trigger, list);
    const gap = 8;
    function position() {
        const box = trigger.getBoundingClientRect();
        const inset = 12;
        const width = Math.min(innerWidth - inset * 2, Math.max(202, box.width));
        const below = Math.max(0, innerHeight - box.bottom - gap - inset);
        const above = Math.max(0, box.top - gap - inset);
        list.style.width = width + "px";
        list.style.maxHeight = "320px";
        const up = below < Math.min(320, list.scrollHeight) && above > below;
        list.style.maxHeight = Math.min(320, up ? above : below) + "px";
        const start = wrap ? box.left : box.right - width;
        list.style.left = Math.max(inset, Math.min(innerWidth - width - inset, start)) + "px";
        const top = up ? box.top - gap - list.offsetHeight : box.bottom + gap;
        list.style.top = Math.max(inset, Math.min(innerHeight - inset - list.offsetHeight, top)) + "px";
        list.style.transformOrigin = up ? "bottom right" : "top right";
    }
    let start = 0;
    let query = "";
    let typed = 0;
    let listeners;
    function closeMenu() {
        list.hidePopover();
        trigger.focus({ preventScroll: true });
    }
    trigger.addEventListener("click", () => { start = selected ?? 0; });
    trigger.addEventListener("keydown", event => {
        if (!["ArrowDown", "ArrowUp"].includes(event.key))
            return;
        event.preventDefault();
        event.stopPropagation();
        start = selected ?? (event.key === "ArrowUp" ? items.length - 1 : 0);
        list.showPopover();
    });
    list.addEventListener("beforetoggle", event => {
        const opening = event.newState === "open";
        trigger.setAttribute("aria-expanded", String(opening));
        listeners?.abort();
        if (!opening)
            return;
        // Keep the previous position hidden until the open popover can be measured.
        list.style.visibility = "hidden";
        query = "";
        listeners = new AbortController();
        const { signal } = listeners;
        // WebKit can leave focus elsewhere in a dialog until the menu's first frame.
        window.addEventListener("keydown", event => {
            if (event.key !== "Escape" || !list.matches(":popover-open"))
                return;
            event.preventDefault();
            event.stopPropagation();
            closeMenu();
        }, { capture: true, signal });
        window.addEventListener("resize", position, { signal });
        window.addEventListener("scroll", e => {
            if (e.target !== list)
                position();
        }, { signal, capture: true });
        requestAnimationFrame(() => {
            if (signal.aborted || !list.matches(":popover-open"))
                return;
            position();
            list.style.removeProperty("visibility");
            if (!list.contains(document.activeElement)) {
                items[start].focus({ preventScroll: true });
                const item = items[start];
                list.scrollTop = Math.max(0, item.offsetTop - (list.clientHeight - item.offsetHeight) / 2);
            }
        });
    });
    root.addEventListener("keydown", event => {
        if (!list.matches(":popover-open"))
            return;
        const current = items.indexOf(document.activeElement);
        const last = items.length - 1;
        const targets = {
            ArrowDown: current === last ? 0 : current + 1,
            ArrowUp: current <= 0 ? last : current - 1,
            Home: 0, End: last,
        };
        if (event.key === "Tab") {
            event.stopPropagation();
            closeMenu();
            return;
        }
        if (Object.hasOwn(targets, event.key)) {
            event.preventDefault();
            items[targets[event.key]].focus();
        }
        else if (event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) {
            const now = performance.now();
            query = (now - typed < 650 ? query : "") + event.key.toLocaleLowerCase();
            typed = now;
            const match = choices.findIndex(item => item.label.toLocaleLowerCase().startsWith(query));
            if (match >= 0)
                items[match].focus();
        }
    });
    return root;
}
