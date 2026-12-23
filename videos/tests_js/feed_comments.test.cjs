const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { setImmediate: flushPendingPromises } = require("node:timers/promises");
const { runInNewContext } = require("node:vm");

const feedScript = readFileSync(join(__dirname, "../static/videos/js/feed.js"), "utf8");

class Element {
    constructor(tagName) {
        this.tagName = tagName;
        this.children = [];
        this.classList = { add() {} };
    }

    addEventListener() {}
    append(...children) { this.children.push(...children); }
    prepend(child) { this.children.unshift(child); }
    replaceChildren(...children) { this.children = children; }

    set innerHTML(_) { assert.fail("Comments must use DOM nodes"); }
    insertAdjacentHTML() { assert.fail("Comments must use DOM nodes"); }
}

test("comment loading and posting keep API text out of HTML and validate URLs", async () => {
    const text = 'こんにちは 🍶 & "引用"\n<strong data-test="markup">本文</strong>';
    const username = "<em>利用者</em>";
    const normalComment = {
        user: "通常の利用者",
        text: "日本語のコメント 🍶",
        profile_url: "/accounts/users/利用者/",
        icon: "https://images.example.test/avatar.png",
    };
    const comments = new Element("div");
    const count = new Element("span");
    const input = { value: text, focus() {} };
    const feed = new Element("div");
    feed.dataset = {};

    feed.querySelectorAll = () => [];
    const modal = new Element("div");
    const listeners = new Map();
    const like = { dataset: { id: "42" } };
    const card = { querySelector: key => key === ".like-btn" ? like : count };
    like.closest = () => card;
    const document = {
        cookie: "csrftoken=test",
        createElement: tag => new Element(tag),
        addEventListener(type, listener) {
            if (!listeners.has(type)) listeners.set(type, []);
            listeners.get(type).push(listener);
        },
        querySelectorAll: () => [],
        querySelector: key => ({
            ".video-feed": feed,
            ".comment-list": comments,
            '.like-btn[data-id="42"]': like,
        })[key],
        getElementById: id => ({ commentModal: modal, commentText: input })[id],
    };
    const requests = [];
    runInNewContext(feedScript, {
        document,
        window: { location: new URL("https://feed.example.test/feed/"), addEventListener() {} },
        URL,
        URLSearchParams,
        IntersectionObserver: class {},
        setTimeout() {},
        console,
        fetch: async (url, options) => {
            requests.push({ url, options });
            return {
                ok: true,
                json: async () => options ? {
                    user: username,
                    text,
                    profile_url: "//outside.example.test/",
                    icon: 'data:image/png," data-test="markup',
                    count: 3,
                } : {
                    comments: [{
                        user: username,
                        text,
                        profile_url: "javascript:",
                        icon: 'https://images.example.test/" data-test="markup',
                    }, normalComment],
                },
            };
        },
    });

    for (const listener of listeners.get("DOMContentLoaded")) listener();
    const click = async (selector, target) => {
        for (const listener of listeners.get("click")) {
            listener({
                target: { closest: key => key === selector ? target : null },
                stopPropagation() {},
            });
        }
        await flushPendingPromises();
    };

    function checkComment(element) {
        assert.equal(element.className, "comment");
        const [profile, body] = element.children;
        const [avatar, author] = profile.children;
        assert.equal(profile.className, "comment-user");
        assert.equal(avatar.className, "comment-avatar");
        assert.equal(author.tagName, "b");
        assert.equal(author.textContent, username);
        assert.equal(body.tagName, "p");
        assert.equal(body.textContent, text);
        assert.deepEqual(body.children, []);
        assert.equal(profile.href, undefined);
        return avatar;
    }

    await click(".comment-btn", { closest: () => card });
    assert.equal(requests[0].url, "/videos/comments/42/");
    assert.equal(comments.children.length, 2);
    const avatar = checkComment(comments.children[0]);
    assert.equal(avatar.src, "https://images.example.test/%22%20data-test=%22markup");
    const [profile, body] = comments.children[1].children;
    assert.equal(profile.href, new URL(normalComment.profile_url, "https://feed.example.test").href);
    assert.equal(profile.children[0].src, normalComment.icon);
    assert.equal(profile.children[1].textContent, normalComment.user);
    assert.equal(body.textContent, normalComment.text);

    await click("#sendComment", {});
    assert.equal(requests[1].url, "/videos/comment/add/42/");
    assert.equal(requests[1].options.method, "POST");
    assert.equal(new URLSearchParams(requests[1].options.body).get("text"), text);
    assert.equal(comments.children.length, 3);
    assert.equal(checkComment(comments.children[0]).src, undefined);
    assert.equal(input.value, "");
    assert.equal(count.textContent, 3);
});
