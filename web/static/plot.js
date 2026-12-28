// A plot with two axes on a canvas. Colors are the same as in the desktop program.
const FONT = '12px "Microsoft JhengHei UI", "Segoe UI", system-ui, sans-serif';
const MARGIN = { left: 58, right: 12, top: 30, bottom: 40 };

const DASHES = { "": [], dash: [6, 4], dot: [2, 4] };

// An axis can also run from a large to a small value.
function steps(from, to, count) {
  const [low, high] = [Math.min(from, to), Math.max(from, to)];
  const raw = (high - low) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = power * [1, 2, 5, 10].find((factor) => factor * power >= raw);
  const values = [];
  for (let i = Math.ceil(low / step - 1e-9); i * step <= high + 1e-9 * step; i++) values.push(i * step);
  return { values, digits: Math.max(0, -Math.floor(Math.log10(step) + 1e-9)) };
}

export class Plot {
  constructor(canvas, draw) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    this.drawing = draw;
    if (canvas instanceof Element) new ResizeObserver(() => this.redraw()).observe(canvas);
  }

  show(data) {
    this.data = data;
    this.redraw();
  }

  redraw() {
    const { width, height } = this.canvas.getBoundingClientRect();
    if (!this.data || !width || !height) return;
    this.paint(width, height, window.devicePixelRatio || 1);
  }

  paint(width, height, scale) {
    this.width = width;
    this.height = height;
    this.isNarrow = width < 560;
    this.canvas.width = Math.round(width * scale);
    this.canvas.height = Math.round(height * scale);
    this.context.setTransform(scale, 0, 0, scale, 0, 0);
    this.context.fillStyle = "#000";
    this.context.fillRect(0, 0, width, height);
    this.context.font = FONT;
    this.drawing(this, this.data);
  }

  axes({ title, alert = "", x, y, xLabel, yLabel, xTicks, right: margin = MARGIN.right, top: head = MARGIN.top }) {
    const c = this.context;
    const [left, right, top, bottom] = [MARGIN.left, this.width - margin, head, this.height - MARGIN.bottom];
    this.area = { left, right, top, bottom };
    this.x = (value) => left + ((value - x[0]) / (x[1] - x[0])) * (right - left);
    this.y = (value) => bottom - ((value - y[0]) / (y[1] - y[0])) * (bottom - top);
    const across = steps(x[0], x[1], Math.max(2, (right - left) / 80));
    const ticks = xTicks ?? across.values.map((value) => [value, value.toFixed(across.digits)]);
    const height = bottom - top;
    const up = steps(y[0], y[1], Math.max(2, height / 45, Math.min(5, height / 30)));

    c.lineWidth = 1;
    c.strokeStyle = "#333";
    c.beginPath();
    for (const [value] of ticks) { c.moveTo(this.x(value), top); c.lineTo(this.x(value), bottom); }
    for (const value of up.values) { c.moveTo(left, this.y(value)); c.lineTo(right, this.y(value)); }
    c.stroke();
    c.strokeStyle = "#969696";
    c.beginPath();
    c.moveTo(left, top); c.lineTo(left, bottom); c.lineTo(right, bottom);
    c.stroke();

    for (const [value, name] of ticks) this.text(name, this.x(value), bottom + 14, { align: "center" });
    for (const value of up.values) this.text(value.toFixed(up.digits), left - 6, this.y(value), { align: "right" });
    this.text(xLabel, (left + right) / 2, this.height - 10, { align: "center" });
    c.save();
    c.translate(10, (top + bottom) / 2);
    c.rotate(-Math.PI / 2);
    this.text(yLabel, 0, 0, { align: "center" });
    c.restore();
    this.text(title, left, 15, { color: "#ccc" });
    if (alert) this.text(alert, left + c.measureText(`${title}  `).width, 15, { color: "#ff7070" });
  }

  inside(draw) {
    const { left, right, top, bottom } = this.area;
    this.context.save();
    this.context.beginPath();
    this.context.rect(left, top, right - left, bottom - top);
    this.context.clip();
    draw();
    this.context.restore();
  }

  // Bars from 0. The values of x are their middles.
  bars(xs, heights, { width, color }) {
    this.context.fillStyle = color;
    xs.forEach((x, i) => {
      const left = this.x(x - width / 2), zero = this.y(0);
      this.context.fillRect(left, zero, this.x(x + width / 2) - left, this.y(heights[i]) - zero);
    });
  }

  // Leaves out names of whole numbers that would touch each other. The one at 0 always stays.
  thin(ticks) {
    const widest = Math.max(...ticks.map(([, name]) => this.context.measureText(name).width));
    const room = (this.width - MARGIN.left - MARGIN.right) / ticks.length;
    const each = Math.ceil((widest + 8) / room);
    return ticks.filter(([value]) => value % each === 0);
  }

  text(text, x, y, { color = "#aaa", align = "left" } = {}) {
    this.context.fillStyle = color;
    this.context.textAlign = align;
    this.context.textBaseline = "middle";
    this.context.fillText(text, x, y);
  }

  // Draws values of equal distance. With a length, they are several lines of that many values above each other.
  line(values, { start = 0, step, color, dash = [], width = 1, length = values.length }) {
    const c = this.context;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.setLineDash(dash);
    for (let first = 0; first < values.length; first += length) {
      c.beginPath();
      for (let i = 0; i < length; i++) c.lineTo(this.x(start + i * step), this.y(values[first + i]));
      c.stroke();
    }
    c.setLineDash([]);
  }

  // The width of some texts, each one with room next to it.
  measure(texts, room) {
    return texts.reduce((sum, text) => sum + this.context.measureText(text).width + room, 0);
  }

  // Draws points at any distance, each one with its own two values.
  curve(xs, ys, { color, dash = [], width = 1, hasPoints = false }) {
    const c = this.context;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.setLineDash(dash);
    c.beginPath();
    xs.forEach((value, i) => c.lineTo(this.x(value), this.y(ys[i])));
    c.stroke();
    c.setLineDash([]);
    if (hasPoints) xs.forEach((value, i) => this.dot(value, ys[i], 3.5, { fill: color }));
  }

  // Colors values from 0 to 255, which come by row from the lowest one. 0 is transparent.
  image({ columns, rows, stops, place: [left, right, bottom, top] }, levels) {
    const table = Array.from({ length: 256 }, (_, level) => {
      const position = (level / 255) * (stops.length - 1), index = Math.min(Math.floor(position), stops.length - 2);
      return stops[index].map((low, i) => low + (position - index) * (stops[index + 1][i] - low));
    });
    const pixels = new ImageData(columns, rows);
    for (let row = 0; row < rows; row++) {
      for (let column = 0; column < columns; column++) {
        const level = levels[row * columns + column];
        if (level) pixels.data.set([...table[level], 255], 4 * ((rows - 1 - row) * columns + column));
      }
    }
    const source = new OffscreenCanvas(columns, rows);
    source.getContext("2d").putImageData(pixels, 0, 0);
    const c = this.context, [x, y] = [this.x(left), this.y(top)];
    // The cells of a small image have sharp edges.
    c.imageSmoothingEnabled = columns > 40;
    c.imageSmoothingQuality = "high";
    c.drawImage(source, x, y, this.x(right) - x, this.y(bottom) - y);
  }

  // A line across the plot at a value of one axis, with a name at a part of its length.
  mark(axis, at, { text, color, dash, place }) {
    const { left, right, top, bottom } = this.area, c = this.context, isUpright = axis === "x";
    const [x, y] = isUpright ? [this.x(at), bottom - place * (bottom - top)] : [left + place * (right - left), this.y(at)];
    c.strokeStyle = color;
    c.lineWidth = 1;
    c.setLineDash(DASHES[dash]);
    c.beginPath();
    c.moveTo(isUpright ? x : left, isUpright ? top : y);
    c.lineTo(isUpright ? x : right, isUpright ? bottom : y);
    c.stroke();
    c.setLineDash([]);
    if (!text) return;
    const width = c.measureText(text).width;
    // Near the right end, the name stands on the left side of the line.
    const start = isUpright ? (x + width + 8 > right ? x - width - 5 : x + 5) : x;
    const middle = isUpright ? y : (y - 10 < top ? y + 10 : y - 10);
    c.fillStyle = "rgb(0 0 0 / 0.6)";
    c.fillRect(start - 2, middle - 8, width + 4, 16);
    this.text(text, start, middle, { color });
  }

  shape(kind, x, y, size, color) {
    const c = this.context, [px, py, half] = [this.x(x), this.y(y), size / 2];
    c.strokeStyle = color;
    c.lineWidth = kind === "plus" ? 5 : 3;
    c.beginPath();
    if (kind === "ring") c.arc(px, py, half, 0, 2 * Math.PI);
    else if (kind === "square") c.rect(px - half, py - half, size, size);
    else { c.moveTo(px - half, py); c.lineTo(px + half, py); c.moveTo(px, py - half); c.lineTo(px, py + half); }
    c.stroke();
  }

  // The scale of an image, at the right side.
  bar({ stops, ends, label }) {
    const c = this.context, { right, top, bottom } = this.area, x = right + 26;
    const colors = c.createLinearGradient(0, bottom, 0, top);
    stops.forEach((stop, index) => colors.addColorStop(index / (stops.length - 1), `rgb(${stop.join(" ")})`));
    c.fillStyle = colors;
    c.fillRect(x, top, 12, bottom - top);
    const { values, digits } = steps(...ends, 5);
    for (const value of values) {
      this.text(value.toFixed(digits), x + 17, bottom - ((value - ends[0]) / (ends[1] - ends[0])) * (bottom - top));
    }
    c.save();
    c.translate(right + 14, (top + bottom) / 2);
    c.rotate(-Math.PI / 2);
    this.text(label, 0, 0, { align: "center" });
    c.restore();
  }

  segment(x1, y1, x2, y2, { color, width = 1, dash = [] }) {
    const c = this.context;
    c.strokeStyle = color;
    c.lineWidth = width;
    c.setLineDash(dash);
    c.beginPath();
    c.moveTo(this.x(x1), this.y(y1));
    c.lineTo(this.x(x2), this.y(y2));
    c.stroke();
    c.setLineDash([]);
  }

  dot(x, y, radius, { fill, stroke }) {
    const c = this.context;
    c.beginPath();
    c.arc(this.x(x), this.y(y), radius, 0, 2 * Math.PI);
    c.fillStyle = fill;
    c.fill();
    if (stroke) { c.strokeStyle = stroke; c.lineWidth = 2; c.stroke(); }
  }

  cross(x, y) {
    const c = this.context, [px, py] = [this.x(x), this.y(y)];
    c.strokeStyle = "#ff5050";
    c.lineWidth = 3;
    c.beginPath();
    c.moveTo(px - 5, py - 5); c.lineTo(px + 5, py + 5);
    c.moveTo(px - 5, py + 5); c.lineTo(px + 5, py - 5);
    c.stroke();
  }

  // Names of the lines, from the right end of the title row, or from the left inside the plot.
  // Splits the names of the lines into rows that are not wider than the plot.
  legendRows(entries) {
    const rows = [];
    for (const entry of entries) {
      const row = rows.at(-1);
      if (row && this.measure([...row, entry].map(([name]) => name), 32) < this.width - 20) row.push(entry);
      else rows.push([entry]);
    }
    return rows;
  }

  legend(entries, isInside = false, down = 0) {
    const c = this.context;
    const gap = this.isNarrow ? 6 : 14;
    const widths = entries.map(([name]) => 26 + c.measureText(name).width + gap);
    let x = isInside ? this.area.left + 8 : this.width - MARGIN.right - widths.reduce((sum, width) => sum + width, 0);
    const y = isInside ? this.area.top + 12 : 15 + down;
    entries.forEach(([name, color, dash = []], index) => {
      c.strokeStyle = color;
      c.lineWidth = 2;
      c.setLineDash(dash);
      c.beginPath();
      c.moveTo(x, y); c.lineTo(x + 20, y);
      c.stroke();
      c.setLineDash([]);
      this.text(name, x + 26, y);
      x += widths[index];
    });
  }
}

