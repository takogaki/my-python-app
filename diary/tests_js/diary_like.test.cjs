const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("diary/static/diary/js/diary.js", "utf8");

function setup(fetch) {
    const fields = {};
    let click;
    const button = fields["like-button"] = {
        dataset: {url: "/like/"},
        addEventListener(name, callback) { click = callback; }
    };
    for (const id of ["user-likes-count", "remaining", "likes-count", "unique-users-count"])
        fields[id] = {textContent: "0"};
    const document = {
        cookie: "",
        querySelector: () => ({value: "fixture"}),
        getElementById: id => fields[id],
        addEventListener(name, callback) { callback(); }
    };
    vm.runInNewContext(source, {document, fetch, URLSearchParams, console: {error() {}}});
    return {fields, button, click};
}

test("production counter, CSRF, retries and tenth-like limit", async () => {
    const calls = [];
    const {fields, button, click} = setup(async (url, options) => {
        calls.push([options.body.get("expected_count"), options.headers["X-CSRFToken"]]);
        const n = calls.length;
        return {ok: true, json: async () => ({
            likes: n, unique_users: 1, user_like_count: n, remaining: 10-n, limit_reached: n===10
        })};
    });
    for (let n = 0; n < 10; n++) await Promise.all([click(), click()]);
    await click();
    assert.deepEqual(calls, Array.from({length:10}, (_, n) => [String(n), "fixture"]));
    assert.equal(fields.remaining.textContent, 0);
    assert.equal(button.disabled, true);
    assert.equal(fields["unique-users-count"].textContent, 1);
});

test("failed request leaves counter untouched and permits retry", async () => {
    const {button, click, fields} = setup(async () => ({ok:false, status:503}));
    await click();
    assert.equal(button.disabled, false);
    assert.equal(fields["user-likes-count"].textContent, "0");
});
