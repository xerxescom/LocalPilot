"use strict";

const ui = Object.freeze({
  form: document.querySelector("#chat-form"),
  input: document.querySelector("#message-input"),
  sendButton: document.querySelector("#send-button"),
  sendLabel: document.querySelector(".send-label"),
  conversation: document.querySelector("#conversation"),
  emptyState: document.querySelector("#empty-state"),
  clearButton: document.querySelector("#clear-conversation"),
  model: document.querySelector("#model"),
  temperature: document.querySelector("#temperature"),
  maxTokens: document.querySelector("#max-tokens"),
  errorBanner: document.querySelector("#error-banner"),
  errorMessage: document.querySelector("#error-message"),
  dismissError: document.querySelector("#dismiss-error"),
  connectionStatus: document.querySelector("#connection-status"),
  connectionText: document.querySelector(".connection-text"),
  suggestionButtons: document.querySelectorAll("[data-prompt]"),
});

const state = {
  messages: [],
  isSending: false,
};

function setConnectionState(isConnected) {
  ui.connectionStatus.classList.toggle("is-connected", isConnected);
  ui.connectionStatus.classList.toggle("is-disconnected", !isConnected);
  ui.connectionText.textContent = isConnected ? "API 已连接" : "API 不可用";
}

async function checkApiHealth() {
  try {
    const response = await fetch("/health", {
      headers: { Accept: "application/json" },
    });
    setConnectionState(response.ok);
  } catch {
    setConnectionState(false);
  }
}

function hideEmptyState() {
  ui.emptyState.hidden = true;
}

function showEmptyState() {
  ui.emptyState.hidden = false;
}

function hideError() {
  ui.errorBanner.hidden = true;
  ui.errorMessage.textContent = "";
}

function showError(message) {
  ui.errorMessage.textContent = message;
  ui.errorBanner.hidden = false;
}

function scrollConversationToBottom() {
  ui.conversation.scrollTo({
    top: ui.conversation.scrollHeight,
    behavior: "smooth",
  });
}

function createMessageElement(message, model = "") {
  const article = document.createElement("article");
  article.className = `message message-${message.role}`;

  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = message.role === "assistant" ? "LP" : "你";

  const body = document.createElement("div");
  body.className = "message-body";

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent =
    message.role === "assistant"
      ? model || "LocalPilot"
      : "你";

  const content = document.createElement("p");
  content.className = "message-content";
  // 模型输出属于不可信文本。使用 textContent，避免把 HTML 或脚本插入页面。
  content.textContent = message.content;

  body.append(meta, content);
  article.append(avatar, body);
  return article;
}

function appendMessage(message, model = "") {
  hideEmptyState();
  ui.conversation.append(createMessageElement(message, model));
  scrollConversationToBottom();
}

function createLoadingMessage() {
  const article = document.createElement("article");
  article.className = "message message-assistant message-loading";
  article.id = "loading-message";

  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = "LP";

  const body = document.createElement("div");
  body.className = "message-body";

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = "正在生成";

  const dots = document.createElement("div");
  dots.className = "loading-dots";
  dots.setAttribute("aria-label", "LocalPilot 正在生成回复");
  for (let index = 0; index < 3; index += 1) {
    dots.append(document.createElement("span"));
  }

  body.append(meta, dots);
  article.append(avatar, body);
  ui.conversation.append(article);
  scrollConversationToBottom();
  return article;
}

function setSending(isSending) {
  state.isSending = isSending;
  ui.input.disabled = isSending;
  ui.sendButton.disabled = isSending;
  ui.clearButton.disabled = isSending;
  ui.model.disabled = isSending;
  ui.temperature.disabled = isSending;
  ui.maxTokens.disabled = isSending;
  ui.sendLabel.textContent = isSending ? "生成中" : "发送";
}

function readOptionalGenerationSettings(payload) {
  const model = ui.model.value.trim();
  const temperature = ui.temperature.value.trim();
  const maxTokens = ui.maxTokens.value.trim();

  // 空输入不进入 JSON，后端才能区分“调用方未指定”和“显式覆盖”。
  if (model) {
    payload.model = model;
  }
  if (temperature) {
    payload.temperature = Number(temperature);
  }
  if (maxTokens) {
    payload.max_tokens = Number(maxTokens);
  }
}

function parseErrorDetail(payload, status) {
  if (typeof payload?.detail === "string" && payload.detail.trim()) {
    return payload.detail;
  }
  return `请求失败（HTTP ${status}）`;
}

async function parseJsonResponse(response) {
  try {
    return await response.json();
  } catch {
    throw new Error("服务端返回了无法解析的响应");
  }
}

function validateChatResponse(payload) {
  const message = payload?.message;
  if (
    message?.role !== "assistant" ||
    typeof message.content !== "string" ||
    !message.content.trim()
  ) {
    throw new Error("服务端没有返回有效的 assistant 消息");
  }
  return {
    message: {
      role: "assistant",
      content: message.content,
    },
    model: typeof payload.model === "string" ? payload.model : "",
  };
}

async function submitMessage(event) {
  event.preventDefault();
  if (state.isSending) {
    return;
  }

  const content = ui.input.value.trim();
  if (!content) {
    ui.input.focus();
    return;
  }

  hideError();
  const userMessage = { role: "user", content };
  const payload = {
    messages: [...state.messages, userMessage],
  };
  readOptionalGenerationSettings(payload);

  state.messages.push(userMessage);
  appendMessage(userMessage);
  ui.input.value = "";
  resizeComposer();
  setSending(true);
  const loadingMessage = createLoadingMessage();

  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
    });
    const responsePayload = await parseJsonResponse(response);

    if (!response.ok) {
      throw new Error(parseErrorDetail(responsePayload, response.status));
    }

    const result = validateChatResponse(responsePayload);
    state.messages.push(result.message);
    loadingMessage.remove();
    appendMessage(result.message, result.model);
  } catch (error) {
    loadingMessage.remove();
    const message =
      error instanceof Error ? error.message : "请求模型时发生未知错误";
    showError(message);
  } finally {
    setSending(false);
    ui.input.focus();
  }
}

function clearConversation() {
  if (state.isSending) {
    return;
  }

  state.messages.length = 0;
  ui.conversation
    .querySelectorAll(".message")
    .forEach((message) => message.remove());
  hideError();
  showEmptyState();
  ui.input.focus();
}

function resizeComposer() {
  ui.input.style.height = "auto";
  ui.input.style.height = `${Math.min(ui.input.scrollHeight, 160)}px`;
}

ui.form.addEventListener("submit", submitMessage);
ui.clearButton.addEventListener("click", clearConversation);
ui.dismissError.addEventListener("click", hideError);
ui.input.addEventListener("input", resizeComposer);
ui.input.addEventListener("keydown", (event) => {
  if (
    event.key === "Enter" &&
    !event.shiftKey &&
    !event.isComposing
  ) {
    event.preventDefault();
    ui.form.requestSubmit();
  }
});

ui.suggestionButtons.forEach((button) => {
  button.addEventListener("click", () => {
    ui.input.value = button.dataset.prompt || "";
    resizeComposer();
    ui.input.focus();
  });
});

checkApiHealth();
ui.input.focus();
