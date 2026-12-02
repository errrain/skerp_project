/* chemical/templates/chemical/chemical_form.html 에서 분리 */
document.addEventListener('DOMContentLoaded', function () {
  const sectionIds = ['std-section', 'range-section'];

  sectionIds.forEach(function (id) {
    const container = document.getElementById(id);
    if (!container) return;

    const url = container.dataset.url;
    if (!url) return;

    function bindForm() {
      const form = container.querySelector('form');
      if (!form) return;

      form.addEventListener('submit', function (e) {
        e.preventDefault();
        const formData = new FormData(form);

        fetch(url, {
          method: 'POST',
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
          body: formData
        })
        .then(resp => resp.text())
        .then(html => {
          container.innerHTML = html;
          bindForm();
        });
      });
    }

    function loadBlock() {
      fetch(url, {
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      })
      .then(resp => resp.text())
      .then(html => {
        container.innerHTML = html;
        bindForm();
      });
    }

    loadBlock();
  });
});
