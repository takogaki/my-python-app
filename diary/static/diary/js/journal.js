(() => {
    const root = document.querySelector(".journal");
    const back = root.querySelector(".return");
    back?.addEventListener("click", event => {
        if (history.length > 1) {
            event.preventDefault();
            history.back();
        }
    });
    root.querySelectorAll("img.scene").forEach(image => {
        image.onerror = () => image.remove();
        if (image.complete && !image.naturalWidth) image.remove();
    });
    root.querySelectorAll("img[data-fallback]").forEach(image => {
        const fallback = () => {
            image.onerror = null;
            image.src = image.dataset.fallback;
        };
        image.onerror = fallback;
        if (image.complete && !image.naturalWidth) fallback();
    });
    const form = root.querySelector("form");
    if (!form) return;

    const file = form.elements.picture;
    const preview = root.querySelector("#preview");
    const cancel = root.querySelector("#cancel-photo");
    const publish = root.querySelector("#publish");
    const update = () => {
        for (const counter of form.querySelectorAll("output")) {
            const field = document.getElementById(counter.htmlFor.item(0));
            counter.value = field.value.length + " / " + field.maxLength;
        }
        publish.textContent = form.elements.is_public.value === "1"
            ? "公開して投稿する" : "自分だけに保存する";
    };
    let reader;
    function showPhoto() {
        reader?.abort();
        preview.hidden = true;
        preview.removeAttribute("src");
        const photo = file.files[0];
        cancel.hidden = !photo;
        if (!photo) return;
        // The shared CSP allows data: images but does not allow blob: URLs.
        reader = new FileReader();
        reader.onload = event => {
            preview.src = event.target.result;
            preview.hidden = false;
        };
        reader.readAsDataURL(photo);
    }
    file.addEventListener("change", showPhoto);
    cancel.onclick = () => {
        file.value = "";
        showPhoto();
        file.focus();
    };
    form.addEventListener("input", update);
    form.addEventListener("submit", event => {
        if (publish.disabled) return event.preventDefault();
        publish.disabled = true;
        publish.textContent = "保存中…";
    });
    window.addEventListener("pageshow", () => {
        publish.disabled = false;
        showPhoto();
        update();
    });
    update();
})();
