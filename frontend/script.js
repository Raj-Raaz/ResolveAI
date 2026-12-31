const login = document.getElementById("loginForm");
const register = document.getElementById("registerForm");
const toggle = document.getElementById("toggle");
const message = document.getElementById("message");

toggle.onclick = () => {
    login.hidden = !login.hidden;
    register.hidden = !register.hidden;

    toggle.textContent = login.hidden ? "Already have an account? Login" : "Create account";

    message.textContent = "";
};

login.onsubmit = async (e) => {
    e.preventDefault();

    try {
        const response = await fetch("/login", {
            method: "POST",
            body: new URLSearchParams(new FormData(login)),
        });

        const data = await response.json();

        if (!response.ok) {
            message.textContent = "Invalid credentials";
            return;
        }

        sessionStorage.clear();
        sessionStorage.setItem("token", data.access_token);
        const profile = await fetch("/me", {
            headers: { Authorization: "Bearer " + data.access_token },
        });
        if (!profile.ok) throw new Error();
        const user = await profile.json();
        location.replace(
            user.role === "reviewer" ? "/static/reviewer.html" : "/static/dashboard.html?v=2",
        );
    } catch {
        message.textContent = "Server unavailable";
    }
};

register.onsubmit = async (e) => {
    e.preventDefault();

    try {
        const response = await fetch("/register", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(new FormData(register))),
        });

        const data = await response.json();

        if (!response.ok) {
            message.textContent =
                response.status === 409 ? data.detail : "Check registration details";
            return;
        }

        toggle.click();
        login.elements.username.value = data.customer_id;
        message.textContent = "Registered! Save your ID: " + data.customer_id;
        register.reset();
    } catch {
        message.textContent = "Server unavailable";
    }
};
