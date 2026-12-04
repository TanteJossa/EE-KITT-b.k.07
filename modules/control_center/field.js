const get = id => document.getElementById(id);
const field = get("map");
const size = 460;
const keys = new Set();
const directions = {
    ArrowUp: "forward", w: "forward", ArrowDown: "reverse", s: "reverse",
    ArrowLeft: "left", a: "left", ArrowRight: "right", d: "right",
};
let calibration;
let x, y, angle;

function drawCar() {
    get("car").setAttribute("transform", `translate(${x} ${size-y}) rotate(${-angle})`);
    get("car").removeAttribute("hidden");
    get("pose").textContent = `Simulated position · x ${x.toFixed(1)} cm, y ${y.toFixed(1)} cm`;
}

function reset() {
    keys.clear();
    x = 196.5;
    y = 191.5;
    angle = 90;
    drawCar();
}
get("reset").onclick = () => { reset(); field.focus(); };
field.onkeydown = event => {
    if (directions[event.key] && !event.ctrlKey && !event.metaKey && !event.altKey) {
        event.preventDefault();
        keys.add(event.key);
    }
};
window.addEventListener("keyup", event => keys.delete(event.key));
field.onblur = window.onblur = () => keys.clear();
document.addEventListener("visibilitychange", () => keys.clear());
let previous;
function drive(now) {
    const dt = Math.min((now - previous) / 1000 || 0, .05);
    previous = now;
    const active = new Set(Array.from(keys, key => directions[key]));
    const direction = Number(active.has("forward")) - Number(active.has("reverse"));
    if (direction) {
        angle += direction * (Number(active.has("left")) - Number(active.has("right"))) * 95 * dt;
        const radians = angle * Math.PI / 180;
        x = Math.max(0, Math.min(size, x + direction * 75 * dt * Math.cos(radians)));
        y = Math.max(0, Math.min(size, y + direction * 75 * dt * Math.sin(radians)));
        drawCar();
    }
    requestAnimationFrame(drive);
}

function grid() {
    const step = Number(get("grid").value);
    const pattern = get("lines");
    pattern.setAttribute("width", step);
    pattern.setAttribute("height", step);
    pattern.setAttribute("y", size % step);
    get("line").setAttribute("d", `M0 ${step} V0 H${step}`);
}

function svg(tag, attributes) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
    return element;
}

function microphones() {
    const layer = get("mics");
    layer.replaceChildren();
    for (const layout of ["preset", "fitted"]) {
        if (!["both", layout].includes(get("layout").value.toLowerCase())) continue;
        calibration[layout].forEach(([mx, my, mz], index) => {
            const group = svg("g", {transform: `translate(${mx} ${size-my})`});
            const mark = layout === "preset"
                ? svg("circle", {r: 4, fill: "white", stroke: "#236897", "stroke-width": 2})
                : svg("path", {d: "M0 -5 L5 0 0 5 -5 0 Z", fill: "#a9461c"});
            const title = svg("title", {});
            title.textContent = `M${index+1} ${layout} (${mx}, ${my}, ${mz}) cm`;
            const label = svg("text", {x: 6, y: layout === "preset" ? 13 : -5});
            label.textContent = `M${index+1}`;
            group.append(title, mark, label);
            layer.append(group);
        });
    }
}
function row(parent, label, values) {
    const tr = document.createElement("tr");
    for (const value of [label, ...values.map(n => n.toFixed(1))]) {
        tr.insertCell().textContent = value;
    }
    get(parent).append(tr);
}
async function loadCalibration() {
    const response = await fetch("/calibration.json");
    if (!response.ok) throw new Error();
    calibration = await response.json();
    microphones();
    get("layout").onchange = microphones;
    const {positions, errors_cm} = calibration;
    positions.forEach((point, i) => row("errors", point.join(", "), errors_cm.map(group => group[i])));
    row("mean", "Mean", errors_cm.map(group => group.reduce((a,b) => a+b, 0) / group.length));
}
get("grid").onchange = grid;
grid();
reset();
requestAnimationFrame(drive);
loadCalibration().catch(() => { get("status").textContent = "Could not load calibration results."; });

const trail = get("trail");
let trackingRun = 0;
function plotPoints(points) {
    trail.replaceChildren();
    for (const [seconds, px, py] of points) {
        const dot = svg("circle", {cx: px, cy: size-py, r: 3, opacity: .8});
        const title = svg("title", {});
        title.textContent = `${seconds.toFixed(1)} s · (${px}, ${py}) cm`;
        dot.append(title);
        trail.append(dot);
    }
}
async function readJson(path) {
    const response = await fetch(path);
    if (!response.ok) throw new Error("Request failed");
    return response.json();
}
get("play").onclick = async () => {
    const run = ++trackingRun;
    plotPoints([]);
    try {
        const points = await readJson("/api/replay");
        const start = performance.now();
        function frame(now) {
            if (run !== trackingRun) return;
            const elapsed = (now-start)/1000;
            const visible = points.filter(point => point[0] <= elapsed);
            plotPoints(visible);
            const done = visible.length === points.length;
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
            if (run !== trackingRun) return;
            plotPoints(points);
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
