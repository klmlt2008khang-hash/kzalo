# -*- coding: utf-8 -*-
# kZalo v5.1.0 - Zalo Accessibility, Full Anti-Recall Engine, Custom Ringtone & Multi-Device Suite for NVDA (2026.3.2+)
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import re
import time
import weakref
import ctypes
import threading
import collections

import addonHandler
import globalPluginHandler
import scriptHandler
from scriptHandler import script
import textInfos
import speech
import ui
import api
import tones
import winUser
import mouseHandler
import controlTypes
import wx
import gui

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug

from .anti_recall import (
	AntiRecallVault,
	RECALL_INDICATORS,
	COMPOSER_BLACKLIST_KEYWORDS,
	TIME_RE,
	DATE_GROUP_RE,
	isRecalledText,
	extractTimeFromText,
	extractDateGroupFromText,
	extractSenderFromRecallText,
	extractChatNameFromComposer,
	normalizeChatName,
	isGenericWindowTitle,
	cleanMessageText,
	makeAnchor,
	parseVirtualBufferChatText,
	parseVirtualBufferSidebarAndChat,
	parseSidebarRowSegments,
	isSystemOrCallNoise,
)
from .settings import (
	initConfiguration,
	getConfig,
	registerSettingsPanel,
	unregisterSettingsPanel,
	openKZaloSettingsDialog,
	registerSettingsSavedCallback,
	unregisterSettingsSavedCallback,
)
from .ringtone import (
	getRingtonePlayer,
	shutdownRingtonePlayer,
)
from .uia_watcher import ZaloBackgroundUIAWatcher
from .dispatcher import (
	KZaloSendDispatcher,
	DefaultWin32ZaloBackend,
	MAX_UPLOAD_FILE_BYTES,
	ZALO_DIRECT_LIMIT_BYTES,
	formatSizeHuman,
)

try:
	addonHandler.initTranslation()
except Exception:
	pass


def _getRole(name, legacyName=None):
	if hasattr(controlTypes, "Role") and hasattr(controlTypes.Role, name):
		return getattr(controlTypes.Role, name)
	legacy = legacyName or f"ROLE_{name}"
	return getattr(controlTypes, legacy, None)


ROLE_BUTTON = _getRole("BUTTON")
ROLE_EDITABLETEXT = _getRole("EDITABLETEXT")
ROLE_DOCUMENT = _getRole("DOCUMENT")
ROLE_LIST = _getRole("LIST")
ROLE_LISTITEM = _getRole("LISTITEM")
ROLE_MENUITEM = _getRole("MENUITEM")
ROLE_POPUPMENU = _getRole("POPUPMENU")
ROLE_MENU = _getRole("MENU")
ROLE_LINK = _getRole("LINK")
ROLE_STATICTEXT = _getRole("STATICTEXT")
ROLE_PANE = _getRole("PANE")
ROLE_SECTION = _getRole("SECTION")
ROLE_GROUPING = _getRole("GROUPING")
ROLE_WINDOW = _getRole("WINDOW")
ROLE_HEADING = _getRole("HEADING")


def _getState(name, legacyName=None):
	if hasattr(controlTypes, "State") and hasattr(controlTypes.State, name):
		return getattr(controlTypes.State, name)
	legacy = legacyName or f"STATE_{name}"
	return getattr(controlTypes, legacy, None)


STATE_EDITABLE = _getState("EDITABLE")

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010

user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None

NON_ZALO_APP_BLACKLIST = frozenset({
	"excel", "winword", "powerpnt", "outlook", "onenote", "msaccess", "mspub",
	"soffice", "notepad", "notepad++", "code", "devenv", "pycharm64", "idea64",
	"explorer", "cmd", "powershell", "pwsh", "windowsterminal", "taskmgr",
	"calc", "mspaint", "acrobat", "acrord32", "foxitreader", "vlc", "wmplayer",
})

BROWSER_APP_NAMES = frozenset({
	"chrome", "msedge", "firefox", "brave", "opera", "coccoc", "vivaldi", "island",
})


def _getVaultFilePath():
	try:
		import globalVars
		if hasattr(globalVars, "appArgs") and getattr(globalVars.appArgs, "configPath", None):
			return os.path.join(globalVars.appArgs.configPath, "kzalo_message_vault.json")
	except Exception:
		pass
	return os.path.join(
		os.path.expanduser("~"),
		"AppData",
		"Roaming",
		"nvda",
		"kzalo_message_vault.json"
	)


VAULT_FILE = _getVaultFilePath()

CALL_ACCEPT_KEYWORDS = [
	"trả lời", "nhận cuộc gọi", "nghe máy", "đồng ý", "chấp nhận",
	"accept", "answer", "join call", "tham gia"
]
CALL_REJECT_KEYWORDS = [
	"từ chối", "kết thúc", "tắt máy", "dừng cuộc gọi", "hủy cuộc gọi",
	"reject", "decline", "end call", "hang up", "leave"
]
CALL_AUDIO_KEYWORDS = [
	"gọi thoại", "cuộc gọi thoại", "gọi điện", "audio call", "voice call", "free call"
]
CALL_VIDEO_KEYWORDS = [
	"gọi video", "cuộc gọi video", "video call", "bật camera", "tắt camera",
	"camera", "turn on camera", "turn off camera"
]
CALL_MUTE_KEYWORDS = [
	"tắt tiếng", "bật tiếng", "tắt micro", "bật micro", "micro", "mic",
	"mute", "unmute", "microphone"
]
MENU_MORE_KEYWORDS = [
	"thêm", "tùy chọn", "tuỳ chọn", "more", "options", "..."
]

ZALO_POPUP_KNOWN_ITEMS = [
	("Copy tin nhắn", ["copy tin nhắn", "sao chép tin nhắn", "copy"]),
	("Ghim tin nhắn", ["ghim tin nhắn", "ghim", "pin"]),
	("Đánh dấu tin nhắn", ["đánh dấu tin nhắn", "đánh dấu", "star", "mark"]),
	("Chọn nhiều tin nhắn", ["chọn nhiều tin nhắn", "chọn nhiều", "multi"]),
	("Xem chi tiết", ["xem chi tiết", "chi tiết tin nhắn", "thông tin tin nhắn", "details"]),
	("Tuỳ chọn khác", ["tuỳ chọn khác", "tùy chọn khác", "more options", "other"]),
	("Thu hồi", ["thu hồi", "recall", "unsend"]),
	("Xóa chỉ ở phía tôi", ["xóa chỉ ở phía tôi", "xoá chỉ ở phía tôi", "xóa tin nhắn", "xóa", "delete"]),
]

ALL_POPUP_ITEM_KEYWORDS = [
	"copy tin nhắn", "sao chép tin nhắn", "ghim tin nhắn", "đánh dấu tin nhắn",
	"chọn nhiều tin nhắn", "xem chi tiết", "tuỳ chọn khác", "tùy chọn khác",
	"thu hồi", "xóa chỉ ở phía tôi", "xoá chỉ ở phía tôi", "xóa tin nhắn",
	"trả lời", "chia sẻ", "chuyển tiếp", "lưu về máy"
]

EDIT_RECALL_KEYWORDS = (
	"chỉnh sửa", "soạn lại", "sửa tin nhắn", "edit", "re-edit", "resend"
)


def _asyncMouseClick(cx, cy, rightClick=False, postCallback=None):
	"""Executes cursor move + click on a short daemon thread so NVDA Main Thread never sleeps."""
	def _worker():
		try:
			winUser.setCursorPos(int(cx), int(cy))
			mouseHandler.executeMouseMoveEvent(int(cx), int(cy))
			time.sleep(0.035)
			if user32 is not None:
				if rightClick:
					user32.mouse_event(MOUSEEVENTF_RIGHTDOWN, 0, 0, 0, 0)
					user32.mouse_event(MOUSEEVENTF_RIGHTUP, 0, 0, 0, 0)
				else:
					user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
					user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
		except Exception as e:
			log.debugWarning(f"kZalo async click error: {e}")
		if callable(postCallback):
			try:
				wx.CallAfter(postCallback)
			except Exception:
				pass

	threading.Thread(target=_worker, name="kZaloClickHelper", daemon=True).start()


