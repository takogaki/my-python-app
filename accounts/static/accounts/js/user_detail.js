const profilePage = document.querySelector(".public-profile");
if (profilePage) {
    window.addEventListener("pagehide", (event) => {
        if (event.persisted) profilePage.hidden = true;
    });
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) window.location.reload();
    });
}

const likeForm = document.getElementById("public-like-form");
if (likeForm) {
    const button = likeForm.querySelector("button");
    const label = likeForm.querySelector("[data-like-label]");
    const count = document.getElementById("public-like-count");
    const status = document.getElementById("public-like-status");

    likeForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        if (button.disabled) return;
        button.disabled = true;
        status.hidden = true;
        try {
            const response = await fetch(likeForm.action, {
                method: "POST",
                body: new FormData(likeForm),
                headers: {Accept: "application/json"},
            });
            if (!response.ok) throw new Error("LIKE request failed");
            const {status: result} = await response.json();
            if (result === "match") {
                window.location.assign(likeForm.dataset.matchUrl);
                return;
            }
            if (result !== "liked" && result !== "unliked") throw new Error("Unexpected LIKE state");
            const liked = result === "liked";
            button.setAttribute("aria-pressed", String(liked));
            label.textContent = liked ? "LIKE済み" : "LIKEする";
            count.textContent = Math.max(0, Number(count.textContent) + (liked ? 1 : -1));
            if (!liked && profilePage.querySelector(".public-profile-actions a")) window.location.reload();
        } catch {
            status.textContent = "LIKEを更新できませんでした。もう一度お試しください。";
            status.hidden = false;
        } finally {
            button.disabled = false;
        }
    });
}

const dialog = document.getElementById("public-profile-image");
if (profilePage && dialog) {
    const image = dialog.querySelector("img");
    const controls = dialog.querySelector(".public-dialog-controls");
    const position = controls.querySelector("[aria-live]");
    const postLink = dialog.querySelector("[data-dialog-post]");
    let images = [];
    let index = 0;
    let startX;

    function showImage(step = 0) {
        index = (index + step + images.length) % images.length;
        image.src = images[index].dataset.profileImage;
        position.textContent = `${index + 1} / ${images.length}`;
    }

    profilePage.addEventListener("click", (event) => {
        const trigger = event.target.closest("button[data-profile-image]");
        if (!trigger) return;
        const post = trigger.closest("[data-public-post]");
        images = post ? Array.from(post.querySelectorAll("[data-profile-image]")) : [trigger];
        const original = post?.querySelector("[data-original-post]");
        index = images.indexOf(trigger);
        controls.hidden = images.length < 2;
        postLink.hidden = !original;
        if (original) postLink.href = original.href;
        else postLink.removeAttribute("href");
        showImage();
        dialog.showModal();
    });

    controls.addEventListener("click", (event) => {
        const step = event.target.closest("[data-image-step]");
        if (step) showImage(Number(step.dataset.imageStep));
    });
    dialog.addEventListener("click", (event) => {
        if (event.target === dialog || event.target === image) dialog.close();
    });
    dialog.addEventListener("keydown", (event) => {
        if (images.length > 1 && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
            event.preventDefault();
            showImage(event.key === "ArrowLeft" ? -1 : 1);
        }
    });
    image.addEventListener("pointerdown", (event) => {
        if (event.pointerType === "touch") startX = event.clientX;
    });
    image.addEventListener("pointerup", (event) => {
        if (startX === undefined) return;
        const delta = event.clientX - startX;
        startX = undefined;
        if (images.length > 1 && Math.abs(delta) > 50) showImage(delta > 0 ? -1 : 1);
    });
    image.addEventListener("pointercancel", () => { startX = undefined; });
    dialog.addEventListener("close", () => image.removeAttribute("src"));
}
