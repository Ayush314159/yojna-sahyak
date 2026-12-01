import { buildApp } from "./app.js";

const DEFAULT_PORT = 3000;

function parsePort(rawPort: string | undefined): number {
  if (!rawPort) {
    return DEFAULT_PORT;
  }
  const parsed = Number.parseInt(rawPort, 10);
  if (Number.isNaN(parsed) || parsed < 1 || parsed > 65535) {
    throw new Error(`Invalid GATEWAY_PORT value: ${rawPort}`);
  }
  return parsed;
}

async function start(): Promise<void> {
  const port = parsePort(process.env.GATEWAY_PORT);
  const app = buildApp({ logger: true });

  const shutdown = async (signal: string): Promise<void> => {
    app.log.info({ signal }, "Shutting down gateway");
    await app.close();
    process.exit(0);
  };

  process.on("SIGINT", () => {
    void shutdown("SIGINT");
  });
  process.on("SIGTERM", () => {
    void shutdown("SIGTERM");
  });

  await app.listen({ port, host: "0.0.0.0" });
}

start().catch((err: unknown) => {
  console.error("Failed to start gateway:", err);
  process.exit(1);
});
