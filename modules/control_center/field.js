const marker = document.querySelector("#marker");
const fieldSize = document.querySelector("#field-size");
const position = document.querySelector("#position");
const connection = document.querySelector("#connection");
const updated = document.querySelector("#updated");

async function updateStatus() {
    try {
        const response = await fetch("/api/status");
        if (!response.ok) throw new Error("Status request failed");
        const status = await response.json();
        const { x, y } = status.position_cm;
        const size = status.field_size_cm;

        // Field coordinates start at the bottom left, in centimeters.
        marker.style.left = `${100 * x / size}%`;
        marker.style.bottom = `${100 * y / size}%`;
        marker.hidden = false;
        fieldSize.textContent = `${size} × ${size} cm · Origin at bottom left`;
        position.textContent = `x ${x.toFixed(1)} cm, y ${y.toFixed(1)} cm`;
        connection.textContent = status.connection;
        updated.dateTime = status.updated_at;
        updated.textContent = new Date(status.updated_at).toLocaleTimeString();
    } catch (error) {
        connection.textContent = "Server unavailable";
    }
    setTimeout(updateStatus, 1000);
}

updateStatus();
