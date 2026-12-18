const freshPose = xy => ({xy, heading:Math.PI/2, speed:0, direction:1, active:false, target:false, delay:0});
let simChallengeTimer = null;
let motion = freshPose([x,y]);
let simOffset = [0,0];
let correction = [0,0], pendingFix = null, suspectFix = null;
const travel = [];
const stillFixes = [];
const maxFixAge = 1200; // milliseconds
let measured = null, observationTime = null, latestArray = null;
let revision = 0, lastTick = performance.now(), simTime = 0;
let pulseTotal, pulseRate, emitted, nextPulse;
let selectedVehicle = mode.value;
let beaconDone;
let activeSignal;
const carrier = get("carrier-hz");
const profile = get("carrier-profile");
const volume = get("beacon-volume");
profile.onchange = () => {
    if (profile.value === "custom") { carrier.focus(); carrier.select(); }
    else carrier.value = profile.value;
};
carrier.oninput = () => {
    profile.value = ["10000","12000","15000"].includes(carrier.value) ? carrier.value : "custom";
};
volume.oninput = () => { get("volume-value").textContent = volume.value + "%"; };
function showVolume() {
    get("sim-volume").hidden = mode.value !== "sim";
}
mode.addEventListener("change", showVolume);
showVolume();

function beaconSettings(single=false) {
    const count = single ? 1 : get("pulse-count").valueAsNumber, hz = get("pulse-hz").valueAsNumber;
    // console.log(single, count, hz);
    if (!Number.isInteger(count) || count < 1 || count > 100 || !(hz >= 1 && hz <= 10))
        throw new Error("Choose 1–100 pulses at 1–10 Hz.");
    // console.log(count, hz);
    const carrier_hz = carrier.valueAsNumber;
    if (!Number.isInteger(carrier_hz) || carrier_hz <= 3000 || carrier_hz > 20000)
        throw new Error("Choose a carrier from 3001 to 20000 Hz.");
    return {count,hz,carrier_hz,volume:volume.valueAsNumber};
}

function beginBurst({count,hz,carrier_hz,volume}, continuous=false) {
    activeSignal = {carrier_hz, volume, hz};
    pulseTotal=continuous ? Infinity : count; pulseRate=hz; emitted=0; nextPulse=simTime;
    revision++;
    showPulseCount();
}

function captureBeacon(settings) {
    if (mode.value !== "sim") return settings;
    if (pulseTotal === Infinity) return {...settings,...activeSignal};
    beginBurst(settings);
    return settings;
}

function showPulseCount() {
    get("pulse-progress").textContent = (pulseTotal === Infinity ? "Continuous · "+emitted : emitted+" / "+pulseTotal)+" pulses · "+pulseRate+" Hz · "+(1000/pulseRate).toFixed(0)+" ms apart"+
        (emitted === pulseTotal ? " · complete" : "");
}

function sendBeacon(continuous) {
    run("Starting beacon…", async () => {
        const settings = beaconSettings(continuous);
        if (mode.value === "sim") {
            beginBurst(settings, continuous);
            get("beacon-config").hidden = false;
            get("beacon-config").textContent = settings.carrier_hz+" Hz at "+settings.volume+"%";
        } else {
            const {hz,carrier_hz} = await command(continuous ? "beacon-on" : "beacon-burst", settings);
            get("beacon-config").hidden = false;
            get("beacon-config").textContent = "Carrier "+carrier_hz+" Hz · 3000 bit/s";
            clearTimeout(beaconDone);
            get("pulse-progress").textContent = (continuous ? "Transmitting continuously" :
                "Timed burst · "+settings.count+" pulses") + " · "+hz.toFixed(2)+" Hz";
            if (!continuous) {
                beaconDone = setTimeout(() => {
                    get("pulse-progress").textContent = "Burst finished.";
                }, 1000*(settings.count-.5)/hz);
            }
        }
        feedback("Beacon started.");
    });
}

get("emit").onclick = () => sendBeacon(false);
get("continuous").onclick = () => sendBeacon(true);
get("stop-beacon").onclick = async () => {
    try {
        if (mode.value === "real") await command("beacon-off");
        clearTimeout(beaconDone);
        get("beacon-config").hidden = true;
        pulseTotal=emitted;
        revision++;
        get("pulse-progress").textContent = "Beacon stopped.";
        feedback("Beacon stopped.");
    } catch (error) { feedback(error.message); }
};

