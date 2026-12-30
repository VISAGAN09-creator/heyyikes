import {expect, test} from "@playwright/test";
import {execFileSync} from "node:child_process";

const token = (subject: string) =>
  execFileSync("docker", ["compose", "exec", "-T", "backend", "python", "-m", "app.auth", subject], {
    encoding: "utf8",
  }).trim();

test("navigates M5 analytics, simulator, transactions and settings", async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("http://localhost:3000");
  await page.getByLabel("Local session token").fill(token("fixture-fern"));
  await page.getByRole("button", {name: "Open workspace"}).click();
  await expect(page.getByText("₹23,585.10", {exact: true})).toBeVisible();

  await page.getByRole("tab", {name: "Analytics"}).click();
  await expect(page.getByRole("region", {name: "Analytics"})).toBeVisible();
  await expect(page.getByText("Cashflow & spending by currency")).toBeVisible();

  await page.getByRole("tab", {name: "Simulator"}).click();
  const sim = page.getByRole("region", {name: "What-if simulator"});
  await sim.getByLabel("Category (optional)").fill("groceries");
  await sim.getByLabel("Reduction %").fill("50");
  await sim.getByRole("button", {name: "Run simulation"}).click();
  await expect(sim.getByText("Monthly savings:")).toBeVisible();
  await expect(sim.getByText("₹364.20").first()).toBeVisible();

  await page.getByRole("tab", {name: "Transactions"}).click();
  const tx = page.getByRole("region", {name: "Transactions explorer"});
  await tx.getByLabel("Filter by narration or reference").fill("Bookshop");
  await expect(tx.getByText("Bookshop")).toBeVisible();
  await expect(tx.getByText("Groceries")).toHaveCount(0);

  await page.getByRole("tab", {name: "Settings"}).click();
  const settings = page.getByRole("region", {name: "Settings and privacy"});
  await expect(settings.getByText("fixture-fern")).toBeVisible();
  await expect(settings.getByRole("button", {name: "Export JSON snapshot"})).toBeVisible();

  await page.getByRole("tab", {name: "Chat"}).click();
  const chat = page.getByRole("region", {name: "Agent chat"});
  await chat.getByLabel("Ask Heyyikes").fill("What were my expenses in INR?");
  await chat.getByRole("button", {name: "Ask"}).click();
  await expect(chat.getByText(/914\.90/)).toBeVisible();
});
