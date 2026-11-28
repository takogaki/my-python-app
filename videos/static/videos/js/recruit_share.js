(() => {
    const actions = document.getElementById("recruit-share-actions");
    if (!actions) return;
    const url = new URL(window.location.pathname, window.location.origin).href;
    const status = actions.querySelector("[role=status]");
    const copy = actions.querySelector("[data-copy]");
    const share = actions.querySelector("[data-share]");
    if (navigator.clipboard?.writeText) {
        copy.hidden = false;
        copy.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(url);
                status.textContent = "共有URLをコピーしました。";
            } catch {
                status.textContent = "ブラウザーのアドレス欄からURLをコピーできます。";
            }
        });
    }
    if (navigator.share) {
        share.hidden = false;
        share.addEventListener("click", async () => {
            try {
                await navigator.share({title: "SPIRYTUSの募集", url});
            } catch (error) {
                if (error.name !== "AbortError") status.textContent = "共有URLをコピーして送れます。";
            }
        });
    }
})();
