/* production/templates/production/nfadd/nfadd_form.html 에서 분리 */
document.addEventListener('DOMContentLoaded', function () {
    const processSelect = document.querySelector('select[name="process"]');
    if (!processSelect) return;

    processSelect.addEventListener('change', function () {
        const value = this.value;
        const url = new URL(window.location.href);

        if (value) {
            url.searchParams.set('process', value);
        } else {
            url.searchParams.delete('process');
        }

        // 공정 변경 시 선택 공정 기준으로 라인 자동 생성 (chemadd와 동일 패턴)
        window.location.href = url.toString();
    });
});
