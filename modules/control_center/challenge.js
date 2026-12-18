let challengePollInFlight = false;
let lastChallengeState = "idle";
let simChallenge = null;
let simChallengeTimer = null;
let simChallengeBusy = false;
const REVERSE_BRAKE_DURATION_MS = 500;

function challengeWrapAngle(angle) {
    return (angle + Math.PI) % (2 * Math.PI) - Math.PI;
}

function challengeStatus(state, message, details = {}) {
    const status = {state, message, elapsed: simChallenge
        ? (performance.now() - simChallenge.startedAt) / 1000 : 0, ...details};
    lastChallengeState = state;
    get("challenge-status").textContent = status.message
        + ` · ${status.elapsed.toFixed(1)} s`
        + (Number.isFinite(status.distance_cm)
            ? ` · ${status.distance_cm.toFixed(1)} cm remaining` : "");
    return status;
}

function challengeStopSimulation(message = "Challenge stopped.") {
    if (simChallengeTimer) clearInterval(simChallengeTimer);
    simChallengeTimer = null;
    simChallenge = null;
    simChallengeBusy = false;
    keys.clear();
    lastChallengeState = "stopped";
    get("challenge-status").textContent = message;
    updateChallengeControls();
}

async function advanceSimulationChallenge(throttle, steer) {
    if (!motion) return null;
    const result = await command("motion", {
        state: motion,
        dt: .1,
        horizon: .5,
        throttle,
        steer,
        sample: false,
    });
    motion = result.state;
    [x, y] = motion.xy;
    renderMotion(result);
    return result;
}

async function runSimulationChallenge() {
    if (!simChallenge) return;
    if (simChallengeBusy) return;
    simChallengeBusy = true;
    const route = simChallenge;
    const now = performance.now();
    const target = route.targets[route.waypointIndex];

    if (route.phase === "wait") {
        await advanceSimulationChallenge(0, 0);
        const remaining = (route.waitUntil - now) / 1000;
        const distance = Math.hypot(target[0] - motion.xy[0], target[1] - motion.xy[1]);
        challengeStatus("waypoint_wait",
            "Stopped at destination 2; waiting 10 seconds before destination 3.",
            {distance_cm: distance, wait_remaining_seconds: Math.max(0, remaining)});
        if (remaining <= 0) {
            route.phase = "drive";
        }
        simChallengeBusy = false;
        return;
    }

    if (route.phase === "reverse") {
        await advanceSimulationChallenge(-1, 0);
        const distance = Math.hypot(target[0] - motion.xy[0], target[1] - motion.xy[1]);
        challengeStatus("reverse_braking",
            "Applying active reverse braking near the destination.",
            {distance_cm: distance, speed_mps: motion.speed});
        if (now >= route.reverseUntil) {
            route.phase = "braking";
            route.brakingSince = now;
        }
        simChallengeBusy = false;
        return;
    }

    if (route.phase === "braking") {
        await advanceSimulationChallenge(0, 0);
        const distance = Math.hypot(target[0] - motion.xy[0], target[1] - motion.xy[1]);
        challengeStatus("braking", "Checking that the simulated car has stopped.",
            {distance_cm: distance, speed_mps: motion.speed});
        if (motion.speed <= .05 && now - route.brakingSince >= 500) {
            if (distance <= 10) {
                if (route.waypointIndex === 0 && route.targets.length === 2) {
                    route.waypointIndex = 1;
                    route.phase = "wait";
                    route.waitUntil = now + 10000;
                    return;
                }
                await advanceSimulationChallenge(0, 0);
                challengeStatus("complete",
                    `Challenge ${route.type} complete. The simulated car is within 10 cm.`);
                clearInterval(simChallengeTimer);
                simChallengeTimer = null;
                simChallengeBusy = false;
                updateChallengeControls();
                return;
            }
            route.phase = "drive";
        }
        simChallengeBusy = false;
        return;
    }

    await advanceSimulationChallenge(1, 0);
    const dxToTarget = target[0] - motion.xy[0];
    const dyToTarget = target[1] - motion.xy[1];
    let distance = Math.hypot(dxToTarget, dyToTarget);

    let guidanceTarget = target;
    if (route.type === "B" && route.waypointIndex === 0) {
        if (!route.stagingReached) {
            const stagingDistance = Math.hypot(
                route.stagingPoint[0] - motion.xy[0],
                route.stagingPoint[1] - motion.xy[1]
            );
            if (stagingDistance <= 10) {
                route.stagingReached = true;
            } else {
                guidanceTarget = route.stagingPoint;
            }
        }
    }
    const dx = guidanceTarget[0] - motion.xy[0];
    const dy = guidanceTarget[1] - motion.xy[1];
    const desiredHeading = Math.atan2(dy, dx);
    const error = challengeWrapAngle(desiredHeading - motion.heading);

    if (distance <= 10) {
        route.phase = motion.speed > .08 ? "reverse" : "braking";
        route.reverseUntil = now + REVERSE_BRAKE_DURATION_MS;
        route.brakingSince = now;
        simChallengeBusy = false;
        return;
    }

    let steer = 0;
    if (Math.abs(error) > Math.PI / 18) {
        steer = error > 0 ? 1 : -1;
    }
    if (steer) {
        await advanceSimulationChallenge(1, steer);
    }
    const headingError = Math.abs(challengeWrapAngle(
        Math.atan2(target[1] - motion.xy[1], target[0] - motion.xy[0]) - motion.heading
    ));
    challengeStatus(
        headingError > Math.PI / 18 ? "correcting" : "driving",
        headingError > Math.PI / 18
            ? "Correcting heading toward the destination."
            : "Driving toward the destination.",
        {distance_cm: distance, speed_mps: motion.speed}
    );
    simChallengeBusy = false;
}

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
    if (mode.value === "real" && !token) {
        get("challenge-status").textContent = mode.value === "real"
            ? `Connect the real car and select a microphone to start Challenge ${type}.`
            : `Select the real car and connect a microphone to run Challenge ${type}.`;
    }
    const hardwareReady = mode.value === "sim"
        || (Boolean(token) && Boolean(get("input").value));
    get("challenge-start").disabled = busy || active || !hardwareReady || !route;
    get("challenge-stop").disabled = busy || !active;
    get("challenge-x").disabled = get("challenge-y").disabled = busy || active;
    get("challenge-x3").disabled = get("challenge-y3").disabled = busy || active;
    get("challenge-map-target").disabled = busy || active;
    for (const radio of document.querySelectorAll('input[name="challenge-type"]'))
        radio.disabled = busy || active || (radio.value !== "A" && radio.value !== "B");
}

