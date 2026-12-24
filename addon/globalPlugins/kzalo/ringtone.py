# -*- coding: utf-8 -*-
# kZalo v5.0.0 - Non-Blocking Multi-Threaded Custom Ringtone Engine (WMPlayer.OCX + WinMM/winsound fallback)
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import time
import queue
import ctypes
import threading

try:
	import winsound
except Exception:
	winsound = None

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug

from .settings import getConfig

user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None


class RingtonePlayer:
	"""
	Dedicated daemon worker thread owning a COM STA apartment for WMPlayer.OCX.
	Guarantees 0ms blocking on NVDA's Main Thread and instant stop on answer/reject/window close.
	"""

	def __init__(self):
		self._cmdQueue = queue.Queue()
		self._stateLock = threading.RLock()
		self._isRinging = False
		self._isPreviewing = False
		self._activeCallHwnd = 0
		self._stopWatchdogEvt = threading.Event()
		self._shutdownEvt = threading.Event()
		self._watchdogCheckFn = None
		self._worker = threading.Thread(target=self._workerLoop, name="kZaloRingtoneWorker", daemon=True)
		self._worker.start()

	def setCallStateValidator(self, fn):
		"""Optional callable() -> bool returning True while an incoming call is still ringing."""
		with self._stateLock:
			self._watchdogCheckFn = fn

	@property
	def isRinging(self):
		with self._stateLock:
			return self._isRinging

	@property
	def isPreviewing(self):
		with self._stateLock:
			return self._isPreviewing

	def startIncomingRing(self, hwnd=0):
		"""Starts playing configured custom ringtone if enabled and file exists."""
		try:
			if not getConfig("ringtoneEnabled", False):
				return False
			path = str(getConfig("ringtonePath", "") or "").strip()
			if not path or not os.path.isfile(path):
				return False
			volume = int(getConfig("ringtoneVolume", 80))
			with self._stateLock:
				if self._isRinging and (not hwnd or hwnd == self._activeCallHwnd):
					return True
				self._isRinging = True
				self._isPreviewing = False
				self._activeCallHwnd = int(hwnd or 0)
			self._cmdQueue.put(("play_incoming", path, max(0, min(100, volume)), int(hwnd or 0)))
			self._ensureWatchdogRunning()
			return True
		except Exception as e:
			log.debugWarning(f"kZalo Ringtone: startIncomingRing error: {e}")
			return False

	def stopIncomingRing(self):
		"""Immediately stops incoming call ringtone (0ms non-blocking enqueue)."""
		with self._stateLock:
			wasRinging = self._isRinging
			self._isRinging = False
			self._activeCallHwnd = 0
		if wasRinging:
			self._cmdQueue.put(("stop_incoming", None, 0, 0))

	def startPreview(self, path, volume=80):
		if not path or not os.path.isfile(path):
			return False
		with self._stateLock:
			self._isPreviewing = True
		self._cmdQueue.put(("play_preview", path, max(0, min(100, int(volume))), 0))
		return True

	def stopPreview(self):
		with self._stateLock:
			wasPrev = self._isPreviewing
			self._isPreviewing = False
		if wasPrev:
			self._cmdQueue.put(("stop_preview", None, 0, 0))

	def stopAll(self):
		with self._stateLock:
			self._isRinging = False
			self._isPreviewing = False
			self._activeCallHwnd = 0
		self._cmdQueue.put(("stop_all", None, 0, 0))

	def setLiveVolume(self, volume):
		vol = max(0, min(100, int(volume)))
		self._cmdQueue.put(("volume", None, vol, 0))

	def shutdown(self):
		self._shutdownEvt.set()
		self._stopWatchdogEvt.set()
		self.stopAll()
		self._cmdQueue.put(("quit", None, 0, 0))

	def _ensureWatchdogRunning(self):
		t = threading.Thread(target=self._callWindowWatchdog, name="kZaloCallWatchdog", daemon=True)
		t.start()

	def _callWindowWatchdog(self):
		"""
		Monitors the incoming Zalo call window every 200ms on a background daemon thread.
		Automatically stops the ringtone the instant the call window closes, is answered, or rejected.
		"""
		while not self._shutdownEvt.is_set():
			time.sleep(0.22)
			with self._stateLock:
				if not self._isRinging:
					return
				hwnd = self._activeCallHwnd
				validator = self._watchdogCheckFn

			# 1. If bound to a window handle and that window was destroyed or hidden -> stop immediately!
			if hwnd and user32 is not None:
				try:
					if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
						self.stopIncomingRing()
						return
				except Exception:
					pass

			# 2. Custom validator callback (checks if call transitioned to connected/ended)
			if callable(validator):
				try:
					if not validator(hwnd):
						self.stopIncomingRing()
						return
				except Exception:
					pass

	def _workerLoop(self):
		comInitialized = False
		wmp = None
		usingWinsound = False
		activeMode = None  # "incoming" | "preview" | None

		try:
			import comtypes
			import comtypes.client
			comtypes.CoInitialize()
			comInitialized = True
			try:
				wmp = comtypes.client.CreateObject("WMPlayer.OCX")
			except Exception as e:
				log.debugWarning(f"kZalo Ringtone: WMPlayer.OCX unavailable, falling back for .wav: {e}")
				wmp = None
		except Exception as e:
			log.debugWarning(f"kZalo Ringtone: comtypes init failed: {e}")

		def _doStopBackend():
			nonlocal usingWinsound, activeMode
			activeMode = None
			if wmp is not None:
				try:
					wmp.controls.stop()
				except Exception:
					pass
				try:
					wmp.close()
				except Exception:
					pass
			if usingWinsound and winsound is not None:
				try:
					winsound.PlaySound(None, winsound.SND_PURGE)
				except Exception:
					pass
				usingWinsound = False

		def _doPlayBackend(filePath, vol, loopPlay=True):
			nonlocal usingWinsound
			_doStopBackend()
			if wmp is not None:
				try:
					wmp.settings.autoStart = False
					wmp.settings.setMode("loop", bool(loopPlay))
					wmp.settings.volume = int(vol)
					wmp.URL = filePath
					wmp.controls.play()
					return True
				except Exception as e:
					log.debugWarning(f"kZalo Ringtone: WMP play error: {e}")
			# Fallback to stdlib winsound for .wav files
			if winsound is not None and filePath.lower().endswith(".wav"):
				try:
					flags = winsound.SND_FILENAME | winsound.SND_ASYNC
					if loopPlay:
						flags |= winsound.SND_LOOP
					winsound.PlaySound(filePath, flags)
					usingWinsound = True
					return True
				except Exception as e:
					log.debugWarning(f"kZalo Ringtone: winsound play error: {e}")
			return False

		try:
			while not self._shutdownEvt.is_set():
				try:
					cmd, path, vol, _ = self._cmdQueue.get(timeout=0.5)
				except queue.Empty:
					# Pump COM messages lightly if WMP is active in STA
					continue

				if cmd == "quit":
					_doStopBackend()
					break
				elif cmd == "play_incoming":
					with self._stateLock:
						stillRinging = self._isRinging
					if stillRinging:
						if _doPlayBackend(path, vol, loopPlay=True):
							activeMode = "incoming"
				elif cmd == "play_preview":
					if _doPlayBackend(path, vol, loopPlay=True):
						activeMode = "preview"
				elif cmd == "stop_incoming":
					if activeMode == "incoming":
						_doStopBackend()
				elif cmd == "stop_preview":
					if activeMode == "preview":
						_doStopBackend()
				elif cmd == "stop_all":
					_doStopBackend()
				elif cmd == "volume":
					if wmp is not None and activeMode is not None:
						try:
							wmp.settings.volume = int(vol)
						except Exception:
							pass
		finally:
			_doStopBackend()
			if comInitialized:
				try:
					import comtypes
					comtypes.CoUninitialize()
				except Exception:
					pass


_playerSingleton = None
_singletonLock = threading.Lock()


def getRingtonePlayer():
	global _playerSingleton
	with _singletonLock:
		if _playerSingleton is None:
			_playerSingleton = RingtonePlayer()
		return _playerSingleton


def shutdownRingtonePlayer():
	global _playerSingleton
	with _singletonLock:
		player = _playerSingleton
		_playerSingleton = None
	if player is not None:
		player.shutdown()
