let challengePollInFlight = false;
let lastChallengeState = "idle";

function challengeActive(state) {
    return ["starting", "probing", "turning", "correcting", "driving",
        "reverse_braking", "braking"].includes(state);
}

function challengeTarget() {
    const x = get("challenge-x").valueAsNumber;
    const y = get("challenge-y").valueAsNumber;
    return Number.isFinite(x) && Number.isFinite(y) && x >= 0 && x <= size && y >= 0 && y <= size
        ? [x, y] : null;
}

function renderChallengeTarget() {
    const target = challengeTarget();
    const marker = get("challenge-target");
    marker.setAttribute("cx", target ? target[0] : -100);
    marker.setAttribute("cy", target ? size - target[1] : -100);
}

function updateChallengeControls() {
    const active = challengeActive(lastChallengeState);
    get("challenge-start").disabled = busy || active || mode.value !== "real" || !token
        || !get("input").value || !challengeTarget();
    get("challenge-stop").disabled = busy || !active;
    get("challenge-x").disabled = get("challenge-y").disabled = busy || active;
    document.querySelector('input[name="challenge-type"][value="A"]').disabled = busy || active;
}

async function pollChallengeStatus() {
    if (challengePollInFlight) return;
    if (mode.value !== "real" || !token) {
        lastChallengeState = "idle";
        get("challenge-status").textContent = mode.value === "real"
            ? "Connect the real car and select a microphone to start Challenge A."
            : "Select the real car and connect a microphone to run Challenge A.";
        updateChallengeControls();
        return;
    }
    challengePollInFlight = true;
    try {
        const status = await command("challenge-status");
        const previousState = lastChallengeState;
        lastChallengeState = status.state;
        const elapsed = Number.isFinite(status.elapsed) ? ` · ${status.elapsed.toFixed(1)} s` : "";
        const distance = Number.isFinite(status.distance_cm)
            ? ` · ${status.distance_cm.toFixed(1)} cm remaining` : "";
        const stopping = Number.isFinite(status.stopping_distance_cm)
            ? ` · predicted roll ${status.stopping_distance_cm.toFixed(1)} cm` : "";
        get("challenge-status").textContent = status.message + elapsed + distance + stopping;
        if (status.state === "complete" && previousState !== "complete") {
            feedback("Challenge A complete.");
        }
        if (challengeActive(previousState) && !challengeActive(status.state)) {
            trackingHardware = false;
            trackingRun++;
        }
    } catch (error) {
        get("challenge-status").textContent = error.message;
    } finally {
        challengePollInFlight = false;
        updateChallengeControls();
    }
}

get("challenge-start").onclick = () => run("Starting Challenge A…", async () => {
    if (document.querySelector('input[name="challenge-type"]:checked').value !== "A")
        throw new Error("Only Challenge A is available.");
    const target = challengeTarget();
    if (!target) throw new Error("Enter a destination within the field.");
    const geometry = fittedGeometry || (get("layout").value.toLowerCase() === "fitted"
        ? calibration.fitted : null);
    const status = await command("challenge-start", {target, geometry});
    lastChallengeState = status.state;
    trackingHardware = true;
    liveTrack();
    get("challenge-status").textContent = status.message;
    feedback("Challenge A started; waiting for a live starting position.");
});

get("challenge-stop").onclick = () => run("Stopping Challenge A…", async () => {
    const status = await command("challenge-stop");
    lastChallengeState = status.state;
    trackingHardware = false;
    trackingRun++;
    get("challenge-status").textContent = status.message;
    feedback("Challenge A stopped.");
});

for (const id of ["challenge-x", "challenge-y"]) {
    get(id).addEventListener("input", renderChallengeTarget);
}
window.addEventListener("challenge-target-changed", renderChallengeTarget);
mode.addEventListener("change", updateChallengeControls);
get("input").addEventListener("change", updateChallengeControls);
renderChallengeTarget();
updateChallengeControls();
setInterval(pollChallengeStatus, 500);
setInterval(updateChallengeControls, 200);
