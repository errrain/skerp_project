/* purchase/templates/purchase/unified/receipts/list.html 에서 분리 */
  // LOT 병합/교차색은 static/js/erp.js 가 tbody[data-group-key] 를 보고 처리합니다.
  document.addEventListener('DOMContentLoaded', function(){
    // 전체선택
    const all = document.getElementById('chk-all');
    if(all){
      all.addEventListener('change', function(e){
        document.querySelectorAll('.row-check').forEach(cb=> cb.checked = e.target.checked);
      });
    }
  });
