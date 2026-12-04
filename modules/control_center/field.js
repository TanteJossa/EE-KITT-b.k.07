const get = id => document.getElementById(id);
const field = get("map");
const size = 460;
// Holding a key can fire keydown more than once. A Set keeps one entry per held key
// until keyup removes it.
const keys = new Set();
const directions = {
    ArrowUp: "forward", w: "forward", ArrowDown: "reverse", s: "reverse",
    ArrowLeft: "left", a: "left", ArrowRight: "right", d: "right",
};

let calibration;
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
    if (get("drive-panel").hidden) return;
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
    // Fixed 10 cm grid for comparing screenshots.
    // pattern.setAttribute("width", 10);
    // pattern.setAttribute("height", 10);
    pattern.setAttribute("width", step);
    pattern.setAttribute("height", step);
    // Shift the grid by the leftover centimetres so a line passes through the bottom
    // edge even when the step doesn't divide the field evenly.
    pattern.setAttribute("y", size % step);
    get("line").setAttribute("d", `M0 ${step} V0 H${step}`);
}

function svg(tag, attributes) {
    // A circle on this board is an SVG element. The namespace tells the browser how to
    // draw it.
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    // console.log(tag, attributes);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    return element;
}

function microphones() {
    const layer = get("mics");
    layer.replaceChildren();
    for (const layout of ["preset", "fitted"]) {
        if (!["both", layout].includes(get("layout").value.toLowerCase())) continue;
        calibration[layout].forEach(([mx, my, mz], index) => {
            // The field starts at the bottom left, but SVG counts y down from the top.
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

function row(parent, label, values) {
    const tr = document.createElement("tr");
    // console.log(label, values);
    for (const value of [label, ...values.map(n => n.toFixed(1))]) {
        tr.insertCell().textContent = value;
    }
    get(parent).append(tr);
}

async function loadCalibration() {
    const response = await fetch("/calibration.json");
    // console.log(response.status, response.ok);
    if (!response.ok) throw new Error();
    calibration = await response.json();
    microphones();
    get("layout").onchange = microphones;
    // errors_cm is grouped by mic layout first, then by recording. Each table row
    // compares the same recording across both layouts.
    const {positions, errors_cm} = calibration;
    // console.log(positions, errors_cm);
    positions.forEach((point, i) => row("errors", point.join(", "), errors_cm.map(group => group[i])));
    row("mean", "Mean", errors_cm.map(group => group.reduce((a,b) => a+b, 0) / group.length));
}

get("grid").onchange = grid;
grid();
reset();

loadCalibration().catch(() => { get("status").textContent = "Could not load calibration results."; });

const trail = get("trail");
// Each replay or live session gets a new number. If an old request finishes late, its
// number tells us to ignore it.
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

get("play").onclick = async () => {
    const run = ++trackingRun;
    plotPoints([]);
    try {
        const points = await readJson("/api/replay");
        const start = performance.now();
        // console.log(run, points.length);
        function frame(now) {
            if (run !== trackingRun) return;
            const elapsed = (now-start)/1000;

            // Only draw the dots that would already have arrived at this point in the replay.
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
    plotPoints([]);
    async function update() {
        if (run !== trackingRun) return;
        try {
            const {points, message} = await readJson("/api/track");
            // console.log(run, points.length, message);
            if (run !== trackingRun) return;
            plotPoints(points);
            window.dispatchEvent(new CustomEvent("array-observations", {detail:points}));
            const last = points.at(-1);
            get("tracking").textContent = last
                ? `Live array · latest at ${last[0]} s · (${last[1]}, ${last[2]}) cm`
                : message;
        } catch {
            if (run === trackingRun) get("tracking").textContent = "Live array unavailable.";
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
