import { Controls, element, isDragging } from "./controls.js";
import { readFile, saveFile } from "./files.js";
import { buildGuide, explain, say, startLanguage } from "./help.js";
import { buildMenu } from "./menu.js";
import { arePartsShown, showParts, startParts, updateParts } from "./parts.js";
import { Plot, picture } from "./plot.js";
import { Report } from "./report.js";
import { Windows } from "./windows.js";

const PLOT_BITS = 64;
const MAX_FILE_BYTES = 20e6, MAX_SETTINGS_BYTES = 60e6;
const HINTS_MS = 400;
const COLORS = { tx: "#c8c8c8", channel: "#4696ff", ctle: "#00e000", move: "#ffb000", after: "#64c8ff", threshold: "#ffff00" };
const MESSAGE_MS = 5000;
const byId = (id) => document.getElementById(id);

// ---------- Plots ----------

function drawWave(plot, { arrays, wave_title, wave_end, x_label, voltage_label: yLabel, spb }) {
  // A phone has no room for the title next to the names of the lines.
  plot.axes({ title: plot.isNarrow ? "" : wave_title, x: [0, PLOT_BITS], y: [-wave_end, wave_end], xLabel: x_label, yLabel });
  const entries = [["TX", COLORS.tx], ["After channel", COLORS.channel, [6, 4]]];
  if (arrays.ctle) entries.push(["After CTLE", COLORS.ctle]);
  plot.legend(entries);
  plot.inside(() => {
    plot.line(arrays.tx, { step: 1 / spb, color: COLORS.tx });
    plot.line(arrays.channel, { step: 1 / spb, color: COLORS.channel, dash: [6, 4], width: 1.5 });
    if (arrays.ctle) plot.line(arrays.ctle, { step: 1 / spb, color: COLORS.ctle, width: 1.5 });
  });
}

const alertText = (problem) => (problem ? `(${problem})` : "");

function drawEye(plot, { arrays, eye_title, eye_end, eye_problem, eye_image, has_sampling_line, voltage_label: yLabel, spb }) {
  plot.axes({
    title: eye_title, alert: alertText(eye_problem),
    x: [0, 2], y: [-eye_end, eye_end], xLabel: "UI", yLabel,
  });
  plot.inside(() => {
    if (eye_image) plot.image(eye_image, arrays.density);
    else plot.line(arrays.eye, { step: 1 / spb, length: 2 * spb, color: "rgba(50, 150, 255, 0.4)" });
    // These traces are shifted, so that the sampling time is always in the middle.
    if (has_sampling_line) plot.segment(1, -eye_end, 1, eye_end, { color: COLORS.threshold, dash: [4, 4] });
  });
}

function drawDfe(plot, { arrays, dfe, eye_title, eye_problem, x_label, voltage_label: yLabel, spb }) {
  const { first, end, axis_end: top } = dfe;
  const columns = [end + 2, end + 5];
  const ticks = [[columns[0], plot.isNarrow ? "Before" : "All before"], [columns[1], plot.isNarrow ? "After" : "All after"]];
  for (let bit = first; bit < end; bit += plot.isNarrow ? 5 : 2) ticks.push([bit, String(bit)]);
  plot.axes({
    title: eye_title, alert: alertText(eye_problem),
    x: [first - 0.5, end + 6.6], y: [-top, top], xLabel: plot.isNarrow ? "" : x_label, yLabel, xTicks: ticks,
  });
  plot.text(dfe.note, plot.width - 12, plot.height - 10, { align: "right", color: "#e6e6e6" });
  plot.inside(() => {
    for (const level of dfe.thresholds) plot.segment(first - 0.5, level, end + 6.6, level, { color: COLORS.threshold, width: 2, dash: [6, 4] });
    plot.segment(end, -top, end, top, { color: "#787878" });
    plot.line(arrays.dfe_wave, { start: first, step: 1 / spb, color: COLORS.ctle });
    arrays.dfe_time.forEach((time, i) => {
      plot.dot(time, arrays.before[i], 5, { fill: "#000", stroke: "#fff" });
      plot.segment(time, arrays.before[i], time, arrays.after[i], { color: COLORS.move, width: 3 });
      plot.dot(time, arrays.after[i], 4, { fill: COLORS.after });
      if (dfe.wrong[i]) plot.cross(time, arrays.after[i]);
      plot.text(String(dfe.decided[i]), plot.x(time), plot.y(-0.93 * top), { align: "center", color: dfe.wrong[i] ? "#ff5050" : "#fff" });
    });
    // Spread evenly, and in the same way every time, so that the points only move up and down.
    const spread = (i) => 2.2 * ((((i + first) * 0.618034) % 1) - 0.5);
    arrays.all_before.forEach((value, i) => plot.dot(columns[0] + spread(i), value, 2, { fill: "#fff" }));
    arrays.all_after.forEach((value, i) => plot.dot(columns[1] + spread(i), value, 2, { fill: COLORS.after }));
    for (const i of dfe.all_wrong) plot.cross(columns[1] + spread(i), arrays.all_after[i]);
  });
  const moved = plot.isNarrow ? [] : [["Moved by DFE", COLORS.move]];
  plot.legend([["After CTLE", COLORS.ctle], ["Before DFE", "#fff"], ...moved, ["After DFE", COLORS.after]], true);
}

