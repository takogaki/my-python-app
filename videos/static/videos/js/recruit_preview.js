(() => {
    const preview = document.getElementById("recruitPublicPreview");
    if (!preview) return;
    const form = preview.closest("form");
    const saved = JSON.parse(document.getElementById("recruitDraft").textContent) || {};
    for (const input of form.elements) {
        const values = saved[input.name];
        if (!values || input.type === "file") continue;
        if (input.type === "checkbox") {
            input.checked = values.includes(input.value);
        } else if (input.matches("select[data-municipalities]")) {
            input.dataset.selected = values[0];
        } else {
            input.value = values[0];
        }
    }

    const output = preview.querySelector("dl");
    const image = preview.querySelector("img");
    let objectUrl;
    function update() {
        if (!preview.open) return;
        output.replaceChildren();
        for (const [field, label] of [
            ["title", "タイトル"], ["category", "カテゴリー"], ["description", "本文"],
            ["prefecture", "開催エリア"], ["municipality", "市区町村"],
            ["start_time", "開催開始"], ["end_time", "開催終了"], ["max_people", "募集人数"],
        ]) {
            const input = form.elements[field];
            if (!input?.value) continue;
            const term = document.createElement("dt");
            const value = document.createElement("dd");
            term.textContent = label;
            value.textContent = input.selectedOptions?.[0]?.textContent.trim() || input.value;
            output.append(term, value);
        }
        if (objectUrl) URL.revokeObjectURL(objectUrl);
        const file = form.elements.image?.files?.[0];
        objectUrl = file?.type.startsWith("image/") ? URL.createObjectURL(file) : undefined;
        const current = document.getElementById("recruitEditImagePreview")?.getAttribute("src");
        image.hidden = !(objectUrl || current);
        if (!image.hidden) image.src = objectUrl || current;
    }
    preview.addEventListener("toggle", update);
    form.addEventListener("input", update);
})();
