let balance = 0;
let caseHistory = [];

function showSection(section) {
  if (section === "Задания") {
    openTasks();
    return;
  }
  if (section === "Рефералы") {
    openReferrals();
    return;
  }
  if (section === "Профиль") {
    openProfile();
    return;
  }
  if (section === "Кейс") {
    openCase();
    return;
  }
  if (section === "Вывод") {
    openWithdraw();
    return;
  }
  const notice = document.getElementById("notice");
  if (notice) notice.textContent = "Раздел «" + section + "» скоро появится";
}

/* ========== WITHDRAW ========== */
function openWithdraw() {
  let screen = document.getElementById("withdrawScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "withdrawScreen";
    screen.className = "case-screen";
    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeWithdraw()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Вывод</h2>
        <div class="screen-balance-pill"><span id="withdrawTopBalance">0</span> ★</div>
      </div>

      <div class="withdraw-balance-block">
        <div class="withdraw-balance-label">НА БАЛАНСЕ</div>
        <div class="withdraw-balance-value" id="withdrawBalance">0 <span class="star">★</span></div>
      </div>

      <div class="withdraw-grid" id="withdrawGrid">
        <button type="button" class="withdraw-amount" data-amount="30">30 ★</button>
        <button type="button" class="withdraw-amount" data-amount="50">50 ★</button>
        <button type="button" class="withdraw-amount" data-amount="100">100 ★</button>
        <button type="button" class="withdraw-amount" data-amount="200">200 ★</button>
        <button type="button" class="withdraw-amount" data-amount="300">300 ★</button>
        <button type="button" class="withdraw-amount" data-amount="400">400 ★</button>
        <button type="button" class="withdraw-amount" data-amount="500">500 ★</button>
        <button type="button" class="withdraw-amount" data-amount="1000">1000 ★</button>
      </div>

      <div class="withdraw-custom-row">
        <input class="withdraw-custom-input" id="withdrawCustom" type="number" inputmode="numeric" placeholder="Своя сумма" min="1">
        <button type="button" class="btn-primary" style="width:auto;min-width:110px;padding:0 18px" id="withdrawSubmit">Вывести</button>
      </div>

      <p class="withdraw-note">Заявка резервирует сумму и отправляется владельцу на ручную обработку. Автоматических выплат нет.</p>
      <button type="button" class="withdraw-history-link" id="withdrawHistoryBtn">История выводов</button>
      <p id="withdrawStatus" style="text-align:center;font-size:13px;color:var(--text-muted);margin-top:10px"></p>
    `;
    document.querySelector(".app").appendChild(screen);

    // Amount selection
    screen.querySelectorAll(".withdraw-amount").forEach(btn => {
      btn.addEventListener("click", () => {
        screen.querySelectorAll(".withdraw-amount").forEach(b => b.classList.remove("is-selected"));
        btn.classList.add("is-selected");
        const input = document.getElementById("withdrawCustom");
        if (input) input.value = btn.dataset.amount;
      });
    });

    const submit = document.getElementById("withdrawSubmit");
    if (submit) {
      submit.addEventListener("click", () => {
        const status = document.getElementById("withdrawStatus");
        if (status) {
          status.textContent = "Заявки на вывод обрабатываются владельцем вручную.";
        }
      });
    }

    const hist = document.getElementById("withdrawHistoryBtn");
    if (hist) {
      hist.addEventListener("click", () => {
        const status = document.getElementById("withdrawStatus");
        if (typeof window.MOROZWAY_LOAD_WITHDRAWALS === "function") {
          if (status) status.textContent = "Обновляем историю заявок…";
          window.MOROZWAY_LOAD_WITHDRAWALS();
        } else if (status) {
          status.textContent = "История временно недоступна.";
        }
      });
    }
  }

  const amountText = balance + " ★";
  const display = document.getElementById("withdrawBalance");
  const topBal = document.getElementById("withdrawTopBalance");
  if (display) display.innerHTML = balance + ' <span class="star">★</span>';
  if (topBal) topBal.textContent = balance;
  screen.style.display = "block";
}

function closeWithdraw() {
  const screen = document.getElementById("withdrawScreen");
  if (screen) screen.style.display = "none";
}

/* ========== CASE ========== */
function openCase() {
  let screen = document.getElementById("caseScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "caseScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeCase()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Кейсы</h2>
        <div class="screen-balance-pill"><span id="caseBalancePill">0</span> ★</div>
      </div>
      <div class="screen-card" style="padding:20px;text-align:center;margin-top:18px">
        <div style="font-size:30px;margin-bottom:10px">🎁</div>
        <h3 style="margin:0 0 8px">Раздел не запущен</h3>
        <p style="color:var(--text-muted);font-size:13px;margin:0">Здесь пока нет доступных функций. Баланс и Stars не затрагиваются.</p>
      </div>
    `
    document.querySelector(".app").appendChild(screen);
  }

  updateBalance();
  screen.style.display = "block";
}

