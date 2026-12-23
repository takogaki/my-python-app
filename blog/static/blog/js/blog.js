"use strict";

document.querySelectorAll("[data-title-counter]").forEach((field) => {
    const count = document.getElementById(field.dataset.titleCounter);
    if (!count) return;
    const limit = field.maxLength;
    field.removeAttribute("maxlength");
    const update = () => {
        const length = Array.from(field.value.trim()).length;
        count.textContent = `${length} / ${limit} 文字`;
        field.setCustomValidity(length > limit ? `タイトルは${limit}文字以内で入力してください。` : "");
    };
    field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), count.id].filter(Boolean).join(" "));
    field.addEventListener("input", update);
    count.hidden = false;
    update();
});

const composer = document.getElementById("comment-composer");
const mediaDialog = document.getElementById("blog-media-dialog");
let replyTrigger;

function setReply(trigger) {
    const target = composer.elements.namedItem("parent_id");
    const body = composer.elements.namedItem("body");
    const context = composer.querySelector(".reply-context");
    target.value = trigger?.dataset.replyId || "";
    context.hidden = !trigger;
    context.querySelector("[data-reply-label]").textContent = trigger
        ? `@${trigger.dataset.replyName} に返信中` : "";
    composer.querySelector("[data-comment-submit]").textContent = trigger
        ? "返信する" : "コメントを投稿";
    if (trigger) {
        replyTrigger = trigger;
        body.focus({ preventScroll: true });
        composer.scrollIntoView({ block: "center" });
    } else {
        (replyTrigger || body).focus();
        replyTrigger = null;
    }
}

const postLikes = Array.from(document.querySelectorAll("[data-post-like-id]"));
const likeVersions = new WeakMap();
let refreshingLikes = false;

function showLike(button, data) {
    button.querySelector("[data-like-count]").textContent = data.count;
    button.setAttribute("aria-pressed", String(data.liked));
}

async function refreshPostLikes() {
    if (refreshingLikes || document.hidden || !postLikes.length) return;
    const url = new URL(postLikes[0].dataset.countsUrl, location.origin);
    const pending = postLikes.filter(button => !button.disabled).map(button => {
        url.searchParams.append("id", button.dataset.postLikeId);
        return [button, likeVersions.get(button)];
    });
    if (!pending.length) return;
    refreshingLikes = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
        const response = await fetch(url, {cache: "no-store", signal: controller.signal});
        if (!response.ok) return;
        const rows = await response.json();
        for (const [button, version] of pending) {
            const row = rows[button.dataset.postLikeId];
            // A newer click takes precedence over this background response.
            if (row && !button.disabled && version === likeVersions.get(button)) {
                showLike(button, row);
            }
        }
    } catch {
        // Keep the last confirmed total until the next refresh.
    } finally {
        clearTimeout(timeout);
        refreshingLikes = false;
    }
}

if (postLikes.length) {
    document.addEventListener("visibilitychange", refreshPostLikes);
    window.addEventListener("pageshow", event => {
        if (event.persisted) refreshPostLikes();
    });
    window.setInterval(refreshPostLikes, 15000);
}

async function setLike(button) {
    if (button.disabled) return;
    likeVersions.set(button, (likeVersions.get(button) || 0) + 1);
    const desired = button.getAttribute("aria-pressed") !== "true";
    const feedback = button.closest(".post-card, .comment-item").querySelector(".post-feedback");
    button.disabled = true;
    try {
        const response = await fetch(button.dataset.likeUrl, {
            method: "POST",
            body: new URLSearchParams({ liked: String(desired) }),
            headers: { "X-CSRFToken": document.querySelector("[name=csrfmiddlewaretoken]").value },
        });
        if (response.status === 401) {
            const data = await response.json();
            const login = new URL(data.login_url, window.location.origin);
            login.searchParams.set("next", window.location.pathname + window.location.search);
            window.location.assign(login);
            return;
        }
        if (response.status === 429 || response.status === 503) {
            feedback.textContent = (await response.json()).error;
            return;
        }
        if (!response.ok) throw new Error("Like request failed");
        const data = await response.json();
        showLike(button, data);
        feedback.textContent = data.liked ? "いいねしました。" : "いいねを取り消しました。";
    } catch {
        feedback.textContent = "いいねできませんでした。もう一度お試しください。";
    } finally {
        button.disabled = false;
    }
}

async function sharePost(button) {
    const url = new URL(button.dataset.shareUrl, window.location.href).href;
    const card = button.closest(".post-card");
    const feedback = card.querySelector(".post-feedback");
    try {
        if (navigator.share) {
            await navigator.share({ title: card.querySelector(".post-title").textContent.trim(), url });
            return;
        }
        await navigator.clipboard.writeText(url);
        feedback.textContent = "投稿リンクをコピーしました。";
    } catch (error) {
        if (error.name === "AbortError") return;
        let input = card.querySelector(".share-link");
        if (!input) {
            input = document.createElement("input");
            input.className = "share-link";
            input.readOnly = true;
            input.setAttribute("aria-label", "共有する投稿リンク");
            feedback.after(input);
        }
        input.value = url;
        feedback.textContent = "投稿リンクを選択しました。";
        input.select();
    }
}

