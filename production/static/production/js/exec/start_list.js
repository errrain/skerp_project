/* production/templates/production/exec/start_list.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
document.addEventListener("DOMContentLoaded", () => {
  const csrfToken =
    document.querySelector("[name=csrfmiddlewaretoken]")?.value || "";

  // ====== URL 템플릿 ======
  const lotCandidatesUrlTmpl = PAGE_CFG.lotCandidates;
  const startUrlTmpl         = PAGE_CFG.start;
  const bindLotUrlTmpl       = PAGE_CFG.bindLot;
  const cancelUrlTmpl        = PAGE_CFG.cancel;

  // ====== 작업 시작 / 취소 모달 ======
  const startModal     = document.getElementById("startConfirmModal");
  const startProductEl = document.getElementById("startModalProduct");
  const startOkBtn     = document.getElementById("startConfirmOkBtn");

  const cancelModal     = document.getElementById("cancelConfirmModal");
  const cancelProductEl = document.getElementById("cancelModalProduct");
  const cancelOkBtn     = document.getElementById("cancelConfirmOkBtn");

  let currentOrderId = null;

  function openStartModal(orderId, productName) {
    currentOrderId = orderId;
    startProductEl.textContent = productName || "";
    const bsModal = bootstrap.Modal.getOrCreateInstance(startModal);
    bsModal.show();
  }

  function openCancelModal(orderId, productName) {
    currentOrderId = orderId;
    cancelProductEl.textContent = productName || "";
    const bsModal = bootstrap.Modal.getOrCreateInstance(cancelModal);
    bsModal.show();
  }

  document.querySelectorAll(".btn-start").forEach((btn) => {
    btn.addEventListener("click", () => {
      openStartModal(btn.dataset.orderId, btn.dataset.productName || "");
    });
  });

  document.querySelectorAll(".btn-running").forEach((btn) => {
    btn.addEventListener("click", () => {
      openCancelModal(btn.dataset.orderId, btn.dataset.productName || "");
    });
  });

  startOkBtn.addEventListener("click", async () => {
    if (!currentOrderId) return;
    const url = startUrlTmpl.replace("/0/", `/${currentOrderId}/`);

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: new URLSearchParams(),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        alert(data.msg || "작업 시작 실패");
        return;
      }
      bootstrap.Modal.getInstance(startModal)?.hide();
      location.reload();
    } catch (e) {
      console.error(e);
      alert("작업 시작 중 오류가 발생했습니다.");
    }
  });

  cancelOkBtn.addEventListener("click", async () => {
    if (!currentOrderId) return;
    const url = cancelUrlTmpl.replace("/0/", `/${currentOrderId}/`);

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: new URLSearchParams(),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        alert(data.msg || "작업 취소 실패");
        return;
      }
      bootstrap.Modal.getInstance(cancelModal)?.hide();
      location.reload();
    } catch (e) {
      console.error(e);
      alert("작업 취소 중 오류가 발생했습니다.");
    }
  });

  // ====== 사출투입 LOT 모달 ======
  const lotModal   = document.getElementById("lotModal");
  const lotForm    = document.getElementById("lotForm");
  const lotTbody   = document.getElementById("lotCandidateTbody");
  const lotOrderId = document.getElementById("lot-order-id");
  const lotProduct = document.getElementById("lotModalProduct");
  const lotAction  = document.getElementById("lot-action");

  const lotUseBtn     = document.getElementById("lotUseBtn");
  const lotCancelBtn  = document.getElementById("lotCancelBtn");
  const lotPartialBtn = document.getElementById("lotPartialBtn");

  async function loadLotCandidates(orderId) {
    if (!lotTbody) return;

    lotTbody.innerHTML =
      '<tr><td colspan="6" class="text-center">조회 중...</td></tr>';

    const url = lotCandidatesUrlTmpl.replace("/0/", `/${orderId}/`);

    try {
      const resp = await fetch(url);
      if (!resp.ok) {
        lotTbody.innerHTML =
          '<tr><td colspan="6" class="text-center text-danger">불러오기 실패</td></tr>';
        return;
      }

      const data = await resp.json();
      const items = data.items || [];

      if (!items.length) {
        lotTbody.innerHTML =
          '<tr><td colspan="6" class="text-center">사출 입고 데이터가 없습니다.</td></tr>';
        return;
      }

      lotTbody.innerHTML = items
        .map((item) => {
          const receiptLot = item.receipt_lot || "";
          const subLot     = item.sub_lot || "";
          const qty        = item.qty ?? "";
          const whName     = item.warehouse_name || "";
          const status     = item.use_status || "";

          return `
            <tr>
              <td class="text-center">
                <input type="checkbox"
                       class="form-check-input lot-candidate"
                       value="${subLot}"
                       data-sub-lot="${subLot}">
              </td>
              <td>${receiptLot}</td>
              <td>${subLot}</td>
              <td class="text-end">${qty}</td>
              <td>${whName}</td>
              <td>${status}</td>
            </tr>
          `;
        })
        .join("");
    } catch (e) {
      console.error(e);
      lotTbody.innerHTML =
        '<tr><td colspan="6" class="text-center text-danger">불러오기 중 오류</td></tr>';
    }
  }

  function getSelectedLots() {
    return Array.from(lotModal.querySelectorAll(".lot-candidate:checked"))
      .map((chk) => chk.dataset.subLot || chk.value)
      .filter(Boolean);
  }

  // 사출투입 버튼 → 모달 오픈
  document.querySelectorAll(".btn-lot").forEach((btn) => {
    btn.addEventListener("click", () => {
      const orderId = btn.dataset.orderId;
      const productName = btn.dataset.productName || "";

      lotOrderId.value = orderId;
      lotProduct.textContent = productName;
      if (lotAction) lotAction.value = "use";

      if (lotTbody) lotTbody.innerHTML = "";
      if (orderId) {
        loadLotCandidates(orderId);
      }

      const bsModal = bootstrap.Modal.getOrCreateInstance(lotModal);
      bsModal.show();
    });
  });

  function submitLotWithAction(action) {
    if (!lotForm || !lotAction) return;
    lotAction.value = action;
    lotForm.requestSubmit();
  }

  lotUseBtn?.addEventListener("click", (e) => {
    e.preventDefault();
    submitLotWithAction("use");
  });
  lotCancelBtn?.addEventListener("click", (e) => {
    e.preventDefault();
    submitLotWithAction("cancel");
  });
  lotPartialBtn?.addEventListener("click", (e) => {
    e.preventDefault();
    submitLotWithAction("partial");
  });

  // LOT 처리 → exec_bind_lot
  lotForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const orderId = lotOrderId.value;
    if (!orderId) return;

    const lots = getSelectedLots();
    if (!lots.length) {
      alert("LOT를 선택해 주세요.");
      return;
    }

    const action = (lotAction?.value || "use").toLowerCase();

    const body = new URLSearchParams();
    lots.forEach((v, idx) => body.append(`lots[${idx}]`, v));
    body.append("action", action);

    const url = bindLotUrlTmpl.replace("/0/", `/${orderId}/`);

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body,
      });

      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        alert(data.msg || "처리 실패");
        return;
      }

      // ★ 세 버튼 모두 모달은 유지, 리스트만 갱신
      await loadLotCandidates(orderId);
    } catch (e) {
      console.error(e);
      alert("처리 중 오류가 발생했습니다.");
    }
  });
});
