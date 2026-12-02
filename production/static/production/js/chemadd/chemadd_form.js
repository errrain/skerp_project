/* production/templates/production/chemadd/chemadd_form.html 에서 분리 */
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

        // 공정 변경 시, 선택된 공정 기준으로 라인 자동 생성
        window.location.href = url.toString();
    });
});

    function applyRowspan(selector) {
        const cells = document.querySelectorAll(selector);
        let prevText = null;
        let prevCell = null;
        let spanCount = 1;

        cells.forEach(cell => {
            const text = cell.textContent.trim();

            if (text && text === prevText) {
                spanCount += 1;
                prevCell.rowSpan = spanCount;
                cell.style.display = 'none';
            } else {
                prevText = text;
                prevCell = cell;
                spanCount = 1;
            }
        });
    }

    applyRowspan('td.td-chemical');
    // applyRowspan('td.td-equipment');
