// Config for the bridge server's entry point (bridge/serve/server.serve.ts): bridge/vitest.config.ts with
// only that file, which the normal test run leaves out. Launched by scripts/start_server.sh.

import { resolve } from "node:path";
import type { ConfigEnv } from "vite";
import bridgeConfig from "../vitest.config.ts";

export default async (env: ConfigEnv) => {
  const config = await bridgeConfig(env);
  config.test.dir = resolve(import.meta.dirname);
  config.test.include = [`${config.test.dir}/*.serve.ts`];
  // The driver ends a run that hits an unhandled error as truncated ("crash"). Don't also fail the
  // process for it, which would stop the server.
  config.test.dangerouslyIgnoreUnhandledErrors = true;
  return config;
};
