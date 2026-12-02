/* process/templates/process/process_form.html 에서 분리. 템플릿 값은 PAGE_CFG 로 전달 */
document.addEventListener('DOMContentLoaded', function () {
    const processId = PAGE_CFG.processId;

    // ===================== 공통: CSRF =====================
    function getCookie(name) {
        let cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }
    const csrftoken = getCookie('csrftoken');

    // ===================== URL 상수 =====================
    const chemicalSearchUrl = PAGE_CFG.processChemicalSearch;
    const chemicalAddUrl = PAGE_CFG.processChemicalAdd;
    const chemicalDeleteUrlBase = PAGE_CFG.processChemicalDelete;

    function getChemicalDeleteUrl(mappingId) {
        return chemicalDeleteUrlBase.replace('999999', mappingId);
    }

    const equipmentSearchUrl = PAGE_CFG.processEquipmentSearch;
    const equipmentAddUrl = PAGE_CFG.processEquipmentAdd;
    const equipmentDeleteUrlBase = PAGE_CFG.processEquipmentDelete;

    function getEquipmentDeleteUrl(mappingId) {
        return equipmentDeleteUrlBase.replace('999999', mappingId);
    }

    const nonferrousSearchUrl = PAGE_CFG.processNonferrousSearch;
    const nonferrousAddUrl = PAGE_CFG.processNonferrousAdd;
    const nonferrousDeleteUrlBase = PAGE_CFG.processNonferrousDelete;

    function getNonferrousDeleteUrl(mappingId) {
        return nonferrousDeleteUrlBase.replace('999999', mappingId);
    }

    // =================================================================
    // 공정별 약품 - 검색 & 추가 & 삭제
    // =================================================================

    const chemSearchInput = document.getElementById('chemical-search-input');
    const chemSearchButton = document.getElementById('chemical-search-button');
    const chemSearchResultsBody = document.getElementById('chemical-search-results');
    const processChemicalsTableBody = document.querySelector('#process-chemicals-table tbody');

    function renderChemicalSearchResults(items) {
        chemSearchResultsBody.innerHTML = '';

        if (!items || items.length === 0) {
            const tr = document.createElement('tr');
            tr.classList.add('text-center', 'text-muted');
            tr.innerHTML = '<td colspan="4">검색 결과가 없습니다.</td>';
            chemSearchResultsBody.appendChild(tr);
            return;
        }

        items.forEach(function (item) {
            const tr = document.createElement('tr');
            tr.dataset.id = item.id;

            let actionHtml = '';
            if (item.mapped) {
                actionHtml = '<span class="badge bg-secondary">등록됨</span>';
            } else {
                actionHtml = '<button type="button" class="btn btn-sm btn-outline-primary btn-chemical-select">선택</button>';
            }

            tr.innerHTML = `
                <td class="text-center">${actionHtml}</td>
                <td>${item.name}</td>
                <td>${item.spec || ''}</td>
                <td class="text-center">
                    ${item.mapped ? '매핑됨' : '<span class="text-muted small">미매핑</span>'}
                </td>
            `;
            chemSearchResultsBody.appendChild(tr);
        });
    }

    function searchChemicals() {
        const q = chemSearchInput.value.trim();
        const url = chemicalSearchUrl + '?q=' + encodeURIComponent(q);

        fetch(url)
            .then(response => response.json())
            .then(data => {
                renderChemicalSearchResults(data.results || []);
            })
            .catch(err => {
                console.error('chemical search error', err);
            });
    }

    if (chemSearchButton) {
        chemSearchButton.addEventListener('click', function () {
            searchChemicals();
        });
    }

    if (chemSearchInput) {
        chemSearchInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                searchChemicals();
            }
        });
    }

    function appendChemicalRow(mapping) {
        const emptyRow = processChemicalsTableBody.querySelector('tr.text-muted');
        if (emptyRow) {
            emptyRow.remove();
        }

        const tr = document.createElement('tr');
        tr.dataset.id = mapping.id;
        tr.innerHTML = `
            <td class="text-center">${mapping.order}</td>
            <td>${mapping.name}</td>
            <td>${mapping.spec || ''}</td>
            <td class="text-center">
                <button type="button"
                        class="btn btn-outline-danger btn-sm btn-chemical-delete"
                        data-id="${mapping.id}">
                    삭제
                </button>
            </td>
        `;
        processChemicalsTableBody.appendChild(tr);
    }

    function addChemical(chemicalId, sourceRow) {
        fetch(chemicalAddUrl, {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrftoken,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: new URLSearchParams({
                'chemical_id': chemicalId
            })
        })
            .then(response => response.json())
            .then(data => {
                if (data.result === 'ok') {
                    appendChemicalRow(data);

                    if (sourceRow) {
                        const btn = sourceRow.querySelector('.btn-chemical-select');
                        if (btn) {
                            btn.outerHTML = '<span class="badge bg-secondary">등록됨</span>';
                        }
                        const statusTd = sourceRow.querySelector('td:last-child');
                        if (statusTd) {
                            statusTd.innerHTML = '매핑됨';
                        }
                    }
                } else {
                    alert(data.message || '등록 중 오류가 발생했습니다.');
                }
            })
            .catch(err => {
                console.error('chemical add error', err);
            });
    }

    if (chemSearchResultsBody) {
        chemSearchResultsBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-chemical-select')) {
                const row = target.closest('tr');
                const chemicalId = row.dataset.id;
                if (chemicalId) {
                    addChemical(chemicalId, row);
                }
            }
        });
    }

    if (processChemicalsTableBody) {
        processChemicalsTableBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-chemical-delete')) {
                const mappingId = target.dataset.id;
                if (!mappingId) return;

                if (!confirm('해당 약품 매핑을 삭제하시겠습니까?')) {
                    return;
                }

                fetch(getChemicalDeleteUrl(mappingId), {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': csrftoken,
                    },
                })
                    .then(response => response.json())
                    .then(data => {
                        if (data.result === 'ok') {
                            const row = target.closest('tr');
                            if (row) row.remove();

                            if (!processChemicalsTableBody.querySelector('tr')) {
                                const tr = document.createElement('tr');
                                tr.classList.add('text-center', 'text-muted');
                                tr.innerHTML = '<td colspan="4">매핑된 약품이 없습니다.</td>';
                                processChemicalsTableBody.appendChild(tr);
                            }
                        } else {
                            alert('삭제 중 오류가 발생했습니다.');
                        }
                    })
                    .catch(err => {
                        console.error('chemical delete error', err);
                    });
            }
        });
    }

    // =================================================================
    // 공정별 설비 - 검색 & 추가 & 삭제
    // =================================================================

    const eqSearchInput = document.getElementById('equipment-search-input');
    const eqSearchButton = document.getElementById('equipment-search-button');
    const eqSearchResultsBody = document.getElementById('equipment-search-results');
    const processEquipmentsTableBody = document.querySelector('#process-equipments-table tbody');

    function renderEquipmentSearchResults(items) {
        eqSearchResultsBody.innerHTML = '';

        if (!items || items.length === 0) {
            const tr = document.createElement('tr');
            tr.classList.add('text-center', 'text-muted');
            tr.innerHTML = '<td colspan="5">검색 결과가 없습니다.</td>';
            eqSearchResultsBody.appendChild(tr);
            return;
        }

        items.forEach(function (item) {
            const tr = document.createElement('tr');
            tr.dataset.id = item.id;

            let actionHtml = '';
            if (item.mapped) {
                actionHtml = '<span class="badge bg-secondary">등록됨</span>';
            } else {
                actionHtml = '<button type="button" class="btn btn-sm btn-outline-primary btn-equipment-select">선택</button>';
            }

            tr.innerHTML = `
                <td class="text-center">${actionHtml}</td>
                <td>${item.name}</td>
                <td>${item.spec || ''}</td>
                <td class="text-center">${item.equipment_code || ''}</td>
                <td class="text-center">
                    ${item.mapped ? '매핑됨' : '<span class="text-muted small">미매핑</span>'}
                </td>
            `;
            eqSearchResultsBody.appendChild(tr);
        });
    }

    function searchEquipments() {
        const q = eqSearchInput.value.trim();
        const url = equipmentSearchUrl + '?q=' + encodeURIComponent(q);

        fetch(url)
            .then(response => response.json())
            .then(data => {
                renderEquipmentSearchResults(data.results || []);
            })
            .catch(err => {
                console.error('equipment search error', err);
            });
    }

    if (eqSearchButton) {
        eqSearchButton.addEventListener('click', function () {
            searchEquipments();
        });
    }

    if (eqSearchInput) {
        eqSearchInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                searchEquipments();
            }
        });
    }

    function appendEquipmentRow(mapping) {
        const emptyRow = processEquipmentsTableBody.querySelector('tr.text-muted');
        if (emptyRow) {
            emptyRow.remove();
        }

        const tr = document.createElement('tr');
        tr.dataset.id = mapping.id;
        tr.innerHTML = `
            <td class="text-center">${mapping.order}</td>
            <td>${mapping.name}</td>
            <td>${mapping.spec || ''}</td>
            <td class="text-center">${mapping.equipment_code || ''}</td>
            <td class="text-center">
                <button type="button"
                        class="btn btn-outline-danger btn-sm btn-equipment-delete"
                        data-id="${mapping.id}">
                    삭제
                </button>
            </td>
        `;
        processEquipmentsTableBody.appendChild(tr);
    }

    function addEquipment(equipmentId, sourceRow) {
        fetch(equipmentAddUrl, {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrftoken,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: new URLSearchParams({
                'equipment_id': equipmentId
            })
        })
            .then(response => response.json())
            .then(data => {
                if (data.result === 'ok') {
                    appendEquipmentRow(data);

                    if (sourceRow) {
                        const btn = sourceRow.querySelector('.btn-equipment-select');
                        if (btn) {
                            btn.outerHTML = '<span class="badge bg-secondary">등록됨</span>';
                        }
                        const statusTd = sourceRow.querySelector('td:last-child');
                        if (statusTd) {
                            statusTd.innerHTML = '매핑됨';
                        }
                    }
                } else {
                    alert(data.message || '등록 중 오류가 발생했습니다.');
                }
            })
            .catch(err => {
                console.error('equipment add error', err);
            });
    }

    if (eqSearchResultsBody) {
        eqSearchResultsBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-equipment-select')) {
                const row = target.closest('tr');
                const equipmentId = row.dataset.id;
                if (equipmentId) {
                    addEquipment(equipmentId, row);
                }
            }
        });
    }

    if (processEquipmentsTableBody) {
        processEquipmentsTableBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-equipment-delete')) {
                const mappingId = target.dataset.id;
                if (!mappingId) return;

                if (!confirm('해당 설비 매핑을 삭제하시겠습니까?')) {
                    return;
                }

                fetch(getEquipmentDeleteUrl(mappingId), {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': csrftoken,
                    },
                })
                    .then(response => response.json())
                    .then(data => {
                        if (data.result === 'ok') {
                            const row = target.closest('tr');
                            if (row) row.remove();

                            if (!processEquipmentsTableBody.querySelector('tr')) {
                                const tr = document.createElement('tr');
                                tr.classList.add('text-center', 'text-muted');
                                tr.innerHTML = '<td colspan="5">매핑된 설비가 없습니다.</td>';
                                processEquipmentsTableBody.appendChild(tr);
                            }
                        } else {
                            alert('삭제 중 오류가 발생했습니다.');
                        }
                    })
                    .catch(err => {
                        console.error('equipment delete error', err);
                    });
            }
        });
    }

    // =================================================================
    // 공정별 비철 - 검색 & 추가 & 삭제
    // =================================================================

    const nfSearchInput = document.getElementById('nonferrous-search-input');
    const nfSearchButton = document.getElementById('nonferrous-search-button');
    const nfSearchResultsBody = document.getElementById('nonferrous-search-results');
    const processNonferrousTableBody = document.querySelector('#process-nonferrous-table tbody');

    function renderNonferrousSearchResults(items) {
        nfSearchResultsBody.innerHTML = '';

        if (!items || items.length === 0) {
            const tr = document.createElement('tr');
            tr.classList.add('text-center', 'text-muted');
            tr.innerHTML = '<td colspan="4">검색 결과가 없습니다.</td>';
            nfSearchResultsBody.appendChild(tr);
            return;
        }

        items.forEach(function (item) {
            const tr = document.createElement('tr');
            tr.dataset.id = item.id;

            let actionHtml = '';
            if (item.mapped) {
                actionHtml = '<span class="badge bg-secondary">등록됨</span>';
            } else {
                actionHtml = '<button type="button" class="btn btn-sm btn-outline-primary btn-nonferrous-select">선택</button>';
            }

            tr.innerHTML = `
                <td class="text-center">${actionHtml}</td>
                <td>${item.name}</td>
                <td>${item.spec || ''}</td>
                <td class="text-center">
                    ${item.mapped ? '매핑됨' : '<span class="text-muted small">미매핑</span>'}
                </td>
            `;
            nfSearchResultsBody.appendChild(tr);
        });
    }

    function searchNonferrous() {
        const q = nfSearchInput.value.trim();
        const url = nonferrousSearchUrl + '?q=' + encodeURIComponent(q);

        fetch(url)
            .then(response => response.json())
            .then(data => {
                renderNonferrousSearchResults(data.results || []);
            })
            .catch(err => {
                console.error('nonferrous search error', err);
            });
    }

    if (nfSearchButton) {
        nfSearchButton.addEventListener('click', function () {
            searchNonferrous();
        });
    }

    if (nfSearchInput) {
        nfSearchInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                searchNonferrous();
            }
        });
    }

    function appendNonferrousRow(mapping) {
        const emptyRow = processNonferrousTableBody.querySelector('tr.text-muted');
        if (emptyRow) {
            emptyRow.remove();
        }

        const tr = document.createElement('tr');
        tr.dataset.id = mapping.id;
        tr.innerHTML = `
            <td class="text-center">${mapping.order}</td>
            <td>${mapping.name}</td>
            <td>${mapping.spec || ''}</td>
            <td class="text-center">
                <button type="button"
                        class="btn btn-outline-danger btn-sm btn-nonferrous-delete"
                        data-id="${mapping.id}">
                    삭제
                </button>
            </td>
        `;
        processNonferrousTableBody.appendChild(tr);
    }

    function addNonferrous(nonferrousId, sourceRow) {
        fetch(nonferrousAddUrl, {
            method: 'POST',
            headers: {
                'X-CSRFToken': csrftoken,
                'Content-Type': 'application/x-www-form-urlencoded',
            },
            body: new URLSearchParams({
                'nonferrous_id': nonferrousId
            })
        })
            .then(response => response.json())
            .then(data => {
                if (data.result === 'ok') {
                    appendNonferrousRow(data);

                    if (sourceRow) {
                        const btn = sourceRow.querySelector('.btn-nonferrous-select');
                        if (btn) {
                            btn.outerHTML = '<span class="badge bg-secondary">등록됨</span>';
                        }
                        const statusTd = sourceRow.querySelector('td:last-child');
                        if (statusTd) {
                            statusTd.innerHTML = '매핑됨';
                        }
                    }
                } else {
                    alert(data.message || '등록 중 오류가 발생했습니다.');
                }
            })
            .catch(err => {
                console.error('nonferrous add error', err);
            });
    }

    if (nfSearchResultsBody) {
        nfSearchResultsBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-nonferrous-select')) {
                const row = target.closest('tr');
                const nonferrousId = row.dataset.id;
                if (nonferrousId) {
                    addNonferrous(nonferrousId, row);
                }
            }
        });
    }

    if (processNonferrousTableBody) {
        processNonferrousTableBody.addEventListener('click', function (e) {
            const target = e.target;
            if (target.classList.contains('btn-nonferrous-delete')) {
                const mappingId = target.dataset.id;
                if (!mappingId) return;

                if (!confirm('해당 비철 매핑을 삭제하시겠습니까?')) {
                    return;
                }

                fetch(getNonferrousDeleteUrl(mappingId), {
                    method: 'POST',
                    headers: {
                        'X-CSRFToken': csrftoken,
                    },
                })
                    .then(response => response.json())
                    .then(data => {
                        if (data.result === 'ok') {
                            const row = target.closest('tr');
                            if (row) row.remove();

                            if (!processNonferrousTableBody.querySelector('tr')) {
                                const tr = document.createElement('tr');
                                tr.classList.add('text-center', 'text-muted');
                                tr.innerHTML = '<td colspan="4">매핑된 비철이 없습니다.</td>';
                                processNonferrousTableBody.appendChild(tr);
                            }
                        } else {
                            alert('삭제 중 오류가 발생했습니다.');
                        }
                    })
                    .catch(err => {
                        console.error('nonferrous delete error', err);
                    });
            }
        });
    }
});
