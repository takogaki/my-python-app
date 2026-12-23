/* ==================================================
🧠 Feed共通参照
================================================== */

let feed = null;
let fullscreenImage = null;
let fullscreenPlaceholder = null;


document.addEventListener("DOMContentLoaded", () => {

    /* =========================
    🧠 状態管理
    ========================= */
    let currentIndex = 0;
    let currentPostId = null;
    let isCommentOpen = false;
    let isLocked = false;

    feed = document.querySelector(".video-feed");

    if (!feed) return;
    if (feed.dataset.focusPost) {
        window.addEventListener("load", () => {
            document.getElementById(`post-${feed.dataset.focusPost}`)?.scrollIntoView();
        });
    }
    const modal = document.getElementById("commentModal");
    const commentList = document.querySelector(".comment-list");

    /* =========================
    🧼 CSRF
    ========================= */
    function getCSRFToken() {
        return document.cookie
            .split("; ")
            .find(r => r.startsWith("csrftoken"))
            ?.split("=")[1];
    }

    /* =========================
    🎯 投稿取得ヘルパー
    ========================= */
    function getCard(el) {
        return el.closest(".video-card");
    }

    function getPostId(card) {
        return card.querySelector(".like-btn")?.dataset.id;
    }

    /* =========================
    ❤️ いいね（イベント委譲）
    ========================= */
    document.addEventListener("click", async (e) => {

        const btn = e.target.closest(".like-btn");
        if (!btn) return;

        e.stopPropagation();

        if (btn.disabled) return;
        const card = getCard(btn);
        const desired = btn.dataset.liked === "1" ? "0" : "1";
        const url = `/videos/like/${btn.dataset.id}/`;
        const status = document.getElementById("feedLikeStatus");
        btn.disabled = true;
        if (status) status.hidden = true;

        function renderLike(data) {
            btn.querySelector(".count").textContent = data.count;
            btn.classList.toggle("liked", data.liked);
            btn.dataset.liked = data.liked ? "1" : "0";
            btn.setAttribute("aria-pressed", String(data.liked));
        }

        try {
            const res = await fetch(url, {
                method: "POST",
                headers: {"X-CSRFToken": getCSRFToken()},
                body: new URLSearchParams({liked: desired}),
            });
            if (res.status === 401) {
                window.location.href = (await res.json()).login_url;
                return;
            }
            if (!res.ok) throw new Error("Like request failed");
            const data = await res.json();
            renderLike(data);
            if (data.liked && !data.already_liked) spawnHearts(card);
        } catch {
            try {
                const current = await fetch(url, {cache: "no-store"});
                if (current.ok) renderLike(await current.json());
            } catch {
                // Keep the last confirmed state while offline.
            }
            if (status) {
                status.textContent = "いいねの更新を確認できませんでした。再度お試しください。";
                status.hidden = false;
            }
        } finally {
            btn.disabled = false;
        }
    });

    /* =========================
    💬 コメントモーダル開く
    ========================= */
    document.addEventListener("click", (e) => {

        const btn = e.target.closest(".comment-btn");
        if (!btn) return;

        e.stopPropagation();

        const card = getCard(btn);

        currentPostId = getPostId(card);
        isCommentOpen = true;

        modal.classList.add("show");

        loadComments(currentPostId);

        setTimeout(() => {
            document.getElementById("commentText")?.focus();
        }, 100);
    });

    function commentHttpUrl(value) {
        if (typeof value !== "string" || !value.trim()) return null;

        try {
            const url = new URL(value, window.location.href);
            return url.protocol === "https:" || url.protocol === "http:" ? url : null;
        } catch {
            return null;
        }
    }

    function createCommentElement(comment) {
        const element = document.createElement("div");
        element.className = "comment";

        const profile = document.createElement("a");
        profile.className = "comment-user";
        const profileUrl = commentHttpUrl(comment.profile_url);
        if (profileUrl?.origin === window.location.origin) {
            profile.href = profileUrl.href;
        }

        const avatar = document.createElement("img");
        avatar.className = "comment-avatar";
        avatar.alt = "";
        const avatarUrl = commentHttpUrl(comment.icon);
        if (avatarUrl) {
            avatar.src = avatarUrl.href;
        }

        const username = document.createElement("b");
        username.textContent = comment.user;

        const body = document.createElement("p");
        body.textContent = comment.text;

        profile.append(avatar, username);
        element.append(profile, body);
        return element;
    }

    /* =========================
    💬 コメント取得
    ========================= */
    async function loadComments(postId) {

        if (!postId) return;

        const res = await fetch(`/videos/comments/${postId}/`);
        const data = await res.json();

        commentList.replaceChildren(...data.comments.map(createCommentElement));
    }

    /* =========================
    💬 コメント送信（安定版）
    ========================= */
    document.addEventListener("click", (e) => {

        if (!e.target.closest("#sendComment")) return;

        sendComment();
    });

    async function sendComment() {

        const input = document.getElementById("commentText");
        const text = input.value.trim();

        if (!text || !currentPostId) return;

        try {
            const res = await fetch(`/videos/comment/add/${currentPostId}/`, {
                method: "POST",
                headers: {
                    "X-CSRFToken": getCSRFToken(),
                    "Content-Type": "application/x-www-form-urlencoded"
                },
                body: new URLSearchParams({text, reward_nonce: window.crypto?.randomUUID?.() || ""})
            });

            const data = await res.json();

            if (!res.ok) {
                alert(data.error || "コメントを送信できませんでした");
                return;
            }
            commentList.prepend(createCommentElement(data));

            input.value = "";

            const card = document.querySelector(
                `.like-btn[data-id="${currentPostId}"]`
            )?.closest(".video-card");

            if (card) {
                card.querySelector(".comment-btn .count").textContent = data.count;
            }

        } catch (err) {
            console.error("comment error", err);
        }
    }

    /* =========================
    💥 ハート演出
    ========================= */
    function spawnHearts(card) {

        const likeBtn = card.querySelector(".like-btn");
        const rect = likeBtn.getBoundingClientRect();
        const cardRect = card.getBoundingClientRect();

        const baseX = rect.left - cardRect.left + rect.width / 2;
        const baseY = rect.top - cardRect.top;

        for (let i = 0; i < 6; i++) {

            const heart = document.createElement("div");
            heart.className = "heart-pop";
            heart.textContent = "❤️";

            heart.style.left = baseX + (Math.random() * 20 - 10) + "px";
            heart.style.top = baseY + "px";

            card.appendChild(heart);

            setTimeout(() => heart.remove(), 800);
        }
    }

    /* =========================
    💬 モーダル閉じる
    ========================= */
    modal?.addEventListener("click", (e) => {
        if (!e.target.closest(".comment-box")) {
            modal.classList.remove("show");
            isCommentOpen = false;
        }
    });

    /* =========================
    🖱️ Feedカードクリック
    ========================= */

    document.addEventListener("click", (e) => {

        const card = e.target.closest(".video-card");

        if (!card) return;


        /* =========================
        クリックしてもカード遷移させないもの
        ========================= */

        if (
            e.target.closest(".action-btn") ||
            e.target.closest(".more-btn") ||
            e.target.closest(".comment-user") ||
            e.target.closest(".recruit-image-clickable") ||
            e.target.closest(".recruit-image-modal") ||
            e.target.closest(".feed-post-image")
        ) {
            return;
        }


    /* =========================
       カードURLへ移動
    ========================= */

    const url = card.dataset.url;

    if (url) {
        location.href = url;
    }

});

    document.addEventListener("click", (e) => {

        const btn = e.target.closest(".more-btn");
        if (!btn) return;

        e.stopPropagation();

        const caption = btn.closest(".caption");
        const text = caption.querySelector(".caption-text");

        text.classList.toggle("open");

        btn.textContent = text.classList.contains("open")
            ? "閉じる"
            : "…もっと見る";
    });

    /* =========================
    📷 募集写真 拡大表示
    ========================= */

    const recruitImageModal = document.getElementById("recruitImageModal");
    const recruitImageModalImage = document.getElementById("recruitImageModalImage");
    const recruitImageClose = document.getElementById("recruitImageClose");


    document.addEventListener("click", (e) => {

        const image = e.target.closest(".recruit-image-clickable");

        if (!image) return;

        e.preventDefault();
        e.stopPropagation();

        if (!recruitImageModal || !recruitImageModalImage) {
            return;
        }

        recruitImageModalImage.src = image.src;
        recruitImageModalImage.alt = image.alt || "";

        recruitImageModal.classList.add("show");

        feed.style.overflowY = "hidden";
    });


    function closeRecruitImageModal() {

        if (!recruitImageModal) return;

        recruitImageModal.classList.remove("show");

        if (recruitImageModalImage) {
            recruitImageModalImage.src = "";
        }

        feed.style.overflowY = "scroll";
    }


    recruitImageClose?.addEventListener("click", (e) => {

        e.preventDefault();
        e.stopPropagation();

        closeRecruitImageModal();

    });


    recruitImageModal?.addEventListener("click", (e) => {

        if (e.target === recruitImageModal) {
            closeRecruitImageModal();
        }

    });


    document.addEventListener("keydown", (e) => {

        if (e.key === "Escape") {
            closeRecruitImageModal();
        }

    });


    /* ❌ 閉じる */

    function closeRecruitImageModal() {

        if (!recruitImageModal) return;

        recruitImageModal.classList.remove("show");

        if (recruitImageModalImage) {
            recruitImageModalImage.src = "";
        }

        /*
        * Feedのスクロールを戻す
        */
        feed.style.overflowY = "scroll";

    }


    /* × ボタン */

    recruitImageClose?.addEventListener("click", (e) => {

        e.preventDefault();
        e.stopPropagation();

        closeRecruitImageModal();

    });


    /* 背景クリック */

    recruitImageModal?.addEventListener("click", (e) => {

        if (e.target === recruitImageModal) {
            closeRecruitImageModal();
        }

    });


    /* ESCキー */

    document.addEventListener("keydown", (e) => {

        if (e.key === "Escape") {
            closeRecruitImageModal();
        }

    });

    /* =========================
    🎬 動画制御（完全安定版）
    ========================= */
    const root = document.getElementById("tiktok-root");
    const footer = document.querySelector(".feed-footer");
    const footerButton = footer?.querySelector(".fab");
    function measureViewport() {
        if (!root) return;
        if (footer) {
            const bounds = footer.getBoundingClientRect();
            const top = Math.min(bounds.top, footerButton?.getBoundingClientRect().top ?? bounds.top);
            root.style.setProperty("--feed-footer-size", `${bounds.bottom - top}px`);
        }
        const viewport = window.visualViewport;
        const covered = viewport ? window.innerHeight - viewport.height - viewport.offsetTop : 0;
        root.style.setProperty("--feed-keyboard-inset", `${Math.max(0, covered)}px`);
    }
    measureViewport();
    if (footer && typeof ResizeObserver !== "undefined") new ResizeObserver(measureViewport).observe(footer);
    window.addEventListener("resize", measureViewport);
    window.visualViewport?.addEventListener("resize", measureViewport);
    window.visualViewport?.addEventListener("scroll", measureViewport);
    const resumeVideos = new WeakSet();
    const observer = new IntersectionObserver((entries) => {
        for (const entry of entries) {
            const video = entry.target.querySelector("video");
            if (entry.intersectionRatio < 0.6) {
                if (video && !video.paused) {
                    resumeVideos.add(video);
                    video.pause();
                }
                continue;
            }

            if (video && (resumeVideos.delete(video) || !video.currentTime)) {
                video.play().catch(() => {});
            }
            for (const neighbor of [entry.target.previousElementSibling, entry.target.nextElementSibling]) {
                const adjacentVideo = neighbor?.querySelector("video");
                if (adjacentVideo) adjacentVideo.preload = "auto";
            }
        }
    }, { root: feed, threshold: 0.6 });

    feed.querySelectorAll(".video-card").forEach(card => observer.observe(card));

});



