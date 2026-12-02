/* userinfo/templates/userinfo/user_form.html 에서 분리 */
document.addEventListener("DOMContentLoaded", function() {
    function toggleVendor() {
        var isInternal = document.getElementById('id_is_internal');
        var vendorSelect = document.getElementById('id_vendor');
        if (isInternal && vendorSelect) {
            if (isInternal.checked) {
                vendorSelect.disabled = true;
                vendorSelect.value = ""; // 옵션: 자동 선택 해제
            } else {
                vendorSelect.disabled = false;
            }
        }
    }
    var isInternal = document.getElementById('id_is_internal');
    if (isInternal) {
        isInternal.addEventListener('change', toggleVendor);
        toggleVendor(); // 폼 로드시 1회 반영
    }
});
