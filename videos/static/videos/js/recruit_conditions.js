(() => {
    const conditions = document.getElementById("recruitConditions");
    if (!conditions) return;
    const gender = document.getElementById("target_gender");
    const verification = conditions.closest("form").elements.requires_verification;
    const preview = document.getElementById("recruitConditionPreview");
    const summary = document.getElementById("recruitConditionSummary");
    const boxes = [...conditions.querySelectorAll("input[data-condition]")];

    document.getElementById("recruit-condition-search").addEventListener("input", (event) => {
        const query = event.target.value.trim().toLocaleLowerCase();
        for (const box of boxes) {
            const label = box.closest("label");
            label.hidden = Boolean(query && !label.textContent.toLocaleLowerCase().includes(query));
            if (query && !label.hidden) label.closest("details").open = true;
        }
    });
    const region = conditions.querySelector("[name=required_residence_prefecture]");
    const city = conditions.querySelector("[name=required_residence_municipality]");

    function showSummary() {
        const selections = boxes.filter((box) => box.checked).map((box) => box.dataset.condition);
        if (gender.value !== "all") selections.unshift(gender.selectedOptions[0].textContent.trim());
        if (verification.checked) selections.unshift("本人確認済み");
        if (region.value) selections.push(region.value + (city.value ? " " + city.selectedOptions[0].textContent : ""));
        document.getElementById("recruit-condition-count").textContent = String(selections.length);
        summary.replaceChildren();
        for (const selection of selections.length ? selections : ["指定なし・誰でも応募可能"]) {
            const item = document.createElement("li");
            item.textContent = selection;
            const box = boxes.find((candidate) => candidate.checked && candidate.dataset.condition === selection);
            if (box) {
                const remove = document.createElement("button");
                remove.type = "button";
                remove.textContent = "×";
                remove.setAttribute("aria-label", selection + "を解除");
                remove.addEventListener("click", () => {
                    box.checked = false;
                    showSummary();
                });
                item.append(" ", remove);
            }
            summary.append(item);
        }
    }

    conditions.closest("form").addEventListener("change", showSummary);
    document.getElementById("clearRecruitConditions").addEventListener("click", () => {
        for (const box of boxes) box.checked = false;
        gender.value = "all";
        verification.checked = false;
        region.value = city.value = "";
        region.dispatchEvent(new Event("change"));
        showSummary();
    });
    preview.hidden = false;
    showSummary();
})();
