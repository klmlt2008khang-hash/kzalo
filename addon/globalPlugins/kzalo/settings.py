# -*- coding: utf-8 -*-
# kZalo v5.0.0 - Configuration & NVDA Settings Panel
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import socket
import wx
import config
import gui
import ui

try:
	from gui import guiHelper
	from gui.settingsDialogs import SettingsPanel
except Exception:
	guiHelper = None
	SettingsPanel = object

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug


CONF_SECTION = "kzalo"

CONF_SPEC = {
	"ringtoneEnabled": "boolean(default=False)",
	"ringtonePath": "string(default='')",
	"ringtoneVolume": "integer(default=80, min=0, max=100)",
	"autoAnnounceRecall": "boolean(default=True)",
	"onlyZaloLayer": "boolean(default=False)",
	"webBridgeEnabled": "boolean(default=False)",
	"webBridgePort": "integer(default=8765, min=1024, max=65535)",
	"webBridgePin": "string(default='1234')",
	"partSendDelaySec": "integer(default=4, min=1, max=30)",
}


def initConfiguration():
	"""Registers kZalo configuration specification into NVDA config.conf safely."""
	try:
		if CONF_SECTION not in config.conf.spec:
			config.conf.spec[CONF_SECTION] = CONF_SPEC.copy()
		else:
			for key, specVal in CONF_SPEC.items():
				if key not in config.conf.spec[CONF_SECTION]:
					config.conf.spec[CONF_SECTION][key] = specVal
		# Trigger section initialization
		_ = config.conf[CONF_SECTION]
	except Exception as e:
		log.debugWarning(f"kZalo: Failed to init config spec: {e}")


def getConfig(key, default=None):
	try:
		initConfiguration()
		val = config.conf[CONF_SECTION].get(key, default)
		return default if val is None else val
	except Exception:
		return default


def setConfig(key, value):
	try:
		initConfiguration()
		config.conf[CONF_SECTION][key] = value
	except Exception as e:
		log.debugWarning(f"kZalo: Failed to set config {key}: {e}")


def getLocalLanIP():
	"""Detects the primary LAN IPv4 address without sending external packets."""
	try:
		with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
			s.settimeout(0.2)
			s.connect(("10.255.255.255", 1))
			ip = s.getsockname()[0]
			if ip and not ip.startswith("127."):
				return ip
	except Exception:
		pass
	try:
		hostIp = socket.gethostbyname(socket.gethostname())
		if hostIp and not hostIp.startswith("127."):
			return hostIp
	except Exception:
		pass
	return "127.0.0.1"


# Global callback hook notified when settings are saved (used by GlobalPlugin / WebBridge / Ringtone)
_onSettingsSavedCallbacks = []


def registerSettingsSavedCallback(cb):
	if callable(cb) and cb not in _onSettingsSavedCallbacks:
		_onSettingsSavedCallbacks.append(cb)


def unregisterSettingsSavedCallback(cb):
	try:
		if cb in _onSettingsSavedCallbacks:
			_onSettingsSavedCallbacks.remove(cb)
	except Exception:
		pass


def _notifySettingsSaved():
	for cb in list(_onSettingsSavedCallbacks):
		try:
			cb()
		except Exception as e:
			log.debugWarning(f"kZalo: settings callback error: {e}")


