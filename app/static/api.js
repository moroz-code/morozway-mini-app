(() => {
  const base = String(window.MOROZWAY_API_URL || "").replace(/\/+$/, "");
  let lastData = null;
  let selectedTaskId = null;
  let selectedTask = null;
  let casesCache = [];
  let selectedCaseId = null;
  let isSpinning = false;

  function initData() {
    return window.Telegram?.WebApp?.initData || "";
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

  function applyData(data) {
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
      avatarEl.textContent = label ? label[0].toUpperCase() : "?";
    }

    syncBalance(data.stats?.balance ?? 0);

    const friendsCount = Number(data.stats?.referral_count || 0);
    const homeFriends = document.getElementById("homeFriends");
    const profileFriends = document.getElementById("profileFriends");
    const referralCount = document.getElementById("referralCount");
    const referralEarned = document.getElementById("referralEarned");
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

  /* ========== TASKS ========== */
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

  function renderTasks() {
    const container = ensureTaskContainer();
    if (!container) return;

    const tasks = lastData?.tasks || [];
    container.innerHTML = `
      <h3 style="margin:12px 0">📋 Доступные задания</h3>
      ${
        tasks.length
          ? tasks.map(task => `
            <div class="card" style="padding:16px;margin:10px 0">
              <h3>${escapeHTML(task.title)}</h3>
              <p>Награда: <b>+${Number(task.reward)} ⭐</b></p>
              <p>Скриншотов: ${Number(task.required_screenshots)}</p>
              <button class="case-spin" data-task-id="${Number(task.id)}">
                Открыть задание
              </button>
            </div>
          `).join("")
          : `<p>Пока нет активных заданий. Загляни позже.</p>`
      }
    `;

    container.querySelectorAll("[data-task-id]").forEach(button => {
      button.addEventListener("click", () => {
        const id = Number(button.dataset.taskId);
        const task = tasks.find(item => Number(item.id) === id);
        if (!task) return;
        selectTask(task);
      });
    });
  }

  function selectTask(task) {
    selectedTaskId = Number(task.id);
    selectedTask = task;

    window.commentTaskConfig = {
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

  /* ========== CASES (/api/cases & /api/cases/open) ========== */
  function rewardEmoji(reward) {
    const title = String(reward?.title || "").toLowerCase();
    const amount = Number(reward?.amount ?? reward?.reward_amount ?? 0);
    if (title.includes("мишк")) return "🧸";
    if (title.includes("букет")) return "💐";
    if (title.includes("торт")) return "🎂";
    if (title.includes("кольц")) return "💍";
    if (title.includes("ракет")) return "🚀";
    if (title.includes("пуст") || title.includes("ничего")) return "⚪";
    if (title.includes("звезд") || title.includes("star") || reward?.reward_type === "stars" || reward?.type === "stars") {
      return amount > 0 ? "⭐" : "⚪";
    }
    return amount > 0 ? "🎁" : "⚪";
  }

  function buildRouletteStrip(rewards) {
    const pool = Array.isArray(rewards) && rewards.length
      ? rewards
      : [{ title: "Пусто", reward_type: "empty", reward_amount: 0 }];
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
    const balanceEl = document.getElementById("caseBalance");

    let selector = document.getElementById("caseSelector");
    if (casesCache.length > 1) {
      if (!selector) {
        selector = document.createElement("div");
        selector.id = "caseSelector";
        selector.style.cssText = "display:flex;gap:8px;overflow-x:auto;margin-bottom:12px;padding-bottom:2px";
        if (balanceEl) screen.insertBefore(selector, balanceEl);
      }
      selector.innerHTML = casesCache.map(c => {
        const isCurrent = Number(c.id) === Number(activeCase?.id);
        return `
          <button type="button" data-case-select="${Number(c.id)}"
            style="flex-shrink:0;padding:8px 14px;border-radius:12px;border:1px solid ${isCurrent ? "var(--accent)" : "var(--line)"};background:${isCurrent ? "rgba(var(--accent-rgb),0.18)" : "var(--glass-elevated)"};color:#fff;font-size:13px;font-weight:600;cursor:pointer">
            ${escapeHTML(c.title)} · ${Number(c.price)} ★
          </button>
        `;
      }).join("");
      selector.querySelectorAll("[data-case-select]").forEach(btn => {
        btn.addEventListener("click", () => {
          if (isSpinning) return;
          selectedCaseId = Number(btn.dataset.caseSelect);
          const resultNotice = document.getElementById("caseResult");
          if (resultNotice) resultNotice.textContent = "";
          renderCaseView();
        });
      });
    } else if (selector) {
      selector.remove();
    }

    if (!activeCase) {
      if (costEl) costEl.textContent = "Активных кейсов пока нет";
      if (spinBtn) spinBtn.disabled = true;
      return;
    }

    selectedCaseId = Number(activeCase.id);
    if (costEl) {
      costEl.textContent = `${Number(activeCase.price)} ★ · ${activeCase.title}`;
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
    if (!base || !initData()) return;
    const screen = document.getElementById("caseScreen");
    const costEl = screen?.querySelector(".case-cost");
    if (costEl && !casesCache.length) {
      costEl.textContent = "Загружаем кейсы...";
    }
    try {
      const response = await api("/api/cases");
      if (!response.ok) {
        throw new Error(await parseError(response));
      }
      const data = await response.json();
      casesCache = Array.isArray(data.cases) ? data.cases : [];
      if (!selectedCaseId && casesCache.length) {
        selectedCaseId = Number(casesCache[0].id);
      }
      renderCaseView();
    } catch (error) {
      const resultNotice = document.getElementById("caseResult");
      if (resultNotice) {
        resultNotice.textContent = "Не удалось загрузить кейсы: " + error.message;
      }
    }
  }

  window.spinCase = async function() {
    if (isSpinning) return;
    const resultNotice = document.getElementById("caseResult");
    const spinBtn = document.getElementById("spinButton");
    const track = document.getElementById("caseTrack");

    if (!casesCache.length) {
      await loadCases();
    }
    const activeCase = getActiveCase();
    if (!activeCase) {
      if (resultNotice) resultNotice.textContent = "Кейс недоступен.";
      return;
    }

    isSpinning = true;
    if (spinBtn) {
      spinBtn.disabled = true;
      spinBtn.textContent = "Открываем...";
    }
    if (resultNotice) resultNotice.textContent = "";

    try {
      const response = await api("/api/cases/open", {
        method: "POST",
        body: { case_id: Number(activeCase.id) }
      });
      if (!response.ok) {
        throw new Error(await parseError(response));
      }
      const res = await response.json();
      if (!res.ok) {
        throw new Error(res.message || res.error || "Не удалось открыть кейс");
      }

      const winIndex = 24;
      const strip = buildRouletteStrip(activeCase.rewards);
      strip[winIndex] = res.reward;

      if (track) {
        track.style.transition = "none";
        track.style.transform = "translateX(0px)";
        renderRouletteItems(track, strip);
        void track.offsetWidth;
        const offset = winIndex * 84 + 37;
        track.style.transition = "transform 3.6s cubic-bezier(0.12, 0.85, 0.22, 1)";
        track.style.transform = `translateX(-${offset}px)`;
      }

      await new Promise(resolve => setTimeout(resolve, 3650));

      if (track) {
        const winEl = track.querySelector(`[data-slot="${winIndex}"]`);
        if (winEl) winEl.classList.add("is-winner");
      }

      if (res.balance !== undefined) {
        syncBalance(res.balance);
      }
      if (res.level && lastData) {
        lastData.level = res.level;
        updateProfileLevelRow();
      }

      const rewardTitle = String(res.reward?.title || "Приз");
      const rewardAmt = Number(res.reward?.amount || 0);
      const rewardType = String(res.reward?.type || "");

      if (resultNotice) {
        if (rewardType === "stars" && rewardAmt > 0) {
          resultNotice.textContent = `🎉 Выпало: ${rewardTitle} (+${rewardAmt} ⭐)`;
        } else if (rewardAmt === 0) {
          resultNotice.textContent = `⚪ Выпало: ${rewardTitle}`;
        } else {
          resultNotice.textContent = `🎁 Выпало: ${rewardTitle}`;
        }
      }

      if (typeof caseHistory !== "undefined" && Array.isArray(caseHistory)) {
        const nowStr = new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
        caseHistory.unshift({ prize: rewardTitle, date: nowStr });
        if (caseHistory.length > 30) caseHistory.length = 30;
        if (typeof renderCaseHistory === "function") renderCaseHistory();
        if (typeof saveGameData === "function") saveGameData();
      }
    } catch (error) {
      if (resultNotice) {
        resultNotice.textContent = error.message;
      }
    } finally {
      isSpinning = false;
      if (spinBtn) {
        spinBtn.disabled = false;
        spinBtn.textContent = "Крутить";
      }
    }
  };

  /* ========== LEADERBOARD (/api/leaderboard) ========== */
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

  /* ========== WITHDRAWALS (/api/withdrawals) ========== */
  function statusLabel(status) {
    const s = String(status || "").toLowerCase();
    if (s === "pending") return "⏳ На проверке";
    if (s === "approved" || s === "completed" || s === "paid") return "✅ Выплачено";
    if (s === "rejected" || s === "canceled") return "❌ Отклонено";
    return escapeHTML(status || "—");
  }

  async function loadWithdrawals() {
    const screen = document.getElementById("withdrawScreen");
    if (!screen || !base || !initData()) return;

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
      const minAmt = Number(data.min_amount || 10);

      if (noteEl) {
        noteEl.textContent = `Минимум: ${minAmt} ★. Если на боте хватает звёзд — подарок уходит сразу.`;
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

    const destInput = document.getElementById("withdrawDestination");
    if (destInput && !destInput.value && lastData?.user?.username) {
      destInput.value = "@" + lastData.user.username;
    }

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

        if (!Number.isFinite(amount) || amount < 1) {
          if (status) status.textContent = "Укажи сумму вывода.";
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

          const currentBal = typeof balance !== "undefined" ? Number(balance) : Number(lastData?.stats?.balance || 0);
          syncBalance(Math.max(0, currentBal - Number(res.amount || amount)));

          if (amountInput) amountInput.value = "";
          screen.querySelectorAll(".withdraw-amount").forEach(b => b.classList.remove("is-selected"));
          if (status) {
            status.textContent = `✅ Заявка #${res.withdrawal_id} на ${res.amount} ★ создана!`;
          }
          await loadWithdrawals();
        } catch (error) {
          if (status) status.textContent = error.message;
        } finally {
          submitBtn.disabled = false;
          submitBtn.textContent = "Вывести";
        }
      });
    }

    const oldHist = document.getElementById("withdrawHistoryBtn");
    if (oldHist && !oldHist.dataset.morozwayBound) {
      const histBtn = oldHist.cloneNode(true);
      histBtn.dataset.morozwayBound = "1";
      oldHist.replaceWith(histBtn);

      histBtn.addEventListener("click", () => {
        const status = document.getElementById("withdrawStatus");
        if (status) status.textContent = "Обновляем историю...";
        loadWithdrawals().then(() => {
          if (status && status.textContent === "Обновляем историю...") {
            status.textContent = "";
          }
        });
      });
    }
  }

  /* ========== SCREEN HOOKS ========== */
  window.MOROZWAY_REFRESH = refresh;
  window.MOROZWAY_RENDER_TASKS = renderTasks;
  window.MOROZWAY_LOAD_CASES = loadCases;
  window.MOROZWAY_LOAD_LEADERBOARD = loadLeaderboard;
  window.MOROZWAY_LOAD_WITHDRAWALS = loadWithdrawals;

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
      refresh().then(renderTasks);
    };
  }

  if (typeof window.openTaskCategory === "function") {
    window.openTaskCategory = function(category) {
      if (category === "comments") {
        const screen = document.getElementById("tasksScreen");
        if (screen) screen.style.display = "block";
        refresh().then(renderTasks);
        return;
      }
      alert("Этот раздел добавим следующим этапом.");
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
      refresh();
    };
  }

  if (typeof window.openCommentTasks === "function") {
    const original = window.openCommentTasks;
    window.openCommentTasks = function() {
      original();

      const button = document.getElementById("submitCommentTask");
      const input = document.getElementById("commentScreenshots");
      const notice = document.getElementById("commentSubmitNotice");
      if (!button || !input || !notice) return;

      const config = window.commentTaskConfig || {};
      const required = Number(config.requiredScreenshots || 1);

      const reward = document.getElementById("commentReward");
      const description = document.getElementById("commentDescription");
      const comment = document.getElementById("commentText");
      const counter = document.getElementById("screenshotCounter");

      if (reward) reward.textContent = "+" + Number(config.reward || 0) + " ⭐";
      if (description) description.textContent = config.description || "";
      if (comment) comment.textContent = config.commentText || "";
      if (counter) counter.textContent = "Выбрано: 0 из " + required;

      input.value = "";
      document.getElementById("commentPreview").innerHTML = "";
      button.disabled = true;
      notice.textContent = "";

      input.onchange = () => {
        const files = Array.from(input.files || []);
        const currentRequired = Number(
          window.commentTaskConfig?.requiredScreenshots || 1
        );
        const preview = document.getElementById("commentPreview");
        preview.innerHTML = "";

        files.slice(0, currentRequired).forEach(file => {
          if (!file.type.startsWith("image/")) return;
          const img = document.createElement("img");
          img.src = URL.createObjectURL(file);
          img.style.width = "100%";
          img.style.borderRadius = "10px";
          preview.appendChild(img);
        });

        counter.textContent =
          `Выбрано: ${files.length} из ${currentRequired}`;

        button.disabled =
          files.length !== currentRequired ||
          files.some(file => !file.type.startsWith("image/"));
      };

      const copyButton = document.getElementById("copyCommentButton");
      if (copyButton) {
        copyButton.onclick = async () => {
          try {
            await navigator.clipboard.writeText(
              window.commentTaskConfig?.commentText || ""
            );
            notice.textContent = "Текст скопирован!";
          } catch {
            notice.textContent = "Не удалось скопировать текст.";
          }
        };
      }

      button.onclick = async () => {
        const files = Array.from(input.files || []);
        const currentTaskId = selectedTaskId;
        const currentRequired = Number(
          window.commentTaskConfig?.requiredScreenshots || 1
        );

        if (!currentTaskId) {
          notice.textContent = "Сначала выбери задание из списка.";
          return;
        }
        if (files.length !== currentRequired) {
          notice.textContent =
            `Нужно выбрать ${currentRequired} скриншотов.`;
          return;
        }

        button.disabled = true;
        button.textContent = "Отправляем...";

        try {
          const form = new FormData();
          form.append("task_id", String(currentTaskId));
          files.forEach(file => {
            form.append("screenshots", file, file.name);
          });

          const response = await api("/api/submit", {
            method: "POST",
            body: form
          });

          if (!response.ok) {
            throw new Error(await parseError(response));
          }

          const result = await response.json();
          notice.textContent =
            "✅ Заявка #" + result.submission_id +
            " отправлена администратору на проверку.";

          input.value = "";
          document.getElementById("commentPreview").innerHTML = "";
          counter.textContent = "Заявка отправлена";
        } catch (error) {
          notice.textContent = "Не удалось отправить: " + error.message;
        } finally {
          button.disabled = false;
          button.textContent = "Отправить на проверку";
        }
      };
    };
  }

  refresh();
})();
