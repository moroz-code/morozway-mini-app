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
  notice.textContent = "Раздел «" + section + "» скоро появится";
}

function openWithdraw() {
  let screen = document.getElementById("withdrawScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "withdrawScreen";
    screen.className = "case-screen";
    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeWithdraw()">‹</button>
        <div>
          
          <h2>Вывод</h2>
        </div>
      </div>

      <div class="withdraw-balance-block">
        <div class="withdraw-balance-label">ДОСТУПНЫЙ БАЛАНС</div>
        <div class="withdraw-balance-value" id="withdrawBalance">0 <span class="star">★</span></div>
      </div>

      <div class="card withdraw-note">
        <h3>Выплаты</h3>
        <p id="withdrawStatus">Система выплат ещё подключается. Заявки пока не отправляются.</p>
      </div>
    `;
    document.querySelector(".app").appendChild(screen);
  }

  const amount = document.querySelector(".balance .amount");
  const display = document.getElementById("withdrawBalance");
  if (display && amount) {
    display.innerHTML = amount.textContent.trim().replace("★", '<span class="star">★</span>');
  }
  screen.style.display = "block";
}

function closeWithdraw() {
  const screen = document.getElementById("withdrawScreen");
  if (screen) screen.style.display = "none";
}

function openCase() {
  let screen = document.getElementById("caseScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "caseScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <button class="case-back" onclick="closeCase()">‹</button>
      <h2>Кейс</h2>

      

      <div class="case-balance" id="caseBalance">0 ⭐</div>
      <p class="case-cost">0 ⭐ · Бесплатный прокрут</p>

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

      <h3>🎁 Призы</h3>

      <div class="case-odds">
        <div>🧸<b>Мишка</b></div>
        <div>🚀<b>Ракета</b></div>
        <div>💐<b>Букет</b></div>
        <div>🎂<b>Торт</b></div>
        <div>💍<b>Кольцо</b></div>
        <div>⚪<b>Пусто</b></div>
      </div>

      <button class="case-spin" id="spinButton" onclick="spinCase()">
        Крутить
      </button>

      <p id="caseResult"></p>

      <h3>📜 История</h3>
      <div id="caseHistory" class="case-history">
        <p>Пока пусто</p>
      </div>
    `;

    document.querySelector(".app").appendChild(screen);
  }

  updateBalance();
  screen.style.display = "block";
}

function closeCase() {
  document.getElementById("caseScreen").style.display = "none";
}

function spinCase() {
  const resultNotice = document.getElementById("caseResult");
  if (resultNotice) {
    resultNotice.textContent =
      "Кейс пока не подключён к серверу. Прокрутка временно недоступна.";
  }
  return;

  // Старая локальная демо-механика оставлена ниже, но недоступна.

  const button = document.getElementById("spinButton");
  const track = document.getElementById("caseTrack");
  const result = document.getElementById("caseResult");

  if (button.disabled) return;

  button.disabled = true;
  result.classList.remove("case-result-show");
  result.textContent = "Рулетка крутится...";

  const prizes = [
    { text: "Мишка 🧸", emoji: "🧸", name: "Мишка" },
    { text: "Ракета 🚀", emoji: "🚀", name: "Ракета" },
    { text: "Букет 💐", emoji: "💐", name: "Букет" },
    { text: "Торт 🎂", emoji: "🎂", name: "Торт" },
    { text: "Кольцо 💍", emoji: "💍", name: "Кольцо" },
    { text: "Пусто ⚪", emoji: "⚪", name: "Пусто" }
  ];

  const prizeIndex = Math.floor(Math.random() * prizes.length);
  const prize = prizes[prizeIndex];
  const targetIndex = 30 + prizeIndex;

  track.replaceChildren();
  const cards = [];

  for (let i = 0; i < 42; i++) {
    const item = prizes[i % prizes.length];
    const card = document.createElement("div");
    card.className = "case-prize";
    card.innerHTML = `${item.emoji}<small>${item.name}</small>`;
    track.appendChild(card);
    cards.push(card);
  }

  track.style.transition = "none";
  track.style.transform = "translateX(0px)";
  void track.offsetWidth;

  const roulette = track.parentElement;
  const target = cards[targetIndex];
  const offset = roulette.clientWidth / 2 -
    target.offsetLeft - target.offsetWidth / 2;

  requestAnimationFrame(() => {
    requestAnimationFrame(() => {
      track.style.transition =
        "transform 6.8s cubic-bezier(.08,.72,.12,1)";
      track.style.transform = `translateX(${offset}px)`;
    });
  });

  setTimeout(() => {
    target.classList.add("is-winner");
    result.textContent = "Результат: " + prize.text;
    result.classList.remove("case-result-show");
    void result.offsetWidth;
    result.classList.add("case-result-show");

    caseHistory.unshift({
      prize: prize.text,
      date: new Date().toLocaleString("ru-RU")
    });

    renderCaseHistory();
    saveGameData();
    button.disabled = false;
  }, 7100);
}

