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
  modeChat: document.querySelector("#mode-chat"),
  modeAgent: document.querySelector("#mode-agent"),
  modeBadge: document.querySelector("#mode-badge"),
  responseModeHint: document.querySelector("#response-mode-hint"),
});

const state = {
  messages: [],
  isSending: false,
  mode: "chat",
};

function setMode(nextMode) {
  if (state.isSending) {
    return;
  }
  state.mode = nextMode === "agent" ? "agent" : "chat";
  const isAgent = state.mode === "agent";
  ui.modeChat.classList.toggle("is-active", !isAgent);
  ui.modeAgent.classList.toggle("is-active", isAgent);
  ui.modeBadge.textContent = isAgent ? "Agent" : "纯聊天";
  ui.responseModeHint.textContent = isAgent
    ? "Agent SSE 流式步骤与引用"
    : "非流式响应";
}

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

function createAgentStreamCard() {
  hideEmptyState();
  const article = document.createElement("article");
  article.className = "message message-assistant";

  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = "LP";

  const body = document.createElement("div");
  body.className = "message-body";

  const meta = document.createElement("div");
  meta.className = "message-meta";
  meta.textContent = "Agent 推理中...";

  const stepsBox = document.createElement("div");
  stepsBox.className = "agent-steps";

  const content = document.createElement("p");
  content.className = "message-content";
  content.textContent = "";

  const citationsBox = document.createElement("div");
  citationsBox.className = "agent-citations";
  citationsBox.hidden = true;

  body.append(meta, stepsBox, content, citationsBox);
  article.append(avatar, body);
  ui.conversation.append(article);
  scrollConversationToBottom();

  return { article, meta, stepsBox, content, citationsBox };
}

function appendAgentStepPill(stepsBox, label, statusClass = "") {
  const pill = document.createElement("div");
  pill.className = `agent-step-pill ${statusClass}`.trim();
  pill.textContent = label;
  stepsBox.append(pill);
  scrollConversationToBottom();
}

function renderCitations(citationsBox, citations) {
  if (!Array.isArray(citations) || citations.length === 0) {
    return;
  }
  citationsBox.hidden = false;
  const heading = document.createElement("div");
  heading.className = "agent-citations-title";
  heading.textContent = "引用来源";
  citationsBox.append(heading);

  citations.forEach((item) => {
    const row = document.createElement("div");
    row.className = "agent-citation-item";
    const id = typeof item.citation_id === "string" ? item.citation_id : "";
    const source = typeof item.source === "string" ? item.source : "";
    const start = item.start_line ?? "";
    const end = item.end_line ?? "";
    row.textContent = `${id} ${source} (L${start}-L${end})`;
    citationsBox.append(row);
  });
}

function setSending(isSending) {
  state.isSending = isSending;
  ui.input.disabled = isSending;
  ui.sendButton.disabled = isSending;
  ui.clearButton.disabled = isSending;
  ui.model.disabled = isSending;
  ui.temperature.disabled = isSending;
  ui.maxTokens.disabled = isSending;
  ui.modeChat.disabled = isSending;
  ui.modeAgent.disabled = isSending;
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

async function submitPlainChat(payload) {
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
    throw error;
  }
}

async function submitAgentStream(payload) {
  const card = createAgentStreamCard();
  const response = await fetch("/agent/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const errPayload = await parseJsonResponse(response).catch(() => null);
    card.article.remove();
    throw new Error(parseErrorDetail(errPayload, response.status));
  }

  if (!response.body) {
    card.article.remove();
    throw new Error("浏览器不支持读取流式响应");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let finalContent = "";
  let finalModel = "LocalPilot Agent";

  const handleEventBlock = (rawBlock) => {
    const lines = rawBlock.split(/\r?\n/);
    let dataLine = "";
    for (const line of lines) {
      if (line.startsWith("data:")) {
        dataLine += line.slice(5).trim();
      }
    }
    if (!dataLine) {
      return;
    }

    const event = JSON.parse(dataLine);
    if (event.type === "run_started") {
      finalModel = event.model || finalModel;
      card.meta.textContent = `${finalModel} · Trace ${event.trace_id}`;
    } else if (event.type === "step_started") {
      appendAgentStepPill(card.stepsBox, `Step ${event.step}: 推理中`);
    } else if (event.type === "tool_call") {
      appendAgentStepPill(
        card.stepsBox,
        `调用工具 ${event.tool_name}`,
        "is-tool",
      );
    } else if (event.type === "tool_result") {
      const statusText = event.ok ? "成功" : `失败 (${event.error_code || "error"})`;
      appendAgentStepPill(
        card.stepsBox,
        `${event.tool_name} ${statusText} · ${event.summary} (${event.duration_ms}ms)`,
        event.ok ? "is-ok" : "is-error",
      );
    } else if (event.type === "final_answer") {
      finalContent = event.content || "";
      card.content.textContent = finalContent;
      renderCitations(card.citationsBox, event.citations);
      scrollConversationToBottom();
    } else if (event.type === "run_error") {
      appendAgentStepPill(
        card.stepsBox,
        `异常中止: ${event.message}`,
        "is-error",
      );
      if (!finalContent) {
        card.content.textContent = event.message || "Agent 运行未完成";
      }
    } else if (event.type === "run_completed") {
      card.meta.textContent =
        `${finalModel} · ${event.stop_reason} · ${event.steps_taken} 步 · ${event.total_duration_ms}ms`;
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) {
        handleEventBlock(part);
      }
    }
  }

  if (buffer.trim()) {
    handleEventBlock(buffer);
  }

  if (finalContent.trim()) {
    state.messages.push({ role: "assistant", content: finalContent });
  }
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

  try {
    if (state.mode === "agent") {
      await submitAgentStream(payload);
    } else {
      await submitPlainChat(payload);
    }
  } catch (error) {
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

ui.modeChat.addEventListener("click", () => setMode("chat"));
ui.modeAgent.addEventListener("click", () => setMode("agent"));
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
