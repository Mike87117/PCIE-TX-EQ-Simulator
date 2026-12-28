// Explanations in English or Chinese. The names of the controls stay English in both languages.
import { element } from "./controls.js";

const LANGUAGES = { en: "English", zh: "中文" };
const DELAY_MS = 500;
const PAGE_TEXTS = {
  python: ["Downloading the Python environment…", "下載 Python 環境…"],
  numpy: ["Downloading NumPy…", "下載 NumPy…"],
  program: ["Loading the simulator…", "載入模擬程式…"],
  starting: ["Loading…", "載入中…"],
  first: [
    "All calculations run in your browser. The first visit downloads a Python environment, later ones are much faster.",
    "計算都在你的瀏覽器裡進行。第一次開啟要下載 Python 環境，之後會快很多。",
  ],
  trial: ["Trial", "試作版"],
  failed: ["The page did not load. Check the network, then reload it. ({})", "載入失敗，請檢查網路後重新整理頁面。（{}）"],
  noPython: ["the Python environment is missing", "無法載入 Python 環境"],
  loaded: ["Loaded in {} s", "載入 {} 秒"],
  times: ["Calculated in {} ms, drawn in {} ms", "計算 {} ms，畫圖 {} ms"],
  second: ["Starting a second Python for this calculation…", "正在為這個計算啟動第二個 Python…"],
  calculating: ["Calculating…", "計算中…"],
  close: ["Close", "關閉"],
  cancel: ["Cancel", "取消"],
  report: ["Calculating all presets and the statistical eye…", "正在計算所有 preset 和 statistical eye…"],
};
const byId = (id) => document.getElementById(id);
const helps = new Map(); // Element: its explanation in both languages.
const shown = new Map(); // Element: a text of the page that it shows, with its values.
let showGuideText = () => {};
let language = savedLanguage() ?? (navigator.language.toLowerCase().startsWith("zh") ? "zh" : "en");

function savedLanguage() {
  try {
    const saved = localStorage.getItem("explanations");
    return saved in LANGUAGES ? saved : null;
  } catch { return null; } // Some browsers have no storage in private windows.
}

const pick = ([english, chinese]) => (language === "zh" ? chinese : english);
const fill = (text, values) => values.reduce((filled, value) => filled.replace("{}", () => value), text);

// ---------- Texts of the page ----------

// Shows a text of PAGE_TEXTS, also after the language has changed. Without a name, the element becomes empty.
export function say(target, name, ...values) {
  shown.set(target, name ? [PAGE_TEXTS[name], values] : null);
  target.textContent = name ? fill(pick(PAGE_TEXTS[name]), values) : "";
}

// Shows a text that Python has sent in both languages, or nothing for null.
export function sayBoth(target, texts) {
  shown.set(target, texts && [texts, []]);
  target.textContent = texts ? pick(texts) : "";
}

export function bothShown(tag, texts) {
  const created = element(tag);
  sayBoth(created, texts);
  return created;
}

function choose(name) {
  language = name;
  try { localStorage.setItem("explanations", name); } catch { /* It is then only used until the page is closed. */ }
  translate();
}

function translate() {
  document.documentElement.lang = language === "zh" ? "zh-Hant" : "en";
  for (const [target, text] of shown) if (text) target.textContent = fill(pick(text[0]), text[1]);
  for (const [target, help] of helps) {
    if (target.isConnected) describe(target, help);
    else helps.delete(target); // A part or a value that is not shown any more.
  }
  showGuideText();
}

// Call this for elements that will not be used again.
export function forget(container) {
  for (const texts of [helps, shown]) for (const target of texts.keys()) if (container.contains(target)) texts.delete(target);
}

// ---------- Tooltips ----------

const describe = (target, { texts, values }) => target.setAttribute("aria-description", fill(pick(texts), values));

// Explains one or more elements. A {} in the text stands for one of the values.
export function explain(texts, targets, ...values) {
  for (const target of [targets].flat()) {
    helps.set(target, { texts, values });
    describe(target, helps.get(target));
  }
}

const tip = byId("tip");
let timer, tipTarget;

function hideTip() {
  clearTimeout(timer);
  tip.hidden = true;
  tipTarget = null;
}

function showTip(target) {
  const { texts, values } = helps.get(target);
  tipTarget = target;
  tip.textContent = fill(pick(texts), values);
  tip.hidden = false;
  const place = target.getBoundingClientRect(), { width, height } = tip.getBoundingClientRect();
  const below = place.bottom + 6, isAbove = below + height > innerHeight - 8 && place.top > innerHeight - place.bottom;
  tip.style.left = `${Math.max(8, Math.min(place.left, innerWidth - width - 8))}px`;
  tip.style.top = `${Math.max(8, isAbove ? place.top - height - 6 : Math.min(below, innerHeight - height - 8))}px`;
}

function findTarget(start) {
  for (let target = start; target instanceof Element; target = target.parentElement) if (helps.has(target)) return target;
  return null;
}

function startTips() {
  let isTouch = false;
  document.addEventListener("pointerdown", (event) => {
    isTouch = event.pointerType === "touch";
    if (!isTouch || findTarget(event.target) !== tipTarget) hideTip();
  }, true);
  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch") return;
    const target = findTarget(event.target);
    if (target === tipTarget && target) return;
    hideTip();
    if (target) timer = setTimeout(() => target.isConnected && showTip(target), DELAY_MS);
  });
  document.documentElement.addEventListener("pointerleave", hideTip);
  // Without a mouse, a tap on a name shows its explanation, and another tap hides it.
  document.addEventListener("click", (event) => {
    const target = isTouch && event.target.closest("label, dt, th") ? findTarget(event.target) : null;
    if (!target) return;
    event.preventDefault();
    if (tipTarget === target) hideTip();
    else showTip(target);
  });
  document.addEventListener("scroll", hideTip, true);
  document.addEventListener("keydown", hideTip, true);
}

// ---------- Feature Guide ----------

export function startLanguage() {
  for (const target of document.querySelectorAll("[data-text]")) say(target, target.dataset.text);
  translate();
}

export function buildGuide({ introduction, groups }) {
  const guide = byId("guide"), list = byId("guide-list"), text = byId("guide-text");
  const showEntry = (button, name, texts) => {
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    button?.setAttribute("aria-current", "true");
    // Each line is a paragraph of its own. The lines of a list begin with a dash.
    showGuideText = () => text.replaceChildren(
      ...(name ? [element("h2", { textContent: name })] : []),
      ...pick(texts).split("\n").filter(Boolean).map((line) => element("p", { textContent: line, className: line.startsWith("- ") ? "item" : "" })),
    );
    showGuideText();
    text.scrollTop = 0;
  };
  list.replaceChildren(...groups.map(([title, entries]) => element("details", {}, bothShown("summary", title), ...entries.map(([name, texts]) => {
    const button = element("button", { type: "button", textContent: name });
    button.onclick = () => showEntry(button, name, texts);
    return button;
  }))));
  byId("languages").replaceChildren(...Object.entries(LANGUAGES).map(([name, title]) => {
    const radio = element("input", { type: "radio", name: "language", value: name, checked: name === language });
    radio.onchange = () => choose(name);
    return element("label", {}, radio, title);
  }));
  showEntry(null, "", introduction);
  byId("open-guide").onclick = () => { hideTip(); guide.showModal(); list.querySelector("[aria-current], summary").focus(); };
  byId("close-guide").onclick = () => guide.close();
  // A click next to the window closes it too.
  guide.onclick = (event) => { if (event.target === guide) guide.close(); };
  startTips();
}