function updateBalance() {
  document.querySelectorAll(".amount").forEach(el => {
    el.textContent = balance + " ⭐";
  });
  const topBalance = document.querySelector(".topbar-amount");
  if (topBalance) topBalance.textContent = balance;
  const caseBalance = document.getElementById("caseBalance");
  if (caseBalance) caseBalance.textContent = balance + " ⭐";
}


function renderCaseHistory() {
  const history = document.getElementById("caseHistory");
  if (!history) return;

  history.replaceChildren();

  if (!Array.isArray(caseHistory) || caseHistory.length === 0) {
    const empty = document.createElement("p");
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
  localStorage.setItem("morozway_balance", String(balance));
  localStorage.setItem("morozway_history", JSON.stringify(caseHistory));
}

function loadGameData() {
  const savedBalance = localStorage.getItem("morozway_balance");
  const savedHistory = localStorage.getItem("morozway_history");

  if (savedBalance !== null) {
    balance = Math.max(0, Number(savedBalance) || 0);
  }

  if (savedHistory !== null) {
    try {
      const parsed = JSON.parse(savedHistory);
      if (Array.isArray(parsed)) caseHistory = parsed;
    } catch (e) {
      caseHistory = [];
    }
  }

  updateBalance();
  renderCaseHistory();
}

loadGameData();


function openProfile() {
  const app = document.querySelector(".app");
  let profile = document.getElementById("profileScreen");

  if (!profile) {
    profile = document.createElement("section");
    profile.id = "profileScreen";
    profile.className = "case-screen";
    profile.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeProfile()">‹</button>
        <h2>Профиль</h2>
      </div>

      <div class="profile-card card">
        <div class="profile-avatar">✦</div>
        <h3 id="profileName">Пользователь</h3>
        <p id="profileId">Telegram ID: ожидает подключения</p>
        <div class="profile-balance-label">ВАШ БАЛАНС</div>
        <div class="profile-balance-value" id="profileBalance">0 ★</div>
      </div>

      <div class="profile-stats">
        <div class="profile-stat">
          <b>0</b>
          <small>Друзей</small>
        </div>
        <div class="profile-stat">
          <b id="profilePrizes">0</b>
          <small>Призов</small>
        </div>
        <div class="profile-stat">
          <b id="profileStars">0</b>
          <small>Звёзд</small>
        </div>
      </div>
    `;
    app.appendChild(profile);
  }

  profile.style.display = "block";
  document.getElementById("profileBalance").textContent = balance + " ★";
  document.getElementById("profileStars").textContent = balance;
  document.getElementById("profilePrizes").textContent = caseHistory.length;
}
function closeProfile() {
  document.getElementById("profileScreen").style.display = "none";
}


function openReferrals() {
  let screen = document.getElementById("referralScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "referralScreen";
    screen.className = "case-screen";
    screen.innerHTML = `
      <div class="screen-header">
        <button class="case-back" onclick="closeReferrals()">‹</button>
        <div>
          
          <h2>Рефералы</h2>
        </div>
      </div>

      <div class="ref-reward-hero">
        <div class="ref-reward-label">ПРИГЛАШАЙ ДРУЗЕЙ</div>
        <div class="ref-reward-value">★</div>
        <p>Получай звёзды за активных приглашённых друзей</p>
        <div class="ref-reward-caption">Размер награды задаётся администратором</div>
      </div>

      <div class="ref-mini-stats">
        <div class="ref-mini-stat">
          <b id="referralCount">0</b>
          <small>Приглашено</small>
        </div>
        <div class="ref-mini-stat">
          <b id="referralEarned">0 ★</b>
          <small>Заработано</small>
        </div>
      </div>

      <div class="card ref-link-box">
        <div class="ref-link-heading">ВАША РЕФЕРАЛЬНАЯ ССЫЛКА</div>
        <p id="referralLink">Появится после подключения Telegram</p>
      </div>

      <div class="ref-top">
        <div class="ref-top-title">Как это работает</div>
        <p class="ref-top-note">Поделись своей ссылкой. Приглашённые друзья появятся здесь после подключения реферальной системы.</p>
      </div>
    `;
    document.querySelector(".app").appendChild(screen);
  }

  screen.style.display = "block";
}

function closeReferrals() {
  document.getElementById("referralScreen").style.display = "none";
}

function openTasks() {
  let screen = document.getElementById("tasksScreen");

  if (!screen) {
    screen = document.createElement("section");
    screen.id = "tasksScreen";
    screen.className = "case-screen";

    screen.innerHTML = `
      <button class="case-back" onclick="closeTasks()">‹</button>
      <h2>Задания</h2>

      

      <p>Выбери категорию заданий</p>

      <div class="card" onclick="openTaskCategory('comments')" style="padding:20px;margin-bottom:12px;cursor:pointer">
        <h3>💬 Рассылка комментариев</h3>
        <p>Выполняй задания и отправляй скриншоты на проверку</p>
        <b>Перейти ›</b>
      </div>

      <div class="card" onclick="openTaskCategory('boosts')" style="padding:20px;margin-bottom:12px;cursor:pointer">
        <h3>🚀 Буст Telegram</h3>
        <p>Задания для каналов и групп</p>
        <b>Перейти ›</b>
      </div>

      <div class="card" onclick="openTaskCategory('ordinary')" style="padding:20px;margin-bottom:12px;cursor:pointer">
        <h3>📋 Обычные задания</h3>
        <p>Подписки, вступления и другие задания</p>
        <b>Перейти ›</b>
      </div>
    `;

    document.querySelector(".app").appendChild(screen);
  }

  screen.style.display = "block";
}

function closeTasks() {
  document.getElementById("tasksScreen").style.display = "none";
}

function openTaskCategory(category) {
  if (category === "comments") {
    openCommentTasks();
    return;
  }

  alert("Этот раздел добавим следующим этапом.");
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
      <button class="case-back" onclick="closeCommentTasks()">‹</button>

      

      <div class="card" style="padding:18px;margin:15px 0">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <h2>Как выполнить</h2>
          <b id="commentReward">+2 ⭐</b>
        </div>

        <div id="commentExampleImage"
          style="display:none;margin:15px 0">
          <img id="commentImage" alt="Материал задания"
            style="width:100%;border-radius:12px">
        </div>

        <h3>ℹ️ Инфо:</h3>
        <p id="commentDescription"></p>

        <h3>Текст комментария:</h3>
        <div class="card" style="padding:14px">
          <p id="commentText"></p>
          <button class="case-spin" id="copyCommentButton">
            Скопировать текст
          </button>
        </div>

        <h3>📸 Доказательства выполнения</h3>
        <p id="screenshotCounter">Выбрано: 0 из 10</p>

        <input
          id="commentScreenshots"
          type="file"
          accept="image/*"
          multiple
          style="width:100%;margin:12px 0"
        >

        <div id="commentPreview"
          style="display:grid;grid-template-columns:repeat(2,1fr);gap:8px">
        </div>

        <button class="case-spin" id="submitCommentTask" disabled>
          Отправить на проверку
        </button>

        <p id="commentSubmitNotice"></p>
      </div>
    `;

    document.querySelector(".app").appendChild(screen);

    document.getElementById("copyCommentButton").onclick = async () => {
      try {
        await navigator.clipboard.writeText(window.commentTaskConfig.commentText);
        document.getElementById("commentSubmitNotice").textContent =
          "Текст скопирован!";
      } catch {
        document.getElementById("commentSubmitNotice").textContent =
          "Не удалось скопировать текст.";
      }
    };

    const fileInput = document.getElementById("commentScreenshots");


    document.getElementById("submitCommentTask").onclick = () => {
      document.getElementById("commentSubmitNotice").textContent =
        "Интерфейс готов. Отправка администратору будет подключена через сервер.";
    };
  }

  document.getElementById("commentReward").textContent =
    "+" + window.commentTaskConfig.reward + " ⭐";

  document.getElementById("commentDescription").textContent =
    window.commentTaskConfig.description;

  document.getElementById("commentText").textContent =
    window.commentTaskConfig.commentText;

  document.getElementById("screenshotCounter").textContent =
    "Выбрано: 0 из " + window.commentTaskConfig.requiredScreenshots;

  const imageBox = document.getElementById("commentExampleImage");

  if (window.commentTaskConfig.imageUrl) {
    document.getElementById("commentImage").src =
      window.commentTaskConfig.imageUrl;
    imageBox.style.display = "block";
  } else {
    imageBox.style.display = "none";
  }

  screen.style.display = "block";
}

function closeCommentTasks() {
  document.getElementById("commentTaskScreen").style.display = "none";
}

