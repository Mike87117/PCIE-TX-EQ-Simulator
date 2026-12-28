// The windows of the View list. One is open at a time, and takes the place of the plots.
import { Controls, element } from "./controls.js";
import { explain, forget, say, sayBoth } from "./help.js";
import { buildMenu } from "./menu.js";
import { Plot, drawItems } from "./plot.js";

const FOLLOW_MS = 200;
const RESTART_MS = 3000; // About the time that a new Python needs.
const REACH = { mouse: 12, touch: 24 };
const byId = (id) => document.getElementById(id);

// ---------- Calculations in the second Python ----------

// Runs one job at a time. ask(number) requests a job from the first Python, and finish() gets its result.
class Analysis {
  constructor({ ask, finish, report }) {
    Object.assign(this, { ask, finish, report, ofWindow: null, ofReport: null, running: null, isReady: false });
  }

  // The number of the job that is needed most.
  get wanted() {
    return this.ofReport?.number ?? this.ofWindow;
  }

  start() {
    if (this.worker) return;
    this.isReady = false;
    this.worker = new Worker("analysis.js", { type: "module" });
    this.worker.onmessage = ({ data }) => this.receive(data);
    this.worker.onerror = (event) => {
      const { number } = this.running ?? {};
      this.stop();
      if (number) this.end({ number, error: event.message || "The second Python did not start." });
    };
  }

  end(result) {
    const report = this.ofReport?.number === result.number ? this.ofReport : null;
    if (report) this.ofReport = null;
    if (this.ofWindow === result.number) this.ofWindow = null;
    this.finish(result);
    report?.done();
  }

  stop() {
    this.worker?.terminate();
    this.worker = this.running = null;
  }

  // Say which job is needed now, or null for none.
  want(number) {
    this.ofWindow = number;
    this.check();
  }

  // A report has a number, progress(part) and done(), or is null for none. It comes before the job of a window.
  wantReport(report) {
    this.ofReport = report;
    this.check();
  }

  // A job that nobody needs any more only runs to its end if that is faster than a restart.
  check() {
    if (this.running && this.running.number !== this.wanted && this.remaining() > RESTART_MS) this.stop();
    if (this.wanted === null) return;
    this.start();
    if (!this.running) {
      this.running = { number: this.wanted, done: 0, total: 1 };
      this.ask(this.wanted);
    }
  }

  remaining() {
    const { begin, done, total } = this.running;
    const elapsed = begin === undefined ? 0 : performance.now() - begin;
    return done ? (elapsed * (total - done)) / done : elapsed;
  }

  take({ number, job }) {
    // The worker may have been stopped while the job was on its way.
    if (this.running?.number === number) this.worker.postMessage({ number, job }, [job.buffer]);
  }

  receive({ type, number, done, total, ...result }) {
    if (this.running?.number !== number) return;
    if (type === "done") {
      this.running = null;
      this.end({ number, ...result });
      this.check();
      return;
    }
    this.isReady = true;
    this.running.begin ??= performance.now();
    Object.assign(this.running, { done, total });
    this.check();
    this.report();
    if (this.running && this.running.number === this.ofReport?.number) this.ofReport.progress(this.running.done / this.running.total);
  }

  // Of the job of the window.
  get part() {
    return this.running && this.running.number === this.ofWindow ? this.running.done / this.running.total : 0;
  }
}

// ---------- The window ----------

export class Windows {
  // send() asks for the next message to Python, and ask(message) sends one before that. changePage(changes) changes settings,
  // and showTab(name) another tab.
  constructor(described, { send, ask, changePage, showTab, showMessage, range }) {
    Object.assign(this, { send, ask, changePage, showTab, showMessage, described: new Map(described.map((entry) => [entry.name, entry])) });
    this.name = null; // Of the open window.
    this.tab = null;
    this.waiting = new Map();
    this.plots = [];
    this.controls = new Map();
    this.analysis = new Analysis({
      ask: (number) => ask({ type: "job", number }),
      finish: (result) => ask({ type: "finish", ...result }),
      report: () => this.showProgress(),
    });
    for (const { name, tabs } of described) {
      for (const [tab, { groups }] of Object.entries(tabs)) {
        const actions = { change: (option, value = true, key = option) => this.change(option, value, key), range };
        const controls = new Controls(`${name}-${tab}`.replace(/\W+/g, "-"), groups, actions);
        controls.element.removeAttribute("role");
        this.controls.set(`${name} ${tab}`, controls);
        byId("window-controls").append(controls.element);
      }
    }
    this.buildList(described);
    byId("close-window").onclick = () => this.close();
  }

