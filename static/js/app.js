import { $, clear, el, svgIcon, isHttpUrl, initials, ICONS } from "./dom.js";
import { formatRelative, formatFullJst, formatFetchTime } from "./time.js";

const state = {
  view: "home",
  feeds: [],
  settings: { theme: "dark", poll_interval_seconds: 600 },
  items: [],
  nextCursor: null,
  hasMore: false,
  feedId: null,
  query: "",
  loading: false,
  refreshing: false,
};

function apiUrl(path) {
  return new URL(path.replace(/^\//, ""), window.location.href).toString();
}

async function api(path, options = {}) {
  const res = await fetch(apiUrl(path), {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = data.detail || `HTTP ${res.status}`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme === "light" ? "light" : "dark";
}

function currentRoute() {
  const hash = location.hash.replace(/^#/, "") || "/";
  if (hash.startsWith("/bookmarks")) return "bookmarks";
  if (hash.startsWith("/settings")) return "settings";
  return "home";
}

function setActiveNav() {
  document.querySelectorAll("[data-nav]").forEach((node) => {
    node.classList.toggle("active", node.dataset.nav === state.view);
  });
}

function fillStaticIcons() {
  document.querySelectorAll("[data-icon]").forEach((node) => {
    const name = node.dataset.icon;
    const active = node.closest(".active");
    let path = ICONS[name];
    if (name === "home" && active) path = ICONS.homeFill;
    if (name === "bookmark" && active) path = ICONS.bookmarkFill;
    clear(node);
    node.appendChild(svgIcon(path));
  });
  const searchIcon = $(".search-icon");
  if (searchIcon) {
    clear(searchIcon);
    searchIcon.appendChild(svgIcon(ICONS.search));
  }
}

function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => {
    node.hidden = true;
  }, 1800);
}

async function copyText(text) {
  if (
    navigator.clipboard &&
    typeof navigator.clipboard.writeText === "function" &&
    window.isSecureContext
  ) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fall back to execCommand on HTTP or when the Clipboard API rejects.
    }
  }

  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.readOnly = true;
  textarea.setAttribute("aria-hidden", "true");
  textarea.style.position = "fixed";
  textarea.style.top = "0";
  textarea.style.left = "-9999px";
  textarea.style.opacity = "0";
  textarea.style.fontSize = "16px";

  const selection = document.getSelection();
  const previousRanges = [];
  if (selection) {
    for (let i = 0; i < selection.rangeCount; i += 1) {
      previousRanges.push(selection.getRangeAt(i).cloneRange());
    }
  }
  const previousActive = document.activeElement;

  document.body.appendChild(textarea);
  try {
    try {
      textarea.focus({ preventScroll: true });
    } catch {
      textarea.focus();
    }
    textarea.select();
    textarea.setSelectionRange(0, text.length);
    const ok = document.execCommand("copy");
    return Boolean(ok);
  } catch {
    return false;
  } finally {
    textarea.remove();
    if (selection) {
      selection.removeAllRanges();
      for (const range of previousRanges) {
        selection.addRange(range);
      }
    }
    if (previousActive && typeof previousActive.focus === "function") {
      try {
        previousActive.focus({ preventScroll: true });
      } catch {
        previousActive.focus();
      }
    }
  }
}

function avatar(feedTitle, color) {
  return el("div", {
    class: "avatar",
    text: initials(feedTitle),
    style: `background:${color || "#1d9bf0"}`,
    "aria-hidden": "true",
  });
}

function renderTabs() {
  const tabs = $("#feed-tabs");
  const header = $("#timeline-header");
  if (state.view === "settings") {
    header.hidden = false;
    $("#view-title").textContent = "設定";
    clear(tabs);
    tabs.hidden = true;
    return;
  }
  tabs.hidden = false;
  $("#view-title").textContent = state.view === "bookmarks" ? "ブックマーク" : "ホーム";
  clear(tabs);
  const all = el("button", {
    class: `tab${state.feedId == null ? " active" : ""}`,
    type: "button",
    text: "すべて",
    onClick: () => {
      state.feedId = null;
      renderTabs();
      loadTimeline(true);
    },
  });
  tabs.appendChild(all);
  for (const feed of state.feeds.filter((f) => f.enabled || state.view === "bookmarks")) {
    tabs.appendChild(
      el("button", {
        class: `tab${state.feedId === feed.id ? " active" : ""}`,
        type: "button",
        text: feed.display_title,
        onClick: () => {
          state.feedId = feed.id;
          renderTabs();
          loadTimeline(true);
        },
      })
    );
  }
}

function renderFeedSidebar() {
  const list = $("#feed-list");
  clear(list);
  if (!state.feeds.length) {
    list.appendChild(el("div", { class: "status-line", text: "フィードがありません" }));
    return;
  }
  for (const feed of state.feeds) {
    const status = feed.last_error
      ? `エラー · ${formatFetchTime(feed.last_fetched_at)}`
      : feed.last_fetched_at
        ? `取得 ${formatRelative(feed.last_fetched_at)}`
        : "未取得";
    const row = el("button", { class: "feed-row", type: "button" }, [
      avatar(feed.display_title, feed.color),
      el("div", {}, [
        el("div", { class: "feed-name", text: feed.display_title }),
        el("div", { class: "meta", text: `${feed.item_count || 0} 件 · ${status}` }),
        feed.last_error ? el("div", { class: "error", text: feed.last_error }) : null,
      ]),
    ]);
    row.addEventListener("click", () => {
      state.view = "home";
      state.feedId = feed.id;
      location.hash = "#/";
      render();
      loadTimeline(true);
    });
    list.appendChild(row);
  }
}

function ogCard(item) {
  const href = isHttpUrl(item.link) ? item.link : null;
  if (!href) return null;
  const title = item.og_title || item.title;
  const desc = item.og_description || item.description;
  const domain = (() => {
    try {
      return new URL(href).hostname.replace(/^www\./, "");
    } catch {
      return item.feed_domain || "";
    }
  })();
  const card = el("a", {
    class: "og-card",
    href,
    target: "_blank",
    rel: "noopener noreferrer",
  });
  if (item.og_image && isHttpUrl(item.og_image)) {
    const wrap = el("div", { class: "og-image-wrap" });
    const img = el("img", { alt: "", src: item.og_image });
    img.addEventListener("error", () => wrap.remove());
    wrap.appendChild(img);
    card.appendChild(wrap);
  }
  card.appendChild(
    el("div", { class: "og-meta" }, [
      el("div", { class: "og-domain", text: domain }),
      el("div", { class: "og-title", text: title || href }),
      desc ? el("div", { class: "og-desc", text: desc }) : null,
    ])
  );
  return card;
}

function actionButton(iconPath, title, onClick, extraClass = "") {
  const btn = el("button", { class: `action ${extraClass}`.trim(), type: "button", title });
  btn.appendChild(svgIcon(iconPath));
  btn.addEventListener("click", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    onClick();
  });
  return btn;
}

