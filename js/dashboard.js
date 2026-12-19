/* Smart LiPo Charging & Monitoring Dashboard — Real-Time Client */
(() => {
  "use strict";

  const SAFETY_CHECKS = [
    { code: "OVERVOLTAGE", label: "Overvoltage (>12.65V / >4.22V)" },
    { code: "UNDERVOLTAGE", label: "Undervoltage (<9.00V / <3.00V)" },
    { code: "OVERCURRENT", label: "Excessive Current (>3.00A)" },
    { code: "HIGH_TEMP", label: "High Temperature (>=45°C)" },
    { code: "CELL_IMBALANCE", label: "Cell Imbalance (>=0.05V)" },
    { code: "REVERSE_POLARITY", label: "Reverse Polarity" },
    { code: "SMPS_FAILURE", label: "SMPS Failure (<10.5V / >13.8V)" },
  ];

  const MAX_POINTS = 60;
  const chartLabels = [];

  function makeLineChart(canvasId, datasets) {
    const ctx = document.getElementById(canvasId).getContext("2d");
    return new Chart(ctx, {
      type: "line",
      data: { labels: chartLabels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        plugins: { legend: { labels: { color: "#94a3b8", font: { size: 11 } } } },
        scales: {
          x: { ticks: { color: "#64748b", maxTicksLimit: 8 }, grid: { color: "#1a2a47" } },
          y: { ticks: { color: "#94a3b8" }, grid: { color: "#1a2a47" } },
        },
      },
    });
  }

  const charts = {
    voltage: makeLineChart("chartVoltage", [
      { label: "Pack Voltage (V)", data: [], borderColor: "#22d3ee", tension: 0.25, pointRadius: 1 },
    ]),
    current: makeLineChart("chartCurrent", [
      { label: "Charging Current (A)", data: [], borderColor: "#3b82f6", tension: 0.25, pointRadius: 1 },
    ]),
    cells: makeLineChart("chartCells", [
      { label: "Cell 1 (V)", data: [], borderColor: "#22d3ee", tension: 0.25, pointRadius: 1 },
      { label: "Cell 2 (V)", data: [], borderColor: "#22c55e", tension: 0.25, pointRadius: 1 },
      { label: "Cell 3 (V)", data: [], borderColor: "#f59e0b", tension: 0.25, pointRadius: 1 },
    ]),
    temp: makeLineChart("chartTemp", [
      { label: "Battery Temp (°C)", data: [], borderColor: "#f59e0b", tension: 0.25, pointRadius: 1 },
    ]),
    power: makeLineChart("chartPower", [
      { label: "Charging Power (W)", data: [], borderColor: "#22c55e", tension: 0.25, pointRadius: 1 },
    ]),
  };

  const els = {
    portSelect: document.getElementById("portSelect"),
    refreshPortsBtn: document.getElementById("refreshPortsBtn"),
    connectPortBtn: document.getElementById("connectPortBtn"),
    connPill: document.getElementById("connPill"),
    connText: document.getElementById("connText"),

    procPhase: document.getElementById("procPhase"),
    procCompletion: document.getElementById("procCompletion"),
    procProgress: document.getElementById("procProgress"),
    procProgressBar: document.getElementById("procProgressBar"),
    procElapsed: document.getElementById("procElapsed"),

    smpsStatusBadge: document.getElementById("smpsStatusBadge"),
    smpsVoltage: document.getElementById("smpsVoltage"),
    smpsCurrent: document.getElementById("smpsCurrent"),
    smpsPower: document.getElementById("smpsPower"),
    chargerInputV: document.getElementById("chargerInputV"),

    battStatusBadge: document.getElementById("battStatusBadge"),
    battVoltage: document.getElementById("battVoltage"),
    battCurrent: document.getElementById("battCurrent"),
    battPower: document.getElementById("battPower"),
    battMah: document.getElementById("battMah"),
    battSoc: document.getElementById("battSoc"),
    battTemp: document.getElementById("battTemp"),

    balanceBadge: document.getElementById("balanceBadge"),
    cell1V: document.getElementById("cell1V"),
    cell2V: document.getElementById("cell2V"),
    cell3V: document.getElementById("cell3V"),
    cellDiffV: document.getElementById("cellDiffV"),
    balanceCond: document.getElementById("balanceCond"),

    safetyOverallBadge: document.getElementById("safetyOverallBadge"),
    safetyGrid: document.getElementById("safetyGrid"),
    historyBody: document.getElementById("historyBody"),
  };

  function fmt(val, unit, dec = 2) {
    return val != null ? `${Number(val).toFixed(dec)} ${unit}` : "--";
  }

  function fmtElapsed(sec) {
    const s = Number(sec || 0);
    const h = String(Math.floor(s / 3600)).padStart(2, "0");
    const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
    const r = String(s % 60).padStart(2, "0");
    return `${h}:${m}:${r}`;
  }

  function renderSafety(alerts, isLive) {
    if (!isLive) {
      els.safetyOverallBadge.textContent = "STANDBY";
      els.safetyOverallBadge.className = "badge badge-neutral";
      els.safetyGrid.innerHTML = SAFETY_CHECKS.map((chk) => `
        <div class="safety-tile">
          <span class="tile-label">${chk.label}</span>
          <span class="mono">DISCONNECTED</span>
        </div>
      `).join("");
      return;
    }

    const alertMap = new Map((alerts || []).map((a) => [a.code, a]));
    const hasFault = (alerts || []).some((a) => a.level === "FAULT");
    const hasWarn = (alerts || []).some((a) => a.level === "WARNING");
    els.safetyOverallBadge.textContent = hasFault ? "FAULT ACTIVE" : (hasWarn ? "WARNING" : "ALL CLEAR");
    els.safetyOverallBadge.className = `badge ${hasFault ? "badge-red" : (hasWarn ? "badge-orange" : "badge-green")}`;

    els.safetyGrid.innerHTML = SAFETY_CHECKS.map((chk) => {
      const hit = alertMap.get(chk.code);
      const cls = hit ? (hit.level === "FAULT" ? "is-fault" : "is-warn") : "is-ok";
      const txt = hit ? `${hit.level}: ${hit.message}` : "NORMAL";
      return `
        <div class="safety-tile ${cls}">
          <span class="tile-label">${chk.label}</span>
          <span class="mono">${txt}</span>
        </div>
      `;
    }).join("");
  }

  function renderDisconnected() {
    els.connPill.dataset.state = "disconnected";
    els.connText.textContent = "DISCONNECTED";
    els.procPhase.textContent = "--";
    els.procCompletion.textContent = "DISCONNECTED";
    els.procProgress.textContent = "--";
    els.procProgressBar.style.width = "0%";
    els.smpsStatusBadge.textContent = "DISCONNECTED";
    els.smpsStatusBadge.className = "badge badge-neutral";
    els.battStatusBadge.textContent = "NO DATA";
    els.battStatusBadge.className = "badge badge-neutral";
    els.balanceBadge.textContent = "UNAVAILABLE";
    els.balanceBadge.className = "badge badge-neutral";
    renderSafety([], false);
  }

  function renderTelemetry(rec) {
    if (!rec) {
      renderDisconnected();
      return;
    }
    els.connPill.dataset.state = "live";
    els.connText.textContent = `LIVE · ${rec.port}`;

    els.procPhase.textContent = rec.phase || "--";
    els.procCompletion.textContent = rec.completion || "--";
    els.procProgress.textContent = rec.progress_pct != null ? `${rec.progress_pct}%` : "--";
    els.procProgressBar.style.width = `${rec.progress_pct ?? 0}%`;
    els.procElapsed.textContent = fmtElapsed(rec.elapsed_seconds);

    els.smpsVoltage.textContent = fmt(rec.smps_voltage_v, "V");
    els.smpsCurrent.textContent = fmt(rec.smps_current_a, "A");
    els.smpsPower.textContent = fmt(rec.input_power_w, "W");
    els.chargerInputV.textContent = fmt(rec.charger_input_v, "V");
    els.smpsStatusBadge.textContent = rec.smps_status || "NO DATA";
    els.smpsStatusBadge.className = `badge ${rec.smps_status === "NORMAL" ? "badge-green" : "badge-red"}`;

    els.battVoltage.textContent = fmt(rec.battery_voltage_v, "V");
    els.battCurrent.textContent = fmt(rec.battery_current_a, "A");
    els.battPower.textContent = fmt(rec.charging_power_w, "W");
    els.battMah.textContent = fmt(rec.charged_mah, "mAh", 1);
    els.battSoc.textContent = rec.soc_estimated_pct != null ? `${rec.soc_estimated_pct}%` : "--";
    els.battTemp.textContent = fmt(rec.temp_c, "°C", 1);
    els.battStatusBadge.textContent = "LIVE";
    els.battStatusBadge.className = "badge badge-green";

    els.cell1V.textContent = fmt(rec.cell1_v, "V", 3);
    els.cell2V.textContent = fmt(rec.cell2_v, "V", 3);
    els.cell3V.textContent = fmt(rec.cell3_v, "V", 3);
    els.cellDiffV.textContent = fmt(rec.cell_diff_v, "V", 3);
    els.balanceCond.textContent = rec.balancing_condition || "--";
    els.balanceBadge.textContent = rec.balancing_condition || "UNAVAILABLE";
    els.balanceBadge.className = `badge ${rec.balancing_condition === "IMBALANCED" ? "badge-orange" : "badge-green"}`;

    renderSafety(rec.alerts, true);

    // Push to live graphs
    const lbl = (rec.timestamp || "").split(" ")[1] || rec.timestamp;
    chartLabels.push(lbl);
    charts.voltage.data.datasets[0].data.push(rec.battery_voltage_v);
    charts.current.data.datasets[0].data.push(rec.battery_current_a);
    charts.cells.data.datasets[0].data.push(rec.cell1_v);
    charts.cells.data.datasets[1].data.push(rec.cell2_v);
    charts.cells.data.datasets[2].data.push(rec.cell3_v);
    charts.temp.data.datasets[0].data.push(rec.temp_c);
    charts.power.data.datasets[0].data.push(rec.charging_power_w);

    if (chartLabels.length > MAX_POINTS) {
      chartLabels.shift();
      Object.values(charts).forEach((ch) => ch.data.datasets.forEach((ds) => ds.data.shift()));
    }
    Object.values(charts).forEach((ch) => ch.update());
  }

  async function refreshPorts() {
    try {
      const res = await fetch("/api/ports");
      const data = await res.json();
      const current = els.portSelect.value;
      els.portSelect.innerHTML = `<option value="AUTO">AUTO DETECT COM PORT</option>` +
        (data.ports || []).map((p) => `<option value="${p.device}">${p.device} — ${p.description}</option>`).join("");
      if (current) els.portSelect.value = current;
    } catch (_) {}
  }

  async function refreshHistory() {
    try {
      const res = await fetch("/api/history?limit=30");
      const data = await res.json();
      const rows = data.history || [];
      if (!rows.length) return;
      els.historyBody.innerHTML = rows.map((r) => `
        <tr>
          <td class="mono">${r.timestamp}</td>
          <td class="mono">${fmt(r.smps_voltage_v, "V")}</td>
          <td class="mono cyan">${fmt(r.battery_voltage_v, "V")}</td>
          <td class="mono">${fmt(r.battery_current_a, "A")}</td>
          <td class="mono">${fmt(r.charging_power_w, "W")}</td>
          <td class="mono">${fmt(r.charged_mah, "mAh", 1)}</td>
          <td class="mono">${fmt(r.temp_c, "°C", 1)}</td>
          <td class="mono">${r.cell1_v ?? "--"} / ${r.cell2_v ?? "--"} / ${r.cell3_v ?? "--"}</td>
          <td>${r.phase || "--"}</td>
          <td class="mono">${r.faults || "NONE"}</td>
        </tr>
      `).join("");
    } catch (_) {}
  }

  els.refreshPortsBtn.addEventListener("click", refreshPorts);
  els.connectPortBtn.addEventListener("click", async () => {
    await fetch("/api/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ port: els.portSelect.value }),
    });
  });

  const isStaticHost =
    window.location.hostname.endsWith("github.io") ||
    window.location.protocol === "file:";

  if (!isStaticHost) {
    const s = document.createElement("script");
    s.src = "/socket.io/socket.io.js";
    s.onload = () => {
      if (typeof window.io !== "function") return;
      const socket = window.io();
      socket.on("telemetry", (rec) => {
        renderTelemetry(rec);
        refreshHistory();
      });
      socket.on("connection_status", (st) => {
        if (st.connection_status === "DISCONNECTED") renderDisconnected();
      });
    };
    document.body.appendChild(s);
  }

  renderDisconnected();
  if (!isStaticHost) {
    refreshPorts();
    refreshHistory();
    fetch("/api/state").then((r) => r.json()).then((d) => {
      if (d.connection_status === "LIVE" && d.latest) renderTelemetry(d.latest);
    }).catch(() => {});
  }
})();
