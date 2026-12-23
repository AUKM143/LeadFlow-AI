/* LeadFlow AI — Vanilla JavaScript for form submission and status updates.
 * Uses safe DOM text assignment (never innerHTML with user-supplied data).
 */

(function () {
  "use strict";

  const STATUS_LABELS = {
    new: "New",
    contacted: "Contacted",
    estimate_sent: "Estimate sent",
    booked: "Booked",
    closed: "Closed",
  };

  function generateIdempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "lead-" + Date.now() + "-" + Math.random().toString(36).slice(2, 12);
  }

  function formatUtcTimestamp(isoString) {
    if (!isoString) {
      return "—";
    }
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) {
      return isoString;
    }
    const months = [
      "Jan", "Feb", "Mar", "Apr", "May", "Jun",
      "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ];
    const mon = months[date.getUTCMonth()];
    const day = String(date.getUTCDate()).padStart(2, "0");
    const year = date.getUTCFullYear();
    const hh = String(date.getUTCHours()).padStart(2, "0");
    const mm = String(date.getUTCMinutes()).padStart(2, "0");
    return mon + " " + day + ", " + year + " " + hh + ":" + mm + " UTC";
  }

  function describeBusinessStatus(status) {
    switch (status) {
      case "sent":
        return "Email sent via SMTP";
      case "simulated":
        return "Simulated in server console log (no email sent)";
      case "replayed":
        return "Already processed (duplicate prevented)";
      case "failed":
        return "Email delivery failed (lead is safely saved)";
      default:
        return status || "Unknown";
    }
  }

  function describeCustomerStatus(status) {
    switch (status) {
      case "sent":
        return "Acknowledgement email sent via SMTP";
      case "skipped_console_mode":
        return "Not sent (SMTP is not configured)";
      case "skipped_no_consent":
        return "Not sent (consent checkbox was not checked)";
      case "replayed":
        return "Already processed (duplicate prevented)";
      case "failed":
        return "Acknowledgement delivery failed (lead is safely saved)";
      default:
        return status || "Unknown";
    }
  }

  function initEnquiryForm() {
    const form = document.getElementById("enquiry-form");
    if (!form) {
      return;
    }

    const submitBtn = document.getElementById("submit-btn");
    const btnLabel = submitBtn.querySelector(".btn-label");
    const errorSummary = document.getElementById("form-error-summary");
    const errorTitle = document.getElementById("form-error-title");
    const errorMessage = document.getElementById("form-error-message");
    const successBox = document.getElementById("form-success");
    const messageInput = document.getElementById("message");
    const messageCounter = document.getElementById("message-counter");
    const submitAnotherBtn = document.getElementById("submit-another-btn");

    let currentIdempotencyKey = generateIdempotencyKey();
    let isSubmitting = false;

    function updateCounter() {
      const len = messageInput.value.length;
      messageCounter.textContent = len.toLocaleString() + " / 2,000";
    }

    function clearErrors() {
      errorSummary.hidden = true;
      errorMessage.textContent = "";
      const fields = form.querySelectorAll("input, select, textarea");
      fields.forEach(function (field) {
        field.removeAttribute("aria-invalid");
      });
      const errorEls = form.querySelectorAll(".field-error");
      errorEls.forEach(function (el) {
        el.textContent = "";
      });
    }

    function setFieldError(fieldName, message) {
      const input = document.getElementById(fieldName);
      const errorEl = document.getElementById("error-" + fieldName);
      if (input) {
        input.setAttribute("aria-invalid", "true");
      }
      if (errorEl) {
        errorEl.textContent = message;
      }
    }

    function showErrorSummary(title, message) {
      errorTitle.textContent = title;
      errorMessage.textContent = message;
      errorSummary.hidden = false;
      errorSummary.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    // Rotate idempotency key when user edits form after an error or fresh attempt.
    form.addEventListener("input", function () {
      if (!isSubmitting) {
        currentIdempotencyKey = generateIdempotencyKey();
      }
    });
    messageInput.addEventListener("input", updateCounter);
    updateCounter();

    submitAnotherBtn.addEventListener("click", function () {
      form.reset();
      clearErrors();
      updateCounter();
      successBox.hidden = true;
      form.hidden = false;
      currentIdempotencyKey = generateIdempotencyKey();
      const nameInput = document.getElementById("full_name");
      if (nameInput) {
        nameInput.focus();
      }
    });

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (isSubmitting) {
        return;
      }

      clearErrors();
      isSubmitting = true;
      submitBtn.disabled = true;
      btnLabel.textContent = "Submitting…";

      const payload = {
        full_name: document.getElementById("full_name").value,
        email: document.getElementById("email").value,
        phone: document.getElementById("phone").value || null,
        zip_code: document.getElementById("zip_code").value,
        service_type: document.getElementById("service_type").value,
        message: messageInput.value,
        consent_to_acknowledgement: document.getElementById("consent_to_acknowledgement").checked,
      };

      try {
        const response = await fetch("/api/leads", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": currentIdempotencyKey,
          },
          body: JSON.stringify(payload),
        });

        const data = await response.json().catch(function () {
          return {};
        });

        if (!response.ok) {
          if (response.status === 422 && Array.isArray(data.errors)) {
            let firstInvalid = null;
            data.errors.forEach(function (err) {
              setFieldError(err.field, err.message);
              if (!firstInvalid) {
                firstInvalid = document.getElementById(err.field);
              }
            });
            showErrorSummary(
              "Please fix the highlighted fields",
              data.detail || "Some enquiry details could not be validated."
            );
            if (firstInvalid) {
              firstInvalid.focus();
            }
          } else {
            showErrorSummary(
              "Could not submit enquiry",
              data.detail || "An unexpected error occurred. Please try again."
            );
          }
          return;
        }

        const lead = data.lead || {};
        const notification = data.notification || {};
        document.getElementById("success-lead-id").textContent = String(lead.id || "");
        document.getElementById("success-summary").textContent =
          notification.message || "Your enquiry has been saved.";
        document.getElementById("outcome-lead-saved").textContent = data.idempotent_replay
          ? "Already saved (duplicate prevented)"
          : "Saved to database";
        document.getElementById("outcome-business-status").textContent =
          describeBusinessStatus(notification.business_notification_status);
        document.getElementById("outcome-customer-status").textContent =
          describeCustomerStatus(notification.customer_acknowledgement_status);
        document.getElementById("success-detail-link").setAttribute(
          "href",
          "/dashboard/leads/" + encodeURIComponent(String(lead.id || ""))
        );

        form.hidden = true;
        successBox.hidden = false;
        successBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
      } catch (_err) {
        showErrorSummary(
          "Connection error",
          "Could not reach the server. Please verify the demo server is running and try again."
        );
      } finally {
        isSubmitting = false;
        submitBtn.disabled = false;
        btnLabel.textContent = "Submit demo enquiry";
      }
    });
  }

  function renderTimeline(listEl, activities) {
    while (listEl.firstChild) {
      listEl.removeChild(listEl.firstChild);
    }

    activities.forEach(function (activity) {
      const li = document.createElement("li");
      li.className = "timeline-item";

      const dot = document.createElement("span");
      dot.className = "timeline-dot";
      dot.setAttribute("aria-hidden", "true");

      const content = document.createElement("div");
      content.className = "timeline-content";

      const head = document.createElement("div");
      head.className = "timeline-head";

      const typeSpan = document.createElement("span");
      typeSpan.className = "timeline-type";
      if (activity.event_type === "lead_created") {
        typeSpan.textContent = "Lead created";
      } else if (activity.event_type === "status_changed") {
        typeSpan.textContent = "Status changed";
      } else {
        typeSpan.textContent = activity.event_type || "Activity";
      }

      const timeEl = document.createElement("time");
      timeEl.className = "timeline-time";
      timeEl.setAttribute("datetime", activity.created_at || "");
      timeEl.textContent = formatUtcTimestamp(activity.created_at);

      const descP = document.createElement("p");
      descP.className = "timeline-desc";
      descP.textContent = activity.description || "";

      head.appendChild(typeSpan);
      head.appendChild(timeEl);
      content.appendChild(head);
      content.appendChild(descP);
      li.appendChild(dot);
      li.appendChild(content);
      listEl.appendChild(li);
    });
  }

  function initStatusUpdateForm() {
    const form = document.getElementById("status-update-form");
    if (!form) {
      return;
    }

    const leadId = form.getAttribute("data-lead-id");
    const select = document.getElementById("lead-status-select");
    const saveBtn = document.getElementById("status-save-btn");
    const feedback = document.getElementById("status-feedback");
    const badge = document.getElementById("current-status-badge");
    const updatedAtEl = document.getElementById("lead-updated-at");
    const timelineEl = document.getElementById("activity-timeline");

    let isSaving = false;

    function showFeedback(variant, message) {
      feedback.className = "alert alert-" + variant;
      feedback.textContent = message;
      feedback.hidden = false;
    }

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (isSaving) {
        return;
      }

      isSaving = true;
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving…";
      feedback.hidden = true;

      try {
        const response = await fetch("/api/leads/" + encodeURIComponent(leadId) + "/status", {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: select.value }),
        });

        const data = await response.json().catch(function () {
          return {};
        });

        if (!response.ok) {
          showFeedback("error", data.detail || "Could not update status. Please try again.");
          return;
        }

        const lead = data.lead || {};
        const newStatus = lead.status || select.value;
        const label = STATUS_LABELS[newStatus] || newStatus;

        form.setAttribute("data-current-status", newStatus);
        if (badge) {
          badge.className = "status-badge status-badge-lg status-" + newStatus;
          badge.textContent = label;
        }
        if (updatedAtEl && lead.updated_at) {
          updatedAtEl.textContent = formatUtcTimestamp(lead.updated_at);
        }
        if (timelineEl && Array.isArray(lead.activities)) {
          renderTimeline(timelineEl, lead.activities);
        }

        if (data.changed) {
          showFeedback("success", "Status updated to " + label + " and recorded in activity history.");
        } else {
          showFeedback("info", "Status is already " + label + ". No duplicate activity entry was added.");
        }
      } catch (_err) {
        showFeedback("error", "Connection error while updating status. Please try again.");
      } finally {
        isSaving = false;
        saveBtn.disabled = false;
        saveBtn.textContent = "Save status";
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initEnquiryForm();
    initStatusUpdateForm();
  });
})();
