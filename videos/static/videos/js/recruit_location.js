(() => {
    const show = document.getElementById("showRecruitMap");
    if (!show) return;

    const field = document.getElementById("place");
    const gps = document.getElementById("useRecruitGPS");
    const clear = document.getElementById("clearRecruitLocation");
    const confirm = document.getElementById("confirmRecruitLocation");
    const status = document.getElementById("recruitLocationStatus");
    const container = document.getElementById("recruitLocationMap");
    const latitude = document.getElementById("recruitLatitude");
    const longitude = document.getElementById("recruitLongitude");
    let map;
    let marker;
    let locationRequest = 0;

    function movePin(point) {
        if (marker) {
            marker.setLatLng(point);
        } else {
            marker = L.marker(point).addTo(map);
        }
        confirm.classList.add("is-visible");
        confirm.disabled = false;
    }

    function openMap(point, zoom) {
        if (!window.L) {
            status.textContent = "地図を読み込めません。集合場所は上の欄に手入力できます。";
            return false;
        }
        container.classList.add("is-visible");
        if (!map) {
            map = L.map(container).setView(point, zoom);
            const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
                maxZoom: 19,
                attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
                referrerPolicy: "strict-origin-when-cross-origin",
            }).addTo(map);
            tiles.on("tileerror", () => {
                status.textContent = "地図を表示できません。集合場所は上の欄に手入力できます。";
            });
            map.on("click", (event) => {
                locationRequest++;
                movePin(event.latlng);
            });
        }
        map.invalidateSize();
        map.setView(point, zoom);
        return true;
    }

    show.addEventListener("click", () => {
        const savedPoint = latitude.value && longitude.value && [Number(latitude.value), Number(longitude.value)];
        if (openMap(savedPoint || [36.2, 138.25], savedPoint ? 15 : 5) && savedPoint) {
            movePin(savedPoint);
        }
    });

    gps.addEventListener("click", () => {
        if (!navigator.geolocation) {
            status.textContent = "現在地を取得できません。住所を手入力するか、地図から選択してください。";
            return;
        }
        const requestId = ++locationRequest;
        status.textContent = "現在地を取得しています…";
        navigator.geolocation.getCurrentPosition(({ coords }) => {
            if (requestId !== locationRequest) return;
            const point = [coords.latitude, coords.longitude];
            if (openMap(point, 16)) {
                movePin(point);
                status.textContent = "地図上の地点を確認して確定してください。";
            }
        }, () => {
            if (requestId !== locationRequest) return;
            status.textContent = "現在地を取得できません。住所を手入力するか、地図から選択してください。";
        }, { timeout: 10000 });
    });

    confirm.addEventListener("click", () => {
        const point = marker.getLatLng().wrap();
        latitude.value = point.lat.toFixed(6);
        longitude.value = point.lng.toFixed(6);
        confirm.disabled = true;
        status.textContent = "地図の地点を設定しました。";
    });

    clear.addEventListener("click", () => {
        locationRequest++;
        field.value = latitude.value = longitude.value = "";
        if (marker) marker.remove();
        marker = null;
        confirm.disabled = true;
        status.textContent = "集合場所を消去しました。";
    });
})();
