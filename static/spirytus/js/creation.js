(() => {
    const trigger = document.querySelector(".nav-create");
    const sheet = document.getElementById("creation");
    if (!trigger || !sheet) return;
    const close = () => {
        if (sheet.open) sheet.close();
    };
    trigger.addEventListener("click", () => {
        if (sheet.open || document.body.classList.contains("ui-chrome-hidden")) return;
        sheet.showModal();
        trigger.setAttribute("aria-expanded", "true");
    });
    sheet.addEventListener("click", event => {
        if (event.target === sheet || event.target.closest("button, a")) close();
    });
    sheet.addEventListener("close", () => {
        if (sheet.open) return;
        trigger.setAttribute("aria-expanded", "false");
        trigger.focus({preventScroll: true});
    });
    window.addEventListener("pagehide", close);
    window.addEventListener("popstate", close);
})();
