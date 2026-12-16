(() => {
    const form = document.querySelector(".recruit-create-form");
    if (!form) return;

    const examples = {
        drink: "例：今日、一緒に飲みに行きませんか？",
        food: "例：焼肉を食べに行ける人募集！",
        karaoke: "例：カラオケに行きませんか？",
        cafe: "例：土曜日にカフェで話しませんか？",
        sports: "例：週末に一緒にバドミントンしませんか？",
        game: "例：一緒にゲームで遊びませんか？",
        drive: "例：週末のドライブ仲間募集",
        study: "例：一緒に資格の勉強をしませんか？",
    };
    function updateTitleExample() {
        const category = form.querySelector('[name="category"]:checked')?.value;
        form.elements.title.placeholder = examples[category] || "例：週末のイベントに一緒に行きませんか？";
    }
    form.addEventListener("change", (event) => {
        if (event.target.name === "category") updateTitleExample();
    });
    updateTitleExample();

    const invalid = document.getElementById("recruitInvalidFields");
    if (invalid) {
        for (const name of JSON.parse(invalid.textContent)) {
            for (const input of form.querySelectorAll(`[name="${CSS.escape(name)}"]`)) {
                input.setAttribute("aria-invalid", "true");
                let group = input.closest("details");
                while (group) {
                    group.open = true;
                    group = group.parentElement.closest("details");
                }
            }
        }
    }

    const {max_people: people, image} = form.elements;

    for (const button of form.querySelectorAll("[data-people-step]")) {
        button.hidden = false;
        button.addEventListener("click", () => {
            if (people.value === "") people.value = "2";
            if (button.dataset.peopleStep === "1") people.stepUp();
            else people.stepDown();
            people.dispatchEvent(new Event("input", {bubbles: true}));
        });
    }

    const photo = document.getElementById("recruit-photo-preview");
    const thumbnail = document.getElementById("recruit-photo-preview-image");
    const photoStatus = document.getElementById("recruit-photo-status");
    let photoVersion = 0;
    function refreshPhoto() {
        const version = ++photoVersion;
        thumbnail.removeAttribute("src");
        photo.hidden = true;
        const selected = image.files[0];
        photoStatus.textContent = "画像を1枚選べます（10 MBまで）。";
        if (!selected) return;
        if (!selected.type.startsWith("image/") || selected.size > 10 * 1024 * 1024) {
            photoStatus.textContent = "10 MB以下の画像を選択してください。";
            image.value = "";
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            if (version !== photoVersion) return;
            thumbnail.src = reader.result;
            photo.hidden = false;
            photoStatus.textContent = selected.name;
        };
        reader.onerror = () => {
            if (version === photoVersion) photoStatus.textContent = "画像を読み込めませんでした。";
        };
        reader.readAsDataURL(selected);
    }
    document.getElementById("recruit-photo-remove").addEventListener("click", () => {
        image.value = "";
        image.dispatchEvent(new Event("change", {bubbles: true}));
        image.focus();
    });
    image.addEventListener("change", refreshPhoto);

    const status = document.getElementById("recruit-submit-status");
    let submitting = false;
    form.addEventListener("submit", (event) => {
        if (submitting) {
            event.preventDefault();
            return;
        }
        submitting = true;
        status.hidden = false;
        status.textContent = event.submitter?.value === "draft" ? "下書きを保存中…" :
            image.files.length ? "画像を送信し、募集を公開中…" : "募集を公開中…";
    });
    window.addEventListener("pageshow", () => {
        submitting = false;
        status.hidden = true;
        refreshPhoto();
    });
})();
