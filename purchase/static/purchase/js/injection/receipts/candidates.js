/* purchase/templates/purchase/injection/receipts/candidates.html 에서 분리 */
(function(){
  var chkAll = document.getElementById('chk-all');
  if(chkAll){
    chkAll.addEventListener('change', function(){
      document.querySelectorAll('input[name="detail_ids"]:not(:disabled)')
        .forEach(function(el){ el.checked = chkAll.checked; });
    });
  }
})();
