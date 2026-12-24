# -*- coding: utf-8 -*-
# kZalo v5.0.0 - AppModule for Zalo.exe (Safe UIA/IA2 Labeling & Embedded Call Popup Detection)
# Compatible with NVDA 2019.3 - 2026.3.2+
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import appModuleHandler
import controlTypes

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug


ZALO_ICON_HINTS = (
	("voice-call", "Gọi thoại"),
	("audiocall", "Gọi thoại"),
	("free-call", "Gọi thoại"),
	("video-call", "Gọi video"),
	("videocall", "Gọi video"),
	("search-btn", "Tìm kiếm"),
	("sticker", "Gửi Sticker"),
	("attach", "Đính kèm tệp"),
	("screenshot", "Chụp màn hình"),
	("send-msg", "Gửi tin nhắn"),
	("more-option", "Thêm tùy chọn"),
	("pin-msg", "Ghim tin nhắn"),
)

INCOMING_POPUP_HINTS = (
	"cuộc gọi đến",
	"đang gọi cho bạn",
	"incoming call",
	"nhận cuộc gọi",
	"nghe máy",
)

CALL_END_OR_CONNECTED_HINTS = (
	"đã kết nối",
	"cuộc gọi đã kết thúc",
	"từ chối cuộc gọi",
)


def _getRole(name):
	if hasattr(controlTypes, "Role") and hasattr(controlTypes.Role, name):
		return getattr(controlTypes.Role, name)
	return getattr(controlTypes, f"ROLE_{name}", None)


ROLE_BUTTON = _getRole("BUTTON")


class AppModule(appModuleHandler.AppModule):
	"""AppModule for Zalo.exe with defensive try...except around all UIA/IA2 COM reads."""

	def event_NVDAObject_init(self, obj):
		try:
			curName = getattr(obj, "name", None)
			if not curName or (isinstance(curName, str) and not curName.strip()):
				desc = getattr(obj, "description", None)
				if desc and isinstance(desc, str) and desc.strip():
					obj.name = desc.strip()
					return

				ia2 = getattr(obj, "IA2Attributes", None)
				if isinstance(ia2, dict):
					for attrKey in ("aria-label", "title", "data-translate-title"):
						val = ia2.get(attrKey)
						if val and isinstance(val, str) and val.strip():
							obj.name = val.strip()
							return
					if getattr(obj, "role", None) == ROLE_BUTTON:
						rawMeta = f"{ia2.get('id', '')} {ia2.get('class', '')} {ia2.get('data-id', '')}".lower()
						for key, viLabel in ZALO_ICON_HINTS:
							if key in rawMeta:
								obj.name = viLabel
								return

				uiaId = getattr(obj, "UIAAutomationId", None)
				if uiaId and isinstance(uiaId, str) and getattr(obj, "role", None) == ROLE_BUTTON:
					uLow = uiaId.lower()
					for key, viLabel in ZALO_ICON_HINTS:
						if key in uLow:
							obj.name = viLabel
							return
		except Exception:
			pass

	def event_show(self, obj, nextHandler):
		"""Supports Zalo PC versions that render an incoming-call banner inside Zalo.exe."""
		try:
			name = (getattr(obj, "name", "") or "") + " " + (getattr(obj, "description", "") or "")
			low = name.lower()
			if any(k in low for k in INCOMING_POPUP_HINTS):
				from globalPlugins.kzalo.ringtone import getRingtonePlayer
				hwnd = int(getattr(obj, "windowHandle", 0) or 0)
				getRingtonePlayer().startIncomingRing(hwnd=hwnd)
			elif any(k in low for k in CALL_END_OR_CONNECTED_HINTS):
				from globalPlugins.kzalo.ringtone import getRingtonePlayer
				getRingtonePlayer().stopIncomingRing()
		except Exception:
			pass
		try:
			nextHandler()
		except Exception:
			pass

	def terminate(self):
		try:
			from globalPlugins.kzalo.ringtone import getRingtonePlayer
			getRingtonePlayer().stopIncomingRing()
		except Exception:
			pass
		try:
			super().terminate()
		except Exception:
			pass
