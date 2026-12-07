"""Headless colour check of the themed /helpdesk agent UI (Phase 0 risk R4, plan 1.0).

Needs the bench web server running (`bench start`) and a Chromium headless shell
(see browser.py). If either is missing the test is SKIPPED with the reason, so a
skip in the output means "not checked", never "passed".

What it proves, in a fresh browser (empty localStorage) as Administrator:
1. Dark default: data-theme="dark", localStorage.theme="dark", and frappe-ui's page
   surface resolves to the dark `--bg-100` token from tokens.css.
2. One accent check: the active sidebar item's text is the dark `--accent-ink` (lime)
   and its inset bar is `--accent`, as the bridge stylesheet sets.

3. Spec 1.5 workspace check (test_workspace_stepper_relabel_fonts_and_r5).

Side effects on start.erp, all reverted or expected: one Administrator session row
(deleted in tearDown) and Administrator's last_login/last_active (Frappe updates these
when any session starts).
"""

import json
import re
import urllib.error
import urllib.request

import frappe
from frappe.sessions import Session, delete_session, hash_sid
from frappe.tests import IntegrationTestCase

from start_support.tests.browser import HeadlessPage, find_chrome

ACTIVE_SIDEBAR_ITEM = r":is(.cursor-pointer, .group\/sidebar-item).bg-surface-elevation-3.shadow-sm"


def dark_token(name: str) -> str:
	"""Value of a token in the dark block (`:root, [data-theme="dark"]`) of tokens.css."""
	path = frappe.get_app_path("start_support", "public", "css", "tokens.css")
	with open(path) as f:
		css = f.read()
	block = re.search(r':root,\s*\[data-theme="dark"\]\s*\{(.*?)\}', css, re.S).group(1)
	return re.search(rf"{re.escape(name)}:\s*([^;]+);", block).group(1).strip()


def hex_to_rgb(value: str) -> str:
	h = value.lstrip("#")
	return "rgb({}, {}, {})".format(*(int(h[i : i + 2], 16) for i in (0, 2, 4)))


