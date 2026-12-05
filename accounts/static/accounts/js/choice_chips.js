for (const select of document.querySelectorAll("select[data-choice-chips]")) {
    const label = select.closest("label") || select.labels[0];
    const panel = document.createElement("details");
    panel.className = "shared-choice";
    const summary = document.createElement("summary");
    const search = document.createElement("input");
    const clear = document.createElement("button");
    const options = document.createElement("div");
    const labelText = (label?.firstChild?.textContent || select.getAttribute("aria-label") || "選択肢").trim();
    search.type = "search";
    search.placeholder = "選択肢を検索";
    search.setAttribute("aria-label", labelText + "を検索");
    clear.type = "button";
    clear.textContent = "すべて解除";
    const chips = [];
    const refresh = () => {
        const selected = [...select.selectedOptions].filter(option => option.value).map((option) => option.textContent.trim());
        summary.textContent = selected.length ? labelText + " · " + selected.join("、") : labelText;
        clear.disabled = !selected.length;
        for (const [option, button] of chips) button.setAttribute("aria-pressed", String(option.selected));
    };
    const change = () => {
        refresh();
        select.dispatchEvent(new Event("input", {bubbles: true}));
        select.dispatchEvent(new Event("change", {bubbles: true}));
    };
    for (const option of select.options) {
        if (!option.value || option.disabled) continue;
        const button = document.createElement("button");
        button.type = "button";
        const group = option.closest("optgroup")?.label;
        button.textContent = group ? group + " · " + option.textContent.trim() : option.textContent.trim();
        button.addEventListener("click", () => {
            if (select.multiple) option.selected = !option.selected;
            else select.value = option.selected ? "" : option.value;
            change();
        });
        chips.push([option, button]);
        options.append(button);
    }
    search.addEventListener("input", () => {
        const query = search.value.trim().toLowerCase();
        for (const [, button] of chips) button.hidden = !button.textContent.toLowerCase().includes(query);
    });
    clear.addEventListener("click", () => {
        if (!select.multiple) select.value = "";
        else for (const [option] of chips) option.selected = false;
        change();
    });
    panel.append(summary, search, clear, options);
    (select.closest("label") || select).after(panel);
    select.hidden = true;
    if (label) label.hidden = true;
    select.form?.addEventListener("reset", () => setTimeout(refresh));
    refresh();
}
