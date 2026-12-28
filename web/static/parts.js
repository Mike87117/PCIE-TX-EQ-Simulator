// The table of the parts of a cascaded channel. It takes the place of the waveform while it is open.
import { element, setText, textBox } from "./controls.js";
import { bothShown, explain } from "./help.js";

const byId = (id) => document.getElementById(id);
const panel = byId("parts");
const table = panel.querySelector("table");
let boxes = [], structure = "", help, send;

export function startParts(texts, change) {
  help = texts;
  send = change;
  byId("parts-setup").replaceWith(bothShown("p", help.setup));
  explain(help.example, byId("example"));
  explain(help.add, byId("add-part"));
  byId("example").onchange = (event) => { if (event.target.value) send({ action: "example", value: event.target.value }); };
  byId("add-part").onclick = () => send({ action: "add" });
  byId("close-parts").onclick = () => showParts(false);
}

export function showParts(isShown) {
  panel.hidden = !isShown;
  byId("wave").hidden = isShown;
  if (isShown) panel.scrollIntoView({ block: "nearest" });
}

export const arePartsShown = () => !panel.hidden;

// Cells keep their boxes as long as the table has the same shape, so that typing is not disturbed.
export function updateParts(data) {
  const shape = JSON.stringify([data.examples, data.headings, data.rows.map((row) => [row.file, ...row.cells.map((cell) => cell.field)])]);
  if (shape !== structure) build(data);
  structure = shape;
  byId("example").value = data.example;
  byId("add-part").disabled = !data.can_add;
  data.values.forEach((value, index) => setText(boxes[index], value.text));
  const cells = data.rows.flatMap((row) => row.cells.filter((cell) => cell.field));
  cells.forEach((cell, index) => setText(boxes[data.values.length + index], cell.text));
  data.rows.forEach((row, index) => { table.tBodies[0].rows[index].querySelector(".loss").textContent = row.loss; });
  byId("parts-summary").textContent = data.summary;
}

function build({ examples, values, headings, rows }) {
  byId("example").replaceChildren(new Option("Load Example", ""), ...examples.map((name) => new Option(name, name)));
  boxes = values.map(({ field, label }) => textBox(label, (value) => send({ action: "value", field, value })));
  byId("part-values").replaceChildren(...values.map(({ field, label }, index) => {
    const named = element("label", { textContent: `${label} ` }, boxes[index]);
    explain(help[field], named);
    return named;
  }));
  table.tHead.replaceChildren(element("tr", {}, ...headings.map((textContent, index) => {
    const heading = element("th", { textContent });
    explain(help.columns[index], heading);
    return heading;
  }), element("th")));
  table.tBodies[0].replaceChildren(...rows.map((row, index) => {
    const cells = row.cells.map(({ field, text }, column) => {
      if (!field) return element("td", { textContent: text, title: row.file });
      const box = textBox(`${headings[column]}, part ${index + 1}`, (value) => send({ action: "cell", row: index, field, value }));
      boxes.push(box);
      return element("td", {}, box);
    });
    return element("tr", {}, ...cells, element("td", { className: "loss" }), element("td", { className: "tools" }, ...tools(row, index, rows.length)));
  }));
}

function tools(row, index, count) {
  const button = (textContent, name, action, disabled = false, onclick = () => send({ action, row: index })) => {
    const created = element("button", { textContent, ariaLabel: `${name}, part ${index + 1}`, disabled, onclick });
    explain(help[action], created);
    return created;
  };
  const input = element("input", { type: "file", accept: ".s2p,.s4p,.ts", hidden: true });
  input.onchange = () => { send({ action: "file", row: index }, input.files[0]); input.value = ""; };
  return [
    button("↑", "Move Up", "up", index === 0),
    row.file
      ? button("Remove File", "Remove File", "line")
      : button("S-params...", "Load S-params", "file", false, () => input.click()),
    input,
    button("✕", "Delete", "delete", count === 1),
  ];
}
