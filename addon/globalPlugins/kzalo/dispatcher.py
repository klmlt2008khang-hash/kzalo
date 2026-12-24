# -*- coding: utf-8 -*-
# kZalo v5.0.0 - Sequential Multi-Device Send Dispatcher & 2GB Large-File Auto-Splitter (95MB Parts + .bat Joiner)
# Pure Python stdlib + Win32 ctypes (Zero External Dependencies)
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import os
import re
import time
import math
import uuid
import queue
import struct
import shutil
import ctypes
import hashlib
import tempfile
import threading
import collections

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug


ZALO_DIRECT_LIMIT_BYTES = 100 * 1024 * 1024       # 100 MB
SPLIT_PART_SIZE_BYTES = 95 * 1024 * 1024          # 95 MB per part
MAX_UPLOAD_FILE_BYTES = 2 * 1024 * 1024 * 1024    # 2 GB
STREAM_CHUNK_BYTES = 4 * 1024 * 1024              # 4 MB I/O buffer

# Win32 Constants
CF_UNICODETEXT = 13
CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040
SW_RESTORE = 9

VK_CONTROL = 0x11
VK_RETURN = 0x0D
VK_DOWN = 0x28
VK_ESCAPE = 0x1B
VK_V = 0x56
VK_F = 0x46
VK_A = 0x41
VK_BACK = 0x08
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
kernel32 = ctypes.windll.kernel32 if hasattr(ctypes, "windll") else None

if kernel32 is not None:
	try:
		kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
		kernel32.GlobalAlloc.restype = ctypes.c_void_p
		kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
		kernel32.GlobalLock.restype = ctypes.c_void_p
		kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
		kernel32.GlobalUnlock.restype = ctypes.c_int
		kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
		kernel32.GlobalSize.restype = ctypes.c_size_t
		kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
	except Exception:
		pass

if user32 is not None:
	try:
		user32.OpenClipboard.argtypes = [ctypes.c_void_p]
		user32.OpenClipboard.restype = ctypes.c_int
		user32.CloseClipboard.argtypes = []
		user32.CloseClipboard.restype = ctypes.c_int
		user32.EmptyClipboard.argtypes = []
		user32.EmptyClipboard.restype = ctypes.c_int
		user32.GetClipboardData.argtypes = [ctypes.c_uint]
		user32.GetClipboardData.restype = ctypes.c_void_p
		user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
		user32.SetClipboardData.restype = ctypes.c_void_p
		user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
		user32.IsClipboardFormatAvailable.restype = ctypes.c_int
	except Exception:
		pass


def sanitizeFilename(filename):
	"""Sanitizes untrusted uploaded filenames to prevent path traversal or invalid Win32 characters."""
	base = os.path.basename(str(filename or "").replace("\\", "/")).strip()
	base = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base)
	base = base.strip(" .")
	return base or "tep_ dinh_kem.bin"


def formatSizeHuman(numBytes):
	if numBytes >= 1024 * 1024 * 1024:
		return f"{numBytes / (1024.0 ** 3):.2f} GB"
	if numBytes >= 1024 * 1024:
		return f"{numBytes / (1024.0 ** 2):.1f} MB"
	if numBytes >= 1024:
		return f"{numBytes / 1024.0:.1f} KB"
	return f"{numBytes} B"


