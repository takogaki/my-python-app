(() => {
    const preview = document.getElementById("recruitPublicPreview");
    if (!preview) return;
    const form = preview.closest("form");
    const saved = JSON.parse(document.getElementById("recruitDraft").textContent) || {};
    for (const input of form.elements) {
        const values = saved[input.name];
        if (!values || input.type === "file") continue;
        if (input.type === "checkbox" || input.type === "radio") {
            input.checked = values.includes(input.value);
            if (input.checked && input.type === "checkbox") {
                for (let parent = input.parentElement; parent && parent !== form; parent = parent.parentElement) {
                    if (parent.tagName === "DETAILS") parent.open = true;
                }
            }
        } else if (input.matches("select[multiple]")) {
            for (const option of input.options) option.selected = values.includes(option.value);
        } else if (input.matches("select[data-municipalities]")) {
            input.dataset.selected = values[0];
        } else {
            input.value = values[0];
        }
    }

    const output = preview.querySelector("dl");
    const image = preview.querySelector("img");
    let currentFile;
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
            const category = field === "category" ? form.querySelector('input[name="category"]:checked') : null;
            value.textContent = category?.dataset.label || input.selectedOptions?.[0]?.textContent.trim() || input.value;
            output.append(term, value);
        }
        const conditions = [...form.querySelectorAll("input[data-condition]:checked")].map(input => input.dataset.condition);
        const gender = form.elements.target_gender;
        const area = form.elements.required_residence_prefecture;
        const city = form.elements.required_residence_municipality;
        if (gender.value !== "all") conditions.push(gender.selectedOptions[0].textContent.trim());
        if (area?.value) conditions.push("必須・居住エリア " + area.value + (city?.value ? " " + city.selectedOptions[0].textContent.trim() : ""));
        if (form.elements.requires_verification.checked) conditions.push("必須・本人確認済み");
        const term = document.createElement("dt");
        const value = document.createElement("dd");
        term.textContent = "募集条件";
        value.textContent = conditions.join("、") || "指定なし";
        output.append(term, value);
        const file = form.elements.image?.files?.[0];
        if (file?.type.startsWith("image/") && file.size <= 10 * 1024 * 1024) {
            if (file === currentFile) return;
            currentFile = file;
            image.hidden = true;
            const reader = new FileReader();
            reader.onload = () => {
                if (file !== currentFile) return;
                image.src = reader.result;
                image.hidden = false;
            };
            reader.readAsDataURL(file);
            return;
        }
        currentFile = undefined;
        const current = document.getElementById("recruitEditImagePreview")?.getAttribute("src");
        image.hidden = !current;
        if (current) image.src = current;
        else image.removeAttribute("src");
    }
    preview.addEventListener("toggle", update);
    form.addEventListener("input", update);
    form.addEventListener("change", update);
})();
