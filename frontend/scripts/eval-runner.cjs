const { spawnSync } = require("node:child_process");
const path = require("node:path");

const root = path.resolve(__dirname, "..", "..");
const result = spawnSync("python", ["-m", "pytest", "backend/tests", "-q"], {
  cwd: root,
  env: { ...process.env, PYTHONPATH: "backend" },
  stdio: "inherit",
  shell: process.platform === "win32"
});
process.exit(result.status ?? 1);