def buildWindowsJoinBatContent(originalFilename, partFilenames, expectedSize, expectedSha256=""):
	"""
	Creates a lightweight, zero-dependency Windows .bat script (`Ghep_File_<TenFile>.bat`)
	that verifies all .partNNN files are present in the folder, joins them bit-for-bit via `copy /b`,
	and checks integrity.
	"""
	safeOut = originalFilename.replace('"', "")
	lines = [
		"@echo off",
		"chcp 65001 >nul",
		"setlocal EnableDelayedExpansion",
		'cd /d "%~dp0"',
		"echo ================================================================",
		"echo   kZalo v5.0.0 - Cong Cu Ghep Tep Lon Tu Dong (Toi da 2GB)",
		"echo   Sang lap va Ban quyen: Nguyen Van Khang (KIT Technology)",
		"echo ================================================================",
		f'echo Tep goc can ghep: "{safeOut}" ({expectedSize} bytes)',
		"echo.",
	]

	for idx, pName in enumerate(partFilenames, 1):
		safePart = pName.replace('"', "")
		lines.extend([
			f'if not exist "{safePart}" (',
			f'    echo [LOI] Thieu phan {idx}/{len(partFilenames)}: "{safePart}"',
			'    echo Vui long tai day du tat ca cac phan ve cung mot thu muc roi chay lai!',
			"    pause",
			"    exit /b 1",
			")",
		])

	lines.append("echo Dang ghep cac phan thanh tep nguyen ven, vui long doi...")
	plusExpr = "+".join(f'"{p.replace(chr(34), "")}"' for p in partFilenames)
	if len(plusExpr) < 7000:
		lines.append(f'copy /b {plusExpr} "{safeOut}" >nul')
	else:
		firstP = partFilenames[0].replace('"', "")
		lines.append(f'copy /b "{firstP}" "{safeOut}" >nul')
		for pName in partFilenames[1:]:
			sp = pName.replace('"', "")
			lines.append(f'copy /b "{safeOut}"+"{sp}" "{safeOut}" >nul')

	lines.extend([
		"if errorlevel 1 (",
		"    echo [LOI] Qua trinh ghep tep gap su co. Vui long kiem tra dung luong o dia!",
		"    pause",
		"    exit /b 2",
		")",
		f'for %%A in ("{safeOut}") do set "ACTUAL_SIZE=%%~zA"',
		f'if not "!ACTUAL_SIZE!"=="{expectedSize}" (',
		f'    echo [CANH BAO] Dung luong sau khi ghep (!ACTUAL_SIZE!) khac dung luong goc ({expectedSize})!',
		"    pause",
		"    exit /b 3",
		")",
	])

	if expectedSha256:
		lines.append(f"echo Ma kiem tra SHA-256 goc: {expectedSha256}")

	lines.extend([
		"echo.",
		f'echo [HOAN TAT] Da ghep thanh cong 100%% tep: "{safeOut}"!',
		"pause",
		"exit /b 0",
	])
	return "\r\n".join(lines) + "\r\n"