/* ==================================================
📷 Feed投稿画像 全画面表示
================================================== */


/* =========================
画像を開く
========================= */

document.addEventListener("click", (event) => {

    const image =
        event.target.closest(".feed-post-image");

    if (!image) return;


    event.preventDefault();
    event.stopPropagation();


    /* =========================
       すでに全画面なら閉じる
    ========================= */

    if (fullscreenImage) {

        closeFullscreenImage();

        return;
    }


    /* =========================
       元の位置を保存
    ========================= */

    fullscreenPlaceholder =
        document.createComment(
            "feed-image-placeholder"
        );


    image.parentNode.insertBefore(
        fullscreenPlaceholder,
        image
    );


    /* =========================
       全画面用にbodyへ移動
    ========================= */

    fullscreenImage = image;

    document.body.appendChild(
        fullscreenImage
    );


    /* =========================
       全画面クラス
    ========================= */

    fullscreenImage.classList.add(
        "image-fullscreen"
    );


    /* =========================
       Feedスクロール停止
    ========================= */

    if (feed) {

        feed.style.overflowY = "hidden";
        feed.style.overflowX = "hidden";

    }

});


/* =========================
画像を閉じる
========================= */

function closeFullscreenImage() {

    if (!fullscreenImage) {
        return;
    }


    /* =========================
       全画面クラス解除
    ========================= */

    fullscreenImage.classList.remove(
        "image-fullscreen"
    );


    /* =========================
       元の場所へ戻す
    ========================= */

    if (
        fullscreenPlaceholder &&
        fullscreenPlaceholder.parentNode
    ) {

        fullscreenPlaceholder.parentNode.insertBefore(
            fullscreenImage,
            fullscreenPlaceholder.nextSibling
        );

        fullscreenPlaceholder.remove();

    }


    /* =========================
       状態リセット
    ========================= */

    fullscreenImage = null;
    fullscreenPlaceholder = null;


    /* =========================
       Feedスクロール復活
    ========================= */

    if (feed) {

        feed.style.overflowY = "scroll";
        feed.style.overflowX = "hidden";

    }

}