function closeCase() {
  const s = document.getElementById("caseScreen");
  if (s) s.style.display = "none";
}

function spinCase() {
  const resultNotice = document.getElementById("caseResult");
  if (resultNotice) {
    resultNotice.textContent = "Раздел временно отключён.";
  }
  return;
}

/* ========== BALANCE HELPERS ========== */
function updateBalance() {
  document.querySelectorAll(".amount").forEach(el => {
    el.innerHTML = balance + ' <span>★</span>';
  });
  const topBalance = document.querySelector(".topbar-amount");
  if (topBalance) topBalance.textContent = balance;
  const caseBalance = document.getElementById("caseBalance");
  if (caseBalance) caseBalance.textContent = balance + " ★";
  const casePill = document.getElementById("caseBalancePill");
  if (casePill) casePill.textContent = balance;
  const wTop = document.getElementById("withdrawTopBalance");
  if (wTop) wTop.textContent = balance;
  const wBal = document.getElementById("withdrawBalance");
  if (wBal) wBal.innerHTML = balance + ' <span class="star">★</span>';
}

function renderCaseHistory() {
  const history = document.getElementById("caseHistory");
  if (!history) return;
  history.replaceChildren();
  if (!Array.isArray(caseHistory) || caseHistory.length === 0) {
    const empty = document.createElement("p");
    empty.style.cssText = "color:var(--text-muted);font-size:13px";
    empty.textContent = "Пока пусто";
    history.appendChild(empty);
    return;
  }
  caseHistory.forEach(item => {
    const entry = document.createElement("div");
    entry.className = "history-item";
    const prize = document.createElement("b");
    prize.textContent = String(item?.prize ?? "");
    const date = document.createElement("small");
    date.textContent = String(item?.date ?? "");
    entry.append(prize, date);
    history.appendChild(entry);
  });
}

function saveGameData() {
  // Персональные баланс и история берутся только с сервера после Telegram-авторизации.
}

function loadGameData() {
  balance = 0;
  caseHistory = [];
  updateBalance();
  renderCaseHistory();
}

function resetAccountState() {
  balance = 0;
  caseHistory = [];
  updateBalance();
  renderCaseHistory();
}

window.MOROZWAY_RESET_ACCOUNT_STATE = resetAccountState;
loadGameData();

