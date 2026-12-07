const subtitleBox = document.getElementById("subtitleBox");
const sourceLine = document.getElementById("sourceLine");
const translatedLine = document.getElementById("translatedLine");
const wsStatus = document.getElementById("wsStatus");

let activeUtteranceId = null;
let simTimers = [];

/**
 * 依照 docs/protocol.md 的 subtitle JSON 格式更新畫面
 */
function renderSubtitle(msg) {
  if (!msg || msg.type !== "subtitle") return;

  activeUtteranceId = msg.utteranceId;
  sourceLine.textContent = msg.sourceText || "";
  translatedLine.textContent = msg.translatedText || "";

  subtitleBox.classList.remove("is-interim", "is-final");
  if (msg.state === "interim") {
    subtitleBox.classList.add("is-interim");
  } else if (msg.state === "final") {
    subtitleBox.classList.add("is-final");
  }
}

/**
 * 嘗試連線到本機 Java WebSocket 服務（若尚未啟動則維持離線模擬模式）
 */
function connectWebSocket(url = "ws://127.0.0.1:8765/ws") {
  try {
    const ws = new WebSocket(url);
    ws.onopen = () => {
      wsStatus.textContent = "已連線：本機核心管線";
      wsStatus.style.color = "#4ade80";
    };
    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        renderSubtitle(data);
      } catch (err) {
        console.warn("非 JSON 訊息：", err);
      }
    };
    ws.onclose = () => {
      wsStatus.textContent = "模式：本機離線模擬";
      wsStatus.style.color = "#7dd3fc";
    };
  } catch (_e) {
    // 尚未啟動後端時保持離線模擬
  }
}

/**
 * 模擬直播分階段送出 interim -> final 字幕封包
 */
function runSimulation(steps) {
  simTimers.forEach((id) => clearTimeout(id));
  simTimers = [];

  steps.forEach((step) => {
    const timer = setTimeout(() => {
      renderSubtitle(step.data);
    }, step.delayMs);
    simTimers.push(timer);
  });
}

document.getElementById("btnSimJa").addEventListener("click", () => {
  runSimulation([
    {
      delayMs: 0,
      data: {
        type: "subtitle",
        utteranceId: "utt-ja-01",
        state: "interim",
        sourceText: "ちょっと待って…",
        translatedText: "等一下……"
      }
    },
    {
      delayMs: 800,
      data: {
        type: "subtitle",
        utteranceId: "utt-ja-01",
        state: "interim",
        sourceText: "ちょっと待って、さっきのプレイ",
        translatedText: "等一下，剛剛那波操作"
      }
    },
    {
      delayMs: 1700,
      data: {
        type: "subtitle",
        utteranceId: "utt-ja-01",
        state: "final",
        sourceText: "ちょっと待って、さっきのプレイもう一回見たい！",
        translatedText: "等一下，剛剛那波操作想再看一次！"
      }
    }
  ]);
});

document.getElementById("btnSimEn").addEventListener("click", () => {
  runSimulation([
    {
      delayMs: 0,
      data: {
        type: "subtitle",
        utteranceId: "utt-en-01",
        state: "interim",
        sourceText: "If we push mid right now...",
        translatedText: "如果我們現在直接推中路……"
      }
    },
    {
      delayMs: 1200,
      data: {
        type: "subtitle",
        utteranceId: "utt-en-01",
        state: "final",
        sourceText: "If we push mid right now, they won't have time to reset.",
        translatedText: "如果我們現在直接推中路，他們會來不及重整陣型。"
      }
    }
  ]);
});

document.getElementById("btnSimKo").addEventListener("click", () => {
  runSimulation([
    {
      delayMs: 0,
      data: {
        type: "subtitle",
        utteranceId: "utt-ko-01",
        state: "interim",
        sourceText: "오늘 방송은 여기까지...",
        translatedText: "今天的直播就到這裡……"
      }
    },
    {
      delayMs: 1100,
      data: {
        type: "subtitle",
        utteranceId: "utt-ko-01",
        state: "final",
        sourceText: "오늘 방송은 여기까지 하고 내일 다시 올게요!",
        translatedText: "今天的直播就到這裡，明天再回來開台喔！"
      }
    }
  ]);
});

document.getElementById("btnClear").addEventListener("click", () => {
  simTimers.forEach((id) => clearTimeout(id));
  simTimers = [];
  subtitleBox.classList.remove("is-interim", "is-final");
  sourceLine.textContent = "等待音訊輸入...";
  translatedLine.textContent = "準備顯示繁體中文即時翻譯";
});

connectWebSocket();