  // ---------- The list ----------

  // A window without an explanation has a button of its own somewhere else.
  buildList(described) {
    const entries = described.filter(({ tip }) => tip).map(({ name, tip, is_check: isCheck }) => ({
      name, tip, isCheck, run: isCheck ? (button) => this.toggleDensity(button) : () => this.open(name),
    }));
    const buttons = buildMenu(byId("open-view"), byId("view-list"), entries);
    this.densityButton = buttons[entries.findIndex(({ isCheck }) => isCheck)];
  }

  toggleDensity(button) {
    this.close(); // It would hide the eye diagram.
    this.changePage("density", button.ariaChecked !== "true");
  }

  showDensity(isShown) {
    this.densityButton.ariaChecked = String(isShown);
  }

  // ---------- Opening and following ----------

  open(name) {
    this.name = name;
    const { tabs } = this.described.get(name);
    if (!tabs[this.tab]) { this.showTab(Object.keys(tabs)[0]); return; }
    this.prepare();
    byId("window").scrollIntoView({ block: "nearest" });
  }

  prepare() {
    const { title, setup } = this.described.get(this.name).tabs[this.tab];
    for (const [key, { element: shown }] of this.controls) shown.hidden = key !== `${this.name} ${this.tab}`;
    byId("window-title").textContent = title;
    sayBoth(byId("window-setup"), setup);
    this.waiting.clear();
    this.clear();
    this.analysis.want(null);
    Object.assign(this, { isOpened: true, isNeeded: true });
    document.body.classList.add("window-open");
    byId("window").hidden = false;
    this.send();
  }

  close() {
    this.name = null;
    clearTimeout(this.timer);
    this.isNeeded = false;
    this.analysis.want(null);
    this.clear();
    byId("window").hidden = true;
    document.body.classList.remove("window-open");
  }

  // Call this after the tab has changed.
  useTab(tab) {
    this.tab = tab;
    if (!this.name) return;
    if (this.described.get(this.name).tabs[tab]) this.prepare();
    else this.close();
  }

