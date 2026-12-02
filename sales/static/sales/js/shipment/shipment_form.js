/* sales/templates/sales/shipment/shipment_form.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
// CSRF 토큰 가져오기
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
  const openBtn = document.getElementById('btn-open-shipment-modal');
  const saveBtn = document.getElementById('btn-save-shipment');
  const modalEl = document.getElementById('shipmentModal');

  // 필수 요소가 없으면 그냥 종료
  if (!openBtn || !saveBtn || !modalEl) {
    console.warn('shipment modal elements not found');
    return;
  }

  const DEFAULT_OPERATOR = PAGE_CFG.currentUserName;
  const saveUrl = PAGE_CFG.shipmentSave;
  const detailUrlTemplate = PAGE_CFG.shipmentDetail;

  const programInput   = document.getElementById('program-display');
  const productInput   = document.getElementById('product-display');
  const customerInput  = document.getElementById('customer-display');
  const totalQtyInput  = document.getElementById('total-qty-display');
  const shipDateInput  = document.getElementById('ship-date-input');
  const operatorInput  = document.getElementById('operator-input');
  const memoInput      = document.getElementById('memo-input');
  const shLotInput     = document.getElementById('sh-lot-display');

  // 🔹 저장 버튼 클릭 → 체크박스 확인 후 모달 오픈
  openBtn.addEventListener('click', function () {
    const checked = document.querySelectorAll("input[name='box_ids']:checked");
    if (checked.length === 0) {
      alert('출하할 LOT를 선택해 주세요.');
      return;
    }

    // 첫 번째 선택행 기준으로 프로그램/품명/고객사 가져오기
    const first = checked[0];
    const program  = first.getAttribute('data-program')  || '';
    const product  = first.getAttribute('data-product')  || '';
    const customer = first.getAttribute('data-customer') || '';

    // 총 수량 합계
    let totalQty = 0;
    checked.forEach(chk => {
      const qty = parseInt(chk.getAttribute('data-qty') || '0', 10);
      if (!isNaN(qty)) totalQty += qty;
    });

    // 필드 세팅
    if (programInput)  programInput.value  = program;
    if (productInput)  productInput.value  = product;
    if (customerInput) customerInput.value = customer;
    if (totalQtyInput) totalQtyInput.value = totalQty.toString();

    // 출하일 = 오늘
    const today = new Date().toISOString().slice(0, 10);
    if (shipDateInput) shipDateInput.value = today;

    // 출고자 기본값 = 로그인 사용자 이름
    if (operatorInput && !operatorInput.value) {
      operatorInput.value = DEFAULT_OPERATOR;
    }

    // LOT 표시(서버에서 생성하므로 안내 텍스트)
    if (shLotInput) shLotInput.value = '저장 시 자동 생성';

    const modal = new bootstrap.Modal(modalEl);
    modal.show();
  });

  // 🔹 모달 내부 저장 버튼 → AJAX 로 shipment_save 호출
  saveBtn.addEventListener('click', function () {
    const checked = document.querySelectorAll("input[name='box_ids']:checked");
    if (checked.length === 0) {
      alert('출하할 LOT를 선택해 주세요.');
      return;
    }

    const boxIds  = Array.from(checked).map(chk => chk.value);
    const shipDate = shipDateInput ? shipDateInput.value : '';
    const memo     = memoInput ? memoInput.value : '';
    const operator = operatorInput ? operatorInput.value : '';

    fetch(saveUrl, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie('csrftoken'),
      },
      body: JSON.stringify({
        box_ids: boxIds,
        ship_date: shipDate,
        memo: memo,
        operator: operator,
      }),
    })
    .then(res => res.json())
    .then(data => {
      if (!data.success) {
        alert(data.message || '저장 중 오류가 발생했습니다.');
        return;
      }

      if (shLotInput) {
        shLotInput.value = data.sh_lot || '';
      }

      alert('출하가 생성되었습니다.\n출하 LOT: ' + (data.sh_lot || ''));

      // 상세 화면으로 이동
      const detailUrl = detailUrlTemplate.replace('/0/', '/' + data.shipment_id + '/');
      window.location.href = detailUrl;
    })
    .catch(err => {
      console.error(err);
      alert('저장 중 알 수 없는 오류가 발생했습니다.');
    });
  });
});
