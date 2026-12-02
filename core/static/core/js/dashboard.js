/* core/templates/core/dashboard.html 에서 분리 */
  (function () {
    const data = JSON.parse(document.getElementById('dash-chart-data').textContent);
    const el = document.getElementById('trendChart');
    if (!el || typeof Chart === 'undefined') return;
    new Chart(el, {
      type: 'bar',
      data: {
        labels: data.labels,
        datasets: [
          { label: '생산완료(EA)', data: data.prod, backgroundColor: '#0d6efd', borderRadius: 3 },
          { label: '출하(EA)',     data: data.ship, backgroundColor: '#198754', borderRadius: 3 },
        ],
      },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', align: 'end', labels: { boxWidth: 12, font: { size: 12 } } },
          tooltip: { callbacks: { label: c => `${c.dataset.label}: ${c.parsed.y.toLocaleString()}` } },
        },
        scales: {
          x: { grid: { display: false }, ticks: { font: { size: 11 } } },
          y: { beginAtZero: true, ticks: { precision: 0, font: { size: 11 }, callback: v => v.toLocaleString() } },
        },
      },
    });
  })();
