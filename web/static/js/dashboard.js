const REFRESH_INTERVAL_MS = 5 * 60 * 1000;

Chart.defaults.font.family = "'NanumSquareRound', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif";

const STATUS_LEGEND = [
  { label: "좋음 (0 ~ 15)", color: "#22c55e" },
  { label: "보통 (16 ~ 35)", color: "#facc15" },
  { label: "나쁨 (36 ~ 75)", color: "#f97316" },
  { label: "매우 나쁨 (76 이상)", color: "#ef4444" },
];

let selectedDistrict = null;

function darkenColor(hex, amount = 0.35) {
  const num = parseInt(hex.slice(1), 16);
  const r = Math.round(((num >> 16) & 255) * (1 - amount));
  const g = Math.round(((num >> 8) & 255) * (1 - amount));
  const b = Math.round((num & 255) * (1 - amount));
  return `rgb(${r},${g},${b})`;
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`${url} 요청 실패 (${res.status})`);
  }
  return res.json();
}

function renderLegend(containerId) {
  const el = document.getElementById(containerId);
  el.innerHTML = STATUS_LEGEND.map(
    (item) => `
      <div class="legend-item">
        <span class="legend-dot" style="background:${item.color}"></span>
        <span>${item.label}</span>
      </div>`
  ).join("");
}

// 자치구별 색칠 지도를 그리는 로직을 공유하기 위한 팩토리.
// interactive=true면 클릭으로 구를 선택하고 테두리를 강조하는 현재 현황용,
// interactive=false면 클릭 없이 색상만 보여주는 과거 조회용으로 쓴다.
function createDistrictMap(svgId, { interactive = true, onSelect = null } = {}) {
  let shapeByName = {};
  let colorByName = {};
  let selected = null;

  function highlight() {
    if (!interactive) return;
    const svg = document.getElementById(svgId);
    const overlay = svg.querySelector(".district-selected-outline");
    if (!overlay) return;

    const selectedData = SEOUL_MAP_DATA.districts.find((d) => d.name === selected);
    overlay.setAttribute("d", selectedData ? selectedData.path : "");
    const baseColor = colorByName[selected] || "#222831";
    overlay.setAttribute("stroke", darkenColor(baseColor, 0.4));

    Object.entries(shapeByName).forEach(([name, shape]) => {
      shape.classList.toggle("dimmed", selected !== null && name !== selected);
    });

    svg.querySelectorAll(".district-label, .district-value").forEach((text) => {
      text.classList.toggle("selected", text.dataset.name === selected);
    });
  }

  function render(districts) {
    const svg = document.getElementById(svgId);
    const byName = {};
    districts.forEach((d) => (byName[d.name] = d));

    svg.setAttribute("viewBox", SEOUL_MAP_DATA.viewBox);

    let markup = `<path class="river-shape" d="${SEOUL_MAP_DATA.river}" fill-rule="evenodd"></path>`;

    colorByName = {};
    SEOUL_MAP_DATA.districts.forEach((d) => {
      const info = byName[d.name];
      const color = info ? info.status_color : "#d0d3d8";
      colorByName[d.name] = color;
      markup += `<path class="district-shape" data-name="${d.name}" d="${d.path}" fill="${color}" fill-rule="evenodd"></path>`;
    });

    // 윤곽선을 라벨보다 먼저 그려서 선택된 구의 글씨가 항상 테두리 위에 보이게 한다.
    if (interactive) {
      markup += `<path class="district-selected-outline" fill="none" d=""></path>`;
    }

    SEOUL_MAP_DATA.districts.forEach((d) => {
      const info = byName[d.name];
      const hasValue = info && info.pm25 !== null;
      const value = hasValue ? Math.round(info.pm25) : "정보없음";
      const valueClass = hasValue ? "district-value" : "district-value no-data";
      markup += `<text class="district-label" data-name="${d.name}" x="${d.cx}" y="${d.cy - 5}">${d.name}</text>`;
      markup += `<text class="${valueClass}" data-name="${d.name}" x="${d.cx}" y="${d.cy + 10}">${value}</text>`;
    });

    svg.innerHTML = markup;

    shapeByName = {};
    svg.querySelectorAll(".district-shape").forEach((shape) => {
      const name = shape.getAttribute("data-name");
      shapeByName[name] = shape;
      if (interactive) {
        shape.addEventListener("click", () => {
          select(name);
          if (onSelect) onSelect(name);
        });
      }
    });

    highlight();
  }

  function select(name) {
    selected = name;
    highlight();
  }

  return { render, select };
}

