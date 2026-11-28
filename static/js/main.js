// HPM Interactive Scripts - Premium Refinement

document.addEventListener('DOMContentLoaded', () => {
    initCommissionCalculator();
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

// Interactive Commission Calculator with Quick Presets & Savings Indicator
function initCommissionCalculator() {
    const range = document.getElementById('calc-range');
    const displayPrice = document.getElementById('calc-display-price');
    const displayTier = document.getElementById('calc-tier');
    const displayComm = document.getElementById('calc-commission');
    const displaySavings = document.getElementById('calc-savings');

    if (!range || !displayPrice || !displayTier || !displayComm) return;

    function formatINR(val) {
        return '₹ ' + Math.round(val).toLocaleString('en-IN');
    }

    function update() {
        const val = parseFloat(range.value);
        let tierText = "";
        let rate = 2.0;

        if (val >= 10000000) {
            rate = 1.0;
            tierText = "1% Per Side (₹1 Crore & Above)";
        } else {
            rate = 2.0;
            tierText = "2% Per Side (Below ₹1 Crore)";
        }

        const commAmount = (val * rate) / 100.0;
        const totalComm = commAmount * 2.0;

        // Display price in Indian Lakhs/Crores format
        let formattedPrice = "";
        if (val >= 10000000) {
            formattedPrice = `₹ ${(val / 10000000).toFixed(2)} Crores`;
        } else {
            formattedPrice = `₹ ${(val / 100000).toFixed(0)} Lakhs`;
        }

        displayPrice.textContent = `${formattedPrice} (${formatINR(val)})`;
        displayTier.textContent = tierText;
        displayComm.textContent = formatINR(commAmount);

        // Separate Buyer, Seller and Total Commission elements
        const displaySellerComm = document.getElementById('calc-seller-comm');
        const displayBuyerComm = document.getElementById('calc-buyer-comm');
        const displayTotalComm = document.getElementById('calc-total-comm');

        if (displaySellerComm) displaySellerComm.textContent = formatINR(commAmount);
        if (displayBuyerComm) displayBuyerComm.textContent = formatINR(commAmount);
        if (displayTotalComm) displayTotalComm.textContent = formatINR(totalComm);

        if (displaySavings) {
            displaySavings.parentElement.classList.add('hidden');
        }
                displaySavings.parentElement.classList.add('hidden');
            }
        }

        // Highlight preset buttons if matching
        document.querySelectorAll('.calc-preset-btn').forEach(btn => {
            const btnVal = parseFloat(btn.dataset.val);
            if (btnVal === val) {
                btn.classList.add('bg-brand-700', 'text-white', 'border-brand-700');
                btn.classList.remove('bg-slate-100', 'text-slate-700', 'border-slate-200');
            } else {
                btn.classList.remove('bg-brand-700', 'text-white', 'border-brand-700');
                btn.classList.add('bg-slate-100', 'text-slate-700', 'border-slate-200');
            }
        });
    }

    range.addEventListener('input', update);

    // Preset buttons support
    window.setCalcPreset = function(presetValue) {
        range.value = presetValue;
        update();
    };

    update();
}
