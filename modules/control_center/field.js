const get = id => document.getElementById(id);
const field = get("map");
const size = 460;
// Held key repeats -> Set keeps it once.
const keys = new Set();
const directions = {
    ArrowUp: "forward", w: "forward", ArrowDown: "reverse", s: "reverse",
    ArrowLeft: "left", a: "left", ArrowRight: "right", d: "right",
};

const calibration = {preset:[], fitted:null};
let customName = "";

function selectedGeometry() {
    return get("layout").value === "Preset" ? null : calibration.fitted;
}

function useGeometry(positions, name, layout = "Fitted") {
    calibration.fitted = positions;
    customName = name;
    get("fitted-option").disabled = get("both-option").disabled = false;
    get("layout").value = layout;
    microphones();
}
let x, y, angle;

function drawCar() {
    window.dispatchEvent(new Event("car-placed"));
    get("car").setAttribute("transform", `translate(${x} ${size-y}) rotate(${-angle})`);
    get("car").removeAttribute("hidden");
    get("pose").textContent = `Simulated position · x ${x.toFixed(1)} cm, y ${y.toFixed(1)} cm`;
}

function reset() {
    keys.clear();
    x = 196.5;
    y = 191.5;
    angle = 90;
    // console.log(x, y, angle);
    drawCar();
}

get("reset").onclick = () => { reset(); field.focus(); };
field.onkeydown = event => {
    if (directions[event.key] && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        keys.add(event.key);
        // console.log(event.key, keys);
    }
};

window.addEventListener("keyup", event => keys.delete(event.key));
field.onblur = window.onblur = () => keys.clear();
document.addEventListener("visibilitychange", () => keys.clear());
function grid() {
    const step = Number(get("grid").value);
    // console.log(size, step);
    const pattern = get("lines");
    // console.log(step, size % step);
    // Same grid for both screenshots
    // pattern.setAttribute("width", 10);
    // pattern.setAttribute("height", 10);
    pattern.setAttribute("width", step);
    pattern.setAttribute("height", step);
    // Leftover cm -> shift grid onto bottom edge.
    pattern.setAttribute("y", size % step);
    get("line").setAttribute("d", `M0 ${step} V0 H${step}`);
}

function svg(tag, attributes) {
    // SVG namespace so the browser draws the shape.
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    // console.log(tag, attributes);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    return element;
}

function microphones() {
    const layer = get("mics");
    layer.replaceChildren();
    get("custom-key").hidden = !selectedGeometry();
    get("mic-source").textContent = selectedGeometry() ? customName : "Preset array";
    for (const layout of ["preset", "fitted"]) {
        if (!["both", layout].includes(get("layout").value.toLowerCase())) continue;
        calibration[layout]?.forEach(([mx, my, mz], index) => {
            // Field y goes up. SVG y goes down.
            const group = svg("g", {transform: `translate(${mx} ${size-my})`});
            // console.log(index, mx, my, mz);
            const mark = layout === "preset"
                ? svg("circle", {r: 4, fill: "white", stroke: "#236897", "stroke-width": 2})
                : svg("path", {d: "M0 -5 L5 0 0 5 -5 0 Z", fill: "#a9461c"});
            const title = svg("title", {});
            title.textContent = `M${index+1} ${layout} (${mx}, ${my}, ${mz}) cm`;
            // console.log(layout, title.textContent);
            const label = svg("text", {x: 6, y: layout === "preset" ? 13 : -5});
            label.textContent = `M${index+1}`;
            group.append(title, mark, label);
            layer.append(group);
        });
    }
}

get("layout").onchange = microphones;

async function loadCalibration() {
    const layouts = await readJson("/calibration.json");
    calibration.preset = layouts.preset;
    if (layouts.fitted && !calibration.fitted) useGeometry(layouts.fitted, layouts.name);
    else microphones();
}

get("grid").onchange = grid;
grid();
reset();

