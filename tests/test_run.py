import json
import contextlib
import csv
import io
import tempfile
import threading
import unittest
import unittest.mock
from datetime import date
from functools import partial
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from leadfinder import cli, pipeline
from leadfinder.config import Settings
from leadfinder.dedupe import Dedupe
from leadfinder.discover import Counters
from leadfinder.enrich import Enricher
from leadfinder.fetch import FolderFetcher, HttpFetcher
from leadfinder.models import Business
from leadfinder.scoring import Scorer
from leadfinder.state import State

from .helpers import FakeFetcher, FakeSearch, home, icp, market, sr

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 15)


def enricher(pages, **settings):
    fetcher = FakeFetcher(pages)
    e = Enricher(market(), icp(), Settings(**settings), fetcher, Scorer(icp(), market()), Counters(), 2026)
    return e, fetcher


def biz(name, domain, **kw):
    return Business(name, domain=domain, url=f"https://{domain}/", **kw)


class Enrichment(unittest.TestCase):
    def test_at_most_two_fetches_home_then_contact(self):
        pages = {
            "https://a.test/": home("A", "Call 555-0101", '<a href="/contact">Contact</a><a href="/about">About</a>'),
            "https://a.test/contact": home("Contact", "Email boss@a.test", '<a href="/about">About</a>'),
            "https://a.test/about": home("About"),
        }
        e, fetcher = enricher(pages)
        b = biz("A", "a.test")
        e.enrich(b)
        self.assertEqual(fetcher.calls, ["https://a.test/", "https://a.test/contact"])
        self.assertEqual((b.email, b.phone, b.status), ("boss@a.test", "555-0101", "enriched"))
        self.assertEqual(e.budget, 48)

    def test_email_on_home_needs_one_fetch(self):
        e, fetcher = enricher({"https://a.test/": home("A", "info@a.test", '<a href="/contact">Contact</a>')})
        e.enrich(biz("A", "a.test"))
        self.assertEqual(len(fetcher.calls), 1)

    def test_no_email_keeps_lead_with_contact_form(self):
        pages = {"https://a.test/": home("A", "", '<a href="/contact">Contact</a>'),
                 "https://a.test/contact": home("Contact", "", "<form></form>")}
        e, _ = enricher(pages)
        b = biz("A", "a.test")
        e.enrich(b)
        self.assertEqual(b.email, "")
        self.assertEqual(b.contact_form, "https://a.test/contact")
        self.assertIn("contact page: https://a.test/contact", b.notes[0])

    def test_off_site_email_is_not_taken(self):
        e, _ = enricher({"https://a.test/": home("A", "Web design by x@designer.example")})
        b = biz("A", "a.test")
        e.enrich(b)
        self.assertEqual(b.email, "")

    def test_chain_found_on_its_own_site_is_dropped(self):
        e, _ = enricher({"https://a.test/": home("A", "We now have 25 locations")})
        self.assertFalse(e.enrich(biz("A", "a.test")))
        self.assertIn("25 locations", e.result.chains[0])

    def test_unreadable_site_is_kept_blank(self):
        e, _ = enricher({})
        b = biz("A", "a.test")
        self.assertTrue(e.enrich(b))
        self.assertEqual((b.email, b.phone), ("", ""))
        self.assertIn("could not be read", b.notes[0])

    def test_social_only_costs_no_fetch(self):
        e, fetcher = enricher({})
        b = Business("Pell", social_url="https://social.example/pell")
        e.enrich(b)
        self.assertEqual(fetcher.calls, [])
        self.assertIn("social page only", b.notes[0])

    def test_order_owner_signals_first_then_likelihood(self):
        e, _ = enricher({})
        a = biz("Zed", "z.test", owner_signals=["text:family owned"])
        b = biz("Beta", "b.test", snippet="emergency work")
        c = biz("Alpha", "a.test")
        self.assertEqual([x.name for x in e.order([c, b, a])], ["Zed", "Beta", "Alpha"])

    def test_budget_stops_and_leaves_discovered_only(self):
        pages = {f"https://{n}.test/": home(n, f"info@{n}.test") for n in "abcd"}
        e, fetcher = enricher(pages, fetch_budget=2)
        e.run([biz(n, f"{n}.test") for n in "abcd"], lambda: 0)
        self.assertEqual(len(fetcher.calls), 2)
        self.assertEqual(len(e.result.enriched), 2)
        self.assertEqual([b.name for b in e.result.left], ["c", "d"])
        self.assertEqual(e.result.stop_reason, "fetch budget spent")

    def test_target_stops_early(self):
        pages = {f"https://{n}.test/": home(n, f"info@{n}.test 555-0101 family owned") for n in "abc"}
        e, _ = enricher(pages, target=1)
        e.run([biz(n, f"{n}.test") for n in "abc"], lambda: len([b for b in e.result.enriched if b.fit in ("yes", "maybe")]))
        self.assertEqual(len(e.result.enriched), 1)
        self.assertEqual(e.result.stop_reason, "target reached")