let referenceId = null;
async function selectReference(reuse, auto=false) {
    const channel = Number(get("ref-mic").value) || null;
    const start = get("ref-start"), end = get("ref-end");
    if (reuse && !auto && (!start.validity.valid || !end.validity.valid))
        throw new Error("Enter start and end times inside the recording.");
    const selection = {channel};
    if (reuse && !auto) {
        selection.start_ms = start.valueAsNumber;
        selection.end_ms = end.valueAsNumber;
    }
    // Both trim controls use the same recording.
    const result = reuse
        ? await command("reference-clip",{capture_id:referenceId,...selection})
        : await command("reference",{...captureBeacon({...beaconSettings(true),count:4}),xy:[x,y],...selection});
    referenceId=result.capture_id;
    get("ref-apply").disabled=get("ref-auto").disabled=false;
    start.max=end.max=result.total_ms;
    start.value=result.start_ms;
    end.value=result.end_ms;
    playPreview("ref", result.preview);
    download("ref-download",audioBlob(result.wav),"reference-"+mode.value+"-mic"+result.channel+"-"+Date.now()+".wav");
    const rate=result.pulse_hz === null ? "Pulse rate unavailable" : result.pulse_hz+" pulses/s";
    get("ref-result").textContent = "Mic "+result.channel+" · "+rate+" · spectral peak "+
        result.dominant_hz+" Hz · recording "+result.total_ms.toFixed(1)+" ms";
    feedback("Reference clip ready.");
}

get("reference").onclick = () => run("Capturing a test reference…",()=>selectReference(false));
get("ref-apply").onclick = () => run("Updating the reference clip…",()=>selectReference(true));
get("ref-auto").onclick = () => run("Finding the pulse…",()=>selectReference(true,true));
function clearMotion() {
    revision++;
    const changedVehicle = selectedVehicle !== mode.value;
    selectedVehicle = mode.value;
    motion = selectedVehicle === "sim" ? freshPose([x,y]) : null;
    // console.log(changedVehicle, selectedVehicle);
    measured = observationTime = latestArray = null;
    simOffset = [0,0];
    correction = [0,0];
    pendingFix = suspectFix = null;
    travel.length = stillFixes.length = 0;
    lastTick = performance.now();
    get("motion-marks").replaceChildren();
    get("raw-fix").setAttribute("visibility","hidden");
    get("forecast-line").removeAttribute("points");
    get("car").style.display = motion ? "" : "none";
    if (changedVehicle) {
        clearTimeout(beaconDone);
        get("beacon-config").hidden = true;
        referenceId=null; get("ref-apply").disabled=get("ref-auto").disabled=true;
        get("ref-start").value=get("ref-end").value="";
        clearPreview("ref");
        get("ref-result").textContent="";
        get("ref-download").hidden=true;
        get("pulse-progress").textContent = selectedVehicle === "real" ? "Beacon idle." : "";
    }
    get("measured").textContent = "Waiting for pulse";
    get("current").textContent = get("predicted").textContent = "—";
    get("velocity").textContent = "—";
    if (motion && (pulseTotal === undefined || changedVehicle)) {
        simTime=0;
        beginBurst(beaconSettings());
    }
}

window.addEventListener("car-placed",clearMotion);
mode.addEventListener("change",clearMotion);

const boundPosition = value => Math.max(0, Math.min(size, value));

function measurePosition(xy, at = performance.now()) {
    measured = xy;
    observationTime = at;
    const marker = get("raw-fix");
    marker.setAttribute("cx", xy[0]);
    marker.setAttribute("cy", size-xy[1]);
    marker.setAttribute("visibility", "visible");
    get("measured").textContent = formatXY(xy);
    pendingFix = {xy, at};
}

function stationaryTarget(xy, at) {
    // Smooth only the display. Keep the raw point for checking the microphones.
    if (Math.abs(motion.speed) > .05 || motion.target || motion.active ||
            (typeof lastChallengeState !== "undefined" && challengeActive(lastChallengeState))) {
        stillFixes.length = 0;
        return xy;
    }
    if (stillFixes.length && at-stillFixes.at(-1).at > 600) stillFixes.length = 0;
    stillFixes.push({xy, at});
    if (stillFixes.length > 3) stillFixes.shift();
    if (stillFixes.length < 3) return motion.xy;
    const median = [0,1].map(i => stillFixes.map(p => p.xy[i]).sort((a,b) => a-b)[1]);
    return Math.hypot(median[0]-motion.xy[0], median[1]-motion.xy[1]) < 3
        ? motion.xy : median;
}

window.addEventListener("array-observations", event => {
    if (mode.value !== "real") return;
    const {points, at} = event.detail;
    const last = points.at(-1);
    if (!last || !last.every(Number.isFinite) || performance.now()-at > maxFixAge) return;
    if (latestArray && last[0] === latestArray[0]) return;
    const xy = last.slice(1);
    if (!motion) motion = freshPose(xy);
    latestArray = last;
    measurePosition(xy, at);
    pendingFix.xy = stationaryTarget(xy, at);
});

function positionError(fix, center) {
    // Bring a delayed microphone fix forward using only model travel.
    // Including earlier corrections here would count the same error twice.
    const delta = fix.xy.map((n,i) => n-center[i]);
    for (const {end, duration, displacement} of travel) {
        const fraction = Math.max(0, Math.min(1, (end-fix.at)/duration));
        for (let i=0; i<2; i++) delta[i] += fraction*displacement[i];
    }
    return delta;
}

