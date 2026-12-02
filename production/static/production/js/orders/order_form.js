/* production/templates/production/orders/order_form.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
/* ============================================================================
   Production Order Form – Final Refactor (주요 보완: per-line product/customer, TOTAL_FORMS, 시간주입)
============================================================================ */
(function () {
  'use strict';

  const SEL = {
    tbody: '#line-tbody',
    form: '#order-form',
    formsetTF: (prefix) => `input[name="${prefix}-TOTAL_FORMS"]`,
    seq: '.seq',
    cell: { name: '.cell-name', hanger: '.cell-hanger', prod: '.cell-prod', start: '.cell-start', end: '.cell-end' },
    hidden: {
      start: 'input.line-start', end: 'input.line-end',
      rackCap: '.cap-rack', rackCnt: '.rack-count', hangCap: '.cap-hanger', hangCnt: '.hanger-count',
      del: '.del-flag',
      prodId: '.line-product-id', custId: '.line-customer-id'
    },
    header: { date: '#chk-date', start: '#chk-start', gap: '#timestep' },
    suju: { form: '#suju-search-form', tbody: '#suju-tbody', count: '#suju-count', reset: '#btn-suju-reset' },
    search: { reset: '#btn-search-reset', form: '#search-form', rows: '.sr-row', arrow: '.sr-row .arrow', btnApply: '.sr-row .btn-apply' },
    dummy: { inc: '#dummy-inc', dec: '#dummy-dec', add: '#btn-dummy-append', val: '#dummy-hanger' },
    lineBtn: { up: 'button.btn-up', down: 'button.btn-down', del: 'button.btn-del' },
    lastPlanWrap: '#last-plan-wrap',
    lastPlanTbody: '#last-plan-table tbody',
    baseMode: 'input[name="baseMode"]'
  };

  const S = {
    formPrefix: PAGE_CFG.formsetPrefix,
    TBody: null,
    $totalForms: null,
    formsCount: 0,       // 삭제 포함 총 폼 수(인덱스 upper bound)
    LAST_PLAN_END: null, // Date | null
  };

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $all = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const toInt = (v, d=0) => { if (v==null) return d; const n=parseInt(String(v).replace(/[^\d\-]/g,''),10); return Number.isFinite(n)?n:d; };
  const pad2 = (n) => String(n).padStart(2,'0');
  const parseMMSS = (v) => { const m=(v||'').trim().match(/^(\d{1,2}):([0-5]\d)$/); return m?(parseInt(m[1],10)*60+parseInt(m[2],10)):null; };
  const parseYYYYMMDDHHMM = (txt) => { const m=(txt||'').trim().match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})$/); return m?new Date(+m[1],+m[2]-1,+m[3],+m[4],+m[5],0,0):null; };
  const fmtDT = (dt) => dt.getFullYear()+'-'+pad2(dt.getMonth()+1)+'-'+pad2(dt.getDate())+' '+pad2(dt.getHours())+':'+pad2(dt.getMinutes());

  const getBaseMode = () => ($(`${SEL.baseMode}:checked`)?.value) || 'header';
  const getHeaderStart = () => {
    const $date = $(SEL.header.date), $start = $(SEL.header.start);
    if (!($date && $date.value && $start && $start.value)) return null;
    const ds=$date.value.split('-'), ts=$start.value.split(':');
    return new Date(+ds[0], +ds[1]-1, +ds[2], +ts[0], +ts[1], 0, 0);
  };
  const getGapSec = () => parseMMSS($(SEL.header.gap)?.value || '');

  const visibleRows = () => {
    if (!S.TBody) return [];
    return $all('tr', S.TBody).filter(tr => tr.style.display !== 'none' && !tr.querySelector('td[colspan]'));
  };
  const allRows = () => $all('tr', S.TBody).filter(tr => !tr.querySelector('td[colspan]'));

  const getFirstRowStart = () => {
    const rows = visibleRows();
    if (!rows.length) return null;
    return parseYYYYMMDDHHMM((rows[0].querySelector(SEL.cell.start)?.textContent || '').trim());
  };
  const setFirstRowStartIfEmpty = (dt) => {
    const rows = visibleRows();
    if (!rows.length || !dt) return;
    const cell = rows[0].querySelector(SEL.cell.start);
    const has = (cell?.textContent || '').trim();
    if (!has && cell) cell.textContent = fmtDT(dt);
  };

  const recalcTimesForAllRows = () => {
    const rows = visibleRows(); if (!rows.length) return;
    const gapSec = getGapSec(); if (gapSec == null) return;

    let base = getFirstRowStart();
    if (!base) {
      if (getBaseMode()==='last' && S.LAST_PLAN_END instanceof Date && !isNaN(S.LAST_PLAN_END)) base = new Date(S.LAST_PLAN_END.getTime());
      else base = getHeaderStart();
      setFirstRowStartIfEmpty(base);
    }
    if (!base) return;

    let running = new Date(base.getTime());
    rows.forEach((tr, idx) => {
      const start = (idx===0) ? new Date(base.getTime()) : new Date(running.getTime());
      let hanger = toInt(tr.querySelector(SEL.hidden.hangCnt)?.value, 0);
      if (!hanger) {
        const cellTxt = tr.querySelector(SEL.cell.hanger)?.textContent || '0';
        hanger = toInt(cellTxt.replace(/[^\d]/g,''), 0);
      }
      const end = new Date(start.getTime() + (hanger * gapSec * 1000));
      const cStart = tr.querySelector(SEL.cell.start);
      const cEnd = tr.querySelector(SEL.cell.end);
      if (cStart) cStart.textContent = fmtDT(start);
      if (cEnd)   cEnd.textContent   = fmtDT(end);
      running = end;
    });
  };

  const computeBaseStartForAppend = () => {
    const rows = visibleRows();
    if (rows.length) {
      const lastEndTxt = (rows[rows.length-1].querySelector(SEL.cell.end)?.textContent || '').trim();
      return parseYYYYMMDDHHMM(lastEndTxt) || getHeaderStart();
    }
    if (getBaseMode()==='last') {
      if (S.LAST_PLAN_END instanceof Date && !isNaN(S.LAST_PLAN_END)) return new Date(S.LAST_PLAN_END.getTime());
      return null;
    }
    return getHeaderStart();
  };

  const ensureLastPlanReadyIfNeeded = () => {
    if (getBaseMode() !== 'last') return true;
    if (S.LAST_PLAN_END instanceof Date && !isNaN(S.LAST_PLAN_END)) return true;
    const domTxt = document.querySelector('#last-plan-table tbody tr td:last-child')?.textContent || '';
    const dt = parseYYYYMMDDHHMM(domTxt);
    if (dt) { S.LAST_PLAN_END = dt; return true; }
    alert('마지막 계획 시간이 아직 준비되지 않았습니다. 헤더시간을 선택하거나 최근 작업 목록이 표시된 뒤 다시 시도하세요.');
    return false;
  };

  const recalcSearchRow = (tr) => {
    const hanger = toInt(tr.querySelector('.hanger-val')?.textContent, 0);
    const capH   = toInt(tr.querySelector('.cap-hanger-val')?.textContent, 0);
    const capR   = toInt(tr.querySelector('.cap-rack-val')?.textContent, 0);
    const prod   = Math.max(0, hanger * capH * capR);
    const prodSpan = tr.querySelector('.prod-val');
    if (prodSpan) prodSpan.textContent = (prod||0).toLocaleString();
    return {hanger, capH, capR, prod:(prod||0)};
  };

  const bumpProd = (tr, delta) => {
    const capR = toInt(tr.querySelector('.cap-rack-val')?.textContent, 0);
    const capH = toInt(tr.querySelector('.cap-hanger-val')?.textContent, 1);
    const cur  = toInt((tr.querySelector('.prod-val')?.textContent || '').replace(/,/g,''), 0);
    const next = Math.max(0, cur + delta*capR);
    const rackCount = capR>0 ? Math.ceil(next/capR) : 0;
    const hanger    = capH>0 ? Math.ceil(rackCount/capH) : 0;
    const hangerSpan = tr.querySelector('.hanger-val');
    const prodSpan   = tr.querySelector('.prod-val');
    if (hangerSpan) hangerSpan.textContent = hanger;
    if (prodSpan)   prodSpan.textContent   = next.toLocaleString();
  };

  const resequence = () => { visibleRows().forEach((tr, i) => { const seq = tr.querySelector(SEL.seq); if (seq) seq.value = i+1; }); };

  const initHeaderAndClean = () => {
    const $date  = $(SEL.header.date);
    const $start = $(SEL.header.start);
    const $gap   = $(SEL.header.gap);
    const now = new Date();
    if ($date)  $date.value  = now.getFullYear()+'-'+pad2(now.getMonth()+1)+'-'+pad2(now.getDate());
    if ($start) $start.value = pad2(now.getHours())+':'+pad2(now.getMinutes());
    if ($gap && !$gap.value) $gap.value = '4:30';

    // 초기 formsCount 셋업(TOTAL_FORMS 기반)
    S.formsCount = toInt($(SEL.formsetTF(S.formPrefix))?.value, 0);
  };

  const initSujuSearch = () => {
    const form  = $(SEL.suju.form);
    const body  = $(SEL.suju.tbody);
    const count = $(SEL.suju.count);
    if (!form) return;

    form.addEventListener('submit', (e)=>{
      e.preventDefault();
      const params = new URLSearchParams(new FormData(form)).toString();
      const url = PAGE_CFG.searchSalesOrders + "?" + params;
      fetch(url, {headers:{'X-Requested-With':'XMLHttpRequest'}})
        .then(res=>{ if(!res.ok) throw new Error('검색 실패'); return res.json(); })
        .then(data=>{
          const rows = data.results || [];
          if (body) body.innerHTML = '';
          if (count) count.textContent = rows.length+'건';
          if(!rows.length){
            if (body) body.innerHTML = '<tr><td colspan="8" class="text-center">검색 결과가 없습니다.</td></tr>';
            return;
          }
          rows.forEach((r,i)=>{
            const tr = document.createElement('tr');
            tr.innerHTML =
              '<td class="text-center">'+(i+1)+'</td>'+
              '<td class="text-start">'+(r.product_code || '')+'</td>'+
              '<td class="text-start">'+(r.product_name || '')+'</td>'+
              '<td class="text-center">'+(r.customer_name || '')+'</td>'+
              '<td class="text-end">'+((r.order_qty||0).toLocaleString())+'</td>'+
              '<td class="text-center">'+(r.order_date || '')+'</td>'+
              '<td class="text-center">'+(r.planned_ship_date || r.delivery_date || '')+'</td>'+
              '<td class="text-center">'+((r.injection_stock!=null)? r.injection_stock : '-')+'</td>';
            if (body) body.appendChild(tr);
          });
        })
        .catch(()=> alert('검색 중 오류가 발생했습니다.'));
    });
  };

  const initSearchRowCalc = () => {
    $all(SEL.search.rows).forEach(recalcSearchRow);

    document.addEventListener('click', (e)=>{
      const arrow = e.target.closest(SEL.search.arrow);
      if (!arrow) return;
      const tr = arrow.closest('.sr-row'); if(!tr) return;
      const field = arrow.getAttribute('data-field');
      if (field === 'prod'){ bumpProd(tr, arrow.classList.contains('inc') ? +1 : -1); return; }
      const span = (field === 'hanger') ? tr.querySelector('.hanger-val') : tr.querySelector('.cap-hanger-val');
      let v = toInt(span ? span.textContent : '0', 0);
      if (arrow.classList.contains('inc')) v += 1;
      if (arrow.classList.contains('dec')) v = Math.max(0, v-1);
      if (span) span.textContent = v;
      recalcSearchRow(tr);
    });

    $all(SEL.search.btnApply).forEach(btn=>{
      btn.addEventListener('click', ()=>{
        if (!S.TBody) return;
        const row = btn.closest('.sr-row'); if(!row) return;
        if (!ensureLastPlanReadyIfNeeded()) return;

        const vals = recalcSearchRow(row);
        const capR = vals.capR, capH = vals.capH, hanger = vals.hanger, prod = vals.prod;
        if (!capR || !prod){ alert('생산량 0은 추가할 수 없습니다. 투입행거/렉수량/렉당EA를 확인하세요.'); return; }

        const gapSec = getGapSec();
        const baseStart = computeBaseStartForAppend();
        if (gapSec == null || !baseStart){ alert('작업일자/시작시간/행거간격 또는 마지막 계획 시간이 유효하지 않습니다.'); return; }

        // 헤더(요약) 값도 채워두되, 라인별 히든을 우선 사용
        const prodSel = document.getElementById('id_product');
        const custSel = document.getElementById('id_customer');
        //if (prodSel) prodSel.value = row.getAttribute('data-product');
        //if (custSel) custSel.value = row.getAttribute('data-customer');

        const start = new Date(baseStart.getTime());
        const end   = new Date(start.getTime() + (hanger * gapSec * 1000));
        const startText = fmtDT(start), endText = fmtDT(end);

        const idx = S.formsCount; // 다음 인덱스 = 현재 총 폼 수
        const prodName = row.getAttribute('data-product-name') || (row.querySelector('td:nth-child(3)')?.textContent || '');
        const rackCount = hanger * capH;

        const html =
          '<tr class="row-flash">'+
            `<td><input type="number" name="${S.formPrefix}-${idx}-sequence" value="${visibleRows().length+1}" class="form-control form-control-sm text-center seq"></td>`+
            `<td class="cell-spec">${row.getAttribute('data-spec')||''}</td>`+
            `<td class="cell-material text-center">${row.getAttribute('data-material')||''}</td>`+
            `<td class="cell-name text-start">${prodName||''}</td>`+
            `<td class="cell-hanger text-end">${hanger.toLocaleString()}</td>`+
            `<td class="cell-prod text-end">${prod.toLocaleString()}</td>`+
            `<td class="cell-start text-center">${startText}</td>`+
            `<td class="cell-end text-center">${endText}</td>`+
            `<td><input type="text" name="${S.formPrefix}-${idx}-remark" class="form-control form-control-sm remark"></td>`+
            '<td class="text-center">'+
              '<button type="button" class="icon-btn btn-up">▲</button>'+
              '<button type="button" class="icon-btn btn-down">▼</button>'+
            '</td>'+
            '<td class="text-center">'+
              '<button type="button" class="btn-erp btn-erp-danger btn-del">삭제</button>'+
              `<input type="checkbox" name="${S.formPrefix}-${idx}-DELETE" class="d-none del-flag">`+
            '</td>'+
            // 수량/용량
            `<input type="number" name="${S.formPrefix}-${idx}-rack_capacity"    class="d-none cap-rack"    value="${capR}">`+
            `<input type="number" name="${S.formPrefix}-${idx}-rack_count"       class="d-none rack-count"  value="${rackCount}">`+
            `<input type="number" name="${S.formPrefix}-${idx}-hanger_capacity"  class="d-none cap-hanger"  value="${capH}">`+
            `<input type="number" name="${S.formPrefix}-${idx}-hanger_count"     class="d-none hanger-count" value="${hanger}">`+
            // [중요] per-line product/customer
            `<input type="hidden" name="${S.formPrefix}-${idx}-product_id"  class="line-product-id"  value="${row.getAttribute('data-product')||''}">`+
            `<input type="hidden" name="${S.formPrefix}-${idx}-customer_id" class="line-customer-id" value="${row.getAttribute('data-customer')||''}">`+
            // 시간 텍스트
            `<input type="hidden" name="${S.formPrefix}-${idx}-start_text" class="line-start" value="${startText}">`+
            `<input type="hidden" name="${S.formPrefix}-${idx}-end_text"   class="line-end"   value="${endText}">`+
          '</tr>';

        // 첫 빈 안내행 제거
        if (S.TBody.children.length===1 && S.TBody.firstElementChild.querySelector('td[colspan]')) S.TBody.innerHTML = '';
        S.TBody.insertAdjacentHTML('beforeend', html);

        // 총 폼 수 증가(TOTAL_FORMS는 삭제 포함 총 개수)
        S.formsCount += 1;
        if (S.$totalForms) S.$totalForms.value = String(S.formsCount);

        resequence();
        recalcTimesForAllRows();
        S.TBody.lastElementChild?.scrollIntoView({behavior:'smooth', block:'nearest'});
      });
    });
  };

  const bindMoveDelete = () => {
    if (!S.TBody) return;
    S.TBody.addEventListener('click', (e)=>{
      const btn = e.target.closest(`${SEL.lineBtn.up},${SEL.lineBtn.down},${SEL.lineBtn.del}`);
      if (!btn) return;
      const tr = btn.closest('tr'); if (!tr) return;

      if (btn.matches(SEL.lineBtn.up)) {
        const prev = tr.previousElementSibling;
        if (prev && !prev.querySelector('td[colspan]')) {
          prev.before(tr);
          resequence(); recalcTimesForAllRows();
        }
        return;
      }
      if (btn.matches(SEL.lineBtn.down)) {
        const next = tr.nextElementSibling;
        if (next && !next.querySelector('td[colspan]')) {
          next.after(tr);
          resequence(); recalcTimesForAllRows();
        }
        return;
      }
      if (btn.matches(SEL.lineBtn.del)) {
        const del = tr.querySelector(SEL.hidden.del);
        if (del) del.checked = true;  // 폼은 유지, 삭제 플래그만 설정
        tr.style.display = 'none';
        // TOTAL_FORMS는 유지(삭제 포함 총 개수)
        resequence(); recalcTimesForAllRows();
      }
    });
  };

  const bindHeaderRecalc = () => {
    ['chk-date','chk-start','timestep'].forEach((id)=>{
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener('change', recalcTimesForAllRows);
      el.addEventListener('input',  recalcTimesForAllRows);
    });

    const $date  = document.getElementById('chk-date');
    const $start = document.getElementById('chk-start');
    const $gap   = document.getElementById('timestep');

    document.getElementById('btn-now')?.addEventListener('click', ()=>{
      const now = new Date();
      if ($date)  $date.value  = now.getFullYear()+'-'+pad2(now.getMonth()+1)+'-'+pad2(now.getDate());
      if ($start) $start.value = pad2(now.getHours())+':'+pad2(now.getMinutes());
      recalcTimesForAllRows();
    });

    $all('#check-form [data-delta]').forEach((btn)=>{
      btn.addEventListener('click', ()=>{
        const delta = parseInt(btn.getAttribute('data-delta'),10) || 0;
        if (!($date && $start && $date.value && $start.value)) return;
        const base = getHeaderStart(); if (!base) return;
        base.setMinutes(base.getMinutes() + delta);
        $date.value  = base.getFullYear()+'-'+pad2(base.getMonth()+1)+'-'+pad2(base.getDate());
        $start.value = pad2(base.getHours())+':'+pad2(base.getMinutes());
        recalcTimesForAllRows();
      });
    });

    document.getElementById('btn-clear-check')?.addEventListener('click', ()=>{
      const now=new Date();
      if ($date)  $date.value  = now.getFullYear()+'-'+pad2(now.getMonth()+1)+'-'+pad2(now.getDate());
      if ($start) $start.value = pad2(now.getHours())+':'+pad2(now.getMinutes());
      if ($gap && !$gap.value) $gap.value = '4:30';
      recalcTimesForAllRows();
    });

    $all(SEL.baseMode).forEach(r=>{ r.addEventListener('change', ()=> { updateLastPlanPreview(); }); });
  };

  const beforeSubmit = () => {
    const form = $(SEL.form); if(!form) return;
    form.addEventListener('submit', (e)=>{
      const rowsVisible = visibleRows();
      const rowsAll = allRows();

      if (!rowsVisible.length){
        e.preventDefault();
        alert('라인이 없습니다. 검색 결과에서 [추가] 후 저장하세요.');
        return;
      }

      recalcTimesForAllRows();

      // 각 폼의 start_text / end_text가 없으면 생성
      rowsAll.forEach((tr)=>{
        const sTxt = (tr.querySelector(SEL.cell.start)?.textContent || '').trim();
        const eTxt = (tr.querySelector(SEL.cell.end)?.textContent   || '').trim();

        let sHid = tr.querySelector(SEL.hidden.start);
        let eHid = tr.querySelector(SEL.hidden.end);
        if (!sHid) { sHid = document.createElement('input'); sHid.type='hidden'; sHid.className='line-start'; tr.appendChild(sHid); }
        if (!eHid) { eHid = document.createElement('input'); eHid.type='hidden'; eHid.className='line-end'; tr.appendChild(eHid); }

        // name 부여(없다면 추정 인덱스로) — 이미 있는 경우 그대로 둠
        if (!sHid.name || !eHid.name){
          // tr 내부의 어떤 input name 이든 하나 골라 prefix-idx-... 패턴에서 idx 추출
          const anyInput = tr.querySelector('[name]');
          if (anyInput){
            const m = anyInput.name.match(/^(.*-\d+)-/); // prefix-idx-
            if (m){ sHid.name = m[1] + '-start_text'; eHid.name = m[1] + '-end_text'; }
          }
        }
        sHid.value = sTxt;
        eHid.value = eTxt;
      });

      // 헤더 planned_start/planned_end = 가시행의 첫 시작/마지막 종료
      const firstStart = (rowsVisible[0].querySelector(SEL.cell.start)?.textContent || '').trim();
      const lastEnd    = (rowsVisible[rowsVisible.length-1].querySelector(SEL.cell.end)?.textContent || '').trim();
      const ps = document.getElementById('id_planned_start');
      const pe = document.getElementById('id_planned_end');
      if (ps && firstStart) ps.value = firstStart;
      if (pe && lastEnd)    pe.value = lastEnd;

      // [핵심] TOTAL_FORMS는 삭제 포함 총 폼 수로 고정
      if (S.$totalForms) S.$totalForms.value = String(S.formsCount);
    });
  };

  const initSujuDefaultMonthRange = () => {
    const form = $(SEL.suju.form);
    if (!form) return;
    const from1 = form.querySelector('input[name="order_date_from"]');
    const to1   = form.querySelector('input[name="order_date_to"]');
    const from2 = form.querySelector('input[name="delivery_date_from"]');
    const to2   = form.querySelector('input[name="delivery_date_to"]');

    const now   = new Date();
    const first = new Date(now.getFullYear(), now.getMonth(), 1);
    const last  = new Date(now.getFullYear(), now.getMonth()+1, 0);

    const vFirst = first.getFullYear() + '-' + pad2(first.getMonth()+1) + '-' + pad2(first.getDate());
    const vLast  = last.getFullYear()  + '-' + pad2(last.getMonth()+1)  + '-' + pad2(last.getDate());

    if (from1 && !from1.value) from1.value = vFirst;
    if (to1   && !to1.value)   to1.value   = vLast;
    if (from2 && !from2.value) from2.value = vFirst;
    if (to2   && !to2.value)   to2.value   = vLast;
  };

  const bindResetButtons = () => {
    (function(){
      const $form  = $(SEL.suju.form);
      const $tbody = $(SEL.suju.tbody);
      const $count = $(SEL.suju.count);
      const $reset = $(SEL.suju.reset);
      if ($reset) $reset.addEventListener('click', ()=>{
        if ($form){ $all('input[type="date"], input[type="text"]', $form).forEach(i=>{ i.value=''; }); }
        if ($count) $count.textContent = '';
        if ($tbody) $tbody.innerHTML = '<tr><td colspan="8" class="text-center">검색 조건을 입력하고 조회를 눌러주세요.</td></tr>';
      });
    })();
    (function(){
      const $form  = $(SEL.search.form);
      const $reset = $(SEL.search.reset);
      const $tbody = document.querySelector('#search-list tbody');
      if ($reset) $reset.addEventListener('click', ()=>{
        if ($form){ $all('input[type="text"]', $form).forEach(i=>{ i.value=''; }); $all('select', $form).forEach(s=>{ s.value=''; }); }
        if ($tbody) $tbody.innerHTML = '<tr><td colspan="8" class="text-center">검색 조건을 입력하고 조회를 눌러주세요.</td></tr>';
      });
    })();
  };

  async function fetchLastPlan(){
    try {
      const res = await fetch(PAGE_CFG.lastEnd, {headers:{'X-Requested-With':'XMLHttpRequest'}});
      if (!res.ok) return null;
      return await res.json();
    } catch { return null; }
  }

  async function updateLastPlanPreview(){
    const wrap  = $(SEL.lastPlanWrap);
    const tbody = $(SEL.lastPlanTbody);
    if (!wrap || !tbody) return;

    wrap.style.display = '';
    tbody.innerHTML = '<tr><td colspan="7" class="text-center">읽는 중...</td></tr>';

    const data = await fetchLastPlan();
    if (!data || !data.last_end){
      S.LAST_PLAN_END = null;
      tbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted">최근 작업이 없습니다.</td></tr>';
      return;
    }
    const dt = parseYYYYMMDDHHMM(data.last_end);
    S.LAST_PLAN_END = dt;

    tbody.innerHTML =
      `<tr>
        <td class="text-start">${data.lot||''}</td>
        <td class="text-start">${data.product_name||''}</td>
        <td class="text-start">${data.customer_name||''}</td>
        <td class="text-end">${(data.hanger_count||0).toLocaleString()}</td>
        <td class="text-end">${(data.prod_qty||0).toLocaleString()}</td>
        <td class="text-center">${data.last_start||''}</td>
        <td class="text-center">${data.last_end||''}</td>
      </tr>`;
  }

  const initDummyAppend = () => {
    const incBtn = $(SEL.dummy.inc), decBtn = $(SEL.dummy.dec), addBtn = $(SEL.dummy.add), disp = $(SEL.dummy.val);
    if (!(incBtn && decBtn && addBtn && disp)) return;

    const DUMMY_PRODUCT_ID  = window.DUMMY_PRODUCT_ID  || '';
    const DUMMY_CUSTOMER_ID = window.DUMMY_CUSTOMER_ID || '';
    const getCount = () => Math.max(0, toInt(disp.textContent || '1', 1));

    incBtn.addEventListener('click', ()=> { disp.textContent = String(getCount()+1); });
    decBtn.addEventListener('click', ()=> { disp.textContent = String(Math.max(0, getCount()-1)); });

    addBtn.addEventListener('click', ()=>{
      if (!S.TBody) return;
      if (!ensureLastPlanReadyIfNeeded()) return;

      const hanger = getCount();
      if (!hanger){ alert('빈행거 수가 0입니다.'); return; }

      const gapSec = getGapSec();
      const baseStart = computeBaseStartForAppend();
      if (gapSec == null || !baseStart){ alert('작업일자/시작시간/행거간격 또는 마지막 계획 시간이 유효하지 않습니다.'); return; }

      const prodSel = document.getElementById('id_product');
      const custSel = document.getElementById('id_customer');
      if (DUMMY_PRODUCT_ID && prodSel)  prodSel.value = DUMMY_PRODUCT_ID;
      if (DUMMY_CUSTOMER_ID && custSel) custSel.value = DUMMY_CUSTOMER_ID;

      const start = new Date(baseStart.getTime());
      const end   = new Date(start.getTime() + (hanger * gapSec * 1000));
      const startText = fmtDT(start), endText = fmtDT(end);

      const idx = S.formsCount;

      const html =
        '<tr class="row-flash">'+
          `<td><input type="number" name="${S.formPrefix}-${idx}-sequence" value="${visibleRows().length+1}" class="form-control form-control-sm text-center seq"></td>`+
          '<td class="cell-spec"></td>'+
          '<td class="cell-material text-center"></td>'+
          '<td class="cell-name text-start">빈행거</td>'+
          `<td class="cell-hanger text-end">${hanger.toLocaleString()}</td>`+
          '<td class="cell-prod text-end">0</td>'+
          `<td class="cell-start text-center">${startText}</td>`+
          `<td class="cell-end text-center">${endText}</td>`+
          `<td><input type="text" name="${S.formPrefix}-${idx}-remark" class="form-control form-control-sm remark" value="빈행거"></td>`+
          '<td class="text-center">'+
            '<button type="button" class="icon-btn btn-up">▲</button>'+
            '<button type="button" class="icon-btn btn-down">▼</button>'+
          '</td>'+
          '<td class="text-center">'+
            '<button type="button" class="btn-erp btn-erp-danger btn-del">삭제</button>'+
            `<input type="checkbox" name="${S.formPrefix}-${idx}-DELETE" class="d-none del-flag">`+
          '</td>'+
          // 빈행거: 수량/용량
          `<input type="number" name="${S.formPrefix}-${idx}-rack_capacity"    class="d-none cap-rack"   value="0">`+
          `<input type="number" name="${S.formPrefix}-${idx}-rack_count"       class="d-none rack-count" value="0">`+
          `<input type="number" name="${S.formPrefix}-${idx}-hanger_capacity"  class="d-none cap-hanger" value="1">`+
          `<input type="number" name="${S.formPrefix}-${idx}-hanger_count"     class="d-none hanger-count" value="${hanger}">`+
          // [중요] per-line product/customer
          `<input type="hidden" name="${S.formPrefix}-${idx}-product_id"  class="line-product-id"  value="${DUMMY_PRODUCT_ID}">`+
          `<input type="hidden" name="${S.formPrefix}-${idx}-customer_id" class="line-customer-id" value="${DUMMY_CUSTOMER_ID}">`+
          // 시간 텍스트
          `<input type="hidden" name="${S.formPrefix}-${idx}-start_text" class="line-start" value="${startText}">`+
          `<input type="hidden" name="${S.formPrefix}-${idx}-end_text"   class="line-end"   value="${endText}">`+
        '</tr>';

      if (S.TBody.children.length===1 && S.TBody.firstElementChild.querySelector('td[colspan]')) S.TBody.innerHTML = '';
      S.TBody.insertAdjacentHTML('beforeend', html);

      S.formsCount += 1;
      if (S.$totalForms) S.$totalForms.value = String(S.formsCount);

      resequence();
      recalcTimesForAllRows();
      S.TBody.lastElementChild?.scrollIntoView({behavior:'smooth', block:'nearest'});
    });
  };

  document.addEventListener('DOMContentLoaded', function(){
    S.TBody       = $(SEL.tbody);
    S.$totalForms = $(SEL.formsetTF(S.formPrefix));

    initHeaderAndClean();
    initSujuSearch();
    initSearchRowCalc();
    bindMoveDelete();
    bindHeaderRecalc();
    beforeSubmit();
    initSujuDefaultMonthRange();
    bindResetButtons();
    initDummyAppend();
    updateLastPlanPreview();
  });

  window.recalcTimesForAllRows = recalcTimesForAllRows;
  window.getHeaderStart = getHeaderStart;
  window.updateLastPlanPreview = updateLastPlanPreview;

})();
