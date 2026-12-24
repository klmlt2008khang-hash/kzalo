# -*- coding: utf-8 -*-
# kZalo v5.0.0 - Two-Way Multi-Device Web Bridge + 2GB Streaming File Upload
# Supports >2 simultaneous devices viewing & sending messages/files up to 2GB on 1 Zalo account without logout.
# Zero External Dependencies | Non-Blocking Daemon Thread | Clean Socket Teardown on NVDA Exit
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import json
import time
import hmac
import socket
import secrets
import tempfile
import threading
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug

from .settings import getLocalLanIP
from .dispatcher import MAX_UPLOAD_FILE_BYTES, sanitizeFilename, formatSizeHuman


WEB_UI_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>kZalo v5.0.0 Multi-Device Bridge — Nguyễn Văn Khang (KIT Technology)</title>
<style>
:root {
  --bg: #f1f5f9;
  --card: #ffffff;
  --primary: #0068ff;
  --primary-dark: #0050c8;
  --text: #0f172a;
  --muted: #475569;
  --border: #cbd5e1;
  --self-bg: #dbeafe;
  --other-bg: #ffffff;
  --recall-bg: #fef2f2;
  --recall-border: #dc2626;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
header {
  background: linear-gradient(135deg, #0052cc, #0068ff);
  color: #fff;
  padding: 12px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  box-shadow: 0 2px 8px rgba(0,0,0,0.12);
}
header h1 {
  margin: 0;
  font-size: 1.12rem;
  font-weight: 700;
}
.status-badge {
  font-size: 0.85rem;
  background: rgba(255,255,255,0.18);
  padding: 4px 10px;
  border-radius: 999px;
}
#loginView {
  max-width: 420px;
  margin: 44px auto;
  background: var(--card);
  padding: 28px 24px;
  border-radius: 14px;
  border: 1px solid var(--border);
  box-shadow: 0 10px 25px rgba(15,23,42,0.08);
  text-align: center;
}
#loginView h2 { margin-top: 0; color: var(--primary-dark); }
input[type="password"], input[type="search"], input[type="text"], textarea, select {
  width: 100%;
  padding: 10px 12px;
  font-size: 0.98rem;
  font-family: inherit;
  border: 1px solid var(--border);
  border-radius: 8px;
}
button {
  cursor: pointer;
  background: var(--primary);
  color: #fff;
  border: none;
  padding: 9px 15px;
  font-size: 0.95rem;
  font-weight: 600;
  border-radius: 8px;
}
button:hover { background: var(--primary-dark); }
button:disabled { opacity: 0.6; cursor: not-allowed; }
button.secondary {
  background: #e2e8f0;
  color: #1e293b;
}
button.secondary:hover { background: #cbd5e1; }
#appView {
  display: none;
  max-width: 1260px;
  margin: 14px auto;
  padding: 0 12px;
}
.layout {
  display: grid;
  grid-template-columns: 300px 1fr;
  gap: 14px;
}
@media (max-width: 820px) {
  .layout { grid-template-columns: 1fr; }
}
.panel {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 12px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.panel-header {
  padding: 12px 14px;
  background: #f8fafc;
  border-bottom: 1px solid var(--border);
  font-weight: 700;
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.chat-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: 70vh;
  overflow-y: auto;
}
.chat-item {
  width: 100%;
  text-align: left;
  background: transparent;
  color: var(--text);
  border: none;
  border-bottom: 1px solid #f1f5f9;
  border-radius: 0;
  padding: 11px 14px;
  display: block;
}
.chat-item:hover, .chat-item[aria-current="true"] {
  background: #eff6ff;
}
.chat-item-title {
  font-weight: 700;
  font-size: 0.96rem;
  display: flex;
  justify-content: space-between;
}
.chat-item-sub {
  font-size: 0.84rem;
  color: var(--muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  margin-top: 3px;
}
.recall-pill {
  background: #fee2e2;
  color: #b91c1c;
  font-size: 0.75rem;
  padding: 1px 7px;
  border-radius: 999px;
  font-weight: 700;
}
.toolbar {
  padding: 10px 14px;
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.toolbar input[type="search"] {
  flex: 1;
  min-width: 170px;
}
.msg-stream {
  padding: 14px;
  height: 50vh;
  overflow-y: auto;
  background: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.bubble {
  max-width: 85%;
  padding: 10px 14px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background: var(--other-bg);
  align-self: flex-start;
  box-shadow: 0 1px 2px rgba(0,0,0,0.04);
}
.bubble.self {
  background: var(--self-bg);
  border-color: #93c5fd;
  align-self: flex-end;
}
.bubble.recalled {
  background: var(--recall-bg);
  border: 1.5px solid var(--recall-border);
}
.bubble-meta {
  font-size: 0.8rem;
  color: var(--muted);
  margin-bottom: 4px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.recalled-tag {
  background: #dc2626;
  color: #fff;
  padding: 1px 7px;
  border-radius: 4px;
  font-size: 0.74rem;
  font-weight: 700;
}
.bubble-text {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 0.98rem;
}
.composer-box {
  padding: 12px 14px;
  background: #ffffff;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.composer-target-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 0.88rem;
}
.composer-target-row input {
  flex: 1;
  min-width: 190px;
  padding: 6px 10px;
  font-size: 0.9rem;
}
.composer-input-row {
  display: flex;
  gap: 8px;
  align-items: flex-end;
}
.composer-input-row textarea {
  flex: 1;
  resize: vertical;
  min-height: 46px;
  max-height: 130px;
}
.composer-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.job-banner {
  display: none;
  padding: 8px 12px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
  font-size: 0.88rem;
}
.progress-track {
  width: 100%;
  height: 8px;
  background: #dbeafe;
  border-radius: 999px;
  overflow: hidden;
  margin-top: 5px;
}
.progress-fill {
  height: 100%;
  background: var(--primary);
  width: 0%;
  transition: width 0.25s ease;
}
.founder-footer {
  max-width: 1260px;
  margin: 18px auto 28px;
  padding: 16px 20px;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.founder-info h3 { margin: 0 0 4px 0; font-size: 1rem; color: #0f172a; }
.founder-info p { margin: 0; font-size: 0.88rem; color: var(--muted); }
.red-seal { width: 112px; height: 112px; flex-shrink: 0; }
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0,0,0,0);
}
#errorMsg { color: #dc2626; font-weight: 600; min-height: 1.4em; margin-bottom: 8px; }
</style>
</head>
<body>
<header>
  <h1>kZalo v5.0.0 — Cầu nối Multi-Device 2 Chiều &amp; Gửi Tệp 2GB</h1>
  <div>
    <span id="connStatus" class="status-badge" role="status" aria-live="polite">Đang kiểm tra phiên...</span>
    <button id="btnLogout" class="secondary" style="display:none; margin-left:8px; padding:5px 10px;" onclick="doLogout()">Đăng xuất</button>
  </div>
</header>

<div id="liveAnnouncer" class="sr-only" aria-live="polite" aria-atomic="true"></div>

<main>
  <section id="loginView" aria-labelledby="loginHeading">
    <h2 id="loginHeading">Xác thực Mã PIN Nội Bộ</h2>
    <p>Nhập mã PIN đã thiết lập trong <strong>NVDA → Cài đặt → kZalo</strong> để xem, trả lời tin nhắn hai chiều và gửi tệp lên tới 2GB từ nhiều thiết bị cùng lúc.</p>
    <form onsubmit="doLogin(event)">
      <label for="pinInput" class="sr-only">Mã PIN bảo mật</label>
      <input id="pinInput" type="password" inputmode="numeric" autocomplete="current-password" placeholder="Nhập mã PIN..." style="margin-bottom:10px;" required>
      <div id="errorMsg" role="alert"></div>
      <button type="submit" style="width:100%;">Kết nối Thiết Bị</button>
    </form>
  </section>

  <section id="appView" aria-label="Bảng điều khiển Zalo hai chiều thời gian thực">
    <div class="layout">
      <aside class="panel" aria-label="Danh sách hội thoại">
        <div class="panel-header">
          <span>Hội thoại</span>
          <button class="secondary" style="padding:4px 9px; font-size:0.82rem;" onclick="selectChat('')">Tất cả</button>
        </div>
        <div id="chatList" class="chat-list" role="navigation"></div>
      </aside>

      <section class="panel" aria-label="Luồng tin nhắn và khung soạn thảo">
        <div class="panel-header">
          <span id="activeChatHeading">Tất cả hội thoại</span>
          <span id="statsLabel" style="font-size:0.83rem; font-weight:500; color:#475569;"></span>
        </div>

        <div class="toolbar">
          <label for="searchBox" class="sr-only">Tìm kiếm tin nhắn</label>
          <input id="searchBox" type="search" placeholder="Tìm nội dung, người gửi, giờ..." oninput="refreshNow()">
          <label style="display:flex; align-items:center; gap:5px; font-size:0.9rem; cursor:pointer;">
            <input id="chkRecalled" type="checkbox" onchange="refreshNow()"> Chỉ tin thu hồi
          </label>
          <label style="display:flex; align-items:center; gap:5px; font-size:0.9rem; cursor:pointer;">
            <input id="chkSpeakLive" type="checkbox" checked> Báo tin mới (ARIA)
          </label>
        </div>

        <div id="msgStream" class="msg-stream" role="log" aria-live="off"></div>

        <div class="composer-box" role="region" aria-label="Soạn tin nhắn và gửi tệp lớn lên tới 2GB">
          <div id="jobBanner" class="job-banner" aria-live="off">
            <div id="jobText">Đang xử lý...</div>
            <div class="progress-track"><div id="jobBar" class="progress-fill"></div></div>
          </div>

          <div class="composer-target-row">
            <label for="targetChatInput"><strong>Gửi tới:</strong></label>
            <input id="targetChatInput" type="text" list="knownChatsDatalist" placeholder="Để trống = Hội thoại đang mở trên Zalo PC" aria-label="Tên hội thoại Zalo đích (để trống để gửi vào hội thoại đang mở trên máy chính)">
            <datalist id="knownChatsDatalist"></datalist>
          </div>

          <div class="composer-input-row">
            <label for="replyInput" class="sr-only">Nhập tin nhắn Zalo (Nhấn Enter để gửi nhanh, Shift+Enter để xuống dòng)</label>
            <textarea id="replyInput" rows="2" placeholder="Nhập tin nhắn... (Enter để gửi, Shift+Enter xuống dòng)" aria-label="Nhập tin nhắn Zalo. Nhấn Enter để gửi, Shift cộng Enter để xuống dòng"></textarea>
            <div class="composer-actions">
              <button type="button" id="btnSendMsg" onclick="sendMessageNow()" aria-label="Gửi tin nhắn">Gửi</button>
              <button type="button" id="btnSendFile" class="secondary" onclick="triggerFilePicker()" aria-label="Chọn tệp gửi qua Zalo tối đa 2GB, tự động cắt nhỏ nếu lớn hơn 100MB">Gửi tệp &le; 2GB</button>
              <input id="filePicker" type="file" class="sr-only" onchange="handleFileSelected(event)" tabindex="-1">
            </div>
          </div>
        </div>
      </section>
    </div>
  </section>
</main>

<footer class="founder-footer" aria-label="Thông tin nhà sáng lập và dấu bản quyền">
  <div class="founder-info">
    <h3>Sáng lập &amp; Chủ sở hữu Bản quyền: Nguyễn Văn Khang (KIT Technology)</h3>
    <p>Giải pháp trợ năng NVDA kZalo v5.0.0 — Chống thu hồi toàn diện, Nhạc chuông tùy chỉnh, Chat 2 chiều đa thiết bị &amp; Gửi tệp 2GB Auto-Split.</p>
    <p>Chứng nhận bản quyền chính chủ KIT Technology.</p>
  </div>
  <svg viewBox="0 0 200 200" class="red-seal" role="img" aria-label="Con dấu đỏ bản quyền chính thức của Nhà sáng lập Nguyễn Văn Khang - KIT Technology">
          <defs>
            <path id="sealArcTop" d="M 32,100 A 68,68 0 1,1 168,100" />
            <path id="sealArcBot" d="M 24,100 A 76,76 0 0,0 176,100" />
          </defs>
          <g transform="rotate(-6 100 100)" fill="none" stroke="#c81e1e">
            <circle cx="100" cy="100" r="92" stroke-width="4.8"/>
            <circle cx="100" cy="100" r="85" stroke-width="1.5" stroke-dasharray="5 2.5"/>
            <circle cx="100" cy="100" r="54" stroke-width="2.2"/>
            <text fill="#c81e1e" stroke="none" font-size="10.2" font-weight="800">
              <textPath href="#sealArcTop" startOffset="50%" text-anchor="middle">CHỨNG NHẬN BẢN QUYỀN • KIT TECH</textPath>
            </text>
            <text fill="#c81e1e" stroke="none" font-size="10.2" font-weight="800">
              <textPath href="#sealArcBot" startOffset="50%" text-anchor="middle">★ SÁNG LẬP: NGUYỄN VĂN KHANG ★</textPath>
            </text>
            <rect x="38" y="81" width="124" height="38" rx="5" fill="#fff5f5" stroke="#c81e1e" stroke-width="2.3"/>
            <text x="100" y="97" fill="#c81e1e" stroke="none" font-size="11.2" font-weight="900" text-anchor="middle">BẢN QUYỀN ĐỎ</text>
            <text x="100" y="111" fill="#c81e1e" stroke="none" font-size="8.8" font-weight="800" text-anchor="middle">KZALO v5.0 SEAL</text>
          </g>
        </svg>
</footer>

<script>
let currentSeq = -1;
let currentChat = "";
let pollAbort = null;
let lastRenderedTopUid = 0;
let lastAnnouncedJobMilestone = "";

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s || "";
  return d.innerHTML;
}

function announceScreenReader(msg) {
  const el = document.getElementById("liveAnnouncer");
  if (el) el.textContent = msg;
}

// Enter to send, Shift+Enter for newline (IME-safe for Vietnamese Telex/VNI!)
document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("replyInput");
  if (box) {
    box.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        sendMessageNow();
      }
    });
  }
});

