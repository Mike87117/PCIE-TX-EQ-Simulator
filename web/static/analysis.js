// Runs the slow calculations of the windows, one at a time. The page stops one by ending this worker.
import { describeError, startPython } from "./python.js";

const started = startPython().then((python) => python.runPython("from webapp import jobs\njobs"));

onmessage = async ({ data: { number, job } }) => {
  try {
    const jobs = await started;
    const report = (done, total) => postMessage({ type: "progress", number, done, total });
    const result = jobs.run(job, report);
    const bytes = result.toJs();
    result.destroy();
    postMessage({ type: "done", number, bytes }, [bytes.buffer]);
  } catch (error) {
    postMessage({ type: "done", number, error: describeError(error) });
  }
};
