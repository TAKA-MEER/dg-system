// dg の表示の共通部分。/ws から「いまの様子」を受けるだけで、何も送らない（spec DG-P1）。
"use strict";

const DG = {};

// --- 接続 ---------------------------------------------------------------
DG.connect = function ({ onSnapshot, onEvent, onHistory, onLink }) {
  let ws = null;
  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => onLink && onLink(true);
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.t === "snapshot") onSnapshot && onSnapshot(m);
      else if (m.t === "event") onEvent && onEvent(m);
      else if (m.t === "history") onHistory && onHistory(m.events);
    };
    ws.onclose = () => {
      onLink && onLink(false);
      setTimeout(open, 2000);
    };
  };
  open();
};

// --- 共通の小物 ---------------------------------------------------------
DG.param = (name, fallback) => new URLSearchParams(location.search).get(name) ?? fallback;

DG.clock = (t) => {
  const d = new Date(t * 1000);
  return d.toLocaleTimeString("ja-JP", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
};

DG.el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

// 盤ごとの状態: done / skipped / active / queued / found
DG.panelStatus = function (snap) {
  const out = {};
  const panels = (snap.layout && snap.layout.panels) || [];
  for (const p of panels) out[p.id] = { panel: p, status: "found", reason: "" };
  for (const r of snap.results || []) {
    if (!out[r.panel_id]) out[r.panel_id] = { panel: { id: r.panel_id, label: r.label }, status: "found", reason: "" };
    out[r.panel_id].status = r.result === "DONE" ? "done" : "skipped";
    out[r.panel_id].reason = r.reason_text || "";
  }
  const m = snap.measure || {};
  for (const id of m.queue || []) if (out[id] && out[id].status === "found") out[id].status = "queued";
  if (m.panel_id && out[m.panel_id] && !["done", "skipped"].includes(out[m.panel_id].status)) out[m.panel_id].status = "active";
  return out;
};

DG.STATUS_TEXT = { done: "測定済み", skipped: "測れなかった", active: "作業中", queued: "これから", found: "見つけた" };

DG.SOURCE_NAMES = { th: "走行", lift: "昇降", camera: "カメラ", ss: "画像認識", fk: "測定" };

DG.renderSources = function (root, snap) {
  root.replaceChildren();
  for (const [key, name] of Object.entries(DG.SOURCE_NAMES)) {
    const s = snap.sources[key];
    if (key === "camera" && !(snap.camera && snap.camera.configured)) continue;
    const e = DG.el("span", "src " + (s && s.ok ? "ok" : "ng"), name);
    e.title = s && s.ok ? "受信中" : "接続待ち";
    root.appendChild(e);
  }
};

// --- 地図 ---------------------------------------------------------------
// 地図があれば地図全体を、無ければロボットを中心に 10 m 四方を映す（地図は起動のたびに作り直す: fk FD-13）。
DG.MapView = class {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.img = null;
    this.mapVersion = null;
    this.snap = null;
    this.trail = [];
    this.opts = Object.assign({ label: true, trail: true, invert: true }, opts);
    new ResizeObserver(() => this.draw()).observe(canvas);
  }

  update(snap) {
    this.snap = snap;
    const map = snap.map;
    if (map && map.version !== this.mapVersion) {
      this.mapVersion = map.version;
      const img = new Image();
      img.onload = () => { this.img = img; this.draw(); };
      img.src = `/map.png?v=${map.version}`;
    }
    if (snap.pose && snap.sources.th.ok) {
      const last = this.trail[this.trail.length - 1];
      if (!last || Math.hypot(last.x - snap.pose.x, last.y - snap.pose.y) > 0.05) this.trail.push({ x: snap.pose.x, y: snap.pose.y });
      if (this.trail.length > 2000) this.trail.shift();
    }
    this.draw();
  }

  _projector(w, h) {
    const map = this.snap && this.snap.map;
    let x0, y0, x1, y1;
    if (map && this.img) {
      x0 = map.origin_x; y0 = map.origin_y;
      x1 = x0 + map.width * map.resolution; y1 = y0 + map.height * map.resolution;
    } else {
      const p = (this.snap && this.snap.pose) || { x: 0, y: 0 };
      x0 = p.x - 5; x1 = p.x + 5; y0 = p.y - 5; y1 = p.y + 5;
    }
    const pad = 12;
    const s = Math.min((w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0));
    const ox = (w - s * (x1 - x0)) / 2, oy = (h - s * (y1 - y0)) / 2;
    return { s, x0, y0, x1, y1, ox, oy, px: (x) => ox + (x - x0) * s, py: (y) => oy + (y1 - y) * s };
  }

  draw() {
    const c = this.canvas, dpr = window.devicePixelRatio || 1;
    const w = c.clientWidth, h = c.clientHeight;
    if (!w || !h) return;
    if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const g = this.ctx;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    if (!this.snap) return;
    const P = this._projector(w, h);
    const css = getComputedStyle(document.documentElement);
    const col = (n) => css.getPropertyValue(n).trim();

    if (this.img && this.snap.map) {
      g.save();
      g.imageSmoothingEnabled = false;
      if (this.opts.invert) g.filter = "invert(1) brightness(0.55) contrast(1.2)"; // 暗い地に合わせて反転
      g.drawImage(this.img, P.px(P.x0), P.py(P.y1), (P.x1 - P.x0) * P.s, (P.y1 - P.y0) * P.s);
      g.restore();
    } else {
      g.strokeStyle = col("--grid");
      g.lineWidth = 1;
      for (let x = Math.ceil(P.x0); x <= P.x1; x++) { g.beginPath(); g.moveTo(P.px(x), 0); g.lineTo(P.px(x), h); g.stroke(); }
      for (let y = Math.ceil(P.y0); y <= P.y1; y++) { g.beginPath(); g.moveTo(0, P.py(y)); g.lineTo(w, P.py(y)); g.stroke(); }
    }

    // 走った跡
    if (this.opts.trail && this.trail.length > 1) {
      g.strokeStyle = col("--trail");
      g.lineWidth = Math.max(2, 0.06 * P.s);
      g.lineJoin = "round";
      g.beginPath();
      this.trail.forEach((p, i) => (i ? g.lineTo(P.px(p.x), P.py(p.y)) : g.moveTo(P.px(p.x), P.py(p.y))));
      g.stroke();
    }

    // 盤
    const st = DG.panelStatus(this.snap);
    const fill = { done: col("--done"), skipped: col("--muted"), active: col("--active"), queued: col("--fg"), found: col("--fg") };
    for (const { panel: p, status } of Object.values(st)) {
      if (p.x == null) continue;
      g.save();
      g.translate(P.px(p.x), P.py(p.y));
      g.rotate(-(p.yaw - Math.PI / 2)); // 正面（yaw）を画面の下へ
      const pw = (p.width || 0.7) * P.s, pd = (p.depth || 0.86) * P.s;
      g.fillStyle = fill[status];
      g.globalAlpha = status === "found" || status === "queued" ? 0.35 : 0.9;
      g.fillRect(-pw / 2, -pd / 2, pw, pd);
      g.globalAlpha = 1;
      g.lineWidth = status === "active" ? 4 : 2;
      g.strokeStyle = fill[status];
      g.strokeRect(-pw / 2, -pd / 2, pw, pd);
      g.fillStyle = fill[status]; // 正面の印
      g.fillRect(-pw / 2, pd / 2 - 3, pw, 6);
      g.restore();
      if (this.opts.label) {
        g.font = `700 ${Math.max(16, Math.min(34, 0.5 * P.s))}px ${col("--font")}`; // canvas は var() を解けない
        g.fillStyle = col("--fg");
        g.textAlign = "center";
        g.fillText(p.label || p.id, P.px(p.x), P.py(p.y) - (Math.max(p.width || 0.7, p.depth || 0.86) * P.s) / 2 - 8);
      }
    }

    // 行き先
    const goal = this.snap.measure && this.snap.measure.goal;
    const robotOk = this.snap.pose && this.snap.sources.th.ok;
    if (goal && robotOk) {
      g.setLineDash([8, 8]);
      g.strokeStyle = col("--active");
      g.lineWidth = 2;
      g.beginPath();
      g.moveTo(P.px(this.snap.pose.x), P.py(this.snap.pose.y));
      g.lineTo(P.px(goal.x), P.py(goal.y));
      g.stroke();
      g.setLineDash([]);
      g.beginPath();
      g.arc(P.px(goal.x), P.py(goal.y), Math.max(8, 0.18 * P.s), 0, 2 * Math.PI);
      g.stroke();
    }

    // ロボット（機体 0.6 m 前後。正確な寸法は th が持つので、ここは目印）
    if (this.snap.pose) {
      const r = this.snap.pose, size = Math.max(14, 0.45 * P.s);
      g.save();
      g.translate(P.px(r.x), P.py(r.y));
      g.rotate(-r.yaw);
      g.globalAlpha = robotOk ? 1 : 0.35;
      g.fillStyle = col("--robot");
      g.strokeStyle = col("--bg");
      g.lineWidth = 3;
      g.beginPath();
      g.moveTo(size, 0); g.lineTo(-size * 0.7, size * 0.65); g.lineTo(-size * 0.4, 0); g.lineTo(-size * 0.7, -size * 0.65);
      g.closePath(); g.fill(); g.stroke();
      g.restore();
    }
  }
};
