"""Minimal headless-Chromium driver for theme checks, over the DevTools protocol.

No extra dependency: it uses the `websockets` package already in the bench env and a
Chromium headless shell binary (Playwright's cache by default, or $START_SUPPORT_CHROME).
Each run uses a fresh profile, so localStorage starts empty (no stored theme choice).
"""

import asyncio
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

from websockets.asyncio.client import connect

CHROME_GLOBS = (
	"~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
	"~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome",
)


def find_chrome() -> str | None:
	if path := os.environ.get("START_SUPPORT_CHROME"):
		return path if os.path.isfile(path) else None
	for pattern in CHROME_GLOBS:
		if matches := sorted(glob.glob(os.path.expanduser(pattern))):
			return matches[-1]
	return None


class HeadlessPage:
	"""Start Chromium, open one page with a session cookie, evaluate JS in it."""

	def __init__(self, chrome: str, host: str, port: int):
		self.chrome, self.host, self.port = chrome, host, port
		self.profile = tempfile.mkdtemp(prefix="ss-theme-check-")
		self.proc = None
		self.page_ws = None

	def __enter__(self):
		self.proc = subprocess.Popen(
			[
				self.chrome,
				"--headless",
				"--remote-debugging-port=0",
				f"--user-data-dir={self.profile}",
				# The site name may not be in /etc/hosts; route it to the local bench.
				f"--host-resolver-rules=MAP {self.host} 127.0.0.1",
				"--window-size=1400,900",
				"about:blank",
			],
			stdout=subprocess.DEVNULL,
			stderr=subprocess.PIPE,
			text=True,
		)
		devtools_port = self._read_devtools_port()
		with urllib.request.urlopen(f"http://127.0.0.1:{devtools_port}/json/list", timeout=10) as r:
			targets = json.load(r)
		self.page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t["type"] == "page")
		return self

	def __exit__(self, *exc):
		if self.proc:
			self.proc.terminate()
			try:
				self.proc.wait(timeout=10)
			except subprocess.TimeoutExpired:
				self.proc.kill()
		shutil.rmtree(self.profile, ignore_errors=True)

	def _read_devtools_port(self, timeout=20) -> int:
		deadline = time.monotonic() + timeout
		while time.monotonic() < deadline:
			line = self.proc.stderr.readline()
			if m := re.search(r"DevTools listening on ws://[^:]+:(\d+)/", line or ""):
				return int(m.group(1))
			if self.proc.poll() is not None:
				break
		raise RuntimeError("Chromium did not start (no DevTools endpoint)")

	def open_and_evaluate(self, path: str, cookie_sid: str, ready_js: str, result_js: str, timeout=45):
		"""Navigate to `path` with the `sid` cookie, wait until `ready_js` is truthy, return `result_js`."""
		return asyncio.run(self._run(path, cookie_sid, ready_js, result_js, timeout))

	async def _run(self, path, cookie_sid, ready_js, result_js, timeout):
		base = f"http://{self.host}:{self.port}"
		async with connect(self.page_ws, max_size=None) as ws:
			msg_id = 0

			async def send(method, **params):
				nonlocal msg_id
				msg_id += 1
				await ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
				while True:
					reply = json.loads(await ws.recv())
					if reply.get("id") == msg_id:
						if "error" in reply:
							raise RuntimeError(f"{method}: {reply['error']}")
						return reply.get("result", {})

			async def evaluate(expression):
				result = await send("Runtime.evaluate", expression=expression, returnByValue=True)
				if "exceptionDetails" in result:
					raise RuntimeError(f"JS error: {result['exceptionDetails'].get('text')}")
				return result["result"].get("value")

			await send("Network.enable")
			await send("Network.setCookie", name="sid", value=cookie_sid, url=base, httpOnly=True)
			await send("Page.navigate", url=base + path)

			deadline = time.monotonic() + timeout
			while time.monotonic() < deadline:
				try:
					if await evaluate(ready_js):
						return await evaluate(result_js)
				except RuntimeError:
					pass  # page still loading
				await asyncio.sleep(0.5)
			raise TimeoutError(f"{path} not ready after {timeout}s")