async function doLogin(e) {
  e.preventDefault();
  const pin = document.getElementById("pinInput").value.trim();
  const errEl = document.getElementById("errorMsg");
  errEl.textContent = "";
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({pin})
    });
    const data = await r.json();
    if (!r.ok || !data.ok) {
      errEl.textContent = data.error || "Mã PIN không chính xác.";
      return;
    }
    document.getElementById("pinInput").value = "";
    enterApp();
  } catch (err) {
    errEl.textContent = "Không thể kết nối tới máy chủ kZalo.";
  }
}

async function doLogout() {
  if (pollAbort) pollAbort.abort();
  try { await fetch("/api/logout", {method: "POST"}); } catch (_) {}
  document.getElementById("appView").style.display = "none";
  document.getElementById("btnLogout").style.display = "none";
  document.getElementById("loginView").style.display = "block";
  document.getElementById("connStatus").textContent = "Đã đăng xuất";
}

function selectChat(chatName) {
  currentChat = chatName || "";
  document.getElementById("activeChatHeading").textContent = currentChat ? ("Hội thoại: " + currentChat) : "Tất cả hội thoại";
  document.getElementById("targetChatInput").value = currentChat;
  refreshNow();
}

async function sendMessageNow() {
  const replyEl = document.getElementById("replyInput");
  const btn = document.getElementById("btnSendMsg");
  const text = (replyEl.value || "").trim();
  if (!text) {
    replyEl.focus();
    return;
  }
  const targetChat = (document.getElementById("targetChatInput").value || currentChat || "").trim();
  btn.disabled = true;
  try {
    const r = await fetch("/api/send", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({chat: targetChat, text: text})
    });
    const data = await r.json();
    if (!r.ok || !data.ok) {
      announceScreenReader("Lỗi gửi tin nhắn: " + (data.error || "Không xác định"));
      alert(data.error || "Không thể gửi tin nhắn.");
    } else {
      replyEl.value = "";
      announceScreenReader("Đã đưa tin nhắn vào hàng đợi gửi Zalo.");
    }
  } catch (err) {
    announceScreenReader("Lỗi kết nối khi gửi tin nhắn.");
  } finally {
    btn.disabled = false;
    // Keep focus strictly inside the composer input for NVDA / TalkBack / VoiceOver!
    replyEl.focus();
  }
}

