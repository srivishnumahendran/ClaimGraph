import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";

/** Keeps an unexpected fault from leaving a blank page. */
class Fallback extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return !this.state.failed ? this.props.children : (
      <main>
        <h1>This page stopped working</h1>
        <p>Your documents and answers are saved.</p>
        <p><button type="button" onClick={() => location.reload()}>Reload the page</button></p>
      </main>
    );
  }
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Fallback><App /></Fallback>
  </StrictMode>,
);
