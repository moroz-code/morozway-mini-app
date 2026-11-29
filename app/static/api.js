(() => {
  const base = String(window.MOROZWAY_API_URL || "").replace(/\/+$/, "");
  let lastData = null;
  let minimumWithdrawAmount = 10;
  let selectedTaskId = null;
  let selectedTask = null;
  let casesCache = [];
  let selectedCaseId = null;
  let isSpinning = false;

  function initData() {
    const tg = window.Telegram?.WebApp;
    if (tg && typeof tg.ready === "function") {
      try { tg.ready(); } catch {}
    }
    return String(tg?.initData || "").trim();
  }

  function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;"
    })[char]);
  }

  async function api(path, options = {}) {
    if (!base) {
      throw new Error("Сервер ещё не подключён. Нужен HTTPS-адрес VPS.");
    }
    const raw = initData();
    if (!raw) {
      throw new Error("Открой Mini App через Telegram.");
    }
    const headers = {
      "X-Telegram-Init-Data": raw,
      ...(options.headers || {})
    };
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body === "object") {
      headers["Content-Type"] = headers["Content-Type"] || "application/json";
      body = JSON.stringify(body);
    }
    return fetch(base + path, { ...options, headers, body });
  }

  async function parseError(response) {
    const text = await response.text();
    try {
      const parsed = JSON.parse(text);
      return parsed.message || parsed.error || text || ("HTTP " + response.status);
    } catch {
      return text || ("HTTP " + response.status);
    }
  }

  function syncBalance(newBalance) {
    const val = Math.max(0, Number(newBalance) || 0);
    if (lastData && lastData.stats) {
      lastData.stats.balance = val;
    }
    if (typeof balance !== "undefined") {
      balance = val;
      if (typeof updateBalance === "function") updateBalance();
    }
    const profileBalance = document.getElementById("profileBalance");
    const profileStars = document.getElementById("profileStars");
    if (profileBalance) profileBalance.innerHTML = val + ' <span class="star">★</span>';
    if (profileStars) profileStars.textContent = val;
  }

  function fillDefaultDestination() {
    const destInput = document.getElementById("withdrawDestination");
    if (!destInput) return;
    const uname = lastData?.user?.username || window.Telegram?.WebApp?.initDataUnsafe?.user?.username || "";
    const uid = lastData?.user?.id || window.Telegram?.WebApp?.initDataUnsafe?.user?.id || "";
    if (!destInput.value.trim()) {
      destInput.value = uname ? `@${uname}` : (uid ? String(uid) : "");
    }
  }

  function applyData(data) {
    const verifiedId = Number(data?.user?.id);
    const liveId = Number(window.Telegram?.WebApp?.initDataUnsafe?.user?.id || 0);
    if (!Number.isSafeInteger(verifiedId) || verifiedId <= 0 || (liveId && liveId !== verifiedId)) {
      throw new Error("Сервер не подтвердил Telegram ID. Персональные данные не загружены.");
    }

    const previousId = Number(window.MOROZWAY_VERIFIED_USER_ID || 0);
    if (previousId !== verifiedId) {
      if (typeof window.MOROZWAY_RESET_ACCOUNT_STATE === "function") {
        window.MOROZWAY_RESET_ACCOUNT_STATE();
      }
      casesCache = [];
      selectedCaseId = null;
      selectedTaskId = null;
      selectedTask = null;
    }
    window.MOROZWAY_VERIFIED_USER_ID = verifiedId;
    if (typeof window.MOROZWAY_SET_VERIFIED_USER_ID === "function") {
      window.MOROZWAY_SET_VERIFIED_USER_ID(verifiedId);
    }
    lastData = data;

    const profileName = document.getElementById("profileName");
    const profileId = document.getElementById("profileId");
    const avatarEl = document.querySelector("#profileScreen .profile-avatar");

    if (profileName && data.user) {
      profileName.textContent =
        data.user.first_name || data.user.username || "Пользователь";
    }
    if (profileId && data.user) {
      profileId.textContent = "Telegram ID: " + data.user.id;
    }
    if (avatarEl && data.user) {
      const label = (data.user.first_name || data.user.username || "?").trim();
      avatarEl.replaceChildren();
      if (data.user.photo_url) {
        const image = document.createElement("img");
        image.src = data.user.photo_url;
        image.alt = "Аватар Telegram";
        image.referrerPolicy = "no-referrer";
        image.style.cssText = "width:100%;height:100%;object-fit:cover;border-radius:inherit";
        avatarEl.appendChild(image);
      } else avatarEl.textContent = label ? label[0].toUpperCase() : "?";
    }
    const profileUsername = document.getElementById("profileUsername");
    if (profileUsername) profileUsername.textContent = data.user.username ? "@" + data.user.username : "Username не указан";
    const profileReferralLink = document.getElementById("profileReferralLink");
    if (profileReferralLink && data.referral_link) profileReferralLink.textContent = data.referral_link;

    syncBalance(data.stats?.balance ?? 0);
    const friendsCount = Number(data.stats?.referral_count || 0);
    const homeFriends = document.getElementById("homeFriends");
    const profileFriends = document.getElementById("profileFriends");
    const referralCount = document.getElementById("referralCount");
    const referralEarned = document.getElementById("referralEarned");
    const referralReward = Math.max(0, Math.min(1000, Math.floor(Number(data.referral_reward ?? 2))));
    const homeReferralReward = document.getElementById("homeReferralReward");
    if (homeReferralReward) homeReferralReward.textContent = "+" + referralReward;
    const referralLink = document.getElementById("referralLink");

    if (homeFriends) homeFriends.textContent = friendsCount;
    if (profileFriends) profileFriends.textContent = friendsCount;
    if (referralCount) referralCount.textContent = friendsCount;
    if (referralEarned) referralEarned.textContent = (data.stats?.referral_earned || 0) + " ⭐";
    if (referralLink && data.referral_link) referralLink.textContent = data.referral_link;

    if (data.stats?.days_in_bot !== undefined) {
      const days = Math.max(1, Number(data.stats.days_in_bot) || 1);
      const homeDays = document.getElementById("homeDays");
      const profileDays = document.getElementById("profileDays");
      if (homeDays) homeDays.textContent = days;
      if (profileDays) profileDays.textContent = days;
    }

    fillDefaultDestination();
    updateProfileLevelRow();
    renderTasks();
  }

  function updateProfileLevelRow() {
    const statsList = document.querySelector("#profileScreen .profile-stats-list");
    if (!statsList) return;
    let row = document.getElementById("profileLevelRow");
    if (!row) {
      row = document.createElement("div");
      row.id = "profileLevelRow";
      row.className = "profile-stat-row";
      row.innerHTML = '<span>Уровень</span><b id="profileLevelValue">Бронза</b>';
      statsList.appendChild(row);
    }
    const levelVal = document.getElementById("profileLevelValue");
    if (levelVal) {
      levelVal.textContent = lastData?.level?.level || "Бронза";
    }
  }

  async function refresh() {
    if (!base || !initData()) return;
    try {
      const response = await api("/api/me");
      if (!response.ok) {
        const body = await response.text();
        if (response.status === 403 && /blocked/i.test(body)) {
          showBlockedState();
          return;
        }
        throw new Error(body || ("HTTP " + response.status));
      }
      applyData(await response.json());
    } catch (error) {
      console.warn("MOROZWAY API:", error.message);
      const notice = document.getElementById("apiNotice") || document.querySelector(".balance-status");
      if (notice) {
        notice.textContent = "Ошибка: " + String(error.message).slice(0, 80);
      }
    }
  }

  function showBlockedState() {
    const amount = document.querySelector(".amount");
    if (amount) amount.textContent = "🚫";
    const status = document.querySelector(".balance-status");
    if (status) status.textContent = "Аккаунт заблокирован";
    const list = document.getElementById("morozwayTaskList");
    if (list) {
      list.innerHTML = '<div class="card" style="padding:16px;margin:10px 0"><p>Ваш аккаунт заблокирован. Доступ к заданиям закрыт.</p></div>';
    }
  }

  function ensureTaskContainer() {
    const screen = document.getElementById("tasksScreen");
    if (!screen) return null;
    let container = document.getElementById("morozwayTaskList");
    if (!container) {
      container = document.createElement("div");
      container.id = "morozwayTaskList";
      container.style.padding = "10px 0";
      screen.appendChild(container);
    }
    return container;
  }

  function getAvailableTasks() {
    return Array.isArray(lastData?.tasks)
      ? lastData.tasks.filter(task => task && Number.isSafeInteger(Number(task.id)) && Number(task.id) > 0)
      : [];
  }

  function renderTasks() {
    const container = ensureTaskContainer();
    if (!container) return;
    container.replaceChildren();

    const tasks = getAvailableTasks();
    if (!tasks.length) {
      const empty = document.createElement("p");
      empty.className = "task-empty";
      empty.style.cssText = "padding:16px;text-align:center;color:var(--text-muted);font-size:13px";
      empty.textContent = lastData
        ? "Сейчас нет активных заданий."
        : "Открой Mini App через Telegram, чтобы загрузить задания.";
      container.appendChild(empty);
      return;
    }

    tasks.forEach(task => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "task-item";
      card.style.cssText = "display:flex;width:100%;text-align:left;margin:8px 0;cursor:pointer";
      const icon = document.createElement("span");
      icon.className = "task-item-icon";
      icon.textContent = "💬";
      const body = document.createElement("span");
      body.className = "task-item-body";
      const title = document.createElement("b");
      title.textContent = String(task.title || "Задание");
      const status = String(task.user_status || "available");
      const statusLabels = {
        pending: "На проверке",
        completed: "Уже выполнено",
        limit_reached: "Лимит выполнений исчерпан",
        rejected: "Отклонено — можно отправить повторно",
        available: "Доступно"
      };
      const details = document.createElement("small");
      details.textContent = "+" + Math.max(0, Number(task.reward) || 0) +
        " ★ · " + Math.max(1, Number(task.required_screenshots) || 1) +
        " скринш. · " + (statusLabels[status] || "Доступно");
      body.append(title, details);
      const arrow = document.createElement("span");
      arrow.className = "task-item-arrow";
      arrow.textContent = ["pending", "completed", "limit_reached"].includes(status) ? "✓" : "›";
      card.append(icon, body, arrow);
      const unavailable = ["pending", "completed", "limit_reached"].includes(status);
      card.disabled = unavailable;
      if (unavailable) card.style.opacity = "0.62";
      else card.addEventListener("click", () => selectTask(task));
      container.appendChild(card);
    });
  }

  function selectTask(task) {
    selectedTaskId = Number(task.id);
    selectedTask = task;

    window.commentTaskConfig = {
      taskId: Number(task.id),
      title: task.title,
      reward: Number(task.reward),
      requiredScreenshots: Number(task.required_screenshots),
      description: task.description || "",
      commentText: task.comment || "",
      imageUrl: ""
    };

    if (typeof window.openCommentTasks === "function") {
    const original = window.openCommentTasks;
    window.openCommentTasks = function() {
      original();
      const button = document.getElementById("submitCommentTask");
      const notice = document.getElementById("commentSubmitNotice");
      const input = document.getElementById("commentScreenshots");
      const preview = document.getElementById("commentPreview");
      const counter = document.getElementById("screenshotCounter");
      if (input) input.remove();
      if (preview) preview.replaceChildren();
      if (counter) counter.textContent = "Фотографии отправляются в чат с ботом";
      if (!button || button.dataset.morozwayBound) return;
      button.dataset.morozwayBound = "1";
      button.disabled = false;
      button.textContent = "Отправить на проверку";
      button.onclick = async () => {
        const cfg = window.commentTaskConfig || {};
        if (!Number.isSafeInteger(Number(cfg.taskId)) || Number(cfg.taskId) <= 0) {
          if (notice) notice.textContent = "Не удалось определить задание. Выбери его снова.";
          return;
        }
        button.disabled = true;
        button.textContent = "Отправляем...";
        try {
          const response = await api("/api/submit/start", {
            method: "POST",
            body: { task_id: Number(cfg.taskId), comment: String(cfg.commentText || "") }
          });
          if (!response.ok) throw new Error(await parseError(response));
          const result = await response.json();
          if (!result.ok) throw new Error(result.message || "Не удалось начать отправку");
          if (notice) notice.textContent = "Бот написал тебе в Telegram. Отправь фотографии прямо в чат.";
          if (window.Telegram?.WebApp?.close) window.Telegram.WebApp.close();
        } catch (error) {
          if (notice) notice.textContent = error.message || "Не удалось начать отправку.";
          button.disabled = false;
          button.textContent = "Повторить";
        }
      };
    };
  }

  refresh();
})();