function triggerFilePicker() {
  const fp = document.getElementById("filePicker");
  fp.value = "";
  fp.click();
}

function handleFileSelected(e) {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  const maxBytes = 2 * 1024 * 1024 * 1024;
  if (file.size > maxBytes) {
    const msg = "Tệp vượt quá giới hạn tối đa 2GB của kZalo.";
    announceScreenReader(msg);
    alert(msg);
    return;
  }
  const targetChat = (document.getElementById("targetChatInput").value || currentChat || "").trim();
  const banner = document.getElementById("jobBanner");
  const jobText = document.getElementById("jobText");
  const jobBar = document.getElementById("jobBar");
  const btnFile = document.getElementById("btnSendFile");

  banner.style.display = "block";
  btnFile.disabled = true;
  const isLarge = file.size > 100 * 1024 * 1024;
  const modeNote = isLarge ? " (Sẽ tự động chia nhỏ 95MB/phần + tệp ghép .bat)" : " (Gửi trực tiếp)";
  announceScreenReader("Bắt đầu tải tệp " + file.name + modeNote);

  const xhr = new XMLHttpRequest();
  const url = "/api/upload?filename=" + encodeURIComponent(file.name) + "&chat=" + encodeURIComponent(targetChat);
  xhr.open("POST", url, true);
  xhr.setRequestHeader("Content-Type", "application/octet-stream");

  let lastUploadBucket = -1;
  xhr.upload.onprogress = (ev) => {
    if (ev.lengthComputable) {
      const pct = Math.round((ev.loaded * 100) / Math.max(1, ev.total));
      jobBar.style.width = pct + "%";
      jobText.textContent = "Đang truyền tệp lên máy chính: " + file.name + " (" + pct + "%)" + modeNote;
      const bucket = Math.floor(pct / 25);
      if (bucket > lastUploadBucket && pct < 100) {
        lastUploadBucket = bucket;
        announceScreenReader("Đang tải tệp lên máy chính: " + (bucket * 25) + " phần trăm.");
      }
    }
  };

  xhr.onload = () => {
    btnFile.disabled = false;
    try {
      const res = JSON.parse(xhr.responseText || "{}");
      if (xhr.status >= 200 && xhr.status < 300 && res.ok) {
        jobText.textContent = res.detail || ("Đã nhận tệp " + file.name + ", đang xử lý gửi vào Zalo PC...");
        announceScreenReader("Đã truyền xong tệp lên máy chính. kZalo đang tự động gửi vào Zalo.");
      } else {
        jobText.textContent = "Lỗi: " + (res.error || ("HTTP " + xhr.status));
        announceScreenReader("Lỗi tải tệp: " + (res.error || ""));
      }
    } catch (_) {
      jobText.textContent = "Lỗi phản hồi máy chủ.";
    }
    document.getElementById("replyInput").focus();
  };

  xhr.onerror = () => {
    btnFile.disabled = false;
    jobText.textContent = "Mất kết nối trong khi truyền tệp.";
    announceScreenReader("Mất kết nối trong khi truyền tệp.");
  };

  xhr.send(file);
}