function renderPost(item) {
  const stamp = item.published_at || item.fetched_at;
  const article = el("article", { class: "post" });
  article.appendChild(avatar(item.feed_title, item.feed_color));
  const main = el("div", { class: "post-main" });
  const time = el("time", {
    class: "rel-time",
    datetime: stamp || "",
    title: formatFullJst(stamp),
    text: formatRelative(stamp),
  });
  main.appendChild(
    el("div", { class: "post-head" }, [
      el("span", { class: "feed-name", text: item.feed_title }),
      el("span", { class: "handle", text: `@${item.feed_domain || "feed"}` }),
      el("span", { class: "dot", text: "·" }),
      time,
    ])
  );
  if (item.title) main.appendChild(el("div", { class: "post-title", text: item.title }));
  if (item.description && item.description !== item.title && !item.description.startsWith(item.title + ":")) {
    main.appendChild(el("div", { class: "post-excerpt", text: item.description }));
  } else if (item.description && item.description.startsWith(item.title + ":")) {
    const rest = item.description.slice(item.title.length + 1).trim();
    if (rest && rest !== item.link) main.appendChild(el("div", { class: "post-excerpt", text: rest }));
  }
  const card = ogCard(item);
  if (card) main.appendChild(card);

  const actions = el("div", { class: "actions" });
  actions.appendChild(
    actionButton(
      item.bookmarked ? ICONS.bookmarkFill : ICONS.bookmark,
      item.bookmarked ? "ブックマークを外す" : "ブックマーク",
      async () => {
        const result = await api(`./api/items/${item.id}/bookmark`, { method: "POST" });
        item.bookmarked = result.bookmarked;
        if (state.view === "bookmarks" && !item.bookmarked) {
          state.items = state.items.filter((x) => x.id !== item.id);
        }
        renderTimeline();
      },
      item.bookmarked ? "bookmarked" : ""
    )
  );
  actions.appendChild(
    actionButton(ICONS.open, "記事を開く", () => {
      if (isHttpUrl(item.link)) window.open(item.link, "_blank", "noopener,noreferrer");
    })
  );
  actions.appendChild(
    actionButton(ICONS.copy, "URLをコピー", async () => {
      if (!item.link) return;
      const ok = await copyText(item.link);
      if (ok) toast("URLをコピーしました");
      else toast("コピーできませんでした");
    })
  );
  actions.appendChild(
    actionButton(ICONS.filter, "このフィードで絞り込む", () => {
      state.feedId = item.feed_id;
      state.view = "home";
      location.hash = "#/";
      render();
      loadTimeline(true);
    })
  );
  main.appendChild(actions);
  article.appendChild(main);
  return article;
}

