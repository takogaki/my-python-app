const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

test("repeated submit is blocked until the page is restored", () => {
    const listeners = {};
    const events = {};
    const element = { addEventListener() {}, removeAttribute() {} };
    const form = {
        elements: { title: {}, image: { files: [], addEventListener() {} } },
        querySelector: name => name === "[data-date-shortcuts]" ? element : null,
        querySelectorAll: () => [],
        addEventListener: (name, handler) => { listeners[name] = handler; },
    };
    runInNewContext(readFileSync(join(__dirname, "../static/videos/js/recruit_create.js"), "utf8"), {
        document: {
            querySelector: () => form,
            getElementById: id => id === "recruitInvalidFields" ? null : element,
        },
        window: { addEventListener: (name, handler) => { events[name] = handler; } },
    });
    const submit = () => {
        let prevented = false;
        listeners.submit({ preventDefault: () => { prevented = true; } });
        return prevented;
    };
    assert.equal(submit(), false);
    assert.equal(submit(), true);
    events.pageshow();
    assert.equal(submit(), false);
});
