// HPM Interactive Scripts - Premium Refinement

document.addEventListener('DOMContentLoaded', () => {
    initMobileMenu();
});

// Mobile Navigation Toggle
function initMobileMenu() {
    const btn = document.getElementById('mobile-menu-btn');
    const menu = document.getElementById('mobile-menu');
    const icon = document.getElementById('mobile-menu-icon');
    if (!btn || !menu) return;

    btn.addEventListener('click', () => {
        const isExpanded = !menu.classList.contains('hidden');
        if (isExpanded) {
            menu.classList.add('hidden');
            if (icon) {
                icon.classList.remove('fa-xmark');
                icon.classList.add('fa-bars');
            }
        } else {
            menu.classList.remove('hidden');
            if (icon) {
                icon.classList.remove('fa-bars');
                icon.classList.add('fa-xmark');
            }
        }
    });
}
