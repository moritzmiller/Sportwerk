// Compatibility entry point; canonical source and assets live in apps/sportwerk_web.
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const target = path.join(__dirname, "..", "apps", "sportwerk_web", "scripts", "build-jsx.js");
execFileSync(process.execPath, [target], { stdio: "inherit" });
