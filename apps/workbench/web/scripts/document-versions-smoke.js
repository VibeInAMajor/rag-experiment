async function documentVersionsSmoke(page) {
  const input = await page.evaluate(() => window.__workbenchVersionsInput);
  if (!input?.source_id || input.versions?.length !== 2)
    throw new Error(
      "Supply the existing local document and two expected versions.",
    );
  page.setDefaultTimeout(10000);
  const errors = [];
  const writes = [];
  const onError = (error) => errors.push(error.message);
  const onRequest = (request) => {
    if (request.method() !== "GET" && request.method() !== "OPTIONS")
      writes.push({ method: request.method(), url: request.url() });
  };
  const check = (value, message) => {
    if (!value) throw new Error(message);
  };
  const registry = async () => {
    const response = await page.request.get(
      "http://127.0.0.1:4173/api/v1/workspaces/development/documents?limit=100",
    );
    check(response.ok(), "Document registry unavailable");
    const body = await response.json();
    check(
      body.next_cursor === null,
      "This check requires a complete bounded registry snapshot",
    );
    return JSON.stringify(
      body.items.map((item) => [item.source_id, item.active_version_id]).sort(),
    );
  };
  page.on("pageerror", onError);
  page.on("request", onRequest);
  const before = await registry();
  const observations = [];
  try {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("http://127.0.0.1:4173/?page=documents&mode=live");
    await page
      .getByRole("button", { name: new RegExp(input.source_id) })
      .click();
    await page.getByRole("tab", { name: "Versions", exact: true }).click();
    const panel = page.getByRole("tabpanel");
    for (const version of input.versions) {
      const card = panel.getByRole("article", {
        name: `Version ${version.version_id}`,
        exact: true,
      });
      await card.waitFor();
      check(
        await card
          .getByText(version.current ? "Current" : "Previous", { exact: true })
          .isVisible(),
        "Wrong current/previous badge",
      );
      const downloadPromise = page.waitForEvent("download");
      await card
        .getByRole("button", { name: "Download original", exact: true })
        .click();
      const download = await downloadPromise;
      check((await download.failure()) === null, "Browser download failed");
      const path = `output/playwright/document-version-${version.version_id}.md`;
      await download.saveAs(path);
      observations.push({
        version_id: version.version_id,
        suggested_filename: download.suggestedFilename(),
        path,
        expected_sha256: version.sha256,
      });
    }
    await page.screenshot({
      path: "output/playwright/document-versions-1440.png",
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await panel.scrollIntoViewIfNeeded();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    check(!overflow, "Document versions overflow the mobile viewport");
    await page.screenshot({
      path: "output/playwright/document-versions-390.png",
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page
      .getByRole("button", { name: /Database backups.*demo-backup/ })
      .click();
    await page.getByRole("tab", { name: "Versions", exact: true }).click();
    await panel
      .getByText("Original unavailable", { exact: true })
      .first()
      .waitFor();
    check(
      (await panel
        .getByRole("button", { name: "Download original", exact: true })
        .count()) === 0,
      "Legacy original must not be invented",
    );
    check(
      (await registry()) === before,
      "Read-only version checks changed the corpus",
    );
    check(writes.length === 0, "Version browser check sent mutation requests");
    check(errors.length === 0, "Uncaught browser errors");
    await page
      .getByRole("button", { name: new RegExp(input.source_id) })
      .click();
    await page.getByRole("tab", { name: "Versions", exact: true }).click();
    return {
      status: "PASS",
      source_id: input.source_id,
      downloads: observations,
      legacy_original_unavailable: true,
      registry_unchanged: true,
      viewports: [1440, 390],
      page_errors: errors,
    };
  } finally {
    page.off("pageerror", onError);
    page.off("request", onRequest);
  }
}
