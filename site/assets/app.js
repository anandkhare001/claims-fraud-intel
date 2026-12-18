/* Showcase site for claims-fraud-intel. Plain JS + SVG, no dependencies.
   All figures come from data/site-data.json, built by scripts/build_site_data.py. */
(() => {
  "use strict";

  const SVGNS = "http://www.w3.org/2000/svg";
  const fmt = new Intl.NumberFormat("en-US");
  const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  const monthFmt = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });
  const mFmt = new Intl.DateTimeFormat("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
  const dayFmt = new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });

  const SCENARIOS = {
    legit_routine: { label: "Routine", kind: "legit", text: "Ordinary claims; local providers chosen with popularity bias." },
    legit_catastrophe: { label: "Catastrophe surge", kind: "hard", text: "A storm hits a city; a third of property holders claim within days through a few contractors." },
    legit_large_loss: { label: "Large genuine loss", kind: "hard", text: "Real claims 4 to 10 times the usual size." },
    ring_staged_collision: { label: "Staged collision ring", kind: "fraud", text: "Recruited members crash into each other and claim through one shop, a new clinic and a new attorney. They share phones, payout accounts and addresses, written differently each time." },
    provider_billing_mill: { label: "Provider billing mill", kind: "fraud", text: "A new clinic bills real health customers just under the $5,000 review threshold, from one invoice template. The customers are real people, which is why their families appear around them." },
    identity_reuse: { label: "Identity reuse", kind: "fraud", text: "Different names pay out to one bank account, with claims soon after the policy starts." },
    opportunistic_inflation: { label: "Opportunistic inflation", kind: "fraud", text: "Claimed amount is higher than the invoices behind it; no network signal at all." },
  };
  const KIND_LABEL = { legit: "Legitimate", hard: "Hard negative", fraud: "Fraud" };
  const KIND_VAR = { legit: "--s-routine", hard: "--s-hard", fraud: "--s-fraud" };

  const NODE_KINDS = {
    member: { label: "Ring person", shape: "circle", r: 8 },
    bystander: { label: "Other person sharing an identifier", shape: "circle", r: 6 },
    provider: { label: "Provider", shape: "square", r: 9 },
    phone: { label: "Shared phone", shape: "diamond", r: 7 },
    address: { label: "Shared address", shape: "diamond", r: 7 },
    bank: { label: "Shared bank account", shape: "diamond", r: 7 },
  };

  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs = {}, parent) => {
    const n = document.createElementNS(SVGNS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (parent) parent.appendChild(n);
    return n;
  };
  const h = (tag, props = {}, children = []) => {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else n.setAttribute(k, v);
    }
    for (const c of [].concat(children)) if (c != null) n.append(c);
    return n;
  };

  /* ---------- tooltip ---------- */
  const tip = $("tooltip");
  function showTip(evt, build) {
    tip.replaceChildren();
    build(tip);
    tip.hidden = false;
    const pad = 14;
    const { innerWidth: W, innerHeight: H } = window;
    const r = tip.getBoundingClientRect();
    let x = evt.clientX + pad;
    let y = evt.clientY + pad;
    if (x + r.width > W - 8) x = evt.clientX - r.width - pad;
    if (y + r.height > H - 8) y = evt.clientY - r.height - pad;
    tip.style.left = `${Math.max(8, x)}px`;
    tip.style.top = `${Math.max(8, y)}px`;
  }
  const hideTip = () => { tip.hidden = true; };
  const tipRow = (label, value, colorVar) => {
    const left = h("span", {}, [colorVar ? h("i", { style: `background:var(${colorVar})` }) : null, label]);
    return h("div", { class: "row" }, [left, h("span", { text: value })]);
  };

  /* ---------- hero tiles ---------- */
  function renderTiles(s) {
    const tiles = [
      [fmt.format(s.claims), `claims over 18 months, ${fmt.format(s.parties)} people`],
      [`${(s.fraud_rate * 100).toFixed(1)}%`, `fraudulent (${fmt.format(s.fraud_claims)} claims)`],
      [String(s.rings.length), "planted fraud rings and mills"],
      [`${s.revealed_fraud} of ${s.fraud_claims}`, "fraud labels visible for training"],
    ];
    $("tiles").replaceChildren(
      ...tiles.map(([v, k]) => h("div", { class: "tile" }, [h("div", { class: "v", text: v }), h("div", { class: "k", text: k })]))
    );
    $("seed").textContent = s.seed;
    $("world-lede").textContent =
      `Real claims data is private, so the project generates its own world from a seed: ` +
      `${fmt.format(s.households)} households, ${fmt.format(s.providers)} providers, ` +
      `${fmt.format(s.policies)} policies and ${fmt.format(s.claims)} claims between ` +
      `${dayFmt.format(new Date(s.window[0]))} and ${dayFmt.format(new Date(s.window[1]))}.`;
  }

  /* ---------- helpers for axes ---------- */
  function niceStep(v) {
    const p = 10 ** Math.floor(Math.log10(v));
    for (const m of [1, 2, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function roundedTopBar(x, y, w, hgt, r) {
    r = Math.min(r, w / 2, hgt);
    if (hgt <= 0) return "";
    return `M${x},${y + hgt}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + hgt}Z`;
  }
  function legend(container, items) {
    container.replaceChildren(
      ...items.map(([label, v]) => h("span", {}, [h("i", { style: `background:var(${v})` }), label]))
    );
  }
  function table(headers, rows, numericCols = []) {
    const t = h("table", { class: "data" });
    t.append(h("thead", {}, h("tr", {}, headers.map((x, i) => h("th", { class: numericCols.includes(i) ? "n" : "", text: x })))));
    t.append(h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => (c instanceof Node ? h("td", {}, c) : h("td", { class: numericCols.includes(i) ? "n" : "", text: c })))))));
    return t;
  }

  /* ---------- weekly stacked bars ---------- */
  function renderWeekly(weeks) {
    const series = [
      ["routine", "Routine legitimate", "--s-routine"],
      ["fraud", "Fraud", "--s-fraud"],
      ["hard_negative", "Hard negative (legitimate)", "--s-hard"],
    ];
    legend($("weekly-legend"), series.map(([, l, v]) => [l, v]));

    const W = 1000, H = 300, m = { t: 10, r: 8, b: 26, l: 40 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Stacked bar chart of weekly claims by group; two storm weeks spike well above the rest." });
    const tick = niceStep(Math.max(...weeks.map((w) => w.routine + w.fraud + w.hard_negative)) / 4);
    const nTicks = Math.ceil(Math.max(...weeks.map((w) => w.routine + w.fraud + w.hard_negative)) / tick);
    const max = tick * nTicks;
    const y = (v) => m.t + ih - (v / max) * ih;
    for (let i = 0; i <= nTicks; i++) {
      const v = tick * i;
      el("line", { x1: m.l, x2: W - m.r, y1: y(v), y2: y(v), class: i ? "gridline" : "baseline" }, svg);
      el("text", { x: m.l - 8, y: y(v) + 4, "text-anchor": "end" }, svg).textContent = fmt.format(v);
    }
    const step = iw / weeks.length;
    const bw = Math.max(2, step - 2);
    let lastMonth = -1;
    weeks.forEach((wk, i) => {
      const x = m.l + i * step + (step - bw) / 2;
      let acc = 0;
      const parts = series.filter(([k]) => wk[k] > 0);
      parts.forEach(([k, , v], j) => {
        const y0 = y(acc), y1 = y(acc + wk[k]);
        const top = j === parts.length - 1;
        const gap = j > 0 ? 2 : 0; // 2px surface gap between stacked segments
        const hh = Math.max(0, y0 - y1 - gap);
        const p = el("path", { d: top ? roundedTopBar(x, y1, bw, hh, 3) : `M${x},${y1}h${bw}v${hh}h${-bw}Z` }, svg);
        p.style.fill = `var(${v})`;
        acc += wk[k];
      });
      const d = new Date(wk.week);
      if (d.getUTCMonth() !== lastMonth && d.getUTCDate() <= 7) {
        lastMonth = d.getUTCMonth();
        const label = d.getUTCMonth() === 0 ? `${monthFmt.format(d)} ${d.getUTCFullYear()}` : monthFmt.format(d);
        if (d.getUTCMonth() % 2 === 0) el("text", { x: x, y: H - 8 }, svg).textContent = label;
      }
      const hit = el("rect", { x: m.l + i * step, y: m.t, width: step, height: ih, class: "hit" }, svg);
      hit.addEventListener("pointermove", (e) =>
        showTip(e, (t) => {
          t.append(h("b", { text: `Week of ${dayFmt.format(d)}` }));
          for (const [k, l, v] of [...series].reverse()) t.append(tipRow(l, fmt.format(wk[k]), v));
          t.append(tipRow("Total", fmt.format(wk.routine + wk.fraud + wk.hard_negative)));
        })
      );
      hit.addEventListener("pointerleave", hideTip);
    });
    $("weekly-chart").replaceChildren(svg);
    $("weekly-table").replaceChildren(
      table(["Week of", "Routine", "Fraud", "Hard negative"], weeks.map((w) => [w.week, fmt.format(w.routine), fmt.format(w.fraud), fmt.format(w.hard_negative)]), [1, 2, 3])
    );
  }

  /* ---------- health amount histogram (two panels, shared scales) ---------- */
  function renderAmounts(hst) {
    const panels = [
      ["other", "All other health claims", "--s-routine"],
      ["billing_mill", "Billing-mill claims", "--s-fraud"],
    ];
    const n = hst.other.length;
    const W = 560, PH = 120, gapY = 34, m = { t: 22, r: 8, b: 26, l: 40 };
    const H = m.t + PH * 2 + gapY + m.b;
    const iw = W - m.l - m.r;
    const share = {};
    for (const [key] of panels) {
      const tot = hst[key].reduce((a, b) => a + b, 0) || 1;
      share[key] = hst[key].map((c) => (c / tot) * 100);
    }
    const tick = niceStep(Math.max(...share.other, ...share.billing_mill) / 2);
    const max = tick * Math.ceil(Math.max(...share.other, ...share.billing_mill) / tick);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Histogram of health claim amounts as a share of each group. Billing-mill claims pile up just under $5,000; other health claims are spread lower." });
    const step = iw / n, bw = Math.max(2, step - 2);
    const xOf = (amt) => m.l + (amt / hst.max) * iw;
    panels.forEach(([key, label, v], pi) => {
      const top = m.t + pi * (PH + gapY);
      const y = (c) => top + PH - (c / max) * PH;
      el("text", { x: m.l, y: top - 8, style: "font-weight:600;fill:var(--ink-2)" }, svg).textContent = label;
      for (let c = 0; c <= max + 1e-9; c += tick) {
        el("line", { x1: m.l, x2: W - m.r, y1: y(c), y2: y(c), class: c ? "gridline" : "baseline" }, svg);
        el("text", { x: m.l - 8, y: y(c) + 4, "text-anchor": "end" }, svg).textContent = `${fmt.format(c)}%`;
      }
      share[key].forEach((c, i) => {
        const x = m.l + i * step + (step - bw) / 2;
        if (c > 0) {
          const p = el("path", { d: roundedTopBar(x, y(c), bw, (c / max) * PH, 3) }, svg);
          p.style.fill = `var(${v})`;
        }
        const hit = el("rect", { x: m.l + i * step, y: top, width: step, height: PH, class: "hit" }, svg);
        hit.addEventListener("pointermove", (e) =>
          showTip(e, (t) => {
            t.append(h("b", { text: `${usd.format(i * hst.bin_width)} to ${usd.format((i + 1) * hst.bin_width)}` }));
            t.append(tipRow(label, `${fmt.format(hst[key][i])} claims (${c.toFixed(1)}%)`, v));
          })
        );
        hit.addEventListener("pointerleave", hideTip);
      });
    });
    // $5,000 review threshold marker across both panels
    const tx = xOf(5000);
    el("line", { x1: tx, x2: tx, y1: m.t - 4, y2: m.t + PH * 2 + gapY, stroke: "var(--ink-3)", "stroke-dasharray": "3 3" }, svg);
    el("text", { x: tx + 4, y: m.t + PH + gapY - 6, style: "fill:var(--ink-2)" }, svg).textContent = "$5,000 review threshold";
    for (let a = 0; a <= hst.max; a += 2500) {
      el("text", { x: xOf(a), y: H - 8, "text-anchor": a === 0 ? "start" : a === hst.max ? "end" : "middle" }, svg).textContent = usd.format(a);
    }
    $("amount-chart").replaceChildren(svg);
    $("amount-table").replaceChildren(
      table(
        ["Amount", "Other health", "Billing mill"],
        hst.other.map((c, i) => [`${usd.format(i * hst.bin_width)}–${usd.format((i + 1) * hst.bin_width)}`, fmt.format(c), fmt.format(hst.billing_mill[i])]).filter((r) => r[1] !== "0" || r[2] !== "0"),
        [1, 2]
      )
    );
  }

  /* ---------- scenario table ---------- */
  function renderScenarios(stats) {
    const total = stats.claims;
    const order = ["legit_routine", "legit_catastrophe", "legit_large_loss", "ring_staged_collision", "provider_billing_mill", "identity_reuse", "opportunistic_inflation"];
    const rows = order
      .filter((k) => k in stats.scenarios)
      .map((k) => {
        const s = SCENARIOS[k];
        const pill = h("span", { class: "pill" }, [h("span", { class: "dot", style: `background:var(${KIND_VAR[s.kind]})` }), KIND_LABEL[s.kind]]);
        const c = stats.scenarios[k];
        return [s.label, pill, fmt.format(c), `${((c / total) * 100).toFixed(1)}%`];
      });
    $("scenario-table").replaceWith(Object.assign(table(["Scenario", "Type", "Claims", "Share"], rows, [2, 3]), { id: "scenario-table" }));
    $("scenario-note").textContent =
      `Only ${stats.revealed_fraud} of ${stats.fraud_claims} fraud labels (${((stats.revealed_fraud / stats.fraud_claims) * 100).toFixed(0)}%) ` +
      `are revealed for training, weighted toward older claims, plus ${stats.revealed_legit} legitimate claims investigated and cleared.`;
  }

  /* ---------- ring graph ---------- */
  function shapePath(kind, r) {
    const s = NODE_KINDS[kind].shape;
    if (s === "square") return `M${-r},${-r + 2}Q${-r},${-r} ${-r + 2},${-r}H${r - 2}Q${r},${-r} ${r},${-r + 2}V${r - 2}Q${r},${r} ${r - 2},${r}H${-r + 2}Q${-r},${r} ${-r},${r - 2}Z`;
    if (s === "diamond") return `M0,${-r * 1.25}L${r * 1.25},0L0,${r * 1.25}L${-r * 1.25},0Z`;
    return `M${-r},0a${r},${r} 0 1,0 ${2 * r},0a${r},${r} 0 1,0 ${-2 * r},0`;
  }

  const memberLabel = (scenario) => (scenario === "provider_billing_mill" ? "Billed customer" : "Ring person");
  function renderGraphLegend(ring) {
    NODE_KINDS.member.label = memberLabel(ring.scenario);
    $("graph-legend").replaceChildren(
      ...Object.entries(NODE_KINDS).map(([k, d]) => {
        const s = el("svg", { viewBox: "-10 -10 20 20" });
        el("path", { d: shapePath(k, k === "member" ? 7 : 6), style: `fill:var(--n-${k})` }, s);
        return h("span", {}, [s, d.label]);
      })
    );
  }

  function layout(nodes, links, W, H) {
    // Small deterministic force layout: repulsion + springs + centering.
    let seed = 42;
    const rand = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
    const idx = new Map(nodes.map((n, i) => [n.id, i]));
    const P = nodes.map((n, i) => {
      const a = (i / nodes.length) * Math.PI * 2;
      return { x: W / 2 + Math.cos(a) * W * 0.3 + rand() * 10, y: H / 2 + Math.sin(a) * H * 0.3 + rand() * 10, vx: 0, vy: 0 };
    });
    const E = links.map((l) => [idx.get(l.source), idx.get(l.target)]).filter(([a, b]) => a != null && b != null);
    const k = Math.sqrt((W * H) / Math.max(nodes.length, 1)) * 0.55;
    for (let it = 0; it < 500; it++) {
      const cool = 1 - it / 500;
      for (let i = 0; i < P.length; i++) {
        for (let j = i + 1; j < P.length; j++) {
          let dx = P[i].x - P[j].x, dy = P[i].y - P[j].y;
          let d2 = dx * dx + dy * dy || 0.01;
          const f = (k * k) / d2;
          P[i].vx += dx * f * 0.05; P[i].vy += dy * f * 0.05;
          P[j].vx -= dx * f * 0.05; P[j].vy -= dy * f * 0.05;
        }
      }
      for (const [a, b] of E) {
        const dx = P[b].x - P[a].x, dy = P[b].y - P[a].y;
        const d = Math.sqrt(dx * dx + dy * dy) || 0.01;
        const f = ((d - k * 0.8) / d) * 0.08;
        P[a].vx += dx * f; P[a].vy += dy * f;
        P[b].vx -= dx * f; P[b].vy -= dy * f;
      }
      for (const p of P) {
        p.vx += (W / 2 - p.x) * 0.012; p.vy += (H / 2 - p.y) * 0.012;
        const sp = Math.hypot(p.vx, p.vy), lim = 12 * cool + 0.5;
        if (sp > lim) { p.vx *= lim / sp; p.vy *= lim / sp; }
        p.x += p.vx;
        p.y += p.vy;
        p.vx *= 0.6; p.vy *= 0.6;
      }
    }
    // Fit to the box, keeping aspect ratio, with room for provider labels on the right.
    const xs = P.map((p) => p.x), ys = P.map((p) => p.y);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const padL = 30, padR = 150, padY = 30;
    const sc = Math.min((W - padL - padR) / Math.max(x1 - x0, 1), (H - 2 * padY) / Math.max(y1 - y0, 1), 1.6);
    const ox = padL + (W - padL - padR - (x1 - x0) * sc) / 2, oy = padY + (H - 2 * padY - (y1 - y0) * sc) / 2;
    for (const p of P) { p.x = ox + (p.x - x0) * sc; p.y = oy + (p.y - y0) * sc; }
    return P;
  }

  function renderRingGraph(ring) {
    const relabel = memberLabel(ring.scenario);
    const W = 720, H = 460;
    const P = layout(ring.nodes, ring.links, W, H);
    const pos = new Map(ring.nodes.map((n, i) => [n.id, P[i]]));
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Network graph of ${ring.ring_id}: ${ring.people} people, ${ring.providers} providers, ${ring.bystanders} outside people sharing identifiers.` });
    const gl = el("g", {}, svg), gn = el("g", {}, svg);
    const adj = new Map(ring.nodes.map((n) => [n.id, new Set([n.id])]));
    const linkEls = ring.links.map((l) => {
      adj.get(l.source)?.add(l.target);
      adj.get(l.target)?.add(l.source);
      const line = el("line", { class: `link ${l.kind}` }, gl);
      if (l.count > 1) line.setAttribute("stroke-width", String(Math.min(1.5 + l.count, 5)));
      return { l, line };
    });
    const place = () => {
      for (const { l, line } of linkEls) {
        const a = pos.get(l.source), b = pos.get(l.target);
        line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
        line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
      }
      for (const [g, n] of nodeEls) g.setAttribute("transform", `translate(${pos.get(n.id).x},${pos.get(n.id).y})`);
    };
    const graphBox = $("ring-graph");
    const linkCounts = new Map();
    for (const l of ring.links) for (const id of [l.source, l.target]) linkCounts.set(id, (linkCounts.get(id) || 0) + l.count);
    const nodeEls = ring.nodes.map((n) => {
      if (n.kind === "member") n.label = n.label.replace(/^(Ring person|Billed customer)/, relabel);
      const g = el("g", { class: "node-g", tabindex: "0" }, gn);
      const r = NODE_KINDS[n.kind].r + (n.kind === "provider" ? Math.min(6, Math.sqrt(n.claims || 0)) : 0);
      el("circle", { r: r + 8, fill: "transparent" }, g); // larger hit target
      const p = el("path", { d: shapePath(n.kind, r), class: "shape" }, g);
      p.style.fill = `var(--n-${n.kind})`;
      if (n.kind === "provider") {
        const t = el("text", { x: r + 5, y: 4 }, g);
        t.textContent = n.label.split(" (")[0];
      }
      const focus = (on) => {
        graphBox.classList.toggle("focus", on);
        const near = adj.get(n.id);
        for (const [gg, nn] of nodeEls) gg.classList.toggle("on", on && near.has(nn.id));
        for (const { l, line } of linkEls) line.classList.toggle("on", on && (l.source === n.id || l.target === n.id));
      };
      const describe = (t) => {
        t.append(h("b", { text: n.label }));
        t.append(h("div", { text: NODE_KINDS[n.kind].label }));
        if (n.kind === "provider") t.append(h("div", { text: `${n.claims} ring claims through this provider` }));
        else if (n.holders) t.append(h("div", { text: `Held by ${n.holders} people in the whole world` }));
        else t.append(h("div", { text: `${linkCounts.get(n.id) || 0} links shown` }));
      };
      g.addEventListener("pointerenter", (e) => { focus(true); showTip(e, describe); });
      g.addEventListener("pointermove", (e) => showTip(e, describe));
      g.addEventListener("pointerleave", () => { focus(false); hideTip(); });
      g.addEventListener("focus", () => focus(true));
      g.addEventListener("blur", () => focus(false));
      // drag
      g.addEventListener("pointerdown", (e) => {
        g.setPointerCapture(e.pointerId);
        const pt = svg.createSVGPoint();
        const move = (ev) => {
          pt.x = ev.clientX; pt.y = ev.clientY;
          const q = pt.matrixTransform(svg.getScreenCTM().inverse());
          const pp = pos.get(n.id);
          pp.x = Math.min(W - 10, Math.max(10, q.x)); pp.y = Math.min(H - 10, Math.max(10, q.y));
          place();
          hideTip();
        };
        const up = () => { g.removeEventListener("pointermove", move); g.removeEventListener("pointerup", up); };
        g.addEventListener("pointermove", move);
        g.addEventListener("pointerup", up);
      });
      return [g, n];
    });
    place();
    graphBox.replaceChildren(svg);
  }

  function renderRingPanel(ring) {
    const s = SCENARIOS[ring.scenario];
    const shared = (k) => ring.nodes.filter((n) => n.kind === k).length;
    const rows = [
      ["Claims", fmt.format(ring.claims)],
      ["Total claimed", usd.format(ring.total_claimed)],
      [ring.scenario === "provider_billing_mill" ? "Customers billed" : "People", fmt.format(ring.people)],
      ["Providers", fmt.format(ring.providers)],
      ["Shared phones", fmt.format(shared("phone"))],
      ["Shared addresses", fmt.format(shared("address"))],
      ["Shared bank accounts", fmt.format(shared("bank"))],
      ["Outsiders linked", fmt.format(ring.bystanders)],
      ["Active", `${mFmt.format(new Date(ring.first_loss))} – ${mFmt.format(new Date(ring.last_loss))}`],
      ["Labels revealed", `${ring.revealed} of ${ring.claims}`],
    ];
    const dl = h("dl", {}, rows.flatMap(([k, v]) => [h("dt", { text: k }), h("dd", { text: v })]));
    const note =
      ring.scenario === "ring_staged_collision"
        ? "Addresses are written differently each time, so exact matching only finds some of the shared ones. Entity resolution has to find the rest."
        : ring.scenario === "identity_reuse"
          ? "No shared phone or address at all: one payout account is the only thread tying these names together."
          : "The ring is a provider, not a group of people. Its signal is in amounts and volume, not in shared identities.";
    $("ring-panel").replaceChildren(
      h("h3", { text: ring.ring_id }),
      h("span", { class: "pill" }, [h("span", { class: "dot", style: "background:var(--s-fraud)" }), s.label]),
      dl,
      h("p", { text: s.text }),
      h("p", { text: note })
    );
  }

  function renderRings(rings) {
    const tabs = $("ring-tabs");
    const groups = [
      ["ring_staged_collision", "Staged collisions"],
      ["provider_billing_mill", "Billing mills"],
      ["identity_reuse", "Identity reuse"],
    ];
    const buttons = [];
    const select = (ring, btn) => {
      for (const b of buttons) b.setAttribute("aria-selected", String(b === btn));
      renderGraphLegend(ring);
      renderRingGraph(ring);
      renderRingPanel(ring);
    };
    for (const [sc, label] of groups) {
      const rs = rings.filter((r) => r.scenario === sc);
      if (!rs.length) continue;
      tabs.append(h("span", { class: "group-label", text: label }));
      for (const r of rs) {
        const b = h("button", { type: "button", role: "tab", "aria-selected": "false", text: r.ring_id.replace("RING-", "") });
        b.title = r.ring_id;
        b.addEventListener("click", () => select(r, b));
        buttons.push(b);
        tabs.append(b);
      }
    }
    if (rings.length) select(rings[0], buttons[0]);
  }

  /* ---------- roadmap ---------- */
  function renderRoadmap(ms) {
    const icon = (status) => {
      const s = el("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" });
      if (status === "done") {
        el("circle", { cx: 8, cy: 8, r: 7, fill: "var(--ok)" }, s);
        el("path", { d: "M4.5 8.2l2.2 2.2 4.6-4.8", fill: "none", stroke: "#fff", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round" }, s);
      } else if (status === "in_progress") {
        el("circle", { cx: 8, cy: 8, r: 6.2, fill: "none", stroke: "var(--review)", "stroke-width": 1.8 }, s);
        el("path", { d: "M8 1.8a6.2 6.2 0 0 1 0 12.4z", fill: "var(--review)" }, s);
      } else {
        el("circle", { cx: 8, cy: 8, r: 6.2, fill: "none", stroke: "var(--axis)", "stroke-width": 1.8 }, s);
      }
      return s;
    };
    const label = { done: "Done", in_progress: "In progress", planned: "Planned" };
    $("roadmap-list").replaceChildren(
      ...ms.map((m) =>
        h("li", { class: m.status }, [
          h("span", { class: "m", text: m.milestone }),
          h("span", { text: m.scope }),
          h("span", { class: "status" }, [icon(m.status), label[m.status]]),
        ])
      )
    );
  }

  /* ---------- boot ---------- */
  fetch("data/site-data.json")
    .then((r) => {
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    })
    .then((d) => {
      renderTiles(d.stats);
      renderWeekly(d.weekly);
      renderAmounts(d.health_amounts);
      renderScenarios(d.stats);
      renderRings(d.rings);
      renderRoadmap(d.milestones);
    })
    .catch((err) => {
      console.error(err);
      $("tiles").replaceChildren(h("p", { text: "Could not load site data. Run scripts/build_site_data.py to generate it." }));
    });

})();
