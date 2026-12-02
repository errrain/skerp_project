/* purchase/templates/purchase/injection/receipts/list.html 에서 분리 */
(function(){
  // 전체 선택(비활성 제외)
  const all = document.getElementById('chk-all');
  const rows = document.querySelectorAll('.row-check');
  all && all.addEventListener('change', e => rows.forEach(c => c.checked = !c.disabled && e.target.checked));

  // 단건 입고 시 같은 행의 비고를 hidden으로 복사
  document.querySelectorAll('tr').forEach(tr => {
    const remark = tr.querySelector('input[name^="remark_"]');
    const form = tr.querySelector('form[action*="/receipts/"][method="post"]');
    if (remark && form) form.addEventListener('submit', () => {
      const shadow = form.querySelector('.remark-shadow'); if (shadow) shadow.value = remark.value;
    });
  });
})();
