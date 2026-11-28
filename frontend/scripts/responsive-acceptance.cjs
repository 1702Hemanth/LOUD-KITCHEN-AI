const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const baseUrl = process.env.LK_BASE_URL || "http://127.0.0.1:3000";
const screenshotDir =
  process.env.LK_SCREENSHOT_DIR ||
  path.join(process.cwd(), "artifacts", "responsive");
const reportPath = path.join(screenshotDir, "responsive-report.json");
const widths = [320, 375, 430, 768, 1024, 1440, 1920];

async function api(pathname, token, options = {}) {
  const response = await fetch(`${baseUrl}/api${pathname}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || `HTTP ${response.status}`);
  return body;
}

(async () => {
  fs.mkdirSync(screenshotDir, { recursive: true });
  const suffix = `${Date.now()}`;
  const email = `browser-${suffix}@loud.test`;
  const password = "Kitchen123";

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const report = [];

  await page.goto(baseUrl, { waitUntil: "networkidle" });
  await page.screenshot({ path: path.join(screenshotDir, "login-1440.png"), fullPage: true });
  await page.getByRole("button", { name: "Create a restaurant account" }).click();
  await page.screenshot({ path: path.join(screenshotDir, "signup-1440.png"), fullPage: true });
  await page.getByLabel("Full name").fill("Browser Auditor");
  await page.getByLabel("Restaurant name").fill(`Browser Restaurant ${suffix}`);
  await page.getByLabel("Restaurant slug").fill(`browser-${suffix}`);
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByLabel("Role").selectOption("HEAD_CHEF");
  await page.getByRole("button", { name: "Create restaurant" }).click();
  await page.waitForSelector("text=Tell the kitchen what to do.");

  await page.getByRole("button", { name: "Logout", exact: true }).click();
  await page.waitForSelector("text=Welcome back");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByLabel(/Restaurant slug/).fill(`browser-${suffix}`);
  await page.getByRole("button", { name: "Enter the kitchen" }).click();
  await page.waitForSelector("text=Tell the kitchen what to do.");
  const token = await page.evaluate(() => localStorage.getItem("lk-token"));
  await api("/menu", token, {
    method: "POST",
    body: JSON.stringify({
      name: `Browser Dosa ${suffix}`,
      category: "STARTERS",
      price: 130,
      station: "Tandoor & Grill",
      prep_minutes: 14,
      aliases: "masala dosa",
    }),
  });
  await api("/orders", token, {
    method: "POST",
    body: JSON.stringify({
      customer_ref: "Responsive test",
      items: [{ name: `Browser Dosa ${suffix}`, quantity: 1 }],
    }),
  });

  async function navigate(label) {
    if (page.viewportSize().width < 768) {
      await page.evaluate(() => {
        const toggle = [...document.querySelectorAll("button")].find((button) => button.getAttribute("aria-label") === "Open navigation");
        if (toggle) toggle.click();
      });
      await page.waitForTimeout(300);
    }
    await page.evaluate((label) => {
      const button = [...document.querySelectorAll("button")].find((item) => item.getAttribute("aria-label") === label);
      if (button) button.click();
    }, label);
    await page.waitForTimeout(250);
  }

  async function captureMetrics(viewportWidth, viewName) {
    return page.evaluate(({ viewportWidth, viewName }) => {
      const viewport = document.documentElement.clientWidth;
      const scrollWidth = document.documentElement.scrollWidth;
      const controls = [...document.querySelectorAll("button,input,select")];
      const smallTargets = controls.filter((element) => {
        const rect = element.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0 && (rect.width < 32 || rect.height < 32);
      }).length;
      return {
        viewportWidth,
        viewName,
        documentClientWidth: viewport,
        documentScrollWidth: scrollWidth,
        horizontalOverflow: scrollWidth > viewport,
        smallTargets,
      };
    }, { viewportWidth, viewName });
  }

  for (const width of widths) {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
    await navigate("Overview");
    const metrics = await captureMetrics(width, "overview");
    report.push(metrics);
    await page.screenshot({ path: path.join(screenshotDir, `overview-${width}.png`), fullPage: true });
  }

  for (const width of widths) {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
    for (const [label, name] of [
      ["Live orders", "orders"],
      ["Kitchen stations", "kds"],
      ["Menu management", "menu"],
      ["Analytics", "analytics"],
      ["Settings", "settings"],
    ]) {
      await navigate(label);
      const metrics = await captureMetrics(width, name);
      report.push(metrics);
      await page.screenshot({ path: path.join(screenshotDir, `${name}-${width}.png`), fullPage: true });
    }
  }

  await page.setViewportSize({ width: 375, height: 844 });
  await navigate("Live orders");
  const cancelOrder = page.getByRole("button", { name: "Cancel order" }).first();
  if (await cancelOrder.count()) {
    await cancelOrder.click();
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(screenshotDir, "cancellation-confirmation-375.png"), fullPage: true });
    report.push(await captureMetrics(375, "cancellation-confirmation"));
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await navigate("Overview");
  await page.screenshot({ path: path.join(screenshotDir, "voice-controls-1440.png"), fullPage: true });
  report.push(await captureMetrics(1440, "voice-controls"));

  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2));
  await browser.close();

  const failures = report.filter((item) => item.horizontalOverflow);
  console.log(JSON.stringify({ reportPath, screenshots: fs.readdirSync(screenshotDir).filter((name) => name.endsWith(".png")).length, failures }, null, 2));
  if (failures.length) process.exitCode = 2;
})().catch((error) => {
  console.error(error);
  process.exit(1);
});
