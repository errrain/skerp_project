/* sales/templates/sales/shipment/shipment_detail.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

document.addEventListener('DOMContentLoaded', function () {
  // ---------------- 기본 설정 ----------------
  const shipmentId = PAGE_CFG.shipmentId;
  const deleteLineIds = new Set();   // 삭제 예정 라인 id
  const addClots = new Set();        // 추가 예정 C-LOT 코드

  const updateUrl = PAGE_CFG.shipmentUpdate;

  // ---------------- 삭제 토글 ----------------
  document.querySelectorAll('.btn-line-delete').forEach(function (btn) {
    btn.addEventListener('click', function () {
      const tr = btn.closest('tr');
      if (!tr) return;

      const lineId = tr.getAttribute('data-line-id');
      if (!lineId) return;           // data-line-id 없으면 아무 것도 안 함

      if (deleteLineIds.has(lineId)) {
        // 이미 삭제 표시 → 취소
        deleteLineIds.delete(lineId);
        tr.classList.remove('table-danger');
      } else {
        // 새로 삭제 표시
        deleteLineIds.add(lineId);
        tr.classList.add('table-danger');  // 빨간 줄표시
      }
    });
  });

  // ---------------- 추가 모달 관련 ----------------
  const addBtn = document.getElementById('btn-add-line');
  const addModalEl = document.getElementById('addLineModal');
  let addModal = null;

  if (addBtn && addModalEl && typeof bootstrap !== 'undefined') {
    addModal = new bootstrap.Modal(addModalEl);
  }

  // 두 가지 모달 타입 모두 지원:
  // 1) 단일 입력:  <input id="add-clot-input">
  // 2) 검색형:     검색조건 + 결과테이블 (search-program, search-product, search-clot, add-result-body, chk-all-add)
  const addInput       = document.getElementById('add-clot-input');        // 단일 C-LOT 입력
  const searchProgram  = document.getElementById('search-program');
  const searchProduct  = document.getElementById('search-product');
  const searchClot     = document.getElementById('search-clot');
  const resultBody     = document.getElementById('add-result-body');
  const chkAllAdd      = document.getElementById('chk-all-add');
  const searchBtn      = document.getElementById('btn-search-clot');

  // 검색 API URL (검색형 모달이 있을 때만 사용)
  const searchUrl = PAGE_CFG.shipmentBoxSearch;

  // "추가" 버튼 → 모달 오픈
  if (addBtn && addModal) {
    addBtn.addEventListener('click', function () {
      // 검색형 모달이 있는 경우: 기본 검색조건 세팅
      if (searchProgram && searchProduct && resultBody) {
        searchProgram.value = PAGE_CFG.shipmentProgram;
        searchProduct.value = PAGE_CFG.shipmentProductName;
        if (searchClot) searchClot.value = "";

        resultBody.innerHTML = `
          <tr>
            <td colspan="9" class="text-center text-muted">
              조회 조건을 입력한 후 [조회] 버튼을 눌러 주세요.
            </td>
          </tr>
        `;
        if (chkAllAdd) chkAllAdd.checked = false;
      }

      // 단일 입력 모달일 경우: 입력값 비우기
      if (addInput) {
        addInput.value = "";
      }

      addModal.show();
    });
  }

  // ---------------- 검색형 모달: 조회 버튼 ----------------
  if (searchBtn && resultBody) {
    searchBtn.addEventListener('click', function () {
      const params = new URLSearchParams({
        program:      (searchProgram && searchProgram.value) || "",
        product_name: (searchProduct && searchProduct.value) || "",
        c_lot:        (searchClot && searchClot.value) || "",
      });

      fetch(`${searchUrl}?${params.toString()}`)
        .then(res => res.json())
        .then(data => {
          if (!data.success) {
            alert(data.message || "조회 중 오류가 발생했습니다.");
            return;
          }
          const rows = data.results || [];
          if (!rows.length) {
            resultBody.innerHTML = `
              <tr>
                <td colspan="9" class="text-center text-muted">
                  조회 결과가 없습니다.
                </td>
              </tr>`;
            return;
          }

          let html = "";
          rows.forEach(row => {
            html += `
              <tr>
                <td class="text-center">
                  <input type="checkbox" class="chk-add-clot" value="${row.c_lot}">
                </td>
                <td>${row.program}</td>
                <td>${row.product_name}</td>
                <td class="text-end">${row.qty}</td>
                <td>${row.order_lot}</td>
                <td>${row.in_lot}</td>
                <td>${row.work_lot}</td>
                <td>${row.c_lot}</td>
                <td>${row.inspector}</td>
              </tr>`;
          });
          resultBody.innerHTML = html;
        })
        .catch(err => {
          console.error(err);
          alert("조회 중 알 수 없는 오류가 발생했습니다.");
        });
    });
  }

  // 전체 선택 체크박스 (검색형 모달)
  if (chkAllAdd) {
    chkAllAdd.addEventListener('change', function () {
      document.querySelectorAll('.chk-add-clot').forEach(chk => {
        chk.checked = chkAllAdd.checked;
      });
    });
  }

  // ---------------- "선택 C-LOT 추가" 버튼 ----------------
  const addConfirmBtn = document.getElementById('btn-add-clot-confirm');
  if (addConfirmBtn) {
    addConfirmBtn.addEventListener('click', function () {
      // 1) 검색형 모달이 있는 경우: 체크된 C-LOT 수집
      const checked = document.querySelectorAll('.chk-add-clot:checked');
      if (checked.length > 0) {
        checked.forEach(chk => addClots.add(chk.value));
        if (addModal) addModal.hide();
        alert("추가 예정 C-LOT: " + Array.from(addClots).join(", "));
        return;
      }

      // 2) 검색형이 없고, 단일 입력 필드만 있는 경우 fallback
      if (addInput) {
        const val = (addInput.value || "").trim();
        if (!val) {
          alert("C-LOT 번호를 입력해 주세요.");
          return;
        }
        addClots.add(val);
        if (addModal) addModal.hide();
        alert("추가 예정 C-LOT: " + val);
        return;
      }

      alert("추가할 C-LOT를 선택하거나 입력해 주세요.");
    });
  }

  // ---------------- "수정" 버튼 → 서버로 변경사항 전송 ----------------
  const updateBtn = document.getElementById('btn-shipment-update');
  if (updateBtn) {
    updateBtn.addEventListener('click', function () {
      if (deleteLineIds.size === 0 && addClots.size === 0) {
        alert('변경된 내용이 없습니다.');
        return;
      }

      if (!confirm('출하 정보를 수정하시겠습니까?')) {
        return;
      }

      const payload = {
        delete_line_ids: Array.from(deleteLineIds),
        add_clots: Array.from(addClots),
      };

      fetch(updateUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        body: JSON.stringify(payload),
      })
      .then(res => res.json())
      .then(data => {
        if (!data.success) {
          alert(data.message || '수정 중 오류가 발생했습니다.');
          return;
        }
        alert('출하 정보가 수정되었습니다.');
        window.location.reload();
      })
      .catch(err => {
        console.error(err);
        alert('수정 중 알 수 없는 오류가 발생했습니다.');
      });
    });
  }
});
