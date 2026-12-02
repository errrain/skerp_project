/* partnerorder/templates/partnerorder/order_detail.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
(function(){
  const boxes = document.querySelector('#boxes');
  const total = document.querySelector('#total');
  const pkg = document.querySelector('#pkg');
  const btnBuild = document.querySelector('#btn-build');

  function recalc(){
    let sum = 0;
    boxes.querySelectorAll('input[type=number]').forEach(i=>{
      const v = parseInt(i.value||'0',10);
      if(!isNaN(v)) sum += v;
    });
    total.value = sum.toLocaleString();
  }

  function build(){
    const n = Math.max(1, parseInt(pkg.value||'1',10));
    boxes.innerHTML = '';
    const baseNo = PAGE_CFG.groups;
    for(let i=1;i<=n;i++){
      const wrap = document.createElement('div');
      wrap.className = 'box-item';
      wrap.innerHTML = `
        <span>${baseNo}-${i}</span>
        <input type="number" min="1" name="box_qty_${i}" class="form-control form-control-sm" placeholder="수량 입력" oninput="this.value = this.value.replace(/[^0-9]/g,'');">
      `;
      boxes.appendChild(wrap);
    }
    boxes.querySelectorAll('input').forEach(i=> i.addEventListener('input', recalc));
    recalc();
  }

  btnBuild.addEventListener('click', build);
  build(); // 초기 1칸
})();

  function openQrPopup(url) {
    // 팝업 크기/위치
    const w = 980, h = 720;
    const y = (window.top.outerHeight / 2) + window.top.screenY - (h / 2);
    const x = (window.top.outerWidth  / 2) + window.top.screenX - (w / 2);
    // 브라우저 UI 최소화
    const feats = [
      'popup=yes',
      'toolbar=no',
      'location=no',
      'directories=no',
      'status=no',
      'menubar=no',
      'scrollbars=yes',
      'resizable=yes',
      `width=${w}`,
      `height=${h}`,
      `top=${Math.max(0, Math.floor(y))}`,
      `left=${Math.max(0, Math.floor(x))}`
    ].join(',');
    const win = window.open(url, 'qr_print_popup', feats);
    if (win) {
      win.focus();
    } else {
      alert('팝업이 차단되었습니다. 브라우저의 팝업 허용을 확인해주세요.');
    }
  }