function renderDetail(detail) {
  document.getElementById("detailTitle").textContent = "현재 공기질 안내";
  document.getElementById("detailDistrict").textContent = `📍 ${detail.name}`;
  document.getElementById("detailPm10").textContent =
    detail.pm10 !== null ? `${detail.pm10} ㎍/㎥` : "정보 없음";
  document.getElementById("detailPm25").textContent =
    detail.pm25 !== null ? `${detail.pm25} ㎍/㎥` : "정보 없음";
  document.getElementById("detailOzone").textContent =
    detail.ozone !== null ? `${detail.ozone} ppm` : "정보 없음";
  document.getElementById("detailStatusLabel").textContent = detail.status;
  document.getElementById("detailStatusDot").style.background = detail.status_color;
  document.getElementById("detailNote").textContent = detail.guide || "-";
}

const TOP5_SCALE_MAX = 50;

function renderTop5(top5) {
  const list = document.getElementById("top5List");
  list.innerHTML = top5
    .map((item, idx) => {
      const width = Math.min(100, (item.pm25 / TOP5_SCALE_MAX) * 100);
      return `
      <li>
        <span class="top5-rank">${idx + 1}</span>
        <span>${item.name}</span>
        <span class="top5-bar-track">
          <span class="top5-bar-fill" data-width="${width}" style="width:0%;background:${statusColorFor(item.pm25)}"></span>
        </span>
        <span class="top5-value">${Math.round(item.pm25)}</span>
      </li>`;
    })
    .join("");

  // 폭을 0에서 시작한 뒤 다음 프레임에 실제 값으로 바꿔 늘어나는 애니메이션을 만든다.
  requestAnimationFrame(() => {
    list.querySelectorAll(".top5-bar-fill").forEach((el) => {
      el.style.width = `${el.dataset.width}%`;
    });
  });
}

function statusColorFor(pm25) {
  if (pm25 <= 15) return "#22c55e";
  if (pm25 <= 35) return "#facc15";
  if (pm25 <= 75) return "#f97316";
  return "#ef4444";
}

const STATUS_EMOJI = {
  "좋음": "😄",
  "보통": "🙂",
  "나쁨": "😷",
  "매우 나쁨": "🤢",
};

function renderSummary(summary) {
  document.getElementById("lastUpdate").textContent = summary.msrmt_dt;
  document.getElementById("statTime").textContent = summary.msrmt_dt;
  document.getElementById("statStatus").textContent = summary.status;
  document.getElementById("statStatus").style.color = summary.status_color;
  document.getElementById("statStatusEmoji").textContent = STATUS_EMOJI[summary.status] || "❓";
  document.getElementById("statWorst").textContent = summary.worst_district
    ? `${summary.worst_district} ${Math.round(summary.worst_pm25)} ㎍/㎥`
    : "-";

  if (!selectedDistrict) {
    selectedDistrict = summary.worst_district;
  }
}

// 이 폭(캔버스 px)보다 좁으면 차트 오른쪽 등급 이름을 숨기고 여백도 줄인다.
const GRADE_LABEL_MIN_WIDTH = 420;

function gradeLabelPadding(width) {
  return width >= GRADE_LABEL_MIN_WIDTH ? 60 : 8;
}

