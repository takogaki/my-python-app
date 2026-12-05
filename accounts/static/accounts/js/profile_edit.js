const editor = document.querySelector("[data-profile-editor]");
if (editor) {
    let dirty = false;
    const tagRows = [...editor.querySelectorAll("[data-tag]")];
    const tagSearch = editor.querySelector("[data-tag-search]");
    const summary = editor.querySelector("[data-tag-summary]");
    const clear = editor.querySelector("[data-clear-tags]");
    const updateTags = () => {
        const selected = tagRows.filter((row) => {
            const checked = row.querySelector("input").checked;
            row.querySelector("select").hidden = !checked;
            return checked;
        });
        summary.textContent = selected.length
            ? "選択中 · " + selected.map((row) => row.dataset.name).join("、")
            : "選択中のタグはありません";
        clear.disabled = selected.length === 0;
    };
    tagSearch.hidden = summary.hidden = clear.hidden = false;
    tagSearch.addEventListener("input", () => {
        const query = tagSearch.value.trim().toLowerCase();
        for (const row of tagRows) {
            row.hidden = !row.dataset.name.toLowerCase().includes(query);
            if (query && !row.hidden) row.closest("details").open = true;
        }
    });
    clear.addEventListener("click", () => {
        tagRows.forEach((row) => { row.querySelector("input").checked = false; });
        dirty = true;
        updateTags();
    });
    let imageUrl;
    editor.elements.profile_image.addEventListener("change", (event) => {
        const file = event.target.files[0];
        if (!file) return;
        if (imageUrl) URL.revokeObjectURL(imageUrl);
        imageUrl = URL.createObjectURL(file);
        editor.querySelector("[data-avatar-preview]").src = imageUrl;
    });
    editor.addEventListener("input", (event) => {
        if (!["search", "hidden"].includes(event.target.type)) dirty = true;
        if (event.target.name === "tags") updateTags();
    });
    editor.addEventListener("submit", () => { dirty = false; });
    window.addEventListener("beforeunload", (event) => {
        if (dirty) {
            event.preventDefault();
            event.returnValue = "";
        }
    });
    updateTags();
}
