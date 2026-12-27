const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
function installGuide(detail, seen = false, userAgent = "", standalone = false) {
    const template = fs.readFileSync("templates/base/diary_base.html", "utf8");
    const code = template.split("<script>").find(s => s.includes("const popup = document.getElementById(\"pwa-install-popup\")")).split("</script>")[0];
    const timers = [], events = {}, fields = {};
    for (const id of ["pwa-install-popup","pwa-install-btn","pwa-close-btn","pwa-close-x","pwa-install-message", ...(detail ? ["diary-install-help"] : [])]) {
        fields[id] = {dataset:{}, hidden:true, focus(){}, setAttribute(){},
            classList:new Set(), addEventListener(k, fn){ this[k] = fn; }};
        fields[id].classList.remove = fields[id].classList.delete;
    }
    vm.runInNewContext(code, {
        document:{getElementById:id=>fields[id], querySelector:()=>null, body:{classList:{contains:()=>false}}},
        window:{navigator:{},matchMedia:()=>({matches:standalone}),addEventListener:(k,f)=>events[k]=f},
        alert:text=>events.message=text,navigator:{userAgent},sessionStorage:{getItem:()=>String(seen),setItem(){seen=true;}},
        setTimeout:(fn,ms)=>timers.push({fn,ms})
    });
    return {timers, events, fields, shown:()=>fields["pwa-install-popup"].classList.has("show")};
}
test("detail never schedules install, manual help reopens even after dismissal", () => {
    assert.match(fs.readFileSync("templates/diary/page_detail.html","utf8"), /id="diary-install-help"/);
    for (const seen of [false,true]) {
        const {timers,events,fields,shown}=installGuide(true,seen);
        const help=fields["diary-install-help"];
        assert.equal(timers.length,0);
        assert.equal(help.hidden,false);
        help.click(); assert.ok(shown());
        fields["pwa-close-btn"].click(); assert.ok(!shown());
        help.click(); assert.ok(shown());
        events.appinstalled(); assert.ok(!shown() && help.hidden);
    }
});
test("other diary screens keep the 3s automatic prompt and session suppression", () => {
    const {timers,shown,fields}=installGuide(false);
    assert.equal(timers[0].ms,3000);
    timers[0].fn(); assert.ok(shown());
    fields["pwa-close-x"].click(); timers[0].fn(); assert.ok(!shown());
});
test("iOS Safari explains the share sheet", async () => {
    const {fields,events}=installGuide(true,false,"iPhone Safari");
    fields["diary-install-help"].click();
    assert.match(fields["pwa-install-message"].innerHTML,/Safariの共有/);
    await fields["pwa-install-btn"].click();
    assert.match(events.message,/ホーム画面に追加/);
});
test("Android Chrome prompts only on explicit request and consumes prompt once", async () => {
    const {fields,events,shown}=installGuide(true,false,"Android Chrome");
    let prompted=0;
    events.beforeinstallprompt({preventDefault(){},prompt(){prompted++;},userChoice:Promise.resolve({outcome:"dismissed"})});
    fields["diary-install-help"].click();
    assert.equal(prompted,0);
    await fields["pwa-install-btn"].click();
    assert.equal(prompted,1);
    assert.ok(!shown());
    fields["diary-install-help"].click();
    await fields["pwa-install-btn"].click();
    assert.match(events.message,/ブラウザのメニュー/);
    assert.equal(prompted,1);
});
test("standalone app keeps help hidden",()=>{
    const {fields,timers}=installGuide(true,false,"",true);
    assert.equal(fields["diary-install-help"].hidden,true);
    assert.equal(timers.length,0);
});