  // Call this after every result of the tab. While a slider moves, the window waits.
  follow() {
    if (!this.name || this.isOpened) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => { this.isNeeded = true; this.send(); }, FOLLOW_MS);
  }

  change(option, value, key) {
    this.waiting.delete(key);
    this.waiting.set(key, [option, value]);
    this.isNeeded = true;
    this.send();
  }

  // ---------- Messages ----------

  // Returns the next message for Python, or null.
  next() {
    if (!this.name || !this.isNeeded) return null;
    const changes = [...this.waiting.values()].filter(([, value]) => value !== null);
    const message = { type: "window", name: this.name, tab: this.tab, changes, isOpened: Boolean(this.isOpened) };
    this.waiting.clear();
    Object.assign(this, { isNeeded: false, isOpened: false });
    return message;
  }

  receive(data) {
    if (data.type === "job") this.analysis.take(data);
    else if (data.type === "finish") this.isNeeded = Boolean(this.name);
    else if (data.type === "choose") {
      if (data.tab !== this.tab) this.showTab(data.tab);
      else this.changePage();
      if (data.message) this.showMessage(data.message);
    } else if (data.window === this.name && data.tab === this.tab) this.show(data);
  }

  choose(index) {
    this.ask({ type: "choose", name: this.name, tab: this.tab, index });
  }

  // ---------- Contents ----------

  clear() {
    sayBoth(byId("window-message"), null);
    byId("window-plots").replaceChildren();
    this.plots = [];
    this.showTable(null);
    this.showSummary([], null);
    this.data = null;
    say(byId("window-status"));
    byId("window-progress").hidden = true;
  }

  show(data) {
    this.data = data;
    this.controls.get(`${this.name} ${this.tab}`).update(data, (name) => this.waiting.has(name));
    if (data.refused) this.showMessage(data.refused);
    sayBoth(byId("window-message"), data.message);
    this.showPlots(data);
    this.showTable(data.table);
    this.showSummary(data.summary, data.summary_tip);
    this.analysis.want(data.job);
    this.showProgress();
    if (data.is_page_changed) this.changePage();
  }

  showProgress() {
    const { is_busy: isBusy, status, steps } = this.data ?? {}, bar = byId("window-progress"), text = byId("window-status");
    bar.hidden = !isBusy;
    if (isBusy) bar.value = (steps[0] + this.analysis.part) / steps[1];
    if (status) { say(text); text.textContent = status; }
    else if (isBusy) say(text, this.analysis.isReady ? "calculating" : "second");
    else say(text);
  }

  showPlots({ plots, arrays, is_side_by_side: isSideBySide }) {
    const area = byId("window-plots");
    area.classList.toggle("side-by-side", isSideBySide);
    area.hidden = !plots.length;
    if (plots.length !== this.plots.length) {
      this.plots = plots.map(() => new Plot(element("canvas"), drawItems));
      // Two neighbours of half the width share a row.
      const pair = element("div", { className: "pair" });
      const isHalf = (index) => plots[index].is_half;
      area.replaceChildren(...this.plots.filter((plot, index) => !isHalf(index)).map(({ canvas }) => canvas));
      pair.append(...this.plots.filter((plot, index) => isHalf(index)).map(({ canvas }) => canvas));
      if (pair.firstChild) area.prepend(pair);
      for (const plot of this.plots) this.watch(plot);
    }
    plots.forEach((described, index) => {
      const { canvas } = this.plots[index];
      canvas.style.flexGrow = described.weight ?? 1;
      canvas.setAttribute("role", "img");
      canvas.ariaLabel = described.title;
      this.plots[index].show({ described, arrays });
    });
  }

  showSummary(lines, tip) {
    const summary = byId("window-summary");
    summary.textContent = lines.join("\n");
    summary.hidden = !lines.length;
    if (tip) explain(tip, summary);
    else forget(summary);
  }

  // The rows stay as long as nothing has changed, so that an open explanation does not disappear.
  showTable(table) {
    const text = JSON.stringify(table), target = byId("window-table");
    if (text === this.tableText) return;
    this.tableText = text;
    forget(target);
    target.hidden = !table;
    if (!table) { target.replaceChildren(); return; }
    const explained = (created, tip) => { if (tip) explain(tip, created); return created; };
    const heading = table.columns.map(({ text: textContent, tip }) => explained(element("th", { textContent }), tip));
    const rows = table.rows.map(({ cells, tip, choice, ...states }) => {
      const row = element("tr", {}, ...cells.map(({ text: textContent, tip: cellTip, background, color }) => {
        const created = explained(element("td", { textContent }), cellTip);
        if (background) created.style.background = background;
        if (color) created.style.color = color;
        return created;
      }));
      for (const [state, isTrue] of Object.entries(states)) row.classList.toggle(state.replace("is_", ""), isTrue);
      if (choice !== null) {
        Object.assign(row, { tabIndex: 0, onclick: () => this.choose(choice) });
        row.onkeydown = (event) => { if (event.key === "Enter") this.choose(choice); };
        row.classList.add("choice");
      }
      return explained(row, tip);
    });
    target.replaceChildren(element("thead", {}, element("tr", {}, ...heading)), element("tbody", {}, ...rows));
  }

  // ---------- Values of a plot ----------

  watch(plot) {
    const { canvas } = plot, pointed = byId("pointed");
    const find = (event) => {
      const { left, top } = canvas.getBoundingClientRect(), [x, y] = [event.clientX - left, event.clientY - top];
      const distance = (target) => Math.hypot(plot.x(target.x) - x, plot.y(target.y) - y);
      const { targets } = plot.data.described, reach = REACH[event.pointerType] ?? REACH.mouse;
      // A point that is close comes before the cell behind it.
      const points = targets.filter((target) => !target.half && distance(target) <= reach);
      if (points.length) return points.reduce((best, target) => (distance(target) < distance(best) ? target : best));
      return targets.find(({ half, ...target }) => half
        && Math.abs(plot.x(target.x) - x) <= Math.abs(plot.x(target.x + half[0]) - plot.x(target.x))
        && Math.abs(plot.y(target.y) - y) <= Math.abs(plot.y(target.y + half[1]) - plot.y(target.y)));
    };
    const show = (event) => {
      const target = find(event);
      pointed.hidden = !target;
      canvas.style.cursor = Number.isInteger(target?.choice) ? "pointer" : "";
      if (!target) return null;
      pointed.textContent = target.text;
      const { width, height } = pointed.getBoundingClientRect();
      pointed.style.left = `${Math.max(8, Math.min(event.clientX + 14, innerWidth - width - 8))}px`;
      pointed.style.top = `${event.clientY > height + 24 ? event.clientY - height - 14 : event.clientY + 18}px`;
      return target;
    };
    canvas.onpointermove = show;
    canvas.onpointerleave = (event) => { if (event.pointerType === "mouse") pointed.hidden = true; };
    canvas.onclick = (event) => {
      const target = show(event);
      if (Number.isInteger(target?.choice)) this.choose(target.choice);
    };
  }
}
