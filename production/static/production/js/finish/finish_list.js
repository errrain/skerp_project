/* production/templates/production/finish/finish_list.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
document.addEventListener("DOMContentLoaded", () => {
  // ===== 공통 값 =====
  const csrfToken =
    document.querySelector("#finishCsrfForm [name=csrfmiddlewaretoken]")?.value || "";

  const finishUrlTmpl       = PAGE_CFG.done;
  const finishRevertUrlTmpl = PAGE_CFG.revert;
  const finishPrintUrlTmpl  = PAGE_CFG.print;

  // ===== 작업 종료(진행중 → 완료) 모달 =====
  const finishModal     = document.getElementById("finishConfirmModal");
  const finishProductEl = document.getElementById("finishModalProduct");
  const finishOkBtn     = document.getElementById("finishConfirmOkBtn");

  let currentOrderId = null;

  // 진행중 버튼 클릭 → 완료 확인 모달 오픈
  document.querySelectorAll(".btn-finish").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentOrderId = btn.dataset.orderId;
      const productName = btn.dataset.productName || "";
      finishProductEl.textContent = productName;

      const bsModal = bootstrap.Modal.getOrCreateInstance(finishModal);
      bsModal.show();
    });
  });

  // 모달에서 "완료" 클릭 → /production/finish/done/<pk>/ POST
  finishOkBtn.addEventListener("click", async () => {
    if (!currentOrderId) return;

    const url = finishUrlTmpl.replace("/0/", `/${currentOrderId}/`);

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "X-CSRFToken": csrfToken,
          "Content-Type": "application/x-www-form-urlencoded",
        },
        body: new URLSearchParams(), // 보낼 데이터는 없음
      });

      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        alert(data.msg || "작업 종료 처리 실패");
        return;
      }

      bootstrap.Modal.getInstance(finishModal)?.hide();
      location.reload();
    } catch (e) {
      console.error(e);
      alert("작업 종료 처리 중 오류가 발생했습니다.");
    }
  });

  // ===== 완료 취소(완료 → 진행중) 모달 =====
  const finishRevertModal     = document.getElementById("finishRevertModal");
  const finishRevertProductEl = document.getElementById("finishRevertModalProduct");
  const finishRevertOkBtn     = document.getElementById("finishRevertOkBtn");

  let currentRevertOrderId = null;

  // 완료 버튼 클릭 → 완료 취소 모달 오픈
  document.querySelectorAll(".btn-finish-revert").forEach((btn) => {
    btn.addEventListener("click", () => {
      currentRevertOrderId = btn.dataset.orderId;
      const productName = btn.dataset.productName || "";
      finishRevertProductEl.textContent = productName;

      const bsModal = bootstrap.Modal.getOrCreateInstance(finishRevertModal);
      bsModal.show();
    });
  });

  // 모달에서 "진행중으로 복귀" 클릭 → /production/finish/revert/<pk>/ POST
  finishRevertOkBtn.addEventListener("click", async () => {
    if (!currentRevertOrderId) return;

    const url = finishRevertUrlTmpl.replace("/0/", `/${currentRevertOrderId}/`);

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
        alert(data.msg || "완료 취소 처리 실패");
        return;
      }

      bootstrap.Modal.getInstance(finishRevertModal)?.hide();
      location.reload();
    } catch (e) {
      console.error(e);
      alert("완료 취소 처리 중 오류가 발생했습니다.");
    }
  });

  // ===== 공정이동표 팝업 =====
  document.querySelectorAll(".btn-print-sheet").forEach((btn) => {
    btn.addEventListener("click", () => {
      const orderId = btn.dataset.orderId;
      if (!orderId) return;

      const url = finishPrintUrlTmpl.replace("/0/", `/${orderId}/`);
      window.open(
        url,
        "_blank",
        "width=900,height=700,menubar=no,toolbar=no,location=no,status=no,scrollbars=yes"
      );
    });
  });
});
