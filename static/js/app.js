(() => {
  "use strict";

  // 1. Bootstrap 5 client-side form validation + matching password validation
  const forms = document.querySelectorAll(".needs-validation");
  forms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      const passwordInput = form.querySelector("#password");
      const confirmInput = form.querySelector("#confirm_password");
      if (passwordInput && confirmInput) {
        if (confirmInput.value && passwordInput.value !== confirmInput.value) {
          confirmInput.setCustomValidity("Passwords do not match.");
        } else {
          confirmInput.setCustomValidity("");
        }
      }

      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });

  // 2. Live image upload preview
  const fileInputs = document.querySelectorAll("input[type='file'][data-preview-target]");
  fileInputs.forEach((input) => {
    input.addEventListener("change", () => {
      const targetSelector = input.getAttribute("data-preview-target");
      const previewEl = targetSelector ? document.querySelector(targetSelector) : null;
      if (!previewEl) return;

      const file = input.files && input.files[0];
      if (!file) {
        return;
      }

      if (!file.type.startsWith("image/")) {
        previewEl.replaceChildren();
        const warn = document.createElement("div");
        warn.className = "text-danger small";
        warn.textContent = "Please choose a valid image file (PNG, JPG, GIF, WEBP).";
        previewEl.appendChild(warn);
        return;
      }

      const reader = new FileReader();
      reader.onload = (e) => {
        previewEl.replaceChildren();
        const img = document.createElement("img");
        img.src = String(e.target?.result || "");
        img.alt = "Selected item preview";
        img.className = "rounded";
        previewEl.appendChild(img);
      };
      reader.readAsDataURL(file);
    });
  });

  // 3. Two-step inline delete confirmation (avoids native window.confirm popups)
  const confirmForms = document.querySelectorAll(".js-confirm-form");
  confirmForms.forEach((form) => {
    const submitBtn = form.querySelector("button[type='submit']");
    if (!submitBtn) return;

    let armed = false;
    let resetTimer = null;
    const originalHTML = submitBtn.textContent || "Delete";

    submitBtn.addEventListener("click", (event) => {
      if (!armed) {
        event.preventDefault();
        armed = true;
        submitBtn.textContent = "Confirm Delete?";
        submitBtn.classList.remove("btn-outline-danger");
        submitBtn.classList.add("btn-danger");

        resetTimer = window.setTimeout(() => {
          armed = false;
          submitBtn.textContent = originalHTML;
          submitBtn.classList.remove("btn-danger");
          submitBtn.classList.add("btn-outline-danger");
        }, 4000);
      } else if (resetTimer) {
        window.clearTimeout(resetTimer);
      }
    });
  });

  // 4. Gemini AI Smart Matching AJAX handler
  const csrfMeta = document.querySelector("meta[name='csrf-token']");
  const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") || "" : "";

  function renderAlert(container, message, variant) {
    container.replaceChildren();
    const box = document.createElement("div");
    box.className = `alert alert-${variant} small mb-0 mt-2`;
    box.setAttribute("role", "alert");
    box.textContent = message;
    container.appendChild(box);
  }

  function renderMatchResults(container, data) {
    container.replaceChildren();

    const wrapper = document.createElement("div");
    wrapper.className = "pt-3 border-top";

    const header = document.createElement("div");
    header.className = "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-2";

    const title = document.createElement("div");
    title.className = "small fw-bold";
    title.style.color = "var(--cf-navy)";
    title.textContent = `Gemini AI Match Results (${data.matches.length})`;

    const notice = document.createElement("div");
    notice.className = "small text-muted";
    notice.textContent = data.notice || "Advisory results only; admin verification required.";

    header.appendChild(title);
    header.appendChild(notice);
    wrapper.appendChild(header);

    if (!data.matches || data.matches.length === 0) {
      const emptyMsg = document.createElement("p");
      emptyMsg.className = "small text-muted mb-0";
      emptyMsg.textContent = data.message || "No open opposite-type items matched strongly.";
      wrapper.appendChild(emptyMsg);
      container.appendChild(wrapper);
      return;
    }

    const row = document.createElement("div");
    row.className = "row g-3";

    data.matches.slice(0, 6).forEach((m) => {
      const col = document.createElement("div");
      col.className = "col-md-4";

      const card = document.createElement("div");
      card.className = "p-3 rounded border h-100 d-flex flex-column";
      card.style.backgroundColor = "#F8FAFC";
      card.style.borderColor = "var(--cf-border)";

      const topRow = document.createElement("div");
      topRow.className = "d-flex justify-content-between align-items-start gap-2 mb-1";

      const itemLink = document.createElement("a");
      itemLink.href = `/items/${m.candidate.id}`;
      itemLink.className = "small fw-bold text-decoration-none text-dark";
      itemLink.textContent = m.candidate.title;

      const scoreBadge = document.createElement("span");
      scoreBadge.className = `cf-mono small fw-bold ${
        m.match_score >= 75 ? "text-success" : m.match_score >= 50 ? "text-primary" : "text-muted"
      }`;
      scoreBadge.textContent = `${m.match_score}%`;

      topRow.appendChild(itemLink);
      topRow.appendChild(scoreBadge);

      const meta = document.createElement("div");
      meta.className = "small text-muted mb-2";
      meta.textContent = `${m.candidate.category} · ${m.candidate.location} · ${m.candidate.event_date}`;

      const explanation = document.createElement("p");
      explanation.className = "small mb-2 flex-grow-1";
      explanation.textContent = m.explanation;

      card.appendChild(topRow);
      card.appendChild(meta);
      card.appendChild(explanation);

      if (Array.isArray(m.matched_factors) && m.matched_factors.length > 0) {
        const factors = document.createElement("div");
        factors.className = "small text-muted cf-mono mb-2";
        factors.textContent = `Signals: ${m.matched_factors.join(" · ")}`;
        card.appendChild(factors);
      }

      const actions = document.createElement("div");
      actions.className = "d-flex gap-2";

      const viewBtn = document.createElement("a");
      viewBtn.href = `/items/${m.candidate.id}`;
      viewBtn.className = "btn btn-sm btn-outline-primary flex-grow-1";
      viewBtn.textContent = "View Item";
      actions.appendChild(viewBtn);

      if (m.candidate.report_type === "found" && (m.candidate.status === "open" || m.candidate.status === "claimed")) {
        const claimBtn = document.createElement("a");
        claimBtn.href = `/claims?item_id=${m.candidate.id}`;
        claimBtn.className = "btn btn-sm btn-navy flex-grow-1";
        claimBtn.textContent = "Claim";
        actions.appendChild(claimBtn);
      }

      card.appendChild(actions);
      col.appendChild(card);
      row.appendChild(col);
    });

    wrapper.appendChild(row);
    container.appendChild(wrapper);
  }

  const aiButtons = document.querySelectorAll(".js-ai-match-btn");
  aiButtons.forEach((btn) => {
    btn.addEventListener("click", async () => {
      const itemId = btn.getAttribute("data-item-id");
      const targetSel = btn.getAttribute("data-results-target");
      const container = targetSel ? document.querySelector(targetSel) : null;
      if (!itemId || !container) return;

      const originalLabel = btn.textContent || "Find AI Matches";
      btn.disabled = true;
      btn.textContent = "Scanning...";

      container.replaceChildren();
      const loadingDiv = document.createElement("div");
      loadingDiv.className = "d-flex align-items-center gap-2 small text-muted pt-2";
      const spinner = document.createElement("span");
      spinner.className = "spinner-border spinner-border-sm text-primary";
      spinner.setAttribute("role", "status");
      const loadingText = document.createElement("span");
      loadingText.textContent = "Comparing description, category, and campus location via Google Gemini...";
      loadingDiv.appendChild(spinner);
      loadingDiv.appendChild(loadingText);
      container.appendChild(loadingDiv);

      try {
        const response = await fetch(`/api/ai-match/${encodeURIComponent(itemId)}`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({}),
        });

        const data = await response.json();
        if (!response.ok) {
          renderAlert(container, data.error || "Unable to complete Gemini AI matching.", "danger");
        } else {
          renderMatchResults(container, data);
        }
      } catch (_err) {
        renderAlert(container, "Network error while contacting the AI matching endpoint.", "danger");
      } finally {
        btn.disabled = false;
        btn.textContent = originalLabel;
      }
    });
  });
})();
