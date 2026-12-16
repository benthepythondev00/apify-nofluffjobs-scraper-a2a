import http.server
import json
import pathlib
import sys
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import generate_card  # noqa: E402
import server  # noqa: E402

FIXTURE_ROWS = [
    {
        "id": "python-developer-with-gcp-xebia-remote-1",
        "title": "Python Developer with GCP",
        "company": "Xebia sp. z o.o.",
        "location": "Remote",
        "salary": "15 000 - 21 700 PLN",
        "tags": ["Backend", "Python", "GCP"],
        "is_remote": True,
        "job_url": "https://nofluffjobs.com/job/python-developer-with-gcp-xebia-remote-1",
        "source_url": "https://nofluffjobs.com/jobs/python?criteria=python",
        "source": "nofluffjobs",
    },
    {
        "id": "senior-java-developer-allegro-krakow-1",
        "title": "Senior Java Developer",
        "company": "Allegro",
        "location": "Kraków",
        "salary": "20 000 - 28 000 PLN",
        "tags": ["Backend", "Java", "Spring"],
        "is_remote": False,
        "job_url": "https://nofluffjobs.com/job/senior-java-developer-allegro-krakow-1",
        "source_url": "https://nofluffjobs.com/jobs/python?criteria=python",
        "source": "nofluffjobs",
    },
    {
        "id": "devops-engineer-cloudtech-remote-1",
        "title": "DevOps Engineer",
        "company": "CloudTech",
        "location": "Remote",
        "salary": "18 000 - 25 000 PLN",
        "tags": ["DevOps", "AWS", "Kubernetes"],
        "is_remote": True,
        "job_url": "https://nofluffjobs.com/job/devops-engineer-cloudtech-remote-1",
        "source_url": "https://nofluffjobs.com/jobs/python?criteria=python",
        "source": "nofluffjobs",
    },
    {
        "id": "data-engineer-dataworks-warsaw-1",
        "title": "Data Engineer",
        "company": "DataWorks",
        "location": "Warsaw",
        "salary": "Undisclosed",
        "tags": ["Data", "Python", "SQL"],
        "is_remote": False,
        "job_url": "https://nofluffjobs.com/job/data-engineer-dataworks-warsaw-1",
        "source_url": "https://nofluffjobs.com/jobs/python?criteria=python",
        "source": "nofluffjobs",
    },
]


class MockApify(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address):
        super().__init__(address, MockApifyHandler)
        self.lock = threading.Lock()
        self.actor_inputs = []
        self.runs = {}
        self.aborts = []
        self.counter = 0
        self.token = "test-token"


class MockApifyHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _send(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return query.get("token", [""])[0] == self.server.token

    def do_POST(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if path == "/v2/acts/benthepythondev~nofluffjobs-scraper/runs":
            with self.server.lock:
                self.server.counter += 1
                run_id = f"run-{self.server.counter}"
                dataset_id = f"ds-{self.server.counter}"
                status = "FAILED" if body.get("keyword") == "fail" else "RUNNING"
                run = {
                    "id": run_id,
                    "status": status,
                    "defaultDatasetId": dataset_id,
                    "statusMessage": "Simulated actor failure" if status == "FAILED" else "",
                    "keyword": body.get("keyword") or "",
                }
                self.server.runs[run_id] = run
                self.server.actor_inputs.append(body)
            return self._send(200, {"data": run})
        if path.startswith("/v2/actor-runs/") and path.endswith("/abort"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if run:
                    run["status"] = "ABORTED"
                self.server.aborts.append(run_id)
            return self._send(200, {"data": run or {}})
        return self._send(404, {"error": {"type": "record-not-found"}})

    def do_GET(self):
        if not self._authorized():
            return self._send(401, {"error": {"type": "unauthorized"}})
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/v2/actor-runs/"):
            run_id = path.split("/")[3]
            with self.server.lock:
                run = self.server.runs.get(run_id)
                if not run:
                    return self._send(404, {"error": {"type": "record-not-found"}})
                if run["status"] == "RUNNING" and run.get("keyword") != "slow":
                    run["status"] = "SUCCEEDED"
                payload = dict(run)
            return self._send(200, {"data": payload})
        if path.startswith("/v2/datasets/") and path.endswith("/items"):
            return self._send(200, FIXTURE_ROWS)
        return self._send(404, {"error": {"type": "record-not-found"}})


def request(url, method="GET", payload=None, headers=None, raw=None):
    data = None
    request_headers = {"X-IE-Probe": "1"}
    if raw is not None:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        request_headers["Content-Type"] = "application/json"
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, data=data, method=method, headers=request_headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read()


class A2AServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock = MockApify(("127.0.0.1", 0))
        cls.mock_url = f"http://127.0.0.1:{cls.mock.server_address[1]}"
        cls.mock_thread = threading.Thread(target=cls.mock.serve_forever, daemon=True)
        cls.mock_thread.start()
        client = server.ApifyClient(
            token="test-token",
            base_url=cls.mock_url,
            actor="benthepythondev~nofluffjobs-scraper",
            timeout=5,
            poll_interval=0.01,
        )
        cls.httpd = server.create_server(
            "127.0.0.1", 0, client=client, public_url="", bearer_token=""
        )
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.mock.shutdown()
        cls.mock.server_close()

    def rpc(self, method, params=None, headers=None, request_id=1):
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        status, resp_headers, body = request(self.base + "/a2a", "POST", payload, headers)
        self.assertEqual(status, 200)
        return json.loads(body.decode("utf-8"))

    def search_message(self, data=None, text=None, context_id=None, task_id=None):
        parts = []
        if data is not None:
            parts.append({"data": data, "mediaType": "application/json"})
        if text is not None:
            parts.append({"text": text, "mediaType": "text/plain"})
        message = {"messageId": "msg-" + str(time.time_ns()), "role": "ROLE_USER", "parts": parts}
        if context_id:
            message["contextId"] = context_id
        if task_id:
            message["taskId"] = task_id
        return message

    def last_actor_input(self):
        with self.mock.lock:
            return self.mock.actor_inputs[-1]

    # ---- discovery files -------------------------------------------------------------------------------------------

    def test_card_is_valid_a2a_v1(self):
        status, headers, body = request(self.base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("max-age=3600", headers.get("Cache-Control", ""))
        self.assertTrue(headers.get("ETag"))
        card = json.loads(body)
        committed = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        self.assertEqual(generate_card.validate_card(committed), [])
        self.assertEqual(card["supportedInterfaces"][0]["url"], self.base + "/a2a")
        self.assertEqual(card["skills"], committed["skills"])
        self.assertEqual(card["provider"], committed["provider"])
        self.assertEqual(card["capabilities"], committed["capabilities"])
        self.assertEqual(card["documentationUrl"], "https://apify.com/benthepythondev/nofluffjobs-scraper")
        self.assertEqual(
            card["provider"], {"organization": "benthepythondev", "url": "https://apify.com/benthepythondev"}
        )
        self.assertEqual(len(card["skills"]), 2)
        self.assertEqual(
            {s["id"] for s in card["skills"]},
            {"nofluffjobs.search_jobs", "nofluffjobs.hiring_summary"},
        )
        etag = headers["ETag"]
        status2, headers2, body2 = request(
            self.base + "/.well-known/agent-card.json", headers={"If-None-Match": etag}
        )
        self.assertEqual(status2, 304)
        self.assertEqual(body2, b"")

    def test_card_uses_configured_public_url(self):
        card = self.httpd.a2a.card_for("https://agent.example.org")
        self.assertEqual(card["supportedInterfaces"][0]["url"], "https://agent.example.org/a2a")
        catalog = self.httpd.a2a.agents_for("https://agent.example.org")
        self.assertEqual(catalog[0]["url"], "https://agent.example.org/a2a")
        self.assertEqual(catalog[0]["agent_card_url"], "https://agent.example.org/.well-known/agent-card.json")

    def test_agents_catalog_is_valid_array(self):
        status, _, body = request(self.base + "/.well-known/agents.json")
        self.assertEqual(status, 200)
        catalog = json.loads(body)
        self.assertIsInstance(catalog, list)
        self.assertEqual(len(catalog), 1)
        agent = catalog[0]
        for key in ("name", "description", "url", "version", "capabilities", "authentication"):
            self.assertIn(key, agent)
        self.assertEqual(agent["url"], self.base + "/a2a")
        self.assertEqual([c["name"] for c in agent["capabilities"]], ["search_jobs", "hiring_summary"])
        for cap in agent["capabilities"]:
            self.assertEqual(cap["input_schema"]["type"], "object")
            self.assertEqual(cap["input_schema"]["properties"]["maxResults"]["maximum"], 500)
            self.assertIn("searchUrls", cap["input_schema"]["properties"])
            self.assertIn("keyword", cap["input_schema"]["properties"])

    def test_health_index_aliases_and_404(self):
        status, _, body = request(self.base + "/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["status"], "healthy")
        status, _, _ = request(self.base + "/agent-card.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/agents.json")
        self.assertEqual(status, 200)
        status, _, _ = request(self.base + "/does-not-exist")
        self.assertEqual(status, 404)
        status, _, _ = request(self.base + "/a2a")
        self.assertEqual(status, 405)
        status, _, _ = request(self.base + "/", "OPTIONS")
        self.assertEqual(status, 204)

    def test_committed_files_match_snapshot(self):
        snapshot = json.loads((ROOT / "data" / "nofluffjobs-actor.json").read_text(encoding="utf-8"))
        card = json.loads((ROOT / "agent-card.json").read_text(encoding="utf-8"))
        agents = json.loads((ROOT / "agents.json").read_text(encoding="utf-8"))
        base = card["supportedInterfaces"][0]["url"][: -len("/a2a")]
        self.assertEqual(base, "https://apify-nofluffjobs-scraper-a2a.example.com")
        self.assertEqual(card, generate_card.build_card(snapshot, base))
        self.assertEqual(agents, generate_card.build_agents(snapshot, base))
        self.assertEqual(card["name"], snapshot["title"])
        self.assertEqual(card["description"], snapshot["description"])
        self.assertEqual(card["version"], snapshot["version"])
        self.assertEqual(card["iconUrl"], snapshot["picture_url"])
        self.assertEqual(snapshot["store_url"], "https://apify.com/benthepythondev/nofluffjobs-scraper")

    def test_prose_and_catalog_policy(self):
        for name in ("README.md", "llms.txt", "agent-card.json", "agents.json"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("\u2014", text, name)
            self.assertNotIn("\u2013", text, name)
            self.assertNotIn("github.io", text, name)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://apify.com/benthepythondev/nofluffjobs-scraper", readme)
        for forbidden in ("stripe.com", "gumroad.com", "rapidapi.com", "api.market", "mcpize", "paypal", "lemonsqueezy"):
            self.assertNotIn(forbidden, readme.lower())

    # ---- JSON-RPC core ---------------------------------------------------------------------------------------------

    def test_send_message_search_completed(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    data={
                        "searchUrls": ["https://nofluffjobs.com/jobs/python?criteria=python"],
                        "keyword": "python",
                        "maxResults": 10,
                    }
                )
            },
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        self.assertEqual(len(task["artifacts"]), 1)
        artifact = task["artifacts"][0]
        payload = artifact["parts"][0]["data"]
        self.assertEqual(payload["skill"], "nofluffjobs.search_jobs")
        self.assertEqual(payload["count"], len(FIXTURE_ROWS))
        self.assertEqual(payload["items"], FIXTURE_ROWS)
        self.assertEqual(payload["source"], "https://apify.com/benthepythondev/nofluffjobs-scraper")
        self.assertEqual(
            payload["input"],
            {
                "maxResults": 10,
                "searchUrls": ["https://nofluffjobs.com/jobs/python?criteria=python"],
                "keyword": "python",
            },
        )
        self.assertIn("https://apify.com/benthepythondev/nofluffjobs-scraper", artifact["parts"][1]["text"])
        self.assertEqual([m["role"] for m in task["history"]], ["ROLE_USER", "ROLE_AGENT"])
        self.assertEqual(task["status"]["message"]["role"], "ROLE_AGENT")
        self.assertEqual(self.last_actor_input()["keyword"], "python")

    def test_send_message_text_intent(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(text="Find python jobs, 25 results")},
        )
        self.assertNotIn("error", response)
        self.assertEqual(response["result"]["task"]["status"]["state"], "TASK_STATE_COMPLETED")
        sent = self.last_actor_input()
        self.assertEqual(sent["keyword"], "python")
        self.assertEqual(sent["maxResults"], 25)

    def test_send_message_text_url_intent(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    text="Scrape https://nofluffjobs.com/jobs/devops?criteria=devops and ignore https://example.com/jobs"
                )
            },
        )
        self.assertNotIn("error", response)
        sent = self.last_actor_input()
        self.assertEqual(sent["searchUrls"], ["https://nofluffjobs.com/jobs/devops?criteria=devops"])
        self.assertEqual(sent["keyword"], "devops")

    def test_send_message_summary_skill(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    data={"skill": "nofluffjobs.hiring_summary", "keyword": "python", "maxResults": 50}
                )
            },
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        summary = payload["summary"]
        self.assertEqual(summary["job_count"], 4)
        self.assertEqual(summary["remote_count"], 2)
        self.assertEqual(summary["remote_share"], 0.5)
        self.assertEqual(summary["by_company"]["Xebia sp. z o.o."], {"count": 1, "remote_count": 1})
        self.assertEqual(summary["by_company"]["Allegro"]["count"], 1)
        self.assertEqual(summary["by_location"], {"Kraków": 1, "Remote": 2, "Warsaw": 1})
        self.assertEqual(summary["by_tag"]["Python"], 2)
        self.assertEqual(summary["by_tag"]["Backend"], 2)
        salary = summary["salary"]
        self.assertEqual(salary["rows_with_salary_text"], 4)
        self.assertEqual(salary["rows_with_parsed_amounts"], 3)
        pln = salary["by_currency"]["PLN"]
        self.assertEqual(pln["count"], 3)
        self.assertEqual(pln["periods"]["unspecified"]["count"], 3)
        self.assertEqual(pln["periods"]["unspecified"]["lower"]["min"], 15000.0)
        self.assertEqual(pln["periods"]["unspecified"]["lower"]["max"], 20000.0)
        self.assertEqual(pln["periods"]["unspecified"]["lower"]["median"], 18000.0)
        self.assertEqual(pln["periods"]["unspecified"]["upper"]["median"], 25000.0)
        self.assertIn("not converted", salary["note"])
        text = task["artifacts"][0]["parts"][1]["text"]
        self.assertIn("Remote share", text)
        self.assertIn("Top companies", text)
        self.assertIn("Top tags", text)
        self.assertIn("https://apify.com/benthepythondev/nofluffjobs-scraper", text)

    def test_send_message_summary_from_text(self):
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(text="Summarize Python salaries by company and location")},
        )
        self.assertNotIn("error", response)
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED")
        payload = task["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(payload["skill"], "nofluffjobs.hiring_summary")
        self.assertEqual(self.last_actor_input()["keyword"], "python")

    def test_accepts_wrapped_input_and_arguments(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(
                    data={"skill": "nofluffjobs.search_jobs", "input": {"keyword": "devops", "maxResults": 5}}
                )
            },
        )
        self.assertNotIn("error", response)
        sent = self.last_actor_input()
        self.assertEqual(sent["keyword"], "devops")
        self.assertEqual(sent["maxResults"], 5)
        response = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"arguments": {"keyword": "java", "maxResults": 3}})},
        )
        self.assertNotIn("error", response)
        sent = self.last_actor_input()
        self.assertEqual(sent["keyword"], "java")
        self.assertEqual(sent["maxResults"], 3)

    def test_invalid_params_errors(self):
        cases = [
            {"maxResults": 0},
            {"maxResults": 501},
            {"maxResults": "10"},
            {"searchUrls": 5},
            {"searchUrls": [1]},
            {"searchUrls": ["https://example.com/jobs"]},
            {"searchUrls": ["https://nofluffjobs.com.evil.com/jobs"]},
            {"searchUrls": ["ftp://nofluffjobs.com/jobs"]},
            {"searchUrls": ["https://nofluffjobs.com"]},
            {"searchUrls": ["https://nofluffjobs.com/jobs"] * 21},
            {"keyword": 1},
            {"keyword": "x" * 101},
            {"unknown": 1},
            {"skill": "nofluffjobs.nope"},
        ]
        for data in cases:
            response = self.rpc("SendMessage", {"message": self.search_message(data=data)})
            self.assertEqual(response["error"]["code"], -32602, data)
            self.assertEqual(response["error"]["data"][0]["reason"], "INVALID_PARAMS")

    def test_invalid_message_shapes(self):
        response = self.rpc("SendMessage", {})
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc(
            "SendMessage",
            {"message": {"messageId": "m1", "role": "ROLE_AGENT", "parts": [{"text": "hi"}]}},
        )
        self.assertEqual(response["error"]["code"], -32602)
        response = self.rpc(
            "SendMessage", {"message": {"messageId": "m2", "role": "ROLE_USER", "parts": []}}
        )
        self.assertEqual(response["error"]["code"], -32602)

    def test_task_lifecycle_and_listing(self):
        context_id = "ctx-lifecycle-1"
        sent = self.rpc(
            "SendMessage",
            {"message": self.search_message(data={"keyword": "python"}, context_id=context_id)},
        )
        task = sent["result"]["task"]
        task_id = task["id"]
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["id"], task_id)
        self.assertEqual(got["result"]["contextId"], context_id)
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_COMPLETED")
        listed = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 10, "includeArtifacts": False})
        result = listed["result"]
        self.assertEqual(result["totalSize"], 1)
        self.assertEqual(result["tasks"][0]["id"], task_id)
        self.assertNotIn("artifacts", result["tasks"][0])
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_COMPLETED"})
        self.assertEqual(filtered["result"]["totalSize"], 1)
        filtered = self.rpc("ListTasks", {"contextId": context_id, "status": "TASK_STATE_FAILED"})
        self.assertEqual(filtered["result"]["totalSize"], 0)

    def test_get_and_cancel_unknown_and_terminal(self):
        missing = self.rpc("GetTask", {"id": "nope"})
        self.assertEqual(missing["error"]["code"], -32001)
        self.assertEqual(missing["error"]["data"][0]["reason"], "TASK_NOT_FOUND")
        cancel_missing = self.rpc("CancelTask", {"id": "nope"})
        self.assertEqual(cancel_missing["error"]["code"], -32001)
        sent = self.rpc("SendMessage", {"message": self.search_message(data={"maxResults": 2})})
        task_id = sent["result"]["task"]["id"]
        cancel_done = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(cancel_done["error"]["code"], -32002)
        self.assertEqual(cancel_done["error"]["data"][0]["reason"], "TASK_NOT_CANCELABLE")

    def test_unknown_method_and_unsupported_capabilities(self):
        response = self.rpc("NopeMethod", {})
        self.assertEqual(response["error"]["code"], -32601)
        for method in ("SendStreamingMessage", "SubscribeToTask", "GetExtendedAgentCard"):
            response = self.rpc(method, {})
            self.assertEqual(response["error"]["code"], -32004, method)
            self.assertEqual(response["error"]["data"][0]["reason"], "UNSUPPORTED_OPERATION")
        response = self.rpc("CreateTaskPushNotificationConfig", {})
        self.assertEqual(response["error"]["code"], -32003)

    def test_version_header(self):
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "0.3"})
        self.assertEqual(response["error"]["code"], -32009)
        response = self.rpc("ListTasks", {}, headers={"A2A-Version": "1.0"})
        self.assertNotIn("error", response)

    def test_return_immediately_and_cancel(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(data={"keyword": "slow", "maxResults": 5}),
                "configuration": {"returnImmediately": True},
            },
        )
        task = response["result"]["task"]
        task_id = task["id"]
        self.assertIn(task["status"]["state"], ("TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"))
        deadline = time.time() + 3
        while time.time() < deadline:
            with self.mock.lock:
                if self.mock.actor_inputs and self.mock.actor_inputs[-1].get("keyword") == "slow":
                    break
            time.sleep(0.01)
        canceled = self.rpc("CancelTask", {"id": task_id})
        self.assertEqual(canceled["result"]["status"]["state"], "TASK_STATE_CANCELED")
        deadline = time.time() + 3
        while time.time() < deadline and not self.mock.aborts:
            time.sleep(0.01)
        self.assertTrue(self.mock.aborts)
        got = self.rpc("GetTask", {"id": task_id})
        self.assertEqual(got["result"]["status"]["state"], "TASK_STATE_CANCELED")

    def test_return_immediately_completes(self):
        response = self.rpc(
            "SendMessage",
            {
                "message": self.search_message(data={"keyword": "python", "maxResults": 1}),
                "configuration": {"returnImmediately": True},
            },
        )
        task_id = response["result"]["task"]["id"]
        deadline = time.time() + 3
        state = None
        while time.time() < deadline:
            got = self.rpc("GetTask", {"id": task_id})
            state = got["result"]["status"]["state"]
            if state in ("TASK_STATE_COMPLETED", "TASK_STATE_FAILED"):
                break
            time.sleep(0.02)
        self.assertEqual(state, "TASK_STATE_COMPLETED")
        self.assertEqual(got["result"]["artifacts"][0]["parts"][0]["data"]["count"], 4)

    def test_actor_failure_becomes_failed_task(self):
        response = self.rpc("SendMessage", {"message": self.search_message(data={"keyword": "fail"})})
        task = response["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("FAILED", task["status"]["message"]["parts"][0]["text"])
        self.assertEqual(task["artifacts"], [])

    def test_json_rpc_protocol_errors(self):
        status, _, body = request(self.base + "/a2a", "POST", raw="{not json")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32700)
        status, _, body = request(
            self.base + "/a2a", "POST", {"jsonrpc": "1.0", "id": 1, "method": "ListTasks"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["code"], -32600)
        status, _, body = request(self.base + "/a2a", "POST", [])
        self.assertEqual(json.loads(body)["error"]["code"], -32600)

    def test_batch_requests(self):
        batch = [
            {"jsonrpc": "2.0", "id": 1, "method": "ListTasks", "params": {"pageSize": 5}},
            {"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": "missing"}},
        ]
        status, _, body = request(self.base + "/a2a", "POST", batch)
        self.assertEqual(status, 200)
        results = json.loads(body)
        self.assertEqual(len(results), 2)
        self.assertIn("result", results[0])
        self.assertEqual(results[1]["error"]["code"], -32001)

    def test_notification_returns_no_content(self):
        status, _, body = request(
            self.base + "/a2a",
            "POST",
            {"jsonrpc": "2.0", "method": "ListTasks", "params": {}},
        )
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")

    def test_task_history_length_and_pagination(self):
        context_id = "ctx-page-1"
        ids = []
        for idx in range(3):
            sent = self.rpc(
                "SendMessage",
                {"message": self.search_message(data={"maxResults": idx + 1}, context_id=context_id)},
            )
            ids.append(sent["result"]["task"]["id"])
        page1 = self.rpc("ListTasks", {"contextId": context_id, "pageSize": 2})
        self.assertEqual(len(page1["result"]["tasks"]), 2)
        self.assertEqual(page1["result"]["totalSize"], 3)
        self.assertTrue(page1["result"]["nextPageToken"])
        page2 = self.rpc(
            "ListTasks",
            {"contextId": context_id, "pageSize": 2, "pageToken": page1["result"]["nextPageToken"]},
        )
        self.assertEqual(len(page2["result"]["tasks"]), 1)
        self.assertEqual(page2["result"]["nextPageToken"], "")
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 1})
        self.assertEqual(len(got["result"]["history"]), 1)
        got = self.rpc("GetTask", {"id": ids[0], "historyLength": 0})
        self.assertNotIn("history", got["result"])