function renderJobs(jobs) {
  if (!jobs || jobs.length === 0) return;
  const latest = jobs[0];
  if (!latest) return;
  const ageSec = (Date.now() / 1000) - (latest.updatedAt || 0);
  const banner = document.getElementById("jobBanner");
  const jobText = document.getElementById("jobText");
  const jobBar = document.getElementById("jobBar");

  if (latest.status === "queued" || latest.status === "splitting" || latest.status === "sending" || ageSec < 12) {
    banner.style.display = "block";
    jobText.textContent = latest.detail || latest.label;
    jobBar.style.width = (latest.percent || 0) + "%";

    const milestoneKey = latest.jobId + ":" + latest.status + ":" + Math.floor((latest.percent || 0) / 25);
    if (milestoneKey !== lastAnnouncedJobMilestone && latest.type === "file") {
      lastAnnouncedJobMilestone = milestoneKey;
      announceScreenReader(latest.detail || "");
    }
  } else {
    banner.style.display = "none";
  }
}

function renderData(payload, isRealtimePush) {
  currentSeq = payload.seq || 0;
  document.getElementById("statsLabel").textContent =
    "Đang lưu: " + (payload.totalMessages || 0) + " tin | Thu hồi: " + (payload.totalRecalled || 0) + " tin";

  const chatListEl = document.getElementById("chatList");
  const datalistEl = document.getElementById("knownChatsDatalist");
  const chats = payload.conversations || [];
  let chatHtml = "";
  let optionsHtml = "";
  for (const c of chats) {
    const active = (currentChat && c.chat.toLowerCase() === currentChat.toLowerCase());
    const recBadge = c.recalledCount > 0 ? `<span class="recall-pill">${c.recalledCount} thu hồi</span>` : "";
    chatHtml += `<button type="button" class="chat-item" aria-current="${active ? 'true' : 'false'}" onclick="selectChat(${JSON.stringify(c.chat).replace(/"/g, '&quot;')})">
      <div class="chat-item-title"><span>${esc(c.chat)}</span>${recBadge}</div>
      <div class="chat-item-sub">${esc(c.lastSender ? (c.lastSender + ": " + c.lastMessage) : c.lastMessage)}</div>
    </button>`;
    optionsHtml += `<option value="${esc(c.chat)}"></option>`;
  }
  chatListEl.innerHTML = chatHtml || `<div style="padding:14px; color:#64748b;">Chưa có hội thoại nào được ghi nhận.</div>`;
  if (datalistEl) datalistEl.innerHTML = optionsHtml;

  const streamEl = document.getElementById("msgStream");
  const items = (payload.messages || []).slice().reverse();
  let msgHtml = "";
  for (const m of items) {
    const cls = ["bubble"];
    if (m.senderSide === "self") cls.push("self");
    if (m.recalled) cls.push("recalled");
    const recTag = m.recalled ? `<span class="recalled-tag">ĐÃ THU HỒI — NỘI DUNG GỐC</span>` : "";
    const sender = m.sender || (m.senderSide === "self" ? "Bạn" : (m.chat || "Đối phương"));
    const chatInfo = (!currentChat && m.chat && m.chat.toLowerCase() !== sender.toLowerCase()) ? ` • ${esc(m.chat)}` : "";
    const timeStr = m.msgTime || m.timestamp || "";
    msgHtml += `<article class="${cls.join(' ')}">
      <div class="bubble-meta">${recTag}<strong>${esc(sender)}</strong><span>${esc(timeStr)}${chatInfo}</span></div>
      <div class="bubble-text">${esc(m.text)}</div>
    </article>`;
  }
  streamEl.innerHTML = msgHtml || `<div style="padding:18px; text-align:center; color:#64748b;">Không có tin nhắn phù hợp bộ lọc hiện tại.</div>`;
  streamEl.scrollTop = streamEl.scrollHeight;

  renderJobs(payload.jobs || []);

  if (items.length > 0) {
    const newest = items[items.length - 1];
    if (isRealtimePush && newest.uid !== lastRenderedTopUid && document.getElementById("chkSpeakLive").checked) {
      const prefix = newest.recalled ? "Phát hiện tin thu hồi từ " : "Tin nhắn mới từ ";
      announceScreenReader(prefix + (newest.sender || newest.chat) + ": " + newest.text);
    }
    lastRenderedTopUid = newest.uid;
  }
}

