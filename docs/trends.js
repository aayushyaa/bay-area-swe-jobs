/* Pure fiscal-quarter math, trend aggregation, and animated SVG chart renderer (Browser + Node testable). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.JobTrends = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const MONTH_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const SVG_NS = "http://www.w3.org/2000/svg";

  function parseUtcDate(isoStr) {
    if (!isoStr) return null;
    const dt = new Date(isoStr);
    return Number.isNaN(dt.getTime()) ? null : dt;
  }

  /**
   * Map a UTC posting date to a company's true financial quarter.
   * SEC convention: a fiscal year is named for the calendar year in which it ends.
   * Example: NVIDIA (fyStartMonth = 2, Feb-Jan) in Dec 2026 -> FY27 Q4 (Nov-Jan).
   * Example: Microsoft (fyStartMonth = 7, Jul-Jun) in Dec 2026 -> FY27 Q2 (Oct-Dec).
   * Example: Amazon (fyStartMonth = 1, Jan-Dec) in Dec 2026 -> FY26 Q4 (Oct-Dec).
   */
  function computeCompanyFiscalQuarter(isoStr, fyStartMonth) {
    const dt = parseUtcDate(isoStr);
    if (!dt) return null;
    const fyStart = fyStartMonth >= 1 && fyStartMonth <= 12 ? fyStartMonth : 1;
    const year = dt.getUTCFullYear();
    const month = dt.getUTCMonth() + 1; // 1..12

    const offset = (month - fyStart + 12) % 12;
    const quarter = Math.floor(offset / 3) + 1; // 1..4
    const fy = fyStart === 1 ? year : month >= fyStart ? year + 1 : year;
    const fyShort = String(fy).slice(-2);

    const qStartIdx = (fyStart - 1 + (quarter - 1) * 3) % 12;
    const qEndIdx = (qStartIdx + 2) % 12;
    const monthsRange = `${MONTH_SHORT[qStartIdx]}–${MONTH_SHORT[qEndIdx]}`;

    return {
      fy,
      quarter,
      qKey: `FQ${quarter}`,
      fyKey: `FY${fyShort}-Q${quarter}`,
      fyLabel: `FY${fyShort} Q${quarter}`,
      monthsRange,
      sortKey: fy * 10 + quarter,
    };
  }

  function describeFiscalCalendar(fyStartMonth) {
    const startIdx = ((fyStartMonth || 1) - 1 + 12) % 12;
    const endIdx = (startIdx + 11) % 12;
    const nowFq = computeCompanyFiscalQuarter(new Date().toISOString(), fyStartMonth || 1);
    const kind = startIdx === 0 ? "Calendar FY" : "Fiscal Year";
    return `${kind}: ${MONTH_SHORT[startIdx]}–${MONTH_SHORT[endIdx]} · Current: ${nowFq ? nowFq.fyLabel : ""}`;
  }

  function jobPeriodKey(job, mode, singleCompanyMode) {
    if (!job.posted_at) return null;
    const dt = parseUtcDate(job.posted_at);
    if (!dt) return null;
    const y = dt.getUTCFullYear();
    const m = dt.getUTCMonth() + 1;

    if (mode === "yearly") {
      return String(y);
    }
    if (mode === "monthly") {
      return `${y}-${String(m).padStart(2, "0")}`;
    }
    // quarterly
    const fq = computeCompanyFiscalQuarter(job.posted_at, job.fiscal_year_start_month || 1);
    if (!fq) return null;
    return singleCompanyMode ? fq.fyKey : fq.qKey;
  }

  function buildTrendSeries(jobs, mode, selectedCompany, companyFyStart) {
    const datedJobs = jobs.filter((j) => Boolean(j.posted_at));
    const singleCompany = Boolean(selectedCompany);
    const fyStart = companyFyStart || (singleCompany && jobs[0] ? jobs[0].fiscal_year_start_month || 1 : 1);

    const buckets = [];
    let scopeLabel = singleCompany ? selectedCompany : "All Companies";
    let fiscalNote = "";

    if (mode === "quarterly") {
      if (singleCompany) {
        fiscalNote = describeFiscalCalendar(fyStart);
        const map = new Map();
        for (const job of datedJobs) {
          const fq = computeCompanyFiscalQuarter(job.posted_at, job.fiscal_year_start_month || fyStart);
          if (!fq) continue;
          if (!map.has(fq.fyKey)) {
            map.set(fq.fyKey, {
              key: fq.fyKey,
              label: fq.fyLabel,
              subLabel: fq.monthsRange,
              fullTitle: `${selectedCompany} ${fq.fyLabel} (${fq.monthsRange})`,
              sortKey: fq.sortKey,
              swe: 0,
              senior: 0,
              total: 0,
            });
          }
          const b = map.get(fq.fyKey);
          if (job.level === "Senior Software Engineer") b.senior++;
          else b.swe++;
          b.total++;
        }
        const sorted = [...map.values()].sort((a, b) => a.sortKey - b.sortKey).slice(-8);
        buckets.push(...sorted);
      } else {
        fiscalNote = "Each job mapped to its company's own Fiscal Quarter (FQ1–FQ4)";
        const qNames = [
          { key: "FQ1", label: "Company Q1", subLabel: "FY Start", fullTitle: "Company Fiscal Q1 (Budget Reset)" },
          { key: "FQ2", label: "Company Q2", subLabel: "Mid-H1", fullTitle: "Company Fiscal Q2" },
          { key: "FQ3", label: "Company Q3", subLabel: "Mid-H2", fullTitle: "Company Fiscal Q3" },
          { key: "FQ4", label: "Company Q4", subLabel: "FY Close", fullTitle: "Company Fiscal Q4" },
        ];
        const map = new Map(qNames.map((q) => [q.key, { ...q, swe: 0, senior: 0, total: 0 }]));
        for (const job of datedJobs) {
          const fq = computeCompanyFiscalQuarter(job.posted_at, job.fiscal_year_start_month || 1);
          if (!fq) continue;
          const b = map.get(fq.qKey);
          if (!b) continue;
          if (job.level === "Senior Software Engineer") b.senior++;
          else b.swe++;
          b.total++;
        }
        buckets.push(...map.values());
      }
    } else if (mode === "monthly") {
      fiscalNote = "Last 14 months of open postings by official API posted date";
      // Anchor at current month (or latest job month) and build continuous 14-month sequence
      const now = new Date();
      let endYear = now.getUTCFullYear();
      let endMonth = now.getUTCMonth() + 1;
      for (const job of datedJobs) {
        const dt = parseUtcDate(job.posted_at);
        if (!dt) continue;
        const ym = dt.getUTCFullYear() * 12 + dt.getUTCMonth();
        if (ym > endYear * 12 + (endMonth - 1)) {
          endYear = dt.getUTCFullYear();
          endMonth = dt.getUTCMonth() + 1;
        }
      }

      const map = new Map();
      const monthCount = 14;
      for (let i = monthCount - 1; i >= 0; i--) {
        const d = new Date(Date.UTC(endYear, endMonth - 1 - i, 1));
        const y = d.getUTCFullYear();
        const m = d.getUTCMonth() + 1;
        const key = `${y}-${String(m).padStart(2, "0")}`;
        map.set(key, {
          key,
          label: MONTH_SHORT[m - 1],
          subLabel: m === 1 || i === monthCount - 1 || i === 0 ? String(y) : "",
          fullTitle: `${MONTH_SHORT[m - 1]} ${y}`,
          swe: 0,
          senior: 0,
          total: 0,
        });
      }

      for (const job of datedJobs) {
        const key = jobPeriodKey(job, "monthly", false);
        const b = map.get(key);
        if (!b) continue;
        if (job.level === "Senior Software Engineer") b.senior++;
        else b.swe++;
        b.total++;
      }
      buckets.push(...map.values());
    } else {
      // yearly
      fiscalNote = "Open Bay Area SWE & Senior SWE roles grouped by posting year";
      const map = new Map();
      for (const job of datedJobs) {
        const dt = parseUtcDate(job.posted_at);
        if (!dt) continue;
        const y = dt.getUTCFullYear();
        if (y < 2020) continue;
        const key = String(y);
        if (!map.has(key)) {
          map.set(key, {
            key,
            label: key,
            subLabel: "",
            fullTitle: `Year ${key}`,
            swe: 0,
            senior: 0,
            total: 0,
          });
        }
        const b = map.get(key);
        if (job.level === "Senior Software Engineer") b.senior++;
        else b.swe++;
        b.total++;
      }
      const sorted = [...map.values()].sort((a, b) => Number(a.key) - Number(b.key));
      buckets.push(...sorted);
    }

    // Compute deltas & insights
    for (let i = 0; i < buckets.length; i++) {
      const prev = i > 0 ? buckets[i - 1].total : 0;
      const cur = buckets[i].total;
      buckets[i].deltaPct = prev > 0 ? Math.round(((cur - prev) / prev) * 100) : null;
    }

    const nonZero = buckets.filter((b) => b.total > 0);
    const peak = nonZero.reduce((best, b) => (!best || b.total > best.total ? b : best), null);
    const totalDated = buckets.reduce((acc, b) => acc + b.total, 0);
    const totalSenior = buckets.reduce((acc, b) => acc + b.senior, 0);
    const seniorShare = totalDated > 0 ? Math.round((totalSenior / totalDated) * 100) : 0;

    const insights = [];
    if (peak) {
      insights.push({
        label: `Peak: ${peak.fullTitle}`,
        value: `${peak.total.toLocaleString()} roles`,
        positive: true,
      });
    }
    if (totalDated > 0) {
      insights.push({
        label: "Senior Mix",
        value: `${seniorShare}%`,
        positive: false,
      });
    }

    return { buckets, scopeLabel, fiscalNote, insights, singleCompany };
  }

  function svgEl(tag, attrs) {
    const el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        el.setAttribute(k, String(v));
      }
    }
    return el;
  }

  function smoothPath(points) {
    if (!points.length) return "";
    if (points.length === 1) return `M ${points[0].x} ${points[0].y}`;
    let d = `M ${points[0].x.toFixed(1)} ${points[0].y.toFixed(1)}`;
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[Math.max(0, i - 1)];
      const p1 = points[i];
      const p2 = points[i + 1];
      const p3 = points[Math.min(points.length - 1, i + 2)];
      const cp1x = p1.x + (p2.x - p0.x) / 6;
      const cp1y = p1.y + (p2.y - p0.y) / 6;
      const cp2x = p2.x - (p3.x - p1.x) / 6;
      const cp2y = p2.y - (p3.y - p1.y) / 6;
      d += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2.x.toFixed(1)} ${p2.y.toFixed(1)}`;
    }
    return d;
  }

  function renderTrendChart(svg, tooltip, stage, series, selectedPeriodKey, onSelectBucket) {
    svg.innerHTML = "";
    const buckets = series.buckets || [];
    const W = 920;
    const H = 250;
    const pad = { top: 24, right: 24, bottom: 48, left: 46 };
    const plotW = W - pad.left - pad.right;
    const plotH = H - pad.top - pad.bottom;

    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);

    if (!buckets.length || buckets.every((b) => b.total === 0)) {
      const empty = svgEl("text", {
        x: W / 2,
        y: H / 2,
        "text-anchor": "middle",
        class: "chart-axis-text",
      });
      empty.textContent = series.singleCompany
        ? `No currently open Bay Area SWE/Sr. SWE postings for ${series.scopeLabel} under active filters.`
        : "No dated job postings match the current filters.";
      svg.appendChild(empty);
      tooltip.hidden = true;
      return;
    }

    // Gradients
    const defs = svgEl("defs");
    const areaGrad = svgEl("linearGradient", { id: "trendAreaGrad", x1: "0", y1: "0", x2: "0", y2: "1" });
    areaGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": "#34d399", "stop-opacity": "0.24" }));
    areaGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": "#34d399", "stop-opacity": "0.0" }));
    defs.appendChild(areaGrad);

    const sweGrad = svgEl("linearGradient", { id: "barSweGrad", x1: "0", y1: "0", x2: "0", y2: "1" });
    sweGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": "#38bdf8", "stop-opacity": "0.95" }));
    sweGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": "#0284c7", "stop-opacity": "0.85" }));
    defs.appendChild(sweGrad);

    const srGrad = svgEl("linearGradient", { id: "barSeniorGrad", x1: "0", y1: "0", x2: "0", y2: "1" });
    srGrad.appendChild(svgEl("stop", { offset: "0%", "stop-color": "#c084fc", "stop-opacity": "0.95" }));
    srGrad.appendChild(svgEl("stop", { offset: "100%", "stop-color": "#7c3aed", "stop-opacity": "0.85" }));
    defs.appendChild(srGrad);
    svg.appendChild(defs);

    const maxVal = Math.max(...buckets.map((b) => b.total), 1);
    const niceStep = Math.max(1, Math.ceil(maxVal / 4 / 5) * 5);
    const yMax = maxVal <= 4 ? Math.max(4, maxVal) : Math.ceil(maxVal / niceStep) * niceStep;

    // Horizontal grid lines + Y axis labels
    const ticks = 4;
    for (let i = 0; i <= ticks; i++) {
      const val = Math.round((yMax / ticks) * i);
      const y = pad.top + plotH - (val / yMax) * plotH;
      svg.appendChild(svgEl("line", { x1: pad.left, y1: y, x2: W - pad.right, y2: y, class: "chart-grid-line" }));
      const txt = svgEl("text", { x: pad.left - 8, y: y + 4, "text-anchor": "end", class: "chart-axis-text" });
      txt.textContent = val.toLocaleString();
      svg.appendChild(txt);
    }

    const slotW = plotW / buckets.length;
    const barW = Math.min(54, Math.max(18, slotW * 0.56));
    const points = [];

    buckets.forEach((b, idx) => {
      const cx = pad.left + slotW * idx + slotW / 2;
      const totalH = (b.total / yMax) * plotH;
      const sweH = (b.swe / yMax) * plotH;
      const seniorH = (b.senior / yMax) * plotH;
      const topY = pad.top + plotH - totalH;
      points.push({ x: cx, y: topY });

      const g = svgEl("g", {
        class: `chart-bar-group${selectedPeriodKey === b.key ? " is-selected" : ""}`,
        tabindex: "0",
        role: "button",
        "aria-label": `${b.fullTitle}: ${b.total} jobs`,
      });

      // Hover hit target column
      g.appendChild(
        svgEl("rect", {
          x: pad.left + slotW * idx + 2,
          y: pad.top,
          width: Math.max(slotW - 4, 10),
          height: plotH,
          rx: 6,
          class: "chart-bar-bg",
        })
      );

      const delay = `${(idx * 0.035).toFixed(3)}s`;

      // SWE bar (bottom)
      if (sweH > 0) {
        const rSwe = svgEl("rect", {
          x: cx - barW / 2,
          y: pad.top + plotH - sweH,
          width: barW,
          height: sweH,
          rx: seniorH > 0 ? 0 : 4,
          fill: "url(#barSweGrad)",
          class: "chart-bar-rect",
          style: `animation-delay: ${delay}`,
        });
        g.appendChild(rSwe);
      }

      // Senior SWE bar (stacked top)
      if (seniorH > 0) {
        const rSr = svgEl("rect", {
          x: cx - barW / 2,
          y: topY,
          width: barW,
          height: seniorH,
          rx: 4,
          fill: "url(#barSeniorGrad)",
          class: "chart-bar-rect",
          style: `animation-delay: ${delay}`,
        });
        g.appendChild(rSr);
      }

      // Value label above bar
      if (b.total > 0) {
        const vTxt = svgEl("text", {
          x: cx,
          y: Math.max(pad.top - 4, topY - 7),
          "text-anchor": "middle",
          class: "chart-bar-value",
        });
        vTxt.textContent = b.total.toLocaleString();
        g.appendChild(vTxt);
      }

      // X axis labels
      const xLabel = svgEl("text", {
        x: cx,
        y: pad.top + plotH + 19,
        "text-anchor": "middle",
        class: "chart-x-label",
      });
      xLabel.textContent = b.label;
      g.appendChild(xLabel);

      if (b.subLabel) {
        const sub = svgEl("text", {
          x: cx,
          y: pad.top + plotH + 34,
          "text-anchor": "middle",
          class: "chart-x-sub",
        });
        sub.textContent = b.subLabel;
        g.appendChild(sub);
      }

      // Hover tooltip + click-to-filter
      const showTip = () => {
        const srPct = b.total > 0 ? Math.round((b.senior / b.total) * 100) : 0;
        const deltaHtml =
          b.deltaPct !== null
            ? `<span class="tt-delta ${b.deltaPct >= 0 ? "pos" : "neg"}">${b.deltaPct >= 0 ? "+" : ""}${b.deltaPct}% vs prev</span>`
            : "";
        const isSel = selectedPeriodKey === b.key;
        tooltip.innerHTML = `
          <div class="tt-title">${b.fullTitle}</div>
          ${deltaHtml ? `<div class="tt-sub">${deltaHtml}</div>` : ""}
          <div class="tt-row"><span><span class="legend-dot dot-swe"></span> Software Engineer</span><strong>${b.swe.toLocaleString()}</strong></div>
          <div class="tt-row"><span><span class="legend-dot dot-senior"></span> Senior SWE (${srPct}%)</span><strong>${b.senior.toLocaleString()}</strong></div>
          <div class="tt-row tt-total"><span>Total Open Roles</span><strong>${b.total.toLocaleString()}</strong></div>
          <div class="tt-hint">${isSel ? "Click to clear period filter" : "Click bar to filter job list"}</div>
        `;
        tooltip.hidden = false;

        const stageRect = stage.getBoundingClientRect();
        const relX = (cx / W) * stageRect.width;
        const ttW = tooltip.offsetWidth || 205;
        const clampedX = Math.max(10, Math.min(stageRect.width - ttW - 10, relX - ttW / 2));
        tooltip.style.transform = `translate(${Math.round(clampedX)}px, 4px)`;
      };

      g.addEventListener("mouseenter", showTip);
      g.addEventListener("focus", showTip);
      g.addEventListener("mouseleave", () => {
        tooltip.hidden = true;
      });
      g.addEventListener("blur", () => {
        tooltip.hidden = true;
      });
      g.addEventListener("click", () => onSelectBucket(b));
      g.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          onSelectBucket(b);
        }
      });

      svg.appendChild(g);
    });

    // Smooth trend spline + subtle gradient area overlay
    if (points.length >= 2) {
      const lineD = smoothPath(points);
      const baseY = pad.top + plotH;
      const areaD = `${lineD} L ${points[points.length - 1].x.toFixed(1)} ${baseY} L ${points[0].x.toFixed(1)} ${baseY} Z`;

      svg.appendChild(svgEl("path", { d: areaD, fill: "url(#trendAreaGrad)", class: "chart-trend-area" }));

      const linePath = svgEl("path", { d: lineD, class: "chart-trend-line" });
      svg.appendChild(linePath);
      try {
        const len = Math.ceil(linePath.getTotalLength());
        linePath.style.setProperty("--path-len", String(len));
      } catch {
        // Fallback uses CSS default
      }

      for (const pt of points) {
        svg.appendChild(svgEl("circle", { cx: pt.x, cy: pt.y, r: 3.4, class: "chart-trend-dot" }));
      }
    }
  }

  return {
    computeCompanyFiscalQuarter,
    describeFiscalCalendar,
    jobPeriodKey,
    buildTrendSeries,
    renderTrendChart,
  };
});