function renderTimeline() {
  const root = $("#timeline-view");
  clear(root);
  if (state.loading && !state.items.length) {
    root.appendChild(el("div", { class: "status-line", text: "読み込み中…" }));
    return;
  }
  if (!state.items.length) {
    const msg =
      state.view === "bookmarks"
        ? "ブックマークはまだありません"
        : state.query
          ? "一致する記事がありません"
          : "まだ記事がありません。右上または「今すぐ更新」で取得できます。";
    root.appendChild(el("div", { class: "empty", text: msg }));
    return;
  }
  for (const item of state.items) root.appendChild(renderPost(item));
  if (state.hasMore) {
    const wrap = el("div", { class: "load-more-wrap" });
    wrap.appendChild(
      el("button", {
        class: "load-more",
        type: "button",
        text: state.loading ? "読み込み中…" : "さらに表示",
        onClick: () => loadTimeline(false),
      })
    );
    root.appendChild(wrap);
  }
}

function renderSettings() {
  const root = $("#settings-view");
  clear(root);

  const addCard = el("section", { class: "settings-card" }, [
    el("h2", { text: "フィードを追加" }),
  ]);
  const urlInput = el("input", { id: "add-url", type: "url", placeholder: "https://example.com/rss", required: true });
  const nameInput = el("input", { id: "add-name", type: "text", placeholder: "任意の表示名" });
  const colorInput = el("input", { id: "add-color", type: "color", value: "#1d9bf0" });
  const addBtn = el("button", { class: "btn", type: "submit", text: "追加" });
  const form = el("form", {}, [
    el("div", { class: "form-row" }, [el("label", { text: "RSS 2.0 / Atom URL" }), urlInput]),
    el("div", { class: "form-row" }, [el("label", { text: "表示名（任意）" }), nameInput]),
    el("div", { class: "form-row" }, [el("label", { text: "アバター色" }), colorInput]),
    el("div", { class: "form-actions" }, [addBtn]),
  ]);
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    addBtn.disabled = true;
    try {
      await api("./api/feeds", {
        method: "POST",
        body: JSON.stringify({
          url: urlInput.value,
          custom_title: nameInput.value || null,
          color: colorInput.value,
        }),
      });
      toast("フィードを追加しました");
      await reloadBootstrap();
      renderSettings();
      renderFeedSidebar();
    } catch (err) {
      toast(err.message);
    } finally {
      addBtn.disabled = false;
    }
  });
  addCard.appendChild(form);
  root.appendChild(addCard);

  const manage = el("section", { class: "settings-card" }, [el("h2", { text: "フィード管理" })]);
  if (!state.feeds.length) {
    manage.appendChild(el("div", { class: "status-line", text: "登録フィードはありません" }));
  }
  for (const feed of state.feeds) {
    const nameField = el("input", { type: "text", value: feed.custom_title || feed.display_title });
    const colorField = el("input", { type: "color", value: feed.color || "#1d9bf0" });
    const enabled = el("input", { type: "checkbox" });
    enabled.checked = !!feed.enabled;
    const block = el("div", { class: "manage-feed" }, [
      el("div", { class: "manage-head" }, [
        avatar(feed.display_title, feed.color),
        el("div", { class: "grow" }, [
          el("div", { class: "feed-name", text: feed.display_title }),
          el("div", { class: "manage-url", text: feed.url }),
          el("div", {
            class: "meta",
            text: `最終取得: ${formatFetchTime(feed.last_fetched_at)}${feed.last_error ? " / エラー: " + feed.last_error : ""}`,
          }),
        ]),
      ]),
      el("div", { class: "manage-controls" }, [
        nameField,
        colorField,
        el("label", { class: "toggle" }, [enabled, "有効"]),
        el("button", {
          class: "btn secondary",
          type: "button",
          text: "保存",
          onClick: async () => {
            try {
              await api(`./api/feeds/${feed.id}`, {
                method: "PATCH",
                body: JSON.stringify({
                  custom_title: nameField.value,
                  color: colorField.value,
                  enabled: enabled.checked,
                }),
              });
              toast("保存しました");
              await reloadBootstrap();
              render();
            } catch (err) {
              toast(err.message);
            }
          },
        }),
        el("button", {
          class: "btn secondary",
          type: "button",
          text: "このフィードを更新",
          onClick: async () => {
            try {
              await api(`./api/feeds/${feed.id}/refresh`, { method: "POST" });
              toast("更新しました");
              await reloadBootstrap();
              render();
            } catch (err) {
              toast(err.message);
            }
          },
        }),
        el("button", {
          class: "btn danger",
          type: "button",
          text: "削除",
          onClick: async () => {
            if (!confirm(`「${feed.display_title}」を削除しますか？`)) return;
            try {
              await api(`./api/feeds/${feed.id}`, { method: "DELETE" });
              toast("削除しました");
              if (state.feedId === feed.id) state.feedId = null;
              await reloadBootstrap();
              render();
            } catch (err) {
              toast(err.message);
            }
          },
        }),
      ]),
    ]);
    manage.appendChild(block);
  }
  root.appendChild(manage);

  const themeSelect = el("select", { id: "theme-select" }, [
    el("option", { value: "dark", text: "ダーク" }),
    el("option", { value: "light", text: "ライト" }),
  ]);
  themeSelect.value = state.settings.theme;
  const intervalInput = el("input", {
    id: "poll-interval",
    type: "number",
    min: "60",
    max: "86400",
    value: String(state.settings.poll_interval_seconds),
  });
  const display = el("section", { class: "settings-card" }, [
    el("h2", { text: "表示と更新" }),
    el("div", { class: "form-row" }, [el("label", { text: "テーマ" }), themeSelect]),
    el("div", { class: "form-row" }, [el("label", { text: "バックグラウンド更新間隔（秒）" }), intervalInput]),
    el("div", { class: "form-actions" }, [
      el("button", {
        class: "btn",
        type: "button",
        text: "設定を保存",
        onClick: async () => {
          try {
            const saved = await api("./api/settings", {
              method: "PUT",
              body: JSON.stringify({
                theme: themeSelect.value,
                poll_interval_seconds: Number(intervalInput.value),
              }),
            });
            state.settings = saved;
            applyTheme(saved.theme);
            toast("設定を保存しました");
          } catch (err) {
            toast(err.message);
          }
        },
      }),
    ]),
  ]);
  root.appendChild(display);
}