async function refreshNow() {
  if (pollAbort) pollAbort.abort();
  currentSeq = -1;
  pollLoop();
}

async function pollLoop() {
  if (pollAbort) pollAbort.abort();
  const ctrl = new AbortController();
  pollAbort = ctrl;

  while (!ctrl.signal.aborted) {
    const q = encodeURIComponent(document.getElementById("searchBox").value.trim());
    const recOnly = document.getElementById("chkRecalled").checked ? "1" : "0";
    const chatParam = encodeURIComponent(currentChat);
    const waitMs = currentSeq < 0 ? 0 : 12000;
    const url = `/api/poll?seq=${currentSeq}&wait=${waitMs}&chat=${chatParam}&recalled=${recOnly}&q=${q}`;
    try {
      const r = await fetch(url, {signal: ctrl.signal, cache: "no-store"});
      if (r.status === 401) {
        document.getElementById("appView").style.display = "none";
        document.getElementById("btnLogout").style.display = "none";
        document.getElementById("loginView").style.display = "block";
        document.getElementById("connStatus").textContent = "Yêu cầu mã PIN";
        return;
      }
      if (!r.ok) throw new Error("HTTP " + r.status);
      const data = await r.json();
      document.getElementById("connStatus").textContent = "Đồng bộ 2 chiều trực tiếp";
      if (data.changed || currentSeq < 0) {
        renderData(data, currentSeq >= 0);
      }
    } catch (err) {
      if (ctrl.signal.aborted) return;
      document.getElementById("connStatus").textContent = "Đang kết nối lại...";
      await new Promise(res => setTimeout(res, 2000));
    }
  }
}

async function enterApp() {
  document.getElementById("loginView").style.display = "none";
  document.getElementById("appView").style.display = "block";
  document.getElementById("btnLogout").style.display = "inline-block";
  currentSeq = -1;
  pollLoop();
  document.getElementById("replyInput").focus();
}