class AuthAndConfigTests(unittest.TestCase):
    def setUp(self):
        self.mock = MockApify(("127.0.0.1", 0))
        self.mock_thread = threading.Thread(target=self.mock.serve_forever, daemon=True)
        self.mock_thread.start()
        self.mock_url = f"http://127.0.0.1:{self.mock.server_address[1]}"
        self.httpds = []

    def tearDown(self):
        for httpd in self.httpds:
            httpd.shutdown()
            httpd.server_close()
        self.mock.shutdown()
        self.mock.server_close()

    def make_server(self, token="test-token", bearer_token=""):
        client = server.ApifyClient(
            token=token,
            base_url=self.mock_url,
            actor="benthepythondev~nofluffjobs-scraper",
            timeout=5,
            poll_interval=0.01,
        )
        httpd = server.create_server(
            "127.0.0.1", 0, client=client, public_url="", bearer_token=bearer_token
        )
        self.httpds.append(httpd)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"

    def test_bearer_token_protects_rpc_and_card_declares_scheme(self):
        httpd, base = self.make_server(bearer_token="s3cret")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"maxResults": 1}}]}
        payload = {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}}
        status, _, _ = request(base + "/a2a", "POST", payload)
        self.assertEqual(status, 401)
        status, _, _ = request(base + "/a2a", "POST", payload, {"Authorization": "Bearer wrong"})
        self.assertEqual(status, 401)
        status, _, body = request(
            base + "/a2a", "POST", payload, {"Authorization": "Bearer s3cret"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["task"]["status"]["state"], "TASK_STATE_COMPLETED")
        status, _, card_body = request(base + "/.well-known/agent-card.json")
        self.assertEqual(status, 200)
        card = json.loads(card_body)
        self.assertIn("bearerAuth", card["securitySchemes"])
        self.assertEqual(card["securitySchemes"]["bearerAuth"]["httpAuthSecurityScheme"]["scheme"], "Bearer")
        self.assertEqual(card["securityRequirements"], [{"schemes": {"bearerAuth": {"list": []}}}])

    def test_missing_apify_token_fails_task_with_actionable_message(self):
        _, base = self.make_server(token="")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"maxResults": 1}}]}
        status, _, body = request(
            base + "/a2a",
            "POST",
            {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}},
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("APIFY_TOKEN", task["status"]["message"]["parts"][0]["text"])

    def test_bad_apify_token_is_failed_not_crash(self):
        _, base = self.make_server(token="wrong-token")
        message = {"messageId": "m1", "role": "ROLE_USER", "parts": [{"data": {"maxResults": 1}}]}
        status, _, body = request(
            base + "/a2a",
            "POST",
            {"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {"message": message}},
        )
        self.assertEqual(status, 200)
        task = json.loads(body)["result"]["task"]
        self.assertEqual(task["status"]["state"], "TASK_STATE_FAILED")
        self.assertIn("401", task["status"]["message"]["parts"][0]["text"])


class HelperTests(unittest.TestCase):
    def test_build_actor_input_defaults(self):
        self.assertEqual(server.build_actor_input({}), {"maxResults": 50})
        self.assertEqual(
            server.build_actor_input(
                {
                    "searchUrls": [
                        " https://nofluffjobs.com/jobs/python?criteria=python ",
                        "https://www.nofluffjobs.com/jobs/devops",
                    ],
                    "keyword": " data engineer ",
                    "maxResults": 25,
                }
            ),
            {
                "maxResults": 25,
                "searchUrls": [
                    "https://nofluffjobs.com/jobs/python?criteria=python",
                    "https://www.nofluffjobs.com/jobs/devops",
                ],
                "keyword": "data engineer",
            },
        )

    def test_parse_text_handles_nofluffjobs_words(self):
        parsed = server._parse_text("Find python jobs, 25 results")
        self.assertEqual(parsed.get("keyword"), "python")
        self.assertEqual(parsed.get("maxResults"), 25)
        parsed = server._parse_text("keyword: data engineer; maxResults=12")
        self.assertEqual(parsed.get("keyword"), "data engineer")
        self.assertEqual(parsed.get("maxResults"), 12)
        parsed = server._parse_text("Scrape https://nofluffjobs.com/jobs/devops?criteria=devops and https://example.com/x")
        self.assertEqual(parsed.get("searchUrls"), ["https://nofluffjobs.com/jobs/devops?criteria=devops"])

    def test_job_rows_drops_incomplete_rows(self):
        rows = server._job_rows(
            [
                {"status": "no_results", "message": "nothing"},
                {"title": "Missing URL"},
                {"title": "Valid", "job_url": "https://nofluffjobs.com/job/1"},
            ]
        )
        self.assertEqual(rows, [{"title": "Valid", "job_url": "https://nofluffjobs.com/job/1"}])

    def test_summarize_jobs_empty(self):
        summary = server.summarize_jobs([])
        self.assertEqual(summary["job_count"], 0)
        self.assertEqual(summary["by_company"], {})
        self.assertIsNone(summary["remote_share"])
        self.assertEqual(summary["salary"]["by_currency"], {})

    def test_summarize_jobs_ignores_malformed_fields(self):
        rows = [
            {"title": "X", "job_url": "https://nofluffjobs.com/job/x", "company": None, "is_remote": "yes", "tags": "Python", "salary": 123},
        ]
        summary = server.summarize_jobs(rows)
        self.assertEqual(summary["job_count"], 1)
        self.assertEqual(summary["remote_count"], 0)
        self.assertEqual(summary["by_company"]["unknown"]["count"], 1)
        self.assertEqual(summary["by_tag"], {})
        self.assertEqual(summary["salary"]["rows_with_salary_text"], 0)
        self.assertEqual(summary["salary"]["rows_with_parsed_amounts"], 0)

    def test_parse_salary_variants(self):
        self.assertEqual(
            server._parse_salary("15 000 - 21 700 PLN"),
            {"currency": "PLN", "period": "unspecified", "lower": 15000.0, "upper": 21700.0},
        )
        self.assertEqual(
            server._parse_salary("20 - 30 EUR/h"),
            {"currency": "EUR", "period": "hour", "lower": 20.0, "upper": 30.0},
        )
        self.assertEqual(
            server._parse_salary("12 000 PLN"),
            {"currency": "PLN", "period": "unspecified", "lower": 12000.0, "upper": 12000.0},
        )
        self.assertEqual(
            server._parse_salary("10\u00a0000 - 15\u00a0000 PLN"),
            {"currency": "PLN", "period": "unspecified", "lower": 10000.0, "upper": 15000.0},
        )
        self.assertIsNone(server._parse_salary("Undisclosed"))
        self.assertIsNone(server._parse_salary(None))


if __name__ == "__main__":
    unittest.main()
