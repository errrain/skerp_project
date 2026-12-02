/* purchase/templates/purchase/unified/orders/form.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
/* 프론트 숨김필드 세팅용 매핑 (NF는 model명이 'Chemical') */
const MODEL_MAP = {
  CHEM: { app: "chemical",    model: "Chemical"    },
  NF:   { app: "nonferrous",  model: "Chemical"    },
  SUP:  { app: "submaterial", model: "Submaterial" },
};

document.addEventListener('DOMContentLoaded', () => {
  const cat          = PAGE_CFG.cat;
  const EDIT_MODE    = PAGE_CFG.editMode;
  const PRESET       = JSON.parse(document.getElementById('preset-json').textContent || "{}");

  const vendorSelect = document.getElementById('vendor-select');
  const orderDate    = document.getElementById('order-date');
  const headerRemark = document.getElementById('header-remark');
  const tbody        = document.getElementById('unified-items');

  // ─────────────────────────────────────
  // 공통: 행 활성/비활성 토글 헬퍼
  // ─────────────────────────────────────
  function activateRow(tr, data) {
    tr.classList.add('selected');
    const cb    = tr.querySelector('.toggle-row');
    const qty   = tr.querySelector('.qty');
    const price = tr.querySelector('.price');
    const exp   = tr.querySelector('.exp');
    const irem  = tr.querySelector('.irem');

    cb.checked = true;
    qty.readOnly = price.readOnly = exp.readOnly = irem.readOnly = false;

    // name 부여
    qty.name   = 'qty[]';
    price.name = 'unit_price[]';
    exp.name   = 'expected_date[]';
    irem.name  = 'item_remark[]';

    // 값 세팅(있을 때만)
    if (data?.qty != null)         qty.value   = data.qty;
    if (data?.unit_price != null)  price.value = data.unit_price;
    if (data?.expected_date)       exp.value   = data.expected_date;
    if (data?.remark)              irem.value  = data.remark;

    // 숨김필드
    const hidApp   = Object.assign(document.createElement('input'), {type:'hidden', name:'item_app[]',   value:tr.dataset.app});
    const hidModel = Object.assign(document.createElement('input'), {type:'hidden', name:'item_model[]', value:tr.dataset.model});
    const hidId    = Object.assign(document.createElement('input'), {type:'hidden', name:'item_id[]',    value:tr.dataset.itemId});
    hidApp.classList.add('row-hidden'); hidModel.classList.add('row-hidden'); hidId.classList.add('row-hidden');
    tr.append(hidApp, hidModel, hidId);
  }

  function deactivateRow(tr) {
    tr.classList.remove('selected');
    const cb    = tr.querySelector('.toggle-row');
    const qty   = tr.querySelector('.qty');
    const price = tr.querySelector('.price');
    const exp   = tr.querySelector('.exp');
    const irem  = tr.querySelector('.irem');

    cb.checked = false;
    qty.value = ""; qty.removeAttribute('name'); qty.readOnly = true;
    price.removeAttribute('name'); price.readOnly = true;
    exp.value = tr.dataset.today || ""; exp.removeAttribute('name'); exp.readOnly = true;
    irem.value = ""; irem.removeAttribute('name'); irem.readOnly = true;

    tr.querySelectorAll('.row-hidden').forEach(el => el.remove());
  }

  // ─────────────────────────────────────
  // 1) 발주처 선택 → AJAX로 품목 로드
  // ─────────────────────────────────────
  vendorSelect.addEventListener('change', () => {
    const vendorId = vendorSelect.value;
    if (!vendorId) {
      tbody.innerHTML = `<tr><td colspan="6">발주처를 먼저 선택하세요.</td></tr>`;
      return;
    }
    tbody.innerHTML = `<tr><td colspan="6">로딩 중…</td></tr>`;

    fetch(PAGE_CFG.uniOrderGetItems + `?vendor_id=${encodeURIComponent(vendorId)}&cat=${encodeURIComponent(cat)}`)
      .then(r => r.json())
      .then(({items, error}) => {
        if (error) { tbody.innerHTML = `<tr><td colspan="6" class="text-danger">${error}</td></tr>`; return; }
        if (!items || items.length === 0) { tbody.innerHTML = `<tr><td colspan="6">해당 발주처의 품목이 없습니다.</td></tr>`; return; }

        const { app, model } = MODEL_MAP[cat] || {};
        tbody.innerHTML = "";

        items.forEach((it) => {
          const tr = document.createElement('tr');
          tr.dataset.app    = app || "";
          tr.dataset.model  = model || "";
          tr.dataset.itemId = String(it.id);
          tr.dataset.today  = it.today || "";

          const unitPrice = Number(it.unit_price ?? 0);

          tr.innerHTML = `
            <td><input type="checkbox" class="form-check-input toggle-row"></td>
            <td class="text-start">${it.name || ""}</td>
            <td><input type="number" class="form-control form-control-sm qty"   min="1" step="1" inputmode="numeric" placeholder="수량" readonly></td>
            <td><input type="number" class="form-control form-control-sm price" min="0" step="1" inputmode="numeric" value="${unitPrice}" readonly></td>
            <td><input type="date"   class="form-control form-control-sm exp"   value="${it.today || ''}" readonly></td>
            <td><input type="text"   class="form-control form-control-sm irem"  maxlength="200" placeholder="비고(선택)" readonly></td>
          `;
          tbody.appendChild(tr);
        });

        // 수정 모드라면 프리셋으로 체크/값 세팅
        if (EDIT_MODE && Array.isArray(PRESET.items)) {
          const presetMap = new Map();
          PRESET.items.forEach(p => presetMap.set(String(p.item_id), p));
          tbody.querySelectorAll('tr').forEach(tr => {
            const pid = tr.dataset.itemId;
            if (presetMap.has(pid)) {
              activateRow(tr, presetMap.get(pid));
            }
          });
        }
      })
      .catch(err => {
        console.error("AJAX 오류", err);
        tbody.innerHTML = `<tr><td colspan="6" class="text-danger">품목을 불러오지 못했습니다.</td></tr>`;
      });
  });

  // 2) 행 선택 토글(위임)
  tbody.addEventListener('change', (e) => {
    const cb = e.target.closest('.toggle-row');
    if (!cb) return;
    const tr = cb.closest('tr');
    if (cb.checked) activateRow(tr); else deactivateRow(tr);
  });

  // 3) 수정 모드: 헤더 프리셋
  if (EDIT_MODE) {
    if (PRESET.vendor_id) {
      // 혹시 옵션이 없으면 동적으로 추가 (안전망)
      if (!vendorSelect.querySelector(`option[value="${PRESET.vendor_id}"]`)) {
        const opt = document.createElement('option');
        opt.value = PRESET.vendor_id;
        opt.textContent = '(현재 발주처)';
        vendorSelect.prepend(opt);
      }
      vendorSelect.value = String(PRESET.vendor_id);
      vendorSelect.dispatchEvent(new Event('change'));
    }
    if (PRESET.order_date)   orderDate.value    = PRESET.order_date;
    if (PRESET.header_remark) headerRemark.value = PRESET.header_remark;
  }

  // 4) 전송 전 간단 검증
  document.getElementById('order-form').addEventListener('submit', (e) => {
    if (!vendorSelect.value) { e.preventDefault(); alert('발주처를 선택하세요.'); vendorSelect.focus(); return; }
    if (!tbody.querySelector('.row-hidden')) { e.preventDefault(); alert('발주 품목을 1개 이상 선택하세요.'); return; }
  });
});
