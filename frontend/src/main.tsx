import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { loadConfig } from "./config";
import "./styles/global.css";

const root = createRoot(document.getElementById("root")!);

try {
  const config = loadConfig();
  root.render(
    <StrictMode>
      <App config={config} />
    </StrictMode>,
  );
} catch (error) {
  root.render(
    <p className="alert" role="alert" style={{ margin: 24 }}>
      {error instanceof Error ? error.message : "Configuration error."}
    </p>,
  );
}
