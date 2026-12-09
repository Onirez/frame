const form = document.querySelector("#loginForm");
const input = document.querySelector("#password");
const submit = document.querySelector("#loginSubmit");
const error = document.querySelector("#loginError");
const card = document.querySelector(".login-card");

function setBusy(busy) {
  submit.disabled = busy;
  if (busy) submit.setAttribute("aria-busy", "true"); else submit.removeAttribute("aria-busy");
}

function showError(message) {
  error.textContent = message;
  error.hidden = false;
  card.classList.remove("is-shaking");
  void card.offsetWidth; // relance l'animation
  card.classList.add("is-shaking");
}

document.querySelector("#togglePassword").addEventListener("click", (event) => {
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  event.currentTarget.setAttribute("aria-pressed", String(show));
  event.currentTarget.setAttribute("aria-label", show ? "Masquer le mot de passe" : "Afficher le mot de passe");
  input.focus();
});

input.addEventListener("input", () => { error.hidden = true; });

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!input.value.trim()) { input.focus(); return; }
  setBusy(true);
  error.hidden = true;
  try {
    const response = await fetch("./api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: input.value }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || "Connexion impossible.");
    window.location.replace("./");
  } catch (failure) {
    showError(failure.message);
    input.select();
    setBusy(false);
  }
});
