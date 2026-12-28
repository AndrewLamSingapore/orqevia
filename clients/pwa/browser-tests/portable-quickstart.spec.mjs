import { test, expect } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { once } from "node:events";
import { createInterface } from "node:readline";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const python = process.env.ORQEVIA_TEST_PYTHON || (process.platform === "win32" ? "python" : "python3");

test("portable Quick Launch, Apply, evidence download and corrected retry", async ({ page }) => {
  const work = await mkdtemp(join(tmpdir(), "orqevia quickstart "));
  const archive = join(work, "lab.pyz");
  let child;
  try {
    execFileSync(python, ["-m", "scripts.build_portable_execution", "--output", archive], {
      cwd: root, timeout: 10_000,
    });
    child = spawn(python, ["-I", "-S", archive, "--quick-launch", "--no-browser"], {
      cwd: work, stdio: ["ignore", "pipe", "pipe"],
    });
    // Drain stderr and stdout even after obtaining the URL.
    let stderr = "";
    child.stderr.on("data", (chunk) => { stderr += chunk.toString(); });
    const lines = createInterface({ input: child.stdout });
    const url = await new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(new Error("Local lab did not start")), 8_000);
      const finish = (fn, value) => { clearTimeout(timeout); fn(value); };
      child.once("error", (error) => finish(reject, error));
      child.once("exit", (code) => finish(reject, new Error(`Lab exited ${code}: ${stderr}`)));
      lines.on("line", (line) => {
        const match = /^Local lab: (http:\/\/127\.0\.0\.1:[0-9]+\/$)/.exec(line);
        if (match) finish(resolve, match[1]);
      });
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(url);
    await expect(page.getByRole("heading", { name: "Quick Apply" })).toBeVisible();
    await page.getByLabel("Your objective").fill("Plan batches for 937 units with 73 units per batch.");
    await page.getByRole("button", { name: "Apply and verify" }).click();
    await expect(page.getByText("13 batches")).toBeVisible();
    const downloading = page.waitForEvent("download");
    await page.getByRole("link", { name: "Save evidence JSON" }).click();
    const download = await downloading;
    const evidenceFile = join(work, "evidence.json");
    await download.saveAs(evidenceFile);
    const evidence = JSON.parse(await readFile(evidenceFile, "utf8"));
    expect(evidence.result).toEqual({ quantity: 937, units_per_batch: 73, batches: 13, unused_capacity: 12 });
    expect(evidence.receipt_check.verdict).toBe("VALID");
    expect(evidence.tampered_receipt_check.verdict).toBe("INVALID");
    expect(evidence.receipt.envelope.verification.state).toBe("PARTIAL");
    const actual = JSON.parse(execFileSync(python, ["-c",
      "import json,sys; from app.evidence_product import validate_receipt; print(json.dumps(validate_receipt(json.load(open(sys.argv[1], encoding='utf-8'))['receipt'])))",
      evidenceFile], { cwd: root, encoding: "utf8", timeout: 10_000 }));
    expect(actual.verdict).toBe("VALID");
    await page.getByLabel("Your objective").fill("Delete files");
    await page.getByRole("button", { name: "Apply and verify" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByRole("link", { name: "Save evidence JSON" })).toHaveCount(0);
    await page.getByLabel("Your objective").fill("Plan batches for 1 unit with 100000 units per batch.");
    await page.getByRole("button", { name: "Apply and verify" }).click();
    await expect(page.getByText("1 batch", { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  } finally {
    if (child && child.exitCode === null && child.signalCode === null && child.pid) {
      const exited = once(child, "exit");
      child.kill();
      await exited;
    }
    await rm(work, { recursive: true, force: true });
  }
});
