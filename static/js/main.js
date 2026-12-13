// HPM Interactive Scripts - Premium Refinement

document.addEventListener('DOMContentLoaded', () => {
    initMobileMenu();
    initTermsModal();
});

// Terms & Conditions Corner Modal
function openHpmTermsModal(event) {
    if (event) event.preventDefault();
    const modal = document.getElementById('hpm-terms-modal');
    if (!modal) return;
    modal.classList.remove('hidden');
    document.body.classList.add('overflow-hidden');
}

function closeHpmTermsModal() {
    const modal = document.getElementById('hpm-terms-modal');
    if (!modal) return;
    modal.classList.add('hidden');
    document.body.classList.remove('overflow-hidden');
}

function initTermsModal() {
    const modal = document.getElementById('hpm-terms-modal');
    if (!modal) return;

    modal.addEventListener('click', (e) => {
        if (e.target === modal) {
            closeHpmTermsModal();
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !modal.classList.contains('hidden')) {
            closeHpmTermsModal();
        }
    });
}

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
