// The controls of a tab. Python describes them, so the page has no list of its own.
import { explain } from "./help.js";

export function element(tag, properties = {}, ...children) {
  const created = Object.assign(document.createElement(tag), properties);
  created.append(...children);
  return created;
}

export function textBox(label, change) {
  const box = element("input", { type: "text", ariaLabel: label });
  box.oninput = () => { box.isEdited = true; };
  box.onchange = () => { box.isEdited = false; change(box.value); };
  return box;
}

// A result must not replace what the user is typing.
export function setText(box, text) {
  if (!(box.isEdited && box === document.activeElement)) box.value = text;
}

// While a slider is held, all of its values belong to one step for undo. Each time has a number.
let drags = 0, drag = null;
for (const name of ["pointerup", "pointercancel"]) addEventListener(name, () => { drag = null; }, true);
export const isDragging = () => drag !== null;

export class Controls {
  constructor(tab, groups, { change, load, editParts, openWindow, range }) {
    Object.assign(this, { tab, change, load, editParts, openWindow, range, rows: new Map(), updates: [], marked: new Map() });
    this.element = element("div", { id: `panel-${tab}`, role: "tabpanel", hidden: true });
    for (const { title, rows } of groups) {
      const parts = rows.map((row) => this.build(row));
      this.element.append(title ? element("fieldset", {}, element("legend", { textContent: title }), ...parts) : element("div", {}, ...parts));
    }
  }

  build(row) {
    const built = this[row.kind](row, `${this.tab}-${row.name}`);
    this.rows.set(row.name, built);
    return built;
  }

  update(data, isWaiting) {
    for (const [name, row] of this.rows) row.hidden = data.hidden.includes(name);
    for (const update of this.updates) update(data, isWaiting);
  }

  action([name, textContent, tip]) {
    const button = element("button", { textContent });
    // Marks a result that is outdated, or shows the normal name again.
    const mark = ([label, reason] = [textContent, tip]) => {
      button.textContent = label;
      button.classList.toggle("outdated", label !== textContent);
      explain(reason, button);
    };
    button.onclick = () => { mark(); this.change(name); };
    this.marked.set(name, mark);
    mark();
    this.updates.push(({ disabled = [] }) => { button.disabled = disabled.includes(name); });
    return button;
  }

  // marks has a label and a reason for some of the buttons.
  showMarks(marks) {
    for (const [name, mark] of this.marked) mark(marks[name]);
  }

  // The name in front of a control has the same explanation.
  row(id, { label, tip }, ...controls) {
    const name = element("label", { htmlFor: id, textContent: label });
    explain(tip, [name, controls[0]]);
    return element("div", { className: "row" }, name, ...controls);
  }

  buttons({ actions }) {
    return element("div", { className: "buttons" }, ...actions.map((action) => this.action(action)));
  }

  slider(described, id) {
    const { name, label, low, high, step, digits, auto, auto_tip } = described;
    const slider = element("input", { id, type: "range", min: low, max: high, step });
    const box = textBox(`${label} value`, (text) => {
      const value = Number(text);
      // Without a change, Python sends the present value again.
      this.change(name, text.trim() && Number.isFinite(value) ? value : null);
    });
    box.inputMode = "decimal";
    slider.oninput = () => { box.value = Number(slider.value).toFixed(digits); this.change(name, Number(slider.value), name, drag); };
    slider.onpointerdown = () => { drag = ++drags; };
    explain(this.range, box, low, high);
    this.updates.push(({ settings, ranges }, isWaiting) => {
      if (ranges[name]) {
        [slider.min, slider.max] = ranges[name];
        explain(this.range, box, ...ranges[name]);
      }
      if (isWaiting(name)) return;
      slider.value = settings[name];
      setText(box, settings[name].toFixed(digits));
    });
    return this.row(id, described, slider, box, ...(auto ? [this.action([auto, "Auto", auto_tip])] : []));
  }

  number(described, id) {
    const { name, label, low, high, digits } = described;
    const box = textBox(label, (text) => {
      const value = Number(text);
      this.change(name, text.trim() && Number.isFinite(value) ? value : null);
    });
    Object.assign(box, { id, inputMode: "decimal" });
    this.updates.push(({ settings }, isWaiting) => { if (!isWaiting(name)) setText(box, settings[name].toFixed(digits)); });
    explain(this.range, box, low, high);
    return this.row(id, described, box);
  }

  // A table of boxes, with a name in front of each row.
  grid({ name, label, rows, columns, tip }) {
    const heading = element("tr", {}, ...[label, ...columns.map(([text]) => text)].map((textContent) => element("th", { textContent })));
    explain(tip, heading);
    const boxes = rows.map((row) => columns.map(([text, low, high], column) => {
      const box = textBox(`${text}, ${row}`, (typed) => {
        const value = Number(typed);
        this.change(name, typed.trim() && Number.isFinite(value) ? [row, column, value] : null, `${name} ${row} ${column}`);
      });
      box.inputMode = "decimal";
      explain(this.range, box, low, high);
      return box;
    }));
    this.updates.push(({ settings }, isWaiting) => boxes.forEach((line, row) => line.forEach((box, column) => {
      if (!isWaiting(`${name} ${rows[row]} ${column}`)) setText(box, settings[name][row][column].toFixed(columns[column][3]));
    })));
    const lines = boxes.map((line, row) => element("tr", {}, element("td", { textContent: rows[row] }), ...line.map((box) => element("td", {}, box))));
    return element("table", {}, element("thead", {}, heading), element("tbody", {}, ...lines));
  }

  choice(described, id) {
    const { name, options } = described;
    const select = element("select", { id }, ...options.map((text) => new Option(text, text)));
    select.onchange = () => this.change(name, select.value);
    this.updates.push(({ settings, unavailable }, isWaiting) => {
      for (const option of select.options) {
        const reason = unavailable[name]?.[option.value];
        option.disabled = Boolean(reason);
        option.text = reason ? `${option.value} (${reason})` : option.value;
      }
      if (isWaiting(name)) return;
      const value = settings[name];
      // A settings file can have a choice that is not in the list, such as PRBS15. It is there as long as it is used.
      for (const option of [...select.options]) if (option.isExtra && option.value !== value) option.remove();
      if (value && ![...select.options].some((option) => option.value === value)) {
        select.add(Object.assign(new Option(value, value), { isExtra: true }));
      }
      select.value = value;
    });
    return this.row(id, described, select);
  }

  check(described, id) {
    const { name } = described;
    const box = element("input", { id, type: "checkbox" });
    box.onchange = () => this.change(name, box.checked);
    this.updates.push(({ settings }, isWaiting) => { if (!isWaiting(name)) box.checked = settings[name]; });
    return this.row(id, described, box);
  }

  file({ name, label, accept, tip }, id) {
    const input = element("input", { id, type: "file", accept, hidden: true });
    input.onchange = () => { this.load(name, input.files[0]); input.value = ""; };
    const button = element("button", { textContent: label, onclick: () => input.click() });
    explain(tip, button);
    return element("div", { className: "buttons" }, button, input);
  }

  parts({ label, tip }) {
    const button = element("button", { textContent: label, onclick: this.editParts });
    explain(tip, button);
    return element("div", { className: "buttons" }, button);
  }

  window({ label, tip }) {
    const button = element("button", { textContent: label, onclick: () => this.openWindow(label) });
    explain(tip, button);
    return element("div", { className: "buttons" }, button);
  }

  note({ name }) {
    const text = element("p", { className: "note" });
    this.updates.push(({ notes }) => { text.textContent = notes[name]; });
    return text;
  }
}
