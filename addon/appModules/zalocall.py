# -*- coding: utf-8 -*-
# kZalo v5.0.0 - AppModule for ZaloCall.exe (Incoming Call Detection & Custom Ringtone Auto-Stop)
# Compatible with NVDA 2019.3 - 2026.3.2+
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import re
import collections
import appModuleHandler
import api
import controlTypes

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug


INCOMING_PHRASES = (
	"cuộc gọi đến",
	"cuộc gọi thoại đến",
	"cuộc gọi video đến",
	"đang gọi cho bạn",
	"gọi đến bạn",
	"mời bạn tham gia cuộc gọi",
	"incoming call",
	"incoming voice call",
	"incoming video call",
	"is calling you",
)

ACCEPT_BUTTON_KEYWORDS = (
	"trả lời",
	"nhận cuộc gọi",
	"nghe máy",
	"chấp nhận",
	"đồng ý",
	"tham gia",
	"accept",
	"answer",
)

REJECT_OR_END_KEYWORDS = (
	"từ chối",
	"kết thúc",
	"tắt máy",
	"hủy cuộc gọi",
	"dừng cuộc gọi",
	"decline",
	"reject",
	"end call",
	"hang up",
)

CONNECTED_OR_ENDED_PHRASES = (
	"đã kết nối",
	"cuộc gọi đã kết thúc",
	"kết thúc cuộc gọi",
	"cuộc gọi nhỡ",
	"người nhận bận",
	"không trả lời",
	"call ended",
	"connected",
)

# Call duration timer like 00:00, 00:01, 00:05, 01:23 (starts at 00:xx right when call connects)
CALL_DURATION_RE = re.compile(r"^(?:00:\d{2}|0[1-9]:\d{2}|\d{2}:\d{2}:\d{2})$")

ICON_LABEL_FALLBACKS = {
	"mute": "Bật/Tắt Micro",
	"mic": "Bật/Tắt Micro",
	"microphone": "Bật/Tắt Micro",
	"camera": "Bật/Tắt Camera",
	"video": "Bật/Tắt Video",
	"hangup": "Kết thúc cuộc gọi",
	"end": "Kết thúc cuộc gọi",
	"decline": "Từ chối cuộc gọi",
	"accept": "Nhận cuộc gọi",
	"answer": "Nhận cuộc gọi",
	"speaker": "Loa ngoài",
	"screen": "Chia sẻ màn hình",
}


def _getRole(name):
	if hasattr(controlTypes, "Role") and hasattr(controlTypes.Role, name):
		return getattr(controlTypes.Role, name)
	return getattr(controlTypes, f"ROLE_{name}", None)


ROLE_BUTTON = _getRole("BUTTON")
ROLE_LINK = _getRole("LINK")


def _getRingtonePlayerSafe():
	try:
		from globalPlugins.kzalo.ringtone import getRingtonePlayer
		return getRingtonePlayer()
	except Exception as e:
		log.debugWarning(f"kZalo zalocall: could not access ringtone player: {e}")
		return None


def _safeText(obj):
	if not obj:
		return ""
	parts = []
	for attr in ("name", "description", "value"):
		try:
			val = getattr(obj, attr, None)
			if val and isinstance(val, str):
				s = val.strip()
				if s and s not in parts:
					parts.append(s)
		except Exception:
			pass
	return " ".join(parts)


def inspectCallWindowState(rootObj, maxNodes=180):
	"""
	Safely inspects a ZaloCall window subtree and returns:
	  "incoming"  -> Incoming call actively ringing (should play custom ringtone)
	  "connected" -> Call answered / in-progress / outgoing / ended (must stop ringtone!)
	  "unknown"   -> Indeterminate transitional frame
	"""
	if not rootObj:
		return "unknown"

	hasIncomingPhrase = False
	hasAcceptBtn = False
	hasRejectOrEndBtn = False
	hasConnectedOrEnded = False
	hasZeroDurationTimer = False

	queue = collections.deque([(rootObj, 0)])
	visited = 0
	while queue and visited < maxNodes:
		node, depth = queue.popleft()
		if not node:
			continue
		visited += 1
		try:
			txt = _safeText(node)
			low = txt.lower().strip()
			role = getattr(node, "role", None)

			# Also check IA2 / UIA attributes safely
			ia2 = getattr(node, "IA2Attributes", None)
			if isinstance(ia2, dict):
				low += " " + " ".join(str(v).lower() for v in ia2.values() if v)
			uiaId = getattr(node, "UIAAutomationId", None)
			if uiaId and isinstance(uiaId, str):
				low += " " + uiaId.lower()

			if low:
				if any(p in low for p in INCOMING_PHRASES):
					hasIncomingPhrase = True
				if any(p in low for p in CONNECTED_OR_ENDED_PHRASES):
					hasConnectedOrEnded = True
				for tok in re.split(r"[\r\n|]+", txt):
					if CALL_DURATION_RE.match(tok.strip()):
						hasZeroDurationTimer = True

				if role in (ROLE_BUTTON, ROLE_LINK) or "button" in low or "btn" in low:
					if any(k in low for k in ACCEPT_BUTTON_KEYWORDS):
						hasAcceptBtn = True
					if any(k in low for k in REJECT_OR_END_KEYWORDS):
						hasRejectOrEndBtn = True

			if depth < 8:
				child = getattr(node, "firstChild", None)
				cCount = 0
				while child and visited + cCount < maxNodes and cCount < 40:
					queue.append((child, depth + 1))
					child = getattr(child, "next", None)
					cCount += 1
		except Exception:
			pass

	if hasConnectedOrEnded or hasZeroDurationTimer:
		return "connected"
	if hasAcceptBtn or hasIncomingPhrase:
		return "incoming"
	if hasRejectOrEndBtn and not hasAcceptBtn:
		# Outgoing call or already answered call (only End/Hangup button present)
		return "connected"
	return "unknown"