function render() {
  state.view = currentRoute();
  setActiveNav();
  fillStaticIcons();
  renderTabs();
  renderFeedSidebar();
  const timeline = $("#timeline-view");
  const settings = $("#settings-view");
  if (state.view === "settings") {
    timeline.hidden = true;
    settings.hidden = false;
    renderSettings();
  } else {
    settings.hidden = true;
    timeline.hidden = false;
    renderTimeline();
  }
}

async function reloadBootstrap() {
  const data = await api("./api/bootstrap");
  state.feeds = data.feeds || [];
  state.settings = data.settings || state.settings;
  applyTheme(state.settings.theme);
}

async function loadTimeline(reset) {
  if (state.view === "settings") return;
  if (state.loading) return;
  state.loading = true;
  if (reset) {
    state.items = [];
    state.nextCursor = null;
    renderTimeline();
  }
  try {
    const params = new URLSearchParams();
    params.set("limit", "20");
    if (state.feedId != null) params.set("feed_id", String(state.feedId));
    if (state.query) params.set("q", state.query);
    if (state.view === "bookmarks") params.set("bookmarks", "true");
    if (!reset && state.nextCursor) params.set("cursor", state.nextCursor);
    const data = await api(`./api/timeline?${params.toString()}`);
    state.items = reset ? data.items : state.items.concat(data.items);
    state.nextCursor = data.next_cursor;
    state.hasMore = data.has_more;
  } catch (err) {
    toast(err.message);
  } finally {
    state.loading = false;
    renderTimeline();
  }
}

