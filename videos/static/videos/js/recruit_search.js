(() => {
    const page = document.querySelector(".recruit-search-page");
    if (!page) return;
    const form = page.querySelector(".recruit-search-form");
    const details = form.querySelector(".recruit-search-details");
    const panel = details.querySelector(".recruit-search-filters");
    const dialog = form.querySelector("dialog");

    if (typeof dialog.showModal === "function") {
        form.classList.add("recruit-search-enhanced");
        details.querySelector("summary").addEventListener("click", event => {
            event.preventDefault();
            dialog.querySelector("[data-filter-content]").append(panel);
            dialog.showModal();
        });
        dialog.querySelector("[data-close-filters]").addEventListener("click", () => dialog.close());
        dialog.addEventListener("close", () => details.append(panel));
    }

    function narrow(select, matches) {
        for (const group of select.querySelectorAll("optgroup")) {
            group.hidden = matches.length > 0 && !matches.includes(group.label)
                && !Array.from(group.querySelectorAll("option")).some(option => option.selected);
        }
    }

    function updateChoices() {
        const categories = Array.from(form.querySelectorAll("input[name=category]:checked"), input =>
            input.nextElementSibling.lastChild.textContent.trim());
        narrow(form.elements.subcategory, categories);
        narrow(form.elements.municipality, Array.from(form.elements.prefecture.selectedOptions, option => option.value));
    }
    form.addEventListener("change", event => {
        const input = event.target;
        if (input.name === "category" && !input.checked) {
            for (const option of form.elements.subcategory.options) {
                if (option.value.startsWith(input.value + "-")) option.selected = false;
            }
        }
        if (input.name === "prefecture") {
            const parents = Array.from(input.selectedOptions, option => option.value);
            for (const option of form.elements.municipality.selectedOptions) {
                if (!parents.includes(option.parentElement.label)) option.selected = false;
            }
        }
        updateChoices();
        if (input.name === "sort") form.requestSubmit();
    });
    updateChoices();

    for (const avatar of page.querySelectorAll(".recruit-search-avatar")) {
        const update = () => {
            const loaded = avatar.naturalWidth > 0;
            avatar.hidden = !loaded;
            avatar.previousElementSibling.hidden = loaded;
        };
        avatar.addEventListener("load", update);
        avatar.addEventListener("error", update);
        if (avatar.complete) update();
    }

    // Keep the card anchor in the history entry rather than local or session storage.
    page.addEventListener("click", event => {
        const link = event.target.closest("[data-search-detail], .recruit-search-card h2 a");
        if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const card = link.closest("article");
        history.replaceState(history.state, "", "#" + card.id);
    });
})();