// 참고 이미지처럼 등급 경계마다 점선을 긋고 오른쪽에 등급 이름을 표시한다.
// 경계값은 PM2.5 기준(15/35/75), 라벨은 각 등급 구간의 중앙에 둔다.
const gradeGuidePlugin = {
  id: "gradeGuide",
  afterDatasetsDraw(chart) {
    const { ctx, chartArea, scales } = chart;
    const yScale = scales.y;
    if (!yScale || !chartArea) return;

    const boundaries = [
      { value: 15, color: "#facc15" },
      { value: 35, color: "#f97316" },
      { value: 75, color: "#ef4444" },
    ];
    const bandLabels = [
      { mid: 7.5, label: "좋음", color: "#22c55e" },
      { mid: 25, label: "보통", color: "#facc15" },
      { mid: 55, label: "나쁨", color: "#f97316" },
      { mid: 97.5, label: "매우 나쁨", color: "#ef4444" },
    ];

    ctx.save();
    boundaries.forEach((b) => {
      const y = yScale.getPixelForValue(b.value);
      ctx.beginPath();
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1;
      ctx.strokeStyle = b.color;
      ctx.moveTo(chartArea.left, y);
      ctx.lineTo(chartArea.right, y);
      ctx.stroke();
    });

    // 좁은 화면에서는 등급 이름을 그릴 공간이 없어 점선만 남긴다.
    if (chart.width >= GRADE_LABEL_MIN_WIDTH) {
      ctx.setLineDash([]);
      ctx.font = "11px 'NanumSquareRound', sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      bandLabels.forEach((b) => {
        const y = yScale.getPixelForValue(b.mid);
        ctx.fillStyle = b.color;
        ctx.fillText(b.label, chartArea.right + 8, y);
      });
    }
    ctx.restore();
  },
};

// PM10·PM2.5 두 선을 그리는 라인 차트를 공유하기 위한 팩토리.
// 현재 현황(최근 24시간)과 과거 조회(임의 기간) 양쪽에서 같은 렌더링 로직을 쓴다.
function createTrendChart(canvasId) {
  let chart = null;

  function render(trend) {
    const ctx = document.getElementById(canvasId).getContext("2d");
    const data = {
      labels: trend.labels,
      datasets: [
        {
          label: "PM10",
          data: trend.pm10,
          borderColor: "#3b82f6",
          backgroundColor: "#3b82f6",
          pointBackgroundColor: "#3b82f6",
          pointBorderWidth: 0,
          tension: 0.3,
          pointRadius: 3,
          pointHoverRadius: 5,
          spanGaps: true,
        },
        {
          label: "PM2.5",
          data: trend.pm25,
          borderColor: "#ef4444",
          backgroundColor: "#ef4444",
          pointBackgroundColor: "#ef4444",
          pointBorderWidth: 0,
          tension: 0.3,
          pointRadius: 3,
          pointHoverRadius: 5,
          spanGaps: true,
        },
      ],
    };

    if (chart) {
      chart.data = data;
      chart.update();
      return;
    }

    chart = new Chart(ctx, {
      type: "line",
      data,
      plugins: [gradeGuidePlugin],
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        layout: { padding: { right: gradeLabelPadding(window.innerWidth) } },
        onResize(c, size) {
          c.options.layout.padding.right = gradeLabelPadding(size.width);
        },
        plugins: {
          legend: { display: false },
        },
        scales: {
          y: { min: 0, max: 120 },
        },
      },
    });
  }

  return { render };
}

const currentMap = createDistrictMap("seoulMap", { interactive: true, onSelect: selectDistrict });
const currentTrend = createTrendChart("trendChart");

async function loadTrend(district) {
  const label = district === "all" ? "서울 전체 평균" : district;
  document.getElementById("trendSubtitle").textContent = `📍 ${label}`;
  const trend = await fetchJson(`/api/trend?district=${encodeURIComponent(district)}&hours=24`);
  currentTrend.render(trend);
}

async function selectDistrict(name) {
  selectedDistrict = name;
  currentMap.select(name);

  const detail = await fetchJson(`/api/district/${encodeURIComponent(name)}`);
  renderDetail(detail);
  await loadTrend(name);
}

