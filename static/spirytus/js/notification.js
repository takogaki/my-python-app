document.addEventListener("DOMContentLoaded", function () {

    const protocol = location.protocol === "https:" ? "wss://" : "ws://";

    const socket = new WebSocket(
        protocol + location.host + "/ws/notifications/"
    );

    socket.onmessage = function(e) {
        const data = JSON.parse(e.data);

        if (data.type === "recruit_notification") {
            for (const badge of document.querySelectorAll("[data-recruit-notification-badge]")) {
                badge.textContent = String(Number(badge.textContent.trim() || 0) + 1);
                badge.hidden = false;
            }
            return;
        }

        if (data.type === "notification") {

            const badge = document.querySelector(".notification-count");

            if (badge) {
                badge.textContent = Number(badge.textContent || 0) + 1;
            }
        }
    };

});