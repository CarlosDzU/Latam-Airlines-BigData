(() => {
  "use strict";

  const state = {
    config: { apiBase: "", refreshSeconds: 300 },
    snapshot: null,
    online: false,
    timer: null,
  };

  const el = (id) => document.getElementById(id);
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;",
  })[char]);

  function installChrome() {
    const top = document.querySelector(".top");
    const existingPill = top.querySelector(".pill");
    if (existingPill) existingPill.innerHTML = '<span class="dot"></span> PLATAFORMA ACADÉMICA';
    const cluster = document.createElement("div");
    cluster.className = "status-cluster";
    cluster.innerHTML = `
      <span id="apiStatus" class="live-status">
        <span class="status-dot"></span><span id="apiStatusText">COMPROBANDO AWS</span>
      </span>
      <button id="refreshLive" class="refresh-btn" title="Actualizar datos" aria-label="Actualizar datos">↻</button>`;
    if (existingPill) cluster.append(existingPill);
    top.append(cluster);

    const notice = document.querySelector(".notice span");
    if (notice) {
      notice.textContent = "Plataforma académica con evidencia reproducible. Los indicadores históricos proceden del pipeline; el estado AWS y el METAR se verifican al actualizar.";
    }
    const footerMode = document.querySelector(".foot span");
    if (footerMode) footerMode.textContent = "Integración AWS configurable";
    const source = document.querySelector(".source");
    if (source) {
      source.lastChild.textContent = ". Aplicación académica no oficial de LATAM Airlines.";
    }
    const platformAction = document.querySelector("#platform .action");
    if (platformAction) {
      platformAction.textContent = "La interfaz usa evidencia versionada como respaldo y, cuando el API está configurado, verifica AWS y consulta las capas de consumo sin exponer credenciales en el navegador.";
    }

    const nav = document.querySelector(".nav");
    const button = document.createElement("button");
    button.dataset.page = "live";
    button.innerHTML = '<span class="sym">◌</span> Operación en vivo';
    nav.insertBefore(button, nav.firstChild);
    button.addEventListener("click", () => window.go("live"));

    window.names.live = "Operación en vivo";
    const workspace = document.querySelector(".workspace");
    const sourceBlock = workspace.querySelector(".source");
    const section = document.createElement("section");
    section.id = "live";
    section.className = "panel";
    section.innerHTML = `
      <div class="live-hero">
        <div class="eyebrow" style="color:#cfc8ff">ESTADO OPERACIONAL · ACTUALIZACIÓN BAJO DEMANDA</div>
        <h1>Operación en vivo</h1>
        <p>Condiciones meteorológicas actuales de los hubs y estado de la plataforma. Las predicciones de vuelos se publican únicamente cuando existe un itinerario operativo válido y todas las variables T−2 h.</p>
        <div id="liveFreshness" class="freshness" style="color:#d8dbef">Esperando actualización…</div>
      </div>
      <div class="grid kpis" id="liveKpis"></div>
      <div class="card" style="margin-bottom:16px">
        <div class="sectionhead">
          <div><h2>Consulta del modelo definitivo</h2><p class="muted">Predicciones reales publicadas por el Random Forest del notebook 12.</p></div>
          <span class="tag neutral">Athena · fact_vuelo</span>
        </div>
        <div class="prediction-controls">
          <label>Fecha histórica<input id="predictionDate" type="date" min="2023-01-01" max="2025-12-31" value="2025-01-30"></label>
          <label>Aeropuerto<select id="predictionOrigin"><option value="SBGR">SBGR · Guarulhos</option><option value="SBSP">SBSP · Congonhas</option></select></label>
          <label>Nivel<select id="predictionLevel"><option value="all">Todos</option><option value="ambar">Ámbar</option><option value="rojo">Rojo</option><option value="verde">Verde</option></select></label>
          <button id="queryPredictions" class="btn">Consultar predicciones</button>
        </div>
        <div id="predictionResult" class="tablewrap"><div class="action">Conecta el API AWS para consultar las salidas individuales procesadas por el modelo definitivo.</div></div>
      </div>
      <div class="card">
        <div class="sectionhead">
          <div><h2>METAR actual de hubs</h2><p class="muted">Última observación disponible en IEM. No es una predicción de demora.</p></div>
          <span id="weatherSource" class="tag neutral">IEM</span>
        </div>
        <div id="weatherGrid" class="airport-grid">
          <div class="card skeleton"></div><div class="card skeleton"></div>
        </div>
        <div class="scope-warning"><strong>Alcance verificable:</strong> ANAC VRA publica datos mensuales y no ofrece el estado actual de cada vuelo. Sin un feed operativo de LATAM o proveedor aeronáutico, asignar alertas a vuelos presentes sería inventar información. La aplicación mantiene disponibles las alertas históricas y muestra meteorología real por separado.</div>
      </div>
      <div class="grid equal" style="margin-top:16px">
        <div class="card"><h2>Modelo operativo</h2><div id="operationalModel"></div></div>
        <div class="card"><h2>Disponibilidad de componentes</h2><div id="componentHealth" class="statuslist" style="margin-top:14px"></div></div>
      </div>`;
    workspace.insertBefore(section, sourceBlock);

    document.querySelectorAll(".nav button").forEach((item) => {
      if (!item.dataset.enhanced) {
        item.dataset.enhanced = "true";
        item.addEventListener("click", () => window.go(item.dataset.page));
      }
    });
    el("refreshLive").addEventListener("click", refresh);
    el("queryPredictions").addEventListener("click", queryPredictions);
  }

  async function fetchJson(url, timeout = 12000) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(url, { signal: controller.signal, headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return await response.json();
    } finally {
      clearTimeout(timeoutId);
    }
  }

  function setStatus(online, label) {
    state.online = online;
    const status = el("apiStatus");
    status.classList.toggle("online", online);
    status.classList.toggle("offline", !online);
    el("apiStatusText").textContent = label;
  }

  function renderSnapshot() {
    const snapshot = state.snapshot;
    if (!snapshot) return;
    const model = snapshot.models.operational;
    el("operationalModel").innerHTML = `
      <div class="metric-row"><span class="muted">Versión</span><strong>${escapeHtml(model.version)}</strong></div>
      <div class="metric-row"><span class="muted">Algoritmo</span><strong>${escapeHtml(model.algorithm)}</strong></div>
      <div class="metric-row"><span class="muted">AUC-PR ámbar</span><strong>${Number(model.amber.auc_pr).toFixed(3)}</strong></div>
      <div class="metric-row"><span class="muted">Umbral</span><strong>${Number(model.amber.threshold).toFixed(3)}</strong></div>
      <div class="action">Este es el modelo definitivo publicado por el notebook 12. El finalista experimental se conserva como candidato y no se presenta como desplegado.</div>`;
  }

  function renderWeather(items, source = "IEM en vivo") {
    el("weatherSource").textContent = source;
    if (!items?.length) {
      el("weatherGrid").innerHTML = '<div class="action">No se pudo recuperar el METAR actual. Los módulos históricos siguen disponibles.</div>';
      return;
    }
    el("weatherGrid").innerHTML = items.map((item) => `
      <article class="card weather-card">
        <div>
          <div class="eyebrow">${escapeHtml(item.airport)} · ${escapeHtml(item.name || "Hub")}</div>
          <div class="weather-main">${item.temperature_c == null ? "N/D" : `${Number(item.temperature_c).toFixed(1)} °C`}</div>
          <div class="weather-meta">
            <span>Viento <strong>${item.wind_kt == null ? "N/D" : `${item.wind_kt} kt`}</strong></span>
            <span>Visibilidad <strong>${item.visibility_m == null ? "N/D" : `${Math.round(item.visibility_m / 100) / 10} km`}</strong></span>
            <span>Observación <strong>${escapeHtml(item.observed_at || "N/D")}</strong></span>
          </div>
          <p class="smalltext" style="margin-top:10px">${escapeHtml(item.raw || "METAR no disponible")}</p>
        </div>
        <span class="weather-category ${escapeHtml(item.category || "")}">${escapeHtml(item.category || "N/D")}</span>
      </article>`).join("");
  }

  function renderHealth(health, isApi) {
    const components = health?.components || {};
    const statusRows = [
      ["Aplicación web", true],
      ["Evidencia histórica", Boolean(state.snapshot)],
      ["API AWS", isApi],
      ["Athena / Gold", Boolean(components.athena)],
      ["METAR actual", Boolean(components.metar)],
      ["Feed de vuelos actual", Boolean(components.live_flights)],
    ];
    el("componentHealth").innerHTML = statusRows.map(([name, ok]) => `
      <div class="statusbox"><span>${name}</span><span class="tag ${ok ? "" : "warn"}">${ok ? "Disponible" : "No conectado"}</span></div>`).join("");
    el("liveKpis").innerHTML =
      window.kpi("Fuente histórica", state.snapshot ? "Lista" : "Error", "Evidencia versionada", "▥", state.snapshot ? "green" : "pink") +
      window.kpi("API AWS", isApi ? "En línea" : "Sin conexión", isApi ? "Respuesta verificada" : "Modo degradado", "◇", isApi ? "green" : "amber") +
      window.kpi("Modelo publicado", "RF", "Ámbar y roja", "↗", "green") +
      window.kpi("Vuelos actuales", components.live_flights ? "Conectados" : "No disponibles", "Requiere feed operativo", "✈", components.live_flights ? "green" : "amber");
  }

  async function queryPredictions() {
    const result = el("predictionResult");
    if (!state.config.apiBase) {
      result.innerHTML = '<div class="scope-warning">La interfaz está lista, pero la consulta individual necesita que el API Lambda se publique y que APP_API_BASE se configure en Amplify.</div>';
      return;
    }
    const button = el("queryPredictions");
    button.disabled = true;
    button.textContent = "Consultando…";
    const params = new URLSearchParams({
      date: el("predictionDate").value,
      origin: el("predictionOrigin").value,
      level: el("predictionLevel").value,
    });
    try {
      const payload = await fetchJson(`${state.config.apiBase.replace(/\/$/, "")}/predictions?${params}`);
      const items = payload.items || [];
      if (!items.length) {
        result.innerHTML = '<div class="action">No hay predicciones para los filtros seleccionados.</div>';
        return;
      }
      result.innerHTML = `<table><thead><tr><th>Vuelo</th><th>Ruta</th><th>Salida UTC</th><th>Nivel</th><th class="num">P(≥15 min)</th><th class="num">P(≥60 min)</th><th class="num">Demora real</th><th>Modelo</th></tr></thead><tbody>${items.map((row) => `
        <tr>
          <td>${escapeHtml(row.numero_vuelo)}</td>
          <td>${escapeHtml(row.origen)} → ${escapeHtml(row.destino)}</td>
          <td>${escapeHtml(row.salida_prog_utc)}</td>
          <td><span class="tag ${row.nivel_alerta === "verde" ? "" : "warn"}">${escapeHtml(row.nivel_alerta)}</span></td>
          <td class="num">${(Number(row.prob_demora15) * 100).toFixed(1)}%</td>
          <td class="num">${(Number(row.prob_demora60) * 100).toFixed(1)}%</td>
          <td class="num">${row.demora_salida_min == null ? "N/D" : `${Number(row.demora_salida_min).toFixed(0)} min`}</td>
          <td>${escapeHtml(row.version_modelo)}</td>
        </tr>`).join("")}</tbody></table>
        <p class="freshness">${items.length} resultados · salida histórica procesada · no es inferencia de un vuelo actual</p>`;
    } catch (error) {
      result.innerHTML = `<div class="scope-warning">No se pudo consultar Athena: ${escapeHtml(error.message)}</div>`;
    } finally {
      button.disabled = false;
      button.textContent = "Consultar predicciones";
    }
  }

  async function refresh() {
    const button = el("refreshLive");
    button.classList.add("loading");
    button.disabled = true;
    let health = null;
    let weather = null;
    let apiOnline = false;
    try {
      state.snapshot = await fetchJson("data/snapshot.json");
      renderSnapshot();
      if (state.config.apiBase) {
        const base = state.config.apiBase.replace(/\/$/, "");
        [health, weather] = await Promise.all([
          fetchJson(`${base}/health`),
          fetchJson(`${base}/weather?airports=SBGR,SBSP`),
        ]);
        apiOnline = health?.status === "ok";
        if (health?.components) health.components.metar = Boolean(weather?.items?.length);
      }
    } catch (error) {
      console.warn("Actualización parcial:", error);
    }

    if (apiOnline) {
      setStatus(true, "AWS CONECTADO");
      renderWeather(weather?.items, "IEM · consulta en vivo");
    } else {
      setStatus(false, "HISTÓRICO · SIN API");
      renderWeather(state.snapshot?.weather_demo || [], "Evidencia histórica");
    }
    renderHealth(health, apiOnline);
    const now = new Date();
    el("liveFreshness").textContent = `Última comprobación: ${now.toLocaleString("es-PE")} · ${apiOnline ? "servicios consultados en vivo" : "modo histórico reproducible"}`;
    button.classList.remove("loading");
    button.disabled = false;
  }

  async function init() {
    installChrome();
    try {
      state.config = { ...state.config, ...(await fetchJson("config.json", 3000)) };
    } catch (_) {
      console.info("config.json no disponible; se usa modo estático.");
    }
    await refresh();
    if (window.names[location.hash.slice(1)]) window.go(location.hash.slice(1));
    const seconds = Math.max(60, Number(state.config.refreshSeconds) || 300);
    state.timer = window.setInterval(refresh, seconds * 1000);
  }

  init().catch((error) => {
    console.error(error);
    setStatus(false, "ERROR DE INICIALIZACIÓN");
  });
})();