async function refreshAll() {
  if (state.refreshing) return;
  state.refreshing = true;
  const buttons = [$("#refresh-btn"), $("#refresh-btn-mobile")];
  buttons.forEach((btn) => {
    if (!btn) return;
    btn.disabled = true;
    const spinner = btn.querySelector(".spinner");
    const label = btn.querySelector(".cta-label");
    if (spinner) spinner.hidden = false;
    if (label) label.hidden = true;
  });
  try {
    await api("./api/refresh", { method: "POST" });
    await reloadBootstrap();
    await loadTimeline(true);
    renderFeedSidebar();
    toast("更新しました");
  } catch (err) {
    toast(err.message);
  } finally {
    state.refreshing = false;
    buttons.forEach((btn) => {
      if (!btn) return;
      btn.disabled = false;
      const spinner = btn.querySelector(".spinner");
      const label = btn.querySelector(".cta-label");
      if (spinner) spinner.hidden = true;
      if (label) label.hidden = false;
    });
  }
}

function bind() {
  $("#refresh-btn").addEventListener("click", refreshAll);
  $("#refresh-btn-mobile").addEventListener("click", refreshAll);
  $("#search-form").addEventListener("submit", (ev) => ev.preventDefault());
  let searchTimer = 0;
  $("#search-input").addEventListener("input", (ev) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.query = ev.target.value.trim();
      if (state.view === "settings") {
        location.hash = "#/";
      }
      loadTimeline(true);
    }, 200);
  });
  window.addEventListener("hashchange", async () => {
    const next = currentRoute();
    if (next !== state.view) state.feedId = null;
    render();
    if (state.view !== "settings") await loadTimeline(true);
  });
}

async function boot() {
  bind();
  fillStaticIcons();
  try {
    await reloadBootstrap();
  } catch (err) {
    toast(err.message);
  }
  render();
  if (state.view !== "settings") await loadTimeline(true);
}

boot();
