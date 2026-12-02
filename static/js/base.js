/* templates/base.html 에서 분리 */
    function toggleMenu(id) {
        // 모든 메뉴 닫기
        const allMenus = document.querySelectorAll('.menu-list');
        allMenus.forEach(menu => {
            if (menu.id !== id) {
                menu.classList.remove('show');
                localStorage.setItem(`menuState_${menu.id}`, 'closed');
            }
        });

        // 현재 클릭한 메뉴 토글
        const target = document.getElementById(id);
        const isOpen = target.classList.toggle('show');
        const state = isOpen ? 'open' : 'closed';
        localStorage.setItem(`menuState_${id}`, state);
    }

    function toggleSidebar() {
        const sidebar = document.getElementById('sidebar');
        sidebar.classList.toggle('collapsed');
    }

    // 페이지 로드시 저장된 상태 적용
    window.addEventListener('DOMContentLoaded', () => {
        const allMenus = document.querySelectorAll('.menu-list');
        allMenus.forEach(menu => {
            const state = localStorage.getItem(`menuState_${menu.id}`);
            if (state === 'open') {
                menu.classList.add('show');
            }
        });
    });