class AppModule(appModuleHandler.AppModule):
	"""AppModule for ZaloCall.exe with safe UIA/IA2 wrappers and custom ringtone lifecycle."""

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._ringTriggered = False
		self._callHwnd = 0
		player = _getRingtonePlayerSafe()
		if player is not None:
			player.setCallStateValidator(self._validateStillRinging)

	def _validateStillRinging(self, hwnd=0):
		"""Background-thread safe validator invoked by RingtonePlayer watchdog."""
		try:
			fg = api.getForegroundObject()
			if fg:
				appMod = getattr(fg, "appModule", None)
				appName = (getattr(appMod, "appName", "") or "").lower()
				if "zalocall" in appName:
					state = inspectCallWindowState(fg, maxNodes=140)
					if state == "connected":
						self._ringTriggered = False
						return False
					if state == "incoming":
						return True
			# Also scan top-level desktop children for ZaloCall window if it lost focus
			desktop = api.getDesktopObject()
			if desktop:
				child = getattr(desktop, "firstChild", None)
				steps = 0
				while child and steps < 60:
					steps += 1
					try:
						cHwnd = getattr(child, "windowHandle", 0) or 0
						appMod = getattr(child, "appModule", None)
						appName = (getattr(appMod, "appName", "") or "").lower()
						if (hwnd and cHwnd == hwnd) or "zalocall" in appName:
							state = inspectCallWindowState(child, maxNodes=140)
							if state == "connected":
								self._ringTriggered = False
								return False
							if state == "incoming":
								return True
					except Exception:
						pass
					child = getattr(child, "next", None)
		except Exception:
			pass
		# If no incoming ZaloCall window was found anymore, stop ringing!
		self._ringTriggered = False
		return False

	def _evaluateCallObject(self, obj):
		try:
			if not obj:
				return
			# Climb to top-level window of ZaloCall
			root = obj
			for _ in range(10):
				parent = getattr(root, "parent", None)
				if not parent or getattr(parent, "role", None) == _getRole("WINDOW") and getattr(parent, "parent", None) == api.getDesktopObject():
					if parent and parent != api.getDesktopObject():
						root = parent
					break
				if parent == api.getDesktopObject():
					break
				root = parent

			hwnd = int(getattr(root, "windowHandle", 0) or getattr(obj, "windowHandle", 0) or 0)
			state = inspectCallWindowState(root, maxNodes=160)
			player = _getRingtonePlayerSafe()
			if not player:
				return

			if state == "incoming":
				self._callHwnd = hwnd
				self._ringTriggered = True
				player.startIncomingRing(hwnd=hwnd)
			elif state == "connected":
				if self._ringTriggered or player.isRinging:
					self._ringTriggered = False
					player.stopIncomingRing()
		except Exception as e:
			log.debugWarning(f"kZalo zalocall _evaluateCallObject error: {e}")

	def event_NVDAObject_init(self, obj):
		try:
			if not getattr(obj, "name", None):
				desc = getattr(obj, "description", None)
				if desc and isinstance(desc, str) and desc.strip():
					obj.name = desc.strip()
					return
				# Fallback to IA2 / UIA AutomationId for unlabeled call buttons
				hint = ""
				ia2 = getattr(obj, "IA2Attributes", None)
				if isinstance(ia2, dict):
					hint = str(ia2.get("aria-label") or ia2.get("title") or ia2.get("id") or ia2.get("class") or "")
				if not hint:
					hint = str(getattr(obj, "UIAAutomationId", "") or "")
				hintLow = hint.lower()
				for key, viLabel in ICON_LABEL_FALLBACKS.items():
					if key in hintLow:
						obj.name = viLabel
						break
		except Exception:
			pass

	def event_gainFocus(self, obj, nextHandler):
		try:
			self._evaluateCallObject(obj)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_show(self, obj, nextHandler):
		try:
			self._evaluateCallObject(obj)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def event_nameChange(self, obj, nextHandler):
		try:
			txt = _safeText(obj).lower()
			if any(p in txt for p in CONNECTED_OR_ENDED_PHRASES) or CALL_DURATION_RE.match(txt.strip()):
				self._ringTriggered = False
				player = _getRingtonePlayerSafe()
				if player:
					player.stopIncomingRing()
			elif any(p in txt for p in INCOMING_PHRASES) or any(k in txt for k in ACCEPT_BUTTON_KEYWORDS):
				self._evaluateCallObject(obj)
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def terminate(self):
		try:
			self._ringTriggered = False
			player = _getRingtonePlayerSafe()
			if player:
				player.stopIncomingRing()
		except Exception:
			pass
		try:
			super().terminate()
		except Exception:
			pass
