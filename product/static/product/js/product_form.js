/* product/templates/product/product_form.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
    let formIdx = PAGE_CFG.formsetTotalFormCount;

    function addSubForm() {
        const formset = document.getElementById("submaterial-formset");
        const template = document.getElementById("submaterial-form-template");
        const newForm = template.cloneNode(true);
        newForm.classList.remove("d-none");
        newForm.removeAttribute("id");

        newForm.querySelectorAll("input, select").forEach(el => {
            const name = el.getAttribute("name");
            if (name) {
                const newName = `productsubmaterial_set-${formIdx}-${name}`;
                el.setAttribute("name", newName);
                el.setAttribute("id", `id_${newName}`);
                if (el.tagName === "SELECT") el.selectedIndex = 0;
                if (el.type === "number") el.value = "";
                if (el.type === "checkbox") el.checked = false;
            }
        });

        document.getElementById("id_productsubmaterial_set-TOTAL_FORMS").value = ++formIdx;
        formset.appendChild(newForm);
    }

    function removeSubForm(btn) {
        const row = btn.closest(".submaterial-form");
        const del = row.querySelector("input[type='checkbox']");
        if (del) {
            del.checked = true;
            row.style.display = 'none';
        } else {
            row.remove();
            formIdx--;
            document.getElementById("id_productsubmaterial_set-TOTAL_FORMS").value = formIdx;
        }
    }
