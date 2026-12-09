(() => {
  "use strict";

  const PAGE_SIZE = 75;
  const STORAGE_SAVED = "bay_area_swe_saved_v1";
  const STORAGE_APPLIED = "bay_area_swe_applied_v1";
  const STORAGE_THEME = "bay_area_swe_theme_v1";

  const MONTH_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const REDUCED_MOTION =
    typeof window !== "undefined" &&
    window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const state = {
    jobs: [],
    meta: null,
    filtered: [],
    visibleCount: PAGE_SIZE,
    tab: "all",
    search: "",
    company: "",
    region: "",
    category: "",
    salaryFilter: "",
    sort: "newest",
    hideApplied: false,
    chartMode: "quarterly", // "quarterly" | "monthly" | "yearly"
    chartExpanded: true,
    trendsCompanyQuery: "",
    trendsNonCalOnly: false,
    periodFilter: null, // { mode, key, label, singleCompany }
    saved: new Set(readJsonStorage(STORAGE_SAVED, [])),
    applied: new Set(readJsonStorage(STORAGE_APPLIED, [])),
  };

  const els = {
    lastUpdatedText: document.getElementById("last-updated-text"),
    companiesTotalBadge: document.getElementById("companies-total-badge"),
    statTotal: document.getElementById("stat-total"),
    statLevelSplit: document.getElementById("stat-level-split"),
    statNew24h: document.getElementById("stat-new-24h"),
    statNew7d: document.getElementById("stat-new-7d"),
    statCompanies: document.getElementById("stat-companies"),
    statSourcesHealth: document.getElementById("stat-sources-health"),
    statMedianPay: document.getElementById("stat-median-pay"),
    statPaySplit: document.getElementById("stat-pay-split"),
    statPayCard: document.getElementById("stat-pay-card"),
    trendsPanel: document.getElementById("trends-panel"),
    trendsBody: document.getElementById("trends-body"),
    trendsScopeBadge: document.getElementById("trends-scope-badge"),
    trendsFiscalNote: document.getElementById("trends-fiscal-note"),
    trendsInsights: document.getElementById("trends-insights"),
    trendsSvg: document.getElementById("trends-svg"),
    chartStage: document.getElementById("chart-stage"),
    chartTooltip: document.getElementById("chart-tooltip"),
    trendsCompanyBar: document.getElementById("trends-company-bar"),
    trendsCompanyLabel: document.getElementById("trends-company-label"),
    trendsCompanySearch: document.getElementById("trends-company-search"),
    trendsCompanySelect: document.getElementById("trends-company-select"),
    trendsNoncalOnly: document.getElementById("trends-noncal-only"),
    fiscalPills: document.getElementById("fiscal-pills"),
    toggleTrendsBtn: document.getElementById("toggle-trends-btn"),
    tabCount24h: document.getElementById("tab-count-24h"),
    tabCountSaved: document.getElementById("tab-count-saved"),
    appliedCount: document.getElementById("applied-count"),
    hideAppliedToggle: document.getElementById("hide-applied-toggle"),
    searchInput: document.getElementById("search-input"),
    companyFilter: document.getElementById("company-filter"),
    regionFilter: document.getElementById("region-filter"),
    categoryFilter: document.getElementById("category-filter"),
    salaryFilter: document.getElementById("salary-filter"),
    sortSelect: document.getElementById("sort-select"),
    resetBtn: document.getElementById("reset-filters-btn"),
    resultsSummary: document.getElementById("results-summary"),
    activeFilterChips: document.getElementById("active-filter-chips"),
    errorBanner: document.getElementById("error-banner"),
    jobsTbody: document.getElementById("jobs-tbody"),
    paginationBar: document.getElementById("pagination-bar"),
    loadMoreBtn: document.getElementById("load-more-btn"),
    paginationInfo: document.getElementById("pagination-info"),
    exportCsvBtn: document.getElementById("export-csv-btn"),
    themeToggle: document.getElementById("theme-toggle"),
    themeIcon: document.getElementById("theme-icon"),
    openCompaniesBtn: document.getElementById("open-companies-btn"),
    statCompaniesCard: document.getElementById("stat-companies-card"),
    companiesModal: document.getElementById("companies-modal"),
    closeModalBtn: document.getElementById("close-modal-btn"),
    companyModalSearch: document.getElementById("company-modal-search"),
    modalHiringOnly: document.getElementById("modal-hiring-only"),
    companiesTbody: document.getElementById("companies-tbody"),
    modalSubtitle: document.getElementById("modal-subtitle"),
    toastStack: document.getElementById("toast-stack"),
  };

  function readJsonStorage(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function writeJsonStorage(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Ignore storage quota errors
    }
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getPostedPrecision(job) {
    if (job.posted_at_precision) return job.posted_at_precision;
    if (!job.posted_at) return "none";
    return job.posted_at.endsWith("T00:00:00Z") ? "date" : "datetime";
  }

  function isJobNew24h(job) {
    const precision = getPostedPrecision(job);
    if (job.posted_at) {
      const dt = new Date(job.posted_at);
      if (!Number.isNaN(dt.getTime())) {
        if (precision === "date") {
          const now = new Date();
          const todayLocal = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
          const postedCal = Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate());
          return postedCal >= todayLocal;
        }
        return Date.now() - dt.getTime() < 24 * 3600 * 1000;
      }
    }
    return Boolean(job.is_new_24h);
  }

  function isJobNew7d(job) {
    const precision = getPostedPrecision(job);
    if (job.posted_at) {
      const dt = new Date(job.posted_at);
      if (!Number.isNaN(dt.getTime())) {
        if (precision === "date") {
          const now = new Date();
          const todayLocal = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
          const postedCal = Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate());
          return Math.round((todayLocal - postedCal) / 86400000) <= 7;
        }
        return Date.now() - dt.getTime() <= 7 * 24 * 3600 * 1000;
      }
    }
    return Boolean(job.is_new_7d);
  }

  function formatRelative(isoStr, precision = "datetime") {
    if (!isoStr) return "—";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return "—";
    if (precision === "date") {
      // Compare API's calendar date (UTC Y-M-D) against the user's local calendar date
      const now = new Date();
      const todayLocal = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
      const postedCal = Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate());
      const diffDays = Math.round((todayLocal - postedCal) / 86400000);
      if (diffDays <= 0) return "Today";
      if (diffDays === 1) return "1d ago";
      if (diffDays < 30) return `${diffDays}d ago`;
      return dt.toLocaleDateString(undefined, { timeZone: "UTC", month: "short", day: "numeric" });
    }
    const diffMs = Date.now() - dt.getTime();
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return "Just now";
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays === 1) return "1d ago";
    if (diffDays < 30) return `${diffDays}d ago`;
    return dt.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function formatPostedDateTimeTag(job) {
    const precision = getPostedPrecision(job);
    if (job.posted_at) {
      const dt = new Date(job.posted_at);
      if (!Number.isNaN(dt.getTime())) {
        if (precision === "date") {
          const dateStr = dt.toLocaleDateString(undefined, {
            timeZone: "UTC",
            month: "short",
            day: "numeric",
            year: "numeric",
          });
          return { text: dateStr, icon: "📅" };
        }
        const dateStr = dt.toLocaleDateString(undefined, {
          month: "short",
          day: "numeric",
          year: "numeric",
        });
        const timeStr = dt.toLocaleTimeString(undefined, {
          hour: "numeric",
          minute: "2-digit",
          timeZoneName: "short",
        });
        return { text: `${dateStr} · ${timeStr}`, icon: "🕒" };
      }
    }
    return { text: "30d+ / Active", icon: "📅" };
  }

  function formatFullDate(isoStr, precision = "datetime") {
    if (!isoStr) return "";
    const dt = new Date(isoStr);
    if (Number.isNaN(dt.getTime())) return "";
    if (precision === "date") {
      return (
        dt.toLocaleDateString(undefined, {
          timeZone: "UTC",
          year: "numeric",
          month: "short",
          day: "numeric",
        }) + " (date-only from API)"
      );
    }
    return dt.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZoneName: "short",
    });
  }

  function initTheme() {
    let savedTheme = "dark";
    try {
      savedTheme = localStorage.getItem(STORAGE_THEME) || "dark";
    } catch {
      // Ignore storage restrictions
    }
    applyTheme(savedTheme);
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    els.themeIcon.textContent = theme === "dark" ? "☀" : "☾";
    try {
      localStorage.setItem(STORAGE_THEME, theme);
    } catch {
      // Ignore storage restrictions
    }
  }

  async function loadData() {
    try {
      const [jobsRes, metaRes] = await Promise.all([
        fetch("./data/jobs.json", { cache: "no-cache" }),
        fetch("./data/meta.json", { cache: "no-cache" }),
      ]);
      if (!jobsRes.ok) throw new Error(`Failed to load jobs.json (HTTP ${jobsRes.status})`);
      const jobsPayload = await jobsRes.json();
      const meta = metaRes.ok ? await metaRes.json() : null;

      state.jobs = Array.isArray(jobsPayload.jobs) ? jobsPayload.jobs : [];
      state.meta = meta;

      renderHeaderAndStats(jobsPayload, meta);
      populateFilterSelects();
      updateSavedAndAppliedCounts();
      applyFiltersAndRender();
    } catch (err) {
      els.errorBanner.hidden = false;
      els.errorBanner.textContent =
        `Could not load job listings: ${err.message}. ` +
        "Run `python3 -m backend.fetch_jobs` locally or trigger the GitHub Actions workflow.";
      els.jobsTbody.innerHTML =
        '<tr><td colspan="7" class="loading-cell">No job data available yet.</td></tr>';
    }
  }

  function showToast(message) {
    if (!els.toastStack) return;
    const node = document.createElement("div");
    node.className = "toast";
    node.textContent = message;
    els.toastStack.appendChild(node);
    setTimeout(() => {
      node.classList.add("is-leaving");
      setTimeout(() => node.remove(), 260);
    }, 2100);
  }

  function animateValue(el, target, formatter = (v) => v.toLocaleString()) {
    if (!el) return;
    if (REDUCED_MOTION || !Number.isFinite(target) || target <= 0) {
      el.textContent = formatter(target);
      return;
    }
    const duration = 560;
    const start = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = formatter(Math.round(target * eased));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  function formatK(amount) {
    if (!amount || !Number.isFinite(amount)) return "";
    const k = amount / 1000;
    return Number.isInteger(k) ? `$${k}K` : `$${k.toFixed(1).replace(/\.0$/, "")}K`;
  }

  function levelsFyiUrl(companyName) {
    const slug = String(companyName || "")
      .toLowerCase()
      .replace(/&/g, "and")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
    return `https://www.levels.fyi/companies/${encodeURIComponent(slug)}/salaries/software-engineer`;
  }

  function formatCompHtml(job) {
    const hasSalary = Boolean(job.salary_min && job.salary_max);
    let baseHtml = '<span class="comp-unlisted">Not listed</span>';
    if (hasSalary) {
      const rangeStr =
        job.salary_min === job.salary_max
          ? formatK(job.salary_min)
          : `${formatK(job.salary_min)} – ${formatK(job.salary_max)}`;
      const srcNote = job.comp_source === "ats_structured" ? "Official ATS range" : "From job posting";
      baseHtml = `<span class="comp-base" title="${srcNote}">${escapeHtml(rangeStr)} base</span>`;
    }

    const tags = [];
    if (job.equity_min && job.equity_max) {
      const eqStr =
        job.equity_min === job.equity_max
          ? `+ ${formatK(job.equity_min)} Equity`
          : `+ ${formatK(job.equity_min)}–${formatK(job.equity_max)} Equity`;
      tags.push(`<span class="pill pill-equity" title="Equity disclosed in posting">${escapeHtml(eqStr)}</span>`);
    } else if (job.has_equity) {
      tags.push('<span class="pill pill-equity" title="Posting mentions equity / RSUs / stock options">+ Equity / RSUs</span>');
    }
    if (job.has_bonus) {
      tags.push('<span class="pill pill-bonus" title="Posting mentions performance or sign-on bonus">+ Bonus</span>');
    }
    tags.push(
      `<a class="levels-link" href="${escapeHtml(levelsFyiUrl(job.company))}" target="_blank" rel="noopener noreferrer" title="View crowdsourced Base + Stock/RSU + Bonus on Levels.fyi">Levels.fyi ↗</a>`
    );

    return `${baseHtml}<div class="comp-tags">${tags.join("")}</div>`;
  }

  function renderHeaderAndStats(jobsPayload, meta) {
    const updatedAt = (meta && meta.updated_at) || jobsPayload.updated_at;
    els.lastUpdatedText.textContent = updatedAt ? `Updated ${formatRelative(updatedAt)}` : "Not synced yet";
    document.getElementById("sync-status").title = updatedAt
      ? `Last refresh: ${formatFullDate(updatedAt)}`
      : "No refresh timestamp";

    const total = state.jobs.length;
    const new24h = state.jobs.filter((j) => isJobNew24h(j)).length;
    const new7d = state.jobs.filter((j) => isJobNew7d(j)).length;
    const sweCount = state.jobs.filter((j) => j.level === "Software Engineer").length;
    const seniorCount = state.jobs.filter((j) => j.level === "Senior Software Engineer").length;
    const hiringCos = new Set(state.jobs.map((j) => j.company)).size;
    const monitoredCos = (meta && meta.companies_monitored) || hiringCos;

    const salaryMids = [];
    const sweMids = [];
    const srMids = [];
    let equityCount = 0;
    for (const j of state.jobs) {
      if (j.has_equity || j.equity_min) equityCount++;
      if (j.salary_min && j.salary_max) {
        const mid = Math.round((j.salary_min + j.salary_max) / 2);
        salaryMids.push(mid);
        if (j.level === "Senior Software Engineer") srMids.push(mid);
        else sweMids.push(mid);
      }
    }
    const median = (arr) => {
      if (!arr.length) return 0;
      const s = arr.slice().sort((a, b) => a - b);
      const m = Math.floor(s.length / 2);
      return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2);
    };
    const medAll = median(salaryMids);
    const medSwe = median(sweMids);
    const medSr = median(srMids);

    animateValue(els.statTotal, total);
    els.statLevelSplit.textContent = `${sweCount.toLocaleString()} SWE · ${seniorCount.toLocaleString()} Senior`;
    animateValue(els.statNew24h, new24h);
    animateValue(els.statNew7d, new7d);
    animateValue(els.statCompanies, hiringCos);
    els.companiesTotalBadge.textContent = monitoredCos.toLocaleString();
    els.tabCount24h.textContent = new24h.toLocaleString();

    if (medAll > 0) {
      animateValue(els.statMedianPay, medAll, (v) => formatK(v));
      els.statPaySplit.textContent = `${medSwe ? `SWE ${formatK(medSwe)}` : ""}${medSwe && medSr ? " · " : ""}${medSr ? `Sr ${formatK(medSr)}` : ""} · ${equityCount.toLocaleString()} w/ equity`;
    } else {
      els.statMedianPay.textContent = "—";
      els.statPaySplit.textContent = "Awaiting salary sync";
    }

    if (meta) {
      els.statSourcesHealth.textContent = `${meta.sources_ok}/${meta.companies_monitored} ATS APIs healthy`;
      els.modalSubtitle.textContent =
        `${meta.companies_hiring} of ${meta.companies_monitored} monitored Bay Area tech companies currently have open SWE/Sr. SWE roles · Last synced ${formatFullDate(meta.updated_at)}`;
    }
  }

  function getAllTrackedCompanies() {
    const byName = new Map();
    if (state.meta && Array.isArray(state.meta.companies)) {
      for (const c of state.meta.companies) {
        byName.set(c.name, {
          name: c.name,
          category: c.category || "Tech",
          ats: c.ats || "",
          fyStart: c.fiscal_year_start_month || 1,
          count: 0,
        });
      }
    }
    for (const job of state.jobs) {
      if (!byName.has(job.company)) {
        byName.set(job.company, {
          name: job.company,
          category: job.category || "Tech",
          ats: job.ats || "",
          fyStart: job.fiscal_year_start_month || 1,
          count: 0,
        });
      }
      byName.get(job.company).count++;
    }
    return [...byName.values()];
  }

  function populateFilterSelects() {
    const allCompanies = getAllTrackedCompanies();
    const hiring = allCompanies.filter((c) => c.count > 0).sort((a, b) => a.name.localeCompare(b.name));
    const idle = allCompanies.filter((c) => c.count === 0).sort((a, b) => a.name.localeCompare(b.name));

    const optHtml = (c, includeFy) => {
      const fyPart = includeFy ? ` · FY ${MONTH_SHORT[c.fyStart - 1]}` : "";
      return `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count}${fyPart})</option>`;
    };

    els.companyFilter.innerHTML =
      `<option value="">All Companies (${hiring.length} hiring)</option>` +
      `<optgroup label="Hiring Now (${hiring.length})">${hiring.map((c) => optHtml(c, false)).join("")}</optgroup>` +
      (idle.length
        ? `<optgroup label="Tracked — 0 Open Bay Area SWE (${idle.length})">${idle.map((c) => optHtml(c, false)).join("")}</optgroup>`
        : "");

    if (els.trendsCompanySelect) {
      els.trendsCompanySelect.innerHTML =
        `<option value="">All Tracked Companies (${allCompanies.length})</option>` +
        `<optgroup label="Hiring Now (${hiring.length})">${hiring.map((c) => optHtml(c, true)).join("")}</optgroup>` +
        (idle.length
          ? `<optgroup label="Tracked — 0 Open Roles (${idle.length})">${idle.map((c) => optHtml(c, true)).join("")}</optgroup>`
          : "");
    }
    if (els.trendsCompanyLabel) {
      els.trendsCompanyLabel.textContent = `Companies (${allCompanies.length}):`;
    }

    const categoryCounts = new Map();
    for (const job of state.jobs) {
      categoryCounts.set(job.category, (categoryCounts.get(job.category) || 0) + 1);
    }
    const sortedCategories = [...categoryCounts.entries()].sort((a, b) => b[1] - a[1]);
    els.categoryFilter.innerHTML =
      '<option value="">All Categories</option>' +
      sortedCategories
        .map(([cat, count]) => `<option value="${escapeHtml(cat)}">${escapeHtml(cat)} (${count})</option>`)
        .join("");
  }

  function updateSavedAndAppliedCounts() {
    const activeIds = new Set(state.jobs.map((j) => j.id));
    let savedOpen = 0;
    for (const id of state.saved) {
      if (activeIds.has(id)) savedOpen++;
    }
    let appliedOpen = 0;
    for (const id of state.applied) {
      if (activeIds.has(id)) appliedOpen++;
    }
    els.tabCountSaved.textContent = savedOpen.toLocaleString();
    els.appliedCount.textContent = appliedOpen.toLocaleString();
  }

  function effectiveTime(job) {
    if (job.posted_at) return new Date(job.posted_at).getTime() || 0;
    if (job.is_new_24h && job.first_seen_at) return new Date(job.first_seen_at).getTime() || 0;
    return 0;
  }

  function salaryMid(job) {
    if (job.salary_min && job.salary_max) return (job.salary_min + job.salary_max) / 2;
    return job.salary_max || job.salary_min || 0;
  }

  function syncCompanyControls() {
    if (els.companyFilter) els.companyFilter.value = state.company;
    if (els.trendsCompanySelect) els.trendsCompanySelect.value = state.company;
  }

  function renderFiscalCompanyPills() {
    if (!els.fiscalPills) return;
    const allCompanies = getAllTrackedCompanies();
    const q = state.trendsCompanyQuery.trim().toLowerCase();

    let list = allCompanies.filter((c) => {
      if (state.trendsNonCalOnly && c.fyStart === 1) return false;
      if (q) {
        const hay = `${c.name} ${c.category} fy ${MONTH_SHORT[c.fyStart - 1]}`.toLowerCase();
        return hay.includes(q);
      }
      // Without a search query, show all hiring companies (plus any currently selected 0-job company)
      return c.count > 0 || c.name === state.company;
    });

    // Sort: selected company first (if any), then hiring count desc, then alphabetical
    list.sort((a, b) => {
      if (a.name === state.company) return -1;
      if (b.name === state.company) return 1;
      return b.count - a.count || a.name.localeCompare(b.name);
    });

    const pillsHtml = [
      `<button type="button" class="fiscal-pill ${!state.company ? "active" : ""}" data-fiscal-company="">All (${allCompanies.length})</button>`,
      ...list.map((c) => {
        const fyTag = MONTH_SHORT[c.fyStart - 1];
        const cls = [
          "fiscal-pill",
          state.company === c.name ? "active" : "",
          c.fyStart !== 1 ? "is-custom-fy" : "",
          c.count === 0 ? "is-zero" : "",
        ]
          .filter(Boolean)
          .join(" ");
        return `<button type="button" class="${cls}" data-fiscal-company="${escapeHtml(c.name)}" title="${escapeHtml(c.name)} · ${c.count} open Bay Area SWE roles · FY starts ${fyTag}">${escapeHtml(c.name)}<span class="pill-cnt">${c.count}</span><span class="fy-tag">FY ${fyTag}</span></button>`;
      }),
    ];

    if (q && list.length === 0) {
      pillsHtml.push(`<span class="trends-fiscal-note">No tracked companies match "${escapeHtml(state.trendsCompanyQuery)}"</span>`);
    }
    els.fiscalPills.innerHTML = pillsHtml.join("");
  }

  function getBaseFilteredJobs() {
    const q = state.search.trim().toLowerCase();
    const tokens = q ? q.split(/\s+/).filter(Boolean) : [];

    return state.jobs.filter((job) => {
      if (state.tab === "new24h" && !isJobNew24h(job)) return false;
      if (state.tab === "new7d" && !isJobNew7d(job)) return false;
      if (state.tab === "swe" && job.level !== "Software Engineer") return false;
      if (state.tab === "senior" && job.level !== "Senior Software Engineer") return false;
      if (state.tab === "saved" && !state.saved.has(job.id)) return false;

      if (state.hideApplied && state.applied.has(job.id)) return false;
      if (state.company && job.company !== state.company) return false;
      if (state.region && job.region !== state.region) return false;
      if (state.category && job.category !== state.category) return false;

      if (state.salaryFilter === "listed" && !job.salary_min) return false;
      if (state.salaryFilter === "equity" && !job.has_equity && !job.equity_min) return false;
      if (/^\d+$/.test(state.salaryFilter)) {
        const minThreshold = Number(state.salaryFilter);
        const hi = job.salary_max || job.salary_min || 0;
        if (hi < minThreshold) return false;
      }

      if (tokens.length > 0) {
        const haystack = `${job.title} ${job.company} ${job.location} ${job.department} ${job.category} ${job.region}`.toLowerCase();
        for (const tok of tokens) {
          if (!haystack.includes(tok)) return false;
        }
      }
      return true;
    });
  }

  function renderTrends(baseJobs) {
    if (!window.JobTrends || !els.trendsSvg) return;
    syncCompanyControls();
    renderFiscalCompanyPills();

    const companyMeta =
      state.company && state.meta && Array.isArray(state.meta.companies)
        ? state.meta.companies.find((c) => c.name === state.company)
        : null;
    const companyFyStart = companyMeta ? companyMeta.fiscal_year_start_month || 1 : null;

    const series = window.JobTrends.buildTrendSeries(baseJobs, state.chartMode, state.company, companyFyStart);
    els.trendsScopeBadge.textContent = series.scopeLabel;
    els.trendsFiscalNote.textContent = series.fiscalNote;

    els.trendsInsights.innerHTML = series.insights
      .map(
        (ins) =>
          `<span class="insight-pill ${ins.positive ? "up" : ""}">${escapeHtml(ins.label)}: <strong>${escapeHtml(ins.value)}</strong></span>`
      )
      .join("");

    const selectedKey =
      state.periodFilter && state.periodFilter.mode === state.chartMode ? state.periodFilter.key : null;

    window.JobTrends.renderTrendChart(
      els.trendsSvg,
      els.chartTooltip,
      els.chartStage,
      series,
      selectedKey,
      (bucket) => {
        if (state.periodFilter && state.periodFilter.mode === state.chartMode && state.periodFilter.key === bucket.key) {
          state.periodFilter = null;
          showToast("Cleared period filter");
        } else {
          state.periodFilter = {
            mode: state.chartMode,
            key: bucket.key,
            label: bucket.fullTitle,
            singleCompany: series.singleCompany,
          };
          showToast(`Filtered to ${bucket.fullTitle}`);
        }
        applyFiltersAndRender();
      }
    );
  }

  function renderActiveChips() {
    if (!els.activeFilterChips) return;
    const chips = [];
    if (state.periodFilter) {
      chips.push(
        `<button type="button" class="filter-chip" data-clear-chip="period">Period: ${escapeHtml(state.periodFilter.label)} ✕</button>`
      );
    }
    if (state.company) {
      chips.push(
        `<button type="button" class="filter-chip" data-clear-chip="company">${escapeHtml(state.company)} ✕</button>`
      );
    }
    if (state.salaryFilter) {
      const label =
        state.salaryFilter === "listed"
          ? "Salary Listed"
          : state.salaryFilter === "equity"
            ? "Offers Equity"
            : `${formatK(Number(state.salaryFilter))}+ Base`;
      chips.push(
        `<button type="button" class="filter-chip" data-clear-chip="salary">${escapeHtml(label)} ✕</button>`
      );
    }
    els.activeFilterChips.innerHTML = chips.join("");
  }

  function applyFiltersAndRender(resetPagination = true) {
    const baseJobs = getBaseFilteredJobs();

    // Update interactive trend chart from pre-period filtered jobs so clicking bars stays responsive
    if (state.chartExpanded) {
      renderTrends(baseJobs);
    }

    let list = baseJobs;
    if (state.periodFilter && window.JobTrends) {
      list = list.filter(
        (job) =>
          window.JobTrends.jobPeriodKey(job, state.periodFilter.mode, state.periodFilter.singleCompany) ===
          state.periodFilter.key
      );
    }

    if (state.sort === "salary") {
      list = list.slice().sort((a, b) => salaryMid(b) - salaryMid(a) || effectiveTime(b) - effectiveTime(a));
    } else if (state.sort === "company") {
      list = list.slice().sort((a, b) => a.company.localeCompare(b.company) || effectiveTime(b) - effectiveTime(a));
    } else if (state.sort === "title") {
      list = list.slice().sort((a, b) => a.title.localeCompare(b.title) || a.company.localeCompare(b.company));
    } else {
      list = list.slice().sort((a, b) => {
        const aNew = isJobNew24h(a);
        const bNew = isJobNew24h(b);
        if (aNew !== bNew) return aNew ? -1 : 1;
        return effectiveTime(b) - effectiveTime(a) || a.company.localeCompare(b.company);
      });
    }

    state.filtered = list;
    if (resetPagination) state.visibleCount = PAGE_SIZE;

    const hasActiveFilters = Boolean(
      state.tab !== "all" ||
        state.search ||
        state.company ||
        state.region ||
        state.category ||
        state.salaryFilter ||
        state.periodFilter ||
        state.hideApplied
    );
    els.resetBtn.hidden = !hasActiveFilters;

    renderActiveChips();
    renderJobsTable();
  }

  function renderJobsTable() {
    const total = state.filtered.length;
    const slice = state.filtered.slice(0, state.visibleCount);
    const uniqueCos = new Set(state.filtered.map((j) => j.company)).size;

    els.resultsSummary.textContent =
      total === 0
        ? "No matching positions"
        : `Showing ${slice.length.toLocaleString()} of ${total.toLocaleString()} open positions across ${uniqueCos.toLocaleString()} companies`;

    if (total === 0) {
      els.jobsTbody.innerHTML =
        '<tr><td colspan="7" class="loading-cell">No jobs match your current filters. Try widening the date range or clearing search filters.</td></tr>';
      els.paginationBar.hidden = true;
      return;
    }

    els.jobsTbody.innerHTML = slice
      .map((job, idx) => {
        const isSaved = state.saved.has(job.id);
        const isApplied = state.applied.has(job.id);
        const levelClass = job.level === "Senior Software Engineer" ? "pill-senior" : "pill-swe";
        const levelLabel = job.level === "Senior Software Engineer" ? "Senior SWE" : "SWE";
        const isNew = isJobNew24h(job);
        const precision = getPostedPrecision(job);
        const displayDate = job.posted_at || (isNew ? job.first_seen_at : null);
        const relLabel = displayDate
          ? formatRelative(displayDate, job.posted_at ? precision : "datetime")
          : "Active";
        const postedTag = formatPostedDateTimeTag(job);
        const dateTooltip = job.posted_at
          ? `API Posted: ${formatFullDate(job.posted_at, precision)} | First seen: ${formatFullDate(job.first_seen_at)}`
          : `No posting timestamp from API | First seen: ${formatFullDate(job.first_seen_at)}`;
        const stagger = idx < 18 ? `style="animation-delay:${(idx * 0.018).toFixed(3)}s"` : "";

        return `
          <tr data-job-id="${escapeHtml(job.id)}" class="${isApplied ? "is-applied" : ""}" ${stagger}>
            <td>
              <div class="role-title-row">
                <a class="job-link" href="${escapeHtml(job.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(job.title)}</a>
                ${isNew ? '<span class="pill pill-new">New</span>' : ""}
              </div>
              ${job.department ? `<div class="role-meta">${escapeHtml(job.department)}</div>` : ""}
            </td>
            <td>
              <button type="button" class="company-btn" data-filter-company="${escapeHtml(job.company)}">${escapeHtml(job.company)}</button>
              <span class="category-sub">${escapeHtml(job.category)}</span>
            </td>
            <td>
              <span class="pill ${levelClass}">${levelLabel}</span>
            </td>
            <td class="comp-cell">
              ${formatCompHtml(job)}
            </td>
            <td>
              <span class="loc-primary">${escapeHtml(job.location)}</span>
              <span class="pill pill-region">${escapeHtml(job.region)}</span>
              ${job.workplace_type ? `<span class="pill pill-workplace">${escapeHtml(job.workplace_type)}</span>` : ""}
            </td>
            <td class="date-cell" title="${escapeHtml(dateTooltip)}">
              <span class="date-rel ${isNew ? "date-fresh" : ""}">${escapeHtml(relLabel)}</span>
              <span class="pill-posted-ts ${isNew ? "is-fresh" : ""}">${postedTag.icon} ${escapeHtml(postedTag.text)}</span>
            </td>
            <td class="actions-cell">
              <div class="actions-wrap">
                <button
                  type="button"
                  class="icon-toggle ${isSaved ? "saved-active" : ""}"
                  data-action="save"
                  data-id="${escapeHtml(job.id)}"
                  title="${isSaved ? "Remove bookmark" : "Save job"}"
                  aria-label="Save job"
                >★</button>
                <button
                  type="button"
                  class="icon-toggle ${isApplied ? "applied-active" : ""}"
                  data-action="apply"
                  data-id="${escapeHtml(job.id)}"
                  title="${isApplied ? "Unmark applied" : "Mark as applied"}"
                  aria-label="Mark as applied"
                >✓</button>
                <a class="btn-apply" href="${escapeHtml(job.url)}" target="_blank" rel="noopener noreferrer">Apply ↗</a>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");

    if (slice.length < total) {
      els.paginationBar.hidden = false;
      els.paginationInfo.textContent = `${(total - slice.length).toLocaleString()} more matching jobs`;
    } else {
      els.paginationBar.hidden = true;
    }
  }

  function setTab(tabName) {
    state.tab = tabName;
    document.querySelectorAll(".tab").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    applyFiltersAndRender();
  }

  function exportCsv() {
    if (!state.filtered.length) return;
    const headers = [
      "Company",
      "Title",
      "Level",
      "Base Salary Min (USD)",
      "Base Salary Max (USD)",
      "Equity Min (USD)",
      "Equity Max (USD)",
      "Offers Equity",
      "Offers Bonus",
      "Location",
      "Region",
      "Workplace",
      "Department",
      "Category",
      "Posted At (API)",
      "First Seen",
      "URL",
    ];
    const csvEscape = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = state.filtered.map((j) =>
      [
        j.company,
        j.title,
        j.level,
        j.salary_min || "",
        j.salary_max || "",
        j.equity_min || "",
        j.equity_max || "",
        j.has_equity ? "Yes" : "",
        j.has_bonus ? "Yes" : "",
        j.location,
        j.region,
        j.workplace_type,
        j.department,
        j.category,
        j.posted_at || "",
        j.first_seen_at || "",
        j.url,
      ]
        .map(csvEscape)
        .join(",")
    );
    const csv = [headers.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `bay-area-swe-jobs-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showToast(`Exported ${state.filtered.length.toLocaleString()} jobs to CSV`);
  }

  function renderCompaniesModal() {
    if (!state.meta || !Array.isArray(state.meta.companies)) return;
    const q = els.companyModalSearch.value.trim().toLowerCase();
    const hiringOnly = els.modalHiringOnly.checked;

    const list = state.meta.companies
      .filter((c) => {
        if (hiringOnly && c.matched_count === 0) return false;
        if (q) {
          const hay = `${c.name} ${c.category} ${c.ats}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) => b.matched_count - a.matched_count || a.name.localeCompare(b.name));

    els.companiesTbody.innerHTML = list
      .map((c) => {
        const statusHtml = c.ok
          ? '<span class="status-ok">OK</span>'
          : `<span class="status-warn" title="${escapeHtml(c.error || "Fetch failed")}">Cached</span>`;
        const nameCell =
          c.matched_count > 0
            ? `<button type="button" class="company-btn" data-modal-company="${escapeHtml(c.name)}">${escapeHtml(c.name)}</button>`
            : c.careers_url
              ? `<a href="${escapeHtml(c.careers_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.name)} ↗</a>`
              : escapeHtml(c.name);
        return `
          <tr>
            <td>${nameCell}</td>
            <td>${escapeHtml(c.category)}</td>
            <td><code>${escapeHtml(c.ats)}</code></td>
            <td class="num"><strong>${c.matched_count}</strong></td>
            <td class="num">${c.raw_count}</td>
            <td>${statusHtml}</td>
          </tr>
        `;
      })
      .join("");
  }

  function openCompaniesModal() {
    renderCompaniesModal();
    els.companiesModal.hidden = false;
    els.companyModalSearch.focus();
  }

  function closeCompaniesModal() {
    els.companiesModal.hidden = true;
  }

  function bindEvents() {
    // Quick tabs
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => setTab(btn.dataset.tab));
    });

    // KPI stat cards
    document.querySelectorAll(".stat-card[data-quick]").forEach((card) => {
      card.addEventListener("click", () => setTab(card.dataset.quick));
    });

    if (els.statPayCard) {
      els.statPayCard.addEventListener("click", () => {
        state.salaryFilter = state.salaryFilter === "listed" ? "" : "listed";
        els.salaryFilter.value = state.salaryFilter;
        state.sort = state.salaryFilter ? "salary" : "newest";
        els.sortSelect.value = state.sort;
        applyFiltersAndRender();
        showToast(state.salaryFilter ? "Showing roles with listed salary, highest first" : "Cleared salary filter");
      });
    }

    // Chart mode tabs (Financial Quarters / Monthly / Yearly)
    document.querySelectorAll("[data-chart-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nextMode = btn.dataset.chartMode;
        if (state.chartMode === nextMode) return;
        state.chartMode = nextMode;
        if (state.periodFilter && state.periodFilter.mode !== nextMode) {
          state.periodFilter = null;
        }
        document.querySelectorAll("[data-chart-mode]").forEach((b) => {
          const active = b.dataset.chartMode === nextMode;
          b.classList.toggle("active", active);
          b.setAttribute("aria-selected", String(active));
        });
        applyFiltersAndRender();
      });
    });

    // Toggle chart collapse
    if (els.toggleTrendsBtn) {
      els.toggleTrendsBtn.addEventListener("click", () => {
        state.chartExpanded = !state.chartExpanded;
        els.trendsBody.hidden = !state.chartExpanded;
        els.toggleTrendsBtn.textContent = state.chartExpanded ? "Hide chart" : "Show chart";
        els.toggleTrendsBtn.setAttribute("aria-expanded", String(state.chartExpanded));
        if (state.chartExpanded) {
          renderTrends(getBaseFilteredJobs());
        }
      });
    }

    // Trends company search, dropdown, non-calendar FY toggle, and pills (all 186 tracked companies)
    if (els.trendsCompanySearch) {
      els.trendsCompanySearch.addEventListener("input", (e) => {
        state.trendsCompanyQuery = e.target.value;
        renderFiscalCompanyPills();
      });
    }

    if (els.trendsCompanySelect) {
      els.trendsCompanySelect.addEventListener("change", (e) => {
        state.company = e.target.value;
        state.periodFilter = null;
        syncCompanyControls();
        applyFiltersAndRender();
      });
    }

    if (els.trendsNoncalOnly) {
      els.trendsNoncalOnly.addEventListener("change", (e) => {
        state.trendsNonCalOnly = e.target.checked;
        renderFiscalCompanyPills();
      });
    }

    if (els.fiscalPills) {
      els.fiscalPills.addEventListener("click", (e) => {
        const pill = e.target.closest("[data-fiscal-company]");
        if (!pill) return;
        const co = pill.dataset.fiscalCompany;
        state.company = co;
        state.periodFilter = null;
        syncCompanyControls();
        applyFiltersAndRender();
      });
    }

    // Active filter chips clear
    if (els.activeFilterChips) {
      els.activeFilterChips.addEventListener("click", (e) => {
        const chip = e.target.closest("[data-clear-chip]");
        if (!chip) return;
        const kind = chip.dataset.clearChip;
        if (kind === "period") state.periodFilter = null;
        if (kind === "company") {
          state.company = "";
          state.periodFilter = null;
          syncCompanyControls();
        }
        if (kind === "salary") {
          state.salaryFilter = "";
          els.salaryFilter.value = "";
        }
        applyFiltersAndRender();
      });
    }

    // Debounced search
    let searchTimer = null;
    els.searchInput.addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.search = e.target.value;
        applyFiltersAndRender();
      }, 120);
    });

    // Keyboard shortcut: "/" focuses search, Escape closes modal
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "SELECT") {
        e.preventDefault();
        els.searchInput.focus();
      } else if (e.key === "Escape" && !els.companiesModal.hidden) {
        closeCompaniesModal();
      }
    });

    els.companyFilter.addEventListener("change", (e) => {
      state.company = e.target.value;
      state.periodFilter = null;
      syncCompanyControls();
      applyFiltersAndRender();
    });

    els.regionFilter.addEventListener("change", (e) => {
      state.region = e.target.value;
      applyFiltersAndRender();
    });

    els.categoryFilter.addEventListener("change", (e) => {
      state.category = e.target.value;
      applyFiltersAndRender();
    });

    els.salaryFilter.addEventListener("change", (e) => {
      state.salaryFilter = e.target.value;
      applyFiltersAndRender();
    });

    els.sortSelect.addEventListener("change", (e) => {
      state.sort = e.target.value;
      applyFiltersAndRender();
    });

    els.hideAppliedToggle.addEventListener("change", (e) => {
      state.hideApplied = e.target.checked;
      applyFiltersAndRender();
    });

    els.resetBtn.addEventListener("click", () => {
      state.search = "";
      state.company = "";
      state.region = "";
      state.category = "";
      state.salaryFilter = "";
      state.periodFilter = null;
      state.hideApplied = false;
      state.trendsCompanyQuery = "";
      state.trendsNonCalOnly = false;
      els.searchInput.value = "";
      syncCompanyControls();
      if (els.trendsCompanySearch) els.trendsCompanySearch.value = "";
      if (els.trendsNoncalOnly) els.trendsNoncalOnly.checked = false;
      els.regionFilter.value = "";
      els.categoryFilter.value = "";
      els.salaryFilter.value = "";
      els.hideAppliedToggle.checked = false;
      setTab("all");
      showToast("All filters reset");
    });

    els.loadMoreBtn.addEventListener("click", () => {
      state.visibleCount += PAGE_SIZE;
      renderJobsTable();
    });

    els.exportCsvBtn.addEventListener("click", exportCsv);

    els.themeToggle.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "dark";
      applyTheme(current === "dark" ? "light" : "dark");
    });

    // Table delegated clicks (save, mark applied, filter by company)
    els.jobsTbody.addEventListener("click", (e) => {
      const companyBtn = e.target.closest("[data-filter-company]");
      if (companyBtn) {
        state.company = companyBtn.dataset.filterCompany;
        state.periodFilter = null;
        syncCompanyControls();
        applyFiltersAndRender();
        return;
      }

      const actionBtn = e.target.closest("[data-action]");
      if (!actionBtn) return;
      const { action, id } = actionBtn.dataset;
      if (action === "save") {
        if (state.saved.has(id)) {
          state.saved.delete(id);
          showToast("Removed from saved jobs");
        } else {
          state.saved.add(id);
          showToast("Saved to bookmarks ★");
        }
        writeJsonStorage(STORAGE_SAVED, [...state.saved]);
      } else if (action === "apply") {
        if (state.applied.has(id)) {
          state.applied.delete(id);
          showToast("Unmarked as applied");
        } else {
          state.applied.add(id);
          showToast("Marked as applied ✓");
        }
        writeJsonStorage(STORAGE_APPLIED, [...state.applied]);
      }
      updateSavedAndAppliedCounts();
      applyFiltersAndRender(false);
    });

    // Companies modal
    els.openCompaniesBtn.addEventListener("click", openCompaniesModal);
    els.statCompaniesCard.addEventListener("click", openCompaniesModal);
    els.closeModalBtn.addEventListener("click", closeCompaniesModal);
    els.companiesModal.addEventListener("click", (e) => {
      if (e.target === els.companiesModal) closeCompaniesModal();
    });
    els.companyModalSearch.addEventListener("input", renderCompaniesModal);
    els.modalHiringOnly.addEventListener("change", renderCompaniesModal);
    els.companiesTbody.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-modal-company]");
      if (!btn) return;
      state.company = btn.dataset.modalCompany;
      state.periodFilter = null;
      syncCompanyControls();
      closeCompaniesModal();
      applyFiltersAndRender();
    });
  }

  initTheme();
  bindEvents();
  loadData();
})();