function setupGallery(gallery) {
    const controls = gallery.querySelector(".gallery-controls");
    if (!controls) return;
    const track = gallery.querySelector("[data-gallery-track]");
    const slides = [...track.children];
    const previous = controls.querySelector('[data-gallery-step="-1"]');
    const next = controls.querySelector('[data-gallery-step="1"]');
    const counter = controls.querySelector("[data-gallery-index]");
    const currentIndex = () => Math.min(slides.length - 1, Math.round(track.scrollLeft / track.clientWidth) || 0);
    function updateControls() {
        const index = currentIndex();
        counter.textContent = index + 1;
        previous.disabled = index === 0;
        next.disabled = index >= slides.length - 1;
        const height = slides[index]?.offsetHeight;
        if (height) track.style.setProperty("--gallery-height", `${height}px`);

    }
    controls.addEventListener("click", (event) => {
        const step = Number(event.target.closest("[data-gallery-step]")?.dataset.galleryStep);
        if (step) {
            track.scrollLeft = (currentIndex() + step) * track.clientWidth;
            updateControls();
        }
    });
    track.addEventListener("scroll", updateControls, { passive: true });
    const resize = new ResizeObserver(updateControls);
    slides.forEach((slide) => resize.observe(slide));
    controls.hidden = false;
    updateControls();
}

function revealComment() {
    const match = /^#comment-(\d+)$/.exec(window.location.hash);
    const comment = match && document.getElementById(`comment-${match[1]}`);
    if (!comment) return;
    for (let ancestor = comment.parentElement; ancestor; ancestor = ancestor.parentElement) {
        if (ancestor.tagName === "DETAILS") ancestor.open = true;
    }
    comment.scrollIntoView({ block: "start" });
}

document.querySelectorAll("img[data-image-original]").forEach((image) => {
    const fallback = () => {
        image.removeAttribute("srcset");
        image.removeAttribute("sizes");
        image.src = image.dataset.imageOriginal;
    };
    if (image.complete && image.naturalWidth === 0) fallback();
    else image.addEventListener("error", fallback, { once: true });
});
document.querySelectorAll("[data-gallery]").forEach(setupGallery);
document.querySelectorAll("[data-share-url]").forEach((button) => { button.hidden = false; });
window.addEventListener("hashchange", revealComment);
revealComment();

document.addEventListener("click", (event) => {
    const element = event.target;
    const menu = element.closest(".blog-menu");
    document.querySelectorAll(".blog-menu[open]").forEach((openMenu) => {
        if (openMenu !== menu) openMenu.open = false;
    });

    const reply = element.closest("[data-reply-id]");
    const cancel = element.closest("[data-cancel-reply]");
    if ((reply || cancel) && composer) {
        event.preventDefault();
        setReply(reply);
        return;
    }

    const like = element.closest("[data-like-url]");
    if (like) void setLike(like);
    const share = element.closest("[data-share-url]");
    if (share) void sharePost(share);

    const media = element.closest("[data-media-zoom]");
    if (media && mediaDialog?.showModal && !event.metaKey && !event.ctrlKey && !event.shiftKey) {
        event.preventDefault();
        const image = mediaDialog.querySelector("img");
        image.src = media.href;
        image.alt = media.querySelector("img").alt;
        mediaDialog.showModal();
    }
});

document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const openMenu = event.target.closest?.(".blog-menu[open]");
    if (openMenu) {
        openMenu.open = false;
        openMenu.querySelector("summary").focus();
    }
});

mediaDialog?.querySelector("button").addEventListener("click", () => mediaDialog.close());
mediaDialog?.addEventListener("click", (event) => {
    if (event.target === mediaDialog) mediaDialog.close();
});
mediaDialog?.addEventListener("close", () => mediaDialog.querySelector("img").removeAttribute("src"));

const postComposer = document.querySelector("[data-post-composer]");
if (postComposer) {
    const input = postComposer.elements.namedItem("images");
    const list = postComposer.querySelector("[data-attachment-list]");
    const status = postComposer.querySelector("[data-attachment-status]");

    function renderAttachments() {
        const files = [...input.files];
        list.replaceChildren();
        list.hidden = files.length === 0;
        status.textContent = files.length ? `画像を${files.length}枚選択しました。` : "";

        files.forEach((file, index) => {
            const item = document.createElement("li");
            const name = document.createElement("span");
            name.textContent = file.name;
            item.append(name);

            if (["image/jpeg", "image/png", "image/webp"].includes(file.type) && file.size <= 10 * 1024 * 1024 && index < 10) {
                const thumbnail = document.createElement("img");
                thumbnail.alt = "";
                const reader = new FileReader();
                reader.addEventListener("load", () => { thumbnail.src = reader.result; });
                reader.readAsDataURL(file);
                item.prepend(thumbnail);
            }

            if (typeof DataTransfer === "function") {
                const remove = document.createElement("button");
                remove.type = "button";
                remove.className = "blog-button";
                remove.textContent = "削除";
                remove.setAttribute("aria-label", `${file.name} を削除`);
                remove.addEventListener("click", () => {
                    const remaining = new DataTransfer();
                    files.forEach((other, position) => {
                        if (position !== index) remaining.items.add(other);
                    });
                    input.files = remaining.files;
                    renderAttachments();
                    (list.querySelectorAll("button")[Math.min(index, remaining.files.length - 1)] || input).focus();
                    if (remaining.files.length === 0) status.textContent = "添付画像を削除しました。";
                });
                item.append(remove);
            }
            list.append(item);
        });
    }

    input.addEventListener("change", renderAttachments);
    renderAttachments();
}
