// HPM Interactive Scripts

document.addEventListener('DOMContentLoaded', () => {
    initCommissionCalculator();
});

// Interactive Commission Calculator (Slide 14)
function initCommissionCalculator() {
    const range = document.getElementById('calc-range');
    const displayPrice = document.getElementById('calc-display-price');
    const displayTier = document.getElementById('calc-tier');
    const displayComm = document.getElementById('calc-commission');

    if (!range || !displayPrice || !displayTier || !displayComm) return;

    function update() {
        const val = parseFloat(range.value);
        let tierText = "";
        let rate = 2.0;

        if (val >= 10000000) {
            rate = 1.0;
            tierText = "1% (₹1 Crore and Above)";
        } else {
            rate = 2.0;
            tierText = "2% (Below ₹1 Crore)";
        }

        const commAmount = (val * rate) / 100.0;

        // Display price in Indian formatting
        let formattedPrice = "";
        if (val >= 10000000) {
            formattedPrice = `₹ ${(val / 10000000).toFixed(2)} Crores`;
        } else {
            formattedPrice = `₹ ${(val / 100000).toFixed(0)} Lakhs`;
        }

        displayPrice.textContent = `${formattedPrice} (₹ ${val.toLocaleString('en-IN')})`;
        displayTier.textContent = tierText;
        displayComm.textContent = `₹ ${commAmount.toLocaleString('en-IN')}`;
    }

    range.addEventListener('input', update);
    update();
}
