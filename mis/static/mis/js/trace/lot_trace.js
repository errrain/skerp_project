/* mis/templates/mis/trace/lot_trace.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
(function () {
  const form = document.getElementById('lot-trace-form');
  const lotInput = document.getElementById('lot-input');
  const msgBox = document.getElementById('trace-message');
  const box = document.getElementById('diagram-container');
  const traceUrl = PAGE_CFG.lotTraceApi;
  let seq = 0;

  if (window.mermaid) {
    mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', flowchart: { htmlLabels: true } });
  }

  function showMessage(text, isError) {
    msgBox.textContent = text || '';
    msgBox.className = 'mb-2 small ' + (isError ? 'text-danger' : 'text-muted');
  }

  function showEmpty(text) {
    box.innerHTML = '';
    const d = document.createElement('div');
    d.className = 'trace-empty';
    d.textContent = text;
    box.appendChild(d);
  }

  async function trace(lotNo) {
    showMessage('조회 중입니다...');
    try {
      const res = await fetch(traceUrl + '?lot_no=' + encodeURIComponent(lotNo));
      const data = await res.json();
      if (!data.success) {
        showMessage(data.message || '조회 중 오류가 발생했습니다.', true);
        showEmpty('표시할 LOT 흐름이 없습니다.');
        return;
      }
      showMessage(data.summary);
      if (!window.mermaid) {
        showEmpty('다이어그램 라이브러리(Mermaid)를 불러오지 못했습니다. 인터넷 연결을 확인해 주세요.');
        return;
      }
      // 매번 새 ID 로 렌더링 → 두 번째 조회부터 안 그려지던 문제 해결
      const { svg } = await mermaid.render('lot-trace-svg-' + (++seq), data.mermaid);
      box.innerHTML = svg;
      // 주소창에 현재 LOT 를 남겨 새로고침/공유 가능하게
      history.replaceState(null, '', '?lot_no=' + encodeURIComponent(data.root || lotNo));
    } catch (err) {
      console.error(err);
      showMessage('조회 중 알 수 없는 오류가 발생했습니다.', true);
    }
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    const lotNo = (lotInput.value || '').trim();
    if (!lotNo) { showMessage('LOT 번호를 입력해 주세요.', true); lotInput.focus(); return; }
    trace(lotNo);
  });

  // ?lot_no= 로 들어오면 바로 조회
  if (lotInput.value.trim()) trace(lotInput.value.trim());
})();