function correctPosition(result, dt, sim) {
    const xy = result.state.xy;
    const center = xy.map((n,i) => boundPosition(n+simOffset[i]));
    const now = performance.now();
    if (pendingFix && now-pendingFix.at <= maxFixAge) {
        const error = positionError(pendingFix, center);
        // Ignore small jitter. Require a second consistent fix for a large jump.
        const distance = Math.hypot(...error);
        const confirmed = suspectFix && pendingFix.at-suspectFix.at <= maxFixAge
            && Math.hypot(...error.map((n,i) => n-suspectFix.error[i])) < 20;
        suspectFix = distance > 45 ? {at:pendingFix.at, error} : null;
        correction = distance < 1 || (suspectFix && !confirmed) ? [0,0] : error;
    }
    pendingFix = null;
    if (now-observationTime > maxFixAge) correction = [0,0];
    // Ease a fixed field-space error away while the car keeps driving.
    const gain = Math.min(1-Math.exp(-dt/.22), 90*dt/Math.max(1,Math.hypot(...correction)));
    const offset = center.map((n,i) => boundPosition(n+gain*correction[i])-xy[i]);
    correction = correction.map(n => n*(1-gain));
    result.path = result.path.map(point => point.map((n,i) => boundPosition(n+offset[i])));
    // Simulated audio must still be generated from the true vehicle pose.
    if (sim) simOffset = offset;
    else result.state.xy = result.path[0];
}

const formatXY = xy => "x "+xy[0].toFixed(1)+" · y "+xy[1].toFixed(1);
function renderMotion(result) {
    const path = result.path;
    const now = path[0], future = path.at(-1);
    // console.log(now, future);
    // console.log(measured, now, future);
    get("current").textContent = formatXY(now);
    get("predicted").textContent = formatXY(future)+" (+"+get("horizon").value+" s)";
    if (measured) get("measured").textContent = formatXY(measured)+" · "+((performance.now()-observationTime)/1000).toFixed(1)+" s ago";
    get("velocity").textContent = (motion.speed<0 ? "Model reverse speed " : "Model speed ")+
        (100*Math.abs(motion.speed)).toFixed(1)+" cm/s · acceleration "+
        (100*result.acceleration).toFixed(1)+" cm/s²";
    const marks=get("motion-marks");
    marks.replaceChildren();
    // One prediction dot every horizon/8.
    for (const [px, py] of path.slice(1)) {
        marks.append(svg("circle", {cx:px, cy:size-py, r:2.8, fill:"#c62828"}));
    }
    get("forecast-line").setAttribute("points",path.map(([px,py]) => px+","+(size-py)).join(" "));
    // Heading is the body direction. Negative speed reverses along that heading.
    const degrees=motion.heading*180/Math.PI;
    // console.log(motion.heading, motion.speed, degrees);
    get("car").style.display="";
    get("car").removeAttribute("hidden");
    get("car").setAttribute("transform",`translate(${now[0]} ${size-now[1]}) rotate(${-degrees})`);
    const source = mode.value==="sim" ? "Simulator" :
        performance.now()-observationTime > maxFixAge ? "Model only · last fix is stale" : "Motion model";
    get("pose").textContent = source+" · "+formatXY(now)+" cm";
}

async function tick() {
    try {
        if (selectedVehicle !== mode.value) clearMotion();
        const now = performance.now();
        // Frame ms -> model seconds. Cap dt after a slow frame.
        const dt = Math.min(.25, Math.max(.001,(now-lastTick)/1000));
        // console.log(now, lastTick, dt);
        lastTick = now;
        if (!motion || document.hidden || simChallengeTimer !== null) return;
        const sim = mode.value === "sim";
        const active=new Set(Array.from(keys,k=>directions[k]));
        const throttle=Number(active.has("forward"))-Number(active.has("reverse"));
        const steer=Number(active.has("left"))-Number(active.has("right"));
        let remaining=dt;
        // console.log(remaining, throttle, steer);
        // Reset or new burst -> skip stale reply.
        const version=revision;
        while (remaining > .00001) {
            const pending=sim && emitted<pulseTotal;

            // Split at pulse time so the fix lands on time.
            const step=pending ? Math.min(remaining,Math.max(.00001,nextPulse-simTime)) : remaining;
            const sample=pending && simTime+step>=nextPulse-1e-8;
            // console.log(simTime, nextPulse, step, sample);
            const result=await command("motion",{state:motion,dt:step,horizon:Number(get("horizon").value),throttle,steer,sample,...(sample ? activeSignal : {})});
            // console.log(step, result.state.xy);
            if (version!==revision) return;
            if (!sim) {
                travel.push({end:now, duration:step*1000,
                    displacement:result.state.xy.map((n,i) => n-motion.xy[i])});
                while (travel.length && travel[0].end < now-maxFixAge) travel.shift();
            }
            motion=result.state;
            if (sim) {
                simTime+=step;
                [x,y]=motion.xy;
                if (sample) {
                    if (result.measurement) measurePosition(result.measurement);
                    emitted++;
                    // console.log(emitted, simTime, pulseRate);
                    nextPulse += 1 / pulseRate;
                    showPulseCount();
                }
            }
            correctPosition(result, step, sim);
            renderMotion(result);
            remaining-=step;
        }
    } catch (error) {
        get("velocity").textContent="Motion estimate unavailable · "+error.message;
    } finally { setTimeout(tick,55); }
}

clearMotion();
tick();
