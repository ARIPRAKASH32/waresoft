/**
 * WareSot Core API Client
 * CSRF-aware fetch wrapper, authentication flows, toast alerts, and workspace UI helpers
 */

const WareSotAPI = (function() {
    const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS']);

    function getCsrfToken() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') || '' : '';
    }

    function setCsrfToken(token) {
        if (!token) return;
        let meta = document.querySelector('meta[name="csrf-token"]');
        if (!meta) {
            meta = document.createElement('meta');
            meta.setAttribute('name', 'csrf-token');
            document.head.appendChild(meta);
        }
        meta.setAttribute('content', token);
    }

    function showToast(message, type = 'info') {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const toastId = 'toast-' + Date.now();
        const iconMap = {
            success: 'bi-check-circle-fill ws-text-cyan',
            warning: 'bi-exclamation-triangle-fill ws-text-blue',
            danger: 'bi-x-circle-fill ws-text-ink',
            info: 'bi-info-circle-fill ws-text-blue'
        };

        const toastEl = document.createElement('div');
        toastEl.className = 'toast align-items-center border shadow-sm show';
        toastEl.id = toastId;
        toastEl.setAttribute('role', 'alert');
        toastEl.setAttribute('aria-live', 'assertive');
        toastEl.setAttribute('aria-atomic', 'true');
        toastEl.style.minWidth = '280px';
        toastEl.style.backgroundColor = 'var(--ws-bg-surface-1)';
        toastEl.style.color = 'var(--ws-text-primary)';
        toastEl.style.borderRadius = 'var(--ws-radius-md)';
        toastEl.style.borderColor = 'var(--ws-border-subtle)';

        toastEl.innerHTML = `
            <div class="d-flex">
                <div class="toast-body d-flex align-items-center gap-2 small py-2 px-3">
                    <i class="bi ${iconMap[type] || iconMap.info} fs-6"></i>
                    <span class="fw-medium">${message}</span>
                </div>
                <button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
            </div>
        `;

        container.appendChild(toastEl);
        setTimeout(() => {
            toastEl.classList.remove('show');
            setTimeout(() => toastEl.remove(), 250);
        }, 4000);
    }

    async function refreshCsrfToken() {
        try {
            const resp = await fetch('/api/v1/auth/csrf-token', { credentials: 'same-origin' });
            const json = await resp.json().catch(() => ({}));
            const token = json && json.data && json.data.csrf_token;
            if (token) setCsrfToken(token);
            return token || '';
        } catch {
            return '';
        }
    }

    async function request(url, options = {}) {
        const method = (options.method || 'GET').toUpperCase();
        const headers = {
            'Accept': 'application/json',
            ...(options.headers || {})
        };
        if (!(options.body instanceof FormData) && !headers['Content-Type']) {
            headers['Content-Type'] = 'application/json';
        }
        if (!SAFE_METHODS.has(method)) {
            let csrf = getCsrfToken();
            if (!csrf) csrf = await refreshCsrfToken();
            if (csrf) headers['X-CSRF-Token'] = csrf;
        }

        const config = {
            ...options,
            method,
            credentials: 'same-origin',
            headers
        };

        let response = await fetch(url, config);
        let data = await response.json().catch(() => ({}));

        // Retry once with refreshed CSRF token if session rotated
        if (response.status === 403 && !SAFE_METHODS.has(method) && (data.message || '').includes('X-CSRF-Token')) {
            const fresh = await refreshCsrfToken();
            if (fresh) {
                config.headers['X-CSRF-Token'] = fresh;
                response = await fetch(url, config);
                data = await response.json().catch(() => ({}));
            }
        }

        if (!response.ok) {
            const errorMsg = (data && data.message) || `Request failed (${response.status})`;
            if (!options.silentError) {
                showToast(errorMsg, 'danger');
            }
            const err = new Error(errorMsg);
            err.status = response.status;
            err.payload = data;
            throw err;
        }

        return data;
    }

    async function login(email, password, nextUrl = '') {
        const res = await request('/api/v1/auth/login', {
            method: 'POST',
            body: JSON.stringify({ email, password, next: nextUrl })
        });
        await refreshCsrfToken();
        showToast('Signed in successfully. Redirecting...', 'success');
        const target = (res && res.redirect) || '/projects';
        setTimeout(() => {
            window.location.href = target;
        }, 350);
        return res;
    }

    async function register(payload, nextUrl = '') {
        const res = await request('/api/v1/auth/register', {
            method: 'POST',
            body: JSON.stringify(payload)
        });
        await login(payload.email, payload.password, nextUrl);
        return res;
    }

    async function forgotPassword(email) {
        return request('/api/v1/auth/forgot-password', {
            method: 'POST',
            body: JSON.stringify({ email })
        });
    }

    async function resetPassword(token, newPassword) {
        return request('/api/v1/auth/reset-password', {
            method: 'POST',
            body: JSON.stringify({ token, new_password: newPassword })
        });
    }

    async function logout() {
        try {
            const res = await request('/api/v1/auth/logout', { method: 'POST', silentError: true });
            window.location.href = (res && res.redirect) || '/login';
        } catch {
            window.location.href = '/login';
        }
    }

    document.addEventListener('DOMContentLoaded', () => {
        const toggleBtn = document.getElementById('sidebarToggle');
        const closeBtn = document.getElementById('sidebarCloseBtn');
        const sidebar = document.getElementById('appSidebar');
        const mobilePublicNav = document.getElementById('mobilePublicNav');

        if (toggleBtn) {
            toggleBtn.addEventListener('click', () => {
                if (sidebar) {
                    sidebar.classList.toggle('d-none');
                } else if (mobilePublicNav) {
                    mobilePublicNav.classList.toggle('d-none');
                }
            });
        }
        if (closeBtn && sidebar) {
            closeBtn.addEventListener('click', () => {
                sidebar.classList.add('d-none');
            });
        }

        const cmdInput = document.getElementById('workspaceCmdInput');
        const cmdResults = document.getElementById('workspaceCmdResults');
        if (cmdInput && cmdResults) {
            cmdInput.addEventListener('focus', () => cmdResults.classList.remove('d-none'));
            cmdInput.addEventListener('input', () => {
                const q = cmdInput.value.trim().toLowerCase();
                cmdResults.classList.remove('d-none');
                cmdResults.querySelectorAll('.jp-cmd-item').forEach(item => {
                    const match = !q || item.innerText.toLowerCase().includes(q) || (item.dataset.terms || '').includes(q);
                    item.classList.toggle('d-none', !match);
                });
            });
            document.addEventListener('click', (e) => {
                if (!e.target.closest('.jp-cmd-wrap')) {
                    cmdResults.classList.add('d-none');
                }
            });
            document.addEventListener('keydown', (e) => {
                if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
                    e.preventDefault();
                    cmdInput.focus();
                } else if (e.key === 'Escape') {
                    cmdResults.classList.add('d-none');
                    cmdInput.blur();
                }
            });
        }

        if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            document.querySelectorAll('.ws-opp-card, .ws-card-interactive, .jp-code-explorer').forEach(card => {
                const maxTilt = card.classList.contains('jp-code-explorer') ? 2.2 : 3.5;
                card.addEventListener('mousemove', (e) => {
                    const rect = card.getBoundingClientRect();
                    if (!rect.width || !rect.height) return;
                    const px = (e.clientX - rect.left) / rect.width;
                    const py = (e.clientY - rect.top) / rect.height;
                    const rx = ((0.5 - py) * 2 * maxTilt).toFixed(2);
                    const ry = ((px - 0.5) * 2 * maxTilt).toFixed(2);
                    card.classList.add('is-tilting');
                    card.style.setProperty('--rx', `${rx}deg`);
                    card.style.setProperty('--ry', `${ry}deg`);
                    card.style.setProperty('--mx', `${(px * 100).toFixed(1)}%`);
                    card.style.setProperty('--my', `${(py * 100).toFixed(1)}%`);
                });
                card.addEventListener('mouseleave', () => {
                    card.classList.remove('is-tilting');
                    card.style.setProperty('--rx', '0deg');
                    card.style.setProperty('--ry', '0deg');
                });
            });
        }
    });

    return {
        fetch: request,
        showToast,
        login,
        register,
        forgotPassword,
        resetPassword,
        logout
    };
})();

window.WareSotAPI = WareSotAPI;
