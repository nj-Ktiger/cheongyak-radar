const state = {
  listings: [],
  latestPost: null,
  category: "전체",
  region: "전체",
  sort: "urgent",
  query: "",
  hideClosed: true,
};

const els = {
  mainTabs: document.querySelectorAll(".main-tab"),
  tabRadar: document.getElementById("tab-radar"),
  tabBriefing: document.getElementById("tab-briefing"),
  briefingMeta: document.getElementById("briefing-meta"),
  briefingPreview: document.getElementById("briefing-preview"),
  copyNaverBtn: document.getElementById("copy-naver-btn"),
  copyMdBtn: document.getElementById("copy-md-btn"),
  updatedAt: document.getElementById("updated-at"),
  modeBanner: document.getElementById("mode-banner"),
  kpiTotal: document.getElementById("kpi-total"),
  kpiOpen: document.getElementById("kpi-open"),
  kpiUrgent: document.getElementById("kpi-urgent"),
  grid: document.getElementById("listings-grid"),
  emptyState: document.getElementById("empty-state"),
  categoryFilters: document.getElementById("category-filters"),
  regionFilter: document.getElementById("region-filter"),
  sortSelect: document.getElementById("sort-select"),
  searchInput: document.getElementById("search-input"),
  hideClosed: document.getElementById("hide-closed"),
  resetBtn: document.getElementById("reset-filters-btn"),
  modal: document.getElementById("detail-modal"),
  modalBackdrop: document.getElementById("modal-backdrop"),
  modalClose: document.getElementById("modal-close"),
  modalBadges: document.getElementById("modal-badges"),
  modalTitle: document.getElementById("modal-title"),
  modalLocation: document.getElementById("modal-location"),
  modalMeta: document.getElementById("modal-meta"),
  modalSummary: document.getElementById("modal-summary"),
  modalLink: document.getElementById("modal-link"),
};

function getTodayKST() {
  const now = new Date();
  const kstStr = now.toLocaleDateString("en-CA", { timeZone: "Asia/Seoul" });
  return new Date(`${kstStr}T00:00:00+09:00`);
}

function parseDate(dateStr) {
  if (!dateStr) return null;
  return new Date(`${dateStr}T00:00:00+09:00`);
}

function computeStatus(item, today) {
  const start = parseDate(item.startDate);
  const end = parseDate(item.endDate);

  if (!end) {
    return { label: "일정확인", cls: "dday-upcoming", isClosed: false, isOpen: true, isUrgent: false, diffDays: 999 };
  }

  const diffDays = Math.round((end - today) / (1000 * 60 * 60 * 24));
  if (diffDays < 0) {
    return { label: "마감", cls: "dday-closed", isClosed: true, isOpen: false, isUrgent: false, diffDays };
  }
  if (start && start > today) {
    const startDiff = Math.round((start - today) / (1000 * 60 * 60 * 24));
    return { label: `접수 D-${startDiff} 전`, cls: "dday-upcoming", isClosed: false, isOpen: false, isUrgent: false, diffDays };
  }
  if (diffDays === 0) {
    return { label: "오늘 마감", cls: "dday-urgent", isClosed: false, isOpen: true, isUrgent: true, diffDays: 0 };
  }
  if (diffDays <= 3) {
    return { label: `D-${diffDays}`, cls: "dday-urgent", isClosed: false, isOpen: true, isUrgent: true, diffDays };
  }
  return { label: `접수중 (D-${diffDays})`, cls: "dday-open", isClosed: false, isOpen: true, isUrgent: false, diffDays };
}

