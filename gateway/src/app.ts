import Fastify, { type FastifyInstance } from "fastify";

export interface HealthResponse {
  status: "ok";
  service: "gateway";
  version: string;
}

export interface BuildAppOptions {
  logger?: boolean;
}

export const GATEWAY_VERSION = "0.1.0";

/**
 * Construct the Fastify gateway instance.
 * Node holds zero AI logic: only HTTP health, webhooks/polling, sessions, and queues.
 */
export function buildApp(options: BuildAppOptions = {}): FastifyInstance {
  const app = Fastify({
    logger: options.logger ?? false,
  });

  app.get("/health", async (): Promise<HealthResponse> => {
    return {
      status: "ok",
      service: "gateway",
      version: GATEWAY_VERSION,
    };
  });

  return app;
}
