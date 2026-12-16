let challengePollInFlight = false;
let lastChallengeState = "idle";

function challengeActive(state) {
    return ["starting", "probing", "turning", "correcting", "driving",
        "reverse_braking", "braking", "waypoint_wait"].includes(state);
}

function challengeTarget(suffix = "") {
    const x = get("challenge-x" + suffix).valueAsNumber;
    const y = get("challenge-y" + suffix).valueAsNumber;
    return Number.isFinite(x) && Number.isFinite(y) && x >= 0 && x <= size && y >= 0 && y <= size
        ? [x, y] : null;
}

function challengeRoute() {
    const type = document.querySelector('input[name="challenge-type"]:checked').value;
    const destination2 = challengeTarget();
    if (!destination2) return null;
    if (type === "B") {
        const destination3 = challengeTarget("3");
        return destination3 ? {type, targets: [destination2, destination3]} : null;
    }
    return {type, targets: [destination2]};
}

function renderChallengeTarget() {
    const destination2 = challengeTarget();
    const destination3 = challengeTarget("3");
    const showDestination3 =
        document.querySelector('input[name="challenge-type"]:checked').value === "B";
    const marker2 = get("challenge-target");
    const marker3 = get("challenge-target3");
    marker2.setAttribute("cx", destination2 ? destination2[0] : -100);
    marker2.setAttribute("cy", destination2 ? size - destination2[1] : -100);
    marker3.setAttribute("cx", showDestination3 && destination3 ? destination3[0] : -100);
    marker3.setAttribute("cy", showDestination3 && destination3 ? size - destination3[1] : -100);
}

function updateChallengeControls() {
    const active = challengeActive(lastChallengeState);
    const type = document.querySelector('input[name="challenge-type"]:checked').value;
    const route = challengeRoute();
    get("challenge-destination3").hidden = type !== "B";
    get("challenge-map-target-label").hidden = type !== "B";
    get("challenge-destination-label").textContent = type === "B"
        ? "Destination 2 (10-second stop, cm)" : "Destination (cm)";
    get("challenge-instructions").textContent = type === "B"
        ? "Challenge B drives to destination 2, stops for 10 seconds, then continues to destination 3. It plans a 110 cm-radius approach; field clicks set the selected destination."
        : "Place KITT within the field with clear space ahead for the short heading-estimation probe. Connect the car and select a five-channel microphone input. Click the field or enter the destination above.";
    get("challenge-start").textContent = `Start Challenge ${type}`;
    if (mode.value !== "real" || !token) {
        get("challenge-status").textContent = mode.value === "real"
            ? `Connect the real car and select a microphone to start Challenge ${type}.`
            : `Select the real car and connect a microphone to run Challenge ${type}.`;
    }
    get("challenge-start").disabled = busy || active || mode.value !== "real" || !token
        || !get("input").value || !route;
    get("challenge-stop").disabled = busy || !active;
    get("challenge-x").disabled = get("challenge-y").disabled = busy || active;
    get("challenge-x3").disabled = get("challenge-y3").disabled = busy || active;
    get("challenge-map-target").disabled = busy || active;
    for (const radio of document.querySelectorAll('input[name="challenge-type"]'))
        radio.disabled = busy || active || (radio.value !== "A" && radio.value !== "B");
}

async function pollChallengeStatus() {
    if (challengePollInFlight) return;
    if (mode.value !== "real" || !token) {
        lastChallengeState = "idle";
        const type = document.querySelector('input[name="challenge-type"]:checked').value;
        get("challenge-status").textContent = mode.value === "real"
            ? `Connect the real car and select a microphone to start Challenge ${type}.`
            : `Select the real car and connect a microphone to run Challenge ${type}.`;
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
        const wait = Number.isFinite(status.wait_remaining_seconds)
            ? ` · ${status.wait_remaining_seconds.toFixed(1)} s until departure` : "";
        get("challenge-status").textContent = status.message + elapsed + distance + wait;
        if (status.state === "complete" && previousState !== "complete") {
            feedback(`Challenge ${status.challenge_type || "A"} complete.`);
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

get("challenge-start").onclick = () => run("Starting challenge…", async () => {
    const route = challengeRoute();
    if (!route) throw new Error("Enter all route destinations within the field.");
    const geometry = fittedGeometry || (get("layout").value.toLowerCase() === "fitted"
        ? calibration.fitted : null);
    const status = await command("challenge-start", {
        challenge_type: route.type, targets: route.targets, geometry
    });
    lastChallengeState = status.state;
    trackingHardware = true;
    liveTrack();
    get("challenge-status").textContent = status.message;
    feedback(`Challenge ${route.type} started; waiting for a live starting position.`);
});

get("challenge-stop").onclick = () => run("Stopping challenge…", async () => {
    const status = await command("challenge-stop");
    lastChallengeState = status.state;
    trackingHardware = false;
    trackingRun++;
    get("challenge-status").textContent = status.message;
    feedback(`Challenge ${status.challenge_type || "A"} stopped.`);
});

for (const id of ["challenge-x", "challenge-y", "challenge-x3", "challenge-y3"]) {
    get(id).addEventListener("input", renderChallengeTarget);
}
for (const radio of document.querySelectorAll('input[name="challenge-type"]')) {
    radio.addEventListener("change", () => {
        renderChallengeTarget();
        updateChallengeControls();
    });
}
get("challenge-map-target").addEventListener("change", updateChallengeControls);
window.addEventListener("challenge-target-changed", renderChallengeTarget);
mode.addEventListener("change", updateChallengeControls);
get("input").addEventListener("change", updateChallengeControls);
renderChallengeTarget();
updateChallengeControls();
setInterval(pollChallengeStatus, 500);
setInterval(updateChallengeControls, 200);
