const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync(
    require.resolve('../static/videos/js/recruit_chat.js'), 'utf8');

function connect() {
    let socket;
    function element(tag) {
        return {tag, children: [], dataset: {}, addEventListener() {},
            appendChild(node) { this.children.push(node); }};
    }
    const list = element('div');
    list.querySelector = selector => list.children.find(
        row => selector === '[data-message-id="' + row.dataset.messageId + '"]');
    const chat = element('div');
    chat.dataset = {userId: '1', recruitId: '5', profileUrl: '/me/'};
    const document = {
        addEventListener(_, start) { start(); },
        getElementById(id) {
            if (id === 'recruit-chat') return chat;
            if (id === 'recruit-chat-empty') return null;
            return id === 'recruit-chat-messages' ? list : element('div');
        },
        createElement: element
    };
    vm.runInNewContext(source, {document, window: {location: {}, addEventListener() {}},
        WebSocket: class { constructor() { socket = this; } }});
    return {rows: list.children, receive(data) { socket.onmessage({data: JSON.stringify(data)}); }};
}

for (const image of ['', '/avatar.png']) {
    test('sender echo and duplicate with ' + (image || 'default avatar'), () => {
        const {rows, receive} = connect();
        const data = {id: 7, user_id: 1, username: 'Demo', profile_image: image, text: '<img onerror=x>'};
        receive(data);
        receive(data);
        assert.equal(rows.length, 1);
        assert.match(rows[0].className, /my-row/);
        const [wrapper, link] = rows[0].children;
        assert.equal(wrapper.children[0].textContent, data.text);
        assert.equal(link.href, '/me/');
        const avatar = link.children[0];
        assert.equal(avatar.tag, image ? 'img' : 'div');
        if (image) assert.equal(avatar.alt, data.username);
    });
}
test('recipient, malformed event and successive messages', () => {
    const {rows, receive} = connect();
    receive(null);
    receive({});
    for (const id of [1, 2]) receive({id, user_id: 2, username: 'A/B', text: 'same'});
    assert.equal(rows.length, 2);
    assert.match(rows[0].className, /other-row/);
    assert.equal(rows[0].children[0].href, '/accounts/users/A%2FB/');
});