async function pollChallengeStatus() {
    if (challengePollInFlight) return;
    if (mode.value === "sim") {
        if (simChallenge) {
            updateChallengeControls();
        } else if (lastChallengeState === "idle") {
            const type = document.querySelector('input[name="challenge-type"]:checked').value;
            get("challenge-status").textContent = `Challenge ${type} ready in simulation mode.`;
            updateChallengeControls();
        }
        return;
    }
    if (!token) {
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
    if (mode.value === "sim") {
        if (!motion) throw new Error("Reset or place the simulated car before starting.");
        let stagingPoint = null;
        if (route.type === "B") {
            const waypoint = route.targets[0];
            const destination = route.targets[1];
            const dx = destination[0] - waypoint[0];
            const dy = destination[1] - waypoint[1];
            const length = Math.hypot(dx, dy);
            if (length <= 10) throw new Error("Destinations 2 and 3 must be separated.");
            const unitX = dx / length;
            const unitY = dy / length;
            stagingPoint = [
                waypoint[0] - 247.5 * unitX,
                waypoint[1] - 247.5 * unitY,
            ];
            if (stagingPoint.some(coordinate => coordinate < 0 || coordinate > 460)) {
                throw new Error("The 110 cm-radius approach from destination 2 leaves the field.");
            }
        }
        simChallenge = {
            type: route.type,
            targets: route.targets,
            waypointIndex: 0,
            phase: "drive",
            startedAt: performance.now(),
            stagingPoint,
            stagingReached: route.type !== "B",
        };
        simChallengeBusy = true;
        lastChallengeState = "starting";
        keys.clear();
        challengeStatus("starting",
            `Challenge ${route.type} started in simulation mode.`,
            {distance_cm: Math.hypot(
                route.targets[0][0] - motion.xy[0],
                route.targets[0][1] - motion.xy[1]
            )});
        simChallengeTimer = setInterval(() => {
            if (simChallengeBusy) return;
            runSimulationChallenge()
                .catch(error => {
                    challengeStopSimulation("Simulation challenge error: " + error.message);
                })
                .finally(() => {
                    if (simChallenge) simChallengeBusy = false;
                });
        }, 100);
        updateChallengeControls();
        return;
    }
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
    if (mode.value === "sim") {
        challengeStopSimulation();
        feedback("Challenge stopped.");
        return;
    }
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
mode.addEventListener("change", () => {
    if (simChallengeTimer) clearInterval(simChallengeTimer);
    simChallengeTimer = null;
    simChallenge = null;
    simChallengeBusy = false;
    lastChallengeState = "idle";
});
mode.addEventListener("change", updateChallengeControls);
get("input").addEventListener("change", updateChallengeControls);
renderChallengeTarget();
updateChallengeControls();
setInterval(pollChallengeStatus, 500);
setInterval(updateChallengeControls, 200);
