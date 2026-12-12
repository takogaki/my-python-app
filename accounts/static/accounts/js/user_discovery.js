document.addEventListener("DOMContentLoaded", () => {
    const deck = document.querySelector(".people-discovery .swipe-container");
    if (!deck) return;

    const dialog = document.querySelector(".discovery-bio-dialog");
    const photo = dialog.querySelector(".discovery-bio-photo");
    const title = dialog.querySelector("#discovery-bio-title");
    const bio = dialog.querySelector(".discovery-bio-text");
    let bioTrigger;
    let gesture;
    let turning = false;

    function updateActiveCard() {
        for (const card of deck.children) {
            card.inert = card !== deck.firstElementChild;
        }
    }

    function turn(direction) {
        const card = deck.firstElementChild;
        if (turning || gesture || dialog.open || !card) return;

        turning = true;
        const animationClass = direction === "right" ? "swipe-right" : "swipe-left";
        deck.classList.add("is-turning");
        card.classList.add(animationClass);

        // Commit the DOM order and paint state together after the existing turn.
        window.setTimeout(() => {
            deck.appendChild(card);
            card.classList.remove(animationClass);
            deck.classList.remove("is-turning");
            updateActiveCard();
            turning = false;
        }, 400);
    }

    document.getElementById("nextBtn").addEventListener("click", () => turn("right"));
    document.getElementById("prevBtn").addEventListener("click", () => turn("left"));
    updateActiveCard();

    function finishGesture(shouldTurn) {
        if (!gesture) return;
        const { card, portrait, distance } = gesture;
        gesture = null;
        card.classList.remove("is-dragging");
        portrait.style.transform = "";
        if (shouldTurn && Math.abs(distance) > 120) {
            turn(distance > 0 ? "right" : "left");
        }
    }

    deck.addEventListener("touchstart", (event) => {
        if (event.touches.length !== 1) {
            finishGesture(false);
            return;
        }
        if (turning || dialog.open || !event.target.closest(".discovery-portrait")
            || event.target.closest("button")) return;

        const touch = event.touches[0];
        gesture = {
            card: deck.firstElementChild,
            portrait: event.target.closest(".discovery-portrait"),
            identifier: touch.identifier,
            origin: touch.clientX,
            distance: 0,
        };
    }, { passive: true });

    deck.addEventListener("touchmove", (event) => {
        if (!gesture) return;
        if (event.touches.length !== 1) {
            finishGesture(false);
            return;
        }
        const touch = event.touches[0];
        if (touch.identifier !== gesture.identifier) return;
        gesture.distance = touch.clientX - gesture.origin;
        if (Math.abs(gesture.distance) > 6 && event.cancelable) event.preventDefault();

        gesture.card.classList.add("is-dragging");
        gesture.portrait.style.transform = `translateX(${gesture.distance}px) rotate(${gesture.distance * 0.05}deg)`;
    }, { passive: false });

    deck.addEventListener("touchend", () => finishGesture(true));
    deck.addEventListener("touchcancel", () => finishGesture(false));

    deck.addEventListener("click", (event) => {
        if (turning || dialog.open) {
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        const trigger = event.target.closest(".discovery-bio-trigger");
        if (!trigger || !deck.firstElementChild.contains(trigger)) return;

        const card = deck.firstElementChild;
        const source = card.querySelector(".discovery-bio-source");
        photo.src = card.querySelector(".card-img").src;
        title.textContent = card.querySelector(".discovery-identity h2").textContent;
        bio.textContent = source.content.textContent;
        bioTrigger = trigger;
        document.body.classList.add("discovery-bio-open");
        dialog.showModal();
        bio.scrollTop = 0;
    }, { capture: true });

    function closeBio() {
        if (dialog.classList.contains("is-closing")) return;
        dialog.classList.add("is-closing");
        const animation = dialog.querySelector(".discovery-bio-panel").getAnimations()[0];
        const finish = () => dialog.close();
        if (animation) animation.finished.then(finish, finish);
        else finish();
    }

    dialog.querySelector(".discovery-bio-close").addEventListener("click", closeBio);
    dialog.addEventListener("cancel", (event) => {
        event.preventDefault();
        closeBio();
    });

    let backdropPressed = false;
    dialog.addEventListener("pointerdown", (event) => {
        backdropPressed = event.target === dialog;
    });
    dialog.addEventListener("click", (event) => {
        if (event.target === dialog && backdropPressed) closeBio();
    });
    dialog.addEventListener("close", () => {
        dialog.classList.remove("is-closing");
        document.body.classList.remove("discovery-bio-open");
        bioTrigger?.focus({ preventScroll: true });
    });
});