def splitLargeFileWithJoiner(
	srcFilePath,
	outDir,
	originalFilename="",
	partSizeBytes=SPLIT_PART_SIZE_BYTES,
	chunkBytes=STREAM_CHUNK_BYTES,
	progressCallback=None,
	cancelEvent=None,
):
	"""
	Splits `srcFilePath` into `<= 95MB` parts (`<Name>.part001`, `<Name>.part002`, ...) inside `outDir`,
	plus `Ghep_File_<Name>.bat`. Streams in 4MB chunks so RAM stays ~4MB even on 2GB files.
	Returns dict: {originalFilename, totalSize, sha256, partPaths, batPath, totalParts}.
	"""
	if not os.path.isfile(srcFilePath):
		raise FileNotFoundError(f"Không tìm thấy tệp nguồn: {srcFilePath}")

	totalSize = os.path.getsize(srcFilePath)
	if totalSize <= 0:
		raise ValueError("Tệp rỗng (0 byte), không thể gửi.")
	if totalSize > MAX_UPLOAD_FILE_BYTES:
		raise ValueError(f"Dung lượng tệp ({formatSizeHuman(totalSize)}) vượt quá giới hạn tối đa 2GB.")

	os.makedirs(outDir, exist_ok=True)
	origName = sanitizeFilename(originalFilename or os.path.basename(srcFilePath))
	totalParts = max(1, int(math.ceil(float(totalSize) / float(partSizeBytes))))

	partPaths = []
	partNames = []
	hasher = hashlib.sha256()
	bytesProcessed = 0

	with open(srcFilePath, "rb") as srcF:
		for partIdx in range(1, totalParts + 1):
			if cancelEvent is not None and cancelEvent.is_set():
				raise InterruptedError("Đã hủy tác vụ cắt tệp.")
			pName = f"{origName}.part{partIdx:03d}"
			pPath = os.path.join(outDir, pName)
			remainingInPart = partSizeBytes
			with open(pPath, "wb") as partF:
				while remainingInPart > 0:
					if cancelEvent is not None and cancelEvent.is_set():
						raise InterruptedError("Đã hủy tác vụ cắt tệp.")
					toRead = min(chunkBytes, remainingInPart)
					buf = srcF.read(toRead)
					if not buf:
						break
					partF.write(buf)
					hasher.update(buf)
					remainingInPart -= len(buf)
					bytesProcessed += len(buf)
					if callable(progressCallback):
						pct = int((bytesProcessed * 100) // max(1, totalSize))
						progressCallback(partIdx, totalParts, pct)
			partPaths.append(pPath)
			partNames.append(pName)

	digest = hasher.hexdigest()
	stemNoSpace = re.sub(r"\s+", "_", origName)
	batName = f"Ghep_File_{stemNoSpace}.bat"
	batPath = os.path.join(outDir, batName)
	batContent = buildWindowsJoinBatContent(origName, partNames, totalSize, expectedSha256=digest)
	with open(batPath, "wb") as bf:
		bf.write(batContent.encode("utf-8"))

	return {
		"originalFilename": origName,
		"totalSize": totalSize,
		"sha256": digest,
		"partPaths": partPaths,
		"partNames": partNames,
		"batPath": batPath,
		"batName": batName,
		"totalParts": len(partPaths),
	}


class Win32ClipboardSnapshot:
	"""Backs up and restores the user's Windows Clipboard (Unicode Text or File Drop List) safely."""

	@staticmethod
	def _openClipboardRetry(retries=8, delaySec=0.025):
		if user32 is None:
			return False
		for _ in range(retries):
			try:
				if user32.OpenClipboard(None):
					return True
			except Exception:
				pass
			time.sleep(delaySec)
		return False

	@classmethod
	def backup(cls):
		snap = {"format": None, "data": None}
		if user32 is None or kernel32 is None:
			return snap
		if not cls._openClipboardRetry():
			return snap
		try:
			if user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
				hMem = user32.GetClipboardData(CF_UNICODETEXT)
				if hMem:
					ptr = kernel32.GlobalLock(hMem)
					if ptr:
						try:
							txt = ctypes.wstring_at(ptr)
							snap = {"format": CF_UNICODETEXT, "data": txt}
						finally:
							kernel32.GlobalUnlock(hMem)
			elif user32.IsClipboardFormatAvailable(CF_HDROP):
				hMem = user32.GetClipboardData(CF_HDROP)
				if hMem:
					size = kernel32.GlobalSize(hMem)
					ptr = kernel32.GlobalLock(hMem)
					if ptr and 0 < size < 1024 * 1024:
						try:
							raw = ctypes.string_at(ptr, size)
							snap = {"format": CF_HDROP, "data": raw}
						finally:
							kernel32.GlobalUnlock(hMem)
		except Exception as e:
			log.debugWarning(f"kZalo clipboard backup error: {e}")
		finally:
			try:
				user32.CloseClipboard()
			except Exception:
				pass
		return snap

	@classmethod
	def restore(cls, snap):
		if user32 is None or kernel32 is None or not isinstance(snap, dict):
			return
		fmt = snap.get("format")
		data = snap.get("data")
		if fmt == CF_UNICODETEXT and isinstance(data, str):
			cls.setUnicodeText(data)
		elif fmt == CF_HDROP and isinstance(data, (bytes, bytearray)):
			cls._setRawClipboardBytes(CF_HDROP, bytes(data))
		elif fmt is None:
			if cls._openClipboardRetry():
				try:
					user32.EmptyClipboard()
				finally:
					user32.CloseClipboard()

	@classmethod
	def _setRawClipboardBytes(cls, fmt, payloadBytes):
		if user32 is None or kernel32 is None:
			return False
		if not cls._openClipboardRetry():
			return False
		try:
			user32.EmptyClipboard()
			hMem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(payloadBytes))
			if not hMem:
				return False
			ptr = kernel32.GlobalLock(hMem)
			if not ptr:
				kernel32.GlobalFree(hMem)
				return False
			try:
				ctypes.memmove(ptr, payloadBytes, len(payloadBytes))
			finally:
				kernel32.GlobalUnlock(hMem)
			if not user32.SetClipboardData(fmt, hMem):
				kernel32.GlobalFree(hMem)
				return False
			return True
		except Exception as e:
			log.debugWarning(f"kZalo _setRawClipboardBytes error: {e}")
			return False
		finally:
			try:
				user32.CloseClipboard()
			except Exception:
				pass

	@classmethod
	def setUnicodeText(cls, text):
		encoded = (str(text or "") + "\x00").encode("utf-16-le")
		return cls._setRawClipboardBytes(CF_UNICODETEXT, encoded)

	@classmethod
	def setFileDropList(cls, filePaths):
		"""Writes CF_HDROP (DROPFILES header + UTF-16LE paths) so Ctrl+V attaches file(s) directly in Zalo PC."""
		if isinstance(filePaths, str):
			filePaths = [filePaths]
		absPaths = [os.path.abspath(p) for p in filePaths if p and os.path.exists(p)]
		if not absPaths:
			return False
		# DROPFILES struct: pFiles=20, pt.x=0, pt.y=0, fNC=0, fWide=1 (UTF-16LE)
		header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
		body = ("\x00".join(absPaths) + "\x00\x00").encode("utf-16-le")
		return cls._setRawClipboardBytes(CF_HDROP, header + body)