startLanguage();
const wavePlot = new Plot(byId("wave"), drawWave);
const drawLowerPlot = (plot, data) => (data.dfe ? drawDfe : drawEye)(plot, data);
const eyePlot = new Plot(byId("eye"), drawLowerPlot);

// ---------- Worker ----------

const worker = new Worker("worker.js", { type: "module" });
const tabs = new Map(); // Name of a tab: its controls, button, waiting changes, last result and whether it needs a new one.
const requests = []; // Messages for Python that come after all changes.
let current, windows, report;
let isBusy = false, isChanged = false;
let hintsTimer;
let messageTime = 0;

// While Python calculates, only the last value of each control is kept. A fast slider cannot pile up work.
// drag is a number while a slider is held.
function change(name, value = true, key = name, drag = null) {
  if (/^auto|tap_count/.test(name)) document.body.classList.add("calculating");
  const { waiting } = tabs.get(current);
  waiting.delete(key);
  waiting.set(key, drag ? [name, value, drag] : [name, value]);
  send();
}

// Without a change, the tab only needs a new result, because a window has changed something.
function changePage(name, value) {
  if (name) { change(name, value); return; }
  tabs.get(current).isOutdated = true;
  send();
}

function ask(message) {
  requests.push(message);
  send();
}

function send() {
  if (isBusy) return;
  // Changes of the other tab can still wait after the user has left it.
  const name = [...tabs.keys()].find((key) => tabs.get(key).waiting.size) ?? current;
  const tab = tabs.get(name);
  if (!(tab.waiting.size || tab.isOutdated)) {
    const message = requests.shift() ?? windows.next();
    if (message) { isBusy = true; worker.postMessage(message); }
    return;
  }
  isBusy = true;
  // null only asks for the present value.
  worker.postMessage({ type: "update", tab: name, changes: [...tab.waiting.values()].filter(([, value]) => value !== null) });
  tab.waiting.clear();
  tab.isOutdated = false;
}

async function load(name, file, others = {}) {
  if (!file) return;
  const tab = current;
  try {
    const content = await readFile(file, MAX_FILE_BYTES);
    if (tab === current) change(name, { ...others, ...content }, Symbol(name));
  } catch (error) {
    showMessage(`${file.name}: ${error.message}`);
  }
}

// ---------- Files and undo ----------

async function openSettings(file) {
  if (!file) return;
  showMessage("");
  try {
    ask({ type: "open", file: await readFile(file, MAX_SETTINGS_BYTES) });
  } catch (error) {
    showMessage(`${file.name}: ${error.message}`);
  }
}

// A held slider would set its value again.
function step(isRedo) {
  if (!isDragging()) ask({ type: "step", tab: current, isRedo });
}

function onUndoKey(event) {
  const key = event.key.toLowerCase();
  if (!(event.ctrlKey || event.metaKey) || event.altKey || !["z", "y"].includes(key)) return;
  // While typing, undo works on the text.
  if (event.target.isEdited || document.querySelector("dialog[open]")) return;
  event.preventDefault();
  step(key === "y" || event.shiftKey);
}

function buildToolbar(tips) {
  const input = byId("settings-file");
  input.onchange = () => { openSettings(input.files[0]); input.value = ""; };
  const run = {
    "Open Settings": () => input.click(),
    "Save Settings": () => ask({ type: "save", tab: current }),
    "Export Report": () => { showMessage(""); report.begin(current); },
  };
  buildMenu(byId("open-file"), byId("file-list"), Object.entries(run).map(([name, start]) => ({
    name: `${name}...`, tip: tips[name], run: start,
  })));
  for (const [id, name] of [["undo", "Undo"], ["redo", "Redo"]]) {
    explain(tips[name], byId(id));
    byId(id).onclick = () => step(id === "redo");
  }
  document.addEventListener("keydown", onUndoKey);
  addEventListener("beforeunload", (event) => { if (isChanged) event.preventDefault(); });
}

const answers = {
  update: (data) => {
    tabs.get(data.tab).data = data;
    // The user may have gone to the other tab in the meantime.
    if (data.tab === current) showResult(data);
  },
  step: ({ tab }) => showChanged(tab),
  hints: ({ tab, marks }) => tabs.get(tab).controls.showMarks(marks),
  save: ({ text }) => {
    saveFile("pcie_eq_settings.json", text, "application/json");
    isChanged = false;
  },
  open: ({ tab, message }) => { if (tab) showChanged(tab); else showMessage(message); },
  report: (data) => report.calculate(data),
  reportPlots: (data) => report.drawPlots(data),
  reportText: (data) => report.save(data),
};

