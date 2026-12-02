/* ==========================================================================
   SKERP 공통 스크립트
   - LOT 그룹 교차 배경 + 같은 LOT 칸 병합(rowspan)
     <tbody data-group-key="orderLot" data-merge=".lot-cell,.vendor-cell">
       <tr data-order-lot="PO2025...">  ← data-group-key 는 dataset 이름(camelCase)
   - 페이지 로드 시 자동 적용. 행을 지운 뒤에는 ERP.regroup(tbody) 를 다시 호출하세요.
   ========================================================================== */
(function () {
  function regroup(tbody) {
    if (!tbody) return;
    const key = tbody.dataset.groupKey;
    if (!key) return;
    const selectors = (tbody.dataset.merge || '')
      .split(',').map(s => s.trim()).filter(Boolean);

    const rows = Array.from(tbody.querySelectorAll('tr')).filter(tr => tr.dataset[key] !== undefined);

    // 초기화 (다시 호출해도 안전하도록)
    rows.forEach(tr => {
      tr.classList.remove('grp-even', 'grp-odd');
      selectors.forEach(sel => {
        const td = tr.querySelector(sel);
        if (td) { td.style.display = ''; td.removeAttribute('rowspan'); }
      });
    });

    let i = 0, groupIdx = 0;
    while (i < rows.length) {
      const value = rows[i].dataset[key];
      let j = i + 1;
      while (j < rows.length && rows[j].dataset[key] === value) j++;

      const cls = (groupIdx % 2 === 0) ? 'grp-even' : 'grp-odd';
      for (let k = i; k < j; k++) rows[k].classList.add(cls);

      if (j - i > 1) {
        selectors.forEach(sel => {
          const first = rows[i].querySelector(sel);
          if (first) first.rowSpan = j - i;
          for (let k = i + 1; k < j; k++) {
            const td = rows[k].querySelector(sel);
            if (td) td.style.display = 'none';
          }
        });
      }
      groupIdx++;
      i = j;
    }
  }

  window.ERP = { regroup };

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('tbody[data-group-key]').forEach(regroup);
  });
})();
