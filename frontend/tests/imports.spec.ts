import {expect, test} from "@playwright/test";
import {execFileSync} from "node:child_process";

const compose = (...args: string[]) =>
  execFileSync("docker", ["compose", "exec", "-T", "backend", ...args], {encoding: "utf8"}).trim();

test("uploads synthetic scanned statement, inspects OCR source, rejects and isolates users", async ({page}) => {
  const suffix = String(Date.now() % 100000);
  const pdf = execFileSync(
    "docker",
    ["compose", "exec", "-T", "backend", "python", "-c",
     `import copy, sys; from app.synthetic import ICICI, make_pdf; p=copy.deepcopy(ICICI); p[0][5]=p[0][5].replace('PAY802','PAY${suffix}'); sys.stdout.buffer.write(make_pdf(p, scanned={0}))`],
  );
  await page.goto("http://localhost:3000");
  await page.getByLabel("Local session token").fill(compose("python", "-m", "app.auth", "fixture-fern"));
  await page.getByRole("button", {name: "Open workspace"}).click();
  await expect(page.getByText("₹23,585.10", {exact: true})).toBeVisible();

  await page.getByLabel("PDF files · up to 5, 2 MiB each").setInputFiles({
    name: "icici-scan.pdf",
    mimeType: "application/pdf",
    buffer: pdf,
  });
  await page.getByRole("button", {name: "Upload PDFs"}).click();
  await expect(page.getByRole("status")).toContainText("icici-scan.pdf");

  const imports = page.getByRole("region", {name: "Statement imports"});
  const pendingItem = imports.locator("li").filter({hasText: "needs review"}).first();
  await expect(pendingItem).toBeVisible({timeout: 15000});
  await pendingItem.getByRole("button", {name: "Inspect"}).click();
  await expect(imports.getByText("Source page 1 · ocr")).toBeVisible();
  await expect(imports.getByText("ICICI · 2 parsed rows.")).toBeVisible();

  await imports.getByRole("button", {name: "Reject statement"}).click();
  await expect(imports.getByText("rejected · revision")).toBeVisible();
  await expect(page.getByText("₹23,585.10", {exact: true})).toBeVisible();

  await page.getByRole("button", {name: "Sign out"}).click();
  await page.getByLabel("Local session token").fill(compose("python", "-m", "app.auth", "fixture-iris"));
  await page.getByRole("button", {name: "Open workspace"}).click();
  await expect(page.getByText("₹36,850.00", {exact: true})).toBeVisible();
  await expect(page.getByRole("region", {name: "Statement imports"}).getByText("needs review")).toHaveCount(0);
});