// Shows a tab after Python has changed its settings.
function showChanged(tab) {
  if (tab !== current) showTab(tab);
  else changePage();
}

worker.onmessage = ({ data }) => {
  if (data.type === "progress") { say(byId("progress"), data.text); return; }
  if (data.type === "failed") { showFailure(data.text); return; }
  if (data.type === "ready") {
    build(data);
    say(byId("load-time"), "loaded", (data.ms / 1000).toFixed(1));
    return;
  }
  isBusy = false;
  document.body.classList.remove("calculating");
  if (data.type === "error") {
    if (data.request.startsWith("report")) report.fail(data.text);
    else showMessage(data.text);
  } else if (answers[data.type]) answers[data.type](data);
  else windows.receive(data);
  send();
};
worker.onerror = (event) => showFailure(event.message);

function showFailure(text) {
  if (text) say(byId("progress"), "failed", text);
  else say(byId("progress"), "noPython");
  byId("loading").classList.add("failed");
}

// ---------- Page ----------

function build({ tabs: described, windows: others, guide, parts, header, range }) {
  const actions = { change, load, editParts: () => showParts(true), openWindow: (name) => windows.open(name), range };
  for (const [name, { name: title, groups, result_tips: tips }] of Object.entries(described)) {
    const controls = new Controls(name, groups, actions);
    const button = element("button", { id: `tab-${name}`, role: "tab", textContent: title, onclick: () => showTab(name) });
    button.setAttribute("aria-controls", controls.element.id);
    controls.element.setAttribute("aria-labelledby", button.id);
    byId("tabs").append(button);
    byId("controls").append(controls.element);
    tabs.set(name, { controls, button, tips, waiting: new Map(), isOutdated: true });
  }
  // Every change of a part counts, not only the last one.
  startParts(parts, (value, file) => (value.action === "file" ? load("parts", file, value) : change("parts", value, Symbol("parts"))));
  buildGuide(guide);
  buildToolbar(header);
  windows = new Windows(others, { send, ask, changePage, showTab, showMessage, range });
  report = new Report({ ask, analysis: windows.analysis, draw: drawPictures, showMessage });
  showTab(tabs.keys().next().value);
  byId("loading").hidden = true;
  byId("page").inert = false;
}

function showTab(shown) {
  current = shown;
  for (const [name, { controls, button }] of tabs) {
    controls.element.hidden = name !== shown;
    button.ariaSelected = String(name === shown);
  }
  byId("results").replaceChildren();
  showMessage("");
  tabs.get(shown).isOutdated = true;
  windows.useTab(shown);
  send();
}

// For a report. Later results do not change them.
function drawPictures(tab) {
  const { data } = tabs.get(tab);
  return Promise.all([picture(drawWave, data, 380), picture(drawLowerPlot, data, 520)]);
}

// The next change can follow at once, so a message stays for a while.
function showMessage(text) {
  byId("message").textContent = text;
  messageTime = performance.now();
}

function showResult(data) {
  const { controls, waiting } = tabs.get(current);
  controls.update(data, (name) => waiting.has(name));
  if (data.message || performance.now() - messageTime > MESSAGE_MS) showMessage(data.message);
  if (data.parts) updateParts(data.parts);
  else if (arePartsShown()) showParts(false);

  const begin = performance.now();
  wavePlot.show(data);
  eyePlot.show(data);
  say(byId("time"), "times", data.ms.toFixed(0), (performance.now() - begin).toFixed(0));
  showValues(data.results);
  windows.showDensity(data.is_density);
  windows.follow();
  showHistory(data.history);
  // Finding the best values takes too long for every step of a slider.
  clearTimeout(hintsTimer);
  hintsTimer = setTimeout(() => ask({ type: "hints", tab: current }), HINTS_MS);
}

function showHistory({ can_undo: canUndo, can_redo: canRedo, is_changed: isNow }) {
  byId("undo").disabled = !canUndo;
  byId("redo").disabled = !canRedo;
  isChanged = isNow;
}

// The elements stay as long as the names are the same, so that an open explanation does not disappear.
function showValues(results) {
  const list = byId("results");
  if (results.map(([name]) => name).join() !== [...list.querySelectorAll("dt")].map((name) => name.textContent).join()) {
    list.replaceChildren(...results.map(([name]) => {
      const item = element("div", {}, element("dt", { textContent: name }), element("dd"));
      explain(tabs.get(current).tips[name], item);
      return item;
    }));
  }
  results.forEach(([, value, isAlert], index) => {
    list.children[index].className = isAlert ? "alert" : "";
    list.children[index].lastChild.textContent = value;
  });
}
