/* production/templates/production/orders/order_list.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
(function() {
  // ─── CSRF ─────────────────────────────────────────────────────────────
  function getCookie(name) {
    const v = document.cookie.split('; ').find(row => row.startsWith(name + '='));
    return v ? decodeURIComponent(v.split('=')[1]) : '';
  }
  const csrftoken = getCookie('csrftoken');

  // 행 편집 토글
  function toggleRow(tr, editing) {
    const hcnt = tr.querySelector('.hcnt');
    const qty  = tr.querySelector('.qty');
    const bEdit   = tr.querySelector('.btn-edit');
    const bApply  = tr.querySelector('.btn-apply');
    const bCancel = tr.querySelector('.btn-cancel');

    [hcnt, qty].forEach(inp => { if (inp) inp.readOnly = !editing; });

    bEdit.classList.toggle('d-none', editing);
    bApply.classList.toggle('d-none', !editing);
    bCancel.classList.toggle('d-none', !editing);

    if (editing) {
      tr.dataset.origHcnt = hcnt ? hcnt.value : '';
      tr.dataset.origQty  = qty  ? qty.value  : '';
    } else {
      delete tr.dataset.origHcnt;
      delete tr.dataset.origQty;
    }
  }

  // 생산량 즉시 계산: hcnt × hcap × rcap
  function recalcQtyForRow(tr) {
    const hcnt = parseInt(tr.querySelector('.hcnt')?.value || '0', 10);
    const hcap = parseInt(tr.dataset.hcap || '0', 10);
    const rcap = parseInt(tr.dataset.rcap || '0', 10);
    const qty = Math.max(0, hcnt * hcap * rcap);
    const qtyInput = tr.querySelector('.qty');
    if (qtyInput) qtyInput.value = qty;
    const viewHcnt = tr.querySelector('.view-hcnt');
    if (viewHcnt) viewHcnt.textContent = hcnt;
  }

  // ▲/▼ DOM 이동
  function moveRow(tr, dir) {
    const tbody = tr.parentNode;
    if (dir < 0 && tr.previousElementSibling) {
      tbody.insertBefore(tr, tr.previousElementSibling);
    } else if (dir > 0 && tr.nextElementSibling) {
      tbody.insertBefore(tr.nextElementSibling, tr);
    }
    renumberRows(tbody);
  }

  function renumberRows(tbody) {
    [...tbody.querySelectorAll('tr')].forEach((tr, idx) => {
      const no = tr.querySelector('.row-no');
      if (no) no.textContent = idx + 1;
    });
  }

  // 이벤트 바인딩
  document.addEventListener('click', function(e) {
    const tr = e.target.closest('tr[data-id]');
    if (!tr) return;

    if (e.target.classList.contains('btn-edit')) {
      toggleRow(tr, true);
      return;
    }
    if (e.target.classList.contains('btn-cancel')) {
      const hcnt = tr.querySelector('.hcnt');
      const qty  = tr.querySelector('.qty');
      if (hcnt && tr.dataset.origHcnt !== undefined) hcnt.value = tr.dataset.origHcnt;
      if (qty  && tr.dataset.origQty  !== undefined) qty.value  = tr.dataset.origQty;
      toggleRow(tr, false);
      recalcQtyForRow(tr);
      return;
    }
    if (e.target.classList.contains('btn-apply')) {
      const id   = tr.dataset.id;
      const hcnt = tr.querySelector('.hcnt')?.value || '0';
      // qty는 서버에서 공식으로 계산하므로 보내지 않아도 됨
      fetch(PAGE_CFG.orderRowUpdate.replace('/0/', `/${id}/`), {
        method: 'POST',
        headers: {
          'X-CSRFToken': csrftoken,
          'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
        },
        body: new URLSearchParams({ 'hanger_count': hcnt })
      })
      .then(r => r.json())
      .then(data => {
        if (data.ok) {
          tr.querySelector('.hcnt').value = data.hanger_count ?? tr.querySelector('.hcnt').value;
          tr.querySelector('.qty').value  = data.order_qty;
          if (data.planned_start) tr.querySelector('.start').textContent = data.planned_start;
          if (data.planned_end)   tr.querySelector('.end').textContent   = data.planned_end;
          toggleRow(tr, false);
          recalcQtyForRow(tr);
        } else {
          alert(data.msg || '저장 실패');
        }
      })
      .catch(() => alert('저장 중 오류가 발생했습니다.'));
      return;
    }
    if (e.target.classList.contains('btn-up')) {
      moveRow(tr, -1);
      return;
    }
    if (e.target.classList.contains('btn-down')) {
      moveRow(tr, +1);
      return;
    }
  });

  document.addEventListener('input', function(e) {
    if (e.target.matches('.hcnt')) {
      const tr = e.target.closest('tr[data-id]');
      recalcQtyForRow(tr);
    }
  });

  // 순서 저장: 현재 tbody 순서대로 ids[] 전송
  document.getElementById('btn-reorder-save')?.addEventListener('click', function() {
    const ids = [...document.querySelectorAll('#orderTable tbody tr')].map(tr => tr.dataset.id);
    if (ids.length === 0) return;

    fetch(PAGE_CFG.orderReorder, {
      method: 'POST',
      headers: {
        'X-CSRFToken': csrftoken,
        'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8',
      },
      body: new URLSearchParams(ids.map(v => ['ids[]', v]))
    })
    .then(r => r.json())
    .then(data => {
      if (!data.ok) {
        alert(data.msg || '순서 저장 실패');
        return;
      }
      // 서버가 준 최신 시간으로 각 행 갱신
      const times = data.times || {};
      Object.keys(times).forEach(id => {
        const tr = document.querySelector(`#orderTable tbody tr[data-id="${id}"]`);
        if (!tr) return;
        tr.querySelector('.start').textContent = times[id].start || tr.querySelector('.start').textContent;
        tr.querySelector('.end').textContent   = times[id].end   || tr.querySelector('.end').textContent;
      });
      renumberRows(document.querySelector('#orderTable tbody'));
      alert('순서 저장 및 스케줄 재계산 완료');
    })
    .catch(() => alert('순서 저장 중 오류가 발생했습니다.'));
  });

  // 초기 생산량 표기 보정
  window.addEventListener('load', function() {
    document.querySelectorAll('#orderTable tbody tr').forEach(recalcQtyForRow);
  });
})();