class TestHelpdeskThemeBrowser(IntegrationTestCase):
	def setUp(self):
		self.chrome = find_chrome()
		if not self.chrome:
			self.skipTest("No Chromium headless shell found (set START_SUPPORT_CHROME)")

		self.host = frappe.local.site
		self.port = frappe.conf.webserver_port or 8000
		ping = urllib.request.Request(
			f"http://127.0.0.1:{self.port}/api/method/ping", headers={"Host": self.host}
		)
		try:
			urllib.request.urlopen(ping, timeout=5)
		except urllib.error.HTTPError:
			pass  # the server answered; reachable
		except (urllib.error.URLError, OSError) as e:
			self.skipTest(f"Web server not reachable on port {self.port} ({e}); is `bench start` running?")

		self.previous_session = frappe.local.session
		frappe.local.request_ip = "127.0.0.1"
		self.sid = Session(user="Administrator", full_name="Administrator", user_type="System User").sid
		frappe.db.commit()  # the web server must see the session row

	def tearDown(self):
		if getattr(self, "sid", None):
			delete_session(sid_hash=hash_sid(self.sid), reason="start_support theme test")
			frappe.db.commit()
			remaining = frappe.db.count("Sessions", {"sid": hash_sid(self.sid)})
			self.sid = None
			frappe.local.session = self.previous_session
			self.assertEqual(remaining, 0, "test session was not deleted")

	def test_dark_default_and_accent(self):
		ready_js = f"!!document.querySelector({json.dumps(ACTIVE_SIDEBAR_ITEM)})"
		result_js = (
			"(() => {"
			"  const probe = (prop, value) => { const d = document.createElement('div');"
			"    d.style[prop] = value; document.body.appendChild(d);"
			"    const v = getComputedStyle(d)[prop]; d.remove(); return v; };"
			f"  const item = document.querySelector({json.dumps(ACTIVE_SIDEBAR_ITEM)});"
			"  const s = getComputedStyle(item);"
			"  return {"
			"    dataTheme: document.documentElement.getAttribute('data-theme'),"
			"    storedTheme: localStorage.getItem('theme'),"
			"    surfaceBase: probe('backgroundColor', 'var(--surface-base)'),"
			"    accentInk: probe('color', 'var(--accent-ink)'),"
			"    accent: probe('color', 'var(--accent)'),"
			"    itemColor: s.color,"
			"    itemShadow: s.boxShadow,"
			"    itemText: item.textContent.trim(),"
			"  };"
			"})()"
		)

		with HeadlessPage(self.chrome, self.host, self.port) as page:
			r = page.open_and_evaluate("/helpdesk/tickets", self.sid, ready_js, result_js)

		# 1. Dark default
		self.assertEqual(r["dataTheme"], "dark")
		self.assertEqual(r["storedTheme"], "dark")
		self.assertEqual(r["surfaceBase"], hex_to_rgb(dark_token("--bg-100")))

		# 2. Accent: active sidebar item uses lime ink and the lime inset bar
		self.assertEqual(r["accentInk"], hex_to_rgb(dark_token("--accent-ink")))
		self.assertEqual(r["itemColor"], r["accentInk"], f"active item {r['itemText']!r}")
		self.assertIn(r["accent"], r["itemShadow"])
		self.assertIn("inset", r["itemShadow"])

	def test_workspace_stepper_relabel_fonts_and_r5(self):
		"""Spec 1.5 (U4 condition): the stepper is drawn under the header from Ticket
		Events, does nothing (and breaks nothing) when its anchor is missing, comes back
		when the anchor returns; the list relabel, fonts, brand and R5 colours hold.
		Probe elements are added in the page only; no data is changed."""
		from start_support.api import ticket_progress

		ticket = frappe.db.get_value("HD Ticket", {}, "name", order_by="creation desc")
		if not ticket:
			self.skipTest("No HD Ticket on this site to open")
		expected = next(s["label"] for s in ticket_progress(ticket)["stages"] if s["state"] == "current")

		ready_js = """(() => {
		  const st = window.__ssCheck || (window.__ssCheck = {phase: 0, errors: []});
		  const wait = (ms) => Date.now() - st.t < ms;
		  const probe = (html) => { const d = document.createElement('div'); d.setAttribute('data-ss-probe', '1');
		    d.innerHTML = html; document.body.appendChild(d); return d.firstElementChild; };
		  if (st.phase === 0) {
		    if (!document.querySelector('#ss-ticket-stepper [aria-current=step]')) return false;
		    window.addEventListener('error', (e) => st.errors.push(String(e.message)));
		    document.fonts.load('600 16px "Space Grotesk"'); document.fonts.load('12px "JetBrains Mono"');
		    st.cell = probe('<div class="flex items-center justify-start w-full"><svg></svg><span class="truncate flex-1 text-base">Replied</span></div>');
		    st.badge = probe('<div class="rounded-full text-ink-violet-7 bg-surface-violet-2">Due in 2h</div>');
		    st.button = probe('<button class="text-ink-blue-5 bg-surface-blue-2">Start now</button>');
		    st.box = probe('<input type="checkbox" data-slot="control" checked>');
		    st.logo = probe('<svg width="10" height="10"><path d="M0 0H10V10Z" fill="#7D42FB"></path></svg>').querySelector('path');
		    st.phase = 1; st.t = Date.now(); return false;
		  }
		  if (st.phase === 1) {
		    if (wait(1500)) return false;
		    const el = document.getElementById('ss-ticket-stepper');
		    const color = (v) => { const d = document.createElement('div'); d.style.color = v; document.body.appendChild(d);
		      const c = getComputedStyle(d).color; d.remove(); return c; };
		    st.r = {
		      afterHeaderBar: el.previousElementSibling === document.getElementById('app-header').parentElement,
		      steps: el.querySelectorAll('.ss-step').length,
		      current: el.querySelector('[aria-current=step]').textContent.trim(),
		      relabel: st.cell.querySelector('span').textContent.trim(),
		      displayFont: document.fonts.check('600 16px "Space Grotesk"'),
		      monoFont: document.fonts.check('12px "JetBrains Mono"'),
		      logo: [...document.querySelectorAll('img')].some(i => (i.getAttribute('src') || '').includes('/assets/start_support/brand/')),
		      badge: getComputedStyle(st.badge).color, success: color('var(--success)'),
		      button: getComputedStyle(st.button).backgroundColor, neutral: (() => { const d = document.createElement('button');
		        d.style.backgroundColor = 'var(--surface-gray-2)'; document.body.appendChild(d); const c = getComputedStyle(d).backgroundColor; d.remove(); return c; })(),
		      box: getComputedStyle(st.box).color, accent: color('var(--accent)'),
		      logoTile: getComputedStyle(st.logo).fill, surface300: color('var(--surface-300)'),
		    };
		    document.getElementById('app-header').id = 'ss-app-header-hidden';
		    el.remove();
		    document.body.appendChild(document.createElement('i'));
		    st.phase = 2; st.t = Date.now(); return false;
		  }
		  if (st.phase === 2) {
		    if (wait(1500)) return false;
		    st.r.drawnWithoutAnchor = !!document.getElementById('ss-ticket-stepper');
		    document.getElementById('ss-app-header-hidden').id = 'app-header';
		    document.body.appendChild(document.createElement('i'));
		    st.phase = 3; st.t = Date.now(); return false;
		  }
		  if (wait(2500)) return false;
		  st.r.redrawn = !!document.querySelector('#ss-ticket-stepper [aria-current=step]');
		  st.r.pageAlive = !!document.querySelector('#app-header header');
		  st.r.errors = st.errors;
		  return true;
		})()"""
		with HeadlessPage(self.chrome, self.host, self.port) as page:
			r = page.open_and_evaluate(f"/helpdesk/tickets/{ticket}", self.sid, ready_js, "window.__ssCheck.r", timeout=90)

		self.assertTrue(r["afterHeaderBar"], r)
		self.assertEqual(r["steps"], 8)
		self.assertEqual(r["current"], expected)
		self.assertEqual(r["relabel"], "Pending Customer")
		self.assertTrue(r["displayFont"] and r["monoFont"], r)
		self.assertTrue(r["logo"])
		self.assertEqual(r["badge"], r["success"])  # violet SLA badge -> success
		self.assertEqual(r["button"], r["neutral"])  # blue button -> neutral
		self.assertEqual(r["box"], r["accent"])  # checked box -> accent
		self.assertEqual(r["logoTile"], r["surface300"])  # violet Helpdesk logo tile -> neutral
		self.assertFalse(r["drawnWithoutAnchor"])
		self.assertTrue(r["redrawn"])
		self.assertTrue(r["pageAlive"])
		self.assertEqual(r["errors"], [])
