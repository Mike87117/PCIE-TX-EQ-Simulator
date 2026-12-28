// The report of a tab. The second Python calculates it, the page draws its plots, and the first Python writes the file.
import { saveFile } from "./files.js";
import { say } from "./help.js";
import { drawItems, picture } from "./plot.js";

const byId = (id) => document.getElementById(id);
const dialog = byId("report"), bar = byId("report-progress");

export class Report {
  // ask() sends a message to the first Python, and draw(tab) returns the pictures of the plots of a tab.
  constructor({ ask, analysis, draw, showMessage }) {
    Object.assign(this, { ask, analysis, draw, showMessage, name: "" });
    byId("cancel-report").onclick = () => dialog.close();
    // Escape closes it too.
    dialog.onclose = () => { this.name = ""; analysis.wantReport(null); };
  }

  begin(tab) {
    this.name = "";
    this.pictures = null;
    bar.value = 0;
    say(byId("report-status"), "second");
    dialog.showModal();
    this.ask({ type: "report", tab });
  }

  // Python has the settings now, and the page still shows their result.
  calculate({ tab, number, name }) {
    if (!dialog.open) return;
    this.name = name;
    this.pictures = this.draw(tab);
    this.analysis.wantReport({
      number,
      progress: (part) => { bar.value = part; say(byId("report-status"), "report"); },
      done: () => this.ask({ type: "reportPlots", name }),
    });
  }

  async drawPlots({ plots, arrays, error }) {
    if (!this.name || !dialog.open) return;
    if (error) { this.fail(error); return; }
    const { pictures } = this;
    const drawn = plots.map((described) => picture(drawItems, { described, arrays }, 460));
    try {
      const files = await Promise.all([...await pictures, ...drawn]);
      // Another report may have begun in the meantime.
      if (pictures === this.pictures && dialog.open) this.ask({ type: "reportText", pictures: files });
    } catch (problem) { this.fail(problem.message); }
  }

  save({ text }) {
    // The close event comes a little after the dialog has closed.
    if (!this.name || !dialog.open) return;
    saveFile(this.name, text, "text/html");
    dialog.close();
  }

  fail(reason) {
    if (!dialog.open) return;
    dialog.close();
    this.showMessage(`The report was not saved. ${reason}`);
  }
}
