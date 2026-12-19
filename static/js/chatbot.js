/**
 * HPM Floating AI & Guided Real Estate Assistant
 * - Persists conversation across page loads via Flask session (/api/chatbot/history) & sessionStorage
 * - Prevents XSS by constructing DOM nodes with textContent (no raw HTML injection)
 * - Supports rich property cards, quick-action chips, multi-turn workflows, and admin commands
 */
(function () {
    const STORAGE_OPEN_KEY = 'hpm_chatbot_open';
    const STORAGE_HISTORY_KEY = 'hpm_chatbot_history_cache';

    let launcherBtn, drawerEl, closeBtn, resetBtn, messagesEl, formEl, inputEl, statusBadgeEl;
    let isSending = false;

    document.addEventListener('DOMContentLoaded', () => {
        launcherBtn = document.getElementById('hpm-chat-launcher');
        drawerEl = document.getElementById('hpm-chat-drawer');
        closeBtn = document.getElementById('hpm-chat-close');
        resetBtn = document.getElementById('hpm-chat-reset');
        messagesEl = document.getElementById('hpm-chat-messages');
        formEl = document.getElementById('hpm-chat-form');
        inputEl = document.getElementById('hpm-chat-input');
        statusBadgeEl = document.getElementById('hpm-chat-admin-badge');

        if (!launcherBtn || !drawerEl || !messagesEl || !formEl || !inputEl) return;

        launcherBtn.addEventListener('click', () => toggleDrawer(drawerEl.classList.contains('hidden')));
        if (closeBtn) closeBtn.addEventListener('click', () => toggleDrawer(false));
        if (resetBtn) resetBtn.addEventListener('click', resetConversation);

        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && drawerEl && !drawerEl.classList.contains('hidden')) {
                toggleDrawer(false);
            }
        });

        formEl.addEventListener('submit', (e) => {
            e.preventDefault();
            const msg = inputEl.value.trim();
            if (!msg || isSending) return;
            inputEl.value = '';
            sendMessage(msg);
        });

        // Restore drawer open/closed state and conversation history
        try {
            if (sessionStorage.getItem(STORAGE_OPEN_KEY) === '1') {
                toggleDrawer(true, true);
            }
        } catch (_) {}
        loadHistory();
    });

    function toggleDrawer(open, skipFocus) {
        if (!drawerEl || !launcherBtn) return;
        if (open) {
            drawerEl.classList.remove('hidden');
            drawerEl.classList.add('flex');
            launcherBtn.setAttribute('aria-expanded', 'true');
            try { sessionStorage.setItem(STORAGE_OPEN_KEY, '1'); } catch (_) {}
            scrollToBottom();
            if (!skipFocus && inputEl && window.innerWidth >= 640) {
                setTimeout(() => inputEl.focus(), 120);
            }
        } else {
            drawerEl.classList.add('hidden');
            drawerEl.classList.remove('flex');
            launcherBtn.setAttribute('aria-expanded', 'false');
            try { sessionStorage.setItem(STORAGE_OPEN_KEY, '0'); } catch (_) {}
        }
    }

    function detectPageContext() {
        const match = window.location.pathname.match(/^\/property\/(\d+)/);
        return match ? { property_id: parseInt(match[1], 10) } : null;
    }

    async function loadHistory() {
        try {
            const res = await fetch('/api/chatbot/history', { credentials: 'same-origin' });
            if (!res.ok) throw new Error('History fetch failed');
            const data = await res.json();
            updateAdminBadge(Boolean(data.is_admin));

            const history = Array.isArray(data.history) ? data.history : [];
            messagesEl.textContent = '';

            if (history.length > 0) {
                history.forEach((item) => {
                    appendMessage({
                        sender: item.sender,
                        text: item.text,
                        properties: item.properties || [],
                        quick_replies: item.quick_replies || [],
                        links: item.links || [],
                        time: item.time || ''
                    });
                });
                cacheHistory(history);
            } else if (data.welcome) {
                appendMessage({
                    sender: 'bot',
                    text: data.welcome.reply,
                    properties: data.welcome.properties || [],
                    quick_replies: data.welcome.quick_replies || [],
                    links: data.welcome.links || [],
                    time: currentTimeStr()
                });
            }
            scrollToBottom();
        } catch (err) {
            // Fallback to cached history if offline/error
            const cached = sessionStorage.getItem(STORAGE_HISTORY_KEY);
            if (cached) {
                try {
                    const items = JSON.parse(cached);
                    messagesEl.textContent = '';
                    items.forEach((item) => appendMessage(item));
                    scrollToBottom();
                } catch (_) {}
            }
        }
    }

    async function resetConversation() {
        if (isSending) return;
        isSending = true;
        try {
            const res = await fetch('/api/chatbot/reset', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'same-origin'
            });
            const data = await res.json();
            sessionStorage.removeItem(STORAGE_HISTORY_KEY);
            messagesEl.textContent = '';
            appendMessage({
                sender: 'bot',
                text: data.reply,
                properties: data.properties || [],
                quick_replies: data.quick_replies || [],
                links: data.links || [],
                time: currentTimeStr()
            });
            scrollToBottom();
        } catch (_) {
        } finally {
            isSending = false;
        }
    }

    async function sendMessage(text, actionOverride) {
        if (isSending) return;
        isSending = true;

        appendMessage({
            sender: 'user',
            text: text,
            time: currentTimeStr()
        });
        const typingNode = appendTypingIndicator();
        scrollToBottom();

        try {
            const res = await fetch('/api/chatbot', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'same-origin',
                body: JSON.stringify({
                    message: text,
                    action: actionOverride || null,
                    page_context: detectPageContext()
                })
            });

            if (typingNode && typingNode.parentNode) {
                typingNode.parentNode.removeChild(typingNode);
            }

            if (!res.ok) {
                appendMessage({
                    sender: 'bot',
                    text: 'Sorry, something went wrong. Please try again or call 9849992427.',
                    time: currentTimeStr()
                });
            } else {
                const data = await res.json();
                updateAdminBadge(Boolean(data.is_admin));
                appendMessage({
                    sender: 'bot',
                    text: data.reply || '',
                    properties: data.properties || [],
                    quick_replies: data.quick_replies || [],
                    links: data.links || [],
                    time: currentTimeStr()
                });
            }
        } catch (err) {
            if (typingNode && typingNode.parentNode) {
                typingNode.parentNode.removeChild(typingNode);
            }
            appendMessage({
                sender: 'bot',
                text: 'Unable to reach HPM Assistant right now. Please check your connection or call 9849992427.',
                time: currentTimeStr()
            });
        } finally {
            isSending = false;
            scrollToBottom();
            if (inputEl) inputEl.focus();
        }
    }

    function updateAdminBadge(isAdmin) {
        if (!statusBadgeEl) return;
        if (isAdmin) {
            statusBadgeEl.classList.remove('hidden');
        } else {
            statusBadgeEl.classList.add('hidden');
        }
    }

    function cacheHistory(items) {
        try {
            sessionStorage.setItem(STORAGE_HISTORY_KEY, JSON.stringify(items.slice(-25)));
        } catch (_) {}
    }

    function currentTimeStr() {
        return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }

    function scrollToBottom() {
        if (!messagesEl) return;
        requestAnimationFrame(() => {
            messagesEl.scrollTop = messagesEl.scrollHeight;
        });
    }

    /**
     * Safely format lightweight **bold** and *italic* markdown into DOM nodes without innerHTML.
     */
    function buildFormattedTextFragment(rawText) {
        const frag = document.createDocumentFragment();
        const lines = String(rawText || '').split('\n');
        lines.forEach((line, idx) => {
            if (idx > 0) {
                frag.appendChild(document.createElement('br'));
            }
            const parts = line.split(/(\*\*[^*]+\*\*)/g);
            parts.forEach((part) => {
                if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
                    const strong = document.createElement('strong');
                    strong.className = 'font-bold';
                    strong.textContent = part.slice(2, -2);
                    frag.appendChild(strong);
                } else {
                    frag.appendChild(document.createTextNode(part));
                }
            });
        });
        return frag;
    }

    function sanitizeInternalUrl(url) {
        if (typeof url === 'string' && url.startsWith('/')) {
            return url;
        }
        return '#';
    }

    function appendTypingIndicator() {
        const row = document.createElement('div');
        row.className = 'flex items-start gap-2 animate-fade-in';
        const bubble = document.createElement('div');
        bubble.className = 'bg-white border border-slate-200 rounded-2xl rounded-tl-sm px-3.5 py-2.5 shadow-sm flex items-center gap-1.5';
        for (let i = 0; i < 3; i++) {
            const dot = document.createElement('span');
            dot.className = 'w-1.5 h-1.5 rounded-full bg-emerald-500 animate-bounce';
            dot.style.animationDelay = `${i * 0.15}s`;
            bubble.appendChild(dot);
        }
        row.appendChild(bubble);
        messagesEl.appendChild(row);
        return row;
    }

    function appendMessage(msg) {
        const isUser = msg.sender === 'user';

        const wrapper = document.createElement('div');
        wrapper.className = `flex flex-col ${isUser ? 'items-end' : 'items-start'} gap-1.5 animate-fade-in`;

        // Text bubble
        const bubble = document.createElement('div');
        bubble.className = isUser
            ? 'max-w-[85%] bg-brand-800 text-white rounded-2xl rounded-tr-sm px-3.5 py-2.5 text-xs leading-relaxed shadow-sm'
            : 'max-w-[90%] bg-white text-slate-800 border border-slate-200/90 rounded-2xl rounded-tl-sm px-3.5 py-2.5 text-xs leading-relaxed shadow-sm';

        bubble.appendChild(buildFormattedTextFragment(msg.text));
        wrapper.appendChild(bubble);

        // Matched Properties Cards (bot only)
        if (!isUser && Array.isArray(msg.properties) && msg.properties.length > 0) {
            const cardsContainer = document.createElement('div');
            cardsContainer.className = 'w-full space-y-2 mt-1';

            msg.properties.forEach((prop) => {
                const card = document.createElement('div');
                card.className = 'bg-white rounded-xl border border-slate-200 p-3 shadow-sm hover:border-brand-500 transition';

                const topRow = document.createElement('div');
                topRow.className = 'flex items-center justify-between gap-2 mb-1';

                const badges = document.createElement('div');
                badges.className = 'flex flex-wrap items-center gap-1';

                const catBadge = document.createElement('span');
                catBadge.className = 'bg-brand-900 text-white text-[10px] font-bold px-2 py-0.5 rounded';
                catBadge.textContent = prop.property_category || 'Property';
                badges.appendChild(catBadge);

                if (prop.bhk) {
                    const bhkBadge = document.createElement('span');
                    bhkBadge.className = 'bg-amber-100 text-amber-800 text-[10px] font-bold px-1.5 py-0.5 rounded';
                    bhkBadge.textContent = prop.bhk;
                    badges.appendChild(bhkBadge);
                }

                const priceEl = document.createElement('span');
                priceEl.className = 'text-xs font-extrabold text-brand-800 whitespace-nowrap';
                priceEl.textContent = prop.formatted_price || '';

                topRow.appendChild(badges);
                topRow.appendChild(priceEl);
                card.appendChild(topRow);

                const titleLink = document.createElement('a');
                titleLink.href = sanitizeInternalUrl(prop.url);
                titleLink.className = 'block text-xs font-bold text-slate-900 hover:text-brand-700 transition line-clamp-1';
                titleLink.textContent = prop.title || 'Property Listing';
                card.appendChild(titleLink);

                const meta = document.createElement('div');
                meta.className = 'text-[11px] text-slate-500 mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5';
                meta.textContent = `${prop.location || ''} • ${prop.size || ''}`;
                card.appendChild(meta);

                const actionRow = document.createElement('div');
                actionRow.className = 'flex items-center gap-2 mt-2 pt-2 border-t border-slate-100';

                const viewBtn = document.createElement('a');
                viewBtn.href = sanitizeInternalUrl(prop.url);
                viewBtn.className = 'flex-1 text-center py-1.5 px-2 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold text-[11px] transition';
                viewBtn.textContent = 'View Details';

                const visitBtn = document.createElement('button');
                visitBtn.type = 'button';
                visitBtn.className = 'flex-1 text-center py-1.5 px-2 rounded-lg bg-brand-700 hover:bg-brand-800 text-white font-bold text-[11px] transition';
                visitBtn.textContent = 'Book Site Visit';
                visitBtn.addEventListener('click', () => {
                    sendMessage(`Book visit for property #${prop.id}`, 'book_visit');
                });

                actionRow.appendChild(viewBtn);
                actionRow.appendChild(visitBtn);
                card.appendChild(actionRow);

                cardsContainer.appendChild(card);
            });

            wrapper.appendChild(cardsContainer);
        }

        // Action Links (bot only)
        if (!isUser && Array.isArray(msg.links) && msg.links.length > 0) {
            const linksRow = document.createElement('div');
            linksRow.className = 'flex flex-wrap gap-1.5 mt-0.5';
            msg.links.forEach((lnk) => {
                const a = document.createElement('a');
                a.href = sanitizeInternalUrl(lnk.url);
                a.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-brand-800 border border-emerald-200 text-[11px] font-bold transition';
                a.textContent = lnk.label || 'Open Link';
                const icon = document.createElement('i');
                icon.className = 'fa-solid fa-arrow-up-right-from-square text-[9px]';
                a.appendChild(icon);
                linksRow.appendChild(a);
            });
            wrapper.appendChild(linksRow);
        }

        // Quick-Reply Chips (bot only)
        if (!isUser && Array.isArray(msg.quick_replies) && msg.quick_replies.length > 0) {
            const chipsRow = document.createElement('div');
            chipsRow.className = 'flex flex-wrap gap-1.5 mt-0.5';
            msg.quick_replies.forEach((chip) => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'px-2.5 py-1.5 rounded-full bg-white hover:bg-brand-50 text-brand-800 border border-brand-200 hover:border-brand-500 text-[11px] font-bold shadow-xs transition cursor-pointer';
                btn.textContent = chip.label || chip.value;
                btn.addEventListener('click', () => {
                    if (!isSending) {
                        sendMessage(chip.value || chip.label);
                    }
                });
                chipsRow.appendChild(btn);
            });
            wrapper.appendChild(chipsRow);
        }

        // Timestamp
        if (msg.time) {
            const timeEl = document.createElement('span');
            timeEl.className = 'text-[10px] text-slate-400 px-1';
            timeEl.textContent = msg.time;
            wrapper.appendChild(timeEl);
        }

        messagesEl.appendChild(wrapper);
    }
})();