def _sendKeyChord(vkModifiers, vkMain):
	"""Synthesizes keyboard shortcut via Win32 keybd_event safely."""
	if user32 is None:
		return
	for mod in vkModifiers:
		user32.keybd_event(mod, 0, 0, 0)
	time.sleep(0.015)
	user32.keybd_event(vkMain, 0, 0, 0)
	time.sleep(0.015)
	user32.keybd_event(vkMain, 0, KEYEVENTF_KEYUP, 0)
	time.sleep(0.015)
	for mod in reversed(vkModifiers):
		user32.keybd_event(mod, 0, KEYEVENTF_KEYUP, 0)


class DefaultWin32ZaloBackend:
	"""
	Default UI automation bridge on Windows that brings Zalo PC to foreground,
	selects the requested conversation if needed, pastes via Clipboard (backing up & restoring user's clipboard),
	and presses Enter to send.
	"""

	def __init__(self, pluginRef):
		self.pluginRef = pluginRef  # weakref.ref(GlobalPlugin)

	def _bringZaloMainWindowToFront(self):
		plugin = self.pluginRef() if callable(self.pluginRef) else None
		if plugin is None:
			return False
		try:
			import api
			wins = plugin._findZaloWindows()
			targetWin = None
			for w in wins:
				appName = plugin._getAppNameSafe(w)
				if appName == "zalo":
					targetWin = w
					break
			if targetWin is None and wins:
				targetWin = wins[0]
			if targetWin is None:
				fg = api.getForegroundObject()
				if fg and plugin._isZaloForeground():
					targetWin = fg
			if targetWin is None:
				return False

			hwnd = int(getattr(targetWin, "windowHandle", 0) or 0)
			if hwnd and user32 is not None:
				try:
					if user32.IsIconic(hwnd):
						user32.ShowWindow(hwnd, SW_RESTORE)
						time.sleep(0.18)
					user32.SetForegroundWindow(hwnd)
				except Exception:
					pass
			try:
				targetWin.setFocus()
			except Exception:
				pass
			time.sleep(0.16)
			return True
		except Exception as e:
			log.debugWarning(f"kZalo _bringZaloMainWindowToFront error: {e}")
			return False

	def _ensureTargetChatAndFocusComposer(self, targetChat=""):
		plugin = self.pluginRef() if callable(self.pluginRef) else None
		if plugin is None:
			return False
		if not self._bringZaloMainWindowToFront():
			return False

		desired = (targetChat or "").strip()
		if desired:
			currentChat = (plugin._getActiveChatTitle(forceRefresh=True) or "").strip()
			if not currentChat or currentChat.lower() != desired.lower():
				# Switch conversation in Zalo PC via Ctrl+F search box
				savedClip = Win32ClipboardSnapshot.backup()
				try:
					_sendKeyChord([VK_CONTROL], VK_F)
					time.sleep(0.20)
					_sendKeyChord([VK_CONTROL], VK_A)
					time.sleep(0.04)
					_sendKeyChord([], VK_BACK)
					time.sleep(0.04)
					Win32ClipboardSnapshot.setUnicodeText(desired)
					_sendKeyChord([VK_CONTROL], VK_V)
					time.sleep(0.48)
					_sendKeyChord([], VK_DOWN)
					time.sleep(0.08)
					_sendKeyChord([], VK_RETURN)
					time.sleep(0.38)
				finally:
					Win32ClipboardSnapshot.restore(savedClip)

		# Focus the message input box
		try:
			plugin._focusComposerQuietly()
		except Exception:
			pass
		time.sleep(0.10)
		return True

	def sendText(self, targetChat, text):
		savedClip = Win32ClipboardSnapshot.backup()
		try:
			if not self._ensureTargetChatAndFocusComposer(targetChat):
				raise RuntimeError("Không tìm thấy cửa sổ Zalo PC đang mở trên máy chính.")
			if not Win32ClipboardSnapshot.setUnicodeText(text):
				raise RuntimeError("Không thể truy cập bộ nhớ tạm Windows để dán tin nhắn.")
			time.sleep(0.05)
			_sendKeyChord([VK_CONTROL], VK_V)
			time.sleep(0.18)
			_sendKeyChord([], VK_RETURN)
			time.sleep(0.15)
			return True
		finally:
			Win32ClipboardSnapshot.restore(savedClip)

	def sendSingleFile(self, targetChat, filePath):
		savedClip = Win32ClipboardSnapshot.backup()
		try:
			if not self._ensureTargetChatAndFocusComposer(targetChat):
				raise RuntimeError("Không tìm thấy cửa sổ Zalo PC đang mở trên máy chính.")
			if not Win32ClipboardSnapshot.setFileDropList([filePath]):
				raise RuntimeError("Không thể nạp tệp vào bộ nhớ tạm Windows (CF_HDROP).")
			time.sleep(0.08)
			_sendKeyChord([VK_CONTROL], VK_V)
			# Give Zalo PC time to inspect & stage the pasted attachment before hitting Enter if needed
			time.sleep(0.65)
			_sendKeyChord([], VK_RETURN)
			time.sleep(0.25)
			return True
		finally:
			Win32ClipboardSnapshot.restore(savedClip)


