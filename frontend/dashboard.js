const el = (id) => document.getElementById(id);
const orders = el("orders");
const details = el("details");
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
let selected = "";
let action = "ticket";
let historyRows = [];

async function api(url) {
    const response = await authFetch(url);

    if (response.status === 404) return null;
    if (!response.ok) throw new Error("Request failed");

    return response.json();
}

function part(tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
}

function renderOrders() {
    const query = el("search").value.trim().toLowerCase();
    orders.replaceChildren();
    for (const order of historyRows) {
        const { order_id: id, order_status: status } = order;
        if (!(id + " " + status).toLowerCase().includes(query)) continue;
        const button = document.createElement("button");
        button.setAttribute("aria-pressed", id === selected);
        button.append(
            part("strong", id),
            part("span", money.format(order.total_amount)),
            part("small", status),
        );
        button.onclick = () => selectOrder(order);
        orders.append(button);
    }
    if (!orders.childElementCount) orders.textContent = "No matching orders.";
}

function statuses(rows, field) {
    const counts = new Map();
    for (const row of rows) counts.set(row[field], (counts.get(row[field]) || 0) + 1);
    return Array.from(counts, ([name, n]) => (n > 1 ? name + " × " + n : name)).join(", ");
}

async function selectOrder(order) {
    const id = order.order_id;
    if (selected === id) return;
    selected = id;
    sessionStorage.setItem("selectedOrder", id);
    el("ticketId").value = el("reason").value = el("result").textContent = "";
    el("summary").hidden = false;
    el("orderId").textContent = id;
    el("status").textContent = order.order_status;
    el("amount").textContent = money.format(order.total_amount);
    for (const button of orders.children) {
        button.setAttribute("aria-pressed", button.firstChild.textContent === id);
    }

    details.textContent = "Loading order details…";
    const active = ["Confirmed", "Processing", "Shipped", "In Transit", "Out for Delivery"];
    try {
        const [payments, shipments, refunds, prediction] = await Promise.all([
            api("/payments/" + id),
            api("/shipments/" + id),
            api("/refunds/" + id),
            active.includes(order.order_status)
                ? api("/predict/delivery/" + id).catch(() => null)
                : null,
        ]);
        if (selected !== id) return;
        details.replaceChildren();
        const paymentRows = (payments || []).map((p) =>
            order.order_status === "Cancelled" &&
            p.payment_method === "Cash on Delivery" &&
            p.payment_status === "Pending"
                ? { ...p, payment_status: "No payment due" }
                : p,
        );
        for (const [label, value] of [
            ["Payment", statuses(paymentRows, "payment_status") || "No record"],
            ["Shipment", statuses(shipments || [], "shipment_status") || "No shipment"],
            ["Refund", statuses(refunds || [], "refund_status") || "None"],
        ]) {
            const cell = document.createElement("div");
            cell.append(part("small", label), part("strong", value));
            details.append(cell);
        }
        if (prediction) {
            const risk = prediction.delay_predicted ? "Possible delay" : "No delay predicted";
            details.append(
                part(
                    "p",
                    `AI estimate · ${prediction.delivery_hours} hours from approval · ${risk}`,
                ),
            );
        }
    } catch {
        if (selected === id)
            details.textContent = "Unable to load order details. Refresh to retry.";
    }
}

el("search").oninput = renderOrders;
api("/orders")
    .then((data) => {
        historyRows = data || [];
        el("count").textContent = historyRows.length;
        renderOrders();
        if (historyRows.length) {
            const saved = sessionStorage.getItem("selectedOrder");
            selectOrder(historyRows.find((o) => o.order_id === saved) || historyRows[0]);
        } else {
            sessionStorage.removeItem("selectedOrder");
            orders.textContent = "No orders yet.";
        }
    })
    .catch(() => {
        orders.textContent = "Unable to load orders. Refresh to retry.";
    });

const actions = { ticket: "Create ticket", escalate: "Escalate ticket", refund: "Request refund" };
const tabs = document.querySelectorAll("[data-action]");
for (const tab of tabs) {
    tab.onclick = () => {
        action = tab.dataset.action;
        for (const button of tabs) button.setAttribute("aria-pressed", button === tab);
        el("ticketLabel").hidden = action !== "escalate";
        el("submitRequest").textContent = actions[action];
        el("result").textContent = "";
    };
}

el("supportForm").onsubmit = async (event) => {
    event.preventDefault();
    if (el("submitRequest").disabled) return;
    const controls = document.querySelectorAll("main button, main input, main textarea");
    controls.forEach((c) => (c.disabled = true));
    try {
        await support(action);
    } finally {
        controls.forEach((c) => (c.disabled = false));
    }
};

async function support(action) {
    const id = selected;
    const reason = document.getElementById("reason").value.trim();
    const ticket = document.getElementById("ticketId");
    const result = document.getElementById("result");

    if (!reason) {
        result.textContent = "Please describe your issue.";
        return;
    }

    if (action !== "escalate" && !id) {
        result.textContent = "Please select an order.";
        return;
    }

    if (action === "escalate" && !ticket.value.trim()) {
        result.textContent = "Enter a ticket ID.";
        return;
    }

    let url;
    let body;

    if (action === "ticket") {
        if (!window.confirm(`Create a ticket for ${id}?\n${reason}`)) {
            result.textContent = "No ticket was created.";
            return;
        }
        url = "/tickets";
        body = { order_id: id, message: reason };
    }

    if (action === "escalate") {
        url = `/tickets/${encodeURIComponent(ticket.value.trim())}/escalate`;
        body = { message: reason };
    }

    if (action === "refund") {
        if (!window.confirm(`Request a refund for ${id}?\n${reason}`)) return;
        url = "/refund-reviews";
        body = { order_id: id, reason: reason };
    }

    result.textContent = "Processing...";

    try {
        const response = await authFetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });

        const data = await response.json();

        if (!response.ok) {
            result.textContent = errorMessage(data.detail);
            return;
        }

        if (action === "ticket") {
            ticket.value = data.ticket_id;
            result.textContent = `Ticket created: ${data.ticket_id}`;
        }

        if (action === "escalate") {
            result.textContent = "Ticket escalated successfully.";
        }

        if (action === "refund") {
            result.textContent = `${data.status} | Review ID: ${data.review_id}`;
        }
    } catch {
        result.textContent = "Unable to process request.";
    }
}
