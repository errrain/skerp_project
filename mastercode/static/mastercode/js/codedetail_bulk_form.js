/* mastercode/templates/mastercode/codedetail_bulk_form.html 에서 분리 */
document.addEventListener("DOMContentLoaded", function () {
    const addRowBtn = document.getElementById("add-row");
    const formsetTable = document.getElementById("formset-table").getElementsByTagName("tbody")[0];
    const totalForms = document.getElementById("id_form-TOTAL_FORMS");

    addRowBtn.addEventListener("click", function () {
        const currentCount = parseInt(totalForms.value);
        const lastRow = formsetTable.querySelector(".form-row:last-child");
        const newRow = lastRow.cloneNode(true);

        // 모든 input/select 초기화 및 name 변경
        newRow.querySelectorAll("input, select").forEach(function (input) {
            const name = input.name.replace(/-\d+-/, `-${currentCount}-`);
            const id = input.id.replace(/-\d+-/, `-${currentCount}-`);
            input.name = name;
            input.id = id;

            if (input.type === "checkbox") {
                input.checked = false;
            } else {
                input.value = "";
            }
        });

        totalForms.value = currentCount + 1;
        formsetTable.appendChild(newRow);
    });
});
