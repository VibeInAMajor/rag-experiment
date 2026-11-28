import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import {
  appendFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const { AGENTS_SMOKE_URL, AGENTS_SMOKE_JOURNAL_DIR, AGENTS_SMOKE_PLAYWRIGHT } =
  process.env;
const baseUrl = new URL(AGENTS_SMOKE_URL);
assert.equal(baseUrl.hostname, "127.0.0.1");
const directory = AGENTS_SMOKE_JOURNAL_DIR;
assert.ok(
  existsSync(join(directory, ".ui005-smoke")),
  "Use an isolated smoke journal",
);
const { chromium } = await import(pathToFileURL(AGENTS_SMOKE_PLAYWRIGHT).href);
const browser = await chromium.launch({
  ...(process.env.AGENTS_SMOKE_CHROME
    ? { executablePath: process.env.AGENTS_SMOKE_CHROME }
    : { channel: "chrome" }),
  headless: true,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1024 } });
page.setDefaultTimeout(8000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const requests = [];
page.on("request", (request) =>
  requests.push({ url: request.url(), method: request.method() }),
);
const catalogPath = join(directory, "catalog.json");
const realCatalog = readFileSync(catalogPath, "utf8");
const selectionPath = join(directory, "selection.json");
const originalSelection = existsSync(selectionPath)
  ? readFileSync(selectionPath)
  : null;
const catalog = JSON.parse(realCatalog.replace(/^\uFEFF/, ""));
const agent = catalog.agents.find(
  (entry) => entry.agent_id === "semantic-judge",
);
const primary = agent.profiles.find(
  (profile) => profile.profile_id === agent.default_profile_id,
);
const alternate = agent.profiles.find(
  (profile) =>
    profile.model !== primary.model &&
    profile.reasoning_effort === primary.reasoning_effort,
);
const alternateMax = agent.profiles.find(
  (profile) =>
    profile.model === alternate.model && profile.reasoning_effort === "max",
);
const runId = randomUUID().replaceAll("-", "");
const runs = join(directory, "runs");
mkdirSync(runs, { recursive: true });
const journal = join(runs, `${runId}.jsonl`);
let sequence = 0;

function emit(kind, fields = {}) {
  sequence += 1;
  const timestamp = new Date().toISOString();
  appendFileSync(
    journal,
    JSON.stringify({
      schema_version: 1,
      scope: "local-operator",
      run_id: runId,
      sequence,
      timestamp,
      kind,
      ...fields,
    }) + "\n",
  );
  return { sequence, timestamp };
}

async function visible(text) {
  await page.getByText(text, { exact: true }).first().waitFor();
}

try {
  await page.goto(new URL("?page=editor&mode=preview", baseUrl).href);
  assert.deepEqual(
    (
      await page
        .getByRole("navigation", { name: "Main navigation" })
        .getByRole("button")
        .allTextContents()
    ).slice(-3),
    ["Configuration", "Agents", "Settings"],
  );
  await page.getByRole("button", { name: "Agents", exact: true }).click();
  await visible("Semantic Judge");
  assert.match(page.url(), /page=agents/);
  await page
    .getByRole("combobox", { name: "Model", exact: true })
    .selectOption(alternate.model);
  assert.equal(
    await page.getByRole("button", { name: "Save selection" }).isDisabled(),
    false,
  );
  const reasoning = page.getByRole("combobox", { name: "Reasoning" });
  assert.deepEqual(await reasoning.getByRole("option").allTextContents(), [
    "Low",
    "Medium",
    "High",
    "Xhigh",
    "Max",
  ]);
  await page.getByText("Model details", { exact: true }).click();
  await visible("32,000");
  await visible("$2.50");

  emit("run_queued", {
    stage: "queued",
    run: {
      agent_id: agent.agent_id,
      mode: "batch",
      origin: "evaluation",
      profile_id: primary.profile_id,
      model: primary.model,
      provider: primary.provider,
      runtime_revision: agent.runtime_revision,
      prompt_revision: null,
      schema_revision: null,
      cache_mode: primary.cache_mode,
      tariff: primary.tariff,
      planned_cases: 32,
      budget_usd: "12.705792",
    },
  });
  emit("run_started", { stage: "admission" });
  const firstCall = {
    call_id: "synthetic-call-1",
    case_id: "synthetic-case-1",
    mode: "judge_evidence",
  };
  emit("call_pending", {
    stage: "admission",
    call: { ...firstCall, reserve_usd: "0.397056" },
  });
  await page
    .getByRole("table", { name: "Agent run history" })
    .getByRole("button")
    .first()
    .click();
  await visible(
    "Invocation pending. Usage is reported with the terminal result.",
  );
  await visible("Evidence review pending");
  const latencies = [];
  let diagnosticSequence;
  let semanticSequence;
  for (let index = 1; index <= 30; index += 1) {
    const call = {
      call_id: `synthetic-call-${index}`,
      case_id: `synthetic-case-${index}`,
      mode: "judge_evidence",
    };
    if (index > 1)
      emit("call_pending", {
        stage: "admission",
        call: { ...call, reserve_usd: "0.397056" },
      });
    const invalid = index === 30;
    const status = invalid ? "failed" : "completed";
    const event = emit("call_completed", {
      status,
      ...(invalid && {
        stage: "output_validation",
        reason: "INVALID_OUTPUT",
        diagnostic: {
          stage: "output_schema",
          reason: "invalid_output_json",
          validation: "failed",
        },
      }),
      ...(index === 29 && {
        semantic: {
          category: "unknown",
          grade: null,
          expected_no_answer: true,
        },
      }),
      call: {
        ...call,
        actual_model: primary.model,
        requests: 1,
        elapsed_ms: 45,
        usage: {
          input_tokens: 100,
          cached_read_tokens: 20,
          output_tokens: 10,
          reasoning_tokens: 3,
        },
        estimated_cost_usd: "0.0003322",
      },
    });
    if (index === 29) semanticSequence = event.sequence;
    if (invalid) diagnosticSequence = event.sequence;
    emit("case_completed", { case_id: call.case_id, status });
    const latency = await page.evaluate(
      ({ sequence, timestamp }) =>
        new Promise((resolve, reject) => {
          const match = () =>
            document.querySelector(`[data-event-sequence='${sequence}']`);
          if (match()) return resolve(Date.now() - Date.parse(timestamp));
          const observer = new MutationObserver(() => {
            if (!match()) return;
            observer.disconnect();
            clearTimeout(timer);
            resolve(Date.now() - Date.parse(timestamp));
          });
          observer.observe(document.body, { childList: true, subtree: true });
          const timer = setTimeout(() => {
            observer.disconnect();
            reject(new Error("Journal event never rendered"));
          }, 5500);
        }),
      event,
    );
    latencies.push(latency);
  }
  const activity = page.getByRole("region", { name: "Run activity" });
  const sequences = await activity
    .locator("[data-event-sequence]")
    .evaluateAll((rows) =>
      rows.map((row) => Number(row.dataset.eventSequence)),
    );
  assert.deepEqual(
    sequences,
    sequences.toSorted((left, right) => left - right),
  );
  assert.equal(
    await activity.evaluate(
      (element) =>
        Math.abs(
          element.scrollHeight - element.scrollTop - element.clientHeight,
        ) < 2,
    ),
    true,
  );
  const spend = page.getByRole("complementary", { name: "Spend" });
  const costBeforeFilter = await spend
    .locator(".agents-spend-total")
    .innerText();
  await page.getByRole("button", { name: "Errors", exact: true }).click();
  assert.equal(
    await activity
      .getByText("Evidence review completed", { exact: true })
      .count(),
    0,
  );
  assert.equal(
    await spend.locator(".agents-spend-total").innerText(),
    costBeforeFilter,
  );
  await page.getByRole("button", { name: "All", exact: true }).click();
  await page.getByText("Filters", { exact: true }).click();
  await page
    .getByRole("searchbox", { name: "Search activity case" })
    .fill("synthetic-case-29");
  assert.equal(
    await activity.getByText("Evidence review failed", { exact: true }).count(),
    0,
  );
  await page.getByRole("searchbox", { name: "Search activity case" }).fill("");
  await page
    .getByRole("combobox", { name: "Activity cache and reuse" })
    .selectOption("no_cache_hit");
  await visible("No matching activity on this page.");
  await page
    .getByRole("combobox", { name: "Activity cache and reuse" })
    .selectOption("");
  await page.getByText("Filters", { exact: true }).click();
  await activity
    .locator(`[data-event-sequence='${diagnosticSequence}']`)
    .getByRole("button")
    .click();
  await visible("INVALID_OUTPUT");
  await visible("invalid_output_json");
  await activity
    .locator(`[data-event-sequence='${semanticSequence}']`)
    .getByRole("button")
    .click();
  await visible("Expected no answer");
  await visible("Ungraded");
  await page.getByRole("button", { name: "Tail: off", exact: true }).click();
  const blockedCall = {
    call_id: "synthetic-blocked",
    case_id: "synthetic-no-egress",
    mode: "judge_evidence",
  };
  emit("call_completed", {
    status: "blocked",
    reason: "EGRESS_DISABLED",
    call: { ...blockedCall, requests: 0 },
  });
  emit("case_completed", { case_id: blockedCall.case_id, status: "blocked" });
  await activity
    .getByRole("button", { name: /Evidence review blocked/ })
    .click();
  const physicalRequests = activity
    .locator(".agents-event-facts dl > div")
    .filter({ has: page.getByText("Physical requests", { exact: true }) });
  assert.equal(await physicalRequests.locator("dd").innerText(), "0");
  for (const label of [
    "Event sequence",
    "Case",
    "Requested model",
    "Runtime revision",
    "Profile",
    "Tariff revision",
    "Estimated cost",
    "Served model",
    "Call ID",
    "Estimate basis",
  ]) {
    assert.equal(
      await activity
        .locator(".agents-event-facts")
        .getByText(label, { exact: true })
        .count(),
      0,
    );
  }
  await page.getByRole("button", { name: "Tail: off", exact: true }).click();
  const geometry = [];
  for (const width of [1440, 1292, 390]) {
    await page.setViewportSize({ width, height: 1100 });
    await page.evaluate(() => {
      document.querySelector(".view-page").parentElement.scrollTop = 0;
    });
    const bounds = await page
      .locator(".agents-activity-workspace")
      .evaluate((element) => {
        const [stream, spend] = element.children;
        const left = stream.getBoundingClientRect();
        const right = spend.getBoundingClientRect();
        return {
          width: innerWidth,
          page_width: document.documentElement.scrollWidth,
          columns: getComputedStyle(element).gridTemplateColumns,
          side_by_side: right.left >= left.right,
          stacked: right.top >= left.bottom,
          stream_height: left.height,
          spend_height: right.height,
        };
      });
    assert.equal(bounds.page_width, width);
    assert.equal(width >= 1292 ? bounds.side_by_side : bounds.stacked, true);
    if (width >= 1292)
      assert.ok(Math.abs(bounds.stream_height - bounds.spend_height) < 1);
    geometry.push(bounds);
    if (process.env.AGENTS_SMOKE_SCREENSHOT_DIR) {
      mkdirSync(process.env.AGENTS_SMOKE_SCREENSHOT_DIR, { recursive: true });
      await page.screenshot({
        path: join(
          process.env.AGENTS_SMOKE_SCREENSHOT_DIR,
          `activity-${width}.png`,
        ),
      });
      if (width === 390) {
        await page
          .getByRole("complementary", { name: "Spend" })
          .scrollIntoViewIfNeeded();
        await page.screenshot({
          path: join(process.env.AGENTS_SMOKE_SCREENSHOT_DIR, "spend-390.png"),
        });
      }
    }
  }
  await page.setViewportSize({ width: 1440, height: 1024 });
  await page.getByRole("button", { name: "Tail: on", exact: true }).click();
  // Use one retained run with more events than the previous 300-row client window.
  for (let index = 0; index < 230; index += 1)
    emit("stage_changed", { stage: "finalizing" });
  emit("checkpoint_reused", {
    reason: "CHECKPOINT_REUSED",
    case_id: "synthetic-reuse",
  });
  emit("run_finished", { status: "completed", stage: "finalizing" });
  await visible("Tail: off");
  // Pausing anchors events, but the same run's cumulative snapshot keeps updating.
  await visible("32 / 32");
  await visible("$0.0099660");
  assert.equal(
    await activity.getByText("1 saved result reused", { exact: true }).count(),
    0,
  );
  await page.getByRole("button", { name: "Tail: off", exact: true }).click();
  await visible("32 / 32");
  await visible("$0.0099660");
  await visible("3,000");
  await visible("1 saved result reused");
  const firstEvent = activity.locator('[data-event-sequence="1"]');
  const older = page.getByRole("button", { name: "Older events" });
  assert.ok(sequence > 300);
  for (
    let attempts = 0;
    attempts < 15 && !(await firstEvent.count());
    attempts += 1
  ) {
    await older.click();
    await page.waitForFunction(
      () =>
        !document
          .querySelector(".agents-activity-range")
          ?.textContent?.includes("Loading…"),
    );
  }
  await firstEvent.waitFor();
  await page.getByRole("button", { name: "Newer events" }).click();
  await firstEvent.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Tail: off", exact: true }).click();
  await visible("1 saved result reused");
  assert.equal(
    await page
      .getByRole("region", { name: "Run details" })
      .getByText("GPT-6.1 Sol", { exact: true })
      .first()
      .textContent(),
    "GPT-6.1 Sol",
  );
  assert.equal(
    await page
      .getByText(
        "Invocation pending. Usage is reported with the terminal result.",
        {
          exact: true,
        },
      )
      .count(),
    0,
  );
  await page
    .getByRole("combobox", { name: "Run model" })
    .selectOption(alternate.model);
  await visible("No matching runs.");
  await page.reload();
  await visible("1 saved result reused");
  await page.setViewportSize({ width: 1024, height: 800 });
  assert.equal(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    true,
  );
  await page.goto(new URL("?page=agents&mode=live", baseUrl).href);
  await visible("1 saved result reused");

  await page
    .getByRole("combobox", { name: "Model", exact: true })
    .selectOption(alternate.model);
  await reasoning.selectOption(alternateMax.profile_id);
  await page.getByRole("button", { name: "Save selection" }).click();
  await visible("Saved for the next eligible run.");
  await page.reload();
  await page.waitForFunction(
    () => document.querySelector('select[aria-label="Run model"]') !== null,
  );
  assert.equal(
    await page
      .getByRole("combobox", { name: "Model", exact: true })
      .inputValue(),
    alternate.model,
  );
  assert.equal(await reasoning.inputValue(), alternateMax.profile_id);
  await page
    .getByRole("table", { name: "Agent run history" })
    .getByRole("button")
    .first()
    .click();
  assert.equal(
    await page
      .getByRole("region", { name: "Run details" })
      .getByText("GPT-6.1 Sol", { exact: true })
      .first()
      .textContent(),
    "GPT-6.1 Sol",
  );

  await page.route("**/api/v1/agents**", (route) => route.abort());
  await page.getByRole("button", { name: "Refresh agent operations" }).click();
  await visible("Disconnected · showing last update");
  await page.unroute("**/api/v1/agents**");
  await page.getByRole("button", { name: "Refresh agent operations" }).click();
  await visible("Connected");
  assert.deepEqual(errors, []);
  assert.equal(
    requests.filter((request) => request.method === "PUT").length,
    1,
  );
  assert.ok(
    requests.every((request) => new URL(request.url).hostname === "127.0.0.1"),
  );
  const sorted = latencies.toSorted((a, b) => a - b);
  const p95 = sorted[Math.ceil(sorted.length * 0.95) - 1];
  assert.ok(
    p95 <= 2000,
    `Local event-to-render p95 ${p95} ms exceeds 2,000 ms`,
  );
  console.log(
    JSON.stringify({
      result: "PASS",
      p95_ms: p95,
      samples_ms: latencies,
      physical_requests: 30,
      tokens: 3300,
      estimated_cost_usd: "0.0099660",
      retained_events: sequence,
      geometry,
      provider_egress: 0,
    }),
  );
} finally {
  await browser.close();
  if (originalSelection) writeFileSync(selectionPath, originalSelection);
  else rmSync(selectionPath, { force: true });
  rmSync(journal, { force: true });
}
