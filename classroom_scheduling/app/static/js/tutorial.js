document.addEventListener("DOMContentLoaded", () => {
  const userId = document.body.dataset.userId || "";
  const userRole = document.body.dataset.userRole || "";

  if (!userId || !userRole) return;

  const STORAGE_KEY = `evsu_it_tour_done_${userRole}_${userId}`;

  const ADMIN_STEPS = [
    {
      selector: ".brand",
      title: "Welcome to IT Facility Track",
      desc: "This quick guide walks you through managing EVSU IT classrooms, schedules, and instructor reservations."
    },
    {
      selector: '.nav-links a[href="/"]',
      title: "Master Calendar & Room Availability",
      desc: "Click any date on the calendar to inspect occupied EVSU classes, vacant slots, and approved room reservations."
    },
    {
      selector: '.nav-links a[href="/admin/requests"]',
      title: "Reservation Requests",
      desc: "Review, approve, or reject classroom reservation requests submitted by instructors in real time."
    },
    {
      selector: '.nav-links a[href="/admin/accounts"]',
      title: "Account Manager",
      desc: "Approve pending instructor registrations, toggle reservation access, or reset instructor passwords."
    },
    {
      selector: '.nav-links a[href="/admin/import-evsu"]',
      title: "EVSU Schedule Importer",
      desc: "Upload official EVSU Rooms Utilization PDF or DOCX files to automatically populate semester schedules."
    },
    {
      selector: "#profileDropdownTrigger",
      title: "Profile, Help & Replay Tour",
      desc: "Update your photo, change your password, message instructors in Help & Messenger, or replay this tutorial anytime."
    }
  ];

  const INSTRUCTOR_STEPS = [
    {
      selector: ".brand",
      title: "Welcome to IT Facility Track",
      desc: "Here is a quick tour on how to check classroom availability and reserve rooms for your classes."
    },
    {
      selector: '.nav-links a[href="/instructor/schedules"]',
      title: "Classroom Calendar",
      desc: "Select a date on the calendar to view official EVSU schedules and request any open vacant time slot."
    },
    {
      selector: '.nav-links a[href="/instructor/requests"]',
      title: "My Reservation Requests",
      desc: "Track the approval status of your room requests, cancel pending submissions, or manage approved bookings."
    },
    {
      selector: "#profileDropdownTrigger",
      title: "Account & Help Messenger",
      desc: "Manage your profile photo and password, chat with the Master Admin for support, or replay this guide anytime."
    }
  ];

  const steps = userRole === "master_admin" ? ADMIN_STEPS : INSTRUCTOR_STEPS;

  let currentStep = 0;
  let backdropEl = null;
  let cardEl = null;
  let activeTarget = null;

  function clearHighlight() {
    if (activeTarget) {
      activeTarget.classList.remove("evsu-tour-highlight");
      activeTarget = null;
    }
  }

  function endTour(markSeen = true) {
    clearHighlight();
    if (backdropEl) {
      backdropEl.remove();
      backdropEl = null;
    }
    if (cardEl) {
      cardEl.remove();
      cardEl = null;
    }
    if (markSeen) {
      localStorage.setItem(STORAGE_KEY, "1");
    }
    document.removeEventListener("keydown", handleKeyDown);
    window.removeEventListener("resize", positionCard);
  }

  function handleKeyDown(e) {
    if (e.key === "Escape") {
      endTour(true);
    } else if (e.key === "ArrowRight") {
      if (currentStep < steps.length - 1) {
        renderStep(currentStep + 1);
      } else {
        endTour(true);
      }
    } else if (e.key === "ArrowLeft" && currentStep > 0) {
      renderStep(currentStep - 1);
    }
  }

  function positionCard() {
    if (!cardEl) return;

    if (!activeTarget) {
      cardEl.style.top = "50%";
      cardEl.style.left = "50%";
      cardEl.style.transform = "translate(-50%, -50%)";
      return;
    }

    cardEl.style.transform = "none";
    const rect = activeTarget.getBoundingClientRect();
    const cardRect = cardEl.getBoundingClientRect();
    const margin = 14;

    let top = rect.bottom + margin;
    if (top + cardRect.height > window.innerHeight - margin) {
      top = Math.max(margin, rect.top - cardRect.height - margin);
    }

    let left = rect.left + rect.width / 2 - cardRect.width / 2;
    left = Math.max(margin, Math.min(window.innerWidth - cardRect.width - margin, left));

    cardEl.style.top = `${Math.round(top)}px`;
    cardEl.style.left = `${Math.round(left)}px`;
  }

  function renderStep(index) {
    currentStep = index;
    const step = steps[currentStep];

    clearHighlight();
    const target = step.selector ? document.querySelector(step.selector) : null;
    if (target && target.offsetParent !== null) {
      activeTarget = target;
      activeTarget.classList.add("evsu-tour-highlight");
      activeTarget.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    const isFirst = currentStep === 0;
    const isLast = currentStep === steps.length - 1;

    cardEl.innerHTML = `
      <div class="evsu-tour-header">
        <span class="evsu-tour-badge">
          <iconify-icon icon="mdi:compass-outline" width="15"></iconify-icon>
          System Guide
        </span>
        <button type="button" class="evsu-tour-close" aria-label="Close tutorial">&times;</button>
      </div>
      <h4 class="evsu-tour-title">${step.title}</h4>
      <p class="evsu-tour-desc">${step.desc}</p>
      <div class="evsu-tour-footer">
        <span class="evsu-tour-steps">Step ${currentStep + 1} of ${steps.length}</span>
        <div class="evsu-tour-actions">
          ${
            isFirst
              ? `<button type="button" class="evsu-tour-btn evsu-tour-btn-secondary" data-tour-action="skip">Skip</button>`
              : `<button type="button" class="evsu-tour-btn evsu-tour-btn-secondary" data-tour-action="prev">Back</button>`
          }
          <button type="button" class="evsu-tour-btn evsu-tour-btn-primary" data-tour-action="next">
            ${isLast ? "Finish" : "Next"}
          </button>
        </div>
      </div>
    `;

    cardEl.querySelector(".evsu-tour-close").addEventListener("click", () => endTour(true));
    const prevBtn = cardEl.querySelector('[data-tour-action="prev"]');
    const skipBtn = cardEl.querySelector('[data-tour-action="skip"]');
    const nextBtn = cardEl.querySelector('[data-tour-action="next"]');

    if (prevBtn) prevBtn.addEventListener("click", () => renderStep(currentStep - 1));
    if (skipBtn) skipBtn.addEventListener("click", () => endTour(true));
    if (nextBtn) {
      nextBtn.addEventListener("click", () => {
        if (isLast) {
          endTour(true);
        } else {
          renderStep(currentStep + 1);
        }
      });
    }

    positionCard();
  }

  function startTour() {
    endTour(false);

    // Close profile popup menu if open
    const popupMenu = document.getElementById("profilePopupMenu");
    const popupTrigger = document.getElementById("profileDropdownTrigger");
    if (popupMenu) popupMenu.classList.remove("show", "open");
    if (popupTrigger) popupTrigger.setAttribute("aria-expanded", "false");

    backdropEl = document.createElement("div");
    backdropEl.className = "evsu-tour-backdrop";
    backdropEl.addEventListener("click", () => endTour(true));

    cardEl = document.createElement("div");
    cardEl.className = "evsu-tour-card";
    cardEl.setAttribute("role", "dialog");
    cardEl.setAttribute("aria-modal", "true");

    document.body.appendChild(backdropEl);
    document.body.appendChild(cardEl);

    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("resize", positionCard);

    renderStep(0);
  }

  // Manual trigger from Profile Dropdown Menu
  const replayBtn = document.getElementById("startTutorialBtn");
  if (replayBtn) {
    replayBtn.addEventListener("click", (e) => {
      e.preventDefault();
      startTour();
    });
  }

  // Auto-launch once on first login
  if (!localStorage.getItem(STORAGE_KEY)) {
    setTimeout(startTour, 450);
  }
});