/* ========== PROFILE ========== */
function openProfile() {
  const app = document.querySelector(".app");
  let profile = document.getElementById("profileScreen");

  if (!profile) {
    profile = document.createElement("section");
    profile.id = "profileScreen";
    profile.className = "case-screen";

    profile.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeProfile()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Профиль</h2>
        <div style="width:42px"></div>
      </div>

      <div class="profile-avatar-wrap screen-card" style="padding:28px 16px 22px">
        <div class="profile-avatar">?</div>
        <div class="profile-name" id="profileName">Пользователь</div>
        <div class="profile-id" id="profileId">Telegram ID: —</div>
        <div class="profile-id" id="profileUsername">Username не указан</div>
      </div>

      <div class="profile-stats-list">
        <div class="profile-stat-row">
          <span>Реферальная ссылка</span>
          <b id="profileReferralLink" style="max-width:62%;overflow-wrap:anywhere;text-align:right;font-size:11px">Загрузка...</b>
        </div>
        <div class="profile-stat-row">
          <span>Баланс</span>
          <b id="profileBalance">0 <span class="star">★</span></b>
        </div>
        <div class="profile-stat-row">
          <span>Друзей</span>
          <b id="profileFriends">0</b>
        </div>
        <div class="profile-stat-row">
          <span>Заработано за приглашения</span>
          <b id="profileReferralEarned">0 ★</b>
        </div>
        <div class="profile-stat-row">
          <span>Дней в боте</span>
          <b id="profileDays">1</b>
        </div>
      </div>
    `;
    app.appendChild(profile);
  }

  // Sync visible values
  const pb = document.getElementById("profileBalance");
  if (pb) pb.innerHTML = balance + ' <span class="star">★</span>';
  const friendsEl = document.getElementById("homeFriends");
  const pf = document.getElementById("profileFriends");
  if (pf && friendsEl) pf.textContent = friendsEl.textContent;
  const daysEl = document.getElementById("homeDays");
  const pd = document.getElementById("profileDays");
  if (pd && daysEl) pd.textContent = daysEl.textContent;

  const profileLink = document.getElementById("profileReferralLink");
  if (profileLink && !profileLink.dataset.copyBound) {
    profileLink.dataset.copyBound = "1";
    profileLink.style.cursor = "pointer";
    profileLink.title = "Нажми, чтобы скопировать";
    profileLink.addEventListener("click", async () => {
      const value = profileLink.textContent.trim();
      if (!value.startsWith("https://")) return;
      try {
        await navigator.clipboard.writeText(value);
        profileLink.textContent = "Скопировано!";
        setTimeout(() => { profileLink.textContent = value; }, 1400);
      } catch {
        profileLink.textContent = "Не удалось скопировать";
        setTimeout(() => { profileLink.textContent = value; }, 1400);
      }
    });
  }
  if (typeof window.MOROZWAY_REFRESH === "function") window.MOROZWAY_REFRESH();
  profile.style.display = "block";
}

function closeProfile() {
  const s = document.getElementById("profileScreen");
  if (s) s.style.display = "none";
}

/* ========== REFERRALS ========== */
function openReferrals() {
  let screen = document.getElementById("referralScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "referralScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeReferrals()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Рефка</h2>
        <div class="screen-balance-pill"><span id="refTopBalance">0</span> ★</div>
      </div>

      <div class="ref-reward-hero">
        <div class="ref-reward-label">за друга после активации аккаунта</div>
        <div class="ref-reward-value">+<span id="refRewardNum">2</span> <span class="star">★</span></div>
        <div class="ref-link-box" id="referralLink">Ссылка загрузится после авторизации</div>
      </div>

      <div class="ref-mini-stats">
        <div class="ref-mini-stat">
          <b id="referralCount">0</b>
          <small>друзей</small>
        </div>
        <div class="ref-mini-stat">
          <b id="referralEarned">0</b>
          <small>награда</small>
        </div>
        <div class="ref-mini-stat">
          <b id="refDays">1</b>
          <small>дней</small>
        </div>
      </div>

      <div class="ref-top">
        <div class="ref-top-title">🦋 топ по приглашениям 🦋</div>
        <ul class="ref-top-list" id="refTopList">
          <li class="ref-top-empty">Рейтинг появится после накопления реальной статистики.</li>
        </ul>
      </div>

      <div class="ref-actions">
        <button type="button" class="btn-primary" id="copyRefLink" disabled>Скопировать</button>
        <button type="button" class="btn-ghost" id="shareRefLink" disabled>Поделиться</button>
      </div>
    `;
    document.querySelector(".app").appendChild(screen);

    const copyBtn = document.getElementById("copyRefLink");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        const linkEl = document.getElementById("referralLink");
        const text = linkEl ? linkEl.textContent.trim() : "";
        try {
          await navigator.clipboard.writeText(text);
          copyBtn.textContent = "Скопировано!";
          setTimeout(() => { copyBtn.textContent = "Скопировать"; }, 1600);
        } catch {
          copyBtn.textContent = "Не удалось";
          setTimeout(() => { copyBtn.textContent = "Скопировать"; }, 1600);
        }
      });
    }

    const shareBtn = document.getElementById("shareRefLink");
    if (shareBtn) {
      shareBtn.addEventListener("click", () => {
        const linkEl = document.getElementById("referralLink");
        const text = linkEl ? linkEl.textContent.trim() : "";
        if (navigator.share) {
          navigator.share({ title: "MOROZWAY", text: "Присоединяйся!", url: text }).catch(() => {});
        } else if (window.Telegram?.WebApp?.openTelegramLink) {
          window.Telegram.WebApp.openTelegramLink("https://t.me/share/url?url=" + encodeURIComponent(text));
        }
      });
    }
  }

  const topBal = document.getElementById("refTopBalance");
  if (topBal) topBal.textContent = balance;
  const rewardHome = document.getElementById("homeReferralReward");
  const rewardNum = document.getElementById("refRewardNum");
  if (rewardNum && rewardHome) {
    rewardNum.textContent = String(rewardHome.textContent || "+3").replace("+", "");
  }
  const daysEl = document.getElementById("homeDays");
  const refDays = document.getElementById("refDays");
  if (refDays && daysEl) refDays.textContent = daysEl.textContent;

  screen.style.display = "block";
}

function closeReferrals() {
  const s = document.getElementById("referralScreen");
  if (s) s.style.display = "none";
}

