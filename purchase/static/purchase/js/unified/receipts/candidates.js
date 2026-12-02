/* purchase/templates/purchase/unified/receipts/candidates.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
  document.addEventListener('DOMContentLoaded', function () {
    const remaining = parseFloat(PAGE_CFG.remainingQty) || 0;

    // ===== CHEM 전용 스크립트 =====
    const subBody = document.getElementById('chem-sub-body');
    if (subBody) {
      const unitInput  = document.getElementById('unit_size');
      const btnAuto    = document.getElementById('btn-auto-generate');
      const btnAdd     = document.getElementById('btn-add-row');
      const sumSpan    = document.getElementById('sum-sub-qty');
      const headerLot  = PAGE_CFG.headerLot;

      const expireBulk = document.getElementById('chem_expire_bulk');
      const btnExpire  = document.getElementById('btn-expire-apply');

      function renumberRows() {
        const rows = subBody.querySelectorAll('tr');
        rows.forEach(function (tr, idx) {
          const idxCell = tr.querySelector('.idx-cell');
          if (idxCell) idxCell.textContent = (idx + 1).toString();
          const lotInput = tr.querySelector('input[name="sub_lot[]"]');
          if (lotInput && !lotInput.value) {
            lotInput.placeholder = headerLot + '-' + (idx + 1);
          }
        });
      }

      function updateSum() {
        let sum = 0;
        subBody.querySelectorAll('input[name="sub_qty[]"]').forEach(function (inp) {
          const v = parseFloat(inp.value);
          if (!isNaN(v)) sum += v;
        });
        sumSpan.textContent = sum.toFixed(3).replace(/\.000$/, '');
      }

      // 유효기간 일괄적용
      function applyExpireBulk() {
        if (!expireBulk || !expireBulk.value) {
          alert('유효기간을 먼저 선택하세요.');
          return;
        }
        subBody.querySelectorAll('input[name="sub_expire[]"]').forEach(function (inp) {
          inp.value = expireBulk.value;
        });
      }

      if (btnExpire) {
        btnExpire.addEventListener('click', function () {
          applyExpireBulk();
        });
      }

      subBody.addEventListener('input', function (e) {
        if (e.target.name === 'sub_qty[]') {
          updateSum();
        }
      });

      subBody.addEventListener('click', function (e) {
        if (e.target.classList.contains('btn-row-del')) {
          e.preventDefault();
          const tr = e.target.closest('tr');
          if (tr) tr.remove();
          renumberRows();
          updateSum();
        }
      });

      if (btnAdd) {
        btnAdd.addEventListener('click', function () {
          const tr = document.createElement('tr');
          tr.innerHTML = `
            <td class="ta-c idx-cell"></td>
            <td>
              <input type="text" name="sub_lot[]" class="form-control form-control-sm mono">
            </td>
            <td>
              <input type="number" step="0.001" min="0" name="sub_qty[]"
                     class="form-control form-control-sm ta-r">
            </td>
            <td>
              <select name="sub_wh_id[]" class="form-select form-select-sm">
                ${PAGE_CFG.whOptions}
              </select>
            </td>
            <td><input type="date" name="sub_expire[]" class="form-control form-control-sm"></td>
            <td><input type="text" name="sub_remark[]" class="form-control form-control-sm"></td>
            <td class="ta-c">
              <button type="button" class="btn btn-sm btn-outline-danger btn-row-del">삭제</button>
            </td>
          `;
          subBody.appendChild(tr);
          renumberRows();
          if (expireBulk && expireBulk.value) {
            const lastExpire = tr.querySelector('input[name="sub_expire[]"]');
            if (lastExpire) lastExpire.value = expireBulk.value;
          }
        });
      }

      // 단위규격으로 서브 LOT 자동 생성
      if (btnAuto) {
        btnAuto.addEventListener('click', function () {
          const unit = parseFloat(unitInput.value);
          if (!unit || unit <= 0) {
            alert('단위 규격(정수)을 입력하세요.');
            return;
          }
          if (!remaining || remaining <= 0) {
            alert('미입고 수량이 없습니다.');
            return;
          }

          const n = Math.floor(remaining / unit);
          if (n <= 0) {
            alert('단위 규격이 미입고 수량보다 큽니다.');
            return;
          }

          subBody.innerHTML = '';
          for (let i = 0; i < n; i++) {
            const tr = document.createElement('tr');
            tr.innerHTML = `
              <td class="ta-c idx-cell"></td>
              <td>
                <input type="text" name="sub_lot[]" class="form-control form-control-sm mono"
                       value="${headerLot}-${i+1}">
              </td>
              <td>
                <input type="number" step="0.001" min="0" name="sub_qty[]"
                       class="form-control form-control-sm ta-r"
                       value="${unit}">
              </td>
              <td>
                <select name="sub_wh_id[]" class="form-select form-select-sm">
                  ${PAGE_CFG.whOptions}
                </select>
              </td>
              <td><input type="date" name="sub_expire[]"
                         class="form-control form-control-sm"></td>
              <td><input type="text" name="sub_remark[]"
                         class="form-control form-control-sm"></td>
              <td class="ta-c">
                <button type="button" class="btn btn-sm btn-outline-danger btn-row-del">삭제</button>
              </td>
            `;
            subBody.appendChild(tr);
          }
          renumberRows();
          updateSum();
          if (expireBulk && expireBulk.value) {
            applyExpireBulk();
          }
        });
      }

      // 페이지 로드시 chemical.unit_qty 있으면 자동 생성 한 번
      const chemDefaultUnit = parseFloat(PAGE_CFG.chemUnitQty) || 0;
      if (chemDefaultUnit > 0 && unitInput) {
        unitInput.value = chemDefaultUnit;
        if (subBody.children.length === 1 && btnAuto) {
          btnAuto.click();
        }
      } else {
        updateSum();
        renumberRows();
      }
    }

    // ===== SUP 확인 체크 간단 검증 =====
    const supConfirm = document.querySelector('input[name="sup_confirm"]');
    if (supConfirm) {
      const form = supConfirm.closest('form');
      if (form) {
        form.addEventListener('submit', function (e) {
          if (!supConfirm.checked) {
            e.preventDefault();
            alert('부자재 수량 확인 체크를 해 주세요.');
          }
        });
      }
    }
  });
