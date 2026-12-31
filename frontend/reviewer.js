const el = (id) => document.getElementById(id);
const list = el("cases");
let items = [];
let filter = "All";

async function api(url, method = "GET", body) {
    const response = await authFetch(url, {
        method,
        headers: body === undefined ? {} : { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(errorMessage(data.detail));
    return data;
}

function prediction(item) {
    if (item.review_id) return "";
    let risk = item.escalation_within_24h ? "Likely" : "Unlikely";
    if (item.is_escalated) risk = "Already escalated";
    else if (item.escalation_within_24h == null) risk = "Prediction window ended";
    return `Predicted priority: ${item.predicted_priority}\nEscalation within 24 hours of creation: ${risk}`;
}

async function showCase() {
    const item = items[list.value];
    el("detail").hidden = !item;
    el("note").value = "";
    if (!item) return;

    el("title").textContent = item.type + " / " + (item.order_id || "No order");
    el("info").textContent = [
        "Customer: " + (item.customer_id || item.owner),
        item.review_id ? "Review: " + item.review_id : "Ticket: " + item.ticket_id,
        item.payment || item.priority + " priority | " + item.ticket_status,
        prediction(item),
        item.description,
        item.reason !== item.description ? item.reason : "",
    ]
        .filter(Boolean)
        .join("\n");

    el("resolution").hidden = !!item.review_id;
    el("refund").hidden = !item.review_id;

    const insights = el("insights");
    insights.textContent = "Loading customer insights...";
    try {
        const owner = item.customer_id || item.owner;
        const data = await api(`/reviewer/customers/${encodeURIComponent(owner)}/insights`);
        if (items[list.value] !== item) return;
        const segments = [
            "Repeat buyers",
            "Infrequent buyers",
            "Recent buyers",
            "Frequent high spenders",
        ];
        const segment = segments[data.segment] ?? "No delivered orders";
        const last = data.latest_resolved;
        const risk = last
            ? `Predicted dissatisfaction on last resolved ticket (${last.ticket_id}): ${last.dissatisfied ? "Likely" : "Unlikely"}`
            : "Dissatisfaction estimate unavailable. No eligible resolved ticket.";
        insights.textContent = `Customer segment: ${segment}. ${risk}`;
    } catch {
        if (items[list.value] === item) insights.textContent = "Customer insights unavailable.";
    }
}

function render() {
    const query = el("search").value.trim().toLowerCase();
    const options = [];
    items.forEach((item, index) => {
        if (filter !== "All" && item.type !== filter) return;
        if (!Object.values(item).join(" ").toLowerCase().includes(query)) return;
        const label = [
            item.type,
            item.priority,
            item.order_id,
            item.ticket_id || item.review_id,
            item.predicted_priority && "ML: " + item.predicted_priority,
            item.escalation_within_24h && "Escalation likely",
        ];
        options.push(new Option(label.filter(Boolean).join(" | "), index));
    });
    list.replaceChildren(
        new Option(options.length ? "Select a case" : "No matching cases", ""),
        ...options,
    );
    showCase();

    el("filters").replaceChildren();
    for (const type of ["All", "Ticket", "Escalation", "Refund"]) {
        const count = items.filter((i) => type === "All" || i.type === type).length;
        const button = document.createElement("button");
        button.className = type === filter ? "btn btn-primary" : "btn btn-outline-primary";
        button.textContent = (type === "All" ? "Total pending" : type + "s") + " (" + count + ")";
        button.onclick = () => {
            filter = type;
            render();
        };
        el("filters").append(button);
    }
}

async function loadMetrics() {
    const panel = el("metrics");
    const status = el("metricStatus");
    try {
        const m = await api("/reviewer/metrics");
        panel.hidden = !m.requests;
        panel.replaceChildren();
        if (!m.requests) {
            status.textContent = "No chat messages recorded in the last 24 hours.";
            return;
        }
        const rate = (count) => ((100 * count) / m.requests).toFixed(1) + "%";
        const seconds = (ms) => (ms == null ? "—" : (ms / 1000).toFixed(2) + " s");
        const stats = {
            Messages: m.requests.toLocaleString(),
            "Answer rate": rate(m.answered),
            "Fallback rate": rate(m.fallbacks),
            "Escalation rate": rate(m.escalations),
            "Groq calls": m.calls.toLocaleString(),
            "Reported tokens": m.tokens.toLocaleString(),
            "Avg. first text": seconds(m.first_ms),
            "Avg. response": seconds(m.average_ms),
            "Median response": seconds(m.p50_ms),
            "P95 response": seconds(m.p95_ms),
            "Rate limited": m.limited,
            "Chat errors": m.errors,
        };
        for (const [label, value] of Object.entries(stats)) {
            const item = document.createElement("div");
            const name = document.createElement("dt");
            const number = document.createElement("dd");
            name.textContent = label;
            number.textContent = value;
            item.append(name, number);
            panel.append(item);
        }
        status.textContent = `Answer rate excludes fallbacks, errors and ${m.blocked} guardrail responses. Rate limits count as fallbacks.`;
    } catch {
        panel.hidden = true;
        status.textContent = "Chat metrics are unavailable. Try refreshing.";
    }
}

async function refresh(message = "") {
    loadMetrics();
    el("feedback").textContent = "Loading cases...";
    try {
        const [tickets, refunds] = await Promise.all([
            api("/reviewer/tickets"),
            api("/reviewer/pending"),
        ]);
        items = [
            ...refunds.map((r) => ({ ...r, type: "Refund" })),
            ...tickets.map((t) => ({ ...t, type: t.is_escalated ? "Escalation" : "Ticket" })),
        ];
        render();
        el("feedback").textContent = message;
    } catch (error) {
        el("feedback").textContent = message + " Could not refresh. " + error.message;
    }
}

async function decide(action) {
    const item = items[list.value];
    if (!item) return;
    const message = el("note").value.trim();
    if (!item.review_id && !message) {
        el("feedback").textContent = "Enter a resolution first.";
        return;
    }
    const path = item.review_id
        ? `/refund-reviews/${item.review_id}?owner=${encodeURIComponent(item.owner)}&decision=${action}`
        : `/reviewer/tickets/${encodeURIComponent(item.ticket_id)}/resolve`;
    const controls = document.querySelectorAll("main button, select, input, textarea");
    el("feedback").textContent = "Saving...";
    controls.forEach((c) => (c.disabled = true));
    try {
        const result = await api(path, "POST", item.review_id ? undefined : { message });
        el("detail").hidden = true;
        await refresh(result.status);
    } catch (error) {
        el("feedback").textContent = error.message;
    } finally {
        controls.forEach((c) => (c.disabled = false));
    }
}

el("logout").onclick = logout;
el("refresh").onclick = () => refresh();
el("search").oninput = render;
list.onchange = showCase;
el("resolution").onsubmit = (e) => {
    e.preventDefault();
    decide("resolve");
};
el("approve").onclick = () => decide("approve");
el("reject").onclick = () => decide("reject");
refresh();
