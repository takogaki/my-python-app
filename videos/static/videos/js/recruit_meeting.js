(() => {
    const details = document.getElementById("private-meeting-details");
    const status = document.getElementById("private-meeting-status");
    if (!details || !status) return;
    let cleared = false;

    function clearDetails() {
        details.replaceChildren();
        cleared = true;
        status.hidden = false;
    }

    window.addEventListener("pagehide", clearDetails);
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) clearDetails();
        else if (cleared) window.location.reload();
    });
    window.addEventListener("pageshow", (event) => {
        if (event.persisted || cleared) window.location.reload();
    });
})();
