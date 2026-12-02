/* quality/templates/quality/outgoing/outgoing_site_form.html 에서 분리 */
(function () {
  const summaryBox = document.getElementById("summaryBox");
  if (!summaryBox) return;

  // ===== 기본 값 =====
  const PLAN_QTY =
    parseInt(summaryBox.dataset.expected || "0", 10) || 0;   // 계획검사수량
  const BOX_SIZE =
    parseInt(summaryBox.dataset.boxSize || "24", 10) || 24;  // 박스당 포장수량

  // 완료 BOX 양품 수량 – DB good_qty 기준
  let completedQty =
    parseInt(summaryBox.dataset.initialGood || "0", 10) || 0;

  // 불량 / LOSS
  let defectTotal =
    parseInt(summaryBox.dataset.initialDefect || "0", 10) || 0;
  let lossQty =
    parseInt(summaryBox.dataset.initialLoss || "0", 10) || 0;

  // 실수량 보정입력(±EA)
  const adjustQtyInput = document.getElementById("adjustQtyInput");
  let adjustQty =
    parseInt((adjustQtyInput && adjustQtyInput.value) || "0", 10) || 0;

  const adjustQtyDisplay = document.getElementById("adjustQtyDisplay");
  const adjustMinusBtn   = document.getElementById("adjustMinusBtn");
  const adjustPlusBtn    = document.getElementById("adjustPlusBtn");

  // ===== 상단 요약 영역 =====
  const expectedQtyText  = document.getElementById("expectedQtyText");
  const inspectQtyText   = document.getElementById("inspectQtyText");
  const remainQtyText    = document.getElementById("remainQtyText");
  const boxCountText     = document.getElementById("boxCountText");
  const completedQtyText = document.getElementById("completedQtyText");
  const defectTotalText  = document.getElementById("defectTotalText");
  const statusDisplay    = document.getElementById("statusDisplay");

  const inspectQtyInput  = document.getElementById("inspectQtyInput");
  const goodQtyInput     = document.getElementById("goodQtyInput");
  const defectQtyInput   = document.getElementById("defectQtyInput");
  const lossQtyInput     = document.getElementById("lossQtyInput");

  const btnBoxDone  = document.getElementById("btnBoxDone");
  const btnFinalize = document.getElementById("btnFinalize");

  // ===== 완성 LOT 관련 =====
  const finishedListBody  = document.getElementById("finishedProductList");
  const finishedLotsInput = document.getElementById("finishedLotsInput");
  const statusInput       = document.querySelector('input[name="status"]');
  const formEl            = document.getElementById("siteInspectForm");

  // 검사마감 플래그 hidden
  let finalizeInput = null;
  if (formEl) {
    finalizeInput = document.createElement("input");
    finalizeInput.type = "hidden";
    finalizeInput.name = "finalized";
    finalizeInput.id   = "finalizedFlag";
    formEl.appendChild(finalizeInput);
  }

  // ===== 잔량 BOX 모달 관련 =====
  const residualBoxesInput = document.getElementById("residualBoxesInput");
  const residualModal      = document.getElementById("residualBoxModal");
  const residualTableBody  = document.getElementById("residualBoxTableBody");
  const btnOpenResidual    = document.getElementById("btnOpenResidualModal");
  const btnResidualApply   = document.getElementById("btnResidualApply");
  const btnResidualClose   = document.getElementById("btnResidualClose");
  const btnResidualCancel  = document.getElementById("btnResidualCancel");

  let residualBoxes = [];
  if (residualBoxesInput && residualBoxesInput.value) {
    try {
      const parsed = JSON.parse(residualBoxesInput.value);
      if (Array.isArray(parsed)) {
        residualBoxes = parsed.map(function (item) {
          return {
            lot:      item.lot || "",
            qty:      parseInt(item.qty || "0", 10) || 0,
            box_size: parseInt(item.box_size || BOX_SIZE, 10) || BOX_SIZE,
            status:   item.status || "SHORT",
          };
        });
      }
    } catch (e) {
      console.error("Error parsing residualBoxesInput JSON:", e);
      residualBoxes = [];
    }
  }

  // ===== 숫자 키패드 요소 =====
  const keypadOverlay = document.getElementById("numKeypad");
  const keypadDisplay = document.getElementById("numKeypadDisplay");
  const keypadButtons = keypadOverlay
    ? keypadOverlay.querySelectorAll(".numkey-btn")
    : [];
  const keypadOk     = document.getElementById("numKeypadOk");
  const keypadCancel = document.getElementById("numKeypadCancel");
  let keypadTarget   = null;   // { displayEl, inputEl }

  // ===== LOT 리스트 로딩 =====
  let finishedLots = [];
  if (finishedLotsInput && finishedLotsInput.value) {
    try {
      const parsed = JSON.parse(finishedLotsInput.value);
      if (Array.isArray(parsed)) {
        finishedLots = parsed.map(function (item, idx) {
          return {
            seq:      item.seq || idx + 1,
            lot:      item.lot || "",
            qty:      parseInt(item.qty || "0", 10),
            box_size: parseInt(item.box_size || BOX_SIZE, 10),
            status:   item.status || "FULL",   // FULL / SHORT 코드
          };
        });
      }
    } catch (e) {
      console.error("Error parsing finishedLotsInput JSON:", e);
      finishedLots = [];
    }
  }

  // 🔹 JSON으로 복원된 finishedLots 기준으로 completedQty 재계산
  recalcCompletedQty();

  console.log("INIT from dataset", {
    PLAN_QTY,
    BOX_SIZE,
    initialGood: summaryBox.dataset.initialGood,
    initialDefect: summaryBox.dataset.initialDefect,
    initialLoss: summaryBox.dataset.initialLoss,
    adjustQty,
  });
  console.log("RAW finishedLotsInput.value =", finishedLotsInput && finishedLotsInput.value);
  console.log("INIT finishedLots =", finishedLots);
  console.log("INIT completedQty =", completedQty);

  // ===== 공통 함수들 =====

  function getLotDate() {
    const inspInput = document.querySelector("input[name='inspection_date']");
    const v = inspInput && inspInput.value; // "2025-11-19"
    if (v && v.length >= 10) {
      return v.replace(/-/g, "");          // "20251119"
    }
    const d   = new Date();
    const y   = d.getFullYear();
    const m   = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return "" + y + m + day;
  }

  function recalcFromDefectInputs() {
    const inputs = document.querySelectorAll("[data-role='input']");
    let sum = 0;
    inputs.forEach(function (inp) {
      const v = parseInt(inp.value || "0", 10) || 0;
      sum += v;
    });
    defectTotal = sum;
  }

  function updateStatusLabel(inspectQty, remainQty) {
    if (!statusDisplay) return;

    let text = "검사대기";
    let cls  = "status-pill--wait";

    if (inspectQty > 0 && remainQty > 0) {
      text = "검사진행중";
      cls  = "status-pill--progress";
    } else if (inspectQty > 0 && remainQty === 0) {
      text = "검사 마감 완료";
      cls  = "status-pill--done";
    }

    statusDisplay.textContent = text;
    statusDisplay.classList.remove(
      "status-pill--wait",
      "status-pill--progress",
      "status-pill--done"
    );
    statusDisplay.classList.add(cls);
  }

  function refreshView() {
    // 1) 기본 값
    const actualTotal  = PLAN_QTY + adjustQty;                 // 계획 + 보정
    const goodQty      = completedQty;                         // 포장 완료 양품
    const rawInspect   = goodQty + defectTotal + lossQty;      // 실측 검사수
    const finalInspect = rawInspect + adjustQty;               // 최종 인정 검사수량
    const remainQty    = Math.max(actualTotal - rawInspect, 0);

    const boxCount = BOX_SIZE > 0
      ? Math.floor(goodQty / BOX_SIZE)
      : 0;

    // 2) hidden 동기화 – 최종 인정 검사수량 저장
    if (inspectQtyInput) inspectQtyInput.value = finalInspect;
    if (goodQtyInput)    goodQtyInput.value    = goodQty;
    if (defectQtyInput)  defectQtyInput.value  = defectTotal;
    if (lossQtyInput)    lossQtyInput.value    = lossQty;

    // 3) 카드 표시 – 누적검사수량은 finalInspect 기준
    if (expectedQtyText)
      expectedQtyText.textContent = PLAN_QTY.toLocaleString() + " EA";

    if (inspectQtyText)
      inspectQtyText.textContent = finalInspect.toLocaleString() + " EA";

    if (remainQtyText)
      remainQtyText.textContent = remainQty.toLocaleString() + " EA";

    if (boxCountText)
      boxCountText.textContent = boxCount.toString();

    if (completedQtyText)
      completedQtyText.textContent = goodQty.toLocaleString() + " EA";

    if (defectTotalText)
      defectTotalText.textContent = defectTotal.toLocaleString() + " EA";

    // 상태 pill 업데이트 – 인자로 finalInspect/ remainQty 사용
    updateStatusLabel(finalInspect, remainQty);

    console.log("REFRESH", {
      completedQty,
      defectTotal,
      lossQty,
      PLAN_QTY,
      adjustQty,
      inspectQty: finalInspect,
      remainQty,
    });
  }

  function syncFinishedLotsHidden() {
    if (!finishedLotsInput) return;
    finishedLotsInput.value = JSON.stringify(finishedLots);
  }

  function renderFinishedLots() {
    if (!finishedListBody) return;

    while (finishedListBody.firstChild) {
      finishedListBody.removeChild(finishedListBody.firstChild);
    }

    if (!finishedLots.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.style.textAlign = "center";
      td.style.color     = "#999";
      td.textContent     = "-";
      tr.appendChild(td);
      finishedListBody.appendChild(tr);
      syncFinishedLotsHidden();
      return;
    }

    finishedLots.forEach(function (item, index) {
      const tr = document.createElement("tr");

      // ================= LOT 번호 셀 =================
      const tdLot = document.createElement("td");
      tdLot.style.textAlign = "center";

      if (item.isResidual) {
        // 잔량 표시 텍스트
        const spanTag = document.createElement("span");
        spanTag.textContent = "잔량 ";
        spanTag.style.marginRight = "4px";
        tdLot.appendChild(spanTag);
      }

      const spanLot = document.createElement("span");
      spanLot.textContent = item.lot || "";
      tdLot.appendChild(spanLot);

      // 잔량 BOX인 경우에만 [완성] 버튼 표시
      if (item.isResidual) {
        const btnFull = document.createElement("button");
        btnFull.type = "button";
        btnFull.className = "btn btn-sm btn-outline-success ms-2";
        btnFull.textContent = "완성";
        btnFull.addEventListener("click", function () {
          confirmResidualFull(index);
        });
        tdLot.appendChild(btnFull);
      }

      tr.appendChild(tdLot);

      // ================= 수량(EA) 셀 =================
      const tdQty = document.createElement("td");
      tdQty.style.textAlign = "right";

      const baseQty = item.base_qty || 0;
      const addQty  = item.add_qty || 0;
      let displayQty;

      if (item.isResidual) {
        // 잔량 BOX: 기존 수량 + 이번 작업에서 채운 수량
        displayQty = baseQty + addQty;
      } else {
        // 일반 BOX: 기존 로직 그대로
        displayQty = item.qty || 0;
      }

      tdQty.textContent = displayQty.toLocaleString() + " EA";
      tr.appendChild(tdQty);

      // ================= 포장상태 + 삭제 =================
      const tdStatus = document.createElement("td");
      tdStatus.style.textAlign = "center";

      const spanStatus = document.createElement("span");

      let statusText = "완성";
      if (item.status === "SHORT") statusText = "부족";

      spanStatus.textContent = statusText;
      tdStatus.appendChild(spanStatus);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-sm btn-outline-danger ms-2";
      btn.textContent = "삭제";
      btn.addEventListener("click", function () {
        removeBoxByIndex(index);
      });
      tdStatus.appendChild(btn);

      tr.appendChild(tdStatus);
      finishedListBody.appendChild(tr);
    });

    syncFinishedLotsHidden();
  }


  function recalcCompletedQty() {
    let total = 0;

    finishedLots.forEach(function (item) {
      // 잔량 BOX 인 경우 : 이번 작업에서 추가한 수량(add_qty)만 검사수량으로 사용
      if (item.isResidual) {
        total += item.add_qty || 0;
      } else {
        // 일반 BOX 는 지금까지의 수량 전체를 이번 작업 good 으로 봄
        total += item.qty || 0;
      }
    });

    completedQty = total;
  }

  // ----- BOX 추가/삭제 -----

  function addFinishedBox() {
    const lotDate = getLotDate();
    const seq     = finishedLots.length + 1;
    const seqStr  = String(seq).padStart(2, "0");
    //const tempNo = "임시포장 " + seq;  // 화면 표시용
    const tempNo = "임시포장 ";  // 화면 표시용
    finishedLots.push({
        seq: seq,
        lot: tempNo,  // DB 코드 아님!
        qty: BOX_SIZE,
        box_size: BOX_SIZE,
        status: "FULL",
    });

    recalcCompletedQty();
    renderFinishedLots();
    refreshView();
  }

  function openResidualModal() {
    if (!residualModal) return;
    renderResidualBoxRows();
    residualModal.classList.remove("d-none");
  }

  function closeResidualModal() {
    if (!residualModal) return;
    residualModal.classList.add("d-none");
  }

  function renderResidualBoxRows() {
    if (!residualTableBody) return;

    // 기존 행 초기화
    while (residualTableBody.firstChild) {
      residualTableBody.removeChild(residualTableBody.firstChild);
    }

    if (!residualBoxes.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.style.textAlign = "center";
      td.textContent = "선택 가능한 잔량 BOX가 없습니다.";
      tr.appendChild(td);
      residualTableBody.appendChild(tr);
      return;
    }

    residualBoxes.forEach(function (box, idx) {
      const tr = document.createElement("tr");

      // 선택 라디오
      const tdSelect = document.createElement("td");
      tdSelect.style.textAlign = "center";
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "residual_select";
      radio.value = String(idx);
      tdSelect.appendChild(radio);
      tr.appendChild(tdSelect);

      const tdLot = document.createElement("td");
      tdLot.style.textAlign = "center";
      tdLot.textContent = box.lot || "";
      tr.appendChild(tdLot);

      const tdQty = document.createElement("td");
      tdQty.style.textAlign = "right";
      tdQty.textContent = (box.qty || 0).toLocaleString() + " EA";
      tr.appendChild(tdQty);

      const tdBoxSize = document.createElement("td");
      tdBoxSize.style.textAlign = "right";
      tdBoxSize.textContent = (box.box_size || BOX_SIZE).toLocaleString() + " EA";
      tr.appendChild(tdBoxSize);

      const tdStatus = document.createElement("td");
      tdStatus.style.textAlign = "center";
      let label = "완성";
      if (box.status === "SHORT") label = "부족";
      tdStatus.textContent = label;
      tr.appendChild(tdStatus);

      residualTableBody.appendChild(tr);
    });
  }

  function applyResidualSelection() {
    if (!residualTableBody) return;

    const checked = residualTableBody.querySelector(
      "input[name='residual_select']:checked"
    );
    if (!checked) {
      alert("추가할 잔량 BOX를 선택해 주세요.");
      return;
    }

    const idx = parseInt(checked.value || "-1", 10);
    const box = residualBoxes[idx];
    if (!box) return;

    const seq = finishedLots.length + 1;

    // ✅ 잔량 BOX: 기존 수량(base_qty), 이번 작업 수량(add_qty) 분리
    const baseQty = box.qty || 0;

    finishedLots.push({
      seq:       seq,
      lot:       box.lot || "",
      qty:       baseQty,                 // 화면 표시용 총 수량(일단 13EA)
      box_size:  box.box_size || BOX_SIZE,
      status:    box.status || "SHORT",
      isResidual: true,                   // 잔량 플래그
      base_qty:  baseQty,                 // 이전 작업까지 검사된 수량
      add_qty:   0,                       // 이번 작업에서 추가할 수량(처음엔 0)
    });

    recalcCompletedQty();
    renderFinishedLots();
    refreshView();
    closeResidualModal();
  }

function confirmResidualFull(index) {
  const item = finishedLots[index];
  if (!item || !item.isResidual) return;

  const baseQty   = item.base_qty || 0;
  const addQty    = item.add_qty || 0;
  const current   = baseQty + addQty;
  const shortage  = item.box_size - current;

  if (shortage <= 0) {
    alert("이미 FULL 상태입니다.");
    return;
  }

  const actualTotal = PLAN_QTY + adjustQty;
  const inspectQty  = completedQty + defectTotal + lossQty;
  const remainQty   = Math.max(actualTotal - inspectQty, 0);

  if (remainQty < shortage) {
    alert("미검사 잔여수량이 부족하여 이 BOX 를 완성할 수 없습니다.");
    return;
  }

  // 이번 작업에서 shortage 만큼 더 채움
  item.add_qty += shortage;
  item.qty = baseQty + item.add_qty;
  item.status = "FULL";

  recalcCompletedQty();
  renderFinishedLots();
  refreshView();
}


  function addPartialBox(partialQty) {
    if (partialQty <= 0) return;

    const seq = finishedLots.length + 1;
    const lotLabel = "잔량 임시포장 ";   // 👈 여기도 임시 라벨

    finishedLots.push({
      seq:      seq,
      lot:      lotLabel,    // 👈 화면용 임시 LOT
      qty:      partialQty,
      box_size: BOX_SIZE,
      status:   "SHORT",     // 코드
    });

    recalcCompletedQty();
    renderFinishedLots();
    refreshView();
  }

  function removeBoxByIndex(index) {
    if (index < 0 || index >= finishedLots.length) return;

    finishedLots.splice(index, 1);

    recalcCompletedQty();
    renderFinishedLots();
    refreshView();
  }

  function confirmResidualFull(index) {
    const item = finishedLots[index];
    if (!item || !item.isResidual) {
      return;
    }

    const baseQty  = item.base_qty || 0;
    const addQty   = item.add_qty || 0;
    const current  = baseQty + addQty;
    const boxSize  = item.box_size || BOX_SIZE;

    const shortage = boxSize - current;
    if (shortage <= 0) {
      alert("이미 FULL 상태인 BOX 입니다.");
      return;
    }

    // 현재 기준 잔여수량 계산 (변경 전 기준)
    const actualTotal = PLAN_QTY + adjustQty;
    const inspectQty  = completedQty + defectTotal + lossQty;
    const remainQty   = Math.max(actualTotal - inspectQty, 0);

    if (remainQty < shortage) {
      alert(
        "미검사 잔여수량이 부족하여 이 BOX 를 완성할 수 없습니다.\n" +
        "부족분: " + shortage.toLocaleString() + " EA"
      );
      return;
    }

    if (!confirm(
      "이 잔량 BOX 를 FULL 로 채우시겠습니까?\n\n" +
      "현재 수량 : " + current.toLocaleString() + " EA\n" +
      "부족 수량 : " + shortage.toLocaleString() + " EA\n" +
      "완성 후 수량 : " + boxSize.toLocaleString() + " EA"
    )) {
      return;
    }

    // ✅ 이번 작업에서 shortage 만큼 채운 것으로 처리
    item.add_qty = (item.add_qty || 0) + shortage;
    item.qty     = baseQty + item.add_qty;   // 최종 25EA
    item.status  = "FULL";

    // 검사수량 / 잔여수량 재계산
    recalcCompletedQty();
    renderFinishedLots();
    refreshView();
  }
  // ----- 숫자 키패드 -----

  function openKeypad(displayEl, inputEl) {
    if (!keypadOverlay || !keypadDisplay || !inputEl) return;

    keypadTarget = { displayEl: displayEl, inputEl: inputEl };
    keypadDisplay.textContent = String(
      parseInt(inputEl.value || "0", 10) || 0
    );
    keypadOverlay.classList.remove("d-none");
  }

  function closeKeypad(apply) {
    if (!keypadOverlay) return;

    if (apply && keypadTarget && keypadDisplay) {
      let val = parseInt(keypadDisplay.textContent || "0", 10);
      if (isNaN(val)) val = 0;

      // 🔹 adjustQtyInput 일 때만 음수 허용, 나머지는 0 이하 금지
      if (!(keypadTarget &&
            keypadTarget.inputEl &&
            keypadTarget.inputEl.id === "adjustQtyInput")) {
        if (val < 0) val = 0;
      }

      const inputEl   = keypadTarget.inputEl;
      const displayEl = keypadTarget.displayEl;

      inputEl.value = String(val);
      if (displayEl) {
        if (displayEl.tagName === "INPUT") {
          displayEl.value = val.toString();
        } else {
          displayEl.textContent = val.toString();
        }
      }

      // ✅ 보정값이면 adjustQty 변수도 같이 업데이트
      if (inputEl.id === "adjustQtyInput") {
        adjustQty = val;
      }

      recalcFromDefectInputs();
      refreshView();
    }

    keypadTarget = null;
    keypadOverlay.classList.add("d-none");
  }

  if (keypadOverlay && keypadDisplay) {
    keypadButtons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        const key = btn.dataset.key;
        let text  = keypadDisplay.textContent || "0";

        if (key === "C") {
          text = "0";
        } else if (key === "BS") {
          text = text.slice(0, -1) || "0";
        } else if (key >= "0" && key <= "9") {
          if (text === "0") text = key;
          else text += key;
        }

        keypadDisplay.textContent = text;
      });
    });

    if (keypadOk) {
      keypadOk.addEventListener("click", function () {
        closeKeypad(true);
      });
    }
    if (keypadCancel) {
      keypadCancel.addEventListener("click", function () {
        closeKeypad(false);
      });
    }
  }

  // ----- 불량 카운터 -----

  document.querySelectorAll(".defect-row").forEach(function (row) {
    const minusBtn = row.querySelector(".btn-minus");
    const plusBtn  = row.querySelector(".btn-plus");
    const display  = row.querySelector("[data-role='display']");
    const input    = row.querySelector("[data-role='input']");
    if (!input) return;

    function setQty(newVal) {
      if (newVal < 0) newVal = 0;
      input.value = String(newVal);

      if (display) {
        if (display.tagName === "INPUT") {
          display.value = String(newVal);
        } else {
          display.textContent = String(newVal);
        }
      }

      recalcFromDefectInputs();
      refreshView();
    }

    if (minusBtn) {
      minusBtn.addEventListener("click", function () {
        const current = parseInt(input.value || "0", 10) || 0;
        setQty(current - 1);
      });
    }

    if (plusBtn) {
      plusBtn.addEventListener("click", function () {
        const current = parseInt(input.value || "0", 10) || 0;
        setQty(current + 1);
      });
    }

    if (display) {
      display.addEventListener("click", function () {
        openKeypad(display, input);
      });
    }
  });

  // ----- 실수량 보정입력(±EA) -----
  function setAdjustQty(newVal) {
    // 실수량 보정입력은 음수 허용 (±EA)
    adjustQty = newVal;

    if (adjustQtyInput) {
      adjustQtyInput.value = String(newVal);
    }
    if (adjustQtyDisplay) {
      adjustQtyDisplay.textContent = String(newVal);
    }

    refreshView();
  }

  // - 버튼
  if (adjustMinusBtn) {
    adjustMinusBtn.addEventListener("click", function () {
      setAdjustQty(adjustQty - 1);
    });
  }

  // + 버튼
  if (adjustPlusBtn) {
    adjustPlusBtn.addEventListener("click", function () {
      setAdjustQty(adjustQty + 1);
    });
  }

  // 숫자 박스 클릭 → 키패드
  if (adjustQtyDisplay && adjustQtyInput) {
    adjustQtyDisplay.addEventListener("click", function () {
      openKeypad(adjustQtyDisplay, adjustQtyInput);
    });
  }

  // 초기 렌더
  recalcFromDefectInputs();
  refreshView();
  renderFinishedLots();

  // ----- 1 BOX 포장 완료 -----
  if (btnBoxDone) {
    btnBoxDone.addEventListener("click", function () {
      const actualTotal = PLAN_QTY + adjustQty;
      const inspectQty  = completedQty + defectTotal + lossQty;
      const remainQty   = Math.max(actualTotal - inspectQty, 0);

      if (remainQty < BOX_SIZE) {
        alert("미검사 잔여수량이 박스당 포장수량보다 적어서 BOX를 만들 수 없습니다.");
        return;
      }

      addFinishedBox();
    });
  }

  // ----- 검사 마감 -----
  if (btnFinalize) {
    btnFinalize.addEventListener("click", function () {
      if (finalizeInput && finalizeInput.value === "1") {
        alert("이미 검사 마감 수량이 반영되었습니다.\n[저장]만 눌러 주세요.");
        return;
      }

      const actualTotal = PLAN_QTY + adjustQty;
      const inspectQty  = completedQty + defectTotal + lossQty;
      const remainQty   = Math.max(actualTotal - inspectQty, 0);

      if (remainQty >= BOX_SIZE) {
        alert(
          "미검사 잔여수량이 박스당 포장수량 이상입니다.\n" +
          "[1 BOX 포장 완료] 버튼으로 먼저 포장한 후 검사 마감해 주세요."
        );
        return;
      }

      let msg = "";
      if (remainQty > 0) {
        const previewSeq = finishedLots.length + 1;
        const lotDate    = getLotDate();
        const seqStr     = String(previewSeq).padStart(2, "0");
        const lotNo      = "C-" + lotDate + "-" + seqStr;

        msg =
          "미검사 잔여수량 " +
          remainQty.toLocaleString() +
          " EA 를\n" +
          "잔량박스로 생성하고 검사 마감하시겠습니까?";
      } else {
        msg =
          "미검사 잔여수량이 0EA 입니다.\n" +
          "그대로 검사 마감하시겠습니까?";
      }

      if (!confirm(msg)) {
        return;
      }

      if (remainQty > 0) {
        addPartialBox(remainQty);
      }

      if (statusInput) {
        statusInput.value = "DONE";
      }
      if (finalizeInput) {
        finalizeInput.value = "1";
      }

      refreshView();
      alert("검사 마감 수량이 반영되었습니다.\n이 상태에서 [저장] 버튼을 눌러 주세요.");
    });
  }

  // ----- 잔량 BOX 모달 이벤트 바인딩 -----
  if (btnOpenResidual) {
    btnOpenResidual.addEventListener("click", openResidualModal);
  }
  if (btnResidualApply) {
    btnResidualApply.addEventListener("click", applyResidualSelection);
  }
  if (btnResidualClose) {
    btnResidualClose.addEventListener("click", closeResidualModal);
  }
  if (btnResidualCancel) {
    btnResidualCancel.addEventListener("click", closeResidualModal);
  }

})();
