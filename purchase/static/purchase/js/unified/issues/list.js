/* purchase/templates/purchase/unified/issues/list.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
  /* ========== 공통 유틸 ========== */
  function getCsrfToken(){
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : "";
  }
  function getMoveDate(){
    const el = document.getElementById('move_date');
    return (el && el.value) ? el.value : PAGE_CFG.today;
  }
  function getListDest(){
    const el = document.getElementById('list-dest');
    return el ? el.value : "";
  }
  async function postJSON(url, payload){
    const resp = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type':'application/json',
        'X-CSRFToken': getCsrfToken()
      },
      body: JSON.stringify(payload || {}),
    });
    let data = {};
    try { data = await resp.json(); } catch(e) {}
    if (!resp.ok || data.ok === false){
      throw new Error(data.msg || data.detail || '처리 중 오류가 발생했습니다.');
    }
    return data;
  }

  /* ========== 화면 갱신 유틸 ========== */

  // 헤더 LOT 교차색 + 병합은 static/js/erp.js (ERP.regroup) 공통 함수 사용

  // 강조(행 하이라이트) 무효화 – 호출해도 스타일 변화 없음
  function _toggleRowClassByCheckbox(cb){ /* no-op */ }

  // 같은 헤더 LOT 그룹의 체크박스 일괄 동기화
  function setLotGroupCheckedByRow(tr, checked){
    if (!tr) return;
    const lot = tr.dataset.receiptLot;
    if (!lot) return;
    document
      .querySelectorAll(`#issue-list-body tr[data-receipt-lot="${lot}"] .row-check`)
      .forEach(cb => {
        cb.checked = checked;
        _toggleRowClassByCheckbox(cb);
      });
  }

  // 행 제거 후 재적용(교차색 + rowspan)
  function removeRowsByLineIds(ids){
    (ids || []).forEach(id => {
      const row = document.querySelector(`tr[data-line-id="${id}"]`);
      if (row) row.remove();
    });
    ERP.regroup(document.getElementById('issue-list-body'));
  }

  /* ========== 메인 바인딩 ========== */
  document.addEventListener('DOMContentLoaded', () => {
    const body = document.getElementById('issue-list-body');

    // 행 클릭 → 그 LOT 전체 체크/해제
    body.addEventListener('click', (e) => {
      if (e.target.closest('input,select,button,textarea,a')) return;
      const tr = e.target.closest('tr[data-line-id]');
      if (!tr) return;
      const cb = tr.querySelector('.row-check');
      if (!cb) return;
      cb.checked = !cb.checked;
      setLotGroupCheckedByRow(tr, cb.checked);
    });

    // 개별 체크박스 직접 조작 → 그 LOT 전체 동기화
    body.addEventListener('change', (e) => {
      const cb = e.target.closest('.row-check');
      if (!cb) return;
      const tr = cb.closest('tr[data-line-id]');
      setLotGroupCheckedByRow(tr, cb.checked);
    });

    // 전체 선택 토글
    document.getElementById('chk-all')?.addEventListener('change', (e) => {
      document.querySelectorAll('.row-check').forEach(cb => {
        cb.checked = e.target.checked;
        _toggleRowClassByCheckbox(cb);
      });
    });

    /* ── 단건 이동 ── */
    document.body.addEventListener('click', async (e) => {
      const btn = e.target.closest('.btn-move-one');
      if (!btn) return;

      const tr = btn.closest('tr[data-line-id]');
      const receiptId = tr?.dataset.receiptId;
      const lineId    = Number(tr?.dataset.lineId || '0');
      if (!receiptId || !lineId){
        alert('행 식별자가 없습니다.');
        return;
      }

      const destSel = tr.querySelector('.dest-select-row');
      const destId  = Number(destSel?.value || (getListDest() || '0'));
      if (!Number.isInteger(destId) || destId <= 0){
        alert('이동할 창고를 선택하세요.');
        return;
      }

      const remark = tr.querySelector('.remark-input')?.value || '';
      btn.disabled = true;
      try{
        const data = await postJSON(PAGE_CFG.uniIssueAdd, {
          cat        : PAGE_CFG.cat,
          receipt_id : receiptId,
          dest_wh_id : destId,
          move_date  : getMoveDate(),
          remark     : remark,
          sub_line_ids: [lineId],
        });
        const mids = data.moved_ids || [];
        const sids = data.skipped_ids || [];
        if (mids.includes(lineId) || (data.moved || 0) > 0){
          removeRowsByLineIds([lineId]);
        } else if (sids.includes(lineId)){
          alert('이미 목적지에 있습니다.');
        } else {
          alert('이동 항목이 없습니다.');
        }
      }catch(err){
        alert(err.message);
      }finally{
        btn.disabled = false;
      }
    });

    /* ── 선택항목 모두이동 ── */
    document.getElementById('btn-bulk-move')?.addEventListener('click', async () => {
      const destId = Number(getListDest() || '0');
      if (!Number.isInteger(destId) || destId <= 0){
        alert('이동할 창고를 선택하세요.');
        return;
      }
      const moveDate = getMoveDate();

      const checked = [...document.querySelectorAll('.row-check:checked')];
      if (checked.length === 0){
        alert('이동할 항목을 체크하세요.');
        return;
      }

      // receipt별 묶기
      const groups = {};
      checked.forEach(cb => {
        const rid = cb.dataset.receipt;
        const lid = Number(cb.dataset.lineId || '0');
        if (!rid || !Number.isInteger(lid) || lid <= 0) return;
        (groups[rid] ||= []).push(lid);
      });

      const rids = Object.keys(groups);
      if (rids.length === 0){
        alert('유효한 항목이 없습니다.');
        return;
      }

      let movedCnt = 0, skippedCnt = 0, errorCnt = 0;
      const btn = document.getElementById('btn-bulk-move');
      btn.disabled = true;

      try{
        for (const rid of rids){
          const lineIds = groups[rid];
          const data = await postJSON(PAGE_CFG.uniIssueAdd, {
            cat         : PAGE_CFG.cat,
            receipt_id  : rid,
            dest_wh_id  : destId,
            move_date   : moveDate,
            remark      : '',
            sub_line_ids: lineIds,
          });
          const mids = data.moved_ids || [];
          const sids = data.skipped_ids || [];
          removeRowsByLineIds(mids);
          movedCnt   += mids.length || (data.moved || 0);
          skippedCnt += sids.length;
          if (data.ok !== true && data.reason !== 'already_there'){
            errorCnt++;
          }
        }
        if (movedCnt || skippedCnt || errorCnt){
          console.log(`이동 ${movedCnt} / 스킵 ${skippedCnt} / 오류 ${errorCnt}`);
        }
      }catch(err){
        alert(err.message);
      }finally{
        btn.disabled = false;
      }
    });
  });
