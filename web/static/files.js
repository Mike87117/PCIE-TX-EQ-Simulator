// Reads the files that the user chooses, and saves files like a download. Nothing is sent anywhere.
import { element } from "./controls.js";

export async function readFile(file, limit) {
  if (file.size > limit) throw new Error(`The file is larger than ${limit / 1e6} MB.`);
  return { name: file.name, bytes: new Uint8Array(await file.arrayBuffer()) };
}

export function saveFile(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  const link = element("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  // The browser must have begun to read it.
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
