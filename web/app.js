/* FINN frontend. No framework and no build step: three views, hash routing, plain DOM. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const view = $("#view");
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const store = {
    get() { try { return JSON.parse(localStorage.getItem("finn.settings")) || {}; } catch { return {}; } },
    set(patch) { const v = { ...store.get(), ...patch }; try { localStorage.setItem("finn.settings", JSON.stringify(v)); } catch { /* private mode */ } return v; },
  };
  let STATUS = null;
  const cfg = () => ({ price: 3, vol: 2, lookback: 20, mute: [], hours: 24, tracked: [], ...(STATUS ? { price: STATUS.defaults.price_pct, vol: STATUS.defaults.volume_multiple, lookback: STATUS.defaults.lookback } : {}), ...store.get() });

  async function api(path, opts) {
    const r = await fetch(path, opts);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || `Request failed (${r.status})`);
    return j;
  }

  // ---------- formatting
  const nf = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const n = (v, d = 1) => (v == null ? "n/a" : new Intl.NumberFormat("en-IN", { maximumFractionDigits: d }).format(v));
  const pc = (v) => v == null ? '<span class="muted">n/a</span>'
    : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "▲" : v < 0 ? "▼" : ""} ${nf.format(Math.abs(v))}%</span>`;
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const day = (iso) => { const [y, m, d] = iso.slice(0, 10).split("-"); return `${+d} ${MON[+m - 1]}`; };
  const when = (iso) => `${day(iso)}, ${iso.slice(11, 16)}`;
  const stamp = (iso) => `${day(iso)} ${iso.slice(0, 4)}${iso.length > 10 ? ", " + iso.slice(11, 16) : ""}`;
  const fy = (lab) => { const m = /([A-Za-z]{3}) (\d{4})/.exec(lab || ""); return m ? (m[1] === "Mar" ? `FY${m[2].slice(2)}` : `${m[1]} ${m[2].slice(2)}`) : lab; };
  const shortQ = (lab) => { const m = /(\d{1,2}\s+)?([A-Za-z]{3})[a-z]*,?\s+(\d{4})/.exec(lab || ""); return m ? `${m[2]} ${m[3]}` : (lab || "Quarter"); };
  const docLink = (url, text) => url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(text)}</a>` : `<span class="muted">${esc(text)}: illustrative, no document</span>`;

  function banner() {
    if (!STATUS) return "";
    if (STATUS.mode === "demo") return `<div class="banner"><b>Illustrative data.</b> These companies are fictional and every figure is invented, so the product can be tried before live data is loaded.</div>`;
    const f = STATUS.source_status || {};
    const bad = Object.entries(f).filter(([, s]) => s && Object.keys(s.failed || {}).length);
    if (!bad.length) return "";
    return `<div class="banner"><b>Some data is missing.</b> ${bad.map(([k, s]) => `${esc(k)}: ${Object.keys(s.failed).length} of ${STATUS.companies.length} companies could not be fetched`).join("; ")}. Nothing has been filled in to cover the gap.</div>`;
  }
  const loading = (k = 3) => Array.from({ length: k }, () => '<div class="skeleton"></div>').join("");
  const fail = (e) => `<div class="empty"><b>This did not load.</b>${esc(e.message)}</div>`;

  // ---------- charts
  function spark(vals, w = 70, h = 26) {
    if (!vals || vals.length < 2) return "";
    const lo = Math.min(...vals), hi = Math.max(...vals), sx = (w - 4) / (vals.length - 1), sy = (v) => h - 3 - ((v - lo) / (hi - lo || 1)) * (h - 6);
    const pts = vals.map((v, i) => `${(2 + i * sx).toFixed(1)},${sy(v).toFixed(1)}`).join(" ");
    const last = vals[vals.length - 1], col = last >= vals[vals.length - 2] ? "var(--up)" : "var(--down)";
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="var(--ink-3)" stroke-width="1.3"/><circle cx="${w - 2}" cy="${sy(last).toFixed(1)}" r="2.4" fill="${col}"/></svg>`;
  }
  // Bars for an amount, line for a ratio, on separate scales. Only end values are labelled.
  function barLine(labels, bars, line, lineUnit) {
    const W = 340, H = 176, L = 6, R = 6, B = 22, BAND = 50, k = labels.length;
    const bmax = Math.max(...bars.filter((v) => v != null), 1), bw = (W - L - R) / k;
    const lv = line.filter((v) => v != null), lmin = Math.min(...lv), lmax = Math.max(...lv);
    const by = (v) => H - B - (v / bmax) * (H - B - BAND - 16), ly = (v) => 18 + (1 - (v - lmin) / (lmax - lmin || 1)) * (BAND - 24);
    let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenue bars with margin line">`;
    labels.forEach((lab, i) => {
      const x = L + i * bw, v = bars[i];
      if (v != null) s += `<rect x="${(x + bw * 0.18).toFixed(1)}" y="${by(v).toFixed(1)}" width="${(bw * 0.64).toFixed(1)}" height="${(H - B - by(v)).toFixed(1)}" rx="2" fill="${i === k - 1 ? "var(--brand)" : "#A9C3B9"}"/>`;
      s += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 7}" text-anchor="middle">${esc(lab)}</text>`;
      if (v != null && (i === 0 || i === k - 1)) s += `<text class="val" x="${(x + bw / 2).toFixed(1)}" y="${(by(v) - 4).toFixed(1)}" text-anchor="middle">${n(v, 0)}</text>`;
    });
    const pts = line.map((v, i) => v == null ? null : [L + i * bw + bw / 2, ly(v)]).filter(Boolean);
    if (pts.length > 1) {
      s += `<polyline points="${pts.map((p) => p.map((q) => q.toFixed(1)).join(",")).join(" ")}" fill="none" stroke="var(--high)" stroke-width="1.6"/>`;
      pts.forEach((p) => { s += `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.3" fill="var(--surface)" stroke="var(--high)" stroke-width="1.4"/>`; });
      const f = line.findIndex((v) => v != null), l = line.length - 1 - [...line].reverse().findIndex((v) => v != null);
      s += `<text class="val" x="${pts[0][0].toFixed(1)}" y="${(pts[0][1] - 6).toFixed(1)}" text-anchor="middle" style="fill:var(--high)">${line[f]}${lineUnit}</text>`;
      s += `<text class="val" x="${pts[pts.length - 1][0].toFixed(1)}" y="${(pts[pts.length - 1][1] - 6).toFixed(1)}" text-anchor="middle" style="fill:var(--high)">${line[l]}${lineUnit}</text>`;
    }
    return s + "</svg>";
  }
  function pairBars(labels, a, b) {
    const W = 340, H = 130, T = 14, B = 22, k = labels.length, bw = (W - 12) / k;
    const all = [...a, ...b].filter((v) => v != null), max = Math.max(...all, 1), min = Math.min(...all, 0);
    const y = (v) => T + (1 - (v - min) / (max - min || 1)) * (H - T - B), zero = y(0);
    let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Operating cash flow against net profit">`;
    s += `<line x1="6" x2="${W - 6}" y1="${zero.toFixed(1)}" y2="${zero.toFixed(1)}" stroke="var(--line)"/>`;
    labels.forEach((lab, i) => {
      const x = 6 + i * bw;
      [[b[i], "#A9C3B9", 0.16], [a[i], "var(--brand)", 0.5]].forEach(([v, c, off]) => {
        if (v == null) return;
        const top = Math.min(y(v), zero), hgt = Math.abs(y(v) - zero);
        s += `<rect x="${(x + bw * off).toFixed(1)}" y="${top.toFixed(1)}" width="${(bw * 0.32).toFixed(1)}" height="${Math.max(hgt, 1).toFixed(1)}" rx="1.5" fill="${c}"/>`;
      });
      s += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 7}" text-anchor="middle">${esc(lab)}</text>`;
    });
    return s + "</svg>";
  }

  // ---------- evidence sheet
  const sheet = $("#sheet");
  function openSheet(html) { $("#sheet-content").innerHTML = html; sheet.hidden = false; $("[data-close].btn", sheet).focus(); }
  sheet.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) sheet.hidden = true; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") sheet.hidden = true; });

  // ---------- briefing
  function resultsTable(r, full) {
    const L = r.labels || {}, cur = shortQ(L.current);
    const calcTip = "Calculated: profit before exceptional items and tax + finance costs + depreciation − other income";
    const name = (row) => row.kind === "calculated" ? `<span class="calc" title="${calcTip}">${row.metric}</span>` : row.metric;
    const body = r.rows.map((row) => row.cur == null
      ? `<tr><td>${name(row)}</td><td class="note" colspan="${full ? 5 : 3}">${esc(row.note || "Not available in the source")}</td></tr>`
      : `<tr><td>${name(row)}</td><td>${n(row.cur)}</td>${full ? `<td>${n(row.prev)}</td>` : ""}<td>${pc(row.qoq_pct)}</td>${full ? `<td>${n(row.yoy)}</td>` : ""}<td>${pc(row.yoy_pct)}</td></tr>`).join("");
    const head = full
      ? `<th>${esc(cur)}</th><th>${esc(shortQ(L.previous))}</th><th>QoQ</th><th>${esc(shortQ(L.year_ago))}</th><th>YoY</th>`
      : `<th>${esc(cur)}</th><th>QoQ</th><th>YoY</th>`;
    return `<div class="scroll"><table class="fin"><thead><tr><th>${esc(r.unit)}</th>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
  }
  function resultsCaption(r) {
    const src = r.source === "filing" ? "Read from the results filing." : "From Screener's standardised quarterly table, not read from the filing itself.";
    const eb = r.is_financial ? "EBITDA is left out for lenders, where it is not a meaningful measure."
      : r.rows[1].kind === "calculated" ? "EBITDA is calculated: profit before exceptional items and tax, plus finance costs and depreciation, less other income." : "EBITDA is the operating profit line as reported.";
    return `<p class="caption">${esc(r.basis[0].toUpperCase() + r.basis.slice(1))} figures. ${src} ${eb} Growth rates are computed, not quoted.</p>`;
  }
  function personBlock(p) {
    const verb = { appointed: "Appointed", resigned: "Resigned as", retired: "Retiring as" }[p.change] || "Change:";
    return `<div class="person"><div class="who">${esc(p.name)}</div>
      <div class="small muted">${verb} ${esc(p.role || "")}${p.effective ? `, effective ${esc(p.effective)}` : ""}${p.replaces ? `. Succeeds ${esc(p.replaces)}` : ""}</div>
      ${p.background ? `<p>${esc(p.background)}</p>` : `<p>The filing does not include a profile of this person.</p>`}
      ${(p.prior_roles || []).length ? `<div class="chips">${p.prior_roles.map((r) => `<span class="chip">${esc(r)}</span>`).join("")}</div>` : ""}
      <div class="caption">Background as disclosed in the company's filing.</div></div>`;
  }
  function highCard(i) {
    const id = `d-${i.id}`;
    const why = i.why ? `<p class="why"><b>${i.why_source === "filing" ? "Why it matters." : "What to check."}</b> ${esc(i.why)}</p>` : "";
    const related = i.related.length ? `<p><b>${i.related.length} related filing${i.related.length > 1 ? "s" : ""}</b>, grouped here because they concern the same event:</p><ul>${i.related.map((r) => `<li>${when(r.dt)} · ${docLink(r.pdf_url, r.title)}</li>`).join("")}</ul>` : "";
    const order = i.order_share_pct != null ? `<p class="why"><span class="tag">Calculated</span> Order value is ${n(i.order_share_pct)}% of trailing twelve-month revenue.</p>` : "";
    return `<article class="card high">
      <div class="meta"><span class="co"><a href="#/research/${esc(i.symbol)}">${esc(i.company)}</a><span class="sym">${esc(i.symbol)}</span></span><span class="muted">${when(i.dt)}</span></div>
      <div style="margin-top:7px"><span class="tag high">${esc(i.label)}</span></div>
      <p class="what">${esc(i.what || i.title)}</p>${why}${order}
      ${i.results ? resultsTable(i.results, false) : ""}${i.person ? personBlock(i.person) : ""}
      <div class="foot">${docLink(i.pdf_url, "Open filing")}
        <button class="link" data-toggle="${esc(id)}" aria-expanded="false">${i.results ? "Prior periods and source" : "Why this is here"}${i.related.length ? ` · ${i.related.length} related` : ""}</button>
        <a href="#/research/${esc(i.symbol)}">Research ${esc(i.company)}</a></div>
      <div class="detail" id="${esc(id)}" hidden>
        ${i.results ? resultsTable(i.results, true) + resultsCaption(i.results) : ""}
        <p style="margin-top:8px"><b>Filed as:</b> ${esc(i.title)}</p>
        <p><b>Why it is high attention:</b> ${esc(i.rule)}.</p>${related}</div>
    </article>`;
  }
  const lineRow = (i) => `<div class="row one"><span class="t"><b>${esc(i.company)}</b> · ${esc(i.what || i.title)}</span>
      <span class="s"><span class="tag ${i.tier === "watch" ? "watch" : ""}">${esc(i.label)}</span> ${when(i.dt)} · ${docLink(i.pdf_url, "Filing")}${i.muted ? " · muted by your settings" : ""}</span>
      <span class="s">${esc(i.rule)}</span></div>`;
  function moveRow(m) {
    const fig = m.pct == null ? "" : `<span class="${m.pct > 0 ? "up" : "down"}">${m.pct > 0 ? "▲" : "▼"} ${nf.format(Math.abs(m.pct))}%</span>`;
    const vol = m.vol_ratio == null ? "" : `<small>${n(m.vol_ratio)}× volume</small>`;
    const x = m.explained_by ? `<span class="muted">Same-day filing:</span> ${esc(m.explained_by.label)}`
      : `<span class="flag">No filing explains this move.</span> <span class="muted">Worth finding out why.</span>`;
    return `<div class="move"><span><b><a href="#/research/${esc(m.symbol)}" style="color:inherit;text-decoration:none">${esc(m.company)}</a></b><span class="sym">${day(m.date)}</span></span>${spark(m.spark)}<span class="fig">${fig}${vol}</span><span class="x">${x}</span></div>`;
  }

  async function renderBriefing() {
    const c = cfg();
    view.innerHTML = `<div class="topline"><span class="wordmark">FINN</span><span class="small muted" id="asof"></span></div>${banner()}<div id="b">${loading()}</div>`;
    const q = new URLSearchParams({ price: c.price, vol: c.vol, lookback: c.lookback, mute: (c.mute || []).join(",") });
    if (c.hours === "custom" && c.from && c.to) { q.set("start", c.from); q.set("end", c.to); } else q.set("hours", c.hours === "custom" ? 24 : c.hours);
    let b;
    try { b = await api(`/api/briefing?${q}`); } catch (e) { $("#b").innerHTML = fail(e); return; }
    $("#asof").textContent = `Filings to ${stamp(b.as_of)} · prices to ${b.market_date ? stamp(b.market_date) : "n/a"}`;
    const k = b.counts, attn = k.high + k.unexplained;
    const head = attn === 0 ? "Nothing needs your attention." : `${attn} development${attn > 1 ? "s" : ""} worth your attention.`;
    const sub = k.filings === 0 ? "No filings from your portfolio in this window." : attn === 0 ? `${k.filings} filings came in. All of them can wait.` : "Everything else can wait.";
    const ticks = [...b.high.map(() => "high"), ...b.watch.map(() => "watch"), ...b.routine.map(() => "")];
    const seg = [[24, "24 hours"], [72, "3 days"], [168, "7 days"], ["custom", "Custom"]].map(([h, l]) => `<button aria-pressed="${String(c.hours) === String(h)}" data-hours="${h}">${l}</button>`).join("");
    const range = c.hours === "custom" ? `<div class="range"><input type="date" id="from" value="${esc(c.from || b.window.start.slice(0, 10))}" aria-label="From"><span>to</span><input type="date" id="to" value="${esc(c.to || b.window.end.slice(0, 10))}" aria-label="To"></div>` : "";
    $("#b").innerHTML = `
      <h1>${head}</h1><p class="muted" style="margin-top:4px">${sub}</p>
      <div class="seg" role="group" aria-label="Time window">${seg}</div>${range}
      ${ticks.length ? `<div class="strip" aria-hidden="true">${ticks.map((t) => `<i class="${t}"></i>`).join("")}</div>
      <div class="legend"><span><b>${k.high}</b> high attention</span><span><b>${k.watch}</b> worth watching</span><span><b>${k.routine}</b> routine</span><span>of ${k.filings} filings</span>${k.unexplained ? `<span class="flag">${k.unexplained} unexplained move${k.unexplained > 1 ? "s" : ""}</span>` : ""}</div>` : ""}
      ${b.high.length ? `<section class="block"><h2>High attention</h2>${b.high.map(highCard).join("")}</section>` : ""}
      ${b.moves.length ? `<section class="block"><h2><span>Unusual moves</span><a class="small" href="#/watch">Beyond ±${c.price}% or ${c.vol}× volume</a></h2><div class="rows">${b.moves.map(moveRow).join("")}</div></section>` : ""}
      ${b.watch.length ? `<section class="block"><h2>Worth watching</h2><div class="rows">${b.watch.map(lineRow).join("")}</div></section>` : ""}
      ${b.upcoming.length ? `<section class="block"><h2>Coming up</h2><div class="rows">${b.upcoming.map((u) => `<div class="row"><span class="t"><b>${esc(u.company)}</b> · board meets ${stamp(u.date)}</span><span class="s">${esc(u.title)}</span></div>`).join("")}</div></section>` : ""}
      ${b.routine.length ? `<details class="fold"><summary>Routine filings (${b.routine.length})</summary><div class="rows">${b.routine.map(lineRow).join("")}</div></details>` : ""}
      ${k.filings === 0 && !b.moves.length ? `<div class="empty" style="margin-top:22px"><b>A quiet window.</b>Widen the period above to look further back.</div>` : ""}`;
  }
  view.addEventListener("click", (e) => {
    const t = e.target.closest("[data-toggle]");
    if (t) { const d = document.getElementById(t.dataset.toggle); d.hidden = !d.hidden; t.setAttribute("aria-expanded", String(!d.hidden)); return; }
    const h = e.target.closest("[data-hours]");
    if (h) { const v = h.dataset.hours; store.set({ hours: v === "custom" ? "custom" : +v }); renderBriefing(); }
  });
  view.addEventListener("change", (e) => {
    if (e.target.id === "from" || e.target.id === "to") {
      const from = $("#from").value, to = $("#to").value;
      if (from && to) { store.set({ from, to }); renderBriefing(); }
    }
  });

  // ---------- watch
  async function renderWatch() {
    const c = cfg();
    view.innerHTML = `<div class="topline"><span class="wordmark">FINN</span></div>${banner()}
      <h1>You decide what counts as unusual.</h1><p class="muted" style="margin-top:4px">FINN checks every company against these rules each time end-of-day data is refreshed.</p>
      <section class="block"><h2>Price and volume</h2><div class="rows">
        <div class="field"><label for="price">Daily price move beyond <output id="o-price">±${c.price}%</output></label><input id="price" type="range" min="1" max="10" step="0.5" value="${c.price}"><div class="hint">Close against the previous close.</div></div>
        <div class="field"><label for="vol">Volume above <output id="o-vol">${c.vol}× average</output></label><input id="vol" type="range" min="1.5" max="5" step="0.1" value="${c.vol}"><div class="hint">The day's volume against the average of the sessions before it.</div></div>
        <div class="field"><label for="lookback">Average taken over <output id="o-lookback">${c.lookback} sessions</output></label><input id="lookback" type="range" min="5" max="60" step="5" value="${c.lookback}"></div>
      </div></section>
      <section class="block"><h2>Announcements raised to high attention</h2><div class="rows" id="cats"></div><p class="caption">Switch a type off and those filings move to the routine fold. They are never deleted.</p></section>
      <section class="block" id="hist"><h2>Triggered</h2>${loading(2)}</section>
      <section class="block" id="tracked"></section>
      <section class="block" id="port"></section>
      <section class="block" id="sys"></section>`;
    $("#cats").innerHTML = Object.entries(STATUS.alertable).map(([k, l]) => `<label class="toggle"><span>${esc(l)}</span><input type="checkbox" data-cat="${k}" ${c.mute.includes(k) ? "" : "checked"}></label>`).join("");
    const tr = c.tracked || [];
    $("#tracked").innerHTML = tr.length ? `<h2>Commitments you are tracking</h2><div class="rows">${tr.map((t, i) => `<div class="row"><span class="t"><b><a href="#/research/${esc(t.symbol)}" style="color:inherit">${esc(t.name)}</a></b> · ${esc(t.target)}</span><button class="link" data-untrack="${i}">Remove</button><span class="s">Due ${esc(t.period)} · said on the ${esc(t.call)} call</span></div>`).join("")}</div>` : "";
    const u = STATUS.usage, tk = (t) => `${n((t.in + t.out) / 1000, 0)}k tokens in ${t.calls} call${t.calls === 1 ? "" : "s"}`;
    $("#sys").innerHTML = `<h2>Data and model use</h2><div class="card usage"><dl style="margin:0">
      <dt>Filings</dt><dd>BSE corporate announcements, to ${stamp(STATUS.generated_at)}</dd>
      <dt>Prices</dt><dd>End of day from Yahoo Finance, to ${STATUS.market_date ? stamp(STATUS.market_date) : "n/a"}. Alerts are evaluated on refresh, not in real time.</dd>
      <dt>Research</dt><dd>Annual reports and call transcripts linked from Screener.in</dd>
      <dt>Model use so far</dt><dd>${STATUS.llm || u.calls ? `Extraction model: ${tk(u.bulk)}. Reasoning model: ${tk(u.reason)}. ${u.cached} request${u.cached === 1 ? "" : "s"} answered from cache at no cost.${u.cost_usd != null ? ` Estimated spend $${u.cost_usd}.` : ""}` : "No model key is configured. Triage, alerts and financial tables work without one; reading documents does not."}</dd>
      </dl></div>`;
    loadWatch();
  }
  async function loadWatch() {
    const c = cfg();
    let w;
    try { w = await api(`/api/watch?price=${c.price}&vol=${c.vol}&lookback=${c.lookback}`); } catch (e) { $("#hist").innerHTML = `<h2>Triggered</h2>${fail(e)}`; return; }
    if (!$("#hist")) return;
    $("#hist").innerHTML = `<h2><span>Triggered in the last ${w.sessions} sessions</span><span>${w.events.length}</span></h2>` + (w.events.length
      ? `<div class="rows">${w.events.map((m) => moveRow({ ...m, spark: null })).join("")}</div>`
      : `<div class="empty"><b>Nothing crossed these thresholds.</b>Lower them to see more.</div>`);
    $("#port").innerHTML = `<h2>Portfolio, last session</h2><div class="rows"><div class="ptable head"><span>Company</span><span class="num">Close</span><span class="num">Day</span><span class="num">Vol</span></div>${w.table.map((r) => `<div class="ptable"><a href="#/research/${esc(r.symbol)}">${esc(r.name)}<span class="sector">${esc(r.sector || "")}</span></a><span class="num">${n(r.close, 2)}</span><span class="num">${pc(r.pct)}</span><span class="num ${r.vol_ratio >= c.vol ? "flag" : ""}">${r.vol_ratio == null ? "n/a" : n(r.vol_ratio) + "×"}</span></div>`).join("")}</div>`;
  }
  let deb;
  view.addEventListener("input", (e) => {
    const id = e.target.id;
    if (!["price", "vol", "lookback"].includes(id)) return;
    const v = +e.target.value;
    $(`#o-${id}`).textContent = id === "price" ? `±${v}%` : id === "vol" ? `${v}× average` : `${v} sessions`;
    store.set({ [id]: v });
    clearTimeout(deb); deb = setTimeout(loadWatch, 250);
  });
  view.addEventListener("change", (e) => {
    const k = e.target.dataset && e.target.dataset.cat;
    if (!k) return;
    const mute = new Set(cfg().mute); e.target.checked ? mute.delete(k) : mute.add(k); store.set({ mute: [...mute] });
  });
  view.addEventListener("click", (e) => {
    const u = e.target.closest("[data-untrack]");
    if (u) { const t = cfg().tracked; t.splice(+u.dataset.untrack, 1); store.set({ tracked: t }); renderWatch(); }
  });

  // ---------- research
  function renderResearchHome() {
    const sug = STATUS.suggestions || [];
    view.innerHTML = `<div class="topline"><span class="wordmark">FINN</span></div>${banner()}
      <h1>Research a company from its own documents.</h1><p class="muted" style="margin-top:4px">Annual reports and earnings calls only. No broker notes, no news.</p>
      <div class="search"><input id="q" type="search" placeholder="Company name or NSE symbol" autocomplete="off" aria-label="Search companies"></div>
      <div id="res" class="results"></div>
      <section class="block"><h2>Try</h2><div class="chips">${sug.map((s) => `<a class="chip" href="#/research/${esc(s)}">${esc(s)}</a>`).join("")}</div></section>
      <section class="block"><h2>Your portfolio</h2><div class="rows">${STATUS.companies.map((c) => `<a class="result" href="#/research/${esc(c.symbol)}" style="text-decoration:none;color:inherit"><span>${esc(c.name)}</span><span class="muted small">${esc(c.symbol)}</span></a>`).join("")}</div></section>`;
    let t;
    $("#q").addEventListener("input", (e) => {
      clearTimeout(t); const q = e.target.value.trim();
      if (!q) { $("#res").innerHTML = ""; return; }
      t = setTimeout(async () => {
        try {
          const r = await api(`/api/search?q=${encodeURIComponent(q)}`);
          $("#res").innerHTML = (r.results.length ? `<div class="rows">${r.results.map((x) => `<a class="result" href="#/research/${esc(x.symbol)}" style="text-decoration:none;color:inherit"><span>${esc(x.name)}</span><span class="muted small">${esc(x.symbol)}</span></a>`).join("")}</div>` : `<div class="empty"><b>No company matches "${esc(q)}".</b>Try the NSE symbol, for example TRENT.</div>`) + (r.note ? `<p class="caption">${esc(r.note)}</p>` : "");
        } catch (err) { $("#res").innerHTML = fail(err); }
      }, 220);
    });
    $("#q").addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.value.trim()) location.hash = `#/research/${encodeURIComponent(e.target.value.trim().toUpperCase())}`; });
  }

  const kind = (k) => `<span class="kind">${{ reported: "Reported", calculated: "Calculated" }[k] || k}</span>`;
  const VERDICT = { delivered: "✓ Delivered", partly: "≈ Partly", missed: "✕ Missed", too_early: "Too early to say", not_measurable: "Cannot be checked" };
  let CITES = {};
  const citeBtn = (c, label) => { const id = "c" + Object.keys(CITES).length; CITES[id] = c; return `<button class="link" data-cite="${id}">${esc(label)}</button>`; };

  async function renderCompany(sym) {
    CITES = {};
    view.innerHTML = `<div class="topline"><a class="small" href="#/research">All companies</a></div>${banner()}<div id="co">${loading(4)}</div>`;
    let w;
    try { w = await api(`/api/research/${encodeURIComponent(sym)}`); }
    catch (e) { $("#co").innerHTML = `<div class="empty"><b>${esc(sym)} could not be opened.</b>${esc(e.message)}<br><a href="#/research">Search again</a></div>`; return; }
    const t = w.trajectory, bl = w.balance, cs = w.cash, m = w.market || {};
    const yrs = t.years.map(fy);
    const stat = (s) => `<div class="stat"><div class="v">${s.value == null ? "n/a" : (s.unit === "cr" ? "₹" + n(s.value, 0) + " cr" : n(s.value) + (s.unit === "%" ? "%" : s.unit))}</div><div class="l">${esc(s.label)}${kind(s.kind)}</div><div class="p">${esc(s.period)}</div></div>`;
    const wc = bl.working_capital, wy = (bl.wc_years || []).map(fy).slice(-4);
    const wcRow = (lab, arr) => arr && arr.some((v) => v != null) ? `<tr><td>${lab}</td>${arr.slice(-4).map((v) => `<td>${n(v, 0)}</td>`).join("")}</tr>` : "";
    const srcLine = `<p class="caption">${w.source.url ? `<a href="${esc(w.source.url)}" target="_blank" rel="noopener">${esc(w.source.label)}</a>` : esc(w.source.label)}. Figures in ₹ crore.</p>`;
    $("#co").innerHTML = `
      <h1>${esc(w.name)}</h1>
      <p class="muted small" style="margin-top:3px">${esc(w.symbol)} · ${esc(w.basis)} accounts${m["Market Cap"] ? ` · market cap ₹${n(m["Market Cap"], 0)} cr` : ""}${m["Stock P/E"] ? ` · P/E ${n(m["Stock P/E"])}` : ""}</p>
      <nav class="anchors" aria-label="Sections">${[["ledger", "Promise Ledger"], ["snap", "Snapshot"], ["traj", "Trajectory"], ["bal", "Balance sheet"], ["cash", "Cash"], ["biz", "Business"], ["case", "Bull vs bear"], ["ask", "Ask"], ["src", "Sources"]].map(([a, l]) => `<a class="chip" href="#" data-jump="${a}">${l}</a>`).join("")}</nav>

      <section class="block" id="s-ledger"><h2>Promise Ledger: what management said, and what followed</h2><div id="ledger">${loading(2)}</div></section>

      <section class="block" id="s-snap"><h2>Snapshot</h2><div class="stats">${w.snapshot.map(stat).join("")}</div>${srcLine}</section>

      <section class="block" id="s-traj"><h2>Trajectory</h2><div class="card">
        ${barLine(yrs, t.sales, t.opm, "%")}
        <div class="key"><span><i style="background:var(--brand)"></i>Revenue, ₹ cr</span><span><i style="background:var(--high)"></i>${esc(t.op_label)} margin</span></div>
        <div class="reading">${t.reading.map((r) => `<p>${esc(r)}</p>`).join("")}</div>
        <div class="scroll"><table class="fin"><thead><tr><th>CAGR${kind("calculated")}</th><th>3 years</th><th>5 years</th></tr></thead><tbody>
          <tr><td>Revenue</td><td>${t.cagr.sales_3y == null ? "n/a" : t.cagr.sales_3y.toFixed(1) + "%"}</td><td>${t.cagr.sales_5y == null ? "n/a" : t.cagr.sales_5y.toFixed(1) + "%"}</td></tr>
          <tr><td>Net profit</td><td>${t.cagr.profit_3y == null ? "n/a" : t.cagr.profit_3y.toFixed(1) + "%"}</td><td>${t.cagr.profit_5y == null ? "n/a" : t.cagr.profit_5y.toFixed(1) + "%"}</td></tr></tbody></table></div>
        ${w.quarters ? `<div class="scroll"><table class="fin"><thead><tr><th>Quarter</th>${w.quarters.cols.slice(-5).map((c) => `<th>${esc(fy(c).replace("FY", "Mar "))}</th>`).join("")}</tr></thead><tbody>
          <tr><td>Revenue</td>${w.quarters.sales.slice(-5).map((v) => `<td>${n(v, 0)}</td>`).join("")}</tr>
          <tr><td>Margin %</td>${w.quarters.opm.slice(-5).map((v) => `<td>${n(v)}</td>`).join("")}</tr>
          <tr><td>Net profit</td>${w.quarters.net_profit.slice(-5).map((v) => `<td>${n(v, 0)}</td>`).join("")}</tr></tbody></table></div>` : ""}
      </div></section>

      <section class="block" id="s-bal"><h2>Balance sheet</h2><div class="card">
        <div class="scroll"><table class="fin"><thead><tr><th>₹ cr</th>${bl.years.slice(-4).map((y) => `<th>${esc(fy(y))}</th>`).join("")}</tr></thead><tbody>
          <tr><td>Borrowings</td>${bl.borrowings ? bl.borrowings.slice(-4).map((v) => `<td>${n(v, 0)}</td>`).join("") : ""}</tr>
          <tr><td>Net worth</td>${bl.net_worth.slice(-4).map((v) => `<td>${n(v, 0)}</td>`).join("")}</tr>
          ${bl.financial ? "" : `<tr><td>Debt to equity</td>${bl.debt_equity.slice(-4).map((v) => `<td>${v == null ? "n/a" : v + "x"}</td>`).join("")}</tr>`}</tbody></table></div>
        ${wy.length && !bl.financial ? `<div class="scroll"><table class="fin"><thead><tr><th>Days</th>${wy.map((y) => `<th>${esc(y)}</th>`).join("")}</tr></thead><tbody>${wcRow("Receivables", wc.debtor_days)}${wcRow("Inventory", wc.inventory_days)}${wcRow("Payables", wc.payable_days)}${wcRow("Cash cycle", wc.cash_cycle)}</tbody></table></div>` : ""}
        ${bl.financial ? "" : `<p class="caption">Debt to equity is calculated: borrowings ÷ (equity capital + reserves).</p>`}<div class="reading">${bl.reading.map((r) => `<p>${esc(r)}</p>`).join("")}</div></div></section>

      <section class="block" id="s-cash"><h2>Cash quality: do profits turn into cash?</h2><div class="card">
        ${cs.cfo && cs.cfo.some((v) => v != null) ? pairBars(cs.years.map(fy), cs.cfo, cs.pat) + `<div class="key"><span><i style="background:var(--brand)"></i>Operating cash flow</span><span><i style="background:#A9C3B9"></i>Net profit</span></div>` : `<p class="muted">Cash flow statements are not available for this company.</p>`}
        ${cs.conversion && cs.conversion.some((v) => v != null) ? `<div class="scroll"><table class="fin"><thead><tr><th>Year</th>${cs.years.slice(-5).map((y) => `<th>${esc(fy(y))}</th>`).join("")}</tr></thead><tbody><tr><td>Cash ÷ profit</td>${cs.conversion.slice(-5).map((v) => `<td>${v == null ? "n/a" : n(v, 0) + "%"}</td>`).join("")}</tr></tbody></table></div>` : ""}
        <div class="reading">${cs.reading.map((r) => `<p>${esc(r)}</p>`).join("")}</div></div></section>

      <section class="block" id="s-biz"><h2>Business</h2><div id="biz">${loading(1)}</div></section>
      <section class="block" id="s-case"><h2>Bull vs bear</h2><div id="case">${loading(1)}</div></section>

      <section class="block" id="s-ask"><h2>Ask the documents</h2>
        <div class="chips">${["Is management delivering on its growth guidance?", "What are the main risks management highlights?", "What did management say about capex and capacity?"].map((q) => `<button class="chip" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>
        <form class="ask" id="askf"><input id="askq" placeholder="Ask about ${esc(w.name)}" aria-label="Question" autocomplete="off"><button class="btn" type="submit">Ask</button></form>
        <div id="answer" class="answer"></div></section>

      <section class="block" id="s-src"><h2>Sources</h2><div class="rows">
        ${w.documents.transcripts.map((d) => `<div class="row"><span class="t">Earnings call transcript, ${esc(d.label)}</span><span class="small">${docLink(d.url, "Open")}</span></div>`).join("")}
        ${w.documents.annual_reports.map((d) => `<div class="row"><span class="t">Annual report, ${esc(d.label)}</span><span class="small">${docLink(d.url, "Open")}</span></div>`).join("")}
        ${!w.documents.transcripts.length && !w.documents.annual_reports.length ? `<div class="row"><span class="t muted">No annual reports or transcripts are linked for this company.</span></div>` : ""}
      </div><p class="caption">Research uses only these documents and the reported financials. Nothing here comes from broker notes, news or what a model already knows about the company.</p></section>`;

    const part = async (name, el, draw) => {
      try { const d = await api(`/api/research/${encodeURIComponent(sym)}/${name}`); if (!document.getElementById(el)) return; document.getElementById(el).innerHTML = d.available ? draw(d) : `<div class="empty"><b>Not available.</b>${esc(d.reason || "")}</div>`; }
      catch (e) { if (document.getElementById(el)) document.getElementById(el).innerHTML = fail(e); }
    };
    part("ledger", "ledger", (d) => drawLedger(d, w));
    part("business", "biz", (d) => `<div class="card"><p class="what" style="margin-top:0">${esc(d.summary)}</p>
        ${d.segments.length ? `<div class="scroll"><table class="fin"><thead><tr><th>Segment</th><th>Share of revenue</th></tr></thead><tbody>${d.segments.map((s) => `<tr><td style="white-space:normal"><b>${esc(s.name)}</b><br><span class="muted small">${esc(s.detail || "")}</span></td><td>${esc(s.share || "not stated")}</td></tr>`).join("")}</tbody></table></div>` : ""}
        ${d.cites.map((c) => `<blockquote>${esc(c.quote)}</blockquote><div class="attr">${citeBtn(c, `${c.doc}, page ${c.page}`)}</div>`).join("")}</div>`);
    part("case", "case", (d) => {
      const col = (title, pts) => `<div class="card case"><h3>${title}</h3>${pts.length ? `<ul>${pts.map((p) => `<li>${esc(p.point)}<div class="attr">${p.evidence.map((e) => citeBtn(e, e.kind === "fact" ? "Reported figures" : `${e.call} call, p. ${e.page}`)).join(" · ")}</div></li>`).join("")}</ul>` : `<p class="muted">The evidence does not support a point on this side.</p>`}</div>`;
      return `<div class="cols">${col("Bull case", d.bull)}${col("Bear case", d.bear)}</div><p class="caption">FINN's reading of the evidence above. Every point links to the figure or statement it rests on.</p>`;
    });
  }

  function drawLedger(d, w) {
    const s = d.score, total = s.assessable || 0;
    const head = total ? `Kept ${n(s.kept)} of ${total} checkable commitments.` : "No commitment can be checked against results yet.";
    const bar = total ? `<div class="scorebar" aria-hidden="true"><i class="d" style="flex:${s.delivered}"></i><i class="p" style="flex:${s.partly}"></i><i class="m" style="flex:${s.missed}"></i></div>` : "";
    const order = { missed: 0, partly: 1, delivered: 2, too_early: 3, not_measurable: 4 };
    const items = [...d.items].sort((a, b) => order[a.verdict] - order[b.verdict]);
    const tracked = new Set((cfg().tracked || []).map((t) => t.symbol + t.target));
    return `<div class="card"><h3>${head}</h3>${bar}
        <div class="legend"><span><b>${s.delivered}</b> delivered</span><span><b>${s.partly}</b> partly</span><span><b>${s.missed}</b> missed</span><span><b>${s.open}</b> still open</span></div>
        <p class="caption">From the ${d.calls_used.length} most recent earnings calls (${esc(d.calls_used.join(", "))}). A partly kept commitment counts as half.${d.dropped_ungrounded ? ` ${d.dropped_ungrounded} extracted statement${d.dropped_ungrounded > 1 ? "s were" : " was"} discarded because the quote could not be found in the transcript.` : ""}</p></div>
      <div class="rows" style="margin-top:10px">${items.map((i) => `<div class="promise">
        <div class="head"><h3>${esc(i.target)}</h3><span class="verdict ${i.verdict}">${VERDICT[i.verdict]}</span></div>
        <div class="pair"><span>Management said</span></div><blockquote>${esc(i.quote)}</blockquote>
        <div class="attr">${esc(i.speaker)}, ${citeBtn({ ...i, kind: "statement" }, `${i.call} call, page ${i.page}`)}</div>
        <div class="pair"><span>What followed, as FINN reads the reported figures</span>${esc(i.outcome)}</div>
        ${i.later.length ? `<div class="attr">Later commentary: ${i.later.map((l) => citeBtn({ doc: `Earnings call, ${l.call}`, page: l.page, url: l.url, text: l.text }, `${l.call} call, p. ${l.page}`)).join(" · ")}</div>` : ""}
        ${i.verdict === "too_early" ? `<div class="foot"><button class="chip" data-track='${esc(JSON.stringify({ symbol: w.symbol, name: w.name, target: i.target, period: i.period, call: i.call }))}' aria-pressed="${tracked.has(w.symbol + i.target)}">${tracked.has(w.symbol + i.target) ? "Tracking" : "Track this for next quarter"}</button></div>` : ""}
      </div>`).join("")}</div>`;
  }

  view.addEventListener("click", async (e) => {
    const j = e.target.closest("[data-jump]");
    if (j) { e.preventDefault(); document.getElementById("s-" + j.dataset.jump)?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" }); return; }
    const c = e.target.closest("[data-cite]");
    if (c) {
      const x = CITES[c.dataset.cite];
      if (x.kind === "fact") openSheet(`<h3>Reported figures</h3><p class="why">${esc(x.text)}</p><p class="caption">Calculated by FINN from the reported financial statements shown on this page.</p>`);
      else if (x.kind === "statement") openSheet(`<h3>${esc(x.call)} earnings call, page ${esc(x.page)}</h3><blockquote>${esc(x.quote)}</blockquote>${x.outcome ? `<div class="pair"><span>What followed</span>${esc(x.outcome)}</div>` : ""}<p class="caption">The quote was matched against the transcript text before being shown.</p><p style="margin-top:10px">${docLink(x.url, "Open the transcript")}</p>`);
      else openSheet(`<h3>${esc(x.doc)}${x.page ? `, page ${esc(x.page)}` : ""}</h3>${x.quote ? `<blockquote>${esc(x.quote)}</blockquote>` : ""}${x.text ? `<p class="why small">${esc(x.text)}</p>` : ""}<p style="margin-top:10px">${docLink(x.url, "Open the document")}</p>`);
      return;
    }
    const tr = e.target.closest("[data-track]");
    if (tr) {
      const item = JSON.parse(tr.dataset.track), list = cfg().tracked || [], at = list.findIndex((t) => t.symbol + t.target === item.symbol + item.target);
      at >= 0 ? list.splice(at, 1) : list.push(item); store.set({ tracked: list });
      tr.setAttribute("aria-pressed", String(at < 0)); tr.textContent = at < 0 ? "Tracking" : "Track this for next quarter"; return;
    }
    const q = e.target.closest("[data-q]");
    if (q) { $("#askq").value = q.dataset.q; $("#askf").requestSubmit(); }
  });
  view.addEventListener("submit", async (e) => {
    if (e.target.id !== "askf") return;
    e.preventDefault();
    const q = $("#askq").value.trim(), sym = location.hash.split("/")[2], out = $("#answer"), btn = $("button", e.target);
    if (q.length < 4) { out.innerHTML = `<p class="muted">Type a full question.</p>`; return; }
    btn.disabled = true; out.innerHTML = `<p class="muted">Searching the transcripts and annual report…</p>`;
    try {
      const a = await api(`/api/research/${sym}/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      const lab = { management: "Management said", reported: "What the numbers show", reading: "FINN's reading" };
      out.innerHTML = a.note ? `<div class="empty">${esc(a.note)}</div>`
        : (a.found ? "" : `<p class="why"><b>Not stated in the available annual reports or transcripts.</b></p>`) + a.points.map((p) => `<div class="pt"><div class="pair" style="margin-top:0"><span>${lab[p.kind]}</span>${esc(p.text)}</div><div class="attr">${p.cites.map((c) => citeBtn(c, c.page ? `${c.doc}, p. ${c.page}` : c.doc)).join(" · ")}</div></div>`).join("")
        + (a.searched.length ? `<p class="caption">Searched: ${esc(a.searched.join("; "))}.</p>` : "");
    } catch (err) { out.innerHTML = fail(err); }
    btn.disabled = false;
  });

  // ---------- router
  async function route() {
    const [, tab = "briefing", arg] = location.hash.split("/");
    document.querySelectorAll(".tab").forEach((a) => a.dataset.tab === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
    sheet.hidden = true; window.scrollTo(0, 0);
    if (!STATUS) {
      try { STATUS = await api("/api/status"); } catch (e) { view.innerHTML = fail(e); return; }
    }
    if (tab === "watch") return renderWatch();
    if (tab === "research") return arg ? renderCompany(decodeURIComponent(arg)) : renderResearchHome();
    return renderBriefing();
  }
  addEventListener("hashchange", route);
  route();
})();
