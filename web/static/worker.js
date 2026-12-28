// Runs Python outside of the page, so that the page stays usable during a calculation.
import { describeError, startPython } from "./python.js";

let python, simulator;

async function start() {
  const begin = performance.now();
  python = await startPython((text) => postMessage({ type: "progress", text }));
  simulator = python.runPython("from webapp.simulator import Simulator\nSimulator()");
  postMessage({ type: "ready", ...JSON.parse(simulator.describe()), ms: performance.now() - begin });
}

// Python reads a file that the user has chosen from the memory of the browser. It is not sent anywhere.
function store(value, index) {
  if (!value?.bytes) return value;
  const { bytes, ...others } = value;
  const path = `/tmp/upload${index}${/\.\w{1,8}$/.exec(value.name)?.[0] ?? ""}`;
  python.FS.writeFile(path, bytes);
  return { ...others, path };
}

// An answer with arrays consists of a text and a dictionary.
function open(answer) {
  const [text, arrays] = answer.toJs({ dict_converter: Object.fromEntries });
  answer.destroy();
  return { ...JSON.parse(text), arrays };
}

const answers = {
  update({ tab, changes }) {
    const stored = changes.map(([name, value, ...others], index) => [name, store(value, index), ...others]);
    try {
      return open(simulator.update(tab, JSON.stringify(stored)));
    } finally {
      for (const [, value] of stored) if (value?.path) python.FS.unlink(value.path);
    }
  },
  window: ({ name, tab, changes, isOpened }) => open(simulator.window(name, tab, JSON.stringify(changes), isOpened)),
  choose: ({ name, tab, index }) => JSON.parse(simulator.choose(name, tab, index)),
  step: ({ tab, isRedo }) => JSON.parse(simulator.step(tab, isRedo)),
  hints: ({ tab }) => JSON.parse(simulator.hints(tab)),
  save: ({ tab }) => ({ text: simulator.save(tab) }),
  open({ file }) {
    const { path, name } = store(file, 0);
    try {
      return JSON.parse(simulator.open(path, name));
    } finally {
      python.FS.unlink(path);
    }
  },
  report: ({ tab }) => ({ tab, ...JSON.parse(simulator.report(tab)) }),
  reportPlots: () => open(simulator.report_plots()),
  reportText({ pictures }) {
    const files = python.toPy(pictures);
    const text = simulator.report_text(files);
    files.destroy();
    return { text };
  },
  job({ number }) {
    const packed = simulator.job(number);
    const job = packed.toJs();
    packed.destroy();
    return { number, job };
  },
  finish({ number, bytes, error }) {
    const result = python.toPy(bytes ?? new Uint8Array());
    simulator.finish(number, result, error ?? "");
    result.destroy?.();
    return {};
  },
};

const started = start().catch((error) => postMessage({ type: "failed", text: String(error) }));

onmessage = async ({ data }) => {
  await started;
  if (!simulator) return;
  const begin = performance.now();
  try {
    postMessage({ type: data.type, ...answers[data.type](data), ms: performance.now() - begin });
  } catch (error) {
    postMessage({ type: "error", request: data.type, text: describeError(error) });
  }
};