class PipelineResume(unittest.TestCase):
    ANSWERS = {"roofing Fernhollow": [sr(f"Roof {n}", f"https://{n}.test/") for n in "abcd"]}
    PAGES = {f"https://{n}.test/": home(f"Roof {n}", f"info@{n}.test") for n in "abcd"}

    def run_once(self, state_path, budget, answers=None, today=TODAY):
        fetcher = FakeFetcher(self.PAGES)
        search = FakeSearch(self.ANSWERS if answers is None else answers)
        state = State(state_path, "roofing-fernhollow")
        s = Settings.quick(fetch_budget=budget, target=50)
        summary = pipeline.run(market(neighbourhoods=[]), icp(), s, search, fetcher, Scorer(icp(), market()),
                               Dedupe(today, 90), state, today)
        return summary, search, fetcher

    def test_state_carries_over_and_resumes_before_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            first, search1, _ = self.run_once(path, 2)
            self.assertEqual(len(first.carry_over), 2)
            self.assertEqual(search1.queries, ["roofing Fernhollow"])
            second, search2, fetcher2 = self.run_once(path, 2)
            self.assertEqual(search2.queries, [])  # the budget went on the carry-over: no new search
            self.assertEqual(second.carried_in, 2)
            self.assertEqual(len(second.carry_over), 0)
            self.assertEqual(len([b for b in second.businesses if b.status == "enriched"]), 2)
            self.assertIn("budget", second.discovery_skipped)
            third, search3, _ = self.run_once(path, 5)
            self.assertEqual(third.businesses, [])  # all four are done: nothing is rediscovered
            self.assertEqual(search3.queries, ["roofing Fernhollow"])

    def test_resume_then_new_search_when_budget_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            self.run_once(path, 1)
            extra = {"roofing Fernhollow": [sr("Roof e", "https://e.test/")]}
            fetcher_pages = dict(self.PAGES)
            fetcher_pages["https://e.test/"] = home("Roof e", "info@e.test")
            fetcher = FakeFetcher(fetcher_pages)
            search = FakeSearch(extra)
            state = State(path, "roofing-fernhollow")
            summary = pipeline.run(market(neighbourhoods=[]), icp(), Settings.quick(fetch_budget=10, target=50), search,
                                   fetcher, Scorer(icp(), market()), Dedupe(TODAY, 90), state, TODAY)
            self.assertEqual(fetcher.calls[:3], ["https://b.test/", "https://c.test/", "https://d.test/"])
            self.assertEqual(search.queries, ["roofing Fernhollow"])
            self.assertEqual(summary.discovered, 1)

    def test_state_is_kept_per_market(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            self.run_once(path, 1)
            other = State(path, "plumbing-elsewhere")
            self.assertEqual((other.pending, other.done), ([], set()))
            self.assertEqual(len(State(path, "roofing-fernhollow").pending), 3)

    def test_target_met_by_carry_over_skips_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            State(path, "roofing-fernhollow").save([biz("Roof a", "a.test", owner_signals=["x"])], set())
            fetcher, search = FakeFetcher(self.PAGES), FakeSearch(self.ANSWERS)
            summary = pipeline.run(market(), icp(), Settings.quick(target=1), search, fetcher, Scorer(icp(), market()),
                                   Dedupe(TODAY, 90), State(path, "roofing-fernhollow"), TODAY)
            self.assertEqual(search.queries, [])
            self.assertIsNone(summary.discovery)


class Fetchers(unittest.TestCase):
    def test_folder_fetcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.test").mkdir()
            (Path(tmp) / "a.test" / "index.html").write_text("home", encoding="utf-8")
            (Path(tmp) / "a.test" / "contact.html").write_text("contact", encoding="utf-8")
            f = FolderFetcher(tmp)
            self.assertEqual(f.fetch("https://www.a.test/"), "home")
            self.assertEqual(f.fetch("https://a.test/contact"), "contact")
            self.assertIsNone(f.fetch("https://a.test/missing"))
            self.assertIsNone(f.fetch("https://a.test/../x"))

    def test_http_fetcher_robots_agent_and_size_cap(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers.get("User-Agent")))
                if self.path == "/robots.txt":
                    body, kind = b"User-agent: *\nDisallow: /private\n", "text/plain"
                elif self.path == "/big":
                    body, kind = b"x" * 5000, "text/html"
                elif self.path == "/image":
                    body, kind = b"png", "image/png"
                else:
                    body, kind = b"<p>hello</p>", "text/html"
                self.send_response(200)
                self.send_header("Content-Type", kind)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            f = HttpFetcher("lead-test/1.0", timeout=3, max_bytes=100, pause=0)
            self.assertEqual(f.fetch(base + "/page"), "<p>hello</p>")
            self.assertIsNone(f.fetch(base + "/private/x"))
            self.assertEqual(len(f.fetch(base + "/big")), 100)
            self.assertIsNone(f.fetch(base + "/image"))
            self.assertIsNone(f.fetch("ftp://x.test/"))
        finally:
            server.shutdown()
            server.server_close()
        self.assertTrue(all(agent == "lead-test/1.0" for _, agent in seen))
        self.assertEqual(sum(1 for p, _ in seen if p == "/robots.txt"), 1)
        self.assertNotIn("/private/x", [p for p, _ in seen])

    def test_http_fetcher_forbidden_robots_and_offsite_redirect(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/robots.txt" and self.server.robots_forbidden:
                    self.send_response(403)
                    self.end_headers()
                    return
                if self.path == "/moved":
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{self.server.server_port}/page")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<p>hello</p>")

            def log_message(self, *args):
                pass

        for forbidden in (True, False):
            server = HTTPServer(("127.0.0.1", 0), Handler)
            server.robots_forbidden = forbidden
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                f = HttpFetcher("lead-test/1.0", timeout=3, pause=0)
                if forbidden:
                    self.assertIsNone(f.fetch(base + "/page"))  # 403 on robots.txt forbids the site
                else:
                    self.assertEqual(f.fetch(base + "/page"), "<p>hello</p>")
                    self.assertIsNone(f.fetch(base + "/moved"))  # redirect to another host is not read
            finally:
                server.shutdown()
                server.server_close()


