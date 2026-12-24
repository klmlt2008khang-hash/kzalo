# -*- coding: utf-8 -*-
# kZalo v5.1.0 - Thread-Safe Background UIAutomation Watcher for Zalo PC
# Uses a dedicated thread-local IUIAutomation COM client (MTA/STA safe, NEVER touches Main-Thread NVDAObjects!)
# Captures incoming messages & recalls every 500ms even when Zalo PC is unfocused or behind other windows!
# Founder & Copyright: Nguyễn Văn Khang (KIT Technology)

import time
import ctypes
from ctypes import wintypes
import threading

try:
	import logHandler
	log = logHandler.log
except Exception:
	import logging
	log = logging.getLogger("kzalo")
	if not hasattr(log, "debugWarning"):
		log.debugWarning = log.debug

from .anti_recall import (
	isRecalledText,
	isSystemOrCallNoise,
	extractTimeFromText,
	extractDateGroupFromText,
	extractChatNameFromComposer,
	parseSidebarRowSegments,
	cleanMessageText,
)

user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
kernel32 = ctypes.windll.kernel32 if hasattr(ctypes, "windll") else None

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _getProcessExeBasename(pid):
	if not pid or kernel32 is None:
		return ""
	hProc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
	if not hProc:
		return ""
	try:
		bufLen = wintypes.DWORD(512)
		buf = ctypes.create_unicode_buffer(512)
		if kernel32.QueryFullProcessImageNameW(hProc, 0, buf, ctypes.byref(bufLen)):
			fullPath = buf.value or ""
			return fullPath.rsplit("\\", 1)[-1].lower()
	except Exception:
		pass
	finally:
		kernel32.CloseHandle(hProc)
	return ""


def findZaloMainWindowHwnd():
	"""Finds the visible top-level Zalo.exe main window handle even when Zalo is in the background!"""
	if user32 is None:
		return 0, None
	found = []

	WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

	def _enumCb(hwnd, lParam):
		try:
			if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
				return True
			rect = wintypes.RECT()
			if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
				return True
			w = rect.right - rect.left
			h = rect.bottom - rect.top
			if w < 420 or h < 320:
				return True
			pid = wintypes.DWORD(0)
			user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
			exe = _getProcessExeBasename(pid.value)
			if exe == "zalo.exe":
				found.append((w * h, int(hwnd), (rect.left, rect.top, w, h)))
		except Exception:
			pass
		return True

	try:
		user32.EnumWindows(WNDENUMPROC(_enumCb), 0)
	except Exception:
		return 0, None

	if not found:
		return 0, None
	found.sort(key=lambda item: item[0], reverse=True)
	_, bestHwnd, bestRect = found[0]
	return bestHwnd, bestRect


