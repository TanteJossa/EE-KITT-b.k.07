const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

test("load a calibration, reject invalid files and return to preset", async () => {
    const rows = [[0,0,50],[460,0,50],[460,460,50],[0,460,50],[0,230,80]];
    const custom = rows.map(([x,y,z]) => [x+2,y,z]);
    const element = () => ({
        value:"", children:[], setAttribute(){}, removeAttribute(){}, addEventListener(){},
        append(...items){this.children.push(...items)}, replaceChildren(){this.children=[]},
    });
    const elements = {};
    const get = id => elements[id] ??= element();
    get("layout").value = "Preset";
    get("mode").value = "sim";
    let request;
    const context = vm.createContext({
        document:{getElementById:get, createElementNS:element, querySelectorAll:()=>[], addEventListener(){}},
        window:{addEventListener(){}, dispatchEvent(){}}, Event:class {},
        sessionStorage:{getItem(){}}, setInterval(){},
        fetch:async (url,options) => {
            if (options) request = JSON.parse(options.body);
            return {ok:true, json:async()=>({preset:rows})};
        },
    });
    for (const name of ["field","console"]) {
        vm.runInContext(fs.readFileSync(require.resolve("../modules/control_center/"+name+".js"),"utf8"),context);
    }
    await context.loadCalibration();
    const load = text => get("mic-file").onchange({
        target:{files:[{name:"room.json",text:async()=>text}]},
    });
    await load(JSON.stringify({mic_positions:custom,source_height:27}));
    assert.equal(get("mic-source").textContent,"room.json");
    assert.equal(get("mics").children.length,5);
    for (const bad of ["{","[]",JSON.stringify([...custom.slice(1),[0,null,0]])]) {
        await load(bad);
        assert.match(get("feedback").textContent,/valid|Expected/);
    }
    get("layout").value = "Both";
    get("layout").onchange();
    assert.equal(get("mics").children.length,10);
    await context.command("track");
    assert.deepEqual(request.geometry,custom);
    get("layout").value = "Preset";
    get("layout").onchange();
    await context.command("challenge-start");
    assert.equal(request.geometry,null);
    assert.equal(get("mics").children.length,5);
});