/* =========================
ESCで閉じる
========================= */

document.addEventListener("keydown", (event) => {

    if (event.key === "Escape") {

        closeFullscreenImage();

    }

});

/* ==================================================
📷 Feed複数画像スライダー
================================================== */

document.addEventListener("DOMContentLoaded", () => {

    const sliders =
        document.querySelectorAll(".feed-image-slider");

    sliders.forEach(slider => {

        const track =
            slider.querySelector(".feed-image-track");

        const slides =
            slider.querySelectorAll(".feed-image-slide");

        const prev =
            slider.querySelector(".feed-image-prev");

        const next =
            slider.querySelector(".feed-image-next");

        const dots =
            slider.querySelectorAll(".feed-image-dot");

        if (!track || slides.length <= 1) {
            return;
        }

        let currentIndex = 0;

        let startX = 0;
        let currentX = 0;
        let isDragging = false;


        /* =========================
        表示更新
        ========================= */

        function updateSlider() {

            track.style.transform =
                `translateX(-${currentIndex * 100}%)`;

            dots.forEach((dot, index) => {

                dot.classList.toggle(
                    "active",
                    index === currentIndex
                );

            });

        }


        /* =========================
        次へ
        ========================= */

        next?.addEventListener("click", (event) => {

            event.preventDefault();
            event.stopPropagation();

            if (currentIndex < slides.length - 1) {

                currentIndex++;

                updateSlider();

            }

        });


        /* =========================
        前へ
        ========================= */

        prev?.addEventListener("click", (event) => {

            event.preventDefault();
            event.stopPropagation();

            if (currentIndex > 0) {

                currentIndex--;

                updateSlider();

            }

        });


        /* =========================
        ドット
        ========================= */

        dots.forEach((dot, index) => {

            dot.addEventListener("click", (event) => {

                event.preventDefault();
                event.stopPropagation();

                currentIndex = index;

                updateSlider();

            });

        });


        /* =========================
        タッチ開始
        ========================= */

        slider.addEventListener(
            "touchstart",
            (event) => {

                startX =
                    event.touches[0].clientX;

                currentX = startX;

                isDragging = true;

            },
            { passive: true }
        );


        /* =========================
        タッチ移動
        ========================= */

        slider.addEventListener(
            "touchmove",
            (event) => {

                if (!isDragging) return;

                currentX =
                    event.touches[0].clientX;

            },
            { passive: true }
        );


        /* =========================
        タッチ終了
        ========================= */

        slider.addEventListener(
            "touchend",
            () => {

                if (!isDragging) return;

                isDragging = false;

                const diff =
                    currentX - startX;

                const threshold = 50;


                // 左へスワイプ
                if (
                    diff < -threshold &&
                    currentIndex < slides.length - 1
                ) {

                    currentIndex++;

                }

                // 右へスワイプ
                else if (
                    diff > threshold &&
                    currentIndex > 0
                ) {

                    currentIndex--;

                }

                updateSlider();

            }
        );


        /* =========================
        初期状態
        ========================= */

        updateSlider();

    });

});

(() => {
    const loading = document.getElementById("feedModeLoading");
    if (!loading) return;
    const feed = document.querySelector(".video-feed");
    function showLoading(show) {
        loading.hidden = !show;
        feed?.setAttribute("aria-busy", String(show));
    }
    for (const link of document.querySelectorAll(".recruit-filter-bar a, .feed-pagination a")) {
        link.addEventListener("click", (event) => {
            if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) showLoading(true);
        });
    }
    document.querySelector(".feed-search form")?.addEventListener("submit", () => showLoading(true));
    window.addEventListener("pageshow", (event) => {
        if (event.persisted) {
            showLoading(true);
            window.location.reload();
        } else {
            showLoading(false);
        }
    });
})();