function renderTelegramAlerts(alerts) {
  const list = document.getElementById("telegramHistory");

  if (!alerts.length) {
    list.innerHTML = `<li><span class="telegram-msg">아직 발송된 알림이 없습니다.</span></li>`;
    return;
  }

  list.innerHTML = alerts
    .map(
      (item) => `
      <li>
        <span class="telegram-msg">${item.message}</span>
        <span class="telegram-time-placeholder">${item.sent_at}</span>
      </li>`
    )
    .join("");
}

async function loadAll() {
  const [summary, districtsRes, top5Res, telegramRes] = await Promise.all([
    fetchJson("/api/summary"),
    fetchJson("/api/districts"),
    fetchJson("/api/top5"),
    fetchJson("/api/telegram-alerts?limit=2"),
  ]);

  renderSummary(summary);
  currentMap.render(districtsRes.districts);
  renderTop5(top5Res.top5);
  renderTelegramAlerts(telegramRes.alerts);

  if (selectedDistrict) {
    const detail = await fetchJson(`/api/district/${encodeURIComponent(selectedDistrict)}`);
    renderDetail(detail);
    await loadTrend(selectedDistrict);
  }
}

renderLegend("mapLegend");
loadAll().catch((err) => console.error(err));
setInterval(() => loadAll().catch((err) => console.error(err)), REFRESH_INTERVAL_MS);

// ---- 탭 전환 ----

const tabButtons = document.querySelectorAll(".tab-btn");
let historyInitialized = false;

tabButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    tabButtons.forEach((b) => b.classList.toggle("active", b === btn));
    const tab = btn.dataset.tab;
    document.getElementById("tabCurrent").hidden = tab !== "current";
    document.getElementById("tabHistory").hidden = tab !== "history";
    if (tab === "history" && !historyInitialized) {
      historyInitialized = true;
      initHistoryTab();
    }
  });
});

// ---- 과거 조회 ----

const MAX_HISTORY_RANGE_DAYS = 92;
const RANGE_HINT_DEFAULT = "최대 3개월(92일)까지 조회할 수 있어요.";

