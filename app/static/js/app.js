/*
 * AssetGuard IT: client-side behaviour.
 * 1. Mobile sidebar toggle
 * 2. Dismissible notifications
 * 3. Inventory filter dropdowns
 * 4. Equipment form validation (the server validates again)
 * 5. Double-submit guard for every POST form
 */
document.addEventListener("DOMContentLoaded", function () {
  setUpSidebar();
  setUpNotifications();
  setUpFilters();
  setUpFormValidation();
  setUpSubmitGuard(); // after validation, so it sees a cancelled submit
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

/* ---------- 3. Inventory filters ---------- */
// Changing a filter dropdown runs the search straight away.
// The search itself happens on the server, so it also works without JavaScript.
function setUpFilters() {
  document.querySelectorAll("select[data-auto-submit]").forEach(function (select) {
    select.addEventListener("change", function () {
      select.form.submit();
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
    if (input.type === "date" && input.min && value < input.min) {
      return "Registration date must be 1990 or later.";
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
    // Some buttons (e.g. "Same equipment: don't register") skip validation.
    var skipValidation = event.submitter && event.submitter.hasAttribute("data-skip-validation");
    if (skipValidation) return;

    var firstInvalid = null;
    inputs.forEach(function (input) {
      var message = validate(input);
      showError(input, message);
      if (message && !firstInvalid) firstInvalid = input;
    });

    if (firstInvalid) {
      event.preventDefault();
      firstInvalid.focus();
    }
  });
}

/* ---------- 5. Double-submit guard (every POST form) ---------- */
// A double click must not send the same form twice (e.g. two deletes).
// The server also rejects repeated registrations with a one-time token.
function setUpSubmitGuard() {
  document.querySelectorAll('form[method="post"]').forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (event.defaultPrevented) return; // validation stopped this submit
      if (form.dataset.submitting === "true") {
        event.preventDefault();
        return;
      }
      // Buttons are only styled as busy, not disabled: a disabled button
      // would not send its name/value (e.g. action=confirm) to the server.
      form.dataset.submitting = "true";
      form.querySelectorAll("button[type=submit]").forEach(function (button) {
        button.setAttribute("aria-disabled", "true");
        button.classList.add("is-busy");
      });
    });
  });

  // Reset if the browser restores the page from its back/forward cache.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll('form[method="post"]').forEach(function (form) {
      form.dataset.submitting = "false";
      form.querySelectorAll("button[type=submit]").forEach(function (button) {
        button.removeAttribute("aria-disabled");
        button.classList.remove("is-busy");
      });
    });
  });
}
