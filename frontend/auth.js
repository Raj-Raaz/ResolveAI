function logout() {
    sessionStorage.clear();
    location.replace("/");
}

if (!sessionStorage.getItem("token")) location.replace("/");

function errorMessage(detail) {
    if (Array.isArray(detail)) return detail.map((error) => error.msg).join(" ") || "Invalid input";
    return typeof detail === "string" && detail ? detail : "Request failed";
}

async function authFetch(url, options = {}) {
    const token = sessionStorage.getItem("token");
    const response = await fetch(url, {
        ...options,
        headers: { ...options.headers, Authorization: "Bearer " + token },
    });
    if (response.status === 401) {
        logout();
        throw new Error("Sign in required");
    }
    return response;
}
