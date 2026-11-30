(() => {
  const app = document.querySelector(".app");
  if (!app) return;

  // Full-screen page stack with smooth transitions
  const pageStack = [];
  let activePage = null;

  function activatePage(id) {
    const page = document.getElementById(id);
    if (!page) return;
    if (activePage !== id) pageStack.push(activePage);
    app.classList.add("page-mode");
    app.querySelectorAll(".page-active").forEach(el => el.classList.remove("page-active"));
    page.classList.add("page-active");
    page.style.display = "block";
    activePage = id;
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  function goBack() {
    const previous = pageStack.pop();
    app.querySelectorAll(".page-active").forEach(el => {
      el.classList.remove("page-active");
      el.style.display = "none";
    });
    if (previous && document.getElementById(previous)) {
      const page = document.getElementById(previous);
      page.classList.add("page-active");
      page.style.display = "block";
      activePage = previous;
      app.classList.add("page-mode");
    } else {
      activePage = null;
      app.classList.remove("page-mode");
    }
    window.scrollTo({ top: 0, behavior: "auto" });
  }

  const wrapOpen = (name, id) => {
    const original = window[name];
    if (typeof original !== "function") return;
    window[name] = function (...args) {
      original.apply(this, args);
      activatePage(id);
    };
  };
  const wrapClose = (name) => {
    const original = window[name];
    if (typeof original !== "function") return;
    window[name] = function (...args) {
      original.apply(this, args);
      goBack();
    };
  };

  wrapOpen("openCase", "caseScreen");
  wrapOpen("openTasks", "tasksScreen");
  wrapOpen("openProfile", "profileScreen");
  wrapOpen("openReferrals", "referralScreen");
  wrapOpen("openWithdraw", "withdrawScreen");
  wrapOpen("openCommentTasks", "commentTaskScreen");
  wrapOpen("openDirectTask", "directTaskScreen");
  wrapClose("closeCase");
  wrapClose("closeTasks");
  wrapClose("closeProfile");
  wrapClose("closeReferrals");
  wrapClose("closeWithdraw");
  wrapClose("closeCommentTasks");
  wrapClose("closeDirectTask");

  // Theme picker — matches screenshot bottom sheet + Mono
  const root = document.documentElement;
  const themeButtons = [...document.querySelectorAll(".theme-dot")];
  const allowedThemes = [
    "red", "blue", "purple", "emerald", "pink", "cyan",
    "orange", "gold", "violet", "ice", "mint", "rose", "mono"
  ];
  const popover = document.getElementById("themePopover");
  const trigger = document.querySelector(".theme-trigger");
  let verifiedTelegramId = "";

  const applyTheme = (theme, persist = true) => {
    const value = allowedThemes.includes(theme) ? theme : "mono";
    root.dataset.theme = value;
    themeButtons.forEach(btn =>
      btn.classList.toggle("is-active", btn.dataset.theme === value)
    );
    if (persist && verifiedTelegramId) {
      try {
        localStorage.setItem("morozway_theme_" + verifiedTelegramId, value);
      } catch (_) {}
    }
  };

  // До ответа /api/me тема всегда нейтральная: чужие локальные настройки не читаются.
  applyTheme("mono", false);
  window.MOROZWAY_SET_VERIFIED_USER_ID = (telegramId) => {
    const id = Number(telegramId);
    if (!Number.isSafeInteger(id) || id <= 0) return;
    verifiedTelegramId = String(id);
    let savedTheme = "mono";
    try {
      savedTheme = localStorage.getItem("morozway_theme_" + verifiedTelegramId) || "mono";
    } catch (_) {}
    if (savedTheme === "red") savedTheme = "mono";
    applyTheme(savedTheme, false);
  };
  window.MOROZWAY_CLEAR_VERIFIED_USER = () => {
    verifiedTelegramId = "";
    applyTheme("mono", false);
  };

  themeButtons.forEach(btn =>
    btn.addEventListener("click", () => {
      applyTheme(btn.dataset.theme);
      if (popover) popover.hidden = true;
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    })
  );

  window.toggleThemePicker = () => {
    if (!popover) return;
    const opening = popover.hidden;
    popover.hidden = !opening;
    if (trigger) trigger.setAttribute("aria-expanded", String(opening));
  };

  document.addEventListener("click", event => {
    if (!popover || popover.hidden) return;
    if (popover.contains(event.target) || (trigger && trigger.contains(event.target))) return;
    // Only close if clicking outside the sheet panel itself when backdrop is used
    if (event.target.classList.contains("theme-sheet-backdrop")) {
      popover.hidden = true;
      if (trigger) trigger.setAttribute("aria-expanded", "false");
    }
  });

  // Soft falling dots — lightweight snowfall
  const snow = document.getElementById("snowfield");
  const reducedMotion =
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let canvas, ctx, flakes = [], frame = 0, width = 0, height = 0, lastTime = 0;

  function resizeSnow() {
    if (!snow) return;
    if (!canvas) {
      canvas = document.createElement("canvas");
      snow.replaceChildren(canvas);
      ctx = canvas.getContext("2d");
      if (!ctx) return;
    }
    const rect = snow.getBoundingClientRect();
    width = Math.max(1, rect.width);
    height = Math.max(1, rect.height);
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    flakes = Array.from({ length: 46 }, () => ({
      x: Math.random() * width,
      y: Math.random() * height,
      r: 0.8 + Math.random() * 1.8,
      speed: 13 + Math.random() * 23,
      drift: 5 + Math.random() * 12,
      phase: Math.random() * Math.PI * 2,
      alpha: 0.12 + Math.random() * 0.28
    }));
    drawSnow(0, true);
  }

  function drawFlake(f) {
    ctx.beginPath();
    ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
    ctx.fillStyle = `rgba(235,242,255,${f.alpha})`;
    ctx.fill();
  }

  function drawSnow(time, staticFrame = false) {
    if (!ctx) return;
    const dt = lastTime ? Math.min((time - lastTime) / 1000, 0.04) : 0;
    lastTime = time;
    ctx.clearRect(0, 0, width, height);
    flakes.forEach(f => {
      if (!staticFrame) {
        f.y += f.speed * dt;
        f.x += Math.sin(time / 1500 + f.phase) * f.drift * dt;
        if (f.y > height + 5) {
          f.y = -5;
          f.x = Math.random() * width;
        }
        if (f.x < -5) f.x = width + 3;
        if (f.x > width + 5) f.x = -3;
      }
      drawFlake(f);
    });
    if (!reducedMotion) frame = requestAnimationFrame(drawSnow);
  }

  if (snow) {
    resizeSnow();
    if (!reducedMotion) {
      window.addEventListener("resize", resizeSnow, { passive: true });
      document.addEventListener("visibilitychange", () => {
        if (document.hidden) {
          cancelAnimationFrame(frame);
          lastTime = 0;
        } else {
          lastTime = 0;
          frame = requestAnimationFrame(drawSnow);
        }
      });
    }
  }

  // Value bump on balance / stats change
  const bumpElement = (el) => {
    if (!el || reducedMotion) return;
    el.classList.remove("is-updated");
    void el.offsetWidth;
    el.classList.add("is-updated");
  };

  let snapshot = "";
  const collectSnapshot = () => {
    const amountEl = document.querySelector(".amount");
    const caseBalEl = document.getElementById("caseBalance");
    const statVals = [...document.querySelectorAll(".stats .stat b")]
      .map(n => n.textContent)
      .join(",");
    return `${amountEl ? amountEl.textContent : ""}|${caseBalEl ? caseBalEl.textContent : ""}|${statVals}`;
  };

  snapshot = collectSnapshot();
  if (typeof MutationObserver !== "undefined") {
    const observer = new MutationObserver(() => {
      const next = collectSnapshot();
      if (next !== snapshot) {
        snapshot = next;
        bumpElement(document.querySelector(".amount"));
        bumpElement(document.getElementById("caseBalance"));
        document.querySelectorAll(".stats .stat b").forEach(bumpElement);
      }
    });
    observer.observe(app, { childList: true, subtree: true, characterData: true });
  }

  // Tactile tap feedback
  document.addEventListener(
    "click",
    (event) => {
      const button = event.target.closest("button");
      if (!button || button.disabled || reducedMotion) return;
      button.classList.remove("tap-pop");
      void button.offsetWidth;
      button.classList.add("tap-pop");
    },
    { passive: true }
  );

  // Telegram WebApp ready + expand
  try {
    const tg = window.Telegram && window.Telegram.WebApp;
    if (tg) {
      tg.ready();
      tg.expand();
      if (tg.setHeaderColor) tg.setHeaderColor("#07070c");
      if (tg.setBackgroundColor) tg.setBackgroundColor("#07070c");
    }
  } catch (_) {}
})();
