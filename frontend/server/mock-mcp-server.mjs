import { createConfiguredServer, configuredBackendMode } from "./configured-server.mjs";

const port = Number(process.env.PORT || 4173);
const backendMode = configuredBackendMode();
const server = createConfiguredServer({ backendMode, logger: (message) => console.log(`[${backendMode}] ${message}`) });

server.listen(port, "127.0.0.1", () => {
  const actualPort = server.address().port;
  console.log(`Hunyuan3D Web UI: http://127.0.0.1:${actualPort}`);
  console.log(`Backend: ${backendMode}`);
});

function shutdown() {
  server.close(() => process.exit(0));
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
