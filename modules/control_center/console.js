const mode = get("mode");
const feedback = text => { get("feedback").textContent = text; };
// Open port -> this tab gets the drive token.
let token = sessionStorage.getItem("kitt-control") || "";
let positions = [], delays = [], trackingHardware = false;
let busy = false, sending = false, moving = false;
let originalLayout, fittedGeometry;
async function command(action, fields = {}) {
    // Empty = no mic. "0" = first device.
    const input = get("input").value;
    // console.log(action, mode.value, input);
    const response = await fetch("/api/control", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({action, mode:mode.value, token, input:input ? Number(input) : null, ...fields})
    });
    const data = await response.json();
    // console.log(action, response.status);
    if (!response.ok) throw new Error(data.error || "Request failed");
    return data;
}

function buttons() {
    const real = mode.value === "real";
    const ready = !real || Boolean(token && get("input").value);
    // console.log(real, ready, busy);
    get("record").disabled = get("measure").disabled = busy || !ready;
    get("reference").disabled = busy || !ready;
    get("continuous").disabled = get("stop-beacon").disabled = busy || (real && !token);
    get("fit").disabled = busy || positions.length < 4;
    get("connect").textContent = token ? "Disconnect" : "Connect";
    get("connect").disabled = busy || !(token || get("port").value);
    get("serial-send").disabled = busy || !real || !token;
    get("port").disabled = Boolean(token);
    get("scan").disabled = busy;
    mode.disabled = busy;
    get("clear").disabled = busy;
    get("reset").hidden = real;
    get("car").style.display = real ? "none" : "";
}

async function run(message, operation) {
    if (busy) return;
    busy = true;
    // console.log(busy, moving, sending);
    keys.clear();
    buttons();
    feedback(message);
    try { await operation(); } catch (error) { feedback(error.message); }
    finally { busy = false; buttons(); }
}

function selectDevices(id, rows, empty) {
    const select = get(id);
    const previous = select.value;
    // console.log(id, previous, rows);
    select.replaceChildren(...rows.map(row => new Option(row.name, row.id)));
    // select.replaceChildren();
    // for (const row of rows) select.add(new Option(row.name, row.id));
    if (!rows.length) select.add(new Option(empty,""));
    if (rows.some(row => String(row.id) === previous)) select.value = previous;
}

async function scan() {
    const data = await readJson("/api/devices");
    // console.log(data.ports, data.inputs);
    const ports = data.ports.map(port => {
        const device = data.bluetooth.find(item => item.ports.includes(port.id));
        // console.log(port.id, device?.name);
        return {id:port.id, name:port.id+" · "+(device ? device.name : port.name),
            paired:Boolean(device)};
    });
    // Paired COM port first. Windows sometimes lists incoming first.
    ports.sort((a,b) => Number(b.paired)-Number(a.paired));
    selectDevices("port", ports, "No COM ports found");
    selectDevices("input", [{id:"", name:"No microphone"}, ...data.inputs], "No microphone");
    const devices = data.bluetooth.map(b => b.name+" ("+(b.connected ? "connected" : "known")+
        (b.ports.length ? ", "+b.ports.join(", ") : "")+")");
    get("devices").textContent = "Bluetooth · "+(devices.join(" / ") || "No known classic Bluetooth devices found.")+
        " "+data.warnings.join(" ");
    feedback(data.ports.length+" serial ports and "+data.inputs.length+" compatible audio inputs found.");
}

get("scan").onclick = () => run("Scanning devices…", scan);
get("input").onchange = buttons;
get("serial-form").onsubmit = event => {
    event.preventDefault();
    run("Reading serial reply…", async () => {
        const query = get("serial-command").value;
        get("serial-reply").textContent = "";
        const result = await command("serial-query", {query});
        // console.log(query, result.reply);
        get("serial-reply").textContent = result.reply;
        feedback("Received reply to "+query+".");
    });
};

async function disconnect() {
    await command("disconnect", {mode:"real"});
    get("beacon-config").hidden = true;
    get("serial-reply").textContent = "";
    token = "";
    sessionStorage.removeItem("kitt-control");
    trackingHardware = false;
    // console.log(mode.value, trackingHardware);
    get("pulse-progress").textContent = "Beacon stopped.";
    trackingRun++;
    plotPoints([]);
}

