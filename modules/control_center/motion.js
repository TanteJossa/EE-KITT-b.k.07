const freshPose = xy => ({xy, heading:Math.PI/2, speed:0, direction:1, active:false, target:false, delay:0});
let motion = freshPose([x,y]);
let correction = [0,0], targetCorrection = [0,0];
let measured = null, observationTime = null, latestArray = null;
let revision = 0, lastTick = performance.now(), simTime = 0;
let pulseTotal, pulseRate, emitted, nextPulse;
let selectedVehicle = mode.value;
let beaconDone;

function beaconSettings(single=false) {
    const count = single ? 1 : get("pulse-count").valueAsNumber, hz = get("pulse-hz").valueAsNumber;
    // console.log(single, count, hz);
    if (!Number.isInteger(count) || count < 1 || count > 100 || !(hz >= 1 && hz <= 10))
        throw new Error("Choose 1–100 pulses at 1–10 Hz.");
    // console.log(count, hz);
    return {count,hz};
}

function beginBurst({count,hz}, continuous=false) {
    pulseTotal=continuous ? Infinity : count; pulseRate=hz; emitted=0; nextPulse=simTime;
    revision++;
    showPulseCount();
}

function captureBeacon(settings) {
    if (mode.value !== "sim") return settings;
    if (pulseTotal === Infinity) return {...settings,hz:pulseRate};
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
        } else {
            const {hz} = await command(continuous ? "beacon-on" : "beacon-burst", settings);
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
    correction = [0,0]; targetCorrection = [0,0];
    lastTick = performance.now();
    get("motion-marks").replaceChildren();
    get("forecast-line").removeAttribute("points");
    if (changedVehicle) {
        clearTimeout(beaconDone);
        get("car").style.display = motion ? "" : "none";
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
window.addEventListener("array-observations", event => {
    if (mode.value !== "real") return;
    const points = event.detail;
    const last = points.at(-1);
    // console.log(points.length, last);
    if (!last || (latestArray && last[0] === latestArray[0])) return;
    // Fix = [seconds, x cm, y cm]. Time gap -> speed.
    const xy = last.slice(1), previous = points.at(-2);
    if (!motion || performance.now()-observationTime > 1200 || last[0] < latestArray?.[0])
        motion = freshPose(xy);
    // The array gives the travel direction. The keys tell if the car reverses.
    const active=new Set(Array.from(keys,k=>directions[k]));
    const throttle=Number(active.has("forward"))-Number(active.has("reverse"));
    if (throttle) motion.direction = throttle < 0 ? -1 : 1;
    const backward = motion.direction < 0;
    const dt = previous && last[0]-previous[0];
    // console.log(previous, last, dt);
    if (dt > 0) {
        const dx=xy[0]-previous[1], dy=xy[1]-previous[2];
        const distance=Math.hypot(dx,dy);
        // console.log(dx, dy, distance);
        // console.log(dx, dy, distance, dt);
        // The body heading stays forward. A negative speed drives backwards.
        const speed=(backward ? -distance : distance)/(100*dt);
        motion.speed = .65*motion.speed + .35*Math.max(-2,Math.min(2,speed));
        if (distance > 1) motion.heading = Math.atan2(dy,dx) + (backward ? Math.PI : 0);
    }
    // Raw fix for comparison
    // motion.xy = xy.slice();
    motion.xy = motion.xy.map((n,i) => n + .4*(xy[i]-n));
    // console.log(xy, motion.xy);
    measured=xy; latestArray=last; observationTime=performance.now();
    revision++;
});

const formatXY = xy => "x "+xy[0].toFixed(1)+" · y "+xy[1].toFixed(1);
function renderMotion(result) {
    const bounded = (n,i) => Math.max(0,Math.min(size,n+correction[i]));
    const path = result.path.map(p => p.map(bounded));
    // console.log(correction, path);
    const now = path[0], future = path.at(-1);
    // console.log(now, future);
    // console.log(measured, now, future);
    get("current").textContent = formatXY(now);
    get("predicted").textContent = formatXY(future)+" (+"+get("horizon").value+" s)";
    if (measured) get("measured").textContent = formatXY(measured)+" · "+((performance.now()-observationTime)/1000).toFixed(1)+" s ago";
    get("velocity").textContent = (motion.speed<0 ? "Reverse speed " : "Speed ")+
        (100*Math.abs(motion.speed)).toFixed(1)+" cm/s · acceleration "+
        (100*result.acceleration).toFixed(1)+" cm/s²";
    const marks=get("motion-marks");
    marks.replaceChildren();
    if (measured) marks.append(svg("circle",{cx:measured[0],cy:size-measured[1],r:12,fill:"none",stroke:"#713c91","stroke-width":2}));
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
    get("pose").textContent = (mode.value==="sim" ? "Simulator" : "Microphone array")+" · "+formatXY(now)+" cm";
}

async function tick() {
    try {
        if (selectedVehicle !== mode.value) clearMotion();
        const now = performance.now();
        // Frame ms -> model seconds. Cap dt after a slow frame.
        const dt = Math.min(.25, Math.max(.001,(now-lastTick)/1000));
        // console.log(now, lastTick, dt);
        lastTick = now;
        if (!motion || document.hidden) return;
        const sim = mode.value === "sim";
        if (!sim && now-observationTime > 1200) {
            get("current").textContent=get("predicted").textContent="Waiting for fresh measurement";
            get("measured").textContent=formatXY(measured)+" · "+((now-observationTime)/1000).toFixed(1)+" s ago";
            get("velocity").textContent="—";
            get("forecast-line").removeAttribute("points");
            get("motion-marks").replaceChildren(svg("circle",{cx:measured[0],cy:size-measured[1],r:12,fill:"none",stroke:"#713c91"}));
            get("car").style.display="none";
            get("pose").textContent="Array measurement is stale.";
            return;
        }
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
            const result=await command("motion",{state:motion,dt:step,horizon:Number(get("horizon").value),throttle,steer,sample});
            // console.log(step, result.state.xy);
            if (version!==revision) return;
            motion=result.state;
            if (sim) {
                simTime+=step;
                [x,y]=motion.xy;
                if (sample) {
                    measured=result.measurement;
                    observationTime=performance.now();
                    // Mic fix minus model -> offset to smooth out.
                    targetCorrection=measured.map((n,i)=>n-motion.xy[i]);
                    emitted++;
                    // console.log(emitted, simTime, pulseRate);
                    nextPulse += 1 / pulseRate;
                    showPulseCount();
                }
                correction=correction.map((n,i)=>n+(1-Math.exp(-step/.3))*(targetCorrection[i]-n));
                // console.log(correction, targetCorrection);
            }
            renderMotion(result);
            remaining-=step;
        }
    } catch (error) {
        get("velocity").textContent="Motion estimate unavailable · "+error.message;
    } finally { setTimeout(tick,55); }
}

clearMotion();
tick();
