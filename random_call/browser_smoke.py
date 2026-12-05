"""Opt-in Chrome smoke test against an isolated local Django instance."""
import json
import os
import sys
from urllib.parse import urlsplit

def seed():
    if os.environ.get("DJANGO_SETTINGS_MODULE") != "random_call.test_settings":
        raise ValueError("Use random_call.test_settings for browser fixtures.")
    if not os.environ.get("RANDOM_CALL_BROWSER_DB") or os.environ.get("RANDOM_CALL_TEST_PG_SOCKET"):
        raise ValueError("Use a fresh temporary SQLite database for browser fixtures.")

    import django

    django.setup()
    from django.conf import settings
    from django.test import Client
    from accounts.models import Job, JobCategory
    from .models import CallPreference
    from .tests import member

    retired_job = Job.objects.create(name="受付終了", category=JobCategory.objects.create(name="テスト"), is_active=False)
    cookies = []
    for name, gender in (("browser-caller", "M"), ("browser-callee", "F")):
        client = Client()
        user = member(name, gender)
        if name == "browser-caller":
            CallPreference.objects.create(user=user, filters={"jobs": [retired_job.pk]})
        client.force_login(user)
        cookies.append(client.cookies[settings.SESSION_COOKIE_NAME].value)
    with open(os.environ["RANDOM_CALL_BROWSER_SESSIONS"], "x", encoding="utf-8", opener=private_file) as output:
        json.dump(cookies, output)


def private_file(path, flags):
    return os.open(path, flags, 0o600)


