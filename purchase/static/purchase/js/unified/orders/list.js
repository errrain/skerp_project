/* purchase/templates/purchase/unified/orders/list.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
  // 같은 발주 LOT 병합/교차색은 static/js/erp.js 가 tbody[data-group-key] 를 보고 처리합니다.

  document.addEventListener('click', async (e)=>{
  const btn = e.target.closest('.btn-po-modal');
  if(!btn) return;
  const id = btn.dataset.orderId;
  try{
    const resp = await fetch(PAGE_CFG.uniOrderPrint.replace('0', id), {
      headers: {"X-Requested-With":"XMLHttpRequest"}
    });
    const html = await resp.text();
    document.getElementById('poPrintBody').innerHTML = html;
    const modal = new bootstrap.Modal(document.getElementById('poPrintModal'));
    modal.show();
  }catch(err){
    alert('발주서를 불러오지 못했습니다.');
  }
});

document.getElementById('btnPoPrint')?.addEventListener('click', ()=>{
  // 모달 안의 내용만 새 창으로 인쇄
  const body = document.getElementById('poPrintBody').innerHTML;
  const w = window.open('', 'po_print', 'width=900,height=1100');
  w.document.write('<html><head><title>발주서</title>');
  w.document.write('<meta charset="utf-8">');
  w.document.write('<style>@page{size:A4;margin:12mm} body{font-size:12px} table{width:100%;border-collapse:collapse} th,td{border:1px solid #000;padding:4px}</style>');
  w.document.write('</head><body>');
  w.document.write(body);
  w.document.write('</body></html>');
  w.document.close(); w.focus(); w.print();
});
