document.addEventListener("DOMContentLoaded", () => {
    let lastClick = 0;
    let lastLink;
    document.addEventListener("click", event => {
        const link = event.target.closest(".site-header a, .feed-footer a");
        if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
        if (link === lastLink && Date.now() - lastClick < 400) event.preventDefault();
        lastLink = link;
        lastClick = Date.now();
    });

    const footer = document.querySelector("[data-count-url]");
    if (!footer) return;

    function display(selector, count) {
        const badge = document.querySelector(selector);
        badge.hidden = !count;
        badge.textContent = count > 99 ? "99+" : String(count || "");
    }

    let busy = false;
    let pending = false;
    let timer;
    function schedule() {
        clearTimeout(timer);
        timer = setTimeout(refresh, 100);
    }
    async function refresh() {
        if (document.hidden) return;
        if (busy) {
            pending = true;
            return;
        }
        busy = true;
        try {
            const response = await fetch(footer.dataset.countUrl, {cache: "no-store", mode: "same-origin"});
            if (!response.ok || response.redirected) return;
            const data = await response.json();
            display("[data-dm]", data.dm_count);
            display("[data-recruit]", data.recruit_count);
            display("[data-recruit-notification-badge]", data.notification_count);
            if (data.count) await navigator.setAppBadge?.(data.count);
            else await navigator.clearAppBadge?.();
        } catch {
            // Preserve the server-rendered counts while offline.
        } finally {
            busy = false;
            if (pending) {
                pending = false;
                schedule();
            }
        }
    }

    let socket;
    let retry;
    let delay = 1000;
    let firstConnection = true;
    function connect() {
        if (document.hidden || (socket && socket.readyState < 2)) return;
        socket = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") +
            location.host + "/ws/notifications/");
        socket.onmessage = schedule;
        socket.onopen = () => {
            delay = 1000;
            if (!firstConnection || "setAppBadge" in navigator) schedule();
            firstConnection = false;
        };
        socket.onclose = () => {
            clearTimeout(retry);
            retry = setTimeout(connect, delay);
            delay = Math.min(30000, delay * 2);
        };
    }
    document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
            connect();
            schedule();
        }
    });
    window.addEventListener("pagehide", () => {
        clearTimeout(retry);
        if (socket) {
            socket.onclose = null;
            socket.close();
            socket = null;
        }
    });
    window.addEventListener("pageshow", e => { if (e.persisted) connect(); });
    connect();
    if ("setAppBadge" in navigator) setInterval(refresh, 30000);
}, {once: true});