def run():
    from playwright.sync_api import sync_playwright

    base = os.environ["RANDOM_CALL_BROWSER_BASE"]
    peer_base = os.environ.get("RANDOM_CALL_BROWSER_PEER_BASE", base)
    if any(urlsplit(origin).hostname not in {"localhost", "127.0.0.1"} for origin in (base, peer_base)):
        raise ValueError("Use an isolated loopback deployment for the smoke test.")
    with open(os.environ["RANDOM_CALL_BROWSER_SESSIONS"], encoding="utf-8") as fixture:
        sessions = json.load(fixture)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True, args=[
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
            "--autoplay-policy=no-user-gesture-required",
        ])
        pages = []
        diagnostics = []
        for cookie, origin in zip(sessions, (base, peer_base), strict=True):
            context = browser.new_context(viewport={"width": 390, "height": 844})
            context.add_cookies([{"name": "sessionid", "value": cookie, "url": origin}])
            page = context.new_page()
            page.on("console", lambda message: diagnostics.append(message.text) if message.text.startswith("random_call ") else None)
            page.add_init_script("""
                const originalMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
                navigator.mediaDevices.getUserMedia = constraints => {
                    if ((window.rejectCamera && constraints.video) || (window.rejectMic && constraints.audio)) {
                        return Promise.reject(new DOMException('test permission denial', 'NotAllowedError'));
                    }
                    const pending = originalMedia(constraints);
                    if (constraints.video && window.holdCamera) return pending.then(stream => new Promise(resolve => {
                        window.lateCameraTrack = stream.getVideoTracks()[0];
                        window.releaseCamera = () => resolve(stream);
                    }));
                    return pending;
                };
                const originalPlay = HTMLMediaElement.prototype.play;
                HTMLMediaElement.prototype.play = function () {
                    if (this.id === 'remote-audio' && window.rejectAudioPlayback) {
                        return Promise.reject(new DOMException('test autoplay denial', 'NotAllowedError'));
                    }
                    return originalPlay.call(this);
                };
                const NativeSocket = window.WebSocket;
                window.WebSocket = class extends NativeSocket {
                    constructor(url) {
                        const target = new URL(url);
                        if (target.pathname === '/ws/random-call/filtered/' && target.search === '?resume=1' && window.testResumePort) {
                            target.port = window.testResumePort;
                        }
                        super(target);
                        if (target.pathname === '/ws/random-call/filtered/') window.testSocket = this;
                    }
                };
                const NativePeer = window.RTCPeerConnection;
                window.RTCPeerConnection = class extends NativePeer {
                    constructor(config) {
                        super(config);
                        window.testPeer = this;
                    }
                };
            """)
            page.goto(f"{origin}/random-call/")
            pages.append(page)

        first, second = pages
        try:
            first.locator("#filter-review").wait_for()
            assert first.locator("#call-start").is_disabled()
            first.locator("#filter-reviewed").check()
            assert first.locator("#call-start").is_enabled()
            first.locator("#filter-reset").click()
            first.locator("#filter-review").wait_for(state="hidden")
            first.evaluate("""
                window.rejectAudioPlayback = true;
                document.getElementById('remote-audio').autoplay = false;
            """)
            first.locator('input[name="gender"][value="F"]').check()
            second.locator('input[name="gender"][value="M"]').check()
            first.locator("#call-start").click()
            first.get_by_text("相手を探しています。", exact=True).wait_for()
            second.locator("#call-start").click()
            first.locator("#call-play").wait_for()
            assert first.locator("#call-status").inner_text() != "通話中"
            first.evaluate("window.rejectAudioPlayback = false")
            first.locator("#call-play").click()
            for page in pages:
                page.get_by_text("通話中", exact=True).wait_for(timeout=28000)
                page.wait_for_function("""async () => {
                    const stats = await testPeer.getStats();
                    const audio = [...stats.values()].find(row => row.type === 'inbound-rtp' && row.kind === 'audio');
                    return audio?.packetsReceived > 5 && audio.totalSamplesReceived > 0 &&
                        !document.getElementById('remote-audio').paused;
                }""")
                assert page.locator("#remote-video").is_hidden()
                assert page.locator("#local-video").is_hidden()
            expectedTransport = os.environ.get("RANDOM_CALL_LOCAL_TURN_PROTOCOL")
            if expectedTransport:
                for page in pages:
                    selected = page.evaluate("""async () => {
                        const stats = await testPeer.getStats();
                        const transport = [...stats.values()].find(row => row.type === "transport" && row.selectedCandidatePairId);
                        const pair = stats.get(transport.selectedCandidatePairId);
                        const candidate = stats.get(pair.localCandidateId);
                        return [candidate.candidateType, candidate.relayProtocol];
                    }""")
                    assert selected == ["relay", expectedTransport]
            first.evaluate(
                "port => { window.testResumePort = port; window.originalPeer = testPeer; window.originalSocket = testSocket; testSocket.close(4000); }",
                urlsplit(peer_base).port,
            )
            first.wait_for_function("() => testSocket !== originalSocket && new URL(testSocket.url).search === '?resume=1' && testSocket.readyState === WebSocket.OPEN")
            first.get_by_text("通話中", exact=True).wait_for()
            assert urlsplit(first.evaluate("testSocket.url")).port == urlsplit(peer_base).port
            assert first.evaluate("testPeer === originalPeer && testPeer.connectionState === 'connected'")

            first.evaluate("document.getElementById('remote-audio').setSinkId = undefined")
            first.locator("#call-output").click()
            first.get_by_text("端末の音声出力メニューから", exact=False).wait_for()
            first.evaluate("window.rejectCamera = true")
            first.locator("#call-camera").click()
            first.get_by_text("カメラを使えませんでした。", exact=False).wait_for()
            assert first.get_by_text("通話中", exact=True).is_visible()
            assert second.locator("#remote-video").is_hidden()
            first.evaluate("window.rejectCamera = false")
            first.locator("#call-mic").click()
            assert first.evaluate("testPeer.getSenders().find(s => s.track?.kind === 'audio').track.enabled") is False
            second.locator("#call-mic").click()
            assert second.evaluate("testPeer.getSenders().find(s => s.track?.kind === 'audio').track.enabled") is False
            first.locator("#call-mic").click()
            second.locator("#call-mic").click()
            for page in pages:
                assert page.evaluate("testPeer.getSenders().find(s => s.track?.kind === 'audio').track.enabled") is True
            for sender, receiver in [(first, second), (second, first)]:
                sender.locator("#call-camera").click()
                sender.locator("#local-video").wait_for()
                receiver.locator("#remote-video").wait_for()
                receiver.wait_for_function("() => document.getElementById('remote-video').videoWidth > 0")
                assert receiver.locator("#local-video").is_hidden()
                sender.locator("#call-camera").click()
                receiver.locator("#remote-video").wait_for(state="hidden")
            first.locator("#call-camera").click()
            second.locator("#call-camera").click()
            for page in pages:
                page.locator("#remote-video").wait_for()
                assert page.locator("#local-video").is_visible()
                assert page.get_by_text("通話中", exact=True).is_visible()
            for page in pages:
                page.evaluate("window.sentTracks = testPeer.getSenders().map(sender => sender.track)")
            first.locator("#call-camera").click()
            first.get_by_text("カメラOFF", exact=True).wait_for()
            first.evaluate("window.holdCamera = true")
            first.locator("#call-camera").click()
            first.wait_for_function("() => Boolean(window.releaseCamera)")
            first.locator("#call-leave").click()
            first.evaluate("window.releaseCamera(); window.holdCamera = false")
            first.wait_for_function("() => lateCameraTrack.readyState === 'ended'")
            for page in pages:
                page.locator("#call-ended").wait_for()
                assert page.evaluate("sentTracks.every(track => track.readyState === 'ended')")
                assert page.evaluate("testPeer.connectionState") == "closed"
                assert page.evaluate("document.getElementById('remote-audio').srcObject") is None
                page.get_by_text("スピリット", exact=False).last.wait_for()
            second.locator("#call-retry").click()
            first.locator("#call-retry").click()
            for page in pages:
                page.get_by_text("通話中", exact=True).wait_for(timeout=28000)
            for page in pages:
                page.locator("#call-camera").click()
            for page in pages:
                page.locator("#remote-video").wait_for()
                page.evaluate("window.sentTracks = testPeer.getSenders().map(sender => sender.track)")
            first.locator("#call-safety summary").click()
            first.locator("#call-report").click()
            first.get_by_text("通報を受け付けました。").wait_for()
            first.locator("#call-block").click()
            for page in pages:
                page.locator("#call-ended").wait_for()
                assert page.evaluate("sentTracks.every(track => track.readyState === 'ended')")
            second.locator("#call-safety summary").click()
            second.locator("#call-report").click()
            second.get_by_text("通報を受け付けました。").wait_for()
            first.locator("#call-retry").click()
            second.locator("#call-retry").click()
            for page in pages:
                page.get_by_text("相手を探しています。", exact=True).wait_for()
            first.wait_for_timeout(3000)
            for page in pages:
                assert page.locator("#call-waiting").is_visible()
                page.locator("#call-cancel").click()
            first.evaluate("window.rejectMic = true")
            first.locator("#call-start").click()
            first.get_by_text("ブラウザの設定でマイクの使用を許可してください。").wait_for()
        finally:
            if diagnostics:
                print("\n".join(diagnostics))
            browser.close()


if __name__ == "__main__":
    seed() if sys.argv[1:] == ["--seed"] else run()
