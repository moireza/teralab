/* SPDX-License-Identifier: Apache-2.0 */
(function () {
  "use strict";

  const ZONE = "Europe/Oslo";
  const offsetClock = new Intl.DateTimeFormat("en-GB", {
    timeZone: ZONE, timeZoneName: "shortOffset", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23"
  });
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: ZONE, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    timeZoneName: "shortOffset", hourCycle: "h23"
  });
  const preciseClock = new Intl.DateTimeFormat("en-GB", {
    timeZone: ZONE, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
    second: "2-digit", timeZoneName: "shortOffset", hourCycle: "h23"
  });
  const dayLabel = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", day: "numeric", month: "short", year: "numeric"
  });

  function number(value, name, min = -Infinity, max = Infinity) {
    if ((typeof value === "string" && value.trim() === "") || value === null || value === undefined) {
      throw new Error("Enter " + name + ".");
    }
    const result = Number(value);
    if (!Number.isFinite(result) || result < min || result > max) {
      throw new Error("Check " + name + " and its allowed range.");
    }
    return result;
  }

  function positive(value, name) {
    const result = number(value, name, 0);
    if (result === 0) throw new Error("Enter a positive value for " + name + ".");
    return result;
  }

  function checkFinite(values) {
    if (!values.every(Number.isFinite)) throw new Error("One of the values is too large to calculate.");
  }

  function marketDay(day) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) throw new Error("Choose a valid delivery date.");
    const utc = Date.parse(day + "T00:00:00Z");
    if (!Number.isFinite(utc) || new Date(utc).toISOString().slice(0, 10) !== day) {
      throw new Error("Choose a valid delivery date.");
    }
    return utc;
  }

  function osloMidnight(utcCalendarDate) {
    const zonePart = offsetClock.formatToParts(utcCalendarDate).find(part => part.type === "timeZoneName");
    const match = zonePart.value.match(/^GMT(?:([+-])(\d{1,2})(?::(\d{2}))?)?$/);
    if (!match) throw new Error("Your browser could not resolve the Norwegian time zone.");
    const minutes = (Number(match[2] || 0) * 60 + Number(match[3] || 0)) * (match[1] === "-" ? -1 : 1);
    return utcCalendarDate / 1000 - minutes * 60;
  }

  function weekHours(week) {
    const start = marketDay(week);
    if (new Date(start).getUTCDay() !== 1) throw new Error("The delivery week must start on a Monday.");
    return (osloMidnight(start + 7 * 86400000) - osloMidnight(start)) / 3600;
  }

  function validateCurve(rows, day) {
    if (!Array.isArray(rows) || !rows.length) throw new Error("No complete price curve is available for this delivery day.");
    let expected = osloMidnight(marketDay(day));
    for (const row of rows) {
      if (!Array.isArray(row) || row.length !== 3 || !row.every(Number.isFinite)
          || row[0] !== expected || row[2] <= 0) throw new Error("This price curve has a missing or overlapping interval.");
      expected += row[2];
    }
    if (expected !== osloMidnight(marketDay(day) + 86400000)) {
      throw new Error("This price curve does not cover the full local delivery day.");
    }
    return expected;
  }

  function charging(rows, params) {
    const endOfDay = validateCurve(rows, params.day);
    const from = number(params.from, "the earliest start", rows[0][0], endOfDay);
    const to = number(params.to, "the latest finish", rows[0][0], endOfDay);
    if (from >= to) throw new Error("The finish must be later than the start.");
    const kWh = positive(params.kWh, "grid energy");
    const kW = positive(params.kW, "charging power");
    const duration = kWh / kW * 3600;
    if (duration > to - from + 0.000001) throw new Error("The available window is too short for this energy and charging power.");

    let rate;
    if (params.basis === "fixed") {
      const flat = number(params.flat, "the flat all-in tariff");
      rate = () => flat;
    } else if (params.basis === "spot" || params.basis === "retail") {
      const fx = positive(params.fx, "the NOK per EUR exchange rate");
      const retail = params.basis === "retail";
      const vat = retail ? number(params.vat, "the energy tax percentage", 0, 100) / 100 : 0;
      const extra = retail ? number(params.extra, "the marginal surcharge") : 0;
      rate = eurMWh => eurMWh * fx / 1000 * (1 + vat) + extra;
    } else {
      throw new Error("Choose a tariff basis.");
    }
    // A moving integral of a piecewise-constant price is linear between points
    // at which either endpoint crosses a price boundary.
    const lastStart = Math.max(from, to - duration);
    const starts = new Set([from, lastStart]);
    for (const [start, , step] of rows) {
      for (const boundary of [start, start + step, start - duration, start + step - duration]) {
        if (boundary >= from && boundary <= lastStart) starts.add(boundary);
      }
    }
    const rated = rows.map(([start, price, step]) => [start, start + step, rate(price)]);
    const cost = start => rated.reduce((total, [a, b, price]) => {
      const overlap = Math.max(0, Math.min(b, start + duration) - Math.max(a, start));
      return total + overlap / 3600 * kW * price;
    }, 0);
    const firstCost = cost(from);
    let best = from;
    let bestCost = firstCost;
    for (const start of Array.from(starts).sort((a, b) => a - b)) {
      const candidate = cost(start);
      if (candidate < bestCost - 0.000000001) {
        best = start;
        bestCost = candidate;
      }
    }
    checkFinite([duration, bestCost, firstCost, bestCost / kWh]);
    return {start: best, end: best + duration, kWh, durationHours: duration / 3600,
      bestCost, firstCost, savings: firstCost - bestCost, rate: bestCost / kWh,
      dayHours: (endOfDay - rows[0][0]) / 3600};
  }

  function business(p) {
    const load = positive(p.load, "electricity consumption");
    const share = number(p.share, "the hedge share", 0, 100) / 100;
    const area = number(p.area, "the NO2 purchase price");
    const strike = number(p.strike, "the fixed hedge price");
    const fee = number(p.fee, "the hedge fee", 0);
    if (p.reference !== "area" && p.reference !== "system") throw new Error("Choose a settlement index.");
    const index = p.reference === "area" ? area : number(p.system, "the system index");
    const hedged = load * share;
    const cash = hedged * (index - strike);
    const fees = hedged * fee;
    const unhedged = load * area;
    const total = unhedged - cash + fees;
    checkFinite([cash, fees, unhedged, total, total / load, area - index]);
    return {hedged, cash, fees, unhedged, total, effective: total / load, saving: unhedged - total,
      basis: area - index};
  }

  function tradeCash(direction, entry, final, volume, fee) {
    const fees = volume * fee;
    const gross = volume === 0 ? 0 : final === null ? null : direction * (final - entry) * volume;
    return {fees, gross, net: gross === null ? null : gross - fees};
  }

  function trade(p) {
    if (p.side !== "long" && p.side !== "short") throw new Error("Choose a long or short position.");
    const bid = number(p.bid, "the bid");
    const ask = number(p.ask, "the ask");
    if (ask < bid) throw new Error("The ask must equal or exceed the bid.");
    const hours = weekHours(p.week);
    const requested = positive(p.request, "the requested MW");
    const depth = number(p.depth, "the executable depth", 0);
    const filled = Math.min(requested, depth);
    const volume = filled * hours;
    const direction = p.side === "long" ? 1 : -1;
    const entry = p.side === "long" ? ask : bid;
    const fee = number(p.fee, "the round-trip costs", 0);
    const final = p.final === "" || p.final == null ? null : number(p.final, "the settlement price");
    const model = p.model === "" || p.model == null ? null : number(p.model, "the model estimate");
    const mid = bid / 2 + ask / 2;
    const {fees, gross, net} = tradeCash(direction, entry, final, volume, fee);
    const edge = model === null ? null : direction * (model - entry) - fee;
    const errors = final === null || model === null ? null :
      {model: Math.abs(model - final), midpoint: Math.abs(mid - final)};
    checkFinite([hours, volume, mid, fees, gross, net, edge,
      errors && errors.model, errors && errors.midpoint].filter(value => value !== null));
    return {hours, filled, unfilled: requested - filled, volume, entry, mid, fees, gross, net, edge, errors,
      direction, fee, final};
  }

  function returnScenario(position, capitalInput) {
    if (!position.filled) throw new Error("No fill at the entered depth.");
    const capital = positive(capitalInput, "allocated capital");
    const breakEven = position.entry + position.direction * position.fee;
    const width = Math.max(5, Math.abs(position.entry) * 0.1,
      position.final === null ? 0 : Math.abs(position.final - breakEven) * 1.15);
    const low = breakEven - width;
    const high = breakEven + width;
    function at(price, fill) {
      const cash = tradeCash(position.direction, position.entry, price, fill * position.hours, position.fee);
      const percent = (cash.net / capital) * 100;
      checkFinite([percent]);
      return percent;
    }
    const limit = Math.max(Math.abs(at(low, position.filled)), Math.abs(at(high, position.filled)));
    const current = position.net === null ? null : (position.net / capital) * 100;
    checkFinite([low, breakEven, high, limit, high-low, ...(current === null ? [] : [current])]);
    if (limit <= 0 || low >= breakEven || breakEven >= high) throw new Error("Check the price range and allocated capital.");
    return {low, breakEven, high, limit, current, at, maxFill: position.filled, final: position.final};
  }

  const tick = value => Number(value.toPrecision(4)).toString().replace("-", "−");
  function returnPlot(s) {
    const ink = "#edf1eb", dim = "#bdc9c7", grid = "#526065", coral = "#cb8b7d", mint = "#8fcabb";
    const project = (x,y,z) => [64 + 242*x + 76*y, 179 - 7*x - 66*y - 44*z];
    const coords = p => p.map(v => v.toFixed(2)).join(",");
    const segment = (p,q,color,width=1,dash="") =>
      '<line x1="' + p[0] + '" y1="' + p[1] + '" x2="' + q[0] + '" y2="' + q[1] +
      '" stroke="' + color + '" stroke-width="' + width + '"' + (dash ? ' stroke-dasharray="' + dash + '"' : '') + '/>';
    const label = (x,y,value,anchor="start",color=dim,size=12) =>
      '<text x="' + x + '" y="' + y + '" text-anchor="' + anchor + '" font-size="' + size + '" fill="' + color + '">' + value + '</text>';
    const price = x => s.low + (s.high - s.low)*x;
    const surface = (x,y) => project(x,y,s.at(price(x),y*s.maxFill)/s.limit);
    const svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 450 252" role="img" aria-labelledby="return-svg-title return-svg-desc" font-family="system-ui,sans-serif">',
      '<title id="return-svg-title">Weekly futures return scenarios</title>',
      '<desc id="return-svg-desc">Net return on allocated capital by weekly settlement price and filled megawatts. The scenario table gives the values at half and full size.</desc>',
      '<rect width="450" height="252" rx="4" fill="#1b1f20"/>'];

    // Use depth ordering and the true zero-payoff line at the fee-adjusted entry.
    for (let i=0; i<=8; i++) svg.push(segment(project(i/8,0,0),project(i/8,1,0),grid,0.7,"3 3"));
    for (let i=0; i<=4; i++) svg.push(segment(project(0,i/4,0),project(1,i/4,0),grid,0.7,"3 3"));
    for (let row=3; row>=0; row--) {
      for (let col=0; col<8; col++) {
        const x=col/8, y=row/4;
        const points=[surface(x,y),surface(x+1/8,y),surface(x+1/8,y+1/4),surface(x,y+1/4)];
        const positive=s.at(price(x+1/16),(y+1/8)*s.maxFill)>0;
        svg.push('<polygon points="' + points.map(coords).join(" ") + '" fill="' + (positive?mint:coral) +
          '" fill-opacity="' + (0.44+0.11*row) + '" stroke="#253638" stroke-width="0.8"/>');
      }
    }
    svg.push(segment(project(0.5,0,0),project(0.5,1,0),ink,1.5,"3 3"),
      segment(project(0,0,-1),project(0,0,1),dim), segment(project(0,0,0),project(1,0,0),dim),
      segment(project(1,0,0),project(1,1,0),dim), label(16,24,"Net return (%)","start",ink,14));
    for (const z of [-1,0,1]) {
      const [x,y]=project(0,0,z);
      svg.push(segment([x-3,y],[x,y],dim),label(x-7,y+4,tick(z*s.limit),"end"));
    }
    for (const u of [0,0.5,1]) {
      const [x,y]=project(u,0,0);
      svg.push(segment([x,y],[x,y+4],dim),label(u === 0 ? x+5 : x,y+19,tick(price(u)),u === 0 ? "start" : "middle"));
    }
    svg.push(label(187,237,"Settlement (EUR/MWh)","middle",ink,14),label(434,47,"Filled MW","end",ink,14));
    for (const v of [0,0.5,1]) {
      const [x,y]=project(1,v,0);
      svg.push(segment([x,y],[x+3,y+2],dim),label(x+8,y+7,tick(v*s.maxFill)));
    }
    if (s.current !== null) {
      const [x,y]=project((s.final-s.low)/(s.high-s.low),1,s.current/s.limit);
      svg.push('<circle cx="' + x + '" cy="' + y + '" r="4.7" fill="#fff" stroke="#192020" stroke-width="2"/>');
    }
    svg.push("</svg>");
    return svg.join("");
  }

  function draw(node, title, rows, note, primaryCount = rows.length) {
    const expanded = Boolean(node.querySelector("details[open]"));
    node.replaceChildren();
    const heading = document.createElement("h3");
    heading.textContent = title;
    node.append(heading);
    function pairList(items) {
      const list = document.createElement("dl");
      for (const [label, value] of items) {
        const row = document.createElement("div");
        row.className = "pair";
        const term = document.createElement("dt");
        const description = document.createElement("dd");
        term.textContent = label;
        description.textContent = value;
        row.append(term, description);
        list.append(row);
      }
      return list;
    }
    if (rows.length) node.append(pairList(rows.slice(0, primaryCount)));
    let noteParent = node;
    if (rows.length > primaryCount) {
      const details = document.createElement("details");
      details.className = "inline-note calculation-breakdown";
      details.open = expanded;
      const summary = document.createElement("summary");
      summary.textContent = "Cost breakdown";
      details.append(summary, pairList(rows.slice(primaryCount)));
      node.append(details);
      noteParent = details;
    }
    if (note) {
      const foot = document.createElement("p");
      foot.className = "footnote rule";
      foot.textContent = note;
      noteParent.append(foot);
    }
  }

  function formatted(value, places = 2) {
    // Avoid displaying a negative sign on values that round to zero.
    const rounded = value === 0 || Math.abs(value) < 0.5 * Math.pow(10, -places) ? 0 : value;
    return rounded.toLocaleString("en-GB", {minimumFractionDigits: places, maximumFractionDigits: places});
  }

  function initialize() {
    const page = document.getElementById("page-data");
    if (!page || !document.getElementById("household-form")) return;
    const curves = JSON.parse(page.textContent).charging || {};
    const control = id => document.getElementById(id);
    const value = id => control(id).value;
    const withUnit = (v, unit, places = 2) => formatted(v, places) + " " + unit;
    const timeText = epoch => {
      const nearestSecond = Math.round(epoch);
      const formatter = nearestSecond % 60 === 0 ? clock : preciseClock;
      return formatter.format(new Date(nearestSecond * 1000));
    };
    const titles = {auction: "Direct day-ahead auction curve",
      settled: "Historical spot reference reconstructed from eSett settlement data"};

    function options(select, entries, selected) {
      select.replaceChildren();
      for (const [v, label] of entries) select.add(new Option(label, String(v)));
      if (entries.some(([v]) => String(v) === String(selected))) select.value = String(selected);
    }
    function setDates() {
      const dates = Object.keys(curves[value("charge-zone")] || {}).sort().reverse();
      options(control("charge-day"), dates.map(d => [d, dayLabel.format(marketDay(d))]), value("charge-day"));
    }
    function setWindow() {
      const source = (curves[value("charge-zone")] || {})[value("charge-day")];
      if (!source || !source.rows.length) {
        options(control("charge-from"), [], "");
        options(control("charge-to"), [], "");
        return;
      }
      const end = validateCurve(source.rows, value("charge-day"));
      const starts = source.rows.map(row => [row[0], timeText(row[0])]);
      const ends = source.rows.map(row => [row[0] + row[2], timeText(row[0] + row[2])]);
      options(control("charge-from"), starts, starts[0][0]);
      options(control("charge-to"), ends, end);
    }
    function setEnabled(id, enabled) {
      const field = control(id);
      field.disabled = !enabled;
      field.closest("label").hidden = !enabled;
    }
    function setTariff() {
      const basis = value("charge-basis");
      setEnabled("charge-fx", basis !== "fixed");
      setEnabled("charge-vat", basis === "retail");
      setEnabled("charge-extra", basis === "retail");
      setEnabled("charge-fixed", basis === "fixed");
    }
    function sessionTime(start, end) {
      const first = new Date(start * 1000), last = new Date(end * 1000);
      const part = (date, kind) => clock.formatToParts(date).find(p => p.type === kind)?.value;
      if (["month", "day", "timeZoneName"].some(kind => part(first, kind) !== part(last, kind)) || end % 60 !== 0) {
        return timeText(start) + " to " + timeText(end);
      }
      return part(first, "hour") + ":" + part(first, "minute") + " to " +
             part(last, "hour") + ":" + part(last, "minute") + " Oslo time";
    }
    function chargeResult() {
      const day = value("charge-day");
      const zone = value("charge-zone");
      const source = (curves[zone] || {})[day];
      if (!source) throw new Error("Choose an area and day with a complete set of delivery prices.");
      const params = {day, basis: value("charge-basis"), kWh: value("charge-kwh"), kW: value("charge-kw"),
        fx: value("charge-fx"), vat: value("charge-vat"), extra: value("charge-extra"), flat: value("charge-fixed"),
        from: value("charge-from"), to: value("charge-to")};
      const r = charging(source.rows, params);
      const basis = {spot: "Auction energy only", retail: "Spot plus retail charges", fixed: "Fixed marginal rate"};
      const attribution = titles[source.source] || source.source;
      draw(control("household-result"), withUnit(r.bestCost, "NOK"), [
        ["Best hours", sessionTime(r.start, r.end)],
        ["Saved vs earliest start", withUnit(r.savings, "NOK")],
        ["Earliest start", withUnit(r.firstCost, "NOK")],
        ["Energy and duration", withUnit(r.kWh, "kWh") + " · " + withUnit(r.durationHours, "h")],
        ["Effective rate", withUnit(r.rate, "NOK/kWh", 3)],
        ["Price series", zone + " · " + attribution],
        ["Delivery day", withUnit(r.dayHours, "hours", 0)]
      ], basis[params.basis] + ". Savings use the earliest start within your available hours.", 2);
      const label = control("household-result").parentElement.querySelector("h2");
      label.textContent = params.basis === "spot" ? "Estimated energy cost · spot only" : "Estimated energy cost";
    }
    function companyResult() {
      const r = business({load: value("hedge-load"), share: value("hedge-share"), area: value("hedge-area"),
        strike: value("hedge-strike"), reference: value("hedge-reference"), system: value("hedge-system"),
        fee: value("hedge-fee")});
      draw(control("company-result"), withUnit(r.total, "EUR"), [
        ["Physical energy bill without hedge", withUnit(r.unhedged, "EUR")],
        ["Volume hedged", withUnit(r.hedged, "MWh")], ["Hedge cash receipt", withUnit(r.cash, "EUR")],
        ["Hedge fee", withUnit(r.fees, "EUR")], ["Effective price", withUnit(r.effective, "EUR/MWh")],
        ["Savings against buying at spot", withUnit(r.saving, "EUR")],
        ["NO2 minus hedge index", withUnit(r.basis, "EUR/MWh")]
      ], "Cash receipt equals hedged MWh multiplied by settlement index less fixed price. A negative receipt increases the buyer’s cost.", 3);
    }
    function clearReturn(message) {
      control("trade-return-summary").textContent = message;
      control("trade-return-figure").hidden = true;
      control("trade-return-values").hidden = true;
      control("trade-return-plot").replaceChildren();
      control("trade-return-body").replaceChildren();
    }
    function showReturn(position) {
      try {
        const scenario = returnScenario(position, value("trade-capital"));
        const percent = v => (v > 0 ? "+" : "") + formatted(v, v && Math.abs(v)<0.01 ? 5 : 2) + "%";
        const inputNumber = v => v.toLocaleString("en-GB", {maximumSignificantDigits:12});
        control("trade-return-plot").innerHTML = returnPlot(scenario);
        control("trade-return-head").innerHTML = '<tr><th scope="col">Settlement · EUR/MWh</th><th scope="col">' +
          inputNumber(scenario.maxFill/2) + ' MW</th><th scope="col">' + inputNumber(scenario.maxFill) + " MW</th></tr>";
        const levels = [scenario.low, scenario.breakEven, scenario.high];
        if (scenario.final !== null) levels.push(scenario.final);
        control("trade-return-body").innerHTML = [...new Set(levels)].sort((a,b) => a-b).map(price =>
          '<tr><th scope="row">' + inputNumber(price) + "</th><td>" + percent(scenario.at(price,scenario.maxFill/2)) +
          "</td><td>" + percent(scenario.at(price,scenario.maxFill)) + "</td></tr>").join("");
        control("trade-return-figure").hidden = false;
        control("trade-return-values").hidden = false;
        control("trade-return-summary").textContent = scenario.current === null ?
          "Enter a settlement price to mark your scenario." :
          "White dot · " + percent(scenario.current) + " at " + inputNumber(scenario.final) + " EUR/MWh and " +
          inputNumber(scenario.maxFill) + " MW.";
      } catch (error) {
        clearReturn(error.message);
      }
    }
    function tradeResult() {
      const r = trade({side: value("trade-side"), week: value("trade-week"), bid: value("trade-bid"), ask: value("trade-ask"),
        request: value("trade-request"), depth: value("trade-depth"), fee: value("trade-fee"),
        final: value("trade-final"), model: value("trade-model")});
      const rows = [
        ["Assumed entry price", withUnit(r.entry, "EUR/MWh")], ["Quote midpoint", withUnit(r.mid, "EUR/MWh")],
        ["Assumed fill / unfilled", withUnit(r.filled, "MW") + " / " + withUnit(r.unfilled, "MW")],
        ["Delivery volume", withUnit(r.volume, "MWh") + " · " + withUnit(r.hours, "hours", 0)],
        ["Gross paper outcome", r.gross === null ? "Awaiting settlement input" : withUnit(r.gross, "EUR")],
        ["Round-trip costs on filled volume", withUnit(r.fees, "EUR")]
      ];
      if (r.edge !== null) rows.push(["Model edge at entry after costs", withUnit(r.edge, "EUR/MWh")]);
      if (r.errors) {
        rows.push(["Absolute error · model / midpoint", formatted(r.errors.model) + " / " + withUnit(r.errors.midpoint, "EUR/MWh")]);
        const delta = r.errors.midpoint - r.errors.model;
        const outcome = Math.abs(delta) < 0.00000001 ? "Equal errors" :
          (delta > 0 ? "Model closer by " : "Midpoint closer by ") + withUnit(Math.abs(delta), "EUR/MWh");
        rows.push(["Scenario comparison", outcome]);
      }
      let heading = r.net === null ? "Settlement pending" : withUnit(r.net, "EUR") + " net";
      if (r.filled === 0) heading = "No fill · 0 EUR";
      draw(control("trader-result"), heading, rows,
        "This hypothetical cash outcome uses your quantity, available depth, entry touch, final price and costs. All figures are hypothetical.", 3);
      showReturn(r);
    }

    function bind(slug, calculate, onChange) {
      const form = control(slug + "-form");
      const render = () => {
        try { calculate(); return true; }
        catch (error) {
          draw(control(slug + "-result"), "Check the inputs", [], error.message);
          if (slug === "trader") clearReturn("Check the position inputs to view the return.");
        }
      };
      form.addEventListener("submit", event => {
        event.preventDefault();
        if (render()) document.dispatchEvent(new CustomEvent("teralab:calculated", {detail: slug}));
      });
      form.addEventListener("input", event => {
        if (event.target.tagName === "INPUT" && event.target.type !== "date") render();
      });
      form.addEventListener("change", event => {
        try {
          if (onChange) onChange(event.target.id);
          render();
        } catch (error) { draw(control(slug + "-result"), "Check the inputs", [], error.message); }
      });
      render();
      return render;
    }
    setDates();
    setTariff();
    try { setWindow(); } catch (_) { /* The result panel explains an incomplete curve. */ }
    setEnabled("hedge-system", value("hedge-reference") === "system");
    bind("household", chargeResult, id => {
      if (id === "charge-zone") setDates();
      if (id === "charge-zone" || id === "charge-day") setWindow();
      if (id === "charge-basis") setTariff();
    });
    bind("company", companyResult, () => setEnabled("hedge-system", value("hedge-reference") === "system"));
    const refreshTrade = bind("trader", tradeResult);
    control("trade-capital").addEventListener("input", refreshTrade);
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = {charging, business, trade, weekHours, osloMidnight, marketDay, validateCurve, returnScenario, returnPlot};
  }
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", initialize);
    else initialize();
  }
})();