loadCalibration().catch(() => { get("status").textContent = "Could not load calibration results."; });

const trail = get("trail");
// New run ID -> ignore late replies from the old run.
let trackingRun = 0;
function plotPoints(points) {
    trail.replaceChildren();
    for (const [seconds, px, py] of points) {
        // console.log(seconds, px, py);
        const dot = svg("circle", {cx: px, cy: size-py, r: 3, opacity: .8});
        const title = svg("title", {});
        title.textContent = `${seconds.toFixed(1)} s · (${px}, ${py}) cm`;
        // console.log(seconds, px, py);
        dot.append(title);
        trail.append(dot);
    }
}

async function readJson(path) {
    const response = await fetch(path);
    // console.log(path, response.status);
    if (!response.ok) throw new Error("Request failed");
    return response.json();
}

function showMicCheck(info) {
    get("mic-check").hidden = !info?.levels;
    if (!info?.levels) return;
    const rows = get("mic-levels");
    rows.replaceChildren();
    info.levels.forEach((level,i) => {
        const row = rows.insertRow();
        row.insertCell().textContent = "M"+(i+1);
        row.insertCell().textContent = level.toFixed(1);
        row.insertCell().textContent = info.match ? info.match[i].toFixed(2) : "n/a";
    });
    const details = [];
    if (info.band_percent != null)
        details.push(info.band_percent+"% of signal energy near "+info.carrier_hz+" Hz");
    if (info.rms_samples != null)
        details.push("Delay error "+info.rms_samples+" samples RMS");
    get("pulse-check").textContent = details.join(" / ");
}

get("play").onclick = async () => {
    showMicCheck(null);
    const run = ++trackingRun;
    plotPoints([]);
    try {
        const points = await readJson("/api/replay");
        const start = performance.now();
        // console.log(run, points.length);
        function frame(now) {
            if (run !== trackingRun) return;
            const elapsed = (now-start)/1000;

            // Replay clock decides which dots are visible.
            const visible = points.filter(point => point[0] <= elapsed);
            plotPoints(visible);
            const done = visible.length === points.length;
            // console.log(elapsed, visible.length, done);
            get("tracking").textContent = `Center recording · ${visible.length} estimates · ${done ? "finished" : elapsed.toFixed(1)+" s"}`;
            if (!done) requestAnimationFrame(frame);
        }
        frame(start);
    } catch {
        if (run === trackingRun) get("tracking").textContent = "Recording unavailable.";
    }
};

async function liveTrack() {
    const run = ++trackingRun;
    showMicCheck(null);
    plotPoints([]);
    async function update() {
        if (run !== trackingRun) return;
        try {
            const requested = performance.now();
            const {points, message, age_s, diagnostics} = await readJson("/api/track");
            // console.log(run, points.length, message);
            if (run !== trackingRun) return;
            plotPoints(points);
            showMicCheck(diagnostics);
            // Approximate the server snapshot time by the request midpoint.
            const at = (requested + performance.now()) / 2 - 1000 * age_s;
            window.dispatchEvent(new CustomEvent("array-observations", {detail:{points, at}}));
            const last = points.at(-1);
            get("tracking").textContent = diagnostics?.message && message !== "Accepted"
                ? "No new fix. "+message
                : last ? `Live array · latest at ${last[0]} s · (${last[1]}, ${last[2]}) cm`
                : message;
        } catch {
            if (run === trackingRun) {
                showMicCheck(null);
                get("tracking").textContent = "Live array unavailable.";
            }
        }
        if (run === trackingRun) setTimeout(update, 200);
    }
    await update();
}

get("live").onclick = liveTrack;
readJson("/api/status").then(status => {
    if (status.live) {
        get("live").disabled = false;
        get("live").textContent = `Live array (${status.mic_layout})`;
        liveTrack();
    }
}).catch(() => { get("tracking").textContent = "Controller server unavailable."; });