function toDateInputValue(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function populateHistoryDistrictSelect() {
  const select = document.getElementById("histDistrict");
  const names = SEOUL_MAP_DATA.districts.map((d) => d.name).sort((a, b) => a.localeCompare(b, "ko"));
  select.innerHTML =
    `<option value="all">전체 (서울 평균)</option>` +
    names.map((name) => `<option value="${name}">${name}</option>`).join("");
}

function applyQuickRange(days) {
  const end = new Date();
  const start = new Date();
  if (days === 1) {
    end.setDate(end.getDate() - 1);
    start.setDate(start.getDate() - 1);
  } else if (days > 1) {
    start.setDate(start.getDate() - days);
  }
  document.getElementById("histStart").value = toDateInputValue(start);
  document.getElementById("histEnd").value = toDateInputValue(end);
}

function fmtExtreme(extreme, showDistrict) {
  if (!extreme) return { value: "-", sub: "-" };
  const sub = showDistrict ? `${extreme.district} · ${extreme.msrmt_dt}` : extreme.msrmt_dt;
  return { value: `${Math.round(extreme.pm25)} ㎍/㎥`, sub };
}

function renderHistorySummary(summary, district) {
  const label = district === "all" ? "서울 전체 평균" : district;
  document.getElementById("histSummarySubtitle").textContent = `(${label}, PM2.5)`;

  document.getElementById("histAvg").textContent =
    summary.avg_pm25 !== null ? `${summary.avg_pm25} ㎍/㎥` : "정보 없음";
  document.getElementById("histAvgStatus").textContent = summary.avg_pm25 !== null ? summary.avg_status : "-";

  const showDistrict = district === "all";
  const max = fmtExtreme(summary.max, showDistrict);
  document.getElementById("histMax").textContent = max.value;
  document.getElementById("histMaxSub").textContent = max.sub;

  const min = fmtExtreme(summary.min, showDistrict);
  document.getElementById("histMin").textContent = min.value;
  document.getElementById("histMinSub").textContent = min.sub;

  document.getElementById("histCount").textContent = `${summary.count}건`;
  document.getElementById("histCountSub").textContent =
    document.querySelector(".unit-btn.active").dataset.granularity === "daily"
      ? "(일 단위 집계)"
      : "(1시간 간격)";
}

function currentHistoryFilters() {
  return {
    start: document.getElementById("histStart").value,
    end: document.getElementById("histEnd").value,
    district: document.getElementById("histDistrict").value,
    granularity: document.querySelector(".unit-btn.active").dataset.granularity,
  };
}

function daysBetween(startStr, endStr) {
  return Math.round((new Date(endStr) - new Date(startStr)) / (1000 * 60 * 60 * 24));
}

function validateHistoryRange() {
  const { start, end } = currentHistoryFilters();
  const hint = document.getElementById("histRangeHint");

  let message = RANGE_HINT_DEFAULT;
  let ok = true;

  if (!start || !end) {
    ok = false;
  } else if (start > end) {
    message = "시작일이 종료일보다 늦을 수 없습니다.";
    ok = false;
  } else if (daysBetween(start, end) > MAX_HISTORY_RANGE_DAYS) {
    message = `조회 기간은 최대 3개월(${MAX_HISTORY_RANGE_DAYS}일)까지 가능합니다.`;
    ok = false;
  }

  hint.textContent = message;
  hint.classList.toggle("error", !ok);
  return ok;
}

function fmtCell(value) {
  return value === null || value === undefined ? "-" : value;
}

function renderHistoryTable(items) {
  const tbody = document.getElementById("histTableBody");
  if (items.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" class="table-empty">조회된 데이터가 없습니다.</td></tr>`;
    return;
  }
  tbody.innerHTML = items
    .map(
      (item) => `
      <tr>
        <td>${item.msrmt_dt}</td>
        <td>${item.district}</td>
        <td>${fmtCell(item.pm10)}</td>
        <td>${fmtCell(item.pm25)}</td>
        <td>${fmtCell(item.ozone)}</td>
        <td>${fmtCell(item.no2)}</td>
        <td>${fmtCell(item.co)}</td>
        <td>${fmtCell(item.so2)}</td>
        <td><span class="status-dot" style="background:${item.status_color}"></span>${item.status}</td>
      </tr>`
    )
    .join("");
}

// 페이지 번호를 1 ... 현재-1,현재,현재+1 ... 마지막 형태로 압축한다.
function paginationRange(current, total) {
  const delta = 1;
  const kept = [];
  for (let i = 1; i <= total; i++) {
    if (i === 1 || i === total || (i >= current - delta && i <= current + delta)) {
      kept.push(i);
    }
  }
  const withDots = [];
  let prev = 0;
  kept.forEach((i) => {
    if (prev && i - prev > 1) withDots.push("...");
    withDots.push(i);
    prev = i;
  });
  return withDots;
}

function renderPagination(page, totalPages) {
  const el = document.getElementById("histPagination");
  if (totalPages <= 1) {
    el.innerHTML = "";
    return;
  }

  let html = `<button type="button" class="page-btn page-nav" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>‹</button>`;
  paginationRange(page, totalPages).forEach((p) => {
    html +=
      p === "..."
        ? `<span class="page-ellipsis">...</span>`
        : `<button type="button" class="page-btn ${p === page ? "active" : ""}" data-page="${p}">${p}</button>`;
  });
  html += `<button type="button" class="page-btn page-nav" data-page="${page + 1}" ${page >= totalPages ? "disabled" : ""}>›</button>`;
  el.innerHTML = html;

  el.querySelectorAll(".page-btn:not([disabled])").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = Number(btn.dataset.page);
      if (target >= 1 && target <= totalPages) {
        loadHistoryPage(target).catch((err) => console.error(err));
      }
    });
  });
}