if SettingsPanel is not object:
	class KZaloSettingsPanel(SettingsPanel):
		"""NVDA Preferences -> Settings -> kZalo panel."""

		title = "kZalo"

		def makeSettings(self, settingsSizer):
			initConfiguration()
			sHelper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)

			# --- Group 1: Anti-Recall & General ---
			generalBox = wx.StaticBox(self, label="Chống thu hồi & Phím tắt")
			generalSizer = guiHelper.BoxSizerHelper(self, sizer=wx.StaticBoxSizer(generalBox, wx.VERTICAL))

			self.chkAutoAnnounce = generalSizer.addItem(
				wx.CheckBox(
					self,
					label="Tự động &đọc ngay khi phát hiện tin nhắn của đối phương hoặc bạn vừa bị thu hồi"
				)
			)
			self.chkAutoAnnounce.SetValue(bool(getConfig("autoAnnounceRecall", True)))

			self.chkOnlyZaloLayer = generalSizer.addItem(
				wx.CheckBox(
					self,
					label="Chỉ kích hoạt lớp phím đơn NVDA+J khi đang đứng trong cửa sổ &Zalo (tránh bấm nhầm ở ứng dụng khác)"
				)
			)
			self.chkOnlyZaloLayer.SetValue(bool(getConfig("onlyZaloLayer", False)))
			sHelper.addItem(generalSizer.sizer, flag=wx.EXPAND)

			# --- Group 2: Custom Ringtone ---
			ringBox = wx.StaticBox(self, label="Nhạc chuông cuộc gọi đến Zalo tùy chỉnh (.mp3, .wav)")
			ringSizer = guiHelper.BoxSizerHelper(self, sizer=wx.StaticBoxSizer(ringBox, wx.VERTICAL))

			self.chkRingtoneEnabled = ringSizer.addItem(
				wx.CheckBox(self, label="&Bật nhạc chuông tùy chỉnh khi có cuộc gọi đến Zalo")
			)
			self.chkRingtoneEnabled.SetValue(bool(getConfig("ringtoneEnabled", False)))

			fileRow = wx.BoxSizer(wx.HORIZONTAL)
			lblPath = wx.StaticText(self, label="Tệp &nhạc chuông:")
			self.txtRingtonePath = wx.TextCtrl(self, value=str(getConfig("ringtonePath", "") or ""), style=wx.TE_READONLY)
			self.btnBrowseRing = wx.Button(self, label="&Chọn file nhạc chuông...")
			fileRow.Add(lblPath, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
			fileRow.Add(self.txtRingtonePath, 1, wx.EXPAND | wx.RIGHT, 6)
			fileRow.Add(self.btnBrowseRing, 0)
			ringSizer.sizer.Add(fileRow, 0, wx.EXPAND | wx.ALL, 4)

			volVal = int(getConfig("ringtoneVolume", 80))
			self.sldVolume = ringSizer.addLabeledControl(
				"Âm &lượng nhạc chuông (0% - 100%):",
				wx.Slider,
				value=max(0, min(100, volVal)),
				minValue=0,
				maxValue=100,
				style=wx.SL_HORIZONTAL | wx.SL_VALUE_LABEL
			)

			previewRow = wx.BoxSizer(wx.HORIZONTAL)
			self.btnPreviewPlay = wx.Button(self, label="Nghe &thử")
			self.btnPreviewStop = wx.Button(self, label="&Dừng nghe thử")
			previewRow.Add(self.btnPreviewPlay, 0, wx.RIGHT, 8)
			previewRow.Add(self.btnPreviewStop, 0)
			ringSizer.sizer.Add(previewRow, 0, wx.ALL, 4)
			sHelper.addItem(ringSizer.sizer, flag=wx.EXPAND)

			# --- Group 3: Multi-Device Web Bridge ---
			bridgeBox = wx.StaticBox(self, label="Cầu nối Multi-Device (Xem 1 tài khoản Zalo trên nhiều thiết bị)")
			bridgeSizer = guiHelper.BoxSizerHelper(self, sizer=wx.StaticBoxSizer(bridgeBox, wx.VERTICAL))

			self.chkBridgeEnabled = bridgeSizer.addItem(
				wx.CheckBox(self, label="Bật &Cầu nối Web nội bộ (cho phép điện thoại/máy tính khác xem tin nhắn thời gian thực)")
			)
			self.chkBridgeEnabled.SetValue(bool(getConfig("webBridgeEnabled", False)))

			self.spnBridgePort = bridgeSizer.addLabeledControl(
				"Cổng kết nối (&Port):",
				wx.SpinCtrl,
				min=1024,
				max=65535,
				initial=int(getConfig("webBridgePort", 8765))
			)

			self.txtBridgePin = bridgeSizer.addLabeledControl(
				"Mã &PIN bảo mật (4 - 12 ký tự):",
				wx.TextCtrl,
				value=str(getConfig("webBridgePin", "1234") or "1234")
			)

			self.spnPartDelay = bridgeSizer.addLabeledControl(
				"Độ trễ an toàn giữa các phần khi gửi tệp lớn 95MB (&giây):",
				wx.SpinCtrl,
				min=1,
				max=30,
				initial=int(getConfig("partSendDelaySec", 4))
			)

			lanIp = getLocalLanIP()
			portNow = int(getConfig("webBridgePort", 8765))
			urlNow = f"http://{lanIp}:{portNow}"
			urlRow = wx.BoxSizer(wx.HORIZONTAL)
			lblUrl = wx.StaticText(self, label="Địa chỉ truy cập mạng nội bộ:")
			self.txtBridgeUrl = wx.TextCtrl(self, value=urlNow, style=wx.TE_READONLY)
			self.btnCopyUrl = wx.Button(self, label="Sao chép địa &chỉ")
			urlRow.Add(lblUrl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
			urlRow.Add(self.txtBridgeUrl, 1, wx.EXPAND | wx.RIGHT, 6)
			urlRow.Add(self.btnCopyUrl, 0)
			bridgeSizer.sizer.Add(urlRow, 0, wx.EXPAND | wx.ALL, 4)
			sHelper.addItem(bridgeSizer.sizer, flag=wx.EXPAND)

			# Author / Copyright Footer
			lblAuthor = wx.StaticText(
				self,
				label="Bản quyền chính thức © Nguyễn Văn Khang (KIT Technology) — kZalo v5.0.0"
			)
			sHelper.addItem(lblAuthor)

			# Bind events
			self.btnBrowseRing.Bind(wx.EVT_BUTTON, self._onBrowseRingtone)
			self.btnPreviewPlay.Bind(wx.EVT_BUTTON, self._onPreviewPlay)
			self.btnPreviewStop.Bind(wx.EVT_BUTTON, self._onPreviewStop)
			self.sldVolume.Bind(wx.EVT_SLIDER, self._onVolumeSliderChange)
			self.spnBridgePort.Bind(wx.EVT_SPINCTRL, self._onPortChanged)
			self.btnCopyUrl.Bind(wx.EVT_BUTTON, self._onCopyBridgeUrl)
			self.Bind(wx.EVT_WINDOW_DESTROY, self._onPanelDestroy)

		def _onPortChanged(self, evt):
			try:
				lanIp = getLocalLanIP()
				self.txtBridgeUrl.SetValue(f"http://{lanIp}:{int(self.spnBridgePort.GetValue())}")
			except Exception:
				pass
			evt.Skip()

		def _onCopyBridgeUrl(self, evt):
			try:
				import api
				url = self.txtBridgeUrl.GetValue().strip()
				if url:
					api.copyToClip(url)
					ui.message(f"Đã sao chép địa chỉ {url}")
			except Exception:
				pass

		def _onBrowseRingtone(self, evt):
			try:
				curPath = self.txtRingtonePath.GetValue().strip()
				defaultDir = os.path.dirname(curPath) if (curPath and os.path.isdir(os.path.dirname(curPath))) else os.path.expanduser("~")
				wildcard = (
					"Tệp âm thanh (*.mp3;*.wav;*.wma;*.m4a)|*.mp3;*.wav;*.wma;*.m4a|"
					"MP3 Audio (*.mp3)|*.mp3|"
					"WAV Audio (*.wav)|*.wav|"
					"Tất cả các tệp (*.*)|*.*"
				)
				with wx.FileDialog(
					self,
					message="Chọn tệp nhạc chuông cho cuộc gọi đến Zalo",
					defaultDir=defaultDir,
					wildcard=wildcard,
					style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
				) as dlg:
					if dlg.ShowModal() == wx.ID_OK:
						chosen = dlg.GetPath()
						if chosen and os.path.isfile(chosen):
							self.txtRingtonePath.SetValue(chosen)
							if not self.chkRingtoneEnabled.GetValue():
								self.chkRingtoneEnabled.SetValue(True)
							ui.message(f"Đã chọn nhạc chuông: {os.path.basename(chosen)}")
			except Exception as e:
				log.debugWarning(f"kZalo: browse ringtone error: {e}")

		def _onVolumeSliderChange(self, evt):
			try:
				from .ringtone import getRingtonePlayer
				getRingtonePlayer().setLiveVolume(int(self.sldVolume.GetValue()))
			except Exception:
				pass
			evt.Skip()

		def _onPreviewPlay(self, evt):
			try:
				from .ringtone import getRingtonePlayer
				path = self.txtRingtonePath.GetValue().strip()
				if not path or not os.path.isfile(path):
					ui.message("Vui lòng chọn một tệp nhạc .mp3 hoặc .wav hợp lệ trước khi nghe thử.")
					self.btnBrowseRing.SetFocus()
					return
				vol = int(self.sldVolume.GetValue())
				getRingtonePlayer().startPreview(path, vol)
				ui.message(f"Đang phát thử: {os.path.basename(path)} ở mức âm lượng {vol} phần trăm.")
			except Exception as e:
				log.debugWarning(f"kZalo: preview play error: {e}")

		def _onPreviewStop(self, evt):
			try:
				from .ringtone import getRingtonePlayer
				getRingtonePlayer().stopPreview()
				ui.message("Đã dừng nghe thử.")
			except Exception:
				pass

		def _stopPreviewSilently(self):
			try:
				from .ringtone import getRingtonePlayer
				getRingtonePlayer().stopPreview()
			except Exception:
				pass

		def _onPanelDestroy(self, evt):
			self._stopPreviewSilently()
			evt.Skip()

		def isValid(self):
			pin = (self.txtBridgePin.GetValue() or "").strip()
			if self.chkBridgeEnabled.GetValue() and (len(pin) < 4 or len(pin) > 20):
				gui.messageBox(
					"Mã PIN bảo mật cho Cầu nối Multi-Device phải từ 4 đến 20 ký tự.",
					"kZalo - Lỗi cấu hình",
					wx.OK | wx.ICON_WARNING,
					self
				)
				self.txtBridgePin.SetFocus()
				return False
			ringPath = (self.txtRingtonePath.GetValue() or "").strip()
			if self.chkRingtoneEnabled.GetValue() and (not ringPath or not os.path.isfile(ringPath)):
				gui.messageBox(
					"Bạn đã bật nhạc chuông tùy chỉnh nhưng chưa chọn tệp nhạc hợp lệ (.mp3 hoặc .wav).",
					"kZalo - Thiếu tệp nhạc chuông",
					wx.OK | wx.ICON_WARNING,
					self
				)
				self.btnBrowseRing.SetFocus()
				return False
			return True

		def onSave(self):
			self._stopPreviewSilently()
			setConfig("autoAnnounceRecall", bool(self.chkAutoAnnounce.GetValue()))
			setConfig("onlyZaloLayer", bool(self.chkOnlyZaloLayer.GetValue()))
			setConfig("ringtoneEnabled", bool(self.chkRingtoneEnabled.GetValue()))
			setConfig("ringtonePath", (self.txtRingtonePath.GetValue() or "").strip())
			setConfig("ringtoneVolume", int(self.sldVolume.GetValue()))
			setConfig("webBridgeEnabled", bool(self.chkBridgeEnabled.GetValue()))
			setConfig("webBridgePort", int(self.spnBridgePort.GetValue()))
			pinVal = (self.txtBridgePin.GetValue() or "").strip() or "1234"
			setConfig("webBridgePin", pinVal)
			setConfig("partSendDelaySec", int(self.spnPartDelay.GetValue()))
			try:
				config.conf.save()
			except Exception:
				pass
			_notifySettingsSaved()

		def onDiscard(self):
			self._stopPreviewSilently()
else:
	KZaloSettingsPanel = None


def registerSettingsPanel():
	try:
		if KZaloSettingsPanel is not None and hasattr(gui, "settingsDialogs"):
			cats = gui.settingsDialogs.NVDASettingsDialog.categoryClasses
			if KZaloSettingsPanel not in cats:
				cats.append(KZaloSettingsPanel)
	except Exception as e:
		log.debugWarning(f"kZalo: Failed to register settings panel: {e}")


def unregisterSettingsPanel():
	try:
		if KZaloSettingsPanel is not None and hasattr(gui, "settingsDialogs"):
			cats = gui.settingsDialogs.NVDASettingsDialog.categoryClasses
			if KZaloSettingsPanel in cats:
				cats.remove(KZaloSettingsPanel)
	except Exception as e:
		log.debugWarning(f"kZalo: Failed to unregister settings panel: {e}")


def openKZaloSettingsDialog():
	"""Opens NVDA Settings directly focused on the kZalo panel."""
	def _open():
		try:
			if KZaloSettingsPanel is not None and hasattr(gui.mainFrame, "popupSettingsDialog"):
				gui.mainFrame.popupSettingsDialog(gui.settingsDialogs.NVDASettingsDialog, KZaloSettingsPanel)
			elif KZaloSettingsPanel is not None and hasattr(gui.mainFrame, "_popupSettingsDialog"):
				gui.mainFrame._popupSettingsDialog(gui.settingsDialogs.NVDASettingsDialog, KZaloSettingsPanel)
			else:
				ui.message("Không thể mở hộp thoại cài đặt kZalo trên phiên bản NVDA này.")
		except Exception as e:
			log.debugWarning(f"kZalo: open settings dialog error: {e}")
	wx.CallAfter(_open)