get("connect").onclick = () => run("Updating connection…", async () => {
    if (token) { await disconnect(); feedback("Car disconnected."); }
    else {

        // Firmware reply = car answered.
        const result = await command("connect", {port:get("port").value});
        get("beacon-config").hidden = false;
        get("beacon-config").textContent = "Configured carrier "+result.carrier_hz+" Hz · bit rate "+result.bit_hz+" bit/s";
        token = result.token;
        sessionStorage.setItem("kitt-control", token);
        get("serial-reply").textContent = result.firmware;
        feedback("KITT replied on "+get("port").value+".");
    }
});

function clearMeasurements() {
    positions = []; delays = []; fittedGeometry = null;
    // console.log(positions.length, delays.length);
    get("points").replaceChildren();
    get("geometry").hidden = true;
    get("fit-name").textContent = get("fitted-option").textContent = "Willem example";
    get("layout").value = "Preset";
    if (calibration) microphones();
    if (originalLayout) { calibration.fitted = originalLayout; microphones(); }
}

mode.onchange = () => run("Switching vehicle…", async () => {
    if (mode.value === "sim" && token) {
        try { await disconnect(); } catch (error) { mode.value = "real"; throw error; }
    }
    clearMeasurements();
    get("download").hidden = true;
    clearPreview("record");
    get("hardware").hidden = mode.value !== "real";
    if (mode.value === "real") {
        get("pose").textContent = "Real car · position available from the live array";
        await scan();
    } else { drawCar(); feedback("Simulator ready."); }
});

for (const tab of document.querySelectorAll("[data-task]")) {
    tab.onclick = () => {
        keys.clear();
        for (const item of document.querySelectorAll("[data-task]")) {
            item.setAttribute("aria-pressed", String(item === tab));
            get(item.dataset.task+"-panel").hidden = item !== tab;
        }
        if (tab.dataset.task === "drive") field.focus();
    };
}

async function sendDrive() {
    if (sending || mode.value !== "real" || !token || busy) return;
    const active = new Set(Array.from(keys, k => directions[k]));
    const throttle = Number(active.has("forward"))-Number(active.has("reverse"));
    const steer = Number(active.has("left"))-Number(active.has("right"));
    // console.log(keys.size, throttle, steer);
    // console.log(active, throttle, steer);
    if (!throttle && !steer && !moving) return;
    sending = true;
    moving = Boolean(throttle || steer);
    try { await command("drive", {throttle,steer}); }
    catch (error) { keys.clear(); feedback(error.message); }
    finally { sending = false; }
}

setInterval(sendDrive, 100);
window.addEventListener("keyup", sendDrive);
window.addEventListener("pagehide", () => {
    if (token) fetch("/api/control", {method:"POST", headers:{"Content-Type":"application/json"},
        keepalive:true, body:JSON.stringify({action:"disconnect", mode:"real", token})});
    sessionStorage.removeItem("kitt-control");
});

function download(id, blob, name) {
    const link = get(id);
    if (link.href) URL.revokeObjectURL(link.href);
    link.href = URL.createObjectURL(blob);
    link.download = name;
    // console.log(name, blob.size, blob.type);
    link.hidden = false;
}

function audioBlob(encoded) {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    return new Blob([bytes], {type:"audio/wav"});
}

function clearPreview(id) {
    const player = get(id+"-player");
    if (player.hasAttribute("src")) {
        URL.revokeObjectURL(player.src);
        player.removeAttribute("src");
        player.load();
    }
    get(id+"-listen").hidden = true;
}

function playPreview(id, encoded) {
    clearPreview(id);
    get(id+"-player").src = URL.createObjectURL(audioBlob(encoded));
    get(id+"-listen").hidden = false;
}

get("record").onclick = () => run("Capturing five channels…", async () => {
    const result = await command("record", {xy:[x,y], ...beaconSettings()});
    download("download", audioBlob(result.wav), "kitt-"+mode.value+"-"+Date.now()+".wav");
    get("record-preview-label").textContent = "Mic "+result.channel+" at quarter speed";
    playPreview("record", result.preview);
    feedback(result.seconds+" s recorded · five channels · WAV ready.");
    if (mode.value === "real") { trackingHardware = false; trackingRun++; }
});

