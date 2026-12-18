const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync(require.resolve("../modules/control_center/motion.js"), "utf8");

function tracker() {
    // Load the browser script with a manual clock and no background ticks.
    const element = {style:{}, setAttribute(){}, removeAttribute(){}, replaceChildren(){}, addEventListener(){}};
    const context = vm.createContext({
        size:460, x:100, y:100, mode:{...element,value:"real"},
        window:element, get:()=>element, setTimeout(){},
        performance:{now:()=>1000},
    });
    vm.runInContext(source, context);
    return context;
}

function frame(ctx, xy, sim=false) {
    const result = {state:{xy}, path:[xy,[xy[0]+5,xy[1]]]};
    ctx.correctPosition(result,.1,sim);
    return result;
}

test("correct both axes and forecast without moving the audio source", () => {
    const ctx = tracker();
    ctx.measurePosition([112,116]);
    let result = frame(ctx,[100,100],true);
    assert.ok(result.path[0][0]>100 && result.path[0][0]<112);
    for (let i=0;i<9;i++) result = frame(ctx,[100,100],true);
    const [x,y] = result.path[0];
    assert.ok(Math.hypot(x-112,y-116)<.3);
    assert.equal(result.path[1][0]-x,5);
    assert.deepEqual(result.state.xy,[100,100]);
});

test("a delayed fix on a moving car preserves travel in either direction", () => {
    for (const sign of [-1,1]) {
        const ctx = tracker();
        vm.runInContext('travel.push({end:1000,duration:200,displacement:[0,'+20*sign+']})',ctx);
        ctx.measurePosition([100,100],900);
        const xy = [100,100+10*sign];
        assert.deepEqual(frame(ctx,xy).state.xy,xy);
    }
});

test("ignore jitter, stale observations and isolated jumps, accept confirmed relocation", () => {
    const ctx = tracker();
    const xy = [100,100];
    for (const [fix,at] of [[[100.5,100],900],[[110,100],-500],[[250,200],950]]) {
        ctx.measurePosition(fix,at);
        assert.deepEqual(frame(ctx,xy).state.xy,xy);
    }
    ctx.measurePosition([251,200],1000);
    const [x,y] = frame(ctx,xy).state.xy;
    assert.ok(x>100 && y>100 && Math.hypot(x-100,y-100)<=9.001);
});

test("stationary display ignores jitter and a single bad fix but follows repeated displacement", () => {
    const ctx = tracker();
    vm.runInContext("motion = freshPose([100,100])", ctx);
    for (const [i, x] of [101,99,130,101,99].entries()) {
        assert.equal(ctx.stationaryTarget([x,100],i*200)[0],100);
    }
    ctx.stationaryTarget([112,100],1000);
    assert.equal(ctx.stationaryTarget([113,100],1200)[0],112);
});

test("forward and reverse motion bypass stationary filtering", () => {
    const ctx = tracker();
    vm.runInContext("motion = freshPose([100,100])", ctx);
    for (const speed of [-.3,.3]) {
        vm.runInContext("motion.speed = "+speed,ctx);
        assert.equal(ctx.stationaryTarget([110,100],200)[0],110);
    }
});