/* ========== TASKS ========== */
function openTasks() {
  let screen = document.getElementById("tasksScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "tasksScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeTasks()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Задания</h2>
        <div class="screen-balance-pill"><span id="tasksTopBalance">0</span> ★</div>
      </div>

      <p class="task-empty" style="padding:10px 4px;color:var(--text-muted);font-size:13px">Задания загружаются с сервера. Награда начисляется после проверки.</p>

      <div id="morozwayTaskList"></div>
    `;
    document.querySelector(".app").appendChild(screen);
  }

  const topBal = document.getElementById("tasksTopBalance");
  if (topBal) topBal.textContent = balance;
  screen.style.display = "block";
}

function closeTasks() {
  const s = document.getElementById("tasksScreen");
  if (s) s.style.display = "none";
}

function openTaskCategory(category) {
  if (category === "comments") {
    openCommentTasks();
    return;
  }
  // For other categories we still allow API-driven list if present
  const list = document.getElementById("morozwayTaskList");
  if (list) {
    list.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  if (typeof window.MOROZWAY_RENDER_TASKS === "function") {
    window.MOROZWAY_RENDER_TASKS();
  }
}

window.commentTaskConfig = null;

function openCommentTasks() {
  const config = window.commentTaskConfig;
  if (!config || !Number.isSafeInteger(Number(config.taskId)) || Number(config.taskId) <= 0) {
    const notice = document.getElementById("notice");
    if (notice) notice.textContent = "Сначала выбери активное задание из списка.";
    return;
  }
  let screen = document.getElementById("commentTaskScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "commentTaskScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeCommentTasks()" aria-label="Назад">‹</button>
        <h2 class="screen-title">Задание</h2>
        <div style="width:42px"></div>
      </div>

      <div class="screen-card" style="padding:18px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
          <h2 style="font-size:18px;font-weight:800;color:#fff">Как выполнить</h2>
          <b id="commentReward" style="color:var(--accent);font-size:16px">+2 ★</b>
        </div>

        <div id="commentExampleImage" style="display:none;margin:12px 0">
          <img id="commentImage" alt="Материал задания" style="width:100%;border-radius:14px">
        </div>

        <h3 style="font-size:14px;margin:12px 0 6px;color:#fff">ℹ️ Инфо</h3>
        <p id="commentDescription" style="font-size:13px;color:var(--text-secondary);line-height:1.45"></p>

        <h3 style="font-size:14px;margin:16px 0 8px;color:#fff">Текст комментария</h3>
        <div class="screen-card" style="padding:14px;margin-bottom:12px">
          <p id="commentText" style="font-size:13px;color:var(--text-secondary);margin-bottom:12px"></p>
          <button class="btn-primary" id="copyCommentButton" style="min-height:44px;font-size:14px">Скопировать текст</button>
        </div>

        <h3 style="font-size:14px;margin:16px 0 8px;color:#fff">📸 Доказательства</h3>
        <p id="screenshotCounter" style="font-size:13px;color:var(--text-muted);margin-bottom:8px">Выбрано: 0 из 10</p>

        <input id="commentScreenshots" type="file" accept="image/*" multiple style="display:none">

        <div id="commentPreview" style="display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:10px 0"></div>

        <button class="btn-primary" id="submitCommentTask" disabled style="margin-top:8px">Отправить на проверку</button>
        <p id="commentSubmitNotice" style="text-align:center;font-size:13px;color:var(--text-muted);margin-top:10px;min-height:18px"></p>
      </div>
    `;
    document.querySelector(".app").appendChild(screen);

    document.getElementById("copyCommentButton").onclick = async () => {
      try {
        await navigator.clipboard.writeText(window.commentTaskConfig.commentText);
        document.getElementById("commentSubmitNotice").textContent = "Текст скопирован!";
      } catch {
        document.getElementById("commentSubmitNotice").textContent = "Не удалось скопировать текст.";
      }
    };

    document.getElementById("submitCommentTask").onclick = () => {
      document.getElementById("commentSubmitNotice").textContent =
        "Интерфейс готов. Отправка администратору будет подключена через сервер.";
    };
  }

  document.getElementById("commentReward").textContent =
    "+" + window.commentTaskConfig.reward + " ★";
  document.getElementById("commentDescription").textContent =
    window.commentTaskConfig.description;
  document.getElementById("commentText").textContent =
    window.commentTaskConfig.commentText;
  document.getElementById("screenshotCounter").textContent =
    "Выбрано: 0 из " + window.commentTaskConfig.requiredScreenshots;

  screen.style.display = "block";
}

