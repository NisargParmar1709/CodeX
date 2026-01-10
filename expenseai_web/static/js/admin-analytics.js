(() => {
  const palette = {
    primary: '#0ea5e9',
    secondary: '#22c55e',
    amber: '#f59e0b',
    danger: '#ef4444',
    muted: '#94a3b8',
    surface: '#0b162b',
  };

  const charts = {};
  let heatmapChart = null;

  const ready = (fn) => {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', fn);
    } else {
      fn();
    }
  };

  const fmtCurrency = (value) => {
    if (value === null || value === undefined) return '—';
    return new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(value || 0);
  };

  const fmtCompact = (value) => new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(value || 0);
  const fmtPct = (value) => `${(value * 100).toFixed(1)}%`;

  const setText = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  };

  const destroyChart = (id) => {
    if (charts[id]) {
      charts[id].destroy();
      delete charts[id];
    }
  };

  const makeChart = (id, config) => {
    const ctx = document.getElementById(id);
    if (!ctx || !window.Chart) return;
    const defaultHeight = parseInt(ctx.dataset.height || '320', 10);
    ctx.style.height = `${defaultHeight}px`;
    ctx.height = defaultHeight;
    destroyChart(id);
    charts[id] = new Chart(ctx, config);
  };

  const renderHeatmap = (heatmap) => {
    const el = document.getElementById('chart-heatmap');
    if (!el || !window.echarts) return;
    if (!heatmapChart) {
      heatmapChart = echarts.init(el, null, { renderer: 'canvas' });
      window.addEventListener('resize', () => heatmapChart && heatmapChart.resize(), { passive: true });
    }

    const hours = Array.from({ length: 24 }, (_, i) => `${i}:00`);
    const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const heatData = [];
    (heatmap || []).forEach((row, d) => {
      row.forEach((val, h) => { heatData.push([h, d, val]); });
    });

    heatmapChart.setOption({
      backgroundColor: 'transparent',
      tooltip: { position: 'top' },
      grid: { left: 60, top: 24, right: 20, bottom: 28 },
      xAxis: { type: 'category', data: hours, splitArea: { show: true }, axisLabel: { color: '#0f172a', interval: 3 }, axisLine: { lineStyle: { color: 'rgba(15,23,42,0.12)' } } },
      yAxis: { type: 'category', data: days, splitArea: { show: true }, axisLabel: { color: '#0f172a' }, axisLine: { lineStyle: { color: 'rgba(15,23,42,0.12)' } } },
      visualMap: { min: 0, max: Math.max(...heatData.map((r) => r[2]), 1), calculable: true, orient: 'horizontal', left: 'center', bottom: 0, textStyle: { color: '#0f172a' } },
      series: [{ name: 'Invoices', type: 'heatmap', data: heatData, label: { show: false }, emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(0, 0, 0, 0.2)' } } }],
    });
  };

  const renderEvents = (events) => {
    const container = document.getElementById('events-list');
    if (!container) return;
    container.innerHTML = '';
    (events || []).forEach((evt) => {
      const row = document.createElement('div');
      row.className = 'event';
      row.innerHTML = `<div><strong>${evt.type}</strong><div class="text-muted small">Invoice #${evt.invoice_id}</div></div><small>${new Date(evt.created_at || '').toLocaleString()}</small>`;
      container.appendChild(row);
    });
  };

  const renderFindings = (findings) => {
    const row = document.getElementById('findings-row');
    if (!row) return;
    row.innerHTML = '';
    const severities = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'];
    severities.forEach((sev) => {
      const count = findings?.[sev] || findings?.[sev.toLowerCase()] || 0;
      const badge = document.createElement('span');
      badge.className = `badge-severity ${sev}`;
      badge.textContent = `${sev}: ${count}`;
      row.appendChild(badge);
    });
  };

  const renderMetaPill = (id, text) => {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  };

  const render = (data) => {
    if (!data) return;
    const trend = data.trend || [];
    const processing = data.status?.processing || [];
    const compliance = data.status?.compliance || [];
    const riskStatus = data.status?.risk || [];
    const vendors = data.vendors || [];
    const hsn = data.hsn || [];
    const agingBuckets = data.aging?.buckets || {};
    const heatmap = data.heatmap || [];

    setText('metric-total-amount', fmtCurrency(data.totals?.amount));
    setText('metric-total-count', fmtCompact(data.totals?.count));
    setText('metric-ready-ratio', `${fmtPct(data.totals?.ready_ratio || 0)} ready`);
    setText('metric-overdue-amount', fmtCurrency(data.overdue?.amount));
    setText('metric-overdue-count', `${fmtCompact(data.overdue?.count)} cases`);
    setText('metric-avg-age', `${data.aging?.avg_age_days || 0}`);
    setText('metric-risk', (data.risk?.avg ?? 0).toFixed(2));
    setText('metric-confidence', (data.processing?.avg_confidence ?? 0).toFixed(2));
    setText('metric-processing', `${(data.processing?.avg_hours ?? 0).toFixed(1)} hrs to ready`);
    setText('metric-cadence', `${data.window?.days || 0}d · ${data.window?.cadence || ''}`);

    // Trend chart
    makeChart('chart-trend', {
      type: 'bar',
      data: {
        labels: trend.map((t) => t.bucket),
        datasets: [
          { type: 'line', label: 'Amount', data: trend.map((t) => t.amount), borderColor: palette.primary, backgroundColor: 'rgba(14,165,233,0.18)', tension: 0.3, fill: true, yAxisID: 'y1' },
          { type: 'bar', label: 'Invoices', data: trend.map((t) => t.count), backgroundColor: palette.secondary, borderRadius: 10, yAxisID: 'y' },
          { type: 'bar', label: 'Ready', data: trend.map((t) => t.ready), backgroundColor: palette.amber, borderRadius: 10, yAxisID: 'y' },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: '#0f172a' } } },
        scales: {
          x: { grid: { color: 'rgba(15,23,42,0.08)' }, ticks: { color: '#0f172a' } },
          y: { position: 'left', grid: { color: 'rgba(15,23,42,0.08)' }, ticks: { color: '#0f172a' }, beginAtZero: true },
          y1: { position: 'right', grid: { display: false }, ticks: { color: '#0f172a' }, beginAtZero: true },
        },
      },
    });

    // Processing donut
    makeChart('chart-processing', {
      type: 'doughnut',
      data: {
        labels: processing.map((s) => s.status),
        datasets: [{ data: processing.map((s) => s.count), backgroundColor: [palette.secondary, palette.primary, palette.amber, palette.danger, palette.muted] }],
      },
      options: { responsive: true, plugins: { legend: { position: 'bottom', labels: { color: '#0f172a' } } }, cutout: '60%' },
    });
    const readyCount = processing.find((s) => (s.status || '').toUpperCase() === 'READY')?.count || 0;
    renderMetaPill('meta-processing', `${fmtPct(readyCount / (data.totals?.count || 1))} ready rate`);

    // Compliance + risk donut
    makeChart('chart-compliance', {
      type: 'doughnut',
      data: {
        labels: compliance.map((s) => s.status),
        datasets: [{ data: compliance.map((s) => s.count), backgroundColor: [palette.secondary, palette.primary, palette.amber, palette.danger, palette.muted] }],
      },
      options: { responsive: true, plugins: { legend: { position: 'bottom', labels: { color: '#0f172a' } } }, cutout: '58%' },
    });
    const riskBuckets = data.risk?.buckets || {};
    const metaRisk = document.getElementById('meta-risk');
    if (metaRisk) {
      metaRisk.innerHTML = '';
      ['low', 'medium', 'high', 'critical'].forEach((bucket) => {
        const pill = document.createElement('span');
        pill.className = 'meta-pill';
        pill.textContent = `${bucket.toUpperCase()}: ${riskBuckets[bucket] || 0}`;
        metaRisk.appendChild(pill);
      });
    }

    // Aging bands
    const bands = ['0-30', '31-60', '61-90', '90+'];
    makeChart('chart-aging', {
      type: 'bar',
      data: {
        labels: bands,
        datasets: [
          { label: 'Invoices', data: bands.map((b) => agingBuckets[b] || 0), backgroundColor: palette.primary, borderRadius: 10 },
        ],
      },
      options: { responsive: true, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: '#0f172a' }, grid: { color: 'rgba(15,23,42,0.08)' } }, y: { ticks: { color: '#0f172a' }, beginAtZero: true, grid: { color: 'rgba(15,23,42,0.08)' } } } },
    });

    // Vendors horizontal
    makeChart('chart-vendors', {
      type: 'bar',
      data: {
        labels: vendors.map((v) => v.vendor),
        datasets: [{ label: 'Spend', data: vendors.map((v) => v.amount), backgroundColor: palette.secondary, borderRadius: 12 }],
      },
      options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: '#0f172a' }, beginAtZero: true, grid: { color: 'rgba(15,23,42,0.08)' } }, y: { ticks: { color: '#0f172a' }, grid: { color: 'transparent' } } } },
    });

    // HSN breakdown
    makeChart('chart-hsn', {
      type: 'bar',
      data: {
        labels: hsn.map((h) => h.code),
        datasets: [{ label: 'Spend', data: hsn.map((h) => h.amount), backgroundColor: palette.primary, borderRadius: 10 }],
      },
      options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: '#0f172a' }, beginAtZero: true, grid: { color: 'rgba(15,23,42,0.08)' } }, y: { ticks: { color: '#0f172a' }, grid: { color: 'transparent' } } } },
    });

    // Assignee load
    const assignees = data.assignees || [];
    makeChart('chart-assignees', {
      type: 'bar',
      data: { labels: assignees.map((a) => a.name), datasets: [{ label: 'Invoices', data: assignees.map((a) => a.count), backgroundColor: palette.amber, borderRadius: 10 }] },
      options: { indexAxis: 'y', responsive: true, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: '#0f172a' }, beginAtZero: true, grid: { color: 'rgba(15,23,42,0.08)' } }, y: { ticks: { color: '#0f172a' }, grid: { color: 'transparent' } } } },
    });

    renderHeatmap(heatmap);
    renderEvents(data.events || []);
    renderFindings(data.findings || {});
  };

  ready(() => {
    const state = { days: 90, cadence: 'week', loading: false };
    const livePill = document.getElementById('live-pill');

    const setLive = (status) => {
      if (!livePill) return;
      if (status === 'online') {
        livePill.innerHTML = '<span class="spinner-grow spinner-grow-sm me-1"></span> Live';
        livePill.classList.remove('text-warning');
      } else {
        livePill.innerHTML = '<i class="bi bi-wifi-off me-1"></i> Offline';
        livePill.classList.add('text-warning');
      }
    };

    const fetchData = async () => {
      state.loading = true;
      try {
        const res = await fetch(`/admin/analytics/data?days=${state.days}&cadence=${state.cadence}`);
        const payload = await res.json();
        render(payload);
      } catch (err) {
        console.error('Failed to load analytics data', err);
        setLive('offline');
      } finally {
        state.loading = false;
      }
    };

    const debounce = (fn, delay) => {
      let t;
      return (...args) => {
        clearTimeout(t);
        t = setTimeout(() => fn(...args), delay);
      };
    };

    const scheduleRefresh = debounce(() => {
      if (!state.loading) fetchData();
    }, 1500);

    const rangeSelect = document.getElementById('rangeSelect');
    if (rangeSelect) {
      rangeSelect.addEventListener('change', (e) => {
        state.days = parseInt(e.target.value, 10);
        fetchData();
      });
    }

    Array.from(document.querySelectorAll('.pill-btn')).forEach((btn) => {
      btn.addEventListener('click', () => {
        Array.from(document.querySelectorAll('.pill-btn')).forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        state.cadence = btn.dataset.cadence;
        fetchData();
      });
    });

    try {
      const sse = new EventSource('/events/stream');
      sse.onopen = () => setLive('online');
      sse.onmessage = () => scheduleRefresh();
      sse.onerror = () => setLive('offline');
    } catch (err) {
      console.warn('SSE unavailable, falling back to polling', err);
      setInterval(fetchData, 30000);
    }

    fetchData();
  });
})();
