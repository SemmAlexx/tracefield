import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30000,
  reporter: [
    ["list"],
    ["json", { outputFile: "../.artifacts/browser-results.json" }],
  ],
  use: {
    baseURL: "http://127.0.0.1:8892",
    viewport: { width: 1440, height: 1000 },
    headless: true,
    launchOptions: { chromiumSandbox: true },
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        "cd .. && TRACEFIELD_HOME=.artifacts/browser-workspace TRACEFIELD_CELL_DELAY=0.001 .venv/bin/python -m uvicorn tracefield.app:create_app --factory --host 127.0.0.1 --port 8892",
      url: "http://127.0.0.1:8892/api/health",
      reuseExistingServer: false,
      timeout: 30000,
    },
    {
      command:
        "cd .. && python3 -m http.server 8893 --bind 127.0.0.1 --directory .artifacts/showcase-site",
      url: "http://127.0.0.1:8893",
      reuseExistingServer: false,
    },
  ],
});
