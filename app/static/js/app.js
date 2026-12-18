/*
 * AssetGuard IT: client-side behaviour.
 * 1. Mobile sidebar toggle
 * 2. Dismissible notifications
 * 3. Inventory table search
 * 4. Registration form validation (the server validates again)
 */
document.addEventListener("DOMContentLoaded", function () {
  setUpSidebar();
  setUpNotifications();
  setUpTableSearch();
  setUpFormValidation();
});

/* ---------- 1. Mobile sidebar ---------- */
function setUpSidebar() {
  var toggle = document.querySelector("[data-sidebar-toggle]");
  var backdrop = document.querySelector("[data-sidebar-close]");
  if (!toggle) return;

  function setOpen(open) {
    document.body.classList.toggle("sidebar-open", open);
    toggle.setAttribute("aria-expanded", String(open));
  }

  toggle.addEventListener("click", function () {
    setOpen(!document.body.classList.contains("sidebar-open"));
  });
  backdrop.addEventListener("click", function () {
    setOpen(false);
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") setOpen(false);
  });
}

/* ---------- 2. Notifications ---------- */
function setUpNotifications() {
  document.querySelectorAll("[data-dismiss]").forEach(function (button) {
    button.addEventListener("click", function () {
      button.closest(".alert").remove();
    });
  });

  // Success messages close by themselves after 6 seconds. Errors stay until dismissed.
  document.querySelectorAll(".alert-success").forEach(function (alert) {
    setTimeout(function () {
      alert.remove();
    }, 6000);
  });
}

/* ---------- 3. Table search ---------- */
function setUpTableSearch() {
  document.querySelectorAll("[data-table-search]").forEach(function (input) {
    var tableId = input.getAttribute("data-table-search");
    var table = document.getElementById(tableId);
    var emptyMessage = document.getElementById(tableId + "-empty");
    if (!table) return;

    var rows = table.querySelectorAll("tbody tr");

    input.addEventListener("input", function () {
      var query = input.value.trim().toLowerCase();
      var visible = 0;

      rows.forEach(function (row) {
        var matches = row.textContent.toLowerCase().includes(query);
        row.hidden = !matches;
        if (matches) visible++;
      });

      if (emptyMessage) emptyMessage.hidden = visible > 0;
    });
  });
}

/* ---------- 4. Form validation ---------- */
function setUpFormValidation() {
  var form = document.querySelector("form[data-validate]");
  if (!form) return;

  var inputs = form.querySelectorAll("input[required]");

  function showError(input, message) {
    var field = input.closest(".field");
    var error = field.querySelector(".field-error");
    field.classList.toggle("has-error", Boolean(message));
    error.textContent = message;
    if (message) {
      input.setAttribute("aria-invalid", "true");
      input.setAttribute("aria-describedby", error.id);
    } else {
      input.removeAttribute("aria-invalid");
    }
  }

  function validate(input) {
    var label = input.closest(".field").querySelector("label").firstChild.textContent.trim();
    var value = input.value.trim();

    if (!value) return label + " is required.";
    if (input.type === "date" && input.max && value > input.max) {
      return "Registration date cannot be in the future.";
    }
    return "";
  }

  // Clear a field's error as soon as the user fixes it.
  inputs.forEach(function (input) {
    input.addEventListener("input", function () {
      if (input.closest(".field").classList.contains("has-error")) {
        showError(input, validate(input));
      }
    });
  });

  form.addEventListener("submit", function (event) {
    var firstInvalid = null;

    inputs.forEach(function (input) {
      var message = validate(input);
      showError(input, message);
      if (message && !firstInvalid) firstInvalid = input;
    });

    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
      return;
    }

    // Prevent double submission while the request is in flight.
    form.querySelector("button[type=submit]").disabled = true;
  });

  // Re-enable the button if the browser restores this page from its back/forward cache.
  window.addEventListener("pageshow", function () {
    form.querySelector("button[type=submit]").disabled = false;
  });
}