get("measure").onclick = () => run("Measuring beacon pulses…", async () => {
    const xy = [get("cx").valueAsNumber, get("cy").valueAsNumber];
    // console.log(xy, positions.length);
    if (!xy.every(n => n >= 0 && n <= size)) throw new Error("Enter X and Y between 0 and 460 cm.");
    if (positions.some(p => p[0] === xy[0] && p[1] === xy[1])) throw new Error("Choose a new position.");
    const result = await command("measure", {xy});
    if (mode.value === "sim") { [x,y] = xy; drawCar(); }
    else { trackingHardware = false; trackingRun++; }
    // Same index = same capture in positions and delays.
    // console.log(xy, result.delays);
    positions.push(xy);
    delays.push(result.delays);
    const li = document.createElement("li");
    li.textContent = xy.join(", ")+" cm";
    get("points").append(li);
    feedback(positions.length+" calibration points captured.");
});

get("clear").onclick = () => { clearMeasurements(); buttons(); feedback("Calibration points cleared."); };
get("fit").onclick = () => run("Fitting five microphone positions…", async () => {
    const result = await command("fit", {positions,delays});
    // console.log(positions, result.mic_positions, result.rms_samples);
    originalLayout ??= calibration.fitted;
    fittedGeometry = result.mic_positions;
    // console.log(positions.length, fittedGeometry);
    calibration.fitted = fittedGeometry;
    get("fit-name").textContent = get("fitted-option").textContent = "Session fit";
    get("layout").value = "Both"; microphones();
    download("geometry", new Blob([JSON.stringify(result,null,2)], {type:"application/json"}), "mic-positions.json");
    feedback("Fit displayed on the map. RMS timing residuals (samples) · "+result.rms_samples.join(", "));
});

const hardwareTrack = document.createElement("button");
hardwareTrack.textContent = "Track connected car";
get("live").after(hardwareTrack);
hardwareTrack.onclick = () => run("Updating live tracking…", async () => {
    await command(trackingHardware ? "end-track" : "track", {geometry:fittedGeometry});
    trackingHardware = !trackingHardware;
    if (trackingHardware) liveTrack();
    else { trackingRun++; get("tracking").textContent = "Tracking stopped."; }
    feedback(trackingHardware ? "Live tracking started." : "Tracking stopped.");
});

const updateTrackingControl = () => {
    hardwareTrack.hidden = mode.value !== "real";
    hardwareTrack.disabled = busy || !token || !get("input").value;
    // console.log(trackingHardware, hardwareTrack.disabled);
    hardwareTrack.textContent = trackingHardware ? "Stop tracking" : "Track connected car";
};

setInterval(updateTrackingControl, 200);
updateTrackingControl();
buttons();

let gesture;
function boardPoint(event) {

    // Screen pixels -> field cm, even after resize.
    const point = new DOMPoint(event.clientX,event.clientY).matrixTransform(field.getScreenCTM().inverse());
    // console.log(point.x, point.y);
    return [point.x,size-point.y].map(n => Math.round(Math.max(0, Math.min(size,n))));
}

function pointAt(xy) {
    get("pick").setAttribute("cx", xy[0]);
    get("pick").setAttribute("cy", size-xy[1]);
}

field.addEventListener("pointerdown", event => {
    if (busy || event.button !== 0 || !event.isPrimary) return;
    const xy = boardPoint(event);
    field.focus();
    if (!get("calibrate-panel").hidden) {
        [get("cx").value,get("cy").value] = xy;
        pointAt(xy);
        return;
    }
    if (get("drive-panel").hidden || (mode.value === "real" && !token)) return;
    // Catch release outside the board too, or steering sticks.
    field.setPointerCapture(event.pointerId);
    gesture = {id:event.pointerId, xy};
    // console.log(gesture.id, gesture.xy);
    if (mode.value === "sim") { [x,y] = xy; drawCar(); }
});

field.addEventListener("pointermove", event => {
    const xy = boardPoint(event);
    get("pointer").textContent = "Field cursor · x "+xy[0]+" cm, y "+xy[1]+" cm";
    if (!gesture || event.pointerId !== gesture.id) return;
    if (mode.value === "sim") { [x,y] = xy; drawCar(); return; }
    keys.clear();
    const dx = xy[0]-gesture.xy[0], dy = xy[1]-gesture.xy[1];
    // console.log(dx, dy, gesture.xy);
    // console.log(xy, dx, dy);
    if (Math.abs(dy) > 12) keys.add(dy > 0 ? "w" : "s");
    if (Math.abs(dx) > 12) keys.add(dx > 0 ? "d" : "a");
});

function releaseBoard() {
    if (!gesture) return;
    gesture = null;
    keys.clear();
    sendDrive();
}

for (const name of ["pointerup","pointercancel","lostpointercapture","blur"]) field.addEventListener(name, releaseBoard);
window.addEventListener("blur",releaseBoard);