function openDirectTask(task) {
  const app = document.querySelector(".app");
  if (!app || !task || !Number.isSafeInteger(Number(task.id))) return;
  let screen = document.getElementById("directTaskScreen");
  if (!screen) {
    screen = document.createElement("section");
    screen.id = "directTaskScreen";
    screen.className = "case-screen";
    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeDirectTask()" aria-label="Назад">‹</button>
        <h2 class="screen-title" id="directTaskTitle">Задание</h2>
        <div style="width:42px"></div>
      </div>
      <div class="screen-card" style="padding:18px;margin-top:12px">
        <p id="directTaskDescription" style="font-size:14px;line-height:1.5;color:var(--text-secondary)"></p>
        <p id="directTaskReward" style="font-weight:800;color:var(--accent);margin:12px 0"></p>
        <button type="button" class="btn-primary" id="directTaskOpen">Открыть</button>
        <button type="button" class="btn-ghost" id="directTaskVerify" style="margin-top:8px">Проверить подписку</button>
        <p id="directTaskNotice" style="font-size:13px;color:var(--text-muted);text-align:center;margin-top:12px;min-height:20px"></p>
      </div>
    `;
    app.appendChild(screen);
  }
  const taskId = Number(task.id);
  const type = String(task.task_type || "proof");
  const url = String(task.target_url || "").trim();
  const title = document.getElementById("directTaskTitle");
  const description = document.getElementById("directTaskDescription");
  const reward = document.getElementById("directTaskReward");
  const openButton = document.getElementById("directTaskOpen");
  const verifyButton = document.getElementById("directTaskVerify");
  const notice = document.getElementById("directTaskNotice");
  if (title) title.textContent = String(task.title || "Задание");
  if (description) description.textContent = String(task.description || "Выполни условие задания.");
  if (reward) reward.textContent = "+" + Math.max(0, Number(task.reward) || 0) + " ★";
  let validUrl = false;
  try {
    const parsed = new URL(url);
    validUrl = parsed.protocol === "https:" &&
      ["t.me", "telegram.me"].includes(parsed.hostname) &&
      parsed.pathname !== "/";
  } catch {}
  if (openButton) {
    openButton.disabled = !validUrl;
    openButton.textContent = type === "open_bot" ? "Открыть бота" : "Открыть канал";
    openButton.onclick = () => {
      if (!validUrl) return;
      if (window.Telegram?.WebApp?.openTelegramLink) window.Telegram.WebApp.openTelegramLink(url);
      else window.location.href = url;
      if (notice) notice.textContent = type === "open_bot"
        ? "Нажми Start в боте, затем вернись и проверь выполнение."
        : "Подпишись на канал, затем вернись сюда и нажми проверку.";
    };
  }
  if (verifyButton) {
    verifyButton.hidden = !["subscribe", "open_bot"].includes(type);
    verifyButton.disabled = !["subscribe", "open_bot"].includes(type);
    verifyButton.textContent = type === "open_bot" ? "Проверить выполнение" : "Проверить подписку";
    verifyButton.onclick = async () => {
      verifyButton.disabled = true;
      if (notice) notice.textContent = type === "open_bot" ? "Обновляем статус…" : "Проверяем подписку…";
      try {
        if (type === "subscribe") {
          const result = await window.MOROZWAY_COMPLETE_SUBSCRIBE_TASK(taskId);
          if (notice) notice.textContent = result.duplicate
            ? "Это задание уже было засчитано."
            : "Готово! Начислено +" + result.reward + " ★";
        } else {
          const data = await window.MOROZWAY_REFRESH?.();
          const current = Array.isArray(data?.tasks)
            ? data.tasks.find(item => Number(item.id) === taskId)
            : null;
          if (notice) notice.textContent = current?.user_status === "completed"
            ? "Готово! Задание засчитано, награда начислена."
            : "Пока не засчитано. Открой бота по кнопке выше и нажми Start.";
        }
      } catch (error) {
        if (notice) notice.textContent = String(error.message || "Не удалось проверить выполнение.");
      } finally {
        verifyButton.disabled = false;
      }
    };
  }
  if (notice) notice.textContent = type === "open_bot"
    ? "Открой бота и нажми Start для автоматического начисления."
    : "Подпишись на канал, затем проверь подписку.";
  screen.style.display = "block";
}

function closeDirectTask() {
  const screen = document.getElementById("directTaskScreen");
  if (screen) screen.style.display = "none";
}

function closeCommentTasks() {
  const s = document.getElementById("commentTaskScreen");
  if (s) s.style.display = "none";
}
