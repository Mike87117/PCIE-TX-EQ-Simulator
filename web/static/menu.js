// A button that opens a list of other buttons.
import { element } from "./controls.js";
import { explain } from "./help.js";

// Each entry has a name, a tip in both languages, run(button) and, for one that can be checked, isCheck. Returns the buttons.
export function buildMenu(opener, list, entries) {
  const show = (isShown) => { list.hidden = !isShown; opener.ariaExpanded = String(isShown); };
  const buttons = entries.map(({ name, tip, isCheck, run }) => {
    const button = element("button", { type: "button", textContent: name });
    button.setAttribute("role", isCheck ? "menuitemcheckbox" : "menuitem");
    button.onclick = () => { show(false); run(button); };
    explain(tip, button);
    return button;
  });
  list.replaceChildren(...buttons);
  opener.onclick = () => {
    show(list.hidden);
    if (!list.hidden) buttons[0].focus({ focusVisible: false });
  };
  document.addEventListener("pointerdown", (event) => {
    if (!list.hidden && !list.contains(event.target) && event.target !== opener) show(false);
  });
  list.onkeydown = (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step) buttons.at((buttons.indexOf(document.activeElement) + step) % buttons.length).focus();
    else if (event.key === "Escape") { show(false); opener.focus(); }
    else return;
    event.preventDefault();
  };
  return buttons;
}
