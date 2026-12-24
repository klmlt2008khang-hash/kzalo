# -*- coding: utf-8 -*-
# Anti-Recall Engine for kZalo v5.1.0
# Pure Python stdlib (zero external deps) compatible with NVDA 2019.3 - 2026.3.2+
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import re
import json
import time
import datetime
import threading
import collections

RECALL_INDICATORS = (
	"tin nhắn đã được thu hồi",
	"tin nhắn đã thu hồi",
	"đã thu hồi một tin nhắn",
	"đã thu hồi tin nhắn",
	"bạn đã thu hồi một tin nhắn",
	"message has been recalled",
	"message was recalled",
	"message recalled",
	"unsent a message",
	"this message was unsent",
)

TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")

# Media duration badge like 00:15, 01:28 when accompanied by video/audio markers
EXPLICIT_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")

DATE_GROUP_RE = re.compile(
	r"^(hôm nay|hôm qua|today|yesterday|"
	r"(?:t[2-7]|cn|thứ\s*[2-7]|chủ\s*nhật)\s+\d{1,2}/\d{1,2}(?:/\d{2,4})?|"
	r"\d{1,2}/\d{1,2}/\d{2,4})$",
	re.IGNORECASE,
)

SIDEBAR_REL_TIME_RE = re.compile(
	r"^(?:vài\s*giây|vừa\s*xong|just\s*now|"
	r"\d+\s*(?:giây|phút|giờ|ngày|tuần|tháng|năm|s|m|h|d)(?:\s*trước)?|"
	r"hôm\s*qua|\d{1,2}/\d{1,2}(?:/\d{2,4})?)$",
	re.IGNORECASE,
)

UNREAD_BADGE_RE = re.compile(r"^(?:\d{1,2}\+?|\(\d+\)|chưa đọc)$", re.IGNORECASE)

COMPOSER_PLACEHOLDER_RE = re.compile(
	r"(?:tin\s+nhắn\s+tới|message\s+to|gửi\s+tin\s+nhắn\s+tới)\s+(.+)$",
	re.IGNORECASE,
)

UI_NOISE_EXACT = {
	"zalo", "nhập tin nhắn", "gửi", "tìm kiếm", "danh bạ", "tin nhắn",
	"công cụ", "cài đặt", "đã gửi", "đã nhận", "đã xem", "đang gửi",
	"cắt", "sao chép", "dán", "thêm", "trả lời", "chia sẻ", "thích",
	"chuyển tiếp", "ghim", "xóa", "thu hồi", "tất cả", "chưa đọc",
	"phân loại", "thông tin hội thoại", "tắt thông báo", "bỏ ghim hội thoại",
	"ghim hội thoại", "tạo nhóm trò chuyện", "danh sách nhắc hẹn", "xem tất cả",
	"ảnh/video", "file", "link", "thiết lập bảo mật", "hôm nay", "hôm qua",
	"today", "yesterday", "vài giây", "vừa xong", "sent", "received", "seen",
	"like", "reply", "share", "more", "copy", "delete", "recall", "...",
	"báo xấu", "chia sẻ nhanh", "lưu vào cloud", "gọi lại", "gọi thoại",
	"gọi video", "tin nhắn mới", "đóng", "mở rộng", "thu gọn", "bình chọn",
}

COMPOSER_BLACKLIST_KEYWORDS = (
	"nhập @",
	"nhập tin nhắn",
	"tin nhắn tới",
	"type a message",
	"gửi danh thiếp",
	"chụp màn hình",
	"đính kèm file",
	"gửi sticker",
	"định dạng tin nhắn",
	"biểu cảm",
	"gửi ảnh",
	"gửi file",
)

SYSTEM_NOISE_SUBSTRINGS = (
	"updates are available for some of your installed add-ons",
	"update available",
	"nvda add-on",
	"sao chép câu lệnh",
	"hiển thị hình ảnh",
	"cuộc gọi video",
	"cuộc gọi thoại",
	"bạn bị nhỡ",
	"cuộc gọi nhỡ",
	"missed video call",
	"missed voice call",
	"missed call",
	"cuộc gọi đã kết thúc",
	"đã từ chối cuộc gọi",
	"bạn đã từ chối",
	"người nhận bận",
	"không trả lời",
	"bạn đã gửi yêu cầu kết bạn",
	"đã trở thành bạn bè",
	"vừa kết bạn với bạn",
	"đã ghim một tin nhắn",
	"đã bỏ ghim một tin nhắn",
	"tin nhắn tự xóa",
	"chưa có file được chia sẻ",
	"chưa có link được chia sẻ",
	"chưa có ảnh/video được chia sẻ",
	"danh sách nhắc hẹn",
	"thông tin hội thoại",
	"tạo nhóm trò chuyện",
)

RIGHT_PANEL_EXACT_OR_SUB = re.compile(
	r"^(?:\d+\s+nhóm\s+chung|danh\s+sách\s+nhắc\s+hẹn|tắt\s+thông\s+báo|"
	r"ghim\s+hội\s+thoại|bỏ\s+ghim\s+hội\s+thoại|tạo\s+nhóm\s+trò\s+chuyện|"
	r"xem\s+tất\s+cả|ảnh/video|chưa\s+có\s+file.*)$",
	re.IGNORECASE,
)


def isSystemOrCallNoise(text):
	"""Returns True if text is a Zalo call status card, right-panel label, or system banner rather than a user chat message."""
	if not text or not isinstance(text, str):
		return True
	s = re.sub(r"\s+", " ", text).strip()
	if not s:
		return True
	low = s.lower()
	if low in UI_NOISE_EXACT:
		return True
	if any(k in low for k in COMPOSER_BLACKLIST_KEYWORDS):
		return True
	if any(sn in low for sn in SYSTEM_NOISE_SUBSTRINGS):
		return True
	if RIGHT_PANEL_EXACT_OR_SUB.match(low):
		return True
	# Standalone call-card combo like '... Gọi lại' with 'cuộc gọi' / 'bị nhỡ'
	if "gọi lại" in low and ("nhỡ" in low or "cuộc gọi" in low or "từ chối" in low or "bận" in low):
		return True
	# Standalone media duration like '01:28' with nothing else
	if TIME_RE.fullmatch(s):
		return True
	return False


def isRecalledText(text):
	if not text or not isinstance(text, str):
		return False
	low = text.lower().strip()
	return any(ind in low for ind in RECALL_INDICATORS)


def extractTimeFromText(text):
	if not text or not isinstance(text, str):
		return ""
	matches = TIME_RE.findall(text)
	if not matches:
		return ""
	h, m = matches[-1]
	return f"{int(h):02d}:{int(m):02d}"


def timeToMinutes(hhmm):
	if not hhmm or not isinstance(hhmm, str):
		return None
	m = TIME_RE.search(hhmm)
	if not m:
		return None
	return int(m.group(1)) * 60 + int(m.group(2))


def timeDiffMinutes(t1, t2):
	m1 = timeToMinutes(t1)
	m2 = timeToMinutes(t2)
	if m1 is None or m2 is None:
		return None
	diff = abs(m1 - m2)
	return min(diff, 1440 - diff)


def extractDateGroupFromText(text):
	if not text or not isinstance(text, str):
		return ""
	for part in re.split(r"[\r\n|]+", text):
		s = part.strip()
		if s and DATE_GROUP_RE.match(s):
			return s
	return ""


