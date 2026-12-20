document.addEventListener("DOMContentLoaded", () => {
    if (document.documentElement.dataset.notificationsReady) return;
    document.documentElement.dataset.notificationsReady = "true";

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

    const valid = count => Number.isSafeInteger(count) && count >= 0;
    function display(selector, count) {
        const badge = document.querySelector(selector);
        if (!badge || !valid(count)) return;
        badge.hidden = !count;
        badge.textContent = count > 99 ? "99+" : String(count || "");
    }

    let active = true;
    let request;
    let pending = false;
    let timer;
    function schedule(delay = 100, retry = true) {
        if (!active || document.hidden) return;
        clearTimeout(timer);
        timer = setTimeout(() => refresh(retry), delay);
    }
    async function refresh(retry = true) {
        if (!active || document.hidden) return;
        if (request) {
            pending = true;
            return;
        }
        const controller = new AbortController();
        request = controller;
        const timeout = setTimeout(() => controller.abort(), 10000);
        let reading = true;
        try {
            const response = await fetch(footer.dataset.countUrl, {
                cache: "no-store", mode: "same-origin", signal: controller.signal
            });
            if (controller.signal.aborted || response.redirected) return;
            if (!response.ok) {
                if (retry && response.status >= 500) schedule(2000, false);
                return;
            }
            const data = await response.json();
            reading = false;
            if (controller.signal.aborted || document.hidden || !data) return;
            display("[data-dm]", data.dm_count);
            display("[data-recruit]", data.recruit_count);
            display("[data-recruit-notification-badge]", data.notification_count);
            if (!valid(data.count)) return;
            if (data.count) await navigator.setAppBadge?.(data.count);
            else await navigator.clearAppBadge?.();
        } catch (error) {
            // Retry a transient network failure once, never a denied badge update.
            if (reading && retry && request === controller &&
                (error.name === "AbortError" || error.name === "TypeError")) schedule(2000, false);
        } finally {
            clearTimeout(timeout);
            if (request === controller) {
                request = null;
                if (pending) schedule();
                pending = false;
            }
        }
    }

    let socket;
    let retry;
    let delay = 1000;
    let poll;
    let firstConnection = true;
    function connect() {
        if (!active || document.hidden || (socket && socket.readyState < 2)) return;
        clearTimeout(retry);
        const current = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") +
            location.host + "/ws/notifications/");
        socket = current;
        current.onmessage = () => schedule();
        current.onopen = () => {
            if (socket !== current) return;
            delay = 1000;
            if (!firstConnection || "setAppBadge" in navigator) schedule();
            firstConnection = false;
        };
        current.onclose = event => {
            if (socket !== current) return;
            socket = null;
            firstConnection = false;
            if ([4001, 4403, 1008].includes(event.code)) return;
            retry = setTimeout(connect, delay);
            delay = Math.min(30000, delay * 2);
        };
    }
    function resume() {
        if (document.hidden || !active) return;
        if (socket?.readyState === WebSocket.OPEN) schedule();
        else if (socket?.readyState === WebSocket.CONNECTING) firstConnection = false;
        else connect();
    }
    document.addEventListener("visibilitychange", resume);
    window.addEventListener("online", resume);
    window.addEventListener("pagehide", () => {
        active = false;
        firstConnection = false;
        clearTimeout(retry);
        clearTimeout(timer);
        clearInterval(poll);
        request?.abort();
        request = null;
        pending = false;
        if (socket) {
            socket.onclose = null;
            socket.close();
            socket = null;
        }
    });
    function start() {
        active = true;
        connect();
        if ("setAppBadge" in navigator) poll = setInterval(refresh, 30000);
    }
    window.addEventListener("pageshow", e => { if (e.persisted && !active) start(); });
    start();
}, {once: true});