class KZaloVaultDialog(wx.Dialog):
	"""Accessible, arrow-navigable dialog to review, filter, search, and copy recalled/cached Zalo messages."""

	def __init__(self, parent, vault, currentChat="", onRescan=None):
		super().__init__(
			parent,
			title="kZalo v5.1.0 - Danh Sách Tin Nhắn Chống Thu Hồi",
			size=(860, 540),
			style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER
		)
		self.vault = vault
		self.currentChat = currentChat if not isGenericWindowTitle(currentChat) else ""
		self.onRescan = onRescan
		self.filteredItems = []
		self._buildUI()
		self._populateList()
		self.CenterOnScreen()

	def _buildUI(self):
		mainSizer = wx.BoxSizer(wx.VERTICAL)

		filterSizer = wx.BoxSizer(wx.HORIZONTAL)
		self.chkRecalledOnly = wx.CheckBox(self, label="Chỉ hiển thị tin đã bị &thu hồi")
		self.chkRecalledOnly.SetValue(bool(self.vault.recalledHistory))
		filterSizer.Add(self.chkRecalledOnly, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 12)

		chatLabel = f"Chỉ hội thoại &hiện tại ({self.currentChat})" if self.currentChat else "Chỉ hội thoại &hiện tại"
		self.chkCurrentChat = wx.CheckBox(self, label=chatLabel)
		self.chkCurrentChat.Enable(bool(self.currentChat))
		filterSizer.Add(self.chkCurrentChat, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 12)

		lblSearch = wx.StaticText(self, label="Tìm &kiếm:")
		filterSizer.Add(lblSearch, 0, wx.RIGHT | wx.ALIGN_CENTER_VERTICAL, 6)
		self.txtSearch = wx.TextCtrl(self)
		filterSizer.Add(self.txtSearch, 1, wx.EXPAND)
		mainSizer.Add(filterSizer, 0, wx.EXPAND | wx.ALL, 8)

		lblList = wx.StaticText(self, label="&Danh sách tin nhắn (Mũi tên Lên/Xuống để duyệt, Enter để sao chép):")
		mainSizer.Add(lblList, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

		self.listBox = wx.ListBox(self, style=wx.LB_SINGLE)
		mainSizer.Add(self.listBox, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

		btnSizer = wx.BoxSizer(wx.HORIZONTAL)
		self.btnCopy = wx.Button(self, label="&Sao chép (Alt+S)")
		self.btnRescan = wx.Button(self, label="&Quét lại (Alt+Q)")
		self.btnSettings = wx.Button(self, label="&Cài đặt kZalo (Alt+C)")
		self.btnClear = wx.Button(self, label="&Xóa lịch sử (Alt+X)")
		self.btnClose = wx.Button(self, wx.ID_CANCEL, label="Đó&ng (Esc)")
		btnSizer.Add(self.btnCopy, 0, wx.RIGHT, 8)
		btnSizer.Add(self.btnRescan, 0, wx.RIGHT, 8)
		btnSizer.Add(self.btnSettings, 0, wx.RIGHT, 8)
		btnSizer.Add(self.btnClear, 0, wx.RIGHT, 8)
		btnSizer.AddStretchSpacer()
		btnSizer.Add(self.btnClose, 0)
		mainSizer.Add(btnSizer, 0, wx.EXPAND | wx.ALL, 8)

		self.SetSizer(mainSizer)
		self.chkRecalledOnly.Bind(wx.EVT_CHECKBOX, lambda e: self._populateList())
		self.chkCurrentChat.Bind(wx.EVT_CHECKBOX, lambda e: self._populateList())
		self.txtSearch.Bind(wx.EVT_TEXT, lambda e: self._populateList(focusList=False))
		self.listBox.Bind(wx.EVT_LISTBOX_DCLICK, self._onCopy)
		self.listBox.Bind(wx.EVT_KEY_DOWN, self._onListKeyDown)
		self.btnCopy.Bind(wx.EVT_BUTTON, self._onCopy)
		self.btnRescan.Bind(wx.EVT_BUTTON, self._onRescan)
		self.btnSettings.Bind(wx.EVT_BUTTON, self._onOpenSettings)
		self.btnClear.Bind(wx.EVT_BUTTON, self._onClear)

	def _onListKeyDown(self, evt):
		if evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
			self._onCopy(evt)
			return
		evt.Skip()

	def _populateList(self, focusList=True):
		chatFilter = self.currentChat if (self.currentChat and self.chkCurrentChat.GetValue()) else ""
		if self.chkRecalledOnly.GetValue():
			items = self.vault.getRecentRecalled(250, chatTitle=chatFilter)
		else:
			items = self.vault.getRecentMessages(350, chatTitle=chatFilter)

		query = (self.txtSearch.GetValue() or "").strip().lower()
		if query:
			items = [
				it for it in items
				if query in (it.get("text", "") or "").lower()
				or query in (it.get("chat", "") or "").lower()
				or query in (it.get("sender", "") or "").lower()
				or query in (it.get("msgTime", "") or "").lower()
			]

		self.filteredItems = items
		lines = []
		for item in items:
			tag = "[ĐÃ THU HỒI] " if item.get("recalled") else ""
			side = item.get("senderSide", "unknown")
			sender = item.get("sender") or ("Bạn" if side == "self" else item.get("chat", "Đối phương"))
			chatName = item.get("chat", "")
			who = f"{sender} ({chatName})" if (chatName and sender.lower() != chatName.lower()) else sender
			timeStr = item.get("msgTime") or item.get("timestamp", "")
			dateStr = item.get("dateGroup", "")
			when = f"{timeStr} - {dateStr}" if (timeStr and dateStr) else (timeStr or dateStr)
			lines.append(f"{tag}[{when}] {who}: {item.get('text', '')}")

		self.listBox.Set(lines)
		if lines:
			self.listBox.SetSelection(0)
		if focusList:
			self.listBox.SetFocus()

	def _onCopy(self, evt):
		idx = self.listBox.GetSelection()
		if 0 <= idx < len(self.filteredItems):
			api.copyToClip(self.filteredItems[idx].get("text", ""))
			ui.message("Đã sao chép nội dung tin nhắn.")
		else:
			ui.message("Chưa chọn tin nhắn nào để sao chép.")

	def _onRescan(self, evt):
		if callable(self.onRescan):
			try:
				self.onRescan()
			except Exception:
				pass
		self._populateList()
		ui.message(f"Đã cập nhật danh sách: {len(self.filteredItems)} tin nhắn.")

	def _onOpenSettings(self, evt):
		self.EndModal(wx.ID_CANCEL)
		openKZaloSettingsDialog()

	def _onClear(self, evt):
		res = wx.MessageBox(
			"Bạn có chắc muốn xóa toàn bộ lịch sử tin nhắn đã lưu trong kZalo?",
			"Xác nhận xóa lịch sử",
			wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
			self
		)
		if res == wx.YES:
			self.vault.clear()
			self._populateList()
			ui.message("Đã xóa toàn bộ lịch sử tin nhắn chống thu hồi.")


class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	scriptCategory = "kZalo v5.1.0 - Trợ lý Zalo Toàn Diện"

	LAYER_COMMANDS = {
		"r": "readRecalledMessages",
		"l": "openVaultDialog",
		"s": "scanCurrentChatNow",
		"i": "openMessageMenu",
		"enter": "openMessageMenu",
		"u": "quickRecallMessage",
		"a": "answerCall",
		"e": "endOrRejectCall",
		"c": "startAudioCall",
		"v": "toggleOrStartVideoCall",
		"m": "muteMicOrOpenMenu",
		"w": "focusMessageInput",
		"f": "sendLargeFileDialog",
		"o": "openKZaloSettings",
		"b": "announceWebBridgeStatus",
		"h": "layerHelp",
		"f1": "layerHelp",
		"space": "layerHelp",
		"escape": "cancelLayer",
	}

	POPUP_TABLE_COMMANDS = {
		"downArrow": "popupNextItem",
		"upArrow": "popupPrevItem",
		"enter": "popupActivateItem",
		"numpadEnter": "popupActivateItem",
		"space": "popupActivateItem",
		"u": "popupJumpAndRecall",
		"escape": "popupClose",
	}

	def __init__(self):
		super().__init__()
		initConfiguration()
		registerSettingsPanel()

		self.vault = AntiRecallVault(VAULT_FILE)
		self.layerActive = False
		self.layerTimer = None
		self.popupMenuActive = False
		self.popupTimer = None
		self.popupItems = []
		self.popupIndex = -1
		self.popupAnchor = None
		self._lastMessageRef = None  # weakref.ref to avoid leaking COM NVDAObjects

		# Background scanner & state
		self._stopWorkerEvt = threading.Event()
		self._scanLock = threading.Lock()
		self._isScanning = False
		self._scanTickCount = 0
		self._cachedChatTitle = ""
		self._cachedChatTitleTime = 0.0
		self._cachedPaneBounds = None  # (winRect, (paneLeft, paneTop, paneRight, paneBottom), ts)
		self._lastReadRecalledText = ""
		self._lastReadRecalledTime = 0.0
		self._lastAutoAnnounceKey = ""
		self._lastAutoAnnounceTime = 0.0
		self._dialogOpen = False
		self._liveComposerText = ""
		self._liveComposerChat = ""
		self._liveComposerTime = 0.0
		self._webBridge = None
		self.dispatcher = KZaloSendDispatcher(
			vault=self.vault,
			backend=DefaultWin32ZaloBackend(weakref.ref(self)),
			announceCallback=lambda msg: wx.CallAfter(ui.message, msg),
			partDelayGetter=lambda: int(getConfig('partSendDelaySec', 4)),
		)

		# Initialize ringtone singleton & settings sync hook
		getRingtonePlayer()
		registerSettingsSavedCallback(self._onSettingsChanged)
		self._syncWebBridgeState()

		self._msgContainerRef = None
		self._fastPulseTimer = None
		# Engine A: Thread-safe independent UIAutomation background watcher (works even when Zalo is unfocused!)
		self._uiaWatcher = ZaloBackgroundUIAWatcher(
			self.vault,
			onRecalledCallback=self._announceNewlyRecalledList,
		)
		self._uiaWatcher.start()
		# Engine B: Ultra-lightweight (<4ms) Main-Thread VirtualBuffer & tail pulse (100% IA2 COM apartment safe!)
		self._scheduleNextFastPulse(800)

	def _onSettingsChanged(self):
		"""Triggered whenever user clicks OK/Apply in NVDA Settings -> kZalo."""
		self._syncWebBridgeState()

	def _syncWebBridgeState(self):
		"""Hook for Phase 2 Multi-Device Web Bridge lifecycle."""
		try:
			from . import web_bridge
		except ImportError:
			return
		except Exception as e:
			log.debugWarning(f"kZalo web_bridge import error: {e}")
			return

		try:
			enabled = bool(getConfig("webBridgeEnabled", False))
			port = int(getConfig("webBridgePort", 8765))
			pin = str(getConfig("webBridgePin", "1234") or "1234")
			if self._webBridge is None:
				self._webBridge = web_bridge.KZaloWebBridge(self.vault, dispatcher=self.dispatcher)
			else:
				self._webBridge.setDispatcher(self.dispatcher)
			if enabled:
				self._webBridge.startOrUpdate(port=port, pin=pin)
			else:
				self._webBridge.stop()
		except Exception as e:
			log.debugWarning(f"kZalo _syncWebBridgeState error: {e}")

	def terminate(self):
		self._stopWorkerEvt.set()
		if getattr(self, "_fastPulseTimer", None) is not None:
			try:
				self._fastPulseTimer.Stop()
			except Exception:
				pass
			self._fastPulseTimer = None
		if getattr(self, "_uiaWatcher", None) is not None:
			try:
				self._uiaWatcher.stop()
			except Exception:
				pass
			self._uiaWatcher = None
		unregisterSettingsSavedCallback(self._onSettingsChanged)
		unregisterSettingsPanel()
		self._exitLayer(silent=True)
		self._exitPopupTableMode(silent=True)
		try:
			if self._webBridge is not None:
				self._webBridge.close()
				self._webBridge = None
		except Exception:
			pass
		try:
			if getattr(self, "dispatcher", None) is not None:
				self.dispatcher.shutdown()
		except Exception:
			pass
		try:
			shutdownRingtonePlayer()
		except Exception:
			pass
		try:
			self.vault.close(flush=True)
		except Exception:
			pass
		try:
			super().terminate()
		except Exception:
			pass

	# =========================================================================
	# STRICT ZALO APPLICATION ISOLATION (NO CONFLICT WITH EXCEL, WORD, ETC.)
	# =========================================================================

	def _getAppNameSafe(self, obj):
		try:
			if not obj:
				return ""
			appMod = getattr(obj, "appModule", None)
			if appMod:
				name = getattr(appMod, "appName", "") or ""
				return name.lower().strip()
		except Exception:
			pass
		return ""

	def _isBrowserShowingZaloWeb(self, rootObj):
		"""Verifies a browser window is genuinely on Zalo Web (not an article or Office web doc mentioning 'Zalo')."""
		try:
			wName = (getattr(rootObj, "name", "") or "").lower()
			if "zalo" not in wName:
				return False
			# Reject Office Online / Google Docs / Sheets titles even if filename contains 'Zalo'
			if any(officeTag in wName for officeTag in (".xlsx", ".docx", ".pptx", "google sheets", "google docs", "excel", "word")):
				return False
			ti = self._findZaloTreeInterceptor()
			if ti:
				rootDoc = getattr(ti, "rootNVDAObject", None)
				if rootDoc:
					ia2 = getattr(rootDoc, "IA2Attributes", None)
					if isinstance(ia2, dict):
						docUrl = str(ia2.get("url", "") or "").lower()
						if docUrl:
							return "zalo.me" in docUrl
					valUrl = str(getattr(rootDoc, "value", "") or "").lower()
					if valUrl.startswith("http"):
						return "zalo.me" in valUrl
			return bool(re.search(r"(?:^zalo\b|\bzalo web\b|-\s*zalo\b)", wName))
		except Exception:
			return False

	def _isZaloForeground(self):
		try:
			fg = api.getForegroundObject()
			if not fg:
				return False
			appName = self._getAppNameSafe(fg)
			if appName in NON_ZALO_APP_BLACKLIST:
				return False
			if appName in ("zalo", "zalocall") or appName.startswith("zalo"):
				return True
			if appName in BROWSER_APP_NAMES:
				return self._isBrowserShowingZaloWeb(fg)
		except Exception:
			pass
		return False

	def _isZaloObject(self, obj):
		try:
			if not obj:
				return False
			appName = self._getAppNameSafe(obj)
			if appName in NON_ZALO_APP_BLACKLIST:
				return False
			if appName in ("zalo", "zalocall") or appName.startswith("zalo"):
				return True
			if appName in BROWSER_APP_NAMES:
				fg = api.getForegroundObject()
				if fg and self._isBrowserShowingZaloWeb(fg):
					return True
		except Exception:
			pass
		return False

	# =========================================================================
	# GESTURE INTERCEPTION (SAFE, ZERO CONFLICT OUTSIDE ZALO)
	# =========================================================================

	def getScript(self, gesture):
		try:
			if self.popupMenuActive and not self._isZaloForeground():
				# Immediately release arrow/enter bindings if user Alt+Tabbed out of Zalo!
				self._exitPopupTableMode(silent=True)

			if self.layerActive:
				for idStr in getattr(gesture, "identifiers", []):
					low = idStr.lower()
					if low.startswith("kb:") and "+" not in low[3:]:
						keyName = low[3:]
						if keyName in self.LAYER_COMMANDS:
							return getattr(self, f"script_{self.LAYER_COMMANDS[keyName]}", None)

			if not self.layerActive and not self.popupMenuActive:
				ids = [idStr.lower() for idStr in getattr(gesture, "identifiers", [])]
				isPlainEnter = (
					any(k in ids for k in ("kb:enter", "kb:numpadenter"))
					and not any("shift" in k or "control" in k or "alt" in k or "nvda" in k for k in ids)
				)
				if isPlainEnter and self._isZaloForeground():
					if self._isStandingOnThemButton():
						return self.script_activateThemAndHookPopup
					if self._isStandingInComposer():
						return self.script_captureOutgoingComposerAndSend
		except Exception:
			pass
		return super().getScript(gesture)

	# =========================================================================
	# COMPOSER OUTGOING TRACKING
	# =========================================================================

	def _isStandingInComposer(self, obj=None):
		try:
			focus = obj or api.getFocusObject()
			if not focus or not self._isZaloObject(focus):
				return False
			ti = getattr(focus, "treeInterceptor", None)
			if ti and not getattr(ti, "passThrough", False):
				return False
			curr = focus
			for _ in range(4):
				if not curr:
					break
				if getattr(curr, "role", None) == ROLE_EDITABLETEXT:
					return True
				states = getattr(curr, "states", None)
				if STATE_EDITABLE is not None and states and STATE_EDITABLE in states:
					return True
				attrs = getattr(curr, "IA2Attributes", None)
				if isinstance(attrs, dict):
					if str(attrs.get("contenteditable", "")).lower() == "true":
						return True
					idVal = str(attrs.get("id", "")).lower()
					clsVal = str(attrs.get("class", "")).lower()
					if any(k in idVal or k in clsVal for k in ("richinput", "rich-input", "chat-input", "composer", "input_line", "input-line")):
						return True
				curr = getattr(curr, "parent", None)
		except Exception:
			pass
		return False

	def _pollComposerDraft(self):
		try:
			focus = api.getFocusObject()
			if not focus or not self._isStandingInComposer(focus):
				return
			curText = self._readEditableText(focus)
			now = time.monotonic()
			if curText:
				self._liveComposerText = curText
				self._liveComposerChat = self._getActiveChatTitle(forceRefresh=False)
				self._liveComposerTime = now
			elif self._liveComposerText and (now - self._liveComposerTime) <= 15.0:
				sentText = self._liveComposerText
				sentChat = self._liveComposerChat or self._getActiveChatTitle(forceRefresh=False)
				self._liveComposerText = ""
				self.vault.captureMessage(
					rawText=sentText,
					sender="Bạn",
					senderSide="self",
					chatTitle=sentChat,
					msgTime=time.strftime("%H:%M"),
					dateGroup="Hôm nay",
					source="composer",
				)
		except Exception:
			pass

	def script_captureOutgoingComposerAndSend(self, gesture):
		try:
			focus = api.getFocusObject()
			composerText = self._readEditableText(focus) if focus else ""
			if not composerText and self._liveComposerText and (time.monotonic() - self._liveComposerTime) <= 15.0:
				composerText = self._liveComposerText
			if composerText:
				self._liveComposerText = ""
				chatTitle = self._getActiveChatTitle(forceRefresh=False)
				self.vault.captureMessage(
					rawText=composerText,
					sender="Bạn",
					senderSide="self",
					chatTitle=chatTitle,
					msgTime=time.strftime("%H:%M"),
					dateGroup="Hôm nay",
					source="composer",
				)
		except Exception:
			pass
		gesture.send()

	def _readEditableText(self, obj):
		if not obj:
			return ""

		def _stripPlaceholder(txt):
			if not txt:
				return ""
			kept = []
			for seg in re.split(r"[\r\n|]+", txt):
				sc = seg.strip()
				if not sc:
					continue
				if any(k in sc.lower() for k in COMPOSER_BLACKLIST_KEYWORDS):
					continue
				kept.append(sc)
			return " ".join(kept).strip()

		try:
			info = obj.makeTextInfo(textInfos.POSITION_ALL)
			if info and info.text:
				c = _stripPlaceholder(info.text)
				if c:
					return c
		except Exception:
			pass

		try:
			val = getattr(obj, "value", None)
			if val and isinstance(val, str):
				c = _stripPlaceholder(val)
				if c:
					return c
		except Exception:
			pass

		childParts = []
		try:
			queue = collections.deque([(obj, 0)])
			visited = 0
			while queue and visited < 30:
				curr, depth = queue.popleft()
				if depth >= 4:
					continue
				child = getattr(curr, "firstChild", None)
				while child and visited < 30:
					visited += 1
					for attr in ("name", "value"):
						try:
							v = getattr(child, attr, None)
							if v and isinstance(v, str) and v.strip():
								c = _stripPlaceholder(v)
								if c and c not in childParts:
									childParts.append(c)
						except Exception:
							pass
					queue.append((child, depth + 1))
					child = getattr(child, "next", None)
		except Exception:
			pass
		return " ".join(childParts).strip()

	# =========================================================================
	# DYNAMIC CHAT PANE GEOMETRY & LEFT/RIGHT BUBBLE CLASSIFICATION (OTHER VS SELF)
	# =========================================================================

	def _detectChatPaneBounds(self, fg, fgRect):
		"""
		Dynamically resolves the exact (paneLeft, paneTop, paneRight, paneBottom) of Zalo's center chat view.
		Fixes 1080p/2K/4K resolution scaling where Zalo's fixed-pixel sidebar (~340px) is much narrower than 31% of window width!
		"""
		if not fgRect:
			return None
		fLeft, fTop, fWidth, fHeight = fgRect
		if fWidth < 380 or fHeight < 280:
			return None

		now = time.monotonic()
		if self._cachedPaneBounds is not None:
			cachedWinRect, cachedBounds, ts = self._cachedPaneBounds
			if cachedWinRect == fgRect and (now - ts) < 3.0:
				return cachedBounds

		# Default adaptive bounds: Zalo left sidebar is typically 320..390px max (never 31% of a 1920px monitor!)
		sidebarW = min(int(fWidth * 0.30), 395) if fWidth >= 1100 else int(fWidth * 0.29)
		paneLeft = fLeft + sidebarW
		paneRight = fLeft + fWidth - 12
		paneTop = fTop + 68
		paneBottom = fTop + int(fHeight * 0.87)

		# Refine directly from composer editable box or #messageViewContainer if visible
		if fg:
			try:
				for node in self._iterSubtreeReverseAndForward(fg, maxDepth=8, maxNodes=220):
					try:
						role = getattr(node, "role", None)
						ia2 = getattr(node, "IA2Attributes", None)
						idVal = str(ia2.get("id", "") or "").lower() if isinstance(ia2, dict) else ""
						clsVal = str(ia2.get("class", "") or "").lower() if isinstance(ia2, dict) else ""
						loc = getattr(node, "location", None)
						if not loc or loc.width < 220:
							continue
						if (
							role == ROLE_EDITABLETEXT
							or "richinput" in idVal
							or "chat-input" in idVal
							or "chat-input" in clsVal
						) and loc.top > fTop + int(fHeight * 0.65):
							paneLeft = max(fLeft + 180, loc.left - 16)
							paneRight = min(fLeft + fWidth - 6, loc.left + loc.width + 48)
							paneBottom = min(paneBottom, loc.top - 8)
							break
						nodeNameLow = (getattr(node, "name", "") or "").strip().lower()
						if nodeNameLow == "thông tin hội thoại" and loc.left > fLeft + int(fWidth * 0.58):
							paneRight = min(paneRight, loc.left - 18)
						if any(k in idVal for k in ("messageviewcontainer", "messageviewscroll", "messagelist")) and loc.height >= 220:
							paneLeft = loc.left
							paneRight = loc.left + loc.width
							paneTop = max(fTop + 48, loc.top)
							paneBottom = loc.top + loc.height
							break
					except Exception:
						pass
			except Exception:
				pass

		bounds = (paneLeft, paneTop, paneRight, paneBottom)
		self._cachedPaneBounds = (fgRect, bounds, now)
		return bounds

	def _inferSenderSideFromRect(self, rect, fgRect, fg=None):
		"""
		Compares left margin vs right margin inside the true measured chat pane:
		- 'other' (Đối phương): bubble is left-aligned near avatar (small leftMargin, larger rightMargin)
		- 'self'  (Bạn):        bubble is right-aligned near right edge (small rightMargin, larger leftMargin)
		"""
		if not rect or not fgRect:
			return "unknown"
		rLeft, rTop, rWidth, rHeight = rect
		bounds = self._detectChatPaneBounds(fg, fgRect)
		if not bounds:
			return "unknown"
		paneLeft, _, paneRight, _ = bounds
		paneW = paneRight - paneLeft
		if paneW < 200 or rWidth <= 0:
			return "unknown"

		# Full-width row container (spans > 82% of chat pane): inspect inner bubble child instead
		if rWidth > paneW * 0.82:
			return "unknown"

		leftMargin = max(0, rLeft - paneLeft)
		rightMargin = max(0, paneRight - (rLeft + rWidth))

		if leftMargin + 22 < rightMargin and leftMargin <= int(paneW * 0.32):
			return "other"
		if rightMargin + 22 < leftMargin and rightMargin <= int(paneW * 0.30):
			return "self"

		paneMidX = (paneLeft + paneRight) / 2.0
		bubbleCenterX = rLeft + rWidth / 2.0
		return "self" if bubbleCenterX >= paneMidX + 12 else "other"

	def _inferSenderSideFromContainer(self, containerObj, fgRect, fg=None):
		if not containerObj:
			return "unknown"
		if self._hasEditPencilChild(containerObj):
			return "self"
		# Check CSS classes in IA2Attributes first (Zalo Electron often tags 'me' vs 'you' / 'left' vs 'right')
		try:
			curr = containerObj
			for _ in range(3):
				if not curr:
					break
				ia2 = getattr(curr, "IA2Attributes", None)
				if isinstance(ia2, dict):
					cls = str(ia2.get("class", "") or "").lower()
					if any(tok in cls.split() or tok in cls for tok in ("--me", "is-me", "chat-item-me", "msg-right", "right")):
						return "self"
					if any(tok in cls.split() or tok in cls for tok in ("--you", "chat-item-you", "msg-left")):
						return "other"
				curr = getattr(curr, "parent", None)
		except Exception:
			pass

		_, _, rect = self._resolveValidScreenPointForObject(containerObj)
		side = self._inferSenderSideFromRect(rect, fgRect, fg=fg)
		if side != "unknown":
			return side

		for node in self._iterSubtreeForward(containerObj, maxDepth=5, maxNodes=50):
			try:
				t = (getattr(node, "name", "") or "") + " " + (getattr(node, "value", "") or "")
				loc = getattr(node, "location", None)
				if loc and 10 < loc.width < 600 and loc.height > 8:
					if isRecalledText(t) or len(t.strip()) >= 1:
						s = self._inferSenderSideFromRect((loc.left, loc.top, loc.width, loc.height), fgRect, fg=fg)
						if s != "unknown":
							return s
			except Exception:
				pass
		return "unknown"

	# =========================================================================
	# DEEP TEXT EXTRACTION & CONTEXT INSPECTION
	# =========================================================================

	def _extractObjectText(self, obj):
		return self._extractDeepText(obj, maxDepth=4, maxNodes=40)

	def _extractDeepText(self, obj, maxDepth=5, maxNodes=60):
		if not obj:
			return ""
		parts = []
		seen = set()

		def _add(val):
			if not val or not isinstance(val, str):
				return
			s = re.sub(r"\s+", " ", val).strip()
			if s and s not in seen:
				seen.add(s)
				parts.append(s)

		for attr in ("name", "value", "description"):
			try:
				_add(getattr(obj, attr, None))
			except Exception:
				pass

		try:
			role = getattr(obj, "role", None)
		except Exception:
			role = None

		if (not parts or role in (ROLE_SECTION, ROLE_GROUPING, ROLE_LISTITEM, ROLE_PANE, ROLE_LINK)) and maxDepth > 0:
			queue = collections.deque([(obj, 0)])
			visited = 0
			while queue and visited < maxNodes:
				curr, depth = queue.popleft()
				if depth >= maxDepth:
					continue
				try:
					child = getattr(curr, "firstChild", None)
					cCount = 0
					while child and visited < maxNodes and cCount < 35:
						visited += 1
						cCount += 1
						for attr in ("name", "value"):
							try:
								_add(getattr(child, attr, None))
							except Exception:
								pass
						queue.append((child, depth + 1))
						child = getattr(child, "next", None)
				except Exception:
					pass

		return " | ".join(parts)

	def _extractMsgIdFromObject(self, obj):
		curr = obj
		for _ in range(5):
			if not curr:
				break
			try:
				attrs = getattr(curr, "IA2Attributes", None)
				if isinstance(attrs, dict):
					for key in ("id", "data-id", "data-msg-id", "data-cli-msg-id"):
						val = str(attrs.get(key, "") or "").strip()
						if val and any(tok in val.lower() for tok in ("msg", "bb_", "mtc-", "message-")):
							return val
			except Exception:
				pass
			try:
				curr = getattr(curr, "parent", None)
			except Exception:
				break
		return ""

	def _hasEditPencilChild(self, obj):
		if not obj:
			return False
		for node in self._iterSubtreeForward(obj, maxDepth=4, maxNodes=35):
			try:
				txt = (
					(getattr(node, "name", "") or "") + " " +
					(getattr(node, "description", "") or "")
				).lower()
				if any(k in txt for k in EDIT_RECALL_KEYWORDS):
					return True
				attrs = getattr(node, "IA2Attributes", None)
				if isinstance(attrs, dict):
					joined = " ".join(str(v).lower() for v in attrs.values())
					if any(k in joined for k in ("edit", "pencil", "resend", "re-edit")):
						return True
			except Exception:
				pass
		return False

	def _getActiveChatTitle(self, forceRefresh=False):
		now = time.monotonic()
		if not forceRefresh and self._cachedChatTitle and (now - self._cachedChatTitleTime) < 2.0:
			return self._cachedChatTitle

		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		fgRect = self._getForegroundRect()
		detected = ""

		if fg:
			try:
				for node in self._iterSubtreeReverseAndForward(fg, maxDepth=9, maxNodes=400):
					try:
						for attr in ("name", "description", "value"):
							val = getattr(node, attr, None)
							if val and isinstance(val, str) and ("tin nhắn tới" in val.lower() or "message to" in val.lower()):
								name = extractChatNameFromComposer(val)
								if name:
									detected = name
									break
						if detected:
							break
						attrs = getattr(node, "IA2Attributes", None)
						if isinstance(attrs, dict):
							ph = str(attrs.get("placeholder", "") or attrs.get("aria-label", "") or "")
							if ph:
								name = extractChatNameFromComposer(ph)
								if name:
									detected = name
									break
					except Exception:
						pass
			except Exception:
				pass

		if not detected and fg and fgRect:
			bounds = self._detectChatPaneBounds(fg, fgRect)
			if bounds:
				paneLeft, _, paneRight, _ = bounds
				headerMaxY = fgRect[1] + 96
				try:
					for node in self._iterSubtreeForward(fg, maxDepth=8, maxNodes=260):
						try:
							if getattr(node, "role", None) not in (ROLE_HEADING, ROLE_STATICTEXT, ROLE_BUTTON, ROLE_LINK):
								continue
							loc = getattr(node, "location", None)
							if not loc or loc.width < 15 or loc.height < 10 or loc.height > 48:
								continue
							cx = loc.left + loc.width // 2
							cy = loc.top + loc.height // 2
							if paneLeft <= cx <= paneRight - 100 and fgRect[1] <= cy <= headerMaxY:
								t = (getattr(node, "name", "") or "").strip()
								if t and 2 <= len(t) <= 80 and t.lower() not in ("zalo", "tìm kiếm", "thông tin hội thoại"):
									detected = t
									break
						except Exception:
							pass
				except Exception:
					pass

		if not detected:
			try:
				ti = self._findZaloTreeInterceptor()
				if ti:
					allTxt = ti.makeTextInfo(textInfos.POSITION_ALL).text or ""
					vbChat, _ = parseVirtualBufferChatText(allTxt)
					if vbChat:
						detected = vbChat
			except Exception:
				pass

		if not detected and fg:
			try:
				wName = getattr(fg, "name", None)
				if wName:
					detected = wName.strip()
			except Exception:
				pass

		if detected:
			self._cachedChatTitle = detected
			self._cachedChatTitleTime = now
		return detected or self._cachedChatTitle or "Zalo"

	def _getCurrentReadingObjectTextAndPoint(self):
		try:
			focus = api.getFocusObject()
		except Exception:
			focus = None

		try:
			ti = getattr(focus, "treeInterceptor", None) if focus else None
			if ti and not getattr(ti, "passThrough", False):
				info = ti.makeTextInfo(textInfos.POSITION_CARET)
				pt = None
				try:
					p = info.pointAtStart
					if p and p.x > 0 and p.y > 0:
						pt = (int(p.x), int(p.y))
				except Exception:
					pass
				objAtCaret = getattr(info, "NVDAObjectAtStart", None)
				lineInfo = info.copy()
				lineInfo.expand(textInfos.UNIT_LINE)
				lineText = (lineInfo.text or "").strip()
				if objAtCaret:
					objText = self._extractDeepText(objAtCaret, maxDepth=4, maxNodes=35)
					return objAtCaret, (objText or lineText), pt
				if lineText:
					return focus, lineText, pt
		except Exception:
			pass

		try:
			rev = api.getReviewPosition()
			if rev:
				pt = None
				try:
					p = rev.pointAtStart
					if p and p.x > 0 and p.y > 0:
						pt = (int(p.x), int(p.y))
				except Exception:
					pass
				objAtRev = getattr(rev, "NVDAObjectAtStart", None)
				if objAtRev:
					return objAtRev, self._extractDeepText(objAtRev, maxDepth=4, maxNodes=35), pt
		except Exception:
			pass

		try:
			nav = api.getNavigatorObject()
			if nav:
				return nav, self._extractDeepText(nav, maxDepth=4, maxNodes=35), None
		except Exception:
			pass

		if focus:
			return focus, self._extractDeepText(focus, maxDepth=4, maxNodes=35), None
		return None, "", None

	def _inspectRecalledBubbleAtCursor(self):
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		fgRect = self._getForegroundRect()
		chatTitle = self._getActiveChatTitle(forceRefresh=True)
		obj, directText, pt = self._getCurrentReadingObjectTextAndPoint()

		browseLines = []
		caretLineIdx = -1
		try:
			focus = api.getFocusObject()
			ti = getattr(focus, "treeInterceptor", None) if focus else None
			if ti and not getattr(ti, "passThrough", False):
				caret = ti.makeTextInfo(textInfos.POSITION_CARET)
				lineInfo = caret.copy()
				lineInfo.expand(textInfos.UNIT_LINE)
				curLine = (lineInfo.text or "").strip()

				beforeLines = []
				probe = lineInfo.copy()
				for _ in range(5):
					if not probe.move(textInfos.UNIT_LINE, -1):
						break
					p2 = probe.copy()
					p2.expand(textInfos.UNIT_LINE)
					t = (p2.text or "").strip()
					if t:
						beforeLines.insert(0, t)

				afterLines = []
				probe = lineInfo.copy()
				for _ in range(4):
					if not probe.move(textInfos.UNIT_LINE, 1):
						break
					p2 = probe.copy()
					p2.expand(textInfos.UNIT_LINE)
					t = (p2.text or "").strip()
					if t:
						afterLines.append(t)

				browseLines = beforeLines + ([curLine] if curLine else []) + afterLines
				caretLineIdx = len(beforeLines)
		except Exception:
			pass

		bubbleObj = obj
		bubbleText = directText or ""
		curr = obj
		for _ in range(4):
			if not curr:
				break
			try:
				loc = getattr(curr, "location", None)
				if loc and loc.height > 440:
					break
				t = self._extractDeepText(curr, maxDepth=5, maxNodes=60)
				if isRecalledText(t):
					bubbleObj = curr
					bubbleText = t
					if extractTimeFromText(t):
						break
				curr = getattr(curr, "parent", None)
			except Exception:
				break

		caretLineText = browseLines[caretLineIdx] if (0 <= caretLineIdx < len(browseLines)) else ""
		isRecalled = isRecalledText(bubbleText) or isRecalledText(directText) or isRecalledText(caretLineText)

		if not isRecalled and caretLineIdx > 0 and TIME_RE.fullmatch(caretLineText.strip()):
			if isRecalledText(browseLines[caretLineIdx - 1]):
				isRecalled = True
				bubbleText = f"{browseLines[caretLineIdx - 1]} | {caretLineText}"

		msgTime = extractTimeFromText(bubbleText) or extractTimeFromText(directText)
		if not msgTime and 0 <= caretLineIdx < len(browseLines):
			for offset in (0, 1, -1, 2):
				j = caretLineIdx + offset
				if 0 <= j < len(browseLines):
					t = extractTimeFromText(browseLines[j])
					if t:
						msgTime = t
						break

		dateGroup = extractDateGroupFromText(bubbleText)
		if not dateGroup and 0 <= caretLineIdx < len(browseLines):
			for j in range(caretLineIdx, -1, -1):
				dg = extractDateGroupFromText(browseLines[j])
				if dg:
					dateGroup = dg
					break

		prevAnchor = ""
		nextAnchor = ""
		if 0 <= caretLineIdx < len(browseLines):
			for j in range(caretLineIdx - 1, -1, -1):
				a = makeAnchor(browseLines[j])
				if a:
					prevAnchor = a
					break
			for j in range(caretLineIdx + 1, len(browseLines)):
				a = makeAnchor(browseLines[j])
				if a:
					nextAnchor = a
					break

		senderSide = "unknown"
		sender = extractSenderFromRecallText(bubbleText, chatTitle=chatTitle)
		combinedLow = (bubbleText + " " + directText).lower()
		if "bạn:" in combinedLow or "you:" in combinedLow or sender == "Bạn":
			senderSide = "self"
			sender = "Bạn"
			bounds = self._detectChatPaneBounds(fg, fgRect)
			if obj and bounds:
				_, _, r = self._resolveValidScreenPointForObject(obj, pt)
				if r and r[0] < bounds[0]:
					for seg in re.split(r"[\r\n|]+", bubbleText):
						segClean = seg.strip()
						if segClean and not isRecalledText(segClean) and "bạn:" not in segClean.lower() and not TIME_RE.search(segClean):
							if segClean.lower() not in ("vài giây", "vừa xong"):
								chatTitle = segClean
								break

		if senderSide == "unknown" and bubbleObj:
			senderSide = self._inferSenderSideFromContainer(bubbleObj, fgRect, fg=fg)
		if senderSide == "unknown" and pt and fgRect:
			bounds = self._detectChatPaneBounds(fg, fgRect)
			if bounds and bounds[0] <= pt[0] <= bounds[2]:
				senderSide = "self" if pt[0] >= (bounds[0] + bounds[2]) / 2.0 else "other"

		if not sender:
			if senderSide == "self":
				sender = "Bạn"
			elif not isGenericWindowTitle(chatTitle):
				sender = chatTitle

		msgId = self._extractMsgIdFromObject(bubbleObj or obj)

		return {
			"isRecalled": isRecalled,
			"rawText": bubbleText or directText or caretLineText,
			"msgTime": msgTime,
			"dateGroup": dateGroup,
			"senderSide": senderSide,
			"sender": sender,
			"chatTitle": chatTitle,
			"msgId": msgId,
			"prevAnchor": prevAnchor,
			"nextAnchor": nextAnchor,
		}

	# =========================================================================
	# NON-BLOCKING BACKGROUND DAEMON SCANNER (RUNS OFF MAIN THREAD!)
	# =========================================================================

	def _scheduleNextFastPulse(self, delayMs=520):
		if self._stopWorkerEvt.is_set():
			return
		try:
			if self._fastPulseTimer is not None:
				try:
					self._fastPulseTimer.Stop()
				except Exception:
					pass
			self._fastPulseTimer = wx.CallLater(delayMs, self._onFastMainThreadPulse)
		except Exception:
			pass

	def _onFastMainThreadPulse(self):
		"""
		Ultra-fast (<= 4ms budget) Main-Thread pulse:
		Runs inside NVDA's native STA thread so IA2 & C++ VirtualBuffer reads succeed 100% of the time
		with zero RPC_E_WRONG_THREAD errors and zero perceptible speech latency!
		"""
		if self._stopWorkerEvt.is_set():
			return
		try:
			if not self.popupMenuActive and not self._dialogOpen and self._isZaloForeground():
				self._pollComposerDraft()
				self._scanTickCount += 1
				self._fastScanForegroundZalo(budgetSec=0.006, includeSidebar=(self._scanTickCount % 2 == 0))
		except Exception as e:
			log.debugWarning(f"kZalo fast pulse error: {e}")
		finally:
			self._scheduleNextFastPulse(520)

	def _fastScanForegroundZalo(self, budgetSec=0.006, includeSidebar=True):
		if not self._scanLock.acquire(blocking=False):
			return 0
		try:
			deadline = time.monotonic() + budgetSec
			fg = api.getForegroundObject()
			fgRect = self._getForegroundRect()
			if not fg or not fgRect:
				return 0

			newlyRecalled = []
			capturedCount = 0

			# 1. C++ VirtualBuffer read (< 0.6ms): captures BOTH Left Sidebar previews AND Active Chat bubbles!
			vbChat, vbSidebarPairs, vbBubbles = self._collectSidebarAndChatFromVirtualBuffer()
			chatTitle = vbChat or self._getActiveChatTitle(forceRefresh=False)

			for sChat, sPreview in vbSidebarPairs:
				recSide = self.vault.ingestSidebarPreview(sChat, sPreview)
				if recSide:
					newlyRecalled.append(recSide)

			# 2. Fast cached #messageViewContainer tail walk (last 10 children only, <= 4ms!) for exact left/right senderSide & msgId!
			treeBubbles = self._fastHarvestCachedContainerTail(fg, fgRect, deadline)
			if treeBubbles:
				capturedCount = len(treeBubbles)
				newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, treeBubbles))
				if vbBubbles and len(vbBubbles) > len(treeBubbles):
					newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, vbBubbles))
			elif vbBubbles:
				capturedCount = len(vbBubbles)
				newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, vbBubbles))

			if includeSidebar and not vbSidebarPairs and time.monotonic() < deadline:
				newlyRecalled.extend(self._scanSidebarPreviews(fg, fgRect, deadline))

			if newlyRecalled:
				self._announceNewlyRecalledList(newlyRecalled)
			return capturedCount
		finally:
			self._scanLock.release()

	def _fastHarvestCachedContainerTail(self, fg, fgRect, deadline):
		bounds = self._detectChatPaneBounds(fg, fgRect)
		if not bounds:
			return []
		paneLeft, paneTop, paneRight, paneBottom = bounds
		paneW = paneRight - paneLeft
		if paneW < 180 or paneBottom <= paneTop + 40:
			return []

		msgContainer = self._msgContainerRef() if callable(self._msgContainerRef) else None
		# Validate cached container is still alive
		if msgContainer is not None:
			try:
				cloc = getattr(msgContainer, "location", None)
				if not cloc or cloc.width <= 0 or cloc.height <= 0:
					msgContainer = None
			except Exception:
				msgContainer = None

		# Discover container via a single center-pane hit-test if not cached yet
		if msgContainer is None and time.monotonic() <= deadline:
			try:
				desktop = api.getDesktopObject()
				if desktop:
					for ax, ay in (
						(paneLeft + int(paneW * 0.45), paneBottom - 50),
						(paneLeft + int(paneW * 0.25), paneBottom - 85),
					):
						if time.monotonic() > deadline:
							break
						hit = desktop.objectFromPoint(ax, ay)
						curr = hit
						for _ in range(10):
							if not curr or getattr(curr, "role", None) in (ROLE_DOCUMENT, ROLE_WINDOW):
								break
							attrs = getattr(curr, "IA2Attributes", None)
							idVal = str(attrs.get("id", "") or "").lower() if isinstance(attrs, dict) else ""
							cloc = getattr(curr, "location", None)
							if any(k in idVal for k in ("messageviewcontainer", "messageviewscroll", "messagelist", "chat-content")):
								msgContainer = curr
								break
							if cloc and cloc.height >= 200 and cloc.left >= paneLeft - 35 and cloc.left + cloc.width <= paneRight + 40:
								if getattr(curr, "childCount", 0) >= 2:
									msgContainer = curr
									break
							curr = getattr(curr, "parent", None)
						if msgContainer is not None:
							try:
								self._msgContainerRef = weakref.ref(msgContainer)
							except Exception:
								pass
							break
			except Exception:
				pass

		if msgContainer is None:
			return []

		rawRows = []
		try:
			child = getattr(msgContainer, "lastChild", None)
			steps = 0
			while child and steps < 12 and time.monotonic() <= deadline:
				steps += 1
				try:
					loc = getattr(child, "location", None)
					if loc and 12 <= loc.height <= 420 and loc.top >= paneTop - 35 and loc.top <= paneBottom + 25:
						txt = self._extractDeepText(child, maxDepth=5, maxNodes=40)
						if txt and (isRecalledText(txt) or not isSystemOrCallNoise(txt)):
							rawRows.append((loc.top, loc.left, loc.width, loc.height, child, txt))
				except Exception:
					pass
				try:
					child = getattr(child, "previous", None)
				except Exception:
					break
		except Exception:
			pass

		if not rawRows:
			return []

		rawRows.sort(key=lambda r: r[0])
		bubbles = []
		currentDate = ""
		for top, left, width, height, node, txt in rawRows:
			dg = extractDateGroupFromText(txt)
			if dg:
				currentDate = dg
				if not isRecalledText(txt) and not cleanMessageText(txt):
					continue
			recalledFlag = isRecalledText(txt)
			if not recalledFlag and (isSystemOrCallNoise(txt) or not cleanMessageText(txt)):
				continue
			side = self._inferSenderSideFromRect((left, top, width, height), fgRect, fg=fg)
			if side == "unknown":
				side = self._inferSenderSideFromContainer(node, fgRect, fg=fg)
			bubbles.append({
				"text": txt,
				"isRecalled": recalledFlag,
				"msgTime": extractTimeFromText(txt),
				"dateGroup": currentDate,
				"senderSide": side,
				"sender": "Bạn" if side == "self" else "",
				"msgId": self._extractMsgIdFromObject(node),
			})
		return bubbles

	def _announceNewlyRecalledList(self, newlyRecalled):
		if not newlyRecalled or not getConfig("autoAnnounceRecall", True):
			return

		def _speakOnMain():
			try:
				now = time.monotonic()
				for entry in newlyRecalled:
					key = f"{entry.get('uid')}|{entry.get('msgTime')}"
					if key == self._lastAutoAnnounceKey and (now - self._lastAutoAnnounceTime) <= 3.0:
						continue
					self._lastAutoAnnounceKey = key
					self._lastAutoAnnounceTime = now
					self._lastReadRecalledText = entry.get("text", "")
					self._lastReadRecalledTime = now
					tones.beep(1046, 50)
					ui.message("Phát hiện " + self._formatRecalledAnnouncement(entry, includeChat=False))
			except Exception:
				pass

		try:
			wx.CallAfter(_speakOnMain)
		except Exception:
			pass

	def _scanActiveZaloChatSafe(self, scanSidebar=False):
		if not self._scanLock.acquire(blocking=False):
			return 0
		self._isScanning = True
		capturedCount = 0
		try:
			deadline = time.monotonic() + 0.085
			fg = api.getForegroundObject()
			fgRect = self._getForegroundRect()
			if not fg or not fgRect:
				return 0

			chatTitle = self._getActiveChatTitle(forceRefresh=False)
			bubbles = self._collectVisibleChatBubblesFromTree(fg, fgRect, deadline)
			vbBubbles = self._collectVisibleChatBubblesFromVirtualBuffer()

			newlyRecalled = []
			if bubbles and vbBubbles:
				# Tree bubbles carry accurate left/right senderSide ('other' vs 'self')!
				newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, bubbles))
				if len(vbBubbles) > len(bubbles):
					newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, vbBubbles))
				capturedCount = max(len(bubbles), len(vbBubbles))
			elif bubbles:
				capturedCount = len(bubbles)
				newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, bubbles))
			elif vbBubbles:
				capturedCount = len(vbBubbles)
				newlyRecalled.extend(self.vault.ingestChatSnapshot(chatTitle, vbBubbles))

			if scanSidebar and time.monotonic() < deadline + 0.025:
				sidebarRecalled = self._scanSidebarPreviews(fg, fgRect, deadline + 0.025)
				if sidebarRecalled:
					newlyRecalled.extend(sidebarRecalled)

			if newlyRecalled:
				self._announceNewlyRecalledList(newlyRecalled)
		except Exception as e:
			log.debugWarning(f"kZalo scan safe error: {e}")
		finally:
			self._isScanning = False
			self._scanLock.release()
		return capturedCount

	def _findZaloTreeInterceptor(self):
		for getter in (api.getFocusObject, api.getNavigatorObject, api.getForegroundObject):
			try:
				obj = getter()
				if obj:
					ti = getattr(obj, "treeInterceptor", None)
					if ti:
						return ti
			except Exception:
				pass
		return None

	def _collectVisibleChatBubblesFromTree(self, fg, fgRect, deadline):
		bounds = self._detectChatPaneBounds(fg, fgRect)
		if not bounds:
			return []
		paneLeft, paneTop, paneRight, paneBottom = bounds
		paneW = paneRight - paneLeft
		if paneW < 200 or paneBottom <= paneTop + 40:
			return []

		try:
			desktop = api.getDesktopObject()
		except Exception:
			desktop = None
		if not desktop:
			return []

		# Probe 6 columns across the true measured chat pane so BOTH short incoming ('other') and short outgoing ('self') bubbles are hit!
		xCols = (
			paneLeft + max(52, int(paneW * 0.11)),  # Short 1-word incoming message from other person ("ok", "alo")
			paneLeft + int(paneW * 0.26),           # Medium incoming message from other person
			paneLeft + int(paneW * 0.48),           # Center / wide bubbles / date pills
			paneLeft + int(paneW * 0.72),           # Medium outgoing message
			paneRight - max(48, int(paneW * 0.10)), # Short outgoing message on right edge
		)
		stepY = max(26, (paneBottom - paneTop) // 16)
		rawRows = []
		seenBands = set()

		# STEP A: Direct #messageViewContainer child harvest (reads 100% of incoming & outgoing rows regardless of bubble width!)
		containerHarvested = False
		for ax, ay in (
			(paneLeft + int(paneW * 0.50), paneBottom - 45),
			(paneLeft + int(paneW * 0.22), paneBottom - 80),
			(paneRight - int(paneW * 0.18), paneBottom - 110),
		):
			if time.monotonic() > deadline or containerHarvested:
				break
			try:
				hit = desktop.objectFromPoint(ax, ay)
				curr = hit
				msgContainer = None
				for _ in range(10):
					if not curr or getattr(curr, "role", None) in (ROLE_DOCUMENT, ROLE_WINDOW):
						break
					attrs = getattr(curr, "IA2Attributes", None)
					idVal = str(attrs.get("id", "") or "").lower() if isinstance(attrs, dict) else ""
					cloc = getattr(curr, "location", None)
					if any(k in idVal for k in ("messageviewcontainer", "messageviewscroll", "messagelist", "chat-content")):
						msgContainer = curr
						break
					if cloc and cloc.height >= 240 and cloc.left >= paneLeft - 35:
						if getattr(curr, "childCount", 0) >= 2:
							msgContainer = curr
							break
					curr = getattr(curr, "parent", None)

				if msgContainer:
					child = getattr(msgContainer, "lastChild", None)
					steps = 0
					while child and steps < 28 and time.monotonic() <= deadline:
						steps += 1
						try:
							loc = getattr(child, "location", None)
							if loc and 12 <= loc.height <= 420 and loc.top >= paneTop - 35 and loc.top <= paneBottom + 25:
								txt = self._extractDeepText(child, maxDepth=6, maxNodes=60)
								if txt and len(txt) >= 1 and not any(k in txt.lower() for k in COMPOSER_BLACKLIST_KEYWORDS):
									bandKey = (loc.top // 14, txt[:40].lower())
									if bandKey not in seenBands:
										seenBands.add(bandKey)
										rawRows.append((loc.top, loc.left, loc.width, loc.height, child, txt))
						except Exception:
							pass
						try:
							child = getattr(child, "previous", None)
						except Exception:
							break
					if len(rawRows) >= 2:
						containerHarvested = True
			except Exception:
				pass

		# STEP B: Multi-column geometric hit-testing fallback
		for py in ([] if containerHarvested else range(paneBottom - 12, paneTop + 14, -stepY)):
			if time.monotonic() > deadline:
				break
			for px in xCols:
				if time.monotonic() > deadline:
					break
				try:
					hit = desktop.objectFromPoint(px, py)
					if not hit or getattr(hit, "role", None) in (ROLE_DOCUMENT, ROLE_WINDOW, ROLE_EDITABLETEXT):
						continue
					bubble = hit
					bestTxt = self._extractDeepText(hit, maxDepth=4, maxNodes=35)
					bestLoc = getattr(hit, "location", None)
					curr = getattr(hit, "parent", None)
					for _ in range(4):
						if not curr or getattr(curr, "role", None) in (ROLE_DOCUMENT, ROLE_WINDOW):
							break
						cloc = getattr(curr, "location", None)
						if not cloc or cloc.height > 360:
							break
						ct = self._extractDeepText(curr, maxDepth=5, maxNodes=45)
						if ct and len(ct) >= len(bestTxt):
							bubble = curr
							bestTxt = ct
							bestLoc = cloc
							if extractTimeFromText(ct):
								break
						curr = getattr(curr, "parent", None)

					if not bestTxt or len(bestTxt) < 1 or not bestLoc:
						continue
					if any(k in bestTxt.lower() for k in COMPOSER_BLACKLIST_KEYWORDS):
						continue
					bandKey = (bestLoc.top // 18, bestTxt[:40].lower())
					if bandKey in seenBands:
						continue
					seenBands.add(bandKey)
					rawRows.append((bestLoc.top, bestLoc.left, bestLoc.width, bestLoc.height, bubble, bestTxt))
				except Exception:
					pass

		if not rawRows:
			return []

		rawRows.sort(key=lambda r: (r[0], -len(r[5])))
		deduped = []
		for row in rawRows:
			top, left, width, height, node, txt = row
			if deduped:
				prevTop, prevLeft, prevW, prevH, prevNode, prevTxt = deduped[-1]
				if abs(top - prevTop) <= 18 and (txt in prevTxt or prevTxt in txt):
					if len(txt) > len(prevTxt):
						deduped[-1] = row
					continue
			deduped.append(row)

		bubbles = []
		currentDate = ""
		for top, left, width, height, node, txt in deduped:
			dg = extractDateGroupFromText(txt)
			if dg:
				currentDate = dg
				if not isRecalledText(txt) and not cleanMessageText(txt):
					continue
			recalledFlag = isRecalledText(txt)
			msgTime = extractTimeFromText(txt)
			side = self._inferSenderSideFromRect((left, top, width, height), fgRect, fg=fg)
			if side == "unknown":
				side = self._inferSenderSideFromContainer(node, fgRect, fg=fg)
			msgId = self._extractMsgIdFromObject(node)
			bubbles.append({
				"text": txt,
				"isRecalled": recalledFlag,
				"msgTime": msgTime,
				"dateGroup": currentDate,
				"senderSide": side,
				"sender": "Bạn" if side == "self" else "",
				"msgId": msgId,
			})
		return bubbles

	def _collectSidebarAndChatFromVirtualBuffer(self):
		try:
			ti = self._findZaloTreeInterceptor()
			if not ti:
				return "", [], []
			fullText = ti.makeTextInfo(textInfos.POSITION_ALL).text or ""
			if not fullText:
				return "", [], []
		except Exception:
			return "", [], []
		vbChat, sidebarPairs, bubbles = parseVirtualBufferSidebarAndChat(fullText)
		if vbChat:
			self._cachedChatTitle = vbChat
			self._cachedChatTitleTime = time.monotonic()
		return vbChat, sidebarPairs, bubbles

	def _collectVisibleChatBubblesFromVirtualBuffer(self):
		_, _, bubbles = self._collectSidebarAndChatFromVirtualBuffer()
		return bubbles

	def _scanSidebarPreviews(self, fg, fgRect, deadline):
		recalledFound = []
		fLeft, fTop, fWidth, fHeight = fgRect
		bounds = self._detectChatPaneBounds(fg, fgRect)
		try:
			desktop = api.getDesktopObject()
		except Exception:
			desktop = None
		if not desktop or fWidth < 400 or fHeight < 300:
			return recalledFound

		sidebarRight = bounds[0] if bounds else (fLeft + min(int(fWidth * 0.28), 380))
		px = fLeft + max(95, (sidebarRight - fLeft) // 2)
		startY = fTop + int(fHeight * 0.18)
		endY = fTop + int(fHeight * 0.85)
		stepY = max(56, (endY - startY) // 8)
		seenChats = set()

		for py in range(startY, endY, stepY):
			if time.monotonic() > deadline:
				break
			try:
				hit = desktop.objectFromPoint(px, py)
				if not hit:
					continue
				rowObj = hit
				curr = hit
				for _ in range(4):
					if not curr:
						break
					cloc = getattr(curr, "location", None)
					if cloc and 42 <= cloc.height <= 105 and cloc.width >= 130:
						rowObj = curr
						break
					curr = getattr(curr, "parent", None)
				txt = self._extractDeepText(rowObj, maxDepth=4, maxNodes=22)
				if not txt or "|" not in txt:
					continue
				chatName, preview = parseSidebarRowSegments(txt)
				if chatName and preview and chatName.lower() not in seenChats:
					seenChats.add(chatName.lower())
					recItem = self.vault.ingestSidebarPreview(chatName, preview)
					if recItem:
						recalledFound.append(recItem)
			except Exception:
				pass
		return recalledFound

	# =========================================================================
	# "THÊM" BUTTON DETECTION & POPUP TABLE ARROW NAVIGATION
	# =========================================================================

	def _isStandingOnThemButton(self):
		try:
			obj, txt, _ = self._getCurrentReadingObjectTextAndPoint()
			low = (txt or "").lower().strip()
			if low in ("thêm", "tùy chọn", "tuỳ chọn", "...", "more", "more options"):
				return True
			if any(low == f"nút {k}" or low.endswith(f" {k}") for k in ("thêm", "tùy chọn", "tuỳ chọn")):
				return True
			if obj:
				for attr in ("name", "description"):
					try:
						val = (getattr(obj, attr, "") or "").lower().strip()
						if val in ("thêm", "tùy chọn", "tuỳ chọn", "...", "more"):
							return True
					except Exception:
						pass
				try:
					ia2 = getattr(obj, "IA2Attributes", None)
					if isinstance(ia2, dict):
						titleVal = str(ia2.get("title", "") or "").lower().strip()
						if titleVal in ("thêm", "tùy chọn", "tuỳ chọn", "more"):
							return True
				except Exception:
					pass
		except Exception:
			pass
		return False

	def _resolveValidScreenPointForObject(self, obj, fallbackPoint=None):
		curr = obj
		for _ in range(5):
			if not curr:
				break
			try:
				loc = getattr(curr, "location", None)
				if loc and loc.width > 8 and loc.height > 8 and loc.height <= 480:
					cx = int(loc.left + loc.width // 2)
					cy = int(loc.top + loc.height // 2)
					return cx, cy, (loc.left, loc.top, loc.width, loc.height)
				curr = getattr(curr, "parent", None)
			except Exception:
				break

		if fallbackPoint:
			px, py = fallbackPoint
			return px, py, (px - 60, py - 16, 120, 32)
		return None, None, None

	def script_activateThemAndHookPopup(self, gesture):
		try:
			obj, _, pt = self._getCurrentReadingObjectTextAndPoint()
			cx, cy, _ = self._resolveValidScreenPointForObject(obj, pt)
			if not cx or not cy:
				cx, cy = 708, 445
			self.popupAnchor = (cx, cy)

			activated = False
			focus = api.getFocusObject()
			try:
				ti = getattr(focus, "treeInterceptor", None) if focus else None
				if ti and hasattr(ti, "script_activatePosition"):
					ti.script_activatePosition(gesture)
					activated = True
			except Exception:
				pass

			if not activated and obj:
				activated = self._activateObjectOrClickCenter(obj)
			if not activated:
				_asyncMouseClick(cx, cy, rightClick=False)

			wx.CallLater(165, self._enterPopupTableMode, (cx, cy))
		except Exception as e:
			log.debugWarning(f"kZalo activateThem error: {e}")

	def _scanRealOpenPopupItems(self, anchorPt=None):
		foundByCoord = {}
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None

		for node in self._iterSubtreeReverseAndForward(fg, maxDepth=12, maxNodes=850):
			try:
				if getattr(node, "role", None) in (ROLE_DOCUMENT, ROLE_WINDOW, ROLE_EDITABLETEXT):
					continue
				txt = self._extractObjectText(node).strip()
				if not txt or len(txt) > 45:
					continue
				low = txt.lower()
				if any(k in low for k in ALL_POPUP_ITEM_KEYWORDS):
					loc = getattr(node, "location", None)
					if loc and 12 <= loc.height <= 65 and 40 <= loc.width <= 320 and loc.top > 50:
						cy = int(loc.top + loc.height // 2)
						cx = int(loc.left + loc.width // 2)
						rowBucket = cy // 16
						if rowBucket not in foundByCoord:
							foundByCoord[rowBucket] = {
								"label": txt,
								"cx": cx,
								"cy": cy,
								"objRef": weakref.ref(node),
							}
			except Exception:
				pass

		if len(foundByCoord) < 4 and anchorPt:
			ax, ay = anchorPt
			try:
				desktop = api.getDesktopObject()
			except Exception:
				desktop = None
			if desktop:
				for dy in range(-260, 260, 16):
					for dx in (0, -40, 40, -80):
						px, py = ax + dx, ay + dy
						if py < 60:
							continue
						try:
							obj = desktop.objectFromPoint(px, py)
							if not obj:
								continue
							txt = self._extractObjectText(obj).strip()
							if not txt or len(txt) > 45:
								continue
							low = txt.lower()
							if any(k in low for k in ALL_POPUP_ITEM_KEYWORDS):
								loc = getattr(obj, "location", None)
								if loc and 12 <= loc.height <= 65 and 40 <= loc.width <= 320:
									cy = int(loc.top + loc.height // 2)
									cx = int(loc.left + loc.width // 2)
								else:
									cx, cy = px, py
								rowBucket = cy // 16
								if rowBucket not in foundByCoord:
									foundByCoord[rowBucket] = {
										"label": txt,
										"cx": cx,
										"cy": cy,
										"objRef": weakref.ref(obj),
									}
						except Exception:
							pass

		return sorted(foundByCoord.values(), key=lambda d: d["cy"])

	def _buildPopupItemsWithCalibration(self, anchorPt=None):
		items = self._scanRealOpenPopupItems(anchorPt)
		if len(items) >= 4:
			return items

		baseCx, baseAnchorY = (anchorPt if anchorPt else (708, 445))
		fgRect = self._getForegroundRect()
		midY = (fgRect[1] + int(fgRect[3] * 0.52)) if fgRect else 320

		if items:
			sample = items[-1]
			baseCx = sample["cx"]
			sampleLow = sample["label"].lower()
			matchedIdx = 7
			for idx, (_, kws) in enumerate(ZALO_POPUP_KNOWN_ITEMS):
				if any(k in sampleLow for k in kws):
					matchedIdx = idx
					break
			baseBottomY = sample["cy"] + (7 - matchedIdx) * 33
		else:
			baseBottomY = baseAnchorY if baseAnchorY >= midY else (baseAnchorY + 252)

		offsetsFromBottom = [-233, -197, -165, -133, -100, -68, -32, 0]
		calibrated = []
		for (label, _), dy in zip(ZALO_POPUP_KNOWN_ITEMS, offsetsFromBottom):
			calibrated.append({
				"label": label,
				"cx": baseCx,
				"cy": max(75, baseBottomY + dy),
				"objRef": None,
			})
		return calibrated

	def _enterPopupTableMode(self, anchorPt=None):
		if not self._isZaloForeground():
			return
		self.popupItems = self._buildPopupItemsWithCalibration(anchorPt or self.popupAnchor)
		if not self.popupItems:
			return

		if not self.popupMenuActive:
			self.popupMenuActive = True
			for key, actionName in self.POPUP_TABLE_COMMANDS.items():
				try:
					self.bindGesture(f"kb:{key}", actionName)
				except Exception:
					pass

		self.popupIndex = 0
		self._resetPopupTimer()
		tones.beep(987, 45)
		self._focusAndAnnouncePopupItem(self.popupIndex, prefix="Đã mở bảng Thêm: ")

	def _resetPopupTimer(self):
		if self.popupTimer is not None:
			try:
				self.popupTimer.Stop()
			except Exception:
				pass
		self.popupTimer = wx.CallLater(20000, lambda: self._exitPopupTableMode(silent=True))

	def _exitPopupTableMode(self, silent=False):
		if not self.popupMenuActive:
			return
		self.popupMenuActive = False
		self.popupItems = []
		if self.popupTimer is not None:
			try:
				self.popupTimer.Stop()
			except Exception:
				pass
			self.popupTimer = None
		for key in self.POPUP_TABLE_COMMANDS:
			try:
				self.removeGestureBinding(f"kb:{key}")
			except Exception:
				pass
		if not silent:
			tones.beep(440, 35)

	def _focusAndAnnouncePopupItem(self, idx, prefix=""):
		if not self.popupItems or idx < 0 or idx >= len(self.popupItems):
			return
		item = self.popupItems[idx]
		cx, cy = item["cx"], item["cy"]

		try:
			winUser.setCursorPos(cx, cy)
			mouseHandler.executeMouseMoveEvent(cx, cy)
		except Exception:
			pass

		liveLabel = item["label"]
		try:
			desktop = api.getDesktopObject()
			if desktop:
				hoveredObj = desktop.objectFromPoint(cx, cy)
				if hoveredObj:
					item["objRef"] = weakref.ref(hoveredObj)
					api.setNavigatorObject(hoveredObj)
					t = self._extractObjectText(hoveredObj).strip()
					if t and len(t) <= 45 and any(k in t.lower() for k in ALL_POPUP_ITEM_KEYWORDS):
						liveLabel = t
						item["label"] = t
		except Exception:
			pass

		ui.message(f"{prefix}{liveLabel}")

	def script_popupNextItem(self, gesture):
		if not self._isZaloForeground():
			self._exitPopupTableMode(silent=True)
			gesture.send()
			return
		self._resetPopupTimer()
		if not self.popupItems:
			self._exitPopupTableMode(silent=False)
			return
		self.popupIndex = (self.popupIndex + 1) % len(self.popupItems)
		self._focusAndAnnouncePopupItem(self.popupIndex)

	def script_popupPrevItem(self, gesture):
		if not self._isZaloForeground():
			self._exitPopupTableMode(silent=True)
			gesture.send()
			return
		self._resetPopupTimer()
		if not self.popupItems:
			self._exitPopupTableMode(silent=False)
			return
		self.popupIndex = (self.popupIndex - 1) % len(self.popupItems)
		self._focusAndAnnouncePopupItem(self.popupIndex)

	def script_popupActivateItem(self, gesture):
		if not self.popupItems or not (0 <= self.popupIndex < len(self.popupItems)):
			self._exitPopupTableMode(silent=True)
			return
		item = self.popupItems[self.popupIndex]
		label = item["label"]
		cx, cy = item["cx"], item["cy"]
		objRef = item.get("objRef")
		obj = objRef() if callable(objRef) else None

		if "thu hồi" in label.lower():
			self._scanActiveZaloChatSafe()

		self._exitPopupTableMode(silent=True)

		def _afterClick():
			if obj:
				try:
					obj.doAction()
				except Exception:
					pass
			tones.beep(1046, 60)
			ui.message(f"Đã chọn: {label}")
			if "thu hồi" in label.lower():
				wx.CallLater(550, self._scanActiveZaloChatSafe)

		_asyncMouseClick(cx, cy, rightClick=False, postCallback=_afterClick)

	def script_popupJumpAndRecall(self, gesture):
		for idx, item in enumerate(self.popupItems):
			if "thu hồi" in item["label"].lower():
				self.popupIndex = idx
				self.script_popupActivateItem(gesture)
				return
		self.script_popupActivateItem(gesture)

	def script_popupClose(self, gesture):
		self._exitPopupTableMode(silent=False)
		gesture.send()
		ui.message("Đã đóng bảng Thêm.")

	# =========================================================================
	# LAYERED COMMAND MODE (NVDA+J / NVDA+Alt+J) & DIRECT SHORTCUTS
	# =========================================================================

	def _enterLayer(self):
		if self.popupMenuActive:
			self._exitPopupTableMode(silent=True)
		if self.layerActive:
			self._resetLayerTimer()
			return
		self.layerActive = True
		tones.beep(880, 45)
		for key, actionName in self.LAYER_COMMANDS.items():
			try:
				self.bindGesture(f"kb:{key}", actionName)
			except Exception:
				pass
		self._resetLayerTimer()

	def _resetLayerTimer(self):
		if self.layerTimer is not None:
			try:
				self.layerTimer.Stop()
			except Exception:
				pass
		self.layerTimer = wx.CallLater(6000, self._onLayerTimeout)

	def _onLayerTimeout(self):
		if self.layerActive:
			self._exitLayer(silent=False)

	def _exitLayer(self, silent=False):
		if not self.layerActive:
			return
		self.layerActive = False
		if self.layerTimer is not None:
			try:
				self.layerTimer.Stop()
			except Exception:
				pass
			self.layerTimer = None
		for key in self.LAYER_COMMANDS:
			try:
				self.removeGestureBinding(f"kb:{key}")
			except Exception:
				pass
		if not silent:
			tones.beep(440, 35)

	@script(
		description="Kích hoạt chế độ phím đơn kZalo (nhấn NVDA+J rồi nhấn phím đơn R, L, S, I, U, A, E, C, V, M, W, O, H)",
		gesture="kb:NVDA+j"
	)
	def script_activateKZaloLayer(self, gesture):
		if bool(getConfig("onlyZaloLayer", False)) and not self._isZaloForeground():
			# Pass through cleanly if user restricted NVDA+J to Zalo windows only
			gesture.send()
			return
		if self.layerActive:
			self._exitLayer(silent=False)
			ui.message("Đã thoát kZalo.")
			return
		self._enterLayer()
		ui.message("kZalo")

	@script(
		description="Kích hoạt chế độ phím đơn kZalo (phím dự phòng NVDA+Alt+J)",
		gesture="kb:NVDA+alt+j"
	)
	def script_activateKZaloLayerAlt(self, gesture):
		if self.layerActive:
			self._exitLayer(silent=False)
			ui.message("Đã thoát kZalo.")
			return
		self._enterLayer()
		ui.message("kZalo")

	def script_cancelLayer(self, gesture):
		self._exitLayer(silent=False)
		ui.message("Đã hủy.")

	def script_layerHelp(self, gesture):
		self._exitLayer(silent=True)
		ui.message(
			"Phím đơn kZalo v5.1.0 sau khi nhấn NVDA+J (hoặc NVDA+Alt+J): "
			"R: Đọc nội dung gốc của tin nhắn thu hồi tại vị trí đang đứng (của đối phương hoặc của bạn, nhấn đúp để sao chép). "
			"L: Mở danh sách tin nhắn chống thu hồi. "
			"S: Quét ngay hội thoại hiện tại. "
			"I hoặc Enter: Mở bảng Thêm của tin nhắn rồi dùng Mũi tên Lên Xuống để chọn. "
			"U: Thu hồi nhanh tin nhắn đang đứng trong 1 bước. "
			"A: Nhận cuộc gọi. E: Kết thúc hoặc từ chối cuộc gọi. "
			"C: Gọi thoại. V: Gọi Video hoặc Bật tắt Camera. M: Bật tắt Mic. "
			"F: Chọn và gửi tệp lớn lên tới 2GB. W: Vào ô nhập tin nhắn. B: Đọc địa chỉ Cầu nối Multi-Device. O: Mở cài đặt kZalo. Escape: Hủy."
		)

	@script(
		description="Mở nhanh hộp thoại Cài đặt kZalo (Nhạc chuông cuộc gọi & Cầu nối Multi-Device)",
		gesture="kb:NVDA+alt+o"
	)
	def script_openKZaloSettings(self, gesture):
		self._exitLayer(silent=True)
		openKZaloSettingsDialog()

	@script(
		description="Đọc trạng thái và sao chép địa chỉ Cầu nối Multi-Device (1 tài khoản nhiều thiết bị)",
		gesture="kb:NVDA+alt+b"
	)
	def script_announceWebBridgeStatus(self, gesture):
		self._exitLayer(silent=True)
		try:
			from .settings import setConfig
			if self._webBridge is not None and self._webBridge.isRunning:
				url = self._webBridge.getAccessUrl()
				pin = str(getConfig("webBridgePin", "1234") or "1234")
				api.copyToClip(url)
				tones.beep(1046, 55)
				ui.message(f"Cầu nối Multi-Device đang bật tại địa chỉ {url}, mã PIN {pin}. Đã sao chép địa chỉ vào bộ nhớ tạm.")
			else:
				# Enable on the fly if user presses NVDA+J -> B while off!
				setConfig("webBridgeEnabled", True)
				self._syncWebBridgeState()
				if self._webBridge is not None and self._webBridge.isRunning:
					url = self._webBridge.getAccessUrl()
					pin = str(getConfig("webBridgePin", "1234") or "1234")
					api.copyToClip(url)
					tones.beep(1046, 65)
					ui.message(f"Đã bật Cầu nối Multi-Device tại {url}, mã PIN {pin}. Đã sao chép địa chỉ vào bộ nhớ tạm.")
				else:
					ui.message("Không thể khởi động Cầu nối Multi-Device. Vui lòng kiểm tra cổng kết nối trong cài đặt kZalo.")
		except Exception as e:
			log.debugWarning(f"kZalo announceWebBridgeStatus error: {e}")

	# =========================================================================
	# AUTOMATIC EVENT-BASED ANTI-RECALL CAPTURE
	# =========================================================================

	def _isComposerOrNonMessageNode(self, obj, fgRect=None, fg=None):
		if not obj:
			return True
		try:
			if getattr(obj, "role", None) in (ROLE_EDITABLETEXT, ROLE_DOCUMENT, ROLE_POPUPMENU, ROLE_MENU, ROLE_MENUITEM):
				return True
			curr = obj
			for _ in range(5):
				if not curr:
					break
				if getattr(curr, "role", None) == ROLE_EDITABLETEXT:
					return True
				txt = (getattr(curr, "name", "") or "") + " " + (getattr(curr, "description", "") or "")
				txtLow = txt.lower()
				if any(k in txtLow for k in COMPOSER_BLACKLIST_KEYWORDS):
					return True
				ia2 = getattr(curr, "IA2Attributes", None)
				if isinstance(ia2, dict):
					idVal = str(ia2.get("id", "") or "").lower()
					clsVal = str(ia2.get("class", "") or "").lower()
					if "input" in idVal or "composer" in idVal or "richinput" in idVal or "input" in clsVal:
						return True
				curr = getattr(curr, "parent", None)

			cx, cy, rect = self._resolveValidScreenPointForObject(obj)
			if not rect:
				return True
			_, rTop, rWidth, rHeight = rect
			if rHeight <= 0 or rHeight > 600 or rWidth <= 0:
				return True

			bounds = self._detectChatPaneBounds(fg, fgRect) if fgRect else None
			if bounds:
				paneLeft, paneTop, paneRight, paneBottom = bounds
				if rTop >= paneBottom + 6:
					return True
				if rTop < paneTop - 12:
					return True
				if cx < paneLeft - 8:
					return True
				if cx > paneRight + 8:
					return True
			return False
		except Exception:
			return True

	def _getForegroundRect(self):
		try:
			fg = api.getForegroundObject()
			if fg and getattr(fg, "location", None):
				loc = fg.location
				return (loc.left, loc.top, loc.width, loc.height)
		except Exception:
			pass
		return None

	def _tryCaptureSidebarRowNode(self, obj, fgRect, fg):
		"""Captures real-time incoming messages & recalls from Zalo's Left Conversation Sidebar on nameChange/show!"""
		try:
			if not obj or not fgRect:
				return
			bounds = self._detectChatPaneBounds(fg, fgRect)
			if not bounds:
				return
			paneLeft = bounds[0]
			cx, cy, rect = self._resolveValidScreenPointForObject(obj)
			if not cx or not rect:
				return
			if not (fgRect[0] + 42 <= cx < paneLeft - 4):
				return
			# Walk up to the conversation row container (height 40..115px)
			rowObj = obj
			curr = obj
			for _ in range(4):
				if not curr:
					break
				cloc = getattr(curr, "location", None)
				if cloc and 40 <= cloc.height <= 115 and cloc.width >= 120:
					rowObj = curr
					break
				curr = getattr(curr, "parent", None)
			rawRow = self._extractDeepText(rowObj, maxDepth=4, maxNodes=22)
			chatName, preview = parseSidebarRowSegments(rawRow)
			if chatName and preview:
				recItem = self.vault.ingestSidebarPreview(chatName, preview)
				if recItem:
					self._announceNewlyRecalledList([recItem])
		except Exception:
			pass

	def _processZaloObjectForVault(self, obj, announceIfRecalled=False):
		if not self._isZaloObject(obj):
			return
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		fgRect = self._getForegroundRect()
		# Check if event fired inside Left Conversation Sidebar first!
		self._tryCaptureSidebarRowNode(obj, fgRect, fg)

		isMsgNode = not self._isComposerOrNonMessageNode(obj, fgRect, fg=fg)
		text = self._extractDeepText(obj, maxDepth=4, maxNodes=40)
		if not text:
			return

		if isMsgNode and len(text) >= 2 and text.lower().strip() not in ("thêm", "..."):
			try:
				self._lastMessageRef = weakref.ref(obj)
			except Exception:
				self._lastMessageRef = None

		chatTitle = self._getActiveChatTitle(forceRefresh=False)
		msgId = self._extractMsgIdFromObject(obj)
		side = self._inferSenderSideFromContainer(obj, fgRect, fg=fg) if isMsgNode else "unknown"

		if isRecalledText(text):
			if announceIfRecalled:
				matched, conf = self.vault.findMatchForRecalledBubble(
					recalledText=text,
					chatTitle=chatTitle,
					senderSide=side,
					msgId=msgId,
				)
				if matched and conf >= 35:
					key = f"{matched.get('uid')}|{matched.get('msgTime')}"
					now = time.monotonic()
					if key != self._lastAutoAnnounceKey or (now - self._lastAutoAnnounceTime) > 2.5:
						self._lastAutoAnnounceKey = key
						self._lastAutoAnnounceTime = now
						self._lastReadRecalledText = matched.get("text", "")
						self._lastReadRecalledTime = now
						tones.beep(1046, 45)
						ui.message(self._formatRecalledAnnouncement(matched))
		else:
			if isMsgNode:
				self.vault.captureMessage(
					rawText=text,
					sender="Bạn" if side == "self" else "",
					senderSide=side,
					chatTitle=chatTitle,
					msgId=msgId,
					source="event",
				)

	def event_gainFocus(self, obj, nextHandler):
		try:
			if not self._isZaloObject(obj) and not self._isZaloForeground():
				if self.popupMenuActive:
					self._exitPopupTableMode(silent=True)
				if self.layerActive:
					self._exitLayer(silent=True)
			else:
				self._processZaloObjectForVault(obj, announceIfRecalled=True)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_BecomeNavigatorObject(self, obj, nextHandler, isFocus=False):
		try:
			self._processZaloObjectForVault(obj, announceIfRecalled=not isFocus)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_nameChange(self, obj, nextHandler):
		try:
			if self._isZaloObject(obj):
				self._processZaloObjectForVault(obj, announceIfRecalled=False)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_liveRegionChange(self, obj, nextHandler):
		try:
			if self._isZaloObject(obj):
				self._processZaloObjectForVault(obj, announceIfRecalled=False)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_valueChange(self, obj, nextHandler):
		try:
			if self._isZaloObject(obj):
				if self._isStandingInComposer(obj):
					self._pollComposerDraft()
				else:
					self._processZaloObjectForVault(obj, announceIfRecalled=False)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_caret(self, obj, nextHandler):
		try:
			if self._isZaloObject(obj) and self._isStandingInComposer(obj):
				self._pollComposerDraft()
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def _capturePossibleZaloToastOrLiveBubble(self, obj):
		"""
		Cleanly separates:
		  1) OS / Zalo background Toast Notifications -> ingestToastNotification
		  2) Live DOM message bubbles inserted inside active Zalo chat -> _processZaloObjectForVault
		Prevents multi-line incoming messages ('Nội dung | 21:40') from being misparsed as toast sender names!
		"""
		if not obj:
			return
		appName = self._getAppNameSafe(obj)
		isZalo = appName in ("zalo", "zalocall") or appName.startswith("zalo")
		isToastHost = any(h in appName for h in ("shellexperiencehost", "explorer", "applicationframehost", "shellhost"))
		if not (isZalo or isToastHost):
			return

		if isZalo and self._isZaloForeground():
			# Inside active Zalo window: treat as live DOM bubble so incoming messages from 'other' are captured accurately!
			self._processZaloObjectForVault(obj, announceIfRecalled=False)
			return

		txt = self._extractDeepText(obj, maxDepth=4, maxNodes=30)
		if not txt:
			return
		if isToastHost and "zalo" not in txt.lower():
			return
		self.vault.ingestToastNotification(txt)

	def event_alert(self, obj, nextHandler):
		try:
			self._capturePossibleZaloToastOrLiveBubble(obj)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_show(self, obj, nextHandler):
		try:
			self._capturePossibleZaloToastOrLiveBubble(obj)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	# =========================================================================
	# SUBTREE TRAVERSAL + HOVER / CLICK HELPERS
	# =========================================================================

	def _iterSubtreeForward(self, rootObj, maxDepth=10, maxNodes=550):
		if not rootObj:
			return
		queue = collections.deque([(rootObj, 0)])
		visited = 0
		while queue and visited < maxNodes:
			node, depth = queue.popleft()
			if not node:
				continue
			visited += 1
			yield node
			if depth < maxDepth:
				try:
					child = getattr(node, "firstChild", None)
					cnt = 0
					while child and visited + cnt < maxNodes and cnt < 60:
						queue.append((child, depth + 1))
						child = getattr(child, "next", None)
						cnt += 1
				except Exception:
					pass

	def _iterSubtreeReverseAndForward(self, rootObj, maxDepth=11, maxNodes=800):
		if not rootObj:
			return
		queue = collections.deque([(rootObj, 0)])
		visited = 0
		while queue and visited < maxNodes:
			node, depth = queue.popleft()
			if not node:
				continue
			visited += 1
			yield node
			if depth < maxDepth:
				try:
					child = getattr(node, "lastChild", None)
					if child:
						cnt = 0
						while child and visited + cnt < maxNodes and cnt < 60:
							queue.append((child, depth + 1))
							child = getattr(child, "previous", None)
							cnt += 1
					else:
						child = getattr(node, "firstChild", None)
						cnt = 0
						while child and visited + cnt < maxNodes and cnt < 60:
							queue.append((child, depth + 1))
							child = getattr(child, "next", None)
							cnt += 1
				except Exception:
					pass

	def _iterSubtree(self, rootObj, maxDepth=8, maxNodes=450):
		return self._iterSubtreeReverseAndForward(rootObj, maxDepth=maxDepth, maxNodes=maxNodes)

	def _findZaloWindows(self):
		zaloObjects = []
		try:
			desktop = api.getDesktopObject()
			if not desktop:
				return zaloObjects
			child = getattr(desktop, "firstChild", None)
			steps = 0
			while child and steps < 80:
				steps += 1
				try:
					name = (getattr(child, "name", "") or "").lower()
					appName = self._getAppNameSafe(child)
					if appName not in NON_ZALO_APP_BLACKLIST and (
						"zalo" in appName
						or "cuộc gọi" in name
						or "incoming call" in name
						or (appName in BROWSER_APP_NAMES and self._isBrowserShowingZaloWeb(child))
					):
						zaloObjects.append(child)
				except Exception:
					pass
				try:
					child = getattr(child, "next", None)
				except Exception:
					break
		except Exception:
			pass
		return zaloObjects

	def _findControlByKeywords(self, roots, keywords, roles=None, maxDepth=9):
		if not isinstance(roots, (list, tuple)):
			roots = [roots]
		kwLower = [k.lower() for k in keywords]
		for root in roots:
			if not root:
				continue
			for node in self._iterSubtreeReverseAndForward(root, maxDepth=maxDepth, maxNodes=600):
				try:
					if roles and getattr(node, "role", None) not in roles:
						continue
					text = self._extractObjectText(node).lower()
					ia2 = getattr(node, "IA2Attributes", None)
					if isinstance(ia2, dict):
						for attrVal in ia2.values():
							text += " " + str(attrVal).lower()
					if any(k in text for k in kwLower):
						return node
				except Exception:
					pass
		return None

	def _activateObjectOrClickCenter(self, obj, rightClick=False):
		if not obj:
			return False
		if not rightClick:
			try:
				obj.doAction()
				return True
			except Exception:
				pass
		return self._clickObjectRect(obj, rightClick=rightClick)

	def _hoverRect(self, rect):
		try:
			if not rect:
				return False
			left, top, width, height = rect
			if width <= 0 or height <= 0:
				return False
			cx = int(left + width // 2)
			cy = int(top + height // 2)
			winUser.setCursorPos(cx, cy)
			mouseHandler.executeMouseMoveEvent(cx, cy)
			return True
		except Exception:
			return False

	def _clickRect(self, rect, rightClick=False, offsetXRatio=0.5, offsetYRatio=0.5):
		try:
			if not rect:
				return False
			left, top, width, height = rect
			if width <= 0 or height <= 0:
				return False
			cx = int(left + int(width * offsetXRatio))
			cy = int(top + int(height * offsetYRatio))
			_asyncMouseClick(cx, cy, rightClick=rightClick)
			return True
		except Exception:
			return False

	def _clickObjectRect(self, obj, rightClick=False, offsetXRatio=0.5, offsetYRatio=0.5):
		try:
			_, _, rect = self._resolveValidScreenPointForObject(obj)
			if not rect:
				return False
			return self._clickRect(rect, rightClick, offsetXRatio, offsetYRatio)
		except Exception:
			return False

	def _clickRelativeInWindow(self, winObj, xRatio, yRatio):
		try:
			loc = getattr(winObj, "location", None)
			if not loc or loc.width <= 0 or loc.height <= 0:
				return False
			try:
				winObj.setFocus()
			except Exception:
				pass
			return self._clickRect((loc.left, loc.top, loc.width, loc.height), False, xRatio, yRatio)
		except Exception:
			return False

	# =========================================================================
	# 1. OPEN "THÊM" POPUP MENU (NVDA+J -> I) & QUICK RECALL (NVDA+J -> U)
	# =========================================================================

	def _findTargetMessageAndRect(self):
		try:
			fg = api.getForegroundObject()
		except Exception:
			fg = None
		fgRect = self._getForegroundRect()
		obj, _, pt = self._getCurrentReadingObjectTextAndPoint()

		if obj and not self._isComposerOrNonMessageNode(obj, fgRect, fg=fg):
			cx, cy, rect = self._resolveValidScreenPointForObject(obj, pt)
			if cx and cy:
				return obj, cx, cy, rect

		bounds = self._detectChatPaneBounds(fg, fgRect) if fgRect else None
		if pt and bounds:
			paneLeft, paneTop, paneRight, paneBottom = bounds
			if paneLeft <= pt[0] <= paneRight and paneTop <= pt[1] < paneBottom:
				return obj, pt[0], pt[1], (pt[0] - 80, pt[1] - 18, 160, 36)

		lastObj = self._lastMessageRef() if callable(self._lastMessageRef) else None
		if lastObj and not self._isComposerOrNonMessageNode(lastObj, fgRect, fg=fg):
			cx, cy, rect = self._resolveValidScreenPointForObject(lastObj)
			if cx and cy:
				return lastObj, cx, cy, rect

		if fg:
			candidates = []
			for node in self._iterSubtreeReverseAndForward(fg, maxDepth=9, maxNodes=500):
				try:
					if getattr(node, "role", None) in (ROLE_LISTITEM, ROLE_STATICTEXT, ROLE_GROUPING, ROLE_SECTION) and not self._isComposerOrNonMessageNode(node, fgRect, fg=fg):
						cx, cy, rect = self._resolveValidScreenPointForObject(node)
						if cx and cy:
							candidates.append((cy, node, cx, cy, rect))
				except Exception:
					pass
			if candidates:
				candidates.sort(key=lambda x: x[0], reverse=True)
				_, bestNode, bCx, bCy, bRect = candidates[0]
				return bestNode, bCx, bCy, bRect

		if fgRect:
			fLeft, fTop, fWidth, fHeight = fgRect
			fx = fLeft + int(fWidth * 0.62)
			fy = fTop + int(fHeight * 0.68)
			return None, fx, fy, (fx - 90, fy - 20, 180, 40)

		return None, 660, 420, (570, 400, 180, 40)

	def _openThemPopupOnScreen(self, onOpenedCallback=None):
		targetObj, cx, cy, rect = self._findTargetMessageAndRect()
		self._hoverRect(rect)

		def _step2():
			nonlocal cx, cy
			try:
				if self._isStandingOnThemButton() and targetObj:
					self._clickRect(rect, rightClick=False)
					try:
						targetObj.doAction()
					except Exception:
						pass
					self.popupAnchor = (cx, cy)
					if callable(onOpenedCallback):
						wx.CallLater(155, onOpenedCallback, (cx, cy))
					return

				p1 = getattr(targetObj, "parent", None) if targetObj else None
				p2 = getattr(p1, "parent", None) if p1 else None
				moreBtn = self._findControlByKeywords([targetObj, p1, p2], MENU_MORE_KEYWORDS, roles=(ROLE_BUTTON, ROLE_MENUITEM), maxDepth=4)
				if moreBtn:
					mCx, mCy, mRect = self._resolveValidScreenPointForObject(moreBtn)
					if mCx and mCy:
						cx, cy = mCx, mCy
						self._clickRect(mRect, rightClick=False)
					try:
						moreBtn.doAction()
					except Exception:
						pass
				else:
					self._clickRect(rect, rightClick=True, offsetXRatio=0.45, offsetYRatio=0.50)

				self.popupAnchor = (cx, cy)
				if callable(onOpenedCallback):
					wx.CallLater(155, onOpenedCallback, (cx, cy))
			except Exception as e:
				log.debugWarning(f"kZalo _openThemPopupOnScreen error: {e}")

		wx.CallLater(90, _step2)

	def script_openMessageMenu(self, gesture):
		self._exitLayer(silent=True)
		self._openThemPopupOnScreen(onOpenedCallback=self._enterPopupTableMode)

	def script_quickRecallMessage(self, gesture):
		self._exitLayer(silent=True)
		self._scanActiveZaloChatSafe()

		def _doRecall(anchorPt):
			try:
				items = self._buildPopupItemsWithCalibration(anchorPt)
				for item in items:
					if "thu hồi" in item["label"].lower():
						cx, cy = item["cx"], item["cy"]
						objRef = item.get("objRef")
						obj = objRef() if callable(objRef) else None

						def _afterRecallClick():
							if obj:
								try:
									obj.doAction()
								except Exception:
									pass
							tones.beep(1046, 70)
							ui.message("Đã thu hồi tin nhắn.")
							wx.CallLater(550, self._scanActiveZaloChatSafe)

						_asyncMouseClick(cx, cy, rightClick=False, postCallback=_afterRecallClick)
						return
			except Exception as e:
				log.debugWarning(f"kZalo _doRecall error: {e}")

		self._openThemPopupOnScreen(onOpenedCallback=_doRecall)

	# =========================================================================
	# 2. DIRECT & LAYER ANTI-RECALL SCRIPTS (NVDA+Alt+R, NVDA+Alt+L, NVDA+J -> R/L/S)
	# =========================================================================

	def _formatRecalledAnnouncement(self, item, includeChat=False):
		side = item.get("senderSide", "unknown")
		sender = item.get("sender", "")
		chatName = item.get("chat", "")
		msgTime = item.get("msgTime", "")
		dateGroup = item.get("dateGroup", "")
		text = item.get("text", "")

		if side == "self" or sender.lower() == "bạn":
			who = "tin nhắn thu hồi của bạn"
		elif sender and not isGenericWindowTitle(sender):
			who = f"tin nhắn thu hồi của {sender}"
		elif chatName and not isGenericWindowTitle(chatName):
			who = f"tin nhắn thu hồi của {chatName}"
		else:
			who = "tin nhắn thu hồi của đối phương"

		whoCap = who[0].upper() + who[1:]
		whenParts = []
		if msgTime:
			whenParts.append(f"lúc {msgTime}")
		if dateGroup and dateGroup.lower() != "hôm nay":
			whenParts.append(dateGroup)
		whenStr = (" " + " ".join(whenParts)) if whenParts else ""

		chatStr = ""
		if includeChat and chatName and not isGenericWindowTitle(chatName) and chatName.lower() not in who.lower():
			chatStr = f" trong {chatName}"

		return f"{whoCap}{whenStr}{chatStr}: {text}"

	@script(
		description="Đọc ngay nội dung gốc của tin nhắn thu hồi (của đối phương hoặc của bạn); nhấn đúp để sao chép",
		gesture="kb:NVDA+alt+r"
	)
	def script_readRecalledMessages(self, gesture):
		self._exitLayer(silent=True)

		now = time.monotonic()
		if (
			(scriptHandler.getLastScriptRepeatCount() >= 1 or (now - self._lastReadRecalledTime) <= 1.5)
			and self._lastReadRecalledText
		):
			api.copyToClip(self._lastReadRecalledText)
			tones.beep(1318, 50)
			ui.message("Đã sao chép nội dung tin nhắn thu hồi.")
			self._lastReadRecalledTime = 0.0
			return

		if self._isZaloForeground():
			self._scanActiveZaloChatSafe()

		ctx = self._inspectRecalledBubbleAtCursor() if self._isZaloForeground() else {"isRecalled": False, "chatTitle": ""}

		if ctx.get("isRecalled"):
			matched, conf = self.vault.findMatchForRecalledBubble(
				recalledText=ctx.get("rawText", ""),
				chatTitle=ctx.get("chatTitle", ""),
				msgTime=ctx.get("msgTime", ""),
				dateGroup=ctx.get("dateGroup", ""),
				senderSide=ctx.get("senderSide", "unknown"),
				sender=ctx.get("sender", ""),
				msgId=ctx.get("msgId", ""),
				prevAnchor=ctx.get("prevAnchor", ""),
				nextAnchor=ctx.get("nextAnchor", ""),
			)
			if matched:
				self._lastReadRecalledText = matched.get("text", "")
				self._lastReadRecalledTime = now
				tones.beep(1046, 55)
				try:
					speech.cancelSpeech()
				except Exception:
					pass
				ui.message(self._formatRecalledAnnouncement(matched, includeChat=False))
				return

			side = ctx.get("senderSide", "unknown")
			whoStr = " của bạn" if side == "self" else (f" của {ctx.get('sender')}" if ctx.get("sender") else " của đối phương")
			timeStr = f" lúc {ctx.get('msgTime')}" if ctx.get("msgTime") else ""
			chatRecalled = self.vault.getRecentRecalled(10, chatTitle=ctx.get("chatTitle", ""))
			extra = (
				f" Hội thoại này hiện có {len(chatRecalled)} tin thu hồi đã lưu, nhấn NVDA+J rồi L để xem danh sách."
				if chatRecalled else ""
			)
			tones.beep(440, 60)
			ui.message(
				f"Tin nhắn thu hồi{whoStr}{timeStr} chưa có bản lưu vì bị thu hồi trước khi kZalo ghi nhận.{extra}"
			)
			return

		activeChat = ctx.get("chatTitle", "")
		chatRecalled = self.vault.getRecentRecalled(3, chatTitle=activeChat) if activeChat else []
		if chatRecalled:
			self._lastReadRecalledText = chatRecalled[0].get("text", "")
			self._lastReadRecalledTime = now
			tones.beep(1046, 55)
			parts = [self._formatRecalledAnnouncement(it, includeChat=False) for it in chatRecalled]
			ui.message(" | ".join(parts))
			return

		allRecalled = self.vault.getRecentRecalled(3)
		if allRecalled:
			self._lastReadRecalledText = allRecalled[0].get("text", "")
			self._lastReadRecalledTime = now
			tones.beep(1046, 55)
			parts = [self._formatRecalledAnnouncement(it, includeChat=True) for it in allRecalled]
			ui.message(" | ".join(parts))
			return

		totalTracked = len(self.vault.messages)
		if totalTracked > 0:
			ui.message(
				f"Chưa ghi nhận tin nhắn bị thu hồi nào. kZalo đang bảo vệ {totalTracked} tin nhắn, nhấn NVDA+J rồi L để xem danh sách."
			)
		else:
			ui.message("Chưa ghi nhận tin nhắn thu hồi nào trong phiên này.")

	@script(
		description="Mở hộp thoại Danh sách tin nhắn chống thu hồi của kZalo",
		gesture="kb:NVDA+alt+l"
	)
	def script_openVaultDialog(self, gesture):
		self._exitLayer(silent=True)
		if self._isZaloForeground():
			self._scanActiveZaloChatSafe(scanSidebar=True)
		currentChat = self._getActiveChatTitle(forceRefresh=False) if self._isZaloForeground() else ""

		def _show():
			if self._dialogOpen:
				return
			self._dialogOpen = True
			try:
				gui.mainFrame.prePopup()
				dlg = KZaloVaultDialog(
					gui.mainFrame,
					self.vault,
					currentChat=currentChat,
					onRescan=lambda: self._scanActiveZaloChatSafe(scanSidebar=True),
				)
				dlg.Raise()
				dlg.ShowModal()
				dlg.Destroy()
			except Exception as e:
				log.debugWarning(f"kZalo openVaultDialog error: {e}")
			finally:
				try:
					gui.mainFrame.postPopup()
				except Exception:
					pass
				self._dialogOpen = False

		wx.CallAfter(_show)

	def script_scanCurrentChatNow(self, gesture):
		self._exitLayer(silent=True)
		if not self._isZaloForeground():
			ui.message("Vui lòng mở cửa sổ Zalo trước khi quét.")
			return
		self._cachedChatTitle = ""
		count = self._scanActiveZaloChatSafe(scanSidebar=True)
		chatName = self._getActiveChatTitle(forceRefresh=False)
		tones.beep(880, 45)
		recentChat = self.vault.getRecentMessages(1, chatTitle=chatName)
		lastPreview = f" Tin gần nhất: {recentChat[0].get('text', '')[:60]}." if recentChat else ""
		ui.message(
			f"Đã quét hội thoại {chatName}: nhận diện {count} bong bóng hiển thị, tổng cộng {len(self.vault.messages)} tin đã lưu và {len(self.vault.recalledHistory)} tin thu hồi.{lastPreview}"
		)

	# =========================================================================
	# 3. CALL & CAMERA CONTROLS (A, E, C, V, M) + IMMEDIATE RINGTONE STOP + INPUT FOCUS (W)
	# =========================================================================

	def script_answerCall(self, gesture):
		self._exitLayer(silent=True)
		# Stop custom ringtone immediately the instant user answers!
		try:
			getRingtonePlayer().stopIncomingRing()
		except Exception:
			pass

		try:
			windows = self._findZaloWindows() or [api.getForegroundObject()]
			btn = self._findControlByKeywords(windows, CALL_ACCEPT_KEYWORDS, roles=(ROLE_BUTTON, ROLE_LINK))
			if btn and self._activateObjectOrClickCenter(btn):
				tones.beep(1046, 80)
				ui.message("Đã nhận cuộc gọi Zalo.")
				return

			for w in windows:
				if not w:
					continue
				try:
					wName = (getattr(w, "name", "") or "").lower()
					appName = self._getAppNameSafe(w)
					if "zalocall" in appName or "cuộc gọi" in wName or "call" in wName:
						if self._clickRelativeInWindow(w, 0.68, 0.84):
							tones.beep(1046, 80)
							ui.message("Đã nhận cuộc gọi trên cửa sổ Zalo Call.")
							return
				except Exception:
					pass
		except Exception as e:
			log.debugWarning(f"kZalo script_answerCall error: {e}")
		ui.message("Không tìm thấy cuộc gọi Zalo đang đổ chuông.")

	def script_endOrRejectCall(self, gesture):
		self._exitLayer(silent=True)
		# Stop custom ringtone immediately the instant user rejects or hangs up!
		try:
			getRingtonePlayer().stopIncomingRing()
		except Exception:
			pass

		try:
			windows = self._findZaloWindows() or [api.getForegroundObject()]
			btn = self._findControlByKeywords(windows, CALL_REJECT_KEYWORDS, roles=(ROLE_BUTTON, ROLE_LINK))
			if btn and self._activateObjectOrClickCenter(btn):
				tones.beep(523, 80)
				ui.message("Đã kết thúc hoặc từ chối cuộc gọi Zalo.")
				return

			for w in windows:
				if not w:
					continue
				try:
					wName = (getattr(w, "name", "") or "").lower()
					appName = self._getAppNameSafe(w)
					if "zalocall" in appName or "cuộc gọi" in wName or "call" in wName:
						if self._clickRelativeInWindow(w, 0.50, 0.88):
							tones.beep(523, 80)
							ui.message("Đã kết thúc cuộc gọi trên cửa sổ Zalo Call.")
							return
				except Exception:
					pass
		except Exception as e:
			log.debugWarning(f"kZalo script_endOrRejectCall error: {e}")
		ui.message("Không tìm thấy cuộc gọi Zalo đang diễn ra.")

	def script_startAudioCall(self, gesture):
		self._exitLayer(silent=True)
		try:
			fg = api.getForegroundObject()
			btn = self._findControlByKeywords([fg] + self._findZaloWindows(), CALL_AUDIO_KEYWORDS, roles=(ROLE_BUTTON,))
			if btn and self._activateObjectOrClickCenter(btn):
				tones.beep(880, 60)
				ui.message("Đang bắt đầu cuộc gọi thoại Zalo.")
				return
			if fg and self._clickRelativeInWindow(fg, 0.88, 0.06):
				tones.beep(880, 60)
				ui.message("Đã bấm nút Gọi thoại Zalo.")
				return
		except Exception as e:
			log.debugWarning(f"kZalo startAudioCall error: {e}")
		ui.message("Không tìm thấy nút Gọi thoại.")

	def script_toggleOrStartVideoCall(self, gesture):
		self._exitLayer(silent=True)
		try:
			windows = self._findZaloWindows()
			fg = api.getForegroundObject()
			btn = self._findControlByKeywords([fg] + windows, CALL_VIDEO_KEYWORDS, roles=(ROLE_BUTTON,))
			if btn and self._activateObjectOrClickCenter(btn):
				tones.beep(987, 60)
				btnLabel = getattr(btn, "name", None) or "Gọi Video / Camera"
				ui.message(f"Đã kích hoạt {btnLabel}.")
				return

			for w in windows:
				if "zalocall" in self._getAppNameSafe(w):
					if self._clickRelativeInWindow(w, 0.38, 0.88):
						tones.beep(987, 60)
						ui.message("Đã Bật/Tắt Camera trong cuộc gọi.")
						return

			if fg and self._clickRelativeInWindow(fg, 0.92, 0.06):
				tones.beep(987, 60)
				ui.message("Đã bấm nút Gọi Video (Gọi Cam).")
				return
		except Exception as e:
			log.debugWarning(f"kZalo toggleOrStartVideoCall error: {e}")
		ui.message("Không tìm thấy nút Gọi Video hoặc Camera.")

	def script_muteMicOrOpenMenu(self, gesture):
		self._exitLayer(silent=True)
		try:
			windows = self._findZaloWindows()
			btn = self._findControlByKeywords(windows, CALL_MUTE_KEYWORDS, roles=(ROLE_BUTTON,))
			if btn and self._activateObjectOrClickCenter(btn):
				tones.beep(659, 60)
				ui.message("Đã Bật/Tắt Micro trong cuộc gọi.")
				return

			for w in windows:
				if "zalocall" in self._getAppNameSafe(w):
					if self._clickRelativeInWindow(w, 0.28, 0.88):
						tones.beep(659, 60)
						ui.message("Đã Bật/Tắt Micro trong cửa sổ cuộc gọi.")
						return
		except Exception:
			pass

		self.script_openMessageMenu(gesture)

	def script_focusMessageInput(self, gesture):
		self._exitLayer(silent=True)
		try:
			fg = api.getForegroundObject()
			if not fg:
				return
			candidates = []
			for node in self._iterSubtree(fg, maxDepth=8, maxNodes=400):
				try:
					if getattr(node, "role", None) in (ROLE_EDITABLETEXT, ROLE_DOCUMENT):
						loc = getattr(node, "location", None)
						yPos = loc.top if loc else 0
						candidates.append((yPos, node))
				except Exception:
					pass
			if candidates:
				candidates.sort(key=lambda x: x[0], reverse=True)
				composer = candidates[0][1]
				try:
					composer.setFocus()
					api.setNavigatorObject(composer)
					ui.message("Ô nhập tin nhắn.")
					return
				except Exception:
					if self._clickObjectRect(composer):
						ui.message("Ô nhập tin nhắn.")
						return
			if self._clickRelativeInWindow(fg, 0.60, 0.92):
				ui.message("Ô nhập tin nhắn.")
		except Exception as e:
			log.debugWarning(f"kZalo focusMessageInput error: {e}")


	@script(
		description="Mở hộp thoại chọn và gửi tệp lớn lên tới 2GB vào Zalo (tự động chia nhỏ 95MB/phần nếu trên 100MB)",
		gesture="kb:NVDA+alt+f"
	)
	def script_sendLargeFileDialog(self, gesture):
		self._exitLayer(silent=True)
		targetChat = self._getActiveChatTitle(forceRefresh=True) if self._isZaloForeground() else ""
		if isGenericWindowTitle(targetChat):
			targetChat = ""

		def _openFilePicker():
			if self._dialogOpen:
				return
			self._dialogOpen = True
			try:
				gui.mainFrame.prePopup()
				with wx.FileDialog(
					gui.mainFrame,
					message="Chọn tệp gửi qua Zalo (Hỗ trợ tới 2GB — Tự động chia nhỏ 95MB nếu > 100MB)",
					defaultDir=os.path.expanduser("~"),
					wildcard="Tất cả các tệp (*.*)|*.*",
					style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
				) as dlg:
					if dlg.ShowModal() == wx.ID_OK:
						chosenPath = dlg.GetPath()
						if chosenPath and os.path.isfile(chosenPath):
							fSize = os.path.getsize(chosenPath)
							if fSize > MAX_UPLOAD_FILE_BYTES:
								ui.message(f"Tệp đã chọn nặng {formatSizeHuman(fSize)}, vượt quá giới hạn tối đa 2 gi ga bai.")
								return
							self.dispatcher.enqueueFileTransfer(
								filePath=chosenPath,
								originalFilename=os.path.basename(chosenPath),
								targetChat=targetChat,
								sourceDevice="nvda_hotkey",
								cleanupSourceAfter=False,
							)
			except Exception as e:
				log.debugWarning(f"kZalo script_sendLargeFileDialog error: {e}")
				ui.message(f"Không thể gửi tệp: {e}")
			finally:
				try:
					gui.mainFrame.postPopup()
				except Exception:
					pass
				self._dialogOpen = False

		wx.CallAfter(_openFilePicker)

	def _focusComposerQuietly(self):
		"""Focuses Zalo's message composer without speaking extra UI prompts (used by SendDispatcher)."""
		try:
			fg = api.getForegroundObject()
			if not fg:
				return False
			candidates = []
			for node in self._iterSubtree(fg, maxDepth=8, maxNodes=380):
				try:
					if getattr(node, "role", None) in (ROLE_EDITABLETEXT, ROLE_DOCUMENT):
						loc = getattr(node, "location", None)
						yPos = loc.top if loc else 0
						candidates.append((yPos, node))
				except Exception:
					pass
			if candidates:
				candidates.sort(key=lambda x: x[0], reverse=True)
				composer = candidates[0][1]
				try:
					composer.setFocus()
					return True
				except Exception:
					return self._clickObjectRect(composer)
			return self._clickRelativeInWindow(fg, 0.60, 0.92)
		except Exception:
			return False