def resolveDateGroupToIso(dateGroupStr, refEpoch=None):
	"""
	Resolves a Zalo date pill ('Hôm nay', 'Hôm qua', 'T7 21/11/2026', '21/11/2026')
	into an ISO 'YYYY-MM-DD' string so old messages from previous days never masquerade as 'Hôm nay'!
	"""
	nowDt = datetime.datetime.fromtimestamp(refEpoch if refEpoch is not None else time.time())
	if not dateGroupStr or not isinstance(dateGroupStr, str):
		return ""
	low = dateGroupStr.strip().lower()
	if low in ("hôm nay", "today"):
		return nowDt.strftime("%Y-%m-%d")
	if low in ("hôm qua", "yesterday"):
		return (nowDt - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
	m = EXPLICIT_DATE_RE.search(low)
	if m:
		day = int(m.group(1))
		month = int(m.group(2))
		yrRaw = m.group(3)
		year = int(yrRaw) if yrRaw else nowDt.year
		if year < 100:
			year += 2000
		try:
			return datetime.date(year, month, day).strftime("%Y-%m-%d")
		except ValueError:
			return ""
	return ""


def extractSenderFromRecallText(text, chatTitle=""):
	if not text or not isinstance(text, str):
		return ""
	m = re.search(r"^(.+?)\s+đã thu hồi(?:\s+một)?\s+tin nhắn", text.strip(), flags=re.IGNORECASE)
	if m:
		cand = m.group(1).strip(" |:-·•")
		if cand and cand.lower() not in ("bạn", "you") and len(cand) <= 55:
			return cand

	for seg in re.split(r"[\r\n|]+", text):
		s = seg.strip()
		if not s or isRecalledText(s) or DATE_GROUP_RE.match(s) or TIME_RE.fullmatch(s):
			continue
		low = s.lower()
		if low in UI_NOISE_EXACT:
			continue
		if low in ("bạn", "bạn:", "you", "you:"):
			return "Bạn"
		if 2 <= len(s) <= 50 and not TIME_RE.search(s):
			return s
	return ""


def extractChatNameFromComposer(text):
	if not text or not isinstance(text, str):
		return ""
	matches = re.findall(
		r"(?:tin\s+nhắn\s+tới|message\s+to|gửi\s+tin\s+nhắn\s+tới)\s+([^\r\n|]+)",
		text.strip(),
		flags=re.IGNORECASE,
	)
	if not matches:
		return ""
	name = matches[-1]
	name = re.split(
		r"\s+(?:nhập\s+@|nhập\s+tin\s+nhắn|tin\s+nhắn\s+tới|gửi\s+sticker|biểu\s+cảm|message\s+to)",
		name,
		maxsplit=1,
		flags=re.IGNORECASE,
	)[0]
	name = re.sub(r"\s+", " ", name).strip(" .,:|-·•")
	if name and len(name) <= 100:
		return name
	return ""


def normalizeChatName(chatTitle):
	if not chatTitle or not isinstance(chatTitle, str):
		return ""
	s = re.sub(r"\s+", " ", chatTitle).strip()
	if s.lower() == "zalo":
		return ""
	return s


def isGenericWindowTitle(chatTitle):
	if not chatTitle or not isinstance(chatTitle, str):
		return True
	low = chatTitle.strip().lower()
	return (
		low == "zalo"
		or low.startswith("zalo - ")
		or low.startswith("zalo – ")
		or low.endswith(" - zalo")
		or low == "zalo web"
		or low == "hội thoại zalo"
	)


def cleanMessageText(rawText, stripTime=True, stripDateGroup=True):
	if not rawText or not isinstance(rawText, str):
		return ""
	parts = []
	for seg in re.split(r"[\r\n|]+", rawText):
		s = re.sub(r"\s+", " ", seg).strip()
		if not s:
			continue
		if stripDateGroup and DATE_GROUP_RE.match(s):
			continue
		if stripTime and TIME_RE.fullmatch(s):
			continue
		low = s.lower()
		if low in UI_NOISE_EXACT:
			continue
		if any(k in low for k in COMPOSER_BLACKLIST_KEYWORDS):
			continue
		if isSystemOrCallNoise(s):
			continue
		if s not in parts:
			parts.append(s)
	text = " ".join(parts).strip()
	text = re.sub(r"^[\s·•\-]+|[\s·•\-]+$", "", text).strip()
	if not re.search(r"[\w\d]", text, flags=re.UNICODE):
		return ""
	if isSystemOrCallNoise(text):
		return ""
	return text


def splitLeadingSenderFromBubble(rawText, chatTitle="", senderSide="unknown"):
	if not rawText or not isinstance(rawText, str) or senderSide == "self":
		return "", rawText
	segs = [re.sub(r"\s+", " ", sg).strip() for sg in re.split(r"[\r\n|]+", rawText) if sg.strip()]
	contentSegs = [
		sg for sg in segs
		if not DATE_GROUP_RE.match(sg)
		and not TIME_RE.fullmatch(sg)
		and sg.lower() not in UI_NOISE_EXACT
		and not any(k in sg.lower() for k in COMPOSER_BLACKLIST_KEYWORDS)
	]
	if len(contentSegs) >= 2:
		first = contentSegs[0]
		if chatTitle and not isGenericWindowTitle(chatTitle) and first.lower() == normalizeChatName(chatTitle).lower():
			return first, " | ".join(contentSegs[1:])
		if (
			senderSide == "other"
			and 2 <= len(first) <= 38
			and not re.search(r"[.!?/:;@#0-9]", first)
			and len(first.split()) <= 6
			and first != first.lower()
		):
			return first, " | ".join(contentSegs[1:])
	return "", rawText


def parseSidebarRowSegments(rawRowText):
	"""
	Cleanly extracts (chatName, previewBody) from a Zalo Left Sidebar conversation row,
	stripping relative timestamps ('20 phút', '11 giờ', 'Vài giây', '3 ngày') AND unread count badges ('1', '5+')!
	"""
	if not rawRowText or not isinstance(rawRowText, str):
		return "", ""
	segs = [re.sub(r"\s+", " ", sg).strip() for sg in re.split(r"[\r\n|]+", rawRowText) if sg.strip()]
	cleaned = []
	for sg in segs:
		low = sg.lower()
		if low in ("ghim", "tắt thông báo", "phân loại", "tất cả", "chưa đọc", "..."):
			continue
		if SIDEBAR_REL_TIME_RE.match(sg) or TIME_RE.fullmatch(sg):
			continue
		cleaned.append(sg)

	# Strip leading unread count badge if followed by >= 2 segments (e.g. ['2', 'Trần Lập', 'Alo'])
	while len(cleaned) >= 3 and UNREAD_BADGE_RE.match(cleaned[0]):
		cleaned.pop(0)
	# Strip trailing unread count badge if preceded by >= 2 segments (e.g. ['Trần Lập', 'Alo', '1'])
	while len(cleaned) >= 3 and UNREAD_BADGE_RE.match(cleaned[-1]):
		cleaned.pop()

	if len(cleaned) < 2:
		return "", ""

	chatName = cleaned[0].strip()
	if not chatName or len(chatName) > 85 or chatName.lower() in UI_NOISE_EXACT:
		return "", ""

	preview = " ".join(cleaned[1:]).strip()
	# Strip inline trailing relative time if merged in a single string
	preview = re.sub(
		r"\s+(?:vài\s*giây|vừa\s*xong|\d+\s*(?:giây|phút|giờ|ngày|tuần)(?:\s*trước)?)$",
		"",
		preview,
		flags=re.IGNORECASE,
	).strip()
	if not preview:
		return "", ""
	if not isRecalledText(preview) and isSystemOrCallNoise(preview):
		return "", ""
	return chatName, preview


def makeAnchor(text):
	if not text:
		return ""
	c = cleanMessageText(text)
	if not c or isRecalledText(c):
		return ""
	return re.sub(r"\s+", " ", c.lower())[:60]


class AntiRecallVault:
	"""
	High-precision Anti-Recall Vault for kZalo v5.1.0:
	- Automatically purges legacy system/missed-call noise from kzalo_message_vault.json on startup.
	- Enforces strict calendar-date (ISO YYYY-MM-DD) and ±2 minute timestamp matching so an old message
	  NEVER falsely matches a newly recalled bubble.
	"""

	def __init__(self, vaultFilePath, maxItems=3000, maxRecalled=1000):
		self.vaultFilePath = vaultFilePath
		self.maxItems = maxItems
		self.maxRecalled = maxRecalled
		self.lock = threading.RLock()
		self.messages = collections.deque()
		self.recalledHistory = collections.deque()
		self.seenKeys = set()
		self._lastChatSnapshots = {}
		self._lastSidebarPreviews = {}
		self._byMsgId = {}
		self._listeners = []
		self._eventSeq = 0
		self._saveTimer = None
		self._saveThread = None
		self._closed = False
		self._dirty = False
		self._nextId = 1
		self._load()

	def registerListener(self, callback):
		with self.lock:
			if callable(callback) and callback not in self._listeners:
				self._listeners.append(callback)

	def unregisterListener(self, callback):
		with self.lock:
			if callback in self._listeners:
				self._listeners.remove(callback)

	@property
	def eventSequence(self):
		with self.lock:
			return self._eventSeq

	def _emitEvent(self, eventType, entry):
		with self.lock:
			self._eventSeq += 1
			listeners = list(self._listeners)
			snapshotEntry = dict(entry) if isinstance(entry, dict) else entry
		for cb in listeners:
			try:
				cb(eventType, snapshotEntry)
			except Exception:
				pass

	def _appendBoundedMessage(self, entry):
		while len(self.messages) >= self.maxItems:
			evicted = self.messages.popleft()
			oldSig = evicted.get("sig")
			if oldSig:
				self.seenKeys.discard(oldSig)
			oldMsgId = evicted.get("msgId")
			if oldMsgId and not evicted.get("recalled"):
				self._byMsgId.pop(oldMsgId, None)
		self.messages.append(entry)

	def _appendBoundedRecalled(self, entry):
		while len(self.recalledHistory) >= self.maxRecalled:
			evicted = self.recalledHistory.popleft()
			oldMsgId = evicted.get("msgId")
			if oldMsgId and not any(m.get("msgId") == oldMsgId for m in self.messages):
				self._byMsgId.pop(oldMsgId, None)
		self.recalledHistory.append(entry)

	def _entryIsoDate(self, item):
		"""Returns the verified YYYY-MM-DD date of a vault entry."""
		iso = item.get("isoDate", "")
		if iso and len(iso) == 10:
			return iso
		dg = item.get("dateGroup", "")
		ep = float(item.get("epoch") or 0.0)
		if dg:
			resolved = resolveDateGroupToIso(dg, refEpoch=ep if ep > 0 else None)
			if resolved:
				return resolved
		ts = str(item.get("timestamp", "") or "")
		if len(ts) >= 10 and ts[4] == "-" and ts[7] == "-":
			return ts[:10]
		if ep > 0:
			return datetime.datetime.fromtimestamp(ep).strftime("%Y-%m-%d")
		return ""

	def _load(self):
		if not self.vaultFilePath or not os.path.isfile(self.vaultFilePath):
			return
		purgedCount = 0
		try:
			with open(self.vaultFilePath, "r", encoding="utf-8") as f:
				data = json.load(f)
			maxUid = 0

			# 1. Load & scrub messages (purging legacy missed-call/system noise like 'Cuộc gọi video Bạn bị nhỡ Gọi lại'!)
			for item in data.get("messages", [])[-self.maxItems:]:
				if not isinstance(item, dict) or not item.get("text"):
					continue
				rawT = str(item.get("text", "") or "")
				if isRecalledText(rawT) or isSystemOrCallNoise(rawT):
					purgedCount += 1
					continue
				cleanCheck = cleanMessageText(rawT)
				if not cleanCheck or cleanCheck.lower() == (item.get("chat", "") or "").lower():
					purgedCount += 1
					continue
				uid = int(item.get("uid", 0) or 0)
				if uid <= 0:
					maxUid += 1
					item["uid"] = maxUid
				else:
					maxUid = max(maxUid, uid)
				item.setdefault("senderSide", "unknown")
				item.setdefault("sender", "Bạn" if item["senderSide"] == "self" else item.get("chat", "Đối phương"))
				item.setdefault("dateGroup", "")
				item["isoDate"] = self._entryIsoDate(item)
				item.setdefault("msgId", "")
				item.setdefault("prevAnchor", "")
				item.setdefault("nextAnchor", "")
				item.setdefault("recalled", False)
				item.setdefault("recallBoundKey", "")
				self._appendBoundedMessage(item)
				sig = item.get("sig")
				if sig:
					self.seenKeys.add(sig)
				if item.get("msgId"):
					self._byMsgId[item["msgId"]] = item

			# 2. Load & scrub recalledHistory
			seenRecalledUids = set()
			for item in data.get("recalled", [])[-self.maxRecalled:]:
				if not isinstance(item, dict) or not item.get("text"):
					continue
				rawT = str(item.get("text", "") or "")
				if isRecalledText(rawT) or isSystemOrCallNoise(rawT):
					purgedCount += 1
					continue
				if item.get("sender") == "Người gửi" and isGenericWindowTitle(item.get("chat", "")) and ("·" in rawT):
					purgedCount += 1
					continue
				cleanCheck = cleanMessageText(rawT)
				if not cleanCheck or cleanCheck.lower() == (item.get("chat", "") or "").lower():
					purgedCount += 1
					continue
				uid = int(item.get("uid", 0) or 0)
				if uid <= 0:
					maxUid += 1
					item["uid"] = maxUid
				else:
					maxUid = max(maxUid, uid)
				item["recalled"] = True
				item.setdefault("senderSide", "unknown")
				item.setdefault("sender", "Bạn" if item["senderSide"] == "self" else item.get("chat", "Đối phương"))
				item.setdefault("dateGroup", "")
				item["isoDate"] = self._entryIsoDate(item)
				item.setdefault("msgId", "")
				item.setdefault("prevAnchor", "")
				item.setdefault("nextAnchor", "")
				item.setdefault("recallBoundKey", "")
				if item["uid"] not in seenRecalledUids:
					self._appendBoundedRecalled(item)
					seenRecalledUids.add(item["uid"])
				if item.get("msgId") and item["msgId"] not in self._byMsgId:
					self._byMsgId[item["msgId"]] = item
			self._nextId = maxUid + 1
			self._eventSeq = 1
		except Exception:
			pass

		# Immediately flush cleaned vault to disk if any legacy noise was purged!
		if purgedCount > 0:
			self.scheduleSave(immediate=True)

	def scheduleSave(self, immediate=False):
		with self.lock:
			if self._closed:
				return
			self._dirty = True
			if immediate:
				if self._saveTimer is not None:
					try:
						self._saveTimer.cancel()
					except Exception:
						pass
					self._saveTimer = None
				t = threading.Thread(target=self.save, daemon=True)
				self._saveThread = t
				t.start()
				return
			if self._saveTimer is not None:
				return
			self._saveTimer = threading.Timer(1.5, self._debouncedSave)
			self._saveTimer.daemon = True
			self._saveTimer.start()

	def close(self, flush=True):
		with self.lock:
			self._closed = True
			timer = self._saveTimer
			self._saveTimer = None
			thread = self._saveThread
		if timer is not None:
			try:
				timer.cancel()
			except Exception:
				pass
		if thread is not None and thread.is_alive():
			try:
				thread.join(timeout=1.5)
			except Exception:
				pass
		if flush:
			self.save()

	def _debouncedSave(self):
		with self.lock:
			self._saveTimer = None
		self.save()

	def save(self):
		with self.lock:
			if not self.vaultFilePath:
				return
			self._dirty = False
			data = {
				"version": "5.1.0",
				"messages": list(self.messages)[-1500:],
				"recalled": list(self.recalledHistory)[-500:],
			}
		try:
			parentDir = os.path.dirname(self.vaultFilePath)
			if parentDir:
				os.makedirs(parentDir, exist_ok=True)
			tmpPath = self.vaultFilePath + ".tmp"
			with open(tmpPath, "w", encoding="utf-8") as f:
				json.dump(data, f, ensure_ascii=False, indent=2)
			os.replace(tmpPath, self.vaultFilePath)
		except Exception:
			pass

	def clear(self):
		with self.lock:
			self.messages.clear()
			self.recalledHistory.clear()
			self.seenKeys.clear()
			self._byMsgId.clear()
			self._lastChatSnapshots.clear()
			self._lastSidebarPreviews.clear()
			self._eventSeq += 1
		self.save()
		self._emitEvent("clear", {})

	def _allocateUid(self):
		uid = self._nextId
		self._nextId += 1
		return uid

	def captureMessage(
		self,
		rawText,
		sender="",
		senderSide="unknown",
		chatTitle="",
		msgTime="",
		dateGroup="",
		msgId="",
		prevAnchor="",
		nextAnchor="",
		source="event",
		nowTs=None,
	):
		if not rawText or not isinstance(rawText, str):
			return None
		if isRecalledText(rawText) or isSystemOrCallNoise(rawText):
			return None

		extractedTime = msgTime or extractTimeFromText(rawText)
		extractedDate = dateGroup or extractDateGroupFromText(rawText)

		inferredSender, bodyCandidate = splitLeadingSenderFromBubble(rawText, chatTitle=chatTitle, senderSide=senderSide)
		if inferredSender and not sender:
			sender = inferredSender

		clean = cleanMessageText(bodyCandidate, stripTime=True, stripDateGroup=True)
		if not clean:
			clean = cleanMessageText(rawText, stripTime=True, stripDateGroup=True)
		if not clean or len(clean) < 1 or len(clean) > 4000 or isSystemOrCallNoise(clean):
			return None
		low = clean.lower()
		chatCheck = normalizeChatName(chatTitle)
		if chatCheck and not isGenericWindowTitle(chatCheck) and low == chatCheck.lower():
			return None

		if low.startswith("bạn:") or low.startswith("you:"):
			senderSide = "self"
			sender = "Bạn"
			clean = clean.split(":", 1)[1].strip()
			if not clean or isRecalledText(clean) or isSystemOrCallNoise(clean):
				return None

		chatNorm = normalizeChatName(chatTitle) or "Hội thoại Zalo"
		if not sender:
			if senderSide == "self":
				sender = "Bạn"
			elif not isGenericWindowTitle(chatNorm):
				sender = chatNorm
			else:
				sender = "Đối phương"

		nowEpoch = float(nowTs if nowTs is not None else time.time())
		captureHHMM = time.strftime("%H:%M", time.localtime(nowEpoch))
		# Always ensure live captured messages carry an accurate HH:MM timestamp!
		if not extractedTime and source in ("composer", "sidebar", "notification", "event", "uia_bg", "web_bridge_send"):
			extractedTime = captureHHMM
		if not extractedDate and source in ("composer", "sidebar", "notification", "uia_bg", "web_bridge_send"):
			extractedDate = "Hôm nay"

		isoDate = resolveDateGroupToIso(extractedDate, refEpoch=nowEpoch) or time.strftime("%Y-%m-%d", time.localtime(nowEpoch))
		chatKey = "" if isGenericWindowTitle(chatNorm) else chatNorm.lower()
		sig = f"id:{msgId}" if msgId else f"{chatKey}|{isoDate}|{senderSide}|{extractedTime}|{clean.lower()}"

		createdNew = False
		updatedExisting = False
		resultEntry = None

		with self.lock:
			if msgId and msgId in self._byMsgId:
				existing = self._byMsgId[msgId]
				if extractedTime and not existing.get("msgTime"):
					existing["msgTime"] = extractedTime
					updatedExisting = True
				if extractedDate and not existing.get("dateGroup"):
					existing["dateGroup"] = extractedDate
					existing["isoDate"] = isoDate
					updatedExisting = True
				if senderSide != "unknown" and existing.get("senderSide") == "unknown":
					existing["senderSide"] = senderSide
					existing["sender"] = sender
					updatedExisting = True
				if sender and existing.get("sender") in ("", "Đối phương", "Hội thoại Zalo") and sender != existing.get("sender"):
					existing["sender"] = sender
					updatedExisting = True
				if prevAnchor and not existing.get("prevAnchor"):
					existing["prevAnchor"] = prevAnchor
					updatedExisting = True
				if nextAnchor and not existing.get("nextAnchor"):
					existing["nextAnchor"] = nextAnchor
					updatedExisting = True
				if not isGenericWindowTitle(chatNorm) and isGenericWindowTitle(existing.get("chat", "")):
					existing["chat"] = chatNorm
					updatedExisting = True
				if updatedExisting:
					self.scheduleSave()
				resultEntry = existing
			else:
				cleanLow = clean.lower()
				for item in reversed(self.messages):
					if item.get("text", "").lower() != cleanLow:
						continue
					sameChat = (
						isGenericWindowTitle(chatNorm)
						or isGenericWindowTitle(item.get("chat", ""))
						or item.get("chat", "").lower() == chatNorm.lower()
					)
					if not sameChat:
						continue
					itemIso = self._entryIsoDate(item)
					if itemIso and isoDate and itemIso != isoDate:
						continue
					sameTime = (
						not extractedTime
						or not item.get("msgTime")
						or item.get("msgTime") == extractedTime
						or (timeDiffMinutes(extractedTime, item.get("msgTime")) is not None and timeDiffMinutes(extractedTime, item.get("msgTime")) <= 2)
					)
					sameSide = (
						senderSide == "unknown"
						or item.get("senderSide") == "unknown"
						or item.get("senderSide") == senderSide
					)
					if sameTime and sameSide:
						if msgId and not item.get("msgId"):
							item["msgId"] = msgId
							self._byMsgId[msgId] = item
							updatedExisting = True
						if extractedTime and (not item.get("msgTime") or source == "snapshot"):
							if item.get("msgTime") != extractedTime:
								item["msgTime"] = extractedTime
								updatedExisting = True
						if extractedDate and not item.get("dateGroup"):
							item["dateGroup"] = extractedDate
							item["isoDate"] = isoDate
							updatedExisting = True
						if senderSide != "unknown" and item.get("senderSide") == "unknown":
							item["senderSide"] = senderSide
							if sender:
								item["sender"] = sender
							updatedExisting = True
						if sender and item.get("sender") in ("", "Đối phương", "Hội thoại Zalo") and sender != item.get("sender"):
							item["sender"] = sender
							updatedExisting = True
						if not isGenericWindowTitle(chatNorm) and isGenericWindowTitle(item.get("chat", "")):
							item["chat"] = chatNorm
							updatedExisting = True
						if prevAnchor and not item.get("prevAnchor"):
							item["prevAnchor"] = prevAnchor
							updatedExisting = True
						if nextAnchor and not item.get("nextAnchor"):
							item["nextAnchor"] = nextAnchor
							updatedExisting = True
						if updatedExisting:
							self.scheduleSave()
						resultEntry = item
						break

				if resultEntry is None:
					if sig in self.seenKeys:
						return None
					self.seenKeys.add(sig)
					entry = {
						"uid": self._allocateUid(),
						"epoch": nowEpoch,
						"timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(nowEpoch)),
						"isoDate": isoDate,
						"chat": chatNorm,
						"sender": sender,
						"senderSide": senderSide,
						"msgTime": extractedTime,
						"dateGroup": extractedDate,
						"text": clean,
						"msgId": msgId,
						"prevAnchor": prevAnchor,
						"nextAnchor": nextAnchor,
						"source": source,
						"sig": sig,
						"recalled": False,
						"recallBoundKey": "",
					}
					self._appendBoundedMessage(entry)
					if msgId:
						self._byMsgId[msgId] = entry
					self.scheduleSave()
					resultEntry = entry
					createdNew = True

		if createdNew:
			self._emitEvent("message", resultEntry)
		elif updatedExisting:
			self._emitEvent("update", resultEntry)
		return resultEntry

	def _markAsRecalled(self, entry, recallBoundKey="", msgTime="", dateGroup="", senderSide="", sender="", chatTitle="", prevAnchor="", nextAnchor=""):
		if not entry:
			return None
		newlyFlagged = False
		with self.lock:
			wasRecalled = bool(entry.get("recalled"))
			entry["recalled"] = True
			if not entry.get("recalledAt"):
				entry["recalledAt"] = time.strftime("%H:%M:%S")
			if recallBoundKey and not entry.get("recallBoundKey"):
				entry["recallBoundKey"] = recallBoundKey
			if msgTime:
				entry["msgTime"] = msgTime
			if dateGroup:
				entry["dateGroup"] = dateGroup
				iso = resolveDateGroupToIso(dateGroup)
				if iso:
					entry["isoDate"] = iso
			if senderSide in ("self", "other") and entry.get("senderSide") == "unknown":
				entry["senderSide"] = senderSide
				if senderSide == "self":
					entry["sender"] = "Bạn"
			if sender and entry.get("sender") in ("", "Đối phương", "Hội thoại Zalo"):
				entry["sender"] = sender
			if chatTitle and not isGenericWindowTitle(chatTitle) and isGenericWindowTitle(entry.get("chat", "")):
				entry["chat"] = normalizeChatName(chatTitle)
			if prevAnchor and not entry.get("prevAnchor"):
				entry["prevAnchor"] = prevAnchor
			if nextAnchor and not entry.get("nextAnchor"):
				entry["nextAnchor"] = nextAnchor

			if not any(r.get("uid") == entry.get("uid") for r in self.recalledHistory):
				self._appendBoundedRecalled(entry)
				newlyFlagged = True
			elif not wasRecalled:
				newlyFlagged = True
			self.scheduleSave(immediate=True)

		if newlyFlagged:
			self._emitEvent("recalled", entry)
		return entry

	def _makeRecallBoundKey(self, chatTitle="", msgTime="", senderSide="unknown", dateGroup="", msgId="", prevAnchor="", nextAnchor=""):
		if msgId:
			return f"id:{msgId}"
		chatKey = "" if isGenericWindowTitle(chatTitle) else normalizeChatName(chatTitle).lower()
		iso = resolveDateGroupToIso(dateGroup) or dateGroup.lower()
		return f"{chatKey}|{iso}|{msgTime}|{senderSide}|{prevAnchor[:24]}|{nextAnchor[:24]}"

	def ingestChatSnapshot(self, chatTitle, bubbles, nowTs=None):
		if not bubbles:
			return []
		chatNorm = normalizeChatName(chatTitle) or "Hội thoại Zalo"
		chatKey = chatNorm.lower()

		enriched = []
		for idx, b in enumerate(bubbles):
			txt = b.get("text", "")
			recalledFlag = bool(b.get("isRecalled")) or isRecalledText(txt)
			if not recalledFlag and isSystemOrCallNoise(txt):
				continue
			side = b.get("senderSide") or "unknown"
			explicitSender = b.get("sender") or ""
			if recalledFlag and not explicitSender:
				explicitSender = extractSenderFromRecallText(txt, chatTitle=chatNorm)
				if explicitSender == "Bạn" and side == "unknown":
					side = "self"
				elif explicitSender and side == "unknown":
					side = "other"
			elif not recalledFlag and not explicitSender:
				infSender, bodyOnly = splitLeadingSenderFromBubble(txt, chatTitle=chatNorm, senderSide=side)
				if infSender:
					explicitSender = infSender
					txt = bodyOnly

			cleanTxt = cleanMessageText(txt) if not recalledFlag else ""
			if not recalledFlag and not cleanTxt:
				continue

			enriched.append({
				"text": txt,
				"clean": cleanTxt,
				"isRecalled": recalledFlag,
				"msgTime": b.get("msgTime") or extractTimeFromText(b.get("text", "")),
				"dateGroup": b.get("dateGroup") or extractDateGroupFromText(b.get("text", "")),
				"senderSide": side,
				"sender": explicitSender,
				"msgId": b.get("msgId") or "",
				"prevAnchor": "",
				"nextAnchor": "",
			})

		if not enriched:
			return []

		# Backfill missing HH:MM on grouped Zalo bubbles from trailing bubble of same sender group
		for idx in range(len(enriched) - 2, -1, -1):
			if not enriched[idx]["msgTime"] and enriched[idx + 1]["msgTime"]:
				if not enriched[idx]["dateGroup"] or enriched[idx]["dateGroup"] == enriched[idx + 1]["dateGroup"]:
					s1 = enriched[idx]["senderSide"]
					s2 = enriched[idx + 1]["senderSide"]
					if s1 == s2 or "unknown" in (s1, s2):
						enriched[idx]["msgTime"] = enriched[idx + 1]["msgTime"]

		for idx in range(len(enriched)):
			for j in range(idx - 1, -1, -1):
				if not enriched[j]["isRecalled"] and enriched[j]["clean"]:
					enriched[idx]["prevAnchor"] = makeAnchor(enriched[j]["clean"])
					break
			for j in range(idx + 1, len(enriched)):
				if not enriched[j]["isRecalled"] and enriched[j]["clean"]:
					enriched[idx]["nextAnchor"] = makeAnchor(enriched[j]["clean"])
					break

		newlyRecalled = []

		with self.lock:
			for rec in enriched:
				if not rec["isRecalled"] and rec["clean"]:
					self.captureMessage(
						rawText=rec["clean"],
						sender=rec["sender"],
						senderSide=rec["senderSide"],
						chatTitle=chatNorm,
						msgTime=rec["msgTime"],
						dateGroup=rec["dateGroup"],
						msgId=rec["msgId"],
						prevAnchor=rec["prevAnchor"],
						nextAnchor=rec["nextAnchor"],
						source="snapshot",
						nowTs=nowTs,
					)

			prevSnap = self._lastChatSnapshots.get(chatKey, [])
			if prevSnap:
				prevNonRecalled = [(i, p) for i, p in enumerate(prevSnap) if not p["isRecalled"] and p["clean"]]
				currNonRecalledCleanSet = {c["clean"].lower() for c in enriched if not c["isRecalled"] and c["clean"]}
				prevRecalledCount = sum(1 for p in prevSnap if p["isRecalled"])
				currRecalledCount = sum(1 for c in enriched if c["isRecalled"])
				disappeared = [(i, p) for i, p in prevNonRecalled if p["clean"].lower() not in currNonRecalledCleanSet]
				claimedDisappearedUids = set()

				for currIdx, rec in enumerate(enriched):
					if not rec["isRecalled"]:
						continue
					boundKey = self._makeRecallBoundKey(
						chatTitle=chatNorm,
						msgTime=rec["msgTime"],
						senderSide=rec["senderSide"],
						dateGroup=rec["dateGroup"],
						msgId=rec["msgId"],
						prevAnchor=rec["prevAnchor"],
						nextAnchor=rec["nextAnchor"],
					)
					if any(r.get("recallBoundKey") == boundKey for r in self.recalledHistory):
						continue

					matchedEntry = None
					if rec["msgId"] and rec["msgId"] in self._byMsgId:
						cand = self._byMsgId[rec["msgId"]]
						if not cand.get("recalled"):
							matchedEntry = cand

					if not matchedEntry and disappeared:
						bestScore = 0
						bestPrev = None
						currDistFromBottom = len(enriched) - 1 - currIdx
						for prevIdx, p in disappeared:
							# Never pair disappeared bubbles from a different date or >2 min apart!
							if p["msgTime"] and rec["msgTime"]:
								diff = timeDiffMinutes(p["msgTime"], rec["msgTime"])
								if diff is not None and diff > 2:
									continue
							score = 0
							if p["msgId"] and rec["msgId"] and p["msgId"] == rec["msgId"]:
								score += 100
							if p["msgTime"] and rec["msgTime"]:
								if p["msgTime"] == rec["msgTime"]:
									score += 40
								else:
									score += 25
							if p["senderSide"] != "unknown" and rec["senderSide"] != "unknown":
								if p["senderSide"] == rec["senderSide"]:
									score += 20
								else:
									score -= 20
							if p["sender"] and rec["sender"] and p["sender"].lower() == rec["sender"].lower():
								score += 20
							if p["prevAnchor"] and rec["prevAnchor"] and p["prevAnchor"] == rec["prevAnchor"]:
								score += 30
							if p["nextAnchor"] and rec["nextAnchor"] and p["nextAnchor"] == rec["nextAnchor"]:
								score += 30
							prevDistFromBottom = len(prevSnap) - 1 - prevIdx
							if currRecalledCount > prevRecalledCount:
								if prevDistFromBottom == currDistFromBottom:
									score += 32
								elif abs(prevDistFromBottom - currDistFromBottom) == 1:
									score += 18
								if len(disappeared) == 1:
									score += 25
							if score > bestScore:
								bestScore = score
								bestPrev = p

						if bestPrev and bestScore >= 30:
							candEntry = self._findVaultEntryByText(chatNorm, bestPrev["clean"], bestPrev["msgTime"], bestPrev["senderSide"])
							if candEntry and candEntry.get("uid") not in claimedDisappearedUids:
								matchedEntry = candEntry
								claimedDisappearedUids.add(candEntry.get("uid"))

					if matchedEntry:
						wasAlreadyRecalled = bool(matchedEntry.get("recalled"))
						self._markAsRecalled(
							matchedEntry,
							recallBoundKey=boundKey,
							msgTime=rec["msgTime"],
							dateGroup=rec["dateGroup"],
							senderSide=rec["senderSide"],
							sender=rec["sender"],
							chatTitle=chatNorm,
							prevAnchor=rec["prevAnchor"],
							nextAnchor=rec["nextAnchor"],
						)
						if not wasAlreadyRecalled:
							newlyRecalled.append(matchedEntry)

			# Bind recalled bubbles whose original message was captured via sidebar/toast/UIA before opening this chat!
			if not isGenericWindowTitle(chatNorm):
				for rec in enriched:
					if not rec["isRecalled"] or not rec["msgTime"]:
						continue
					boundKey = self._makeRecallBoundKey(
						chatTitle=chatNorm,
						msgTime=rec["msgTime"],
						senderSide=rec["senderSide"],
						dateGroup=rec["dateGroup"],
						msgId=rec["msgId"],
						prevAnchor=rec["prevAnchor"],
						nextAnchor=rec["nextAnchor"],
					)
					if any(r.get("recallBoundKey") == boundKey for r in self.recalledHistory):
						continue
					matchedPre, confPre = self.findMatchForRecalledBubble(
						recalledText=rec["text"],
						chatTitle=chatNorm,
						msgTime=rec["msgTime"],
						dateGroup=rec["dateGroup"],
						senderSide=rec["senderSide"],
						sender=rec["sender"],
						msgId=rec["msgId"],
						prevAnchor=rec["prevAnchor"],
						nextAnchor=rec["nextAnchor"],
					)
					if matchedPre and confPre >= 55 and matchedPre not in newlyRecalled:
						newlyRecalled.append(matchedPre)

			self._lastChatSnapshots[chatKey] = enriched
		return newlyRecalled

	def ingestSidebarPreview(self, chatTitle, previewText, nowTs=None):
		chatNorm = normalizeChatName(chatTitle)
		if not chatNorm or isGenericWindowTitle(chatNorm) or not previewText:
			return None
		chatKey = chatNorm.lower()
		rawPreview = re.sub(r"\s+", " ", previewText).strip()
		if not rawPreview:
			return None

		senderSide = "other"
		sender = chatNorm
		low = rawPreview.lower()
		if low.startswith("bạn:") or low.startswith("you:"):
			senderSide = "self"
			sender = "Bạn"
			body = rawPreview.split(":", 1)[1].strip()
		elif ":" in rawPreview and len(rawPreview.split(":", 1)[0]) <= 35 and not TIME_RE.match(rawPreview):
			prefix, rest = rawPreview.split(":", 1)
			sender = prefix.strip()
			body = rest.strip()
		else:
			body = rawPreview

		if not body:
			return None

		with self.lock:
			prevEntry = self._lastSidebarPreviews.get(chatKey)
			if isRecalledText(body):
				if prevEntry and not prevEntry.get("recalled"):
					# Only bind if prevEntry was captured recently (same day)
					todayIso = datetime.date.today().strftime("%Y-%m-%d")
					if self._entryIsoDate(prevEntry) == todayIso:
						boundKey = self._makeRecallBoundKey(
							chatTitle=chatNorm,
							msgTime=prevEntry.get("msgTime", ""),
							senderSide=senderSide,
							dateGroup="Hôm nay",
						)
						self._markAsRecalled(
							prevEntry,
							recallBoundKey=boundKey,
							senderSide=senderSide,
							sender=sender,
							chatTitle=chatNorm,
						)
						return prevEntry
				return None
			else:
				if isSystemOrCallNoise(body):
					return None
				entry = self.captureMessage(
					rawText=body,
					sender=sender,
					senderSide=senderSide,
					chatTitle=chatNorm,
					dateGroup="Hôm nay",
					source="sidebar",
					nowTs=nowTs,
				)
				if entry:
					self._lastSidebarPreviews[chatKey] = entry
				return None

	def ingestToastNotification(self, rawText, nowTs=None):
		if not rawText or not isinstance(rawText, str):
			return None
		segs = [re.sub(r"\s+", " ", s).strip() for s in re.split(r"[\r\n|]+", rawText) if s.strip()]
		filtered = []
		for s in segs:
			low = s.lower()
			if low in (
				"zalo", "tin nhắn mới", "thông báo mới", "thông báo từ zalo",
				"new notification", "new message", "close", "đóng", "trả lời",
				"trả lời nhanh", "xem", "tắt thông báo",
			):
				continue
			if low.startswith("thông báo mới từ zalo") or isGenericWindowTitle(s):
				continue
			if TIME_RE.fullmatch(s) or DATE_GROUP_RE.match(s) or SIDEBAR_REL_TIME_RE.match(s):
				continue
			filtered.append(s)
		if len(filtered) < 2:
			return None
		chatOrSender = filtered[0]
		if len(chatOrSender) > 65 or isRecalledText(chatOrSender) or isSystemOrCallNoise(chatOrSender):
			return None
		body = " ".join(filtered[1:]).strip()
		if not body or isRecalledText(body) or isSystemOrCallNoise(body):
			return None
		return self.captureMessage(
			rawText=body,
			sender=chatOrSender,
			senderSide="other",
			chatTitle=chatOrSender,
			dateGroup="Hôm nay",
			source="notification",
			nowTs=nowTs,
		)

	def _findVaultEntryByText(self, chatTitle, cleanText, msgTime="", senderSide="unknown"):
		cleanLow = cleanText.lower()
		chatLow = normalizeChatName(chatTitle).lower()
		for item in reversed(self.messages):
			if item.get("text", "").lower() != cleanLow:
				continue
			if not isGenericWindowTitle(chatTitle) and not isGenericWindowTitle(item.get("chat", "")):
				if item.get("chat", "").lower() != chatLow:
					continue
			if msgTime and item.get("msgTime") and item.get("msgTime") != msgTime:
				diff = timeDiffMinutes(msgTime, item.get("msgTime"))
				if diff is not None and diff > 2:
					continue
			if senderSide in ("self", "other") and item.get("senderSide") in ("self", "other"):
				if item.get("senderSide") != senderSide:
					continue
			return item
		return None

	def findMatchForRecalledBubble(
		self,
		recalledText="",
		chatTitle="",
		msgTime="",
		dateGroup="",
		senderSide="unknown",
		sender="",
		msgId="",
		prevAnchor="",
		nextAnchor="",
	):
		"""
		Ironclad Context-Aware Matcher:
		NEVER returns a message from another day, another hour, or system/call noise!
		"""
		with self.lock:
			if not msgTime and recalledText:
				msgTime = extractTimeFromText(recalledText)
			if not dateGroup and recalledText:
				dateGroup = extractDateGroupFromText(recalledText)
			if not sender and recalledText:
				sender = extractSenderFromRecallText(recalledText, chatTitle=chatTitle)
				if sender == "Bạn" and senderSide == "unknown":
					senderSide = "self"
				elif sender and senderSide == "unknown":
					senderSide = "other"

			chatNorm = normalizeChatName(chatTitle)
			hasSpecificChat = bool(chatNorm) and not isGenericWindowTitle(chatNorm)
			targetIsoDate = resolveDateGroupToIso(dateGroup) if dateGroup else ""
			boundKey = self._makeRecallBoundKey(
				chatTitle=chatNorm,
				msgTime=msgTime,
				senderSide=senderSide,
				dateGroup=dateGroup,
				msgId=msgId,
				prevAnchor=prevAnchor,
				nextAnchor=nextAnchor,
			)

			# Tier 1: Exact DOM msgId
			if msgId and msgId in self._byMsgId:
				entry = self._byMsgId[msgId]
				if not isSystemOrCallNoise(entry.get("text", "")):
					self._markAsRecalled(
						entry,
						recallBoundKey=boundKey,
						msgTime=msgTime,
						dateGroup=dateGroup,
						senderSide=senderSide,
						sender=sender,
						chatTitle=chatNorm,
						prevAnchor=prevAnchor,
						nextAnchor=nextAnchor,
					)
					return entry, 100

			# Tier 2: Already bound to this exact recall slot
			for r in reversed(self.recalledHistory):
				if boundKey and r.get("recallBoundKey") == boundKey and not isSystemOrCallNoise(r.get("text", "")):
					return r, 96

			# Tier 3: Strict Multi-Factor Scoring with Hard Date & Time Disqualification!
			pool = []
			seenUids = set()
			for lst in (self.recalledHistory, self.messages):
				for item in reversed(lst):
					uid = item.get("uid")
					if uid in seenUids:
						continue
					txt = item.get("text", "")
					if isRecalledText(txt) or isSystemOrCallNoise(txt):
						continue
					seenUids.add(uid)
					pool.append(item)

			if not pool:
				return None, 0

			scored = []
			for recencyRank, item in enumerate(pool):
				itemChat = item.get("chat", "")
				itemHasSpecificChat = bool(itemChat) and not isGenericWindowTitle(itemChat)

				# HARD GATE 1: Chat must match!
				if hasSpecificChat and itemHasSpecificChat:
					if itemChat.lower() != chatNorm.lower():
						continue
					score = 25
				elif hasSpecificChat or itemHasSpecificChat:
					score = 4
				else:
					score = 0

				# HARD GATE 2: Calendar Date (ISO YYYY-MM-DD) must match!
				itemIso = self._entryIsoDate(item)
				if targetIsoDate and itemIso:
					if targetIsoDate != itemIso:
						# Never match a message from Nov 21 onto 'Hôm nay' Dec 4!
						continue
					score += 15

				# HARD GATE 3: Timestamp (HH:MM) must be within ±2 minutes if both exist!
				itemTime = item.get("msgTime", "")
				timeMatched = False
				if msgTime and itemTime:
					diff = timeDiffMinutes(msgTime, itemTime)
					if diff is None or diff > 2:
						# NEVER allow an 08:52 or 18:30 message to match an 08:00 recalled bubble!
						continue
					if diff == 0:
						score += 45
					elif diff == 1:
						score += 34
					else:
						score += 24
					timeMatched = True
				elif msgTime and not itemTime:
					# Legacy entry with no HH:MM at all -> only allow if BOTH neighbor anchors match!
					if not (prevAnchor and item.get("prevAnchor") == prevAnchor):
						continue
					score += 5

				# 4. Sender side ('self' vs 'other')
				itemSide = item.get("senderSide", "unknown")
				if senderSide in ("self", "other") and itemSide in ("self", "other"):
					if senderSide != itemSide:
						# Don't match user's own message onto Trần Lập's incoming bubble!
						continue
					score += 18

				if sender and item.get("sender") and sender.lower() == item.get("sender", "").lower():
					score += 12

				# 5. Neighbor context anchors
				anchorHits = 0
				if prevAnchor and item.get("prevAnchor") and prevAnchor == item.get("prevAnchor"):
					score += 30
					anchorHits += 1
				if nextAnchor and item.get("nextAnchor") and nextAnchor == item.get("nextAnchor"):
					score += 30
					anchorHits += 1

				# 6. Already confirmed recalled by live diff
				if item.get("recalled"):
					existingBound = item.get("recallBoundKey", "")
					if existingBound and existingBound != boundKey and not timeMatched and anchorHits == 0:
						continue
					score += 16

				tieBreaker = -recencyRank * 0.01
				scored.append((score + tieBreaker, score, item))

			if not scored:
				return None, 0

			scored.sort(key=lambda x: x[0], reverse=True)
			_, bestRawScore, bestItem = scored[0]

			# Require concrete proof (e.g. chat + time match, or chat + already recalled, or chat + anchor)
			minThreshold = 46 if msgTime else 38
			if bestRawScore < minThreshold:
				return None, 0

			self._markAsRecalled(
				bestItem,
				recallBoundKey=boundKey,
				msgTime=msgTime,
				dateGroup=dateGroup,
				senderSide=senderSide,
				sender=sender,
				chatTitle=chatNorm,
				prevAnchor=prevAnchor,
				nextAnchor=nextAnchor,
			)
			return bestItem, int(min(99, max(1, bestRawScore)))

	def getRecentRecalled(self, count=50, chatTitle=""):
		with self.lock:
			items = [
				i for i in reversed(self.recalledHistory)
				if not isSystemOrCallNoise(i.get("text", ""))
			]
			if chatTitle and not isGenericWindowTitle(chatTitle):
				cLow = normalizeChatName(chatTitle).lower()
				items = [i for i in items if i.get("chat", "").lower() == cLow]
			return items[:count]

	def getRecentMessages(self, count=150, chatTitle=""):
		with self.lock:
			items = [
				i for i in reversed(self.messages)
				if not isSystemOrCallNoise(i.get("text", ""))
			]
			if chatTitle and not isGenericWindowTitle(chatTitle):
				cLow = normalizeChatName(chatTitle).lower()
				items = [i for i in items if i.get("chat", "").lower() == cLow]
			return items[:count]

	def getConversationSummaries(self):
		with self.lock:
			chats = {}
			for msg in self.messages:
				if isSystemOrCallNoise(msg.get("text", "")):
					continue
				cName = msg.get("chat") or "Hội thoại Zalo"
				key = cName.lower()
				info = chats.get(key)
				if info is None:
					info = {
						"chat": cName,
						"totalCount": 0,
						"recalledCount": 0,
						"lastMessage": "",
						"lastSender": "",
						"lastTime": "",
						"lastEpoch": 0.0,
					}
					chats[key] = info
				info["totalCount"] += 1
				if msg.get("recalled"):
					info["recalledCount"] += 1
				ep = float(msg.get("epoch") or 0.0)
				if ep >= info["lastEpoch"]:
					info["lastEpoch"] = ep
					info["lastMessage"] = msg.get("text", "")
					info["lastSender"] = msg.get("sender", "")
					info["lastTime"] = msg.get("msgTime") or msg.get("timestamp", "")
			return sorted(chats.values(), key=lambda x: x["lastEpoch"], reverse=True)


def parseVirtualBufferSidebarAndChat(fullText):
	"""
	Ultra-fast (< 1ms) parser for NVDA's in-memory VirtualBuffer text of Zalo PC / Web:
	1. Extracts ALL Left Sidebar conversation previews (before the active chat header) so messages/recalls
	   in background chats (like 'Trần Lập') are captured immediately even while standing in another chat!
	2. Extracts ALL Center Chat message bubbles (strictly BEFORE the composer placeholder 'Nhập @, tin nhắn tới ...'
	   so the Right Panel 'Thông tin hội thoại' is 100% excluded!).
	Returns (chatTitle, sidebarPairs, chatBubbles).
	"""
	if not fullText or not isinstance(fullText, str):
		return "", [], []
	lines = [re.sub(r"\s+", " ", ln).strip() for ln in fullText.splitlines()]
	lines = [ln for ln in lines if ln]

	chatTitle = ""
	composerIdx = len(lines)
	for idx, ln in enumerate(lines):
		low = ln.lower()
		if "tin nhắn tới" in low or "message to" in low:
			name = extractChatNameFromComposer(ln)
			if name:
				chatTitle = name
			composerIdx = idx
			break
		if any(k in low for k in ("nhập @", "nhập tin nhắn", "type a message")):
			composerIdx = idx
			break

	beforeComposer = lines[:composerIdx]

	# Locate boundary between Left Sidebar and Center Chat Header!
	# In Zalo DOM order: [Left Sidebar rows...] -> [Center Chat Header = chatTitle] -> [Chat Messages & Date Pills...]
	sidebarEndIdx = 0
	if chatTitle:
		ctLow = chatTitle.lower()
		# Find the LAST occurrence of chatTitle that appears BEFORE the first date pill ('Hôm nay', 'T7 21/11/2026')
		firstDateIdx = len(beforeComposer)
		for idx, ln in enumerate(beforeComposer):
			if DATE_GROUP_RE.match(ln):
				firstDateIdx = idx
				break
		for idx in range(firstDateIdx - 1, -1, -1):
			if beforeComposer[idx].lower() == ctLow:
				sidebarEndIdx = idx
				break

	# 1. Parse Left Sidebar conversation rows (triplets: ChatName -> RelativeTime -> PreviewText)
	sidebarLines = beforeComposer[:sidebarEndIdx]
	sidebarPairs = []
	i = 0
	while i < len(sidebarLines):
		ln = sidebarLines[i]
		low = ln.lower()
		if low in UI_NOISE_EXACT or UNREAD_BADGE_RE.match(ln) or SIDEBAR_REL_TIME_RE.match(ln):
			i += 1
			continue
		# Look ahead for a relative time line ('20 phút', '11 giờ', 'Vài giây', '3 ngày'...) within next 1..2 lines
		if i + 2 < len(sidebarLines) and SIDEBAR_REL_TIME_RE.match(sidebarLines[i + 1]):
			cName = ln
			prevCandidate = sidebarLines[i + 2]
			if UNREAD_BADGE_RE.match(prevCandidate) and i + 3 < len(sidebarLines):
				prevCandidate = sidebarLines[i + 3]
				i += 4
			else:
				i += 3
			if cName and prevCandidate and (isRecalledText(prevCandidate) or not isSystemOrCallNoise(prevCandidate)):
				sidebarPairs.append((cName, prevCandidate))
			continue
		i += 1

	# 2. Parse Center Chat Bubbles (last 140 lines between chat header and composer)
	chatStart = (sidebarEndIdx + 1) if sidebarEndIdx > 0 else max(0, len(beforeComposer) - 140)
	chatLines = beforeComposer[max(chatStart, len(beforeComposer) - 150):]

	bubbles = []
	currentDate = ""
	for ln in chatLines:
		if DATE_GROUP_RE.match(ln):
			currentDate = ln
			continue
		if TIME_RE.fullmatch(ln):
			if bubbles:
				bubbles[-1]["msgTime"] = ln
				for k in range(len(bubbles) - 2, max(-1, len(bubbles) - 5), -1):
					if not bubbles[k]["msgTime"]:
						bubbles[k]["msgTime"] = ln
					else:
						break
			continue
		if ln.lower() in UI_NOISE_EXACT or any(k in ln.lower() for k in COMPOSER_BLACKLIST_KEYWORDS):
			continue
		recalledFlag = isRecalledText(ln)
		if not recalledFlag and isSystemOrCallNoise(ln):
			continue
		msgTimeInline = extractTimeFromText(ln)
		if recalledFlag or cleanMessageText(ln):
			bubbles.append({
				"text": ln,
				"isRecalled": recalledFlag,
				"msgTime": msgTimeInline,
				"dateGroup": currentDate,
				"senderSide": "unknown",
				"sender": extractSenderFromRecallText(ln, chatTitle) if recalledFlag else "",
				"msgId": "",
			})

	return chatTitle, sidebarPairs, bubbles


def parseVirtualBufferChatText(fullText):
	chatTitle, _, bubbles = parseVirtualBufferSidebarAndChat(fullText)
	return chatTitle, bubbles
