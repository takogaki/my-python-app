"use strict";

(() => {
    const element = id => document.getElementById(id);
    const page = element("random-call");
    if (!page) return;

    const status = message => { element("call-status").textContent = message; };
    const notice = message => { element("media-notice").textContent = message; };
    const audio = element("remote-audio");
    const remoteVideo = element("remote-video");
    const localVideo = element("local-video");
    const csrf = page.querySelector("[name=csrfmiddlewaretoken]").value;
    let socket;
    let socketReady;
    let opening;
    let state = "idle";
    let waitSince = 0;
    let lastPong = 0;
    let requestVersion = 0;
    let microphone;
    let call;
    let lastCall;
    const seenCalls = new Set();
    let inbound = Promise.resolve();
    let mediaBusy = false;
    let recoveringWait = false;

    const format = seconds => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    const filterForm = element("call-filters");
    const fields = filterForm.elements;
    const idFields = ["jobs", "categories", "industries", "tags"];
    const valueFields = ["region", "drinking", "smoking", "profile_purpose"];
    const flagFields = ["same_job", "same_category", "same_industry", "shared_tags", "auto_relax", "share_job"];
    const relaxAfter = Number(page.dataset.relaxSeconds) * 1000;
    let searchingFilters;
    let searchId;
    let lastSearch = 0;
    let manualRelax = false;
    let relaxedSearch = false;

    function readFilters() {
        const result = {mode: fields.mode.value, gender: fields.gender.value, age: fields.age.value, purpose: fields.purpose.value};
        for (const name of idFields) result[name] = Array.from(fields[name].selectedOptions, option => Number(option.value));
        for (const name of valueFields) result[name] = Array.from(fields[name].selectedOptions, option => option.value);
        for (const name of flagFields) result[name] = !fields[name].disabled && fields[name].checked;
        return result;
    }

    function showFilters() {
        const filters = readFilters();
        const labels = [({M: "男性", F: "女性", O: "その他"})[filters.gender] || "性別指定なし"];
        for (const name of [...idFields, ...valueFields]) {
            for (const option of fields[name].selectedOptions) labels.push(option.textContent.trim());
        }
        for (const name of ["age", "purpose"]) {
            if (fields[name].value) labels.push(fields[name].selectedOptions[0].textContent);
        }
        for (const [name, label] of Object.entries({same_job: "同じ職業", same_category: "同じ職業カテゴリ", same_industry: "同じ業種", shared_tags: "共通の趣味"})) {
            if (filters[name]) labels.push(label);
        }
        fields.auto_relax.disabled = filters.mode !== "priority";
        element("filter-chips").replaceChildren(...(filters.mode === "random" ? ["完全ランダム"] : labels).map(label => {
            const chip = document.createElement("li");
            chip.textContent = label;
            return chip;
        }));
    }

    function findPartner() {
        if (!send({action: "find", filters: searchingFilters, relax: manualRelax, search_id: searchId})) return false;
        lastSearch = Date.now();
        return true;
    }

    function showRelaxOption() {
        const filters = searchingFilters;
        const canRelax = filters?.mode === "priority" && (["jobs", "categories", "tags"].some(name => filters[name].length) ||
            ["same_job", "same_category", "shared_tags"].some(name => filters[name]));
        element("filter-relax").hidden = !canRelax || filters.auto_relax || manualRelax ||
            relaxedSearch || !waitSince || Date.now() - waitSince < relaxAfter;
        element("filter-wait-status").textContent = relaxedSearch ? "職業・職業カテゴリ・趣味の条件を外して探しています。" : waitSince && Date.now() - waitSince >= relaxAfter
            ? "条件に合う相手を探しています。条件を変更するには、待機をキャンセルして選び直してください。" : "";
    }

    const saved = JSON.parse(element("saved-call-filters").textContent);
    if (saved.mode) fields.mode.value = saved.mode;
    if (["", "M", "F", "O"].includes(saved.gender)) fields.gender.value = saved.gender;
    for (const name of ["age", "purpose"]) if (saved[name]) fields[name].value = saved[name];
    for (const name of idFields) {
        for (const option of fields[name].options) option.selected = (saved[name] || []).includes(Number(option.value));
    }
    for (const name of valueFields) {
        for (const option of fields[name].options) option.selected = (saved[name] || []).includes(option.value);
    }
    for (const name of flagFields) fields[name].checked = !fields[name].disabled && saved[name] === true;
    const filterReview = element("filter-review");
    const reviewed = element("filter-reviewed");
    filterReview.hidden = ![...idFields, ...valueFields].some(name =>
        (saved[name] || []).length !== fields[name].selectedOptions.length
    ) && !["same_job", "same_category", "same_industry", "shared_tags", "share_job"].some(name =>
        saved[name] === true && fields[name].disabled
    );
    function updateFilterReview() {
        element("call-start").disabled = !filterReview.hidden && !reviewed.checked;
    }
    reviewed.addEventListener("change", updateFilterReview);
    updateFilterReview();
    showFilters();
    filterForm.onchange = showFilters;
    element("filter-relax").onclick = () => {
        manualRelax = true;
        findPartner();
        showRelaxOption();
    };
    element("filter-reset").onclick = async () => {
        try {
            const response = await fetch(page.dataset.resetUrl, {
                method: "POST", headers: {"X-CSRFToken": csrf}, cache: "no-store",
            });
            if (!response.ok) throw new Error();
            filterForm.reset();
            filterReview.hidden = true;
            updateFilterReview();
            showFilters();
            status("希望条件をリセットしました。");
        } catch {
            status("希望条件をリセットできませんでした。もう一度お試しください。");
        }
    };

    const diagnostics = [];
    const diagnostic = (event, data = {}) => {
        console.debug("random_call", event, data);
        const safe = Object.values(data).filter(value =>
            typeof value === "number" || (typeof value === "string" && /^[a-zA-Z_]{1,35}$/.test(value))
        );
        diagnostics.push([new Date().toISOString().slice(11, 19), event, ...safe].join(" "));
        if (diagnostics.length > 40) diagnostics.shift();
    };
    element("call-diagnostics").addEventListener("toggle", event => {
        if (event.target.open) element("call-diagnostics-text").textContent = diagnostics.join("\n") || "記録はありません。";
    });

    function screen(next, message = "") {
        state = next;
        for (const name of ["idle", "waiting", "active", "ended"]) {
            element(`call-${name}`).hidden = name !== next;
        }
        element("call-safety").hidden = !lastCall || !["active", "ended"].includes(next);
        status(message);
    }

    function send(data) {
        if (!socketReady || socket?.readyState !== WebSocket.OPEN) return false;
        socket.send(JSON.stringify(data));
        return true;
    }

    function signal(current, data) {
        if (call === current) send({action: "signal", call_id: current.id, data});
    }

    async function byCall(id, endpoint, body) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 10000);
        try {
            return await fetch(`${page.dataset.base}${id}/${endpoint}/`, {
                method: body ? "POST" : "GET",
                headers: body ? {"X-CSRFToken": csrf} : {},
                body,
                cache: "no-store",
                signal: controller.signal,
            });
        } finally {
            clearTimeout(timeout);
        }
    }

    function openSocket(resuming = null) {
        if (socketReady) return Promise.resolve();
        if (opening) return opening;
        let current;
        opening = new Promise((resolve, reject) => {
            const url = new URL("/ws/random-call/filtered/", location.href);
            url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
            if (resuming) url.search = "resume=1";
            current = new WebSocket(url);
            if (resuming) current.addEventListener("open", () => {
                if (call !== resuming) { current.close(); return; }
                current.send(JSON.stringify({action: "resume", call_id: resuming.id, token: resuming.resumeToken}));
            });
            socket = current;
            let closeMessage;
            const timer = setTimeout(() => current.close(), resuming ? 3500 : 8000);
            current.addEventListener("message", event => {
                if (socket !== current) return;
                const data = JSON.parse(event.data);
                if (resuming ? data.type === "resumed" && resuming.id === data.call_id : data.type === "connected") {
                    clearTimeout(timer);
                    socketReady = true;
                    lastPong = Date.now();
                    diagnostic(resuming ? "socket_resumed" : "socket_open");
                    resolve();
                    return;
                }
                if (!socketReady && data.type === "error") closeMessage = data.message;
                inbound = inbound.then(() => {
                    if (socket === current) return receive(data);
                }).catch(() => {
                    if (socket === current && call) finish("接続できませんでした。もう一度お試しください。");
                });
            });
            current.addEventListener("close", event => {
                clearTimeout(timer);
                diagnostic("socket_closed", {code: event.code});
                const message = closeMessage || "通信が切断されました。もう一度お試しください。";
                reject(new Error(message));
                if (socket !== current) return;
                socketReady = false;
                if (call) {
                    if ([4403, 4409, 4429, 1007, 1009].includes(event.code)) finish(message, false);
                    else if (!call.reconnecting) void recoverCall(call);
                } else if (state === "waiting" && waitSince) {
                    if ([4403, 4409, 4429].includes(event.code)) {
                        cleanup();
                        screen("idle", message);
                    } else if (!recoveringWait) {
                        void recoverWaiting();
                    }
                }
            });
        }).finally(() => {
            if (socket === current) opening = null;
        });
        return opening;
    }

    async function recoverCall(current) {
        if (!current.resumeToken || !current.confirmed) {
            finish("通話を開始できませんでした。", true);
            return;
        }
        current.reconnecting = true;
        current.ready = false;
        clearTimeout(current.deadline);
        clearTimeout(current.restartTimer);
        current.restartTimer = null;
        const deadline = Date.now() + Number(page.dataset.reconnectSeconds) * 1000;
        current.deadline = setTimeout(() => {
            if (call === current) finish("再接続の待機時間を過ぎました。");
        }, Math.max(0, deadline - Date.now()));
        status("通信が切断されました。再接続しています。");
        for (const delay of [500, 1000, 2000, 4000, 8000, 8000]) {
            await new Promise(resolve => setTimeout(resolve, delay));
            if (call !== current || Date.now() >= deadline) return;
            try {
                await openSocket(current);
                if (call !== current) { socket?.close(); return; }
                current.reconnecting = false;
                resumeMedia(current);
                return;
            } catch {
                diagnostic("socket_call_retry_failed");
            }
        }
        if (call === current) finish("再接続できませんでした。");
    }

    function resumeMedia(current) {
        if (!current.pc || call !== current) return;
        signal(current, {type: "camera", enabled: Boolean(current.camera)});
        if (current.pc.connectionState !== "connected") connectionChanged(current);
    }

    async function recoverWaiting() {
        recoveringWait = true;
        const version = requestVersion;
        status("通信が切断されました。再接続しています。");
        try {
            for (const delay of [1000, 3000]) {
                await new Promise(resolve => setTimeout(resolve, delay));
                if (state !== "waiting" || version !== requestVersion) return;
                try {
                    await openSocket();
                    if (state !== "waiting" || version !== requestVersion) return;
                    if (findPartner()) {
                        status("相手を探しています。");
                        return;
                    }
                } catch {
                    diagnostic("socket_waiting_retry_failed");
                }
            }
            if (state === "waiting" && version === requestVersion) {
                cleanup();
                screen("idle", "再接続できませんでした。もう一度お試しください。");
            }
        } finally {
            recoveringWait = false;
        }
    }

    function cleanup() {
        requestVersion++;
        const previous = call;
        call = null;
        if (previous) {
            clearTimeout(previous.deadline);
            clearTimeout(previous.restartTimer);
            previous.pc?.close();
            previous.camera?.stop();
        }
        microphone?.stop();
        microphone = null;
        for (const media of [audio, remoteVideo, localVideo]) {
            media.pause();
            media.srcObject = null;
        }
        remoteVideo.hidden = true;
        localVideo.hidden = true;
        element("call-play").hidden = true;
        element("call-flip").hidden = true;
        mediaBusy = false;
    }

    function showSummary(data) {
        element("call-summary").textContent =
            `通話時間 ${format(data.seconds)} ／ 獲得 ${data.spirit} ／ 本日 ${data.today} スピリット`;
    }

    function finish(message, notify = true, result) {
        const previous = call;
        cleanup();
        if (previous && notify && !send({action: "leave", call_id: previous.id})) {
            void byCall(previous.id, "safety", new URLSearchParams({action: "end"})).catch(() => {});
        }
        if (!lastCall) {
            screen("idle", message);
            return;
        }
        screen("ended", message);
        if (result) showSummary(result);
        else {
            const id = lastCall;
            element("call-summary").textContent = "通話結果を確認しています。";
            void refreshSummary(id);
        }
    }

    async function refreshSummary(id) {
        try {
            const response = await byCall(id, "summary");
            if (!response.ok) throw new Error();
            const result = await response.json();
            if (lastCall === id && state === "ended" && result.finalized) showSummary(result);
        } catch {
            diagnostic("summary_unavailable");
        }
        if (lastCall === id && element("call-summary").textContent === "通話結果を確認しています。") {
            element("call-summary").textContent = "集計結果は確定後にマイページに反映されます。";
        }
    }

    async function start() {
        if (!filterReview.hidden && !reviewed.checked) return;
        const filters = readFilters();
        if (idFields.some(name => filters[name].length > 10)) {
            screen("idle", "職業・職業カテゴリ・趣味はそれぞれ10件まで選べます。");
            return;
        }
        searchingFilters = filters;
        searchId = crypto.randomUUID();
        manualRelax = relaxedSearch = false;
        cleanup();
        const version = requestVersion;
        lastCall = null;
        element("call-like").disabled = false;
        element("like-status").textContent = "";
        element("wait-time").textContent = "0:00";
        element("call-summary").textContent = "";
        element("call-safety").open = false;
        element("safety-status").textContent = "";
        waitSince = 0;
        showRelaxOption();
        screen("waiting", "マイクの使用を確認しています。");
        try {
            const stream = await navigator.mediaDevices.getUserMedia({audio: true, video: false});
            if (version !== requestVersion) {
                stream.getTracks().forEach(track => track.stop());
                return;
            }
            microphone = stream.getAudioTracks()[0];
            if (!microphone) throw new Error("マイクが見つかりません。");
            microphone.addEventListener("ended", () => {
                if (version === requestVersion) notice("マイクが切断されました。マイクボタンで再取得できます。");
            });
            await openSocket();
            if (version !== requestVersion) return;
            waitSince = Date.now();
            if (!findPartner()) throw new Error("接続できませんでした。");
            status("相手を探しています。");
        } catch (error) {
            if (version !== requestVersion) return;
            cleanup();
            const denied = error.name === "NotAllowedError";
            screen("idle", denied ? "ブラウザの設定でマイクの使用を許可してください。" :
                microphoneError(error));
        }
    }

    function microphoneError(error) {
        if (error.name === "NotReadableError" || error.name === "NotFoundError") {
            return "マイクを確認し、ほかのアプリが使用中なら閉じてお試しください。";
        }
        if (!navigator.mediaDevices?.getUserMedia) return "HTTPSに対応したブラウザで開いてください。";
        return error instanceof DOMException ? "マイクを使えませんでした。" : error.message;
    }

    async function playAudio(current) {
        try {
            await audio.play();
            if (call === current) element("call-play").hidden = true;
        } catch (error) {
            if (call === current) element("call-play").hidden = false;
            diagnostic("audio_playback_blocked", {name: error.name});
        }
    }

    function syncVideo(current) {
        const visible = current.remoteCamera && remoteVideo.srcObject?.getVideoTracks().some(track => !track.muted);
        remoteVideo.hidden = !visible;
        element("partner-avatar").hidden = Boolean(visible);
        element("camera-status").textContent = current.remoteCamera ? "相手のカメラはONです。" : "相手のカメラはOFFです。";
    }

    async function setup(data) {
        if (seenCalls.has(data.call_id)) return;
        seenCalls.add(data.call_id);
        if (seenCalls.size > 16) seenCalls.delete(seenCalls.values().next().value);
        if (state !== "waiting" || !microphone || data.search_id !== searchId) {
            send({action: "leave", call_id: data.call_id});
            return;
        }
        const current = {
            id: data.call_id, resumeToken: data.resume_token, offerer: data.is_initiator, pending: [], seen: new Set(),
            localCandidates: [], localDescriptionSent: false,
            remoteCamera: false, receivedAudio: false, ready: false, confirmed: false,
            restarts: 0, facing: "user",
        };
        call = current;
        lastCall = current.id;
        element("partner-name").textContent = data.partner?.name || "通話相手";
        const common = [];
        if (data.partner?.tags?.length) common.push("共通の趣味・関心 " + data.partner.tags.join("・"));
        if (data.partner?.category) common.push("共通の職業カテゴリ " + data.partner.category);
        if (data.purpose) common.push("通話目的 " + data.purpose);
        if (data.relaxed) common.push("職業・職業カテゴリ・趣味の条件を緩和しました。");
        element("call-common").textContent = common.join(" ／ ");
        element("partner-avatar").src = data.partner?.avatar || "";
        element("call-time").textContent = "0:00";
        element("call-mic").textContent = "🎤 マイクON";
        element("call-mic").setAttribute("aria-pressed", "true");
        element("call-camera").textContent = "カメラOFF";
        element("call-camera").setAttribute("aria-pressed", "false");
        notice("");
        syncVideo(current);
        screen("active", "マッチング成立。通話を準備しています。");
        current.deadline = setTimeout(() => {
            if (call === current) finish("相手と音声接続できませんでした。もう一度お試しください。");
        }, 25000);
        const response = await byCall(current.id, "turn", new URLSearchParams());
        if (call !== current) return;
        if (!response.ok) {
            finish("通話用の中継サーバーを利用できません。しばらくしてお試しください。");
            return;
        }
        const configuration = await response.json();
        if (call !== current) return;
        const pc = new RTCPeerConnection(configuration);
        current.pc = pc;
        current.audioSender = pc.addTrack(microphone, new MediaStream([microphone]));
        pc.addEventListener("track", ({track}) => {
            if (call !== current) return;
            if (track.kind === "audio") {
                audio.srcObject = new MediaStream([track]);
                void playAudio(current);
            } else {
                remoteVideo.srcObject = new MediaStream([track]);
                for (const event of ["mute", "unmute", "ended"]) {
                    track.addEventListener(event, () => { if (call === current) syncVideo(current); });
                }
                syncVideo(current);
            }
            diagnostic("remote_track", {kind: track.kind});
        });
        pc.addEventListener("icecandidate", ({candidate}) => {
            if (!candidate?.candidate || call !== current) return;
            const data = {type: "ice-candidate", candidate: candidate.toJSON()};
            if (current.localDescriptionSent) signal(current, data);
            else current.localCandidates.push(data);
        });
        pc.addEventListener("icecandidateerror", event => diagnostic("ice_error", {code: event.errorCode}));
        pc.addEventListener("iceconnectionstatechange", () => diagnostic("ice", {state: pc.iceConnectionState}));
        pc.addEventListener("connectionstatechange", () => connectionChanged(current));
        status("相手と接続しています。");
        if (current.offerer) {
            current.video = pc.addTransceiver("video", {direction: "sendrecv"});
            await offer(current);
        }
    }

    async function offer(current, restart = false) {
        const {pc} = current;
        if (call !== current || pc.signalingState !== "stable") return;
        if (restart) current.descriptionReady = false;
        current.localDescriptionSent = false;
        await pc.setLocalDescription(await pc.createOffer({iceRestart: restart}));
        sendDescription(current, "offer");
        diagnostic("offer_sent", {restart});
    }

    function sendDescription(current, type) {
        signal(current, {type, sdp: current.pc.localDescription.sdp});
        current.localDescriptionSent = true;
        for (const candidate of current.localCandidates.splice(0)) signal(current, candidate);
    }

    async function restart(current) {
        if (call !== current || current.restarts >= 1) return;
        current.restarts++;
        if (current.offerer) await offer(current, true);
        else signal(current, {type: "restart"});
    }

    function connectionChanged(current) {
        if (call !== current) return;
        const transport = current.pc.connectionState;
        diagnostic("peer", {state: transport});
        if (transport === "connected") {
            clearTimeout(current.restartTimer);
            current.restartTimer = null;
            return;
        }
        if (current.reconnecting || current.peerPaused || !socketReady
            || !["disconnected", "failed"].includes(transport) || current.restartTimer) return;
        current.ready = false;
        send({action: "ping", call_id: current.id, ready: false});
        status("通信が切断されました。再接続しています。");
        clearTimeout(current.deadline);
        current.deadline = setTimeout(() => {
            if (call === current) finish("再接続できませんでした。");
        }, 12000);
        current.restartTimer = setTimeout(() => {
            inbound = inbound.then(() => restart(current)).catch(() => {
                if (call === current) finish("再接続できませんでした。");
            });
        }, 2000);
    }

    async function addCandidate(current, candidate) {
        try {
            await current.pc.addIceCandidate(candidate);
            diagnostic("ice_received");
        } catch (error) {
            diagnostic("ice_candidate_rejected", {name: error.name});
        }
    }

    async function handleSignal(current, data) {
        const {pc} = current;
        if (!pc) return;
        if (data.type === "camera") {
            current.remoteCamera = data.enabled;
            syncVideo(current);
        } else if (data.type === "restart") {
            await restart(current);
        } else if (data.type === "ice-candidate") {
            if (!current.descriptionReady) {
                if (current.pending.length < 128) current.pending.push(data.candidate);
            } else await addCandidate(current, data.candidate);
        } else if (["offer", "answer"].includes(data.type)) {
            const expected = current.offerer ? "answer" : "offer";
            if (data.type !== expected || current.seen.has(data.sdp)) return;
            if (current.seen.size >= 4) return;
            if (pc.signalingState !== (current.offerer ? "have-local-offer" : "stable")) return;
            current.seen.add(data.sdp);
            await pc.setRemoteDescription(data);
            current.descriptionReady = true;
            diagnostic(`${data.type}_received`);
            for (const candidate of current.pending.splice(0)) await addCandidate(current, candidate);
            if (!current.offerer) {
                current.video = pc.getTransceivers().find(item => item.receiver.track.kind === "video");
                if (current.video) current.video.direction = "sendrecv";
                current.localDescriptionSent = false;
                await pc.setLocalDescription(await pc.createAnswer());
                sendDescription(current, "answer");
                diagnostic("answer_sent");
            }
        }
    }

    async function receive(data) {
        if (data.type === "pong") {
            lastPong = Date.now();
            if (!call) {
                if (state === "waiting" && waitSince && !data.call_id && Date.now() - lastSearch >= 9000) findPartner();
                return;
            }
            if (!data.call_id && data.requested_id === call.id) {
                finish("通信が切断されました。", false);
                return;
            }
            if (data.call_id === call.id) {
                const wasPaused = call.peerPaused;
                call.peerPaused = data.paused;
                if (data.paused) {
                    status("相手の再接続を待っています。");
                    return;
                }
                if (wasPaused) resumeMedia(call);
                element("call-time").textContent = format(data.seconds);
                if (data.ready && call.ready) {
                    call.confirmed = true;
                    clearTimeout(call.deadline);
                    call.deadline = null;
                    status("通話中");
                } else if (call.confirmed && !call.deadline) {
                    const current = call;
                    status("音声を確認しています。");
                    current.deadline = setTimeout(() => {
                        if (call === current) finish("音声接続を再確認できませんでした。");
                    }, 12000);
                }
            }
        } else if (data.type === "waiting" && state === "waiting") {
            relaxedSearch = data.relaxed;
            showRelaxOption();
        } else if (data.type === "peer_resumed" && call?.id === data.call_id) {
            call.peerPaused = false;
            resumeMedia(call);
        } else if (data.type === "matched" && !call) await setup(data);
        else if (data.type === "signal" && call && data.call_id === call.id) await handleSignal(call, data.data);
        else if (["left", "partner_left"].includes(data.type) && data.call_id === lastCall) {
            const reasons = {connection_lost: "通信が切断されました。", time_limit: "通話時間の上限に達しました。"};
            const message = reasons[data.reason] || "相手との通話が終了しました。";
            if (call) finish(message, false, data);
            else showSummary(data);
            socket?.close();
        } else if (data.type === "cancelled" && state === "idle") {
            socket?.close();
        } else if (data.type === "error" && state === "waiting") {
            cleanup();
            screen("idle", data.message);
            socket?.close();
        }
    }

    let heartbeatRunning = false;
    setInterval(async () => {
        if (state === "waiting" && waitSince) {
            element("wait-time").textContent = format(Math.floor((Date.now() - waitSince) / 1000));
            showRelaxOption();
        }
        if (!socketReady || heartbeatRunning) return;
        if (Date.now() - lastPong > 8000) {
            socket.close(4000);
            return;
        }
        heartbeatRunning = true;
        const current = call;
        let ready = false;
        try {
            if (current?.pc?.connectionState === "connected") {
                const stats = await current.pc.getStats();
                for (const row of stats.values()) {
                    if (row.type === "inbound-rtp" && (row.kind || row.mediaType) === "audio" && row.packetsReceived > 0) {
                        current.receivedAudio = true;
                    }
                    if (row.type === "transport" && row.selectedCandidatePairId) {
                        const pair = stats.get(row.selectedCandidatePairId);
                        const candidate = stats.get(pair?.localCandidateId);
                        const path = candidate?.candidateType;
                        const transport = candidate?.relayProtocol;
                        if (path && (current.path !== path || current.relayProtocol !== transport)) {
                            current.path = path;
                            current.relayProtocol = transport;
                            diagnostic("ice_path", {path, transport});
                        }
                    }
                }
                ready = current.receivedAudio && !audio.paused && current.pc.connectionState === "connected";
            }
        } catch (error) {
            diagnostic("stats_unavailable", {name: error.name});
        } finally {
            heartbeatRunning = false;
        }
        if (current !== call) return;
        if (current) current.ready = ready;
        send({action: "ping", call_id: current?.id || null, ready});
    }, 2500);

    async function toggleMic() {
        const current = call;
        if (!current?.audioSender || mediaBusy) return;
        if (microphone?.readyState !== "live") {
            mediaBusy = true;
            try {
                const stream = await navigator.mediaDevices.getUserMedia({audio: true, video: false});
                const track = stream.getAudioTracks()[0];
                if (call !== current) { track?.stop(); return; }
                try {
                    await current.audioSender.replaceTrack(track);
                } catch (error) {
                    track?.stop();
                    throw error;
                }
                if (call !== current) { track?.stop(); return; }
                microphone = track;
                notice("");
            } catch (error) {
                if (call === current) notice("マイクを取得できませんでした。権限と端末の設定を確認してください。");
                return;
            } finally {
                if (call === current) mediaBusy = false;
            }
        } else microphone.enabled = !microphone.enabled;
        element("call-mic").textContent = microphone.enabled ? "🎤 マイクON" : "🔇 マイクOFF";
        element("call-mic").setAttribute("aria-pressed", String(microphone.enabled));
    }

    function showCamera(current) {
        const track = current.camera;
        localVideo.srcObject = track ? new MediaStream([track]) : null;
        localVideo.hidden = !track;
        element("call-flip").hidden = !track;
        element("call-camera").textContent = track ? "カメラON" : "カメラOFF";
        element("call-camera").setAttribute("aria-pressed", String(Boolean(track)));
        signal(current, {type: "camera", enabled: Boolean(track)});
    }

    async function camera(flip = false) {
        const current = call;
        if (!current?.video?.currentDirection?.includes("send") || mediaBusy) return;
        mediaBusy = true;
        const facing = flip ? (current.facing === "user" ? "environment" : "user") : current.facing;
        let track;
        try {
            if (!current.camera || flip) {
                const facingMode = flip ? {exact: facing} : {ideal: facing};
                const stream = await navigator.mediaDevices.getUserMedia({video: {facingMode}, audio: false});
                track = stream.getVideoTracks()[0];
            }
            if (call !== current) { track?.stop(); return; }
            await current.video.sender.replaceTrack(track || null);
            if (call !== current) { track?.stop(); return; }
            current.camera?.stop();
            current.camera = track;
            current.facing = facing;
            showCamera(current);
            track?.addEventListener("ended", () => {
                if (call !== current || current.camera !== track) return;
                current.camera = null;
                showCamera(current);
                notice("カメラが切断されました。権限や接続を確認してから再度オンにしてください。");
            });
            notice("");
        } catch (error) {
            track?.stop();
            if (call === current) notice("カメラを使えませんでした。権限とカメラの設定を確認してください。");
            diagnostic("camera_error", {name: error.name});
        } finally {
            if (call === current) mediaBusy = false;
        }
    }

    async function output() {
        try {
            if (audio.setSinkId && navigator.mediaDevices?.selectAudioOutput) {
                const device = await navigator.mediaDevices.selectAudioOutput();
                await audio.setSinkId(device.deviceId);
                notice("音声出力先を変更しました。");
                return;
            }
            if (audio.setSinkId && navigator.mediaDevices?.enumerateDevices) {
                const devices = (await navigator.mediaDevices.enumerateDevices()).filter(
                    device => device.kind === "audiooutput" && device.deviceId && device.label
                );
                const selector = element("output-devices");
                if (devices.length) {
                    selector.replaceChildren(...devices.map(device => new Option(device.label, device.deviceId)));
                    selector.value = audio.sinkId || "default";
                    selector.hidden = false;
                    selector.focus();
                    return;
                }
            }
        } catch (error) {
            diagnostic("output_selection_failed", {name: error.name});
        }
        notice("端末の音声出力メニューから、スピーカーやイヤホンを選んでください。");
    }

    async function safety(action) {
        const id = lastCall;
        if (!id) return;
        const safetyStatus = element("safety-status");
        const current = call;
        if (action === "block" && current) {
            cleanup();
            screen("ended", "通話を終了しています。");
        }
        try {
            const form = new URLSearchParams({action, reason: element("report-reason").value});
            const response = await byCall(id, "safety", form);
            if (!response.ok) throw new Error();
            if (lastCall === id) {
                const messages = {block: "相手をブロックしました。", report: "通報を受け付けました。"};
                if (action === "like") {
                    element("call-like").disabled = true;
                    element("like-status").textContent = "LIKEを送りました。";
                } else {
                    safetyStatus.textContent = messages[action];
                }
            }
        } catch {
            if (lastCall === id) {
                const target = action === "like" ? element("like-status") : safetyStatus;
                target.textContent = "処理できませんでした。もう一度お試しください。";
            }
        } finally {
            if (action === "block" && current) {
                send({action: "leave", call_id: current.id});
                if (lastCall === id) status("通話が終了しました。");
            }
        }
    }

    element("call-start").onclick = start;
    element("call-retry").onclick = start;
    element("call-change-filters").onclick = () => screen("idle");
    element("call-cancel").onclick = () => {
        cleanup();
        send({action: "cancel"});
        screen("idle", "待機をキャンセルしました。");
    };
    element("call-leave").onclick = () => finish("通話が終了しました。");
    element("call-mic").onclick = toggleMic;
    element("call-camera").onclick = () => camera();
    element("call-flip").onclick = () => camera(true);
    element("call-play").onclick = () => { if (call) void playAudio(call); };
    element("call-output").onclick = output;
    element("output-devices").onchange = async event => {
        try {
            await audio.setSinkId(event.target.value);
            notice("音声出力先を変更しました。");
        } catch {
            notice("端末の音声出力メニューで切り替えてください。");
        }
    };
    element("call-block").onclick = () => safety("block");
    element("call-report").onclick = () => safety("report");
    element("call-like").onclick = () => safety("like");
    window.addEventListener("pagehide", () => {
        const previous = call;
        cleanup();
        if (previous) {
            send({action: "leave", call_id: previous.id});
            screen("ended", "ページを移動したため通話を終了しました。");
        } else if (state === "waiting") {
            send({action: "cancel"});
            screen("idle");
        }
        socket?.close();
    });
})();
