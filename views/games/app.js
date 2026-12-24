// 三棋对局插件页面逻辑：通过 AstrBot 注入的 window.AstrBotPluginView 与后端 Web API 通信。
// 后端 API 由主插件 context.register_web_api 注册，路由前缀为 /astrbot_plugin_3chess/：
//   GET  /state            对局列表（含来源群聊/私聊）+ 棋盘配置
//   GET  /game?id=#Ab3xK9  单个对局详情与棋盘（详情一律返回 PNG 图片 data URL，失败时附文字备份）

const bridge = window.AstrBotPluginView;

const SIDE_LABELS = {
  red: "红方",
  black: "黑方",
  white: "白方",
};
const RENDER_LABELS = { text: "文字", image: "图片" };
const REFRESH_INTERVAL_MS = 5000;

const state = {
  games: [],
  boardSize: 15,
  defaultRender: "text",
  activeOnly: false,
  selectedId: null,
  loaded: false,
};

const $ = (id) => document.getElementById(id);

function escapeHtml(value) {
  return String(value == null ? "" : value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function sideLabel(side) {
  return SIDE_LABELS[side] || side || "";
}

function playerSummary(game) {
  const players = game.players || {};
  const parts = Object.entries(players).map(([side, uid]) => {
    let who;
    if (uid === "ai") who = "电脑";
    else if (uid) who = `UID ${uid}`;
    else who = "待加入";
    return `${sideLabel(side)}：${who}`;
  });
  return parts.join(" / ");
}

function formatTime(ts) {
  if (!ts) return "-";
  try {
    const date = new Date(Number(ts) * 1000);
    if (Number.isNaN(date.getTime())) return "-";
    const pad = (n) => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
      date.getHours(),
    )}:${pad(date.getMinutes())}`;
  } catch {
    return "-";
  }
}

function statusClass(game) {
  if (game.active) return "status-playing";
  if (game.status === "abandoned") return "status-abandoned";
  return "status-ended";
}

let toastTimer = null;
function toast(message) {
  const node = $("toast");
  if (!node) return;
  node.textContent = message;
  node.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 2600);
}

function renderSettings() {
  const boardSize = $("board-size");
  if (boardSize) {
    boardSize.textContent = state.boardSize ? `${state.boardSize}×${state.boardSize}` : "-";
  }
  const defaultRender = $("default-render");
  if (defaultRender) {
    defaultRender.textContent = RENDER_LABELS[state.defaultRender] || state.defaultRender || "-";
  }
}

function visibleGames() {
  if (!state.activeOnly) return state.games;
  return state.games.filter((game) => game.active);
}

function renderTable() {
  const body = $("games-body");
  const empty = $("empty");
  const summary = $("summary");
  if (!body) return;
  const games = visibleGames();
  const activeCount = state.games.filter((game) => game.active).length;
  if (summary) {
    summary.textContent = state.loaded
      ? `共 ${state.games.length} 局 · 进行中 ${activeCount} 局`
      : "读取中…";
  }
  if (!games.length) {
    body.innerHTML = "";
    if (empty) {
      empty.hidden = false;
      empty.textContent = state.loaded
        ? state.activeOnly
          ? "当前没有进行中的对局。取消“只看进行中”可查看历史对局。"
          : "暂无对局记录。在聊天中发送 /棋 象棋 双人 图片 即可开局。"
        : "读取中…";
    }
    return;
  }
  if (empty) empty.hidden = true;
  body.innerHTML = games
    .map((game) => {
      const turn = game.active
        ? game.current_turn_name || sideLabel(game.current_turn) || "-"
        : "-";
      const selected = game.id === state.selectedId ? " selected" : "";
      return `<tr data-id="${escapeHtml(game.id)}" class="${selected.trim()}">
        <td><span class="game-id">${escapeHtml(game.id)}</span></td>
        <td>${escapeHtml(game.game_name || game.game || "-")}${
          game.board_size && game.game === "gomoku" ? ` <span class="muted">${game.board_size}×${game.board_size}</span>` : ""
        }</td>
        <td>${escapeHtml(game.mode_name || game.mode || "-")}</td>
        <td>${escapeHtml(game.render_name || game.render || "-")}</td>
        <td><span class="badge ${statusClass(game)}">${escapeHtml(
          game.status_name || game.status || "-",
        )}</span></td>
        <td>${escapeHtml(turn)}</td>
        <td class="players">${escapeHtml(playerSummary(game))}</td>
        <td class="source">${escapeHtml(game.source || "私聊")}</td>
        <td>${escapeHtml(formatTime(game.updated_at))}</td>
      </tr>`;
    })
    .join("");
}

function render() {
  renderSettings();
  renderTable();
}

async function loadState(showNotice = false) {
  if (!bridge) return;
  try {
    const data = await bridge.apiGet("state");
    const payload = data && typeof data === "object" ? data : {};
    state.games = Array.isArray(payload.games) ? payload.games : [];
    state.boardSize = Number(payload.board_size) || 15;
    state.defaultRender = String(payload.default_render || "text");
    state.loaded = true;
    render();
    if (showNotice) toast("已刷新");
  } catch (error) {
    state.loaded = true;
    renderSettings();
    toast(`读取对局失败：${error && error.message ? error.message : error}`);
  }
}

async function openDetail(gameId) {
  if (!bridge || !gameId) return;
  try {
    const data = await bridge.apiGet("game", { id: gameId });
    const payload = data && typeof data === "object" ? data : {};
    state.selectedId = gameId;
    const title = $("detail-title");
    if (title) {
      title.textContent = `对局 ${payload.id || gameId} · ${payload.game_name || payload.game || ""}`;
    }
    const meta = $("detail-meta");
    if (meta) {
      const parts = [
        payload.mode_name || payload.mode,
        payload.render_name || payload.render,
        payload.status_name || payload.status,
      ];
      if (payload.winner_name) parts.push(`胜方：${payload.winner_name}`);
      if (payload.current_turn_name) parts.push(`轮到：${payload.current_turn_name}`);
      parts.push(`玩家：${playerSummary(payload)}`);
      parts.push(`来源：${payload.source || "私聊"}`);
      meta.textContent = parts.filter(Boolean).join(" · ");
    }
    // 对局详情一律以图片棋盘展示；图片生成失败时才回退文字棋盘
    const image = $("detail-image");
    const board = $("detail-board");
    const fallback = $("detail-image-fallback");
    if (image && payload.image) {
      image.src = payload.image;
      image.hidden = false;
      if (board) {
        board.hidden = true;
        board.textContent = "";
      }
      if (fallback) fallback.hidden = true;
    } else {
      if (image) {
        image.hidden = true;
        image.removeAttribute("src");
      }
      if (board) {
        board.hidden = false;
        board.textContent = payload.board_text || "";
      }
      if (fallback) {
        fallback.hidden = !(payload.board_text || "");
        fallback.textContent = payload.image_error
          ? `图片棋盘生成失败（${payload.image_error}），已回退文字棋盘。`
          : "图片棋盘生成失败，已回退文字棋盘。";
      }
    }
    const detail = $("detail");
    if (detail) {
      detail.hidden = false;
      detail.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    renderTable();
  } catch (error) {
    toast(`读取棋盘失败：${error && error.message ? error.message : error}`);
  }
}

function closeDetail() {
  const detail = $("detail");
  if (detail) detail.hidden = true;
  state.selectedId = null;
  renderTable();
}

function bindEvents() {
  const refresh = $("refresh");
  if (refresh) refresh.addEventListener("click", () => loadState(true));

  const activeOnly = $("active-only");
  if (activeOnly) {
    activeOnly.addEventListener("change", (event) => {
      state.activeOnly = Boolean(event.target.checked);
      renderTable();
    });
  }

  const body = $("games-body");
  if (body) {
    body.addEventListener("click", (event) => {
      const row = event.target.closest("tr[data-id]");
      if (!row) return;
      openDetail(row.dataset.id);
    });
  }

  const close = $("detail-close");
  if (close) close.addEventListener("click", closeDetail);

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeDetail();
  });
}

async function init() {
  bindEvents();
  if (!bridge) {
    state.loaded = true;
    renderSettings();
    toast("未检测到 AstrBot 插件页面桥接环境，请从 AstrBot WebUI 插件页面打开。");
    return;
  }
  try {
    await bridge.ready();
  } catch {
    // 即使 ready 失败也继续尝试请求，错误会在 loadState 中提示
  }
  await loadState();
  setInterval(() => {
    if (!document.hidden) loadState(false);
  }, REFRESH_INTERVAL_MS);
}

init();