function categoryBadgeClass(category) {
  if (category === "무순위") return "badge-cat-reb";
  if (category === "LH 임대") return "badge-cat-lh";
  return "badge-cat-etc";
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function renderKPIs(items, today) {
  let openCount = 0;
  let urgentCount = 0;
  items.forEach((item) => {
    const st = computeStatus(item, today);
    if (st.isOpen) openCount += 1;
    if (st.isUrgent) urgentCount += 1;
  });
  els.kpiTotal.textContent = String(items.length);
  els.kpiOpen.textContent = String(openCount);
  els.kpiUrgent.textContent = String(urgentCount);
}

function renderListings() {
  const today = getTodayKST();
  const q = state.query.trim().toLowerCase();
  const knownRegions = new Set(["서울", "경기", "인천", "부산"]);

  let filtered = state.listings
    .map((item) => ({ ...item, _status: computeStatus(item, today) }))
    .filter((item) => {
      if (state.hideClosed && item._status.isClosed) return false;
      if (state.category !== "전체" && item.category !== state.category) return false;
      if (state.region !== "전체") {
        if (state.region === "기타") {
          if (knownRegions.has(item.region)) return false;
        } else if (item.region !== state.region) {
          return false;
        }
      }
      if (q) {
        const hay = `${item.title} ${item.location} ${item.region} ${item.subCategory}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

  filtered.sort((a, b) => {
    if (state.sort === "latest") {
      return (b.announceDate || "").localeCompare(a.announceDate || "");
    }
    if (a._status.isClosed !== b._status.isClosed) {
      return a._status.isClosed ? 1 : -1;
    }
    return a._status.diffDays - b._status.diffDays;
  });

  if (filtered.length === 0) {
    els.grid.innerHTML = "";
    els.emptyState.classList.remove("hidden");
    return;
  }

  els.emptyState.classList.add("hidden");
  els.grid.innerHTML = filtered
    .map((item) => {
      const unitsText = item.units ? `${item.units.toLocaleString()}세대` : "공고문 확인";
      const dateRange = item.endDate
        ? `${item.startDate || "-"} ~ ${item.endDate}`
        : `공고일 ${item.announceDate || "-"}`;

      return `
        <article class="card ${item._status.isClosed ? "is-closed" : ""}" data-id="${escapeHtml(item.id)}">
          <div class="card-top">
            <div class="badge-group">
              <span class="badge badge-source">${escapeHtml(item.source)}</span>
              <span class="badge ${categoryBadgeClass(item.category)}">${escapeHtml(item.subCategory || item.category)}</span>
            </div>
            <span class="dday ${item._status.cls}">${escapeHtml(item._status.label)}</span>
          </div>
          <h2 class="card-title">${escapeHtml(item.title)}</h2>
          <p class="card-location">${escapeHtml(item.region)} · ${escapeHtml(item.location || "-")}</p>
          <div class="card-footer">
            <span>${escapeHtml(dateRange)}</span>
            <strong>${escapeHtml(unitsText)}</strong>
          </div>
        </article>
      `;
    })
    .join("");
}

function openModal(item) {
  const today = getTodayKST();
  const st = computeStatus(item, today);

  els.modalBadges.innerHTML = `
    <span class="badge badge-source">${escapeHtml(item.source)}</span>
    <span class="badge ${categoryBadgeClass(item.category)}">${escapeHtml(item.subCategory || item.category)}</span>
    <span class="dday ${st.cls}">${escapeHtml(st.label)}</span>
  `;
  els.modalTitle.textContent = item.title;
  els.modalLocation.textContent = `${item.region} · ${item.location || "-"}`;
  const totalText = item.totalHouseholds ? `${item.totalHouseholds.toLocaleString()}세대` : "원문 공고 확인";
  const priceText = item.supplyPrice || "원문 공고 확인";
  const tradesText = (item.nearbyTrades && item.nearbyTrades.length > 0)
    ? item.nearbyTrades.map((t) => `${t.aptName} (${t.area}㎡) ${(t.priceManwon / 10000).toFixed(2)}억`).join(", ")
    : "-";

  els.modalMeta.innerHTML = `
    <dt>모집공고일</dt><dd>${escapeHtml(item.announceDate || "-")}</dd>
    <dt>접수기간</dt><dd>${escapeHtml(item.startDate || "-")} ~ ${escapeHtml(item.endDate || "-")}</dd>
    <dt>이번 공급</dt><dd>${item.units ? `${item.units.toLocaleString()}세대` : "원문 공고 확인"}</dd>
    <dt>총 단지규모</dt><dd>${escapeHtml(totalText)}</dd>
    <dt>분양가/조건</dt><dd>${escapeHtml(priceText)}</dd>
    <dt>주변 실거래</dt><dd>${escapeHtml(tradesText)}</dd>
  `;
  els.modalSummary.textContent = item.summary || "";
  els.modalLink.href = item.url || "#";
  els.modal.classList.remove("hidden");
}

function closeModal() {
  els.modal.classList.add("hidden");
}

function bindEvents() {
  els.categoryFilters.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    els.categoryFilters.querySelectorAll(".pill").forEach((el) => el.classList.remove("active"));
    btn.classList.add("active");
    state.category = btn.dataset.category;
    renderListings();
  });

  els.regionFilter.addEventListener("change", (e) => {
    state.region = e.target.value;
    renderListings();
  });

  els.sortSelect.addEventListener("change", (e) => {
    state.sort = e.target.value;
    renderListings();
  });

  els.searchInput.addEventListener("input", (e) => {
    state.query = e.target.value;
    renderListings();
  });

  els.hideClosed.addEventListener("change", (e) => {
    state.hideClosed = e.target.checked;
    renderListings();
  });

  els.resetBtn.addEventListener("click", () => {
    state.category = "전체";
    state.region = "전체";
    state.sort = "urgent";
    state.query = "";
    state.hideClosed = false;
    els.regionFilter.value = "전체";
    els.sortSelect.value = "urgent";
    els.searchInput.value = "";
    els.hideClosed.checked = false;
    els.categoryFilters.querySelectorAll(".pill").forEach((el) => {
      el.classList.toggle("active", el.dataset.category === "전체");
    });
    renderListings();
  });

  els.grid.addEventListener("click", (e) => {
    const card = e.target.closest(".card");
    if (!card) return;
    const item = state.listings.find((x) => x.id === card.dataset.id);
    if (item) openModal(item);
  });

  els.modalClose.addEventListener("click", closeModal);
  els.modalBackdrop.addEventListener("click", closeModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !els.modal.classList.contains("hidden")) {
      closeModal();
    }
  });

  els.mainTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      els.mainTabs.forEach((t) => t.classList.toggle("active", t === tab));
      els.tabRadar.classList.toggle("hidden", target !== "radar");
      els.tabBriefing.classList.toggle("hidden", target !== "briefing");
    });
  });

  els.copyNaverBtn.addEventListener("click", () => {
    if (!state.latestPost?.naverText) return;
    copyTextWithFeedback(state.latestPost.naverText, els.copyNaverBtn, "복사 완료!");
  });

  els.copyMdBtn.addEventListener("click", () => {
    if (!state.latestPost?.markdown) return;
    copyTextWithFeedback(state.latestPost.markdown, els.copyMdBtn, "복사 완료!");
  });
}

async function copyTextWithFeedback(text, btn, doneLabel) {
  const original = btn.textContent;
  try {
    await navigator.clipboard.writeText(text);
    btn.textContent = doneLabel;
    setTimeout(() => {
      btn.textContent = original;
    }, 1500);
  } catch {
    btn.textContent = "복사 실패 (수동 선택)";
    setTimeout(() => {
      btn.textContent = original;
    }, 1800);
  }
}

async function loadBriefing() {
  try {
    const res = await fetch("./data/latest_post.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const post = await res.json();
    state.latestPost = post;
    const modeLabel = post.mode === "gemini" ? "Gemini AI 작성" : "데이터 자동 요약";
    els.briefingMeta.textContent = `생성일: ${post.date || "-"} · 방식: ${modeLabel} · 분석 공고 ${post.featuredCount || 0}건`;
    els.briefingPreview.textContent = post.naverText || post.markdown || "";
  } catch {
    els.briefingPreview.textContent = "아직 생성된 브리핑 글이 없습니다.";
  }
}

async function init() {
  bindEvents();
  loadBriefing();
  try {
    const res = await fetch("./data/listings.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    state.listings = data.listings || [];
    if (data.updatedAt) {
      els.updatedAt.textContent = data.updatedAt.replace("T", " ").slice(0, 16) + " KST";
    }
    if (data.mode && data.mode.startsWith("mock")) {
      els.modeBanner.classList.remove("hidden");
    }

    renderKPIs(state.listings, getTodayKST());
    renderListings();
  } catch (err) {
    els.grid.innerHTML = `<div class="empty-state"><p>데이터를 불러오지 못했습니다. (${escapeHtml(err.message)})</p></div>`;
  }
}

init();
