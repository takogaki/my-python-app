(() => {
    const controls = document.querySelectorAll("select[data-municipalities]");
    if (!controls.length) return;
    fetch(controls[0].dataset.municipalities, {credentials: "omit"})
        .then(response => {
            if (!response.ok) throw new Error("Unavailable");
            return response.json();
        })
        .then(areas => {
            for (const control of controls) {
                const prefecture = control.form.elements[control.dataset.prefecture];
                function update(selected) {
                    control.replaceChildren(new Option("指定なし", ""));
                    for (const [code, [region, label]] of Object.entries(areas)) {
                        if (region === prefecture.value) control.add(new Option(label, code, false, code === selected));
                    }
                }
                update(control.dataset.selected);
                prefecture.addEventListener("change", () => update(""));
            }
        })
        .catch(() => {
            for (const control of controls) {
                control.options[0].textContent = "市区町村を読み込めません";
            }
        });
})();

const residencePanel = document.getElementById("recruit-residence");
if (residencePanel && window.location.hash === "#recruit-residence") residencePanel.open = true;