async function loadHistoryPage(page) {
  const { start, end, district, granularity } = currentHistoryFilters();
  const listRes = await fetchJson(
    `/api/history/list?district=${encodeURIComponent(district)}&start=${start}&end=${end}&granularity=${granularity}&page=${page}`
  );
  renderHistoryTable(listRes.items);
  renderPagination(listRes.page, listRes.total_pages);

  const label = district === "all" ? "전체" : district;
  const unit = granularity === "daily" ? "일별" : "시간별";
  document.getElementById("histTableSubtitle").textContent = `(${label} · ${unit} · 총 ${listRes.total}건)`;
}

async function runHistorySearch() {
  if (!validateHistoryRange()) return;
  const { start, end, district } = currentHistoryFilters();

  const summary = await fetchJson(
    `/api/history/summary?district=${encodeURIComponent(district)}&start=${start}&end=${end}`
  );
  renderHistorySummary(summary, district);
  await loadHistoryPage(1);
}

document.querySelectorAll(".quick-range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".quick-range-btn").forEach((b) => b.classList.toggle("active", b === btn));
    applyQuickRange(Number(btn.dataset.range));
    runHistorySearch().catch((err) => console.error(err));
  });
});

document.querySelectorAll(".unit-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".unit-btn").forEach((b) => b.classList.toggle("active", b === btn));
  });
});

document.getElementById("histStart").addEventListener("change", () => {
  document.querySelectorAll(".quick-range-btn").forEach((b) => b.classList.remove("active"));
  validateHistoryRange();
});
document.getElementById("histEnd").addEventListener("change", () => {
  document.querySelectorAll(".quick-range-btn").forEach((b) => b.classList.remove("active"));
  validateHistoryRange();
});

document.getElementById("histSearchBtn").addEventListener("click", () => {
  runHistorySearch().catch((err) => console.error(err));
});

// ---- CSV 다운로드 모달 ----

function openCsvModal() {
  document.getElementById("csvModal").hidden = false;
}

function closeCsvModal() {
  document.getElementById("csvModal").hidden = true;
}

function csvColCheckboxes() {
  return document.querySelectorAll(".csv-col");
}

document.getElementById("histExportOpenBtn").addEventListener("click", openCsvModal);
document.getElementById("csvModalClose").addEventListener("click", closeCsvModal);
document.getElementById("csvCancelBtn").addEventListener("click", closeCsvModal);
document.getElementById("csvModal").addEventListener("click", (e) => {
  if (e.target.id === "csvModal") closeCsvModal();
});

document.getElementById("csvSelectAll").addEventListener("change", (e) => {
  csvColCheckboxes().forEach((cb) => (cb.checked = e.target.checked));
});

csvColCheckboxes().forEach((cb) => {
  cb.addEventListener("change", () => {
    const all = [...csvColCheckboxes()];
    document.getElementById("csvSelectAll").checked = all.every((c) => c.checked);
  });
});

document.getElementById("csvDownloadBtn").addEventListener("click", () => {
  if (!validateHistoryRange()) {
    closeCsvModal();
    return;
  }
  const selected = [...csvColCheckboxes()].filter((cb) => cb.checked).map((cb) => cb.value);
  if (selected.length === 0) {
    alert("대기질 항목을 하나 이상 선택해주세요.");
    return;
  }

  const { start, end, district, granularity } = currentHistoryFilters();
  const includeStatus = document.getElementById("csvColStatus").checked;

  const url =
    `/api/history/export?district=${encodeURIComponent(district)}&start=${start}&end=${end}` +
    `&granularity=${granularity}&columns=${selected.join(",")}&include_status=${includeStatus}`;

  const a = document.createElement("a");
  a.href = url;
  document.body.appendChild(a);
  a.click();
  a.remove();
  closeCsvModal();
});

function initHistoryTab() {
  populateHistoryDistrictSelect();
  applyQuickRange(7);
  runHistorySearch().catch((err) => console.error(err));
}

