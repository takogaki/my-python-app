const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "../../static/spirytus/js/notification.js"), "utf8");

function client({anonymous = false, app = true} = {}) {
    const sockets = [], requests = [], badges = [], timers = new Map();
    const window = new EventTarget();
    const document = new EventTarget();
    const nodes = {
        "[data-dm]": {}, "[data-recruit]": {}, "[data-recruit-notification-badge]": {},
        "[data-count-url]": anonymous ? null : {dataset: {countUrl: "/counts"}}
    };
    document.querySelector = selector => nodes[selector];
    document.documentElement = {dataset: {}};
    class Socket {
        static OPEN = 1;
        static CONNECTING = 0;
        constructor() { this.readyState = 0; sockets.push(this); }
        open() { this.readyState = 1; this.onopen(); }
        close(code = 1006) { this.readyState = 3; this.onclose?.({code}); }
    }
    let id = 0;
    function later(fn, delay) {
        timers.set(++id, {fn, delay});
        return id;
    }
    const tick = delay => {
        for (const [key, job] of [...timers]) {
            if (job.delay === delay && timers.delete(key)) job.fn();
        }
    };
    let response = {dm_count: 101, recruit_count: 3, notification_count: 2, count: 106};
    const context = {
        window, document, location: {protocol: "https:", host: "example.invalid"},
        WebSocket: Socket, AbortController,
        navigator: app ? {setAppBadge: n => badges.push(n), clearAppBadge: () => badges.push(0)} : {},
        setTimeout: later, setInterval: later,
        clearTimeout: key => timers.delete(key), clearInterval: key => timers.delete(key),
        fetch: async (url, init) => {
            requests.push(init.signal);
            if (typeof response === "function") return response();
            return {ok: true, json: async () => response};
        }
    };
    vm.runInNewContext(source, context);
    vm.runInNewContext(source, context);
    document.dispatchEvent(new Event("DOMContentLoaded"));
    const flush = async (ms = 100) => {
        tick(ms);
        await new Promise(resolve => setImmediate(resolve));
    };
    return {nodes, window, document, sockets, requests, timers, badges, flush,
        reply(value) { response = value; }};
}

test("missing DOM and repeated events do not interrupt later counts", async () => {
    const c = client();
    delete c.nodes["[data-dm]"];
    assert.equal(c.sockets.length, 1);
    const [s] = c.sockets;
    s.open();
    s.onmessage();
    s.onmessage();
    await c.flush();
    assert.equal(c.requests.length, 1);
    assert.equal(c.nodes["[data-recruit]"].textContent, "3");
    assert.equal(c.nodes["[data-recruit-notification-badge]"].textContent, "2");
    assert.deepEqual(c.badges, [106]);
});

test("partial and malformed replies retain valid state", async () => {
    const c = client();
    const [s] = c.sockets;
    s.open();
    await c.flush();
    const dm = c.nodes["[data-dm]"];
    assert.equal(dm.textContent, "99+");
    for (const value of [null, {dm_count: -1, count: "0", recruit_count: 4},
        () => ({ok: true, json: async () => JSON.parse("!")}),
        () => ({ok: true, redirected: true}), () => ({ok: false, status: 403})]) {
        c.reply(value);
        s.onmessage();
        await c.flush();
        assert.equal(dm.textContent, "99+");
    }
    assert.equal(c.nodes["[data-recruit]"].textContent, "4");
    assert.deepEqual(c.badges, [106]);
    c.reply({dm_count: 0, count: 0});
    s.onmessage();
    await c.flush();
    assert.equal(dm.hidden, true);
    assert.deepEqual(c.badges, [106, 0]);
});

test("temporary failures retry once and recover", async () => {
    const c = client();
    c.reply(() => { throw new TypeError("offline"); });
    c.sockets[0].open();
    await c.flush();
    await c.flush(2000);
    await c.flush(2000);
    assert.equal(c.requests.length, 2);
    c.reply(() => ({ok: false, status: 503}));
    c.sockets[0].onmessage();
    await c.flush();
    c.reply({dm_count: 1});
    await c.flush(2000);
    assert.equal(c.nodes["[data-dm]"].textContent, "1");
});

test("reconnect, hidden tab, pagehide and persisted pageshow", async () => {
    const c = client({app: false});
    c.sockets[0].open();
    await c.flush();
    assert.equal(c.requests.length, 0);
    c.sockets[0].close();
    await c.flush(1000);
    c.sockets[1].open();
    await c.flush();
    assert.equal(c.requests.length, 1);
    c.document.hidden = true;
    c.sockets[1].onmessage();
    await c.flush();
    assert.equal(c.requests.length, 1);
    c.document.hidden = false;
    c.document.dispatchEvent(new Event("visibilitychange"));
    await c.flush();
    assert.equal(c.requests.length, 2);
    c.window.dispatchEvent(new Event("pagehide"));
    assert.equal(c.timers.size, 0);
    for (let i=0; i<2; i++) c.window.dispatchEvent(Object.assign(new Event("pageshow"), {persisted:true}));
    assert.equal(c.sockets.length, 3);
    c.sockets[2].open();
    await c.flush();
    assert.equal(c.requests.length, 3);
});

test("in-flight response cannot overwrite a restored page", async () => {
    const c = client();
    let finish;
    c.reply(() => new Promise(resolve => { finish = resolve; }));
    c.sockets[0].open();
    await c.flush();
    c.window.dispatchEvent(new Event("pagehide"));
    assert.ok(c.requests[0].aborted);
    finish({ok:true, json:async () => ({count:88})});
    await c.flush();
    assert.deepEqual(c.badges, []);
});

test("anonymous page has no socket or polling", () => {
    const c = client({anonymous:true});
    assert.equal(c.sockets.length + c.timers.size + c.requests.length, 0);
});
