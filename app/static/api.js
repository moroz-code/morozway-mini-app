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

  function resetAccountState() {
    lastData = null;
    minimumWithdrawAmount = 10;
    selectedTaskId = null;
    selectedTask = null;
    casesCache = [];
    selectedCaseId = null;
    isSpinning = false;
    window.MOROZWAY_VERIFIED_USER_ID = 0;
    window.commentTaskConfig = null;

    if (typeof balance !== "undefined") {
      balance = 0;
      if (typeof updateBalance === "function") updateBalance();
    }

    ["copyRefLink", "shareRefLink"].forEach(id => {
      const button = document.getElementById(id);
      if (button) button.disabled = true;
    });
    const defaults = {
      profileName: "Пользователь",
      profileId: "Telegram ID: —",
      profileUsername: "Username не указан",
      profileReferralLink: "—",
      profileReferralEarned: "0 ★",
      referralLink: "—",
      homeReferralReward: "+0",
      homeFriends: "0",
      profileFriends: "0",
      referralCount: "0",
      referralEarned: "0 ⭐",
      homeDays: "—",
      profileDays: "—",
      profileBalance: "0 ★",
      profileStars: "0",
      withdrawBalance: "0 ★",
      withdrawTopBalance: "0",
      withdrawStatus: ""
    };
    Object.entries(defaults).forEach(([id, value]) => {
      const element = document.getElementById(id);
      if (element) element.textContent = value;
    });

    [
      "morozwayTaskList",
      "morozwayLeaderboard",
      "morozwayReferralLeaderboard",
      "refTopList",
      "withdrawHistoryList"
    ].forEach(id => {
      const element = document.getElementById(id);
      if (element) element.replaceChildren();
    });

    ["withdrawDestination", "withdrawCustom"].forEach(id => {
      const input = document.getElementById(id);
      if (input) input.value = "";
    });
    document.querySelectorAll("#withdrawScreen .withdraw-amount").forEach(button => {
      button.classList.remove("is-selected");
    });
    const submitButton = document.getElementById("withdrawSubmit");
    if (submitButton) submitButton.disabled = false;
    const avatar = document.querySelector("#profileScreen .profile-avatar");
    if (avatar) avatar.textContent = "?";
    if (typeof window.MOROZWAY_CLEAR_VERIFIED_USER === "function") {
      window.MOROZWAY_CLEAR_VERIFIED_USER();
    }
  }

  window.MOROZWAY_RESET_ACCOUNT_STATE = resetAccountState;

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
    const profileReferralEarned = document.getElementById("profileReferralEarned");
    if (profileReferralEarned) profileReferralEarned.textContent = (Number(data.stats?.referral_earned) || 0) + " ★";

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
    const referralUrl = String(data.referral_link || "").trim();
    let referralUrlValid = false;
    try {
      const parsedReferralUrl = new URL(referralUrl);
      referralUrlValid = parsedReferralUrl.protocol === "https:" &&
        ["t.me", "telegram.me"].includes(parsedReferralUrl.hostname) &&
        /^\/[^\s]+$/.test(parsedReferralUrl.pathname);
    } catch {}
    if (referralLink) {
      referralLink.textContent = referralUrlValid ? referralUrl : "Ссылка временно недоступна";
    }
    ["copyRefLink", "shareRefLink"].forEach(id => {
      const button = document.getElementById(id);
      if (button) button.disabled = !referralUrlValid;
    });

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
    if (!base || !initData()) return null;
    try {
      const response = await api("/api/me");
      if (!response.ok) {
        const body = await response.text();
        if (response.status === 403 && /blocked/i.test(body)) {
          showBlockedState();
          return null;
        }
        throw new Error(body || ("HTTP " + response.status));
      }
      const data = await response.json();
      applyData(data);
      return data;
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
      const taskType = String(task.task_type || "proof");
      icon.textContent = taskType === "subscribe" ? "📣" : taskType === "open_bot" ? "🤖" : "💬";
      const body = document.createElement("span");
      body.className = "task-item-body";
      const title = document.createElement("b");
      title.textContent = String(task.title || "Задание");
      const status = String(task.user_status || "available");
      const statusLabels = {
        pending: "На проверке",
        pending_other: "Другая заявка на проверке",
        completed: "Уже выполнено",
        limit_reached: "Лимит выполнений исчерпан",
        rejected: "Отклонено — можно отправить повторно",
        available: "Доступно"
      };
      const details = document.createElement("small");
      const taskKindLabel = taskType === "subscribe" ? "подписка" : taskType === "open_bot" ? "запуск бота" : Math.max(1, Number(task.required_screenshots) || 1) + " скринш.";
      details.textContent = "+" + Math.max(0, Number(task.reward) || 0) +
        " ★ · " + taskKindLabel + " · " + (statusLabels[status] || "Доступно");
      body.append(title, details);
      const arrow = document.createElement("span");
      arrow.className = "task-item-arrow";
      arrow.textContent = ["pending", "completed", "limit_reached"].includes(status) ? "✓" : "›";
      card.append(icon, body, arrow);
      const unavailable = ["pending", "pending_other", "completed", "limit_reached"].includes(status);
      card.disabled = unavailable;
      if (unavailable) card.style.opacity = "0.62";
      else card.addEventListener("click", () => selectTask(task));
      container.appendChild(card);
    });
  }

  function selectTask(task) {
    const directType = String(task.task_type || "proof");
    if (directType === "subscribe" || directType === "open_bot") {
      if (typeof window.openDirectTask === "function") window.openDirectTask(task);
      return;
    }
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
      window.openCommentTasks();
    }
  }

  window.MOROZWAY_COMPLETE_SUBSCRIBE_TASK = async (taskId) => {
    const id = Number(taskId);
    if (!Number.isSafeInteger(id) || id <= 0) throw new Error("Некорректное задание.");
    const response = await api("/api/tasks/" + id + "/complete", { method: "POST" });
    if (!response.ok) throw new Error(await parseError(response));
    const result = await response.json();
    await refresh();
    renderTasks();
    return result;
  };

  function rewardEmoji(reward) {
    const title = String(reward?.title || "").toLowerCase();
    if (title.includes("роз")) return "🌹";
    if (title.includes("мишк")) return "🧸";
    if (title.includes("букет")) return "💐";
    if (title.includes("торт")) return "🎂";
    if (title.includes("кольц")) return "💍";
    if (title.includes("ракет")) return "🚀";
    if (title.includes("пуст") || title.includes("ничего") || reward?.type === "empty" || reward?.reward_type === "empty") return "⚪";
    return "🎁";
  }

  function isEmptyReward(reward) {
    const title = String(reward?.title || "").trim().toLowerCase();
    const type = String(reward?.type || reward?.reward_type || "").toLowerCase();
    return type === "empty" || title === "пусто" || title === "ничего";
  }

  function buildRouletteStrip(rewards) {
    const pool = Array.isArray(rewards) && rewards.length
      ? rewards
      : [{ title: "Пусто", type: "empty", amount: 0 }];
    const strip = [];
    for (let i = 0; i < 32; i++) {
      strip.push(pool[i % pool.length]);
    }
    return strip;
  }

  function renderRouletteItems(track, items) {
    if (!track) return;
    track.innerHTML = items.map((item, idx) => `
      <div class="case-prize" data-slot="${idx}">
        ${rewardEmoji(item)}
        <small>${escapeHTML(item.title)}</small>
      </div>
    `).join("");
  }

  function getActiveCase() {
    if (!casesCache.length) return null;
    return casesCache.find(c => Number(c.id) === Number(selectedCaseId)) || casesCache[0];
  }

  function renderCaseView() {
    const screen = document.getElementById("caseScreen");
    if (!screen) return;

    const activeCase = getActiveCase();
    const costEl = screen.querySelector(".case-cost");
    const oddsEl = screen.querySelector(".case-odds");
    const track = document.getElementById("caseTrack");
    const spinBtn = document.getElementById("spinButton");

    if (!activeCase) {
      if (costEl) costEl.textContent = "Кейс закрыт";
      if (spinBtn) spinBtn.disabled = true;
      return;
    }

    selectedCaseId = Number(activeCase.id);
    if (costEl) {
      costEl.textContent = `${Number(activeCase.price)} ★ · Прокрут`;
    }
    if (spinBtn && !isSpinning) {
      spinBtn.disabled = false;
    }

    const rewards = Array.isArray(activeCase.rewards) ? activeCase.rewards : [];
    if (oddsEl) {
      oddsEl.innerHTML = rewards.map(r => `
        <div>
          ${rewardEmoji(r)}
          <b>${escapeHTML(r.title)}</b>
          <small style="display:block;font-size:10px;color:var(--text-muted);margin-top:2px">${Number(r.chance_pct || 0)}%</small>
        </div>
      `).join("");
    }

    if (track && !isSpinning) {
      track.style.transition = "none";
      track.style.transform = "translateX(0px)";
      renderRouletteItems(track, buildRouletteStrip(rewards));
    }
  }

  async function loadCases() {
    const screen = document.getElementById("caseScreen");
    const costEl = screen?.querySelector(".case-cost");
    const spinBtn = document.getElementById("spinButton");
    if (costEl) costEl.textContent = "Временно недоступно";
    if (spinBtn) {
      spinBtn.disabled = true;
      spinBtn.textContent = "Скоро";
    }
    const resultNotice = document.getElementById("caseResult");
    if (resultNotice) resultNotice.textContent = "Раздел временно отключён.";
  }

  window.spinCase = function() {
    const resultNotice = document.getElementById("caseResult");
    if (resultNotice) resultNotice.textContent = "Раздел временно отключён.";
  };

  async function loadLeaderboard() {
    const profile = document.getElementById("profileScreen");
    if (!profile || !base || !initData()) return;

    let box = document.getElementById("morozwayLeaderboard");
    if (!box) {
      box = document.createElement("div");
      box.id = "morozwayLeaderboard";
      box.style.marginTop = "18px";
      profile.appendChild(box);
    }

    box.innerHTML = '<p style="color:var(--text-muted);font-size:13px;text-align:center">Загружаем рейтинг...</p>';

    try {
      const response = await api("/api/leaderboard");
      if (!response.ok) {
        throw new Error(await parseError(response));
      }
      const data = await response.json();
      const items = Array.isArray(data.leaderboard) ? data.leaderboard : [];
      const myId = Number(lastData?.user?.id || 0);

      const rankBadge = data.user_rank
        ? `<span style="font-size:12px;color:var(--text-muted)">Ваше место: <b style="color:#fff">#${Number(data.user_rank)}</b></span>`
        : "";

      box.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin:0 0 10px">
          <h3 style="font-size:15px;margin:0;color:#fff">🏆 Топ игроков</h3>
          ${rankBadge}
        </div>
        <div class="profile-stats-list">
          ${
            items.length
              ? items.map(item => {
                  const rank = Number(item.rank);
                  const medal = rank === 1 ? "🥇" : rank === 2 ? "🥈" : rank === 3 ? "🥉" : `#${rank}`;
                  const name = item.first_name || (item.username ? "@" + item.username : "Игрок");
                  const isMe = myId && Number(item.telegram_id) === myId;
                  return `
                    <div class="profile-stat-row" style="${isMe ? "background:rgba(var(--accent-rgb),0.14);border-radius:12px;padding-left:10px;padding-right:10px" : ""}">
                      <span>
                        <b>${medal}</b> ${escapeHTML(name)}
                        <small style="color:var(--text-muted);margin-left:6px">${escapeHTML(item.level || "")}</small>
                      </span>
                      <b>${Number(item.balance || 0)} <span class="star">★</span></b>
                    </div>
                  `;
                }).join("")
              : '<div class="profile-stat-row"><span>Пока никого нет в рейтинге</span></div>'
          }
        </div>
      `;
    } catch (error) {
      box.innerHTML = `<p style="color:var(--text-muted);font-size:13px;text-align:center">Рейтинг недоступен: ${escapeHTML(error.message)}</p>`;
    }
  }

  async function loadReferralLeaderboard() {
    const screen = document.getElementById("referralScreen");
    const list = document.getElementById("refTopList");
    if (!screen || !list || !base || !initData()) return;

    list.replaceChildren();
    const loading = document.createElement("li");
    loading.textContent = "Загружаем рейтинг…";
    list.appendChild(loading);

    try {
      const response = await api("/api/referral-leaderboard");
      if (!response.ok) throw new Error(await parseError(response));
      const data = await response.json();
      const items = Array.isArray(data.leaderboard) ? data.leaderboard : [];
      list.replaceChildren();

      if (!items.length) {
        const empty = document.createElement("li");
        empty.textContent = "Пока нет активированных приглашений.";
        list.appendChild(empty);
        return;
      }

      items.forEach(item => {
        const rank = Number(item.rank);
        const medal = rank === 1 ? "🥇" : rank === 2 ? "🥈" : rank === 3 ? "🥉" : String(rank) + ".";
        const name = item.first_name || (item.username ? "@" + item.username : "Участник");
        const row = document.createElement("li");
        const label = document.createElement("span");
        const score = document.createElement("span");
        label.textContent = medal + " " + name;
        score.textContent = String(Number(item.referral_count) || 0);
        score.className = "score";
        row.append(label, score);
        list.appendChild(row);
      });
    } catch (error) {
      list.replaceChildren();
      const failed = document.createElement("li");
      failed.textContent = "Не удалось загрузить рейтинг: " + String(error.message || "ошибка");
      list.appendChild(failed);
    }
  }

  function statusLabel(status) {
    const s = String(status || "").toLowerCase();
    if (s === "pending" || s === "created") return "⏳ На рассмотрении";
    if (s === "approved" || s === "completed" || s === "paid") return "✅ Выплачено";
    if (s === "rejected" || s === "canceled") return "❌ Отклонено · сумма возвращена";
    return escapeHTML(status || "—");
  }

  async function loadWithdrawals() {
    const screen = document.getElementById("withdrawScreen");
    if (!screen || !base || !initData()) return;

    fillDefaultDestination();
    const statusEl = document.getElementById("withdrawStatus");
    const historyBox = document.getElementById("withdrawHistoryList");
    const submitBtn = document.getElementById("withdrawSubmit");
    const noteEl = screen.querySelector(".withdraw-note");

    try {
      const response = await api("/api/withdrawals");
      if (!response.ok) {
        throw new Error(await parseError(response));
      }
      const data = await response.json();
      minimumWithdrawAmount = Math.max(1, Math.floor(Number(data.min_amount) || 10));
      const minAmt = minimumWithdrawAmount;

      if (noteEl) {
        noteEl.textContent = `Минимум: ${minAmt} ★. Заявка резервирует сумму и отправляется владельцу на ручную обработку.`;
      }
      const customInput = document.getElementById("withdrawCustom");
      if (customInput) {
        customInput.min = String(minAmt);
      }

      if (data.frozen) {
        if (submitBtn) submitBtn.disabled = true;
        if (statusEl) {
          statusEl.textContent = "Аккаунт заморожен: " + (data.freeze_reason || "вывод недоступен");
        }
      } else if (submitBtn) {
        submitBtn.disabled = false;
      }

      const items = Array.isArray(data.withdrawals) ? data.withdrawals : [];
      if (historyBox) {
        if (!items.length) {
          historyBox.innerHTML = '<p style="text-align:center;font-size:13px;color:var(--text-muted)">Заявок на вывод пока нет</p>';
        } else {
          historyBox.innerHTML = `
            <div class="profile-stats-list">
              ${items.map(w => `
                <div class="profile-stat-row" style="align-items:flex-start;gap:10px">
                  <span>
                    <b>#${Number(w.id)} · ${Number(w.amount)} ★</b>
                    <small style="display:block;color:var(--text-muted)">${escapeHTML(w.destination || "")}</small>
                    ${w.admin_comment ? `<small style="display:block;color:var(--text-secondary)">${escapeHTML(w.admin_comment)}</small>` : ""}
                  </span>
                  <b style="font-size:12px;white-space:nowrap">${statusLabel(w.status)}</b>
                </div>
              `).join("")}
            </div>
          `;
        }
      }
    } catch (error) {
      if (statusEl) {
        statusEl.textContent = "Не удалось загрузить историю: " + error.message;
      }
    }
  }

  function enhanceWithdrawScreen() {
    const screen = document.getElementById("withdrawScreen");
    if (!screen) return;

    const customRow = screen.querySelector(".withdraw-custom-row");
    if (customRow && !document.getElementById("withdrawDestination")) {
      const destWrap = document.createElement("div");
      destWrap.style.marginBottom = "10px";
      destWrap.innerHTML = `
        <input class="withdraw-custom-input" id="withdrawDestination" type="text"
          placeholder="Получатель (@username или ID)" style="width:100%">
      `;
      customRow.parentNode.insertBefore(destWrap, customRow);
    }

    fillDefaultDestination();

    const statusEl = document.getElementById("withdrawStatus");
    if (statusEl && !document.getElementById("withdrawHistoryList")) {
      const histBox = document.createElement("div");
      histBox.id = "withdrawHistoryList";
      histBox.style.marginTop = "14px";
      statusEl.insertAdjacentElement("afterend", histBox);
    }

    const oldSubmit = document.getElementById("withdrawSubmit");
    if (oldSubmit && !oldSubmit.dataset.morozwayBound) {
      const submitBtn = oldSubmit.cloneNode(true);
      submitBtn.dataset.morozwayBound = "1";
      oldSubmit.replaceWith(submitBtn);

      submitBtn.addEventListener("click", async () => {
        const status = document.getElementById("withdrawStatus");
        const amountInput = document.getElementById("withdrawCustom");
        const destEl = document.getElementById("withdrawDestination");
        const amount = Number(amountInput?.value || 0);
        const destination = String(destEl?.value || "").trim();

        if (!Number.isSafeInteger(amount) || amount < minimumWithdrawAmount) {
          if (status) status.textContent = "Минимальная сумма вывода: " + minimumWithdrawAmount + " ★.";
          return;
        }
        if (!destination) {
          if (status) status.textContent = "Укажи получателя (@username или Telegram ID).";
          return;
        }

        submitBtn.disabled = true;
        submitBtn.textContent = "Отправляем...";
        if (status) status.textContent = "";

        try {
          const response = await api("/api/withdrawals", {
            method: "POST",
            body: {
              amount: Math.floor(amount),
              method: "stars",
              destination
            }
          });
          if (!response.ok) {
            throw new Error(await parseError(response));
          }
          const res = await response.json();
          if (!res.ok) {
            throw new Error(res.message || res.error || "Ошибка создания заявки");
          }

          if (amountInput) amountInput.value = "";
          screen.querySelectorAll(".withdraw-amount").forEach(b => b.classList.remove("is-selected"));
          if (status) {
            status.textContent = res.admin_notified
              ? `✅ Заявка #${res.withdrawal_id} на ${res.amount} ★ создана и отправлена владельцу.`
              : `⚠️ Заявка #${res.withdrawal_id} сохранена, сумма зарезервирована, но уведомление владельцу не доставлено. Не отправляй повторную заявку: она доступна владельцу в разделе «Выводы» админ-панели.`;
          }
          await refresh();
          await loadWithdrawals();
        } catch (error) {
          if (status) status.textContent = error.message;
        } finally {
          submitBtn.disabled = false;
          submitBtn.textContent = "Вывести";
        }
      });
    }
  }

  window.MOROZWAY_REFRESH = refresh;
  window.MOROZWAY_RENDER_TASKS = renderTasks;
  window.MOROZWAY_LOAD_CASES = loadCases;
  window.MOROZWAY_LOAD_LEADERBOARD = loadLeaderboard;
  window.MOROZWAY_LOAD_WITHDRAWALS = loadWithdrawals;
  window.MOROZWAY_LOAD_REFERRAL_LEADERBOARD = loadReferralLeaderboard;

  if (typeof window.openCase === "function") {
    const original = window.openCase;
    window.openCase = function() {
      original();
      loadCases();
    };
  }

  if (typeof window.openWithdraw === "function") {
    const original = window.openWithdraw;
    window.openWithdraw = function() {
      original();
      enhanceWithdrawScreen();
      loadWithdrawals();
    };
  }

  if (typeof window.openTasks === "function") {
    const original = window.openTasks;
    window.openTasks = function() {
      original();
      renderTasks();
      refresh().then(renderTasks);
    };
  }

  if (typeof window.openTaskCategory === "function") {
    const original = window.openTaskCategory;
    window.openTaskCategory = function(category) {
      renderTasks();
      if (category === "comments") {
        original(category);
        return;
      }
      if (typeof window.MOROZWAY_RENDER_TASKS === "function") {
        window.MOROZWAY_RENDER_TASKS();
      }
      const list = document.getElementById("morozwayTaskList");
      if (list) {
        list.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    };
  }

  if (typeof window.openProfile === "function") {
    const original = window.openProfile;
    window.openProfile = function() {
      original();
      updateProfileLevelRow();
      refresh().then(() => {
        updateProfileLevelRow();
        loadLeaderboard();
      });
    };
  }

  if (typeof window.openReferrals === "function") {
    const original = window.openReferrals;
    window.openReferrals = function() {
      original();
      refresh().then(loadReferralLeaderboard);
    };
  }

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

  function ensureOnboardingGate() {
    let gate = document.getElementById("morozwayOnboardingGate");
    if (gate) return gate;
    gate = document.createElement("div");
    gate.id = "morozwayOnboardingGate";
    gate.style.cssText = [
      "position:fixed", "inset:0", "z-index:99999", "display:flex",
      "align-items:center", "justify-content:center", "padding:20px",
      "background:rgba(5,6,12,.94)", "backdrop-filter:blur(18px)",
      "-webkit-backdrop-filter:blur(18px)", "color:#fff",
      "font-family:inherit", "overflow:auto"
    ].join(";");
    const panel = document.createElement("section");
    panel.id = "morozwayOnboardingPanel";
    panel.style.cssText = [
      "width:min(100%,420px)", "padding:24px", "border-radius:24px",
      "background:rgba(255,255,255,.07)", "border:1px solid rgba(255,255,255,.13)",
      "box-shadow:0 20px 70px rgba(0,0,0,.4)", "text-align:center"
    ].join(";");
    gate.appendChild(panel);
    document.body.appendChild(gate);
    return gate;
  }

  function renderGateMessage(title, message) {
    const gate = ensureOnboardingGate();
    const panel = gate.querySelector("#morozwayOnboardingPanel");
    panel.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = title;
    heading.style.cssText = "font-size:21px;margin:0 0 12px";
    const copy = document.createElement("p");
    copy.textContent = message;
    copy.style.cssText = "font-size:14px;line-height:1.55;color:rgba(255,255,255,.72);margin:0";
    panel.append(heading, copy);
  }

  function renderSubscriptionGate(missing) {
    const gate = ensureOnboardingGate();
    const panel = gate.querySelector("#morozwayOnboardingPanel");
    panel.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = "Подпишись на обязательные каналы";
    heading.style.cssText = "font-size:20px;margin:0 0 10px";
    const copy = document.createElement("p");
    copy.textContent = "Для доступа к MOROZWAY подпишись на все каналы, затем нажми кнопку проверки.";
    copy.style.cssText = "font-size:13px;line-height:1.5;color:rgba(255,255,255,.7);margin:0 0 16px";
    panel.append(heading, copy);

    (Array.isArray(missing) ? missing : []).forEach(item => {
      const link = String(item?.invite_link || "");
      let parsed;
      try { parsed = new URL(link); } catch { return; }
      if (parsed.protocol !== "https:" || !["t.me", "telegram.me"].includes(parsed.hostname)) return;
      const anchor = document.createElement("a");
      anchor.href = parsed.href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      anchor.textContent = "📢 " + String(item?.title || "Открыть канал");
      anchor.style.cssText = [
        "display:block", "padding:13px 15px", "margin:8px 0",
        "border-radius:13px", "background:rgba(255,255,255,.1)",
        "color:#fff", "text-decoration:none", "font-size:14px"
      ].join(";");
      panel.appendChild(anchor);
    });

    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "Я подписался — проверить";
    retry.style.cssText = "width:100%;margin-top:14px;padding:14px;border:0;border-radius:13px;background:#fff;color:#111;font-weight:700;font-size:14px";
    retry.addEventListener("click", () => loadMiniAppChallenge());
    panel.appendChild(retry);
  }

  function renderCaptchaGate(challenge) {
    const gate = ensureOnboardingGate();
    const panel = gate.querySelector("#morozwayOnboardingPanel");
    panel.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = "Проверка безопасности";
    heading.style.cssText = "font-size:21px;margin:0 0 10px";
    const copy = document.createElement("p");
    copy.textContent = "Реши простой пример, чтобы активировать аккаунт.";
    copy.style.cssText = "font-size:13px;color:rgba(255,255,255,.7);margin:0 0 18px";
    const question = document.createElement("div");
    question.textContent = String(challenge?.question || "Выбери правильный ответ");
    question.style.cssText = "font-size:19px;font-weight:700;margin:0 0 18px";
    const options = document.createElement("div");
    options.style.cssText = "display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px";
    const status = document.createElement("p");
    status.style.cssText = "min-height:20px;font-size:13px;color:rgba(255,255,255,.72);margin:14px 0 0";
    (Array.isArray(challenge?.options) ? challenge.options : []).forEach(option => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = String(option);
      button.style.cssText = "padding:15px;border:1px solid rgba(255,255,255,.16);border-radius:13px;background:rgba(255,255,255,.09);color:#fff;font-size:17px;font-weight:700";
      button.addEventListener("click", async () => {
        options.querySelectorAll("button").forEach(item => item.disabled = true);
        status.textContent = "Проверяем ответ…";
        try {
          const response = await api("/api/captcha/verify", {
            method: "POST",
            body: { token: String(challenge.token || ""), answer: String(option) }
          });
          const result = await response.json().catch(() => ({}));
          if (response.status === 403 && result.error === "subscriptions_missing") {
            renderSubscriptionGate(result.missing);
            return;
          }
          if (!response.ok || !result.ok) {
            if (result.error === "wrong_answer") {
              status.textContent = "Неверно. Осталось попыток: " + Number(result.attempts_left || 0) + ".";
              options.querySelectorAll("button").forEach(item => item.disabled = false);
              return;
            }
            if (["max_attempts_exceeded", "captcha_expired", "token_already_used", "token_not_found"].includes(result.error)) {
              status.textContent = result.message || "Проверка истекла. Загружаем новую…";
              await loadMiniAppChallenge();
              return;
            }
            status.textContent = result.message || result.error || "Не удалось проверить ответ.";
            options.querySelectorAll("button").forEach(item => item.disabled = false);
            return;
          }
          gate.remove();
          await refresh();
        } catch (error) {
          status.textContent = error.message || "Не удалось проверить ответ.";
          options.querySelectorAll("button").forEach(item => item.disabled = false);
        }
      });
      options.appendChild(button);
    });
    panel.append(heading, copy, question, options, status);
  }

  async function loadMiniAppChallenge() {
    try {
      const response = await api("/api/captcha/new", { method: "POST", body: {} });
      const result = await response.json().catch(() => ({}));
      if (response.status === 403 && result.error === "subscriptions_missing") {
        renderSubscriptionGate(result.missing);
        return;
      }
      if (!response.ok) throw new Error(result.message || result.error || await parseError(response));
      if (result.already_activated) {
        const gate = document.getElementById("morozwayOnboardingGate");
        if (gate) gate.remove();
        await refresh();
        return;
      }
      if (!result.challenge) throw new Error("Сервер не выдал CAPTCHA.");
      renderCaptchaGate(result.challenge);
    } catch (error) {
      renderGateMessage("Не удалось открыть MOROZWAY", error.message || "Проверь соединение и попробуй ещё раз.");
      const panel = document.getElementById("morozwayOnboardingPanel");
      const retry = document.createElement("button");
      retry.type = "button";
      retry.textContent = "Повторить";
      retry.style.cssText = "width:100%;margin-top:16px;padding:13px;border:0;border-radius:12px;background:#fff;color:#111;font-weight:700";
      retry.addEventListener("click", () => loadMiniAppChallenge());
      panel.appendChild(retry);
    }
  }

  function startMiniAppGate() {
    if (!base || !initData()) return;
    loadMiniAppChallenge();
  }

  startMiniAppGate();
})();
