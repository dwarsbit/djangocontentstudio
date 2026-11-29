import { Component, type ErrorInfo, type ReactNode } from "react";

import type { CustomKind } from "./registry";
import { reportCustomFailure } from "./use-custom-component";

/**
 * Keeps a custom component that throws from taking the page down: it
 * shows the fallback instead, and the developer tools report it.
 */
export class CustomBoundary extends Component<
  {
    kind: CustomKind;
    name: string;
    fallback: ReactNode;
    children: ReactNode;
  },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown, info: ErrorInfo) {
    reportCustomFailure(
      this.props.kind,
      this.props.name,
      error,
      info.componentStack ?? "",
    );
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
