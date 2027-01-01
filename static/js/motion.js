(() => {
    // This short-lived hint controls the splash only, never authentication.
    if (location.protocol === 'https:') {
        document.cookie = 'ff_ready=1; Path=/; Max-Age=480; Secure; SameSite=Lax';
    }
    document.querySelectorAll('.ff-notice button').forEach(button => {
        button.hidden = false;
        button.onclick = () => {
            const notice = button.closest('.ff-notice');
            notice.classList.add('ff-closing');
            setTimeout(() => notice.remove(), 160);
        };
    });
    const main = document.querySelector('#main-content');
    if (!main) return;
    const progress = document.createElement('div');
    progress.className = 'ff-progress';
    progress.hidden = true;
    const loader = document.createElement('div');
    loader.className = 'ff-loader';
    loader.hidden = true;
    loader.setAttribute('role','status');
    loader.innerHTML = '<span>Loading…</span><div aria-hidden="true" class="ff-tiles"><i></i><i></i><i></i></div>' +
        '<div aria-hidden="true" class="ff-lines">' + '<i></i>'.repeat(6) + '</div>';
    document.body.append(progress, loader);
    let timer, timeout;
    function reset() {
        clearTimeout(timer);
        clearTimeout(timeout);
        loader.hidden = progress.hidden = true;
        main.removeAttribute('aria-busy');
    }
    function begin(url) {
        reset();
        progress.hidden = false;
        timer = setTimeout(() => {
            const bounds = main.getBoundingClientRect();
            loader.style.left = Math.max(0, bounds.left) + 'px';
            loader.style.top = Math.max(0, Math.min(bounds.top, innerHeight * .35)) + 'px';
            loader.classList.toggle('ff-compact', !url.pathname.includes('dashboard'));
            main.setAttribute('aria-busy', 'true');
            loader.hidden = false;
        }, 140);
        timeout = setTimeout(reset, 15000);
    }
    window.addEventListener('pageshow', reset);
    window.addEventListener('pagehide', reset);
    window.addEventListener('keydown', e => { if (e.key === 'Escape') reset(); });
    document.addEventListener('click', event => {
        const link = event.target.closest('a[href]');
        if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
            event.altKey || event.shiftKey || link.target || link.hasAttribute('download') ||
            link.hasAttribute('data-bs-toggle')) return;
        const url = new URL(link.href, location.href);
        if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search) ||
            /\/export\/|\/pdf\/|\.pdf$/.test(url.pathname)) return;
        begin(url);
    });
    document.addEventListener('submit', e => {
        if (!e.defaultPrevented && !e.target.target && e.target.method === 'get') begin(new URL(e.target.action));
    });
})();