class KZaloSendDispatcher:
	"""
	Sequential FIFO dispatcher handling:
	  1. Two-way text messages from >2 simultaneous devices (`enqueueTextMessage`)
	  2. Large file transfers up to 2GB (`<= 100MB` direct send; `> 100MB..2GB` Auto-Split 95MB + `.bat` joiner)
	"""

	def __init__(self, vault, backend=None, announceCallback=None, partDelayGetter=None):
		self.vault = vault
		self.backend = backend
		self.announceCallback = announceCallback
		self.partDelayGetter = partDelayGetter or (lambda: 3.5)
		self._queue = queue.Queue()
		self._lock = threading.RLock()
		self._stopEvt = threading.Event()
		self._jobs = collections.OrderedDict()  # jobId -> jobDict (kept up to 40 recent jobs)
		self._progressListeners = []
		self._worker = threading.Thread(target=self._workerLoop, name="kZaloSendDispatcher", daemon=True)
		self._worker.start()

	def registerProgressListener(self, cb):
		with self._lock:
			if callable(cb) and cb not in self._progressListeners:
				self._progressListeners.append(cb)

	def unregisterProgressListener(self, cb):
		with self._lock:
			if cb in self._progressListeners:
				self._progressListeners.remove(cb)

	def getRecentJobs(self, limit=15):
		with self._lock:
			vals = list(self._jobs.values())[-limit:]
			return [dict(j) for j in reversed(vals)]

	def _updateJob(self, jobId, notify=True, speakText="", **fields):
		with self._lock:
			job = self._jobs.get(jobId)
			if job is None:
				return
			job.update(fields)
			job["updatedAt"] = time.time()
			snap = dict(job)
			listeners = list(self._progressListeners)

		if speakText and callable(self.announceCallback):
			try:
				self.announceCallback(speakText)
			except Exception:
				pass

		if notify:
			for cb in listeners:
				try:
					cb(snap)
				except Exception:
					pass

	def _createJobRecord(self, jobType, targetChat, label, sourceDevice="local"):
		jobId = uuid.uuid4().hex[:12]
		rec = {
			"jobId": jobId,
			"type": jobType,
			"targetChat": targetChat or "",
			"label": label,
			"sourceDevice": sourceDevice,
			"status": "queued",
			"percent": 0,
			"sentParts": 0,
			"totalParts": 1,
			"detail": "Đang xếp hàng chờ gửi...",
			"error": "",
			"createdAt": time.time(),
			"updatedAt": time.time(),
		}
		with self._lock:
			while len(self._jobs) >= 40:
				self._jobs.popitem(last=False)
			self._jobs[jobId] = rec
		return jobId, dict(rec)

	def enqueueTextMessage(self, targetChat, text, sourceDevice="web"):
		cleanTxt = str(text or "").strip()
		if not cleanTxt:
			raise ValueError("Nội dung tin nhắn không được để trống.")
		if len(cleanTxt) > 4000:
			raise ValueError("Tin nhắn vượt quá độ dài tối đa 4000 ký tự.")
		jobId, rec = self._createJobRecord("text", targetChat, cleanTxt[:60], sourceDevice=sourceDevice)
		self._queue.put(("text", jobId, targetChat or "", cleanTxt, False))
		self._updateJob(jobId, status="queued", detail="Đang chờ gửi tin nhắn...")
		return rec

	def enqueueFileTransfer(self, filePath, originalFilename="", targetChat="", sourceDevice="local", cleanupSourceAfter=False):
		if not filePath or not os.path.isfile(filePath):
			raise FileNotFoundError("Không tìm thấy tệp cần gửi.")
		fSize = os.path.getsize(filePath)
		if fSize <= 0:
			raise ValueError("Tệp rỗng (0 byte), không thể gửi.")
		if fSize > MAX_UPLOAD_FILE_BYTES:
			if cleanupSourceAfter:
				try:
					os.remove(filePath)
				except Exception:
					pass
			raise ValueError(f"Dung lượng tệp ({formatSizeHuman(fSize)}) vượt quá giới hạn 2GB.")

		origName = sanitizeFilename(originalFilename or os.path.basename(filePath))
		jobId, rec = self._createJobRecord("file", targetChat, f"{origName} ({formatSizeHuman(fSize)})", sourceDevice=sourceDevice)
		self._queue.put(("file", jobId, targetChat or "", (filePath, origName, fSize), bool(cleanupSourceAfter)))
		modeDesc = "gửi trực tiếp" if fSize <= ZALO_DIRECT_LIMIT_BYTES else "tự động chia nhỏ 95MB/phần"
		self._updateJob(
			jobId,
			status="queued",
			detail=f"Đã xếp hàng {origName} ({formatSizeHuman(fSize)} — {modeDesc})"
		)
		return rec

	def shutdown(self):
		self._stopEvt.set()
		self._queue.put(("quit", "", "", None, False))
		if self._worker.is_alive() and self._worker is not threading.current_thread():
			try:
				self._worker.join(timeout=2.0)
			except Exception:
				pass

	def _workerLoop(self):
		comInit = False
		try:
			import comtypes
			comtypes.CoInitialize()
			comInit = True
		except Exception:
			pass

		try:
			while not self._stopEvt.is_set():
				try:
					taskType, jobId, targetChat, payload, cleanupSource = self._queue.get(timeout=0.5)
				except queue.Empty:
					continue

				if taskType == "quit":
					break
				elif taskType == "text":
					self._executeTextJob(jobId, targetChat, payload)
				elif taskType == "file":
					filePath, origName, fSize = payload
					self._executeFileJob(jobId, targetChat, filePath, origName, fSize, cleanupSource)
		finally:
			if comInit:
				try:
					import comtypes
					comtypes.CoUninitialize()
				except Exception:
					pass

	def _executeTextJob(self, jobId, targetChat, text):
		try:
			self._updateJob(jobId, status="sending", percent=30, detail="Đang chuyển tin nhắn vào Zalo PC...")
			if self.backend is None:
				raise RuntimeError("Chưa gắn bộ điều khiển Zalo PC.")
			self.backend.sendText(targetChat, text)

			# Record immediately in AntiRecallVault so all connected Multi-Device screens update instantaneously!
			if self.vault is not None:
				self.vault.captureMessage(
					rawText=text,
					sender="Bạn",
					senderSide="self",
					chatTitle=targetChat or "Hội thoại Zalo",
					msgTime=time.strftime("%H:%M"),
					dateGroup="Hôm nay",
					source="web_bridge_send",
				)
			self._updateJob(jobId, status="completed", percent=100, sentParts=1, totalParts=1, detail="Đã gửi tin nhắn thành công.")
		except Exception as e:
			log.debugWarning(f"kZalo _executeTextJob error: {e}")
			self._updateJob(jobId, status="failed", error=str(e), detail=f"Lỗi gửi tin: {e}")

	def _executeFileJob(self, jobId, targetChat, filePath, origName, fSize, cleanupSource):
		tempSplitDir = None
		stagingDir = None
		try:
			if self.backend is None:
				raise RuntimeError("Chưa gắn bộ điều khiển Zalo PC.")

			# Case 1: File <= 100MB -> Send directly into Zalo PC!
			if fSize <= ZALO_DIRECT_LIMIT_BYTES:
				sendPath = filePath
				# If uploaded via stream with a random temp filename, stage under exact original filename so Zalo shows clean name!
				if os.path.basename(filePath) != origName:
					stagingDir = tempfile.mkdtemp(prefix="kzalo_direct_")
					stagedFile = os.path.join(stagingDir, origName)
					shutil.copy2(filePath, stagedFile)
					sendPath = stagedFile

				self._updateJob(
					jobId,
					status="sending",
					percent=25,
					totalParts=1,
					detail=f"Đang gửi trực tiếp {origName} ({formatSizeHuman(fSize)})...",
					speakText=f"Đang gửi tệp {origName} vào Zalo."
				)
				self.backend.sendSingleFile(targetChat, sendPath)
				if self.vault is not None:
					self.vault.captureMessage(
						rawText=f"[Đã gửi tệp đính kèm: {origName} ({formatSizeHuman(fSize)})]",
						sender="Bạn",
						senderSide="self",
						chatTitle=targetChat or "Hội thoại Zalo",
						msgTime=time.strftime("%H:%M"),
						dateGroup="Hôm nay",
						source="file_transfer",
					)
				self._updateJob(
					jobId,
					status="completed",
					percent=100,
					sentParts=1,
					totalParts=1,
					detail=f"Đã gửi xong tệp {origName} ({formatSizeHuman(fSize)}).",
					speakText=f"Đã gửi hoàn tất tệp {origName}."
				)
				return

			# Case 2: File > 100MB up to 2GB -> Auto-Split 95MB parts + Generate Windows Joiner .bat!
			tempSplitDir = tempfile.mkdtemp(prefix="kzalo_split2gb_")
			self._updateJob(
				jobId,
				status="splitting",
				percent=2,
				detail=f"Đang cắt tệp lớn {origName} ({formatSizeHuman(fSize)}) thành các phần 95MB...",
				speakText=f"Tệp {origName} lớn hơn 100 mê ga bai. Đang tự động chia thành các phần 95 mê ga bai."
			)

			lastAnnouncedSplitBucket = -1

			def _onSplitProgress(partIdx, totalParts, pct):
				nonlocal lastAnnouncedSplitBucket
				scaledPct = max(2, min(40, int(pct * 0.40)))
				bucket = pct // 25
				if bucket != lastAnnouncedSplitBucket:
					lastAnnouncedSplitBucket = bucket
					self._updateJob(
						jobId,
						status="splitting",
						percent=scaledPct,
						totalParts=totalParts + 1,
						detail=f"Đang cắt phần {partIdx}/{totalParts} ({pct}%)..."
					)

			splitMeta = splitLargeFileWithJoiner(
				srcFilePath=filePath,
				outDir=tempSplitDir,
				originalFilename=origName,
				partSizeBytes=SPLIT_PART_SIZE_BYTES,
				progressCallback=_onSplitProgress,
				cancelEvent=self._stopEvt,
			)

			allFilesToSend = list(splitMeta["partPaths"]) + [splitMeta["batPath"]]
			totalDeliveries = len(allFilesToSend)
			partDelay = max(0.0, float(self.partDelayGetter()))

			for idx, itemPath in enumerate(allFilesToSend, 1):
				if self._stopEvt.is_set():
					raise InterruptedError("Tác vụ gửi tệp bị dừng do tắt NVDA.")
				itemName = os.path.basename(itemPath)
				pct = 40 + int((idx - 1) * 58 // max(1, totalDeliveries))
				self._updateJob(
					jobId,
					status="sending",
					percent=pct,
					sentParts=idx - 1,
					totalParts=totalDeliveries,
					detail=f"Đang gửi ({idx}/{totalDeliveries}): {itemName}...",
					speakText=f"Đang gửi phần {idx} trên {totalDeliveries}."
				)
				self.backend.sendSingleFile(targetChat, itemPath)
				if idx < totalDeliveries and partDelay > 0:
					if self._stopEvt.wait(partDelay):
						raise InterruptedError("Tác vụ gửi tệp bị dừng.")

			# Send a concise instruction caption so the receiver knows how to click the .bat joiner!
			guideNote = (
				f"[kZalo Auto-Split] Đã gửi tệp lớn {origName} ({formatSizeHuman(fSize)}) gồm "
				f"{splitMeta['totalParts']} phần (.part001..part{splitMeta['totalParts']:03d}) và tệp ghép tự động "
				f"{splitMeta['batName']}. Tải tất cả về cùng 1 thư mục rồi mở {splitMeta['batName']} để ghép nguyên vẹn 100%."
			)
			try:
				self.backend.sendText(targetChat, guideNote)
			except Exception:
				pass

			if self.vault is not None:
				self.vault.captureMessage(
					rawText=guideNote,
					sender="Bạn",
					senderSide="self",
					chatTitle=targetChat or "Hội thoại Zalo",
					msgTime=time.strftime("%H:%M"),
					dateGroup="Hôm nay",
					source="file_transfer",
				)

			self._updateJob(
				jobId,
				status="completed",
				percent=100,
				sentParts=totalDeliveries,
				totalParts=totalDeliveries,
				detail=f"Hoàn tất 100%: Đã gửi {splitMeta['totalParts']} phần + {splitMeta['batName']} và dọn sạch bộ nhớ tạm.",
				speakText=f"Đã gửi hoàn tất tệp lớn {origName} gồm {splitMeta['totalParts']} phần kèm tệp ghép nối."
			)
		except Exception as e:
			log.debugWarning(f"kZalo _executeFileJob error: {e}")
			self._updateJob(
				jobId,
				status="failed",
				error=str(e),
				detail=f"Lỗi gửi tệp {origName}: {e}",
				speakText=f"Không thể gửi tệp {origName}: {e}"
			)
		finally:
			if stagingDir and os.path.isdir(stagingDir):
				shutil.rmtree(stagingDir, ignore_errors=True)
			if tempSplitDir and os.path.isdir(tempSplitDir):
				shutil.rmtree(tempSplitDir, ignore_errors=True)
			if cleanupSource and filePath and os.path.isfile(filePath):
				try:
					os.remove(filePath)
				except Exception:
					pass