// Draws a plot that Python has described as a list of items.
export function drawItems(plot, { described, arrays }) {
  const { title, x, y, x_label: xLabel, y_label: yLabel, x_ticks: xTicks, items, legend, bar } = described;
  // A narrow plot has no room for the title next to the names of the lines.
  const names = legend.map(([name, color, dash]) => [name, color, DASHES[dash]]);
  const isTight = names.length && plot.measure([title, ...names.map(([name]) => name)], 45) > plot.width - 60;
  const rows = plot.legendRows(names);
  plot.axes({
    title: isTight ? "" : title, x, y, xLabel, yLabel, xTicks: xTicks && plot.thin(xTicks),
    right: bar ? 80 : undefined, top: 14 + 16 * Math.max(1, rows.length),
  });
  plot.inside(() => {
    for (const item of items) {
      const { color, width } = item;
      if (item.kind === "line") {
        plot.curve(arrays[item.x], arrays[item.y], { color, width, dash: DASHES[item.dash], hasPoints: item.has_points });
      } else if (item.kind === "segment") plot.segment(...item.ends, { color, width });
      else if (item.kind === "bars") plot.bars(item.x, item.y, item);
      else if (item.kind === "mark") plot.mark(item.axis, item.at, item);
      else if (item.kind === "image") plot.image(item.image, arrays[item.image.name]);
      else {
        item.x.forEach((value, i) => {
          plot.shape(item.shape, value, item.y[i], item.size, color);
          if (item.texts[i]) plot.text(item.texts[i], plot.x(value) + item.size, plot.y(item.y[i]), { color: "#fff" });
        });
      }
    }
  });
  if (bar) plot.bar(bar);
  rows.forEach((row, index) => plot.legend(row, false, 16 * index));
}

// Draws a plot outside of the page, always in the same size. Returns a promise of the bytes of a PNG file.
export async function picture(draw, data, height, width = 1000, scale = 2) {
  const plot = new Plot(new OffscreenCanvas(1, 1), draw);
  plot.data = data;
  plot.paint(width, height, scale);
  return new Uint8Array(await (await plot.canvas.convertToBlob({ type: "image/png" })).arrayBuffer());
}