class ZaloBackgroundUIAWatcher:
	"""
	Dedicated daemon thread creating its own private Windows IUIAutomation COM client.
	Watches Zalo.exe even when Zalo is NOT the foreground window, with 0ms impact on NVDA's Main Thread
	and zero cross-thread IA2 marshaling errors!
	"""

	def __init__(self, vault, onRecalledCallback=None):
		self.vault = vault
		self.onRecalledCallback = onRecalledCallback
		self._stopEvt = threading.Event()
		self._thread = threading.Thread(target=self._runLoop, name="kZaloUIAWatcher", daemon=True)

	def start(self):
		if not self._thread.is_alive():
			self._thread.start()

	def stop(self):
		self._stopEvt.set()
		if self._thread.is_alive() and self._thread is not threading.current_thread():
			try:
				self._thread.join(timeout=1.2)
			except Exception:
				pass

	def _createOwnUIA(self):
		"""Creates a fresh thread-local IUIAutomation client using NVDA's generated comtypes UIAutomationClient interface."""
		import comtypes.client
		# Try importing already-generated UIAutomationClient interface from NVDA first (zero typelib generation delay!)
		try:
			from comtypes.gen.UIAutomationClient import IUIAutomation, CUIAutomation, TreeScope_Descendants
			uia = comtypes.client.CreateObject(CUIAutomation._reg_clsid_, interface=IUIAutomation)
			return uia, TreeScope_Descendants
		except Exception:
			pass
		try:
			typelib = comtypes.client.GetModule("UIAutomationCore.dll")
			uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=typelib.IUIAutomation)
			return uia, typelib.TreeScope_Descendants
		except Exception as e:
			log.debugWarning(f"kZalo UIAWatcher: own IUIAutomation unavailable: {e}")
			return None, 4

	def _runLoop(self):
		comInit = False
		try:
			import comtypes
			# COINIT_MULTITHREADED (0x0) is Microsoft's recommended apartment for IUIAutomation background clients!
			try:
				comtypes.CoInitializeEx(0)
			except Exception:
				comtypes.CoInitialize()
			comInit = True
		except Exception:
			return

		try:
			uia, treeScopeDesc = self._createOwnUIA()
			if uia is None:
				return
			trueCond = uia.CreateTrueCondition()

			if self._stopEvt.wait(1.2):
				return

			while not self._stopEvt.is_set():
				try:
					hwnd, winRect = findZaloMainWindowHwnd()
					if hwnd and winRect:
						self._pollZaloWindowUIA(uia, trueCond, treeScopeDesc, hwnd, winRect)
				except Exception as e:
					log.debugWarning(f"kZalo UIAWatcher poll error: {e}")

				if self._stopEvt.wait(0.65):
					break
		finally:
			if comInit:
				try:
					import comtypes
					comtypes.CoUninitialize()
				except Exception:
					pass

	def _pollZaloWindowUIA(self, uia, trueCond, treeScopeDesc, hwnd, winRect):
		wLeft, wTop, wWidth, wHeight = winRect
		rootEl = uia.ElementFromHandle(hwnd)
		if not rootEl:
			return

		# Use a fast CacheRequest so Name + BoundingRectangle + ControlType come back in ONE cross-process bulk call!
		cacheReq = uia.CreateCacheRequest()
		cacheReq.AddProperty(30005)  # UIA_NamePropertyId
		cacheReq.AddProperty(30001)  # UIA_BoundingRectanglePropertyId
		cacheReq.AddProperty(30003)  # UIA_ControlTypePropertyId
		cacheReq.AddProperty(30011)  # UIA_AutomationIdPropertyId

		arr = rootEl.FindAllBuildCache(treeScopeDesc, trueCond, cacheReq)
		if not arr:
			return
		totalLen = min(arr.Length, 650)
		if totalLen <= 0:
			return

		# Pass 1: Detect exact Center Chat Pane bounds (composer 'Nhập @, tin nhắn tới ...' and Right Panel 'Thông tin hội thoại')
		chatTitle = ""
		sidebarRight = wLeft + (min(int(wWidth * 0.33), 395) if wWidth >= 1000 else int(wWidth * 0.32))
		paneRight = wLeft + wWidth - 10
		paneTop = wTop + 62
		paneBottom = wTop + int(wHeight * 0.86)

		nodes = []
		for i in range(totalLen):
			try:
				el = arr.GetElement(i)
				name = (el.CachedName or "").strip()
				if not name:
					continue
				rc = el.CachedBoundingRectangle
				left, top, width, height = int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)
				if width <= 2 or height <= 2:
					continue
				low = name.lower()
				if "tin nhắn tới" in low or "message to" in low:
					cName = extractChatNameFromComposer(name)
					if cName:
						chatTitle = cName
					if width >= 180 and top > wTop + int(wHeight * 0.60):
						sidebarRight = max(wLeft + 180, left - 12)
						paneRight = min(paneRight, left + width + 48)
						paneBottom = min(paneBottom, top - 6)
				elif low == "thông tin hội thoại" and left > wLeft + int(wWidth * 0.58):
					# Right info panel is open! Clamp paneRight strictly to the left of the right panel!
					paneRight = min(paneRight, left - 24)

				nodes.append((left, top, width, height, name))
			except Exception:
				pass

		if not nodes:
			return

		# Pass 2: Group Left Sidebar rows (x < sidebarRight) by vertical band (~68px per conversation row)
		sidebarRows = []
		for left, top, width, height, name in nodes:
			cx = left + width // 2
			if wLeft + 48 <= cx < sidebarRight and (wTop + 95) <= top <= (wTop + wHeight - 20) and height <= 95:
				sidebarRows.append((top, left, name))

		sidebarRows.sort(key=lambda r: (r[0], r[1]))
		clusteredSidebar = []
		for top, left, name in sidebarRows:
			if clusteredSidebar and abs(top - clusteredSidebar[-1][0]) <= 38:
				clusteredSidebar[-1][1].append(name)
			else:
				clusteredSidebar.append((top, [name]))

		newlyRecalled = []
		seenSidebarChats = set()
		for _, segList in clusteredSidebar[:12]:
			cName, preview = parseSidebarRowSegments(" | ".join(segList))
			if cName and preview and cName.lower() not in seenSidebarChats:
				seenSidebarChats.add(cName.lower())
				recItem = self.vault.ingestSidebarPreview(cName, preview)
				if recItem:
					newlyRecalled.append(recItem)

		# Pass 3: Group Center Chat Pane bubbles (sidebarRight <= cx <= paneRight, paneTop <= top < paneBottom)
		paneW = paneRight - sidebarRight
		if paneW < 180:
			return

		chatNodes = []
		for left, top, width, height, name in nodes:
			cx = left + width // 2
			if sidebarRight <= cx <= paneRight and paneTop <= top < paneBottom and height <= 360:
				chatNodes.append((top, left, width, height, name))

		chatNodes.sort(key=lambda r: (r[0], r[1]))
		# Merge text + timestamp nodes belonging to the same visual bubble row (within 24px vertically & overlapping X side)
		mergedBubbles = []
		currentDate = ""
		for top, left, width, height, name in chatNodes:
			dg = extractDateGroupFromText(name)
			if dg:
				currentDate = dg
				continue
			if mergedBubbles:
				prev = mergedBubbles[-1]
				if abs(top - (prev["top"] + prev["height"] // 2)) <= 26 or (top >= prev["top"] and top <= prev["top"] + prev["height"] + 16):
					if abs(left - prev["left"]) <= 180:
						if name not in prev["parts"]:
							prev["parts"].append(name)
						prev["right"] = max(prev["right"], left + width)
						prev["left"] = min(prev["left"], left)
						prev["height"] = max(prev["height"], (top + height) - prev["top"])
						continue

			mergedBubbles.append({
				"top": top,
				"left": left,
				"right": left + width,
				"height": height,
				"dateGroup": currentDate,
				"parts": [name],
			})

		finalBubbles = []
		for mb in mergedBubbles:
			joined = " | ".join(mb["parts"])
			recalledFlag = isRecalledText(joined)
			if not recalledFlag and (isSystemOrCallNoise(joined) or not cleanMessageText(joined)):
				continue
			bWidth = mb["right"] - mb["left"]
			leftMargin = max(0, mb["left"] - sidebarRight)
			rightMargin = max(0, paneRight - mb["right"])
			if bWidth > paneW * 0.82:
				side = "unknown"
			elif leftMargin + 20 < rightMargin:
				side = "other"
			elif rightMargin + 20 < leftMargin:
				side = "self"
			else:
				side = "self" if (mb["left"] + bWidth / 2.0) >= (sidebarRight + paneRight) / 2.0 else "other"

			finalBubbles.append({
				"text": joined,
				"isRecalled": recalledFlag,
				"msgTime": extractTimeFromText(joined),
				"dateGroup": mb["dateGroup"],
				"senderSide": side,
				"sender": "Bạn" if side == "self" else "",
				"msgId": "",
			})

		if finalBubbles and chatTitle:
			recFromSnap = self.vault.ingestChatSnapshot(chatTitle, finalBubbles)
			if recFromSnap:
				newlyRecalled.extend(recFromSnap)

		if newlyRecalled and callable(self.onRecalledCallback):
			try:
				self.onRecalledCallback(newlyRecalled)
			except Exception:
				pass
