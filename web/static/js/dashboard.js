const REFRESH_INTERVAL_MS = 5 * 60 * 1000;

Chart.defaults.font.family = "'NanumSquareRound', 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif";

const STATUS_LEGEND = [
  { label: "좋음 (0 ~ 15)", color: "#22c55e" },
  { label: "보통 (16 ~ 35)", color: "#facc15" },
  { label: "나쁨 (36 ~ 75)", color: "#f97316" },
  { label: "매우 나쁨 (76 이상)", color: "#ef4444" },
];

let selectedDistrict = null;
let trendChart = null;
let districtShapeByName = {};
let districtColorByName = {};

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

function renderLegend() {
  const el = document.getElementById("mapLegend");
  el.innerHTML = STATUS_LEGEND.map(
    (item) => `
      <div class="legend-item">
        <span class="legend-dot" style="background:${item.color}"></span>
        <span>${item.label}</span>
      </div>`
  ).join("");
}

function renderMap(districts) {
  const svg = document.getElementById("seoulMap");
  const byName = {};
  districts.forEach((d) => (byName[d.name] = d));

  svg.setAttribute("viewBox", SEOUL_MAP_DATA.viewBox);

  let markup = `<path class="river-shape" d="${SEOUL_MAP_DATA.river}" fill-rule="evenodd"></path>`;

  districtColorByName = {};
  SEOUL_MAP_DATA.districts.forEach((d) => {
    const info = byName[d.name];
    const color = info ? info.status_color : "#d0d3d8";
    districtColorByName[d.name] = color;
    markup += `<path class="district-shape" data-name="${d.name}" d="${d.path}" fill="${color}" fill-rule="evenodd"></path>`;
  });

  // 윤곽선을 라벨보다 먼저 그려서 선택된 구의 글씨가 항상 테두리 위에 보이게 한다.
  markup += `<path id="selectedOverlay" class="district-selected-outline" fill="none" d=""></path>`;

  SEOUL_MAP_DATA.districts.forEach((d) => {
    const info = byName[d.name];
    const hasValue = info && info.pm25 !== null;
    const value = hasValue ? Math.round(info.pm25) : "정보없음";
    const valueClass = hasValue ? "district-value" : "district-value no-data";
    markup += `<text class="district-label" data-name="${d.name}" x="${d.cx}" y="${d.cy - 5}">${d.name}</text>`;
    markup += `<text class="${valueClass}" data-name="${d.name}" x="${d.cx}" y="${d.cy + 10}">${value}</text>`;
  });

  svg.innerHTML = markup;

  districtShapeByName = {};
  svg.querySelectorAll(".district-shape").forEach((shape) => {
    const name = shape.getAttribute("data-name");
    districtShapeByName[name] = shape;
    shape.addEventListener("click", () => selectDistrict(name));
  });

  highlightSelected();
}

// 선택된 구 위쪽에 별도 윤곽선 path를 그려서, 인접 구 경계선에 덮여
// 일부 구간만 얇게/두껍게 보이던 문제 없이 테두리 굵기가 항상 균일하게 보이도록 한다.
function highlightSelected() {
  const overlay = document.getElementById("selectedOverlay");
  if (!overlay) return;

  const selectedData = SEOUL_MAP_DATA.districts.find((d) => d.name === selectedDistrict);
  overlay.setAttribute("d", selectedData ? selectedData.path : "");
  const baseColor = districtColorByName[selectedDistrict] || "#222831";
  overlay.setAttribute("stroke", darkenColor(baseColor, 0.4));

  Object.entries(districtShapeByName).forEach(([name, shape]) => {
    shape.classList.toggle("dimmed", selectedDistrict !== null && name !== selectedDistrict);
  });

  const svg = document.getElementById("seoulMap");
  svg.querySelectorAll(".district-label, .district-value").forEach((text) => {
    text.classList.toggle("selected", text.dataset.name === selectedDistrict);
  });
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

function renderTrendChart(trend) {
  const ctx = document.getElementById("trendChart").getContext("2d");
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

  if (trendChart) {
    trendChart.data = data;
    trendChart.update();
    return;
  }

  trendChart = new Chart(ctx, {
    type: "line",
    data,
    plugins: [gradeGuidePlugin],
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      layout: { padding: { right: gradeLabelPadding(window.innerWidth) } },
      onResize(chart, size) {
        chart.options.layout.padding.right = gradeLabelPadding(size.width);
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

async function loadTrend(district) {
  const label = district === "all" ? "서울 전체 평균" : district;
  document.getElementById("trendSubtitle").textContent = `📍 ${label}`;
  const trend = await fetchJson(`/api/trend?district=${encodeURIComponent(district)}&hours=24`);
  renderTrendChart(trend);
}

async function selectDistrict(name) {
  selectedDistrict = name;
  highlightSelected();

  const detail = await fetchJson(`/api/district/${encodeURIComponent(name)}`);
  renderDetail(detail);
  await loadTrend(name);
}

async function loadAll() {
  const [summary, districtsRes, top5Res] = await Promise.all([
    fetchJson("/api/summary"),
    fetchJson("/api/districts"),
    fetchJson("/api/top5"),
  ]);

  renderSummary(summary);
  renderMap(districtsRes.districts);
  renderTop5(top5Res.top5);

  if (selectedDistrict) {
    const detail = await fetchJson(`/api/district/${encodeURIComponent(selectedDistrict)}`);
    renderDetail(detail);
    await loadTrend(selectedDistrict);
  }
}

renderLegend();
loadAll().catch((err) => console.error(err));
setInterval(() => loadAll().catch((err) => console.error(err)), REFRESH_INTERVAL_MS);

