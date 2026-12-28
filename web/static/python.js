// Starts Python with NumPy and the program. Each worker has a Python of its own.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

export async function startPython(report = () => {}) {
  report("python");
  const files = fetch("python.zip").then((answer) => {
    if (!answer.ok) throw new Error(`python.zip: ${answer.status}`);
    return answer.arrayBuffer();
  });
  const python = await loadPyodide();
  report("numpy");
  await python.loadPackage("numpy", { messageCallback: () => {} });
  report("program");
  python.unpackArchive(await files, "zip");
  return python;
}

// The last line of a Python error names the reason.
export const describeError = (error) => String(error.message ?? error).trim().split("\n").pop();