class EndToEnd(unittest.TestCase):
    def args(self, out, *extra):
        ex = ROOT / "examples"
        return ["--market", str(ex / "market.json"), "--icp", str(ex / "icp.json"), "--provider", "mock",
                "--results", str(ex / "results"), "--fetcher", "folder", "--sites", str(ex / "sites"),
                "--known", str(ex / "known-companies.csv"), "--history", str(ex / "outreach-history.csv"),
                "--no-model", "--out", str(out), "--state", str(Path(out) / "state.json"), "--today", "2026-12-15", *extra]

    def run_cli(self, *argv):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = cli.main(list(argv))
        return code, buffer.getvalue()

    def test_full_mock_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_cli(*self.args(tmp, "--fetch-budget", "16"))
            self.assertEqual(code, 0)
            csv_path = Path(tmp) / "roofing-fernhollow-2026-12-15.csv"
            with csv_path.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            names = [r["business"] for r in rows]
            fits = [r["fit"] for r in rows]
            self.assertEqual(fits, sorted(fits, key=lambda f: {"yes": 0, "maybe": 1, "": 2, "no": 3}[f]))
            self.assertEqual(fits[0], "yes")
            by = {r["business"]: r for r in rows}
            self.assertEqual(by["Hartwell & Sons Roofing"]["email"], "office@hartwell-roofing.test")
            self.assertEqual(by["Tanner's Ford Roofing"]["email"], "service@tannersford-roofing.example")
            self.assertEqual(by["Quarry Lane Roofers"]["email"], "hello@quarrylane-roofers.example")
            self.assertEqual(by["Highgate Roof Repair"]["email"], "")
            self.assertIn("contact page", by["Highgate Roof Repair"]["notes"])
            for gone in ("RoofKing National", "QuoteHub Roofing Pros", "Ironvale Roofing Co.", "Copperline Roofing"):
                self.assertNotIn(gone, names)
            self.assertIn("Brightside Roof Care", names)  # contacted outside the window
            self.assertTrue(all(not r["email"] or "pixelcraft" not in r["email"] for r in rows))
            self.assertTrue(any("discovered-only" in r["notes"] for r in rows))
            log = [json.loads(l) for l in (Path(tmp) / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(log), 1)
            self.assertEqual((log[0]["mode"], log[0]["saturated"]), ("deep", True))
            notes = (Path(tmp) / "roofing-fernhollow-2026-12-15.notes.md").read_text(encoding="utf-8")
            self.assertIn("Saturation evidence", notes)
            self.assertIn("2 fresh angle rounds", notes)
            self.assertIn("Carry-over", notes)

    def test_summary_is_five_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_cli(*self.args(tmp, "--fetch-budget", "40"))
            lines = out.strip().splitlines()
            self.assertEqual(lines[0], "start: roofing in Fernhollow, deep run")
            self.assertTrue(lines[-5].startswith("roofing in Fernhollow: "))
            self.assertTrue(lines[-1].endswith("resumed on the next run."))
            self.assertEqual(len([l for l in lines if l.startswith(("discovery", "enrichment", "resume"))]), len(lines) - 6)

    def test_quick_mode_runs_fewer_searches(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_cli(*self.args(tmp, "--mode", "quick"))
            line = json.loads((Path(tmp) / "runs.jsonl").read_text(encoding="utf-8"))
            self.assertEqual((line["mode"], line["queries"], line["saturated"]), ("quick", 5, False))

    def test_second_run_resumes_carry_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_cli(*self.args(tmp, "--fetch-budget", "16"))
            code, out = self.run_cli(*self.args(tmp, "--fetch-budget", "16"))
            self.assertIn("resume: 4 discovered-only", out)
            log = [json.loads(l) for l in (Path(tmp) / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(log[1]["new_names"], 0)  # everything found earlier is done or carried: nothing is new
            with (Path(tmp) / "roofing-fernhollow-2026-12-15.csv").open(encoding="utf-8") as handle:
                rows = {r["business"]: r for r in csv.DictReader(handle)}
            self.assertEqual(rows["Oakhurst Roofing"]["email"], "priya@oakhurst-roofing.test")
            self.assertEqual(rows["Oakhurst Roofing"]["person"], "Priya Oakhurst")
            self.assertNotIn("Weatherguard Roofing", rows)  # a chain once its own site was read

    def test_cli_errors_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = cli.main(["--market", str(Path(tmp) / "missing.json"), "--icp", "x.json"])
            self.assertEqual(code, 2)
            self.assertIn("error:", err.getvalue())

    def test_brave_provider_needs_a_key(self):
        import os
        with tempfile.TemporaryDirectory() as tmp, unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("BRAVE_API_KEY", None)
            err = io.StringIO()
            args = self.args(tmp)
            args[args.index("--provider") + 1] = "brave"
            with contextlib.redirect_stderr(err):
                code = cli.main(args)
            self.assertEqual(code, 2)
            self.assertIn("BRAVE_API_KEY", err.getvalue())


if __name__ == "__main__":
    unittest.main()
