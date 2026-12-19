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

    function setMenuOpen(open) {
        if (open) {
            menu.classList.remove('hidden');
            btn.setAttribute('aria-expanded', 'true');
            if (icon) {
                icon.classList.remove('fa-bars');
                icon.classList.add('fa-xmark');
            }
        } else {
            menu.classList.add('hidden');
            btn.setAttribute('aria-expanded', 'false');
            if (icon) {
                icon.classList.remove('fa-xmark');
                icon.classList.add('fa-bars');
            }
        }
    }

    btn.addEventListener('click', (e) => {
        e.stopPropagation();
        setMenuOpen(menu.classList.contains('hidden'));
    });

    menu.querySelectorAll('a').forEach((link) => {
        link.addEventListener('click', () => setMenuOpen(false));
    });

    document.addEventListener('click', (e) => {
        if (!menu.classList.contains('hidden') && !menu.contains(e.target) && !btn.contains(e.target)) {
            setMenuOpen(false);
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && !menu.classList.contains('hidden')) {
            setMenuOpen(false);
        }
    });
}
