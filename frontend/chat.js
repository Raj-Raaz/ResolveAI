const messages = document.getElementById("messages");
const question = document.getElementById("question");
const send = document.getElementById("send");

let chatId = sessionStorage.getItem("chat_id");
if (chatId === "null") {
    chatId = null;
    sessionStorage.removeItem("chat_id");
}

if (chatId) {
    document.querySelector("#welcome h2").textContent = "Continue your conversation";
}

const order = sessionStorage.getItem("selectedOrder");
const insert = document.getElementById("insertOrder");
if (order) {
    insert.hidden = false;
    insert.textContent = "+ Insert " + order;
    insert.onclick = () => {
        if (send.disabled) return;
        if (!question.value.includes(order))
            question.value = (question.value.trim() + " " + order).trim();
        question.focus();
    };
}

const target = order || "my latest order";
for (const [label, prompt] of [
    ["Track order", "Where is " + target + "?"],
    ["Payment details", "How much did I pay for " + target + "?"],
    ["Return window", "What is the return window for " + target + "?"],
    ["Ticket status", "What is the status of my latest ticket?"],
]) {
    const button = document.createElement("button");
    button.textContent = label;
    button.onclick = () => {
        question.value = prompt;
        question.focus();
    };
    document.getElementById("suggestions").append(button);
}

function addMessage(text, user = false) {
    const msg = document.createElement("div");
    msg.className = user ? "bubble user" : "bubble assistant";
    msg.textContent = text;

    messages.appendChild(msg);
    messages.scrollTop = messages.scrollHeight;

    return msg;
}

document.getElementById("chatForm").onsubmit = async (e) => {
    e.preventDefault();

    const text = question.value.trim();

    if (!text || send.disabled) return;

    document.getElementById("welcome").hidden = true;
    addMessage(text, true);
    question.value = "";
    question.readOnly = true;
    send.disabled = true;

    const reply = addMessage("Thinking…");
    reply.setAttribute("aria-busy", "true");

    try {
        const response = await authFetch("/chat/stream", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                message: text,
                chat_id: chatId,
            }),
        });

        if (!response.ok) throw new Error();

        const returnedId = response.headers.get("X-Chat-ID");
        if (returnedId) {
            chatId = returnedId;
            sessionStorage.setItem("chat_id", chatId);
        }

        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
        let buffer = "";
        let answer = "";
        let complete = false;
        while (true) {
            const { value, done } = await reader.read();
            const lines = (buffer + (value ?? "")).split("\n");
            buffer = done ? "" : lines.pop();
            for (const line of lines) {
                if (!line.trim()) continue;
                const event = JSON.parse(line);
                answer = event.answer ?? answer + event.delta;
                complete = event.answer !== undefined;
                const atBottom =
                    messages.scrollHeight - messages.scrollTop - messages.clientHeight < 60;
                reply.textContent = answer;
                if (atBottom) messages.scrollTop = messages.scrollHeight;
            }
            if (done) break;
        }
        if (!complete) throw new Error();
    } catch {
        reply.textContent = "Response interrupted. Check the status before repeating an action.";
    }

    reply.removeAttribute("aria-busy");
    question.readOnly = false;
    send.disabled = false;
    question.focus({ preventScroll: true });
};

function newChat() {
    if (send.disabled) return;
    sessionStorage.removeItem("chat_id");
    location.reload();
}
