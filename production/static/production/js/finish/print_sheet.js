/* production/templates/production/finish/print_sheet.html 에서 분리 */
document.addEventListener("DOMContentLoaded", function () {
  const qrWrap = document.getElementById("qr-area");
  if (!qrWrap) return;

  const lot = qrWrap.dataset.lot || "";
  if (!lot) return;

  new QRCode(qrWrap, {
    text: lot,
    width: 90,
    height: 90,
    margin: 0
  });
});