(async function checkInitialSession() {
  try {
    const r = await fetch("/api/poll?seq=-1&wait=0", {cache: "no-store"});
    if (r.ok) {
      const data = await r.json();
      document.getElementById("loginView").style.display = "none";
      document.getElementById("appView").style.display = "block";
      document.getElementById("btnLogout").style.display = "inline-block";
      document.getElementById("connStatus").textContent = "Đồng bộ 2 chiều trực tiếp";
      renderData(data, false);
      pollLoop();
    } else {
      document.getElementById("connStatus").textContent = "Chờ nhập mã PIN";
    }
  } catch (_) {
    document.getElementById("connStatus").textContent = "Mất kết nối";
  }
})();
</script>
</body>
</html>
"""


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
	allow_reuse_address = True
	daemon_threads = True

	def server_bind(self):
		try:
			self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
		except Exception:
			pass
		super().server_bind()


class _BridgeRequestHandler(BaseHTTPRequestHandler):
	protocol_version = "HTTP/1.1"

	def log_message(self, format, *args):
		return

	@property
	def bridge(self):
		return self.server.kzalo_bridge

	def _sendJson(self, statusCode, payload, extraHeaders=None):
		raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
		self.send_response(statusCode)
		self.send_header("Content-Type", "application/json; charset=utf-8")
		self.send_header("Content-Length", str(len(raw)))
		self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
		self.send_header("X-Content-Type-Options", "nosniff")
		if extraHeaders:
			for k, v in extraHeaders.items():
				self.send_header(k, v)
		self.end_headers()
		self.wfile.write(raw)

	def _sendHtml(self, statusCode, htmlStr):
		raw = htmlStr.encode("utf-8")
		self.send_response(statusCode)
		self.send_header("Content-Type", "text/html; charset=utf-8")
		self.send_header("Content-Length", str(len(raw)))
		self.send_header("Cache-Control", "no-cache")
		self.send_header("X-Frame-Options", "SAMEORIGIN")
		self.send_header("X-Content-Type-Options", "nosniff")
		self.end_headers()
		self.wfile.write(raw)

	def _getSessionToken(self):
		authHeader = self.headers.get("Authorization", "")
		if authHeader.lower().startswith("bearer "):
			return authHeader[7:].strip()
		rawCookie = self.headers.get("Cookie", "")
		if rawCookie:
			try:
				c = cookies.SimpleCookie()
				c.load(rawCookie)
				if "kzalo_session" in c:
					return c["kzalo_session"].value
			except Exception:
				pass
		return ""

	def _isAuthenticated(self):
		token = self._getSessionToken()
		return self.bridge.validateSession(token)

	def _drainSmallBody(self, maxBytes=65536):
		"""Drains small residual request body if rejected early so keep-alive connection stays clean."""
		try:
			rem = int(self.headers.get("Content-Length", "0") or "0")
			if 0 < rem <= maxBytes:
				self.rfile.read(rem)
		except Exception:
			pass

	def do_GET(self):
		try:
			parsed = urllib.parse.urlparse(self.path)
			route = parsed.path

			if route in ("/", "/index.html"):
				self._sendHtml(200, WEB_UI_HTML)
				return

			if route == "/api/health":
				self._sendJson(200, {
					"ok": True,
					"service": "kZalo Multi-Device Bridge",
					"version": "5.0.0",
					"founder": "Nguyễn Văn Khang (KIT Technology)",
				})
				return

			if route == "/api/poll":
				if not self._isAuthenticated():
					self._sendJson(401, {"ok": False, "error": "Unauthorized"})
					return

				qs = urllib.parse.parse_qs(parsed.query)
				try:
					clientSeq = int((qs.get("seq") or ["-1"])[0])
				except ValueError:
					clientSeq = -1
				try:
					waitMs = max(0, min(15000, int((qs.get("wait") or ["0"])[0])))
				except ValueError:
					waitMs = 0
				chatFilter = (qs.get("chat") or [""])[0].strip()
				recalledOnly = (qs.get("recalled") or ["0"])[0] == "1"
				searchQuery = (qs.get("q") or [""])[0].strip().lower()

				changed, serverSeq = self.bridge.waitForChange(clientSeq, timeoutSec=waitMs / 1000.0)
				if not changed and clientSeq >= 0:
					self._sendJson(200, {"ok": True, "changed": False, "seq": serverSeq})
					return

				payload = self.bridge.buildSnapshotPayload(
					chatFilter=chatFilter,
					recalledOnly=recalledOnly,
					searchQuery=searchQuery,
					seq=serverSeq,
				)
				self._sendJson(200, payload)
				return

			self._sendJson(404, {"ok": False, "error": "Not found"})
		except (BrokenPipeError, ConnectionResetError, socket.timeout):
			pass
		except Exception as e:
			log.debugWarning(f"kZalo WebBridge GET error: {e}")

	def do_POST(self):
		try:
			parsed = urllib.parse.urlparse(self.path)
			route = parsed.path
			clientIp = self.client_address[0] if self.client_address else "unknown"

			# 1. STREAMING LARGE FILE UPLOAD UP TO 2GB (Zero RAM buffering!)
			if route == "/api/upload":
				if not self._isAuthenticated():
					self.close_connection = True
					self._sendJson(401, {"ok": False, "error": "Phiên đăng nhập hết hạn. Vui lòng nhập lại mã PIN."})
					return

				allowedSend, retrySec = self.bridge.checkActionRateLimit(clientIp, bucket="upload", maxCount=6, windowSec=30.0)
				if not allowedSend:
					self.close_connection = True
					self._sendJson(429, {"ok": False, "error": f"Thao tác gửi tệp quá nhanh. Vui lòng đợi {retrySec} giây."})
					return

				try:
					contentLen = int(self.headers.get("Content-Length", "0") or "0")
				except ValueError:
					contentLen = 0

				if contentLen <= 0:
					self._sendJson(400, {"ok": False, "error": "Tệp tải lên rỗng hoặc thiếu Content-Length."})
					return
				if contentLen > MAX_UPLOAD_FILE_BYTES:
					self.close_connection = True
					self._sendJson(413, {"ok": False, "error": f"Dung lượng tệp ({formatSizeHuman(contentLen)}) vượt quá giới hạn tối đa 2GB."})
					return

				qs = urllib.parse.parse_qs(parsed.query)
				rawName = (qs.get("filename") or [self.headers.get("X-File-Name", "tep_gui_zalo.bin")])[0]
				safeName = sanitizeFilename(rawName)
				targetChat = (qs.get("chat") or [""])[0].strip()

				tmpFd, tmpPath = tempfile.mkstemp(prefix="kzalo_web_up_", suffix="_" + safeName)
				bytesWritten = 0
				try:
					with os.fdopen(tmpFd, "wb") as outF:
						remaining = contentLen
						while remaining > 0:
							if not self.bridge.isRunning:
								raise InterruptedError("Máy chủ Cầu nối đã dừng.")
							chunkSize = min(1024 * 1024, remaining)  # 1 MB streaming chunks
							chunk = self.rfile.read(chunkSize)
							if not chunk:
								break
							outF.write(chunk)
							bytesWritten += len(chunk)
							remaining -= len(chunk)

					if bytesWritten != contentLen:
						raise IOError("Luồng tải tệp bị ngắt giữa chừng.")

					if self.bridge.dispatcher is None:
						raise RuntimeError("Bộ điều phối gửi tệp chưa sẵn sàng.")

					jobRec = self.bridge.dispatcher.enqueueFileTransfer(
						filePath=tmpPath,
						originalFilename=safeName,
						targetChat=targetChat,
						sourceDevice=clientIp,
						cleanupSourceAfter=True,
					)
					self._sendJson(200, {
						"ok": True,
						"jobId": jobRec["jobId"],
						"detail": jobRec["detail"],
						"size": bytesWritten,
					})
					return
				except Exception as upErr:
					try:
						if os.path.isfile(tmpPath):
							os.remove(tmpPath)
					except Exception:
						pass
					self.close_connection = True
					self._sendJson(500, {"ok": False, "error": str(upErr)})
					return

			# 2. JSON ENDPOINTS (/api/login, /api/logout, /api/send)
			length = max(0, min(65536, int(self.headers.get("Content-Length", "0") or "0")))
			bodyBytes = self.rfile.read(length) if length > 0 else b"{}"
			try:
				data = json.loads(bodyBytes.decode("utf-8", errors="replace"))
			except Exception:
				data = {}

			if route == "/api/login":
				allowed, retrySec = self.bridge.checkLoginRateLimit(clientIp)
				if not allowed:
					self._sendJson(429, {
						"ok": False,
						"error": f"Nhập sai quá nhiều lần. Vui lòng thử lại sau {retrySec} giây."
					})
					return

				submittedPin = str(data.get("pin", "") or "").strip()
				token = self.bridge.authenticatePin(submittedPin, clientIp)
				if not token:
					self._sendJson(403, {"ok": False, "error": "Mã PIN không chính xác."})
					return

				cookieHeader = f"kzalo_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400"
				self._sendJson(200, {"ok": True, "token": token}, extraHeaders={"Set-Cookie": cookieHeader})
				return

			if route == "/api/logout":
				token = self._getSessionToken()
				self.bridge.revokeSession(token)
				cookieHeader = "kzalo_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
				self._sendJson(200, {"ok": True}, extraHeaders={"Set-Cookie": cookieHeader})
				return

			if route == "/api/send":
				if not self._isAuthenticated():
					self._sendJson(401, {"ok": False, "error": "Phiên đăng nhập không hợp lệ. Vui lòng nhập mã PIN."})
					return

				allowedMsg, retrySec = self.bridge.checkActionRateLimit(clientIp, bucket="send", maxCount=20, windowSec=10.0)
				if not allowedMsg:
					self._sendJson(429, {"ok": False, "error": f"Gửi tin quá nhanh. Vui lòng thử lại sau {retrySec} giây."})
					return

				if self.bridge.dispatcher is None:
					self._sendJson(503, {"ok": False, "error": "Hàng đợi gửi tin nhắn chưa sẵn sàng."})
					return

				targetChat = str(data.get("chat", "") or "").strip()
				text = str(data.get("text", "") or "").strip()
				if not text:
					self._sendJson(400, {"ok": False, "error": "Nội dung tin nhắn trống."})
					return
				if len(text) > 4000:
					self._sendJson(400, {"ok": False, "error": "Tin nhắn vượt quá 4000 ký tự."})
					return

				jobRec = self.bridge.dispatcher.enqueueTextMessage(
					targetChat=targetChat,
					text=text,
					sourceDevice=clientIp,
				)
				self._sendJson(200, {
					"ok": True,
					"jobId": jobRec["jobId"],
					"status": jobRec["status"],
				})
				return

			self._sendJson(404, {"ok": False, "error": "Not found"})
		except (BrokenPipeError, ConnectionResetError, socket.timeout):
			pass
		except Exception as e:
			log.debugWarning(f"kZalo WebBridge POST error: {e}")


class KZaloWebBridge:
	"""
	Lifecycle manager for kZalo's Two-Way Multi-Device HTTP Bridge & 2GB File Uploader.
	"""

	def __init__(self, vault, dispatcher=None):
		self.vault = vault
		self.dispatcher = dispatcher
		self._lock = threading.RLock()
		self._cond = threading.Condition(self._lock)
		self._server = None
		self._thread = None
		self._running = False
		self._port = 8765
		self._pin = "1234"
		self._sessions = {}         # token -> expiryEpoch
		self._failedAttempts = {}   # ip -> [timestamps]
		self._actionRates = {}      # (bucket, ip) -> [timestamps]
		self._seq = 1
		self.vault.registerListener(self._onVaultUpdated)
		if self.dispatcher is not None:
			self.dispatcher.registerProgressListener(self._onJobProgress)

	def setDispatcher(self, dispatcher):
		with self._lock:
			if self.dispatcher is not None:
				try:
					self.dispatcher.unregisterProgressListener(self._onJobProgress)
				except Exception:
					pass
			self.dispatcher = dispatcher
			if self.dispatcher is not None:
				self.dispatcher.registerProgressListener(self._onJobProgress)

	@property
	def isRunning(self):
		with self._lock:
			return self._running and self._server is not None

	@property
	def port(self):
		with self._lock:
			return self._port

	def getAccessUrl(self):
		ip = getLocalLanIP()
		with self._lock:
			return f"http://{ip}:{self._port}"

	def _onVaultUpdated(self, eventType, entry):
		with self._cond:
			self._seq += 1
			self._cond.notify_all()

	def _onJobProgress(self, jobSnap):
		with self._cond:
			self._seq += 1
			self._cond.notify_all()

	def waitForChange(self, clientSeq, timeoutSec=12.0):
		with self._cond:
			if not self._running:
				return False, self._seq
			if clientSeq < 0 or self._seq != clientSeq:
				return True, self._seq
			if timeoutSec > 0:
				self._cond.wait(timeout=timeoutSec)
			return (self._seq != clientSeq), self._seq

	def checkLoginRateLimit(self, ip):
		now = time.monotonic()
		with self._lock:
			hist = [t for t in self._failedAttempts.get(ip, []) if now - t < 60.0]
			self._failedAttempts[ip] = hist
			if len(hist) >= 5:
				retryAfter = max(1, int(60.0 - (now - hist[0])))
				return False, retryAfter
			return True, 0

	def checkActionRateLimit(self, ip, bucket="send", maxCount=20, windowSec=10.0):
		now = time.monotonic()
		key = (bucket, ip)
		with self._lock:
			hist = [t for t in self._actionRates.get(key, []) if now - t < windowSec]
			if len(hist) >= maxCount:
				retryAfter = max(1, int(windowSec - (now - hist[0])))
				self._actionRates[key] = hist
				return False, retryAfter
			hist.append(now)
			self._actionRates[key] = hist
			return True, 0

	def authenticatePin(self, submittedPin, ip):
		with self._lock:
			expected = self._pin
		if expected and submittedPin and hmac.compare_digest(submittedPin.encode("utf-8"), expected.encode("utf-8")):
			token = secrets.token_hex(24)
			with self._lock:
				self._failedAttempts.pop(ip, None)
				now = time.time()
				self._sessions = {k: exp for k, exp in self._sessions.items() if exp > now}
				self._sessions[token] = now + 86400.0
			return token

		with self._lock:
			self._failedAttempts.setdefault(ip, []).append(time.monotonic())
		return ""

	def validateSession(self, token):
		if not token:
			return False
		now = time.time()
		with self._lock:
			exp = self._sessions.get(token)
			if exp and exp > now:
				return True
			if exp:
				self._sessions.pop(token, None)
		return False

	def revokeSession(self, token):
		if not token:
			return
		with self._lock:
			self._sessions.pop(token, None)

	def buildSnapshotPayload(self, chatFilter="", recalledOnly=False, searchQuery="", seq=0):
		if recalledOnly:
			items = self.vault.getRecentRecalled(200, chatTitle=chatFilter)
		else:
			items = self.vault.getRecentMessages(250, chatTitle=chatFilter)

		if searchQuery:
			items = [
				it for it in items
				if searchQuery in (it.get("text", "") or "").lower()
				or searchQuery in (it.get("chat", "") or "").lower()
				or searchQuery in (it.get("sender", "") or "").lower()
				or searchQuery in (it.get("msgTime", "") or "").lower()
			]

		cleanItems = []
		for it in items:
			cleanItems.append({
				"uid": it.get("uid", 0),
				"chat": it.get("chat", ""),
				"sender": it.get("sender", ""),
				"senderSide": it.get("senderSide", "unknown"),
				"msgTime": it.get("msgTime", ""),
				"dateGroup": it.get("dateGroup", ""),
				"timestamp": it.get("timestamp", ""),
				"text": it.get("text", ""),
				"recalled": bool(it.get("recalled", False)),
			})

		recentJobs = self.dispatcher.getRecentJobs(8) if self.dispatcher is not None else []

		return {
			"ok": True,
			"changed": True,
			"seq": seq,
			"totalMessages": len(self.vault.messages),
			"totalRecalled": len(self.vault.recalledHistory),
			"conversations": self.vault.getConversationSummaries()[:50],
			"messages": cleanItems,
			"jobs": recentJobs,
		}

	def startOrUpdate(self, port=8765, pin="1234", bindHost="0.0.0.0"):
		port = max(1024, min(65535, int(port)))
		pin = str(pin or "1234").strip() or "1234"

		with self._lock:
			if self._running and self._server is not None and self._port == port:
				if self._pin != pin:
					self._pin = pin
					self._sessions.clear()
				return True

		self.stop()

		try:
			srv = ReusableThreadingHTTPServer((bindHost, port), _BridgeRequestHandler)
			srv.kzalo_bridge = self
			with self._lock:
				self._server = srv
				self._port = port
				self._pin = pin
				self._sessions.clear()
				self._running = True
				self._seq += 1

			t = threading.Thread(
				target=self._serveLoop,
				args=(srv,),
				name=f"kZaloWebBridge-{port}",
				daemon=True
			)
			self._thread = t
			t.start()
			log.info(f"kZalo WebBridge started at http://{getLocalLanIP()}:{port}")
			return True
		except Exception as e:
			log.debugWarning(f"kZalo WebBridge failed to bind port {port}: {e}")
			with self._lock:
				self._server = None
				self._running = False
			return False

	def _serveLoop(self, srv):
		try:
			srv.serve_forever(poll_interval=0.25)
		except Exception as e:
			log.debugWarning(f"kZalo WebBridge serve_forever exited: {e}")
		finally:
			try:
				srv.server_close()
			except Exception:
				pass

	def stop(self):
		with self._cond:
			self._running = False
			srv = self._server
			self._server = None
			worker = self._thread
			self._thread = None
			self._sessions.clear()
			self._cond.notify_all()

		if srv is not None:
			try:
				srv.shutdown()
			except Exception:
				pass
			try:
				srv.server_close()
			except Exception:
				pass

		if worker is not None and worker.is_alive() and worker is not threading.current_thread():
			try:
				worker.join(timeout=1.5)
			except Exception:
				pass

	def close(self):
		self.stop()
		try:
			self.vault.unregisterListener(self._onVaultUpdated)
		except Exception:
			pass
		if self.dispatcher is not None:
			try:
				self.dispatcher.unregisterProgressListener(self._onJobProgress)
			except Exception:
				pass
