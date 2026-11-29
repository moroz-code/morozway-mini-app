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
        if (typeof window.MOROZWAY_LOAD_WITHDRAWALS === "function") {\n          if (status) status.textContent = "Обновляем историю заявок…";\n          window.MOROZWAY_LOAD_WITHDRAWALS();\n        } else if (status) {\n          status.textContent = "История временно недоступна.";\n        }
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
        <h2 class="screen-title">Кейс</h2>
        <div class="screen-balance-pill"><span id="caseBalancePill">0</span> ★</div>
      </div>

      
      <div class="case-balance" id="caseBalance">0 ★</div>
      <p class="case-cost">Временно недоступно</p>

      <div class="case-roulette">
        <div class="case-pointer"></div>
        <div class="case-track" id="caseTrack">
          <div class="case-prize">🧸<small>Мишка</small></div>
          <div class="case-prize">💐<small>Букет</small></div>
          <div class="case-prize">🎂<small>Торт</small></div>
          <div class="case-prize">💍<small>Кольцо</small></div>
          <div class="case-prize">🚀<small>Ракета</small></div>
          <div class="case-prize">⚪<small>Пусто</small></div>
        </div>
      </div>

      <h3 style="font-size:15px;margin:0 0 12px;color:#fff">🎁 Призы</h3>
      <div class="case-odds">
        <div>🧸<b>Мишка</b></div>
        <div>🚀<b>Ракета</b></div>
        <div>💐<b>Букет</b></div>
        <div>🎂<b>Торт</b></div>
        <div>💍<b>Кольцо</b></div>
        <div>⚪<b>Пусто</b></div>
      </div>

      <button class="case-spin" id="spinButton" onclick="spinCase()" disabled>Скоро</button>
      <p id="caseResult" style="text-align:center;font-size:14px;color:var(--text-secondary);min-height:20px"></p>

      <h3 style="font-size:15px;margin:18px 0 10px;color:#fff">📜 История</h3>
      <div id="caseHistory" class="case-history"><p style="color:var(--text-muted);font-size:13px">Пока пусто</p></div>
    `;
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
        <div class="ref-link-box" id="referralLink">https://t.me/morozwayapp?start=refdemo</div>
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
          <li><span><span class="rank">1.</span>@user1</span><span class="score">130</span></li>
          <li><span><span class="rank">2.</span>@user2</span><span class="score">102</span></li>
          <li><span><span class="rank">3.</span>@user3</span><span class="score">99</span></li>
          <li><span><span class="rank">4.</span>@user4</span><span class="score">72</span></li>
          <li><span><span class="rank">5.</span>@user5</span><span class="score">64</span></li>
        </ul>
        <p class="ref-top-note">тем, кто попадает в топ, выдаются дополнительные подарочки!!</p>
      </div>

      <div class="ref-actions">
        <button type="button" class="btn-primary" id="copyRefLink">Скопировать</button>
        <button type="button" class="btn-ghost" id="shareRefLink">Поделиться</button>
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

      <div class="tasks-list">
        <button type="button" class="task-item" onclick="openTaskCategory('comments')">
          <span class="task-item-icon">💬</span>
          <span class="task-item-body">
            <b>Рассылка комментариев</b>
            <small>1 шт.</small>
          </span>
          <span class="task-item-arrow">›</span>
        </button>
        <button type="button" class="task-item" onclick="openTaskCategory('subs')">
          <span class="task-item-icon">📣</span>
          <span class="task-item-body">
            <b>Подписки</b>
            <small>10 шт.</small>
          </span>
          <span class="task-item-arrow">›</span>
        </button>
        <button type="button" class="task-item" onclick="openTaskCategory('boosts')">
          <span class="task-item-icon">🚀</span>
          <span class="task-item-body">
            <b>Бусты на канал</b>
            <small>1 шт.</small>
          </span>
          <span class="task-item-arrow">›</span>
        </button>
      </div>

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

window.commentTaskConfig = {
  title: "Рассылка комментариев",
  reward: 2,
  requiredScreenshots: 10,
  description: "Выполни задание по инструкции и приложи скриншоты для проверки.",
  commentText: "Здесь будет текст комментария, который задаёт администратор.",
  imageUrl: ""
};

function openCommentTasks() {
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

function closeCommentTasks() {
  const s = document.getElementById("commentTaskScreen");
  if (s) s.style.display = "none";
}
