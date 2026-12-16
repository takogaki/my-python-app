(() => {
    const shortcuts = document.querySelector("[data-date-shortcuts]");
    if (!shortcuts) return;
    const {start_time: start, end_time: end} = shortcuts.closest("form").elements;
    const calendar = new Intl.DateTimeFormat("en-CA", {
        timeZone: "Asia/Tokyo", year: "numeric", month: "2-digit", day: "2-digit",
    });
    shortcuts.hidden = false;
    shortcuts.addEventListener("click", (event) => {
        const day = event.target.dataset.recruitDay;
        if (day === undefined) return;
        if (day === "unset") {
            start.value = "";
            end.value = "";
        } else {
            if (day !== "custom") {
                const parts = Object.fromEntries(calendar.formatToParts(new Date()).map(({type, value}) => [type, value]));
                const date = new Date(Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day) + Number(day)));
                start.value = date.toISOString().slice(0, 10) + "T" + (start.value.slice(11) || "12:00");
            }
            start.focus();
        }
        start.dispatchEvent(new Event("input", {bubbles: true}));
    });
})();
